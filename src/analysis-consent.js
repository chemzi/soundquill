// Every request remains bound to its exact preview; setup consent is checked separately.
export function bindAnalysisConsent(payload,preview){
 for(const field of ['transcript_digest','analysis_plan_digest'])if(typeof preview[field]!=='string'||!preview[field])throw Error('本地服务未提供完整分析计划，请使用与此界面匹配的服务版本。');
 if(!preview.destination?.configured||!preview.destination.destination_fingerprint)throw Error('请先配置本次分析服务。');
 return {...payload,allow_text_upload:true,destination_fingerprint:preview.destination.destination_fingerprint,transcript_digest:preview.transcript_digest,analysis_plan_digest:preview.analysis_plan_digest};
}
export function analysisStageLabel(event,fallback){
 const names={waiting_gpu:'等待分析服务',waiting_api:'等待分析服务',generating:'生成回答',chunk_analysis:'逐块分析原文',merge:'合并已验证归纳',validating:'核对来源',saving:'保存结果'};
 const key=event?.stage_name||fallback;
 const level=key==='merge'&&Number.isInteger(event?.level)&&event.level>0?` · 第 ${event.level} 层`:'';
 return (names[key]||'正在分析')+level;
}
