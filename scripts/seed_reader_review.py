"""Create isolated, labeled local review records through production HTTP routes.
No network model: self-authored SSE is passed through the actual provider parser.
Usage: python scripts/seed_reader_review.py ABSOLUTE_NEW_PROFILE
"""
import json,os,sys,subprocess,uuid
from pathlib import Path

root=Path(sys.argv[1]).resolve()
if root.exists():raise SystemExit('Use a new profile: existing data is never overwritten.')
root.mkdir(parents=True)
os.environ['SOUNDQUILL_DATA_DIR']=str(root/'data')
os.environ['SOUNDQUILL_CONFIG_PATH']=str(root/'unconfigured-runtime.json')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from fastapi.testclient import TestClient
from backend.app import app,analysis_service
from backend.providers import OpenAICompatibleProvider

media=root/'公开合成阅读样例.mp4'
subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','color=c=0x315b47:s=640x360:r=10:d=60','-f','lavfi','-i','sine=frequency=440:duration=60','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(media)],check=True,timeout=60)
lines=['先保留来源和时间，才能回到当时的话。','摘要可以帮助判断方向，但结论仍需要核对。','不确定的地方应保留提示，不补造没有的内容。']
srt='\n\n'.join(f'{i+1}\n00:00:{i*20:02d},000 --> 00:{(i+1)*20//60:02d}:{(i+1)*20%60:02d},000\n{text}' for i,text in enumerate(lines))+'\n'
media.with_suffix('.srt').write_text(srt,encoding='utf-8')
calls=[];receipts=[]
with TestClient(app,base_url='http://127.0.0.1:8765') as client:
    cap=client.post('/api/session',headers={'Origin':'http://127.0.0.1:8765','X-SoundQuill-Bootstrap':'1'}).json()['capability']
    client.headers['X-SoundQuill-Session']=cap
    config=client.post('/api/settings/analysis',json={'base_url':'https://example.invalid/v1','model':'LOCAL-SYNTHETIC-SSE','api_key':'SYNTHETIC-NOT-A-SECRET','allow_text_upload':True}).json()
    for case in ['normal','missing','truncated']:
        if case=='normal':
            preview=client.post('/api/media/subtitle-preview',json={'path':str(media)}).json();candidate=preview['candidates'][0]
            imported=client.post('/api/jobs/import-media',json={'path':str(media),'subtitle':{'id':candidate['id'],'sha256':candidate['sha256'],'media_identity':preview['media_identity'],'confirmed':True}})
        else:imported=client.post('/api/jobs/import-transcript',json={'format':'srt','text':srt,'name':'公开合成-'+case+'.srt'})
        assert imported.status_code==200,imported.text
        job=imported.json();sid=client.post(f'/api/jobs/{job["id"]}/chat/sessions').json()['id']
        points=[{'claim':'这份合成资料围绕可核查的阅读展开：先保留来源，再用摘要判断方向，最后核对原句并保留不确定性。它强调的是阅读与查证的连续路径，而不是把概括当作事实认证。','attribution':'analysis','citations':[{'segment_id':'seg000001','quote':lines[0]}]}]
        titles=['保留来源与时间','判断方向并核对','保留不确定性']
        for i,text in enumerate(lines):points.append({'claim':f'## {titles[i]}\n\n{text} 这是合成验收文字，用于验证阅读、引用和返回位置，不代表真实模型的理解质量。','attribution':'source_fact','citations':[{'segment_id':f'seg{i+1:06d}','quote':text}]})
        value={'schema':'understanding-v2','overview':{'point_index':0},'points':points,'knowledge_graph':{'nodes':[{'id':f'n{i}','parent_id':None,'title':title,'point_indices':[i+1]} for i,title in enumerate(titles)],'relations':[]},'uncertainty':'公开合成测试结果；未调用在线模型，不是准确率样本。'}
        if case=='missing':value={key:value[key] for key in ['points','uncertainty']}
        raw=('data: '+json.dumps({'choices':[{'delta':{'content':json.dumps(value,ensure_ascii=False)},'finish_reason':'length' if case=='truncated' else 'stop'}]},ensure_ascii=False)+'\n\ndata: [DONE]\n\n').encode()
        (root/f'{case}.sse').write_bytes(raw)
        def handler(request):
            calls.append({'case':case,'kind':'httpx.MockTransport','external':False})
            return httpx.Response(200,content=raw)
        analysis_service.provider_factory=lambda:OpenAICompatibleProvider(**analysis_service.api_config,transport=httpx.MockTransport(handler))
        payload={'question':'整理公开合成资料','template_id':'summary','template_version':3,'detail_level':'medium','consent_mode':'configured'}
        preview=client.post(f'/api/jobs/{job["id"]}/chat/sessions/{sid}/preview',json=payload).json()
        payload.update(request_id=uuid.uuid4().hex,allow_text_upload=True,destination_fingerprint=config['destination_fingerprint'],transcript_digest=preview['transcript_digest'],analysis_plan_digest=preview['analysis_plan_digest'])
        started=client.post(f'/api/jobs/{job["id"]}/chat/sessions/{sid}/turns',json=payload);assert started.status_code==200,started.text
        gid=started.json()['generation_id'];analysis_service.runs[gid]['thread'].join(10)
        document=client.get(f'/api/jobs/{job["id"]}/chat/generations/{gid}').json()
        assert document['state']==('failed' if case=='truncated' else 'completed'),document.get('error')
        (root/f'{case}-document.json').write_text(json.dumps(document,ensure_ascii=False,indent=2),encoding='utf-8')
        receipts.append({'case':case,'job_id':job['id'],'generation_id':gid,'state':document['state']})
(root/'receipt.json').write_text(json.dumps({'external_model_calls':0,'asr_runs':0,'synthetic_sse_calls':calls,'records':receipts},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'profile':str(root),'records':receipts,'external_model_calls':0},ensure_ascii=False))
