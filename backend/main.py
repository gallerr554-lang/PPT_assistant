import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from openai import AsyncOpenAI
from . import store as s, office, agent, ppt_preview

@asynccontextmanager
async def lifespan(app):
    for t in s.all_items('tasks'):
        if t.get('status') in ('running', 'waiting'):
            t['status'] = 'interrupted'
            s.put('tasks', t)
            agent.event(t['id'], 'error', '服务重启中断执行，已保存成果；可发送消息继续')
    yield
    jobs = list(agent.RUNNING.values())
    for job in jobs:
        job.cancel()
    if jobs:
        await asyncio.gather(*jobs, return_exceptions=True)

app = FastAPI(title='全息智能 · AI', lifespan=lifespan)

@app.middleware('http')
async def local_origin(request: Request, call_next):
    origin = request.headers.get('origin')
    if origin and urlparse(origin).netloc != request.headers.get('host'):
        return JSONResponse({'detail': '仅允许同源访问'}, status_code=403)
    host = request.url.hostname
    if host not in ('localhost', '127.0.0.1', '::1', 'testserver'):
        return JSONResponse({'detail': '本版本仅供本机使用'}, status_code=403)
    return await call_next(request)

@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse({'detail': str(exc)}, status_code=400)

def require(kind, id):
    item = s.get(kind, id)
    if not item:
        raise HTTPException(404, '记录不存在')
    return item

def public_task(t):
    return {k: v for k, v in t.items() if k != 'agent_state'}

def idle_project(pid):
    if any(t['project'] == pid and t['id'] in agent.RUNNING for t in s.all_items('tasks')):
        raise HTTPException(409, '项目中有任务正在执行，请先停止')

class Name(BaseModel):
    name: str = Field(min_length=1, max_length=80)
class TaskInput(BaseModel):
    project: str
    title: str = '新任务'
class ModelInput(BaseModel):
    provider: str = 'OpenAI 兼容'
    base: str
    name: str = Field(min_length=1, max_length=120)
    key: str = ''
    default: bool = False
    id: str | None = None
class MessageInput(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    model: str
    attachments: list[str] = []
class Settings(BaseModel):
    rounds: int = Field(ge=1, le=30)
    logs: bool = True
    defaultModel: str | None = None
class Approval(BaseModel):
    approved: bool

@app.get('/api/state')
def state():
    return {'projects': s.all_items('projects'), 'tasks': [public_task(t) for t in s.all_items('tasks')], 'files': office.version_files(s.all_items('files')), 'models': [s.public_model(m) for m in s.all_items('models')], 'settings': s.get('settings', 'global')}

@app.post('/api/projects')
def create_project(body: Name):
    return s.put('projects', {'id': s.uid(), 'name': body.name.strip()})
@app.patch('/api/projects/{pid}')
def rename_project(pid: str, body: Name):
    return s.put('projects', {**require('projects', pid), 'name': body.name.strip()})
@app.delete('/api/projects/{pid}')
def delete_project(pid: str, confirmed: bool = False):
    require('projects', pid)
    if not confirmed:
        raise HTTPException(409, '需要确认删除')
    if len(s.all_items('projects')) <= 1:
        raise ValueError('至少保留一个项目')
    idle_project(pid)
    shutil.rmtree(office.workspace(pid))
    for kind in ('tasks', 'files'):
        for item in s.all_items(kind):
            if item['project'] == pid:
                s.delete(kind, item['id'])
    s.delete('projects', pid)
    return {'deleted': True}
@app.post('/api/tasks')
def create_task(body: TaskInput):
    require('projects', body.project)
    return s.put('tasks', {'id': s.uid(), 'project': body.project, 'title': body.title, 'messages': [], 'events': [], 'status': 'idle'})
@app.patch('/api/tasks/{tid}')
def rename_task(tid: str, body: Name):
    return public_task(s.put('tasks', {**require('tasks', tid), 'title': body.name.strip()}))
@app.delete('/api/tasks/{tid}')
def delete_task(tid: str, confirmed: bool = False):
    require('tasks', tid)
    if not confirmed or tid in agent.RUNNING:
        raise HTTPException(409, '需要确认且任务必须已停止')
    s.delete('tasks', tid)
    return {'deleted': True}

@app.post('/api/projects/{pid}/files')
async def upload(pid: str, file: UploadFile = File(...)):
    office.workspace(pid)
    f = office.new_file(pid, file.filename or '', source='uploaded')
    path = office.path_for(f)
    try:
        size = 0
        with path.open('wb') as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > office.MAX_SIZE:
                    raise ValueError('文件超过 20 MB')
                out.write(chunk)
        return office.finish(f)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(400, '文件上传失败：' + str(exc)) from exc
    finally:
        await file.close()
@app.get('/api/projects/{pid}/files/{fid}/preview')
def preview(pid: str, fid: str):
    content = office.preview(pid, fid)
    if 'slides' in content:
        content.update(ppt_preview.metadata(pid, fid))
    return content

@app.get('/api/projects/{pid}/files/{fid}/render.pdf')
async def render_ppt(pid: str, fid: str):
    path = await ppt_preview.render(pid, fid)
    return FileResponse(path, media_type='application/pdf', headers={'Cache-Control': 'private, max-age=3600'})

@app.get('/api/projects/{pid}/files/{fid}/download')
def download(pid: str, fid: str):
    f = office.record(pid, fid)
    return FileResponse(office.path_for(f), filename=f['name'])
@app.delete('/api/projects/{pid}/files/{fid}')
def delete_file(pid: str, fid: str, confirmed: bool = False):
    if not confirmed:
        raise HTTPException(409, '需要确认删除')
    idle_project(pid)
    f = office.record(pid, fid)
    office.path_for(f).unlink(missing_ok=True)
    s.delete('files', fid)
    return {'deleted': True}

def model_values(body, old=None):
    url = urlparse(body.base)
    if url.scheme not in ('http', 'https') or not url.netloc or url.username or url.password:
        raise ValueError('请填写有效的 HTTP(S) API Base URL')
    secret = s.CIPHER.encrypt(body.key.encode()).decode() if body.key else (old or {}).get('secret', '')
    return {'id': (old or {}).get('id') or s.uid(), 'provider': body.provider, 'base': body.base.rstrip('/'), 'name': body.name, 'secret': secret, 'default': body.default}
@app.post('/api/models')
def save_model(body: ModelInput):
    old = require('models', body.id) if body.id else None
    m = model_values(body, old)
    if not s.all_items('models'):
        m['default'] = True
    if m['default']:
        for other in s.all_items('models'):
            s.put('models', {**other, 'default': False})
    return s.public_model(s.put('models', m))
@app.post('/api/models/test')
async def test_model(body: ModelInput):
    m = model_values(body, require('models', body.id) if body.id else None)
    key = s.CIPHER.decrypt(m['secret'].encode()).decode() if m['secret'] else 'not-required'
    try:
        async with AsyncOpenAI(base_url=m['base'], api_key=key, timeout=30, max_retries=0) as client:
            result = await client.chat.completions.create(model=m['name'], messages=[{'role': 'user', 'content': 'Call connection_check now.'}], tools=[{'type': 'function', 'function': {'name': 'connection_check', 'description': 'Connection check', 'parameters': {'type': 'object', 'properties': {}}}}], tool_choice={'type': 'function', 'function': {'name': 'connection_check'}})
        calls = result.choices[0].message.tool_calls
        return {'connected': True, 'toolCalling': any(c.function.name == 'connection_check' for c in calls or [])}
    except Exception as exc:
        detail = str(exc).replace(key, '***')
        raise HTTPException(400, '连接或工具调用测试失败：' + detail[:1000]) from exc
@app.delete('/api/models/{mid}')
def delete_model(mid: str):
    require('models', mid)
    s.delete('models', mid)
    models = s.all_items('models')
    if models and not any(m['default'] for m in models):
        s.put('models', {**models[0], 'default': True})
    return {'deleted': True}
@app.put('/api/settings')
def settings(body: Settings):
    if body.defaultModel:
        require('models', body.defaultModel)
        for m in s.all_items('models'):
            s.put('models', {**m, 'default': m['id'] == body.defaultModel})
    return s.put('settings', {'id': 'global', **body.model_dump()})

@app.post('/api/tasks/{tid}/messages')
async def message(tid: str, body: MessageInput):
    t = require('tasks', tid)
    if tid in agent.RUNNING:
        raise HTTPException(409, '当前任务正在执行')
    idle_project(t['project'])
    m = require('models', body.model)
    files = [office.record(t['project'], id) for id in dict.fromkeys(body.attachments)]
    if sum(f['type'] == 'PPT' for f in files) > 3:
        raise ValueError('一次任务最多关联 3 份 PPTX 参考文件，请选择主要及辅助参考')
    if not t['messages'] and t['title'] == '新任务':
        t['title'] = body.text[:22]
    t['active_round'] = sum(m['role'] == 'user' for m in t['messages']) + 1
    t['messages'].append({'role': 'user', 'text': body.text, 'attachments': [f['name'] for f in files], 'round': t['active_round']})
    t['status'] = 'running'
    t['execution_id'] = s.uid()
    t['messages'][-1]['execution_id'] = t['execution_id']
    s.put('tasks', t)
    agent.event(tid, 'queued', '正在处理任务', state='running')
    agent.RUNNING[tid] = asyncio.create_task(agent.run(tid, body.text, m, body.attachments))
    return {'started': True, 'task': public_task(s.get('tasks', tid))}
@app.post('/api/tasks/{tid}/stop')
async def stop(tid: str):
    require('tasks', tid)
    job = agent.RUNNING.get(tid)
    execution_id = s.get('tasks', tid).get('execution_id')
    if job:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        # A task cancelled before its coroutine starts never reaches run.finally.
        if agent.RUNNING.get(tid) is job:
            agent.RUNNING.pop(tid, None)
        current = s.get('tasks', tid)
        if current.get('execution_id') == execution_id and current['status'] in ('running', 'waiting'):
            agent.event(tid, 'stopped', '任务已停止，已生成成果保留', state='stopped')
    return {'stopped': True}
@app.post('/api/approvals/{aid}')
async def approval(aid: str, body: Approval):
    item = agent.APPROVALS.get(aid)
    if not item or item[1].done():
        raise HTTPException(404, '审批已过期')
    item[1].set_result(body.approved)
    agent.event(item[0], 'approval_result', '已批准' if body.approved else '已拒绝', approval=aid)
    return {'accepted': True}
@app.get('/api/tasks/{tid}/events')
async def events(tid: str, request: Request):
    require('tasks', tid)
    async def stream():
        signal = asyncio.Event()
        agent.LISTENERS.setdefault(tid, set()).add(signal)
        try:
            task = s.get('tasks', tid)
            cursor = task.get('event_seq', 0)
            yield 'data: ' + json.dumps(public_task(task), ensure_ascii=False) + '\n\n'
            if tid not in agent.RUNNING and task['status'] not in ('running', 'waiting'):
                return
            while not await request.is_disconnected():
                signal.clear()
                task = s.get('tasks', tid)
                if not task:
                    return
                for e in task.get('events', []):
                    if e.get('seq', 0) <= cursor:
                        continue
                    envelope = {'task_id': tid, 'event': e}
                    if e['kind'] in ('done', 'error', 'stopped'):
                        envelope['task'] = public_task(task)
                    yield 'id: ' + str(e['seq']) + '\ndata: ' + json.dumps(envelope, ensure_ascii=False) + '\n\n'
                    cursor = e['seq']
                if tid not in agent.RUNNING and task['status'] not in ('running', 'waiting'):
                    return
                try:
                    await asyncio.wait_for(signal.wait(), 15)
                except asyncio.TimeoutError:
                    yield ': keepalive\n\n'
        finally:
            agent.LISTENERS.get(tid, set()).discard(signal)
            if not agent.LISTENERS.get(tid):
                agent.LISTENERS.pop(tid, None)
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

app.mount('/', StaticFiles(directory=Path(__file__).resolve().parents[1] / 'frontend', html=True), name='frontend')
