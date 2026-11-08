// Compile trusted application modules into one lexical reader scope. No runtime eval,
// inline script, remote assets, fixture data or model requests in the document view.
import {readFile,writeFile} from 'node:fs/promises';
const root=new URL('../',import.meta.url),dir=new URL('src/reader/',root);
const names=['reader-runtime.js','reading-motion.js','view-motion.js','reading-reflow.js','production-bridge.js'];
const code=(await Promise.all(names.map(n=>readFile(new URL(n,dir),'utf8')))).join('\n');
const entry=`import './reader.css';
import './mindmap.css';
import './key-excerpts.css';
import * as SQReading from './reading-projection.js';
import * as SQData from './reader-data.js';
import {captureContentAnchor,restoreContentAnchor} from '../content-anchor.js';
let initialized=null;
window.addEventListener('message',event=>{
 const message=event.data;
 if(event.source!==parent||event.origin!==location.origin||message?.action!=='initialize-reader'||!['channel','sourceRevision','frameAttempt','initId'].every(key=>typeof message[key]==='string'&&message[key])||message.source?.revision!==message.sourceRevision)return;
 const identity={sourceRevision:message.sourceRevision,frameAttempt:message.frameAttempt,initId:message.initId};
 if(initialized){
  if(initialized.channel===message.channel&&initialized.identity.sourceRevision===identity.sourceRevision&&initialized.identity.frameAttempt===identity.frameAttempt){
   initialized.identity.initId=identity.initId;
   parent.postMessage({channel:message.channel,action:'ready',...identity},event.origin);
  }
  return;
 }
 try{const data=SQData.readingData(message.source,message.title);initialize(data,message.channel,event.origin,identity);initialized={channel:message.channel,identity};}
 catch{document.body.textContent='阅读来源暂不可用，请返回工具查看原始记录。';parent.postMessage({channel:message.channel,action:'reader-error',...identity},event.origin);}
});
function initialize(data,channel,hostOrigin,frameIdentity){\n${code}\n}\n`;
await writeFile(new URL('entry.js',dir),entry);
let html=await readFile(new URL('reader.html',dir),'utf8');
html=html.replace('<style>__CSS__</style>','').replace(/<script>[\s\S]*?<\/script>/,'<script type="module" src="/src/reader/entry.js"></script>');
await writeFile(new URL('reader.html',root),html);
