// Only the host calls the authenticated API.
function sendHost(action,fields={}){
 if(['listen','files','tools','open-settings'].includes(action)){
  const el=document.activeElement;
  lastReturnTarget={element:el,id:el?.id,sentenceId:el?.dataset.playSentence};
 }
 parent.postMessage({channel,action,...fields,...frameIdentity},hostOrigin);
}
let lastReturnTarget=null;
let appliedTasks=new Map(),pendingTasks=new Map(),documentState=null,dispatchState=null,sourceBatch=null,lastSequence=-1;
let automaticMode=null,aiConfigured=null,bannerDismissed=false;
const preferences={theme:'light',fontSize:'md',width:'standard',locale:'zh',motion:'full'};
const popoverTriggers={'analysis-panel':'open-analysis','type-panel':'open-type','more-menu':'open-more'};
let openPopover=null;
function showPopover(next,{focus=false}={}){
 const previous=openPopover;
 for(const [panel,button] of Object.entries(popoverTriggers)){
  $(panel).hidden=panel!==next;
  $(button).setAttribute('aria-expanded',panel===next);
 }
 openPopover=next;
 if(focus&&next)$(next).querySelector('button:not([hidden]):not(:disabled)')?.focus({preventScroll:true});
 else if(focus&&previous)$(popoverTriggers[previous]).focus({preventScroll:true});
}
function togglePopover(panel){showPopover(openPopover===panel?null:panel,{focus:true});}
const notConfigured=()=>aiConfigured===null?automaticMode==='configure':!aiConfigured;
const processing=new Set(['queued','running','slow','validating','repairing']);
const failedTasks=new Set(['invalid','failed','timeout','blocked','interrupted','deferred']);
const stageNames={
 outline:()=>bilingual('结构','Outline'),
 bundle:()=>tr('reader.layers.points.label'),
 concise:()=>tr('reader.layers.concise.label'),
 overview:()=>tr('reader.orientation.title'),
};
function stateName(status){
 switch(status){
  case 'ready':return tr('status.popover.section.done');
  case 'queued':return tr('status.popover.section.queued');
  case 'running':return tr('status.popover.section.running');
  case 'cancelled':return tr('status.popover.section.cancelled');
  case 'slow':return bilingual('等待服务','Waiting for provider');
  case 'validating':return bilingual('核对来源','Checking source');
  case 'repairing':return bilingual('修复本项','Repairing item');
  case 'invalid':return bilingual('核对未通过','Source check failed');
  case 'timeout':return bilingual('已超时','Timed out');
  case 'blocked':return bilingual('依赖阻塞 · 未发送','Blocked · not sent');
  case 'interrupted':return bilingual('上次中断','Interrupted');
  case 'deferred':return bilingual('服务限流','Rate limited');
  case 'failed':return tr('status.popover.section.failed');
  default:return tr('reader.stopped');
 }
}
function stateDot(status){
 if(status==='ready')return 'ready';
 if(status==='cancelled')return 'partial';
 if(failedTasks.has(status))return 'failed';
 return processing.has(status)&&status!=='queued'?'busy':'';
}
const paintedMarkup=new WeakMap();
function replaceHTML(el,html){
 if(paintedMarkup.get(el)===html)return;
 el.innerHTML=html;paintedMarkup.set(el,html);
}
function emptyLayer(card,repr,availableCount){
 card.className='layer-empty';
 const running=documentState?.status==='running';
 const setup=notConfigured();
 const line=running?tr('reader.empty.generating',{done:availableCount,total:topics.length}):setup?'':tr('reader.empty.queued');
 const start=setup||!running?`<button class="primary" type="button" data-start-analysis>${esc(tr(setup?'reader.empty.setup':'reader.empty.start'))}</button>`:'';
 replaceHTML(card,`<div class="empty-icon">${readerIcon('layers')}</div><h3>${esc(tr(`reader.empty.${repr}.title`))}</h3><p>${esc(tr(`reader.empty.${repr}.body`))}</p>${line?`<p class="status-line">${esc(line)}</p>`:''}<div class="actions">${start}<button class="btn" type="button" data-level="full">${esc(tr('reader.empty.viewFull'))}</button></div><div class="skeleton-preview" aria-hidden="true"><div class="skeleton is-title"></div><div class="skeleton"></div><div class="skeleton"></div></div>`);
}
function availability(){
 const tasks=documentState?.tasks||{},running=documentState?.status==='running';
 const count={concise:0,keys:0,points:0,topics:0};
 for(const [i,t] of topics.entries()){
  const u=sourceUnits[i],bundle=appliedTasks.has(u.id+'/bundle'),concise=appliedTasks.has(u.id+'/concise');
  if(concise)count.concise++;
  if(bundle){count.keys++;count.points++;count.topics++;}
  const unit=$(t.id);
  for(const repr of ['concise','keys','points']){
   const el=unit.querySelector('[data-representation='+repr+']'),ready=repr==='concise'?concise:bundle;
   let note=el.querySelector('.availability');
   if(!note){note=document.createElement('p');note.className='availability';el.append(note);}
   note.hidden=ready;
   const task=u.id+'/'+(repr==='concise'?'concise':'bundle');
   note.textContent=pendingTasks.has(task)?tr('status.popover.apply'):stateName(tasks[task]?.status);
   if(repr==='keys')el.querySelectorAll('.key-empty').forEach(message=>message.hidden=!ready);
  }
  $('quote-'+t.id).disabled=!bundle||!t.claims.length;
  unit.querySelector('[data-listen]').hidden=!data.source.canPlay||!Number.isFinite(u.start);
  unit.querySelector('[data-context]').hidden=!t.note&&!t.relation;
  const stage=u.id+'/'+(level==='concise'?'concise':'bundle');
  $('nav-'+t.id).querySelector('.status-dot').dataset.state=stateDot(tasks[stage]?.status);
 }
 for(const button of document.querySelectorAll('.switch button')){
  const repr=button.dataset.level;
  button.querySelector('.pending-dot').hidden=!(running&&repr!=='full'&&count[repr]<topics.length);
 }
 $('orientation').hidden=!data.orientation.ready||!['concise','points'].includes(level);
 $('setup-banner').hidden=bannerDismissed||!notConfigured();
 const empty=view==='reading'&&level!=='full'&&count[level]===0&&!localFull.size;
 $('layer-empty').hidden=!empty;
 $('units').hidden=empty;
 if(empty)emptyLayer($('layer-empty'),level,count[level]);
 const mapEmpty=view==='map'&&count.topics===0;
 $('map-empty').hidden=!mapEmpty;
 $('map-tree').hidden=mapEmpty;
 $('map-toolbar').hidden=mapEmpty;
 if(mapEmpty)emptyLayer($('map-empty'),'topics',count.topics);
 updateAnalysisStatus(tasks,running);
}
function updateAnalysisStatus(tasks,running){
 const entries=Object.entries(tasks),done=entries.filter(([,task])=>task.status==='ready').length,total=entries.length;
 const status=documentState?.status;
 const retry=['partial','failed','cancelled','interrupted'].includes(status);
 const setup=notConfigured();
 const state=running?'running':status==='completed'?'done':setup?'setup':retry?'failed':'idle';
 const label=running?tr('status.analyzing',{done,total})
  :state==='done'?tr('status.ready')
  :setup?tr('status.setup')
  :status==='cancelled'||status==='interrupted'?tr('status.cancelled')
  :retry?tr('status.partial',{failed:total-done,total}):tr('status.popover.start');
 const dot={running:'busy',done:'ready',setup:'setup',failed:'partial',idle:aiConfigured?'ready':''}[state];
 const launcher=$('open-analysis');
 launcher.dataset.state=state;launcher.querySelector('.status-dot').dataset.state=dot;
 launcher.querySelector('.pill-label').textContent=label;launcher.title=state==='setup'?tr('status.setupTooltip'):label;
 const summaryKey={running:'running',done:'done',setup:'setup',failed:'stopped',idle:'none'}[state];
 replaceHTML($('analysis-summary'),`<span class="status-dot" data-state="${dot}"></span><span>${esc(tr(`status.popover.summary.${summaryKey}`,{done,total}))}</span>`);
 replaceHTML($('analysis-list'),entries.map(([key,task])=>{
  const [scope,stage]=key.split('/');
  const u=sourceUnits.find(unit=>unit.id===scope),i=u?unitPositions.get(u.topicId):-1;
  const name=(u?topicTitle(topic(u.topicId))+' · ':'')+(stageNames[stage]?.()||stage);
  return `<li data-state="${failedTasks.has(task.status)?'failed':task.status}"><span class="idx">${i<0?'':padIndex(i)}</span><span class="name" title="${esc(name)}">${esc(name)}</span><span class="state" title="${esc(task.message||stateName(task.status))}"><span class="status-dot" data-state="${stateDot(task.status)}"></span>${esc(stateName(task.status))}</span></li>`;
 }).join(''));
 $('analysis-list').hidden=!entries.length;
 $('analysis-start').hidden=running||status==='completed';
 $('analysis-start').textContent=tr(setup?'status.popover.setup':retry?'status.popover.retry':'status.popover.start');
 $('analysis-cancel').hidden=!running;
 $('analysis-apply').hidden=!pendingTasks.size;
 const gate=dispatchState?bilingual(`有效并发 ${dispatchState.effective}/${dispatchState.configured} · 请求中 ${dispatchState.active} · 等待 ${dispatchState.waiting}`,`Concurrency ${dispatchState.effective}/${dispatchState.configured} · ${dispatchState.active} active · ${dispatchState.waiting} waiting`):'';
 const persistence=documentState?.persistenceError?bilingual('保存失败，后续请求已暂停。','Saving failed. Further requests are paused.'):'';
 const waiting=dispatchState?.cooldownSeconds>0?bilingual('服务限流冷却中','Waiting for rate limit cooldown')
  :dispatchState?.reason==='capacity'?bilingual('等待空闲请求位','Waiting for an available request slot'):'';
 $('analysis-details').textContent=[persistence,gate,waiting].filter(Boolean).join(' · ');
 $('analysis-details').hidden=!$('analysis-details').textContent;
}
const productionSync=sync;
sync=function(){productionSync();availability();};
function applyPending(force=false){
 if(document.body.dataset.motion==='running'||document.body.dataset.topicMotion==='running')return;
 const selected=[...pendingTasks].filter(([key])=>force||!key.startsWith(topic(current).sourceId+'/')||!appliedTasks.has(key)||level==='full');
 if(!selected.length){availability();return;}
 const position=topicSnapshot();
 for(const [key,state] of selected){appliedTasks.set(key,state);pendingTasks.delete(key);}
 for(let i=0;i<topics.length;i++){const seed=topicSeeds[i],u=sourceUnits[i],bundle=appliedTasks.get(u.id+'/bundle')?.value,outline=appliedTasks.get(u.id+'/outline')?.value,concise=appliedTasks.get(u.id+'/concise')?.value;
  topics[i]=bundle?SQData.projectBundle(seed,u,bundle):{...seed,title:outline?.title||seed.title};topics[i].concise=concise?.text||'';
 }
 render();restoreTopicSnapshot(position);availability();
}
function receiveAnalysis(doc,initial=false,dispatch=null){
 if(dispatch)dispatchState=dispatch;
 if(!doc||doc.sourceRevision!==data.source.revision||doc.schema!=='reader-v1'||typeof doc.batchId!=='string'){availability();return;}
 if(sourceBatch===doc.batchId&&doc.seq<=lastSequence){availability();return;}
 sourceBatch=doc.batchId;lastSequence=doc.seq;documentState=doc;
 for(const u of sourceUnits){const outlineState=doc.tasks?.[u.id+'/outline'],outline=outlineState?.value;
  const validOutline=SQData.validateReaderTask(outlineState,'outline',data.source,u);
  for(const stage of ['outline','bundle','concise']){const key=u.id+'/'+stage,state=doc.tasks[key];
   if(state?.batchId!==doc.batchId||state?.sourceRevision!==data.source.revision||state?.scope!==u.id||!SQData.validateReaderTask(state,stage,data.source,u,validOutline?outline:null,['source-dag-v1','source-dag-v2'].includes(doc.pipelineVersion)))continue;
   if(JSON.stringify(appliedTasks.get(key)?.value)!==JSON.stringify(state.value))pendingTasks.set(key,state);
  }
 }
 const overview=doc.tasks?.['document/overview'];
 if(overview?.status==='ready'&&overview.batchId===doc.batchId&&overview.sourceRevision===data.source.revision&&overview.scope==='document'){
  const o=overview.value,allowed=new Set(sourceUnits.flatMap(u=>u.sentences.map(s=>s.id)));
  if(o?.schema==='reader-v1'&&o.sourceRevision===data.source.revision&&['domain','question','about','view','worth'].every(k=>typeof o[k]?.text==='string'&&o[k].text.trim()&&Array.isArray(o[k].sentenceIds)&&o[k].sentenceIds.length&&o[k].sentenceIds.every(id=>allowed.has(id)))){
   const pos=topicSnapshot();data.orientation={ready:true,gist:o.about.text,...Object.fromEntries(['domain','question','about','view','worth'].map(k=>[k,o[k].text]))};render();restoreTopicSnapshot(pos);
  }
 }
 applyPending(initial);availability();
}
function updatePreferences(message){
 if(!['light','dark'].includes(message.theme)||!['zh','en'].includes(message.locale)
  ||!['sm','md','lg'].includes(message.fontSize)||!['narrow','standard','wide'].includes(message.width)
  ||!['full','reduced'].includes(message.motion))return;
 const {theme,themePreference,locale,fontSize,width,motion}=message;
 const localeChanged=locale!==preferences.locale;
 const reflow=localeChanged||fontSize!==preferences.fontSize||width!==preferences.width;
 if(reflow||motion==='reduced')finishReadingMotion();
 const old=reflow?topicSnapshot():null;
 Object.assign(preferences,{theme:themePreference||theme,locale,fontSize,width,motion});
 Object.assign(document.documentElement.dataset,{theme,motion});
 document.documentElement.lang=locale==='zh'?'zh-CN':'en';
 Object.assign(document.body.dataset,{theme,fontSize,width});
 if(localeChanged){
  const openExcerpts=[...$('units').querySelectorAll('.key-context[open]')].map(detail=>detail.closest('.key-excerpt').querySelector('[data-key-id]').dataset.keyId);
  setLocale(locale,{persist:false});
  renderLabels();
  render();
  for(const key of openExcerpts)$('units').querySelector(`[data-key-id="${CSS.escape(key)}"]`)?.closest('.key-excerpt').querySelector('.key-context')?.setAttribute('open','');
  updateInlineSearch();
 }
 if(old){
  restoreTopicSnapshot(old);
  if(old.drawer){openDrawer(old.drawer);$(old.focus)?.focus({preventScroll:true});}
 }
 for(const button of document.querySelectorAll('#type-panel [data-value]')){
  button.setAttribute('aria-pressed',preferences[button.closest('[data-pref]').dataset.pref]===button.dataset.value);
 }
 $('pref-locale').value=locale;
}
function requestAnalysis(){sendHost(notConfigured()?'open-settings':'start');}
window.addEventListener('message',event=>{
 if(event.source!==parent||event.origin!==hostOrigin||event.data?.channel!==channel||event.data?.sourceRevision!==frameIdentity.sourceRevision||event.data?.frameAttempt!==frameIdentity.frameAttempt||event.data?.initId!==frameIdentity.initId)return;
 const {action}=event.data;
 if(action==='preferences')updatePreferences(event.data);
 if(action==='state')receiveAnalysis(event.data.analysis,event.data.initial===true,event.data.dispatch);
 if(action==='policy'){
  automaticMode=event.data.mode;
  if(typeof event.data.configured==='boolean')aiConfigured=event.data.configured;
  if(Array.isArray(event.data.exports))for(const button of document.querySelectorAll('[data-export]'))button.disabled=!event.data.exports.includes(button.dataset.export);
  availability();
 }
 if(action==='error'){
  paintedMarkup.delete($('analysis-summary'));
  $('analysis-summary').textContent=event.data.message;showPopover('analysis-panel');
 }
 if(action==='locate')locateLocalSentence(event.data.sourceId,event.data.sentenceId);
 if(action==='resume-reading'){
  const saved=lastReturnTarget,button=saved?.element?.isConnected?saved.element:$(saved?.id)||[...document.querySelectorAll('[data-play-sentence]')].find(el=>el.dataset.playSentence===saved?.sentenceId&&el.getClientRects().length);
  (button&&button.getClientRects().length?button:$('open-analysis'))?.focus({preventScroll:true});
 }
});
$('file-title').textContent=$('file-title').title=$('doc-title').textContent=data.title;
$('open-analysis').onclick=()=>notConfigured()&&$('open-analysis').dataset.state==='setup'?sendHost('open-settings'):togglePopover('analysis-panel');
$('analysis-close').onclick=()=>showPopover(null,{focus:true});
$('analysis-start').onclick=requestAnalysis;
$('analysis-cancel').onclick=()=>sendHost('cancel');
$('analysis-apply').onclick=()=>applyPending(true);
$('host-files').onclick=()=>sendHost('files');
$('host-questions').onclick=()=>sendHost('tools');
$('host-new-analysis').onclick=()=>sendHost('new-analysis');
$('open-type').onclick=()=>togglePopover('type-panel');
$('open-more').onclick=()=>togglePopover('more-menu');
$('banner-setup').onclick=()=>sendHost('open-settings');
$('banner-dismiss').onclick=()=>{bannerDismissed=true;availability();$('open-analysis').focus({preventScroll:true});};
$('pref-locale').onchange=e=>sendHost('set-preferences',{locale:e.target.value});
document.addEventListener('click',e=>{
 const element=e.target.closest('button'),property=element?.closest('[data-pref]')?.dataset.pref;
 if(property){sendHost('set-preferences',{[property]:element.dataset.value});return;}
 if(element&&'startAnalysis' in element.dataset){requestAnalysis();return;}
 if(!openPopover)return;
 const {dataset}=element||{};
 if(openPopover==='more-menu'&&element?.closest('#more-menu')){
  if(dataset.export)sendHost('export',{format:dataset.export});
  if(dataset.act==='search')focusOutlineSearch();
  if(dataset.act==='info')openDrawer('info');
  showPopover(null,{focus:!!dataset.export});
 }else if(!e.target.closest('.popover,#more-menu,[aria-controls="analysis-panel"],[aria-controls="type-panel"],[aria-controls="more-menu"]'))showPopover(null);
});
document.addEventListener('keydown',e=>{
 if(e.defaultPrevented)return;
 const modifier=e.ctrlKey||e.metaKey;
 const key=e.key.toLowerCase();
 if(key==='escape'){
  if(openPopover)showPopover(null,{focus:true});
  else if(drawerKind)closeDrawer(true);
  else if(!$('map-source-note').hidden){$('map-source-note').hidden=true;$(mapCursor)?.focus({preventScroll:true});}
  else if(visualMode.matches&&document.body.classList.contains('nav-open')){updateOutline(false);$('open-nav').focus({preventScroll:true});}
  else sendHost('close-overlay');
  e.preventDefault();return;
 }
 if(modifier){
  if(!['k',',','n','j','\\'].includes(key))return;
  showPopover(null);
  if(key==='k')focusOutlineSearch();
  else if(key===',')sendHost('open-settings');
  else if(key==='n')sendHost('new-analysis');
  else if(key==='j')sendHost('tools',{toggle:true});
  else if(key==='\\')sendHost('files',{toggle:true});
 }else{
  if(e.target.closest('input,textarea,select,[contenteditable="true"]'))return;
  const layers=['concise','full','keys','points','topics'];
  if(/^[1-5]$/.test(key))selectReadingLayer(layers[Number(key)-1]);
  else if(e.target.closest('.switch')&&['arrowleft','arrowright','home','end'].includes(key)){
   const index=layers.indexOf(e.target.dataset.level);
   const next=key==='home'?0:key==='end'?4:(index+(key==='arrowleft'?4:1))%5;
   selectReadingLayer(layers[next]);$('level-'+layers[next]).focus({preventScroll:true});
  }else if(openPopover==='more-menu'&&['arrowup','arrowdown'].includes(key)){
   const items=[...$('more-menu').querySelectorAll('button:not([hidden]):not(:disabled)')],index=items.indexOf(e.target);
   items[(index+(key==='arrowup'?items.length-1:1))%items.length]?.focus({preventScroll:true});
  }else return;
 }
 e.preventDefault();
});
availability();
sendHost('ready');
