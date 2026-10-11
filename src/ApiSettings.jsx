import React,{useState} from 'react';
export default function ApiSettings({request}){
 const [url,setUrl]=useState(''),[model,setModel]=useState(''),[key,setKey]=useState(''),[status,setStatus]=useState('');
 async function save(){try{await request('/api/settings/analysis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({base_url:url,model,api_key:key})});setKey('');setStatus('API配置仅保留本次服务内存；每轮发送前确认文字范围。');}catch(e){setStatus(e.message);}}
 return <details className="storage-settings"><summary>分析 API 设置</summary><p>ASR离线；分析使用你配置的兼容OpenAI格式服务。不会上传音视频。密钥不写磁盘，服务重启后需重新输入。</p><label>HTTPS Base URL<input value={url} onChange={e=>setUrl(e.target.value)} placeholder="服务商提供的 /v1 地址"/></label><label>模型<input value={model} onChange={e=>setModel(e.target.value)}/></label><label>本次会话API密钥<input type="password" autoComplete="off" value={key} onChange={e=>setKey(e.target.value)}/></label><button className="select" onClick={save}>保存到会话内存</button><p role="status">{status}</p></details>;
}
