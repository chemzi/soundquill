// Local document lifecycle only. No request, analysis or persistence dependency.
export const READER_FRAME_TIMEOUT_MS=15000;
export function createReaderFrameSession({revision,onChange,setTimer=setTimeout,clearTimer=clearTimeout,newId=()=>crypto.randomUUID(),timeoutMs=READER_FRAME_TIMEOUT_MS}){
 let state={revision,attemptId:null,initId:null,phase:'idle'},timer=null,timerSerial=0,disposed=false;
 const snapshot=()=>({...state});
 const clear=()=>{++timerSerial;if(timer!==null)clearTimer(timer);timer=null;};
 const publish=()=>onChange(snapshot());
 function arm(){
  clear();const attempt=state.attemptId,init=state.initId,serial=timerSerial;
  timer=setTimer(()=>{if(serial!==timerSerial||disposed)return;timer=null;if(state.attemptId!==attempt||state.initId!==init||state.phase==='ready')return;state={...state,phase:'timeout'};publish();},timeoutMs);
 }
 function begin(){
  if(disposed)return false;
  state={revision,attemptId:newId(),initId:null,phase:'loading'};arm();publish();return true;
 }
 function loaded(attemptId){
  if(disposed||attemptId!==state.attemptId)return null;
  state={...state,initId:newId(),phase:'initializing'};arm();publish();return identity();
 }
 function identity(){return {sourceRevision:revision,frameAttempt:state.attemptId,initId:state.initId};}
 function matches(value){return !disposed&&state.initId!==null&&value?.sourceRevision===revision&&value?.frameAttempt===state.attemptId&&value?.initId===state.initId;}
 function accept(action,value){
  if(!matches(value)||state.phase==='ready'||!['ready','reader-error'].includes(action))return false;
  clear();state={...state,phase:action==='ready'?'ready':'error'};publish();return true;
 }
 function fail(attemptId){
  if(disposed||attemptId!==state.attemptId||state.phase==='ready')return false;
  clear();state={...state,phase:'error'};publish();return true;
 }
 return {begin,loaded,identity,matches,accept,fail,snapshot,
  recover(){return !disposed&&['timeout','error'].includes(state.phase)?begin():false;},
  dispose(){disposed=true;clear();}};
}
