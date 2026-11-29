import React,{useEffect,useRef,useState} from 'react';
import Icon from './Icon.js';
import {trashSourceRecord} from './recent-file-actions.js';
import {bilingual as b,t} from './i18n/index.js';

export default function RecentFiles({items,currentId,active,busy,stageLabels,onSelect,onRemoved,onNotice,request,invoke,desktop}){
 const [menu,setMenu]=useState(null),[confirm,setConfirm]=useState(null),[working,setWorking]=useState(false);
 const sequence=useRef(0),menuNode=useRef(null),confirmNode=useRef(null),trigger=useRef(null),actionLock=useRef(false);
 function close(){++sequence.current;setMenu(null);trigger.current?.focus?.();}
 function closeConfirm(){setConfirm(null);trigger.current?.focus?.();}
 useEffect(()=>{if(!menu)return;const outside=event=>{if(menuNode.current&&!menuNode.current.contains(event.target))close();};window.addEventListener('pointerdown',outside);return()=>window.removeEventListener('pointerdown',outside);},[menu?.job.id]);
 useEffect(()=>{if(menu)menuNode.current?.querySelector('button:not(:disabled)')?.focus();},[menu?.job.id,menu?.loading]);
 useEffect(()=>{if(confirm)confirmNode.current?.querySelector('button')?.focus();},[confirm?.id]);
 async function open(event,job){
  if(working)return;
  event.preventDefault();event.stopPropagation();setConfirm(null);trigger.current=event.currentTarget.querySelector?.('.recent-file-more')||event.currentTarget;
  const bounds=event.currentTarget.getBoundingClientRect(),version=++sequence.current;
  const left=Math.max(8,Math.min(event.type==='contextmenu'?event.clientX:bounds.right+8,window.innerWidth-268));
  const top=Math.max(8,Math.min(event.type==='contextmenu'?event.clientY:bounds.bottom,window.innerHeight-420));
  setMenu({job,left,top,loading:true,source:null,error:''});
  try{const source=await request(`/api/jobs/${encodeURIComponent(job.id)}/source-file`);if(sequence.current===version)setMenu(value=>({...value,source,loading:false}));}
  catch(error){if(sequence.current===version)setMenu(value=>({...value,loading:false,error:error.message||b('无法读取原文件信息。','Could not read the original file details.')}));}
 }
 function keys(event){
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close();return;}
  if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;
  event.preventDefault();const buttons=[...menuNode.current.querySelectorAll('button:not(:disabled)')],index=buttons.indexOf(document.activeElement);
  const target=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;buttons[target]?.focus();
 }
 async function act(command){
  if(actionLock.current||!menu?.source?.path)return;
  actionLock.current=true;setWorking(true);const path=menu.source.path;
  try{await invoke(command,{path});onNotice(command==='native_copy_path'?b('已复制原文件路径。','Original file path copied.'):b('已在文件夹中定位原文件。','Original file shown in its folder.'));close();}
  catch(error){setMenu(value=>value?{...value,error:String(error?.message||error)}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 async function removeRecord(){
  if(actionLock.current||!confirm)return;const selected=confirm;
  actionLock.current=true;setWorking(true);
  try{await request(`/api/jobs/${encodeURIComponent(selected.id)}`,{method:'DELETE'});setConfirm(null);onRemoved(selected.id);onNotice(b('记录已删除，原文件保持不变。','Removed from the library. The original file is unchanged.'));}
  catch(error){setConfirm(value=>value?{...value,error:error.message||b('删除失败，记录已保留。','Could not remove the entry. It remains in the library.')}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 async function trash(){
  if(actionLock.current||!menu)return;const selected=menu.job;
  actionLock.current=true;setWorking(true);
  try{const result=await trashSourceRecord({request,invoke,id:selected.id});if(result.status==='removed'){close();onRemoved(selected.id);onNotice(b('原文件已移至回收站，记录已删除。','Moved the original to the Recycle Bin and removed the library entry.'));}}
  catch(error){setMenu(value=>value?{...value,error:error.message||b('操作失败，记录已保留。','Could not complete the operation. The entry remains in the library.')}:value);}
  finally{actionLock.current=false;setWorking(false);}
 }
 const source=menu?.source;
 return <>
  <div className="recent-files">{items.length?items.map(item=>{
   const status=item.state==='completed'?'ready':item.state==='failed'?'failed':item.state==='cancelled'?'partial':'busy';
   const label=stageLabels[item.stage]||item.stage;
   return <div key={item.id} className={`recent-file-row${currentId===item.id?' selected':''}`} onContextMenu={event=>open(event,item)}>
   <button className="recent-file-main" disabled={busy||active&&currentId!==item.id} aria-current={currentId===item.id?'page':undefined} onClick={()=>onSelect(item)} title={item.name}><span className="name">{item.name}</span><small className="meta"><span className="status-dot" data-state={status} aria-hidden="true"/>{label}</small></button>
   <button className="recent-file-more" aria-label={`${t('common.more')} · ${item.name}`} aria-haspopup="menu" aria-expanded={menu?.job.id===item.id} onClick={event=>open(event,item)} disabled={busy}><Icon name="dots"/></button>
   {confirm?.id===item.id&&<div ref={confirmNode} className="file-action-confirm" role="alertdialog" aria-label={t('recent.confirmRemove',{name:item.name})} onKeyDown={event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();if(!working)closeConfirm();}}}>
    <p>{b('删除这条记录？','Remove this library entry?')}</p><p>{b('原文件和已生成文件仍保留。','Original and generated files stay where they are.')}</p>{confirm.error&&<p role="alert">{confirm.error}</p>}
    <div className="actions file-action-buttons"><button className="select" onClick={closeConfirm} disabled={working}>{t('common.cancel')}</button><button className="danger" onClick={removeRecord} disabled={working}>{working?b('正在删除…','Removing…'):t('recent.confirmRemoveAction')}</button></div>
   </div>}
  </div>;}):<p className="recent-empty recent-files-empty">{t('recent.empty')}</p>}</div>
  {menu&&<div ref={menuNode} className="file-context-menu" style={{position:'fixed',left:menu.left,top:menu.top}} role="menu" aria-label={`${t('common.more')} · ${menu.job.name}`} onKeyDown={keys}>
   <strong>{menu.job.name}</strong><div className="file-context-path"><small>{b('原文件路径','Original file path')}</small>{menu.loading?t('common.loading'):source?.path||b('未记录原文件路径','Original file path not recorded')}</div>
   {!menu.loading&&source?.message&&<p className="file-menu-note">{source.message}</p>}
   {menu.error&&<p className="file-menu-note error" role="alert">{menu.error}</p>}
   <button role="menuitem" disabled={busy||working||active&&currentId!==menu.job.id} onClick={()=>{const item=menu.job;close();onSelect(item);}}>{t('recent.menu.open')}</button>
   <button role="menuitem" disabled={!desktop||working||!source?.can_reveal} onClick={()=>act('native_reveal_file')}><Icon name="folder"/>{t('recent.menu.reveal')}</button>
   <button role="menuitem" disabled={!desktop||working||!source?.can_copy} onClick={()=>act('native_copy_path')}><Icon name="copy"/>{b('复制原文件路径','Copy original file path')}</button>
   <hr/>
   <button role="menuitem" disabled={working||active&&currentId===menu.job.id} onClick={()=>{const selected=menu.job;close();setConfirm(selected);}}><Icon name="trash"/>{t('recent.menu.remove')}…</button>
   <button role="menuitem" className="danger" disabled={!desktop||working||!source?.can_trash} onClick={trash}><Icon name="trash"/>{b('移至回收站并删除记录…','Move to Recycle Bin and remove…')}</button>
  </div>}
 </>;
}
