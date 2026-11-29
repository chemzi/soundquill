// This document is an application view. Only the host calls the existing authenticated API.
function sendHost(action,fields={}){if(['listen','files','tools'].includes(action)){const el=document.activeElement;lastReturnTarget={element:el,id:el?.id,sentenceId:el?.dataset.playSentence,sourceId:fields.sourceId};}parent.postMessage({channel,action,...fields,...frameIdentity},hostOrigin);}
let lastReturnTarget=null;
const states={queued:'排队',running:'处理中',slow:'仍在等待，全文可读',validating:'核对来源和结构',repairing:'修复本项一次',ready:'已就绪',invalid:'来源或结构未通过',failed:'请求失败',timeout:'本项超时',cancelled:'已取消',blocked:'依赖阻塞，本项未发送',interrupted:'上次分析中断',deferred:'服务限流，稍后重试'};
let appliedTasks=new Map(),pendingTasks=new Map(),documentState=null,dispatchState=null,sourceBatch=null,lastSequence=-1,automaticMode=null;
const panel=document.createElement('aside');panel.id='analysis-panel';panel.hidden=true;
panel.innerHTML='<header><b>分层阅读分析</b><button id="analysis-close" aria-label="收起进度">×</button></header><p id="analysis-summary" role="status">完整来源已就绪。</p><p class="analysis-note">资料就绪后默认自动分析；失败或取消后点击开始分析重试。切层不重复生成。</p><div class="analysis-actions"><button id="analysis-start">开始分析</button><button id="analysis-cancel">取消未完成项</button><button id="analysis-apply">应用当前段更新</button></div><div id="analysis-list"></div>';
document.body.append(panel);
const launcher=document.createElement('button');launcher.id='open-analysis';launcher.textContent='分析';document.querySelector('.bar .tools').prepend(launcher);launcher.onclick=()=>panel.hidden=!panel.hidden;
$('analysis-close').onclick=()=>panel.hidden=true;
$('analysis-start').onclick=()=>sendHost('start');$('analysis-cancel').onclick=()=>sendHost('cancel');$('analysis-apply').onclick=()=>applyPending(true);
document.querySelector('.bar .file').textContent=data.title;
document.querySelectorAll('#reader h1,#map h1').forEach(e=>e.textContent=data.title);
document.querySelector('.paper-head .meta span:nth-child(2)').textContent=topics.length+' 个来源单元';
document.querySelector('.paper-head .eyebrow').textContent=data.source.sourceType==='asr'?'本地 ASR 转写 · 识别可能有误，请回听核对':'本地导入文字 · 时间仅沿用来源记录';
$('orientation').hidden=true;
function availability(){
 for(const t of topics){const u=sourceUnits.find(u=>u.id===t.sourceId),outline=appliedTasks.get(u.id+'/outline')?.value,bundle=appliedTasks.get(u.id+'/bundle')?.value,concise=appliedTasks.get(u.id+'/concise')?.value;
  for(const repr of ['concise','keys','points']){const el=$(t.id).querySelector('[data-representation='+repr+']'),ready=repr==='concise'?concise:bundle;let note=el.querySelector('.availability');if(!note){note=document.createElement('p');note.className='availability';el.append(note);}note.hidden=!!ready;note.textContent=pendingTasks.has(u.id+'/'+(repr==='concise'?'concise':'bundle'))?'已就绪，可应用当前段更新。':(states[documentState?.tasks?.[u.id+'/'+(repr==='concise'?'concise':'bundle')]?.status]||'尚未生成')+' · 完整来源可读。';}
  $('quote-'+t.id).disabled=!bundle||!t.claims.length;
  $(t.id).querySelector('[data-listen]').hidden=!data.source.canPlay||!Number.isFinite(u.start);
  $(t.id).querySelector('[data-context]').hidden=!t.note;
  if(outline&&!bundle)$('card-'+t.id).querySelector('h2').textContent=outline.title;
 }
 $('orientation').hidden=!data.orientation.ready;
 $('analysis-apply').disabled=!pendingTasks.size;
 $('analysis-start').disabled=documentState?.status==='running';$('analysis-cancel').disabled=documentState?.status!=='running';
 const gateText=dispatchState?` · 有效并发 ${dispatchState.effective}/${dispatchState.configured} · 请求中 ${dispatchState.active} · 等待 ${dispatchState.waiting}${dispatchState.cooldownSeconds>0?' · 服务限流冷却中':dispatchState.reason==='capacity'?' · 等待空闲请求位':''}`:'';
 const tasks=Object.values(documentState?.tasks||{});const ready=tasks.filter(t=>t.status==='ready').length;
 const retry=['partial','failed','cancelled','interrupted'].includes(documentState?.status);
 launcher.textContent=documentState?.status==='running'?`分析中 · ${ready}/${tasks.length}`:retry?'重试未完成':!documentState?(automaticMode==='configure'?'配置分析服务':'开始分析'):'分析状态';
 launcher.onclick=()=>{if(!documentState&&automaticMode==='configure')sendHost('files');else if(!documentState||retry)sendHost('start');else panel.hidden=!panel.hidden;};
 launcher.title=gateText||'全文先读，其他层逐步显示';
 const timeoutCount=tasks.filter(t=>t.status==='timeout').length,blockedCount=tasks.filter(t=>t.status==='blocked').length;
 const failures=(timeoutCount?` · ${timeoutCount} 项超时`:'')+(blockedCount?` · ${blockedCount} 项依赖阻塞（未发送）`:'');
 $('analysis-summary').textContent=documentState?`全文可读 · ${ready}/${tasks.length} 项已就绪${failures} · ${pendingTasks.size} 项待应用${gateText}${documentState.persistenceError?' · 保存失败，后续请求已暂停；当前新结果未确认落盘':''}`:'全文已在本地。其他层尚未生成。';
 $('analysis-list').textContent=Object.entries(documentState?.tasks||{}).filter(([,v])=>v.status!=='ready').map(([key,v])=>{const i=sourceUnits.findIndex(u=>key.startsWith(u.id+'/'));return `${i<0?'全篇定调':'来源 '+(i+1)} / ${key.split('/')[1]}：${states[v.status]||'状态未知'}${v.message?' · '+v.message:''}`;}).join('\n');
}
const productionSync=sync;sync=function(){productionSync();availability();};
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
   const pos=topicSnapshot();data.orientation={ready:true,gist:o.about.text,...Object.fromEntries(['domain','question','about','view','worth'].map(k=>[k,o[k].text]))};document.querySelector('#orientation small').textContent=o.domain.text;render();restoreTopicSnapshot(pos);
  }
 }
 applyPending(initial);availability();
}
window.addEventListener('message',event=>{if(event.source!==parent||event.origin!==hostOrigin||event.data?.channel!==channel||event.data?.sourceRevision!==frameIdentity.sourceRevision||event.data?.frameAttempt!==frameIdentity.frameAttempt||event.data?.initId!==frameIdentity.initId)return;
 if(event.data.action==='state')receiveAnalysis(event.data.analysis,event.data.initial===true,event.data.dispatch);
 if(event.data.action==='policy'){automaticMode=event.data.mode;availability();}
 if(event.data.action==='error'){$('analysis-summary').textContent=event.data.message;panel.hidden=false;}
 if(event.data.action==='locate'&&event.data.sourceRevision===data.source.revision)locateLocalSentence(event.data.sourceId,event.data.sentenceId);
 if(event.data.action==='resume-reading'){
  const saved=lastReturnTarget,button=saved?.element?.isConnected?saved.element:$(saved?.id)||[...document.querySelectorAll('[data-play-sentence]')].find(el=>el.dataset.playSentence===saved?.sentenceId&&el.getClientRects().length);
  (button||$('nav-'+current))?.focus({preventScroll:true});
 }
});
document.addEventListener('click',e=>{
 if(e.target.closest('[data-host-question]')){closeDrawer(true);sendHost('tools');}
 else if(e.target.closest('[data-host-files]')){closeDrawer(true);sendHost('files');}
 else if(e.target.closest('[data-host-new]')){closeDrawer(true);sendHost('new-analysis');}
 else if(e.target.closest('[data-host-analysis]')){closeDrawer(true);launcher.onclick();}
});
const returnTools=document.createElement('button');returnTools.id='host-questions';returnTools.textContent='问答';returnTools.onclick=()=>sendHost('tools');document.querySelector('.bar .tools').append(returnTools);
const files=document.createElement('button');files.id='host-files';files.textContent='← 返回文件列表';files.title='查看其他文件，保留当前阅读位置';files.onclick=()=>sendHost('files');document.querySelector('.bar .brand').after(files);
const create=document.createElement('button');create.id='host-new-analysis';create.textContent='＋ 新建分析';create.title='导入新的文本、音频或视频';create.onclick=()=>sendHost('new-analysis');document.querySelector('.bar').append(create);
availability();sendHost('ready');
