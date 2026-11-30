import ReaderApp from './ReaderApp.jsx';
import SubtitleChoice from './SubtitleChoice.jsx';
import React,{useState,useEffect,useLayoutEffect,useRef,useSyncExternalStore} from 'react';
import {createRoot} from 'react-dom/client';
import {invoke,isTauri} from '@tauri-apps/api/core';
import {getCurrentWebview} from '@tauri-apps/api/webview';
import './tokens_and_host.css';
import {responseJSON} from './http-response.js';
import AnalysisPanel from './AnalysisPanel';
import EvidencePlayer from './EvidencePlayer.jsx';
import {SourceReferencesProvider} from './SourceReferenceText.js';
import WorkflowPanel from './WorkflowPanel';
import {CorrectionParts} from './WorkflowContent.js';
import UnderstandingView from './UnderstandingView.js';
import useWorkflow,{useAnalysisDestination} from './useWorkflow';
import {sourceSegments} from './workflow-client.js';
import SubtitleImport from './SubtitleImport';
import {classifySelectedFile} from './import-file.js';
import {bootstrapLocalSession} from './session-bootstrap.js';
import StorageSettings from './StorageSettings';
import SettingsDialog from './SettingsDialog.jsx';
import TrialEngineSetup from './TrialEngineSetup';
import ModelSetup from './ModelSetup';
import Icon from './Icon.js';
import {opusSprite} from './opus-icons.js';
import StageProgress from './StageProgress';
import AudioProxyStatus,{proxyActive} from './AudioProxyStatus';
import ASRRecoveryStatus from './ASRRecoveryStatus';
import RecentFiles from './RecentFiles';
import {ProductTerms} from './ProductWelcome';
import {exportFilename,saveDesktopExport} from './desktop-files.js';
import {recoveryDeadline,pollRecovery} from './asr-recovery';
import {protectedFileUrl} from './subtitle-reading.js';
import {apiUrl as API,trialBuild,asrJobUrl} from './asr-options';
import {bilingual as l,t} from './i18n/index.js';
import {preferences} from './preferences.js';

const stageCopy={
 queued:['已加入队列','Queued'],probing:['正在检查媒体','Checking media'],checking_audio:['正在核对已有音轨','Checking existing audio'],
 checking_audio_integrity:['正在校验完整音频时间轴','Checking the audio timeline'],recovering_media:['正在准备完整播放副本','Preparing a playable copy'],
 checking_playback:['正在核对播放首尾','Checking playback boundaries'],checking_playback_integrity:['正在核对完整播放音轨','Checking playback audio'],
 extracting:['正在准备16kHz单声道音轨','Preparing 16 kHz mono audio'],waiting_gpu:['等待转写','Waiting to transcribe'],
 starting_worker:['正在启动本地转写','Starting local transcription'],transcribing:['正在听见与对齐','Transcribing and aligning'],
 worker_entry:['正在启动本地转写','Starting local transcription'],
 fingerprinting:['正在核对音轨与转写检查点','Verifying audio and saved transcription checkpoints'],
 imports:['正在初始化本地转写引擎','Initializing the local transcription engine'],
 imports_complete:['正在检查显卡资源','Checking GPU resources'],cuda_ready:['正在准备本地模型','Preparing the local model'],
 model_loading:['正在加载本地模型到显卡','Loading the local model onto the GPU'],
 model_loaded:['本地模型已就绪，准备转写','Local model ready, preparing transcription'],
 chunk_inference:['正在听见与对齐','Transcribing and aligning'],chunk_completed:['正在听见与对齐','Transcribing and aligning'],
 serializing:['正在保存转写结果','Saving transcription results'],
 completed:['文字已就绪','Text ready'],cancelled:['已取消','Cancelled'],cancelling:['正在停止','Stopping'],failed:['处理失败','Processing failed'],
};
let sessionPromise;
let desktopInstance;
async function ensureDesktop(){if(!isTauri())return;const status=await invoke('backend_status');if(!status.ready||!status.instance)throw Error(status.error||'桌面后端尚未就绪，请重新打开应用。');if(desktopInstance&&desktopInstance!==status.instance)throw Error('桌面后端已更换，请重新打开应用。');desktopInstance=status.instance;}
async function readHealth(){await ensureDesktop();const response=await fetch(API+'/api/health',{cache:'no-store'});if(!response.ok)throw Error('本地后端健康检查失败。');const health=await response.json();if(isTauri()&&health.desktop_instance!==desktopInstance)throw Error('本地端口不属于当前桌面实例，已拒绝连接。');return health;}
function connectSession(){if(!sessionPromise)sessionPromise=(async()=>{const capability=await bootstrapLocalSession(readHealth,options=>fetch(API+'/api/session',options));window.dispatchEvent(new CustomEvent('soundquill-session',{detail:capability}));return capability;})().catch(error=>{sessionPromise=null;throw error;});return sessionPromise;}
async function authorizedFetch(path,options={},retry=true){await ensureDesktop();const capability=await connectSession();const headers=new Headers(options.headers);headers.set('X-SoundQuill-Session',capability);const response=await fetch(API+path,{...options,headers,cache:'no-store'});if(response.status===401){sessionPromise=null;if(retry)return authorizedFetch(path,options,false);}return response;}
async function request(path,options,retry){if(path==='/api/health')return readHealth();return responseJSON(await authorizedFetch(path,options,retry));}
function clock(s){return `${Math.floor(s/60).toString().padStart(2,'0')}:${Math.floor(s%60).toString().padStart(2,'0')}`;}
function App(){
 const prefs=useSyncExternalStore(preferences.subscribe,preferences.getSnapshot);
 const stages=Object.fromEntries(Object.entries(stageCopy).map(([key,copy])=>[key,l(...copy)]));
 const [panel,setPanel]=useState(null),[toolsVisited,setToolsVisited]=useState(false),[playTarget,setPlayTarget]=useState(null);
 const [settingsOpen,setSettingsOpen]=useState(false),[sidebarCollapsed,setSidebarCollapsed]=useState(false);
 const [pasteOpen,setPasteOpen]=useState(false),[dropActive,setDropActive]=useState(false);
 const [pastedText,setPastedText]=useState(null),[pasteReset,setPasteReset]=useState(0);
 const dropButton=useRef(null);
 const dropZone=useRef(null),nativeDrag=useRef(false),handleNativeDrop=useRef(null);
 const libraryControl=useRef(null),revealControl=useRef(null),libraryFocus=useRef(null);
 const readerHost=useRef(null);
 const [readerRevision,setReaderRevision]=useState(null);
 const [health,setHealth]=useState(null),[file,setFile]=useState(null),[history,setHistory]=useState([]),[job,setJob]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[chosenProvider,setProvider]=useState(null),[localUrl,setLocalUrl]=useState('');
 useEffect(()=>{setPanel(null);setToolsVisited(false);setPlayTarget(null);},[job?.id,job?.asr_attempt_id]);
 const provider=health?.providers?.includes(chosenProvider)?chosenProvider:health?.default_provider??'sensevoice';
 const input=useRef(),selectionEpoch=useRef(0);
 const intakeLock=useRef(false);
 const [sourceFile,setSourceFile]=useState(null);
 const [terms,setTerms]=useState(false),[fileNotice,setFileNotice]=useState(''),[saveStatus,setSaveStatus]=useState(null);
 const exportLock=useRef(false);
 const [experimentalCuts,setExperimentalCuts]=useState(false);
 const [subtitleChoice,setSubtitleChoice]=useState(null);
 const workflowValue=useWorkflow(job,request,authorizedFetch),analysisDestination=useAnalysisDestination(request);
 const [analysisMode,setAnalysisMode]=useState('manual');
 useEffect(()=>{setAnalysisMode('manual');setReaderRevision(null);},[job?.id,job?.asr_attempt_id]);
 const resumeLock=useRef(false),clearLock=useRef(false),jobIdentity=useRef(null),jobAttempt=useRef(null),recoveryWatch=useRef(null),viewEpoch=useRef(0);
 jobIdentity.current=job?.id;
 jobAttempt.current=job?.asr_attempt_id;
 const [resumeInfo,setResumeInfo]=useState(null),[resuming,setResuming]=useState(false),[recoveryPaused,setRecoveryPaused]=useState(false),[viewGeneration,setViewGeneration]=useState(0);
 const [clearing,setClearing]=useState(false);
 function invalidateView(){viewEpoch.current++;setViewGeneration(viewEpoch.current);}
 const duration=Number(job?.duration??job?.transcript?.duration)||0;
 const [readingLayout,setReadingLayout]=useState(null);
 useEffect(()=>{let alive=true;setReadingLayout(null);if(job?.state!=='completed'||job.historyPending)return;const id=job.id,attempt=job.asr_attempt_id;request(`/api/jobs/${id}/subtitles`).then(value=>{if(alive&&jobIdentity.current===id&&jobAttempt.current===attempt)setReadingLayout(value);}).catch(()=>{if(alive)setReadingLayout({status:'unavailable',cues:[],warnings:['按句字幕暂不可用，原始字幕仍保留。']});});return()=>{alive=false;};},[job?.id,job?.asr_attempt_id,job?.state,job?.historyPending]);
 const [session,setSession]=useState('');
 const [checking,setChecking]=useState(false);
 const healthEpoch=useRef(0);
 async function refreshModelHealth(){const epoch=healthEpoch.current;const next=await readHealth();if(epoch===healthEpoch.current)setHealth(next);}
 useEffect(()=>{
  if(trialBuild||!health?.service_ready)return;
  let active=true;
  async function discover(){
   const detected=await request('/api/models');
   const reusable=detected.models.filter(model=>model.found);
   if(!active||!reusable.length||(!reusable.some(model=>!model.configured)&&health.ready))return;
   const adopted=await request('/api/models/adopt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});
   if(active&&adopted.configured.length)await refreshModelHealth();
  }
  discover().catch(()=>{}); // The settings panel offers a visible retry and reports detection errors.
  return()=>{active=false;};
 },[health?.service_ready]);
 async function recheckEngine(){const epoch=++healthEpoch.current;setChecking(true);setError('');try{if(isTauri()){const status=await invoke('backend_retry');if(!status.ready)throw Error(status.error||'本地环境尚未就绪。');}sessionPromise=null;desktopInstance=null;const next=await readHealth();if(epoch!==healthEpoch.current)return {...next,superseded:true};setHealth(next);if(next.service_ready){try{const values=await request('/api/jobs');if(epoch===healthEpoch.current)setHistory(values);}catch(e){if(epoch===healthEpoch.current)setError('引擎检测已完成，但历史列表读取失败：'+e.message);}}return next;}catch(e){const failed={ready:false,error:e.message};if(epoch===healthEpoch.current)setHealth(failed);return {...failed,superseded:epoch!==healthEpoch.current};}finally{if(epoch===healthEpoch.current)setChecking(false);}}
 useEffect(()=>{const listener=event=>setSession(event.detail);window.addEventListener('soundquill-session',listener);return()=>window.removeEventListener('soundquill-session',listener);},[]);
 const active=job&&!['completed','failed','cancelled'].includes(job.state);
 const proxyPending=proxyActive(job?.audio_proxy);
 useEffect(()=>{if(!active||!analysisDestination?.configured)return;request(`/api/jobs/${job.id}/analysis-workflow/ensure-opening`,{method:'POST'}).catch(e=>setError(e.message));},[job?.id,job?.asr_attempt_id,active,analysisDestination?.authorization_generation]);
 useEffect(()=>{const epoch=healthEpoch.current;request('/api/health').then(value=>{if(epoch===healthEpoch.current)setHealth(value);}).catch(e=>{if(epoch===healthEpoch.current)setHealth({ready:false,error:isTauri()?e.message:'本地服务尚未启动。请运行启动脚本。'});});request('/api/jobs').then(value=>{if(epoch===healthEpoch.current)setHistory(value);}).catch(e=>{if(isTauri()&&epoch===healthEpoch.current)setError(e.message);});},[]);
 useEffect(()=>{setLocalUrl('');if(!(file instanceof Blob))return;const url=URL.createObjectURL(file);setLocalUrl(url);return()=>URL.revokeObjectURL(url);},[file]);
 useEffect(()=>{
  if(!job||job.state==='failed'&&job.asr_recovery?.status==='checking')return;
  let mounted=true,timer,requestTimer,controller;
  const id=job.id,epoch=viewEpoch.current;
  const timeoutMessage='本地状态读取超时，请重新选择任务或检查本地服务。';
  function current(){return mounted&&viewEpoch.current===epoch&&jobIdentity.current===id;}
  async function refresh(){
   controller=new AbortController();
   requestTimer=setTimeout(()=>controller.abort(),15000);
   try{
    const value=await request(`/api/jobs/${id}`,{signal:controller.signal});
    if(!current())return;
    setJob(value);
    setError(previous=>previous===timeoutMessage?'':previous);
    if(active&&['completed','failed','cancelled'].includes(value.state)){
     request('/api/jobs').then(setHistory).catch(e=>setFileNotice(e.message));
    }
   }catch(e){
    if(current())setError(e.name==='AbortError'?timeoutMessage:e.message);
   }finally{
    clearTimeout(requestTimer);
    if(current()&&(active||proxyPending))timer=setTimeout(refresh,700);
   }
  }
  refresh();
  return()=>{mounted=false;clearTimeout(timer);clearTimeout(requestTimer);controller?.abort();};
 },[job?.id,active,proxyPending,job?.asr_recovery?.status,viewGeneration]);
 function newAnalysis(){
  if(active||busy||intakeLock.current)return;
  selectionEpoch.current++;setSourceFile(null);invalidateView();setJob(null);setFile(null);
  setExperimentalCuts(false);setPanel(null);setError('');setPasteOpen(false);setPastedText(null);
  setPasteReset(value=>value+1);setFileNotice('');setSaveStatus(null);
  requestAnimationFrame(()=>dropButton.current?.focus());
 }
 async function choose(next){
  if(active||busy||intakeLock.current||!next)return;const selection=++selectionEpoch.current,viewAtSelection=viewEpoch.current;setError('');
  try{
   const selected=next.nativePath?{kind:'media',file:next}:await classifySelectedFile(next);
   if(selection!==selectionEpoch.current||viewAtSelection!==viewEpoch.current||intakeLock.current)return;
   if(next.nativePath&&!/\.(mp4|mkv|mov|mp3|wav)$/i.test(next.name))throw Error(t('intake.drop.unsupported'));
   invalidateView();setSubtitleChoice(null);setExperimentalCuts(false);setJob(null);
   if(selected.kind==='text'){setFile(null);setPastedText(null);setSourceFile(next);setPasteOpen(true);}
   else{setSourceFile(null);setFile(next);}
  }catch(error){if(selection===selectionEpoch.current&&viewAtSelection===viewEpoch.current)setError(String(error?.message||error));}
 }
 async function chooseFromDisk(){
  if(active||busy||intakeLock.current)return;
  if(!isTauri()){input.current?.click();return;}
  try{
   const selected=await invoke('native_pick_media',{locale:prefs.locale});
   if(selected?.status!=='selected')return;
   await chooseDesktopFile(selected);
  }catch(error){setError(String(error?.message||error));}
 }
 function chooseDesktopFile(selected){
  return choose(selected.text_bytes
   ?new File([Uint8Array.from(selected.text_bytes)],selected.name)
   :{name:selected.name,nativePath:selected.path,size:selected.byte_length});
 }
 handleNativeDrop.current=async({type,position,paths})=>{
  nativeDrag.current=type==='enter'||type==='over';
  const target=position&&document.elementFromPoint(position.x/window.devicePixelRatio,position.y/window.devicePixelRatio);
  const allowed=target&&dropZone.current?.contains(target)&&!active&&!busy&&!settingsOpen&&!terms&&!intakeLock.current;
  setDropActive(Boolean(nativeDrag.current&&allowed));
  if(type!=='drop'||!allowed||!paths?.length)return;
  const selection=++selectionEpoch.current,viewAtSelection=viewEpoch.current;
  setError('');
  try{
   const selected=await invoke('native_open_dropped_file',{path:paths[0],locale:prefs.locale});
   if(selection===selectionEpoch.current&&viewAtSelection===viewEpoch.current&&selected?.status==='selected')await chooseDesktopFile(selected);
  }catch(error){
   if(selection===selectionEpoch.current&&viewAtSelection===viewEpoch.current)setError(String(error?.message||error));
  }
 };
 useEffect(()=>{
  if(!isTauri())return;
  let active=true,unlisten;
  getCurrentWebview().onDragDropEvent(({payload})=>{
   if(active)handleNativeDrop.current(payload);
  }).then(stop=>{if(active)unlisten=stop;else return stop();}).catch(()=>{
   if(active)setError(l('桌面拖放暂不可用，请使用选择文件。','Desktop drag and drop is unavailable. Use Choose file.'));
  });
  return()=>{active=false;unlisten?.();};
 },[]);
 function removeHistory(id){setHistory(items=>items.filter(item=>item.id!==id));if(jobIdentity.current===id){invalidateView();setJob(null);setFile(null);setSaveStatus(null);}}
 function beginIntake(){
  if(active||intakeLock.current)return false;
  intakeLock.current=true;setBusy(true);
  return true;
 }
 function finishIntake(){intakeLock.current=false;setBusy(false);}
 async function start(){if(!file||!beginIntake())return;setError('');try{
  let value;if(file.nativePath){value=await request('/api/jobs/import-media',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:file.nativePath,provider,...(subtitleChoice?.mode==='subtitle'?{subtitle:subtitleChoice.subtitle}:{}),input_boundary_policy:trialBuild&&experimentalCuts&&provider==='nano'?'pause-safe-v1':'fixed20'})});}else{const form=new FormData();form.append('file',file);value=await request(asrJobUrl(provider,trialBuild&&experimentalCuts),{method:'POST',body:form});}setJob(value);setFile(null);setExperimentalCuts(false);request('/api/jobs').then(setHistory);
  try{await request(`/api/jobs/${value.id}/analysis-workflow/ensure-opening`,{method:'POST'});}catch(e){setError('转写已开始；预分析状态暂不可用：'+e.message);}
 }catch(e){setError(e.message);}finally{finishIntake();}}
 async function cancel(){try{setJob(await request(`/api/jobs/${job.id}/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{setRecoveryPaused(false);if(job?.state!=='failed'||job.asr_recovery?.status!=='checking')return;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;recoveryWatch.current=recoveryDeadline(recoveryWatch.current,`${id}:${attempt}`,job.asr_recovery);return pollRecovery({deadline:recoveryWatch.current.deadline,read:signal=>request(`/api/jobs/${id}`,{signal}),accept:value=>{if(viewEpoch.current!==epoch||jobIdentity.current!==id||jobAttempt.current!==attempt||value.asr_attempt_id!==attempt)return false;setJob(value);if(value.asr_recovery?.status!=='checking')request('/api/jobs').then(setHistory).catch(()=>{});return true;},onError:()=>{if(viewEpoch.current===epoch)setError('安全状态读取暂时失败。请重新选择此任务读取最新状态；不会据此解除门禁。');},onStop:reason=>{if(['deadline','read_failed'].includes(reason)&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setRecoveryPaused(true);}});},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,viewGeneration]);
 useEffect(()=>{setResumeInfo(null);if(!job||!['failed','cancelled'].includes(job.state))return;let mounted=true;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;request(`/api/jobs/${id}/resume-info`).then(value=>{if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setResumeInfo(value);}).catch(()=>{});return()=>{mounted=false;};},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,job?.asr_recovery?.can_start_new_task,viewGeneration]);
 async function resume(){if(resumeLock.current||!job)return;invalidateView();const epoch=viewEpoch.current;resumeLock.current=true;setResuming(true);const id=job.id;try{const value=await request(`/api/jobs/${id}/resume`,{method:'POST'});if(viewEpoch.current===epoch&&jobIdentity.current===id){invalidateView();setJob(value);setError('');}request('/api/jobs').then(setHistory);}catch(e){if(viewEpoch.current===epoch&&jobIdentity.current===id)setError(e.message);}finally{resumeLock.current=false;setResuming(false);}}
 async function refreshRecovery(){const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;try{const value=await request(`/api/jobs/${id}`);if(viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt&&value.asr_attempt_id===attempt)setJob(value);}catch(e){if(viewEpoch.current===epoch)setError(e.message);}}
 async function clearAsrLock(){
  if(clearLock.current||!job)return;
  const {id,asr_attempt_id:attempt}=job,epoch=viewEpoch.current;
  const current=()=>viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt;
  clearLock.current=true;setClearing(true);setError('');
  try{
   const value=await request(`/api/jobs/${id}/asr-recovery/clear`,{method:'POST'});
   if(current()){invalidateView();setJob(value);}
   await request('/api/jobs').then(setHistory).catch(error=>setFileNotice(error.message));
  }catch(error){if(current())setError(error.message);}
  finally{clearLock.current=false;setClearing(false);}
 }
 async function cancelSummary(){try{setJob(await request(`/api/jobs/${job.id}/summary/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{if(!job||!['queued','running','cancelling'].includes(job.summary_status))return;const timer=setInterval(()=>request(`/api/jobs/${job.id}`).then(setJob).catch(e=>setError(e.message)),700);return()=>clearInterval(timer);},[job?.id,job?.summary_status]);
 function seek(target,{play=false}={}){if(!readerRevision){setError('完整来源仍在加载，请稍后定位。');return;}const segment=typeof target==='string'?segments.find(s=>s.segment_id===target):segments.find(s=>Number.isFinite(s.start)&&s.start<=target&&target<s.end);
  if(!segment){setError('来源已变化或引用没有可定位的原段，未跳转。');return;}
  if(!textSource&&Number.isFinite(segment.start)&&segment.start>=0)setPlayTarget({projectId:job.id,attemptId:job.asr_attempt_id??null,sourceRevision:readerRevision,segmentId:segment.segment_id,start:segment.start,end:segment.end,play});
  else{if(readerHost.current?.locateSegment(segment.segment_id))setPanel(null);else setError('原文定位暂不可用，请待完整来源加载。');}
 }
 function locateAnswerCitation(citation){
  const segment=segments.find(value=>value.segment_id===citation.segment_id);
  const offset=citation.start_char;
  const quote=Number.isInteger(offset)
   ? Array.from(segment?.text||'').slice(offset,citation.end_char).join('')
   : segment?.text.includes(citation.quote)&&citation.quote;
  const visibleOffset=Number.isInteger(offset)?offset+Array.from(citation.quote.match(/^\s*/u)[0]).length:undefined;
  if(!readerRevision||quote!==citation.quote||!readerHost.current?.locateSegment(citation.segment_id,visibleOffset)){
   setError(l('原文已变化或仍在加载，暂时无法定位。','The source changed or is still loading. The citation cannot be located yet.'));
   return;
  }
  setPanel(null);
  if(!textSource&&Number.isFinite(segment.start))setPlayTarget({projectId:job.id,attemptId:job.asr_attempt_id??null,
   sourceRevision:readerRevision,segmentId:segment.segment_id,start:segment.start,end:segment.end,play:true});
 }
 async function download(ext,original=false){if(exportLock.current||!job)return;exportLock.current=true;setSaveStatus({status:'saving'});try{const reading=!original&&!textSource&&['srt','vtt'].includes(ext)&&readingLayout?.status==='ready',approximate=reading&&readingLayout.approximate;if(isTauri()){const result=await saveDesktopExport({fetcher:authorizedFetch,invoke,id:job.id,name:job.name,extension:ext,reading,approximate});setSaveStatus(result.status==='saved'?result:null);}else{const response=await authorizedFetch(`/api/jobs/${job.id}/export/${ext}${reading?'?layout=reading':''}`);if(!response.ok)throw Error('无法生成导出文件，请检查任务状态。');const url=URL.createObjectURL(await response.blob());const anchor=document.createElement('a');anchor.href=url;anchor.download=exportFilename(job.name,ext,{reading,approximate});anchor.click();setTimeout(()=>URL.revokeObjectURL(url),10000);setSaveStatus(null);setFileNotice("已交给浏览器下载，请查看浏览器下载列表。");}}catch(error){setSaveStatus({status:'error',message:String(error?.message||error)});}finally{exportLock.current=false;}}
 async function revealExport(){try{await invoke('native_reveal_file',{path:saveStatus.path});}catch(error){setSaveStatus(value=>({...value,status:'error',message:'文件已保存，但打开文件夹失败：'+String(error?.message||error)}));}}
 function fileUrl(path){return protectedFileUrl(API,path,session);}
 const stableProgress=job&&workflowValue.progress?.job_id===job.id&&workflowValue.progress.attempt_id===(job.asr_attempt_id??null)&&workflowValue.progress.stable===true?workflowValue.progress:null;
 const segments=sourceSegments(job,stableProgress);
 const textSource=job?.input_source?.kind==='text';
 const source=job?fileUrl(`/api/jobs/${job.id}/media`):localUrl;
 const continuous=job?.state==='completed'&&segments.length>0;

 const readyAi=analysisDestination?.configured===true&&analysisDestination?.text_upload_approved===true;
 const sidebarHidden=continuous?panel!=='files':sidebarCollapsed;
 useLayoutEffect(()=>{
  const target=libraryFocus.current;
  libraryFocus.current=null;
  if(target==='library')libraryControl.current?.focus({preventScroll:true});
  if(target==='reveal')revealControl.current?.focus();
  if(target==='reader')readerHost.current?.resume('files');
 },[sidebarHidden]);
 function closePanel(){
  if(continuous&&panel==='files')libraryFocus.current='reader';
  else readerHost.current?.resume();
  setPanel(null);
 }
 function toggleLibrary(toggle=false){
  if(continuous){
   if(toggle&&panel==='files')closePanel();
   else if(panel!=='files'){libraryFocus.current='library';setPanel('files');}
  }else{
   libraryFocus.current=sidebarCollapsed?'library':'reveal';
   setSidebarCollapsed(!sidebarCollapsed);
  }
 }
 function openQuestions(toggle=false){
  if(!job)return;
  if(toggle&&panel==='questions'){closePanel();return;}
  setToolsVisited(true);setAnalysisMode(continuous?'manual':'workflow');setPanel('questions');
 }
 function closeOverlay(){
  if(panel)closePanel();
  else if(playTarget){setPlayTarget(null);readerHost.current?.resume();}
 }
 useEffect(()=>{
  function onKeyDown(event){
   if(settingsOpen||terms||event.defaultPrevented)return;
   if(event.key==='Escape'){closeOverlay();return;}
   if(!event.ctrlKey||event.altKey||event.metaKey)return;
   if(event.key.toLowerCase()==='n'){event.preventDefault();newAnalysis();}
   else if(event.key===','){event.preventDefault();setSettingsOpen(true);}
   else if(event.key==='\\'){event.preventDefault();toggleLibrary(true);}
   else if(event.key.toLowerCase()==='j'&&job){event.preventDefault();openQuestions(true);}
  }
  window.addEventListener('keydown',onKeyDown);
  return()=>window.removeEventListener('keydown',onKeyDown);
 });
 const exportActions=job?.state==='completed'&&<div className="exports">
  {['txt','srt','vtt'].map(ext=><button className="select" disabled={saveStatus?.status==='saving'||!job.exports?.includes(ext)} key={ext} onClick={()=>download(ext)}>
   {ext.toUpperCase()}{['srt','vtt'].includes(ext)&&readingLayout&&readingLayout.status!=='ready'?l('（原段）',' (original)'):''}
  </button>)}
  <details className="legacy-summary"><summary>{l('导出与字幕详情','Export and subtitle details')}</summary>
   {job.exports?.includes('json')&&<button className="select" onClick={()=>download('json',true)}>{l('原始 JSON','Original JSON')}</button>}
   {['srt','vtt'].filter(ext=>job.exports?.includes(ext)).map(ext=><button className="select" key={ext} onClick={()=>download(ext,true)}>{l('原始','Original')} {ext.toUpperCase()}</button>)}
   {readingLayout?.warnings?.map((warning,index)=><p key={index}>{warning}</p>)}
   <p>{l('按句字幕保留原文段引用。近似时间的下载文件名会标注“近似时间”。','Sentence subtitles preserve original segment references. Approximate timings are marked in the export filename.')}</p>
  </details>
 </div>;
 const stageLabel=job&&(job.state==='running'&&stages[job.asr_stage]||stages[job.stage]||job.stage);
 const documentOverview=job&&<>
  <div className="task-heading"><div><h1 title={job.name}>{job.name}</h1><p>
   {job.input_boundary_policy==='pause-safe-v1'&&l('按停顿分段 · ','Pause-based sections · ')}
   {stageLabel}{segments.length>0&&l(` · ${segments.length} 条原文`,` · ${segments.length} source segments`)}
   {duration>0&&` · ${clock(duration)}`}{job.elapsed_s&&l(` · 已用 ${job.elapsed_s.toFixed(1)} 秒`,` · ${job.elapsed_s.toFixed(1)}s elapsed`)}
  </p></div><div className="task-actions">
   {active&&<button className="select" disabled={job.state==='cancelling'} onClick={cancel}>{job.state==='cancelling'?stages.cancelling:t('processing.cancel')}</button>}{exportActions}
  </div></div>
  {job.input_source?.kind==='media-subtitle'&&<p className="notice">{l('文字来源','Text source')} · {job.input_source.label} · {job.input_source.language} · {l('已跳过转写。字幕时间可回听核对。','Transcription skipped. Listen back to verify subtitle timing.')}</p>}
  {active&&<StageProgress label={stageLabel||l('正在处理','Processing')} completed={job.progress?.completed_chunks} total={job.progress?.total_chunks} stopping={job.state==='cancelling'}/>}
  <AudioProxyStatus value={job.audio_proxy} onCancel={!active?cancel:undefined}/>
  <ASRRecoveryStatus job={job} paused={recoveryPaused} onRefresh={refreshRecovery} onClearLock={clearAsrLock} clearing={clearing}/>
  {resumeInfo?.available&&<div className="notice"><p>{resumeInfo.message}{resumeInfo.legacy_unrecoverable_chunks>0&&l(
   ` 旧版本有 ${resumeInfo.legacy_unrecoverable_chunks} 段未落盘，不能恢复文字。`,
   ` ${resumeInfo.legacy_unrecoverable_chunks} segments were never saved by the older version and cannot be recovered.`,
  )}</p><button className="select" disabled={resuming||!health?.ready||job.asr_recovery?.can_start_new_task===false} onClick={resume}>
   {resuming?l('正在继续…','Resuming…'):resumeInfo.durable_chunks>0?l(
    `继续剩余转写（保留 ${resumeInfo.durable_chunks} 段）`,`Continue transcription (keep ${resumeInfo.durable_chunks} segments)`,
   ):resumeInfo.audio_available?l('复用音轨重新识别','Transcribe the saved audio'):l('重新检查转写','Check transcription again')}
  </button></div>}
  {job.warnings?.map(warning=><div className="notice" key={warning}>{warning}</div>)}
 </>;
 const closeSettings=()=>{setSettingsOpen(false);if(continuous&&panel!=='files')readerHost.current?.resume();};
 const openSettings=()=>setSettingsOpen(true);
 const sourceImported=(value,warning)=>{
  invalidateView();setSourceFile(null);setFile(null);setJob(value);setError(warning);
  request('/api/jobs').then(setHistory).catch(error=>setFileNotice(error.message));
 };
 const selectHistory=item=>{
  if(active||busy||intakeLock.current)return;
  selectionEpoch.current++;invalidateView();setJob(item.state==='completed'?{...item,historyPending:true}:item);setFile(null);setSourceFile(null);
  setExperimentalCuts(false);setError('');setFileNotice('');setSaveStatus(null);setPanel(null);
 };

 return <SourceReferencesProvider segments={segments}>
 <div className={'shell unified-workspace'+(continuous?' sq-reading-mode':'')} data-sidebar={sidebarHidden&&!continuous?'collapsed':'expanded'}>
  <aside className={'library-sidebar'+(continuous&&!sidebarHidden?' is-open':'')} aria-label={t('reader.back')} hidden={sidebarHidden} inert={sidebarHidden||undefined}>
   <div className="brand">
    <Icon name="logo"/>
    <span className="brand-name">{t('app.name')}</span>
    <button ref={libraryControl} className="icon-btn" title={t('sidebar.collapse')} aria-label={t('sidebar.collapse')} onClick={()=>toggleLibrary(true)}><Icon name="panel"/></button>
   </div>
   <button className="new" title={t('sidebar.newTooltip')} disabled={active||busy} onClick={newAnalysis}><Icon name="plus"/><span>{t('sidebar.new')}</span><kbd>Ctrl N</kbd></button>
   <RecentFiles items={history} currentId={job?.id} active={active} busy={busy||saveStatus?.status==='saving'} stageLabels={stages}
    onSelect={selectHistory} onRemoved={removeHistory} onNotice={setFileNotice} request={request} invoke={invoke} desktop={isTauri()}/>
   {continuous&&<details className="file-details"><summary>{t('fileInfo.title')}</summary>{documentOverview}</details>}
   <div className="sidebar-footer">
    <button className="settings-trigger" title={t('sidebar.settingsTooltip')} onClick={openSettings}>
     <Icon name="sliders"/><span className="label">{t('sidebar.settings')}</span>
     <span className="ai-status" data-state={readyAi?'ready':'setup'}><i className="status-dot" aria-hidden="true" data-state={readyAi?'ready':'setup'}/><span>{t(readyAi?'settings.status.ready':'settings.status.setup')}</span></span>
    </button>
    <button className="icon-btn" aria-label={t('a11y.toggleTheme')} title={`${t('sidebar.theme')} · ${t(`appearance.themes.${prefs.themePreference}`)}`}
     onClick={()=>preferences.update({theme:prefs.theme==='dark'?'light':'dark'})}><Icon name={{light:'sun',dark:'moon',system:'monitor'}[prefs.themePreference]}/></button>
    <button className="icon-btn lang-toggle" aria-label={t('a11y.switchLanguage')} title={t('sidebar.language')}
     onClick={()=>preferences.update({locale:prefs.locale==='zh'?'en':'zh'})}>{prefs.locale==='zh'?'EN':'中'}</button>
   </div>
  </aside>
  <main className="workspace-main" inert={continuous&&panel==='files'||undefined}>
   {!continuous&&sidebarCollapsed&&<button ref={revealControl} className="icon-btn sidebar-reveal" aria-label={t('sidebar.expand')} title={t('sidebar.expand')} onClick={()=>toggleLibrary()}><Icon name="panel"/></button>}
   {(job&&error||!continuous&&health&&!health.service_ready)&&<div className="alert" role="alert">
    {job&&error||health?.error}{job&&error&&<button className="text-action" onClick={()=>setError('')}>{t('common.close')}</button>}
    {health&&!health.service_ready&&<button className="select" disabled={checking||busy} onClick={recheckEngine}>{checking?t('settings.status.checking'):l('重新检测本地服务','Check local service again')}</button>}
   </div>}
   {fileNotice&&<div className="export-feedback" role="status">{fileNotice}<button className="text-action" onClick={()=>setFileNotice('')}>{t('common.close')}</button></div>}
   {saveStatus&&<div className={`export-feedback ${saveStatus.status}`} role={saveStatus.status==='error'?'alert':'status'}>
    {saveStatus.status==='saving'?t('common.saving'):saveStatus.status==='saved'?<>
     <span>{t('common.saved')}</span><span className="export-feedback-path">{saveStatus.path}</span><button className="select" onClick={revealExport}>{t('settings.storage.open')}</button>
    </>:saveStatus.message}
    {saveStatus.status!=='saving'&&<button className="text-action" onClick={()=>setSaveStatus(null)}>{t('common.close')}</button>}
   </div>}
   {!job?<section className="intake-stage" onPaste={event=>{
    if(intakeLock.current||event.defaultPrevented||event.target.closest('input,textarea,[contenteditable]'))return;
    const text=event.clipboardData.getData('text/plain');
    if(!text.trim())return;
    event.preventDefault();selectionEpoch.current++;setSourceFile(null);setPastedText({text});setPasteOpen(true);
    const stage=event.currentTarget;
    requestAnimationFrame(()=>stage.querySelector('textarea')?.focus());
   }}>
    <h1>{t('intake.headline')}</h1>
    <div ref={dropZone} className={`drop${file?' has-file':''}${dropActive?' is-dragover':''}`}
     onClick={event=>{if(!file&&!event.target.closest('button,input'))chooseFromDisk();}}
     onDragOver={event=>{event.preventDefault();if(!busy)setDropActive(true);}}
     onDragLeave={event=>{if(!event.currentTarget.contains(event.relatedTarget))setDropActive(false);}}
     onDrop={event=>{event.preventDefault();setDropActive(false);if(!nativeDrag.current)choose(event.dataTransfer.files[0]);}}>
     <input ref={input} type="file" accept=".mp4,.mkv,.mov,.mp3,.wav,.txt,.md,.srt,.vtt" hidden
      onChange={event=>{const selected=event.target.files[0];event.target.value='';choose(selected);}}/>
     {file?<>
      <div className="file-chip"><span className="file-icon"><Icon name="film"/></span><div><strong className="file-name" title={file.nativePath||file.name}>{file.name}</strong>
       <span className="file-meta">{Number.isFinite(subtitleChoice?.duration)&&subtitleChoice.duration>0?`${clock(subtitleChoice.duration)} · `:''}{Number.isFinite(file.size)?`${(file.size/1024/1024).toFixed(1)} MB`:l('本机文件','Local file')}</span></div></div>
      <div className="media-options">
       <label>{t('intake.media.engine')}<select value={provider} disabled={busy} onChange={event=>{setProvider(event.target.value);if(event.target.value!=='nano')setExperimentalCuts(false);}}>
        <option value="sensevoice" disabled={!!health?.providers&&!health.providers.includes('sensevoice')}>{l('极速转写与字幕 · SenseVoice（默认）','Fast transcription with timestamps · SenseVoice (default)')}</option>
        <option value="nano" disabled={!!health?.providers&&!health.providers.includes('nano')}>{l('中文与真实字幕 · Nano（可选）','Chinese with timestamps · Nano (optional)')}</option>
       </select></label>
       <p className="field-help">{t('intake.media.engineHint')}</p>
       <SubtitleChoice path={file.nativePath} request={request} onChange={setSubtitleChoice} disabled={busy}/>
       {health?.service_ready&&!health?.ready&&<p className="notice">{l('本地转写暂不可用，仍可导入字幕或文本。','Local transcription is unavailable. You can still import subtitles or text.')} <button className="text-action" disabled={checking||busy} onClick={recheckEngine}>{t('common.retry')}</button></p>}
       {health?.service_ready&&!health?.ready&&!trialBuild&&<button className="text-action" onClick={openSettings}>{l('设置语音模型','Set up speech models')}</button>}
       {trialBuild&&<details className="legacy-summary"><summary>{l('转写选项','Transcription options')}</summary><label>
        <input type="checkbox" checked={experimentalCuts} disabled={busy||provider!=='nano'} onChange={event=>setExperimentalCuts(event.target.checked)}/>{l('按停顿分段','Split at pauses')}
       </label></details>}
      </div>
      <div className="intake-actions">
       <button ref={dropButton} className="select" disabled={busy} onClick={chooseFromDisk}>{t('intake.media.chooseAnother')}</button>
       <button className="primary" disabled={busy||(subtitleChoice?.mode==='subtitle'?!subtitleChoice.ready||!health?.service_ready:!health?.ready||file.nativePath&&subtitleChoice?.mode!=='asr')} onClick={start}>
        {busy?l('正在导入…','Importing…'):subtitleChoice?.mode==='subtitle'?(subtitleChoice.warning?l('确认并使用字幕','Confirm and use subtitles'):t('intake.media.useSubtitles')):t('intake.media.cta')}
       </button>
      </div>
     </>:<>
      <span className="drop-icon"><Icon name="upload"/></span>
      <h2>{t(dropActive?'intake.drop.active':'intake.drop.title')}</h2>
      <button ref={dropButton} className="select" disabled={busy} onClick={chooseFromDisk}>{t('intake.drop.choose')}</button>
      <p className="formats">MP3, WAV, MP4, MKV, MOV · SRT, VTT · TXT, MD</p>
     </>}
    </div>
    {error&&<p className="drop-error" role="alert">{error} <button className="text-action" onClick={()=>setError('')}>{t('common.close')}</button></p>}
    <details className="intake-paste" open={pasteOpen} onToggle={event=>setPasteOpen(event.currentTarget.open)}>
     <summary><Icon name="text"/><span>{t('intake.paste.toggle')}</span></summary>
     <SubtitleImport key={pasteReset} sourceFile={sourceFile} pastedText={pastedText} request={request} onImported={sourceImported}
      busy={busy} beginIntake={beginIntake} finishIntake={finishIntake}/>
    </details>
    <div className="capability-strip">
     <span>{t('intake.capabilities.local')}</span><span>{t('intake.capabilities.layered')}</span><span>{t('intake.capabilities.citations')}</span>
    </div>
   </section>:continuous?
    <ReaderApp buildCommit={health?.build_commit} ref={readerHost} key={job.id+':'+job.asr_attempt_id} job={job} request={request} onSourceRevision={setReaderRevision}
     preferences={prefs} onPreferences={preferences.update} analysisConfigured={readyAi} onOpenSettings={openSettings} onCloseOverlay={closeOverlay}
     onFiles={toggleLibrary} onNewAnalysis={newAnalysis} onTools={openQuestions} onExport={download}
     onListen={target=>{if(target.projectId===jobIdentity.current&&target.attemptId===(jobAttempt.current??null))setPlayTarget({...target,play:true});}}/>
    :job.historyPending?<p className="notice" role="status">{t('common.loading')}</p>
    :<section className="processing-document" aria-label={l('当前内容处理','Document processing')}>
     {documentOverview}
     {stableProgress?.text&&<section className="partial-source"><h2>{t('processing.partialPreview')}</h2><p className="plain-text">{stableProgress.text}</p></section>}
     <button className="select" onClick={()=>openQuestions()}>{l('查看预分析与历史','View workflow and history')}</button>
    </section>}
  </main>
  {panel==='questions'&&<button className="question-drawer-scrim" aria-label={t('drawer.close')} onClick={closePanel}/>}
  {job&&toolsVisited&&<aside className="question-drawer" data-open={panel==='questions'} hidden={panel!=='questions'} inert={panel!=='questions'||undefined} aria-label={t('drawer.title')}>
   <header><h2>{t('drawer.title')}</h2><button className="icon-btn" aria-label={t('drawer.close')} onClick={closePanel}><Icon name="x"/></button></header>
   {continuous&&<div role="tablist" aria-label={t('drawer.title')}>
    <button id="qa-tab" type="button" role="tab" aria-controls="qa-panel" aria-selected={analysisMode==='manual'} onClick={()=>setAnalysisMode('manual')}>{t('drawer.tabs.manual')}</button>
    <button id="workflow-tab" type="button" role="tab" aria-controls="workflow-panel" aria-selected={analysisMode==='workflow'} onClick={()=>setAnalysisMode('workflow')}>{t('drawer.tabs.workflow')}</button>
   </div>}
   {continuous&&<AnalysisPanel key={job.id} projectId={job.id} request={request} authorizedFetch={authorizedFetch}
    onLocate={locateAnswerCitation} onOpenSettings={openSettings} destination={analysisDestination} textSource={textSource}
    shown={analysisMode==='manual'} open={panel==='questions'}/>}
   {(!continuous||analysisMode==='workflow')&&<div id="workflow-panel" className="drawer-body" role={continuous?'tabpanel':undefined}
    aria-labelledby={continuous?'workflow-tab':undefined}>
     <WorkflowPanel key={job.id} job={job} value={workflowValue} destination={analysisDestination} seek={seek}/>
     {workflowValue.corrections?.view?.length>0&&<details className="accepted-corrections"><summary>{l('已接受的纠错','Accepted corrections')}</summary>
      {segments.map(segment=><p key={segment.segment_id}><CorrectionParts segment={segment} view={workflowValue.corrections.view}/></p>)}
     </details>}
    {['queued','running','cancelling'].includes(job.summary_status)&&<button onClick={cancelSummary}>{l('取消历史摘要任务','Cancel the summary task')}</button>}
    {job.summary?.points?.length>0&&<details><summary>{l('已保存的历史摘要','Saved summary')}</summary><UnderstandingView result={job.summary} seek={seek} scope="unknown" label={l('历史摘要','Saved summary')}/></details>}
   </div>}
  </aside>}
  {job&&playTarget&&<EvidencePlayer sourceRevision={readerRevision} job={job} target={playTarget} src={source}
   track={job.exports?.includes('vtt')?fileUrl(`/api/jobs/${job.id}/export/vtt${readingLayout?.status==='ready'?'?layout=reading':''}`):undefined}
   onUnavailable={target=>{if(!readerHost.current?.locateUnavailableMedia(target))return false;setPlayTarget(null);return true;}}
   onClose={()=>{setPlayTarget(null);readerHost.current?.resume();}}/>}
  {continuous&&panel==='files'&&<button className="file-drawer-backdrop" aria-label={t('sidebar.collapse')} onClick={closePanel}/>}
  {settingsOpen&&<SettingsDialog request={request} onClose={closeSettings}>
   <StorageSettings request={request}/>{trialBuild?<TrialEngineSetup request={request} onConfigured={recheckEngine} health={health}/>:<ModelSetup request={request} onChanged={refreshModelHealth}/>}
   <button className="text-action" onClick={()=>setTerms(true)}>{l('使用说明与服务提示','Product and service information')}</button>
  </SettingsDialog>}
  {terms&&<ProductTerms onClose={()=>setTerms(false)}/>}
 </div></SourceReferencesProvider>;
}
createRoot(document.getElementById('root')).render(<><div hidden dangerouslySetInnerHTML={{__html:opusSprite}}/><App/></>);
