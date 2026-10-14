import React from 'react';
export default function CitationButton({citation,seek}){
 const timed=Number.isFinite(citation.start),label=timed?`${Math.floor(citation.start/60)}:${String(Math.floor(citation.start%60)).padStart(2,'0')} 原文`:'原文片段';
 return React.createElement('button',{className:'citation',title:citation.quote,onClick:()=>seek(timed?citation.start:citation.segment_id)},label);
}
