// Save feedback concerns local acknowledgement, never external authentication.
export const settingsMessages={
 loading:'正在连接本地服务…',empty:'尚未保存分析设置。填写后请点击“保存分析设置”。',
 loaded:'本次服务已有配置；尚未测试外部连接。',dirty:'设置已修改，尚未保存。',
 saving:'正在保存，等待本地服务确认…',saved:'保存成功；本地服务已确认，尚未请求或验证外部 API。',
 failed:'保存失败：本地服务未确认设置。请检查服务连接和填写内容后重试；尚未发起模型请求。',
 unavailable:'分析设置读取失败：本地服务尚未连接。请检查服务状态。'
};
export async function saveAnalysisSettings(request,payload,notify){
 notify('saving');
 try{
  const value=await request('/api/settings/analysis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  if(value?.configured!==true||typeof value.completion_url!=='string'||!value.completion_url)throw Error('No local acknowledgement');
  notify('saved');return value;
 }catch{
  // Never publish exceptions or reflected form values, which may contain a key.
  notify('failed');return null;
 }
}
