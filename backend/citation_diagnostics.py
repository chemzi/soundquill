"""Bounded, local-only reference diagnostics. Never decides publication success."""
import copy
import hashlib
import json

SNAPSHOT_BYTES=16*1024*1024
REPORT_BYTES=2*1024*1024
GENERATION_BYTES=32*1024*1024
PUBLIC_BYTES=4*1024*1024
MAX_CALLS=4095

def encode(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def size(value):return len(encode(value).encode('utf-8'))
def digest(value):return hashlib.sha256(encode(value).encode('utf-8')).hexdigest()
def response_digest(raw):return hashlib.sha256(raw.encode('utf-8')).hexdigest() if isinstance(raw,str) else None

def minimal_snapshot(transcript):
    return {**{key:copy.deepcopy(transcript[key]) for key in ('duration','source_type','timestamp_source') if key in transcript},
            'segments':[{key:copy.deepcopy(segment.get(key)) for key in ('text','start','end')}
                        for segment in transcript.get('segments',[])]}

def save_snapshot(document,transcript):
    """Diagnostic capacity is advisory to this helper, never to the model call."""
    try:
        value=minimal_snapshot(transcript);document['analysis_source_snapshot_digest']=digest(value)
        if size(value)<=SNAPSHOT_BYTES:document['analysis_source_snapshot']=value
        else:document['analysis_source_snapshot_omitted_reason']='diagnostic_snapshot_limit'
    except Exception:document['analysis_source_snapshot_omitted_reason']='diagnostic_unavailable'

def provider_diagnostics(value):
    """Keep fixed enums and numeric usage only; never retain arbitrary errors."""
    value=value if isinstance(value,dict) else {};result={}
    enums={'model_finish_reason':{'stop','length','content_filter','tool_calls','function_call','unknown'},
           'transport_end':{'not_started','reading','done','eof','http_error','connection_error','idle_timeout',
                            'request_timeout','tail_timeout','tail_byte_limit','stream_byte_limit','model_finish_error',
                            'inconsistent_stream','invalid_sse','oversized_event','stream_error','output_byte_limit',
                            'aborted','tail_error','cancelled','incomplete','done_without_stop'},
           'json_parse_status':{'not_attempted','complete','invalid','unknown'}}
    for key,allowed in enums.items():
        item=value.get(key);result[key]=item if isinstance(item,str) and item in allowed else None
    for key in ('http_status','received_bytes','answer_bytes'):
        item=value.get(key)
        if type(item) is int and 0<=item<=268435456 and (key!='http_status' or 100<=item<=599):result[key]=item
    usage=value.get('usage');result['usage']=None
    if isinstance(usage,dict):
        result['usage']={key:item for key,item in usage.items() if key in
            ('prompt_tokens','completion_tokens','total_tokens','input_tokens','output_tokens','cached_tokens','reasoning_tokens')
            and type(item) is int and 0<=item<=2**63-1}
    request=value.get('request') or {};request=request if isinstance(request,dict) else {}
    result['request']={'max_tokens_sent':request.get('max_tokens_sent') if type(request.get('max_tokens_sent')) is bool else None,
                       'max_tokens':request.get('max_tokens') if type(request.get('max_tokens')) is int and request['max_tokens']>=0 else None}
    return result

def completion(value):
    reason=value.get('model_finish_reason');parsed=value.get('json_parse_status')
    if value.get('transport_end')=='inconsistent_stream':return 'incomplete'
    if reason=='stop' and parsed in ('complete','parsed'):return 'complete'
    if reason and reason not in ('stop','unknown') or value.get('transport_end') in ('cancelled','incomplete','done_without_stop'):
        return 'incomplete'
    return 'unknown'

def empty_report(identity=None,binding=None,reason='response_missing',metadata=None,scope='unknown'):
    evidence=provider_diagnostics(metadata)
    return {'schema_version':1,'status':'unavailable','identity':identity or {},
            'source_binding':binding or {'kind':'missing','digest':None,'expected_digest':None},
            'response':{'sha256':(identity or {}).get('response_sha256'),'completion':completion(evidence),'scope':scope},
            'points':[],'counts':dict(points_total=0,points_matched=0,points_failed=0,citations_total=0,citations_matched=0,citations_failed=0),
            'issues':[reason],'uncertainty':None}

def _range(start,end):return {'start_index':start,'end_index':end}

def compact_report(report,reason='diagnostic_detail_limit'):
    result={key:copy.deepcopy(value) for key,value in report.items() if key not in ('points','omitted_point_ranges','uncertainty')}
    result.update(uncertainty=None,uncertainty_omitted=bool(report.get('uncertainty')))
    result.update(points=[],details_omitted_reason=reason,omitted_point_ranges=[_range(0,report.get('counts',{}).get('points_total',0))])
    result['issues']=list(dict.fromkeys(result.get('issues',[])+[reason]));return result

def _point(point,index,sources,ranges,allowed,max_claim_chars):
    claim=point.get('claim') if isinstance(point,dict) else None
    citations=point.get('citations') if isinstance(point,dict) else None
    result={'index':index,'claim':claim if isinstance(claim,str) else None,'status':'matched','citations':[],'issues':[]}
    if not isinstance(claim,str) or not claim.strip() or len(claim)>max_claim_chars:result['issues'].append('invalid_claim')
    if not isinstance(citations,list) or not citations:result['issues'].append('missing_citations');citations=[]
    if len(citations)>4096:result['issues'].append('citation_limit')
    matched=0
    for j,citation in enumerate(citations):
        key=citation.get('segment_id') if isinstance(citation,dict) else None
        quote=citation.get('quote') if isinstance(citation,dict) else None
        source=sources.get(key) if isinstance(key,str) else None
        row={'index':j,'segment_id':key if isinstance(key,str) else None,'quote':quote if isinstance(quote,str) else None,
             'status':'failed','reason':None,'source_locator':None}
        if source:row['source_locator']={'segment_id':key,'start':source['start'],'end':source['end'],
                                         'quote_start_char':None,'quote_end_char':None}
        if not isinstance(citation,dict):reason='invalid_citation'
        elif not source:reason='unknown_segment'
        elif not isinstance(quote,str) or not quote.strip():reason='invalid_quote'
        elif quote not in source['text']:reason='quote_mismatch'
        else:
            permitted=[r for r in ranges if r.get('segment_id')==key] if ranges is not None else None
            position=source['text'].find(quote)
            if permitted is not None:
                position=-1
                for item in permitted:
                    begin,end=item['start_char'],item['end_char'];found=source['text'].find(quote,begin,end)
                    if found>=0:position=found;break
            if position<0:reason='scope_mismatch'
            elif allowed is not None and not any(quote in value for value in allowed.get(key,[])):reason='merge_citation_mismatch'
            else:
                reason=None;row['status']='matched';matched+=1
                row['source_locator'].update(quote_start_char=position,quote_end_char=position+len(quote))
        row['reason']=reason;result['citations'].append(row)
    result['counts']={'citations_total':len(citations),'citations_matched':matched,'citations_failed':len(citations)-matched}
    if result['issues'] or matched!=len(citations):result['status']='failed'
    return result

def _bounded_point(point,limit):
    """Retain original indexes and explicit omitted intervals, never alter verdicts."""
    if size(point)<=limit:return point
    result={key:value for key,value in point.items() if key not in ('claim','citations')}
    result.update(claim=point['claim'],citations=[],details_omitted_reason='diagnostic_detail_limit')
    if size(result)>limit//2:result['claim']=None;result['claim_omitted']=True
    used=size(result)+128
    for citation in point['citations']:
        addition=size(citation)+1
        if used+addition>limit:break
        result['citations'].append(citation);used+=addition
    result['omitted_citation_ranges']=[_range(len(result['citations']),len(point['citations']))]
    return result

def build_report(output,sources,*,raw=None,identity=None,binding=None,metadata=None,ranges=None,allowed=None,
                 scope='unknown',scope_known=False,max_claim_chars=16777216,point_index=None,limit=None):
    limit=REPORT_BYTES if limit is None else limit;identity=dict(identity or {});identity['response_sha256']=response_digest(raw)
    report=empty_report(identity,binding,metadata=metadata,scope=scope);report['issues']=[]
    if report['response']['completion']=='unknown':report['issues'].append('completion_unknown')
    if not scope_known:report['issues'].append('call_scope_unknown')
    if not identity.get('plan_digest'):report['issues'].append('plan_identity_unknown')
    if not identity.get('generation_id'):report['issues'].append('generation_identity_unknown')
    if type(identity.get('call_index')) is not int:report['issues'].append('call_identity_unknown')
    if not identity.get('source_snapshot_digest'):report['issues'].append('source_snapshot_identity_unknown')
    if identity.get('phase') not in ('map','reduce'):report['issues'].append('phase_identity_unknown')
    if not isinstance(raw,str):report['issues'].append('original_response_missing')
    if not isinstance(output,dict) or not isinstance(output.get('points'),list):
        report['issues'].append('invalid_analysis_structure');report['status']='failed';return report
    values=output['points'];counts=report['counts'];counts['points_total']=len(values)
    if point_index is not None and not 0<=point_index<len(values):raise IndexError(point_index)
    uncertainty=output.get('uncertainty','')
    if not isinstance(uncertainty,str):report['issues'].append('invalid_uncertainty')
    elif not values and not uncertainty.strip():report['issues'].append('missing_uncertainty')
    else:report['uncertainty']=uncertainty
    if not 0<=len(values)<=4096:report['issues'].append('invalid_analysis_structure')
    if size(report)>limit//2:report['uncertainty']=None;report['uncertainty_omitted']=True;report['issues'].append('diagnostic_detail_limit')
    used=size(report)+256;first_omitted=None
    for index,point in enumerate(values):
        row=_point(point,index,sources,ranges,allowed,max_claim_chars)
        counts['points_matched' if row['status']=='matched' else 'points_failed']+=1
        for key in ('citations_total','citations_matched','citations_failed'):counts[key]+=row['counts'][key]
        if point_index is not None and index!=point_index:continue
        available=limit-used
        if available<512:
            if first_omitted is None:first_omitted=index
            continue
        bounded=_bounded_point(row,available);addition=size(bounded)+1
        if addition>available:
            if first_omitted is None:first_omitted=index
        elif first_omitted is None or point_index is not None:
            report['points'].append(bounded);used+=addition
    if first_omitted is not None:
        report.update(details_omitted_reason='diagnostic_detail_limit',omitted_point_ranges=[_range(first_omitted,len(values))])
        report['issues'].append('diagnostic_detail_limit')
    if point_index is not None:report['detail_point_index']=point_index
    failed=counts['points_failed']>0 or any(x in report['issues'] for x in ('invalid_uncertainty','missing_uncertainty','invalid_analysis_structure'))
    report['status']='partial' if failed and counts['points_matched'] else 'failed' if failed else 'matched'
    if size(report)>limit:return compact_report(report)
    return report

def safe_report(*args,**kwargs):
    try:return build_report(*args,**kwargs)
    except IndexError:raise
    except Exception:return empty_report(kwargs.get('identity'),kwargs.get('binding'),'diagnostic_unavailable',kwargs.get('metadata'))

def compact_call(value):
    report=value.get('validation_report') or empty_report()
    report=compact_report(report,'generation_diagnostic_limit')
    report['response']['scope']='unknown'
    report['issues']=list(dict.fromkeys(report['issues']+['call_scope_unknown']))
    return {key:copy.deepcopy(value.get(key)) for key in ('call_index','phase','plan_digest','source_snapshot_digest',
        'response_sha256','request_bytes','input_limit_bytes','provider','strict_validation_status','completion_status','response_scope')} | {
        'validation_report':report,
        'details_omitted_reason':'generation_diagnostic_limit'}

def retain_call(document,value,max_calls=MAX_CALLS):
    """Reserve compact space for every authorized call; capacity never raises."""
    try:
        calls=document.setdefault('call_diagnostics',[])
        if len(calls)>=MAX_CALLS:return
        snapshot=document.get('analysis_source_snapshot')
        snapshot_bytes=size(snapshot) if snapshot is not None else 0
        # Workflow's existing source_snapshot is not a newly duplicated diagnostic.
        current=snapshot_bytes+sum(size(item)+1 for item in calls)
        reserve=max(0,min(MAX_CALLS,max_calls)-len(calls)-1)*4096
        available=max(0,GENERATION_BYTES-current-reserve-1024)
        candidate=copy.deepcopy(value)
        if size(candidate)>available:
            candidate.pop('raw_response',None);candidate['raw_response_omitted_reason']='generation_diagnostic_limit'
        if size(candidate)>available:candidate=compact_call(value)
        calls.append(candidate)
    except Exception:
        document['diagnostics_omitted_reason']='diagnostic_unavailable'

def _sources(document,transcript,context):
    from .long_analysis import original_sources
    snapshot=document.get('analysis_source_snapshot') if context=='manual' else document.get('source_snapshot')
    expected=document.get('analysis_source_snapshot_digest') if context=='manual' else document.get('source_snapshot_digest')
    kind='immutable-snapshot'
    if snapshot is None and context=='manual' and isinstance(transcript,dict):
        actual=digest(transcript);expected_full=document.get('transcript_digest')
        if actual!=expected_full:return None,{'kind':'current-transcript','digest':actual,'expected_digest':expected_full},'source_digest_mismatch'
        snapshot=minimal_snapshot(transcript);kind='matching-current-transcript'
    if not isinstance(snapshot,dict):return None,{'kind':'missing','digest':None,'expected_digest':expected},'source_snapshot_missing'
    actual=digest(snapshot)
    if expected is not None and expected!=actual:return None,{'kind':kind,'digest':actual,'expected_digest':expected},'source_digest_mismatch'
    binding={'kind':kind,'digest':actual,'expected_digest':expected or actual}
    try:return original_sources(snapshot),binding,None
    except (ValueError,TypeError,KeyError):return None,binding,'source_snapshot_invalid'

def report_for_document(document,transcript=None,context='manual',point_index=None,call_index=None,raw_fallback=None):
    """Derive without changing old rows, using no current provider or plan settings."""
    calls=document.get('call_diagnostics') or []
    call=next((item for item in reversed(calls) if call_index is None or item.get('call_index')==call_index),None)
    draft=document.get('draft') if context!='manual' else (document.get('partial_result') or {}).get('draft')
    draft=draft if isinstance(draft,dict) else {}
    raw=(call or {}).get('raw_response')
    if raw is None:raw=raw_fallback
    if raw is None and (call is None or draft.get('call_index')==call.get('call_index') or
                        draft.get('call_index') is None and call is calls[-1]):raw=draft.get('text')
    identity={'generation_id':document.get('generation_id'),'call_index':(call or {}).get('call_index',draft.get('call_index')),
              'context':context,'phase':(call or {}).get('phase','unknown'),'plan_digest':(call or {}).get('plan_digest',document.get('analysis_plan_digest')),
              'source_snapshot_digest':(call or {}).get('source_snapshot_digest',document.get('analysis_source_snapshot_digest',document.get('source_snapshot_digest'))),
              'response_sha256':response_digest(raw)}
    metadata=(call or {}).get('provider');scope=(call or {}).get('response_scope','unknown') if (call or {}).get('scope_known') else 'unknown'
    sources,binding,problem=_sources(document,transcript,context)
    if document.get('error_code')=='credential_reflection':problem='credential_reflection'
    if call_index is not None and call is None:problem='call_identity_unknown'
    if problem:return empty_report(identity,binding,problem,metadata,scope)
    if call and call.get('source_snapshot_digest')!=binding.get('digest'):
        return empty_report(identity,binding,'source_digest_mismatch',metadata,scope)
    if call and raw is not None and response_digest(raw)!=call.get('response_sha256'):
        return empty_report(identity,binding,'response_digest_mismatch',metadata,scope)
    if point_index is None and call and isinstance(call.get('validation_report'),dict):
        stored=call['validation_report'];stored_identity=stored.get('identity') or {}
        if any(stored_identity.get(key)!=identity.get(key) for key in ('generation_id','call_index','context','phase','plan_digest','source_snapshot_digest')):
            return empty_report(identity,binding,'diagnostic_identity_mismatch',metadata,scope)
        if stored.get('response',{}).get('sha256')!=call.get('response_sha256'):
            return empty_report(identity,binding,'response_digest_mismatch',metadata,scope)
        return copy.deepcopy(stored)
    if raw is not None:
        try:output=json.loads(raw)
        except (ValueError,TypeError):return empty_report(identity,binding,'invalid_output_json',metadata,scope)
    elif not call and isinstance(document.get('result'),dict):output=document['result']
    else:return empty_report(identity,binding,'diagnostic_detail_limit' if call else 'response_missing',metadata,scope)
    result=safe_report(output,sources,raw=raw,identity=identity,binding=binding,metadata=metadata,
        ranges=(call or {}).get('source_ranges'),allowed=(call or {}).get('merge_allowed'),scope=scope,
        scope_known=bool(call and call.get('scope_known')),point_index=point_index,
        max_claim_chars=((document.get('coverage') or {}).get('max_output_bytes') or 16777216))
    if call and call.get('completion_status')=='incomplete':result['response']['completion']='incomplete'
    return result

def public_document(document,transcript=None,context='manual',public_limit=None):
    public_limit=PUBLIC_BYTES if public_limit is None else public_limit
    result={key:copy.deepcopy(value) for key,value in document.items() if key not in
            ('analysis_source_snapshot','source_snapshot','call_diagnostics')}
    try:report=report_for_document(document,transcript,context)
    except Exception:report=empty_report(reason='diagnostic_unavailable')
    if size(report)>public_limit-2048:report=compact_report(report,'public_diagnostic_limit')
    result['validation_report']=report
    summaries=[];used=size(report)+256
    for name in ('local_revalidation','local_partial_revalidation'):
        nested=result.get(name)
        if isinstance(nested,dict) and isinstance(nested.get('validation_report'),dict):
            addition=size(nested['validation_report'])
            if used+addition>public_limit:
                nested['validation_report']=compact_report(nested['validation_report'],'public_diagnostic_limit')
                addition=size(nested['validation_report'])
            used+=addition
    calls=document.get('call_diagnostics') or []
    for item in calls:
        summary={key:copy.deepcopy(item.get(key)) for key in ('call_index','phase','plan_digest','source_snapshot_digest',
            'response_sha256','request_bytes','input_limit_bytes','provider','strict_validation_status','details_omitted_reason')}
        summary['counts']=copy.deepcopy((item.get('validation_report') or {}).get('counts',{}))
        if used+size(summary)+1>public_limit:break
        summaries.append(summary);used+=size(summary)+1
    if calls:result['call_diagnostics']=summaries
    if len(summaries)<len(calls):result.update(call_diagnostics_omitted_ranges=[_range(len(summaries),len(calls))],details_omitted_reason='public_diagnostic_limit')
    return result

PUBLIC_DIAGNOSTIC_FIELDS=('validation_report','call_diagnostics','call_diagnostics_omitted_ranges',
    'details_omitted_reason','diagnostics_omitted_reason','analysis_source_snapshot_digest',
    'analysis_source_snapshot_omitted_reason','source_snapshot_digest')

def public_diagnostic_size(document):
    projection={key:document[key] for key in PUBLIC_DIAGNOSTIC_FIELDS if key in document}
    for name in ('local_revalidation','local_partial_revalidation'):
        nested=document.get(name)
        if isinstance(nested,dict) and 'validation_report' in nested:
            projection[name]={'validation_report':nested['validation_report']}
    return size(projection) if projection else 0

def limit_public_diagnostics(document,limit):
    """A list response shares one allowance; never touch its answers or history."""
    result=dict(document)
    if public_diagnostic_size(result)<=limit:return result
    calls=result.pop('call_diagnostics',[])
    old_ranges=result.get('call_diagnostics_omitted_ranges') or []
    total=old_ranges[-1]['end_index'] if old_ranges else len(calls)
    if total:result['call_diagnostics_omitted_ranges']=[_range(0,total)]
    result['details_omitted_reason']='public_diagnostic_limit'
    if public_diagnostic_size(result)<=limit:return result
    if isinstance(result.get('validation_report'),dict):
        result['validation_report']=compact_report(result['validation_report'],'public_diagnostic_limit')
    for name in ('local_revalidation','local_partial_revalidation'):
        nested=result.get(name)
        if isinstance(nested,dict) and isinstance(nested.get('validation_report'),dict):
            result[name]={**nested,'validation_report':compact_report(nested['validation_report'],'public_diagnostic_limit')}
    if public_diagnostic_size(result)<=limit:return result
    # Extremely long histories can exhaust even compact summaries. Answers and
    # generation IDs remain, and their existing point GET can read full details.
    for name in ('local_revalidation','local_partial_revalidation'):
        nested=result.get(name)
        if isinstance(nested,dict) and 'validation_report' in nested:
            result[name]={key:value for key,value in nested.items() if key!='validation_report'}
    for key in PUBLIC_DIAGNOSTIC_FIELDS:
        if key!='details_omitted_reason':result.pop(key,None)
    if public_diagnostic_size(result)>limit:result.pop('details_omitted_reason',None)
    return result
