"""Reversible source-bound suggestions; never rewrite ASR text or timestamps."""
import hashlib,json,re
from .long_analysis import original_sources

def validate_proposals(output,transcript):
    sources=original_sources(transcript)
    if not isinstance(output,dict) or not isinstance(output.get('suggestions'),list) or len(output['suggestions'])>1000:raise ValueError('correction_schema')
    snapshot=hashlib.sha256(json.dumps(transcript,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    proposals=[];used={}
    for item in output['suggestions']:
        if not isinstance(item,dict):raise ValueError('correction_schema')
        sid=item.get('segment_id');source=sources.get(sid);begin,end=item.get('start_char'),item.get('end_char')
        before,after,reason=item.get('before'),item.get('after'),item.get('reason')
        if source is None or type(begin) is not int or type(end) is not int or not 0<=begin<end<=len(source['text']):raise ValueError('correction_source_range')
        if not isinstance(before,str) or source['text'][begin:end]!=before or not isinstance(after,str) or len(after)>4096 or before==after:raise ValueError('correction_text_mismatch')
        if not isinstance(reason,str) or not reason.strip() or len(reason)>2000:raise ValueError('correction_reason')
        if any(begin<b and a<end for a,b in used.get(sid,[])):raise ValueError('correction_overlap')
        used.setdefault(sid,[]).append((begin,end))
        confidence=item.get('confidence');kind=item.get('kind','uncertain');evidence=item.get('evidence',[])
        if type(confidence) not in (int,float) or not 0<=confidence<=1 or kind not in ('spelling','punctuation','proper_name','number','uncertain'):raise ValueError('correction_confidence')
        if not isinstance(evidence,list) or len(evidence)>32:raise ValueError('correction_evidence')
        verified=[]
        for e in evidence:
            if not isinstance(e,dict) or e.get('segment_id') not in sources or not isinstance(e.get('quote'),str) or not e['quote'] or e['quote'] not in sources[e['segment_id']]['text']:raise ValueError('correction_evidence')
            verified.append({'segment_id':e['segment_id'],'quote':e['quote']})
        risk=kind if kind in ('proper_name','number','uncertain') else 'spelling'
        if re.search(r'\d',before+after):risk='number'
        identity=json.dumps([snapshot,sid,begin,end,before,after],ensure_ascii=False,separators=(',',':'))
        proposals.append({'proposal_id':hashlib.sha256(identity.encode()).hexdigest()[:32],'source_digest':snapshot,
            'segment_id':sid,'start_char':begin,'end_char':end,'before':before,'after':after,'reason':reason,
            'confidence':confidence,'kind':kind,'risk':risk,'evidence':verified,'needs_review':True,'status':'suggested',
            'time_range':{'start':source['start'],'end':source['end']},'annotation':f'［原文：{before}］','annotation_color':'blue'})
    return {'source_digest':snapshot,'original_immutable':True,'offset_unit':'Unicode code points; half-open','proposals':proposals}

def overlay(transcript,proposals):
    """Accepted edits affect a separate view only. Source IDs/time ranges stay original."""
    result=[]
    for sid,source in original_sources(transcript).items():
        edits=sorted((p for p in proposals if p['segment_id']==sid and p['status']=='accepted'),key=lambda p:p['start_char'])
        parts=[];cursor=0
        for p in edits:
            parts.append({'type':'text','text':source['text'][cursor:p['start_char']]})
            parts.append({'type':'correction','text':p['after'],'original':p['before'],'annotation':p['annotation'],
                          'annotation_color':'blue','proposal_id':p['proposal_id'],'reason':p['reason']});cursor=p['end_char']
        parts.append({'type':'text','text':source['text'][cursor:]})
        result.append({'segment_id':sid,'original_text':source['text'],'start':source['start'],'end':source['end'],
                       'display_text':''.join(p['text'] for p in parts),'parts':parts})
    return result
