import React,{useEffect,useRef,useState} from 'react';
import {playbackTarget} from './reader-evidence.js';

export default function EvidencePlayer({job,target,sourceRevision,src,track,onClose}){
 const video=useRef(null),pending=useRef(null),[error,setError]=useState('');
 function apply(){const player=video.current,value=playbackTarget(pending.current,job,sourceRevision);if(!player||!value||player.readyState<1)return;
  if(Number.isFinite(player.duration)&&value.start>player.duration){setError('来源时码超出此媒体，未跳转或估算时间。');pending.current=null;return;}
  pending.current=null;try{player.currentTime=value.start;if(value.play)player.play().catch(()=>setError('已定位原段；浏览器未允许自动播放，可按播放键继续。'));}catch{setError('媒体尚不可定位，请检查本地文件。');}
 }
 useEffect(()=>{pending.current=playbackTarget(target,job,sourceRevision);setError('');apply();},[target,job.id,job.asr_attempt_id,sourceRevision]);
 useEffect(()=>()=>{video.current?.pause();},[]);
 const current=playbackTarget(target,job,sourceRevision);if(!current)return null;
 return <aside className="evidence-player" role="region" aria-label="来源视频回听"><header><span>来源回听 · 原始段时间 {current.start.toFixed(1)}–{Number.isFinite(current.end)?current.end.toFixed(1):'?'} 秒</span><button aria-label="关闭播放器，继续原处阅读" onClick={()=>{video.current?.pause();onClose();}}>×</button></header>
 <video key={job.id+':'+(job.asr_attempt_id??'')} ref={video} src={src} controls preload="metadata" onLoadedMetadata={apply} onError={()=>setError('本地媒体暂不可播放；阅读内容和位置已保留。')}><track kind="subtitles" src={track} srcLang="zh" label="来源字幕" default/></video>
 {error&&<p role="status">{error}</p>}<small>仅定位来源原段，不推算句内时间。关闭即可继续阅读。</small></aside>;
}
