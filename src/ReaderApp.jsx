import React,{useEffect,useMemo,useRef,useState} from 'react';
import './reader-host.css';

export default function ReaderApp({job,request,onTools,onListen}){
 const [source,setSource]=useState(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[consent,setConsent]=useState(null),[starting,setStarting]=useState(false);
 const frame=useRef(null),latest=useRef(null),ready=useRef(false),active=useRef(true),readSeq=useRef(0),accepted=useRef(0);
 const channel=useMemo(()=>crypto.randomUUID(),[job.id,job.asr_attempt_id]);
 const post=message=>{if(ready.current)frame.current?.contentWindow?.postMessage({channel,...message},location.origin);};
 async function refresh(initial=false){const seq=++readSeq.current;const value=await request(`/api/jobs/${job.id}/reader`);if(!active.current||seq<accepted.current)return;accepted.current=seq;
  latest.current=value;setSource(previous=>previous?.revision===value.source.revision?previous:value.source);post({action:'state',analysis:value.analysis,initial});setLoading(false);
 }
 useEffect(()=>{active.current=true;let timer;const tick=async()=>{try{await refresh(!latest.current);setError('');}catch(e){if(active.current){setError(e.message);setLoading(false);}}finally{if(active.current)timer=setTimeout(tick,1200);}};tick();return()=>{active.current=false;clearTimeout(timer);};},[job.id,job.asr_attempt_id]);
 async function prepare(){if(starting)return;try{const config=await request('/api/settings/analysis');if(!config.configured||!config.text_upload_approved)throw Error('请在工具 / 分析服务中确认模型和文字发送。');setConsent(config);}catch(e){post({action:'error',message:e.message});}}
 async function start(){if(!consent||starting)return;setStarting(true);try{await request(`/api/jobs/${job.id}/reader/start`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceRevision:source.revision,allow_text_upload:true,destination_fingerprint:consent.destination_fingerprint})});setConsent(null);await refresh();}catch(e){setError(e.message);}finally{setStarting(false);}}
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
  {consent&&<div className="reader-consent" role="dialog" aria-modal="true" aria-label="生成分层阅读确认"><h2>生成这份资料的阅读层</h2><p>发送当前项目的文字到 {consent.base_url} · {consent.model}。视频文件不会发送。现有成功结果会复用，只处理缺失或失败项。</p><p>{source.units.length} 个来源范围；每范围先建立要点骨架，再生成归纳与精简正文，最后生成全篇定调。最多 {source.units.length*6+2} 次请求（含每项至多一次格式修复）；并发上限 2。实际费用按你配置的服务计费，不承诺固定耗时。</p><button disabled={starting} onClick={start}>{starting?'正在提交…':'开始分析'}</button><button disabled={starting} onClick={()=>setConsent(null)}>暂不生成，继续读全文</button></div>}
 </section>;
}
