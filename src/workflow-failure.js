// Render fixed categories only; raw provider errors may contain private text.
const reasons={report_budget_exceeded:'模型报告超过回答字节保护上限，未截断或发布。',
 request_input_limit:'实际请求超过输入字节保护上限，该次请求未发送；此前已核对的分块结果保留。',
 request_authorization_limit:'达到本轮已授权的请求次数，该次请求未发送；此前已核对的分块结果保留。',
 http_error:'供应商返回失败 HTTP 状态。',authentication:'供应商认证或权限失败。',rate_limit:'供应商限流。',
 connection_failed:'连接中断或无数据等待超时。',request_timeout:'请求达到应用总时限。',
 output_length:'模型达到输出 token 上限，回答尚未完整。',output_byte_limit:'回答达到应用 UTF-8 字节上限。',
 oversized_stream:'响应流达到应用字节上限。',oversized_event:'单个响应事件达到保护上限。',
 invalid_output_json:'未收到完整有效的 JSON 回答。',invalid_sse:'响应流格式无效。',incomplete_stream:'响应流中断，尚未完整接收。',
 inconsistent_stream:'供应商在明确结束后继续输出正文，或返回矛盾的结束原因；回答保持失败，未发布。',
 stream_error:'供应商响应流报告错误。',content_filtered:'供应商未正常完成内容。',provider_finish_error:'供应商未正常完成回答。',
 credential_reflection:'回答触发凭据保护，内容未发布。',worker_start_failed:'分析工作器未能启动，未发送该阶段请求。',
 citation_mismatch:'引用不存在或引文与来源不匹配。',missing_citations:'结论缺少来源引用。',citation_limit:'引用数量超过保护上限。',
 invalid_citation:'引用结构无效。',invalid_claim:'结论文字无效。',invalid_analysis_structure:'模型回答结构无效。',
 invalid_uncertainty:'不确定性说明无效。',missing_uncertainty:'资料不足但缺少说明。',merge_citation_mismatch:'合并引用不在已核对的分块报告中。'};
const stages={preparation:'准备阶段',analysis_processing:'分析处理阶段',request_preflight:'发送前检查阶段',provider_response:'供应商响应阶段',output_parsing:'响应解析阶段',report_validation:'报告校验阶段',result_persistence:'结果保存阶段',worker_start:'工作器启动阶段'};
export const workflowStates={armed:'自动阶段已开启',completed:'自动阶段已完成',completed_with_failure:'自动阶段已结束，部分阶段失败',cancelled:'自动阶段已停止',superseded:'来源已变化，旧阶段已停止',interrupted:'自动阶段已中断'};
export function phaseFailure(entry){
 if(!['failed','cancelled','interrupted'].includes(entry?.state))return null;
 const reason=entry.state==='cancelled'?'本阶段已停止。':entry.state==='interrupted'?'本阶段已中断，结果尚未完成。':Object.hasOwn(reasons,entry.error_code)?reasons[entry.error_code]:'本阶段失败；该记录未保存可用的具体原因。';
 const details=[];
 if(Object.hasOwn(stages,entry.failure_stage))details.push(stages[entry.failure_stage]);
 if(Number.isInteger(entry.http_status)&&entry.http_status>=100&&entry.http_status<=599)details.push(`HTTP ${entry.http_status}`);
 if(entry.error_code==='report_budget_exceeded'&&[entry.report_actual_bytes,entry.report_limit_bytes].every(v=>Number.isSafeInteger(v)&&v>=0&&v<=268435456))details.push(`${entry.report_budget_kind==='intermediate'?'中间报告':'报告'} ${entry.report_actual_bytes} / ${entry.report_limit_bytes} UTF-8 字节（实际 / 上限）`);
 if(entry.error_code==='request_input_limit'&&[entry.request_actual_bytes,entry.request_limit_bytes].every(v=>Number.isSafeInteger(v)&&v>=0&&v<=268435456))details.push(`待发送请求 ${entry.request_actual_bytes} / ${entry.request_limit_bytes} UTF-8 字节（实际 / 上限）`);
 if(Number.isSafeInteger(entry.failure_call_index)&&entry.failure_call_index>0&&entry.failure_call_index<=4095)details.push(`第 ${entry.failure_call_index} 次请求`);
 return {reason,detail:details.join(' · '),next:'不会自动重试。重新读取状态只读已保存记录，不会重发分析。'};
}
