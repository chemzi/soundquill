import React,{useEffect,useState} from 'react';
import {sourceTime} from './understanding-model.js';

export default function SubtitleChoice({path,request,onChange,disabled}){
 const [preview,setPreview]=useState(null),[error,setError]=useState(''),[selected,setSelected]=useState('');
 useEffect(()=>{
  let alive=true;setPreview(null);setError('');setSelected('');
  if(!path){onChange({mode:'asr'});return;}
  onChange({mode:'checking'});
  request('/api/media/subtitle-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path})}).then(value=>{
   if(!alive)return;setPreview(value);setSelected(value.candidates.find(item=>item.usable&&!item.warnings.length)?.id||'asr');
  }).catch(error=>{if(alive){setError(error.message);setSelected('asr');}});
  return()=>{alive=false;};
 },[path]);
 const candidate=preview?.candidates.find(item=>item.id===selected);
 useEffect(()=>{
  if(selected==='asr')onChange({mode:'asr'});
  else if(candidate)onChange({mode:'subtitle',ready:candidate.usable,warning:!!candidate.warnings.length,subtitle:{id:candidate.id,sha256:candidate.sha256,media_identity:preview.media_identity,selection:'use-subtitle',accept_warnings:!!candidate.warnings.length}});
 },[selected,preview]);
 if(!path)return <p className="notice">浏览器无法检查同名文件；自动字幕检测请使用桌面版“选择文件”。也可先通过“导入字幕/文本”阅读现有字幕。</p>;
 return <section className="subtitle-choice" aria-label="选择视频文字来源">
  <h3>先检查现成字幕</h3>
  {!preview&&!error&&<p role="status">正在本地检查内嵌文字与同名 SRT / VTT… 尚未启动识别。</p>}
  {error&&<p role="status">检测未完成：{error} 可改用本地识别。</p>}
  {preview&&!preview.candidates.length&&<p>没有发现可用字幕，接下来使用本地识别。</p>}
  {preview?.candidates.map(item=><div key={item.id} className="subtitle-candidate"><label><input type="radio" name="subtitle-source" disabled={disabled||!item.usable} checked={selected===item.id} onChange={()=>setSelected(item.id)}/>{item.label} · 语言：{item.language}{item.warnings.length?' · 有提示，选择后仍使用':''}</label>{item.usable&&<small>{item.segments} 条 · {item.span.map(sourceTime).join('–')} · 结构检查通过</small>}{item.warnings.map((text,index)=><p className="notice" key={index}>{text}</p>)}</div>)}
  {(preview||error)&&<label><input type="radio" name="subtitle-source" disabled={disabled} checked={selected==='asr'} onChange={()=>setSelected('asr')}/>不用现有字幕，使用本地识别</label>}
  {candidate?.usable&&<><blockquote>{candidate.preview}</blockquote><p className="muted">将使用上述来源。时间与格式检查不能证明字幕准确；不把选择字幕记录为人工核实。可直接开始阅读或切换来源。</p></>}
 </section>;
}
