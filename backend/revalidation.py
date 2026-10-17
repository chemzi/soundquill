"""Local validation of an existing complete answer; no provider or DB writes."""
import hashlib,json
from .long_analysis import encode,original_sources,checked_report,AnalysisPlan
from .analysis_budget import DEFAULTS,RANGES
from .citation_diagnostics import report_for_document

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
    report=report_for_document(document,transcript)
    # A closed old JSON never proves the provider's completion or request scope.
    result.update(source_complete=report['response']['completion']=='complete' and report['response']['scope']=='full',
                  completion_status=report['response']['completion'])
    return {'revalidation_id':recovery_key(document),'project_id':document['project_id'],'origin_generation_id':document['generation_id'],
            'transcript_digest':digest,'draft_sha256':hashlib.sha256(raw.encode()).hexdigest(),'state':'locally_revalidated',
            'original_state':document['state'],'new_api_calls':0,'regenerated':False,'result':result,'validation_report':report}

def revalidate_received_chunk(document,transcript,history=()):
    """Read-only recovery of a proven first map from the legacy v3 plan only."""
    coverage=document.get('coverage') or {};partial=document.get('partial_result') or {};progress=document.get('progress') or {}
    draft=partial.get('draft') or {}
    if (document.get('state')!='failed' or document.get('error_code') not in ('analysis_failed','report_budget_exceeded') or
        coverage.get('mode')!='full-chunked' or type(coverage.get('source_chunks')) is not int or coverage['source_chunks']<=1 or
        partial.get('complete') is not False or partial.get('completed_source_chunks')!=0 or partial.get('verified_reports')!=[] or
        partial.get('total_source_chunks')!=coverage['source_chunks'] or draft.get('validated') is not False or draft.get('format')!='json-draft' or
        progress.get('phase')!='map' or progress.get('call_index')!=1 or progress.get('completed_units')!=0 or progress.get('total_units')!=coverage['source_chunks']):
        raise ValueError('缺少首个来源块与失败调用的完整绑定，不能恢复。')
    digest=hashlib.sha256(encode(transcript).encode()).hexdigest()
    if digest!=document.get('transcript_digest'):raise ValueError('来源已变化。')
    limits={name:coverage[name] for name in DEFAULTS if name in coverage}
    limits['max_output_tokens']=coverage.get('max_output_tokens_per_call')
    if set(limits)!=set(DEFAULTS):raise ValueError('原始保护参数不完整。')
    from .analysis_budget import budgets
    limits=budgets(limits)
    plan=AnalysisPlan(transcript,document['question'],document['template_snapshot'],history,
        limits['input_budget_bytes'],limits['max_output_tokens'],limits['max_output_bytes'],limits,pipeline_version=3)
    if plan.digest!=document.get('analysis_plan_digest') or plan.coverage!=coverage:raise ValueError('原始分析计划不能精确重建。')
    raw=draft.get('text')
    if not isinstance(raw,str) or not raw or len(raw.encode())>limits['max_output_bytes']:raise ValueError('保留回答为空或超过原保护上限。')
    try:output=json.loads(raw)
    except ValueError:raise ValueError('保留回答不是完整JSON。') from None
    result=checked_report(output,plan.scoped_sources(plan.chunks[0]),limits['max_output_bytes'])
    result.update(analysis_scope='first-source-chunk',source_complete=False,accuracy_status='requires-human-review',completion_status='unknown')
    return dict(state='locally_revalidated_partial',project_id=document['project_id'],origin_generation_id=document['generation_id'],
        transcript_digest=digest,analysis_plan_digest=plan.digest,draft_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        completed_source_chunks=1,total_source_chunks=len(plan.chunks),new_api_calls=0,regenerated=False,result=result,
        validation_report=report_for_document(document,transcript))
