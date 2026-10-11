# v0.1.4-r2 安全、预算与审核语义

本轮基于9752dd，只修改后端、相关回归和文档。原始审查副本保持只读；只使用合成密钥、MockTransport和本机隔离慢TCP，未连接真实API或使用真实凭据。纸间UI分支独立，未合并、未打包。

## 发布与网络边界

原provider会先将密钥前缀片段写入delta事件，随后发现完整密钥才失败；JSON转义则在原始文本检查后恢复完整密钥。现在先完整接收有界子请求，解析JSON，再扫描原始内容和解码树的所有字典键/值及列表元素（含重复字段被覆盖前的键值对），未通过不调用任何delta回调、不返回模型输出。成功后只发该子请求一批草稿，事件归属、seq和call_index不变；来源核验仍在管线边界，不把密钥排查当事实正确性校验。反射失败受控code仍为credential_reflection，不保存响应正文或异常原始消息。

使用现有httpx.AsyncClient、response.aiter_bytes、异步上下文关闭响应和客户端；同步provider协议由工作线程的asyncio.run桥接。每次调用独立创建/关闭连接，不复用跨事件循环的已关闭连接池。取消监视每50ms检查，独立120秒总时限覆盖请求头等待及静默/持续字节；取消优先，清理所有任务后返回。实际调度延迟不保证严格50ms端到端。仍有15秒读取、5秒连接超时。总超时失败为request_timeout且不自动重试。

支持CR、LF和CRLF行尾；每行最多150000字节，含非data行及未换行尾部；每请求最多2MiB HTTP解码后的字节，忽略行也计入。过限分别oversized_event/oversized_stream，关闭流且不发布部分JSON。保留HTTPS、禁重定向、trust_env=false、受控HTTP错误与合法Retry-After；真实服务商兼容仍需另验。

实现依据：[HTTPX异步流与关闭](https://www.python-httpx.org/async/)、[Python3.10任务等待与取消](https://docs.python.org/3.10/library/asyncio-task.html)。没有新增依赖。

## 规划与执行

原单块执行将规划时report_budget改成64000，使刚好8192字节的预览变8193字节。现在规划来源分片、固定前缀和历史预留均保守计入64000输出提示的真实编码长度；多块中间请求允许更小的report_budget，实际输入不会在执行时增加。最终合并同样计入最终字段，并保持原64000字节最终输出容量；没有通过缩小最终回答来回避问题。

coverage新增final_report_budget_bytes，中间report_budget_bytes语义保留。digest的pipeline_version更新为2，因此旧预览需重新批准；destination_fingerprint、transcript_digest、analysis_plan_digest全部保持。8192/8193及4096/65536边界、转义膨胀、多层合并、最终回答大于中间预算均有合成回归。输入仍按UTF8序列化messages字节计算，不等于token或费用。

## 审核角色

review的id不变，名称为审核，版本2。正文审查事实陈述、证据与结论一致性，标记来源不足、矛盾、遗漏及人工核实风险；禁止虚构证据或合规认证，不再生成复习问答。其他内置模板版本仍1。旧模板快照和历史不重写，版本1新请求返回409，重新选择版本2后可正常快照和执行。

## 验证边界

tests/test_provider_safety.py覆盖六种反射编码（含重复字段及嵌套被覆盖值）的delta/SQLite/HTTP重放排除、合法分片UTF8与三种行尾、reasoning_content不并入最终JSON、多次子请求、真实loopback TCP在无换行/静默响应体/静默响应头的取消和总超时、锁释放与下一轮运行、限长及审核快照。慢TCP测试通过专用测试transport把example.invalid映射到随机loopback端口；生产HTTPS校验未削弱，测试密钥明确为合成。

既有测试继续覆盖错误、幂等批准、跨项目隔离、来源引用、长文所有段、取消与恢复。最终命令、通过/失败/未运行及固定SHA以TXT交接记录为准。ASR环境、真实模型、API服务商、原生GUI、打包/安装未在此回归执行。不能把历史73秒公开短音重复压力测试当真实长视频准确率或CER/WER证明。

## 已选测试目标（非秘密配置，尚未调用）

用户选择 Base URL `https://api.deepseek.com/v1`，模型字符串 `deepseek-v4-flash`，实际请求只追加一次 `/chat/completions`。不在代码里默认填入或替换模型，不收集聊天密钥。2026-10-11只读[官方接入文档](https://api-docs.deepseek.com/)说明该旧别名仍接受，服务映射为DeepSeek-V4.1-Flash；这不代表本项目已测得实际返回模型或旧权重。

[官方thinking说明](https://api-docs.deepseek.com/guides/thinking_mode/)区分reasoning_content与最终content，默认思考可先输出reasoning。provider只累计content，在DONE前不因尚无content判空；合成SSE回归先发reasoning、延迟后再发分片JSON，推理文本不作为结果或历史。请求总时限仍为120秒、输出token上限仍为用户配置值；真实服务在这些上限下的成功率、JSON模式及时长需用户在独立复审通过后自行输入密钥并另作实际验收。
