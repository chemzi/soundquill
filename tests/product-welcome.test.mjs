import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {transformWithOxc} from 'vite';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {hasReadProductIntro,markProductIntroRead,PRODUCT_INTRO_VERSION,PRODUCT_INTRO_STORAGE_KEY} from '../src/product-welcome-state.js';
import {bilingual,t} from '../src/i18n/index.js';

const source=await readFile(new URL('../src/ProductWelcome.jsx',import.meta.url),'utf8');
const code=(await transformWithOxc(source.replace(/^import[^\n]*\n/gm,'').replace(/^export \{[^\n]*\n/gm,''),'ProductWelcome.jsx',{jsx:{runtime:'classic'}})).code.replace(/export default function /g,'function ').replace(/export function /g,'function ');
function components(mark=()=>{}){return Function('React','useRef','useEffect','markProductIntroRead','PRODUCT_INTRO_VERSION','l','t',code+';return {ProductWelcome,ProductTerms};')(React,React.useRef,React.useEffect,mark,PRODUCT_INTRO_VERSION,bilingual,t);}
test('introduction read state is versioned and writes only one local read flag',()=>{
 const data=new Map(),writes=[],storage={getItem:key=>data.get(key),setItem:(key,value)=>{writes.push([key,value]);data.set(key,value);}};
 assert.equal(hasReadProductIntro(storage),false);data.set(PRODUCT_INTRO_STORAGE_KEY,'old-version');assert.equal(hasReadProductIntro(storage),false);
 assert.equal(markProductIntroRead(storage),true);assert.equal(hasReadProductIntro(storage),true);assert.deepEqual(writes,[[PRODUCT_INTRO_STORAGE_KEY,PRODUCT_INTRO_VERSION]]);
 assert.equal([...data.keys()].some(key=>/consent|upload|destination|key|token/.test(key)),false);
});
test('denied local storage does not block use or masquerade as a read introduction',()=>{
 const storage={getItem(){throw Error('denied');},setItem(){throw Error('denied');}};
 assert.equal(hasReadProductIntro(storage),false);assert.equal(markProductIntroRead(storage),false);assert.equal(hasReadProductIntro(null),false);assert.equal(markProductIntroRead(null),false);
});
test('only Start records read state; dismiss and later help do not grant authorization',()=>{
 let reads=0,closed=0;const {ProductWelcome,ProductTerms}=components(()=>{reads++;return false;}),close=()=>{closed++;};
 const tree=ProductWelcome({onClose:close}),buttons=React.Children.toArray(tree.props.actions.props.children);
 buttons[0].props.onClick();assert.equal(reads,0);assert.equal(closed,1);
 buttons[1].props.onClick();assert.equal(reads,1);assert.equal(closed,2);
 const help=ProductTerms({onClose:close});help.props.actions.props.onClick();assert.equal(reads,1);assert.equal(closed,3);
 const html=renderToStaticMarkup(React.createElement(ProductWelcome,{onClose:close}));assert.match(html,/只记录本版介绍已读/);assert.doesNotMatch(html,/<input|checked|allow_text_upload/);
 const helpHtml=renderToStaticMarkup(React.createElement(ProductTerms,{onClose:close}));assert.match(helpHtml,/使用说明与服务提示/);assert.match(helpHtml,/取消同意后停止新分析/);assert.doesNotMatch(helpHtml,/法律审查通过|免责/);
});
