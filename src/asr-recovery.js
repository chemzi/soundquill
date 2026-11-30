export function recoveryMessage(value){
 if(value?.status==='user_cleared')return '安全锁已按你的确认解除。失败记录和检查点已保留。';
 if(value?.status==='resolved_blocked'&&value.cleared_at)return '此任务的安全锁已按你的确认解除。其他安全锁仍阻止新转写。';
 if(value?.status==='resolved'&&value.scope_resolved===true&&value.can_start_new_task===true)return '本次转写仍失败；所属进程已确认退出，可以开始新任务。';
 if(value?.status==='resolved_blocked'&&value.scope_resolved===true)return '本次所属进程已确认退出；仍有未确认的安全门禁，新转写仍被阻止。';
 if(value?.status==='checking')return '转写未成功停止。正在核验所属进程是否退出；确认前不能开始新转写，检查点已保留。';
 return '所属进程的完整退出范围尚未确认，新转写仍被阻止；检查点已保留。';
}
export function recoveryDeadline(previous,key,value,now=Date.now()){
 if(previous?.key===key)return previous;
 const budget=Number.isFinite(value?.poll_remaining_ms)?Math.max(0,Math.min(30000,value.poll_remaining_ms)):0;
 return {key,deadline:now+budget+5000};
}
export function pollRecovery({read,accept,onError,onStop,deadline,interval=700,timeout=2500}){
 let stopped=false,timer,controller,failures=0;
 const stop=(reason='cancelled')=>{if(stopped)return;stopped=true;clearTimeout(timer);clearTimeout(bound);controller?.abort();onStop?.(reason);};
 const bound=setTimeout(()=>stop('deadline'),Math.max(0,deadline-Date.now()));
 async function tick(){
  if(stopped||Date.now()>=deadline){stop('deadline');return;}
  controller=new AbortController();
  const requestTimer=setTimeout(()=>controller.abort(),Math.min(timeout,Math.max(0,deadline-Date.now())));
  try{
   const value=await read(controller.signal);
   if(stopped)return;
   failures=0;
   if(!accept(value)){stop('identity');return;}
   if(value.asr_recovery?.status!=='checking'){stop('resolved');return;}
  }catch(error){if(stopped)return;failures++;if(failures>=3){onError?.(error);stop('read_failed');return;}}
  finally{clearTimeout(requestTimer);}
  if(!stopped)timer=setTimeout(tick,interval);
 }
 tick();return stop;
}
