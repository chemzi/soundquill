import {analysisStageLabel} from './analysis-consent.js';
export function nearLatest({scrollTop,scrollHeight,clientHeight},threshold=40){return scrollHeight-clientHeight-scrollTop<=threshold;}
export function analysisReadingStatus(run,stage,receivedOutput=false){
 if(!run)return null;
 if(run.state==='completed')return {label:run.result?'分析已完成':'分析已结束，正在读取已保存结果',detail:run.result?'请核对原文依据。':'读取结果不会重新生成或发送。'};
 if(run.state==='failed')return {label:'本轮分析失败',detail:'原失败记录和已保留结果不会被替换。'};
 if(run.state==='interrupted')return {label:'本轮连接中断',detail:'恢复同一轮连接不会重新提交。'};
 if(run.state==='cancelled')return {label:'本轮分析已取消',detail:'已保留结果不代表全文分析完成。'};
 if(run.state==='cancelling')return {label:'正在停止分析',detail:'等待服务确认停止。'};
 return {label:analysisStageLabel(stage,run.stage),detail:receivedOutput?'首个输出片段已到；模型草稿尚未核对来源。':'尚未收到输出片段；不估算剩余时间。'};
}
