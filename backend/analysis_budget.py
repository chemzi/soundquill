"""Shared, explicit analysis limits; non-secret preferences may persist."""
DEFAULTS={'input_budget_bytes':1048576,'max_output_tokens':None,'max_output_bytes':2097152,
          'stream_budget_bytes':67108864,'request_timeout_seconds':900,'idle_timeout_seconds':120}
RANGES={'input_budget_bytes':(4096,16777216),'max_output_tokens':(1,262144),
        'max_output_bytes':(65536,16777216),'stream_budget_bytes':(1048576,268435456),
        'request_timeout_seconds':(30,7200),'idle_timeout_seconds':(15,600)}
LABELS={'input_budget_bytes':'输入UTF8字节','max_output_tokens':'输出token','max_output_bytes':'回答UTF8字节',
        'stream_budget_bytes':'响应流字节','request_timeout_seconds':'单次请求总秒数','idle_timeout_seconds':'无数据等待秒数'}

def budgets(values=None):
    values=values or {};result={}
    for name,default in DEFAULTS.items():
        value=values.get(name,default);low,high=RANGES[name]
        if name=='max_output_tokens' and (value is None or isinstance(value,str) and not value.strip()):
            result[name]=None;continue
        if type(value) is not int or not low<=value<=high:
            raise ValueError(f'{LABELS[name]}预算须为{low}至{high}。')
        result[name]=value
    if result['stream_budget_bytes']<result['max_output_bytes']:
        raise ValueError('响应流预算不能小于回答字节预算。')
    if result['idle_timeout_seconds']>result['request_timeout_seconds']:
        raise ValueError('无数据等待不能超过单次请求总时限。')
    return result
