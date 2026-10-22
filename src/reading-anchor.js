// Reading positions belong to a saved content unit, not a document pixel offset.
const clamp=value=>Math.max(0,Math.min(1,value));
function context(root){
 const scroller=root?.closest('.chat-history,.workflow-content');
 if(!scroller)return null;
 const box=scroller.getBoundingClientRect(),bar=root.querySelector('.reading-depth')?.getBoundingClientRect();
 const top=Math.max(box.top,bar?.bottom??box.top);
 return {scroller,top,height:Math.max(1,box.bottom-top)};
}
export function captureReadingAnchor(root,pointId,fallback){
 const view=context(root);if(!view)return {key:fallback,fraction:0};
 const candidates=Array.from(root.querySelectorAll('[data-reading-anchor]'))
  .filter(el=>el.dataset.readingPoint===pointId).map(el=>({el,box:el.getBoundingClientRect()}));
 const visible=candidates.filter(({box})=>box.bottom>view.top&&box.top<view.top+view.height);
 const current=visible.findLast(({box})=>box.top<=view.top)||visible[0];
 if(!current)return {key:fallback,fraction:0};
 const {el,box}=current;
 return {key:el.dataset.readingAnchor,fraction:clamp((view.top-box.top)/Math.max(1,box.height))};
}
export function restoreReadingAnchor(root,anchor,fallback){
 const view=context(root);if(!view)return;
 const targets=Array.from(root.querySelectorAll('[data-reading-anchor]'));
 const target=targets.find(el=>el.dataset.readingAnchor===anchor?.key)||targets.find(el=>el.dataset.readingAnchor===fallback);
 if(!target)return;
 const same=target.dataset.readingAnchor===anchor?.key,box=target.getBoundingClientRect();
 // Recompute after layout; relative progress applies only to the same content unit.
 const fraction=same?anchor.fraction:0;
 view.scroller.scrollTop+=box.top+fraction*box.height-view.top;
}
