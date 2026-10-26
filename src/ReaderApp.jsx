import React,{useEffect,useMemo,useRef,useState} from 'react';
import './reader-host.css';

export default function ReaderApp({job,request,onTools,onListen}){
 const [source,setSource]=useState(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[consent,setConsent]=useState(null),[starting,setStarting]=useState(false);
 const autoChecked=useRef(null),startLock=useRef(false),retryId=useRef(null);
 const frame=useRef(null),latest=useRef(null),ready=useRef(false),active=useRef(true),readSeq=useRef(0),accepted=useRef(0);
 const channel=useMemo(()=>crypto.randomUUID(),[job.id,job.asr_attempt_id]);
 const post=message=>{if(ready.current)frame.current?.contentWindow?.postMessage({channel,...message},location.origin);};
 async function refresh(initial=false){const seq=++readSeq.current;const value=await request(`/api/jobs/${job.id}/reader`);if(!active.current||seq<accepted.current)return;accepted.current=seq;
  latest.current=value;setSource(previous=>previous?.revision===value.source.revision?previous:value.source);post({action:'state',analysis:value.analysis,initial});setLoading(false);
  if(!value.analysis&&autoChecked.current!==value.source.revision){autoChecked.current=value.source.revision;
   const ensured=await request(`/api/jobs/${job.id}/reader/ensure`,{method:'POST'});
   if(!active.current||seq!==accepted.current||ensured.source.revision!==latest.current?.source?.revision)return;
   if(ensured.automatic==='budget_required')setConsent({budget:ensured.budget});
   if(ensured.analysis){latest.current=ensured;post({action:'state',analysis:ensured.analysis,initial:true});}
  }
 }
 useEffect(()=>{active.current=true;let timer;const tick=async()=>{try{await refresh(!latest.current);}catch(e){if(active.current){setError(e.message);setLoading(false);}}finally{if(active.current)timer=setTimeout(tick,1200);}};tick();
  const configured=()=>{autoChecked.current=null;retryId.current=null;refresh().catch(e=>setError(e.message));};window.addEventListener('soundquill-api-configured',configured);
  return()=>{active.current=false;clearTimeout(timer);window.removeEventListener('soundquill-api-configured',configured);};},[job.id,job.asr_attempt_id]);
 async function prepare(){if(startLock.current)return;const policy=latest.current?.budget;if(policy?.confirmationRequired){setConsent({budget:policy});return;}await start(false);}
 async function start(approved=false){if(startLock.current||!source)return;startLock.current=true;setStarting(true);setError('');
  try{const config=await request('/api/settings/analysis');if(!config.configured||!config.text_upload_approved)throw Error('请在文件 / 工具 → 分析服务保存 API 设置。');
   retryId.current??=crypto.randomUUID();
   await request(`/api/jobs/${job.id}/reader/start`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceRevision:source.revision,allow_text_upload:true,destination_fingerprint:config.destination_fingerprint,concurrency:config.reader_concurrency??2,request_id:retryId.current,budget_approved:approved})});
   retryId.current=null;setConsent(null);await refresh();
  }catch(e){setError(e.message);}finally{startLock.current=false;setStarting(false);}}
 useEffect(()=>{const listener=async event=>{if(event.source!==frame.current?.contentWindow||event.origin!==location.origin||event.data?.channel!==channel)return;
  const action=event.data.action;
  if(action==='ready'){ready.current=true;post({action:'state',analysis:latest.current?.analysis,initial:true});}
  else if(action==='start')await prepare();
  else if(action==='cancel')try{await request(`/api/jobs/${job.id}/reader/cancel`,{method:'POST'});await refresh();}catch(e){post({action:'error',message:e.message});}
  else if(action==='tools')onTools();
  else if(action==='listen'){const unit=latest.current?.source.units.find(u=>u.id===event.data.sourceId);const sentence=event.data.sentenceId?unit?.sentences.find(s=>s.id===event.data.sentenceId):unit?.sentences[0];if(sentence&&Number.isFinite(sentence.timeStart))onListen(sentence.segmentId);}
 };window.addEventListener('message',listener);return()=>window.removeEventListener('message',listener);},[channel,source,starting,onTools,onListen]);
 return <section className="reader-app" aria-label="连续阅读文档">
  {loading&&<p role="status">正在读取本地原文…</p>}{error&&<p className="reader-host-error" role="alert">{error}<button onClick={onTools}>打开原有工作台</button></p>}
  {source&&<iframe key={source.revision} ref={frame} title="听见连续阅读" src="./reader.html" onLoad={()=>{ready.current=false;frame.current?.contentWindow?.postMessage({channel,action:'initialize-reader',source,title:job.name},location.origin);}}/>}
  {consent&&<div className="reader-consent" role="dialog" aria-modal="true" aria-label="长文分析预算"><h2>这份资料超过十万字</h2><p>正文 {consent.budget.characters.toLocaleString()} 个非空白字符（含标点），不含字幕序号与时码；不是 token 数。</p><p>正常最多 {consent.budget.normalRequests} 次请求，含有限修复最多 {consent.budget.maxRequests} 次。价格未知，以你配置的服务实际计费为准。全文已在本地可读。</p><button disabled={starting} onClick={()=>start(true)}>{starting?'正在提交…':'确认预算，开始分析'}</button><button disabled={starting} onClick={()=>setConsent(null)}>先读全文</button></div>}
 </section>;
}
