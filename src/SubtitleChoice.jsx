import React,{useEffect,useState} from 'react';
import {sourceTime} from './understanding-model.js';
import {bilingual as b,t} from './i18n/index.js';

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
  if(selected==='asr')onChange({mode:'asr',duration:preview?.duration});
  else if(candidate)onChange({mode:'subtitle',duration:preview.duration,ready:candidate.usable,warning:!!candidate.warnings.length,subtitle:{id:candidate.id,sha256:candidate.sha256,media_identity:preview.media_identity,selection:'use-subtitle',accept_warnings:!!candidate.warnings.length}});
 },[selected,preview]);
 if(!path)return <p className="field-help">{b('桌面版可自动检测同名字幕。已有字幕也可从导入区单独打开。','The desktop app checks for matching subtitles. You can also open a subtitle file from the import area.')}</p>;
 if(preview&&!preview.candidates.length)return null;
 return <section className="subtitle-choice subtitle-banner" aria-label={b('选择视频文字来源','Choose a text source for the video')}>
  {!preview&&!error&&<p role="status">{b('正在本地检查内嵌文字与同名 SRT / VTT…','Checking for embedded text and matching SRT or VTT files…')}</p>}
  {error&&<p role="status">{b('字幕检查未完成，可改用本地转写。','Subtitle check did not finish. You can still transcribe locally.')} {error}</p>}
  {!!preview?.candidates.length&&<><p>{t('intake.media.subtitlesFound')}</p>
   {preview.candidates.map(item=><div key={item.id} className="subtitle-candidate"><label><input type="radio" name="subtitle-source" disabled={disabled||!item.usable} checked={selected===item.id} onChange={()=>setSelected(item.id)}/>{t('intake.media.useSubtitles')} · {item.label} · {item.language}{item.warnings.length?b(' · 选用前请查看提示',' · Review the notes before using'):''}</label>{item.usable&&<small>{b(`${item.segments} 条`,`${item.segments} cues`)} · {item.span.map(sourceTime).join('–')} · {b('结构检查通过','Format checked')}</small>}{item.warnings.map((text,index)=><p className="notice" key={index}>{text}</p>)}</div>)}
   <label><input type="radio" name="subtitle-source" disabled={disabled} checked={selected==='asr'} onChange={()=>setSelected('asr')}/>{t('intake.media.transcribeAnyway')}</label>
  </>}
  {candidate?.usable&&<details><summary>{b('预览字幕','Preview subtitles')}</summary><blockquote>{candidate.preview}</blockquote><p className="muted">{b('时间与格式已检查。字幕准确性请回听原声核对。','Timing and format were checked. Listen to the original to verify the subtitle content.')}</p></details>}
 </section>;
}
