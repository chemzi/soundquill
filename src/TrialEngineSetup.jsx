import React,{useState} from 'react';
export default function TrialEngineSetup({request,onConfigured,health}){
 const [paths,setPaths]=useState({asr_python:'',nano_model:'',nano_code:''}),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 async function save(){setBusy(true);setMessage('');try{const value=await request('/api/settings/trial-engine',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(paths)});const next=await onConfigured();setMessage(next?.superseded?'路径已保存，等待最新检测结果。':next?.ready?value.note+' 配置检测已通过，可选择 Nano 转写；尚未执行识别。':value.note+' 但配置检测未通过：'+(next?.error||'请点击重新检测本地转写。'));}catch(error){setMessage(error.message);}finally{setBusy(false);}}
 function collapse(event){const panel=event.currentTarget.closest('details');if(!panel)return;panel.open=false;panel.querySelector('summary')?.focus();}
 return <details className="sidebar-detail mature-engine">
  <summary><span>转写引擎</span><span className="mature-engine-disclosure" aria-hidden="true"><span className="mature-engine-expand">展开</span><span className="mature-engine-collapse">收起</span><span className="mature-engine-chevron"/></span></summary>
  <div className="mature-engine-body"><p className="mature-engine-status">{health?.ready?'引擎已就绪。仅在路径失效时重新配置。':'填写本机已有引擎的路径。'}</p>
   {[['asr_python','ASR Python 可执行文件'],['nano_model','Nano 模型目录'],['nano_code','Nano 模型代码目录']].map(([key,label])=><label key={key}>{label}<input type="text" value={paths[key]} disabled={busy} onChange={event=>setPaths({...paths,[key]:event.target.value})}/></label>)}
   <button type="button" className="select" onClick={save} disabled={busy||Object.values(paths).some(value=>!value.trim())}>{busy?'正在保存并检测…':'保存并检测'}</button>{message&&<p role="status">{message}</p>}
   <button type="button" className="text-action mature-engine-close" onClick={collapse}>收起转写引擎</button>
  </div>
 </details>;
}
