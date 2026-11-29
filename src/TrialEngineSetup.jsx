import React,{useState} from 'react';
import {bilingual as b,t} from './i18n/index.js';
export default function TrialEngineSetup({request,onConfigured,health}){
 const [paths,setPaths]=useState({asr_python:'',nano_model:'',nano_code:''}),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 async function save(){setBusy(true);setMessage('');try{const value=await request('/api/settings/trial-engine',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(paths)});const next=await onConfigured();setMessage({state:next?.superseded?'pending':next?.ready?'ready':'failed',note:value.note,error:next?.error});}catch(error){setMessage({state:'error',error:error.message});}finally{setBusy(false);}}
 function collapse(event){const panel=event.currentTarget.closest('details');if(!panel)return;panel.open=false;panel.querySelector('summary')?.focus();}
 return <details className="sidebar-detail mature-engine">
  <summary><span>{t('intake.media.engine')}</span><span className="mature-engine-disclosure" aria-hidden="true"><span className="mature-engine-expand">{b('展开','Expand')}</span><span className="mature-engine-collapse">{b('收起','Collapse')}</span><span className="mature-engine-chevron"/></span></summary>
  <div className="mature-engine-body details-body"><p className="mature-engine-status">{health?.ready?b('引擎已就绪。仅在路径失效时重新配置。','The engine is ready. Update these paths if they change.'):b('填写本机已有引擎的路径。','Enter the paths of the engine already installed on this computer.')}</p>
   {[['asr_python',b('ASR Python 可执行文件','ASR Python executable')],['nano_model',b('Nano 模型目录','Nano model folder')],['nano_code',b('Nano 模型代码目录','Nano model code folder')]].map(([key,label])=><label className="field" key={key}>{label}<input name={key} type="text" value={paths[key]} disabled={busy} onChange={event=>setPaths({...paths,[key]:event.target.value})}/></label>)}
   <button type="button" className="select" onClick={save} disabled={busy||Object.values(paths).some(value=>!value.trim())}>{busy?b('正在保存并检测…','Saving and checking…'):b('保存并检测','Save and check')}</button>
   {message&&<p role="status">{message.state==='pending'?b('路径已保存，等待最新检测结果。','Paths saved. Waiting for the latest check.'):message.state==='ready'?b(`${message.note} 配置检测已通过，可选择 Nano 转写；尚未执行识别。`,'Engine check passed. You can choose Nano for transcription. No transcription was started.'):message.state==='failed'?b(`${message.note} 但配置检测未通过：${message.error||'请点击重新检测本地转写。'}`,`Paths saved. The engine check failed: ${message.error||'Check the local transcription engine again.'}`):message.error}</p>}
   <button type="button" className="text-action mature-engine-close" onClick={collapse}>{b('收起转写引擎','Collapse transcription engine setup')}</button>
  </div>
 </details>;
}
