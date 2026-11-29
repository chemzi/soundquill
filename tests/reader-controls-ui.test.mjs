import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {transformWithOxc} from 'vite';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {loadedLimits,settingsLimits,recommendedLimits,resourceFields} from '../src/analysis-settings-limits.js';
import {saveAnalysisSettings,settingsMessages,externalStatusMessage} from '../src/api-settings-state.js';
import {roleQuestion} from '../src/analysis-actions.js';
import {bindAnalysisConsent} from '../src/analysis-consent.js';
import {phaseFailure,workflowStates} from '../src/workflow-failure.js';
import {CitationDiagnostics} from '../src/WorkflowContent.js';
import UnderstandingView from '../src/UnderstandingView.js';
import SummaryLengthControl from '../src/SummaryLengthControl.js';
import {phaseResult} from '../src/workflow-client.js';
import {workflowKnowledgeKey} from '../src/KnowledgePane.js';
import {sourceLocatorLabel,sourceReferenceText} from '../src/source-reference-labels.js';
import {bilingual,t,tList} from '../src/i18n/index.js';

async function compile(file){
 const source=await readFile(new URL('../src/'+file,import.meta.url),'utf8');
 return (await transformWithOxc(source.replace(/^import[^\n]*\n/gm,''),file,{jsx:{runtime:'classic'}})).code.replace(/export default function /g,'function ').replace(/export function /g,'function ');
}
const apiCode=await compile('ApiSettings.jsx'),workflowCode=await compile('WorkflowPanel.jsx'),analysisCode=await compile('AnalysisPanel.jsx'),diagnosticCode=await compile('WorkflowContent.js');
const fakeWindow={addEventListener(){},removeEventListener(){},dispatchEvent(){}};
const empty=()=>null;
function harness(code,name,dependencies,props){
 const slots=[],effects=[];let cursor=0;
 const useState=initial=>{const index=cursor++;if(!(index in slots))slots[index]=typeof initial==='function'?initial():initial;return [slots[index],value=>{slots[index]=typeof value==='function'?value(slots[index]):value;}];};
 const useRef=initial=>{const index=cursor++;if(!(index in slots))slots[index]={current:initial};return slots[index];};
 const useEffect=(effect,deps)=>{const index=cursor++,before=slots[index];if(!before||!deps||deps.some((value,i)=>!Object.is(value,before.deps?.[i]))){slots[index]={deps};effects.push(effect);}};
 const mockReact={createElement:(type,attributes,...children)=>({type,props:{...attributes,children}}),Fragment:Symbol('fragment'),useLayoutEffect:useEffect};
 const deps={React:mockReact,useState,useRef,useEffect,useMemo:factory=>factory(),useLayoutEffect:useEffect,window:fakeWindow,KnowledgePane:empty,workflowKnowledgeKey,phaseResult,externalStatusMessage,SourceReferenceText:({text})=>sourceReferenceText(text),useSourceLocatorLabel:()=>sourceLocatorLabel,useKnowledgePane:()=>null,b:bilingual,bilingual,t,tList,...dependencies};
 const Component=Function(...Object.keys(deps),code+`;return ${name};`)(...Object.values(deps));
 const render=()=>{cursor=0;return Component(props);};
 function all(value){if(Array.isArray(value))return value.flatMap(all);if(!value||typeof value!=='object')return [];return [value,...all(value.props?.children)];}
 function text(value){if(Array.isArray(value))return value.map(text).join('');if(value&&typeof value==='object')return text(value.props?.children);return typeof value==='string'||typeof value==='number'?String(value):'';}
 return {render,all,text,async mount(){render();for(const effect of effects.splice(0))effect();await new Promise(resolve=>setImmediate(resolve));return render();},async settle(){for(let i=0;i<6;i++){render();if(!effects.length)break;for(const effect of effects.splice(0))effect();await new Promise(resolve=>setImmediate(resolve));}return render();}};
}
const apiDependencies={Icon:empty,saveAnalysisSettings,settingsMessages,resourceFields,loadedLimits,settingsLimits,recommendedLimits};
function apiHarness(configuration){
 const calls=[];
 const request=async(path,options)=>{calls.push({path,options});return {...configuration,configured:true,completion_url:'https://example.invalid/v1/chat/completions'};};
 return {...harness(apiCode,'ApiSettings',apiDependencies,{request}),calls};
}
test('actual settings form keeps new resources empty and saves no unedited numeric settings',async()=>{
 const h=apiHarness({resource_overrides:{},effective_limits:{input_budget_bytes:1048576},recommended_limits:{input_budget_bytes:8192},max_output_tokens:null});
 let tree=await h.mount();const input=h.all(tree).find(node=>node.props?.name==='input_budget_bytes');
 assert.equal(input.props.value,'');assert.match(input.props.placeholder,/8192/);assert.notEqual(input.props.required,true);
 await h.all(tree).find(node=>node.type==='form').props.onSubmit({preventDefault(){}});
 const posts=h.calls.filter(call=>call.options?.method==='POST');assert.equal(posts.length,1);
 const payload=JSON.parse(posts[0].options.body);for(const [name] of resourceFields)assert.equal(Object.hasOwn(payload,name),false);assert.equal(Object.hasOwn(payload,'max_output_tokens'),false);
 assert.ok(h.calls.every(call=>call.path==='/api/settings/analysis'));
});
test('actual settings edits clear only the selected legacy override, preserving untouched saved tokens',async()=>{
 const h=apiHarness({resource_overrides:{input_budget_bytes:8192},max_output_tokens:32768});let tree=await h.mount();
 assert.equal(h.all(tree).find(node=>node.props?.name==='max_output_tokens').props.value,32768);
 h.all(tree).find(node=>node.props?.name==='input_budget_bytes').props.onChange({target:{value:''}});tree=h.render();
 await h.all(tree).find(node=>node.type==='form').props.onSubmit({preventDefault(){}});
 const payload=JSON.parse(h.calls.find(call=>call.options?.method==='POST').options.body);assert.equal(payload.input_budget_bytes,null);assert.equal(Object.hasOwn(payload,'max_output_tokens'),false);assert.equal(Object.hasOwn(payload,'idle_timeout_seconds'),false);
});
test('clearing a saved output token limit is explicit and patches null without applying resource recommendations',async()=>{
 const h=apiHarness({resource_overrides:{},max_output_tokens:512});let tree=await h.mount();
 h.all(tree).find(node=>node.props?.name==='max_output_tokens').props.onChange({target:{value:''}});tree=h.render();await h.all(tree).find(node=>node.type==='form').props.onSubmit({preventDefault(){}});
 const payload=JSON.parse(h.calls.find(call=>call.options?.method==='POST').options.body);assert.equal(payload.max_output_tokens,null);for(const [name] of resourceFields)assert.equal(Object.hasOwn(payload,name),false);
});
const workflowDependencies={SummaryLengthControl,WorkflowContent:empty,currentWorkflow:()=>false,phaseStates:{},nearLatest:()=>true,workflowStates,phaseFailure};
const destination={configured:true,text_upload_approved:true,base_url:'https://example.invalid/v1',model:'synthetic',destination_fingerprint:'f'};
test('existing task uses one explicit analysis action, with correction independently off and a double-click lock',async()=>{
 let calls=0,options;let release;const pending=new Promise(resolve=>release=resolve);
 const h=harness(workflowCode,'WorkflowPanel',workflowDependencies,{job:{id:'synthetic',state:'completed'},destination,value:{workflow:{armed:false},arm:async(_destination,value)=>{calls++;options=value;await pending;},refresh:async()=>{}},seek(){}});
 const tree=h.render(),checkboxes=h.all(tree).filter(node=>node.type==='input'&&node.props.type==='checkbox');assert.equal(checkboxes.length,1);assert.equal(checkboxes[0].props.checked,false);
 const button=h.all(tree).find(node=>node.type==='button'&&h.text(node)==='开启本任务自动分析');assert.equal(button.props.disabled,false);assert.equal(calls,0);
 const first=button.props.onClick();await button.props.onClick();assert.equal(calls,1);assert.equal(options.correction,false);assert.equal(options.template,'summary');release();await first;
 const locked=harness(workflowCode,'WorkflowPanel',workflowDependencies,{job:{state:'completed'},destination:{...destination,text_upload_approved:false},value:{workflow:{armed:false}},seek(){}});assert.equal(locked.all(locked.render()).find(node=>node.type==='button'&&locked.text(node)==='开启本任务自动分析').props.disabled,true);
});
test('import choice still asks explicitly for automatic analysis and optional correction without sending',()=>{
 let enabled=false,corrected=false;
 const props={destination,enabled:false,correction:false,onEnabled:value=>{enabled=value;},onCorrection:value=>{corrected=value;}};
 const h=harness(workflowCode,'WorkflowConsent',workflowDependencies,props);let tree=h.render();assert.equal(h.all(tree).filter(node=>node.type==='input').length,1);
 h.all(tree).find(node=>node.type==='input').props.onChange({target:{checked:true}});assert.equal(enabled,true);assert.equal(corrected,false);
 props.enabled=true;tree=h.render();assert.equal(h.all(tree).filter(node=>node.type==='input').length,2);
});
const analysisDependencies={SummaryLengthControl,UnderstandingView:empty,acceptEvent:()=>true,readEvents:async()=>{},readGeneration:async()=>{},Icon:empty,StageProgress:empty,nearLatest:()=>true,analysisReadingStatus:()=>null,bindAnalysisConsent,analysisStageLabel:()=>'',roleQuestion,phaseFailure,CitationDiagnostics:empty};
test('actual analysis controls select summary first and a double click performs one bound preview and submission',async()=>{
 const calls=[],templates=['analyst','summary','review','challenge'].map(id=>({id,name:id,body:'synthetic template',version:id==='summary'?2:1,editable:false}));
 const request=async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return templates;if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/preview'))return {destination,transcript_digest:'source',analysis_plan_digest:'plan'};if(path.endsWith('/turns')&&options?.method==='POST')return {project_id:'j',session_id:'s',generation_id:'g',turn_id:'g',state:'queued'};if(path.endsWith('/turns'))return [];throw Error('unexpected synthetic path');};
 const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,{projectId:'j',request,authorizedFetch:()=>new Promise(()=>{}),seek(){}});let tree=await h.mount();
 const group=h.all(tree).find(node=>node.props?.['aria-label']==='分析角色');const buttons=h.all(group).filter(node=>node.type==='button');assert.equal(h.text(buttons[0]),'总结');assert.equal(buttons[0].props['aria-pressed'],true);
 const before=calls.length,first=buttons[0].props.onClick();await buttons[0].props.onClick();await first;
 assert.equal(calls.filter(call=>call.path.endsWith('/preview')).length,1);const submits=calls.filter(call=>call.path.endsWith('/turns')&&call.options?.method==='POST');assert.equal(submits.length,1);
 const payload=JSON.parse(submits[0].options.body);assert.equal(payload.template_id,'summary');assert.equal(payload.allow_text_upload,true);assert.equal(payload.analysis_plan_digest,'plan');assert.match(payload.question,/仅在原文明示任务或下一步时/);assert.ok(calls.length>before);
});
test('an unapproved current preview blocks the real analysis control before any generation submission',async()=>{
 const calls=[];const request=async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return [{id:'summary',name:'总结',version:2}];if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/turns'))return [];if(path.endsWith('/preview'))return {destination:{...destination,text_upload_approved:false},transcript_digest:'source',analysis_plan_digest:'plan'};throw Error('unexpected synthetic path');};
 const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,{projectId:'j',request,authorizedFetch:()=>{throw Error('no stream allowed');},seek(){}});const tree=await h.mount();const button=h.all(tree).find(node=>node.type==='button'&&h.text(node)==='总结');await button.props.onClick();
 assert.equal(calls.filter(call=>call.path.endsWith('/turns')&&call.options?.method==='POST').length,0);assert.match(h.text(h.render()),/一次性同意/);
});

test('changing summary length sends nothing until one explicit generation binds the selected level',async()=>{
 const calls=[];
 const request=async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return [{id:'summary',name:'总结',version:3,body:'synthetic summary'}];if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/preview'))return {destination,transcript_digest:'source',analysis_plan_digest:'plan-short'};if(path.endsWith('/turns')&&options?.method==='POST')return {project_id:'j',session_id:'s',generation_id:'g',turn_id:'g',state:'queued'};if(path.endsWith('/turns'))return [];throw Error('unexpected path');};
 const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,{projectId:'j',request,authorizedFetch:()=>new Promise(()=>{}),seek(){}});
 let tree=await h.mount();const before=calls.length,control=h.all(tree).find(node=>node.type===SummaryLengthControl);assert.equal(control.props.value,'medium');control.props.onChange('long');tree=h.render();h.all(tree).find(node=>node.type===SummaryLengthControl).props.onChange('short');tree=h.render();assert.equal(calls.length,before);
 const button=h.all(tree).find(node=>node.type==='button'&&h.text(node)==='总结');await button.props.onClick();
 const generated=calls.filter(call=>call.path.endsWith('/preview')||call.path.endsWith('/turns')&&call.options?.method==='POST');assert.equal(generated.length,2);
 for(const call of generated){const body=JSON.parse(call.options.body);assert.equal(body.detail_level,'short');assert.equal(Object.hasOwn(body,'max_output_tokens'),false);assert.equal(Object.hasOwn(body,'request_timeout_seconds'),false);}
});
const TurnAnswer=Function('React','UnderstandingView','CitationDiagnostics','phaseFailure','b','t',analysisCode+';return TurnAnswer;')(React,UnderstandingView,CitationDiagnostics,phaseFailure,bilingual,t);
test('manual failed raw JSON is folded and a legacy sidecar still shows unknown completion',()=>{
 const Component=TurnAnswer;
 const html=renderToStaticMarkup(React.createElement(Component,{turn:{state:'failed',local_revalidation:{result:{points:[]}},partial_result:{draft:{text:'<script>synthetic</script>'}}},seek(){}}));
 assert.match(html,/<details class="draft">/);assert.doesNotMatch(html,/<details class="draft" open/);assert.match(html,/结束证据未知，不能认定全文已完成/);assert.match(html,/&lt;script&gt;/);
});
test('diagnostic locator uses verified source time and a single-point read never submits analysis',async()=>{
 const moves=[],reads=[],report={schema_version:1,status:'partial',identity:{generation_id:'g',call_index:1,response_sha256:'answer'},response:{sha256:'answer',completion:'unknown',scope:'unknown'},source_binding:{digest:'source'},points:[{index:0,status:'failed',citations:[{index:2,status:'failed',reason:'quote_mismatch',segment_id:'seg1',start:999,source_locator:{segment_id:'seg1',start:12}}]}],omitted_point_ranges:[{start_index:3,end_index:8}],issues:[]};
 const h=harness(diagnosticCode,'CitationDiagnostics',{UnderstandingView:empty,AnalysisContent:empty,phaseResult:()=>null,phasePartial:()=>null,phaseDraft:()=>null,phaseNames:{},phaseStates:{},currentWorkflow:()=>false,countProgress:()=>null,analysisStageLabel:()=>'',phaseFailure},{report,seek:value=>moves.push(value),loadPoint:async(index,call)=>{reads.push({index,call});return {...report,points:[{index,status:'matched',claim:'合成单项',citations:[]}],omitted_point_ranges:[]};}});
 let tree=h.render();const locator=h.all(tree).find(node=>typeof node.type==='function'&&node.type.name==='LocatorButton');locator.type(locator.props).props.onClick();assert.deepEqual(moves,[12]);assert.deepEqual(reads,[]);
 h.all(tree).find(node=>node.type==='input').props.onChange({target:{value:'5'}});tree=h.render();await h.all(tree).find(node=>node.type==='button'&&h.text(node)==='读取此项诊断（不发送）').props.onClick();assert.deepEqual(reads,[{index:5,call:1}]);
});
test('a single-point diagnostic with a foreign response identity is not displayed',async()=>{
 const report={schema_version:1,status:'partial',identity:{generation_id:'original',call_index:2,response_sha256:'original-response'},response:{sha256:'original-response',completion:'unknown'},points:[],omitted_point_ranges:[{start_index:0,end_index:1}]};
 const h=harness(diagnosticCode,'CitationDiagnostics',{UnderstandingView:empty,AnalysisContent:empty,phaseResult:()=>null,phasePartial:()=>null,phaseDraft:()=>null,phaseNames:{},phaseStates:{},currentWorkflow:()=>false,countProgress:()=>null,analysisStageLabel:()=>'',phaseFailure},{report,loadPoint:async()=>({...report,identity:{...report.identity,generation_id:'foreign'},points:[{index:0,status:'matched',claim:'foreign answer'}]})});
 const button=h.all(h.render()).find(node=>node.type==='button');await button.props.onClick();assert.match(h.text(h.render()),/详细诊断暂不可用/);assert.doesNotMatch(h.text(h.render()),/foreign answer/);
});
test('manual completed content precedes closed generation details and protected output never renders',()=>{
 const report={schema_version:1,status:'complete',response:{completion:'complete',scope:'full'},counts:{points_total:1,points_matched:1},points:[]};
 const turn={state:'completed',validation_report:report,result:{points:[{claim:'合成正式结论',citations:[]}]}};
 const html=renderToStaticMarkup(React.createElement(TurnAnswer,{turn,seek(){}}));
 assert.ok(html.indexOf('合成正式结论')<html.indexOf('<details class="source-details">'));
 assert.match(html,/<details class="source-details"><summary>来源与生成详情/);assert.doesNotMatch(html,/<details class="source-details" open/);
 const protectedHtml=renderToStaticMarkup(React.createElement(TurnAnswer,{turn:{...turn,state:'failed',error_code:'credential_reflection',validation_report:{...report,points:[{status:'matched',claim:'受保护诊断',citations:[]}]},partial_result:{draft:{text:'受保护草稿'}}},seek(){}}));
 assert.doesNotMatch(protectedHtml,/合成正式结论|受保护诊断|受保护草稿/);assert.match(protectedHtml,/失败/);
});
test('diagnostic reading uses only verified locators and keeps nonformal results partial',()=>{
 const view=()=>null,report={schema_version:1,status:'partial',response:{completion:'incomplete',scope:'full'},points:[{index:0,status:'matched',claim:'合成保留观点',citations:[{status:'matched',segment_id:'model-id',start:999,quote:'已核对引文',source_locator:{segment_id:'verified-id',start:12,end:13}},{status:'matched',segment_id:'model-only',start:888,quote:'无定位引文'}]}]};
 const h=harness(diagnosticCode,'CitationDiagnostics',{UnderstandingView:view,AnalysisContent:empty,phaseFailure},{report});
 const tree=h.render(),reading=h.all(tree).find(node=>node.type===view),citations=reading.props.result.points[0].citations;
 assert.equal(reading.props.scope,'partial');assert.equal(citations[0].start,12);assert.equal(citations[0].segment_id,'verified-id');assert.equal(citations[1].start,undefined);assert.equal(citations[1].segment_id,undefined);assert.equal(citations[1].quote,'无定位引文');
 const disclosure=h.all(tree).find(node=>node.type==='details'&&node.props.className==='source-details');assert.equal(disclosure.props.open,undefined);
});

test('explicit completion is one current summary request and never starts on ordinary history read',async()=>{
 const calls=[];const props={projectId:'j',request:async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return [{id:'summary',name:'总结',version:3,body:'连贯总述及知识图'}];if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/preview'))return {destination,transcript_digest:'source',analysis_plan_digest:'p6'};if(path.endsWith('/turns')&&options?.method==='POST')return {project_id:'j',session_id:'s',generation_id:'g',turn_id:'g',state:'queued'};if(path.endsWith('/turns'))return [];throw Error('unexpected path');},authorizedFetch:()=>new Promise(()=>{}),seek(){}};
 const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,props);await h.mount();let tree=await h.settle();assert.equal(calls.filter(c=>c.options?.method==='POST').length,0);
 const group=h.all(tree).find(n=>n.props?.['aria-label']==='分析角色');const buttons=h.all(group).filter(n=>n.type==='button');assert.equal(buttons.length,1);const [button]=buttons;assert.equal(h.text(button),'总结');const first=button.props.onClick();await button.props.onClick();await first;
 assert.equal(calls.filter(c=>c.path.endsWith('/preview')).length,1);const submitted=calls.filter(c=>c.path.endsWith('/turns')&&c.options?.method==='POST');assert.equal(submitted.length,1);const body=JSON.parse(submitted[0].options.body);assert.equal(body.template_id,'summary');assert.equal(body.template_version,3);assert.equal(body.analysis_plan_digest,'p6');
});

test('a user completion intent waits for loaded session and is consumed once for the same project',async()=>{
 const calls=[],consumed=[];const props={projectId:'j',completionIntent:{projectId:'j',id:'explicit-intent'},onCompletionConsumed:id=>consumed.push(id),request:async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return [{id:'summary',name:'总结',version:3}];if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/preview'))return {destination,transcript_digest:'source',analysis_plan_digest:'p6'};if(path.endsWith('/turns')&&options?.method==='POST')return {project_id:'j',session_id:'s',generation_id:'g',turn_id:'g',state:'queued'};if(path.endsWith('/turns'))return [];throw Error('unexpected path');},authorizedFetch:()=>new Promise(()=>{}),seek(){}};
 const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,props);await h.mount();await h.settle();await h.settle();assert.deepEqual(consumed,['explicit-intent']);assert.equal(calls.filter(c=>c.path.endsWith('/turns')&&c.options?.method==='POST').length,1);
 const other=harness(analysisCode,'AnalysisPanel',analysisDependencies,{...props,projectId:'other'});const before=calls.length;await other.mount();await other.settle();assert.equal(calls.slice(before).filter(c=>c.options?.method==='POST').length,0);
});

test('unified reader navigation has no hidden legacy workspace or cross-project completion intent',async()=>{
 const source=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8'),body=/function invalidateView\(\)\{([^}]+)\}/.exec(source)?.[1];assert.ok(body);
 const epoch={current:0};Function('viewEpoch','setViewGeneration',body)(epoch,()=>{});assert.equal(epoch.current,1);
 assert.equal((source.match(/<ReaderApp /g)||[]).length,1);assert.doesNotMatch(source,/AnalysisWorkspace|readerTools|completionIntent=/);
 const calls=[],request=async(path,options)=>{calls.push({path,options});if(path==='/api/templates')return [{id:'summary',version:3}];if(path==='/api/settings/analysis')return destination;if(path.endsWith('/chat/sessions'))return [{id:'s'}];if(path.endsWith('/turns'))return [];throw Error('no generation expected');};
 for(const projectId of ['A','B']){const h=harness(analysisCode,'AnalysisPanel',analysisDependencies,{projectId,request,authorizedFetch(){throw Error('no stream expected');},seek(){}});await h.mount();await h.settle();}
 assert.equal(calls.filter(c=>c.options?.method==='POST').length,0);
});
