// Run against a Vite production build configured for a dedicated loopback QA port.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';

const [folder,dist,port='9904']=process.argv.slice(2);
const output=path.resolve(folder);
await mkdir(output,{recursive:true});
const python=process.env.SOUNDQUILL_TEST_PYTHON??'python';
const chrome=process.env.SOUNDQUILL_QA_CHROME??path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe');
const base='http://127.0.0.1:'+port;
const server=spawn(python,['-B','tests/reader_app_server.py',path.join(output,'server'),port,path.resolve(dist),'--unconfigured'],{windowsHide:true,stdio:['ignore','pipe','pipe']});
const browser=spawn(chrome,['--headless','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+path.join(output,'profile'),'--disable-background-networking','--disable-component-update','--no-first-run','about:blank'],{windowsHide:true,stdio:['ignore','pipe','pipe']});
const errors=[],checks=[],logs={server:'',browser:''};
let endpoint,session,socket,requestId=0,serverReady=false;
server.stdout.on('data',chunk=>{serverReady ||= String(chunk).includes('Owned application QA server');});
server.stderr.on('data',chunk=>{logs.server+=chunk;});
browser.stderr.on('data',chunk=>{
  logs.browser+=chunk;
  endpoint??=String(chunk).match(/DevTools listening on (ws:\/\/[^\s]+)/)?.[1];
});
const waiting=new Map();
async function until(name,probe){
  const deadline=Date.now()+12000;
  while(Date.now()<deadline){
    const result=await probe();
    if(result)return result;
    await new Promise(resolve=>setTimeout(resolve,80));
  }
  throw Error('Timed out: '+name);
}
function send(method,params={},target=session){
  return new Promise((resolve,reject)=>{
    const id=++requestId;
    waiting.set(id,{resolve,reject});
    socket.send(JSON.stringify({id,method,params,...(target?{sessionId:target}:{})}));
  });
}
async function evaluate(expression){
  const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
  if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description??result.exceptionDetails.text);
  return result.result.value;
}
const frame='document.querySelector(".reader-app iframe")?.contentDocument';
const click=(selector,doc='document')=>evaluate(`${doc}.querySelector(${JSON.stringify(selector)}).click()`);
const visible=async(selector,doc='document')=>evaluate(`Boolean(${doc}?.querySelector(${JSON.stringify(selector)})?.getClientRects().length)`);
async function viewport(width,height){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
}
async function screenshot(name){
  const value=await send('Page.captureScreenshot',{format:'png'});
  await writeFile(path.join(output,name+'.png'),Buffer.from(value.data,'base64'));
}
async function noPageOverflow(){
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Host layout overflows');
  if(await visible('.reader-app iframe'))assert.ok(await evaluate(`${frame}.documentElement.scrollWidth<=${frame}.documentElement.clientWidth`),'Reader layout overflows');
}
try {
  await until('owned browser and application server',()=>endpoint&&serverReady);
  socket=new WebSocket(endpoint);
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
  socket.onmessage=event=>{
    const value=JSON.parse(event.data);
    if(value.id){
      const pending=waiting.get(value.id);waiting.delete(value.id);
      if(value.error)pending.reject(Error(JSON.stringify(value.error)));
      else pending.resolve(value.result);
    }else if(value.method==='Runtime.exceptionThrown')errors.push(value.params.exceptionDetails.exception?.description??value.params.exceptionDetails.text);
    else if(value.method==='Runtime.consoleAPICalled'&&value.params.type==='error')errors.push(value.params.args.map(arg=>arg.value??arg.description).join(' '));
  };
  const {targetId}=await send('Target.createTarget',{url:'about:blank'},null);
  session=(await send('Target.attachToTarget',{targetId,flatten:true},null)).sessionId;
  await send('Runtime.enable');
  await send('Page.enable');
  await viewport(1180,790);
  await send('Page.navigate',{url:base});
  await until('unified intake',()=>visible('.intake-stage .drop'));
  assert.equal(await evaluate('document.documentElement.lang'),'zh-CN');
  assert.equal(await evaluate('document.documentElement.dataset.theme'),'light');
  assert.equal(await evaluate('document.querySelectorAll("dialog[open],.import-kind,.app-toolbar").length'),0);
  await noPageOverflow();
  await screenshot('01-intake-zh-light');
  checks.push('Unified intake opens in light Chinese without an introductory dialog');

  await click('.settings-trigger');
  await until('settings opened',()=>visible('dialog.settings-modal[open]'));
  assert.ok(await evaluate('(()=>{const r=document.querySelector(".settings-modal").getBoundingClientRect();return Math.abs(r.x+r.width/2-innerWidth/2)<2&&Math.abs(r.y+r.height/2-innerHeight/2)<2})()'));
  assert.ok(await visible('input[type=password]'));
  assert.equal(await evaluate('document.activeElement.name'),'base_url');
  await evaluate('Promise.all(document.querySelector(".settings-modal").getAnimations().map(animation=>animation.finished)).then(()=>true)');
  await click('.settings-modal .advanced-details > summary');
  for(const field of ['max_output_tokens','input_budget_bytes','max_output_bytes','stream_budget_bytes','request_timeout_seconds','idle_timeout_seconds']){
    assert.ok(await visible(`.settings-modal [name=${field}]`),field);
  }
  await click('.settings-modal .advanced-details > summary');
  await screenshot('02-settings-zh-light');
  await click('.settings-modal > header button');
  assert.equal(await visible('.settings-modal'),false);
  checks.push('Settings opens as a centered native dialog with the existing key field');

  await evaluate(`(()=>{
    const file=new File(['First line in the synthetic source.\\nSecond line remains local.'],'UI-133-drop.txt',{type:'text/plain'});
    const transfer=new DataTransfer();transfer.items.add(file);
    document.querySelector('.drop').dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,bubbles:true,cancelable:true}));
  })()`);
  await until('reader renders imported source',()=>evaluate(`${frame}?.querySelector('#units')?.innerText.includes('First line in the synthetic source.')`));
  assert.ok(await visible('#setup-banner',frame));
  assert.equal(await evaluate(`${frame}.querySelector('.bar').getBoundingClientRect().height`),56);
  await click('#banner-setup',frame);
  await until('reader opens host settings',()=>visible('.settings-modal[open]'));
  await click('.settings-modal > header button');
  checks.push('Dropped TXT opens actual local text in the reader and AI setup opens the host dialog');

  await click('#open-type',frame);
  await click('[data-pref=theme] [data-value=dark]',frame);
  await until('iframe preference sets both themes',()=>evaluate(`document.documentElement.dataset.theme==='dark'&&${frame}.body.dataset.theme==='dark'`));
  await evaluate(`(()=>{const el=${frame}.querySelector('#pref-locale');el.value='en';el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  await until('both locales change',()=>evaluate(`document.documentElement.lang==='en'&&${frame}.documentElement.lang==='en'&&${frame}.querySelector('#level-full').textContent.includes('Full')`));
  assert.match(await evaluate(`${frame}.querySelector('#layer-description').textContent`),/original sections/);
  await click('[data-pref=fontSize] [data-value=lg]',frame);
  await click('[data-pref=width] [data-value=narrow]',frame);
  await click('[data-pref=motion] [data-value=reduced]',frame);
  await until('appearance attributes applied',()=>evaluate(`${frame}.body.dataset.width==='narrow'&&${frame}.body.dataset.fontSize==='lg'&&${frame}.documentElement.dataset.motion==='reduced'`));
  assert.deepEqual(await evaluate('JSON.parse(localStorage.getItem("app.preferences"))'),{theme:'dark',locale:'en',fontSize:'lg',width:'narrow',motion:'reduced'});
  await screenshot('03-reader-appearance-en-dark');
  await click('#open-type',frame);
  await click('#banner-setup',frame);
  await until('dark settings',()=>visible('.settings-modal[open]'));
  await evaluate('Promise.all(document.querySelector(".settings-modal").getAnimations().map(animation=>animation.finished)).then(()=>true)');
  await noPageOverflow();
  await screenshot('03b-settings-en-dark');
  await click('.settings-modal > header button');
  await click('#open-type',frame);
  await click('[data-pref=theme] [data-value=system]',frame);
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'light'}]});
  await until('system light sync',()=>evaluate(`document.documentElement.dataset.theme==='light'&&${frame}.body.dataset.theme==='light'`));
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'dark'}]});
  await until('system dark sync',()=>evaluate(`document.documentElement.dataset.theme==='dark'&&${frame}.body.dataset.theme==='dark'`));
  assert.equal(await evaluate('JSON.parse(localStorage.getItem("app.preferences")).theme'),'system');
  await click('#open-type',frame);
  checks.push('Reader updates host language and all appearance choices live, including system scheme changes');

  await viewport(780,650);
  await click('#level-concise',frame);
  await until('unconfigured layer empty card',()=>visible('.layer-empty',frame));
  await noPageOverflow();
  await screenshot('04-reader-empty-en-dark-narrow');
  await click('#level-full',frame);
  await click('#host-files',frame);
  await until('library overlays reader',()=>visible('.library-sidebar'));
  await click('.lang-toggle');
  await until('host preference changes reader language',()=>evaluate(`document.documentElement.lang==='zh-CN'&&${frame}.documentElement.lang==='zh-CN'`));
  await click('.sidebar-footer [aria-label]:not(.lang-toggle)');
  await until('host preference changes reader theme',()=>evaluate(`document.documentElement.dataset.theme==='light'&&${frame}.body.dataset.theme==='light'`));
  await click('.file-drawer-backdrop');
  await click('#host-questions',frame);
  await until('questions drawer',()=>visible('.question-drawer'));
  assert.ok(await visible('.question-drawer-scrim'));
  await noPageOverflow();
  await screenshot('05-question-drawer-zh-light-narrow');
  await click('.question-drawer header button');
  checks.push('Host theme and locale update the reader at 780×650, with library, layers and Q&A visible');

  await click('#host-files',frame);
  await click('.library-sidebar .new');
  await evaluate(`(()=>{
    const transfer=new DataTransfer();
    transfer.setData('text/plain','A second synthetic document was entered through the paste form.');
    document.querySelector('.drop button').dispatchEvent(new ClipboardEvent('paste',{clipboardData:transfer,bubbles:true,cancelable:true}));
  })()`);
  await until('paste form visible',()=>visible('.paste-form textarea'));
  await until('clipboard text appears in paste editor',()=>evaluate('document.querySelector(".paste-form textarea").value.includes("A second synthetic document")'));
  await click('.paste-form button[type=submit]');
  await until('pasted source in reader',()=>evaluate(`${frame}?.querySelector('#units')?.innerText.includes('A second synthetic document')`));
  assert.deepEqual(errors,[]);
  checks.push('Pasted text opens through the same intake and there were zero console errors');
} catch(error) {
  if(session)await screenshot('failure').catch(()=>{});
  throw error;
} finally {
  await writeFile(path.join(output,'results.json'),JSON.stringify({checks,errors},null,2)+'\n');
  if(logs.server)await writeFile(path.join(output,'server.log'),logs.server);
  if(socket?.readyState===WebSocket.OPEN)socket.close();
  browser.kill();
  server.kill();
}
console.log(JSON.stringify({checks,errors}));
