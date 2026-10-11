# v0.1.4 实际API与前端交接

后续长文后端已替换来源前缀；以[长文契约](long-analysis-api-v0.1.4-r1.md)为准，发送需新增analysis_plan_digest。下面保留f126bb阶段接口历史说明。

所有接口沿用Host/Origin/会话capability认证；PATCH/DELETE已加入CORS。默认仅ASR离线；分析API配置为空时明确拒绝，Ollama不作运行依赖。

GET/POST /api/settings/analysis：POST {base_url,model,api_key}。仅HTTPS，无userinfo/query/fragment；密钥本次服务内存，不返回/持久化。GET返回provider、configured、base_url/model、destination_fingerprint、auth_source=session-memory、persistent=false。配置保存不探测或调用外部服务。

GET/POST /api/templates：四内置analyst/summary/review/challenge；POST {name,body}返回自定义id/version。PATCH /api/templates/{id} {expected_version,name?,body?}；DELETE同路径?expected_version=N。内置403、版本冲突409。生成保存完整模板快照。

GET/POST /api/jobs/{project}/chat/sessions；GET/POST /api/jobs/{project}/chat/sessions/{session}/turns。POST字段question、template_id、template_version、request_id；云发送额外要求allow_text_upload=true、destination_fingerprint、transcript_digest。相同request_id相同内容返回既有轮次，改内容409；会话活动时另请求409。会话/轮次严格按project查询，错配404。

POST /api/jobs/{project}/chat/sessions/{session}/preview {question,template_id}返回实际coverage、transcript_digest、目的地和sends；media_uploaded=false。前端每次发送调用preview并请求明确确认，再POST turns。仅JSON文字，不包含音视频或文件路径。当前单轮总输入为保守字符预算，明示source-prefix覆盖；尚非完整长文分块实现。

GET /api/jobs/{project}/chat/generations/{id}；POST同路径/cancel；GET同路径/events?after_seq=N：鉴权fetch读取NDJSON，持久seq及project/session/turn/generation归属。queued/stage/delta/completed/cancelled/failed；15秒流窗后按seq续接，不重发生成请求。delta是未校验草稿；最终事实点通过当前来源id/原文子串校验并填真实段时间。资料不足可points为空+uncertainty。取消/完成互斥，终止状态及终止事件同SQLite事务；重启将活动轮次标interrupted。真实阶段/单元计数/耗时，无整体虚假百分比。

GET/POST /api/settings/storage：POST {directory}本机绝对可写目录；UNC拒绝。只影响新项目媒体/音频/转写/字幕/摘要文件，G存在且未明确指定数据环境变量时默认G:/SoundQuill_Data/v0.1.4。既有历史不迁移/删除，按各job存储根读取。索引、模板、对话SQLite仍留现有DATA目录；此轮不是全量应用数据根迁移。

前端功能文件：src/main.jsx、style.css、AnalysisPanel.jsx、StorageSettings.jsx、ApiSettings.jsx、analysis-stream.js。已实际查看01纸间候选，未替换logo；独立视觉任务可改布局/样式，保留鉴权fetch、四归属键+seq过滤、AbortController项目切换及发送确认。当前用浏览器confirm最小确认流程，后续可换设计内对话框但不可自动确认。

共享provider边界backend/providers.py：AnalysisProvider协议、OpenAICompatibleProvider SSE adapter，httpx trust_env=false/no redirects，通用错误不打印API响应/密钥。summary_worker历史配置路径不可直接启用云接口；旧/api/jobs/{id}/summary默认409，摘要通过项目对话summary角色执行。真实服务商/模型尚未选定，只使用MockTransport测试，未发外部请求。旧c43d819安装器不含0fa8cda并发修复，也不含v0.1.4新代码；未构建新安装包。
