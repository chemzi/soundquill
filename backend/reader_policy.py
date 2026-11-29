"""User-visible automatic analysis policy, independent of token/price estimates."""
LIMIT=100000
DEFAULTS={'auto_start':True,'preanalysis':True,'deep_thinking':False,'reader_concurrency':4,'adaptive_concurrency':True}

def preferences(existing,payload=None):
    value={k:existing.get(k,v) for k,v in DEFAULTS.items()}
    # The legacy UI only offered a fixed two-slot default. The user's requested
    # concurrency redesign migrates that default; subsequent explicit choices persist.
    if 'adaptive_concurrency' not in existing and existing.get('reader_concurrency',2)==2:value['reader_concurrency']=4
    for key,default in DEFAULTS.items():
        if payload is not None and key in payload:
            candidate=payload[key]
            if key=='reader_concurrency':
                if type(candidate) is not int or candidate not in (1,2,4,8):raise ValueError('并发数请选择1、2、4或8。')
            elif type(candidate) is not bool:raise ValueError('自动分析选项必须为布尔值。')
            value[key]=candidate
    return value

def character_count(source):
    return sum(not char.isspace() for unit in source['units'] for char in unit['full'])

def budget(source):
    count=character_count(source);n=len(source['units'])
    return dict(characters=count,threshold=LIMIT,confirmationRequired=count>LIMIT,
        counting='原始来源正文的非空白 Unicode 字符，含标点；不含字幕序号和时码。不是 token。',
        normalRequests=2*n+1,maxRequests=4*n+2,price=None)

def transcript_budget(transcript):
    from .reader_contract import source_document
    return budget(source_document(transcript))

def require_budget(transcript,payload):
    from fastapi import HTTPException
    policy=transcript_budget(transcript)
    if policy['confirmationRequired'] and payload.get('budget_approved') is not True:
        raise HTTPException(428,'正文 '+str(policy['characters'])+' 个非空白字符，超过十万字，请确认长文预算。价格未知。')
    return policy
