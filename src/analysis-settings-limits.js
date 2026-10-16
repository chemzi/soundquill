// Optional model values are distinct from required application resource guards.
export const resourceDefaults={input_budget_bytes:1048576,max_output_bytes:2097152,stream_budget_bytes:67108864,request_timeout_seconds:900,idle_timeout_seconds:120};
export const resourceFields=[['input_budget_bytes','输入 UTF-8 字节',4096,16777216],['max_output_bytes','回答 UTF-8 字节',65536,16777216],['stream_budget_bytes','响应流字节',1048576,268435456],['request_timeout_seconds','单次请求总秒数',30,7200],['idle_timeout_seconds','无数据等待秒数',15,600]];
export function loadedLimits(value){
 return {...Object.fromEntries(resourceFields.map(([name])=>[name,value[name]??resourceDefaults[name]])),max_output_tokens:value.max_output_tokens??''};
}
export function settingsLimits(value){
 const output=value.max_output_tokens;
 return {...Object.fromEntries(resourceFields.map(([name])=>[name,value[name]===''?'':Number(value[name])])),max_output_tokens:output===null||typeof output==='string'&&!output.trim()?null:Number(output)};
}
