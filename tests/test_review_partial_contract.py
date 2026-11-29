"""Targeted P1/P2 regression: durable maps and bounded terminal references."""
import json,os,subprocess,sys,threading
from pathlib import Path
import pytest
from backend.long_analysis import AnalysisPlan
from backend.analysis import AnalysisService
from test_analysis import analysis,session,submit,wait

TEMPLATE={'id':'analyst','version':1,'body':'引用原文。'}
def transcript(text='合成事实。'*5000):return {'duration':2,'segments':[{'text':text,'start':0,'end':2}]}
class Grounded:
    model='mock';calls=0
    def check_ready(self):pass
    def close(self):pass
    def generate_stream(self,messages,cancel,delta):
        self.calls+=1;source=json.loads(messages[1]['content'])['sources'][0]
        return {'points':[{'claim':'合成事实','citations':[{'segment_id':source['id'],'quote':source['text'][:5]}]}],'uncertainty':''}

@pytest.mark.parametrize('mode',['cancel','stage-failure'])
def test_boundary_exception_keeps_first_map_before_next_request(mode):
    plan=AnalysisPlan(transcript(),'问题',TEMPLATE,[],8192);provider=Grounded();cancel=threading.Event();saved=[]
    def stage(name,completed,total,**fields):
        if name=='chunk_analysis' and completed==1:
            assert len(saved)==1 and saved[0]['completed_source_chunks']==1
            if mode=='cancel':cancel.set();raise InterruptedError()
            raise RuntimeError('synthetic stage failure')
    with pytest.raises(InterruptedError if mode=='cancel' else RuntimeError) as error:
        plan.execute(provider,cancel,stage,lambda *args:None,saved.append)
    assert provider.calls==1 and error.value.partial_result==saved[0]
    assert error.value.partial_result['complete'] is False

@pytest.mark.parametrize('mode',['cancel','stage-failure'])
def test_service_stage_exception_preserves_sqlite_partial_and_terminal(analysis,monkeypatch,mode):
    module,service,client,ids,*_=analysis
    job=module.lookup(ids[0]);job['transcript']=transcript();module.save(job)
    service.load_preferences();service.api_config={'input_budget_bytes':8192}
    monkeypatch.setattr(service,'provider_factory',Grounded)
    original=service.emit
    def emit(run,kind,**fields):
        if kind=='stage' and fields.get('stage_name')=='chunk_analysis' and fields.get('completed_units')==1:
            assert service.generation(ids[0],run['document']['generation_id'])['partial_result']['completed_source_chunks']==1
            if mode=='cancel':run['cancel'].set();raise InterruptedError()
            raise RuntimeError('synthetic stage failure')
        return original(run,kind,**fields)
    monkeypatch.setattr(service,'emit',emit)
    sid=session(client,ids[0]);gid=submit(client,ids[0],sid).json()['generation_id'];wait(service,gid)
    document=service.generation(ids[0],gid)
    assert document['state']==('cancelled' if mode=='cancel' else 'failed') and document['result'] is None
    assert document['partial_result']['completed_source_chunks']==1
    assert service.events(ids[0],gid,0)[-1]['partial_result']==document['partial_result']

def test_actual_process_exit_after_map_recovers_durable_partial(tmp_path):
    script=tmp_path/'crash.py'
    script.write_text('''import json,os,sys,threading
from pathlib import Path
from backend.analysis import AnalysisService
from backend.long_analysis import AnalysisPlan
folder=Path(sys.argv[1]);job={'state':'completed','transcript':{'duration':2,'segments':[{'text':'合成事实。'*5000,'start':0,'end':2}]}}
service=AnalysisService(lambda:folder,lambda id:job,lambda job:folder,threading.Lock())
session=service.create_session('project')['id']
class Provider:
 model='mock'
 def check_ready(self):pass
 def close(self):pass
 def generate_stream(self,messages,cancel,delta):
  source=json.loads(messages[1]['content'])['sources'][0]
  return {'points':[{'claim':'合成事实','citations':[{'segment_id':source['id'],'quote':source['text'][:5]}]}],'uncertainty':''}
service.provider_factory=Provider
service.load_preferences();service.api_config={'input_budget_bytes':8192}
original=service.persist
def persist(run):
 original(run)
 if run['document'].get('partial_result',{}).get('completed_source_chunks')==1:os._exit(99)
service.persist=persist
service.start('project',session,{'question':'问题','request_id':'once','template_id':'analyst'})
threading.Event().wait(10)
''',encoding='utf-8')
    process=subprocess.run([sys.executable,'-B',str(script),str(tmp_path)],env=os.environ.copy(),capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,timeout=15)
    assert process.returncode==99,process.stderr.decode(errors='replace')
    job={'state':'completed','transcript':transcript()}
    service=AnalysisService(lambda:tmp_path,lambda id:job,lambda job:tmp_path,threading.Lock());service.recover()
    sid=service.sessions('project')[0]['id'];document=service.turns('project',sid)[0]
    assert document['state']=='interrupted' and document['result'] is None
    assert document['partial_result']['completed_source_chunks']==1 and document['partial_result']['complete'] is False
    assert service.events('project',document['generation_id'],0)[-1]['partial_result']==document['partial_result']

def test_eight_large_map_results_are_referenced_by_small_failed_terminal(analysis,monkeypatch):
    module,service,client,ids,*_=analysis
    texts=['合成资料。'*17000 for _ in range(8)]
    job=module.lookup(ids[0]);job['transcript']={'duration':16,'segments':[{'text':s,'start':i*2,'end':i*2+2} for i,s in enumerate(texts)]};module.save(job)
    service.load_preferences();service.api_config={'input_budget_bytes':262144,'max_output_bytes':65536}
    class Large(Grounded):
        def generate_stream(self,messages,cancel,delta):
            payload=json.loads(messages[1]['content'])
            if payload['mode']=='merge':raise RuntimeError('synthetic reduce failure')
            source=payload['sources'][0]
            return {'points':[{'claim':'a'*59000,'citations':[{'segment_id':source['id'],'quote':source['text'][:5]}]}],'uncertainty':''}
    monkeypatch.setattr(service,'provider_factory',Large)
    sid=session(client,ids[0]);response=submit(client,ids[0],sid,budget_approved=True)
    assert response.status_code==200,response.text
    gid=response.json()['generation_id'];wait(service,gid)
    document=service.generation(ids[0],gid);event=service.events(ids[0],gid,0)[-1]
    assert document['state']=='failed' and document['result'] is None
    assert document['partial_result']['completed_source_chunks']==8
    assert len(json.dumps(document['partial_result'],ensure_ascii=False).encode())>65536*6+65536
    assert event['document_ref'] is True and 'partial_result' not in event and event['partial_result_available']
    assert len(json.dumps(event,ensure_ascii=False).encode())<65536
    response=client.get(f'/api/jobs/{ids[0]}/chat/generations/{gid}')
    assert response.json()['partial_result']==document['partial_result'] and len(response.content)<41943040
