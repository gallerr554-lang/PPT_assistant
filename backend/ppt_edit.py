"""Inspect and patch existing PPTX slides without rebuilding the presentation."""
import math
import unicodedata
import zipfile
from copy import deepcopy
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches
from . import office

EDITABLE_TYPES = (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.TEXT_BOX, MSO_SHAPE_TYPE.PLACEHOLDER)


def walk(shapes, grouped=False):
    for shape in shapes:
        yield shape, grouped
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(shape.shapes, True)


def slide_text(slide):
    return '\n'.join(shape.text if shape.has_text_frame else '\n'.join(' | '.join(c.text for c in row.cells) for row in shape.table.rows)
                     for shape, _ in walk(slide.shapes) if shape.has_text_frame or shape.has_table)


def color_info(color):
    try:
        if color.type is None:
            return {'inherit': True}
        return {'type': str(color.type), 'rgb': str(color.rgb)}
    except (AttributeError, TypeError):
        try:
            return {'theme': str(color.theme_color)}
        except (AttributeError, TypeError):
            return {'inherit': True}


def inspect(pid, fid, pages=None):
    f = office.record(pid, fid)
    if f['type'] != 'PPT':
        raise ValueError('请选择 PPTX 文件')
    p = Presentation(office.path_for(f))
    selected = pages or list(range(1, len(p.slides) + 1))
    if any(type(n) is not int or not 1 <= n <= len(p.slides) for n in selected):
        raise ValueError('读取页码超出范围')
    slides = []
    for number in selected:
        slide = p.slides[number - 1]
        shapes = []
        for sh, grouped in walk(slide.shapes):
            editable = not grouped and sh.shape_type in EDITABLE_TYPES and sh.has_text_frame
            item = {'shape_id': sh.shape_id, 'name': sh.name, 'type': str(sh.shape_type), 'editable': editable,
                    'grouped': grouped, 'x': round(sh.left / Inches(1), 3), 'y': round(sh.top / Inches(1), 3),
                    'width': round(sh.width / Inches(1), 3), 'height': round(sh.height / Inches(1), 3), 'rotation': sh.rotation}
            if sh.has_text_frame:
                item['text'] = sh.text
                item['paragraphs'] = [{'text': para.text, 'level': para.level, 'alignment': str(para.alignment),
                                       'runs': [{'text': run.text, 'font': run.font.name,
                                                 'size_pt': run.font.size.pt if run.font.size else None,
                                                 'bold': run.font.bold, 'color': color_info(run.font.color)} for run in para.runs]}
                                      for para in sh.text_frame.paragraphs]
            elif sh.has_table:
                item['table'] = [[c.text for c in row.cells] for row in sh.table.rows]
            if hasattr(sh, 'fill'):
                item['fill_type'] = str(sh.fill.type)
                if str(sh.fill.type).startswith('SOLID'):
                    item['fill'] = color_info(sh.fill.fore_color)
            if not editable:
                item['limitation'] = '只读元素：图片、表格、图表、SmartArt 和组合形状不通过此工具修改；其原始数据会保留。'
            shapes.append(item)
        slides.append({'page': number, 'hidden': slide._element.get('show') == '0',
                       'layout': slide.slide_layout.name, 'background_fill': str(slide.background.fill.type), 'shapes': shapes})
    return {'file': fid, 'pages': len(p.slides), 'width': p.slide_width / Inches(1), 'height': p.slide_height / Inches(1),
            'units': 'inches', 'slides': slides,
            'limitations': ['null 字体/颜色表示继承自布局或母版，不是无样式。', '不编辑组合形状、SmartArt、动画、母版文字及图表；不拼接示例文件。',
                            '文字溢出仅做粗略检查，视觉效果需渲染或使用 PowerPoint 检查。']}


def replace_all(para, old, new):
    # Work right to left so inserted content is never matched a second time.
    runs = list(para.runs)
    text = ''.join(r.text for r in runs)
    if text != para.text:
        if old in para.text:
            raise ValueError('匹配元素包含软换行或字段，请按元素整体修改或缩小查找范围')
        return 0
    starts, cursor = [], 0
    while (index := text.find(old, cursor)) >= 0:
        starts.append(index)
        cursor = index + len(old)
    for start in reversed(starts):
        end, offset = start + len(old), 0
        for run in runs:
            length = len(run.text)
            a, b = max(start - offset, 0), min(end - offset, length)
            if b > a:
                run.text = run.text[:a] + (new if offset <= start < offset + length else '') + run.text[b:]
            offset += length
    return len(starts)


def set_shape_text(shape, text):
    tf = shape.text_frame
    original = list(tf.paragraphs)
    old_count = len(original)
    # Reuse paragraph/run nodes and styles; add only when there are more lines.
    for i, line in enumerate(text.split('\n')):
        if i < old_count:
            para = original[i]
        else:
            para = tf.add_paragraph()
            source = original[-1]
            if source._p.pPr is not None:
                para._p.insert(0, deepcopy(source._p.pPr))
            if source.runs:
                run = para.add_run()
                if source.runs[0]._r.rPr is not None:
                    run._r.insert(0, deepcopy(source.runs[0]._r.rPr))
        # Remove soft breaks/fields only for explicit complete shape text updates.
        for child in list(para._p):
            if child.tag.rsplit('}', 1)[-1] in ('br', 'fld'):
                para._p.remove(child)
        runs = list(para.runs)
        if not runs:
            para.add_run().text = line
        else:
            cursor = 0
            lengths = [len(run.text) for run in runs]
            for j, run in enumerate(runs):
                end = len(line) if j == len(runs) - 1 else min(len(line), cursor + lengths[j])
                run.text = line[cursor:end]
                cursor = end
    for para in original[len(text.split('\n')):]:
        para._p.getparent().remove(para._p)


def check_text_size(shape, old_text, shrinking=False):
    if not shrinking and len(shape.text) <= len(old_text):
        return
    tf = shape.text_frame
    width = (shape.width - tf.margin_left - tf.margin_right) / 12700
    height = (shape.height - tf.margin_top - tf.margin_bottom) / 12700
    fonts = [run.font.size.pt for p in tf.paragraphs for run in p.runs if run.font.size]
    size = max(fonts, default=18)
    if width <= 0 or height <= 0:
        raise ValueError('文本框没有可用空间，请调整尺寸')
    lines = sum(max(1, math.ceil(sum(1 if unicodedata.east_asian_width(c) in 'WF' else .55 for c in line) * size / width)) for line in shape.text.split('\n'))
    if lines * size * 1.15 > height * 1.25:
        raise ValueError(f'元素 {shape.shape_id} 新文字可能明显溢出，请精简内容或微调文本框尺寸')


def overlap(a, b):
    area = max(0, min(a[0]+a[2], b[0]+b[2])-max(a[0], b[0])) * max(0, min(a[1]+a[3], b[1]+b[3])-max(a[1], b[1]))
    return area / max(1, min(a[2]*a[3], b[2]*b[3]))


def rect(sh):
    return (sh.left, sh.top, sh.width, sh.height)


def edit(pid, tid, fid, name, changes, expected_texts=None, forbidden_texts=None):
    if not name.lower().endswith('.pptx') or not changes or len(changes) > 200:
        raise ValueError('请提供 .pptx 输出名称及 1～200 条元素修改')
    src = office.record(pid, fid)
    if src['type'] != 'PPT':
        raise ValueError('请选择 PPTX 文件')
    p = Presentation(office.path_for(src))
    touched, targets, old_phrases = set(), {}, set()
    has_changes = False
    # All changes are validated in memory; no output is written on failure.
    for change in changes:
        number, shape_id = change.get('page'), change.get('shape_id')
        if type(number) is not int or not 1 <= number <= len(p.slides):
            raise ValueError('修改页码超出范围')
        slide = p.slides[number - 1]
        sh = next((sh for sh in slide.shapes if sh.shape_id == shape_id), None)
        if sh is None or sh.shape_type not in EDITABLE_TYPES or not sh.has_text_frame:
            raise ValueError(f'第 {number} 页元素 {shape_id} 不支持修改；请先读取页面，选择未组合的文本框或普通形状')
        if slide._element.get('show') == '0':
            raise ValueError('不自动修改隐藏页，请选择可见页面')
        allowed = {'page', 'shape_id', 'text', 'find', 'replace', 'x', 'y', 'width', 'height'}
        if set(change) - allowed:
            raise ValueError('修改包含不支持的字段')
        before, geometry = sh.text, rect(sh)
        peers = [other for other in slide.shapes if other.shape_id != shape_id and other.has_text_frame and other.text.strip()]
        if any(key in change for key in ('x', 'y', 'width', 'height')):
            for key, attr in (('x','left'), ('y','top'), ('width','width'), ('height','height')):
                if key in change:
                    value = change[key]
                    if type(value) not in (float,int) or not math.isfinite(value):
                        raise ValueError('位置和尺寸必须为有限数字（英寸）')
                    setattr(sh, attr, Inches(value))
            if sh.left < 0 or sh.top < 0 or sh.width <= 0 or sh.height <= 0 or sh.left+sh.width > p.slide_width or sh.top+sh.height > p.slide_height:
                raise ValueError('位置或尺寸超出页面范围')
            for peer in peers:
                if overlap(rect(sh),rect(peer)) > max(.45, overlap(geometry,rect(peer)) + .15):
                    raise ValueError('位置调整会造成明显文字图块重叠，请缩小调整幅度')
        if 'text' in change:
            if 'find' in change or not isinstance(change['text'], str):
                raise ValueError('text 整体修改和 find/replace 不能混用')
            set_shape_text(sh, change['text'])
            if before and before not in change['text']:
                old_phrases.add(before)
        elif 'find' in change:
            old, new = change['find'], change.get('replace')
            if not isinstance(old,str) or not old or not isinstance(new,str):
                raise ValueError('find 必须非空，replace 必须为字符串')
            count = sum(replace_all(para, old, new) for para in sh.text_frame.paragraphs)
            if not count:
                raise ValueError(f'第 {number} 页元素 {shape_id} 中没有找到指定文字')
            if old not in new:
                old_phrases.add(old)
        elif not any(key in change for key in ('x','y','width','height')):
            raise ValueError('修改没有提供文字或位置尺寸')
        check_text_size(sh, before, sh.width < geometry[2] or sh.height < geometry[3])
        has_changes |= sh.text != before or rect(sh) != geometry
        targets[(number, shape_id)] = sh.text
        touched.add(number)
    if not has_changes:
        raise ValueError('指定修改未改变任何内容或位置，请检查目标与新文字')
    f = office.new_file(pid, name, tid)
    f.update(parent=fid, edit_mode='existing_shapes', warnings=['保留原有页面与元素；文字容量为粗略检查，复杂元素、动画、组合形状与母版内容未编辑。'])
    if src.get('template'):
        f['template'] = src['template']
    path = office.path_for(f)
    replacements = {str(p.slides[n-1].part.partname).lstrip('/'): p.slides[n-1].part.blob for n in touched}
    try:
        # Only changed slide XML is replaced. All other parts, pictures, layouts,
        # relationships and untouched slides retain their original byte payloads.
        with zipfile.ZipFile(office.path_for(src)) as zin, zipfile.ZipFile(path, 'w') as zout:
            zout.comment = zin.comment
            for info in zin.infolist():
                zout.writestr(info, replacements.get(info.filename, zin.read(info.filename)))
        reopened = Presentation(path)
        for (number, sid), text in targets.items():
            actual = next(sh for sh in reopened.slides[number-1].shapes if sh.shape_id == sid)
            if actual.text != text:
                raise ValueError('保存后指定元素的文字校验失败')
        full_text = '\n'.join(slide_text(sl) for sl in reopened.slides)
        if any(text not in full_text for text in (expected_texts or [])):
            raise ValueError('保存后缺少要求的新内容')
        if any(text and text in full_text for text in (forbidden_texts or [])):
            raise ValueError('保存后仍有明确要求移除的旧内容，请继续指定相关元素')
        residual = [{'page': i+1, 'text': old[:120]} for i, sl in enumerate(reopened.slides) for old in sorted(old_phrases) if old in slide_text(sl)]
        if residual:
            f['warnings'].append('其他元素仍有相同旧内容，请查看检查报告；如需全局替换，请继续指定相关元素。')
        f['edit_check'] = {'pages': sorted(touched), 'elements': len(targets), 'target_text_verified': True,
                           'old_content_remaining': residual, 'scope': '页面文本、表格与组合文字；不包含图片内文字、SmartArt、图表及母版文字'}
        return office.finish(f)
    except Exception:
        path.unlink(missing_ok=True)
        raise
