import React from 'react';
export const proxyActive=value=>['queued','encoding','validating','cancelling'].includes(value?.state);
export function proxyMessage(value){
 if(!value)return '';
 const rate=value.source_bit_rate==null?'':`${(value.source_bit_rate/1000).toLocaleString('zh-CN',{maximumFractionDigits:1})} kbps`;
 switch(value.state){
  case 'reused':return `第一个音轨为 ${rate}，复用原音轨`;
  case 'unknown':return '无法确认第一个音轨的码率，保留原音轨';
  case 'queued':return `第一个音轨为 ${rate}，已安排后台生成轻量副本`;
  case 'encoding':return '正在后台生成轻量音轨，转写独立进行';
  case 'validating':return '正在校验轻量音轨';
  case 'ready':return `轻量音轨已就绪 · ${(value.verified_bit_rate/1000).toLocaleString('zh-CN',{maximumFractionDigits:1})} kbps${value.cache_reused?' · 复用已验证副本':''}`;
  case 'cancelling':return '正在停止轻量音轨处理';
  case 'cancelled':return '轻量音轨处理已停止，原音轨保留';
  case 'interrupted':return '上次轻量音轨处理已中断，原音轨保留';
  case 'unverified':return '已有轻量音轨尚未重新校验，原音轨保留';
  case 'failed':return '轻量音轨未生成成功，原音轨保留';
  default:return '';
 }
}
export default function AudioProxyStatus({value,onCancel}){const message=proxyMessage(value);return message?<div className="audio-proxy-status"><p role="status">{message}</p>{onCancel&&proxyActive(value)&&<button className="select" disabled={value.state==='cancelling'} onClick={onCancel}>{value.state==='cancelling'?'正在停止…':'停止轻量音轨'}</button>}</div>:null;}
