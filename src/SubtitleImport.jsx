import React,{useEffect,useRef,useState} from 'react';
import {readImportText} from './import-file.js';
export default function SubtitleImport({request,destination,onImported,sourceFile=null}){
 const [format,setFormat]=useState('auto'),[text,setText]=useState(''),[name,setName]=useState(''),[busy,setBusy]=useState(false),[reading,setReading]=useState(false),[error,setError]=useState(''),[filename,setFilename]=useState('');
 const lock=useRef(false),selection=useRef(0),mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;selection.current++;};},[]);
 async function loadFile(file){
  if(!file)return;
  const version=++selection.current;setReading(true);setError('');setText('');setFilename('');setName(file.name||'');setFormat('auto');
  try{const content=await readImportText(file);if(mounted.current&&selection.current===version){setText(content);setFilename(file.name||'');}}
  catch(e){if(mounted.current&&selection.current===version)setError(e.message);}
  finally{if(mounted.current&&selection.current===version)setReading(false);}
 }
 useEffect(()=>{if(sourceFile)loadFile(sourceFile);else{selection.current++;setReading(false);}},[sourceFile]);
 async function importSource(){
  if(lock.current||reading)return;lock.current=true;setBusy(true);setError('');
  const version=selection.current;
  try{
   if(new TextEncoder().encode(text).length>16*1024*1024||[...text].length>2000000)throw Error('来源超过保护上限；不会截断分析。');
   const job=await request('/api/jobs/import-transcript',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format,text,name,...(filename?{source_filename:filename}:{})})});
   if(mounted.current&&selection.current===version)onImported(job,'');
  }catch(e){if(mounted.current&&selection.current===version)setError(e.message);}finally{lock.current=false;if(mounted.current)setBusy(false);}
 }
 return <section className="text-import"><div className="eyebrow">已有字幕与文本</div><h1>直接阅读与分析已有文字</h1><p>按完整内容自动识别 SRT、VTT 或普通文本。有时间就保留原时间，没有时间就按片段引用，不估算时间戳。</p>
  <label>选择字幕或文本文件<input type="file" accept=".txt,.srt,.vtt,text/plain,text/vtt,application/x-subrip" disabled={busy} onChange={event=>{const file=event.target.files?.[0];event.target.value='';loadFile(file);}}/></label>
  {reading&&<p role="status">正在完整读取文件…</p>}{filename&&!reading&&<p role="status">已读取 {filename}，导入时自动核对内容格式。</p>}
  <label>资料名称<input value={name} disabled={busy||reading} onChange={e=>setName(e.target.value)} placeholder="可选名称"/></label>
  <label>识别方式<select value={format} disabled={busy||reading} onChange={e=>setFormat(e.target.value)}><option value="auto">自动识别（推荐）</option><option value="srt">明确作为 SRT 字幕</option><option value="vtt">明确作为 VTT 字幕</option><option value="plain">明确作为普通文本（无时间戳）</option></select></label>
  <label>完整字幕或文本<textarea value={text} disabled={busy||reading} onChange={e=>{setText(e.target.value);setFilename('');}} rows={9} placeholder="选择文件，或粘贴完整文字。无需先判断有没有时间戳。"/></label>
  {error&&<p className="alert" role="alert">{error}</p>}<button className="primary" disabled={busy||reading||!text.trim()} onClick={importSource}>{busy?'正在保存来源…':'导入并阅读'}</button>
 </section>;
}
