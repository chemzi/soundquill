import React from 'react';
import {recoveryMessage} from './asr-recovery';
export default function ASRRecoveryStatus({job,onRefresh,paused=false}){
 if(job.state!=='failed')return null;
 if(!job.asr_recovery)return <div className="alert" role="alert">{job.error}</div>;
 const resolved=job.asr_recovery.scope_resolved===true;
 return <section className={resolved?'notice asr-recovery':'alert asr-recovery'} aria-label="转写失败与安全状态">
  <p role="status">{paused&&job.asr_recovery.status==='checking'?'本轮安全状态读取已结束，尚未收到恢复确认；可以重新读取最新状态。':recoveryMessage(job.asr_recovery)}</p>
  <details><summary>查看本次失败记录（已保留）</summary><pre>{job.error}</pre></details>
  {(job.asr_recovery.status==='unconfirmed'||paused)&&<button className="select" onClick={onRefresh}>重新读取安全状态</button>}
 </section>;
}
