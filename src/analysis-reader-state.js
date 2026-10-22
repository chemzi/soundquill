import {analysisStageLabel} from './analysis-consent.js';
export function nearLatest({scrollTop,scrollHeight,clientHeight},threshold=40){return scrollHeight-clientHeight-scrollTop<=threshold;}
export function analysisReadingStatus(run,stage,receivedOutput=false){
 if(!run)return null;
 if(run.state==='completed')return {label:run.result?(run.coverage?.mode==='source-prefix'?'部分分析已保存 · 不代表全文':run.coverage?.mode==='full'?'分析已完成':'分析已保存 · 覆盖范围待核'):'分析已结束，正在读取已保存结果',detail:''};
 if(run.state==='failed')return {label:'本轮分析失败',detail:''};
 if(run.state==='interrupted')return {label:'本轮连接中断',detail:'恢复同一轮连接不会重新提交。'};
 if(run.state==='cancelled')return {label:'本轮分析已取消',detail:'已保留结果不代表全文分析完成。'};
 if(run.state==='cancelling')return {label:'正在停止分析',detail:'等待服务确认停止。'};
 return {label:analysisStageLabel(stage,run.stage),detail:receivedOutput?'正在整理回答，尚未核对来源。':'正在等待分析服务。'};
}
