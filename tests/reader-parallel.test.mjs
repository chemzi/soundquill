import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import * as SQData from '../src/reader/reader-data.js';

const unit={id:'u',topicId:'topic-u',speakerId:null,sentences:[{id:'s1',text:'仅在条件满足时适用。'}]};
const source={revision:'rev',units:[unit]};
const value={schema:'reader-v1',sourceRevision:'rev',sourceId:'u',inputBasis:'source-v1',speakerId:null,conditionIds:['s1'],text:'仅在条件满足时适用。'};
const state={status:'ready',batchId:'batch',sourceRevision:'rev',scope:'u',value};

test('independent concise is valid before skeleton; legacy concise still requires skeleton',()=>{
 assert(SQData.validateReaderTask(state,'concise',source,unit,null,true));
 assert.equal(SQData.validateReaderTask(state,'concise',source,unit,null),false);
 for(const patch of [{sourceRevision:'old'},{conditionIds:['foreign']},{speakerId:'invented'},{inputBasis:'unknown'}]){
  assert.equal(SQData.validateReaderTask({...state,value:{...value,...patch}},'concise',source,unit,null,true),false);
 }
});

// Run the actual bridge receive function, with only rendering effects stubbed.
// This proves delivery to its pending/apply path, not a browser motion test.
const bridge=readFileSync(new URL('../src/reader/production-bridge.js',import.meta.url),'utf8');
const receive=bridge.slice(bridge.indexOf('function receiveAnalysis('),bridge.indexOf("window.addEventListener('message'"));
test('actual bridge queues concise with outline pending or failed, without accepting foreign envelopes',()=>{
 for(const [pipelineVersion,outlineStatus] of ['source-dag-v1','source-dag-v2'].flatMap(version=>['queued','invalid'].map(status=>[version,status]))){
  const sandbox={SQData,data:{source},sourceUnits:[unit],sourceBatch:null,lastSequence:-1,documentState:null,pendingTasks:new Map(),appliedTasks:new Map(),applyPending:()=>{},availability:()=>{}};
  vm.createContext(sandbox);vm.runInContext(receive,sandbox);
  const doc={schema:'reader-v1',sourceRevision:'rev',batchId:'batch',seq:1,pipelineVersion,tasks:{'u/outline':{status:outlineStatus},'u/concise':state}};
  sandbox.receiveAnalysis(doc);
  assert.equal(sandbox.pendingTasks.get('u/concise'),state);
  sandbox.pendingTasks.clear();sandbox.receiveAnalysis({...doc,seq:2,tasks:{'u/concise':{...state,batchId:'old'}}});
  assert.equal(sandbox.pendingTasks.size,0);
  sandbox.receiveAnalysis({...doc,seq:3,tasks:{'u/concise':{...state,scope:'foreign'}}});
  assert.equal(sandbox.pendingTasks.size,0);
 }
});
