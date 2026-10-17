# 听见：字幕阅读、引用诊断与分析交互补修

## 授权、基线与边界

本轮父线程明确要求在31ae5a21a6ae6f242661be73eff5006d3436acea上修复三项问题并交付可运行程序：字幕长段、冗余界面、摘要引用/质疑截断。当前详细任务授权覆盖下面的限定修复与交付；本文件具体化该范围，不新增媒体、外发或推理预算。先进行只读定位与离线重放，完整方案经两名新独立gpt-6.1-sol high/xhigh审查通过后实施；由同一主集成人统一收口，禁止第二套同范围实现。

不修改ASR算法、引擎模型、凭据、安全设置或用户已存模型选项；不新增付费API请求、不自动重发、不重跑ASR、不下载安装模型。只对本项目已存在的明确来源/响应做本地诊断，不提交或上传私人媒体、全文转写、响应全文、密钥、证书、用户profile。公开合成fixture可用于离线测试。用户本轮明确允许无词时间时给出标明近似的字幕时间分配，此条仅覆盖本字幕投影，优先于AGENTS第8条的旧禁估算约束；分析来源时间与引用不估算。

保留旧构建和配置。新程序放独立醒目文件夹；沿用已验收试用资料家族与8766，不迁移/覆写历史索引或更改模型配置。新代码读取旧历史时派生只读诊断，不改写原失败/完成状态。原生QA只使用自有隔离profile/项目和自有新窗口后台；旧用户实例仍运行或占8766时不得终止它，必须明确说明原生验收阻塞并在具体包就绪后请求正常关闭授权，不能用HTTP或组件测试替代。

仓库未提供ENGINEERING_STANDARD.md；本轮仍按现有AGENTS与本OpenSpec执行，不引入无关工程结构或大型依赖。

## 只读发现与尚未证实的部分

- `long_analysis.original_sources`、前端来源列表按原segments顺序生成seg编号，分析/纠错还绑定完整transcript摘要。直接重切segments或向transcript追加字幕字段均可能破坏历史身份。
- 原生ASR已有词/token时间及段token范围；当前字幕仍直接使用原段。SRT导入只有段时间，且允许来源自身重叠；纯文本无时间。
- `summary.validate`遇首条不匹配就抛异常，不保留point/citation索引；`AnalysisPlan`保存草稿，但整报告failed/result=None，无法直接阅读单独引用通过项。
- 当前本机来源与用户指出的两处摘要编号存在不匹配。首次定位未取得原始响应；用户随后确认历史可见，已从现有原生UI只读取得两条安全JSON草稿，见下方当前状态。当时请求快照和历史来源身份仍缺，不足以判定是模型错引还是来源版本差异。已核对正在运行构建身份；其打开的索引库在本轮只读查询中没有任务/分析/事件行。未经会话授权的本地GET返回401，未绕过。具体缺口记录在本地诊断，不上传私人内容；不将按当前来源核对冒称重放原请求。
- provider将单独DONE当作完成，stop后立即退出导致后续usage不读，也未持久化成功/失败的结束原因和usage。合成离线重放证明同一闭合8-point JSON在length、断流、正常stop下有不同语义。尚无该用户轮次真实finish_reason/usage/请求参数，必须保持未知。
- 默认摘要问题硬要求待办，内置summary模板本身较通用；不能靠过滤模型回答里的“无待办”修复提示。失败原始JSON默认展开来自旧契约，本轮按用户要求改为按需诊断。服务级外发授权、任务自动阶段选择、可选纠错属于不同操作边界，不得一并删掉。

## 设计一：独立字幕投影

新增纯函数`subtitle_layout(transcript)`，只返回独立的cues、状态及时间来源，不改变transcript、原segments、原segment_id、原文字或其摘要。字幕cue含稳定父`segment_id`、子cue_id、Unicode码点半开字符范围、文本、起止时间和timing_source；有token映射时附原token范围。每父段子文本依次拼接必须与父原文完全相同，保留标点/空白，禁止静默删字或规范化正文。

仅过长段优先句末、再逗号等自然边界切分；具体软限以阅读为目标采用约36字、硬限48字，单个不可分token例外必须记录。数字小数、千位分隔和Latin词不在内部硬切；闭引号随前句。已有短段保持。

- 词级映射经验证可完整覆盖原段时，仅在原token边界切，时间取实际首尾token，禁止在多字token内插值。所有边界均限父原时段内；时间无效或重叠不得宣称真实词级。
- 有父段时间无可靠token映射时，按累计Unicode字符占比将父时长分配到整数毫秒边界，标`approximate-parent-duration`；毫秒不足时合并邻cue以保正时长。不得将近似字段带回分析/检索原段。
- 原始SRT已有重叠时，不静默重定时：新投影返回不可生成无重叠布局的明确状态，保留原始导出；纯文本无时间仍不制造字幕。
- 旧任务不重跑ASR、不重写其transcript和既有导出文件。为播放器与下载增加显式字幕布局读取路径，动态生成相同SRT/VTT和cue投影；原始导出仍可在诊断保留入口。原文/检索/引用仍以父段定位；字幕列表如拆行，也必须携带父段身份，全文搜索在父段上进行。

动态路径固定为既有`/api/jobs/{id}/export/{srt|vtt}?layout=reading`，不带layout仍是原始历史导出；新增只读`/api/jobs/{id}/subtitles`给相同布局cues，全部沿用现有会话cap鉴权，不能增加公开免鉴权路径。父段不足1毫秒且无可表示的正毫秒区间时返回`unrepresentable-duration`，不扩大父边界；其他无效/重叠来源同样明确不可生成新布局。近似提示同时覆盖播放器和下载入口，下载名带“近似时间”，VTT可含NOTE；不得把提示混进原字幕正文。原始导出始终保留。

## 设计二：严格逐条引用诊断与可读部分

保留正式严格校验，不模糊匹配、不改ID、不归一化引文、不跨段拼接、不自动重绑。新增独立版本化`validation_report`，绑定原来源摘要、原回答摘要、generation/call身份、请求范围和可用计划身份；其状态永不反向改写历史结果。

逐point/citation保留原索引、声明ID、固定失败类别及来源定位。只有一个point全部引用匹配且结构有效时可作为“引用匹配的部分内容”直接阅读；含坏引用的point明确未验证，所有失败引用与原因可查看，不静默丢弃。引用匹配只证明引文与指定来源一致，不等于结论正确。模型回答截断、仅分块或来源身份缺失时，必须保留对应范围/完成限制，不能冒充全文正式结果。uncertainty按类型保留，不隐藏实质限制。

对于历史记录：优先使用当时持久的不可变source_snapshot；手动记录仅在其transcript_digest与当前原转写完全一致时才使用当前来源做引用核对。缺快照/身份不一致只显示明确诊断缺口，不用当前设置重建历史请求并追认为完成。不得把另一次调用、另一个来源、merge的允许范围混成同一报告。对历史仅给派生只读字段，原state/result/事件保留。原始草稿/JSON默认折叠、以安全文本渲染，凭据反射保护继续优先。

新执行在原调度/授权约束内，为每次call补存不可变来源范围、snapshot/plan身份、有效预算、实际请求参数白名单、模型/传输结束证据、解析及逐条校验结果。只存解释失败所需的资料，不存请求头、密钥、任意provider错误正文；禁止自动重发。日志/导出不包含私人全文的云端上传。

统一的前后端字段契约为`validation_report`：`schema_version=1`、`status=matched|partial|failed|unavailable`、`source_binding`（kind/digest/expected_digest）、`response`（sha256/completion=complete|incomplete|unknown/scope=full|source-chunk|unknown）、`points`、`counts`、`issues`。point保留`index/claim/status=matched|failed/citations`；citation保留`index/segment_id/quote/status/reason/source_locator`，locator只取核对来源的`segment_id/start/end/quote_start_char/quote_end_char`，不相信模型时间。不可用时points可空且issues给固定原因。UI的matched含义始终为“指定来源引文匹配”，不标事实已证真或回答已完整。所有结构都按现有回答上限保护，未验证JSON原文仍只在折叠诊断。

每份报告的`identity`固定包含generation_id、call_index、context=`manual|opening|full`、phase=`map|reduce|unknown`、plan_digest、source_snapshot_digest、response_sha256；摘要算法均为UTF8 SHA-256，JSON按项目既有encode（ensure_ascii=False、separators=(',',':')）形成，原回答按未改写的接收字符串字节形成。缺任一历史身份保留null并给固定unknown原因；特别是merge允许范围或旧call范围缺失时，最多做“指定来源引文匹配”的诊断，不认定该call范围或全文完成。已有local_revalidation/sidecar也不能仅凭旧failed草稿JSON闭合、引用通过而显示新“全文正式完成”，completion仍未知。

新manual generation保存一次最小不可变`analysis_source_snapshot`（segments、duration、source_type、timestamp_source），并同时保存原full transcript digest与该最小snapshot digest；自动阶段继续用既有不可变source_snapshot。每个call保存`call_diagnostics`项：call_index、phase、plan_digest、source_snapshot_digest、实际source片段ID与字符范围、merge允许的引文范围、序列化请求字节/生效输入保护、provider白名单request/response诊断及validation_report。不为每call复制整份transcript/tokens；现有分块数、输出/部分结果大小保护仍约束保存。未获得旧call范围时标unknown，不能靠完整来源匹配追认merge或分块覆盖。

诊断独立保护固定为：最小来源snapshot最多16MiB（超过只省略完整诊断快照，保留摘要与明确缺口，绝不新增请求拦截、截断来源或改变原执行/严格校验）；单份详细validation_report最多2MiB；每generation新增诊断累计最多32MiB，检查包含snapshot、所有call、scope/merge allowed和报告；call数仍不得超过已有4095上限。每call至少保留紧凑的身份、完成/解析/校验状态、计数及`details_omitted_reason`，完整scope/locator/重复claim/quote优先作为可省略详情。超过详情预算时保留已生成的有界前缀、总计数、原point/citation索引及明确省略区间，不能静默截项、改索引、补真或改变原严格校验判定；原回答/事件历史不删除。正常的好项仍可直接读；超限未展开项可通过相同会话授权的本地只读诊断按point索引重算单项详情（每次仍2MiB上限），不调用provider，不写原历史。单项自身过大则明确`diagnostic_detail_limit`，原JSON仍可诊断查看。诊断附加失败不得把正式失败变成成功，也不得把正常回答拦截或吞掉。

manual常规turns/generation返回及SSE不得带内部analysis_source_snapshot、完整每call source/allowed范围或所有详细报告；与workflow.public现有剥离规则一致，仅返回来源身份、计数、紧凑call摘要和当前有界validation_report。额外公开诊断内容总量最多4MiB；超过时给固定省略原因并用已鉴权单项读取，不重复传输整份私人来源。来源快照与原始回答仅留本机，不进入交付证据。

## 设计三：结束证据与可选数字

provider的接口仍返回模型JSON；新增`last_response_diagnostics`，错误对象同样携带白名单诊断供分析层按call保存。每次调用重置，不能串用前一call元数据。

- 分开`model_finish_reason`、`transport_end`、`json_parse_status`。正常模型完成需要明确stop；只有DONE或闭合JSON不能证明完成。length、过滤、网络断流、字节/超时保护保持不同类别；length加完整JSON仍保留未完成状态。
- stop后允许消费usage尾帧；以DONE/正常EOF或有界尾读结束，不为等usage无限拖延。明确stop且JSON完整、只缺usage时不自动重发，usage保持未知。尾读超时/异常与模型结束证据分开记录，不能虚构使用量。保留现有stop后正常EOF兼容性。
- 白名单记录finish_reason、HTTP状态、传输结束方式、接收/回答字节数、可用非负整数usage字段、真实max_tokens是否发送及其值、JSON解析/引用校验状态。无数据字段保持未知。
- `max_output_tokens`新配置默认空，空值不发送max_tokens；现有用户保存的数值保留，未经触碰的设置不能因保存其他字段而清空。其他可选数字也允许初始空白；推荐值只作为placeholder/帮助，不自动填入。
- 区分显式`resource_overrides`和`effective_limits`：本地工程保护仍有内部默认，不把这些默认误显示成用户填写的模型配置。省略字段保留已有值，显式清空才移除覆盖。GET提供推荐/有效值只读信息；不得因GET、升级或离线重放改变存储的模型、目的地、token值或授权。

provider统一诊断名为`last_response_diagnostics`，错误同名属性；字段包括`model_finish_reason/transport_end/json_parse_status/http_status/received_bytes/answer_bytes/usage`，以及`request.max_tokens_sent/max_tokens`。usage仅允许已知非负整数token字段。分析层读取属性后绑定该call，不能改provider返回JSON结构。stop后尾读必须有界，尾帧缺失不捏造usage；只在明确stop及完整JSON成立时允许答案完成，尾读状态另记。

流状态机绑定本次请求唯一选中的choice（固定index=0，不拼其他choice）。首次明确stop后冻结该choice正文及首次结束证据；尾读只采已返回的白名单usage，绝不追加正文或用别的choice完成本答案。尾读上限为2秒、额外64KiB，且取剩余总时限/流预算的更小值；不增加stream_options等请求参数以索取usage。明确stop且完整JSON后，尾读EOF、超时或异常仅记transport_end，缺usage仍未知；取消始终取消，不能发布。尾读非空delta或冲突finish_reason记录协议异常，不能改写冻结答案/首次原因或伪造新完成证据，严格状态降为`inconsistent_stream`且保留未验证草稿，允许独立做来源匹配诊断。测试覆盖stop后额外正文、冲突原因、无限心跳、尾读取消及usage尾帧。

设置GET保留旧顶层生效数字以兼容调用者，新增`resource_overrides`（仅显式存储的数字）、`effective_limits`及`recommended_limits`。新辅助`merge_resource_overrides(existing,payload)`只处理DEFAULTS中的白名单：省略保留，显式null/空字符串移除，其他数值照既有范围校验；`budgets(overrides)`返回生效工程保护。前端只为发生编辑的数值发patch，初始无覆盖显示空白；旧版本存过的数字无法辨别其来源，继续显示并保留，禁止自动清除。推荐数字只是placeholder，不写入form或存储。

## 设计四：主界面与普通视频默认总结

主要操作附近只保留目标服务、发送文字范围与费用知情。重复资源说明和技术限制集中到默认折叠的诊断/高级详情，原始JSON也默认折叠。真实的仅开篇、部分覆盖、未完成、来源不足等语义仍直接可见。

已配置明确外发授权时，现有项目的“开启自动分析”按钮可作为本任务明确操作，移除其前重复勾选，但不改变后端目的地指纹、allow_text_upload、计划/来源绑定或幂等检查。导入时明确区分仅本地转写与转写后分析；纠错仍为额外可选操作，不默认开启。不改变凭据与安全设置、不新增暗中发送、不把查看/展开诊断变成请求。

默认总结问题改为普通视频主题、核心观点及其依据，按内容自然组织；仅在原文明示任务/下一步时列行动项，不适用则省略，不输出“无待办”占位。保留审核、质疑、自定义模板等功能与历史模板快照。改内置模板正文时版本递增，只影响新请求。界面默认选择需与后端/workflow约定一致。

## 并行写集与统一集成

通过方案审查后再派实施：

1. 字幕角色：新字幕投影模块及其单元测试；主集成人接app导出/播放器，原transcript不变。
2. 引用角色：逐条诊断模块、analysis/long_analysis/workflow/revalidation接线及相关测试，消费provider白名单诊断。不得改provider或前端文件。
3. provider角色：providers.py及其离线流测试，按上面的统一`last_response_diagnostics`契约；不改分析持久化或前端。
4. 界面角色：AnalysisPanel/WorkflowPanel/WorkflowContent/ApiSettings及analysis-actions、数值控件辅助与相关测试；不改main.jsx或后端。
5. 主集成人：共享数值覆盖辅助/接口约定、app.py、main.jsx、唯一OpenSpec/README/HANDOFF、原记录定位、集成/原生验证和最终封装。先解决共有契约，再启动依赖该契约的任务；各角色只写获分配文件，统一由主集成人检查合入提交。

analysis.py由引用角色唯一编辑，包括调用主集成人提供的merge_resource_overrides辅助和configuration字段接线；主集成人不并行改此文件。原始JSON按需展开及资源数字可空这两项限定契约，由本文件取代旧workflow-failure-and-opening-retention的默认展开、optional-model-parameters的资源必填要求；其他历史和凭据约束不变。

## 验收、预算与交付

只跑有意义的离线单元/组件/实际本地HTTP集成；禁用任何真实provider发送和ASR入口。源码测试只用公开合成数据，本地私人来源的离线检查只输出计数、索引、固定错误类别，不打印或上传全文。保存实际缺口，不能假造复现或按截图反推finish_reason。

- 字幕：中文句号/逗号、数字/英文/emoji、闭引号、空白、跨切点搜索、多字token、稀疏停顿、无词时间、短毫秒、重叠SRT/纯文本；断言父文本完全覆盖、时长有界、正时长无重叠、真实边界来自原词、近似明确。投影前后原transcript和source_digest/segment_id/纠错映射一致，旧任务动态导出无需重跑。
- 引用：指定段不匹配、未知ID、标点差异、句首多字、跨段拼接、坏项夹好项、merge越界、snapshot不同、无原始来源、多个call及仅分块。严格失败不被洗白；可读好项绑定明确来源，失败项保持原索引和定位；历史状态/原始草稿不改。
- 结束：相同闭合JSON搭配stop、length、仅DONE、EOF、网络/预算中断；UTF8和CRLF跨块；stop后usage；无usage未知；多call元数据隔离，输入保护和会话密钥反射门禁不放宽。
- 数字/界面：新数字留空、推荐不自动应用、未动历史设置不变、明确清空才移除、无需额外无关勾选；未授权/目的地改变/双击/取消/恢复不得增加请求。正式与部分结果直接可读，JSON默认折叠，查看诊断零外发。普通观点/课程/会议三类合成内容不强迫待办且保留真正行动项。
- 最终两名新独立代码审查；相关测试通过后构建独立程序包，用自有测试profile做真实桌面控件验收。只关闭自有QA窗口/后台，原用户实例/设置/历史保留。若8766未释放，必须报告具体阻塞，不伪称完成。
- 新包和公开/脱敏证据上传用户私有Drive，排除私人输入、转写、响应、密钥、证书与完整profile；实际下载回读按既有artifact SHA合同核对。给精确本机目录、启动文件、ZIP链接及哈希；区分离线重放通过、真实API未验证与近似字幕时间。

## 当前状态

第二轮需求和工程方案审查均PASS。字幕投影、逐条引用诊断/有界私有快照、provider完成证据、有界usage尾读、可选数字和阅读界面已实施。核心147项、provider相关101项及最后预算边界39项、UI37项、字幕41项及canonical ID补修3项、字幕HTTP4项和前端集成13项通过；Vite构建通过。上述套件有交集，不将其相加冒充独立总数。现有两名独立角色完成最终代码复核，发现point级失败原因未显示、turn列表4MiB累计诊断上限及inconsistent_stream固定错误映射三处接线遗漏；针对修复后后端24项、UI10项回归通过，主集成人逐处核对，不再新建审查循环。独立冻结/程序包和自有profile原生验收仍待固定版本交付凭据。

用户确认失败历史仍可见后，已通过现有原生UI只读取得两条实际安全JSON草稿；私人正文仅本机。按当前原转写做离线核对：10-point回答6条完全引用匹配、4条共5处不匹配；8-point回答6条完全匹配、2条共3处不匹配。原请求snapshot/source digest/finish_reason/usage仍缺，不能把当前来源核对追认为当时请求或断言截断根因。原文件哈希不变，没有新增外部API或ASR调用。

独立包沿用asr-trial的8766、应用身份和试用资料家族，程序目录/启动器及窗口标题明确标作“字幕与摘要修复”，不改变模型/ASR文件或迁移配置。用户当前实例不关闭；端口占用时原生启动验收须报告阻塞，不能附着用户后台冒充自有验收。
