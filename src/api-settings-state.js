// Save feedback concerns local acknowledgement, never external authentication.
export const settingsMessages={
 loading:'正在连接本地服务…',empty:'尚未保存分析设置。填写后请点击“保存分析设置”。',
 loaded:'本次服务已有配置。',dirty:'设置已修改，尚未保存。',
 saving:'正在保存，等待本地服务确认…',saved:'保存成功；本次保存仅确认本地设置，不会因此请求外部 API。',
 failed:'保存失败：本地服务未确认设置。请检查服务连接和填写内容后重试；尚未发起模型请求。',
 unavailable:'分析设置读取失败：本地服务尚未连接。请检查服务状态。'
};
export function externalStatusMessage(config){
 const observation=config?.external_observation;
 if(!config?.configured||!config.text_upload_approved)return '未启用当前配置的文字发送许可。';
 if(!observation||observation.authorization_generation!==config.authorization_generation||observation.destination_fingerprint!==config.destination_fingerprint)return '当前配置尚无分层分析请求记录；保存设置不测试外部连接。';
 return ({pending:'当前配置的最近分层请求正在等待结果。',succeeded:'当前配置最近一次分层请求已返回，且通过结构与来源校验；不代表语义已核实。',invalid:'当前配置最近一次分层请求已返回，但未通过结构或来源校验。',failed:'当前配置最近一次分层请求失败；不沿用之前的成功状态。',timeout:'当前配置最近一次分层请求超时；连接可能仍在结束中。',cancelled:'当前配置最近一次分层请求已取消；不作为成功验证。'})[observation.state]||'当前配置暂无可确认的分层请求结果。';
}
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
