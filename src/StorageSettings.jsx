import React,{useState,useEffect} from 'react';
export default function StorageSettings({request}){
 const [directory,setDirectory]=useState(''),[status,setStatus]=useState(''),[open,setOpen]=useState(false),[busy,setBusy]=useState(false);
 useEffect(()=>{let alive=true;request('/api/settings/storage').then(value=>{if(alive)setDirectory(value.directory);}).catch(e=>{if(alive)setStatus(e.message);});return()=>{alive=false;};},[]);
 async function save(){setBusy(true);try{const value=await request('/api/settings/storage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({directory})});setDirectory(value.directory);setStatus('已保存，新导入使用该目录；既有历史保留原位置。');}catch(e){setStatus(e.message);}finally{setBusy(false);}}
 return <div className="storage-settings"><button className="select" onClick={()=>setOpen(!open)}>新项目存储目录</button>{open&&<><label>本机目录<input value={directory} onChange={e=>setDirectory(e.target.value)} placeholder="G:\SoundQuill_Data\v0.1.4"/></label><button className="select" onClick={save} disabled={busy}>保存</button><p>只影响以后导入，不迁移或删除历史。索引保留原位置。</p></>}<p role="status">{status}</p></div>;
}
