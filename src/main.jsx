import React,{useState,useEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {invoke,isTauri} from '@tauri-apps/api/core';
import './style.css';
import './fluent.css';
import AnalysisPanel from './AnalysisPanel';
import AnalysisWorkspace from './AnalysisWorkspace';
import WorkflowPanel,{WorkflowConsent} from './WorkflowPanel';
import {CorrectionParts} from './WorkflowContent.js';
import useWorkflow,{useAnalysisDestination} from './useWorkflow';
import {armWorkflow,sourceSegments} from './workflow-client.js';
import SubtitleImport from './SubtitleImport';
import {bootstrapLocalSession} from './session-bootstrap.js';
import StorageSettings from './StorageSettings';
import ApiSettings from './ApiSettings';
import TrialEngineSetup from './TrialEngineSetup';
import Icon from './Icon';
import StageProgress from './StageProgress';
import AudioProxyStatus,{proxyActive} from './AudioProxyStatus';
import ASRRecoveryStatus from './ASRRecoveryStatus';
import {recoveryDeadline,pollRecovery} from './asr-recovery';
import {engineStatusText} from './engine-status';
import brandMark from './assets/brand/soundquill-mark.svg';
import './r7-layout.css';
import './analysis-reader.css';
import {apiUrl as API,trialBuild,asrJobUrl} from './asr-options';
const stages={queued:'已加入队列',probing:'正在检查媒体',checking_audio:'正在核对已有音轨',checking_audio_integrity:'正在校验完整音频时间轴',recovering_media:'正在准备完整播放副本',checking_playback:'正在核对播放首尾',checking_playback_integrity:'正在核对完整播放音轨',extracting:'正在准备16kHz单声道音轨',waiting_gpu:'等待转写',starting_worker:'正在启动本地转写',transcribing:'正在听见与对齐',completed:'已完成',cancelled:'已取消',cancelling:'正在停止',failed:'处理失败'};
let sessionPromise;
let desktopInstance;
async function ensureDesktop(){if(!isTauri())return;const status=await invoke('backend_status');if(!status.ready||!status.instance)throw Error(status.error||'桌面后端尚未就绪，请重新打开应用。');if(desktopInstance&&desktopInstance!==status.instance)throw Error('桌面后端已更换，请重新打开应用。');desktopInstance=status.instance;}
async function readHealth(){await ensureDesktop();const response=await fetch(API+'/api/health',{cache:'no-store'});if(!response.ok)throw Error('本地后端健康检查失败。');const health=await response.json();if(isTauri()&&health.desktop_instance!==desktopInstance)throw Error('本地端口不属于当前桌面实例，已拒绝连接。');return health;}
function connectSession(){if(!sessionPromise)sessionPromise=(async()=>{const capability=await bootstrapLocalSession(readHealth,options=>fetch(API+'/api/session',options));window.dispatchEvent(new CustomEvent('soundquill-session',{detail:capability}));return capability;})().catch(error=>{sessionPromise=null;throw error;});return sessionPromise;}
async function authorizedFetch(path,options={},retry=true){await ensureDesktop();const capability=await connectSession();const headers=new Headers(options.headers);headers.set('X-SoundQuill-Session',capability);const response=await fetch(API+path,{...options,headers,cache:'no-store'});if(response.status===401&&retry){sessionPromise=null;return authorizedFetch(path,options,false);}return response;}
async function request(path,options){if(path==='/api/health')return readHealth();const res=await authorizedFetch(path,options);const data=await res.json();if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'请求未成功，请重试。');return data;}
function clock(s){return `${Math.floor(s/60).toString().padStart(2,'0')}:${Math.floor(s%60).toString().padStart(2,'0')}`;}
function App(){
 const [health,setHealth]=useState(null),[file,setFile]=useState(null),[history,setHistory]=useState([]),[job,setJob]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[provider,setProvider]=useState('nano'),[time,setTime]=useState(0),[localUrl,setLocalUrl]=useState('');
 const input=useRef(),media=useRef(),workspace=useRef();
 const [experimentalCuts,setExperimentalCuts]=useState(false);
 const [sourceTarget,setSourceTarget]=useState(null);
 const workflowValue=useWorkflow(job,request,authorizedFetch),analysisDestination=useAnalysisDestination(request);
 const [autoAnalysis,setAutoAnalysis]=useState(false),[autoCorrection,setAutoCorrection]=useState(false),[analysisMode,setAnalysisMode]=useState('default'),[displayCorrections,setDisplayCorrections]=useState(false);
 const [importKind,setImportKind]=useState('media'),[previewAll,setPreviewAll]=useState(false);
 useEffect(()=>{setAnalysisMode('default');setDisplayCorrections(false);setPreviewAll(false);},[job?.id,job?.asr_attempt_id]);
 const resumeLock=useRef(false),jobIdentity=useRef(null),jobAttempt=useRef(null),recoveryWatch=useRef(null),viewEpoch=useRef(0);
 jobIdentity.current=job?.id;
 jobAttempt.current=job?.asr_attempt_id;
 const [resumeInfo,setResumeInfo]=useState(null),[resuming,setResuming]=useState(false),[recoveryPaused,setRecoveryPaused]=useState(false),[viewGeneration,setViewGeneration]=useState(0);
 function invalidateView(){viewEpoch.current++;setViewGeneration(viewEpoch.current);}
 const [transcriptQuery,setTranscriptQuery]=useState(''),[mediaError,setMediaError]=useState(false),[duration,setDuration]=useState(0);
 useEffect(()=>{setMediaError(false);setDuration(0);setTranscriptQuery('');},[job?.id,file]);
 const [session,setSession]=useState('');
 const [checking,setChecking]=useState(false);
 async function recheckEngine(){setChecking(true);setError('');try{if(isTauri()){const status=await invoke('backend_retry');if(!status.ready)throw Error(status.error||'本地环境尚未就绪。');}sessionPromise=null;desktopInstance=null;const next=await readHealth();setHealth(next);if(next.service_ready)setHistory(await request('/api/jobs'));}catch(e){setHealth({ready:false,error:e.message});}finally{setChecking(false);}}
 useEffect(()=>{const listener=event=>setSession(event.detail);window.addEventListener('soundquill-session',listener);return()=>window.removeEventListener('soundquill-session',listener);},[]);
 const active=job&&!['completed','failed','cancelled'].includes(job.state);
 const proxyPending=proxyActive(job?.audio_proxy);
 useEffect(()=>{request('/api/health').then(setHealth).catch(e=>setHealth({ready:false,error:isTauri()?e.message:'本地服务尚未启动。请运行启动脚本。'}));request('/api/jobs').then(setHistory).catch(e=>{if(isTauri())setError(e.message);});},[]);
 useEffect(()=>{if(!file)return;const url=URL.createObjectURL(file);setLocalUrl(url);return()=>URL.revokeObjectURL(url);},[file]);
 useEffect(()=>{if(!job||job.state==='failed'&&job.asr_recovery?.status==='checking')return;let mounted=true,timer,requestTimer,controller;const id=job.id,epoch=viewEpoch.current;async function refresh(){controller=new AbortController();requestTimer=setTimeout(()=>controller.abort(),2500);try{const value=await request(`/api/jobs/${id}`,{signal:controller.signal});if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id){setJob(value);if(active&&['completed','failed','cancelled'].includes(value.state))request('/api/jobs').then(setHistory);}}catch(e){if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id)setError(e.name==='AbortError'?'本地状态读取超时，请重新选择任务或检查本地服务。':e.message);}finally{clearTimeout(requestTimer);if(mounted&&viewEpoch.current===epoch&&(active||proxyPending))timer=setTimeout(refresh,700);}}refresh();return()=>{mounted=false;clearTimeout(timer);clearTimeout(requestTimer);controller?.abort();};},[job?.id,active,proxyPending,job?.asr_recovery?.status,viewGeneration]);
 function choose(next){if(active||busy)return;if(!next)return;if(!/\.(mp4|mkv|mov|mp3|wav)$/i.test(next.name)){setError('请选择 MP4、MKV、MOV、MP3 或 WAV。');return;}invalidateView();setFile(next);setExperimentalCuts(false);setJob(null);setAutoAnalysis(false);setAutoCorrection(false);setError('');setTime(0);}
 async function start(){setBusy(true);setError('');try{
  if(autoAnalysis){const current=await request('/api/settings/analysis');if(!current.configured||!current.text_upload_approved||current.destination_fingerprint!==analysisDestination?.destination_fingerprint)throw Error('请重新确认分析服务与本任务的文字发送范围。');}
  const form=new FormData();form.append('file',file);const value=await request(asrJobUrl(provider,trialBuild&&experimentalCuts),{method:'POST',body:form});setJob(value);setFile(null);setExperimentalCuts(false);request('/api/jobs').then(setHistory);
  if(autoAnalysis)try{await armWorkflow(request,value,analysisDestination,{requestId:crypto.randomUUID(),correction:autoCorrection});}catch(e){setError('转写已开始，但自动分析未开启：'+e.message);}
 }catch(e){setError(e.message);}finally{setBusy(false);}}
 async function cancel(){try{setJob(await request(`/api/jobs/${job.id}/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{setRecoveryPaused(false);if(job?.state!=='failed'||job.asr_recovery?.status!=='checking')return;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;recoveryWatch.current=recoveryDeadline(recoveryWatch.current,`${id}:${attempt}`,job.asr_recovery);return pollRecovery({deadline:recoveryWatch.current.deadline,read:signal=>request(`/api/jobs/${id}`,{signal}),accept:value=>{if(viewEpoch.current!==epoch||jobIdentity.current!==id||jobAttempt.current!==attempt||value.asr_attempt_id!==attempt)return false;setJob(value);if(value.asr_recovery?.status!=='checking')request('/api/jobs').then(setHistory).catch(()=>{});return true;},onError:()=>{if(viewEpoch.current===epoch)setError('安全状态读取暂时失败。请重新选择此任务读取最新状态；不会据此解除门禁。');},onStop:reason=>{if(['deadline','read_failed'].includes(reason)&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setRecoveryPaused(true);}});},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,viewGeneration]);
 useEffect(()=>{setResumeInfo(null);if(!job||!['failed','cancelled'].includes(job.state))return;let mounted=true;const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;request(`/api/jobs/${id}/resume-info`).then(value=>{if(mounted&&viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt)setResumeInfo(value);}).catch(()=>{});return()=>{mounted=false;};},[job?.id,job?.asr_attempt_id,job?.state,job?.asr_recovery?.status,job?.asr_recovery?.can_start_new_task,viewGeneration]);
 async function resume(){if(resumeLock.current||!job)return;invalidateView();const epoch=viewEpoch.current;resumeLock.current=true;setResuming(true);const id=job.id;try{const value=await request(`/api/jobs/${id}/resume`,{method:'POST'});if(viewEpoch.current===epoch&&jobIdentity.current===id){invalidateView();setJob(value);setError('');}request('/api/jobs').then(setHistory);}catch(e){if(viewEpoch.current===epoch&&jobIdentity.current===id)setError(e.message);}finally{resumeLock.current=false;setResuming(false);}}
 async function refreshRecovery(){const id=job.id,attempt=job.asr_attempt_id,epoch=viewEpoch.current;try{const value=await request(`/api/jobs/${id}`);if(viewEpoch.current===epoch&&jobIdentity.current===id&&jobAttempt.current===attempt&&value.asr_attempt_id===attempt)setJob(value);}catch(e){if(viewEpoch.current===epoch)setError(e.message);}}
 async function startSummary(){try{setJob(await request(`/api/jobs/${job.id}/summary`,{method:'POST'}));setError('');}catch(e){setError(e.message);}}
 async function cancelSummary(){try{setJob(await request(`/api/jobs/${job.id}/summary/cancel`,{method:'POST'}));}catch(e){setError(e.message);}}
 useEffect(()=>{if(!job||!['queued','running','cancelling'].includes(job.summary_status))return;const timer=setInterval(()=>request(`/api/jobs/${job.id}`).then(setJob).catch(e=>setError(e.message)),700);return()=>clearInterval(timer);},[job?.id,job?.summary_status]);
 function seek(target){workspace.current?.revealSource();setDisplayCorrections(false);if(media.current&&Number.isFinite(target)){media.current.currentTime=target;media.current.play().catch(()=>{});}setTranscriptQuery('');const index=typeof target==='string'?segments.findIndex(s=>s.segment_id===target):segments.findIndex(s=>Number.isFinite(s.start)&&s.start<=target&&target<s.end);if(index>=600)setPreviewAll(true);setSourceTarget({jobId:job?.id,index});}
 useEffect(()=>{if(!sourceTarget||sourceTarget.jobId!==job?.id)return;const frame=requestAnimationFrame(()=>{const cue=document.getElementById(`source-cue-${sourceTarget.index}`);cue?.scrollIntoView({block:'nearest',behavior:'auto'});cue?.focus({preventScroll:true});setSourceTarget(null);});return()=>cancelAnimationFrame(frame);},[sourceTarget,job?.id,transcriptQuery,previewAll]);
 async function download(ext){try{const response=await authorizedFetch(`/api/jobs/${job.id}/export/${ext}`);if(!response.ok)throw Error('导出暂不可用，请检查任务状态。');const url=URL.createObjectURL(await response.blob());const anchor=document.createElement('a');anchor.href=url;anchor.download=`SoundQuill-${job.id.slice(0,8)}.${ext}`;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),10000);}catch(error){setError(error.message);}}
 function fileUrl(path){return session?`${API}${path}?cap=${encodeURIComponent(session)}`:undefined;}
 const segments=sourceSegments(job,workflowValue.progress);
 const textSource=job?.input_source?.kind==='text',visibleSegments=transcriptQuery||previewAll?segments:segments.slice(0,600);
 const showWorkflow=active||analysisMode==='workflow'||analysisMode!=='manual'&&workflowValue.workflow?.armed;
 const source=job?fileUrl(`/api/jobs/${job.id}/media`):localUrl;
 return <div className={job?'shell sq-paper is-workbench':'shell sq-paper'}>
  <aside className="library-sidebar" aria-label="内容与设置">
   <div className="brand"><img src={brandMark} className="brand-mark" alt=""/><div>听见<small>SoundQuill</small></div></div>
   <div className="local">{trialBuild?'ASR 实验试用 2026.10.17 · 独立资料':'本地转写 · API 分析'}</div>
    <button className="new" disabled={active||busy} onClick={()=>{invalidateView();setJob(null);setFile(null);setExperimentalCuts(false);setAutoAnalysis(false);setAutoCorrection(false);setImportKind('media');setError('');}}><Icon name="add"/>导入音视频</button>
    <button className="select" disabled={active||busy} onClick={()=>{invalidateView();setJob(null);setFile(null);setExperimentalCuts(false);setImportKind('text');setError('');}}>导入字幕/文本</button>
   <div className="label">最近文件</div>
   <div className="history">{history.length?history.map(h=><button key={h.id} disabled={active&&job?.id!==h.id} className={job?.id===h.id?'selected':''} aria-current={job?.id===h.id?'page':undefined} onClick={()=>{if(!active){invalidateView();setJob(h);setFile(null);setExperimentalCuts(false);setTime(0);setError('');}}}><Icon name="document"/><span className="history-caption"><span className="history-name" title={h.name}>{h.name}</span><small>{stages[h.stage]||h.stage}</small></span></button>):<p>你的第一份内容，<br/>从这里开始。</p>}</div>
   <div className="sidebar-settings">{trialBuild&&<TrialEngineSetup request={request} onConfigured={recheckEngine}/>}<ApiSettings request={request}/><StorageSettings request={request}/></div>
   <div className="aside-foot">音视频留在本机<br/>分析仅按确认范围发送文字</div>
  </aside>
  <main><header className="app-toolbar"><span>内容工作台 <span className="slash">/</span> {job?'转写与理解':'导入音视频'}</span><span className="chip" aria-label="本地引擎配置状态" title="仅表示引擎配置检查结果；是否允许转写以任务安全状态为准。">{engineStatusText(health)}</span></header>
  {(error||health&&!health.ready)&&<div className="alert" role="alert">{error||health.error}{health&&!health.ready&&<><p>{health.service_ready?'文字服务已连接，可导入字幕/文本并配置在线分析。本地转写暂不可用。':'本地服务尚未连接，请检查启动状态。'} 重新检测不会发送分析文字。</p><button className="select" disabled={checking||busy} onClick={recheckEngine}>{checking?'正在重新检测…':'重新检测本地转写'}</button></>}</div>}
  {!job?importKind==='text'?<SubtitleImport request={request} destination={analysisDestination} onImported={(value,warning)=>{invalidateView();setJob(value);setError(warning);setTime(0);request('/api/jobs').then(setHistory);}}/>:<>
   <section className="intro"><div className="eyebrow">本地内容工作台</div><h1>导入音视频，开始转写</h1><p>音视频在本机转写。完成后阅读原文、定位片段，<br/>或通过你选择的 API 总结与分析。</p></section>
   <div className="drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();choose(e.dataTransfer.files[0]);}}><div className="drop-icon"><Icon name="document"/></div><h2>{file?file.name:'将音视频放到这里'}</h2><p>{file?`${(file.size/1024/1024).toFixed(1)} MB · 准备就绪`:'拖入文件，或从电脑选择一份内容。'}</p><button className="select" disabled={busy} onClick={()=>input.current.click()}>{file?'换一份内容':'选择文件'}</button><input ref={input} type="file" accept=".mp4,.mkv,.mov,.mp3,.wav" hidden onChange={e=>choose(e.target.files[0])}/><div className="formats">MP4 · MKV · MOV · MP3 · WAV</div></div>
   {file&&<WorkflowConsent destination={analysisDestination} enabled={autoAnalysis} correction={autoCorrection} onEnabled={setAutoAnalysis} onCorrection={setAutoCorrection}/>}<div className="bottom-row"><label>转写方式<select value={provider} onChange={e=>{setProvider(e.target.value);if(e.target.value!=='nano')setExperimentalCuts(false);}}><option value="nano">中文与真实字幕 · Nano</option><option value="sensevoice">快速文字 · SenseVoice（无字幕）</option></select></label><button className="primary" disabled={!file||!health?.ready||busy} onClick={start}>{busy?'正在导入…':'开始转写'}<Icon name="chevron_right"/></button></div>
   {trialBuild&&<section className="notice" aria-label="停顿切分实验"><label><input type="checkbox" checked={experimentalCuts} disabled={busy||provider!=='nano'} onChange={e=>setExperimentalCuts(e.target.checked)}/>启用停顿切分实验（仅本次新任务，默认关闭）</label><p>仅适用于 Nano。关闭时保持原20秒切分；开启后最多回看6秒寻找低能量切点，无合格停顿仍可能硬切。实验期间不提供开篇增量，完成后才显示全文。局部样段结果不能保证整段准确率或速度。</p></section>}
   <div className="promise"><span>本地转写</span><span>可靠时间轴</span><span>多格式导出</span></div>
  </>:<>
   <div className="task-heading"><div><h1 title={job.name}>{job.name}</h1><p>{job.input_boundary_policy==='pause-safe-v1'?'停顿切分实验 · ':''}{stages[job.stage]||job.stage}{segments.length>0?` · ${segments.length} 条原文`:''}{duration>0?` · ${clock(duration)}`:''}{job.elapsed_s?` · 已用 ${job.elapsed_s.toFixed(1)} 秒`:''}</p></div><div className="task-actions">{active&&<button className="select" disabled={job.state==='cancelling'} onClick={cancel}>{job.state==='cancelling'?'正在停止…':'取消转写'}</button>}{job.state==='completed'&&<div className="exports">{['txt','srt','json'].map(ext=><button className="select" disabled={!job.exports.includes(ext)} key={ext} onClick={()=>download(ext)}>{ext.toUpperCase()}<Icon name="arrow_download"/></button>)}</div>}</div></div>
   {active&&<StageProgress label={stages[job.stage]||'正在处理'} completed={job.progress?.completed_chunks} total={job.progress?.total_chunks} stopping={job.state==='cancelling'}/>}
   <AudioProxyStatus value={job.audio_proxy} onCancel={!active?cancel:undefined}/>
    <ASRRecoveryStatus job={job} paused={recoveryPaused} onRefresh={refreshRecovery}/>{resumeInfo?.available&&<div className="notice"><p>{resumeInfo.message}{resumeInfo.legacy_unrecoverable_chunks>0?` 旧版本有 ${resumeInfo.legacy_unrecoverable_chunks} 段未落盘，不能恢复文字。`:''}</p><button className="select" disabled={resuming||!health?.ready||job.asr_recovery?.can_start_new_task===false} onClick={resume}>{resuming?'正在继续…':resumeInfo.durable_chunks>0?`继续剩余转写（保留 ${resumeInfo.durable_chunks} 段）`:resumeInfo.audio_available?'复用音轨重新识别':'重新检查转写'}</button></div>}{job.warnings?.map(w=><div className="notice" key={w}>{w}</div>)}
   <AnalysisWorkspace key={job.id} ref={workspace} analysisAvailable={job.state==='completed'&&segments.length>0} analysisTools={job.state==='completed'&&segments.length>0&&<button className="select" onClick={()=>setAnalysisMode(showWorkflow?'manual':'workflow')}>{showWorkflow?'手动问答':'自动阶段'}</button>}>
    <section className="reading-column" aria-label="媒体与原文">
     {!textSource&&<div className="player"><div className="player-label"><span><Icon name="video"/>{job.input_preparation?.strategy?.mode==='mp4-audio-duration-wrap32-zero-origin-v1'?'完整恢复副本':'原始内容'}</span><small>本地播放</small></div><video ref={media} src={source} crossOrigin="anonymous" controls preload="metadata" onLoadedMetadata={e=>{if(Number.isFinite(e.currentTarget.duration))setDuration(e.currentTarget.duration);}} onError={()=>setMediaError(true)} onTimeUpdate={e=>setTime(e.currentTarget.currentTime)} key={job.id+'-'+(job.input_preparation?.preparation_id||'original')}><track kind="subtitles" src={job.exports?.includes('vtt')?fileUrl(`/api/jobs/${job.id}/export/vtt`):undefined} srcLang="zh" label="中文" default/></video>{mediaError?<p className="media-warning" role="status">暂时无法播放媒体。请检查文件，或继续查看可用的转写与导出。</p>:<p>点击原文或引用时间，回到那一句。</p>}</div>}
     <div className="transcript"><div className="transcript-toolbar"><h2>{displayCorrections?'已接受纠错 · 展示层':'原始转写'}</h2>{segments.length>0&&<label className="transcript-search"><Icon name="search"/><input aria-label="搜索转写原文" placeholder="在原文中搜索…" value={transcriptQuery} onChange={e=>setTranscriptQuery(e.target.value)}/></label>}{workflowValue.corrections?.view?.length>0&&<button className="select" onClick={()=>setDisplayCorrections(value=>!value)}>{displayCorrections?'恢复原文视图':'查看已接受纠错'}</button>}</div>{active&&job.input_boundary_policy==='pause-safe-v1'&&<p className="notice">停顿切分实验：等待最终全文，期间不发布原文块或开篇初判。</p>}{active&&job.input_boundary_policy!=='pause-safe-v1'&&<p className="notice">已保存的稳定原文 {workflowValue.progress?.stable_char_count??0} 字 · 按版本替换，未完成片段不计入。{workflowValue.progress?.finishing?'末块已保存，等待正式全文。':''}</p>}<div className="transcript-lines">{segments.length?visibleSegments.map((s,i)=>s.text.includes(transcriptQuery)?<button id={`source-cue-${i}`} key={s.segment_id||i} className={time>=s.start&&time<s.end?'cue current':'cue'} onClick={()=>seek(Number.isFinite(s.start)?s.start:s.segment_id)}><time>{Number.isFinite(s.start)?clock(s.start):`片段 ${i+1}`}</time><p>{displayCorrections?<CorrectionParts segment={s} view={workflowValue.corrections?.view}/>:s.text}</p></button>:null):job.transcript?.text?<p className="plain-text">{job.transcript.text}</p>:<div className="empty-result">{active?(job.input_boundary_policy==='pause-safe-v1'?'停顿切分实验正在识别，完成后才发布最终全文。':'等待已校验并保存的原文块。'):'尚无可用原文，请检查任务状态。'}</div>}{segments.length>600&&!previewAll&&!transcriptQuery&&<button className="select" onClick={()=>setPreviewAll(true)}>当前预览600条 · 显示全部 {segments.length} 条（全文分析不受预览限制）</button>}{segments.length>0&&!segments.some(s=>s.text.includes(transcriptQuery))&&<p className="empty-search">没有找到匹配的原文。</p>}</div></div>
     {(job.summary?.points?.length>0||['queued','running','cancelling'].includes(job.summary_status))&&<details className="legacy-summary"><summary>历史摘要</summary>{['queued','running','cancelling'].includes(job.summary_status)&&<button className="select" onClick={cancelSummary}>取消旧摘要</button>}{job.summary?.points?.map((point,i)=><div key={i}><p>{point.claim}</p>{point.citations.map((citation,j)=><button className="cue" key={j} onClick={()=>seek(citation.start)}><time>{clock(citation.start)}</time><p>{citation.quote}</p></button>)}</div>)}</details>}
    </section>
    <section className="conversation-column" aria-label="基于原文的分析">{showWorkflow?<WorkflowPanel key={job.id} job={job} value={workflowValue} destination={analysisDestination} seek={seek}/>:job.state==='completed'&&segments.length>0?<AnalysisPanel key={job.id} projectId={job.id} request={request} authorizedFetch={authorizedFetch} seek={seek} onAnalysisStart={()=>workspace.current?.readAnalysis()}/>:<div className="analysis-placeholder"><h2>与 AI 对话</h2><p>完成带可靠时间段的转写后，即可总结、分析与核对内容。</p><small>ASR 在本地进行；AI 分析会使用你配置的 API。</small></div>}</section>
   </AnalysisWorkspace>
  </>}
  </main></div>;
}
createRoot(document.getElementById('root')).render(<App/>);
