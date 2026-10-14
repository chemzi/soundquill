"""Terminal-only synthetic HTTP fixture using the delivered workflow routes. No ASR, real credentials or provider network."""
import copy,json,sys,tempfile,threading,time,socket
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI,HTTPException,Request
import uvicorn
from backend.analysis_workflow import install_workflow
from backend.incremental_transcript import character_count,digest

root=tempfile.TemporaryDirectory(prefix='soundquill-workflow-http-')
configuration={'configured':True,'text_upload_approved':True,'destination_fingerprint':'synthetic-destination','base_url':'https://example.invalid/v1','model':'synthetic-only'}
jobs={};snapshots={};calls=[];gates={};arm_posts=0
opening='甲'*999+'。';final=opening+'🧪罗马生态适合沙拉。'
def source(text,complete=False):
 segments=[{'text':text,'start':0.,'end':20.}]
 if complete:segments=[{'text':opening,'start':0.,'end':20.},{'text':text[len(opening):],'start':20.,'end':40.}]
 transcript={'text':text,'segments':segments,'duration':40. if complete else 20.}
 return {'mode':'completed-chunk-incremental','native_streaming':False,'attempt_id':'a'*32,'stable':True,'complete':complete,
  'stable_char_count':character_count(text),'revision':digest(transcript),'segments':segments,'transcript':transcript}
def lookup(identifier):
 if identifier not in jobs:raise HTTPException(404,'synthetic job missing')
 return jobs[identifier]
class SyntheticAnalysis:
 def configuration(self):return dict(configuration)
 def template(self,identifier):return {'id':identifier,'body':'分析合成来源','name':'分析师','version':1}
 def provider_factory(self):return Provider()
class Provider:
 fingerprint='synthetic-destination'
 def check_ready(self):pass
 def close(self):pass
 def generate_stream(self,messages,cancel,delta):
  payload=json.loads(messages[1]['content']);sources=payload['sources']
  phase='correction' if 'suggestions' in messages[0]['content'] else 'opening' if payload['question'].startswith('开篇初判：') else 'full'
  calls.append(phase)
  if phase=='correction':return {'suggestions':[{'segment_id':'seg000002','start_char':1,'end_char':5,'before':'罗马生态','after':'罗马生菜','reason':'合成语境建议，需人工核对 <script>不会执行</script>','confidence':.7,'kind':'spelling','evidence':[{'segment_id':'seg000002','quote':'罗马生态适合沙拉'}]}]}
  delta('{"points":')
  while not gates[phase].wait(.01):
   if cancel.is_set():raise InterruptedError()
  if cancel.is_set():raise InterruptedError()
  s=sources[-1]
  return {'points':[{'claim':'# '+('初判' if phase=='opening' else '全文已修正初判')+'\n\n合成结果，需核对来源。','citations':[{'segment_id':s['id'],'quote':s['text'][:5]}]}],'uncertainty':'仅合成资料，非真实模型结论'}
app=FastAPI()
service=install_workflow(app,lambda:Path(root.name),lookup,lambda j:Path(root.name)/j['id'],SyntheticAnalysis())
service.watch=False;service.snapshot_reader=lambda j:copy.deepcopy(snapshots[j['id']])
@app.middleware('http')
async def synthetic_capability(request:Request,call_next):
 if request.headers.get('X-SoundQuill-Session')!='synthetic-test-capability':
  from fastapi.responses import JSONResponse
  return JSONResponse({'detail':'synthetic capability required'},status_code=401)
 global arm_posts
 if request.method=='POST' and request.url.path.endswith('/analysis-workflow'):arm_posts+=1
 return await call_next(request)
@app.get('/api/settings/analysis')
def settings():return dict(configuration)
@app.post('/__qa/{identifier}/{step}')
def advance(identifier:str,step:str):
 if step=='create':
  jobs[identifier]={'id':identifier,'state':'running','asr_attempt_id':'a'*32}
  snapshots[identifier]=source('甲'*998+'。');gates.update(opening=threading.Event(),full=threading.Event());return jobs[identifier]
 if step=='1000':snapshots[identifier]=source(opening);service.tick(identifier)
 elif step=='release-opening':gates['opening'].set()
 elif step=='complete':
  snapshots[identifier]=source(final,True);jobs[identifier].update(state='completed',transcript=snapshots[identifier]['transcript']);service.tick(identifier)
 elif step=='release-full':gates['full'].set()
 elif step=='destination-changed':configuration['destination_fingerprint']='changed';service.tick(identifier)
 else:raise HTTPException(400,'unknown synthetic step')
 return {'calls':list(calls)}
@app.get('/__qa/evidence')
def evidence():return {'calls':list(calls),'arm_posts':arm_posts,'real_provider_requests':0,'real_asr':False,'real_keys':False,'originals':{k:v.get('transcript') for k,v in jobs.items()}}
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=0,log_level='error'))
sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(128)
thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
deadline=time.monotonic()+5
while not server.started and time.monotonic()<deadline:time.sleep(.01)
if not server.started:raise RuntimeError('synthetic server did not start')
print(json.dumps({'url':f'http://127.0.0.1:{sock.getsockname()[1]}','synthetic_only':True}),flush=True)
try:sys.stdin.readline()
finally:
 gates.get('opening',threading.Event()).set();gates.get('full',threading.Event()).set();service.shutdown();server.should_exit=True;thread.join(5);sock.close();root.cleanup()
