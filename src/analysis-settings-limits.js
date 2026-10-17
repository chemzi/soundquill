// Empty controls inherit engineering guards; only explicitly edited values are patched.
export const resourceDefaults={input_budget_bytes:1048576,max_output_bytes:2097152,stream_budget_bytes:67108864,request_timeout_seconds:900,idle_timeout_seconds:120};
export const resourceFields=[['input_budget_bytes','输入 UTF-8 字节',4096,16777216],['max_output_bytes','回答 UTF-8 字节',65536,16777216],['stream_budget_bytes','响应流字节',1048576,268435456],['request_timeout_seconds','单次请求总秒数',30,7200],['idle_timeout_seconds','无数据等待秒数',15,600]];
export function loadedLimits(value){
 const overrides=value.resource_overrides||{};
 return {...Object.fromEntries(resourceFields.map(([name])=>[name,overrides[name]??''])),max_output_tokens:value.max_output_tokens??''};
}
export function settingsLimits(value,edited=[]){
 const allowed=new Set([...resourceFields.map(([name])=>name),'max_output_tokens']);
 return Object.fromEntries([...edited].filter(name=>allowed.has(name)).map(name=>{
  const raw=value[name];
  return [name,raw===null||typeof raw==='string'&&!raw.trim()?null:Number(raw)];
 }));
}
export function recommendedLimits(value={}){
 return {...resourceDefaults,...Object.fromEntries(resourceFields.filter(([name])=>Number.isFinite(value.recommended_limits?.[name])).map(([name])=>[name,value.recommended_limits[name]]))};
}
