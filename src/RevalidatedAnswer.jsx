import CitationButton from './CitationButton.js';
import React from 'react';
import AnalysisContent from './AnalysisContent';
export default function RevalidatedAnswer({value,seek}){
 if(!value?.result)return null;
 const partial=value.state==='locally_revalidated_partial';
 return <section className="partial-results" aria-label="已有回答本机重新校验结果"><h3>{partial?'已收到首块回答 · 全文尚未完成':'已有回答 · 本机引用校验已通过'}</h3>{partial&&<p>仅核对第 1/{value.total_source_chunks} 个来源块；这不是全文结论，原失败状态保持。</p>}<p>没有重新生成或发送 API；原失败历史和草稿保留。AI 整理结果仍需人工核对。</p>{value.result.points.map((point,i)=><div key={i}><AnalysisContent text={point.claim}/><div className="citation-list">{point.citations.map((citation,j)=><CitationButton key={j} citation={citation} seek={seek}/>)}</div></div>)}{value.result.uncertainty&&<p className="notice">{value.result.uncertainty}</p>}</section>;
}
