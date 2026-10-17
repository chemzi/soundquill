const extensions=new Set(['txt','json','srt','vtt']);

export function exportFilename(name,extension,{reading=false,approximate=false}={}){
 if(!extensions.has(extension))throw Error('不支持的导出格式。');
 const clean=String(name||'听见').replace(/\.[^.\\/]+$/,'').replace(/[<>:"/\\|?*\u0000-\u001f]/g,' ').trim().replace(/[. ]+$/,'');
 const stem=Array.from(clean||'听见').slice(0,140).join('');
 const safe=/^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(stem)?'听见-'+stem:stem;
 return `${safe}${reading?'-按句字幕':''}${reading&&approximate?'-近似时间':''}.${extension}`;
}

export async function saveDesktopExport({fetcher,invoke,id,name,extension,reading=false,approximate=false}){
 if(!extensions.has(extension))throw Error('不支持的导出格式。');
 const response=await fetcher(`/api/jobs/${encodeURIComponent(id)}/export/${extension}${reading?'?layout=reading':''}`);
 if(!response.ok)throw Error('无法生成导出文件，请检查任务状态。');
 const bytes=Array.from(new Uint8Array(await response.arrayBuffer()));
 const result=await invoke('native_save_export',{filename:exportFilename(name,extension,{reading,approximate}),extension,bytes});
 if(result?.status==='cancelled')return {status:'cancelled'};
 if(result?.status!=='saved'||typeof result.path!=='string'||!result.path)throw Error('没有收到文件保存结果，请重新保存。');
 return result;
}
