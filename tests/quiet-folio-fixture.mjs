// Loopback-only visual/interaction fixture. No production database, network provider or keys.
import http from 'node:http';
import {readFile} from 'node:fs/promises';
import path from 'node:path';
const scenarios=['ready','missing-api','provider-error','progress-unknown','progress-counted','connection-broken','media-error','no-timestamps','asr-active','asr-failed','interrupted'];
let scenario='ready',turns=[],templates=[],generation=0,current=null,submitted=0,previews=0;
const jobId='public-synthetic-project',sessionId='fixture-session';
const segments=[{start:0,end:7,text:'今天讨论如何让信息真正被理解，而不只是被记录。'},{start:7,end:15,text:'一个好的工具，应当保留原始内容，让每个结论都有可核对的依据。'},{start:15,end:24,text:'我们先整理事实，再区分观点与推测。不能确定的地方，应当明确说明。'},{start:24,end:33,text:'转写在本地完成，分析时需要知道文字被发送到哪个服务。'},{start:33,end:42,text:'最后，进度要表达真实的工作状态。总量未知时，不应制造一个看似精确的百分比。'}];
const dest=()=>({provider:'openai-compatible',configured:scenario!=='missing-api',base_url:scenario==='missing-api'?'':'https://example.invalid/v1',model:scenario==='missing-api'?'':'synthetic-qa-model',destination_fingerprint:'fixture-destination',auth_source:'session-memory',persistent:false});
const coverage=()=>({included_segments:5,total_segments:5,mode:'full-chunked',source_chunks:3,source_fragments:5,max_api_calls:5,max_output_tokens_per_call:1536,max_total_output_tokens:7680,history_included:1,final_report_budget_bytes:64000});
const result={points:[{claim:'记录之后，还需要区分事实、观点与推测；结论应提供可核对的原文依据。',citations:[{start:7,end:15,quote:segments[1].text},{start:15,end:24,quote:segments[2].text}]},{claim:'分析前明确目标服务与文字范围，进度由实际工作状态决定。',citations:[{start:24,end:33,quote:segments[3].text}]}],uncertainty:'合成验收结果；完整处理也可能遗漏细节，请核对原文。'};
function reset(name){scenario=name;generation=0;submitted=0;previews=0;current=null;templates=[['analyst','分析师','整理事实与观点，引用原文说明依据。'],['summary','总结','总结核心观点、结论与待办，并引用原文。'],['review','审核','核对事实、依据与结论的一致性，指出矛盾、遗漏及需人工确认的问题，不虚构证据或作合规认证。'],['challenge','质疑','检查论证、反例和不确定性，保持客观。']].map(([id,name,body])=>({id,name,body,version:id==='review'?2:1,editable:false}));turns=[{project_id:jobId,session_id:sessionId,turn_id:'history-turn',generation_id:'history-generation',question:'这段内容最重要的观点是什么？',template_snapshot:templates[0],state:name==='interrupted'?'interrupted':'completed',result:name==='interrupted'?null:result,coverage:coverage(),error:name==='interrupted'?'上次分析因服务中断停止，尚未发布结果。':null}];}
reset('ready');
function job(){return {id:jobId,name:'信息理解与可信记录 · 合成演示.mp4',state:scenario==='asr-failed'?'failed':scenario==='asr-active'?'running':'completed',stage:scenario==='asr-failed'?'failed':scenario==='asr-active'?'transcribing':'completed',exports:scenario==='asr-active'||scenario==='asr-failed'?[]:scenario==='no-timestamps'?['txt','json']:['txt','srt','json','vtt'],warnings:scenario==='no-timestamps'?['模型未返回可靠时间戳：保留文字，禁用 SRT。']:[],error:scenario==='asr-failed'?'转写任务未成功完成，请检查媒体或重新导入。':null,elapsed_s:12.5,progress:scenario==='asr-active'?{completed_chunks:2,total_chunks:5}:undefined,transcript:scenario==='asr-active'||scenario==='asr-failed'?null:{segments:scenario==='no-timestamps'?[]:segments,text:segments.map(s=>s.text).join('')}};}
const server=http.createServer(async(req,res)=>{
 res.setHeader('Access-Control-Allow-Origin','http://127.0.0.1:4174');res.setHeader('Access-Control-Allow-Headers','Content-Type,X-SoundQuill-Session,X-SoundQuill-Bootstrap');res.setHeader('Access-Control-Allow-Methods','GET,POST,PATCH,DELETE,OPTIONS');
 if(req.method==='OPTIONS'){res.writeHead(204);res.end();return;}
 const url=new URL(req.url,'http://127.0.0.1:9876'),p=url.pathname;
 const json=(data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data));};
 const fail=(msg,status=400)=>json({detail:msg},status);
 if(p==='/__qa'){res.writeHead(200,{'Content-Type':'text/html;charset=utf-8'});res.end(`<title>Quiet Folio QA</title><h1>隔离 UI 验收场景</h1><p>只控制本机合成接口，无真实 API 调用。</p>${scenarios.map(s=>`<form method="post" action="/__qa/reset?scenario=${s}"><button>${s}</button></form>`).join('')}<a href="http://127.0.0.1:4174">打开实际前端</a>`);return;}
 if(p==='/__qa/reset'&&req.method==='POST'){const name=url.searchParams.get('scenario');if(!scenarios.includes(name))return fail('unknown scenario');reset(name);res.writeHead(303,{Location:'http://127.0.0.1:4174'});res.end();return;}
 if(p==='/__qa/evidence')return json({scenario,submitted,previews,templates:templates.map(t=>({id:t.id,version:t.version,editable:t.editable})),turns:turns.map(t=>({generation_id:t.generation_id,state:t.state})),hasKey:false});
 let data={};if(['POST','PATCH'].includes(req.method)){let body='';for await(const chunk of req)body+=chunk;if(req.headers['content-type']?.includes('application/json'))data=JSON.parse(body||'{}');}
 if(p==='/api/health')return json({ready:true});
 if(p==='/api/session')return json({capability:'fixture-only-capability'});
 if(!req.headers['x-soundquill-session']&&!url.searchParams.has('cap'))return fail('fixture session required',401);
 if(p==='/api/jobs')return json([job()]);
 if(p===`/api/jobs/${jobId}`)return json(job());
 if(p==='/api/settings/storage'){if(req.method==='POST'){if(!/^[A-Z]:[\\/]/i.test(data.directory))return fail('目录必须是本机绝对路径，不能使用 UNC。');return json({directory:data.directory});}return json({directory:'G:\\SoundQuill_Data\\v0.1.4'});}
 if(p==='/api/settings/analysis'){if(req.method==='POST'){if(!data.base_url.startsWith('https://')||data.base_url.includes('?'))return fail('分析 API 地址必须是没有查询参数的 HTTPS 地址。');return json({...dest(),configured:true});}return json(dest());}
 if(p==='/api/templates'){if(req.method==='POST'){const value={...data,id:`custom-${templates.length}`,version:1,editable:true};templates.push(value);return json(value);}return json(templates);}
 if(p.startsWith('/api/templates/')){const t=templates.find(t=>t.id===p.split('/').at(-1));if(!t)return fail('未找到模板',404);if(!t.editable)return fail('内置模板不可修改',403);if(req.method==='DELETE'){templates=templates.filter(v=>v!==t);return json({deleted:true});}if(data.expected_version!==t.version)return fail('模板版本已改变，请重新载入',409);Object.assign(t,data,{version:t.version+1});return json(t);}
 if(p.endsWith('/chat/sessions'))return json(req.method==='POST'?{id:sessionId}:[{id:sessionId}]);
 if(p.endsWith('/preview')){previews++;return json({coverage:coverage(),analysis_plan_digest:'fixture-plan-digest',transcript_digest:'fixture-transcript-digest',destination:dest(),sends:['all project transcript text in bounded chunks','question','template','bounded completed chat history','verified intermediate reports and original quotes'],media_uploaded:false});}
 if(p.endsWith('/turns')){if(req.method!=='POST')return json(turns);if(!data.allow_text_upload||data.destination_fingerprint!=='fixture-destination'||data.transcript_digest!=='fixture-transcript-digest'||data.analysis_plan_digest!=='fixture-plan-digest')return fail('缺少本轮完整计划确认',409);submitted++;const id=String(++generation);current={project_id:jobId,session_id:sessionId,turn_id:`turn-${id}`,generation_id:`generation-${id}`,question:data.question,template_snapshot:templates.find(t=>t.id===data.template_id),state:'queued',coverage:coverage()};turns.push(current);return json(current);}
 if(p.endsWith('/events')){
  if(scenario==='connection-broken')return fail('fixture stream interrupted',503);
  res.writeHead(200,{'Content-Type':'application/x-ndjson'});
  const scope={project_id:jobId,session_id:sessionId,turn_id:current?.turn_id,generation_id:current?.generation_id},after=Number(url.searchParams.get('after_seq')||0);
  const events=[{seq:1,type:'queued',stage_name:'waiting_api',completed_units:0,total_units:null},{seq:2,type:'stage',stage_name:scenario==='progress-counted'?'merge':'chunk_analysis',level:scenario==='progress-counted'?2:undefined,completed_units:scenario==='progress-counted'?2:0,total_units:scenario==='progress-counted'?4:null},{seq:3,type:'delta',call_index:1,text:'合成草稿：正在整理原文中的依据。'}];
  for(const event of events.filter(e=>e.seq>after))res.write(JSON.stringify({...scope,...event})+'\n');
  const delay=scenario.startsWith('progress-')?300000:1800;
  const timer=setTimeout(()=>{if(current?.state==='cancelling'){current.state='cancelled';res.write(JSON.stringify({...scope,seq:4,type:'cancelled'})+'\n');}else if(scenario==='provider-error'){current.state='failed';current.error='分析服务暂不可用，请检查配置后重试。';res.write(JSON.stringify({...scope,seq:4,type:'failed',error:current.error})+'\n');}else{Object.assign(current,{state:'completed',result});res.write(JSON.stringify({...scope,seq:4,type:'completed',result})+'\n');}res.end();},delay);req.on('close',()=>clearTimeout(timer));return;
 }
 if(p.endsWith('/cancel')){if(current){current.state='cancelling';return json(current);}return json({...job(),state:'cancelling',stage:'cancelling'});}
 if(p.endsWith('/media')){if(scenario==='media-error'){res.writeHead(404);res.end();return;}try{const bytes=await readFile(path.resolve('.runtime/quiet-folio-qa.mp4'));const range=/bytes=(\d+)-(\d*)/.exec(req.headers.range||'');if(range){const start=Number(range[1]),end=range[2]?Math.min(Number(range[2]),bytes.length-1):bytes.length-1;res.writeHead(206,{'Content-Type':'video/mp4','Content-Length':end-start+1,'Content-Range':`bytes ${start}-${end}/${bytes.length}`,'Accept-Ranges':'bytes'});res.end(bytes.subarray(start,end+1));}else{res.writeHead(200,{'Content-Type':'video/mp4','Content-Length':bytes.length,'Accept-Ranges':'bytes'});res.end(bytes);}}catch{res.writeHead(404);res.end();}return;}
 if(p.includes('/export/')){const ext=p.split('/').at(-1);res.writeHead(200,{'Content-Type':ext==='vtt'?'text/vtt':'text/plain;charset=utf-8'});res.end(ext==='vtt'?'WEBVTT\n\n00:00.000 --> 00:07.000\n合成演示媒体，不是真实转写。\n':JSON.stringify(job().transcript));return;}
 return fail('fixture route not found',404);
});
server.listen(9876,'127.0.0.1',()=>console.log('Isolated UI fixture: http://127.0.0.1:9876/__qa (synthetic data only)'));
