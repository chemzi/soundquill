import React from 'react';
import {bilingual as b,format} from './i18n/index.js';
export const proxyActive=value=>['queued','encoding','validating','cancelling'].includes(value?.state);
export function proxyMessage(value){
 if(!value)return '';
 const rate=value.source_bit_rate==null?'':`${format.number(value.source_bit_rate/1000,{maximumFractionDigits:1})} kbps`;
 switch(value.state){
  case 'reused':return b(`第一个音轨为 ${rate}，复用原音轨`,`Using the original audio track (${rate}).`);
  case 'unknown':return b('无法确认第一个音轨的码率，保留原音轨','The original audio track is kept because its bitrate is unknown.');
  case 'queued':return b(`第一个音轨为 ${rate}，已安排后台生成轻量副本`,`The source audio is ${rate}. A lighter copy is queued.`);
  case 'encoding':return b('正在后台生成轻量音轨，转写独立进行','Making a lighter audio copy. Transcription runs separately.');
  case 'validating':return b('正在校验轻量音轨','Checking the audio copy…');
  case 'ready':return [b('轻量音轨已就绪','Audio copy ready'),`${format.number(value.verified_bit_rate/1000,{maximumFractionDigits:1})} kbps`,value.cache_reused&&b('复用已验证副本','Using a verified copy')].filter(Boolean).join(' · ');
  case 'cancelling':return b('正在停止轻量音轨处理','Stopping the audio copy…');
  case 'cancelled':return b('轻量音轨处理已停止，原音轨保留','Audio copying stopped. The original audio is kept.');
  case 'interrupted':return b('上次轻量音轨处理已中断，原音轨保留','The last audio copy was interrupted. The original audio is kept.');
  case 'unverified':return b('已有轻量音轨尚未重新校验，原音轨保留','The existing copy is unverified. The original audio is kept.');
  case 'failed':return b('轻量音轨未生成成功，原音轨保留','The audio copy failed. The original audio is kept.');
  default:return '';
 }
}
export default function AudioProxyStatus({value,onCancel}){const message=proxyMessage(value);return message?<div className="audio-proxy-status"><p role="status">{message}</p>{onCancel&&proxyActive(value)&&<button className="select" disabled={value.state==='cancelling'} onClick={onCancel}>{value.state==='cancelling'?b('正在停止…','Stopping…'):b('停止轻量音轨','Stop audio copying')}</button>}</div>:null;}
