import React,{useId} from 'react';
const h=React.createElement;
export const SUMMARY_LEVELS=['short','medium','long'];
const names=['短','中','长'];
export default function SummaryLengthControl({value='medium',onChange,disabled=false}){
 const id=useId(),selected=SUMMARY_LEVELS.includes(value)?SUMMARY_LEVELS.indexOf(value):1;
 return h('div',{className:'summary-length'},
  h('label',{htmlFor:id},'概括程度',h('strong',null,names[selected])),
  h('div',{className:'summary-length-slider'},h('input',{id,type:'range',min:0,max:2,step:1,value:selected,disabled,'aria-valuetext':names[selected],onChange:event=>{const index=Number(event.target.value);if(!disabled&&Number.isInteger(index)&&SUMMARY_LEVELS[index])onChange?.(SUMMARY_LEVELS[index]);}}),h('div',{'aria-hidden':true},...names.map(name=>h('span',{key:name},name)))),
  h('small',null,'用于下次生成，已有回答不变'));
}
