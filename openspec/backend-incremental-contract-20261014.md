# 后端增量接口约定（2026-10-14 独立修复分支）

以下端点已经实现并通过隔离 mock/HTTP 回归。本分支不含前端接线、安装器或实际云服务验收；真实 API 调用为零。沿用现有会话能力令牌、会话凭据与目的地授权。

## 原文与稳定增量

新转写分段版本为 sentence-observed-v1；每段含半开 token_start/token_end 与 source_chunk_indices。句末优先，96字软限、160字硬限、优先20秒范围；逗号/真实停顿优先，最终使用安全token边界后备，不拆完整数字/小数/单位或Latin词。不可拆的超长实体报错，不估算时间。原文字、所有token/时间戳保留，历史转写/导出不迁移、不重切。

GET /api/jobs/{id}/transcript-progress 返回 job_id、attempt_id、revision、stable、stable_char_count、segments、complete。每段附 segment_id=seg000001 等。mode=completed-chunk-incremental、native_streaming=false：当前Nano仅发布完整、校验通过且持久保存的块，不是原生逐token流式。completed_chunks/total_chunks 是真实校验块数；finishing=true 表示末块已持久保存，等待正式全文发布。临时或失败文本不计数。

字符计数为 Unicode 码点去除空白，不能用UTF-16长度、累加重复事件。末尾显示段可能在下一块重组，前端按revision替换快照，不能append重复段。增量segment_id仅在该revision内定位；正式分析与纠错绑定完整来源快照。

## 显式开启与状态

POST /api/jobs/{id}/analysis-workflow 请求示例：

```json
{"request_id":"unique-user-action-id","attempt_id":null,"destination_fingerprint":"from-existing-analysis-configuration","allow_text_upload":true,"full_template_id":"analyst","correction_enabled":false}
```

attempt_id必须与当前任务一致；尚未分配时可为null，之后绑定首个实际attempt。目的地须已配置、会话凭据可用、已有文字上传同意，且每任务显式allow_text_upload=true。纠错默认关闭，开启代表额外纠错请求也在此次授权内。全文模板开启时保存快照。同request/body只返回现状，不重发调用；其他重复开启409。

GET /api/jobs/{id}/analysis-workflow 返回工作流身份、状态、phases各自的generation_id/input_revision/result/draft；未开启返回armed=false。状态为armed/completed/completed_with_failure/cancelled/superseded/interrupted；阶段为pending/queued/running/completed/failed/cancelled/superseded/skipped。reserved是持久一次调用预留，不承诺远端恰好处理一次。

opening在稳定非空白字符达到1000后取达到阈值之后的完整句边界前缀，预留一次；999不触发。当前开篇句末支持中文强标点与!?;，无完整边界继续等待。full在正式完成后独立分析全文，不传入opening结论作为历史。短于1000只full；完成或末块与阈值同时到达时全文优先，清除并supersede开篇，迟到开篇无法覆盖全文。opening失败不阻止ASR/full。correction只有显式开启且full成功才提出结构化建议。

POST /api/jobs/{id}/analysis-workflow/cancel 停止自动分析，ASR生命周期仍由原接口管理。取消、匹配ASR cancel marker、停止状态或目的地变化阻止后续调用。attempt变化使旧流程superseded，重启使未完成流程interrupted，不自动重发。只有superseded/interrupted且full尚未预留，可以新request_id、当前attempt和resume_uncalled_phases=true显式绑定未调用阶段；已预留opening不重发。取消后重新开始使用新任务ID。云分析不占ASR GPU锁，最多两个阶段请求槽。

## 可恢复事件与草稿

GET /api/jobs/{id}/analysis-workflow/events?after_seq=N 返回NDJSON，每次连接最长等待15秒；按最后seq重连。每事件都有type/seq/job_id/workflow_id/attempt_id/timestamp。前端丢弃其他任务、attempt、generation的迟到事件；GET状态是权威结果。

| type | 字段与动作 |
| --- | --- |
| workflow_armed / attempt_bound / workflow_rebound | 刷新身份与状态 |
| stable_transcript | revision/stable_char_count/mode/complete；重新读快照 |
| analysis_queued / analysis_started | phase/generation_id/input_revision或provisional_scope |
| analysis_stage | phase=opening/full/correction；pipeline_phase=map/reduce；stage_name/completed_units/total_units等来自实际执行 |
| analysis_delta | phase/generation_id/call_index/text/provisional=true/validated=false/format=json-draft |
| analysis_completed | validated=true/result/provisional_scope；大结果用document_ref=true,result_available=true，读取GET状态phases[phase].result |
| full_priority | phase=opening/discard_provisional=true；清除开篇展示和草稿 |
| analysis_failed / workflow_stopped | error_code或reason/discard_provisional=true；清除草稿，不当结论 |
| workflow_completed | 刷新终态 |
| correction_decision | proposal_id/decision；刷新展示层 |

call_index区分长文map/reduce子请求；变化时重新开始草稿，不拼接不同JSON。草稿来自实际SSE内容，不是计时器伪增量。未结束JSON字符串/原子隔离到完整后检查凭证，长字符串内部可能暂缓。安全片段最多8192 Unicode字符；结果事件超过64 KiB使用文档引用。正式结果仅完整JSON、结构、引用全部通过后发布，并含analysis_scope/source_complete/provisional_scope；开篇虽结构已校验仍是不完整资料初判。校验不证明模型观点事实正确。

错误不记录原始异常。凭证反射拒绝时丢弃草稿，危险token不进入事件/SQLite；此前安全前缀可能留在回放。原手动generation NDJSON同样使用安全草稿字段，原端点保持。

## 可逆纠错

GET /api/jobs/{id}/corrections 返回source_digest/original_immutable=true/offset_unit/proposals/view。proposal包含proposal_id/segment_id/start_char/end_char/before/after/reason/confidence/kind/risk/evidence/needs_review/status/time_range/annotation/annotation_color。

范围是原来源段内Unicode码点半开范围，JS用[...text]等码点操作，不能UTF-16 slice。before须逐字匹配；不存在来源、越界、重叠或虚假证据引文拒绝。time_range是原段时间，不猜改动字词时间。evidence是已匹配原文引文，不证明纠错正确。

所有建议先suggested、needs_review=true，均不自动接受；人名/数字/不确定项需要人工确认，无证据建议仅人工核对，不强改。POST /api/jobs/{id}/corrections/{proposal_id}/decision：

```json
{"decision":"accepted","source_digest":"digest-from-corrections"}
```

拒绝或撤回使用decision=rejected。同决定不重复事件；来源/attempt变化409，未知proposal404。view只叠加accepted建议；parts中的correction附蓝色［原文：…］、reason和proposal_id。前端按文本渲染，不能把模型字段当HTML。original_text、segment_id、原时间戳、正式引用及历史导出不变。

## 交付边界

新增流程mock/HTTP验证，未连接前端或真实供应商。原ASR子进程、取消门禁、检查点写入器和模型保持。Nano仍为20秒输入、原模型/对齐器；没有VAD/上下文重叠/量化或精度修改。GPU可用显存未满足原门槛，新推理/模型对比未执行。私有raw仅本机只读回放，不作准确率金标准。前端接线、真实服务延迟与识别质量待后续验收；本轮不打包部署。
