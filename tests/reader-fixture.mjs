// Synthetic loopback fixture only. No provider, database, real key, ASR or LLM.
import http from 'node:http';
const jobId='reader-synthetic',sessionId='reader-fixture-session';
let mockSubmissions=0,previews=0,turnReads=0,sessionPosts=0,current=null,serial=0,scenario='ready';
const clients=new Set(),requests=new Map();
const segments=Array.from({length:60},(_,i)=>({id:'s'+i,start:i*5,end:(i+1)*5,text:'合成原文第'+(i+1)+'段：我们记录事实、核对来源，并保留无法确认的判断。'}));
const templates=[['analyst','分析师'],['summary','总结'],['review','审核'],['challenge','质疑']].map(([id,name])=>({id,name,body:'按照合成来源分析，保留依据与不确定性。',version:1,editable:false}));
const destination={configured:true,provider:'synthetic-only',base_url:'https://example.invalid/v1',model:'no-real-model',destination_fingerprint:'reader-fixture',text_upload_approved:true,input_budget_bytes:1048576,max_output_tokens:32768,max_output_bytes:2097152,stream_budget_bytes:67108864,request_timeout_seconds:900,idle_timeout_seconds:120};
const coverage={mode:'full',source_chunks:1,included_segments:60,total_segments:60,max_output_bytes:2097152};
const result={points:Array.from({length:18},(_,i)=>({claim:'# 要点 '+(i+1)+'：阅读与证据\n\n先区分**事实**、观点与推断。以下内容是合成测试资料，不是用户视频的结论。\n\n- 保留原始转写，允许独立核对。\n- 结果与操作控件分开，让阅读成为主要工作。\n\n| 项目 | 观察 | 处理 |\n| :--- | :--- | :--- |\n| 原文 | 可以查证 | 保留来源 |\n| 推断 | 尚需验证 | 明示限制 |\n\n阅读时不应被后台更新拉到末尾。'.repeat(2),citations:[{segment_id:'s'+i,start:i*5,end:(i+1)*5,quote:segments[i].text}]})),uncertainty:'本页全部为合成数据；未发送任何真实模型请求。'};
let history;
function reset(name='ready'){
 for(const client of clients)client.end();clients.clear();scenario=name;mockSubmissions=0;previews=0;turnReads=0;sessionPosts=0;current=null;requests.clear();
 history=[{project_id:jobId,session_id:sessionId,turn_id:'earlier',generation_id:'earlier-generation',question:'旧回答可以直接阅读吗？',template_snapshot:templates[1],state:'completed',result:{points:[{claim:'## 旧回答\n\n1. 原文保留\n2. 点击引用回到来源\n\n<script>不会执行</script> [危险链接](javascript:alert(1))',citations:[{start:10,end:15,quote:segments[2].text}]}],uncertainty:'合成旧回答'},coverage},
 {project_id:jobId,session_id:sessionId,turn_id:'latest',generation_id:'latest-generation',question:'请分析这份合成资料，并以易读的标题、列表和表格呈现。',template_snapshot:templates[0],state:'completed',result,coverage}];
}
reset();
function emit(type,fields={}){
 if(!current)return;
 const event={project_id:jobId,session_id:sessionId,turn_id:current.turn_id,generation_id:current.generation_id,seq:current.events.length+1,type,...fields};
 current.events.push(event);for(const client of clients)client.write(JSON.stringify(event)+'\n');return event;
}
function advance(){
 if(!current||!['queued','running'].includes(current.state))return;
 if(current.step===0){current.step=1;current.state='running';emit('delta',{call_index:1,text:'{"points":[{"claim":"尚未核对的 JSON 残片',provisional:true});}
 else{current.state='completed';current.result=result;emit('stage',{stage_name:'validating',completed_units:0,total_units:1});emit('completed',{document_state:'completed',result,document_ref:true});for(const client of clients)client.end();clients.clear();history.push({...current});}
}
function job(){return {id:jobId,name:'阅读体验 · 合成资料.wav',state:'completed',stage:'completed',duration:300,exports:['txt','json'],transcript:{segments,text:segments.map(s=>s.text).join('\n')},warnings:[]};}
const evidence=()=>({scenario,mock_submissions:mockSubmissions,preview_requests:previews,turn_reads:turnReads,session_posts:sessionPosts,external_model_requests:0,real_keys:false,real_asr:false,current:current?{state:current.state,step:current.step}:null});
const wave=Buffer.alloc(44+8000*2*300);wave.write('RIFF',0);wave.writeUInt32LE(wave.length-8,4);wave.write('WAVEfmt ',8);wave.writeUInt32LE(16,16);wave.writeUInt16LE(1,20);wave.writeUInt16LE(1,22);wave.writeUInt32LE(8000,24);wave.writeUInt32LE(16000,28);wave.writeUInt16LE(2,32);wave.writeUInt16LE(16,34);wave.write('data',36);wave.writeUInt32LE(wave.length-44,40);
const server=http.createServer(async(req,res)=>{
 const url=new URL(req.url,'http://127.0.0.1:9913'),p=url.pathname;
 res.setHeader('Access-Control-Allow-Origin','http://127.0.0.1:1421');res.setHeader('Access-Control-Allow-Headers','Content-Type,X-SoundQuill-Session,X-SoundQuill-Bootstrap');res.setHeader('Access-Control-Allow-Methods','GET,POST,OPTIONS');
 if(req.method==='OPTIONS'){res.writeHead(204);res.end();return;}
 const json=(data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json;charset=utf-8'});res.end(JSON.stringify(data));};
 if(p==='/__qa/evidence')return json(evidence());
 if(p==='/__qa/reset'&&req.method==='POST'){reset();res.writeHead(303,{Location:'/__qa'});res.end();return;}
 if(p==='/__qa/advance'&&req.method==='POST'){advance();res.writeHead(303,{Location:'/__qa'});res.end();return;}
 if(p==='/__qa'){res.writeHead(200,{'Content-Type':'text/html;charset=utf-8'});res.end('<title>Reader synthetic QA</title><h1>合成 UI 验收控制</h1><p>没有真实 API、ASR、LLM 或密钥。推进按钮仅产生夹具事件。</p><pre>'+JSON.stringify(evidence(),null,2)+'</pre><form action="/__qa/advance" method="post"><button>推进模拟输出或结束</button></form><form action="/__qa/reset" method="post"><button>重置合成场景</button></form><a href="http://127.0.0.1:1421/">打开实际前端</a><p><a href="/__qa/evidence">读取验收计数</a></p>');return;}
 if(p==='/api/health')return json({ready:true,version:'reader-synthetic',synthetic:true});
 if(p==='/api/session'&&req.method==='POST'){sessionPosts++;return json({capability:'synthetic-only-capability'});}
 if(p==='/api/settings/analysis')return json(destination);
 if(p==='/api/settings/storage')return json({directory:'合成数据（不落盘）'});
 if(p==='/api/templates')return json(templates);
 if(p==='/api/jobs')return json([job()]);
 if(p==='/api/jobs/'+jobId)return json(job());
 if(p.endsWith('/chat/sessions'))return json([{id:sessionId}]);
 if(p.endsWith('/turns')&&req.method==='GET'){turnReads++;return json(history);}
 let data={};if(req.method==='POST'){let body='';for await(const chunk of req)body+=chunk;if(body)data=JSON.parse(body);}
 if(p.endsWith('/preview')){previews++;return json({destination,coverage,transcript_digest:'synthetic-transcript',analysis_plan_digest:'synthetic-plan'});}
 if(p.endsWith('/turns')&&req.method==='POST'){
  if(requests.has(data.request_id))return json(requests.get(data.request_id));
  if(data.destination_fingerprint!=='reader-fixture'||data.transcript_digest!=='synthetic-transcript'||data.analysis_plan_digest!=='synthetic-plan'||data.allow_text_upload!==true)return json({detail:'夹具拒绝未绑定请求'},400);
  mockSubmissions++;current={project_id:jobId,session_id:sessionId,turn_id:'mock-turn-'+(++serial),generation_id:'mock-generation-'+serial,question:data.question,template_snapshot:templates.find(t=>t.id===data.template_id),coverage,state:'queued',stage:'waiting_api',result:null,events:[],step:0};requests.set(data.request_id,current);
  emit('queued',{stage_name:'waiting_api'});emit('stage',{stage_name:'generating'});return json(current);
 }
 if(p.endsWith('/events')){
  res.writeHead(200,{'Content-Type':'application/x-ndjson','Cache-Control':'no-store'});res.flushHeaders();for(const event of current?.events||[])if(event.seq>Number(url.searchParams.get('after_seq')||0))res.write(JSON.stringify(event)+'\n');
  if(current&&['completed','cancelled'].includes(current.state)){res.end();return;}clients.add(res);res.on('close',()=>clients.delete(res));return;
 }
 if(p.includes('/chat/generations/')&&p.endsWith('/cancel')){if(current){current.state='cancelled';emit('cancelled',{document_state:'cancelled'});for(const c of clients)c.end();clients.clear();}return json(current);}
 if(p.includes('/chat/generations/'))return json(current||history.at(-1));
 if(p.endsWith('/media')){
  const range=req.headers.range?.match(/bytes=(\d+)-(\d*)/);if(range){const start=Math.min(Number(range[1]),wave.length-1),end=range[2]?Math.min(Number(range[2]),wave.length-1):wave.length-1;res.writeHead(206,{'Content-Type':'audio/wav','Content-Range':'bytes '+start+'-'+end+'/'+wave.length,'Accept-Ranges':'bytes','Content-Length':end-start+1});res.end(wave.subarray(start,end+1));}
  else{res.writeHead(200,{'Content-Type':'audio/wav','Content-Length':wave.length,'Accept-Ranges':'bytes'});res.end(wave);}return;
 }
 return json({detail:'合成夹具不执行此操作：'+p},404);
});
server.on('error',error=>{console.error(error.code);process.exitCode=1;});
server.listen(9913,'127.0.0.1',()=>console.log('reader fixture ready http://127.0.0.1:9913/__qa'));
function stop(){for(const client of clients)client.end();server.close(()=>process.exit(0));}
process.on('SIGINT',stop);process.stdin.resume();process.stdin.on('data',stop);
