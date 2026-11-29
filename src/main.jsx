import ReaderApp from './ReaderApp.jsx';
import SubtitleChoice from './SubtitleChoice.jsx';
import React,{useState,useEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {invoke,isTauri} from '@tauri-apps/api/core';
import './style.css';
import {responseJSON} from './http-response.js';
import './fluent.css';
import AnalysisPanel from './AnalysisPanel';
import EvidencePlayer from './EvidencePlayer.jsx';
import './unified-workspace.css';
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
import ApiSettings from './ApiSettings';
import TrialEngineSetup from './TrialEngineSetup';
import Icon from './Icon';
import StageProgress from './StageProgress';
import AudioProxyStatus,{proxyActive} from './AudioProxyStatus';
import ASRRecoveryStatus from './ASRRecoveryStatus';
import RecentFiles from './RecentFiles';
import {ProductTerms} from './ProductWelcome';
import {exportFilename,saveDesktopExport} from './desktop-files.js';
import {recoveryDeadline,pollRecovery} from './asr-recovery';
import {engineStatusText} from './engine-status';
import {protectedFileUrl} from './subtitle-reading.js';
import brandMark from './assets/brand/soundquill-mark.svg';
import './r7-layout.css';
import './analysis-reader.css';
import './mature.css';
import './understanding-v11.css';
import {apiUrl as API,trialBuild,asrJobUrl} from './asr-options';
const stages={queued:'已加入队列',probing:'正在检查媒体',checking_audio:'正在核对已有音轨',checking_audio_integrity:'正在校验完整音频时间轴',recovering_media:'正在准备完整播放副本',checking_playback:'正在核对播放首尾',checking_playback_integrity:'正在核对完整播放音轨',extracting:'正在准备16kHz单声道音轨',waiting_gpu:'等待转写',starting_worker:'正在启动本地转写',transcribing:'正在听见与对齐',completed:'文字已就绪',cancelled:'已取消',cancelling:'正在停止',failed:'处理失败'};
let sessionPromise;
let desktopInstance;
async function ensureDesktop(){if(!isTauri())return;const status=await invoke('backend_status');if(!status.ready||!status.instance)throw Error(status.error||'桌面后端尚未就绪，请重新打开应用。');if(desktopInstance&&desktopInstance!==status.instance)throw Error('桌面后端已更换，请重新打开应用。');desktopInstance=status.instance;}
async function readHealth(){await ensureDesktop();const response=await fetch(API+'/api/health',{cache:'no-store'});if(!response.ok)throw Error('本地后端健康检查失败。');const health=await response.json();if(isTauri()&&health.desktop_instance!==desktopInstance)throw Error('本地端口不属于当前桌面实例，已拒绝连接。');return health;}
function connectSession(){if(!sessionPromise)sessionPromise=(async()=>{const capability=await bootstrapLocalSession(readHealth,options=>fetch(API+'/api/session',options));window.dispatchEvent(new CustomEvent('soundquill-session',{detail:capability}));return capability;})().catch(error=>{sessionPromise=null;throw error;});return sessionPromise;}
async function authorizedFetch(path,options={},retry=true){await ensureDesktop();const capability=await connectSession();const headers=new Headers(options.headers);headers.set('X-SoundQuill-Session',capability);const response=await fetch(API+path,{...options,headers,cache:'no-store'});if(response.status===401&&retry){sessionPromise=null;return authorizedFetch(path,options,false);}return response;}
async function request(path,options){if(path==='/api/health')return readHealth();return responseJSON(await authorizedFetch(path,options));}
function clock(s){return `${Math.floor(s/60).toString().padStart(2,'0')}:${Math.floor(s%60).toString().padStart(2,'0')}`;}
function App(){
 const [panel,setPanel]=useState(null),[toolsVisited,setToolsVisited]=useState(false),[playTarget,setPlayTarget]=useState(null);
 const readerHost=useRef(null);
 const [readerRevision,setReaderRevision]=useState(null);
 const [health,setHealth]=useState(null),[file,setFile]=useState(null),[history,setHistory]=useState([]),[job,setJob]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[provider,setProvider]=useState('nano'),[localUrl,setLocalUrl]=useState('');
 useEffect(()=>{setPanel(null);setToolsVisited(false);setPlayTarget(null);},[job?.id,job?.asr_attempt_id]);
 const input=useRef(),selectionEpoch=useRef(0);
 const [sourceFile,setSourceFile]=useState(null);
 const [terms,setTerms]=useState(false),[fileNotice,setFileNotice]=useState(''),[saveStatus,setSaveStatus]=useState(null);
 const exportLock=useRef(false);
 const [experimentalCuts,setExperimentalCuts]=useState(false);
 const [subtitleChoice,setSubtitleChoice]=useState(null);
 const workflowValue=useWorkflow(job,request,authorizedFetch),analysisDestination=useAnalysisDestination(request);
 const [analysisMode,setAnalysisMode]=useState('manual');
 const [importKind,setImportKind]=useState('media');
 useEffect(()=>{setAnalysisMode('manual');setReaderRevision(null);},[job?.id,job?.asr_attempt_id]);
 const resumeLock=useRef(false),jobIdentity=useRef(null),jobAttempt=useRef(null),recoveryWatch=useRef(null),viewEpoch=useRef(0);
 jobIdentity.current=job?.id;
 jobAttempt.current=job?.asr_attempt_id;
 const [resumeInfo,setResumeInfo]=useState(null),[resuming,setResuming]=useState(false),[recoveryPaused,setRecoveryPaused]=useState(false),[viewGeneration,setViewGeneration]=useState(0);
 function invalidateView(){viewEpoch.current++;setViewGeneration(viewEpoch.current);}
 const duration=Number(job?.duration??job?.transcript?.duration)||0;
 const [readingLayout,setReadingLayout]=useState(null);
 useEffect(()=>{let alive=true;setReadingLayout(null);if(job?.state!=='completed')return;const id=job.id,attempt=job.asr_attempt_id;request(`/api/jobs/${id}/subtitles`).then(value=>{if(alive&&jobIdentity.current===id&&jobAttempt.current===attempt)setReadingLayout(value);}).catch(()=>{if(alive)setReadingLayout({status:'unavailable',cues:[],warnings:['按句字幕暂不可用，原始字幕仍保留。']});});return()=>{alive=false;};},[job?.id,job?.asr_attempt_id,job?.state]);
 const [session,setSession]=useState('');
 const [checking,setChecking]=useState(false);
 const healthEpoch=useRef(0);
 async function recheckEngine(){const epoch=++healthEpoch.current;setChecking(true);setError('');try{if(isTauri()){const status=await invoke('backend_retry');if(!status.ready)throw Error(status.error||'本地环境尚未就绪。');}sessionPromise=null;desktopInstance=null;const next=await readHealth();if(epoch!==healthEpoch.current)return {...next,superseded:true};setHealth(next);if(next.service_ready){try{const values=await request('/api/jobs');if(epoch===healthEpoch.current)setHistory(values);}catch(e){if(epoch===healthEpoch.current)setError('引擎检测已完成，但历史列表读取失败：'+e.message);}}return next;}catch(e){const failed={ready:false,error:e.message};if(epoch===healthEpoch.current)setHealth(failed);return {...failed,superseded:epoch!==healthEpoch.current};}finally{if(epoch===healthEpoch.current)setChecking(false);}}
 useEffect(()=>{const listener=event=>setSession(event.detail);window.addEventListener('soundquill-session',listener);return()=>window.removeEventListener('soundquill-session',listener);},[]);
 const active=job&&!['completed','failed','cancelled'].includes(job.state);
 const proxyPending=proxyActive(job?.audio_proxy);
 useEffect(()=>{if(!active||!analysisDestination?.configured)return;request(`/api/jobs/${job.id}/analysis-workflow/ensure-opening`,{method:'POST'}).catch(e=>setError(e.message));},[job?.id,job?.asr_attempt_id,active,analysisDestination?.authorization_generation]);
 useEffect(()=>{const epoch=healthEpoch.current;request('/api/health').then(value=>{if(epoch===healthEpoch.current)setHealth(value);}).catch(e=>{if(epoch===healthEpoch.current)setHealth({ready:false,error:isTauri()?e.message:'本地服务尚未启动。请运行启动脚本。'});});request('/api/jobs').then(value=>{if(epoch===healthEpoch.current)setHistory(value);}).catch(e=>{if(isTauri()&&epoch===healthEpoch.current)setError(e.message);});},[]);
 useEffect(()=>{setLocalUrl('');if(!(file instanceof Blob))return;const url=URL.createObjectURL(file);setLocalUrl(url);return()=>URL.revokeObjectURL(url);},[file]);
 useEffect(()=>{if(!job||job.state==='failed'&&job.asr_recovery?.status==='checking')return;let mounted=true,timer,requestTimer,controller;const id=job.id,epoch=viewEpoch.current;async function refresh(){controller=new AbortController();requestTimer=setTimeout(()=>controller.abort(),2500);try{const value=await request(`/api/jobs/${id}`,{signal:controller.signal});if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id){setJob(value);if(active&&['completed','failed','cancelled'].includes(value.state))request('/api/jobs').then(setHistory);}}catch(e){if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id)setError(e.name==='AbortError'?'本地状态读取超时，请重新选择任务或检查本地服务。':e.message);}finally{clearTimeout(requestTimer);if(mounted&&viewEpoch.current===epoch&&(active||proxyPending))timer=setTimeout(refresh,700);}}refresh();return()=>{mounted=false;clearTimeout(timer);clearTimeout(requestTimer);controller?.abort();};},[job?.id,active,proxyPending,job?.asr_recovery?.status,viewGeneration]);
 function newAnalysis(){if(active||busy)return;selectionEpoch.current++;setSourceFile(null);invalidateView();setJob(null);setFile(null);setExperimentalCuts(false);setImportKind('media');setPanel(null);setError('');}
 async function choose(next){
  if(active||busy||!next)return;const selection=++selectionEpoch.current,viewAtSelection=viewEpoch.current;setError('');
  try{
   const selected=next.nativePath?{kind:'media',file:next}:await classifySelectedFile(next);
   if(selection!==selectionEpoch.current||viewAtSelection!==viewEpoch.current)return;
   if(next.nativePath&&!/\.(mp4|mkv|mov|mp3|wav)$/i.test(next.name))throw Error('请选择支持的音视频文件。');
   invalidateView();setSubtitleChoice(null);setExperimentalCuts(false);setJob(null);
   if(selected.kind==='text'){setFile(null);setSourceFile(next);setImportKind('text');}
   else{setSourceFile(null);setFile(next);setImportKind('media');}
  }catch(error){if(selection===selectionEpoch.current&&viewAtSelection===viewEpoch.current)setError(String(error?.message||error));}
 }
 async function chooseFromDisk(){if(active||busy)return;if(!isTauri()){input.current?.click();return;}try{const selected=await invoke('native_pick_media');if(selected?.status==='selected')choose({name:selected.name,nativePath:selected.path});}catch(error){setError(String(error?.message||error));}}
 function removeHistory(id){setHistory(items=>items.filter(item=>item.id!==id));if(jobIdentity.current===id){invalidateView();setJob(null);setFile(null);setSaveStatus(null);}}
 async function start(){setBusy(true);setError('');try{
  let value;if(file.nativePath){value=await request('/api/jobs/import-media',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:file.nativePath,provider,...(subtitleChoice?.mode==='subtitle'?{subtitle:subtitleChoice.subtitle}:{}),input_boundary_policy:trialBuild&&experimentalCuts&&provider==='nano'?'pause-safe-v1':'fixed20'})});}else{const form=new FormData();form.append('file',file);value=await request(asrJobUrl(provider,trialBuild&&experimentalCuts),{method:'POST',body:form});}setJob(value);setFile(null);setExperimentalCuts(false);request('/api/jobs').then(setHistory);
  try{await request(`/api/jobs/${value.id}/analysis-workflow/ensure-opening`,{method:'POST'});}catch(e){setError('转写已开始；预分析状态暂不可用：'+e.message);}
 }catch(e){setError(e.message);}finally{setBusy(false);}}
 async function cancel(){try{setJob(await request(`/api/jobs/${job.id}/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{setRecoveryPaused(false);if(job?.state!=='failed'||job.asr_recovery?.status!=='checking')return;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;recoveryWatch.current=recoveryDeadline(recoveryWatch.current,`${id}:${attempt}`,job.asr_recovery);return pollRecovery({deadline:recoveryWatch.current.deadline,read:signal=>request(`/api/jobs/${id}`,{signal}),accept:value=>{if(viewEpoch.current!==epoch||jobIdentity.current!==id||jobAttempt.current!==attempt||value.asr_attempt_id!==attempt)return false;setJob(value);if(value.asr_recovery?.status!=='checking')request('/api/jobs').then(setHistory).catch(()=>{});return true;},onError:()=>{if(viewEpoch.current===epoch)setError('安全状态读取暂时失败。请重新选择此任务读取最新状态；不会据此解除门禁。');},onStop:reason=>{if(['deadline','read_failed'].includes(reason)&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setRecoveryPaused(true);}});},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,viewGeneration]);
 useEffect(()=>{setResumeInfo(null);if(!job||!['failed','cancelled'].includes(job.state))return;let mounted=true;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;request(`/api/jobs/${id}/resume-info`).then(value=>{if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setResumeInfo(value);}).catch(()=>{});return()=>{mounted=false;};},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,job?.asr_recovery?.can_start_new_task,viewGeneration]);
 async function resume(){if(resumeLock.current||!job)return;invalidateView();const epoch=viewEpoch.current;resumeLock.current=true;setResuming(true);const id=job.id;try{const value=await request(`/api/jobs/${id}/resume`,{method:'POST'});if(viewEpoch.current===epoch&&jobIdentity.current===id){invalidateView();setJob(value);setError('');}request('/api/jobs').then(setHistory);}catch(e){if(viewEpoch.current===epoch&&jobIdentity.current===id)setError(e.message);}finally{resumeLock.current=false;setResuming(false);}}
 async function refreshRecovery(){const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;try{const value=await request(`/api/jobs/${id}`);if(viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt&&value.asr_attempt_id===attempt)setJob(value);}catch(e){if(viewEpoch.current===epoch)setError(e.message);}}
 async function cancelSummary(){try{setJob(await request(`/api/jobs/${job.id}/summary/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{if(!job||!['queued','running','cancelling'].includes(job.summary_status))return;const timer=setInterval(()=>request(`/api/jobs/${job.id}`).then(setJob).catch(e=>setError(e.message)),700);return()=>clearInterval(timer);},[job?.id,job?.summary_status]);
 function seek(target,{play=false}={}){if(!readerRevision){setError('完整来源仍在加载，请稍后定位。');return;}const segment=typeof target==='string'?segments.find(s=>s.segment_id===target):segments.find(s=>Number.isFinite(s.start)&&s.start<=target&&target<s.end);
  if(!segment){setError('来源已变化或引用没有可定位的原段，未跳转。');return;}
  if(!textSource&&Number.isFinite(segment.start)&&segment.start>=0)setPlayTarget({projectId:job.id,attemptId:job.asr_attempt_id??null,sourceRevision:readerRevision,segmentId:segment.segment_id,start:segment.start,end:segment.end,play});
  else{if(readerHost.current?.locateSegment(segment.segment_id))setPanel(null);else setError('原文定位暂不可用，请待完整来源加载。');}
 }
 async function download(ext,original=false){if(exportLock.current||!job)return;exportLock.current=true;setSaveStatus({status:'saving'});try{const reading=!original&&!textSource&&['srt','vtt'].includes(ext)&&readingLayout?.status==='ready',approximate=reading&&readingLayout.approximate;if(isTauri()){const result=await saveDesktopExport({fetcher:authorizedFetch,invoke,id:job.id,name:job.name,extension:ext,reading,approximate});setSaveStatus(result.status==='saved'?result:null);}else{const response=await authorizedFetch(`/api/jobs/${job.id}/export/${ext}${reading?'?layout=reading':''}`);if(!response.ok)throw Error('无法生成导出文件，请检查任务状态。');const url=URL.createObjectURL(await response.blob());const anchor=document.createElement('a');anchor.href=url;anchor.download=exportFilename(job.name,ext,{reading,approximate});anchor.click();setTimeout(()=>URL.revokeObjectURL(url),10000);setSaveStatus(null);setFileNotice("已交给浏览器下载，请查看浏览器下载列表。");}}catch(error){setSaveStatus({status:'error',message:String(error?.message||error)});}finally{exportLock.current=false;}}
 async function revealExport(){try{await invoke('native_reveal_file',{path:saveStatus.path});}catch(error){setSaveStatus(value=>({...value,status:'error',message:'文件已保存，但打开文件夹失败：'+String(error?.message||error)}));}}
 function fileUrl(path){return protectedFileUrl(API,path,session);}
 const stableProgress=job&&workflowValue.progress?.job_id===job.id&&workflowValue.progress.attempt_id===(job.asr_attempt_id??null)&&workflowValue.progress.stable===true?workflowValue.progress:null;
 const segments=sourceSegments(job,stableProgress);
 const textSource=job?.input_source?.kind==='text';
 const source=job?fileUrl(`/api/jobs/${job.id}/media`):localUrl;
 const continuous=job?.state==='completed'&&segments.length>0;

 return <SourceReferencesProvider segments={segments}><div className={(job?'shell sq-paper sq-mature is-workbench':'shell sq-paper sq-mature')+(continuous?' sq-reading-mode':'')+' unified-workspace'}>
  <aside className="library-sidebar" aria-label="文件与设置" hidden={continuous&&panel!=='files'} inert={continuous&&panel!=='files'?true:undefined}>
   {continuous&&<button className="drawer-close" onClick={()=>{setPanel(null);readerHost.current?.resume();}}>关闭文件与设置 ×</button>}
   <div className="brand"><img src={brandMark} className="brand-mark" alt=""/><div>听见<small>SoundQuill</small></div></div>
   <div className="local">从内容到理解</div>
    <button className="new" disabled={active||busy} onClick={newAnalysis}><Icon name="add"/>导入内容</button>
   <div className="label">最近文件</div>
   <RecentFiles items={history} currentId={job?.id} active={active} busy={busy||saveStatus?.status==='saving'} stageLabels={stages} onSelect={h=>{if(!active){invalidateView();setJob(h);setFile(null);setExperimentalCuts(false);setError('');setFileNotice('');setSaveStatus(null);}}} onRemoved={removeHistory} onNotice={setFileNotice} request={request} invoke={invoke} desktop={isTauri()}/>
   <div className="sidebar-settings">{trialBuild&&<TrialEngineSetup request={request} onConfigured={recheckEngine} health={health}/>}<ApiSettings request={request}/><StorageSettings request={request}/></div>
   <button className="sidebar-help" onClick={()=>setTerms(true)}>使用说明</button>

   {continuous&&<section className="file-details" aria-label="当前文件与导出">   <div className="task-heading"><div><h1 title={job.name}>{job.name}</h1><p>{job.input_boundary_policy==='pause-safe-v1'?'按停顿分段 · ':''}{stages[job.stage]||job.stage}{segments.length>0?` · ${segments.length} 条原文`:''}{duration>0?` · ${clock(duration)}`:''}{job.elapsed_s?` · 已用 ${job.elapsed_s.toFixed(1)} 秒`:''}</p></div><div className="task-actions">{active&&<button className="select" disabled={job.state==='cancelling'} onClick={cancel}>{job.state==='cancelling'?'正在停止…':'取消转写'}</button>}{job.state==='completed'&&<div className="exports">{['txt','srt','vtt'].map(ext=><button className="select" disabled={saveStatus?.status==="saving"||!job.exports.includes(ext)} key={ext} onClick={()=>download(ext)}>{ext.toUpperCase()}{['srt','vtt'].includes(ext)&&readingLayout&&readingLayout.status!=='ready'?'（原段）':''}<Icon name="arrow_download"/></button>)}<details className="legacy-summary"><summary>导出与字幕详情</summary>{job.exports.includes('json')&&<button className="select" onClick={()=>download('json',true)}>原始 JSON</button>}{['srt','vtt'].filter(ext=>job.exports.includes(ext)).map(ext=><button className="select" key={ext} onClick={()=>download(ext,true)}>原始 {ext.toUpperCase()}</button>)}{readingLayout?.warnings?.map((warning,index)=><p key={index}>{warning}</p>)}<p>按句字幕保留原文段引用。近似时间的下载文件名会标注“近似时间”。</p></details></div>}</div></div>
   {job.input_source?.kind==='media-subtitle'&&<p className="notice">文字来源：{job.input_source.label} · {job.input_source.language} · 已跳过 ASR。字幕时间与原声是否一致仍需回听核对。</p>}
   {active&&<StageProgress label={stages[job.stage]||'正在处理'} completed={job.progress?.completed_chunks} total={job.progress?.total_chunks} stopping={job.state==='cancelling'}/>}
   <AudioProxyStatus value={job.audio_proxy} onCancel={!active?cancel:undefined}/>
    <ASRRecoveryStatus job={job} paused={recoveryPaused} onRefresh={refreshRecovery}/>{resumeInfo?.available&&<div className="notice"><p>{resumeInfo.message}{resumeInfo.legacy_unrecoverable_chunks>0?` 旧版本有 ${resumeInfo.legacy_unrecoverable_chunks} 段未落盘，不能恢复文字。`:''}</p><button className="select" disabled={resuming||!health?.ready||job.asr_recovery?.can_start_new_task===false} onClick={resume}>{resuming?'正在继续…':resumeInfo.durable_chunks>0?`继续剩余转写（保留 ${resumeInfo.durable_chunks} 段）`:resumeInfo.audio_available?'复用音轨重新识别':'重新检查转写'}</button></div>}{job.warnings?.map(w=><div className="notice" key={w}>{w}</div>)}
</section>}
  </aside>
  <main>
  {!continuous&&<header className="app-toolbar"><span>{health?.build_commit&&<small title={health.build_commit}>阅读版 {health.build_commit.slice(0,7)} · </small>}听见</span><span className="chip" aria-label="本地引擎配置状态" title="仅表示引擎配置检查结果；是否允许转写以任务安全状态为准。">{engineStatusText(health)}</span></header>}
  {(error||!continuous&&importKind==='media'&&health&&!health.ready)&&<div className="alert" role="alert">{error||health.error}{error&&<button className="text-action" onClick={()=>setError('')}>收起提示</button>}{health&&!health.ready&&<><p>{health.service_ready?'文字服务已连接，可导入字幕/文本并配置在线分析。本地转写暂不可用。':'本地服务尚未连接，请检查启动状态。'} 重新检测不会发送分析文字。</p><button className="select" disabled={checking||busy} onClick={recheckEngine}>{checking?'正在重新检测…':'重新检测本地转写'}</button></>}</div>}
  {fileNotice&&<div className="export-feedback" role="status">{fileNotice}<button className="text-action" onClick={()=>setFileNotice('')}>关闭</button></div>}
  {saveStatus&&<div className={`export-feedback ${saveStatus.status}`} role={saveStatus.status==='error'?'alert':'status'}>{saveStatus.status==='saving'?'正在保存…':saveStatus.status==='saved'?<><span>已保存</span><span className="export-feedback-path">{saveStatus.path}</span><button className="select" onClick={revealExport}>打开文件夹</button></>:saveStatus.message}</div>}
  {!job?<><div className="import-kind" role="group" aria-label="内容类型"><button aria-pressed={importKind==='media'} onClick={()=>setImportKind('media')}>视频 / 音频</button><button aria-pressed={importKind==='text'} onClick={()=>setImportKind('text')}>字幕 / 文本</button></div>{importKind==='text'?<SubtitleImport sourceFile={sourceFile} request={request} destination={analysisDestination} onImported={(value,warning)=>{invalidateView();setJob(value);setError(warning);request('/api/jobs').then(setHistory);}}/>:<>
   <section className="intro"><div className="eyebrow">内容工作台</div><h1>看懂一份内容，从这里开始</h1><p>转写、阅读要点，随时回到原文。</p></section>
   <div className="drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();choose(e.dataTransfer.files[0]);}}><div className="drop-icon"><Icon name="document"/></div><h2>{file?file.name:'将文件放到这里'}</h2><p>{file?`${Number.isFinite(file.size)?(file.size/1024/1024).toFixed(1)+' MB · ':''}准备就绪`:'拖入文件，或从电脑选择一份内容。'}</p><button className="select" disabled={busy} onClick={chooseFromDisk}>{file?'换一份内容':'选择文件'}</button><input ref={input} type="file"  hidden onChange={e=>choose(e.target.files[0])}/><div className="formats">音视频进入转写 · 字幕与文本自动识别</div></div>
   {file&&<SubtitleChoice path={file.nativePath} request={request} onChange={setSubtitleChoice} disabled={busy}/>}
<div className="bottom-row"><label>转写方式<select value={provider} onChange={e=>{setProvider(e.target.value);if(e.target.value!=='nano')setExperimentalCuts(false);}}><option value="nano">中文与真实字幕 · Nano</option><option value="sensevoice">快速文字 · SenseVoice（无字幕）</option></select></label><button className="primary" disabled={!file||busy||(subtitleChoice?.mode==='subtitle'?!subtitleChoice.ready||!health?.service_ready:!health?.ready||file?.nativePath&&subtitleChoice?.mode!=='asr')} onClick={start}>{busy?'正在导入…':subtitleChoice?.mode==='subtitle'?(subtitleChoice.warning?'仍使用有提示字幕并阅读':'使用字幕开始阅读'):'开始本地识别'}<Icon name="chevron_right"/></button></div>
   {trialBuild&&<details className="legacy-summary" aria-label="转写选项"><summary>转写选项</summary><label><input type="checkbox" checked={experimentalCuts} disabled={busy||provider!=='nano'} onChange={e=>setExperimentalCuts(e.target.checked)}/>按停顿分段</label><p>仅用于本次 Nano 转写。完成后显示全文。</p></details>}
   <div className="promise"><span>本地转写</span><span>可靠时间轴</span><span>多格式导出</span></div>
</>}</>:continuous?<ReaderApp buildCommit={health?.build_commit} ref={readerHost} key={job.id+':'+job.asr_attempt_id} job={job} request={request} onSourceRevision={setReaderRevision} onFiles={()=>setPanel('files')} onNewAnalysis={newAnalysis} onTools={()=>{setToolsVisited(true);setAnalysisMode('manual');setPanel('questions');}} onListen={target=>{if(target.projectId===jobIdentity.current&&target.attemptId===(jobAttempt.current??null))setPlayTarget({...target,play:true});}}/>:<section className="processing-document" aria-label="当前内容处理">
   <div className="task-heading"><div><h1 title={job.name}>{job.name}</h1><p>{job.input_boundary_policy==='pause-safe-v1'?'按停顿分段 · ':''}{stages[job.stage]||job.stage}{segments.length>0?` · ${segments.length} 条原文`:''}{duration>0?` · ${clock(duration)}`:''}{job.elapsed_s?` · 已用 ${job.elapsed_s.toFixed(1)} 秒`:''}</p></div><div className="task-actions">{active&&<button className="select" disabled={job.state==='cancelling'} onClick={cancel}>{job.state==='cancelling'?'正在停止…':'取消转写'}</button>}{job.state==='completed'&&<div className="exports">{['txt','srt','vtt'].map(ext=><button className="select" disabled={saveStatus?.status==="saving"||!job.exports.includes(ext)} key={ext} onClick={()=>download(ext)}>{ext.toUpperCase()}{['srt','vtt'].includes(ext)&&readingLayout&&readingLayout.status!=='ready'?'（原段）':''}<Icon name="arrow_download"/></button>)}<details className="legacy-summary"><summary>导出与字幕详情</summary>{job.exports.includes('json')&&<button className="select" onClick={()=>download('json',true)}>原始 JSON</button>}{['srt','vtt'].filter(ext=>job.exports.includes(ext)).map(ext=><button className="select" key={ext} onClick={()=>download(ext,true)}>原始 {ext.toUpperCase()}</button>)}{readingLayout?.warnings?.map((warning,index)=><p key={index}>{warning}</p>)}<p>按句字幕保留原文段引用。近似时间的下载文件名会标注“近似时间”。</p></details></div>}</div></div>
   {job.input_source?.kind==='media-subtitle'&&<p className="notice">文字来源：{job.input_source.label} · {job.input_source.language} · 已跳过 ASR。字幕时间与原声是否一致仍需回听核对。</p>}
   {active&&<StageProgress label={stages[job.stage]||'正在处理'} completed={job.progress?.completed_chunks} total={job.progress?.total_chunks} stopping={job.state==='cancelling'}/>}
   <AudioProxyStatus value={job.audio_proxy} onCancel={!active?cancel:undefined}/>
    <ASRRecoveryStatus job={job} paused={recoveryPaused} onRefresh={refreshRecovery}/>{resumeInfo?.available&&<div className="notice"><p>{resumeInfo.message}{resumeInfo.legacy_unrecoverable_chunks>0?` 旧版本有 ${resumeInfo.legacy_unrecoverable_chunks} 段未落盘，不能恢复文字。`:''}</p><button className="select" disabled={resuming||!health?.ready||job.asr_recovery?.can_start_new_task===false} onClick={resume}>{resuming?'正在继续…':resumeInfo.durable_chunks>0?`继续剩余转写（保留 ${resumeInfo.durable_chunks} 段）`:resumeInfo.audio_available?'复用音轨重新识别':'重新检查转写'}</button></div>}{job.warnings?.map(w=><div className="notice" key={w}>{w}</div>)}

   {stableProgress?.text&&<section className="partial-source"><h2>已保存原文 · 尚未完成</h2><p className="plain-text">{stableProgress.text}</p></section>}
   <button className="select" onClick={()=>{setToolsVisited(true);setPanel('questions');}}>查看预分析与历史</button>
  </section>}
  </main>
  {job&&toolsVisited&&<aside className="question-drawer" hidden={panel!=='questions'} inert={panel!=='questions'?true:undefined} aria-label="问答与历史分析"><header><h2>问答与历史分析</h2><button onClick={()=>{setPanel(null);readerHost.current?.resume();}}>收起 ×</button></header><nav><button aria-pressed={analysisMode==='manual'} onClick={()=>setAnalysisMode('manual')}>问答 / 摘要</button><button aria-pressed={analysisMode!=='manual'} onClick={()=>setAnalysisMode('workflow')}>预分析 / 纠错记录</button></nav>
   {continuous&&<div hidden={analysisMode!=='manual'}><AnalysisPanel key={job.id} projectId={job.id} request={request} authorizedFetch={authorizedFetch} seek={seek}/></div>}
   <div hidden={analysisMode==='manual'&&continuous}><WorkflowPanel key={job.id} job={job} value={workflowValue} destination={analysisDestination} seek={seek}/>{workflowValue.corrections?.view?.length>0&&<details className="accepted-corrections"><summary>已接受纠错的展示文本（原始来源不变）</summary>{segments.map(segment=><p key={segment.segment_id}><CorrectionParts segment={segment} view={workflowValue.corrections.view}/></p>)}</details>}</div>
   {['queued','running','cancelling'].includes(job.summary_status)&&<button onClick={cancelSummary}>取消历史摘要任务</button>}
   {job.summary?.points?.length>0&&<details><summary>已保存的历史摘要</summary><UnderstandingView result={job.summary} seek={seek} scope="unknown" label="历史摘要"/></details>}
  </aside>}
  {job&&playTarget&&<EvidencePlayer sourceRevision={readerRevision} job={job} target={playTarget} src={source} track={job.exports?.includes('vtt')?fileUrl(`/api/jobs/${job.id}/export/vtt${readingLayout?.status==='ready'?'?layout=reading':''}`):undefined} onClose={()=>{setPlayTarget(null);readerHost.current?.resume();}}/>}
  {continuous&&panel==='files'&&<button className="file-drawer-backdrop" aria-label="收起文件与设置" onClick={()=>{setPanel(null);readerHost.current?.resume();}}/>}
  {terms&&<ProductTerms onClose={()=>setTerms(false)}/>}</div></SourceReferencesProvider>;
}
createRoot(document.getElementById('root')).render(<App/>);
