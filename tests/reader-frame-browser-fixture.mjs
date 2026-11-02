// Isolated browser QA only. No provider, credentials, database or user data.
// Build with VITE_SOUNDQUILL_DEV_PORT=1540 into a separate --outDir first.
import http from 'node:http';
import {readFile,writeFile,stat} from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';

const args=process.argv.slice(2),option=name=>{const index=args.indexOf(name);return index<0?undefined:args[index+1];};
const mode=option('--mode'),web=path.resolve(option('--web-root')||''),output=option('--evidence');
assert.ok(['load','init'].includes(mode),'--mode load|init required');
assert.ok(args.includes('--web-root')&&output,'--web-root and --evidence required');
const build=JSON.parse(await readFile(path.join(web,'fixture-build.json'),'utf8'));
assert.equal(build.apiPort,1540,'Use the isolated1540 build, never the production build.');
const id='0000000000000000000000000000face';
const text='这是一份本地合成阅读资料。加载超时不应触发模型分析。原文和已保存结果应继续保留。';
const source={revision:'fixture-source-v1',sourceType:'text',units:[{id:'u1',topicId:'topic-u1',speakerId:null,full:text,start:null,end:null,sentences:[{id:'s1',text,start:0,end:[...text].length,segmentId:'seg000001'}]}]};
const job={id,name:'诊断与恢复 · 合成资料.txt',state:'completed',stage:'completed',asr_attempt_id:null,input_source:{kind:'text'},exports:['txt'],duration:0,warnings:[],transcript:{text,segments:[{id:'seg000001',text,start:null,end:null}]}};
const counts={mode,fixture:true,startedUtc:new Date().toISOString(),modelRequests:0,readerStarts:0,ensures:0,blockedMutations:0,readerGets:0,frameGets:0,frameRequests:[]};
const held=new Set();let finishing=false;
async function finish(){
 if(finishing)return;finishing=true;
 await writeFile(output,JSON.stringify({...counts,stoppedUtc:new Date().toISOString()},null,2));
 for(const response of held)response.destroy();server.close();server.closeAllConnections();
}
const server=http.createServer(async(req,res)=>{
 const route=new URL(req.url,'http://127.0.0.1:1540').pathname;
 const json=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(value));};
 if(route==='/__qa/evidence')return json(counts);
 if(route==='/__qa/stop'&&req.method==='POST'){json({stopped:true});await finish();return;}
 if(route==='/api/session'&&req.method==='POST')return json({capability:'synthetic-local-capability'});
 if(req.method!=='GET'){
  counts.blockedMutations++;if(route.endsWith('/reader/start'))counts.readerStarts++;if(route.endsWith('/reader/ensure'))counts.ensures++;
  return json({detail:'Fixture rejects generation and data mutation.'},409);
 }
 if(route==='/api/health')return json({service_ready:true,ready:true,build_commit:'ISOLATED-SYNTHETIC-DIAGNOSTICS'});
 if(route==='/api/settings/analysis')return json({configured:false,text_upload_approved:false,auto_start:false});
 if(route==='/api/settings/storage')return json({directory:'SYNTHETIC-ONLY'});
 if(route==='/api/jobs')return json([job]);
 if(route===`/api/jobs/${id}`)return json(job);
 if(route===`/api/jobs/${id}/subtitles`)return json({status:'unavailable',cues:[],warnings:[]});
 if(route===`/api/jobs/${id}/transcript-progress`)return json({stable:false});
 if(route===`/api/jobs/${id}/analysis-workflow`)return json({armed:false});
 if(route===`/api/jobs/${id}/reader`){counts.readerGets++;return json({source,analysis:{sourceRevision:source.revision,batchId:'saved-fixture',seq:1,status:'partial',tasks:{}},budget:{confirmationRequired:false},dispatch:{active:0,waiting:0,effective:4,configured:4}});}
 if(route==='/reader.html'){
  counts.frameGets++;const first=counts.frameGets===1;
  counts.frameRequests.push({index:counts.frameGets,utc:new Date().toISOString(),mode:first?mode:'normal'});
  if(first&&mode==='load'){held.add(res);res.on('close',()=>held.delete(res));return;}
  if(first&&mode==='init'){
   const html=await readFile(path.join(web,'reader.html'),'utf8');
   const modules=html.match(/<script\b[^>]*type="module"[^>]*>[\s\S]*?<\/script>/g)||[];
   assert.equal(modules.length,1,'Expected exactly one module entry to omit in this synthetic response.');
   counts.firstModuleEntriesOmitted=modules.length;
   res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});
   res.end(html.replace(modules[0],''));return;
  }
 }
 try{
  const file=path.resolve(web,route==='/'?'index.html':'.'+route);
  if(!file.startsWith(web+path.sep)||!(await stat(file)).isFile())return json({detail:'Not found'},404);
  const mime={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml'}[path.extname(file)]||'application/octet-stream';
  res.writeHead(200,{'Content-Type':mime,'Cache-Control':'no-store'});res.end(await readFile(file));
 }catch{return json({detail:'Not found'},404);}
});
server.listen({host:'127.0.0.1',port:1540,exclusive:true},()=>console.log(`Isolated ${mode} QA ready http://127.0.0.1:1540/ ; no provider or user data.`));
process.on('SIGINT',finish);
