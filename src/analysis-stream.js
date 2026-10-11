// Ignore stale project/session/turn/generation streams and duplicate events.
export function acceptEvent(scope,event,lastSeq){
  for(const key of ['project_id','session_id','turn_id','generation_id'])if(event[key]!==scope[key])return false;
  return Number.isInteger(event.seq)&&event.seq>lastSeq;
}
export async function readEvents(response,onEvent,signal){
  if(!response.body)throw Error('事件流不可用。');
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
  try{while(!signal.aborted){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});if(buffer.length>150000)throw Error('事件流超过限制。');let newline;while((newline=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,newline);buffer=buffer.slice(newline+1);if(line.trim())onEvent(JSON.parse(line));}}if(!signal.aborted&&buffer.trim())throw Error('事件流不完整，请恢复连接。');}
  finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
