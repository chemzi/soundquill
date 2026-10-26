"""Bounded structural diagnostics: never retain response text or exception strings."""
import json

class ContractError(ValueError):
    def __init__(self, code, path):
        self.code, self.path = code, path
        super().__init__(code + ' at ' + path)

def issue(error):
    if isinstance(error, ContractError):
        return {'code': error.code, 'path': error.path}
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
    if code=='rate_limit':return 'rate_limited'
    return code if code in {
        'invalid_output_json', 'credential_reflection', 'request_timeout',
        'rate_limited', 'authentication_failed', 'output_truncated',
        'input_budget_exceeded', 'output_budget_exceeded', 'api_http_error',
    } else 'provider_failed'

def safe_timing(provider):
    raw=getattr(provider,'last_response_diagnostics',None) or {}
    fields=('first_content_seconds','json_parse_seconds','gate_wait_seconds','effective_concurrency','provider_started_unix','provider_finished_unix')
    result={key:raw[key] for key in fields if type(raw.get(key)) in (int,float) and 0<=raw[key]<(1e12 if key.endswith('_unix') else 86400)}
    if type(raw.get('http_status')) is int and 100<=raw['http_status']<=599:result['http_status']=raw['http_status']
    return result
