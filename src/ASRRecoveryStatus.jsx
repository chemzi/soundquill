import React from 'react';
import {recoveryMessage} from './asr-recovery';
import {bilingual as b} from './i18n/index.js';
const recoveryEn={
 '本次转写仍失败；所属进程已确认退出，可以开始新任务。':'Transcription failed. Its process has exited, so you can start a new task.',
 '本次所属进程已确认退出；仍有未确认的安全门禁，新转写仍被阻止。':'The process has exited. A safety check is still pending, and new transcription remains blocked.',
 '转写未成功停止。正在核验所属进程是否退出；确认前不能开始新转写，检查点已保留。':'Transcription did not stop cleanly. The app is checking that its process has exited. New transcription is blocked while it checks. The checkpoint is kept.',
 '所属进程的完整退出范围尚未确认，新转写仍被阻止；检查点已保留。':'Process exit remains unconfirmed. New transcription is blocked and the checkpoint is kept.',
 '安全锁已按你的确认解除。失败记录和检查点已保留。':'Safety lock cleared after your confirmation. The failure details and checkpoint are kept.',
 '此任务的安全锁已按你的确认解除。其他安全锁仍阻止新转写。':'You cleared this task’s safety lock. Other safety locks still block new transcription.',
};
export default function ASRRecoveryStatus({job,onRefresh,onClearLock,clearing=false,paused=false}){
 if(job.state!=='failed')return null;
 if(!job.asr_recovery)return <div className="alert" role="alert">{job.error}</div>;
 const resolved=job.asr_recovery.scope_resolved===true;
 const message=recoveryMessage(job.asr_recovery);
 const canClear=['unconfirmed','resolved_blocked'].includes(job.asr_recovery.status);
 function confirmClear(){
  if(window.confirm(b('确认旧转写进程已停止并解除安全锁？解除后可继续转写、开始新任务或移除此记录，已有检查点会保留。\n\n如果还有其他旧转写进程，请一并确认已停止。此次操作也会清除它们留下的安全锁。',
   'Confirm the old transcription process has stopped and unlock? You can then continue transcription, start a new task, or remove this entry. Saved checkpoints will be kept.\n\nConfirm any other old transcription processes have stopped too. This also clears the safety locks they left behind.'))){
   onClearLock();
  }
 }
 return <section className={resolved?'notice asr-recovery':'alert asr-recovery'} aria-label={b('转写失败与安全状态','Transcription failure and recovery')}>
  <p role="status">{paused&&job.asr_recovery.status==='checking'?b('本轮安全状态读取已结束，尚未收到恢复确认；可以重新读取最新状态。','The previous check finished without confirmation. You can check the latest state.'):b(message,recoveryEn[message]||message)}</p>
  <details><summary>{b('查看本次失败记录（已保留）','View saved failure details')}</summary><pre>{job.error}</pre></details>
  {(canClear||paused)&&<div className="asr-recovery-actions">
   <button className="select" onClick={onRefresh} disabled={clearing}>{b('重新读取安全状态','Check recovery state again')}</button>
   {canClear&&<button className="select" onClick={confirmClear} disabled={clearing}>
    {clearing?b('正在解除锁定…','Unlocking…'):b('确认已停止并解除锁定','Confirm stopped and unlock')}
   </button>}
  </div>}
 </section>;
}
