// Ignore stale project/session/turn/generation streams and duplicate events.
export function acceptEvent(scope,event,lastSeq){
  for(const key of ['project_id','session_id','turn_id','generation_id'])if(event[key]!==scope[key])return false;
  return Number.isInteger(event.seq)&&event.seq>lastSeq;
}
export async function readGeneration(response,scope,signal,{maxBytes=41943040}={}){
 if(!response.ok)throw Error('无法读取本轮持久化状态。');
 if(!response.body||!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>41943040)throw Error('持久化结果预算无效。');
 const declared=Number(response.headers.get('Content-Length'));if(Number.isFinite(declared)&&declared>maxBytes){await response.body.cancel();throw Error('持久化结果超过保护预算。');}
 const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true}),parts=[];let count=0;
 try{while(!signal.aborted){const {done,value}=await reader.read();if(done){parts.push(decoder.decode());break;}count+=value.byteLength;if(count>maxBytes)throw Error('持久化结果超过保护预算。');parts.push(decoder.decode(value,{stream:true}));}if(signal.aborted)throw Error('读取已停止。');const document=JSON.parse(parts.join(''));for(const key of ['project_id','session_id','turn_id','generation_id'])if(document[key]!==scope[key])throw Error('持久化结果身份不匹配。');return document;}
 finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export async function readEvents(response,onEvent,signal,{maxEventBytes=16777216}={}){
  if(!response.body)throw Error('事件流不可用。');
  if(!Number.isSafeInteger(maxEventBytes)||maxEventBytes<1||maxEventBytes>134217728)throw Error('事件预算无效。');
  const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true}),encoder=new TextEncoder();let buffer='';
  const parse=()=>{let newline;while((newline=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,newline);buffer=buffer.slice(newline+1);if(encoder.encode(line).length>maxEventBytes)throw Error('单个事件达到当前保护预算，请恢复连接。');if(line.trim())onEvent(JSON.parse(line));}if(encoder.encode(buffer).length>maxEventBytes)throw Error('单个事件达到当前保护预算，请恢复连接。');};
  try{while(!signal.aborted){const {done,value}=await reader.read();if(done){buffer+=decoder.decode();parse();break;}buffer+=decoder.decode(value,{stream:true});parse();}if(!signal.aborted&&buffer.trim())throw Error('事件流不完整，请恢复连接。');}
  finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
