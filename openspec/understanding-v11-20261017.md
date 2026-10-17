# 听见1.1：整体理解、知识图与可靠开篇预览

## 授权、基线与边界

本轮唯一产品是SoundQuill听见。用户2026-10-17 08:41 UTC反馈并要求实施：引擎折叠可反复开关；查本次真实错误；中心思想、作者意图和整体定性结论先于分论点；短/中/长三档；保留论点引用树另有知识结构图；按停顿切分仍提供约1000字开头概括；精简排版和交互。历史团队树任务明确忽略。基线06e99841c8ffcd3f1ccae0dbe1189b0fc8de6f57，唯一工程树和分支codex/understanding-v11-20261017，目标产品版本1.1.0。

当前已核实用户运行MatureV1 06e9984，desktop PID166980、backend PID152912，08:31:48 UTC启动。禁止关闭此实例，先前关闭询问没有本次批准；不修改当前配置、凭据、数据库或历史。不读取/复制API key、会话capability、私人进程内存，不绕过401/访问拒绝，不再发跨线程消息。新增外部/付费模型调用0、ASR运行0、不识别大音频、不下载模型、不改变当前ASR模型/数字参数。只用公开/自有合成资料、保存响应和模拟provider做新测试；已有本地HTTP/TestClient不属于外部付费API，允许必要隔离集成验证。

采用OpenSpec + multi-agent：已分派UI命中、稳定预览、摘要结构、日志四个只读定位角色，全部gpt-6.1-sol high/xhigh；本文件统一共享契约后一次新需求/工程独立方案双审，按用户现有实施授权推进。写集分离，不新建另一计划或无界审查。最终一次代码/独立验收复核，定向修复仅重测受影响项。

## 已证实的问题与证据缺口

incremental_transcript.snapshot当前对descriptor.input_boundary直接返回空，pause-safe-v1的稳定字数因此为0；worker已有签名绑定的真实窗口plan及逐窗原子结果。不能仅删除guard，须验证变长窗口。opening_snapshot目前超过阈值仍等强句末，普通completed opening也缺少同attempt前缀修订核对。

当前结果严格库只保留points/uncertainty，概览组件只从原要点摘导航，不能凭空总结整篇或制造主题关系。因此新增结构须来自同次有来源的分析响应，不把首个分论点当整体结论，也不为图谱增加专门请求。

引擎是原生非受控details，静态未发现强制open或点击拦截；侧栏长表单/滚动和缺乏展开提示是风险，不预先认作根因。当前隔离1440宽真实pointer可反复开关；继续针对用户相近尺寸/键盘/重渲染验证，再做最小可达性修复。

目前常规、Store虚拟化及已知测试诊断均早于本次启动，不能据旧日志判定新错误。日志角色只保存候选路径/时间清单在工作树外，已向用户索取本次错误原文或资料目录。取得后只提取必要失败字段、时间、阶段、来源/请求标识与结束证据（存在才报告），先脱敏，不复制整份私人资料或上传。真实错误未知期间不做猜测性产品修复，最终明确其未验证状态。

## 摘要、分析与生成档位

points继续是唯一带来源的陈述库，原claim/citations与严格引用校验保持。新增可选attribution枚举author_claim/source_fact/analysis/unspecified，旧响应未给为unspecified；作者主张、资料事实和分析判断在显示中区分，不能因节标题自动提升为事实。

同一次响应可声明schema='understanding-v1'，附synthesis={central_idea:{point_indices:[0,...]},author_intent:{point_indices:[...]},overall_conclusion:{point_indices:[...]}}。索引是当前响应自身points的0-based整数，去重、有界、必须指向有效有引用的point。新结构有资料时中心思想和整体判断应非空，作者意图未明示可空；空points+uncertainty是明确无资料出口，不能为满足结构造结论。作者意图若来源为analysis则显示“分析推断”，只有author_claim可称“原文主张”，不将source_fact/unspecified自动叫作者明示。顶部用这些原claim作连贯整体阅读，下面保留全部分论点及引用。

新增knowledge_graph={nodes:[{id,parent_id:null|id,title,point_indices}],relations:[{source_id,target_id,relation,point_indices}]}。节点id唯一，父节点存在、无环；标题短且有界；每节点/关系至少绑定一个有效point。relation枚举supports/contrasts/causes/sequence/related，层级由parent_id表达。关系所指point必须包含该联系的陈述依据，不能仅用两个端点各有引用代替关系依据；来源核对证明引用存在，不作语义正确认证。没有可靠结构则不画图，不从相邻要点或词频编关系。明确最多200节点/400边，超限仅图谱不可用、合法points保留；长文按主题折叠/聚焦而非无限首屏渲染。

旧结果/旧pipeline3、4按原契约读取，不补写历史、不凭旧points编中心思想。新可选结构验证独立于原points门禁：不合法的结构部分明确标为不可用并在详情保留有界原因，已通过引用校验的points仍保留，不能静默伪造替代或自动重发。格式缺失时如实说明本次没有整体概括/知识结构，不能将分论点冒称总述。原points坏引用仍按原严格门禁处理。

新pipeline5在已有map/reduce请求内要求上述结构，每个map/merge的索引只引用其自身points；每次merge重新生成最终索引，不在后端简单拼接子报告局部索引。最终引用继续限定于已验证祖先引用，正式/开篇/已保留分块的范围由服务端已有状态决定，不采信模型自称全文。请求数沿用现有规划，n块至多2n-1次，不加专门总结/图谱/重试请求。

detail_level=short|medium|long，默认medium。只影响同次生成提示及计划/预览digest、幂等payload和生成快照，不改变任何max_tokens/资源设置。滑杆onChange只更新下一次生成选项，不发网络；显示简短“用于下次生成，已有回答不变”。下一次明确总结/分析/发送才按当前档位执行一次现有预览与提交，保留当前同意/目的地/来源/计划绑定和双击锁。工作流arm捕获同样选项（缺省medium），开篇/全文使用该快照，不在运行中被滑杆偷偷改变。

短档提示优先简短连贯整体概括和最关键依据；中档平衡整体思想、作者意图/判断和主要分论点；长档在来源内展开论证、知识联系、限定和不确定性。这是内容组织目标，不声称固定字数或token，也不改变资源参数。辅助结构有界错误统一存understanding_issues=[{section:'synthesis'|'knowledge_graph',code}]，不保存模型未核对的额外原文；可用部分保持schema='understanding-v1'，非法部分省略并明确诊断。workflow客户端选项采用detailLevel，发送到后台为detail_level。

## 知识图与阅读交互

保留观点→所引原文分支，新增独立“知识结构”视图，主题→子主题→知识联系实际图形来自已验证knowledge_graph。组件只读本地结果，不发模型请求。节点选择联动完整观点/来源；引用复用seek，原分析segment id和真实时间不变。支持真实pointer平移、缩放按钮/滚轮、复位/适应、键盘及来源跳转；图区与页面滚动职责明确，节点点击不被拖动吞掉，倍率有界且反复缩放拖动仍可用。长文默认有限展开、主题聚焦/展开/收起，不把200节点压成不可读缩略字，不丢失全部内容访问。未知结构给自然无数据状态，旧结果正常可读。

沿用现有品牌/局部样式，整体结论先于要点，减少重复标题/诊断/操作确认。引擎折叠采用明确可见状态与可达收起操作，鼠标、Enter、Space在多次展开/收起及输入重渲染后可靠，不仅检查DOM.click。不得为修折叠更改引擎路径/检测逻辑或保存现有数字值。

## 稳定文本、切分与约1000字预览

worker、模型、对齐、正式normalize及原canonical segment ID不改。只读增量模块为已知pause-safe-v1验证其签名、固定设置、真实窗口计划（连续index、0起点、相邻接续、有效正长/20秒上限、真实总尾帧、整数类型、attempt/descriptor/audio身份）并按真实begin/end读取连续已完成且摘要匹配的块；缺块/错签名/取消/退出门禁不能冒充稳定输入。fixed20继续原兼容路径。

已验证块的文字计数/累积先独立于阅读字幕切分计算，revision绑定attempt、checkpoint签名、真实已确认块/词内容，不因显示字幕参数变化。现有正式normalize用于可引用来源，不改时间或ID；若normalize不可用，文字/count仍可明确提供，但没有可靠来源segments时不能强造概括，给可读“来源暂不可用于分析”原因。阅读字幕布局本身不参与预览触发。

opening在稳定可引用文本约1000字触发一次。优先阈值之后完整强句末；无强句末时允许已有可靠分析来源segment边界后备，不裁切/重编号正式来源、不估时间。明确开头部分/provisional_scope，不能称全篇。每attempt现有一次预留机制保持；重复事件、重放、取消与晚到provider结果不得发布第二次/旧结果。

开篇的原始来源ID/text/start/end（必要时真实词时间）前缀在当前可用来源中须保持兼容。纯尾部追加、engine元数据和最终duration变化不失效；已使用前缀修订则取消/标过期opening、屏蔽其旧结果和晚到提交，reserved保留，不自动重发。普通completed开篇的GET/展示也核对来源。只过期开篇，不停止后续全文；全文仍按正式完整transcript独立一次分析。最终结果优先，兼容开篇可折叠衔接，不兼容开篇不可继续展示为当前结论。

## 唯一写集、共享接口与依赖

1. v11_ui_layout：TrialEngineSetup.jsx与折叠必要局部CSS（mature.css），相关新折叠UI/命中测试；不写UnderstandingView/main/analysis后端。先实际复现再最小修复。
2. v11_synthesis：新backend/understanding_schema.py、long_analysis.py、analysis.py及独立合成schema/档位/merge测试；如需summary.py通用validator变动先报root，避免扩大旧门禁。AnalysisPlan新增可选detail_level默认medium及pipeline5，旧3/4可重建；helper复用给前端投影契约。按上述独立结构校验，不让新增辅助图谱的格式错误吞掉已核对主points。
3. v11_preview：incremental_transcript.py、analysis_workflow.py及只相关workflow-client/useWorkflow的预览/arm detail_level接线和合成测试；不写long_analysis.py/analysis.py/worker/正式normalize。与synthesis的AnalysisPlan参数名detail_level共用；arm缺省medium，旧保留结果按其原pipeline重建，不强改旧digest。
4. v11_log_diagnosis：工程外脱敏错误证据与只读诊断；得到真实新错误后向root给证据/建议，由root分派一个不冲突写集，不能猜旧引用问题。没有数据时明确阻塞。
5. root唯一集成：UnderstandingView/understanding-model、新KnowledgeMap/纯布局模型/局部v11样式，AnalysisPanel/WorkflowContent/WorkflowPanel的整体概括与档位UI、main其他接线、版本1.1.0、README/HANDOFF、本单一OpenSpec、固定提交/独立EXE打包。API preview/submit的detail_level由root在手动客户端接线；workflow-client/useWorkflow由preview角色所有。
6. 两名全新需求/工程角色先对本文件完整契约一次有界独立方案复核，再复用独立验收与最终代码复核；不同模块作者不兼任唯一验收。不得重复开发或创建第二套工具框架，复用已有截图、冻结、来源验证与打包脚本。

## 验收与交付

用真实隔离浏览器输入验证折叠pointer/Enter/Space、summary可达；滑杆改变0请求，明确生成仅一次，档位绑定/重试/旧结果兼容；中心思想/作者意图/整体判断先于依据、区分归属，缺结构不编造；知识树多层/关系/长文聚焦、缩放/平移/键盘与来源定位；窄宽与长文本实际截图查看。模拟provider全规划保持调用数，无真实外部/付费API。

变长计划读取、999/1000、无强句末、切分显示变化不影响原来源、重复/修订/取消/晚到/正式全文优先、既有ASR/词时/ID不变用合成fixture验证。原错误在本机保留脱敏必要上下文，只有能复现且修复才称解决。按相关Python/Node/Rust检查、生产构建、一次独立最终复核后固定提交，生成独立本地EXE地址与实际验收证据，保留旧程序和用户历史。

当前8766占用，未经授权不关闭用户当前实例，不以非最终二进制冒称最终原生验收。可在随机端口冻结后台和自有fixture浏览器完成独立检查；若最终原生SaveAs/菜单仍因当前窗口无法做，明确列未验，沿用1.0原生文件代码不等于本轮已实际验收。无需等待Drive备份才交本机路径。

## 当前状态

只读定位完成/进行中，候选共有契约已整理；待两名全新方案复核。尚未开始产品实现，尚未定位本次新错误原文。用户当前窗口与数据保持。

只读实际UI证据补充：1440×960、960×540（设备比例2）、680×540、390×330（比例2）均通过pointer/Enter/Space及输入后重渲染的开/关。summary实际命中，未见覆盖；低高度表单滚动后summary滚出侧栏（960时bottom=-2.5，680/390时约-166），故实施为可达收起修复。工程方案审查已PASS，无需改共有契约；需求审查进行中。常规、Store包虚拟化及已知测试profile未找到本次启动对应日志，用户错误原文/路径问题待答。

两名本轮全新需求/工程方案复核均PASS。上述三档语义、图谱明确上限和UI实测是复核要求的范围内澄清，不新增功能、请求或资源设置。按用户明确实施授权开始三个实现写集与root集成；日志证据待补不阻塞其余实现，但不得声称本次未知错误已解决。

实施与唯一最终工程复核已完成，结论PASS。定向Python166/166、独立Python22/22（有交集）、最终全Node115/115通过，1.1.0生产构建与diff检查通过。旧3/4基线消息/coverage/digest冻结hash保持；worker/检查点/停顿helper/正式normalize/媒体完整性/原transcript无diff。新增辅助结构的已保存原因在UI作有限section/code映射，未知schema不投影内容，非法原型键和任意说明不进入展示。

实际自有隔离Edge输入17项通过：初始/缩小/放大/Ctrl滚轮后和900宽画布均按真实鼠标位移平移；点击画布获得焦点后方向键可用；节点选择、关系陈述和第二来源7秒引用定位到source-cue-1；三档滑杆改变请求数0，明确“总结”只执行一次preview与一次submit，二者short一致。四视口引擎pointer/Enter/Space、滚动可达、反复开关和重渲染均通过。媒体为缺失视频的合成fixture，证明原文定位焦点，不声称实际媒体播放成功；200节点访问由独立模型/渲染测试验证，不冒称200节点真实鼠标验收。

日志限定补查仅找到10/16普通R11的两条旧失败流程，代码http_error/analysis_failed，根级/开篇/全文error标量均未保存；不能归当前08:31启动的新错。用户回复可看到失败，但尚未提供当前错误原文或实际资料路径。晚到许可仅针对旧ASR试用，当前已是1.0.0主窗口，保持不动。最终EXE使用新版本目录，冻结后台随机端口验收与校验凭据独立生成；8766当前被占用，最终原生SaveAs/菜单/播放仍明确未验。

## 1.1.2 修订：14:54 实际验收未通过（本节覆盖前述生成与显示契约）

基线00ace09。实际运行桌面117368、后台42668均为1.1.0，文件哈希与交付一致，不能归咎用户开错版本。静态确认：旧JSON范例仍优先points；synthesis只是3组原要点索引，无法提供连贯整段总述；提示词明文允许省略knowledge_graph；新输出没有schema/图谱时缺项未显式记录；引用诊断重新构造points还会丢辅助结构。旧组件及手写完整fixture通过不等于真实生成与持久化链通过。当前本次错误与真实保存响应仍待实际资料路径，旧日志不能替代。

1. 新pipeline6采用独立完整JSON范例，不叠加旧points-only例子。schema=understanding-v2；points仍是唯一带来源的陈述库。overview={point_index:0}严格指向本响应一个已核对point，该point.claim必须是一整段自然连贯的话，串联本来源范围的中心思想、作者意图、主要论证和整体结论；意图不明须如实说，分析判断继续标attribution，不造动机。不得在前端把零散points或旧3栏目拼成总述，不增加专门生成请求或自动重试。
2. overview的point_index只接受一个非bool合法整数，所指claim非空且为一段（不接受标题、项目列表或多段），引用沿用原严格验证；无效只停用overview，合法points保留。knowledge_graph要求同次提供有依据的主题/子主题节点、parent_id层级和有依据的relations；无可靠联系可空relations并说明限制，不能为凑图造因果。结构限额200节点/400边，后端/前端一致拒绝自环。新请求缺overview/schema/graph均记有界understanding_issues，不默默按功能齐全展示。严格坏引用仍使主结果失败，原错误/草稿/来源上下文保留。
3. understanding-v1及旧结果继续按原结构读取，旧pipeline3/4/5的消息、coverage、digest与恢复路径精确保持；pipeline6新请求捕获相同short/medium/long档位，不改token/任何资源设置。手动及自动分析新请求都采用6，已保存旧响应不回写、不迁移、不自动重发。内置summary升至v3说明连贯总述/图谱目标；已有template_snapshot保持原样。
4. 第一屏顺序为连贯全文总述段落→实际知识图→全部观点与引用。不得以3个标题卡代替总述；旧v1三栏目收入可展开既有组织，不冒充新总述。只完成了请求但缺总述/图谱时，顶部明显写具体缺项和部分可用状态，保留有效观点，而非只把原因藏在底部或一律叫用户重新生成。图谱必须实际有节点，选中可查来源；已保存无图明确说无图。长树/缩放/来源原实现复用，不另起图组件。
5. 失败引用诊断的匹配要点不可升级为完整全文结论。若无经过严格索引/来源核对的辅助结构，只明确“本次仅能展示已匹配的要点；总述/知识结构未通过完整核对”，不能声称模型未返回或建议必然重发。若能安全保留结构，必须按原索引映射且所有所指points均已匹配，否则该部分不展示；不通过前端解析草稿绕过后端验证。
6. 唯一写集：synthesis角色负责understanding_schema/long_analysis/analysis及新后端测试（pipeline6/overview/缺项/旧5兼容）；ui_layout角色负责knowledge-model/SynthesisOverview/UnderstandingView/understanding-v11.css/WorkflowContent及必要UI回归，复用原KnowledgeMap；root负责analysis_workflow固定5→6及snapshot兼容、main/版本/README/HANDOFF/打包；requirements角色复用原独立两个测试文件做生成→严格校验→持久化→GET链回归和最终凭据核对；log角色只读本次实际版本/错误/真实响应最小脱敏证据。各写集不冲突。
7. 交付1.1.2独立目录。必须将保存响应字节、来源与结束证据在自有隔离资料中重放，经过生产provider解析/验证→SQLite→GET→最终冻结后台提供的dist渲染；不能直接把手写完整JSON塞给前端即宣称全链路通过。正常、旧记录、缺字段、截断、坏引用、坏辅助结构均验；实际用户保存响应尚未取得则明确该验收阻塞，不制造假真实fixture或称本次新错已修复。禁止付费API、ASR、读key、关闭当前窗口、覆盖历史或扩大安全权限。若最终原生因8766占用无法运行，明确列未验；最终资源浏览器重放也不冒充原生EXE验收。

补充实施与验收记录：当前代码已实现新pipeline6、总述单段、图谱、同页首屏顺序与明确一次“生成总述与知识图”路径。workflow补齐由用户工具栏动作创建绑定project的intent，待session/template加载后消费一次；切任务/导入等invalidateView清除未消费intent，防止以后仅打开旧记录触发请求。沿用原目的地/来源/计划绑定及同意检查，不读取即补发。实际本次用户响应仍缺；受控保存SSE回放五类输入通过生产provider→严格校验→SQLite→正式GET，明确不是用户响应。源码定向Python235项及独立46项（有交集）通过，最终Node131项与生产构建结果由独立交付凭据记录；源码工程审查PASS。最终冻结资源的首屏截图和实际用户记录回放仍是独立验收门禁，不能凭此段替代。

## 1.2.0 阅读布局修订（15:38用户反馈；覆盖旧图谱分页/默认聚焦策略）

用户认可1.1.2总结质量，本轮严格保持pipeline6、提示词、响应/保存/引用校验、ASR、原始文字/时间/稳定ID。本轮仅阅读投影和版本标识变化。先由独立美学总监查看本轮实际1180/1440/矮窗口截图，再由唯一UI作者实施，独立需求审查者验收，root唯一集成打包；均复用原实现与测试框架，不建另一套图谱或来源库。

知识图由原UnderstandingView的portal进入AnalysisPanel/WorkflowPanel内与chat-history同级的独立栏，原选择/seek闭包保留。默认40%、340–620px，正文至少420px、12px可pointer及键盘调整分隔。以可用阅读容器宽度判断，小于约800px时进入独立可开关图面板。最新回答默认所属图；主动打开历史切对应generation，关闭回最新；自动full优先、主动回看opening切开篇，partial只在主动选择明确块后展示，诊断/缺图不得残留旧图或升级全文范围。

取消默认12节点裁断；上限内200节点可进入结构。默认完整fit当前展开几何并四边留白，允许低于25%缩放，不再强制100%造成裁图。fit状态尺寸/主题/结构变化重算；主动pan/zoom切manual，普通选择/正文滚动/重渲染不复位，尺寸变化保中心，主动展开后fit新结构，显式适应回fit。密图完整结构与逐字可读的取舍以明确放大/聚焦动作解决，不能隐藏节点伪称全图可见；折叠明确隐藏数量。去关系/证据视觉虚线，层级实线和原有关系/依据按钮保留。层级用低饱和根主题色、位置、标记及字重，选择另有轮廓，不单靠颜色。

显示投影将分析段落/标题/列表/表格、总述、图节点及引用的seg六位ID变为当前已知来源的真实时间或实际原文顺序。显式source_locator拥有时间权，缺time不可借模型time补齐；未知来源只标片段编号与待核，不制造可信跳转。原始响应/诊断JSON/代码块/导出/原转写保持原值，所有数据keys与seek目标仍原ID/可靠时间，不改引用校验结论。

验收以相同已保存合成总述前后截图、鼠标/键盘输入、完整节点边界几何、正文滚动/面板调宽/窄屏/长标题密树、来源时间与无时间跳转、历史与失败切换为准。DOM节点数不能证明fit通过。无真实付费API、密钥读取或当前用户窗口变动；8766若仍占用，最终冻结dist和随机端口后台验收不冒充原生EXE窗口验收。固定提交、独立目录EXE/ZIP与哈希交付，原生未验如实列出。
