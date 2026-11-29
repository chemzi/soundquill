// Local document lifecycle only. No request, analysis or persistence dependency.
export const READER_FRAME_TIMEOUT_MS=15000;
export const READER_FRAME_TRACE_LIMIT=24;
export function createReaderFrameSession({revision,onChange,setTimer=setTimeout,clearTimer=clearTimeout,newId=()=>crypto.randomUUID(),timeoutMs=READER_FRAME_TIMEOUT_MS,now=()=>performance.now()}){
 let state={revision,attemptId:null,initId:null,phase:'idle'},timer=null,timerSerial=0,disposed=false;
 let attemptNo=0,initNo=0,lastError=null,events=[],sentInit=null;
 const startedAt=now();
 // Fixed event codes and local counters only: never retain message payloads,
 // source text, filenames, URLs or exception strings. A ready ACK is not paint.
 const snapshot=()=>({...state,attemptNo,initNo,presentation:'unknown',lastError:lastError&&{...lastError},events:events.map(event=>({...event}))});
 function record(event){
  const entry={event,attemptNo,initNo,stage:state.phase,elapsedMs:Math.max(0,Math.round(now()-startedAt))};
  events=[...events,entry].slice(-READER_FRAME_TRACE_LIMIT);return entry;
 }
 function recordError(event,stage){
  const entry=record(event);lastError={event,stage,attemptNo,initNo,elapsedMs:entry.elapsedMs};
 }
 const clear=()=>{++timerSerial;if(timer!==null)clearTimer(timer);timer=null;};
 const publish=()=>onChange(snapshot());
 function arm(){
  clear();const attempt=state.attemptId,init=state.initId,serial=timerSerial;
  timer=setTimer(()=>{if(serial!==timerSerial||disposed)return;timer=null;if(state.attemptId!==attempt||state.initId!==init||state.phase==='ready')return;recordError('timeout',state.phase);state={...state,phase:'timeout'};publish();},timeoutMs);
 }
 function begin(){
  if(disposed)return false;
  attemptNo++;initNo=0;sentInit=null;
  state={revision,attemptId:newId(),initId:null,phase:'loading'};record('document_loading');arm();publish();return true;
 }
 function loaded(attemptId){
  if(disposed||attemptId!==state.attemptId)return null;
  initNo++;sentInit=null;state={...state,initId:newId(),phase:'initializing'};record('document_load');arm();publish();return identity();
 }
 function identity(){return {sourceRevision:revision,frameAttempt:state.attemptId,initId:state.initId};}
 function matches(value){return !disposed&&state.initId!==null&&value?.sourceRevision===revision&&value?.frameAttempt===state.attemptId&&value?.initId===state.initId;}
 function sent(value){
  if(!matches(value)||state.phase!=='initializing'||sentInit===state.initId)return false;
  sentInit=state.initId;record('initialize_sent');publish();return true;
 }
 function accept(action,value){
  if(!matches(value)||state.phase==='ready'||!['ready','reader-error'].includes(action))return false;
  if(action==='reader-error')recordError('initialization_error','initializing');
  clear();state={...state,phase:action==='ready'?'ready':'error'};if(action==='ready')record('handshake_ready');publish();return true;
 }
 function fail(attemptId){
  if(disposed||attemptId!==state.attemptId||state.phase==='ready')return false;
  recordError('frame_error',state.phase);clear();state={...state,phase:'error'};publish();return true;
 }
 return {begin,loaded,identity,matches,sent,accept,fail,snapshot,
  recover(){if(disposed||!['timeout','error'].includes(state.phase))return false;record('recovery_requested');return begin();},
  dispose(){disposed=true;clear();events=[];lastError=null;}};
}
export function sameReaderSource(a,b){
 return !!a&&!!b&&a.revision===b.revision&&a.layout===b.layout;
}
