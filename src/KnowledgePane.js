import React,{createContext,useCallback,useContext,useEffect,useMemo,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {bilingual as b} from './i18n/index.js';
const h=React.createElement,PaneContext=createContext(null);
export const workflowKnowledgeKey=(workflow,phase)=>`${workflow?.workflow_id||'workflow'}:${phase}:${workflow?.phases?.[phase]?.generation_id||'pending'}`;
export function useKnowledgePane(){return useContext(PaneContext);}

// The map keeps its original React owner and evidence callbacks; only its DOM moves.
export function KnowledgePortal({ownerKey,children,scopeLabel}){
 const pane=useKnowledgePane(),eligible=!!pane&&!!ownerKey&&pane.activeKey===ownerKey;
 useEffect(()=>{
  if(!eligible||!pane.host)return;
  pane.mount(ownerKey);return()=>pane.unmount(ownerKey);
 },[eligible,pane?.host,ownerKey,pane?.mount,pane?.unmount]);
 if(!pane)return children?h('details',{className:'inline-knowledge'},h('summary',null,b('展开知识图','Show knowledge map')),children):null;
 if(!eligible||!pane.host)return null;
 return createPortal(children||h('div',{className:'knowledge-empty',role:'status'},h('strong',null,scopeLabel||b('当前阅读内容','Current reading')),h('p',null,b('本条内容未保存可用的知识图。','This result has no saved knowledge map.'))),pane.host,ownerKey);
}

export default function KnowledgePane({activeKey,onActivate,children}){
 const root=useRef(null),separator=useRef(null),trigger=useRef(null),close=useRef(null),dragging=useRef(null);
 const [host,setHost]=useState(null),[width,setWidth]=useState(0),[height,setHeight]=useState(0),[preferred,setPreferred]=useState(null),[open,setOpen]=useState(false),[mountedOwner,setMountedOwner]=useState(null);
 const available=mountedOwner===activeKey,visible=open&&available;
 const docked=visible&&width>=800&&height>=360,maxWidth=Math.max(340,Math.min(620,width-432)),paneWidth=Math.max(340,Math.min(maxWidth,preferred??width*.4));
 useEffect(()=>{const node=root.current;if(!node)return;const measure=()=>{setWidth(node.clientWidth);setHeight(node.clientHeight);};measure();const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect();},[]);
 const mount=useCallback(owner=>setMountedOwner(owner),[]),unmount=useCallback(owner=>setMountedOwner(current=>current===owner?null:current),[]);
 const revealReading=useCallback(()=>setOpen(false),[]);
 const context=useMemo(()=>({host,activeKey,activate:onActivate,mount,unmount,revealReading}),[host,activeKey,onActivate,mount,unmount,revealReading]);
 function dismiss(){setOpen(false);trigger.current?.focus();}
 useEffect(()=>{if(open&&!docked)close.current?.focus();},[open,docked]);
 function resize(event){if(dragging.current!==event.pointerId||!event.currentTarget.hasPointerCapture(event.pointerId))return;const bounds=root.current.getBoundingClientRect();setPreferred(Math.max(340,Math.min(maxWidth,bounds.right-event.clientX)));}
 function endResize(event){dragging.current=null;if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);}
 function resizeKey(event){if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();setPreferred(event.key==='Home'?340:event.key==='End'?maxWidth:Math.max(340,Math.min(maxWidth,paneWidth+(event.key==='ArrowLeft'?16:-16))));}
 return h(PaneContext.Provider,{value:context},h('div',{ref:root,className:'knowledge-layout','data-docked':docked,'data-pane-open':open,style:{'--knowledge-width':`${paneWidth}px`},onKeyDownCapture:event=>{if(event.key==='Escape'&&!docked&&open){event.preventDefault();event.stopPropagation();dismiss();}}},
  available&&h('div',{className:'knowledge-panel-entry'},h('button',{ref:trigger,type:'button',className:'select',onClick:()=>setOpen(value=>!value),'aria-expanded':visible},visible?b('收起知识图','Hide knowledge map'):b('展开知识图','Show knowledge map'))),
  h('div',{className:'knowledge-reading'},children),
  h('div',{ref:separator,className:'knowledge-pane-separator',role:'separator',tabIndex:docked?0:-1,'aria-label':b('调整正文与知识图宽度','Resize the reading and map panes'),'aria-orientation':'vertical','aria-valuemin':340,'aria-valuemax':Math.round(maxWidth),'aria-valuenow':Math.round(paneWidth),hidden:!docked,onKeyDown:resizeKey,onDoubleClick:()=>setPreferred(null),onPointerDown:event=>{if(event.button!==0)return;event.preventDefault();event.currentTarget.focus({preventScroll:true});dragging.current=event.pointerId;event.currentTarget.setPointerCapture(event.pointerId);},onPointerMove:resize,onPointerUp:endResize,onPointerCancel:endResize,onLostPointerCapture:()=>{dragging.current=null;}},h('span')),
  h('aside',{className:'knowledge-pane',hidden:!visible,'aria-label':b('独立知识图','Knowledge map pane')},
   h('div',{className:'knowledge-panel-close'},h('strong',null,b('知识图','Knowledge map')),h('button',{ref:close,type:'button',className:'text-action',onClick:dismiss},b('关闭知识图','Close knowledge map'))),
   h('div',{ref:setHost,className:'knowledge-pane-host'}),
   mountedOwner!==activeKey&&h('div',{className:'knowledge-empty',role:'status'},b('当前阅读内容没有可用的知识图。','The current reading has no knowledge map.')))));
}
