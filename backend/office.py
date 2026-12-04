"""Project-scoped Office operations. No caller-supplied filesystem paths."""
import re
from copy import deepcopy
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from docx import Document
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from . import store as s

MAX_SIZE = 20 * 1024 * 1024

def workspace(pid):
    if not s.get('projects', pid):
        raise ValueError('项目不存在')
    p = s.ROOT / 'projects' / pid
    p.mkdir(parents=True, exist_ok=True)
    return p

def record(pid, fid):
    f = s.get('files', fid)
    if not f or f['project'] != pid:
        raise ValueError('文件不存在或不属于当前项目')
    return f

def path_for(f):
    path = workspace(f['project']) / (f['id'] + Path(f['name']).suffix.lower())
    if path.is_symlink() or not path.resolve().is_relative_to(workspace(f['project']).resolve()):
        raise ValueError('非法文件路径')
    return path

def validate(path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 100 * 1024 * 1024 or len(z.infolist()) > 10000:
            raise ValueError('解压后的文件过大')
    if path.suffix == '.docx':
        d = Document(path)
        return {'paragraphs': len(d.paragraphs), 'text': '\n'.join([p.text for p in d.paragraphs] + [c.text for table in d.tables for row in table.rows for c in row.cells])}
    p = Presentation(path)
    from .ppt_edit import slide_text
    return {'pages': len(p.slides), 'text': '\n'.join(slide_text(sl) for sl in p.slides)}

def preview(pid, fid):
    f = record(pid, fid)
    path = path_for(f)
    if f['type'] == 'Word':
        d = Document(path)
        paragraphs = [p.text for p in d.paragraphs if p.text]
        paragraphs += [' | '.join(c.text for c in row.cells) for t in d.tables for row in t.rows]
        return {'doc': {'title': f['name'], 'sections': [{'title': '', 'body': t} for t in paragraphs]}}
    p = Presentation(path)
    slides = []
    def blocks(shapes):
        result = []
        for sh in shapes:
            if hasattr(sh, 'shapes'):
                result.extend(blocks(sh.shapes))
            elif sh.has_text_frame and sh.text:
                result.append({'text': sh.text, 'shape': sh.shape_id})
            elif sh.has_table:
                result.append({'text': '\n'.join(' | '.join(c.text for c in row.cells) for row in sh.table.rows), 'shape': sh.shape_id})
        return result
    visible_page = 0
    for slide in p.slides:
        hidden = slide._element.get('show') == '0'
        visible_page += not hidden
        heading = slide.shapes.title
        items = blocks(slide.shapes)
        title = heading.text if heading is not None else items[0]['text'] if items else ''
        content = [item for item in items if item['shape'] != heading.shape_id] if heading is not None else items[1:]
        slides.append({'title': title, 'body': '\n'.join(item['text'] for item in content), 'blocks': content, 'hidden': hidden, 'render_page': None if hidden else visible_page})
    return {'slides': slides, 'preview_mode': 'extracted_content', 'width': p.slide_width, 'height': p.slide_height}

def new_file(pid, name, tid=None, source='generated'):
    name = Path(name.replace('\\', '/')).name
    name = re.sub(r'[\x00-\x1f]', '', name)[:180]
    if Path(name).suffix.lower() not in ('.docx', '.pptx'):
        raise ValueError('仅支持 .docx 和 .pptx 文件')
    return {'id': s.uid(), 'project': pid, 'name': name, 'type': 'PPT' if name.lower().endswith('.pptx') else 'Word', 'source': source, 'task': tid, 'created': datetime.now(timezone.utc).isoformat()}

def finish(f):
    result = validate(path_for(f))
    f['size'] = f"{path_for(f).stat().st_size / 1024:.1f} KB"
    if f['source'] == 'generated':
        previous = [x for x in version_files(s.all_items('files')) if x.get('task') == f.get('task') and x['type'] == f['type'] and x['source'] == 'generated']
        task = s.get('tasks', f.get('task'))
        counters = task.setdefault('file_versions', {}) if task else {}
        f['version'] = max(counters.get(f['type'], 0), max((x['version'] for x in previous), default=0)) + 1
        f['previous_version'] = previous[-1]['id'] if previous else None
        if task:
            counters[f['type']] = f['version']
            s.put('tasks', task)
    s.put('files', f)
    return {**f, 'check': {k: v for k, v in result.items() if k != 'text'}}

def create_word(pid, tid, name, title, sections):
    if not name.lower().endswith('.docx'):
        raise ValueError('输出文件名必须以 .docx 结尾')
    f = new_file(pid, name, tid)
    d = Document()
    d.add_heading(title, 0)
    for section in sections:
        if section.get('title'):
            d.add_heading(section['title'], 1)
        for line in section.get('body', '').split('\n'):
            d.add_paragraph(line)
    d.save(path_for(f))
    return finish(f)

def fill_slide(pres, slide, title, columns):
    # Only the selected slide is rebuilt; other slides retain their shapes.
    for shape in list(slide.shapes):
        shape._element.getparent().remove(shape._element)
    box = slide.shapes.add_textbox(Inches(.55), Inches(.4), pres.slide_width - Inches(1.1), Inches(.9))
    para = box.text_frame.paragraphs[0]
    para.text = title
    para.font.size = Pt(28)
    para.font.bold = True
    para.font.color.rgb = RGBColor.from_string('536B50')
    columns = columns or ['']
    count = max(1, min(3, len(columns)))
    width = (pres.slide_width - Inches(1.1)) / count
    for i, text in enumerate(columns[:3]):
        box = slide.shapes.add_textbox(Inches(.55) + int(width * i), Inches(1.55), int(width - Inches(.2)), pres.slide_height - Inches(1.9))
        tf = box.text_frame
        tf.word_wrap = True
        for j, line in enumerate(text.split('\n')):
            para = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            para.text = line
            para.font.size = Pt(19)
            para.space_after = Pt(12)

def version_files(files):
    """Also annotate older records without rewriting the database."""
    counts, latest, result = {}, {}, []
    for original in sorted(files, key=lambda f: f.get('created', '')):
        f = dict(original)
        if f['source'] == 'generated':
            key = (f.get('task'), f['type'])
            f.setdefault('version', counts.get(key, 0) + 1)
            f.setdefault('previous_version', latest.get(key))
            counts[key], latest[key] = f['version'], f['id']
        result.append(f)
    return result


def title_placeholder(slide):
    return next((ph for ph in slide.placeholders if ph.has_text_frame and ph.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)), None)


def text_placeholders(slide):
    allowed = (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE)
    return [ph for ph in slide.placeholders if ph.has_text_frame and ph.placeholder_format.type in allowed]


def template_info(pid, fid):
    f = record(pid, fid)
    if f['type'] != 'PPT':
        raise ValueError('模板必须是 PPTX 文件')
    p = Presentation(path_for(f))
    return {'file': fid, 'width': p.slide_width, 'height': p.slide_height,
            'layouts': [{'index': i, 'name': layout.name,
                         'title': title_placeholder(layout) is not None,
                         'content_slots': len(text_placeholders(layout))}
                        for i, layout in enumerate(layouts(p))],
            'note': '继承尺寸、母版、布局与占位符。示例页上的独立图片、文本框及装饰不会复制。'}


def layouts(p):
    return [layout for master in p.slide_masters for layout in master.slide_layouts]


def clear_template_slides(p):
    # Remove references as well as slide IDs: no orphan sections/custom shows or
    # retained internal links back into the example slides of the template.
    removed = {slide.part for slide in p.slides}
    for part in list(p.part.package.iter_parts()):
        for rel in list(part.rels.values()):
            if not rel.is_external and rel.target_part in removed:
                if hasattr(part, '_element'):
                    for node in list(part._element.iter()):
                        if any(k.endswith('}id') and v == rel.rId for k, v in node.attrib.items()):
                            parent = node.getparent()
                            if parent is not None:
                                parent.remove(node)
                part.drop_rel(rel.rId)
    for node in list(p._element.iter()):
        if node.tag.split('}')[-1] in ('sectionLst', 'custShowLst'):
            node.getparent().remove(node)
    for node in list(p.slides._sldIdLst):
        p.slides._sldIdLst.remove(node)


def put_text(shape, text):
    """Keep the placeholder paragraph/run style, inheriting unset font values."""
    tf = shape.text_frame
    base = tf.paragraphs[0]
    ppr = deepcopy(base._p.pPr) if base._p.pPr is not None else None
    rpr = deepcopy(base.runs[0]._r.rPr) if base.runs and base.runs[0]._r.rPr is not None else None
    tf.clear()
    for i, line in enumerate(text.split('\n')):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if ppr is not None:
            if para._p.pPr is not None:
                para._p.remove(para._p.pPr)
            para._p.insert(0, deepcopy(ppr))
        run = para.add_run()
        run.text = line
        if rpr is not None:
            run._r.insert(0, deepcopy(rpr))


def fill_template_slide(p, slide, title, columns):
    content = text_placeholders(slide)
    heading = slide.shapes.title
    if heading is None or not content:
        fill_slide(p, slide, title, columns)
        return '该布局缺少可用标题或正文占位符，仅继承尺寸、母版背景，正文使用基础布局；未复刻示例页设计。'
    put_text(heading, title)
    for ph in content:
        put_text(ph, '')
    if len(columns) > len(content):
        put_text(content[0], '\n\n'.join(columns))
        return '该布局正文占位符不足，多栏内容已合并到现有正文占位符。'
    for ph, text in zip(content, columns):
        put_text(ph, text)
    return None


def create_ppt(pid, tid, name, slides, template_file_id=None):
    if not name.lower().endswith('.pptx'):
        raise ValueError('输出文件名必须以 .pptx 结尾')
    if not 1 <= len(slides) <= 60:
        raise ValueError('页数须在 1～60 之间')
    f = new_file(pid, name, tid)
    if template_file_id:
        source = record(pid, template_file_id)
        template_info(pid, template_file_id)  # Validate project and file type.
        p = Presentation(path_for(source))
        preferred = [sl.slide_layout for sl in p.slides]
        clear_template_slides(p)
        f.update(template=template_file_id, template_mode='layout_placeholders', warnings=[])
    else:
        p = Presentation()
        p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    available = layouts(p)
    for index, item in enumerate(slides):
        columns = item.get('columns') or [item.get('body', '')]
        if template_file_id:
            requested = item.get('layout_index')
            if requested is not None:
                if not isinstance(requested, int) or not 0 <= requested < len(available):
                    raise ValueError('模板布局索引不存在，请先检查模板布局')
                layout = available[requested]
            else:
                # Prefer reusable layouts actually used in the supplied example.
                candidates = [l for l in available if title_placeholder(l) is not None and text_placeholders(l)]
                layout = min(candidates, key=lambda l: (abs(len(text_placeholders(l))-len(columns)), l not in preferred)) if candidates else available[0]
            sl = p.slides.add_slide(layout)
            warning = fill_template_slide(p, sl, item['title'], columns)
            if warning and warning not in f['warnings']:
                f['warnings'].append(warning)
        else:
            sl = p.slides.add_slide(p.slide_layouts[6])
            fill_slide(p, sl, item['title'], columns)
    if template_file_id:
        f['warnings'].append('使用模板母版与布局；不复制示例页上的独立装饰、图片或图表。')
    p.save(path_for(f))
    return finish(f)


def edit_word(pid, tid, fid, name, old, new):
    if not name.lower().endswith('.docx'):
        raise ValueError('输出文件名必须以 .docx 结尾')
    src = record(pid, fid)
    if src['type'] != 'Word' or not old:
        raise ValueError('请选择 Word 文件及非空查找文本')
    d = Document(path_for(src))
    paragraphs = list(d.paragraphs) + [p for t in d.tables for row in t.rows for c in row.cells for p in c.paragraphs]
    hits = 0
    for para in paragraphs:
        if old in para.text:
            hits += para.text.count(old)
            para.text = para.text.replace(old, new)
    if not hits:
        raise ValueError('没有找到指定文字')
    f = new_file(pid, name, tid)
    d.save(path_for(f))
    return {**finish(f), 'replacements': hits}

def inspect_ppt(pid, fid, pages=None):
    from .ppt_edit import inspect
    return inspect(pid, fid, pages)


def edit_ppt_elements(pid, tid, fid, name, changes, expected_texts=None, forbidden_texts=None):
    from .ppt_edit import edit
    return edit(pid, tid, fid, name, changes, expected_texts, forbidden_texts)


def edit_ppt(pid, tid, fid, name, page, title, columns):
    """Compatibility helper: update existing text elements, never rebuild a slide."""
    src = record(pid, fid)
    if src['type'] != 'PPT':
        raise ValueError('请选择 PPT 文件')
    p = Presentation(path_for(src))
    if not 1 <= page <= len(p.slides):
        raise ValueError('页码超出范围')
    slide = p.slides[page-1]
    heading = slide.shapes.title
    text_shapes = [sh for sh in slide.shapes if sh.has_text_frame and sh.text.strip()]
    if heading is None:
        heading = min(text_shapes, key=lambda sh: (sh.top, sh.left)) if text_shapes else None
    if heading is None:
        raise ValueError('该页没有可编辑标题，请先读取元素并按 ID 指定修改')
    bodies = [sh for sh in text_shapes if sh.shape_id != heading.shape_id]
    if columns and not bodies:
        raise ValueError('该页没有现有正文文本框，无法在保留布局的前提下修改正文')
    changes = [{'page': page, 'shape_id': heading.shape_id, 'text': title}]
    values = list(columns)
    if len(values) > len(bodies):
        values = ['\n\n'.join(values)]
    changes += [{'page': page, 'shape_id': sh.shape_id, 'text': text} for sh, text in zip(bodies, values)]
    return edit_ppt_elements(pid, tid, fid, name, changes)
