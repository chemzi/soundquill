import React,{useState,useEffect} from 'react';
import Icon from './Icon';
export default function StorageSettings({request}){
 const [directory,setDirectory]=useState(''),[status,setStatus]=useState(''),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 useEffect(()=>{let alive=true;request('/api/settings/storage').then(value=>{if(alive)setDirectory(value.directory);}).catch(e=>{if(alive){setStatus(e.message);setFailed(true);}});return()=>{alive=false;};},[]);
 async function save(event){event.preventDefault();setBusy(true);setStatus('');setFailed(false);try{const value=await request('/api/settings/storage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({directory})});setDirectory(value.directory);setStatus('已保存，新导入使用该目录；既有历史保留原位置。');}catch(e){setStatus(e.message);setFailed(true);}finally{setBusy(false);}}
 return <details className="sidebar-detail"><summary><Icon name="folder"/><span>新项目存储目录</span><Icon name="chevron_right"/></summary><form onSubmit={save}><label>本机目录<input required value={directory} onChange={e=>setDirectory(e.target.value)} placeholder="G:\\SoundQuill_Data\\v0.1.4" autoComplete="off"/></label><button className="select" disabled={busy} type="submit">{busy?'正在保存…':'保存目录'}</button><p className="settings-note">只影响以后导入，不迁移或删除历史。索引保留原位置。</p></form>{status&&<p className={failed?'settings-error':'settings-status'} role={failed?'alert':'status'}>{status}</p>}</details>;
}
