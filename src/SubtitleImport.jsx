import React,{useRef,useState} from 'react';
import {WorkflowConsent} from './WorkflowPanel';
import {armWorkflow} from './workflow-client.js';
export default function SubtitleImport({request,destination,onImported}){
 const [format,setFormat]=useState('srt'),[text,setText]=useState(''),[name,setName]=useState(''),[enabled,setEnabled]=useState(false),[correction,setCorrection]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false);
 const [detailLevel,setDetailLevel]=useState('medium');
 async function importSource(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');
  try{
   if(new TextEncoder().encode(text).length>16*1024*1024||[...text].length>2000000)throw Error('来源超过保护上限；不会截断分析。');
   const job=await request('/api/jobs/import-transcript',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format,text,name})});
   let warning='';if(enabled)try{await armWorkflow(request,job,destination,{requestId:crypto.randomUUID(),correction,detailLevel});}catch(e){warning='原文已保存，但分析未开启：'+e.message;}
   onImported(job,warning);
  }catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}
 }
 return <section className="text-import"><div className="eyebrow">已有字幕与文本</div><h1>直接阅读与分析已有文字</h1><p>不提取音频、不运行 ASR。SRT 使用原时间；纯文本按来源片段引用，不生成时间戳。</p>
  <label>资料名称<input value={name} onChange={e=>setName(e.target.value)} placeholder="可选名称"/></label>
  <label>格式<select value={format} onChange={e=>setFormat(e.target.value)}><option value="srt">SRT 字幕</option><option value="plain">纯文本（无时间戳）</option></select></label>
  <label>完整字幕或文本<textarea value={text} onChange={e=>setText(e.target.value)} rows={9} placeholder={format==='srt'?'粘贴完整 SRT，包括序号、时间与正文':'粘贴完整文本；保留原文，不估算时间'}/></label>
  <WorkflowConsent destination={destination} enabled={enabled} correction={correction} onEnabled={setEnabled} onCorrection={setCorrection} detailLevel={detailLevel} onDetailLevel={setDetailLevel}/>
  {error&&<p className="alert" role="alert">{error}</p>}<button className="primary" disabled={busy||!text.trim()} onClick={importSource}>{busy?'正在保存来源…':enabled?'导入并分析全文':'保存到本地阅读'}</button>
 </section>;
}
