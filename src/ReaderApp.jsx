import React,{forwardRef,useEffect,useImperativeHandle,useMemo,useRef,useState} from 'react';
import {readerEvidence,segmentEvidence} from './reader-evidence.js';
import {createReaderFrameSession,sameReaderSource} from './reader-frame-session.js';
import './reader-host.css';
import {readerAssetUrl} from './reader-asset-url.js';

const framePhases={idle:'尚未开始',loading:'等待阅读页面 load',initializing:'等待初始化握手',ready:'初始化握手已确认',timeout:'已超时',error:'页面或初始化出错'};
const frameEvents={document_loading:'开始加载页面',document_load:'收到页面 load',initialize_sent:'已发送初始化',handshake_ready:'收到有效就绪握手',timeout:'等待超时',frame_error:'页面报告错误',initialization_error:'初始化报告错误',recovery_requested:'请求本地恢复'};

export default forwardRef(function ReaderApp({job,buildCommit,request,onTools,onFiles,onNewAnalysis,onListen,onSourceRevision},ref){
 const [source,setSource]=useState(null),[error,setError]=useState(''),[readError,setReadError]=useState(''),[loading,setLoading]=useState(true),[consent,setConsent]=useState(null),[starting,setStarting]=useState(false);
 const autoChecked=useRef(null),startLock=useRef(false),retryId=useRef(null),operationSeq=useRef(0);
 const frame=useRef(null),latest=useRef(null),ready=useRef(false),readySource=useRef(null),pendingLocation=useRef(null),active=useRef(true),readSeq=useRef(0),accepted=useRef(0);
 const frameSession=useRef(null),[frameState,setFrameState]=useState({revision:null,phase:'idle'});
 const channel=useMemo(()=>crypto.randomUUID(),[job.id,job.asr_attempt_id]);
 useEffect(()=>{if(source)onSourceRevision?.(source.revision);},[source?.revision,onSourceRevision]);
 useEffect(()=>{
  ready.current=false;readySource.current=null;
  if(!source)return;
  const session=createReaderFrameSession({revision:source.revision,onChange:value=>{if(frameSession.current===session)setFrameState({...value,layout:source.layout});}});
  frameSession.current=session;session.begin();
  return()=>{session.dispose();if(frameSession.current===session)frameSession.current=null;};
 },[source?.revision,source?.layout,channel]);
 const post=message=>{if(!ready.current||!sameReaderSource(readySource.current,latest.current?.source)||!frame.current?.contentWindow||frameSession.current?.snapshot().phase!=='ready')return false;frame.current.contentWindow.postMessage({channel,...message,...frameSession.current.identity()},location.origin);return true;};
 function loadFrame(event,attemptId){
  if(event.currentTarget!==frame.current||!sameReaderSource(source,latest.current?.source))return;
  const identity=frameSession.current?.loaded(attemptId);if(!identity)return;
  ready.current=false;readySource.current=null;
  const target=frame.current.contentWindow;
  if(target){target.postMessage({channel,action:'initialize-reader',...identity,source:{...source,canPlay:job.input_source?.kind!=='text'},title:job.name},location.origin);frameSession.current?.sent(identity);}
 }
 function recoverFrame(){if(frameSession.current?.recover()){ready.current=false;readySource.current=null;}}
 function deliverLocation(){const target=pendingLocation.current;if(!target)return false;if(target.sourceRevision!==latest.current?.source?.revision){pendingLocation.current=null;return false;}if(!post({action:'locate',...target}))return false;pendingLocation.current=null;return true;}
 useImperativeHandle(ref,()=>({locateSegment(segmentId){const value=segmentEvidence(latest.current?.source,segmentId);if(!value)return false;pendingLocation.current=value;deliverLocation();return true;},resume(){post({action:'resume-reading'});}}));
 async function refresh(initial=false){const seq=++readSeq.current;try{const value=await request(`/api/jobs/${job.id}/reader`);if(!active.current||seq!==readSeq.current)return;accepted.current=seq;
  setReadError('');if(!sameReaderSource(latest.current?.source,value.source))pendingLocation.current=null;
  latest.current=value;setSource(previous=>sameReaderSource(previous,value.source)?previous:value.source);post({action:'state',analysis:value.analysis,dispatch:value.dispatch,initial});setLoading(false);
  if(!value.analysis&&autoChecked.current?.revision!==value.source.revision){autoChecked.current={revision:value.source.revision,mode:'pending'};
   const ensured=await request(`/api/jobs/${job.id}/reader/ensure`,{method:'POST'});
    if(!active.current||seq!==readSeq.current||!sameReaderSource(ensured.source,latest.current?.source))return;
   autoChecked.current.mode=ensured.automatic;post({action:'policy',mode:ensured.automatic});
   if(ensured.automatic==='budget_required')setConsent({budget:ensured.budget});
   if(ensured.analysis){latest.current=ensured;post({action:'state',analysis:ensured.analysis,dispatch:ensured.dispatch,initial:true});}
  }}catch(e){if(active.current&&seq===readSeq.current){setReadError(e.message);setLoading(false);}}
 }
 useEffect(()=>{active.current=true;let timer;const tick=async()=>{try{await refresh(!latest.current);}catch(e){if(active.current){setError(e.message);setLoading(false);}}finally{if(active.current)timer=setTimeout(tick,1200);}};tick();
   const configured=()=>{autoChecked.current=null;retryId.current=null;refresh();};window.addEventListener('soundquill-api-configured',configured);
   return()=>{active.current=false;readSeq.current++;operationSeq.current++;clearTimeout(timer);window.removeEventListener('soundquill-api-configured',configured);};},[job.id,job.asr_attempt_id]);
 async function prepare(){if(startLock.current)return;const policy=latest.current?.budget;if(policy?.confirmationRequired){setConsent({budget:policy});return;}await start(false);}
 async function start(approved=false){if(startLock.current||!source)return;const op=++operationSeq.current;startLock.current=true;setStarting(true);setError('');
  try{const config=await request('/api/settings/analysis');if(!config.configured||!config.text_upload_approved)throw Error('请在文件 → 分析服务保存 API 设置。');
   retryId.current??=crypto.randomUUID();
   await request(`/api/jobs/${job.id}/reader/start`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceRevision:source.revision,allow_text_upload:true,destination_fingerprint:config.destination_fingerprint,concurrency:config.reader_concurrency??4,request_id:retryId.current,budget_approved:approved})});
   if(!active.current||op!==operationSeq.current)return;retryId.current=null;setConsent(null);await refresh();
  }catch(e){if(active.current&&op===operationSeq.current)setError(e.message);}finally{startLock.current=false;if(active.current&&op===operationSeq.current)setStarting(false);}}
 useEffect(()=>{const listener=async event=>{if(event.source!==frame.current?.contentWindow||event.origin!==location.origin||event.data?.channel!==channel||event.data?.sourceRevision!==latest.current?.source?.revision||!sameReaderSource(source,latest.current?.source))return;
  const action=event.data.action;
  if(action==='ready'){if(!frameSession.current?.accept(action,event.data))return;ready.current=true;readySource.current=source;post({action:'state',analysis:latest.current?.analysis,dispatch:latest.current?.dispatch,initial:true});post({action:'policy',mode:autoChecked.current?.mode});deliverLocation();}
  else if(action==='reader-error'){if(frameSession.current?.accept(action,event.data)){ready.current=false;readySource.current=null;}}
  else if(!ready.current||frameSession.current?.snapshot().phase!=='ready'||!frameSession.current.matches(event.data))return;
  else if(action==='start')await prepare();
   else if(action==='cancel'){const op=++operationSeq.current;try{await request(`/api/jobs/${job.id}/reader/cancel`,{method:'POST'});if(active.current&&op===operationSeq.current)await refresh();}catch(e){if(active.current&&op===operationSeq.current)setError(e.message);}}
  else if(action==='tools')onTools();
  else if(action==='files')onFiles();
  else if(action==='new-analysis')onNewAnalysis?.();
  else if(action==='listen'){const target=readerEvidence(latest.current?.source,event.data.sourceId,event.data.sentenceId);if(target&&job.input_source?.kind!=='text'&&Number.isFinite(target.start))onListen({...target,projectId:job.id,attemptId:job.asr_attempt_id??null});}
 };window.addEventListener('message',listener);return()=>window.removeEventListener('message',listener);},[channel,source,starting,onTools,onFiles,onNewAnalysis,onListen]);
 const currentFrame=source&&frameState.revision===source.revision&&frameState.layout===source.layout;
 const framePending=source&&(!currentFrame||['idle','loading','initializing'].includes(frameState.phase));
 const frameIssue=currentFrame&&['timeout','error'].includes(frameState.phase);
 return <section className="reader-app" aria-label="连续阅读文档" aria-busy={loading||!!framePending}>
  <div className="reader-host-notices">
   {(loading||framePending)&&<p className="reader-frame-status" role="status">{loading?'正在读取本地原文…':frameState.phase==='initializing'?'正在准备阅读内容…':'正在打开阅读页面…'}</p>}
   {frameIssue&&<div className="reader-frame-status reader-frame-issue" role="alert"><p>{frameState.phase==='timeout'?'阅读页面加载超时。':frameState.lastError?.stage==='loading'?'阅读页面未能加载。':'阅读页面未能初始化。'}已保存内容保留。</p><p>恢复只重新加载本地阅读页面，不会开始或重试模型分析。</p><button onClick={recoverFrame}>恢复阅读</button></div>}
   {currentFrame&&frameState.lastError&&<details className="reader-frame-diagnostics"><summary>本地加载记录 · 尝试 {frameState.attemptNo}</summary><p>当前阶段：{framePhases[frameState.phase]}。正文实际呈现：未自动验证。</p><p>最近错误：尝试 {frameState.lastError.attemptNo} / 初始化 {frameState.lastError.initNo}，{frameEvents[frameState.lastError.event]}（{framePhases[frameState.lastError.stage]}）。</p><ol>{frameState.events.map((event,index)=><li key={index}>{(event.elapsedMs/1000).toFixed(3)}s · 尝试 {event.attemptNo} / 初始化 {event.initNo}：{frameEvents[event.event]}</li>)}</ol><p>仅保留本次资料的最近 {frameState.events.length} 条本地内存记录；不含正文、文件名或服务凭据。握手不等于正文已绘制。</p></details>}
   {(readError||error)&&<div className="reader-host-error" role="alert">{readError&&<p>{readError}</p>}{error&&<p>{error}</p>}<button onClick={onFiles}>分析服务与文件</button><button onClick={()=>{setReadError('');setError('');}}>收起提示</button></div>}
  </div>
  {currentFrame&&frameState.attemptId&&<iframe key={frameState.attemptId} ref={frame} title="听见连续阅读" src={readerAssetUrl(buildCommit)} onLoad={event=>loadFrame(event,frameState.attemptId)} onError={()=>frameSession.current?.fail(frameState.attemptId)}/>}
  {consent&&<div className="reader-consent" role="dialog" aria-modal="true" aria-label="长文分析预算"><h2>这份资料超过十万字</h2><p>正文 {consent.budget.characters.toLocaleString()} 个非空白字符（含标点），不含字幕序号与时码；不是 token 数。</p><p>正常最多 {consent.budget.normalRequests} 次请求，含有限修复最多 {consent.budget.maxRequests} 次。价格未知，以你配置的服务实际计费为准。全文已在本地可读。</p><button disabled={starting} onClick={()=>start(true)}>{starting?'正在提交…':'确认预算，开始分析'}</button><button disabled={starting} onClick={()=>setConsent(null)}>先读全文</button></div>}
 </section>;
});
