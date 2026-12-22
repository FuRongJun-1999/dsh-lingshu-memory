# 可靠性与可观测性设计调研简报

## 范围与结论摘要

本简报聚焦通用软件服务的可靠性设计与可观测性：SLI/SLO 与错误预算、遥测、告警、故障处理、容量、恢复演练、事故响应与复盘、runbook。资料分为三类：Google SRE 书籍与工作手册属于大型组织的工程实践；OpenTelemetry、AWS SDK 的文档属于官方规范或产品文档；AWS Well-Architected、Azure Architecture Center、12-Factor、Release It! 与混沌工程原则属于权威工程指南或专业书籍。下文“必须/应当”是拟纳入组织规范的建议，并非这些来源原有的强制条款。

核心结论：第一，可靠性应以用户可感知的 SLI/SLO 定义，并以错误预算驱动发布与修复取舍，不能只看主机指标。[S01][S04] 第二，可观测性应在设计时就成为架构的一部分，在关键路径产生指标、日志、追踪，并通过上下文传播相互关联。[S09][S12] 第三，故障处理必须成套设计：截止时间、有限重试、退避与抖动、幂等、熔断、隔离、限流与降级要相互协调，否则会放大故障。[S06][S17][S23] 第四，告警应围绕用户症状与错误预算燃烧速率，而不是所有可能原因。[S02][S03] 第五，恢复能力必须通过 RTO/RPO、恢复策略、演练及无责复盘形成闭环。[S07][S16][S24]

## 关键发现

### 1. SLI、SLO 与错误预算

SRE 将 SLI 推荐为“好事件数/有效事件数”的比率（如成功 HTTP 请求/总请求），并要求明确分子、分母和统计窗口（滚动或日历窗口）。[S04] SLO 是附在 SLI 上的目标；追求 100% 目标会抑制变更速度和创新，因此应允许错误预算，并将其用于发布决策。[S01] 仅有 SLO 不够：错误预算策略须写明预算耗尽后的行动（如暂停功能发布、投入可靠性修复），由产品、开发与 SRE 共同批准，并记录指标实现、计算方式和目标依据。[S04]

### 2. 遥测与可观测性设计

OpenTelemetry 的稳定信号是 traces、metrics、logs、baggage；events 与 profiles 尚在开发或提案阶段。[S09] 上下文传播使跨服务信号可关联，默认采用 W3C Trace Context，调用方传递 trace ID 与 span ID。[S12] 日志数据模型定义时间戳、观察时间、TraceId、SpanId、严重级别、Body、Resource、Attributes 等字段，使日志可与追踪关联。[S14] 属性命名应优先采用语义约定，避免一地一名称。[S11] 可观测性良好的检验标准是：开发者排查问题时无需重新加埋点。[S13]

对用户可见服务，四黄金信号是延迟、流量、错误、饱和度；延迟要区分成功与失败请求，错误延迟也应观察。[S02] 日志应作为事件流写入标准输出，由执行环境采集与路由，应用不自行管理日志文件。[S22] 采样需要权衡：头部采样简单、便宜，但无法依据整条追踪的异常作决定；尾部采样可保留错误或高延迟追踪，却有状态、资源成本和供应商依赖，可混合使用并监控采样组件。[S10]

### 3. 故障处理、容量与降级

Release It! 将超时、熔断、舱壁、快速失败、卸载与背压列为稳定性模式，并讨论级联失败、线程阻塞、慢响应等反模式。[S25] 重试只应针对瞬时故障，且须确认操作幂等；对非瞬时错误立即失败，重试需有最大次数和退避。[S17] AWS SDK 文档的一种实现是 full jitter：delay = random(0,1) × min(cap, base_delay × 2^retry)，并以重试配额在广泛故障时快速停止重试。[S23] 仅指数退避仍可能同步重试，SRE 建议随机化退避并设进程级重试预算。[S06] 重试必须与限流协同：传播 429 与 Retry-After 等背压信号，使用有限重试与小的随机延迟，避免盲目重试导致重试风暴。[S19]

熔断器按失败阈值在 Closed、Open、Half-Open 之间切换；Half-Open 只放行有限探测，防止恢复期被流量打垮。[S18] 但若平台已提供重试、熔断或健康检查，应用层再加熔断可能增加不必要的复杂度，应按实际故障边界采用。[S18] 舱壁模式按依赖、租户或优先级隔离资源池，避免一个慢依赖耗尽共用连接池；代价是资源利用率与运维复杂度。[S20] 限流与背压应在过载前生效；SRE 还建议在接近过载时主动丢弃部分流量或降低功能质量，并定期演练降级路径，否则冷路径容易失效。[S06] 容量上应持续监控需求与利用率，按需扩缩并管理服务配额，而非一次性猜测容量。[S15] 健康检查应区分存活与就绪：深检查用于就绪并验证关键依赖；可选依赖不应导致实例被摘除，检查结果可适当缓存。[S21]

### 4. 恢复、事故响应与学习闭环

恢复目标须先定为 RTO 与 RPO。AWS 列出备份还原、预热、热备、多区域双活等策略，取舍是成本、复杂度与恢复目标，不应选择超出需要的严格等级；备份应复制到另一故障域。[S16] 恢复流程必须实际测试并尽量自动化，这是可靠性设计原则之一。[S15] 混沌工程同样主张先定义可量化的稳态，提出假设，注入现实故障变量并尝试推翻假设，而不是无目标地制造事故。[S24]

事故响应应事先约定严重级别、角色与渠道。SRE 实践设事故指挥官（IC）、沟通负责人与运营负责人，由 IC 协调，并使用有记录员的时间线台账记录行动、负责人和时间。[S05] 每个告警应有 playbook：说明严重性、影响、排查建议与缓解动作，并随环境变化更新；重复的确定性步骤应自动化。[S08]

重大事故后应按预先公布的标准触发复盘，例如超过阈值的用户可见中断或降级、任何数据丢失、值班工程师采取发布回滚或流量切换等干预。[S07] 无责复盘不等于不改进：它假设当事人基于当时可得信息善意行动，聚焦促成条件与系统缺陷；行动项须有负责人、跟踪编号、优先级和可验证的完成状态，经过评审、公开并跟踪关闭。[S07]

### 5. 设计流程与决策记录

建议把上述内容前置到设计阶段：先识别关键用户旅程和依赖，再定义 SLI/SLO、失败模式、超时与重试策略、幂等、降级与恢复目标、遥测和告警，并在设计文档或 ADR 中记录选择、备选方案、取舍、验证方式及未决风险。SRE 也要求记录 SLO 数值的理由和错误预算策略的审批记录。[S04] 这类记录应随负载与架构变化复核，而非一次性文档。

## 争议与边界

- 上述 Google SRE 的数字（如 99.9% 目标、多窗口燃烧率 14.4/6/1）是示例性起点，不是通用常数，需按流量、用户容忍度和值班能力校准。[S03]
- 四黄金信号面向用户可见服务，是只能测四个指标时的优先集，不能替代队列积压、消费延迟等按工作负载定制的指标。[S02]
- 头部或尾部采样、熔断器、舱壁与重试都有成本或复杂度；在没有共享资源瓶颈、平台已处理故障或操作不具备可重试语义时，不应机械引入。[S10][S18][S20]
- 无责复盘要求对事不对人，但仍须跟踪行动项是否完成；所引来源未给出故意违规、法律责任与绩效处理的统一边界，此处证据不足。[S07]

## 建议纳入规范的要求

R1（MUST）受管服务须有书面 SLI、SLO、统计窗口与错误预算，注明数据来源、计算公式和责任人；预算耗尽后的行动由产品、开发与运维共同批准并记录。[S01][S04]

R2（MUST）关键服务须在设计文档中标识关键用户旅程、依赖、故障域和失败模式，并逐项记录超时、重试、幂等、熔断、隔离、限流与降级的决策、备选方案和取舍；评审记录可追溯。

R3（MUST）所有网络调用须有有限截止时间；下游调用须传播剩余截止时间与取消信号；不得存在无界队列、无限重试或无上限并发。[S06]

R4（MUST）重试仅用于瞬时故障且操作可安全重试；须使用有上限的指数退避加随机抖动，并受重试预算或配额约束；不得对非重试错误或非幂等操作盲目重试。[S06][S17][S23]

R5（SHOULD）对持续依赖故障采用熔断并记录状态迁移；Half-Open 仅放行有限探测；平台已可靠提供同等能力时不重复实现。[S18]

R6（MUST）过载保护须包含限流、并发或队列上限、背压及降级或卸载策略；降级路径须有负责人和最近一次演练记录；不得只靠扩容应对所有过载。[S06][S19][S20]

R7（MUST）关键路径须产生 traces、metrics、logs 并相互关联：传播 W3C trace context，日志包含 trace_id/span_id；属性命名遵循语义约定；须覆盖四黄金信号及关键依赖。[S02][S11][S12][S14]

R8（SHOULD）日志按结构化事件记录（时间、严重级别、资源、消息与必要属性）并输出到标准输出由平台采集；不得将密钥或认证凭据写入日志。[S22]

R9（SHOULD）采样策略须书面化并监控采样丢失与采样队列；尾部采样不得在未评估状态、容量和成本时默认启用。[S10]

R10（MUST）分页告警须基于用户可见的 SLO 燃烧率或强先兆信号；采用多窗口多燃烧率作为起点，并区分 page 与 ticket；每个告警须有负责人、影响说明、runbook 链接和明确动作；无动作的告警应删除或改为工单。[S03]

R11（MUST）每个关键告警和重大故障场景须有 runbook，至少包含严重性与影响、判断条件、初步诊断、缓解或回滚或降级步骤、升级路径、恢复验证；并随架构或事故学习更新。[S08]

R12（MUST）须为关键数据和服务定义 RTO/RPO，选择与目标相称的恢复策略，将备份复制到不同故障域；须按计划做恢复演练并记录实际恢复时间与数据损失；未验证恢复的备份不得视为达标。[S15][S16]

R13（MUST）严重事故须启动预先定义的响应机制：指定事故指挥官、运营与沟通负责人，维护带时间戳的决策与行动台账，并按约定频率向相关方同步。[S05]

R14（MUST）满足触发标准的事故须在约定时限内完成无责复盘；复盘须含影响、时间线、促成条件、可验证行动项（负责人、优先级、跟踪编号、完成期限），并经评审、共享和跟踪关闭。[S07]

R15（MUST）上线前评审须逐项确认可观测性、告警、runbook、降级与回滚、容量及恢复演练证据；未满足项须记录为带负责人和到期日的风险接受决策，不得口头豁免。

## 建议的检查清单

设计评审：

- [ ] 关键用户旅程、SLI/SLO、统计窗口及错误预算不足时的行动是否明确？[S01][S04]
- [ ] 关键依赖、同步调用链、故障域、最坏延迟与重试放大是否已分析，超时与预算是否逐跳一致？[S06]
- [ ] 每个写操作是否具备幂等或去重机制？重试、熔断、限流、舱壁、降级和容量上限是否已设计并留痕？[S17][S19][S20]
- [ ] 遥测是否覆盖黄金信号与关键依赖？上下文传播、日志字段、采样、保留期、查询与仪表盘是否已设计？[S02][S12][S14]
- [ ] RTO/RPO、备份隔离和恢复演练安排是否明确？告警分级、runbook、事故角色和沟通渠道是否就绪？[S05][S08][S16]

上线前：

- [ ] 仪表盘和 SLO 告警已联调并实际通知到值班者；每条分页告警有可执行 runbook 和负责人。[S03][S08]
- [ ] 限流、降级、回滚以及禁用某个依赖的开关已演练，降级路径受监控。[S06]
- [ ] 最近一次恢复演练在本周期内，恢复时间与丢失数据有记录，备份成功有监控。[S15][S16]
- [ ] 容量测试与故障注入结果已评审，残余风险有负责人、到期日和批准记录。[S24]
- [ ] 值班表、升级路径、事故指挥与沟通渠道已确认，设计决策和取舍已存档。[S05]

## 来源

以下 25 个来源均在本次调研中实际访问并核对正文；部分 OpenTelemetry 文档页另访问了其 Markdown 镜像以读取正文，链接列为官方文档页。类型中的“官方文档/规范”指发布方的一手文档，不等于法律意义上的强制标准。

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Service Level Objectives（第 4 章），Google SRE Book | https://sre.google/sre-book/service-level-objectives/ | 工程书籍章节 | 错误预算、目标取舍 |
| S02 | Monitoring Distributed Systems（第 6 章），Google SRE Book | https://sre.google/sre-book/monitoring-distributed-systems/ | 工程书籍章节 | 四黄金信号、监控与告警 |
| S03 | Alerting on SLOs，Google SRE Workbook | https://sre.google/workbook/alerting-on-slos/ | 工程实践指南 | 燃烧率、多窗口多燃烧率、page/ticket |
| S04 | Implementing SLOs，Google SRE Workbook | https://sre.google/workbook/implementing-slos/ | 工程实践指南 | SLI 比率、窗口、错误预算策略与记录 |
| S05 | Incident Response，Google SRE Workbook | https://sre.google/workbook/incident-response/ | 工程实践指南 | 事故角色、指挥与沟通 |
| S06 | Addressing Cascading Failures，Google SRE Book | https://sre.google/sre-book/addressing-cascading-failures/ | 工程书籍章节 | 截止时间、重试预算、过载卸载、优雅降级 |
| S07 | Postmortem Culture: Learning from Failure，Google SRE Book | https://sre.google/sre-book/postmortem-culture/ | 工程书籍章节 | 无责复盘、触发条件、行动项与评审 |
| S08 | On-Call，Google SRE Workbook | https://sre.google/workbook/on-call/ | 工程实践指南 | 告警 playbook 内容与维护 |
| S09 | Signals，OpenTelemetry Docs | https://opentelemetry.io/docs/concepts/signals/ | 官方文档 | 遥测信号种类 |
| S10 | Sampling，OpenTelemetry Docs | https://opentelemetry.io/docs/concepts/sampling/ | 官方文档 | 头部与尾部采样的取舍 |
| S11 | Semantic Conventions，OpenTelemetry Docs | https://opentelemetry.io/docs/concepts/semantic-conventions/ | 官方文档 | 通用属性命名 |
| S12 | Context propagation，OpenTelemetry Docs | https://opentelemetry.io/docs/concepts/context-propagation/ | 官方文档 | W3C Trace Context 与跨服务关联 |
| S13 | Observability primer，OpenTelemetry Docs | https://opentelemetry.io/docs/concepts/observability-primer/ | 官方文档 | 可观测性、SLI/SLO、日志与 span |
| S14 | Logs Data Model，OpenTelemetry Specification | https://opentelemetry.io/docs/specs/otel/logs/data-model/ | 官方规范 | 日志字段与追踪关联 |
| S15 | Design principles，AWS Well-Architected Reliability Pillar | https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-principles.html | 云架构官方指南 | 自动恢复、测试恢复、横向扩展、容量与自动化 |
| S16 | REL13-BP02 Use defined recovery strategies to meet the recovery objectives，AWS Well-Architected Reliability Pillar | https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html | 云架构官方指南 | RTO/RPO 与灾难恢复策略取舍 |
| S17 | Retry pattern，Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/retry | 架构模式指南 | 瞬时故障、幂等、重试上限与退避 |
| S18 | Circuit Breaker pattern，Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker | 架构模式指南 | 三态熔断、Half-Open 探测、适用边界 |
| S19 | Rate Limiting pattern，Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/rate-limiting-pattern | 架构模式指南 | 节流、429/Retry-After、重试协同 |
| S20 | Bulkhead pattern，Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead | 架构模式指南 | 资源隔离、代价与适用条件 |
| S21 | Health Endpoint Monitoring pattern，Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/health-endpoint-monitoring | 架构模式指南 | 存活与就绪、深度依赖检查 |
| S22 | Logs，The Twelve-Factor App | https://12factor.net/logs | 工程方法论文档 | 日志作为事件流、标准输出 |
| S23 | Retry behavior，AWS SDKs and Tools Documentation Reference Guide | https://docs.aws.amazon.com/general/latest/gr/api-retries.html | 官方产品文档 | full jitter、重试配额与上限 |
| S24 | Principles of Chaos Engineering | https://principlesofchaos.org/ | 领域原则文档 | 稳态、假设与受控实验 |
| S25 | Release It! Second Edition，Michael Nygard / The Pragmatic Bookshelf | https://pragprog.com/titles/mnee2/release-it-second-edition/ | 专业书籍（出版社页） | 稳定性反模式与模式索引（超时、熔断、舱壁、卸载、背压） |

## 未覆盖/证据不足

- 未系统检索同行评审的实证研究，因此不给出 SLO、演练、复盘等做法的效应量；所引证据以规范、工程实践和专家经验为主。
- 未覆盖金融、医疗、航空等行业的法定可用性、连续性与审计要求；不同司法辖区的法定义务须另行核验。
- SRE 的角色设置与数值示例源自 Google 的规模与组织条件；迁移到小团队或不同组织结构的效果，所引来源没有对照证据。
- 可观测性后端选型、成本模型、遥测数据保留与隐私合规、采样偏差未系统覆盖；未从产品页面推断未写明的实现细节。
- 无责复盘与故意违规、法律责任、绩效追责的关系，所引来源未给出统一规定，证据不足。
