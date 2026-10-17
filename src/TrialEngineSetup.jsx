import React,{useState} from 'react';
export default function TrialEngineSetup({request,onConfigured}){
 const [paths,setPaths]=useState({asr_python:'',nano_model:'',nano_code:''}),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 async function save(){setBusy(true);setMessage('');try{const value=await request('/api/settings/trial-engine',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(paths)});setMessage(value.note);await onConfigured();}catch(error){setMessage(error.message);}finally{setBusy(false);}}
 return <details className="notice"><summary>首次配置本试用版本地引擎</summary><p>填写你已有的本地环境路径。不会导入旧配置、下载模型或复制密钥；已有试用配置不会覆盖。</p>{[['asr_python','ASR Python 可执行文件'],['nano_model','Nano 模型目录'],['nano_code','Nano 模型代码目录']].map(([key,label])=><label key={key}>{label}<input type="text" value={paths[key]} disabled={busy} onChange={event=>setPaths({...paths,[key]:event.target.value})}/></label>)}<button className="select" onClick={save} disabled={busy||Object.values(paths).some(value=>!value.trim())}>{busy?'正在保存…':'保存本试用版路径并检测'}</button>{message&&<p role="status">{message}</p>}</details>;
}
