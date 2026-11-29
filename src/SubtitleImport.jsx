import React,{useEffect,useRef,useState} from 'react';
import {readImportText} from './import-file.js';
import {bilingual as b,t} from './i18n/index.js';

export default function SubtitleImport({request,onImported,sourceFile=null,pastedText=null,busy,beginIntake,finishIntake}){
 const [format,setFormat]=useState('auto'),[text,setText]=useState(''),[name,setName]=useState(''),[reading,setReading]=useState(false),[error,setError]=useState(''),[filename,setFilename]=useState('');
 const [selectedSource,setSelectedSource]=useState(null);
 const selection=useRef(0),mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;selection.current++;};},[]);
 async function loadFile(file){
  const version=++selection.current;setSelectedSource(null);setReading(true);setError('');setText('');setFilename('');setName(file.name||'');setFormat('auto');
  try{const content=await readImportText(file);if(mounted.current&&selection.current===version){setText(content);setFilename(file.name||'');setSelectedSource({text:content,name:file.name||'',filename:file.name||'',format:'auto',version});}}
  catch(e){if(mounted.current&&selection.current===version)setError(e.message);}
  finally{if(mounted.current&&selection.current===version)setReading(false);}
 }
 useEffect(()=>{if(sourceFile)loadFile(sourceFile);else{selection.current++;setSelectedSource(null);setReading(false);}},[sourceFile]);
 useEffect(()=>{if(!pastedText)return;selection.current++;setSelectedSource(null);setReading(false);setError('');setFilename('');setText(pastedText.text);},[pastedText]);
 useEffect(()=>{
  if(!selectedSource||busy||reading||selectedSource.version!==selection.current)return;
  setSelectedSource(null);
  importSource(selectedSource);
 },[selectedSource,busy,reading]);
 async function importSource(source={format,text,name,filename}){
  if(reading||!beginIntake())return;
  setError('');
  const version=selection.current;
  try{
   const {text,name,filename,format}=source;
   if(new TextEncoder().encode(text).length>16*1024*1024||[...text].length>2000000)throw Error(b('来源超过保护上限；不会截断分析。','The source exceeds the import limit. The app keeps the text intact.'));
   const job=await request('/api/jobs/import-transcript',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format,text,name,...(filename?{source_filename:filename}:{})})});
   if(mounted.current&&selection.current===version)onImported(job,'');
  }catch(e){if(mounted.current&&selection.current===version)setError(e.message);}finally{finishIntake();}
 }
 const count=Array.from(text.replace(/\s/gu,'')).length;
 const canRead=filename?count>0:count>=20;
 return <form className="text-import paste-form" aria-busy={busy||reading} onSubmit={event=>{event.preventDefault();if(canRead)importSource();}}>
  {reading&&<p role="status">{b('正在完整读取文件…','Reading the complete file…')}</p>}
  {filename&&!reading&&<p role="status" className="field-help">{b(`已读取 ${filename}，导入时自动核对内容格式。`,`Read ${filename}. The format is checked on import.`)}</p>}
  <label className="field">{t('intake.paste.titleLabel')}<input value={name} disabled={busy||reading} onChange={e=>setName(e.target.value)} placeholder={t('intake.paste.titlePlaceholder')}/></label>
  <label className="field">{t('intake.paste.bodyLabel')}<textarea value={text} disabled={busy||reading} onChange={e=>{setText(e.target.value);setFilename('');}} rows={8} placeholder={t('intake.paste.bodyPlaceholder')}/></label>
  <details className="paste-format"><summary>{b('识别格式','Source format')}</summary><label className="field">{b('识别方式','Detect as')}<select value={format} disabled={busy||reading} onChange={e=>setFormat(e.target.value)}><option value="auto">{b('自动识别（推荐）','Automatic (recommended)')}</option><option value="srt">SRT</option><option value="vtt">VTT</option><option value="plain">{b('普通文本（无时间戳）','Plain text (no timestamps)')}</option></select></label></details>
  {error&&<p className="alert" role="alert">{error}</p>}
  <div className="paste-footer"><small className="paste-counter">{t('intake.paste.count',{count})}</small><button className="primary" type="submit" disabled={busy||reading||!canRead}>{busy?b('正在保存来源…','Saving source…'):t('intake.paste.cta')}</button></div>
 </form>;
}
