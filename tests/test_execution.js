const assert = require('node:assert/strict');
const {executionRounds,executionTimeline} = require('../frontend/execution.js');
const event=(kind,round,id,extra={})=>({id:kind+id,kind,round,time:100,text:kind,...extra});
const task={active_round:2,status:'completed',messages:[{role:'user',round:1},{role:'agent',round:1},{role:'user',round:2},{role:'agent',round:2}],events:[
 event('status',1,'s'),event('tool',1,'a',{call_id:'a',label:'生成 PPT',tool:'create_ppt'}),event('artifact',1,'b',{call_id:'a',file:'f1'}),event('done',1,'c'),
 event('status',2,'s'),event('tool',2,'a',{call_id:'b',label:'修改 PPT',tool:'edit_ppt'}),event('tool_done',2,'b',{call_id:'b'}),event('artifact',2,'c',{call_id:'b',file:'f2'}),event('done',2,'d')]};
const rounds=executionRounds(task);
assert.equal(rounds.length,2);
assert.equal(rounds[0].steps.length,1);
assert.equal(rounds[1].steps.length,1);
assert.equal(rounds[1].steps[0].state,'completed');
assert.equal(rounds[1].steps[0].file,'f2');
assert.equal(rounds[0].steps[0].label,'生成 PPT');
assert.equal(executionTimeline(rounds[0])[0].label,'生成 PPT');
assert.equal(executionTimeline(rounds[0])[0].state,'completed');
const old=executionRounds({messages:[{role:'user'},{role:'agent'},{role:'user'}],status:'completed',events:[{kind:'status'},{id:'a',kind:'tool',text:'读取文档'},{id:'b',kind:'tool_done',text:'读取文档 · 完成'},{kind:'done'},{kind:'status'},{id:'c',kind:'tool',text:'生成 PPT'},{id:'d',kind:'artifact',text:'文件检查通过：test.pptx',file:'d'},{kind:'done'}]});
assert.equal(old.length,2);assert.equal(old[0].steps.length,1);assert.equal(old[0].steps[0].state,'completed');assert.equal(old[1].steps.length,1);
const failed=executionRounds({active_round:1,status:'error',events:[event('tool',1,'x',{call_id:'x'}),event('error',1,'e')]});
assert.equal(failed[0].steps[0].state,'failed');
console.log('Execution projection passed: correlated calls, separate rounds, legacy history, trace and interrupted state');
const {acceptTaskSnapshot,applyExecutionEvent,executionWaitText}=require('../frontend/execution.js');
let live={id:'live',active_round:2,execution_id:'new',event_seq:10,status:'running',events:[]};
const delta=(seq,kind,phase,extra={})=>({task_id:'live',event:{id:'e'+seq,task_id:'live',seq,kind,round:2,execution_id:'new',time:100,activity:{phase,text:kind,since:100},...extra}});
live=applyExecutionEvent(live,delta(11,'model_start','model'));
assert.equal(live.activity.phase,'model');
const running=delta(12,'tool','tool',{call_id:'native-call',tool:'inspect_ppt',label:'读取参考 PPT：a.pptx',resource_id:'a'});
live=applyExecutionEvent(live,running);live=applyExecutionEvent(live,running);
assert.equal(live.events.length,2);
live=applyExecutionEvent(live,delta(13,'tool_done','processing',{call_id:'native-call',tool:'inspect_ppt',resource_id:'a'}));
assert.equal(live.activity.phase,'processing');
live=applyExecutionEvent(live,delta(14,'model_start','model'));
assert.equal(live.activity.phase,'model');
assert.equal(acceptTaskSnapshot(live,{...live,event_seq:11,activity:{phase:'tool'}}),live);
assert.equal(applyExecutionEvent(live,{...running,event:{...running.event,seq:99,round:1}}),live);
assert.equal(applyExecutionEvent(live,{...running,event:{...running.event,seq:99,execution_id:'old'}}),live);
const reads=executionRounds({id:'reads',active_round:1,status:'running',activity:{phase:'model',text:'模型处理中'},events:[
 ...['a','b','a'].flatMap((file,i)=>[event('tool',1,'s'+i,{call_id:'read'+i,tool:'inspect_ppt',resource_id:file,label:'读取 '+file+'.pptx'}),event('tool_done',1,'d'+i,{call_id:'read'+i})])
]});
assert.equal(reads[0].steps.length,2);assert.equal(reads[0].steps[0].count,2);
assert.equal(reads[0].activity.phase,'model');
assert.equal(executionTimeline(reads[0]).length,3);
assert(executionWaitText({phase:'model',since:100,updated_at:105},122).includes('暂未收到新的执行进度'));
assert.equal(executionWaitText({phase:'completed',since:100},122),'');
console.log('Live projection passed: phase changes, duplicate/out-of-order events, named reads and honest wait times');

const {executionError}=require('../frontend/execution.js');
const traceTask={active_round:1,status:'completed',events:[
 event('queued',1,'q',{time:100,text:'raw task_id private'}),
 event('model_start',1,'m1',{time:101,model_call_id:'private-model-id',text:'正在分析任务'}),
 event('model_done',1,'m2',{time:102,model_call_id:'private-model-id'}),
 event('tool',1,'t1',{time:103,call_id:'private-call-id',tool:'inspect_ppt',label:'读取参考 PPT：样例.pptx'}),
 event('tool_done',1,'t2',{time:104,call_id:'private-call-id',text:'raw tool_done'}),
 event('done',1,'done',{time:105,text:'raw execution_id private'})]};
const rawBefore=JSON.stringify(traceTask);
const timeline=executionTimeline(executionRounds(traceTask)[0]);
assert.equal(timeline.length,4);
assert.equal(timeline[0].label,'任务已接收');
assert.equal(timeline[1].label,'分析任务');assert.equal(timeline[1].state,'completed');
assert.equal(timeline[2].label,'读取参考 PPT：样例.pptx');assert.equal(timeline[2].state,'completed');
assert(!JSON.stringify(timeline).includes('private-'));
assert(!JSON.stringify(timeline).includes('tool_done'));
assert.equal(JSON.stringify(traceTask),rawBefore,'display grouping must not mutate raw events');
assert(!executionError('{"request_id":"private-request-id","error":"failed"}').includes('request_id'));
const runningTimeline=executionTimeline(executionRounds({...traceTask,status:'running',events:traceTask.events.slice(0,4)})[0]);
assert.equal(runningTimeline.at(-1).state,'running');
console.log('Timeline passed: chronological single nodes, private metadata omitted, raw trace unchanged');
