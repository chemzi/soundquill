"""Bounded structural diagnostics: never retain response text or exception strings."""
import json, math

def _bounded_detail(detail):
    out = {}
    for key, value in list((detail or {}).items())[:8]:
        if isinstance(value, (int, float)) or (isinstance(value, str) and len(value) <= 32):
            out[str(key)[:32]] = value
    return out


class ContractError(ValueError):
    """Contract violation. ``detail`` holds bounded numbers/tokens only (safe to log).

    ``related`` carries further independent violations found in the same reply,
    so the single bounded repair attempt can fix all of them at once.
    """

    def __init__(self, code, path, detail=None):
        self.code, self.path = code, path
        self.detail = _bounded_detail(detail)
        self.related = []
        super().__init__(f'{code} at {path}')


def issue(error):
    """Bounded diagnostic row for an exception (never contains prompts or source text)."""
    if isinstance(error, ContractError):
        row = {'code': error.code, 'path': error.path}
        if error.detail:
            row['detail'] = dict(error.detail)
        if error.related:
            row['related'] = [issue(e) for e in error.related]
        return row
    if isinstance(error, json.JSONDecodeError):
        return {'code': 'invalid_json', 'path': '$'}
    return {'code': 'invalid_structure', 'path': '$'}


def safe_usage(provider):
    raw = (getattr(provider, 'last_response_diagnostics', None) or {}).get('usage')
    if not isinstance(raw, dict):
        return None
    # Never copy arbitrary provider fields, which may echo submitted material.
    return {key: raw[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
            if type(raw.get(key)) is int and raw[key] >= 0}

_PROVIDER_FAILURE_CODES = {
    'rate_limit': 'rate_limited',
    'authentication': 'authentication_failed',
    'output_length': 'output_truncated',
    'output_byte_limit': 'output_budget_exceeded',
    'http_error': 'api_http_error',
}

_PROVIDER_FAILURE_MESSAGES = {
    'invalid_output_json': '分析服务未返回完整有效的 JSON。',
    'credential_reflection': '回复触发了凭据保护，内容未发布。',
    'request_timeout': '分析请求超时。请手动重试未完成项。',
    'rate_limited': '分析服务限流。请稍后手动重试。',
    'authentication_failed': '分析服务认证或权限校验失败{httpStatus}。请核对分析服务配置。',
    'output_truncated': '模型达到输出 token 上限，回答未完成。',
    'input_budget_exceeded': '请求超过输入字节上限，尚未发送。',
    'output_budget_exceeded': '模型回答超过应用的输出字节上限。',
    'api_http_error': '分析服务返回 HTTP 错误{httpStatus}。本次请求未自动重试。',
    'connection_failed': '与分析服务的连接中断或等待数据超时。请手动重试未完成项。',
    'invalid_sse': '分析服务的响应流格式无效。',
    'stream_error': '分析服务的响应流报告错误。',
    'inconsistent_stream': '分析服务返回的响应流与结束标记不一致。',
    'incomplete_stream': '分析服务的响应流在回答完成前结束。',
    'oversized_event': '分析服务的单个响应事件超过字节上限。',
    'oversized_stream': '分析服务的响应流超过字节上限。',
    'content_filtered': '回答被分析服务的内容过滤机制中止。',
    'provider_finish_error': '分析服务报告模型未正常完成回答。',
    'provider_failed': '分析请求失败。可手动重试未完成项。',
}


def failure_code(error):
    raw_code = getattr(error, 'code', '')
    code = _PROVIDER_FAILURE_CODES.get(raw_code, raw_code)
    return code if code in _PROVIDER_FAILURE_MESSAGES else 'provider_failed'

def safe_timing(provider):
    raw=getattr(provider,'last_response_diagnostics',None) or {}
    timing={**raw,**(getattr(provider,'call_timing',None) or {})}
    fields=('first_content_seconds','first_byte_seconds','last_data_seconds','json_parse_seconds','gate_wait_seconds','effective_concurrency','gate_wait_started_unix','provider_started_unix','provider_finished_unix','gate_released_unix','cancel_observed_unix','transport_cleanup_started_unix','transport_cleanup_finished_unix')
    result={key:timing[key] for key in fields if type(timing.get(key)) in (int,float) and math.isfinite(timing[key]) and 0<=timing[key]<(1e12 if key.endswith('_unix') else 86400)}
    if type(raw.get('http_status')) is int and 100<=raw['http_status']<=599:result['http_status']=raw['http_status']
    for key in ('received_bytes','answer_bytes'):
        if type(raw.get(key)) is int and 0<=raw[key]<=9223372036854775807:result[key]=raw[key]
    choices={'phase':{'waiting_gate','requesting','provider_ended','released','not_admitted'},
        'transport_end':{'not_started','reading','done','eof','request_timeout','idle_timeout','connect_timeout','read_timeout','write_timeout','pool_timeout','tail_timeout','tail_byte_limit','stream_byte_limit','http_error','connection_error','cancelled','not_admitted','model_finish_error','inconsistent_stream'},
        'model_finish_reason':{'stop','length','content_filter','tool_calls','function_call','other'},'json_parse_status':{'not_attempted','invalid','complete'}}
    for key,allowed in choices.items():
        if isinstance(timing.get(key),str) and timing[key] in allowed:result[key]=timing[key]
    return result


def failure_message(error):
    # Only format trusted numeric fields. Never expose arbitrary exceptions,
    # provider response bodies, source text, or credentials.
    code = failure_code(error)
    if code == 'input_budget_exceeded':
        actual = getattr(error, 'actual_input_bytes', None)
        limit = getattr(error, 'input_budget_bytes', None)
        if type(actual) is int and type(limit) is int and actual >= 0 and limit > 0:
            return (f'输入超限：本次请求 {actual:,} UTF-8 字节，上限 {limit:,} 字节，尚未发送。'
                    '请在“文件 → 分析服务”调整“输入 UTF-8 字节”，或缩短材料后重试。'
                    '超出此限制时不会自动分块。')
    status = getattr(error, 'http_status', None)
    http_status = f'（HTTP {status}）' if type(status) is int and 100 <= status <= 599 else ''
    return _PROVIDER_FAILURE_MESSAGES[code].format(httpStatus=http_status)
