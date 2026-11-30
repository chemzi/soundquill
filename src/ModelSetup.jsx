import React,{useCallback,useEffect,useRef,useState} from 'react';
import {bilingual as b} from './i18n/index.js';

// Speech-model setup: reuse what is already on disk (no network), download only with consent.
// Backend contract: backend/model_setup.py → /api/models, /api/models/adopt, /api/models/download[/cancel].

const ORIGIN={configured:['当前配置','current settings'],managed:['听见模型目录','SoundQuill model folder'],
 'previous-install':['已安装的旧版听见','a previous SoundQuill install'],'legacy-install':['更早版本的听见','an older SoundQuill install'],
 'bundled-hints':['安装包内提示','installer hints'],'developer-config':['开发配置','developer config'],
 'modelscope-cache':['ModelScope 缓存','ModelScope cache'],'huggingface-cache':['Hugging Face 缓存','Hugging Face cache']};
const gb=bytes=>bytes>=1<<30?`${(bytes/(1<<30)).toFixed(1)} GB`:`${Math.max(1,Math.round(bytes/(1<<20)))} MB`;
const label=(value,fallback)=>value&&typeof value==='object'?b(value.zh,value.en):fallback;

export default function ModelSetup({request,onChanged}){
 const [state,setState]=useState(null),[error,setError]=useState(''),[choice,setChoice]=useState({}),[consent,setConsent]=useState({});
 const [job,setJob]=useState(null),mounted=useRef(true);
 // Parents often pass fresh closures each render; keep effects keyed on mount, not on identity.
 const api=useRef(request),changed=useRef(onChanged);api.current=request;changed.current=onChanged;
 const call=useCallback((...args)=>api.current(...args),[]),notify=useCallback(()=>changed.current?.(),[]);
 const refresh=useCallback(async()=>{try{const value=await call('/api/models');if(!mounted.current)return value;setState(value);setJob(value.download_job);setError('');return value;}catch(e){if(mounted.current)setError(e.message);return null;}},[call]);

 useEffect(()=>{mounted.current=true;refresh();return()=>{mounted.current=false;};},[refresh]);

 // Poll only while a download runs.
 useEffect(()=>{if(job?.state!=='running')return;const timer=setInterval(async()=>{try{const next=await call('/api/models/download');if(!mounted.current)return;setJob(next);
  if(next.state!=='running'){clearInterval(timer);await refresh();if(next.state==='done')await notify();}}catch(e){if(mounted.current)setError(e.message);}},1000);
  return()=>clearInterval(timer);},[job?.state,call,refresh,notify]);

 async function download(model){setError('');try{
  const value=await call('/api/models/download',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({model:model.id,source:choice[model.id]||Object.keys(model.download.sources)[0],consent:consent[model.id]===true})});
  setJob(value);}catch(e){setError(e.message);}}
 async function cancel(){try{setJob(await call('/api/models/download/cancel',{method:'POST'}));}catch(e){setError(e.message);}}

 if(!state)return <details className="sidebar-detail model-setup" open={!!error}>
  <summary>{b('语音模型','Speech models')}</summary>
  <div className="details-body">{error?<><p className="notice" role="alert">{error}</p><button type="button" className="text-action" onClick={refresh}>{b('重新检测本地模型','Check for local models again')}</button></>:<p role="status">{b('正在检测本地模型…','Checking for local models…')}</p>}</div>
 </details>;
 const running=job?.state==='running';
 return <details className="sidebar-detail model-setup" open={!state.models.some(m=>m.default&&m.found)}>
  <summary><span>{b('语音模型','Speech models')}</span></summary>
  <div className="details-body">
   {!state.asr_python&&<p className="notice">{b('未找到语音运行环境（安装了 CUDA 版 PyTorch 与 FunASR 的 Python）。模型可以先准备好，转写需要该环境。','No speech runtime found (a Python with CUDA PyTorch and FunASR). You can prepare models now; transcription needs that runtime.')}</p>}
   {state.models.map(model=>{
    const sources=Object.entries(model.download.sources||{}),origin=ORIGIN[model.origin]||[model.origin,model.origin];
    const mine=running&&job.model===model.id,pct=mine&&job.bytes_total?Math.min(100,Math.floor(job.bytes_done*100/job.bytes_total)):0;
    return <section key={model.id} className="model-setup-item" aria-label={label(model.display,model.id)}>
     <h4>{label(model.display,model.id)}</h4>
     {model.found?<p role="status">✓ {b(`已就绪，来自${origin[0]}：`,`Ready, reused from ${origin[1]}: `)}<code title={model.path}>{model.path}</code>{b('。无需下载。',' No download needed.')}</p>
     :mine?<div role="status"><progress max="100" value={pct}/> {pct}% · {gb(job.bytes_done||0)} / {gb(job.bytes_total||0)}{job.stage==='verifying'?b(' · 正在校验',' · verifying'):''}
       <button type="button" className="text-action" onClick={cancel}>{b('暂停（可续传）','Pause (resumable)')}</button></div>
     :<>
       <p>{model.default?b('未找到可复用的本地模型。','No reusable local model was found.'):b('可选模型，未安装。','Optional model, not installed.')}
        {model.rejected?.length?b('（当前配置中的路径不可用，原配置已保留）',' (the configured path is unusable; your settings were kept)'):''}</p>
       {model.download.available?<>
        {sources.length>1&&<label className="field">{b('下载来源','Download source')}<select value={choice[model.id]||sources[0][0]} disabled={running} onChange={e=>setChoice({...choice,[model.id]:e.target.value})}>
         {sources.map(([key,value])=><option key={key} value={key}>{label(value,key)}</option>)}</select></label>}
        <label className="check"><input type="checkbox" checked={consent[model.id]===true} disabled={running} onChange={e=>setConsent({...consent,[model.id]:e.target.checked})}/>
         <span>{b(`我同意从 ${label(model.download.sources[choice[model.id]||sources[0][0]],sources[0][0])} 下载约 ${gb(model.download.bytes)}，并接受该模型的许可条款。`,`Download about ${gb(model.download.bytes)} from ${label(model.download.sources[choice[model.id]||sources[0][0]],sources[0][0])}. I accept the model's license.`)}
         {model.download.license_url&&<> <a href={model.download.license_url} target="_blank" rel="noreferrer">{b('查看许可','View license')}</a></>}</span></label>
        <button type="button" className="select" disabled={running||consent[model.id]!==true} onClick={()=>download(model)}>{job?.model===model.id&&job?.resumable?b('继续下载','Resume download'):b('下载并校验','Download and verify')}</button>
        <p className="field-help" title={state.models_root}>{b('逐个文件校验 SHA-256，保存到应用的模型目录。','Every file is SHA-256 verified and saved to the application model folder.')}</p>
       </>:<p className="field-help">{b('此版本尚未提供该模型的校验下载。请把已有模型放到上述缓存或模型目录后重新检测。','This build does not offer a verified download for this model yet. Put an existing copy in a cache or the model folder above, then check again.')}</p>}
       {job?.model===model.id&&(job.state==='failed'||job.state==='cancelled')&&<p className="notice" role="alert">{job.error}</p>}
     </>}
    </section>;})}
   {error&&<p className="notice" role="alert">{error}</p>}
   <button type="button" className="text-action" disabled={running} onClick={async()=>{try{await call('/api/models/adopt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({})});await refresh();await notify();}catch(e){setError(e.message);}}}>{b('重新检测本地模型','Check for local models again')}</button>
  </div>
 </details>;
}
