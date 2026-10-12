// Ignore stale project/session/turn/generation streams and duplicate events.
export function acceptEvent(scope,event,lastSeq){
  for(const key of ['project_id','session_id','turn_id','generation_id'])if(event[key]!==scope[key])return false;
  return Number.isInteger(event.seq)&&event.seq>lastSeq;
}
export async function readEvents(response,onEvent,signal,{maxEventBytes=16777216}={}){
  if(!response.body)throw Error('事件流不可用。');
  if(!Number.isSafeInteger(maxEventBytes)||maxEventBytes<1||maxEventBytes>134217728)throw Error('事件预算无效。');
  const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true}),encoder=new TextEncoder();let buffer='';
  const parse=()=>{let newline;while((newline=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,newline);buffer=buffer.slice(newline+1);if(encoder.encode(line).length>maxEventBytes)throw Error('单个事件达到当前保护预算，请恢复连接。');if(line.trim())onEvent(JSON.parse(line));}if(encoder.encode(buffer).length>maxEventBytes)throw Error('单个事件达到当前保护预算，请恢复连接。');};
  try{while(!signal.aborted){const {done,value}=await reader.read();if(done){buffer+=decoder.decode();parse();break;}buffer+=decoder.decode(value,{stream:true});parse();}if(!signal.aborted&&buffer.trim())throw Error('事件流不完整，请恢复连接。');}
  finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
