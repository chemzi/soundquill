# 后端增量接口约定（独立修复分支）

基础实现：自然分段保留原文字与时间戳，`segmentation.version=sentence-observed-v1`；每段新增半开 `token_start/token_end` 和 `source_chunk_indices`，显示段不再等同20秒ASR块。句末优先，96字软限、160字硬限、优先20秒范围，逗号/真实停顿优先；无自然边界时使用安全token边界后备，不拆完整数字/小数/单位或Latin词。不可拆分的极端超长token/实体报错，不估算时间。历史存储不迁移、不重新切段，历史引用不变；新输出保留版本化映射。

基础流式：仍使用现有 generation NDJSON；`delta` 事件追加 `text`，`call_index`区分子请求，`provisional=true, validated=false, format=json-draft`。来自实际SSE内容，不是计时器伪增量；未结束的JSON字符串/原子隔离到token完整再检查，故可能在一个长字符串内暂缓。正式结果只在完整JSON、结构、引用全部通过后以completed发布。失败/中断草稿未校验，禁止作为结论。credential_reflection终止时`discard_provisional=true`，前端清除当前草稿；此前安全前缀可以存在回放中，凭证片段不进入事件/SQLite。

新增需求最小拟定接口（尚未实现，后续mock回归后标记完成）：

- `GET /api/jobs/{id}/transcript-progress`：`mode=completed-chunk-incremental`，`native_streaming=false`，`attempt_id/revision/stable_char_count/segments/complete`。当前Nano只发布完整、校验通过且持久保存的识别片段，不假称原生流式；临时文本不计数。
- `POST /api/jobs/{id}/analysis-workflow`：显式开启本任务自动阶段。携带预期attempt、已配置目的地fingerprint及当前项目稳定开篇/全文/纠错的发送授权。目标配置变化立即停止，密钥仅会话内存。
- `GET /api/jobs/{id}/analysis-workflow`：opening/full/correction各自状态和generation；opening以去掉空白后的Unicode字符计数，999不触发，1000后取完整句边界前缀，只触发一次。完成同时到达时full优先。短于1000只full；opening失败不阻塞ASR/full，取消不再触发，新任务使用新id。重复事件、恢复、旧attempt与迟到opening不能覆盖full。
- `POST /api/jobs/{id}/analysis-workflow/cancel`：停止自动分析，不停止或改变ASR安全门禁。
- `GET /api/jobs/{id}/corrections`：不可变原文摘要绑定的结构化建议，含原segment_id、半开Unicode字符范围、before/after、理由、证据和状态。拒绝不存在来源、错配before和越界范围。默认建议不等于验证正确；人名、数字或无证据改动需人工确认。
- 纠错展示层：替换建议文字及蓝色`［原文：…］`，原文/时间戳/来源ID不改写；正式引用仍回到原始来源。接受/拒绝行为与重试去重将在后续接口回归中明确。

本轮真实API调用为零，自动流程先mock验证。此文档中拟定新增端点目前不能当作可用API；本分支不改前端，不打包。
