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

def failure_code(error):
    code = getattr(error, 'code', '')
    # Normalize the existing production provider's HTTP 429 code.
    code={'rate_limit':'rate_limited','authentication':'authentication_failed','output_length':'output_truncated','http_error':'api_http_error'}.get(code,code)
    return code if code in {
        'invalid_output_json', 'credential_reflection', 'request_timeout',
        'rate_limited', 'authentication_failed', 'output_truncated',
        'input_budget_exceeded', 'output_budget_exceeded', 'api_http_error',
        'connection_failed','invalid_sse','stream_error','content_filtered',
    } else 'provider_failed'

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
    if failure_code(error) == 'input_budget_exceeded':
        actual = getattr(error, 'actual_input_bytes', None)
        limit = getattr(error, 'input_budget_bytes', None)
        if type(actual) is int and type(limit) is int and actual >= 0 and limit > 0:
            return (f'输入超限：本次请求 {actual:,} UTF-8 字节，上限 {limit:,} 字节；尚未发送。'
                    '请在“文件 → 分析服务”调整“输入 UTF-8 字节”，或缩短材料后重试。'
                    '这不是模型上下文 token 上限；不会自动分块。')
    return '分析请求失败；可重试此轮未成功项。'
