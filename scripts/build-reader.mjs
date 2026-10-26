// Compile trusted application modules into one lexical reader scope. No runtime eval,
// inline script, remote assets, fixture data or model requests in the document view.
import {readFile,writeFile} from 'node:fs/promises';
const root=new URL('../',import.meta.url),dir=new URL('src/reader/',root);
const names=['reader-runtime.js','reading-motion.js','view-motion.js','reading-reflow.js','production-bridge.js'];
const code=(await Promise.all(names.map(n=>readFile(new URL(n,dir),'utf8')))).join('\n');
const entry=`import './reader.css';
import * as SQReading from './reading-projection.js';
import * as SQData from './reader-data.js';
import {captureContentAnchor,restoreContentAnchor} from '../content-anchor.js';
let initialized=false;
window.addEventListener('message',event=>{
 if(initialized||event.source!==parent||event.origin!==location.origin||event.data?.action!=='initialize-reader'||typeof event.data.channel!=='string')return;
 try{const data=SQData.readingData(event.data.source,event.data.title);initialized=true;initialize(data,event.data.channel,event.origin);}
 catch{document.body.textContent='阅读来源暂不可用，请返回工具查看原始记录。';}
});
function initialize(data,channel,hostOrigin){\n${code}\n}\n`;
await writeFile(new URL('entry.js',dir),entry);
let html=await readFile(new URL('reader.html',dir),'utf8');
html=html.replace('<style>__CSS__</style>','').replace(/<script>[\s\S]*?<\/script>/,'<script type="module" src="/src/reader/entry.js"></script>');
await writeFile(new URL('reader.html',root),html);
