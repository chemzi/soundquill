"""Deterministic synthetic provider. Never included in production routes or builds."""
import json
import re
import threading

from backend.reader_contract import OVERVIEW_FIELDS, VERSION

UNIT_LINE = re.compile(r'^\[(s\d+)\] (.*)$', re.M)
OVERVIEW_LINE = re.compile(r'^\[(u\d+s\d+)\] (.*)$', re.M)


def wire_stage(messages):
    content=messages[-1]['content']
    if content.startswith('{'):return json.loads(content)['stage']
    if content.startswith('<evidence>'):return 'overview'
    task=content.split('</source>',1)[1]
    return 'unit_analysis' if '"claims":' in task else 'concise'


def wire_answer(stage,content):
    if stage=='overview':
        first=OVERVIEW_LINE.search(content)[1]
        return {key:dict(text='合成短内容：先核对来源与条件，再判断结论。',sentenceIds=[first])
                for key in OVERVIEW_FIELDS}
    rows=UNIT_LINE.findall(content)
    aliases=[alias for alias,_ in rows]
    if stage=='concise':
        full=' '.join(text for _,text in rows)
        text=full[:max(1,round(len(full)*.4))] if len(full)>800 else full
        return dict(text=text,conditionIds=aliases[-1:])
    return dict(title='来源与条件',takeaway='核对原句是否存在，并不能单独证明结论正确。',
                roles=['concept'],conditionIds=aliases[-1:],excerptSentenceIds=aliases[:3],
                claims=[dict(title='原句匹配与结论不同',detail='来源匹配后还需判断适用条件。',
                             sentenceIds=list(dict.fromkeys([aliases[0],aliases[-1]])))])


class FixtureProvider:
    fingerprint='synthetic-destination';model='fixture';requires_text_consent=True
    calls=[];mode='valid';gate=None;live=0;peak=0;lock=threading.Lock()
    def check_ready(self):pass
    def close(self):pass
    def generate(self,messages,cancel):
        cls=type(self);content=messages[-1]['content'];stage=wire_stage(messages)
        with cls.lock:cls.calls.append(('document' if stage=='overview' else 'unit',stage));cls.live+=1;cls.peak=max(cls.peak,cls.live)
        try:
            if cls.gate:cls.gate.wait(4)
            if cls.mode=='http-error':raise RuntimeError('synthetic connection failure')
            if not content.startswith('{'):
                result=wire_answer(stage,content)
                if stage=='unit_analysis' and cls.mode=='bad':result['claims'][0]['sentenceIds']=['other-source:unknown']
                if stage=='unit_analysis' and cls.mode=='null':result['claims']=[None]
                if cls.mode=='format':
                    return '\ufeff```json\n'+json.dumps(result,ensure_ascii=False).replace('conditionIds','condition_ids')+'\n```'
                return result
            p=json.loads(content);u=p['source'];sk=p['skeleton'];c=p['contract']
            if stage=='overview':
                sid=p['reports'][0]['sentences'][0]['id']
                return dict(schema=VERSION,sourceRevision=c['sourceRevision'],**{k:dict(text='合成短内容：先核对来源与条件，再判断结论。',sentenceIds=[sid]) for k in ('domain','question','about','view','worth')})
            ids=[s['id'] for s in u['sentences']];first=ids[0];last=ids[-1]
            result=dict(schema=VERSION,sourceRevision=c['sourceRevision'],sourceId=u['id'])
            if stage=='outline':return dict(result,title='来源与条件的判断',conditionIds=[last],claims=[dict(title='核对文字与判断结论',sentenceIds=[first,last])])
            if stage=='concise' and c.get('inputBasis')=='source-v1':result.update(inputBasis='source-v1',speakerId=u['speakerId'],conditionIds=[last])
            else:result.update(skeletonRevision=sk['revision'],conditionIds=sk['conditionIds'])
            if stage=='concise':return dict(result,text='这段合成内容强调核对来源，并保留适用条件。'+u['sentences'][-1]['text'])
            result.update(title='来源与条件',takeaway='核对原句出现与否，并不能单独证明结论正确。',speakerId=None,excerptSentenceIds=ids[:3],roles=['概念'],claims=[dict(id=x['id'],parentId=x['parentId'],title='原句匹配与结论不同',detail='来源匹配只说明原句存在，还需要判断适用条件。',sentenceIds=[last]) for x in sk['claims']])
            if cls.mode=='bad':result['claims'][0]['sentenceIds']=['other-source:unknown']
            if cls.mode=='null':result['claims']=[None]
            if cls.mode=='format':return '\ufeff```json\n'+json.dumps(result,ensure_ascii=False).replace('sourceRevision','source_revision')+'\n```'
            return result
        finally:
            with cls.lock:cls.live-=1

def sample():
    from backend.text_import import parse_source
    return parse_source({'format':'plain','text':'😀相同原句。相同原句。核对文字不是核实结论。\n\n仅在有明确条件时使用。'})
