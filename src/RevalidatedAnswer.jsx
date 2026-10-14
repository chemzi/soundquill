import React from 'react';
import AnalysisContent from './AnalysisContent';
export default function RevalidatedAnswer({value,seek}){
 if(!value?.result)return null;
 return <section className="partial-results" aria-label="已有回答本机重新校验结果"><h3>已有回答 · 本机引用校验已通过</h3><p>没有重新生成或发送 API；原失败历史和草稿保留。AI 整理结果仍需人工核对。</p>{value.result.points.map((point,i)=><div key={i}><AnalysisContent text={point.claim}/><div className="citation-list">{point.citations.map((citation,j)=><button className="citation" key={j} onClick={()=>seek(citation.start)} title={citation.quote}><time>{Math.floor(citation.start/60)}:{String(Math.floor(citation.start%60)).padStart(2,'0')}</time><span>原文</span></button>)}</div></div>)}{value.result.uncertainty&&<p className="notice">{value.result.uncertainty}</p>}</section>;
}
