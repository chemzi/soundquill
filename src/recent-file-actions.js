export async function trashSourceRecord({request,invoke,id}){
 const source=await request(`/api/jobs/${encodeURIComponent(id)}/source-file`);
 if(source.status!=='available'||source.can_trash!==true||!source.path)throw Error(source.message||'原文件暂不可移至回收站。');
 const result=await invoke('native_trash_file',{path:source.path});
 if(result?.status==='cancelled')return {status:'cancelled'};
 if(result?.status!=='trashed')throw Error('未确认文件已移至回收站，记录已保留。');
 try{await request(`/api/jobs/${encodeURIComponent(id)}`,{method:'DELETE'});}
 catch(error){throw Error('原文件已移至回收站，记录尚未移除：'+(error.message||'请稍后重试。'));}
 return {status:'removed',path:source.path};
}
