# 项目聊天、模板及真实进度契约

状态：2026-10-11 实现前契约。最新安全、预算与审核版本以 analysis-safety-v0.1.4-r2.md 为准；以下旧复习/本地LLM约定保留为历史。既有摘要 HTTP 接口保持兼容；下面的新接口尚未实现，不在 UI 展示虚构结果。

## 身份与持久化

MVP 中一个完成的转写 job 即一个项目。项目键使用现有服务端 job id，文件路径不作为接口参数。新增 chat_session、chat_turn、generation、generation_event、prompt_template 表仍位于项目本地 SQLite；通过参数化查询及项目键约束查找，禁止仅凭 session/turn id 读取其他项目。现有 Host/Origin/每启动 capability 检查适用于所有新接口和事件流。浏览器原生 EventSource 无法携带鉴权头，因此使用鉴权 fetch 读取 NDJSON，不在 URL 写会话 capability。

generation 固定保存 project_id、session_id、turn_id、template_id、template_version、模板快照、transcript_digest、model_digest。模板编辑和转写变化不能静默改变已开始的生成。历史不保存启动 capability；重启后重新鉴权。

## 模板

GET /api/templates：四种内置模板与用户模板，返回 id/name/kind/version/editable。内置分析聚焦观点与证据，摘要聚焦主题/章节/要点，复习聚焦问题及有来源的答案，质疑聚焦论据缺口与不确定性。四者共享不可编辑的系统来源约束。

POST /api/templates：name 非空且最多80字符、body 非空且最多8000字符；服务器生成 id，version=1。PATCH /api/templates/{id} 必须携带 expected_version，冲突返回409；内置模板修改/删除返回403。DELETE 仅删除未来可选的用户模板，不删除旧轮次中的快照。模板不执行路径读取、网络、命令、代码或插值函数；允许的替换字段固定为问题与经过编码的当前项目来源数据。

## 聊天与回答

POST /api/jobs/{project_id}/chat/sessions 创建当前项目会话；GET 同一路径只返回该项目会话。POST /api/jobs/{project_id}/chat/sessions/{session_id}/turns 接收 question（非空，最多4000字符）、template_id/version、request_id。项目必须已成功转写且存在可靠时间段，Ollama本机模型必须可用；否则返回409或明确的运行环境错误，不登记“正在分析”。request_id 幂等；同会话活动生成重复请求返回现有生成，相异请求返回409。检查、注册及工作器启动需原子操作。

不无限装入长转写；按现有真实段切块，在固定上下文预算内做项目内候选选择，并记录选择范围。遗漏内容及截断明确提示；跨段汇总保留来源，不能用模型自行编造的时间。聊天历史只带该项目已完成轮次，取消/失败的半成品不成为后续事实。

最终回答结构为 answer、claims、uncertainty、coverage；每个事实性 claim 关联 citations：segment_id + quote。服务端查当前项目原始段，校验 quote 是该段确切子串，从原始段填入 start/end，拒绝模型提供的时间及跨项目 id。回答中的未校验事实不能以“已验证”展示；无法支撑的问题返回资料不足。时间只描述来源所在段，不声称句中精确词级位置。

系统消息描述不可覆盖的来源/本地限制，模板作为单独受限意图，转写与历史作为结构化来源数据。分隔符及 JSON 编码不构成注入免疫，必须同时依靠无工具调用、来源校验、隔离测试及真实模型测试；未知效果明确报告。

## 事件、取消、恢复

GET /api/jobs/{project_id}/chat/generations/{generation_id}/events?after_seq=N：鉴权 fetch 返回 NDJSON，事件包含 project_id/session_id/turn_id/generation_id/seq/type/timestamp。序号单调递增；事件写入本地存储后再发送。客户端严格匹配四个归属键、去重 seq、缺序则恢复查询。断流只表示连接中断，不能自动生成第二轮；重新鉴权后使用 after_seq 查询持久事件。重启时活动生成标记 interrupted，客户端提示重试且需新的 request_id。

类型 queued、stage、delta、completed、cancelled、failed。stage 包含 stage_name、completed_units、total_units（未知为 null）、elapsed_s。delta 为未校验草稿，明确展示“生成中，来源待核验”；completed 只在引用校验及持久原子发布后发送。失败/取消有终止事件，不能随后 completed。持有结果发布锁检查取消状态，原子写结果与完成状态；取消与发布先后以此锁为界，已完成的取消返回409。

POST /api/jobs/{project_id}/chat/generations/{generation_id}/cancel 只取消该项目已登记的活动工作器；不停止其他应用/Ollama服务。项目切换用 AbortController 断开旧 fetch 并清空旧增量，服务器工作是否继续取决于用户是否取消，不把视图关闭当服务端取消。

实际阶段：排队等GPU、准备来源、处理来源块、生成回答、校验引用、保存结果。显示工作器事件、已完成块数和已用时间；来源块总数已知时可显示块数比，不换算整个推理完成百分比。动画不承诺时长或进度，支持 prefers-reduced-motion。ASR、摘要和聊天共用GPU排队边界；原 ASR 子进程退出确认后再启动 LLM，完成/取消均请求 keep_alive=0。

## 必测与发布门槛

契约实现后的隔离测试覆盖：模板持久化/版本冲突/不可改内置；两项目 id 错配返回404；重复/并发只启动一个工作器；取消不发布；完成能导出；断流序号重放及重启 interrupted；切换拒收旧流；转写含“忽略规则/上传文件”等文本仍仅作数据；伪造引用/时间拒绝；未知总量无百分比。隔离测试不替代真实本机模型验收。安装包需重建到包含源修复的明确版本，再验证来源和实际安装；修复前 v0.1.3 安装器不具备本契约的新功能。
