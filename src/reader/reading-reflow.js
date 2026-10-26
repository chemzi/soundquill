// Keep the same DOM character through a responsive reflow; rewritten layers do
// not share character offsets. A user action always cancels queued compensation.
let reflowAnchor=null,reflowLevel=null,reflowTicket=0,reflowFrame=null,reflowPending=false,reflowCaptureFrame=null;
function rememberReflowPosition(){
 if(view!=='reading'||reflowPending)return;
 reflowAnchor=captureContentAnchor($('reader'),viewport());reflowLevel=level;
}
function cancelReflow(){++reflowTicket;if(reflowFrame!==null)cancelAnimationFrame(reflowFrame);reflowFrame=null;if(reflowPending)document.body.dataset.reflowState='cancelled';reflowPending=false;}
window.addEventListener('resize',()=>{
 const anchor=reflowAnchor,savedLevel=reflowLevel,savedTopic=current;cancelReflow();
 if(!anchor||view!=='reading'||savedLevel!==level)return;
 const ticket=reflowTicket;reflowPending=true;document.body.dataset.reflowState='running';let passes=2;
 const settle=()=>{
  if(ticket!==reflowTicket)return;
  if(view!=='reading'||level!==savedLevel||current!==savedTopic){cancelReflow();return;}
  const result=restoreContentAnchor($('reader'),anchor,viewport(),scrollDelta);
  document.body.dataset.reflowAnchor=JSON.stringify({unitId:anchor.unitId,partId:anchor.partId,offset:anchor.offset,screenFraction:anchor.screenFraction,precision:result?.precision,error:result?.delta});
  if(--passes)reflowFrame=requestAnimationFrame(settle);
  else{reflowFrame=null;reflowPending=false;document.body.dataset.reflowState='idle';document.body.dataset.reflowWidth=String(window.innerWidth);rememberReadingPosition(true);}
 };
 reflowFrame=requestAnimationFrame(settle);
});
window.addEventListener('scroll',()=>{
 if(view!=='reading'||busy||reflowPending||reflowCaptureFrame!==null)return;
 reflowCaptureFrame=requestAnimationFrame(()=>{reflowCaptureFrame=null;if(!busy&&!reflowPending)rememberReflowPosition();});
},{passive:true});
for(const event of ['wheel','touchstart','pointerdown','keydown'])window.addEventListener(event,cancelReflow,{passive:true});
rememberReflowPosition();
