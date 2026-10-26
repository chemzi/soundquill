# 自动分析与生产阅读接入 · 2026-10-26

## 已确认问题与目标

1420仍是91bab0e，aaff29d的真实双槽并行未部署。实际配置：api.deepseek.com/v1 / deepseek-v4-flash。旧实际短样例72秒不能外推长文性能；旧adapter已用json_object，不能把本次说成首次启用JSON。DeepSeek V4默认thinking可能增加等待，缺少逐阶段原始错误不能断言72秒都由它或格式错误造成。

本次在aaff29d上隔离工作树改，沿用来源/骨架/引用/多层数据和已有界面。完整来源先可读，独立精简/骨架/全篇定调并发，bundle依赖本范围骨架，导图同源确定性渲染。3N+1正常、最多6N+2含每项一次修复，双槽；不自动HTTP重试，429遵守Retry-After并暂停未准入请求。网络不持锁，保留aaff29d消息准备后的准入线性化点。

## 默认、触发与幂等

保存有效API即允许其正常文字分析，明确allow_text_upload=false仍撤回并提升代际。密钥仍只在内存，绝不迁移旧进程凭据。auto_start/preanalysis缺省true、deep_thinking缺省false、reader_concurrency缺省2；显式false持久保留，不受新导入重置。URL/model改变要保存后才生效。

Reader POST ensure在服务锁内读取实际来源和持久记录；有同来源记录即返回existing，包括completed/partial/failed/cancelled/interrupted/旧版本。新来源且有效配置/自动偏好才启动。取消和失败不由轮询自动重发，主动开始才处理失败支路。同版本成功缓存复验后复用；深度思考选项进入cache key，纯调度偏好不使结果失效。请求ID和当前来源约束处理重复人工提交。GET永不启动生成。ReaderApp拒绝迟到ensure覆盖新GET/新批次。

转写进行中配置有效即ensure-opening；一份资料开篇最多一次，保留既有稳定快照阈值和attempt身份。opening_only完成时跳过旧full/correction，由Reader独占完整来源层分析；不会自动跑旧全文+新全文两套。旧人工工具路径仍保留。开篇/Reader共享AnalysisService的双槽，不响应取消的旧网络请求真正结束前不放槽；provider.close异常受控记录且finally释放，不能让已验证骨架丢返回而造成依赖永久排队。

## 十万字政策

按原始段正文非空白Unicode码点计一次，包括标点，不包含SRT序号/时间，不重复计transcript.text+segments，不等于token。99999和100000直接，100001需要确认。金额未知写未知，不编价格。确认绑定实际sourceRevision及当前目的地。门同时在Reader.start、AnalysisService.start和旧Workflow.arm/tick；转写未完成时无法先猜全文字数，完成超阈值则在full准入前转budget_required。确认后只继续未调用阶段。

## 格式、能力与语义

DeepSeek当前普通/v1使用json_object；没有切/beta或滥用strict工具，没有强塞未知json_schema参数。仅api.deepseek.com且deepseek-v4前缀使用文档明确的thinking控制；默认disabled，可在设置开启。不改所选模型、凭据或资源预算。小jsonSchema只是提示内类型轮廓，运行时由现有手写来源/结构校验器严格检查；不冒称供应商原生strict schema。

适配只做确定性等价：完整外层围栏大小写/单行、单ID字符串转数组、相同ID稳定去重；所有ID仍须在真实本单元句表/骨架白名单内。仅本地speakerId为null且字段省略时补null，冲突讲者不改。未知ID/错来源/缺证据/截断/拒绝不编造；成功结果仍从本地有效sentenceIds投影到正文、图、引用和高亮。不静默丢有效段落。语义保真须独立人工按参考评，格式/引用存在不等于事实支持。

## 验证及实际部署

离线：阅读累计回归58项、新默认19项已先通过；组合相关185项通过（含provider MockTransport、历史/撤权/工作流），Node19项通过。新增测试初次4失败为测试未使用合法纯文本导入与误读public隐藏request字段，已修测试且保留日志。另有Node旧HTTP跨进程夹具缺运行时环境变量失败；未把它计为通过，当前相关HTTP由Python TestClient覆盖，不修改全局依赖或安全策略。

原参数下JSON模式不变。固定6正例/2拒绝例验证格式适配，不能写真实模型成功率。新耗时诊断增加first_content_seconds/json_parse_seconds，原provider等待/解析修复分开；真实模型性能和质量必须另记录分母与失败样本。

长文基准包SHA256 54c62458d6ff30288a292cd80febed583e90a00f4e85b431901bed014f8d302d，已从自有挂载Drive复制核验。主篇《易卜生主义》10518字符，备篇《文学改良刍议》6429字符。参考在看结果前独立冻结。仅main.txt/backup.txt进入模型，REFERENCE/RUBRIC绝不进入提示。阈值测试不能替代真实内容验收。

切换前重读活动ASR/Reader/旧工作流/问答以及可见未保存编辑；空闲才切1420，同一URL、独立新源码树、原data/config路径保留。旧运行目录与数据快照用于回退，不动8765/8766。密钥仅内存，重启需用户在应用重新保存；不能提取或复制。health.build_commit与包内源码哈希验证实际served版本；浏览器/在线/用户体验验收分别报告，不用源码通过替代。

## 研究来源

- https://api-docs.deepseek.com/guides/json_mode/ （JSON模式不是严格schema，可能空输出）
- https://api-docs.deepseek.com/guides/thinking_mode/ （V4思考控制）
- https://api-docs.deepseek.com/guides/tool_calls/ （strict beta与普通端点不同，本轮不切换）
- https://developers.openai.com/api/docs/guides/structured-outputs （能力约束与业务校验分开）
- https://github.com/567-labs/instructor/blob/main/docs/concepts/retrying.md （避免重试乘积，本轮不加依赖）
