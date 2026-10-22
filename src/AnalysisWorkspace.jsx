import React,{forwardRef,useImperativeHandle,useRef,useState} from 'react';
export default forwardRef(function AnalysisWorkspace({children,analysisAvailable,analysisTools},ref){
 const [mode,setMode]=useState(analysisAvailable?'reading':'compare'),[ratio,setRatio]=useState(32),[mediaCollapsed,setMediaCollapsed]=useState(false);
 const root=useRef(null),separator=useRef(null),returnPosition=useRef(null);
 const clamp=value=>Math.max(24,Math.min(60,value));
 function returnToReading(){setMode('reading');requestAnimationFrame(()=>{const saved=returnPosition.current;if(!saved)return;saved.scrolls.forEach(([node,top])=>{if(node.isConnected)node.scrollTop=top;});if(saved.focus?.isConnected)saved.focus.focus({preventScroll:true});returnPosition.current=null;});}
 useImperativeHandle(ref,()=>({revealSource(){if(!returnPosition.current)returnPosition.current={focus:document.activeElement,scrolls:[...root.current.querySelectorAll('.chat-history,.workflow-content')].map(node=>[node,node.scrollTop])};setMode('compare');},readAnalysis(){setMode('reading');}}),[]);
 function resize(event){if(!separator.current?.hasPointerCapture(event.pointerId))return;const bounds=root.current.getBoundingClientRect();setRatio(clamp((event.clientX-bounds.left)/bounds.width*100));}
 function keyResize(event){if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();setRatio(value=>event.key==='Home'?24:event.key==='End'?60:clamp(value+(event.key==='ArrowLeft'?-2:2)));}
 return <div ref={root} className="reader-workspace" data-view={mode} data-media-collapsed={mediaCollapsed} style={{'--source-share':ratio+'%'}}>
  <div className="reader-toolbar" role="group" aria-label="阅读布局">
   <div><button className="select" aria-pressed={mode==='reading'} onClick={()=>setMode('reading')}>阅读分析</button><button className="select" aria-pressed={mode==='compare'} onClick={()=>setMode('compare')}>对照原文</button>{analysisTools}</div>
   {mode==='compare'&&<div><button className="select" onClick={returnToReading}>返回阅读位置</button><button className="text-action" aria-expanded={!mediaCollapsed} onClick={()=>setMediaCollapsed(value=>!value)}>{mediaCollapsed?'展开媒体':'收起媒体'}</button></div>}
  </div>
  <div className="reader-source" hidden={mode!=='compare'}>{children[0]}</div>
  <div ref={separator} className="reader-separator" hidden={mode!=='compare'} role="separator" tabIndex={mode==='compare'?0:-1} aria-label="调整原文与分析宽度" aria-orientation="vertical" aria-valuemin={24} aria-valuemax={60} aria-valuenow={Math.round(ratio)} onKeyDown={keyResize} onPointerDown={event=>{if(event.button!==0)return;event.preventDefault();event.currentTarget.setPointerCapture(event.pointerId);}} onPointerMove={resize} onPointerUp={event=>{if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);}}><span/></div>
  <div className="reader-analysis">{children[1]}</div>
 </div>;
});
