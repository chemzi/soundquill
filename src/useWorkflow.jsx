import {useEffect,useRef,useState} from 'react';
import {createWorkflowClient} from './workflow-client.js';

export function useAnalysisDestination(request){
 const [destination,setDestination]=useState(null);
 useEffect(()=>{let alive=true;const load=()=>request('/api/settings/analysis').then(value=>{if(alive)setDestination(value);}).catch(()=>{if(alive)setDestination(null);});
  load();window.addEventListener('soundquill-api-configured',load);return()=>{alive=false;window.removeEventListener('soundquill-api-configured',load);};},[request]);
 return destination;
}
export default function useWorkflow(job,request,authorizedFetch){
 const client=useRef(null),[value,setValue]=useState({progress:null,workflow:null,corrections:null,error:''});
 useEffect(()=>{setValue({progress:null,workflow:null,corrections:null,error:''});if(!job)return;
  const current=createWorkflowClient({job,request,authorizedFetch,onChange:setValue});client.current=current;current.start();
  return()=>{current.dispose();if(client.current===current)client.current=null;};},[job?.id,job?.asr_attempt_id,request,authorizedFetch]);
 useEffect(()=>{client.current?.updateJob(job);},[job]);
 return {...value,arm:(configuration,options)=>client.current.arm(configuration,options),cancel:()=>client.current.cancel(),
  decide:(id,decision)=>client.current.decide(id,decision),refresh:()=>client.current.start()};
}
