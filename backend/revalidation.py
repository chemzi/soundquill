"""Local validation of an existing complete answer; no provider or DB writes."""
import hashlib,json
from .long_analysis import encode,original_sources,checked_report
from .analysis_budget import DEFAULTS,RANGES

def recovery_key(document):
    draft=(document.get('partial_result') or {}).get('draft') or {};raw=draft.get('text')
    if not isinstance(raw,str):return None
    return hashlib.sha256(encode({'project':document['project_id'],'generation':document['generation_id'],
        'source':document.get('transcript_digest'),'draft':hashlib.sha256(raw.encode()).hexdigest(),'validator_version':1}).encode()).hexdigest()

def revalidate_received(document,transcript):
    if document.get('state')!='failed' or document.get('error_code') not in (None,'analysis_failed','citation_limit','missing_citations','citation_mismatch','invalid_claim','invalid_analysis_structure','invalid_citation'):
        raise ValueError('仅重新校验完整收到后被引用校验拒绝的回答；取消、断流或预算截断草稿仍保持未完成。')
    coverage=document.get('coverage') or {}
    if coverage.get('mode')!='full' or coverage.get('source_chunks')!=1:
        raise ValueError('这是分块中途草稿，不能重新标为全文回答；原部分结果保持。')
    digest=hashlib.sha256(encode(transcript).encode()).hexdigest()
    if digest!=document.get('transcript_digest'):raise ValueError('原文已变化，不能把旧草稿重新绑定到当前来源。')
    draft=(document.get('partial_result') or {}).get('draft') or {};raw=draft.get('text')
    limit=coverage.get('max_output_bytes',DEFAULTS['max_output_bytes'])
    if type(limit) is not int or not RANGES['max_output_bytes'][0]<=limit<=RANGES['max_output_bytes'][1]:raise ValueError('原回答预算无效，未恢复。')
    if not isinstance(raw,str) or not raw or len(raw.encode('utf-8'))>limit:raise ValueError('保留草稿为空或超过原回答预算，未恢复。')
    try:output=json.loads(raw)
    except ValueError:raise ValueError('保留草稿不是完整JSON，不能恢复成已核验结果。') from None
    result=checked_report(output,original_sources(transcript),limit)
    result.update(coverage=coverage,accuracy_status='requires-human-review',source='existing-answer-local-revalidation')
    return {'revalidation_id':recovery_key(document),'project_id':document['project_id'],'origin_generation_id':document['generation_id'],
            'transcript_digest':digest,'draft_sha256':hashlib.sha256(raw.encode()).hexdigest(),'state':'locally_revalidated',
            'original_state':document['state'],'new_api_calls':0,'regenerated':False,'result':result}
