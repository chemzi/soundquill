import React from 'react';
import {countProgress} from './progress-view';
export default function StageProgress({label,completed,total,stopping=false}){
 const count=stopping?null:countProgress(completed,total);
 return <div className="stage-progress" role="status"><div className="stage-label"><span>{!count&&!stopping&&<span className="activity-indicator" aria-hidden="true"/>}{stopping?'正在停止…':label}</span>{count&&<span className="stage-count">{count.completed}/{count.total} · {count.percent}%</span>}</div>{count?<progress aria-label={`${label}，当前阶段`} max={count.total} value={count.completed}/>:<small>{stopping?'等待服务确认取消':'当前阶段暂无可计量进度'}</small>}</div>;
}
