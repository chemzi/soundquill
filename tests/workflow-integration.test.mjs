import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {writeFile} from 'node:fs/promises';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import WorkflowContent,{CorrectionParts} from '../src/WorkflowContent.js';
import CitationButton from '../src/CitationButton.js';
import {bootstrapLocalSession} from '../src/session-bootstrap.js';
import {createWorkflowClient,acceptWorkflowEvent,reduceWorkflowEvent,sourceSegments,phaseResult,phasePartial,workflowIntent,correctionView} from '../src/workflow-client.js';
const job={id:'synthetic',state:'running',asr_attempt_id:'a'};
const doc={armed:true,job_id:job.id,workflow_id:'w',attempt_id:'a',phases:{opening:{generation_id:'o',state:'running',draft:{text:'prefix',call_index:1}},full:{state:'pending',reserved:false}}};

test('failed automatic analysis shows only source-bound verified fragments and never a full conclusion',()=>{
 const partial={complete:false,analysis_scope:'full',source_revision:'r',generation_id:'f',attempt_id:'a',completed_source_chunks:1,total_source_chunks:3,
  verified_reports:[{points:[{claim:'首块已核对 <script>bad</script>',citations:[{segment_id:'seg000001',start:0,end:2,quote:'合成事实。'}]}],uncertainty:'仍需人工判断'}],draft:{text:'unverified-second-request'}};
 const entry={generation_id:'f',input_revision:'r',state:'failed',reserved:true,result:null,draft:null,partial_result:partial};
 const workflow={...doc,state:'completed_with_failure',phases:{opening:{state:'skipped'},full:entry}};
 const html=renderToStaticMarkup(React.createElement(WorkflowContent,{job,workflow,seek(){}}));
 assert.equal(phaseResult(job,workflow,'full'),null);assert.equal(phasePartial(job,workflow,'full'),partial);
 assert.match(html,/全文分析尚未完成 · 已保留 1\/3 块/);assert.match(html,/data-scope="partial"/);assert.match(html,/部分内容/);
 assert.match(html,/首块已核对/);assert.match(html,/合成事实/);assert.match(html,/仍需人工判断/);
 assert.ok(!html.includes('<script>')&&!html.includes('unverified-second-request'));
 for(const changed of [{generation_id:'old'},{source_revision:'old'},{attempt_id:'old'},{analysis_scope:'opening'},{complete:true},{completed_source_chunks:2}]){
  const stale={...workflow,phases:{...workflow.phases,full:{...entry,partial_result:{...partial,...changed}}}};
  assert.equal(phasePartial(job,stale,'full'),null);
  assert.ok(!renderToStaticMarkup(React.createElement(WorkflowContent,{job,workflow:stale,seek(){}})).includes('首块已核对'));
 }
 for(const state of ['cancelled','interrupted','running'])assert.ok(phasePartial(job,{...workflow,phases:{...workflow.phases,full:{...entry,state}}},'full'));
 assert.equal(phasePartial({...job,asr_attempt_id:'another'},workflow,'full'),null);
 assert.equal(phasePartial(job,{...workflow,state:'superseded'},'full'),null);
 assert.equal(phasePartial(job,{...workflow,phases:{...workflow.phases,full:{...entry,state:'completed'}}},'full'),null);
});
test('source revisions replace snapshots, use backend identity and reject unstable or other-attempt text',()=>{
 const p={job_id:job.id,attempt_id:'a',stable:true,revision:'r1',segments:[{text:'甲',start:0,end:1}],stable_char_count:1000};
 assert.equal(sourceSegments(job,p).length,1);assert.equal(sourceSegments(job,{...p,revision:'r2',segments:[]}).length,0);
 assert.deepEqual(sourceSegments(job,{...p,attempt_id:'old'}),[]);assert.deepEqual(sourceSegments(job,{...p,stable:false}),[]);
});
test('event identity and full priority reject late opening generations and duplicate sequences',()=>{
 const e={job_id:job.id,workflow_id:'w',attempt_id:'a',phase:'opening',generation_id:'o',seq:2,type:'analysis_delta',text:'fragment',provisional:true,validated:false,format:'json-draft'};
 assert.ok(acceptWorkflowEvent(job,doc,e,1));for(const change of [{workflow_id:'old'},{attempt_id:'old'},{generation_id:'old'},{job_id:'other'},{seq:1}])assert.equal(acceptWorkflowEvent(job,doc,{...e,...change},1),false);
 assert.equal(acceptWorkflowEvent(job,{...doc,phases:{...doc.phases,full:{reserved:true}}},e,1),false);
 assert.equal(reduceWorkflowEvent(doc,e).phases.opening.draft.text,'prefix','replay cannot append to a saved snapshot twice');
 assert.equal(reduceWorkflowEvent(doc,{type:'full_priority'}).phases.opening.result,null);
 assert.equal(reduceWorkflowEvent(doc,{type:'workflow_stopped'}).phases.opening.draft,null);
});
test('an incomplete saved result is not a formal conclusion; draft HTML stays inert and consent is required',()=>{
 const completed={...doc,phases:{opening:{state:'completed',generation_id:'o',result:null},full:{state:'pending'}}};
 assert.equal(phaseResult(job,completed,'opening'),null);
 const draft={...doc,phases:{...doc.phases,opening:{...doc.phases.opening,scope:'opening',attempt_id:'a',input_revision:'r',draft:{text:'<script>bad</script>',validated:false,format:'json-draft'}}}};
 const html=renderToStaticMarkup(React.createElement(WorkflowContent,{job,workflow:draft,seek(){}}));assert.match(html,/尚未核对来源/);assert.ok(!html.includes('<script>'));
 assert.throws(()=>workflowIntent(job,{configured:true,text_upload_approved:false},{requestId:'r'}),/同意/);
 assert.equal(workflowIntent(job,{configured:true,text_upload_approved:true,destination_fingerprint:'f'},{requestId:'r'}).correction_enabled,false);
 assert.equal(correctionView(job,doc,{original_immutable:true,source_digest:'foreign'}),null);
});
test('source-bound correction parts render blue originals as text, unrelated revisions stay raw',()=>{
 const segment={segment_id:'s',text:'🧪罗马生态。'},view=[{segment_id:'s',original_text:segment.text,parts:[{type:'text',text:'🧪'},{type:'correction',text:'罗马生菜',original:'罗马生态',reason:'<img onerror=x>'},{type:'text',text:'。'}]}];
 const html=renderToStaticMarkup(React.createElement(CorrectionParts,{segment,view}));assert.match(html,/correction-original.*［原文：罗马生态］/);assert.match(html,/🧪/);assert.ok(!html.includes('<img'));
 assert.equal(renderToStaticMarkup(React.createElement(CorrectionParts,{segment:{...segment,text:'新版'},view})),'新版');
});
test('untimed text citations never display invented playback times',()=>{
 const html=renderToStaticMarkup(React.createElement(CitationButton,{citation:{segment_id:'seg000001',start:null,end:null,quote:'原文'},seek(){}}));
 assert.match(html,/原文片段/);assert.ok(!html.includes('0:00'));
});
test('text-only API bootstrap does not need ASR, but retains the local handshake',async()=>{
 let posts=0;const capability=await bootstrapLocalSession(async()=>({ready:false,version:'synthetic'}),async options=>{posts++;assert.equal(options.headers['X-SoundQuill-Bootstrap'],'1');return new Response(JSON.stringify({capability:'synthetic-capability'}));});
 assert.equal(capability,'synthetic-capability');assert.equal(posts,1);
 await assert.rejects(()=>bootstrapLocalSession(async()=>{throw Error('wrong desktop instance');},async()=>{throw Error('must not post');}),/wrong desktop/);
 await assert.rejects(()=>bootstrapLocalSession(async()=>({ready:false}),async()=>new Response('{}',{status:403})),/本地会话/);
});
test('a closed event stream without a saved completed result never becomes completed',async()=>{
 const current={...job,state:'completed'},document={...doc,phases:{opening:{state:'skipped'},full:{state:'running',reserved:true,generation_id:'f',result:null,draft:null}}};
 const request=async path=>structuredClone(path.endsWith('transcript-progress')?{job_id:job.id,attempt_id:'a',stable:true,revision:'r',segments:[]}:document);
 const authorizedFetch=async()=>new Response(JSON.stringify({job_id:job.id,workflow_id:'w',attempt_id:'a',phase:'full',generation_id:'f',seq:1,type:'analysis_delta',text:'{"points":',provisional:true,validated:false,format:'json-draft'})+'\n');
 const client=createWorkflowClient({job:current,request,authorizedFetch,pollMs:20000});
 try{await client.start();await new Promise(resolve=>setTimeout(resolve,20));assert.equal(client.read().workflow.phases.full.state,'running');assert.equal(phaseResult(current,client.read().workflow,'full'),null);}finally{client.dispose();}
});

test('real workflow HTTP routes + frontend client: 999→1000→opening→full→reversible correction and cancel',async()=>{
 assert.ok(process.env.SOUNDQUILL_TEST_PYTHON,'set the existing Python runtime; no dependency install');
 const child=spawn(process.env.SOUNDQUILL_TEST_PYTHON,['-B','tests/workflow-http-fixture.py'],{cwd:process.cwd(),stdio:['pipe','pipe','pipe'],windowsHide:true});
 const lines=createInterface({input:child.stdout});let stderr='',client,second,beforeSend;child.stderr.on('data',b=>{stderr+=b;});
 try{
  const address=await Promise.race([new Promise((resolve,reject)=>{lines.once('line',line=>{try{resolve(JSON.parse(line).url);}catch(error){reject(error);}});child.once('error',reject);child.once('exit',code=>reject(Error(`fixture exit ${code}: ${stderr}`)));}),new Promise((_,reject)=>setTimeout(()=>reject(Error('fixture startup timeout')),8000).unref())]);
  const fetcher=(path,options={})=>fetch(address+path,{...options,headers:{...options.headers,'X-SoundQuill-Session':'synthetic-test-capability'}});
  const request=async(path,options={})=>{const r=await fetcher(path,options),body=await r.json();if(!r.ok)throw Error(body.detail);return body;};
  const qa=(id,step)=>request(`/__qa/${id}/${step}`,{method:'POST'});
  const wait=async(predicate)=>{const deadline=Date.now()+5000;while(Date.now()<deadline){if(await predicate())return;await new Promise(r=>setTimeout(r,20));}throw Error('synthetic state timeout: '+JSON.stringify({phases:client?.read()?.workflow?.phases,fixture:await request('/__qa/evidence')}));};
  const current=await qa('integration','create');const config=await request('/api/settings/analysis');client=createWorkflowClient({job:current,request,authorizedFetch:fetcher,pollMs:25});
  await client.refresh();assert.equal(client.read().progress.stable_char_count,999);
  await Promise.all([client.arm(config,{correction:true}),client.arm(config,{correction:true})]);assert.deepEqual((await request('/__qa/evidence')).calls,[]);
  await qa('integration','1000');await wait(async()=>{await client.refresh();return client.read().workflow.phases.opening.draft;});
  assert.equal(phaseResult(current,client.read().workflow,'opening'),null);assert.match(renderToStaticMarkup(React.createElement(WorkflowContent,{job:current,workflow:client.read().workflow,seek(){}})),/尚未核对来源/);
  await wait(async()=>{await client.refresh();return client.read().workflow.phases.opening.stage;});
  assert.match(renderToStaticMarkup(React.createElement(WorkflowContent,{job:current,workflow:client.read().workflow,seek(){}})),/本阶段/);
  await qa('integration','release-opening');await wait(async()=>{await client.refresh();return phaseResult(current,client.read().workflow,'opening');});
  assert.equal(phaseResult(current,client.read().workflow,'opening').provisional_scope,true);
  await qa('integration','complete');client.updateJob({...current,state:'completed'});await wait(async()=>{await client.refresh();return client.read().workflow.phases.full.reserved;});assert.equal(phaseResult(current,client.read().workflow,'opening').provisional_scope,true);
  await qa('integration','release-full');await wait(async()=>{await client.refresh();return client.read().corrections?.proposals.length;});
  assert.match(phaseResult(current,client.read().workflow,'full').points[0].claim,/全文已修正/);
  const corrections=client.read().corrections,p=corrections.proposals[0];assert.equal(p.start_char,1);assert.equal(p.status,'suggested');assert.ok(p.needs_review);assert.equal(corrections.view[1].display_text,'🧪罗马生态适合沙拉。');
  await client.decide(p.proposal_id,'accepted');assert.equal(client.read().corrections.view[1].display_text,'🧪罗马生菜适合沙拉。');
  const markup=renderToStaticMarkup(React.createElement(CorrectionParts,{segment:{segment_id:'seg000002',text:'🧪罗马生态适合沙拉。'},view:client.read().corrections.view}));assert.match(markup,/correction-original/);assert.match(markup,/［原文：罗马生态］/);
  await client.decide(p.proposal_id,'rejected');assert.equal(client.read().corrections.view[1].display_text,'🧪罗马生态适合沙拉。');
  const proof=await request('/__qa/evidence');assert.deepEqual(proof.calls,['opening','full','correction']);assert.equal(proof.arm_posts,1);assert.equal(proof.real_provider_requests,0);assert.equal(proof.real_asr,false);assert.match(proof.originals.integration.text,/罗马生态/);
  assert.ok(!proof.originals.integration.text.includes('罗马生菜'));
  client.dispose();
  // Before-send cancellation: below the admission threshold, so no provider call can exist.
  const beforeSendJob=await qa('cancel-before-send','create');beforeSend=createWorkflowClient({job:beforeSendJob,request,authorizedFetch:fetcher,pollMs:25});
  await beforeSend.arm(config);await beforeSend.cancel();await qa('cancel-before-send','1000');await qa('cancel-before-send','complete');await beforeSend.refresh();
  assert.equal(beforeSend.read().workflow.state,'cancelled');assert.equal(beforeSend.read().workflow.phases.full.reserved,false);
  assert.deepEqual((await request('/__qa/evidence')).calls,['opening','full','correction']);beforeSend.dispose();
  const cancelJob=await qa('cancel-case','create');second=createWorkflowClient({job:cancelJob,request,authorizedFetch:fetcher,pollMs:25});await second.arm(config);await qa('cancel-case','1000');
  await wait(async()=>{await second.refresh();return second.read().workflow.phases.opening.state==='running'&&(await request('/__qa/evidence')).calls.length===4;});await second.cancel();await qa('cancel-case','complete');await qa('cancel-case','release-opening');
  await second.refresh();assert.equal(second.read().workflow.state,'cancelled');assert.equal(second.read().workflow.phases.full.reserved,false);assert.deepEqual((await request('/__qa/evidence')).calls,['opening','full','correction','opening']);
  if(process.env.SOUNDQUILL_TEST_EVIDENCE)await writeFile(process.env.SOUNDQUILL_TEST_EVIDENCE,JSON.stringify({browserUsed:false,headlessUsed:false,realProviderRequests:0,realASR:false,normalPhases:proof.calls,normalArmPosts:proof.arm_posts,unicodeCorrectionOffset:p.start_char,originalUnchanged:true,acceptedAndReverted:true,cancelPreventsFull:true,beforeSendCancelMakesNoProviderCall:true,inFlightCancelConfirmedProviderEntry:true,actualStageEventsRead:true,syntheticHttpFixture:true},null,2));
 }finally{
  client?.dispose();second?.dispose();beforeSend?.dispose();child.stdin.end('\n');lines.close();
  if(child.exitCode===null)await Promise.race([new Promise(resolve=>child.once('exit',resolve)),new Promise((_,reject)=>setTimeout(()=>reject(Error('synthetic fixture did not stop')),7000).unref())]);
  assert.equal(child.exitCode,0,stderr);
 }
});
