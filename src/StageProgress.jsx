import React from 'react';
import {countProgress} from './progress-view';
import {bilingual as b} from './i18n/index.js';
export default function StageProgress({label,completed,total,stopping=false}){
 const count=stopping?null:countProgress(completed,total);
 return <div className="stage-progress" role="status"><div className="stage-label"><span>{!count&&!stopping&&<span className="activity-indicator" aria-hidden="true"/>}{stopping?b('正在停止…','Stopping…'):label}</span>{count&&<span className="stage-count">{count.completed}/{count.total} · {count.percent}%</span>}</div>{count?<progress aria-label={b(`${label}，当前阶段`,`${label}, current stage`)} max={count.total} value={count.completed}/>:<small>{stopping?b('等待服务确认取消','Waiting for the service to confirm cancellation'):b('当前阶段暂无可计量进度','Progress for this stage is unavailable')}</small>}</div>;
}
