# 接口、数据与状态设计调研简报

## 范围与结论摘要

本简报覆盖对外接口的契约、版本演进、幂等、错误语义、集合查询、数据所有权与一致性、模式迁移、事务与并发、状态与不变量、缓存及事件接口，面向通用开发规范，不绑定特定组织。

主要结论：一，契约须先于实现并以机器可读文件受控，经评审与测试验证 [S05][S08][S09][S15][S25]。二，已发布接口默认保持源代码、线格式与语义兼容；破坏性变更只能进入新主版本或按“扩展—迁移—收缩”实施 [S02][S05][S06][S07][S22]。三，重试、并发与部分失败是常态，写操作须明确幂等语义、条件写、稳定错误码与重试边界 [S01][S03][S07][S11][S17][S19]。四，数据须有唯一所有者；跨服务一致性依赖事务性发件箱与幂等消费，事件、缓存和模式演进须纳入契约治理 [S12][S16][S18][S20][S23][S24]。

## 关键发现

### 设计流程与契约
Zalando 将 API First 列为工程原则：编码前用标准描述语言定义接口，并在早期取得同行和客户端开发者评审（规则 100、101）[S05]。Azure 指南要求接口变更接受治理评审，具体组织安排属组织实践 [S01]。OpenAPI 描述接口表面与语义，Schema Object 以 JSON Schema 2020-12 为基础 [S08]；JSON Schema 以 type、enum、required 等关键字约束实例 [S09]。事件驱动接口用 AsyncAPI 以协议无关的机器可读文件描述消息、通道与操作 [S15]。Nygard 主张对影响结构、非功能特性、依赖或接口的决策逐条留存 ADR，记录背景、决策、状态与全部后果（含负面），被替代者保留并引用替代记录 [S25]。因此流程应包含“约束与不变量→契约与数据模式→版本与一致性取舍→ADR→评审→实现与测试”，而非只写接口字段。

### 兼容性、版本与弃用
AIP-180 区分源代码、线格式与语义兼容：同一主版本内旧客户端须能连接新服务；新增必填请求字段、删除或重命名组件、改变字段类型（即使线兼容）、改变默认值或序列化、改变取值格式或构造算法及可观察语义，均属破坏性变更；资源名即使跨主版本也不得改变 [S02]。SemVer 规定不兼容变更升主版本、兼容新增升次版本、兼容修复升修订号，已发布内容不得修改 [S10]。API 方案并不统一：Azure 要求每次请求携带日期型 api-version 查询参数，路径不得含版本段；Stripe 按月发布无破坏性变更的版本，每年两次发布可含破坏性变更的主版本，客户端固定版本并可先测试，Webhook 用端点配置的版本 [S01][S06]；Kubernetes 按稳定性分级，GA 版本在主版本内不删除，beta 在引入后 9 个月或 3 个次版本内（取较长者）进入弃用，弃用后再经同样期限停止服务；alpha 可随时移除 [S21]。弃用应有替代方案、日期和用量监测 [S05]；Sunset 响应头用未来 HTTP 日期提示资源可能停止响应，客户端仅视其为提示 [S14]。

迁移采用并行修改（扩展—迁移—收缩）：先同时支持新旧形态，再迁移调用方，最后删除旧形态 [S22]。模式注册中心在接收新版本前校验兼容性：BACKWARD 指新模式可读旧数据，FORWARD 指旧模式可读新数据，FULL 指双向均可，TRANSITIVE 指对全部历史版本检查；默认 BACKWARD，Protobuf 最佳实践为 BACKWARD_TRANSITIVE [S20]。

### 幂等、错误与分页
RFC 9110 规定 PUT、DELETE 及安全方法幂等，客户端对非幂等方法不应自动重试，除非能确认语义 [S11]；POST 创建与动作调用通常不天然幂等 [S01]。Stripe 与 AWS 的共同做法是由调用方生成唯一键，服务端保存首次执行结果与请求参数，同键同参重试返回相同或语义等价的结果，同键异参返回校验错误；Stripe 在 API v1 中保存首次响应（含 500）、键至少保留 24 小时并比对参数，AWS 强调迟到重试仍守原契约 [S07][S17]。Azure 支持 OASIS Repeatable Requests 头集合，要求跟踪窗口至少 5 分钟 [S01]。保留时长与并发冲突处理属实现策略，须在契约中说明。

错误须同时服务程序与人。RFC 9457 的 problem details 以 type 为主标识，可含 title、status、detail、instance 及扩展成员，detail 不应被程序解析 [S13]。AIP-193 要求使用规范错误码，并在 details 的 ErrorInfo 中给出 reason、domain 与 metadata 供程序判断；message 面向开发者、简短可行动，不应假定读者了解内部实现 [S03]。Azure 要求错误码响应头与响应体一致，顶层错误码属于契约 [S01]。

集合接口应在首版提供分页；Zalando 要求必须支持分页，优先游标而非偏移，使用分页链接并避免总数计数 [S05]。Azure 用 nextLink 翻页，末页省略，并要求文档声明无快照时跨页可能重复或遗漏；事后加分页属破坏性变更 [S01]。

### 数据、事务、状态与缓存
Azure 架构中心要求服务各自拥有私有数据存储，其他服务不得直接访问，只能经 API 或事件获取；需要强一致时指定唯一事实来源，其余副本仅最终一致 [S24]。事务性发件箱把业务对象与待发事件写入同一数据库事务，由独立工作者投递；它保证至少一次投递而非恰好一次，去重窗口有限，消费者仍须幂等 [S18]。PostgreSQL 文档说明：读已提交下连续查询可能看到不同快照；可重复读使用稳定快照，但并发更新会报序列化失败，应用须重试整个事务；可串行化亦然 [S19]。并发写可用 ETag 与 If-Match，版本不匹配返回 412，ETag 优于秒级修改时间 [S01][S11]。

状态字段应由服务端维护且只读，仅经具名迁移方法改变；非法迁移返回 FAILED_PRECONDITION，文档应提醒枚举可能新增值 [S04]。业务不变量应在写入边界校验，并与状态变更在同一原子事务内生效；状态机的每条边应有允许与拒绝用例。

Cache-Aside 未命中时回源并回填，写入时先更新数据源再失效缓存；写后读取间有短暂陈旧窗口，该模式不保证强一致，也不适合共享缓存中的敏感数据 [S23]。HTTP 缓存须按 RFC 9111 的存储条件与失效规则处理，非安全方法成功后应使目标 URI 的已存响应失效 [S12]。

### 事件与异步接口
事件是接口的一部分：Zalando 要求定义并注册事件类型，标明所有者与兼容模式，事件模式遵循语义化版本，每类事件有唯一标识；消费方必须容忍重复并支持幂等、尽力容忍乱序，按需显式声明顺序 [S05]。CloudEvents 规定事件必备 id、source、specversion、type；生产者须保证每个不同事件的 source 与 id 组合唯一，重发的重复事件可沿用同一 id，消费方可据此识别重复 [S16]。结合发件箱的至少一次投递，事件接口须写明“可重复、可能迟到、按分区有序”，并以 AsyncAPI 描述消息契约 [S15][S18]。

## 争议与边界

一，版本位置无统一答案。Zalando 要求媒体类型版本化并禁止 URL 版本化，Azure 用必填查询参数，Stripe 用日期版本头或账户默认 [S01][S05][S06]。选择取决于网关、缓存、SDK 与客户结构，规范应要求项目选定一种并保持一致，而非照搬厂商。二，兼容判定的范围取决于承诺面。AIP-180 承认兼容判断含裁量，并指出仅由同团队调用、可强制同步升级的封闭 API 应另行考虑自身兼容要求 [S02]。响应枚举新增值在 AIP-216 中不算破坏性变更，但会使把未知值落入 else 的客户端出错，因此须在文档提醒并测试未知值 [S04]。三，强一致需显式取舍。Azure 建议在可行处优先最终一致，仅在强一致处指定单一事实来源 [S24]；发件箱把一致性转为“至少一次投递加幂等消费” [S18]；缓存只提升读性能，不能作为事实来源 [S23]。四，模式兼容方向取决于角色：BACKWARD 面向新消费者读旧数据，FORWARD 面向旧消费者读新数据，历史回放需传递性检查，应按消费者演进速度选择 [S20]。SemVer 面向带版本的包或接口，不等同于运行中 API 的 URL 或日期版本方案 [S10]。

## 建议纳入规范的要求

R1（契约先行，MUST）：对外接口在编码前提交机器可读契约（HTTP 用 OpenAPI，事件用 AsyncAPI，数据结构用 JSON Schema），经非作者评审，并与实现、契约测试同仓版本化 [S05][S08][S09][S15]。
R2（决策记录，MUST）：数据所有权、一致性级别、版本方案、幂等保留与破坏性迁移的决定须有 ADR，写明备选、取舍、负面后果、状态和负责人；被替代者保留并引用替代记录 [S25]。
R3（兼容门禁，MUST）：每个变更须按书面判据分类；不兼容变更不得进入已发布主版本。CI 须对契约做差异检查，拦截新增必填字段、删除字段、类型或格式变化、默认值与语义变化。
R4（版本与弃用，MUST）：接口须有文档化的版本标识与稳定性级别；弃用须公布替代项、日期，附带 Deprecation/Sunset 或等效标记并监测用量，满足迁移条件后方可移除 [S14][S21]。
R5（迁移，MUST）：破坏性变更须有“扩展—迁移—收缩”计划：新旧形式并行，旧接口保持可用，按用量确定退出条件，并附回滚方案 [S22]。
R6（幂等，MUST）：创建资源或有副作用且可重试的 POST 须接受调用方幂等键；服务端须原子记录键、请求摘要与结果；同键同参返回首次或语义等价结果，同键异参返回校验错误；保留期与并发行为须成文 [S07][S17]。
R7（条件写，MUST）：可更新资源须支持 ETag 与 If-Match，过期版本返回 412，不得静默覆盖并发更新 [S01][S11]。
R8（错误，MUST）：错误须有稳定机器码、可读消息与正确 HTTP 状态；需要重试时给 Retry-After；不得泄露堆栈或内部标识；机器码字段属契约，变更须过兼容评审 [S01][S03][S13]。
R9（分页与过滤，MUST）：可能增长的集合从首版分页，游标不透明，设默认及最大页大小，对非法游标或未知过滤参数返回明确错误；可过滤、排序字段须白名单化并文档化；总数不保证强一致 [S01][S05]。
R10（所有权，MUST）：每类数据只有一个写入所有者；其他服务不得直连其存储；跨服务副本须标明同步方式与最大陈旧预期 [S24]。
R11（事务与并发，MUST）：需原子的多步写入须在同一数据库事务提交；选定隔离级别须记录其异常，并对序列化失败重试整个事务；不得用“先查后写”替代唯一约束或条件写 [S19]。
R12（模式迁移，MUST）：数据库变更须先加兼容字段或类型，回填并双读双写，验证后再加非空约束，最后删除旧字段；事件模式须选 BACKWARD、FORWARD、FULL 及是否传递，并由 CI 或注册中心校验 [S20]。
R13（状态机，MUST）：有状态资源须列出状态、允许的迁移、触发命令、终态及非法迁移错误码；状态只由服务端经具名迁移维护，禁止通过通用更新改写；须测试未知枚举值 [S04]。
R14（事件，MUST）：事件须含唯一 id（至少 source+id）、类型、版本、发生时间与业务键；发布须与业务写入同事务提交或走发件箱；消费方必须按事件 id 去重且幂等，只有同一分区键内才可假设有序，并须说明重试与死信 [S16][S18]。
R15（缓存，SHOULD）：缓存只存可重建的派生数据；须定义含租户与权限域的键、有效期、失效策略与可接受陈旧；写入成功后失效相关条目；不得缓存未受控敏感数据；回源失败不得静默返回过期数据 [S12][S23]。

## 建议的检查清单

- [ ] 契约、实现、测试同变更；OpenAPI、AsyncAPI、JSON Schema 校验通过；错误、分页、幂等、鉴权、版本均有示例。
- [ ] 兼容性差异报告已审阅；破坏性变更仅在新主版本，并附迁移与回滚方案。
- [ ] 关键取舍有 ADR，含备选方案与负面后果。
- [ ] 幂等测试覆盖同键重放、同键异参、并发重复、已生效但响应丢失；保留期与文档一致。
- [ ] 并发测试覆盖双写同资源仅一个成功、序列化失败后整事务重试成功。
- [ ] 迁移演练验证旧客户端读新数据、新客户端读旧数据均可；回填可重入。
- [ ] 状态机每条合法/非法迁移及不变量破坏均有测试。
- [ ] 事件契约通过兼容性检查；重复、乱序、迟到投递测试通过。
- [ ] 弃用接口有替代文档、响应头、用量看板与移除条件。
- [ ] 缓存测试覆盖未命中回源、写后失效、TTL 过期与敏感数据不入缓存。

## 来源

以下链接均于 2026-12-20 实际访问并读取；来源表不计入正文字数。

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Microsoft Azure REST API Guidelines / Microsoft | https://raw.githubusercontent.com/microsoft/api-guidelines/vNext/azure/Guidelines.md | 厂商工程规范 | 版本参数、错误契约、条件写、分页、幂等头与治理评审 |
| S02 | AIP-180: Backwards compatibility / Google | https://google.aip.dev/180 | 厂商设计规范 | 源代码、线格式、语义兼容及破坏性变更判据 |
| S03 | AIP-193: Errors / Google | https://google.aip.dev/193 | 厂商设计规范 | 规范错误状态、ErrorInfo 机器可读字段与消息要求 |
| S04 | AIP-216: States / Google | https://google.aip.dev/216 | 厂商设计规范 | 状态只读、具名迁移方法、非法迁移与枚举扩展 |
| S05 | Zalando RESTful API and Event Guidelines / Zalando SE | https://opensource.zalando.com/restful-api-guidelines/ | 企业开源工程规范 | API First、兼容与弃用、分页、幂等、事件规则 |
| S06 | Versioning / Stripe API Reference | https://docs.stripe.com/api/versioning | 厂商 API 文档 | 日期版本、月度兼容发布与年度主版本策略 |
| S07 | Idempotent requests / Stripe API Reference | https://docs.stripe.com/api/idempotent_requests | 厂商 API 文档 | 幂等键生成、结果保存、参数比对、过期与并发 |
| S08 | OpenAPI Specification 3.1.1 / OpenAPI Initiative | https://spec.openapis.org/oas/v3.1.1.html | 开放规范 | 接口描述文档、Schema Object 与 JSON Schema 关系 |
| S09 | JSON Schema Validation, Draft 2020-12 / JSON Schema | https://json-schema.org/draft/2020-12/json-schema-validation.html | 开放规范草案 | 数据结构校验关键字与实例验证 |
| S10 | Semantic Versioning 2.0.0 / Tom Preston-Werner | https://semver.org/ | 社区规范（事实标准） | 主次修订号语义与已发布版本不可变 |
| S11 | RFC 9110: HTTP Semantics / IETF | https://www.rfc-editor.org/rfc/rfc9110.html | IETF 标准 | 安全与幂等方法、重试限制、条件请求 |
| S12 | RFC 9111: HTTP Caching / IETF | https://www.rfc-editor.org/rfc/rfc9111.html | IETF 标准 | 缓存存储条件、Vary 与非安全方法后的失效 |
| S13 | RFC 9457: Problem Details for HTTP APIs / IETF | https://www.rfc-editor.org/rfc/rfc9457.html | IETF 标准 | 问题详情字段、type 主标识与扩展成员 |
| S14 | RFC 8594: The Sunset HTTP Header Field / IETF | https://www.rfc-editor.org/rfc/rfc8594.html | IETF 信息类文档 | 用 Sunset 响应头公布资源停止响应时间 |
| S15 | AsyncAPI Specification 3.0.0 / AsyncAPI Initiative | https://raw.githubusercontent.com/asyncapi/spec/v3.0.0/spec/asyncapi.md | 开放规范 | 消息驱动接口的协议无关机器可读描述 |
| S16 | CloudEvents Specification 1.0.2 / CloudEvents（CNCF） | https://raw.githubusercontent.com/cloudevents/spec/v1.0.2/cloudevents/spec.md | 开放规范 | 事件必备属性、source 与 id 唯一性及重复识别 |
| S17 | Making retries safe with idempotent APIs / Amazon Builders' Library（AWS） | https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ | 厂商工程指南 | 调用方请求标识、语义等价响应、异参校验与迟到重试 |
| S18 | Implement the Transactional Outbox Pattern by Using Azure Cosmos DB / Microsoft | https://learn.microsoft.com/en-us/azure/architecture/databases/guide/transactional-out-box-cosmos | 厂商架构指南 | 同事务写业务与事件、至少一次投递、消费幂等 |
| S19 | PostgreSQL 19 Documentation: 13.2 Transaction Isolation / PostgreSQL Global Development Group | https://www.postgresql.org/docs/current/transaction-iso.html | 数据库官方文档 | 隔离级别、快照差异、序列化失败与整事务重试 |
| S20 | Schema Evolution and Compatibility for Schema Registry / Confluent | https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html | 厂商技术文档 | BACKWARD/FORWARD/FULL/TRANSITIVE 定义与默认策略 |
| S21 | Kubernetes Deprecation Policy / Kubernetes | https://kubernetes.io/docs/reference/using-api/deprecation-policy/ | 开源项目官方政策 | 按 GA、beta、alpha 稳定性分级的弃用与移除期限 |
| S22 | Parallel Change / Martin Fowler（作者 Danilo Sato） | https://martinfowler.com/bliki/ParallelChange.html | 个人署名工程实践 | 扩展—迁移—收缩三阶段并行修改 |
| S23 | Cache-Aside Pattern / Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | 厂商架构指南 | 按需回填、写后失效、陈旧窗口、敏感数据边界 |
| S24 | Data Considerations for Microservices / Microsoft Azure Architecture Center | https://learn.microsoft.com/en-us/azure/architecture/microservices/design/data-considerations | 厂商架构指南 | 服务私有数据、禁止直连、单一事实来源与最终一致 |
| S25 | Documenting Architecture Decisions / Michael Nygard（Cognitect） | https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions | 个人署名工程实践 | ADR 的背景、决策、状态、后果与替代关系 |

## 未覆盖/证据不足

所引材料以标准、厂商指南与工程实践文章为主，缺少比较不同规范实施效果的对照实证。幂等键保留期、游标有效期、弃用窗口的数值多为产品策略，无通用最优值，应由风险与迁移成本决定；本文未覆盖 GraphQL、gRPC 的专属演进规则、多租户授权对缓存键的影响及遗留共享数据库的拆分路径。
