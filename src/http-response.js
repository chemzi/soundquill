// Local HTTP failures are not model JSON-format failures. Never echo HTML/text bodies.
export async function responseJSON(response){
 const type=(response.headers.get('content-type')||'').split(';')[0].trim().toLowerCase();
 const isJSON=type==='application/json'||type.endsWith('+json');let data;
 if(isJSON){try{data=await response.json();}catch{throw Object.assign(Error(`本地服务响应无效（HTTP ${response.status}），已有内容保留。`),{code:'invalid_local_response',status:response.status});}}
 if(!response.ok){
  const detail=data?.detail,code=data?.code||(detail&&typeof detail==='object'?detail.code:null);
  const message=code==='storage_full'?'本地存储空间不足，未能保存；请保留现有内容，暂停新分析。':code==='database_unavailable'?'本地数据库暂不可用，已有内容保留；请勿重复提交分析。':typeof detail==='string'?detail.slice(0,500):code==='budget_required'?'这份资料超过十万字，请确认分析预算。':`本地服务请求失败（HTTP ${response.status}），已有内容保留。`;
  throw Object.assign(Error(message),{status:response.status,code:code||'local_http_error',detail});
 }
 if(!isJSON)throw Object.assign(Error(`本地服务返回了非 JSON 数据（HTTP ${response.status}），已有内容保留。`),{code:'invalid_local_response',status:response.status});
 return data;
}
