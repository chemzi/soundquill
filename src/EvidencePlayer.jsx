import React,{useEffect,useRef,useState} from 'react';
import Icon from './Icon.js';
import {playbackTarget} from './reader-evidence.js';
import {bilingual as b,format,t} from './i18n/index.js';

export default function EvidencePlayer({job,target,sourceRevision,src,track,onClose,onUnavailable}){
 const video=useRef(null),pending=useRef(null),surface=useRef(null),drag=useRef(null);
 const [error,setError]=useState(''),[position,setPosition]=useState(null);
 const errors={
  time:b('来源时码超出此媒体，未跳转或估算时间。','The source time is beyond the end of this file. Playback position is unchanged.'),
  autoplay:b('已定位原段，可按播放键继续。','Source located. Press Play to listen.'),
  seek:b('媒体尚不可定位，请检查本地文件。','The media cannot seek yet. Check the local file.'),
  playback:b('本地媒体暂不可播放；阅读内容和位置已保留。','Local media could not play. Your reading position was kept.'),
 };
 function apply(){const player=video.current,value=playbackTarget(pending.current,job,sourceRevision);if(!player||!value||player.readyState<1)return;
  if(Number.isFinite(player.duration)&&value.start>player.duration){setError('time');pending.current=null;return;}
  pending.current=null;try{player.currentTime=value.start;if(value.play)player.play().catch(()=>setError('autoplay'));}catch{setError('seek');}
 }
 function beginDrag(event){
  if(!event.isPrimary||event.button!==0||event.target.closest('button'))return;
  event.preventDefault();
  const bounds=surface.current.getBoundingClientRect();
  drag.current={x:event.clientX-bounds.left,y:event.clientY-bounds.top};
  event.currentTarget.setPointerCapture(event.pointerId);
 }
 function move(event){
  if(!drag.current)return;
  const bounds=surface.current.getBoundingClientRect();
  setPosition({left:Math.max(8,Math.min(window.innerWidth-bounds.width-8,event.clientX-drag.current.x)),top:Math.max(8,Math.min(window.innerHeight-bounds.height-8,event.clientY-drag.current.y)),right:'auto',bottom:'auto'});
 }
 useEffect(()=>{pending.current=playbackTarget(target,job,sourceRevision);setError('');apply();},[target,job.id,job.asr_attempt_id,sourceRevision]);
 useEffect(()=>()=>{video.current?.pause();},[]);
 const current=playbackTarget(target,job,sourceRevision);if(!current)return null;
 const caption=job.transcript?.segments?.find(segment=>segment.segment_id===current.segmentId)?.text;
 const end=Number.isFinite(current.end)?current.end:null;
 const seconds=end===null?current.start.toFixed(1):`${current.start.toFixed(1)}–${end.toFixed(1)}`;
 const startLabel=format.duration(current.start);
 const rangeLabel=end===null?t('player.at',{time:startLabel}):`${startLabel}–${format.duration(end)}`;
 return <aside ref={surface} style={position||undefined} className="evidence-player" role="region" aria-label={t('player.title')}><header onPointerDown={beginDrag} onPointerMove={move} onLostPointerCapture={()=>{drag.current=null;}}><span>{t('player.title')} · <time className="timestamp" title={b(`${seconds} 秒`,`${seconds} seconds`)}>{rangeLabel}</time></span><button aria-label={t('player.close')} title={t('player.close')} onClick={()=>{video.current?.pause();onClose();}}><Icon name="x"/></button></header>
 <video key={job.id+':'+(job.asr_attempt_id??'')} ref={video} src={src} controls preload="metadata" onLoadedMetadata={apply} onError={()=>{if(!onUnavailable?.(current))setError('playback');}}>{track&&<track kind="subtitles" src={track} srcLang={job.input_source?.language||'zh'} label={b('来源字幕','Source subtitles')} default/>}</video>
 {caption&&<p>{caption}</p>}{error&&<p role="status">{errors[error]}</p>}</aside>;
}
