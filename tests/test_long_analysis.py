import json,threading
import pytest
from backend.long_analysis import AnalysisPlan,encode,size,FINAL_REPORT_BYTES

TEMPLATE={'id':'summary','version':1,'body':'概括观点并保留来源。'}
def transcript(texts):return {'duration':2*len(texts),'segments':[{'text':value,'start':2*i,'end':2*i+2} for i,value in enumerate(texts)]}

class Grounded:
    def __init__(self):self.calls=[]
    def generate_stream(self,messages,cancel,delta):
        self.calls.append(messages);payload=json.loads(messages[1]['content'])
        if payload['mode']=='map':
            source=payload['sources'][-1];point={'claim':'提供内容的要点','citations':[{'segment_id':source['id'],'quote':source['text'][-12:]}]}
        else:point=payload['reports'][-1]['points'][-1]
        delta('{"points":');return {'points':[point],'uncertainty':'归纳可能省略细节，请核对原文。'}

def test_long_full_transcript_hierarchical_merge_and_exact_budget():
    values=['长文讨论'+('研究结论与原始事实。'*350) for _ in range(12)];values[-1]+='最终决定采用API。'
    plan=AnalysisPlan(transcript(values),'全部内容的结论？',TEMPLATE,[],8192)
    assert plan.coverage['included_segments']==12 and plan.coverage['source_chunks']>2
    restored={key:'' for key in plan.sources}
    for chunk in plan.chunks:
        for part in chunk:restored[part['id']]+=part['text']
    assert all(restored[key]==source['text'] for key,source in plan.sources.items())
    events=[];provider=Grounded();result=plan.execute(provider,threading.Event(),lambda name,c,t,**kw:events.append((name,c,t,kw)),lambda *args:None)
    assert result['points'][0]['citations'][0]['segment_id']=='seg000012'
    assert result['points'][0]['citations'][0]['quote'].endswith('最终决定采用API。')
    assert result['api_calls']==len(provider.calls)<=plan.coverage['max_api_calls'] and result['merge_levels']>1
    assert all(size(messages)<=plan.budget for messages in provider.calls)
    assert any(name=='merge' for name,_,_,_ in events)
    assert all(0<=completed<=total for _,completed,total,_ in events)
    assert result['accuracy_status']=='requires-human-review'

def test_one_long_segment_splits_text_without_inventing_fragment_times():
    plan=AnalysisPlan(transcript(['本地ASR保持离线。'*2500+'结尾确认。']),'结论？',TEMPLATE,[],8192)
    assert plan.coverage['source_fragments']>1
    assert all(part['start']==0 and part['end']==2 and part['id']=='seg000001' for chunk in plan.chunks for part in chunk)
    result=plan.execute(Grounded(),threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert result['points'][0]['citations'][0]['start']==0 and result['points'][0]['citations'][0]['end']==2

def test_escaping_budget_and_oversized_input_rejected_without_truncation(monkeypatch):
    value=('\\"\n资料'*2000)+'最后事实'
    plan=AnalysisPlan(transcript([value]),'原文？',TEMPLATE,[],8192)
    provider=Grounded();plan.execute(provider,threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert all(size(messages)<=plan.budget for messages in provider.calls)
    with pytest.raises(ValueError,match='200万'):AnalysisPlan(transcript(['字'*2000001]),'问题',TEMPLATE,[],8192)
    import backend.long_analysis as module
    monkeypatch.setattr(module,'MAX_CHUNKS',2)
    with pytest.raises(ValueError,match='来源块'):AnalysisPlan(transcript(['字'*20000]),'问题',TEMPLATE,[],4096)
    with pytest.raises(ValueError):AnalysisPlan(transcript(['source']),'问题'*3000,TEMPLATE,[],8192)

def test_merge_cannot_introduce_unseen_original_quote():
    plan=AnalysisPlan(transcript(['开头事实。'+('重复内容。'*3000)+'原文末尾事实。']),'结论？',TEMPLATE,[],8192)
    class Invent(Grounded):
        def generate_stream(self,messages,cancel,delta):
            value=super().generate_stream(messages,cancel,delta)
            if json.loads(messages[1]['content'])['mode']=='merge':value['points'][0]['citations'][0]['quote']='开头事实'
            return value
    with pytest.raises(ValueError,match='未出现在'):plan.execute(Invent(),threading.Event(),lambda *a,**kw:None,lambda *a:None)

def test_no_references_or_excessive_report_never_publish():
    plan=AnalysisPlan(transcript(['资料。'*3000]),'总结',TEMPLATE,[],8192)
    class NoReference:
        def generate_stream(self,*args):return {'points':[{'claim':'无来源结论','citations':[]}]}
    with pytest.raises(ValueError):plan.execute(NoReference(),threading.Event(),lambda *a,**kw:None,lambda *a:None)
    class Huge:
        def generate_stream(self,*args):return {'points':[],'uncertainty':'不确定'*300000}
    with pytest.raises(ValueError,match='报告预算'):plan.execute(Huge(),threading.Event(),lambda *a,**kw:None,lambda *a:None)

def test_cancel_during_reduce_stops_following_requests():
    plan=AnalysisPlan(transcript(['提供内容。'*1500 for _ in range(5)]),'分析',TEMPLATE,[],8192);cancel=threading.Event();provider=Grounded()
    def stage(name,*args,**kw):
        if name=='merge':cancel.set()
    with pytest.raises(InterruptedError):plan.execute(provider,cancel,stage,lambda *a:None)
    assert len(provider.calls)==len(plan.chunks)

def test_plan_binds_history_template_and_budget_without_unbounded_history():
    data=transcript(['来源事实。']);base=AnalysisPlan(data,'问题',TEMPLATE,[],8192)
    changed=AnalysisPlan(data,'问题',dict(TEMPLATE,version=2),[]);assert base.digest!=changed.digest
    assert base.digest!=AnalysisPlan(data,'问题',TEMPLATE,[],max_output_tokens=2048).digest
    history=[{'generation_id':str(i),'state':'completed','question':'上一轮','result':{'points':[]}} for i in range(10)]
    with_history=AnalysisPlan(data,'问题',TEMPLATE,history)
    assert with_history.coverage['history_included']<=32
    assert all(identifier in [str(i) for i in range(10)] for identifier in with_history.history_ids)
    assert base.digest!=with_history.digest
    assert with_history.digest==AnalysisPlan(data,'问题',TEMPLATE,history+[{'state':'failed'}]*5).digest

@pytest.mark.parametrize('budget',[4096,8192,65536])
def test_single_chunk_exact_execution_budget_and_one_byte_overflow(budget):
    initial=AnalysisPlan(transcript(['x']),'q',TEMPLATE,[],budget)
    amount=budget-size(initial.message('map',sources=initial.chunks[0],output_bytes=initial.final_report_budget))+1
    plan=AnalysisPlan(transcript(['x'*amount]),'q',TEMPLATE,[],budget)
    assert len(plan.chunks)==1
    assert size(plan.message('map',sources=plan.chunks[0],output_bytes=plan.final_report_budget))==budget
    provider=Grounded();plan.execute(provider,threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert size(provider.calls[0])==budget
    overflow=AnalysisPlan(transcript(['x'*(amount+1)]),'q',TEMPLATE,[],budget)
    assert len(overflow.chunks)==2
    provider=Grounded();overflow.execute(provider,threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert all(size(messages)<=budget for messages in provider.calls)
    assert json.loads(provider.calls[-1][1]['content'])['output_bytes']==overflow.coverage['final_report_budget_bytes']==FINAL_REPORT_BYTES

@pytest.mark.parametrize('long',[False,True])
def test_final_output_capacity_is_preserved_in_plan_and_execute(long):
    plan=AnalysisPlan(transcript(['x'*(9000 if long else 100)]),'q',TEMPLATE,[],8192)
    class LargerFinal(Grounded):
        def generate_stream(self,messages,cancel,delta):
            result=super().generate_stream(messages,cancel,delta)
            payload=json.loads(messages[1]['content'])
            if payload['output_bytes']==FINAL_REPORT_BYTES:result['uncertainty']='a'*3000
            return result
    provider=LargerFinal();result=plan.execute(provider,threading.Event(),lambda *a,**kw:None,lambda *a:None)
    assert len(result['uncertainty'])==3000 and size({'points':result['points'],'uncertainty':result['uncertainty']})>plan.report_budget
    assert all(size(messages)<=plan.budget for messages in provider.calls)
