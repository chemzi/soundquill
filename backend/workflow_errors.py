"""Persist only fixed error categories and bounded non-secret diagnostics."""
from .reader_diagnostics import failure_message

MESSAGES={
 'input_budget_exceeded':'输入超过 UTF-8 字节保护上限；尚未发送。请调整输入限制或缩短材料。',
 'report_budget_exceeded':'模型报告超过回答字节保护上限，未截断或发布。',
 'request_input_limit':'实际请求超过输入字节保护上限，该次请求未发送；此前已核对的分块结果保留。',
 'request_authorization_limit':'达到本轮已授权的请求次数，该次请求未发送；此前已核对的分块结果保留。',
 'invalid_analysis_structure':'模型回答结构无效，未发布结果。',
 'invalid_qa_answer':'问答未返回可用正文。',
 'invalid_uncertainty':'模型回答的不确定性说明无效。','missing_uncertainty':'资料不足但缺少说明。',
 'invalid_claim':'结论文字无效。','missing_citations':'结论缺少来源引用。',
 'citation_limit':'引用数量超过应用保护上限。','invalid_citation':'引用结构无效。',
 'citation_mismatch':'引用不存在或引文与来源不匹配。','merge_citation_mismatch':'合并引用不在已核对的分块报告中。',
 'http_error':'供应商返回失败HTTP状态，未自动重试。','authentication':'供应商认证或权限失败。',
 'rate_limit':'供应商限流，未自动重试。','connection_failed':'连接中断或无数据等待超时。',
 'request_timeout':'请求达到应用总时限。','invalid_output_json':'未收到完整有效的JSON回答。',
 'invalid_sse':'响应流格式无效。','stream_error':'供应商响应流报告错误。',
 'inconsistent_stream':'供应商结束后的响应内容或结束原因不一致，回答保持未验证。',
 'output_length':'模型达到输出token上限，回答尚未完整。','output_byte_limit':'回答达到应用UTF8字节上限。',
 'oversized_stream':'响应流达到应用字节上限。','oversized_event':'单个响应事件达到保护上限。',
 'incomplete_stream':'响应流中断，尚未完整接收。','content_filtered':'供应商未正常完成内容。',
 'provider_finish_error':'供应商未正常完成回答。','credential_reflection':'回答触发凭据保护，内容未发布。',
 'worker_start_failed':'分析工作器未能启动，未发送该阶段请求。',
 'cancelled':'本阶段已停止。','analysis_failed':'本阶段处理失败，未记录可用的具体原因。'}
STAGES={'preparation','analysis_processing','request_preflight','provider_response','output_parsing','report_validation','result_persistence','worker_start'}

def failure_details(error,stage='preparation'):
    code=getattr(error,'code',None)
    if isinstance(error,InterruptedError):code='cancelled'
    if not isinstance(code,str) or code not in MESSAGES:code='analysis_failed'
    selected=getattr(error,'failure_stage',None)
    if not isinstance(selected,str) or selected not in STAGES:
        selected='provider_response' if code in ('http_error','authentication','rate_limit','connection_failed','request_timeout','inconsistent_stream') else 'output_parsing' if code in ('invalid_output_json','invalid_sse','incomplete_stream') else stage
    value={'error_code':code,'error_message':MESSAGES[code],'failure_stage':selected if selected in STAGES else 'preparation'}
    if code=='input_budget_exceeded':
        value['error_message']=failure_message(error)
        value['failure_stage']='request_preflight'
    status=getattr(error,'http_status',None)
    value['http_status']=status if type(status) is int and 100<=status<=599 else None
    retry=getattr(error,'retryable',None);value['retryable']=retry if type(retry) is bool else False
    after=getattr(error,'retry_after_s',None)
    value['retry_after_s']=after if type(after) in (int,float) and 0<=after<=3600 else None
    for name in ('report_limit_bytes','report_actual_bytes','request_limit_bytes','request_actual_bytes','failure_call_index'):
        number=getattr(error,name,None)
        if type(number) is int and 0<=number<=268435456:value[name]=number
    kind=getattr(error,'report_budget_kind',None)
    if kind in ('intermediate','final'):value['report_budget_kind']=kind
    return value
