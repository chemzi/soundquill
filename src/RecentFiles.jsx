import React,{useEffect,useRef,useState} from 'react';
import Icon from './Icon';
import {trashSourceRecord} from './recent-file-actions.js';

export default function RecentFiles({items,currentId,active,busy,stageLabels,onSelect,onRemoved,onNotice,request,invoke,desktop}){
 const [menu,setMenu]=useState(null),[confirm,setConfirm]=useState(null),[working,setWorking]=useState(false);
 const sequence=useRef(0),menuNode=useRef(null),dialog=useRef(null),trigger=useRef(null),actionLock=useRef(false);
 function close(){++sequence.current;setMenu(null);trigger.current?.focus?.();}
 useEffect(()=>{if(!menu)return;const outside=event=>{if(menuNode.current&&!menuNode.current.contains(event.target))close();};window.addEventListener('pointerdown',outside);return()=>window.removeEventListener('pointerdown',outside);},[menu?.job.id]);
 useEffect(()=>{if(menu)menuNode.current?.querySelector('button:not(:disabled)')?.focus();},[menu?.job.id,menu?.loading]);
 useEffect(()=>{if(confirm&&!dialog.current?.open)dialog.current?.showModal();},[confirm]);
 async function open(event,job){
  event.preventDefault();event.stopPropagation();trigger.current=event.currentTarget.querySelector?.('button')||event.currentTarget;
  const bounds=event.currentTarget.getBoundingClientRect(),version=++sequence.current;
  const left=Math.max(8,Math.min(event.type==='contextmenu'?event.clientX:bounds.right,window.innerWidth-336));
  const top=Math.max(8,Math.min(event.type==='contextmenu'?event.clientY:bounds.bottom,window.innerHeight-420));
  setMenu({job,left,top,loading:true,source:null,error:''});
  try{const source=await request(`/api/jobs/${encodeURIComponent(job.id)}/source-file`);if(sequence.current===version)setMenu(value=>({...value,source,loading:false}));}
  catch(error){if(sequence.current===version)setMenu(value=>({...value,loading:false,error:error.message||'无法读取原文件信息。'}));}
 }
 function keys(event){
  if(event.key==='Escape'){event.preventDefault();close();return;}
  if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;
  event.preventDefault();const buttons=[...menuNode.current.querySelectorAll('button:not(:disabled)')],index=buttons.indexOf(document.activeElement);
  const target=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;buttons[target]?.focus();
 }
 async function act(command){
  if(actionLock.current||!menu?.source?.path)return;
  actionLock.current=true;setWorking(true);const path=menu.source.path;
  try{await invoke(command,{path});onNotice(command==='native_copy_path'?'已复制原文件路径。':'已在文件夹中定位原文件。');close();}
  catch(error){setMenu(value=>value?{...value,error:String(error?.message||error)}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 async function removeRecord(){
  if(actionLock.current||!confirm)return;const selected=confirm;
  actionLock.current=true;setWorking(true);
  try{await request(`/api/jobs/${encodeURIComponent(selected.id)}`,{method:'DELETE'});setConfirm(null);onRemoved(selected.id);onNotice('记录已删除，原文件保持不变。');}
  catch(error){setConfirm(value=>value?{...value,error:error.message||'删除失败，记录已保留。'}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 async function trash(){
  if(actionLock.current||!menu)return;const selected=menu.job;
  actionLock.current=true;setWorking(true);
  try{const result=await trashSourceRecord({request,invoke,id:selected.id});if(result.status==='removed'){close();onRemoved(selected.id);onNotice('原文件已移至回收站，记录已删除。');}}
  catch(error){setMenu(value=>value?{...value,error:error.message||'操作失败，记录已保留。'}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 const source=menu?.source;
 return <>
  <div className="recent-files">{items.length?items.map(item=><div key={item.id} className={`recent-file-row${currentId===item.id?' selected':''}`} onContextMenu={event=>open(event,item)}>
   <button className="recent-file-main" disabled={busy||active&&currentId!==item.id} aria-current={currentId===item.id?'page':undefined} onClick={()=>onSelect(item)} title={item.name}><Icon name="document"/><span className="recent-file-caption"><span>{item.name}</span><small>{stageLabels[item.stage]||item.stage}</small></span></button>
   <button className="recent-file-more" aria-label={`更多操作：${item.name}`} aria-haspopup="menu" aria-expanded={menu?.job.id===item.id} onClick={event=>open(event,item)} disabled={busy}>⋯</button>
  </div>):<p className="recent-empty">导入一份内容，从这里开始。</p>}</div>
  {menu&&<div ref={menuNode} className="file-context-menu" style={{left:menu.left,top:menu.top}} role="menu" aria-label={`文件操作：${menu.job.name}`} onKeyDown={keys}>
   <strong>{menu.job.name}</strong><div className="file-context-path"><small>原文件路径</small>{menu.loading?'正在读取…':source?.path||'未记录原文件路径'}</div>
   {!menu.loading&&source?.message&&<p className="file-menu-note">{source.message}</p>}
   {menu.error&&<p className="file-menu-note error" role="alert">{menu.error}</p>}
   <button role="menuitem" disabled={!desktop||working||!source?.can_reveal} onClick={()=>act('native_reveal_file')}>在文件夹中显示</button>
   <button role="menuitem" disabled={!desktop||working||!source?.can_copy} onClick={()=>act('native_copy_path')}>复制原文件路径</button>
   <hr/>
   <button role="menuitem" disabled={working||active&&currentId===menu.job.id} onClick={()=>{const selected=menu.job;close();setConfirm(selected);}}>删除记录…</button>
   <button role="menuitem" className="danger" disabled={!desktop||working||!source?.can_trash} onClick={trash}>移至回收站并删除记录…</button>
  </div>}
  {confirm&&<dialog ref={dialog} className="file-action-confirm" aria-labelledby="remove-record-title" onCancel={event=>{event.preventDefault();if(!working)setConfirm(null);}}>
   <h2 id="remove-record-title">删除这条记录？</h2><p>{confirm.name}</p><p>原文件和已生成文件不会删除。</p>{confirm.error&&<p role="alert">{confirm.error}</p>}
   <div className="file-action-buttons"><button onClick={()=>setConfirm(null)} disabled={working}>取消</button><button className="danger" onClick={removeRecord} disabled={working}>{working?'正在删除…':'删除记录'}</button></div>
  </dialog>}
 </>;
}
