'use strict';
const terminalStates = new Set(['completed','error','failed','stopped','interrupted']);
function acceptTaskSnapshot(previous, incoming) {
  if (!previous) return incoming;
  if ((incoming.active_round||0)<(previous.active_round||0)) return previous;
  if ((incoming.event_seq||0)<(previous.event_seq||0)) return previous;
  if ((incoming.event_seq||0)===(previous.event_seq||0) && (incoming.active_round||0)===(previous.active_round||0) && terminalStates.has(previous.status) && ['running','waiting'].includes(incoming.status)) return previous;
  return {...previous,...incoming};
}
function applyExecutionEvent(task, envelope) {
  const event=envelope.event;
  if (!event || envelope.task_id!==task.id || (event.task_id && event.task_id!==task.id)) return task;
  if ((event.seq||0)<=(task.event_seq||0)) return task;
  if ((event.round||0)<(task.active_round||0)) return task;
  if (event.round===task.active_round && event.execution_id && task.execution_id && event.execution_id!==task.execution_id) return task;
  const events=[...(task.events||[])];
  if (!events.some(e=>e.id===event.id)) events.push(event);
  let next={...task,events,event_seq:event.seq,active_round:event.round||task.active_round,execution_id:event.execution_id||task.execution_id};
  if(event.activity){
    next.activity=event.activity;
    next.status=({approval:'waiting',completed:'completed',error:'error',stopped:'stopped',interrupted:'interrupted'})[event.activity.phase]||'running';
  }
  return envelope.task?acceptTaskSnapshot(next,envelope.task):next;
}
// Pure display projection. Raw trace events are never deleted by grouping.
function executionRounds(task) {
  const rounds=[];let messageRound=0,legacyRound=0;
  const ensure=n=>rounds[n-1]||={number:n,messages:[],events:[],steps:[],state:'waiting'};
  for(const message of task.messages||[]){if(message.role==='user')messageRound++;ensure(message.round||messageRound||1).messages.push(message);}
  const seen=new Set();
  for(const event of task.events||[]){
    if(event.id&&seen.has(event.id))continue;
    if(event.id)seen.add(event.id);
    if(event.kind==='status'&&!event.round)legacyRound++;
    ensure(event.round||legacyRound||1).events.push(event);
  }
  for(const round of rounds.filter(Boolean)){
    const calls=new Map();
    for(const event of round.events){
      if(!['tool','tool_done','tool_error','artifact','approval'].includes(event.kind))continue;
      let key=event.call_id;
      if(!key&&event.kind!=='tool')key=[...calls.values()].reverse().find(s=>['running','waiting'].includes(s.state))?.id;
      key||=event.id;
      let step=calls.get(key);
      if(!step){step={id:key,label:event.label||String(event.text||'工具操作').replace(/ · 完成$/,''),tool:event.tool||'',state:'running',time:event.time,resource:event.resource_id,resource_name:event.resource_name,call_ids:[key]};calls.set(key,step);}
      step.state=event.state||({tool:'running',tool_done:'completed',artifact:'completed',tool_error:'failed',approval:'waiting'})[event.kind];
      if(event.kind==='tool_done'&&/已取消删除/.test(event.text||'')){step.label='已取消删除';step.state='stopped';}
      step.end=event.time;
      if(event.error||event.kind==='tool_error')step.error=event.error||event.text;
      if(event.file)step.file=event.file;
      if(event.kind==='approval')step.approval=event.approval;
    }
    round.state=round.number===task.active_round?task.status:'completed';
    if(!task.active_round&&round.number===rounds.length)round.state=task.status;
    const terminal=[...round.events].reverse().find(e=>['done','error','stopped'].includes(e.kind));
    if(terminal)round.state=({done:'completed',error:'error',stopped:'stopped'})[terminal.kind];
    if(round.number===task.active_round&&task.status==='interrupted')round.state='interrupted';
    const lastActivity=[...round.events].reverse().find(e=>e.activity)?.activity;
    round.activity=(round.number===task.active_round?task.activity:null)||lastActivity;
    if(!round.activity){
      const lastCall=[...calls.values()].reverse().find(s=>['running','waiting'].includes(s.state));
      round.activity={phase:round.state==='waiting'?'approval':round.state==='running'?(lastCall?'tool':'processing'):round.state,
        text:lastCall?.label||'正在处理任务',since:round.events.at(-1)?.time,updated_at:round.events.at(-1)?.time};
    }
    if(terminalStates.has(round.state))round.activity={...round.activity,phase:round.state,text:({completed:'任务已完成',error:'任务执行失败',failed:'任务执行失败',stopped:'任务已停止，已生成成果保留',interrupted:'执行已中断'})[round.state]};
    const merged=new Map();round.steps=[];
    for(const step of calls.values()){
      if(['running','waiting'].includes(step.state)&&terminalStates.has(round.state)){
        step.state=round.state==='stopped'?'stopped':'failed';step.error||=round.state==='stopped'?'操作已停止':'执行已结束，操作未完成';
      }
      const read=step.resource&&['read_document','inspect_ppt'].includes(step.tool);
      const key=read?'read:'+step.resource:null;
      if(key&&merged.has(key)){
        const previous=merged.get(key);
        previous.call_ids.push(...step.call_ids);previous.state=step.state;previous.end=step.end;previous.error=step.error;
        previous.approval=step.approval;previous.count=previous.call_ids.length;
      }else{round.steps.push(step);if(key)merged.set(key,step);}
    }
  }
  return rounds.filter(Boolean);
}
const executionStates={waiting:'等待中',running:'执行中',completed:'已完成',failed:'失败',error:'失败',stopped:'已停止',interrupted:'已中断',idle:'等待中'};
const activityStates={processing:'正在处理任务',model:'模型处理中',tool:'工具执行中',approval:'等待人工确认',completed:'任务已完成',error:'任务执行失败',failed:'任务执行失败',stopped:'已停止',interrupted:'已中断'};
const toolDescriptions={list_files:'查看项目文件',read_document:'读取文档',inspect_ppt:'读取参考 PPT',create_ppt:'生成演示文稿',create_word:'生成 Word 文档',edit_ppt_elements:'修改演示文稿',edit_ppt:'修改演示文稿',edit_word:'修改 Word 文档',check_file:'检查生成结果',delete_file:'删除文件',plan:'整理任务内容'};
function executionError(value){
 const text=String(value||'').trim();
 if(!text)return '';
 if(/api.?key|unauthorized|authentication|\b401\b/i.test(text))return '模型认证失败，请检查模型配置。';
 if(/timeout|timed out|超时/i.test(text))return '操作超时，请稍后重试。';
 if(/connection|connecterror|连接/i.test(text))return '服务连接失败，请检查连接后重试。';
 if(/[{}\[\]\n]|traceback|task_id|request_id|call_id|execution_id|\b[0-9a-f]{24,}\b|[0-9a-f]{8}-[0-9a-f-]{27,}|https?:/i.test(text))return '操作未能完成，请检查文件或模型配置后重试。';
 return text.length>140?'操作未能完成，请检查文件或精简内容后重试。':text;
}
function executionStepLabel(step){
 const label=String(step.label||'').trim();
 const fallback=toolDescriptions[step.tool]||'处理任务';
 if(!label||/^(status|plan|tool|tool_done|tool_error|artifact|model_start|model_done)$/.test(label)||/[{}\[\]\n]|task_id|request_id|call_id|execution_id|\b[0-9a-f]{24,}\b/i.test(label))return fallback;
 return label.replace('读取 PPT 页面与元素','读取参考 PPT');
}
function executionTimeline(round){
 const nodes=[],calls=new Map(),models=new Map(),seen=new Set();
 const events=round.events.map((event,index)=>({event,index})).sort((a,b)=>
   Number(a.event.time||0)-Number(b.event.time||0)||Number(a.event.seq||a.index)-Number(b.event.seq||b.index));
 for(const {event:e,index} of events){
   if(e.id&&seen.has(e.id))continue;if(e.id)seen.add(e.id);
   const state=e.state||({tool:'running',tool_done:'completed',artifact:'completed',tool_error:'failed',approval:'waiting'})[e.kind];
   if(e.kind==='queued'){
     if(!nodes.some(n=>n.kind==='received'))nodes.push({kind:'received',label:'任务已接收',state:'completed',time:e.time});
   }else if(e.kind==='model_start'||e.kind==='model_done'){
     const key=e.model_call_id||'model-'+(e.model_iteration||'legacy');
     let node=models.get(key);
     if(!node){node={kind:'model',label:e.text==='正在分析任务'?'分析任务':'模型处理',state:'running',time:e.time};models.set(key,node);nodes.push(node);}
     node.state=e.kind==='model_done'?'completed':'running';
   }else if(['tool','tool_done','artifact','tool_error','approval'].includes(e.kind)){
     let key=e.call_id;
     if(!key&&e.kind!=='tool')key=[...calls.keys()].reverse().find(k=>['running','waiting'].includes(calls.get(k).state));
     key||=e.id||'tool-'+index;
     let node=calls.get(key);
     if(!node){node={kind:'tool',label:executionStepLabel(e),state:'running',time:e.time};calls.set(key,node);nodes.push(node);}
     node.state=state;
     if(e.kind==='tool_done'&&/已取消删除/.test(e.text||'')){node.label='已取消删除';node.state='stopped';}
     node.error=e.kind==='tool_error'?executionError(e.error||e.text):undefined;
   }else if(e.kind==='plan'){
     // The actual plan tool already owns a node; don't copy its raw outline.
     if(!e.call_id&&!nodes.some(n=>n.kind==='plan'))nodes.push({kind:'plan',label:'已整理任务内容',state:'completed',time:e.time});
   }else if(['done','error','stopped'].includes(e.kind)){
     nodes.push({kind:'terminal',label:({done:'任务已完成',error:'任务执行失败',stopped:'任务已停止'})[e.kind],
       state:({done:'completed',error:'failed',stopped:'stopped'})[e.kind],time:e.time,error:e.kind==='error'?executionError(e.error||e.text):undefined});
   }
 }
 for(const node of nodes){
   if(['running','waiting'].includes(node.state)&&terminalStates.has(round.state)){
     node.state=round.state==='stopped'?'stopped':'failed';
     node.error||=round.state==='stopped'?'操作已停止':'执行已结束，操作未完成';
   }
 }
 return nodes;
}
function executionWaitText(activity,now=Date.now()/1000){
 if(!activity||terminalStates.has(activity.phase)||!activity.since)return '';
 const elapsed=Math.max(0,Math.floor(now-activity.since));
 const silence=Math.max(0,Math.floor(now-(activity.updated_at||activity.since)));
 return (silence>=15?'暂未收到新的执行进度 · ':'')+'已等待 '+elapsed+' 秒';
}
if(typeof module!=='undefined')module.exports={executionRounds,executionTimeline,executionStepLabel,executionError,acceptTaskSnapshot,applyExecutionEvent,executionWaitText};
