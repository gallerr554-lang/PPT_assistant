"""Offline integration: real ReActAgent + scripted OpenAI transport, real Office files.
The scripted model is test-only; production never substitutes model results.
"""
import asyncio
import io
import json
import os
import tempfile
import time
from pathlib import Path
os.environ['OFFICE_DATA_DIR'] = tempfile.mkdtemp(prefix='office-test-')
import httpx
from fastapi.testclient import TestClient
from docx import Document
from pptx import Presentation
from backend import store as s, office, agent
from backend.main import app


def test_full_workflow(monkeypatch):
    with TestClient(app) as c:
        pid = c.get('/api/state').json()['projects'][0]['id']
        other = c.post('/api/projects', json={'name': '隔离项目'}).json()['id']
        m = c.post('/api/models', json={'base': 'http://model.test/v1', 'name': 'test-model', 'key': 'private-test-key'}).json()
        assert m['hasKey'] and 'secret' not in m and 'key' not in m
        assert 'private-test-key' not in c.get('/api/state').text
        assert 'private-test-key' not in (s.ROOT / 'office.db').read_bytes().decode(errors='ignore')
        d = Document()
        d.add_heading('项目方案', 0)
        d.add_paragraph('建设目标：提升效率。主要功能：文件管理与文档生成。')
        data = io.BytesIO()
        d.save(data)
        uploaded = c.post(f'/api/projects/{pid}/files', files={'file': ('方案.docx', data.getvalue())}).json()
        assert uploaded['id']
        assert c.get(f"/api/projects/{other}/files/{uploaded['id']}/preview").status_code == 400
        assert c.post(f'/api/projects/{pid}/files', files={'file': ('bad.docx', b'invalid')}).status_code == 400
        assert c.post(f'/api/projects/{pid}/files', files={'file': ('old.ppt', b'invalid')}).status_code == 400
        tid = c.post('/api/tasks', json={'project': pid}).json()['id']
        slides = [{'title': f'章节 {i+1}', 'body': f'方案要点 {i+1}'} for i in range(6)]
        commands = [
            ('plan', {'steps': ['读取方案', '生成 Word', '生成六页 PPT']}),
            ('read_document', {'file_id': uploaded['id']}),
            ('create_word', {'name': '整理.docx', 'title': '项目建设方案', 'sections': [{'title': '建设目标', 'body': '提升效率'}, {'title': '主要功能', 'body': '文件管理与文档生成'}]}),
            ('create_ppt', {'name': '汇报.pptx', 'slides': slides}),
        ]
        calls = []
        def transport(req):
            body = json.loads(req.content)
            calls.append(body)
            # Framework includes prior tool outputs in the next request.
            n = len(calls) - 1
            if n < len(commands):
                name, args = commands[n]
                message = {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call'+str(n), 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}}]}
                reason = 'tool_calls'
            else:
                message = {'role': 'assistant', 'content': '已读取方案并生成 Word 和六页 PPT。'}
                reason = 'stop'
            return httpx.Response(200, json={'id': 'test', 'object': 'chat.completion', 'created': 0, 'model': 'test-model', 'choices': [{'index': 0, 'message': message, 'finish_reason': reason}], 'usage': {'prompt_tokens': 10, 'completion_tokens': 10, 'total_tokens': 20}})
        from agentscope.model import OpenAIChatModel
        monkeypatch.setattr(agent, 'model_for', lambda cfg: OpenAIChatModel(model_name=cfg['name'], api_key='test', stream=False, client_kwargs={'base_url': cfg['base'], 'http_client': httpx.AsyncClient(transport=httpx.MockTransport(transport))}))
        def execute(text, attachments=[]):
            r = c.post(f'/api/tasks/{tid}/messages', json={'text': text, 'model': m['id'], 'attachments': attachments})
            assert r.status_code == 200, r.text
            with c.stream('GET', f'/api/tasks/{tid}/events') as stream:
                events = list(stream.iter_lines())
            t = next(t for t in c.get('/api/state').json()['tasks'] if t['id'] == tid)
            assert t['status'] == 'completed', t
            return t
        t = execute('基于方案生成 Word 和六页 PPT', [uploaded['id']])
        files = c.get('/api/state').json()['files']
        generated = [f for f in files if f['source'] == 'generated']
        assert len(generated) == 2, t
        ppt = next(f for f in generated if f['type'] == 'PPT')
        assert len(Presentation(office.path_for(ppt)).slides) == 6
        word = next(f for f in generated if f['type'] == 'Word')
        assert '提升效率' in office.validate(office.path_for(word))['text']
        assert c.get(f"/api/projects/{pid}/files/{ppt['id']}/download").content[:2] == b'PK'
        # Continuation loads AgentScope state and modifies only page 3.
        commands[:] = [('edit_ppt', {'file_id': ppt['id'], 'name': '汇报-修改.pptx', 'page': 3, 'title': '更新第三页', 'columns': ['第一栏', '第二栏', '第三栏']})]
        calls.clear()
        t = execute('第三页改成三栏')
        assert any('基于方案' in json.dumps(x, ensure_ascii=False) for x in calls[0]['messages'])
        revised = next(f for f in c.get('/api/state').json()['files'] if f['name'] == '汇报-修改.pptx')
        preview = office.preview(pid, revised['id'])['slides']
        assert preview[2]['title'] == '更新第三页'
        assert preview[1]['title'] == '章节 2' and preview[3]['title'] == '章节 4'
        assert office.path_for(ppt).exists()
        commands[:] = [('edit_word', {'file_id': word['id'], 'name': '整理-修改.docx', 'old': '提升效率', 'new': '提升办公效率'})]
        calls.clear()
        execute('把提升效率改为提升办公效率')
        revised_word = next(f for f in c.get('/api/state').json()['files'] if f['name'] == '整理-修改.docx')
        assert '提升办公效率' in office.validate(office.path_for(revised_word))['text']
        assert c.delete(f"/api/projects/{pid}/files/{uploaded['id']}").status_code == 409
        assert c.delete(f"/api/projects/{pid}/files/{uploaded['id']}?confirmed=true").status_code == 200
        assert c.post('/api/projects', json={'name': '恶意跨域'}, headers={'Origin': 'http://evil.test'}).status_code == 403
        # Exercise the real delete tool, HTTP approval and AgentScope continuation.
        for approved in (False, True):
            commands[:] = [('delete_file', {'file_id': revised_word['id']})]
            calls.clear()
            r = c.post(f'/api/tasks/{tid}/messages', json={'text': '删除修改后的 Word', 'model': m['id']})
            assert r.status_code == 200
            pending = None
            for _ in range(100):
                snapshot = next(t for t in c.get('/api/state').json()['tasks'] if t['id'] == tid)
                if snapshot['status'] == 'waiting':
                    pending = next(e for e in reversed(snapshot['events']) if e['kind'] == 'approval')
                    break
                time.sleep(.02)
            assert pending, snapshot
            assert office.path_for(revised_word).exists()
            result = c.post('/api/approvals/' + pending['approval'], json={'approved': approved})
            assert result.status_code == 200, result.text
            with c.stream('GET', f'/api/tasks/{tid}/events') as stream:
                list(stream.iter_lines())
            assert office.path_for(revised_word).exists() is (not approved)


def test_approval_deny_and_allow():
    async def scenario():
        pid = s.all_items('projects')[0]['id']
        tid = s.uid()
        s.put('tasks', {'id': tid, 'project': pid, 'messages': [], 'events': [], 'status': 'running'})
        job = asyncio.create_task(agent.approve(tid, '删除文档'))
        await asyncio.sleep(.01)
        aid, (owner, future) = next(iter(agent.APPROVALS.items()))
        assert owner == tid and not job.done()
        future.set_result(False)
        assert await job is False
        assert aid not in agent.APPROVALS
        job = asyncio.create_task(agent.approve(tid, '删除文档'))
        await asyncio.sleep(.01)
        next(iter(agent.APPROVALS.values()))[1].set_result(True)
        assert await job is True
    asyncio.run(scenario())



def test_reference_edit_and_local_revision(monkeypatch):
    import zipfile
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.chart.data import ChartData
    from agentscope.model import OpenAIChatModel
    import pytest
    from backend import ppt_preview
    with TestClient(app) as c:
        pid=c.post('/api/projects',json={'name':'示例编辑'}).json()['id']
        mid=c.post('/api/models',json={'name':'test','base':'http://model.test/v1'}).json()['id']
        p=Presentation();p.slide_width,p.slide_height=Inches(12),Inches(7)
        ids=[]
        for index in range(3):
            sl=p.slides.add_slide(p.slide_layouts[6]);sl.background.fill.solid();sl.background.fill.fore_color.rgb=RGBColor.from_string('E9EEF4')
            title=sl.shapes.add_textbox(Inches(.5),Inches(.3),Inches(10),Inches(.9));title.text=f'旧产品介绍 {index+1}'
            card=sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,Inches(.6),Inches(1.6),Inches(4.5),Inches(3))
            card.fill.solid();card.fill.fore_color.rgb=RGBColor.from_string('123456')
            para=card.text_frame.paragraphs[0]
            first=para.add_run();first.text='旧产';first.font.name='Arial';first.font.size=Pt(22);first.font.bold=True
            second=para.add_run();second.text='品支持数据查询';second.font.size=Pt(18);second.font.color.rgb=RGBColor.from_string('F1C232')
            deco=sl.shapes.add_shape(MSO_SHAPE.OVAL,Inches(10),Inches(5),Inches(.8),Inches(.8));deco.fill.solid();deco.fill.fore_color.rgb=RGBColor.from_string('FF0000')
            ids.append((title.shape_id,card.shape_id,deco.shape_id))
        chart_data=ChartData();chart_data.categories=['A','B'];chart_data.add_series('测试',[1,2])
        chart=p.slides[1].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(6),Inches(2),Inches(4),Inches(3),chart_data)
        data=io.BytesIO();p.save(data)
        # Two uploaded references; Agent deliberately selects the second as the editing base.
        aux=c.post(f'/api/projects/{pid}/files',files={'file':('辅助示例.pptx',data.getvalue())}).json()
        source=c.post(f'/api/projects/{pid}/files',files={'file':('产品示例.pptx',data.getvalue())}).json()
        original=office.path_for(source).read_bytes()
        tid=c.post('/api/tasks',json={'project':pid}).json()['id']
        commands=[('inspect_ppt',{'file_id':aux['id'],'pages':[1]}),('inspect_ppt',{'file_id':source['id']}),('edit_ppt_elements',{'file_id':source['id'],'name':'新产品介绍.pptx','changes':[
            {'page':1,'shape_id':ids[0][0],'text':'新产品介绍'},
            {'page':1,'shape_id':ids[0][1],'find':'旧产品','replace':'新产品','x':.7}],
            'expected_texts':['新产品支持数据查询']})]
        calls=[]
        def transport(req):
            body=json.loads(req.content);calls.append(body);n=len(calls)-1
            if n<len(commands):
                name,args=commands[n]
                message={'role':'assistant','content':None,'tool_calls':[{'id':str(n),'type':'function','function':{'name':name,'arguments':json.dumps(args,ensure_ascii=False)}}]}
            else:message={'role':'assistant','content':'已按选定文件完成修改，其他页面保留。'}
            return httpx.Response(200,json={'id':'test','object':'chat.completion','created':0,'model':'test','choices':[{'index':0,'message':message,'finish_reason':'tool_calls' if n<len(commands) else 'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}})
        monkeypatch.setattr(agent,'model_for',lambda cfg:OpenAIChatModel(model_name=cfg['name'],api_key='test',stream=False,client_kwargs={'base_url':cfg['base'],'http_client':httpx.AsyncClient(transport=httpx.MockTransport(transport))}))
        def execute(text,attached):
            result=c.post(f'/api/tasks/{tid}/messages',json={'text':text,'model':mid,'attachments':attached});assert result.status_code==200,result.text
            with c.stream('GET',f'/api/tasks/{tid}/events') as stream:list(stream.iter_lines())
            snapshot=next(t for t in c.get('/api/state').json()['tasks'] if t['id']==tid)
            assert snapshot['status']=='completed',snapshot
            return snapshot
        snapshot=execute('以产品示例为基础，辅助示例作参考，只替换第一页产品介绍并保留卡片样式',[aux['id'],source['id']])
        tools={t['function']['name'] for t in calls[0]['tools']}
        assert 'inspect_ppt' in tools and 'edit_ppt_elements' in tools and 'create_ppt' in tools
        assert 'inspect_ppt_template' not in tools
        files=[f for f in c.get('/api/state').json()['files'] if f.get('task')==tid]
        assert len(files)==1,snapshot
        first=files[0];out=Presentation(office.path_for(first))
        assert first['parent']==source['id']
        assert first['edit_check']['target_text_verified']
        assert first['edit_check']['old_content_remaining'] # Other pages intentionally unchanged.
        assert (out.slide_width,out.slide_height)==(p.slide_width,p.slide_height)
        target=out.slides[0].shapes[1]
        assert target.text=='新产品支持数据查询'
        assert target.fill.fore_color.rgb==RGBColor.from_string('123456')
        assert target.left==Inches(.7)
        assert target.text_frame.paragraphs[0].runs[0].font.bold is True
        assert target.text_frame.paragraphs[0].runs[0].font.name=='Arial'
        assert target.text_frame.paragraphs[0].runs[1].font.color.rgb==RGBColor.from_string('F1C232')
        with zipfile.ZipFile(io.BytesIO(original)) as before,zipfile.ZipFile(office.path_for(first)) as after:
            assert set(before.namelist())==set(after.namelist())
            changed=[name for name in before.namelist() if before.read(name)!=after.read(name)]
            assert changed==['ppt/slides/slide1.xml']
        assert office.path_for(source).read_bytes()==original
        inspected=office.inspect_ppt(pid,first['id'],[1,2])
        assert inspected['slides'][0]['shapes'][1]['shape_id']==ids[0][1]
        assert inspected['slides'][0]['shapes'][1]['fill']['rgb']=='123456'
        unsupported=next(sh for sh in inspected['slides'][1]['shapes'] if sh['shape_id']==chart.shape_id)
        assert unsupported['editable'] is False
        commands[:]=[('inspect_ppt',{'file_id':first['id'],'pages':[3]}),('edit_ppt_elements',{'file_id':first['id'],'name':'新产品介绍-修订.pptx','changes':[{'page':3,'shape_id':ids[2][1],'text':'新版功能：数据查询与审计'}],'expected_texts':['新版功能：数据查询与审计']})];calls.clear()
        execute('只修改第三页功能介绍，其他页面保持不变',[first['id']])
        files=[f for f in c.get('/api/state').json()['files'] if f.get('task')==tid]
        revised=files[-1]
        assert revised['version']==2 and revised['parent']==first['id'] and revised['previous_version']==first['id']
        with zipfile.ZipFile(office.path_for(first)) as before,zipfile.ZipFile(office.path_for(revised)) as after:
            assert [name for name in before.namelist() if before.read(name)!=after.read(name)]==['ppt/slides/slide3.xml']
        assert Presentation(office.path_for(revised)).slides[2].shapes[1].text=='新版功能：数据查询与审计'
        preview1=c.get(f"/api/projects/{pid}/files/{first['id']}/preview").json()
        preview2=c.get(f"/api/projects/{pid}/files/{revised['id']}/preview").json()
        assert preview1['slides'][2]['body']!=preview2['slides'][2]['body']
        assert c.get(f"/api/projects/{pid}/files/{revised['id']}/download").content[:2]==b'PK'
        before_count=len(s.all_items('files'))
        for changes in ([{'page':2,'shape_id':chart.shape_id,'text':'不能伪造修改图表'}],
                        [{'page':1,'shape_id':ids[0][1],'text':'很长的产品功能说明'*500}],
                        [{'page':1,'shape_id':ids[0][1],'x':11}],
                        [{'page':1,'shape_id':999,'text':'未知元素'}]):
            with pytest.raises(ValueError):office.edit_ppt_elements(pid,tid,first['id'],'失败.pptx',changes)
        with pytest.raises(ValueError,match='旧内容'):
            office.edit_ppt_elements(pid,tid,first['id'],'残留检查.pptx',[{'page':1,'shape_id':ids[0][0],'text':'新标题'}],forbidden_texts=['旧产品'])
        assert len(s.all_items('files'))==before_count
        assert office.path_for(source).read_bytes()==original
        # 1–3 attached references supported; a fourth is rejected before starting.
        refs=[aux['id'],source['id']]
        for name in ('第三参考.pptx','第四参考.pptx'):
            refs.append(c.post(f'/api/projects/{pid}/files',files={'file':(name,data.getvalue())}).json()['id'])
        result=c.post(f'/api/tasks/{tid}/messages',json={'text':'检查参考','model':mid,'attachments':refs})
        assert result.status_code==400 and '3' in result.text
        # No renderer is configured in the offline test: report fallback instead of a fake render.
        monkeypatch.delenv('OFFICE_PPT_RENDER_SCRIPT',raising=False);ppt_preview.capability.cache_clear()
        assert 'render_unavailable' in c.get(f"/api/projects/{pid}/files/{first['id']}/preview").json()
        assert c.get(f"/api/projects/{pid}/files/{first['id']}/render.pdf").status_code==400


def test_ppt_edit_guards_and_repeated_runs():
    import pytest
    from pptx.util import Inches, Pt
    from pptx.enum.shapes import MSO_SHAPE
    pid=s.all_items('projects')[0]['id'];p=Presentation()
    p.slide_width,p.slide_height=Inches(12),Inches(7)
    sl=p.slides.add_slide(p.slide_layouts[6])
    a=sl.shapes.add_textbox(Inches(.5),Inches(.5),Inches(4),Inches(2))
    para=a.text_frame.paragraphs[0]
    for text,bold in [('旧',True),('产品 + 旧产',False),('品',True)]:
        run=para.add_run();run.text=text;run.font.bold=bold;run.font.size=Pt(18)
    b=sl.shapes.add_textbox(Inches(7),Inches(.5),Inches(4),Inches(2));b.text='不应重叠'
    group=sl.shapes.add_group_shape();child=group.shapes.add_textbox(Inches(2),Inches(4),Inches(3),Inches(1));child.text='组合文字'
    hidden=p.slides.add_slide(p.slide_layouts[6]);hidden._element.set('show','0')
    tail=p.slides.add_slide(p.slide_layouts[6]);tail.shapes.add_textbox(0,0,Inches(2),Inches(1)).text='可见尾页'
    f=office.new_file(pid,'重复文字.pptx',source='uploaded');p.save(office.path_for(f));office.finish(f)
    info=office.inspect_ppt(pid,f['id'])
    assert next(shape for shape in info['slides'][0]['shapes'] if shape['shape_id']==child.shape_id)['editable'] is False
    preview=office.preview(pid,f['id'])
    assert preview['slides'][1]['hidden'] is True and preview['slides'][1]['render_page'] is None
    assert preview['slides'][2]['render_page']==2
    out=office.edit_ppt_elements(pid,'guard-test',f['id'],'替换.pptx',[{'page':1,'shape_id':a.shape_id,'find':'旧产品','replace':'新产品'}],forbidden_texts=['旧产品'])
    target=Presentation(office.path_for(out)).slides[0].shapes[0]
    assert target.text=='新产品 + 新产品'
    assert [r.font.bold for r in target.text_frame.paragraphs[0].runs]==[True,False,True]
    for change,match in [({'page':1,'shape_id':child.shape_id,'text':'不能改组合'},'不支持'),
                         ({'page':1,'shape_id':a.shape_id,'x':7},'重叠'),
                         ({'page':1,'shape_id':a.shape_id,'height':.1},'空间|溢出'),
                         ({'page':1,'shape_id':a.shape_id,'text':a.text},'未改变')]:
        with pytest.raises(ValueError,match=match):office.edit_ppt_elements(pid,'guard-test',f['id'],'无成果.pptx',[change])


def test_live_progress_sse_and_terminal_states(monkeypatch):
    """Real AgentScope/tool execution, gated test transport to inspect in-flight SSE."""
    from backend.main import message, events, stop, MessageInput
    from agentscope.model import OpenAIChatModel
    import threading
    async def scenario():
        pid=s.uid();s.put('projects',{'id':pid,'name':'实时事件验证'})
        refs=[office.create_ppt(pid,None,f'参考{i+1}.pptx',[{'title':f'材料{i+1}','body':'功能：文档处理'}]) for i in range(2)]
        model=s.put('models',{'id':s.uid(),'name':'gated','base':'http://test/v1','secret':''})
        tid=s.uid();s.put('tasks',{'id':tid,'project':pid,'title':'新任务','messages':[],'events':[],'status':'idle'})
        gates=[asyncio.Event() for _ in range(4)];requests=asyncio.Queue();counter=0
        tool_enter=threading.Event();tool_release=threading.Event()
        inspect_original=office.inspect_ppt
        def inspect_gated(*args):
            if not tool_enter.is_set():
                tool_enter.set()
                if not tool_release.wait(5):raise RuntimeError('test tool barrier timed out')
            return inspect_original(*args)
        monkeypatch.setattr(office,'inspect_ppt',inspect_gated)
        commands=[('inspect_ppt',{'file_id':refs[0]['id']}),('inspect_ppt',{'file_id':refs[1]['id']}),('create_ppt',{'name':'真实成果.pptx','slides':[{'title':'汇报','body':'功能总结'}]})]
        async def transport(req):
            nonlocal counter
            n=counter;counter+=1;await requests.put(n);await gates[n].wait()
            if n<len(commands):
                name,args=commands[n];msg={'role':'assistant','content':None,'tool_calls':[{'id':'native-'+str(n),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
            else:msg={'role':'assistant','content':'已生成成果'}
            return httpx.Response(200,json={'id':'response','object':'chat.completion','created':0,'model':'test','choices':[{'index':0,'message':msg,'finish_reason':'tool_calls' if n<len(commands) else 'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}})
        monkeypatch.setattr(agent,'model_for',lambda cfg:OpenAIChatModel(model_name='gated',api_key='test',stream=False,client_kwargs={'base_url':cfg['base'],'http_client':httpx.AsyncClient(transport=httpx.MockTransport(transport))}))
        class Request:
            async def is_disconnected(self):return False
        accepted=await message(tid,MessageInput(text='读取两份参考并生成 PPT',model=model['id'],attachments=[r['id'] for r in refs]))
        assert accepted['task']['activity']['text']=='正在处理任务'
        response=await events(tid,Request());stream=response.body_iterator
        initial=json.loads((await anext(stream)).split('data: ',1)[1])
        assert initial['status']=='running'
        delivered=[]
        async def until(predicate):
            for _ in range(50):
                chunk=await asyncio.wait_for(anext(stream),3)
                if 'data: ' not in chunk:continue
                envelope=json.loads(chunk.split('data: ',1)[1]);delivered.append(envelope)
                if predicate(envelope):return envelope
            raise AssertionError('missing expected SSE event')
        assert await asyncio.wait_for(requests.get(),2)==0
        await until(lambda e:e['event']['kind']=='model_start')
        assert s.get('tasks',tid)['activity']['phase']=='model'
        gates[0].set()
        started=await until(lambda e:e['event']['kind']=='tool')
        assert started['event']['resource_name']=='参考1.pptx'
        assert started['event']['call_id']=='native-0'
        assert s.get('tasks',tid)['activity']['phase']=='tool'
        tool_release.set()
        await until(lambda e:e['event']['kind']=='tool_done')
        model_again=await until(lambda e:e['event']['kind']=='model_start')
        assert model_again['event']['activity']['phase']=='model'
        assert s.get('tasks',tid)['activity']['phase']=='model'
        assert await requests.get()==1;gates[1].set()
        second=await until(lambda e:e['event']['kind']=='tool')
        assert second['event']['resource_name']=='参考2.pptx'
        await until(lambda e:e['event']['kind']=='model_start');assert await requests.get()==2;gates[2].set()
        await until(lambda e:e['event']['kind']=='artifact')
        await until(lambda e:e['event']['kind']=='model_start');assert await requests.get()==3;gates[3].set()
        terminal=await until(lambda e:e['event']['kind']=='done')
        assert terminal['task']['status']=='completed' and terminal['task']['activity']['phase']=='completed'
        seqs=[e['event']['seq'] for e in delivered];assert seqs==sorted(set(seqs))
        assert not agent.LISTENERS.get(tid) or len(agent.LISTENERS[tid])==1
        await stream.aclose();assert tid not in agent.LISTENERS
        artifact=next(f for f in s.all_items('files') if f.get('task')==tid)
        assert office.validate(office.path_for(artifact))['pages']==1
        # New execution stops while its real model await is pending; old artifacts survive.
        counter=0;gates[0].clear()
        accepted2=await message(tid,MessageInput(text='继续修改',model=model['id']))
        assert accepted2['task']['execution_id']!=accepted['task']['execution_id']
        await requests.get();await stop(tid)
        stopped=s.get('tasks',tid)
        assert stopped['status']=='stopped' and stopped['activity']['phase']=='stopped'
        assert stopped['events'][-1]['kind']=='stopped'
        assert office.path_for(artifact).exists()
        async def failing(req):raise RuntimeError('upstream failure')
        monkeypatch.setattr(agent,'model_for',lambda cfg:OpenAIChatModel(model_name='test',api_key='test',stream=False,client_kwargs={'base_url':cfg['base'],'http_client':httpx.AsyncClient(transport=httpx.MockTransport(failing)),'max_retries':0}))
        await message(tid,MessageInput(text='验证失败',model=model['id']))
        await agent.RUNNING[tid]
        failed=s.get('tasks',tid)
        assert failed['status']=='error' and failed['activity']['phase']=='error'
        assert failed['events'][-1]['kind']=='error'
        # Cancel immediately after acceptance, before AgentScope even starts.
        await message(tid,MessageInput(text='立即停止',model=model['id']))
        await stop(tid)
        assert s.get('tasks',tid)['status']=='stopped'
        assert s.get('tasks',tid)['activity']['phase']=='stopped'
        assert tid not in agent.RUNNING
    asyncio.run(scenario())
