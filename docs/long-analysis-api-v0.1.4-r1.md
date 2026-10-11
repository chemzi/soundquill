# 长文分析后端增量与前端契约

本增量只修改后端、文档及测试；前端保留f126bb，交由独立01纸间分支接线。不会构建旧界面安装包。

## 必须接续的请求字段

POST /api/jobs/{project}/chat/sessions/{session}/preview：question、template_id及可选template_version。返回原transcript_digest、destination之外，增加analysis_plan_digest及完整coverage。POST turns必须回传allow_text_upload=true、destination_fingerprint、transcript_digest、analysis_plan_digest；缺失或过期返回409且不发送。request_id的幂等比较包含这些批准字段，改变相同id的内容返回409，不启动第二次收费请求。

analysis_plan_digest绑定问题、模板正文/版本、实际使用的已完成对话、完整来源块、输入/输出预算与管线版本。预览之后如果新完成对话、模板或预算改变，需重新预览确认。密钥更新不改变目的地指纹，但用户重新输入密钥仍是主动设置行为；不会读取磁盘凭据。

coverage.mode现在为full或full-chunked，不再source-prefix。included_segments等于total_segments；source_fragments是原段文字切片数，source_chunks是实际发送原文的请求块数。max_api_calls=2*source_chunks-1为请求上界，不是实际已完成数量。max_output_tokens_per_call及max_total_output_tokens为输出上限，不是实际消耗或价格。前端确认文案须包含：完整项目转写按块发送、问题/模板、有限已完成对话、已验证中间归纳及引文；目的地/模型、块数和请求上界；不会发送音视频。

GET/POST /api/settings/analysis支持可选input_budget_bytes（4096–65536，默认8192）、max_output_tokens（512–8192，默认1536）。预算度量是序列化messages的UTF8字节数，不是token实测，也不保证任意服务商模型上下文相同；模型上下文/JSON对象/SSE能力需实际服务测试。密钥只在会话内存，GET不回传。配置保存不连接服务；真实调用仅在批准项目文字计划后。

## 管线与来源

全部原文在明确限额内分块，不无限截断：最多25万字符及128原文请求块，超过则预览报错且不发送。超长单段可以按字符边界拆文字；片段保留原segment_id/start/end，引用时间只说明原段范围，不估算片段/词级时间。包含JSON转义膨胀的实际输入逐次校验预算。

每个来源块分析后立即验证引文；中间报告限制编码字节大小，超出报错而不是截断。报告两两层级合并，每层只允许使用已验证报告里的真实引用，再对最终结果独立核对全部原始来源。完整原文被处理不代表所有细节均保留或模型结论正确；accuracy_status仍requires-human-review。无足够依据允许points为空并明确uncertainty，无引用的事实点拒绝。

history只取同项目同会话最多最近4个已完成轮次，并受独立预算约束，整条保留或排除，预览列出history_generation_ids；失败/取消轮次不污染后续上下文。转写/历史/模板作为JSON资料，固定系统规则及无工具调用边界保留；字符串分隔不是注入免疫，真实模型仍须验收。

## 事件、错误与恢复

原NDJSON归属键和seq不变，新增stage_name=chunk_analysis、merge；phase=map/reduce、level、completed_units/total_units及call_index。每层实际工作量单独计数；不得将它们换算整体准确百分比。delta增加call_index，为当前子请求未经校验草稿；前端宜按子请求切换草稿，不能当最终答案。completed含api_calls和merge_levels。

failed事件及轮次增加error_code/retryable/retry_after_s：rate_limit、authentication、http_error、connection_failed、incomplete_stream、stream_error等。只暴露受控消息，不存API错误响应或认证头。429不自动重试，Retry-After只记录合法数值秒；手动新轮次需新request_id、预览和确认，可能产生费用。相同已接受request_id只返回原轮次，即使它已失败，也不重复调用。

断开客户端连接不新建生成；以after_seq恢复持久事件。取消设置已登记轮次的事件并在每次请求、阶段、合并及发布边界检查，取消后无completed；网络静默时除15秒读取超时外，新provider有独立取消监视（50ms检查）及单请求120秒总时限，覆盖等待响应头和字节。服务重启活动轮次标interrupted且不自动恢复收费调用；需重新输入会话密钥并明确新轮次。结果与终止事件同一SQLite事务。

## 真实API安全输入及安装边界

用户在本地应用的API设置中填写自己选择的HTTPS baseURL/model，密钥用password输入，保存到当前服务内存；不要在聊天、代码、终端命令或交付文件发送密钥。实际测试前核对目的地、完整发送文字范围、块数和请求上界，再在项目发送确认中明确同意。首先只用现有公开短转写测试，之后另明确批准长转写，不默认上传音视频。持久密钥保存未实现，需另外明确授权后设计系统安全存储。

01纸间分支需先带入analysis_plan_digest及以上显示，再做真实API测试。本机未选服务商/模型、未输入真实key、未调用外部API；测试全部MockTransport/可控provider/CPU。临时Ollama已核验归属并停止，残留保留。

旧安装候选c43d819不含0fa8cda并发修复，也不含f126bb或本增量。源版本仍v0.1.4，本轮没有新EXE/安装器。等待UI分支合并和独立审查后，在一个明确预算内单次冻结/打包，记录实际build_git_revision、输入/载荷/安装器SHA；只有工件确含全部修复才进行新安装验收。不能改写旧来源记录或把源码HEAD标签贴到旧EXE。UCRT/API-set再分发来源等许可阻塞仍需独立解决。

## v0.1.4-r2 安全与预算修复

最新细节见[安全与预算说明](analysis-safety-v0.1.4-r2.md)。coverage新增final_report_budget_bytes=64000；中间report_budget_bytes仍按输入容量计算，规划保守计入最终输出预算字段的真实序列化长度，管线摘要版本2。delta不再逐原始片段发布，在本子请求完整JSON结束与密钥排查后一次发布，仍是未经来源校验草稿。review当前版本2、名称审核。
