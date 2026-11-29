import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {bilingual,t} from '../src/i18n/index.js';
import {fitKnowledgeTransform,layoutKnowledgeGraph,recenterKnowledgeTransform,zoomKnowledgeTransform} from '../src/knowledge-model.js';

const tree=(count,deep=false)=>({nodes:Array.from({length:count},(_,index)=>({id:`n${index}`,parentId:index?deep?`n${index-1}`:'n0':null,title:`公开主题${index}`,points:[{id:'point-1',number:1}]})),relations:[]});
test('default full layouts include every saved node and fit 200-node wide/deep structures inside real bounds',()=>{
 for(const graph of [tree(5),tree(200),tree(200,true)]){
  const before=structuredClone(graph),layout=layoutKnowledgeGraph(graph);assert.equal(layout.nodes.length,graph.nodes.length);assert.equal(layout.truncated,false);assert.deepEqual(graph,before);
  for(const viewport of [{width:340,height:220},{width:480,height:500}]){
   const transform=fitKnowledgeTransform(layout,viewport);assert.ok(transform.scale>0&&transform.scale<=1);
   for(const node of layout.nodes){const left=transform.x+node.x*transform.scale,top=transform.y+node.y*transform.scale,right=left+node.width*transform.scale,bottom=top+node.height*transform.scale;assert.ok(left>=23.99&&top>=23.99&&right<=viewport.width-23.99&&bottom<=viewport.height-23.99);}
   if(graph.nodes.length===200)assert.ok(transform.scale<.25);
  }
 }
});
test('branch folding counts every hidden descendant and leaves the complete graph recoverable',()=>{
 const graph=tree(200,true),folded=layoutKnowledgeGraph(graph,{collapsed:['n1']});
 assert.equal(folded.nodes.length,2);assert.equal(folded.collapsedCount,198);assert.equal(folded.nodes[1].hiddenCount,198);
 assert.equal(layoutKnowledgeGraph(graph,{collapsed:[]}).nodes.length,200);
});
test('manual resize preserves the viewed world center and repeated zoom preserves the chosen anchor below 25%',()=>{
 const before={width:340,height:220},after={width:620,height:500},initial={x:-400,y:75,scale:.013};
 const shifted=recenterKnowledgeTransform(initial,before,after);
 assert.equal((before.width/2-initial.x)/initial.scale,(after.width/2-shifted.x)/shifted.scale);
 assert.equal((before.height/2-initial.y)/initial.scale,(after.height/2-shifted.y)/shifted.scale);
 const origin={x:140,y:80};let current=initial;const world={x:(origin.x-current.x)/current.scale,y:(origin.y-current.y)/current.scale};
 for(const requested of [.001,.1,1,2,.0001,.03]){current=zoomKnowledgeTransform(current,requested,origin);assert.ok(current.scale>=.0001&&current.scale<=2);assert.ok(Math.abs((origin.x-current.x)/current.scale-world.x)<1e-6);assert.ok(Math.abs((origin.y-current.y)/current.scale-world.y)<1e-6);}
});

test('pane pointer cancellation/lost capture prevent late resizing and keyboard resizing respects reading width',async()=>{
 const source=(await readFile(new URL('../src/KnowledgePane.js',import.meta.url),'utf8')).replace(/^import[^\n]*\n/gm,'').replace(/export default function /g,'function ').replace(/export function /g,'function ').replace(/export const /g,'const ');
 const slots=[],effects=[];let cursor=0,measure;
 const useRef=initial=>{const index=cursor++;return slots[index]??=( {current:initial} );};
 const useState=initial=>{const index=cursor++;if(!(index in slots))slots[index]=initial;return [slots[index],value=>{slots[index]=typeof value==='function'?value(slots[index]):value;}];};
 const React={createElement:(type,props,...children)=>({type,props:{...props,children}})};
 const dependencies={React,b:bilingual,t,createContext:()=>({Provider:'provider'}),useCallback:value=>value,useContext:()=>null,useEffect:effect=>effects.push(effect),useMemo:factory=>factory(),useRef,useState,createPortal:value=>value,ResizeObserver:class{constructor(callback){measure=callback;}observe(){}disconnect(){}}};
 const Component=Function(...Object.keys(dependencies),source+';return KnowledgePane;')(...Object.values(dependencies));
 const render=()=>{cursor=0;return Component({activeKey:'saved-answer',onActivate(){},children:null});};
 const all=value=>!value||typeof value!=='object'?[]:Array.isArray(value)?value.flatMap(all):[value,...all(value.props?.children)];
 let view=render();view.props.value.mount('saved-answer');view=render();const layout=all(view).find(node=>node.props?.className==='knowledge-layout');layout.props.ref.current={clientWidth:1000,clientHeight:500,getBoundingClientRect:()=>({right:1000})};effects.shift()();view=render();
 const separator=()=>all(render()).find(node=>node.props?.className==='knowledge-pane-separator');let captured=false;
 let handleFocused=false;const target={focus(options){handleFocused=options.preventScroll;},setPointerCapture(){captured=true;},hasPointerCapture:()=>captured,releasePointerCapture(){captured=false;}};
 const event={button:0,pointerId:1,currentTarget:target,clientX:500,preventDefault(){}};
 separator().props.onPointerDown(event);assert.equal(handleFocused,true);separator().props.onPointerMove(event);assert.equal(separator().props['aria-valuenow'],500);
 separator().props.onPointerCancel(event);assert.equal(captured,false);separator().props.onPointerMove({...event,clientX:380});assert.equal(separator().props['aria-valuenow'],500);
 separator().props.onPointerDown(event);separator().props.onLostPointerCapture();separator().props.onPointerMove({...event,clientX:380});assert.equal(separator().props['aria-valuenow'],500);
 separator().props.onKeyDown({key:'Home',preventDefault(){}});assert.equal(separator().props['aria-valuenow'],340);
 separator().props.onKeyDown({key:'End',preventDefault(){}});assert.equal(separator().props['aria-valuenow'],568);
 // The same owner can reveal its point without having focus pulled back to the drawer trigger.
 Object.assign(layout.props.ref.current,{clientWidth:740,clientHeight:300});measure();view=render();
 const narrowLayout=()=>all(render()).find(node=>node.props?.className==='knowledge-layout');
 const entry=all(view).find(node=>node.props?.className==='knowledge-panel-entry').props.children[0];let returnedFocus=0;entry.props.ref.current={focus(){returnedFocus++;}};
 entry.props.onClick();assert.equal(narrowLayout().props['data-pane-open'],true);
 render().props.value.revealReading();assert.equal(narrowLayout().props['data-pane-open'],false);assert.equal(returnedFocus,0);
 entry.props.onClick();let prevented=false,stopped=false;
 narrowLayout().props.onKeyDownCapture({key:'Escape',preventDefault(){prevented=true;},stopPropagation(){stopped=true;}});
 assert.equal(narrowLayout().props['data-pane-open'],false);assert.equal(returnedFocus,1);assert.equal(prevented,true);assert.equal(stopped,true);
});
