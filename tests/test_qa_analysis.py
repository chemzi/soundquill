import json
import threading

from backend.long_analysis import AnalysisPlan, size
from backend.qa_analysis import QAPlan, grounded_answer


def transcript(*texts):
    return {'duration':len(texts),'segments':[{'text':text,'start':i,'end':i+1} for i,text in enumerate(texts)]}


def test_qa_exact_then_normalized_drops_individually_and_deduplicates():
    scope=[{'id':f'seg{i:06d}','text':text,'start':i,'end':i+1,'start_char':0}
           for i,text in enumerate(['甲，乙。','甲乙。','丙， 丁。','第一','第二','第三','第四'],1)]
    citations=[{'segment_id':key,'quote':quote} for key,quote in [
        ('seg000001','甲乙'), ('seg000002','甲乙'), ('missing','丙丁'),
        ('missing','第一'),('missing','第二'),('missing','第三'),('missing','第四'),('missing','不存在')]]
    output,dropped=grounded_answer({'answer':'回答','citations':citations+[None]},scope)
    assert [cite['segment_id'] for cite in output['citations']]==['seg000002','seg000003','seg000004','seg000005','seg000006']
    assert output['citations'][1]=={'segment_id':'seg000003','quote':'丙， 丁','start':3,'end':4,'start_char':0,'end_char':4}
    assert dropped==2
    empty,count=grounded_answer({'answer':'照常发布','citations':[{'quote':'编造'}]},scope)
    assert empty['citations']==[] and count==1


def test_qa_recent_history_is_bounded_and_legacy_plan_ignores_qa():
    qa=[dict(question=str(i),state='completed',generation_id=str(i),result={'schema':'qa-v1','answer':'已保存'}) for i in range(7)]
    old=dict(question='older',state='completed',generation_id='old',result={'points':[]})
    source=transcript('正文。')
    template={'version':1,'body':'模板'}
    plan=QAPlan(source,'追问？',template,[old,*qa,dict(qa[-1],state='failed')],pipeline_version=7)
    assert plan.history_ids==['3','4','5','6']
    assert plan.base['history'][0]=={'question':'3','answer':'已保存'}
    assert AnalysisPlan(source,'问题？',template,[old,*qa]).history_ids==['old']
    qa[-1]['result']['answer']='🙂'*2000
    assert not QAPlan(source,'追问？',template,qa,input_budget=4096,pipeline_version=7).history_ids


def test_qa_pairwise_merge_fits_post_grounding_expansion_and_scoped_citations():
    quote='开'+('， '*160)+'尾'
    source=transcript(*[(quote+'。')*10]*3)
    plan=QAPlan(source,'开尾有什么特点？',{'version':1,'body':'问答'},[],input_budget=4096,pipeline_version=7)
    assert len(plan.chunks)>2
    calls=[]

    class Provider:
        def generate_stream(self,messages,cancel,delta):
            assert size(messages)<=plan.budget
            payload=json.loads(messages[1]['content']);calls.append(payload)
            if payload['mode']=='map':
                return {'answer':'🙂案答'*280,'uncertainty':'说明'*400,'citations':[{'segment_id':'wrong','quote':'开尾'}]}
            reports=payload['reports']
            assert len(reports)==2
            assert any(report['citations'] for report in reports)
            return {'answer':'依据归并答复','citations':[{'segment_id':'wrong','quote':'开尾'},{'quote':'未授权片段'}]}

    result=plan.execute(Provider(),threading.Event(),lambda *args:None,lambda *args:None)
    assert result['answer']=='依据归并答复'
    assert result['citations'][0]['quote']==quote
    assert len(calls)==plan.coverage['max_api_calls'] and plan.dropped_citations>=1


def test_qa_final_byte_limit_allows_answer_and_complete_citations_that_fit():
    source=transcript('a'+'。'*25000+'b','较短依据。')
    limit=65536
    plan=QAPlan(source,'问题？',{'version':1,'body':'问答'},[],pipeline_version=7,max_output_bytes=limit)

    class Provider:
        def generate_stream(self,messages,cancel,delta):
            return {'answer':'正文','uncertainty':'限定','citations':[{'quote':'ab'},{'quote':'较短依据'}]}

    result=plan.execute(Provider(),threading.Event(),lambda *args:None,lambda *args:None)
    assert size(result)<=limit and plan.dropped_citations==0
    assert result['answer']=='正文' and result['uncertainty']=='限定'
    assert [cite['quote'] for cite in result['citations']]==['较短依据']

    provider=Provider()
    provider.generate_stream=lambda *_:{'answer':'x'*(limit-20)}
    result=plan.execute(provider,threading.Event(),lambda *args:None,lambda *args:None)
    assert size(result)==limit and result['answer'] and len(result['answer'])<limit-20
