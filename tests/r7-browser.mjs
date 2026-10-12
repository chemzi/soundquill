// Own headless Chromium + local synthetic fixture. No native/user browser profile.
import {spawn} from 'node:child_process';import {mkdir,writeFile,readFile} from 'node:fs/promises';import path from 'node:path';import assert from 'node:assert/strict';
const output=path.resolve(process.argv[2]);await mkdir(output,{recursive:true});
const chrome=process.env.SOUNDQUILL_QA_CHROME||path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe');
const processChild=spawn(chrome,['--headless','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+path.join(output,'profile'),'--disable-background-networking','--disable-component-update','--no-first-run','--disable-extensions','--host-resolver-rules=MAP * 127.0.0.1, EXCLUDE localhost','about:blank'],{windowsHide:true,stdio:['ignore','pipe','pipe']});
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let endpoint;processChild.stderr.on('data',chunk=>{const match=chunk.toString().match(/DevTools listening on (ws:\/\/[^\s]+)/);if(match)endpoint=match[1];});
async function until(check,seconds=12){const deadline=Date.now()+seconds*1000;while(Date.now()<deadline){const value=await check();if(value)return value;await pause(80);}throw Error('Controlled UI condition did not arrive');}
let socket;const pending=new Map();let serial=0,sessionId;
const send=(method,params={},session=sessionId)=>new Promise((resolve,reject)=>{const id=++serial;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params,...(session?{sessionId:session}:{})}));});
const evaluate=async expression=>{const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(result.exceptionDetails)throw Error(JSON.stringify(result.exceptionDetails));return result.result.value;};
const evidence=async()=>fetch('http://127.0.0.1:9901/__qa/evidence').then(r=>r.json());
async function reset(scenario){await fetch('http://127.0.0.1:9901/__qa/reset?scenario='+scenario,{method:'POST',redirect:'manual'});await send('Page.navigate',{url:'http://127.0.0.1:5178'});await until(()=>evaluate('!!document.querySelector(".history button")'));await evaluate('document.querySelector(".history button").click()');await until(()=>evaluate('document.querySelectorAll(".role-selector button").length===4'));}
async function clickRole(index){await evaluate('(()=>{const b=document.querySelectorAll(".role-selector button")['+index+'];b.click();b.click();return b.textContent;})()');}
async function finished(){await until(()=>evaluate('!document.querySelector(".role-selector button")?.disabled'),12);}
async function screenshot(name){const result=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(path.join(output,name),Buffer.from(result.data,'base64'));}
const report={browserOnly:true,nativeGuiVerified:false,protocol:'local synthetic fixture',interactions:[],layouts:[],errors:[]};
const aggregateOnly=process.argv[3]==='aggregate';
const layoutOnly=process.argv[3]==='layout'||aggregateOnly;
const continuing=process.argv[3]==='continue'||layoutOnly;
if(continuing)report.interactions=JSON.parse(await readFile(path.join(output,layoutOnly?'results.json':'first-browser-attempt.json'),'utf8')).interactions;
if(aggregateOnly){const previous=JSON.parse(await readFile(path.join(output,'results.json'),'utf8'));for(const key of ['layouts','expandedSettings','beforeRepair'])if(previous[key])report[key]=previous[key];}
try{
 await until(()=>endpoint,12);socket=new WebSocket(endpoint);await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
 socket.onmessage=event=>{const value=JSON.parse(event.data);if(value.id){const task=pending.get(value.id);pending.delete(value.id);if(value.error)task.reject(Error(JSON.stringify(value.error)));else task.resolve(value.result);}else if(value.method==='Runtime.exceptionThrown')report.errors.push(value.params.exceptionDetails.text);};
 const target=await send('Target.createTarget',{url:'about:blank'},null);sessionId=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;
 await send('Page.enable');await send('Runtime.enable');await send('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
 if(!continuing){
 await reset('ready');assert.equal(await evaluate('document.querySelector(".composer textarea").value'),'');
 for(let index=0;index<4;index++){await clickRole(index);await until(async()=>((await evidence()).submitted===index+1));await finished();}
 let value=await evidence();assert.equal(value.previews,4);assert.equal(value.submitted,4);assert.equal(await evaluate('document.querySelectorAll("dialog[open]").length'),0);
 report.interactions.push({name:'four roles from empty textarea, each double click',previews:value.previews,submitted:value.submitted,questions:value.questions,template_ids:value.template_ids});
 await screenshot('01-one-click-roles.png');
 const typed='手写问题必须保留：有哪些证据需要核对？';await evaluate('(()=>{const e=document.querySelector(".composer textarea");Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value").set.call(e,'+JSON.stringify(typed)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()');await pause(150);
 await clickRole(1);await until(async()=>((await evidence()).submitted===5));await finished();assert.equal(await evaluate('document.querySelector(".composer textarea").value'),typed);
 await evaluate('document.querySelector(".composer .primary").click()');await until(async()=>((await evidence()).submitted===6));await finished();value=await evidence();assert.equal(value.questions.at(-1),typed);
 report.interactions.push({name:'quick role preserves typed text; manual send retains question',submitted:value.submitted,last_question:value.questions.at(-1)});await screenshot('02-manual-retained.png');
 }
 if(!layoutOnly){
 await reset('missing-consent');await clickRole(1);await until(()=>evaluate('document.querySelector(".analysis-panel .alert")?.textContent.includes("同意")'));
 assert.equal((await evidence()).submitted,0);assert.equal(await evaluate('document.querySelectorAll("dialog[open]").length'),0);
 await evaluate('(()=>{const d=document.querySelector(".sidebar-detail");d.open=true;d.querySelector("input[type=checkbox]").click();d.querySelector("form").requestSubmit();})()');
 await until(()=>evaluate('document.querySelector(".settings-status")?.textContent.includes("已保存")'));await clickRole(1);await until(async()=>((await evidence()).submitted===1));await finished();
 report.interactions.push({name:'setup consent once, no per-turn dialog',submitted:(await evidence()).submitted});
 }
 if(!aggregateOnly){
 await reset('long-names');await send('Emulation.setDeviceMetricsOverride',{width:1536,height:864,deviceScaleFactor:1.25,mobile:false});await pause(200);
 const baseline=await evaluate('(()=>{const style=[...document.querySelectorAll("style")].find(s=>s.dataset.viteDevId?.endsWith("/src/r7-layout.css"));style.sheet.disabled=true;const h=document.querySelector(".history"),s=document.querySelector(".sidebar-settings"),last=h.lastElementChild;return {overflow:getComputedStyle(h).overflowY,childrenExtendIntoSettings:last.getBoundingClientRect().bottom>s.getBoundingClientRect().top};})()');
 report.beforeRepair=baseline;await screenshot('03-before-layout-repair.png');await evaluate('[...document.querySelectorAll("style")].find(s=>s.dataset.viteDevId?.endsWith("/src/r7-layout.css")).sheet.disabled=false');
 for(const [baseWidth,baseHeight] of [[1920,1080],[780,660]])for(const scale of [1,1.25,1.5,1.75,2]){
  const width=Math.floor(baseWidth/scale),height=Math.floor(baseHeight/scale);await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:scale,mobile:false});await evaluate('window.scrollTo(0,0)');await pause(180);
  const layout=await evaluate('(()=>{const h=document.querySelector(".history"),s=document.querySelector(".sidebar-settings"),name=document.querySelector(".history-name"),root=document.documentElement;return {viewport:innerWidth,scrollWidth:root.scrollWidth,historyOverflow:getComputedStyle(h).overflowY,historyBottom:h.getBoundingClientRect().bottom,settingsTop:s.getBoundingClientRect().top,lineClamp:getComputedStyle(name).webkitLineClamp,fullTitle:name.title.length};})()');
  assert.ok(layout.scrollWidth<=width+1,'Horizontal overflow '+JSON.stringify(layout));assert.ok(['auto','scroll'].includes(layout.historyOverflow));assert.ok(layout.settingsTop>=layout.historyBottom-1);assert.equal(layout.lineClamp,'2');assert.ok(layout.fullTitle>100);
  const header=await evaluate('(()=>{const h=document.querySelector(".task-heading h1"),s=getComputedStyle(h);return {height:h.getBoundingClientRect().height,lineHeight:parseFloat(s.lineHeight),fullTitle:h.title.length};})()');assert.ok(header.height<=header.lineHeight*2+1);assert.ok(header.fullTitle>100);
  report.layouts.push({baseWidth,baseHeight,scale,effectiveViewport:[width,height],...layout,header});await screenshot('layout-'+baseWidth+'-'+Math.round(scale*100)+'.png');
 }
 report.expandedSettings=[];
 for(const scale of [1,2]){await send('Emulation.setDeviceMetricsOverride',{width:Math.floor(1920/scale),height:Math.floor(1080/scale),deviceScaleFactor:scale,mobile:false});await evaluate('(()=>{const d=document.querySelector(".sidebar-detail");d.open=true;d.querySelector(".budget-settings").open=true;d.querySelector("button[type=submit]").scrollIntoView();})()');await pause(180);
  const bounds=await evaluate('(()=>{const sidebar=document.querySelector(".library-sidebar").getBoundingClientRect(),form=document.querySelector(".sidebar-detail form");return {sidebarLeft:sidebar.left,sidebarRight:sidebar.right,controls:[...form.querySelectorAll("input,button")].map(e=>({left:e.getBoundingClientRect().left,right:e.getBoundingClientRect().right})),scrollable:document.querySelector(".library-sidebar").scrollHeight>document.querySelector(".library-sidebar").clientHeight};})()');assert.ok(bounds.controls.every(e=>e.left>=bounds.sidebarLeft&&e.right<=bounds.sidebarRight));report.expandedSettings.push({scale,...bounds});await screenshot('settings-expanded-'+Math.round(scale*100)+'.png');}
 await reset('partial-error');await clickRole(1);await until(()=>evaluate('!!document.querySelector(".partial-results")'));const preserved=await evaluate('document.querySelector(".partial-results .draft pre").textContent.length');assert.equal(preserved,'中文草稿完整保留。'.repeat(10000).length);report.interactions.push({name:'failed turn keeps validated maps and unvalidated draft',draftCharacters:preserved});await screenshot('04-partial-retained.png');
 }
 if(aggregateOnly)for(const scenario of ['aggregate-terminal','legacy-aggregate-terminal']){await reset(scenario);await clickRole(1);await until(()=>evaluate('document.querySelector(".partial-results")?.textContent.includes("全文分析尚未完成")'),15);await finished();const partial=await evaluate('(()=>{const p=document.querySelector(".partial-results");return {reports:[...p.children].filter(e=>e.tagName==="DIV").length,textCharacters:p.textContent.length};})()');assert.equal(partial.reports,8);assert.ok(partial.textCharacters>=480000);const ready=await evaluate('[...document.querySelectorAll(".role-selector button")].every(b=>!b.disabled)');assert.ok(ready);assert.equal((await evidence()).submitted,1);report.interactions.push({name:scenario,terminal:'failed',partialReports:partial.reports,partialCharacters:partial.textCharacters,buttonsEnabled:ready,requests:1});}
 assert.deepEqual(report.errors,[]);report.passed=true;
}catch(error){report.passed=false;report.error=String(error);process.exitCode=1;}
finally{await writeFile(path.join(output,'results.json'),JSON.stringify(report,null,2));if(socket?.readyState===1){await send('Browser.close',{},null).catch(()=>{});socket.close();}await pause(300);if(processChild.exitCode===null)processChild.kill();}
console.log(JSON.stringify(report));
