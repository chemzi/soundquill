// Isolated visual QA: compiled reader with synthetic saved results; no backend/model calls.
import http from 'node:http';
import {readFile} from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve(process.argv[2]);
const source={revision:'visual-qa-v1',sourceType:'text',canPlay:false,units:[]},tasks={},batchId='visual-qa';
const titles=['确定阅读目标与信息层级','核对来源与适用边界','行动安排与复核标准'];
for(let i=0;i<3;i++){
 let at=0;const sentences=Array.from({length:12},(_,n)=>{const text=`主题${i+1}的公开合成要点${n+1}：阅读时先理解问题和适用条件，再检查引用是否支持结论；不要将尚未验证的假设描述成已完成的事实。`;const s={id:`s${i}-${n}`,text,start:at,end:at+[...text].length,segmentId:`seg${i}-${n}`};at=s.end;return s;});
 const u={id:`u${i}`,topicId:`topic-u${i}`,speakerId:null,full:sentences.map(s=>s.text).join(''),start:null,end:null,sentences};source.units.push(u);
 const claims=sentences.map((s,n)=>({id:`claim${i}-${n}`,parentId:u.topicId,title:s.text,detail:s.text,sentenceIds:[s.id]}));
 const outline={revision:`outline-${i}`,title:titles[i],conditionIds:[],claims};
 for(const [stage,value] of [['outline',outline],['bundle',{schema:'reader-v1',sourceRevision:source.revision,sourceId:u.id,skeletonRevision:outline.revision,speakerId:null,conditionIds:[],title:titles[i],takeaway:'仅用于检验布局、阅读顺序和来源跳转。',excerptSentenceIds:[sentences[0].id],roles:['观点'],claims}]])tasks[`${u.id}/${stage}`]={status:'ready',scope:u.id,batchId,sourceRevision:source.revision,value};
}
const analysis={schema:'reader-v1',sourceRevision:source.revision,batchId,seq:1,status:'completed',tasks};
const identity={channel:'visual-qa',sourceRevision:source.revision,frameAttempt:'1',initId:'1'};
const host=`<!doctype html><meta charset="utf-8"><title>听见导图 · 隔离合成验收</title><style>body{margin:0;font:13px sans-serif;background:#ddd}header{height:40px;display:flex;align-items:center;gap:16px;padding:0 16px}iframe{border:0;width:100%;height:calc(100vh - 40px);background:white}button{padding:6px}</style><header>合成数据 · 实际Reader构建 · 无模型/数据库<button id="wide">桌面宽度</button><button id="narrow">390px窄屏</button></header><iframe id="reader" src="/reader.html"></iframe><script src="/qa-host.js"></script>`;
const hostJs=`const frame=document.querySelector('iframe'),identity=${JSON.stringify(identity)},source=${JSON.stringify(source)},analysis=${JSON.stringify(analysis)};frame.onload=()=>frame.contentWindow.postMessage({...identity,action:'initialize-reader',source,title:'导图可读性 · 36条长要点合成资料'},location.origin);window.addEventListener('message',e=>{if(e.source===frame.contentWindow&&e.origin===location.origin&&e.data.action==='ready')frame.contentWindow.postMessage({...identity,action:'state',analysis,initial:true},location.origin)});document.querySelector('#wide').onclick=()=>frame.style.width='100%';document.querySelector('#narrow').onclick=()=>frame.style.width='390px';`;
const server=http.createServer(async(req,res)=>{const route=new URL(req.url,'http://127.0.0.1').pathname;if(route==='/')return res.writeHead(200,{'Content-Type':'text/html;charset=utf-8'}).end(host);if(route==='/qa-host.js')return res.writeHead(200,{'Content-Type':'text/javascript;charset=utf-8'}).end(hostJs);if(req.method!=='GET')return res.writeHead(405).end();try{const file=path.resolve(root,'.'+route);if(!file.startsWith(root+path.sep))return res.writeHead(403).end();const b=await readFile(file);res.writeHead(200,{'Content-Type':{'.html':'text/html','.js':'text/javascript','.css':'text/css'}[path.extname(file)]||'application/octet-stream'}).end(b);}catch{res.writeHead(404).end();}});
server.listen(1543,'127.0.0.1',()=>console.log('Mindmap fixture ready http://127.0.0.1:1543'));
setTimeout(()=>{server.close();server.closeAllConnections();},20*60*1000).unref();
