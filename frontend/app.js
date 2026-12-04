'use strict';
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),icon=n=>`<svg aria-hidden="true"><use href="#i-${n}"/></svg>`,uid=()=>Date.now().toString(36)+Math.random().toString(36).slice(2,7);
function task(){return state.tasks.find(t=>t.id===current)}function project(){return state.projects.find(p=>p.id===state.project)}function file(id){return state.files.find(f=>f.id===id)}
function toast(t){$('toast').textContent=t;$('toast').classList.remove('hidden');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').classList.add('hidden'),3300)}
function row(t){return `<div class="nav-row ${t.id===current?'active':''}" role="button" tabindex="0" onclick="switchTask('${t.id}')" onkeydown="if(event.target===this&&event.key==='Enter')switchTask('${t.id}')">${icon('chat')}<span class="name">${esc(t.title)}</span><button class="icon-btn row-menu" title="任务操作" onclick="event.stopPropagation();taskMenu(event,'${t.id}')">${icon('more')}</button></div>`;}
function renderSidebar(){$('projects').innerHTML=state.projects.map(p=>{const ts=state.tasks.filter(t=>t.project===p.id),expanded=state.expandedProjects.includes(p.id);return `<div class="nav-row ${p.id===state.project?'active':''}" role="button" tabindex="0" onclick="switchProject('${p.id}')" onkeydown="if(event.target===this&&event.key==='Enter')switchProject('${p.id}')"><button class="project-expand ${expanded?'expanded':''}" title="${expanded?'收起':'展开'}历史任务" aria-expanded="${expanded}" aria-controls="history-${p.id}" onclick="event.stopPropagation();toggleProject('${p.id}')">${icon('chevron')}</button>${icon('folder')}<span class="name">${esc(p.name)}</span><span class="project-count">${ts.length}</span><button class="icon-btn row-menu" title="项目操作" onclick="event.stopPropagation();projectMenu(event,'${p.id}')">${icon('more')}</button></div><div id="history-${p.id}" class="project-children ${expanded?'':'hidden'}">${ts.map(row).join('')||'<div class="project-empty">暂无历史任务</div>'}</div>`;}).join('');$('userName').textContent=state.user.name;$('userAvatar').textContent=Array.from(state.user.name)[0]||'办';}
function toggleProject(id){state.expandedProjects=state.expandedProjects.includes(id)?state.expandedProjects.filter(x=>x!==id):[...state.expandedProjects,id];save();renderSidebar();}
function expandProject(id){if(!state.expandedProjects.includes(id))state.expandedProjects.push(id);}
function rememberDraft(){const t=task();if(t){t.draft=$('prompt').value;t.draftFiles=[...attached];}}
function restoreDraft(){const t=task();$('prompt').value=t?.draft||'';attached=(t?.draftFiles||[]).filter(id=>file(id)?.project===state.project);}
function userMenu(e){e.stopPropagation();const rect=$('userButton').getBoundingClientRect();menuAt({clientX:rect.left,clientY:rect.top-87},`<button onclick="editUser()">个人信息</button><button onclick="openSettings()">偏好设置</button>`);}
function editUser(){textForm('个人信息',state.user.name,v=>{state.user.name=v;save();renderSidebar();toast('用户信息已更新');});}
function render(){renderSidebar();renderModels();$('crumbProject').textContent=project()?.name||'项目';$('crumbTask').textContent=task()?.title||'新任务';$('contextProject').textContent=project()?.name||'日常办公';$('fileCount').textContent=state.files.filter(f=>f.project===state.project).length;renderAttachments();renderMessages();if(drawerMode)renderDrawer();}
function switchTask(id){const t=state.tasks.find(t=>t.id===id);if(!t)return;rememberDraft();current=id;state.project=t.project;expandProject(t.project);restoreDraft();if(drawerMode==='preview'&&file(previewId)?.project!==state.project)drawerMode='files';$('sidebar').classList.remove('open');save();render();}
function switchProject(id){if(!state.projects.some(p=>p.id===id))return;rememberDraft();state.project=id;expandProject(id);current=null;attached=[];$('prompt').value='';if(drawerMode==='preview')drawerMode='files';$('sidebar').classList.remove('open');save();render();}
function renderAttachments(){attached=attached.filter(id=>file(id)&&file(id).project===state.project);$('attachments').innerHTML=attached.map(id=>`<span class="attachment">${icon('file')}${esc(file(id).name)}<button title="取消关联" onclick="toggleAttach('${id}')">×</button></span>`).join('');$('contextFiles').textContent=attached.length?`已关联 ${attached.length} 个文件`:'未关联文件';}
function toggleAttach(id){if(!file(id)||file(id).project!==state.project)return;if(attached.includes(id))attached=attached.filter(x=>x!==id);else{if(file(id).type==='PPT'&&attached.filter(x=>file(x)?.type==='PPT').length>=3){toast('一次任务最多关联 3 份 PPTX 参考文件');if(drawerMode==='files')renderDrawer();return;}attached.push(id);}rememberDraft();save();renderAttachments();if(drawerMode==='files')renderDrawer();}
function artifactHTML(id, latest=false){
 const f=file(id);if(!f)return '<small class="muted">该成果文件已删除</small>';
 return `<div class="artifact ${latest?'latest':''}" role="button" tabindex="0" onclick="openPreview('${id}')" onkeydown="if(event.target===this&&event.key==='Enter')openPreview('${id}')"><span class="file-icon">${f.type==='PPT'?'PPT':'DOC'}</span><div class="file-info"><b>${esc(f.name)}</b><small>${latest?'最新成果 · ':''}${f.version?'版本 '+f.version+' · ':''}${esc(f.size)} · 点击预览</small></div><button class="icon-btn" title="下载原文件" onclick="event.stopPropagation();downloadFile('${id}')">${icon('download')}</button></div>`;
}
function suggest(text){$('prompt').value=text;$('prompt').focus();}
function menuAt(e,html){$('menu').innerHTML=html;$('menu').classList.remove('hidden');$('menu').style.left=Math.min(e.clientX,innerWidth-155)+'px';$('menu').style.top=Math.min(e.clientY,innerHeight-160)+'px';}
function taskMenu(e,id){menuAt(e,`<button onclick="renameTask('${id}')">重命名任务</button><button onclick="deleteTask('${id}')" style="color:#aa6153">删除任务</button>`);}
function projectMenu(e,id){menuAt(e,`<button onclick="projectForm('${id}')">重命名项目</button><button onclick="deleteProject('${id}')" style="color:#aa6153">删除项目</button>`);}
function showModal(title,html){if(confirmResolve){confirmResolve(false);confirmResolve=null;}modalVersion++;lastFocus=document.activeElement;$('modalTitle').textContent=title;$('modalContent').innerHTML=html;$('overlay').classList.remove('hidden');setTimeout(()=>$('modalContent').querySelector('input,button,select')?.focus(),0);}
function closeModal(){modalVersion++;$('overlay').classList.add('hidden');if(confirmResolve){confirmResolve(false);confirmResolve=null;}lastFocus?.focus();}
function confirmAction(title,desc){showModal(title,`<p class="modal-desc">${esc(desc)}</p><div class="modal-buttons"><button class="btn" onclick="closeModal()">取消</button><button class="btn danger" onclick="resolveConfirm()">确认操作</button></div>`);return new Promise(resolve=>confirmResolve=resolve);}
function resolveConfirm(){const r=confirmResolve;confirmResolve=null;closeModal();r?.(true);}
let textCallback;function textForm(title,value,cb){textCallback=cb;showModal(title,`<form onsubmit="event.preventDefault();submitText()"><div class="field"><label for="textValue">名称</label><input id="textValue" required maxlength="45" value="${esc(value)}" placeholder="输入名称"></div><div class="modal-buttons"><button type="button" class="btn" onclick="closeModal()">取消</button><button class="btn primary">保存</button></div></form>`);}
function submitText(){const v=$('textValue').value.trim();if(!v)return;$('textValue').value=v;closeModal();textCallback(v);}
function pickUpload(){$('upload').value='';$('upload').click();}
function openFiles(){drawerMode='files';renderDrawer();}
function drawerHead(title){return `<div class="drawer-head"><span>${esc(title)}</span><button class="icon-btn" title="关闭面板" onclick="closeDrawer()">${icon('close')}</button></div>`;}
function renderDrawer(){const d=$('drawer');d.classList.remove('hidden');if(drawerMode==='files'){const fs=state.files.filter(f=>f.project===state.project&&f.source===fileTab);d.innerHTML=drawerHead('项目文件')+`<div class="drawer-body"><div class="hint" style="margin-bottom:17px">${esc(project()?.name)} · ${state.tasks.filter(t=>t.project===state.project).length} 个历史任务<br>勾选文件，将其关联到下一条任务。</div><div class="tabs"><button class="${fileTab==='uploaded'?'active':''}" onclick="fileTab='uploaded';renderDrawer()">用户上传</button><button class="${fileTab==='generated'?'active':''}" onclick="fileTab='generated';renderDrawer()">智能体成果</button></div>${fs.map(f=>`<div class="file-row"><input type="checkbox" aria-label="关联 ${esc(f.name)}" ${attached.includes(f.id)?'checked':''} onchange="toggleAttach('${f.id}')"><span class="file-icon">${f.type==='PPT'?'PPT':'DOC'}</span><div class="file-info"><b>${esc(f.name)}</b><small>${esc(f.size)}${f.version?' · 版本 '+f.version:''}</small></div><div class="actions"><button class="icon-btn" title="预览文件" onclick="openPreview('${f.id}')">${icon('file')}</button><button class="icon-btn" title="下载文件" onclick="downloadFile('${f.id}')">${icon('download')}</button><button class="icon-btn" title="删除文件" onclick="deleteFile('${f.id}')">${icon('trash')}</button></div></div>`).join('')||'<div class="empty">这里还没有文件<br>上传一份文档，开始你的办公任务。</div>'}<button class="file-upload-zone" style="width:100%" onclick="pickUpload()">${icon('plus')}<br>上传 Word / PPT 文件<br><span style="font-size:10px">支持拖入输入区域 · 单个文件 ≤ 20 MB</span></button></div><div class="drawer-footer"><button class="btn primary" onclick="closeDrawer();$('prompt').focus()">关联 ${attached.length} 个文件，返回任务</button></div>`;return;}const original=file(previewId);if(!original){closeDrawer();return;}const f={...original,...previews[previewId]};let body='';if(!f.doc&&!f.slides){body=`<div class="paper"><h2>${esc(f.name)}</h2><p>文件类型：${f.type}\n文件大小：${esc(f.size)}\n\n已添加到项目，可勾选关联至任务。\n\n正在读取文件正文…</p></div>`;}else if(f.type==='PPT'){page=Math.max(0,Math.min(page,f.slides.length-1));const s=f.slides[page]||{title:'空白演示文稿',body:''};body=`${f.rendered_url&&!s.hidden?`<div class="preview-note">真实文件渲染 · LibreOffice（字体与 PowerPoint 可能略有差异）</div><iframe class="ppt-render" title="${esc(f.name)} 第 ${page+1} 页" src="${esc(f.rendered_url)}#page=${s.render_page||page+1}&toolbar=0&navpanes=0"></iframe>`:`<div class="preview-note">${esc(s.hidden?'此页已隐藏，仅显示正文，不计入渲染页码':f.render_unavailable||(f.render_url?'正在渲染真实文件，暂时显示正文…':'文件正文预览，不还原视觉版式'))}</div>`}<details ${f.rendered_url&&!s.hidden?'':'open'}><summary>第 ${page+1} 页正文</summary><div class="paper preview-content"><h2>${esc(s.title)}</h2>${(s.blocks||[{text:s.body}]).map(block=>`<p>${esc(block.text)}</p>`).join('')}</div></details><div class="pager"><button class="icon-btn" title="上一页" ${page===0?'disabled':''} onclick="page--;renderDrawer()"><span style="transform:rotate(180deg);display:flex">${icon('chevron')}</span></button><span>第 ${page+1} / ${f.slides.length} 页</span><button class="icon-btn" title="下一页" ${page===f.slides.length-1?'disabled':''} onclick="page++;renderDrawer()">${icon('chevron')}</button></div><div class="thumbnails">${f.slides.map((s,i)=>`<button class="${i===page?'active':''}" onclick="page=${i};renderDrawer()" title="第 ${i+1} 页">${i+1}</button>`).join('')}</div>`;}else{body=`<div class="paper"><h2>${esc(f.doc.title)}</h2>${f.doc.sections.map(s=>`<h3>${esc(s.title)}</h3><p>${esc(s.body)}</p>`).join('')}</div>`;}d.innerHTML=drawerHead('成果预览')+`<div class="drawer-body"><button class="btn" style="margin-bottom:15px" onclick="openFiles()">项目文件</button><div class="file-info" style="margin-bottom:16px"><b>${esc(f.name)}</b><small>${esc(f.size)}${f.version?' · 版本 '+f.version:''}</small></div>${(f.warnings||[]).map(w=>`<p class="preview-note">${esc(w)}</p>`).join('')}${f.edit_check?`<p class="preview-note">已校验 ${f.edit_check.elements} 个目标元素 · 修改第 ${esc(f.edit_check.pages.join('、'))} 页${f.edit_check.old_content_remaining?.length?` · 其他旧内容位于第 ${esc([...new Set(f.edit_check.old_content_remaining.map(x=>x.page))].join('、'))} 页`:''}</p>`:''}${body}</div><div class="drawer-footer"><button class="btn" onclick="downloadFile('${f.id}')">${icon('download')}${f.source==='uploaded'?'下载原文件':'下载原文件'}</button><button class="btn primary" onclick="revise('${f.id}')">继续修改</button></div>`;}
function revise(id){const f=file(id);if(f.project!==state.project)switchProject(f.project);if(!attached.includes(id)){attached=attached.filter(x=>file(x)?.type!=='PPT');attached.push(id);}renderAttachments();$('prompt').value=`请修改《${f.name}》：`;$('prompt').focus();}
function modelForm(id){editingModel=id||null;const m=state.models.find(m=>m.id===id)||{provider:'OpenAI 兼容',base:'https://api.example.com/v1',name:'',key:'',default:!state.models.length};showModal(id?'编辑模型':'新增模型',`<form id="modelForm" onsubmit="event.preventDefault();saveModel('${id||''}')"><p class="modal-desc">填写模型服务信息。</p><div class="field"><label for="provider">模型服务商</label><select id="provider">${['OpenAI 兼容','阿里云百炼','DeepSeek','其他服务商'].map(x=>`<option ${x===m.provider?'selected':''}>${esc(x)}</option>`).join('')}</select></div><div class="field"><label for="base">API Base URL</label><input id="base" required type="url" value="${esc(m.base)}" placeholder="https://api.example.com/v1"></div><div class="field"><label for="modelName">模型名称</label><input id="modelName" maxlength="80" required value="${esc(m.name)}" placeholder="输入服务商提供的模型名称"></div><div class="field"><label for="apiKey">API Key</label><div style="display:flex;gap:7px"><input id="apiKey" type="password" autocomplete="off" value="" placeholder="留空保留已有密钥"><button class="btn" type="button" onclick="$('apiKey').type=$('apiKey').type==='password'?'text':'password'">显示</button></div></div><div class="field check"><label><input id="isDefault" type="checkbox" ${m.default?'checked':''}>设为默认模型</label></div><button class="btn" id="testButton" type="button" onclick="testModel()">测试连接</button><div id="testResult" class="test-result" role="status"></div><div class="modal-buttons"><button class="btn" type="button" onclick="openModels()">返回</button><button class="btn primary">保存配置</button></div></form>`);}
function modelValues(){return {provider:$('provider').value,base:$('base').value.trim(),name:$('modelName').value.trim(),key:$('apiKey').value.trim(),default:$('isDefault').checked};}
function validModel(m){try{const u=new URL(m.base);if(!['http:','https:'].includes(u.protocol))return false;}catch(e){return false;}return Boolean(m.name);}
function openSettings(){showModal('系统设置',`<form onsubmit="event.preventDefault();saveSettings()"><p class="modal-desc">保留必要设置，让智能体按计划连续执行。</p><div class="field"><label for="defaultModel">默认模型</label><select id="defaultModel"><option value="">请选择默认模型</option>${state.models.map(m=>`<option value="${m.id}" ${m.default?'selected':''}>${esc(m.name)}</option>`).join('')}</select></div><div class="field"><label for="rounds">最大执行轮数</label><input id="rounds" type="number" min="1" max="30" value="${state.settings.rounds}" required><p class="hint">达到执行轮数上限时暂停，可调整上限后继续。</p></div><div class="field check"><label><input id="logs" type="checkbox" ${state.settings.logs?'checked':''}>显示可折叠的工具调用详情</label></div><p class="hint">普通步骤自动执行；删除与覆盖文件需要人工确认。</p><div class="modal-buttons"><button type="button" class="btn" onclick="closeModal()">取消</button><button class="btn primary">保存设置</button></div></form>`);}
let state={projects:[],tasks:[],files:[],models:[],settings:{rounds:10,logs:true},user:{name:'办公用户'},expandedProjects:[],project:null,selectedModel:''};
let current=null,attached=[],drawerMode=null,fileTab='uploaded',previewId=null,page=0,runs={},confirmResolve=null,lastFocus=null,modalVersion=0,editingModel=null;
let streams={},previews={},previewRequest=0,refreshSerial=0,fileRefreshSerial=0;const connectionStates={};const expandedTraces=new Set(),expandedVersions=new Set();
function save(){localStorage.setItem('office-ui',JSON.stringify({project:state.project,selectedModel:state.selectedModel,expandedProjects:state.expandedProjects,user:state.user}));}
async function api(url,method='GET',body){
 const r=await fetch('/api'+url,{method,headers:body instanceof FormData?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)});
 if(!r.ok){let error;try{error=(await r.json()).detail;}catch{error=r.statusText;}throw Error(typeof error==='string'?error:JSON.stringify(error));}return r.json();
}
function applySnapshot(incoming){
 const index=state.tasks.findIndex(t=>t.id===incoming.id);
 const accepted=acceptTaskSnapshot(index>=0?state.tasks[index]:null,incoming);
 if(index>=0)state.tasks[index]=accepted;else state.tasks.unshift(accepted);
 if(['running','waiting'].includes(accepted.status))runs[accepted.id]=true;else delete runs[accepted.id];
 return accepted;
}
async function refresh(){
 const serial=++refreshSerial,fileSerial=++fileRefreshSerial;const data=await api('/state');if(serial!==refreshSerial)return;
 if(fileSerial!==fileRefreshSerial)delete data.files;
 const old=new Map(state.tasks.map(t=>[t.id,t]));
 data.tasks=data.tasks.map(t=>acceptTaskSnapshot(old.get(t.id),t)).reverse();
 Object.assign(state,data);if(!state.projects.some(p=>p.id===state.project))state.project=state.projects[0]?.id;
 state.expandedProjects=state.expandedProjects.filter(id=>state.projects.some(p=>p.id===id));expandProject(state.project);
 runs={};for(const t of state.tasks){if(['running','waiting'].includes(t.status)){runs[t.id]=true;watch(t.id);}}
 render();
}
async function refreshResultFiles(){
 const serial=++fileRefreshSerial;
 try{const data=await api('/state');if(serial!==fileRefreshSerial)return;state.files=data.files;
 // A slow file-list response must never roll execution state back.
 renderMessages();$('fileCount').textContent=state.files.filter(f=>f.project===state.project).length;if(drawerMode)renderDrawer();
 }catch(error){toast('成果列表更新失败：'+error.message);}
}
function renderModels(){if(!state.models.some(m=>m.id===state.selectedModel))state.selectedModel=state.models.find(m=>m.default)?.id||state.models[0]?.id||'';$('modelSelect').innerHTML=state.models.length?state.models.map(m=>`<option value="${m.id}">${esc(m.name)}${m.default?' · 默认':''}</option>`).join(''):'<option value="">请先配置模型</option>';$('modelSelect').value=state.selectedModel;}
function chooseModel(v){state.selectedModel=v;save();}
async function newTask(){try{rememberDraft();const t=await api('/tasks','POST',{project:state.project});state.tasks.unshift(t);current=t.id;attached=[];$('prompt').value='';expandProject(t.project);render();$('prompt').focus();}catch(e){toast(e.message);}}
function projectForm(id){textForm(id?'重命名项目':'新建办公项目',state.projects.find(p=>p.id===id)?.name||'',async v=>{try{const p=await api('/projects'+(id?'/'+id:''),id?'PATCH':'POST',{name:v});if(!id){current=null;attached=[];state.project=p.id;$('prompt').value='';}await refresh();}catch(e){toast(e.message);}});}
function renameTask(id){textForm('重命名任务',state.tasks.find(t=>t.id===id).title,async v=>{try{await api('/tasks/'+id,'PATCH',{name:v});await refresh();}catch(e){toast(e.message);}});}
async function deleteTask(id){if(!await confirmAction('删除任务？','对话记录将移除，项目文件会保留。'))return;try{await api('/tasks/'+id+'?confirmed=true','DELETE');if(current===id)current=null;await refresh();}catch(e){toast(e.message);}}
async function deleteProject(id){if(!await confirmAction('删除项目？','项目内任务及文件将永久删除。'))return;try{await api('/projects/'+id+'?confirmed=true','DELETE');if(state.project===id){state.project=null;current=null;attached=[];}await refresh();}catch(e){toast(e.message);}}
async function uploadFiles(list){const pid=state.project;for(const f of list){try{if(!/\.(docx|pptx)$/i.test(f.name))throw Error('仅支持 .docx / .pptx，旧格式请先转换');if(f.size>20*1024*1024)throw Error('文件超过 20 MB');const form=new FormData();form.append('file',f);const item=await api('/projects/'+pid+'/files','POST',form);state.files.push(item);if(pid===state.project){if(item.type!=='PPT'||attached.filter(id=>file(id)?.type==='PPT').length<3)attached.push(item.id);}toast('已上传：'+f.name+(pid===state.project&&!attached.includes(item.id)?'（未关联：一次最多 3 份 PPTX）':''));}catch(e){toast(e.message);}}render();}
function closeDrawer(){drawerMode=null;$('drawer').classList.add('hidden');}
async function openPreview(id){
 const f=file(id);if(!f)return;
 const request=++previewRequest;previewId=id;page=0;drawerMode='preview';renderDrawer();
 try{
 const content=await api(`/projects/${f.project}/files/${id}/preview`);
 previews[id]={...previews[id],...content};
 if(request===previewRequest&&previewId===id&&drawerMode==='preview')renderDrawer();
 if(content.render_url&&!previews[id].rendered_url){
   try{const response=await fetch(content.render_url);
     if(!response.ok)throw Error('真实文件渲染失败，已回退到正文预览');
     const blob=await response.blob();
     if(!blob.type.includes('pdf'))throw Error('渲染未返回 PDF，已回退到正文预览');
     previews[id].rendered_url=URL.createObjectURL(blob);
   }catch(error){previews[id].render_unavailable=error.message;}
   if(request===previewRequest&&previewId===id&&drawerMode==='preview')renderDrawer();
 }
 }catch(e){if(request===previewRequest)toast(e.message);}
}
async function deleteFile(id){const f=file(id);if(!f||!await confirmAction('删除文件？',`永久删除“${f.name}”？`))return;try{await api(`/projects/${f.project}/files/${id}?confirmed=true`,'DELETE');if(previewId===id)closeDrawer();await refresh();}catch(e){toast(e.message);}}
function downloadFile(id){const f=file(id);if(f){const a=document.createElement('a');a.href=`/api/projects/${f.project}/files/${id}/download`;a.download=f.name;a.click();}}
function renderMessages(){const t=task(),box=$('messages');if(!t||!t.messages.length){box.innerHTML=`<div class="welcome"><div class="welcome-mark">${icon('spark')}</div><div class="eyebrow">YOUR EVERYDAY WORK, SIMPLIFIED</div><h1>今天，有什么工作交给我？</h1><p>从一份文档开始，让想法成为看得见的成果。</p><div class="suggestions"><button class="suggestion" onclick="suggest('根据 Word 生成一份简洁的汇报 PPT')">${icon('slides')}根据 Word 生成汇报 PPT</button><button class="suggestion" onclick="suggest('整理会议纪要，提取决议与行动项')">${icon('file')}整理会议纪要</button></div></div>`;}else{
 const rounds=executionRounds(t);
 const outputs=state.files.filter(f=>f.task===t.id&&f.source==='generated');
 const latest=new Set(['Word','PPT'].map(type=>outputs.filter(f=>f.type===type).sort((a,b)=>(a.version||0)-(b.version||0)).at(-1)?.id).filter(Boolean));
 box.innerHTML=rounds.map(round=>{
   const key=t.id+':'+round.number;
   const user=round.messages.filter(m=>m.role==='user').map(m=>`<div class="bubble">${esc(m.text)}${m.attachments?.length?`<small>${m.attachments.map(esc).join(' · ')}</small>`:''}</div>`).join('');
   const visibleSteps=round.steps.filter((step,index)=>index>=round.steps.length-3||step.state==='waiting'||step.state==='running');
   const steps=visibleSteps.map(step=>`<div class="step ${step.state==='completed'?'done':step.state==='running'?'current':step.state==='failed'?'failed':''}">${step.state==='running'?'<span class="spinner"></span>':icon(step.state==='failed'?'close':step.state==='completed'?'check':'file')}<div class="step-label">${esc(executionStepLabel(step))}${step.count?`<small> · ${step.count} 次读取</small>`:''}${step.error?`<small><br>${esc(executionError(step.error))}</small>`:''}${step.state==='waiting'&&step.approval?`<div><button class="btn" onclick="decide('${step.approval}',true)">批准</button><button class="btn" onclick="decide('${step.approval}',false)">拒绝</button></div>`:''}</div><span class="step-status">${executionStates[step.state]||'等待中'}</span></div>`).join('');
   const errors=round.events.filter(e=>e.kind==='error').map(e=>`<p class="step failed">${esc(executionError(e.error||e.text))}</p>`).join('');
   const timeline=executionTimeline(round);
   const trace=state.settings.logs&&timeline.length?`<details class="execution-details" ${expandedTraces.has(key)?'open':''} ontoggle="rememberExpanded(this,'${key}',false)"><summary>查看执行记录</summary><ol class="execution-timeline" aria-label="任务执行记录">${timeline.map(node=>`<li class="timeline-event ${node.state}"><span class="timeline-marker" aria-hidden="true">${node.state==='running'?'<span class="spinner"></span>':icon(node.state==='failed'?'close':node.state==='completed'?'check':'file')}</span><div class="timeline-content"><p>${esc(node.label)} <small class="timeline-state">${executionStates[node.state]||''}</small></p>${node.error?`<p class="timeline-error">${esc(node.error)}</p>`:''}${Number.isFinite(node.time)?`<time>${esc(new Date(node.time*1000).toLocaleTimeString())}</time>`:''}</div></li>`).join('')}</ol></details>`:'';
   const ids=[...new Set(round.events.filter(e=>e.kind==='artifact').map(e=>e.file))];
   const history=ids.filter(id=>!latest.has(id));
   const artifacts=ids.filter(id=>latest.has(id)).map(id=>artifactHTML(id,true)).join('')+(history.length?`<details class="version-history" ${expandedVersions.has(key)?'open':''} ontoggle="rememberExpanded(this,'${key}',true)"><summary>历史版本（${history.length}）</summary>${history.slice().reverse().map(id=>artifactHTML(id)).join('')}</details>`:'');
   const reply=round.messages.filter(m=>m.role!=='user').map(m=>`<p style="white-space:pre-wrap">${esc(m.text)}</p>`).join('');
   const activity=round.activity,active=['running','waiting'].includes(round.state);
   const offline=connectionStates[t.id]==='reconnecting'&&active;
   const headline=activity.phase==='tool'?'正在'+(activity.text||'执行工具操作'):(activityStates[activity.phase]||executionStates[round.state]||'正在处理任务');
   const status=`<div class="execution-status" role="status" aria-live="polite">${active?(activity.phase==='approval'?icon('file'):'<span class="spinner"></span>'):icon(round.state==='completed'?'check':'close')}<div><b>${esc(headline)}</b>${activity.phase!=='tool'&&activity.text&&activity.text!==headline?`<p>${esc(activity.text)}</p>`:''}${active?`<small class="execution-wait" data-since="${activity.since||''}" data-updated="${activity.updated_at||activity.since||''}">${esc(executionWaitText(activity))}</small>`:''}${offline?'<small>连接中断，正在重连；当前状态待确认</small>':''}</div></div>`;
   return user+`<div class="agent-message"><div class="execution">${status}${steps?`<div class="execution-steps">${steps}</div>`:''}${errors}${trace}</div>${reply}${artifacts}</div>`;
 }).join('');box.scrollTop=box.scrollHeight;
 }
 $('send').innerHTML=icon(runs[current]?'stop':'send');$('send').title=runs[current]?'停止执行':'发送任务';
}
function rememberExpanded(element,key,versions){const set=versions?expandedVersions:expandedTraces;if(element.open)set.add(key);else set.delete(key);}

function watch(tid){
 if(streams[tid])return;
 const es=new EventSource('/api/tasks/'+tid+'/events');streams[tid]=es;
 es.onopen=()=>{if(streams[tid]!==es)return;connectionStates[tid]='connected';if(current===tid)renderMessages();};
 es.onmessage=e=>{
   if(streams[tid]!==es)return;
   const payload=JSON.parse(e.data);
   let incoming;
   if(payload.event){const existing=state.tasks.find(t=>t.id===tid);if(!existing)return;incoming=applyExecutionEvent(existing,payload);}
   else{if(payload.id!==tid)return;incoming=payload;}
   const t=applySnapshot(incoming);connectionStates[tid]='connected';
   // Paint the authoritative activity before any optional file metadata request.
   if(current===tid)renderMessages();renderSidebar();
   if(!['running','waiting'].includes(t.status)){es.close();delete streams[tid];delete connectionStates[tid];}
   if((t.events||[]).some(event=>event.file&&!file(event.file))||!runs[tid])void refreshResultFiles();
 };
 es.onerror=()=>{
   if(streams[tid]!==es)return;
   // EventSource reconnects and receives a fresh snapshot. A lost connection is
   // not evidence that the backend has stopped the task.
   connectionStates[tid]='reconnecting';if(current===tid)renderMessages();
 };
}
function updateWaitLabels(){
 document.querySelectorAll('.execution-wait').forEach(element=>{
   element.textContent=executionWaitText({since:Number(element.dataset.since),updated_at:Number(element.dataset.updated),phase:'processing'});
 });
}
if(typeof setInterval==='function')setInterval(updateWaitLabels,1000);

async function decide(aid,approved){try{await api('/approvals/'+aid,'POST',{approved});}catch(e){toast(e.message);}}
async function sendMessage(){if(runs[current])return stopRun(current);const text=$('prompt').value.trim();if(!text)return;if(!state.selectedModel){openModels();toast('请先配置模型');return;}try{if(!task()){const t=await api('/tasks','POST',{project:state.project});state.tasks.unshift(t);current=t.id;}
 const tid=current;const result=await api('/tasks/'+tid+'/messages','POST',{text,model:state.selectedModel,attachments:attached});
 applySnapshot(result.task);$('prompt').value='';attached=[];render();watch(tid);}catch(e){toast(e.message);}}
async function stopRun(id){try{await api('/tasks/'+id+'/stop','POST');await refresh();}catch(e){toast(e.message);}}
function openModels(){showModal('模型配置',`<p class="modal-desc">管理模型服务，已保存的配置可在输入区切换。</p>${state.models.map(m=>`<div class="model-item"><span class="brand-icon">${icon('model')}</span><div class="model-data"><b>${esc(m.name)}</b>${m.default?'<span class="tag">默认</span>':''}<small>${esc(m.provider)} · ${esc(m.base)}</small><small>${m.hasKey?'API Key 已安全保存在服务端':'未设置密钥'}</small></div><button class="icon-btn" title="编辑配置" onclick="modelForm('${m.id}')">${icon('edit')}</button><button class="icon-btn" title="删除配置" onclick="deleteModel('${m.id}')">${icon('trash')}</button></div>`).join('')||'<div class="empty">尚未配置模型</div>'}<button class="btn" onclick="modelForm()">${icon('plus')}新增模型</button><p class="hint">密钥仅发送至本地后端，加密保存，不返回浏览器。支持 OpenAI 兼容的工具调用接口。</p>`);}
async function testModel(){const version=modalVersion;try{$('testButton').disabled=true;$('testResult').textContent='正在连接服务并验证工具调用…';const r=await api('/models/test','POST',{...modelValues(),id:editingModel});if(version===modalVersion)$('testResult').textContent=r.toolCalling?'连接成功，工具调用验证通过':'连接成功，但模型未按要求调用工具，不建议用于办公任务';}catch(e){if(version===modalVersion)$('testResult').textContent=e.message;}finally{if(version===modalVersion)$('testButton').disabled=false;}}
async function saveModel(id){try{await api('/models','POST',{...modelValues(),id:id||null});closeModal();await refresh();openModels();toast('模型已保存');}catch(e){toast(e.message);}}
async function deleteModel(id){if(!await confirmAction('删除模型配置？','已有任务记录会保留。'))return;try{await api('/models/'+id,'DELETE');await refresh();openModels();}catch(e){toast(e.message);}}
async function saveSettings(){try{const defaultModel=$('defaultModel').value;await api('/settings','PUT',{rounds:Number($('rounds').value),logs:$('logs').checked,defaultModel:defaultModel||null});if(defaultModel)state.selectedModel=defaultModel;closeModal();await refresh();toast('设置已保存');}catch(e){toast(e.message);}}
$('upload').addEventListener('change',e=>uploadFiles([...e.target.files]));
const drop=$('dropArea');drop.addEventListener('dragover',e=>e.preventDefault());drop.addEventListener('drop',e=>{e.preventDefault();uploadFiles([...e.dataTransfer.files]);});
$('prompt').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendMessage();}});
document.addEventListener('click',e=>{if(!e.target.closest('.row-menu')&&!e.target.closest('#userButton')&&!e.target.closest('#menu'))$('menu').classList.add('hidden');if(e.target.closest('#menu button'))$('menu').classList.add('hidden');});
$('overlay').addEventListener('click',e=>{if(e.target===$('overlay'))closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(!$('overlay').classList.contains('hidden'))closeModal();else closeDrawer();}if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();newTask();}});
try{Object.assign(state,JSON.parse(localStorage.getItem('office-ui')||'{}'));}catch{}
refresh().catch(e=>{toast('后端连接失败：'+e.message);$('messages').textContent='无法连接后端，请检查服务是否已启动后刷新页面。';});
