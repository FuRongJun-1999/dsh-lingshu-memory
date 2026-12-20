# 来源总表

本文件登记本规范与全部调研简报引用的外部来源，说明每项来源的出处、类型与用途。访问日期：2026-12-20。所列 URL 均在该日由调研代理实际打开或下载核验（部分 PDF 以标准机构官方预览或作者副本读取，付费墙页面以可读摘要或作者副本核对）；链接可用性可能随外部站点变化。

## 使用说明

- 各章「依据」直接链接到该章的关键来源；完整的逐条来源、关键发现与证据边界见对应的 `research/` 调研简报。
- 各调研简报内部使用自己的 S01、S02… 编号，只在该简报内有效。本表使用全局编号 `SRC-NNN`；同一 URL 跨主题出现时只登记一次，标题、类型取首次出现处的表述，并在「用途」后列出其他主题。
- 「类型」记录来源属性：标准、官方规范、官方文档、同行评审论文、工程指南、厂商实践、社区项目、预印本等。它不等于对任何项目都具有强制力，也不直接表示证据强度；实证研究的分级与局限详见[实证证据登记册](<research/empirical-evidence-register.md>)。
- 规范条目与来源的关系是支撑而非逐字引用：强制条款还须按本规范的适用性规则和项目约束落地。
- 核验：2026-12-20 对全部 306 个 URL 做自动请求检查，295 个返回 2xx；11 个 ACM DOI 链接对自动请求返回 403（站点反爬），其 DOI/文献信息已由调研代理通过出版社摘要、作者副本或 OpenAlex 元数据核对。失效或需要新增时，保留旧记录并标注失效日期，不静默删除；新增来源须实际访问核验并同步更新相关章节与简报。

## 统计与主题索引

本表去重后共登记 **299** 个来源；各调研简报的来源记录合计 **314** 条（含跨主题重复）。

| 主题 | 调研简报 | 本主题来源数 |
|---|---|---|
| 01 原则 | [principles-and-philosophy.md](<research/principles-and-philosophy.md>) | 22 |
| 02 设计 | [design-and-architecture.md](<research/design-and-architecture.md>) | 22 |
| 03 接口、数据与状态设计 | [api-data-and-state-design.md](<research/api-data-and-state-design.md>) | 25 |
| 04 代码 | [code-quality-and-style.md](<research/code-quality-and-style.md>) | 25 |
| 05 测试 | [testing-and-verification.md](<research/testing-and-verification.md>) | 25 |
| 06 评审 | [code-review-and-collaboration.md](<research/code-review-and-collaboration.md>) | 24 |
| 07 文档 | [documentation-and-writing.md](<research/documentation-and-writing.md>) | 25 |
| 08 安全 | [security-privacy-supply-chain.md](<research/security-privacy-supply-chain.md>) | 25 |
| 09 交付 | [delivery-versioning-and-operations.md](<research/delivery-versioning-and-operations.md>) | 25 |
| 10 可靠性 | [reliability-and-observability.md](<research/reliability-and-observability.md>) | 25 |
| 11 Skill | [agent-skill-authoring.md](<research/agent-skill-authoring.md>) | 21 |
| 12 项目基线 | [open-source-contributor-guides.md](<research/open-source-contributor-guides.md>) | 25 |
| 实证证据 | [empirical-evidence-register.md](<research/empirical-evidence-register.md>) | 25 |

## 来源（按主题首次出现排序）


### 01 原则

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-001 | On the Criteria To Be Used in Decomposing Systems into Modules — David L. Parnas / CACM | <https://wstomv.win.tue.nl/edu/2ip30/references/criteria_for_modularization.pdf> | 原始论文 PDF（镜像） | 信息隐藏、模块按变化决策划分 |
| SRC-002 | No Silver Bullet—Essence and Accident in Software Engineering — Frederick P. Brooks, Jr. | <https://courses.cs.duke.edu/compsci408s/spring13/readings/no_silver_bullet.pdf> | 原始论文 PDF | 本质与偶然复杂度、无银弹 |
| SRC-003 | Out of the Tar Pit — Ben Moseley, Peter Marks | <https://moss.cs.iit.edu/cs100/papers/out-of-the-tar-pit.pdf> | 技术论文 PDF | 对本质复杂度的反驳、状态与控制 |
| SRC-004 | Modular Design — John Ousterhout, CS 190 Lecture Notes, Stanford | <https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=modularDesign> | 作者讲义 | 深模块、抽象、信息泄漏、classitis；深模块、信息隐藏、接口注释、拒绝 classitis（另见：04 代码） |
| SRC-005 | Managing Complexity — John Ousterhout, CS 190 Lecture Notes, Stanford | <https://web.stanford.edu/~ouster/cgi-bin/cs190-spring15/lecture.php?topic=complexity> | 作者讲义 | 复杂度积累、设计目标、持续改进 |
| SRC-006 | The Wrong Abstraction — Sandi Metz | <https://sandimetz.com/blog/2016/1/20/the-wrong-abstraction> | 作者文章 | 错误抽象、恢复重复 |
| SRC-007 | Choose Boring Technology — Dan McKinley | <https://boringtechnology.club/> | 作者演讲/文章 | 创新代币、总拥有成本、已知失败模式 |
| SRC-008 | The Rise of Worse is Better — Richard P. Gabriel | <https://www.dreamsongs.com/RiseOfWorseIsBetter.html> | 作者原文（节选） | 两种设计哲学的对比及自我限定 |
| SRC-009 | Basics of the Unix Philosophy — Eric S. Raymond, The Art of Unix Programming | <http://www.catb.org/esr/writings/taoup/html/ch01s06.html> | 作者著作章节 | Unix 设计规则、McIlroy 三条 |
| SRC-010 | RFC 1122 — Requirements for Internet Hosts — R. Braden (ed.), IETF | <https://www.rfc-editor.org/rfc/rfc1122.html> | 互联网标准 | 鲁棒性原则的经典表述 |
| SRC-011 | RFC 9413 — Maintaining Robust Protocols — M. Thomson, D. Schinazi, IAB | <https://www.rfc-editor.org/rfc/rfc9413.html> | IETF 信息性文档（共识） | 过度宽容的风险、主动维护 |
| SRC-012 | EWD447: On the role of scientific thought — Edsger W. Dijkstra | <https://www.cs.utexas.edu/~EWD/transcriptions/EWD04xx/EWD447.html> | 作者手稿转录 | 关注点分离的原意 |
| SRC-013 | You're NOT gonna need it! — Ron Jeffries | <https://ronjeffries.com/xprog/articles/practices/pracnotneed/> | 作者文章 | YAGNI 原始表述 |
| SRC-014 | Yagni — Martin Fowler | <https://martinfowler.com/bliki/Yagni.html> | 作者文章 | YAGNI 的条件、与可演化设计的关系 |
| SRC-015 | Design Principles and Design Patterns — Robert C. Martin | <https://staff.cs.utu.fi/~jounsmed/doos_06/material/DesignPrinciplesAndPatterns.pdf> | 原始论文 PDF | OCP、LSP、ISP、DIP 等 |
| SRC-016 | The Single Responsibility Principle — Robert C. Martin | <https://blog.cleancoder.com/uncle-bob/2014/05/08/SingleReponsibilityPrinciple.html> | 作者文章 | SRP 的原意与变化原因 |
| SRC-017 | Solid Relevance — Robert C. Martin | <https://blog.cleancoder.com/uncle-bob/2020/10/18/Solid-Relevance.html> | 作者文章 | 作者对 SOLID 相关性的辩护 |
| SRC-018 | The Evils of Duplication — Andrew Hunt, David Thomas, The Pragmatic Programmer | <https://flylib.com/books/en/1.315.1.22/1/> | 图书章节（网络转录） | DRY 的原始定义 |
| SRC-019 | The Law of Leaky Abstractions — Joel Spolsky | <https://www.joelonsoftware.com/2002/11/11/the-law-of-leaky-abstractions/> | 作者文章 | 抽象泄漏及其边界 |
| SRC-020 | Documenting Architecture Decisions — Michael Nygard | <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions> | 作者文章 | ADR 的形式、内容与用途；ADR 的背景、决策、状态、后果与替代关系；ADR 的动机、格式、状态与编号（另见：03 接口、数据与状态设计、07 文档） |
| SRC-021 | A Philosophy of Software Design vs Clean Code — John Ousterhout, Robert C. Martin | <https://github.com/johnousterhout/aposd-vs-clean-code/blob/main/README.md> | 公开讨论文档 | 方法粒度、注释、TDD 的分歧；函数长度与注释争议的双方论据及共识（另见：04 代码） |
| SRC-022 | Structured Design — W. P. Stevens, G. Myers, L. Constantine, IBM Systems Journal (1974) | <https://api.openalex.org/works/https://doi.org/10.1147/sj.132.0115> | 书目/摘要记录 | 核对出处；全文未开放，仅作证据限度说明 |

### 02 设计

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-023 | ISO/IEC 25010:2023（Product quality model）/ ISO、IEC | <https://cdn.standards.iteh.ai/samples/78176/13ff8ea97048443f99318920757df124/ISO-IEC-25010-2023.pdf> | 国际标准（官方预览 PDF） | 质量特性定义、2023 版变更 |
| SRC-024 | ISO/IEC 25010 页面 / ISO 25000 Portal | <https://iso25000.com/index.php/en/iso-25000-standards/iso-25010> | 标准说明门户 | 九项特性及子特性清单 |
| SRC-025 | ISO/IEC/IEEE 42010:2022（Architecture description）/ ISO、IEC、IEEE | <https://cdn.standards.iteh.ai/samples/74393/fc7b7f103d8446a4b87a3261e31370d3/ISO-IEC-IEEE-42010-2022.pdf> | 国际标准（官方预览 PDF） | 架构描述、利益相关者、视图与视点、决策理由 |
| SRC-026 | Architectural Decision Records (ADRs) / adr.github.io | <https://adr.github.io/> | 社区知识库与规范入口 | AD、ADR、决策日志的定义；ADR 定义、decision log 与一般设计决策（另见：07 文档） |
| SRC-027 | MADR — Markdown Architectural Decision Records / adr.github.io | <https://adr.github.io/madr/> | 模板规范 | MADR 模板字段与示例 |
| SRC-028 | Architectural decision record process / AWS Prescriptive Guidance | <https://docs.aws.amazon.com/prescriptive-guidance/latest/architectural-decision-records/adr-process.html> | 云厂商官方工程指南 | ADR 内容、状态、评审与生命周期 |
| SRC-029 | The C4 model for visualising software architecture / Simon Brown | <https://c4model.com/llms.txt> | 方法官方网站文本 | C4 四级抽象、图种与工具无关性 |
| SRC-030 | arc42 模板总览与文档 / Gernot Starke、Peter Hruschka | <https://arc42.org/overview> | 架构文档模板官方站点 | arc42 十二节结构、裁剪与 docs-as-code |
| SRC-031 | Design Docs at Google / Malte Ubl（Google 工程师） | <https://www.industrialempathy.com/posts/design-docs-at-google/> | 大型组织实践文章 | 设计文档的结构、篇幅、权衡与不写的情形 |
| SRC-032 | Software Engineering at Google，第 10 章 Documentation / Google | <https://abseil.io/resources/swe-book/html/ch10.html> | 官方书籍章节 | 设计文档先于编码、评审方式与横切关注点 |
| SRC-033 | Architecture Tradeoff Analysis Method® Collection / CMU SEI | <https://www.sei.cmu.edu/library/architecture-tradeoff-analysis-method-collection/> | 研究机构方法说明 | ATAM 的场景评估、风险、敏感点与权衡点 |
| SRC-034 | Big Ball of Mud / Brian Foote、Joseph Yoder（PLoP 1997） | <https://www.laputan.org/mud/> | 模式语言论文 | 泥球定义与促成力量 |
| SRC-035 | Use Domain Analysis to Model Microservices / Microsoft Learn | <https://learn.microsoft.com/en-us/azure/architecture/microservices/model/domain-analysis> | 厂商官方文档 | 限界上下文、通用语言、按业务能力划分 |
| SRC-036 | Designing a DDD-oriented microservice / Microsoft Learn | <https://learn.microsoft.com/en-us/dotnet/architecture/microservices/microservice-ddd-cqrs-patterns/ddd-oriented-microservice> | 厂商官方文档 | DDD 适用范围与分层依赖 |
| SRC-037 | Bounded Context / Martin Fowler | <https://martinfowler.com/bliki/BoundedContext.html> | 权威实践者术语页 | 限界上下文的动机与模型统一的代价 |
| SRC-038 | Ubiquitous Language / Martin Fowler | <https://martinfowler.com/bliki/UbiquitousLanguage.html> | 权威实践者术语页 | 通用语言的定义与演进 |
| SRC-039 | Monolith First / Martin Fowler | <https://martinfowler.com/bliki/MonolithFirst.html> | 权威实践者文章 | 单体优先的经验观察及其限定 |
| SRC-040 | Microservice Premium / Martin Fowler | <https://martinfowler.com/bliki/MicroservicePremium.html> | 权威实践者文章 | 微服务的额外成本与适用条件 |
| SRC-041 | ArchUnit User Guide 1.5.1 / ArchUnit | <https://www.archunit.org/userguide/html/000_Index.html> | 开源项目官方文档 | 架构依赖规则的可执行检查与循环依赖检测 |
| SRC-042 | Building Evolutionary Architectures / Neal Ford、Rebecca Parsons、Patrick Kua | <https://nealford.com/books/buildingevolutionaryarchitectures.html> | 作者书籍页 | 演进式架构与适应度函数的定义 |
| SRC-043 | A Note on Distributed Computing（SMLI TR-94-29）/ Waldo、Wyant、Wollrath、Kendall（Sun Microsystems） | <https://sites.cc.gatech.edu/classes/AY2010/cs4210_fall/papers/smli_tr-94-29.pdf> | 技术报告（大学课程镜像 PDF） | 本地与远程调用的差异、部分失败 |
| SRC-044 | The Eight Fallacies of Distributed Computing / Peter Deutsch（James Gosling 站点） | <https://nighthacks.com/jag/res/Fallacies.html> | 原始清单（一手短文） | 八项分布式错误假设 |

### 03 接口、数据与状态设计

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-045 | Microsoft Azure REST API Guidelines / Microsoft | <https://raw.githubusercontent.com/microsoft/api-guidelines/vNext/azure/Guidelines.md> | 厂商工程规范 | 版本参数、错误契约、条件写、分页、幂等头与治理评审 |
| SRC-046 | AIP-180: Backwards compatibility / Google | <https://google.aip.dev/180> | 厂商设计规范 | 源代码、线格式、语义兼容及破坏性变更判据 |
| SRC-047 | AIP-193: Errors / Google | <https://google.aip.dev/193> | 厂商设计规范 | 规范错误状态、ErrorInfo 机器可读字段与消息要求 |
| SRC-048 | AIP-216: States / Google | <https://google.aip.dev/216> | 厂商设计规范 | 状态只读、具名迁移方法、非法迁移与枚举扩展 |
| SRC-049 | Zalando RESTful API and Event Guidelines / Zalando SE | <https://opensource.zalando.com/restful-api-guidelines/> | 企业开源工程规范 | API First、兼容与弃用、分页、幂等、事件规则 |
| SRC-050 | Versioning / Stripe API Reference | <https://docs.stripe.com/api/versioning> | 厂商 API 文档 | 日期版本、月度兼容发布与年度主版本策略 |
| SRC-051 | Idempotent requests / Stripe API Reference | <https://docs.stripe.com/api/idempotent_requests> | 厂商 API 文档 | 幂等键生成、结果保存、参数比对、过期与并发 |
| SRC-052 | OpenAPI Specification 3.1.1 / OpenAPI Initiative | <https://spec.openapis.org/oas/v3.1.1.html> | 开放规范 | 接口描述文档、Schema Object 与 JSON Schema 关系 |
| SRC-053 | JSON Schema Validation, Draft 2020-12 / JSON Schema | <https://json-schema.org/draft/2020-12/json-schema-validation.html> | 开放规范草案 | 数据结构校验关键字与实例验证 |
| SRC-054 | Semantic Versioning 2.0.0 / Tom Preston-Werner | <https://semver.org/> | 社区规范（事实标准） | 主次修订号语义与已发布版本不可变；公共 API、版本递增规则、预发布与弃用（另见：09 交付） |
| SRC-055 | RFC 9110: HTTP Semantics / IETF | <https://www.rfc-editor.org/rfc/rfc9110.html> | IETF 标准 | 安全与幂等方法、重试限制、条件请求 |
| SRC-056 | RFC 9111: HTTP Caching / IETF | <https://www.rfc-editor.org/rfc/rfc9111.html> | IETF 标准 | 缓存存储条件、Vary 与非安全方法后的失效 |
| SRC-057 | RFC 9457: Problem Details for HTTP APIs / IETF | <https://www.rfc-editor.org/rfc/rfc9457.html> | IETF 标准 | 问题详情字段、type 主标识与扩展成员 |
| SRC-058 | RFC 8594: The Sunset HTTP Header Field / IETF | <https://www.rfc-editor.org/rfc/rfc8594.html> | IETF 信息类文档 | 用 Sunset 响应头公布资源停止响应时间 |
| SRC-059 | AsyncAPI Specification 3.0.0 / AsyncAPI Initiative | <https://raw.githubusercontent.com/asyncapi/spec/v3.0.0/spec/asyncapi.md> | 开放规范 | 消息驱动接口的协议无关机器可读描述 |
| SRC-060 | CloudEvents Specification 1.0.2 / CloudEvents（CNCF） | <https://raw.githubusercontent.com/cloudevents/spec/v1.0.2/cloudevents/spec.md> | 开放规范 | 事件必备属性、source 与 id 唯一性及重复识别 |
| SRC-061 | Making retries safe with idempotent APIs / Amazon Builders' Library（AWS） | <https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/> | 厂商工程指南 | 调用方请求标识、语义等价响应、异参校验与迟到重试 |
| SRC-062 | Implement the Transactional Outbox Pattern by Using Azure Cosmos DB / Microsoft | <https://learn.microsoft.com/en-us/azure/architecture/databases/guide/transactional-out-box-cosmos> | 厂商架构指南 | 同事务写业务与事件、至少一次投递、消费幂等 |
| SRC-063 | PostgreSQL 19 Documentation: 13.2 Transaction Isolation / PostgreSQL Global Development Group | <https://www.postgresql.org/docs/current/transaction-iso.html> | 数据库官方文档 | 隔离级别、快照差异、序列化失败与整事务重试 |
| SRC-064 | Schema Evolution and Compatibility for Schema Registry / Confluent | <https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html> | 厂商技术文档 | BACKWARD/FORWARD/FULL/TRANSITIVE 定义与默认策略 |
| SRC-065 | Kubernetes Deprecation Policy / Kubernetes | <https://kubernetes.io/docs/reference/using-api/deprecation-policy/> | 开源项目官方政策 | 按 GA、beta、alpha 稳定性分级的弃用与移除期限；按稳定级别分级的弃用窗口、警告与迁移（另见：09 交付） |
| SRC-066 | Parallel Change / Martin Fowler（作者 Danilo Sato） | <https://martinfowler.com/bliki/ParallelChange.html> | 个人署名工程实践 | 扩展—迁移—收缩三阶段并行修改 |
| SRC-067 | Cache-Aside Pattern / Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside> | 厂商架构指南 | 按需回填、写后失效、陈旧窗口、敏感数据边界 |
| SRC-068 | Data Considerations for Microservices / Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/microservices/design/data-considerations> | 厂商架构指南 | 服务私有数据、禁止直连、单一事实来源与最终一致 |

### 04 代码

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-069 | PEP 8 — Style Guide for Python Code（Python Software Foundation） | <https://peps.python.org/pep-0008/> | 官方规范（Active） | 命名、注释、格式与项目内一致性优先 |
| SRC-070 | PEP 257 — Docstring Conventions（Python Software Foundation） | <https://peps.python.org/pep-0257/> | 官方规范（Informational） | docstring 的结构与契约；docstring 的内容、结构与非强制性质（另见：07 文档） |
| SRC-071 | Google Python Style Guide（Google） | <https://google.github.io/styleguide/pyguide.html> | 官方风格指南 | 异常、docstring、类型注解、自动格式化与 lint |
| SRC-072 | Google C++ Style Guide（Google） | <https://google.github.io/styleguide/cppguide.html> | 官方风格指南 | 接口与函数注释、解释 why、规则豁免 |
| SRC-073 | Alibaba Java Coding Guidelines（黄山版，Alibaba P3C） | <https://alibaba.github.io/Alibaba-Java-Coding-Guidelines/> | 企业编码规范（开源） | 异常、日志、嵌套条件、并发、命名 |
| SRC-074 | Rust API Guidelines（Rust 项目） | <https://rust-lang.github.io/api-guidelines/> | 官方 API 指南 | 命名、用类型表达含义、避免 bool/Option 实参 |
| SRC-075 | DSH Core Guidelines（DeepSeek Harness） | <https://deepseek-harness.atomgit.com/en/core-guidelines/index.html> | 官方工程准则 | G.3 脚本化门禁、G.4 派生状态、G.8 无效状态不可表示 |
| SRC-076 | DSH Defensive Patterns（DeepSeek Harness） | <https://deepseek-harness.atomgit.com/en/defensive-patterns/index.html> | 官方审查规则 | 正交结果独立报告、单值单义、可选输入、时序非正确性 |
| SRC-077 | FlagArgument（Martin Fowler） | <https://martinfowler.com/bliki/FlagArgument.html> | 权威工程博客 | 布尔标志参数的代价与可接受边界 |
| SRC-078 | TypeScript Handbook — Basics（Microsoft） | <https://www.typescriptlang.org/docs/handbook/2/basic-types.html> | 官方语言文档 | 严格性检查、空值检查与迁移旋钮 |
| SRC-079 | Go Code Review Comments（Go 项目） | <https://go.dev/wiki/CodeReviewComments> | 官方社区规范 | 命名、doc comment、错误处理、禁止用 panic 做常规错误处理 |
| SRC-080 | Working with Errors in Go 1.13（Go 项目） | <https://go.dev/blog/go1.13-errors> | 官方博客 | 错误包装、%w、errors.Is/As、是否暴露底层错误 |
| SRC-081 | go fmt your code（Go 项目） | <https://go.dev/blog/gofmt> | 官方博客 | 自动格式化的收益与风格统一 |
| SRC-082 | Logging Cheat Sheet（OWASP） | <https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html> | 权威安全指南 | 日志字段、敏感信息排除、日志注入；日志事件、敏感字段脱敏、防注入与完整性（另见：08 安全） |
| SRC-083 | Logging HOWTO（Python 文档） | <https://docs.python.org/3/howto/logging.html> | 官方文档 | 日志级别、logger 用法、库的 NullHandler |
| SRC-084 | Cognitive Complexity: a new way of measuring understandability（G. Ann Campbell，SonarSource） | <https://www.sonarsource.com/docs/CognitiveComplexity.pdf> | 厂商工程白皮书 | 圈复杂度的局限、认知复杂度的计分规则 |
| SRC-085 | MagicNumber（Checkstyle 文档） | <https://checkstyle.sourceforge.io/checks/coding/magicnumber.html> | 工具官方文档 | 魔法数值检查及默认豁免值 |
| SRC-086 | Error Handling Cheat Sheet（OWASP） | <https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html> | 权威安全指南 | 错误响应不暴露堆栈与内部细节 |
| SRC-087 | The Twelve-Factor App — Config（Adam Wiggins） | <https://12factor.net/config> | 工程方法（广泛采用） | 配置外部化、与代码分离；配置定义、环境变量与凭据试金石（另见：09 交付） |
| SRC-088 | The Twelve-Factor App — Dependencies（Adam Wiggins） | <https://12factor.net/dependencies> | 工程方法（广泛采用） | 依赖显式声明与隔离、不依赖隐式系统工具 |
| SRC-089 | The Go Memory Model（Go 项目） | <https://go.dev/ref/mem> | 官方语言规范 | data race、同步原语、happens-before |
| SRC-090 | Notes on structured concurrency, or: Go statement considered harmful（Nathaniel J. Smith） | <https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/> | 工程研究文章 | nursery、任务生命周期、取消与异常传播 |
| SRC-091 | Fail Fast（Jim Shore，IEEE Software，2004） | <https://martinfowler.com/ieeeSoftware/failFast.pdf> | 同行评议工程文章 | 立即显式失败、断言放在接缝处、错误消息上下文 |

### 05 测试

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-092 | Test Desiderata（Kent Beck 等） | <https://testdesiderata.com/> | 工程经验清单 | 测试的 12 项属性及相互取舍 |
| SRC-093 | Test Pyramid（Martin Fowler，2012） | <https://martinfowler.com/bliki/TestPyramid.html> | 技术博客 | 金字塔的原意、成本假设与例外 |
| SRC-094 | On the Diverse And Fantastical Shapes of Testing（Martin Fowler，2021） | <https://martinfowler.com/articles/2021-test-shapes.html> | 技术博客 | 金字塔、honeycomb、trophy 争议与术语问题 |
| SRC-095 | Just Say No to More End-to-End Tests（Mike Wacker，Google Testing Blog，2015） | <https://testing.googleblog.com/2015/04/just-say-no-to-more-end-to-end-tests.html> | 大厂工程博客 | 70/20/10 的原始表述与反模式 |
| SRC-096 | Test Sizes（Simon Stewart，Google Testing Blog，2010） | <https://testing.googleblog.com/2010/12/test-sizes.html> | 大厂工程博客 | 小/中/大测试的隔离约束与时间上限 |
| SRC-097 | Testing Overview，Software Engineering at Google 第 11 章（Google） | <https://abseil.io/resources/swe-book/html/ch11.html> | 书籍公开章节 | 测试规模、覆盖率局限、自动化回归测试 |
| SRC-098 | Unit Testing，Software Engineering at Google 第 12 章（Google） | <https://abseil.io/resources/swe-book/html/ch12.html> | 书籍公开章节 | 公有 API、行为与状态断言、测试可维护性 |
| SRC-099 | Test Doubles，Software Engineering at Google 第 13 章（Google） | <https://abseil.io/resources/swe-book/html/ch13.html> | 书籍公开章节 | 替身类型、保真度、优先真实实现 |
| SRC-100 | Larger Testing，Software Engineering at Google 第 14 章（Google） | <https://abseil.io/resources/swe-book/html/ch14.html> | 书籍公开章节 | 大测的保真度价值与不确定性 |
| SRC-101 | Contract Test（Martin Fowler，2011） | <https://martinfowler.com/bliki/ContractTest.html> | 技术博客 | 替身漂移与消费者驱动契约测试 |
| SRC-102 | Code Coverage Best Practices（Google Testing Blog，2020） | <https://testing.googleblog.com/2020/08/code-coverage-best-practices.html> | 大厂工程博客 | 覆盖率的用途、阈值经验与变异测试 |
| SRC-103 | Coverage Is Not Strongly Correlated with Test Suite Effectiveness（Inozemtseva、Holmes，ICSE 2014） | <https://www.cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf> | 同行评审论文 | 控制套件规模后覆盖率与有效性相关性弱 |
| SRC-104 | PIT Mutation Testing | <https://pitest.org/> | 开源项目官方文档 | 变异测试原理及对行覆盖的局限说明 |
| SRC-105 | Welcome to Hypothesis!（Hypothesis 文档） | <https://hypothesis.readthedocs.io/en/latest/> | 开源项目官方文档 | property-based 测试的随机输入与边缘情况 |
| SRC-106 | Replaying failures（Hypothesis 文档） | <https://hypothesis.readthedocs.io/en/latest/tutorial/replaying-failures.html> | 开源项目官方文档 | 失败输入保存、收缩与可重复回放 |
| SRC-107 | QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs（Claessen、Hughes，ICFP 2000） | <https://users.cs.northwestern.edu/~robby/courses/395-495-2009-fall/quick.pdf> | 同行评审论文 | 随机性质测试与反例缩小 |
| SRC-108 | ISTQB Certified Tester Foundation Level Syllabus v4.0.1（ISTQB，2024） | <https://istqb.org/wp-content/uploads/2024/11/ISTQB_CTFL_Syllabus_v4.0.1.pdf> | 行业认证大纲 | 等价类、2/3 值边界分析的权威定义 |
| SRC-109 | Flaky Tests at Google and How We Mitigate Them（John Micco，Google Testing Blog，2016） | <https://testing.googleblog.com/2016/05/flaky-tests-at-google-and-how-we.html> | 大厂工程博客 | flaky 的规模、成本、成因与隔离风险 |
| SRC-110 | The Effects of Test-Driven Development on External Quality and Productivity: A Meta-Analysis（Rafique、Mišić，IEEE TSE，2013） | <https://raidoninc.com/assets/research/tddMetaAnalysis.pdf> | 同行评审论文（全文副本） | TDD 的 27 项研究元分析证据；DOI:10.1109/TSE.2012.28 |
| SRC-111 | From Test Pyramid to Test Cup: Evolution of Modern Testing Stack（Irfan Ahmad，SeleniumConf 2020） | <https://confengine.com/conferences/selenium-conf-2020/proposal/13799/from-test-pyramid-to-test-cup-evolution-of-modern-testing-stack> | 会议提案 | 测试杯模型的主张与证据边界 |
| SRC-112 | ApprovalTests for C++（ApprovalTests.cpp 文档） | <https://approvaltestscpp.readthedocs.io/en/latest/> | 开源项目官方文档 | Golden Master、审批基线与快照测试 |
| SRC-113 | How to use fixtures（pytest 文档） | <https://docs.pytest.org/en/stable/how-to/fixtures.html> | 开源项目官方文档 | fixture 的作用域、清理与共享状态风险 |
| SRC-114 | Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations（Evan Miller，arXiv:2411.00640，2024） | <https://arxiv.org/html/2411.00640> | 预印本 | LLM eval 的标准误、聚类、配对比较与功效分析 |
| SRC-115 | Rigorous Benchmarking in Reasonable Time（Kalibera、Jones，ISMM 2013） | <https://kar.kent.ac.uk/33611/45/p63-kaliber.pdf> | 同行评审论文 | 基准重复、非确定性与效应量置信区间 |
| SRC-116 | Continuous Integration（Martin Fowler，2024 更新） | <https://martinfowler.com/articles/continuousIntegration.html> | 技术博客 | 自动构建、自测试、主干门禁与快速反馈 |

### 06 评审

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-117 | The Standard of Code Review（Google Engineering Practices） | <https://google.github.io/eng-practices/review/reviewer/standard.html> | 官方工程指南 | 评审首要准绳、技术事实优先、冲突升级 |
| SRC-118 | What to look for in a code review（Google Engineering Practices） | <https://google.github.io/eng-practices/review/reviewer/looking-for.html> | 官方工程指南 | 关注点及其优先级、设计与复杂度判据 |
| SRC-119 | How to write code review comments（Google Engineering Practices） | <https://google.github.io/eng-practices/review/reviewer/comments.html> | 官方工程指南 | 评论语气、理由、严重度标签、作者负责修复 |
| SRC-120 | Handling pushback in code reviews（Google Engineering Practices） | <https://google.github.io/eng-practices/review/reviewer/pushback.html> | 官方工程指南 | 异议处理、“以后再清理”的边界与升级 |
| SRC-121 | Small CLs（Google Engineering Practices） | <https://google.github.io/eng-practices/review/developer/small-cls.html> | 官方工程指南 | 自包含小变更、约 100/1000 行经验、拆分与例外 |
| SRC-122 | Writing good CL descriptions（Google Engineering Practices） | <https://google.github.io/eng-practices/review/developer/cl-descriptions.html> | 官方工程指南 | 变更描述的首行与正文要素 |
| SRC-123 | How to handle reviewer comments（Google Engineering Practices） | <https://google.github.io/eng-practices/review/developer/handling-comments.html> | 官方工程指南 | 作者回应评论的方式与协作态度 |
| SRC-124 | Speed of Code Reviews（Google Engineering Practices） | <https://google.github.io/eng-practices/review/reviewer/speed.html> | 官方工程指南 | 1 个工作日响应、跨时区、LGTM with comments |
| SRC-125 | Code Review: Introduction（Google Engineering Practices） | <https://google.github.io/eng-practices/review/> | 官方工程指南 | 评审流程概览、评审者选择、文档关注点 |
| SRC-126 | Conventional Comments | <https://conventionalcomments.org/> | 社区评论约定 | 评论结构、标签、blocking/non-blocking、praise |
| SRC-127 | Expectations, Outcomes, and Challenges of Modern Code Review（Bacchelli、Bird，ICSE 2013） | <https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/ICSE202013-codereview.pdf> | 同行评审论文 | 评审期望与结果差距（29% 改进/14% 缺陷）、理解挑战 |
| SRC-128 | Modern Code Review: A Case Study at Google（Sadowski 等，ICSE-SEIP 2018） | <https://storage.googleapis.com/gweb-research2023-media/pubtools/pdf/80735342aebcbfc8af4878373f842c25323cb985.pdf> | 同行评审论文 | Google 9 百万评审日志：中位 24 行、1 名评审者、<4 小时、3.2 小时/周 |
| SRC-129 | Convergent Contemporary Software Peer Review Practices（Rigby、Bird，ESEC/FSE 2013） | <https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/rigby2013convergent.pdf> | 同行评审论文 | 跨组织收敛实践、2 名评审者、知识共享增加 66%–150% |
| SRC-130 | Best Practices for Code Review（SmartBear，Cisco 案例） | <https://smartbear.com/learn/code-review/best-practices-for-peer-code-review/> | 厂商研究总结 | 每次 200–400 行、60–90 分钟、70%–90%、<500 行/小时 |
| SRC-131 | Pull request reviews（GitHub Docs） | <https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/about-pull-request-reviews> | 官方产品文档 | 评审决定类型、CODEOWNERS、必需审批 |
| SRC-132 | Approving a pull request with required reviews（GitHub Docs） | <https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews> | 官方产品文档 | Request changes 的效力、分支保护、旧批准失效 |
| SRC-133 | Reviewer Guidance（Microsoft Engineering Fundamentals Playbook） | <https://microsoft.github.io/code-with-engineering-playbook/code-reviews/process-guidance/reviewer-guidance/> | 大厂公开工程手册 | 先设计后代码质量、读完改动行、范围控制、安全与 PII |
| SRC-134 | Author Guidance（Microsoft Engineering Fundamentals Playbook） | <https://microsoft.github.io/code-with-engineering-playbook/code-reviews/process-guidance/author-guidance/> | 大厂公开工程手册 | 作者职责、PR 描述、检查项、链接工作项、评论回应 |
| SRC-135 | Inclusion in Code Review（Microsoft Engineering Fundamentals Playbook） | <https://microsoft.github.io/code-with-engineering-playbook/code-reviews/inclusion-in-code-review/> | 大厂公开工程手册 | 包容性语言、非包容行为、评审分配偏差 |
| SRC-136 | Code Review Guidelines（GitLab Docs） | <https://docs.gitlab.com/development/code_review/> | 官方贡献指南 | reviewer 与 maintainer 职责、批准、合并前确认 |
| SRC-137 | Code Review Guidelines（GitLab Handbook） | <https://handbook.gitlab.com/handbook/engineering/workflow/code-review/> | 企业 Handbook | 2 个工作日响应 SLO、36 小时告知、风险分级评审 |
| SRC-138 | Sync vs. Async Culture（GitLab Handbook） | <https://handbook.gitlab.com/handbook/communication/sync-vs-async-culture/> | 企业 Handbook | 默认异步、写作脱离语境、回复期限、24 小时写回、升级同步 |
| SRC-139 | Secure Code Review Cheat Sheet（OWASP） | <https://cheatsheetseries.owasp.org/cheatsheets/Secure_Code_Review_Cheat_Sheet.html> | 安全指南 | 基线/增量安全评审、检查表、人工评审与 SAST/DAST 互补 |
| SRC-140 | Code Review（Software Engineering at Google 第 9 章，Google） | <https://abseil.io/resources/swe-book/html/ch09.html> | 公开书章 | 默认 1 个 LGTM、小变更偏好与大型功能的张力、评审收益 |

### 07 文档

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-141 | Diátaxis（Daniele Procida） | <https://diataxis.fr/> | 方法框架 | 四类文档与需求导向的总览 |
| SRC-142 | Diátaxis — Tutorials | <https://diataxis.fr/tutorials/> | 方法框架 | 教程的学习导向与教学责任 |
| SRC-143 | Diátaxis — How-to guides | <https://diataxis.fr/how-to-guides/> | 方法框架 | 操作指南的目标导向及与教程的区别 |
| SRC-144 | Diátaxis — Reference | <https://diataxis.fr/reference/> | 方法框架 | 参考文档的中性描述与结构 |
| SRC-145 | Diátaxis — Explanation | <https://diataxis.fr/explanation/> | 方法框架 | 解释类文档的背景、理由与取舍 |
| SRC-146 | Diátaxis — The compass | <https://diataxis.fr/compass/> | 方法框架 | 用两个问题判定文档类型 |
| SRC-147 | Google for Developers — Technical Writing One | <https://developers.google.com/tech-writing/one> | 组织课程 | 清晰写作、受众与范围的基础要求 |
| SRC-148 | Google developer documentation style guide — Active voice | <https://developers.google.com/style/voice> | 组织风格指南 | 主动语态及例外条件 |
| SRC-149 | Google developer documentation style guide — API reference code comments | <https://developers.google.com/style/api-reference-comments> | 组织风格指南 | API 参考的覆盖范围与示例要求 |
| SRC-150 | Google developer documentation style guide — Accessibility | <https://developers.google.com/style/accessibility> | 组织风格指南 | 句长、缩写、屏幕阅读器与语义化建议 |
| SRC-151 | Microsoft Writing Style Guide — Bias-free communication | <https://learn.microsoft.com/en-us/style-guide/bias-free-communication> | 组织风格指南 | 性别中立、代词与包容性示例 |
| SRC-152 | Microsoft Writing Style Guide — Writing tips（Global communications） | <https://learn.microsoft.com/en-us/style-guide/global-communications/writing-tips> | 组织风格指南 | 面向翻译与本地化的写作规则 |
| SRC-153 | Microsoft Writing Style Guide — Top 10 tips for mastering Microsoft style and voice | <https://learn.microsoft.com/en-us/style-guide/top-10-tips-style-voice> | 组织风格指南 | 简短的表达与“更短总是更好”的主张 |
| SRC-154 | Write the Docs — Docs as code | <https://www.writethedocs.org/guide/docs-as-code/> | 社区工程指南 | docs-as-code 的工具、评审与共同所有权 |
| SRC-155 | The Good Docs Project — README template guide | <https://www.thegooddocsproject.dev/template/readme> | 社区模板指南 | README 的目标读者、前置条件与复审 |
| SRC-156 | GitHub Docs — About the repository README file | <https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes> | 官方平台文档 | README 的五项典型内容 |
| SRC-157 | Keep a Changelog 1.1.0 | <https://keepachangelog.com/en/1.1.0/> | 社区约定 | changelog 原则、变更分类与 Unreleased；变更日志原则、Unreleased、六类变化（另见：09 交付） |
| SRC-158 | Common Changelog | <https://common-changelog.org/> | 社区约定 | 更严格的 changelog 格式及与前者分歧 |
| SRC-159 | W3C — Web Content Accessibility Guidelines (WCAG) 2.2 | <https://www.w3.org/TR/WCAG22/> | W3C 正式建议书 | 可测试的无障碍成功准则与级别 |
| SRC-160 | AGENTS.md — The documentation standard（DeepSeek Harness） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/AGENTS.md> | 开源项目官方规范 | 一处一事实、结构层级、字数预算与链接校验；文档分层；skill 层承载可复用工作流与决策标准（另见：11 Skill） |
| SRC-161 | dsh-doc-writing SKILL.md（DeepSeek Harness） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/skills/dsh-doc-writing/SKILL.md> | 开源项目官方规范 | 事实核查流程与文档变更校验 |
| SRC-162 | Bilingual documentation — docs/i18n/README.md（DeepSeek Harness） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/i18n/README.md> | 开源项目官方规范 | 双语同权威、同步更新与一致性记录 |

### 08 安全

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-163 | The Protection of Information in Computer Systems, Part I: Basic Principles of Information Protection / Saltzer & Schroeder（MIT） | <https://web.mit.edu/Saltzer/www/publications/protection/Basic.html> | 经典论文 | 安全设计八原则原始出处 |
| SRC-164 | SP 800-207, Zero Trust Architecture / NIST | <https://csrc.nist.gov/pubs/sp/800/207/final> | 官方标准 | 零信任、无隐式网络信任 |
| SRC-165 | SP 800-63B, Digital Identity Guidelines: Authentication and Lifecycle Management / NIST | <https://pages.nist.gov/800-63-4/sp800-63b.html> | 官方指南 | 口令长度、组合规则、AAL2 抗钓鱼选项 |
| SRC-166 | Threat Modeling Tool — Threats / Microsoft Learn | <https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats> | 厂商官方文档 | STRIDE 六类威胁定义 |
| SRC-167 | Threat Modeling Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html> | 权威工程指南 | 威胁建模四问、步骤与方法多样性 |
| SRC-168 | OWASP Application Security Verification Standard 5.0.0 / OWASP | <https://asvs.owasp.org/> | 开放标准 | 安全验证要求与编号方式 |
| SRC-169 | Input Validation Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html> | 权威工程指南 | 语法/语义校验、允许清单、服务端校验 |
| SRC-170 | Authentication Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html> | 权威工程指南 | 口令长度、多因素、已泄露口令 |
| SRC-171 | Authorization Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html> | 权威工程指南 | 默认拒绝、逐请求授权、授权测试 |
| SRC-172 | Secrets Management Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html> | 权威工程指南 | 密钥生命周期、最小权限、轮换、环境变量风险 |
| SRC-173 | OWASP Top 10:2025 / OWASP | <https://top10.owasp.org/2025/> | 社区共识标准 | 十大应用安全风险类别 |
| SRC-174 | 2026 CWE Top 25 Most Dangerous Software Weaknesses / MITRE | <https://cwe.mitre.org/top25/archive/2026/2026_cwe_top25.html> | 弱点排名 | 弱点优先级与利用相关指标 |
| SRC-175 | SLSA Specification v1.1 — Security levels | <https://slsa.dev/spec/v1.1/levels> | 开放规范 | Build L1–L3 的定义与保证范围 |
| SRC-176 | SLSA Specification v1.1 — Provenance | <https://slsa.dev/spec/v1.1/provenance> | 开放规范 | provenance 谓词字段 |
| SRC-177 | OpenSSF Scorecard / OpenSSF | <https://scorecard.dev/> | 开源安全评估 | 18 项检查与依赖风险评估 |
| SRC-178 | 2026 Minimum Elements for a Software Bill of Materials (SBOM) / CISA | <https://www.cisa.gov/resources-tools/resources/2026-minimum-elements-software-bill-materials-sbom> | 官方指南 | SBOM 最新最低元素（替代 NTIA 2021） |
| SRC-179 | The Minimum Elements For a Software Bill of Materials (SBOM) / NTIA（报告 PDF） | <https://www.ntia.gov/report/2021/minimum-elements-software-bill-materials-sbom> | 官方报告 | SBOM 七项数据字段、自动化与流程要求 |
| SRC-180 | SP 800-218, Secure Software Development Framework (SSDF) Version 1.1 / NIST | <https://csrc.nist.gov/pubs/sp/800/218/final> | 官方标准 | PO.1、PS.1、RV.1 等开发实践 |
| SRC-181 | SP 800-61 Rev.3, Incident Response Recommendations and Considerations / NIST | <https://csrc.nist.gov/pubs/sp/800/61/r3/final> | 官方指南 | 事件响应纳入风险管理全流程 |
| SRC-182 | BOD 26-04: Prioritizing Security Updates Based on Risk / CISA | <https://www.cisa.gov/news-events/directives/bod-26-04-prioritizing-security-updates-based-risk> | 官方指令（仅约束美国联邦民事机构） | 风险变量、KEV、修复时限与三天取证分诊 |
| SRC-183 | Software Supply Chain Security Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Software_Supply_Chain_Security_Cheat_Sheet.html> | 权威工程指南 | 供应链威胁分类、固定依赖、验证 provenance |
| SRC-184 | Vulnerability Disclosure Cheat Sheet / OWASP Cheat Sheet Series | <https://cheatsheetseries.owasp.org/cheatsheets/Vulnerability_Disclosure_Cheat_Sheet.html> | 权威工程指南 | 披露方式、security.txt、90 天实践 |
| SRC-185 | Sigstore Documentation — Overview / OpenSSF | <https://docs.sigstore.dev/> | 开源项目官方文档 | 临时密钥签名、透明日志、构件验证 |
| SRC-186 | Art. 5 GDPR — Principles relating to processing of personal data / gdpr-info.eu（非官方条文镜像） | <https://gdpr-info.eu/art-5-gdpr/> | 法规条文镜像 | 数据最小化、目的限定、存储限制 |

### 09 交付

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-187 | GitHub flow — GitHub Docs | <https://docs.github.com/en/get-started/using-github/github-flow> | 官方文档 | PR 工作流、提交粒度与分支生命周期；分支、原子提交、PR 说明、评审、检查与合并（另见：12 项目基线） |
| SRC-188 | About protected branches — GitHub Docs | <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches> | 官方文档 | 必需评审、状态检查、线性历史与管理员绕过 |
| SRC-189 | Trunk Based Development: Introduction — trunkbaseddevelopment.com | <https://trunkbaseddevelopment.com/> | 社区实践指南 | 单主干、24 小时集成一次、始终可发布 |
| SRC-190 | Short-Lived Feature Branches — trunkbaseddevelopment.com | <https://trunkbaseddevelopment.com/short-lived-feature-branches/> | 社区实践指南 | 短生命周期分支的界定与评审等待时间 |
| SRC-191 | Conventional Commits 1.0.0 — conventionalcommits.org | <https://www.conventionalcommits.org/en/v1.0.0/> | 社区规范 | 提交语法与 SemVer 的对应及未定义项 |
| SRC-192 | Automatically generated release notes — GitHub Docs | <https://docs.github.com/en/repositories/releasing-projects-on-github/automatically-generated-release-notes> | 官方文档 | 从 PR 与标签生成发布说明、人工复核 |
| SRC-193 | The Twelve-Factor App: Introduction — 12factor.net | <https://12factor.net/> | 工程方法论 | 方法论性质与 SaaS 适用背景 |
| SRC-194 | V. Build, release, run — 12factor.net | <https://12factor.net/build-release-run> | 工程方法论 | 三阶段分离、唯一发布 ID、不可变发布台账 |
| SRC-195 | DORA’s software delivery performance metrics — DORA | <https://dora.dev/guides/dora-metrics-four-keys/> | 研究机构指南 | 五项指标定义与团队级用法 |
| SRC-196 | Accelerate State of DevOps Report 2024 — DORA | <https://dora.dev/research/2024/dora-report/> | 年度研究报告 | AI 采用与交付稳定性、吞吐量的关系；R13：引入 AI 工具须同时监控稳定性、吞吐量与测试等基本功。（另见：实证证据） |
| SRC-197 | Capabilities: Trunk-based development — DORA | <https://dora.dev/capabilities/trunk-based-development/> | 研究证据摘要 | 分支时长、每日合并与活跃分支数 |
| SRC-198 | Capabilities: Working in small batches — DORA | <https://dora.dev/capabilities/working-in-small-batches/> | 研究证据摘要 | 小批量、每日集成、暗发布与开关 |
| SRC-199 | Capabilities: Continuous delivery — DORA | <https://dora.dev/capabilities/continuous-delivery/> | 研究证据摘要 | 可部署状态、少于三个活跃分支与快速反馈 |
| SRC-200 | Capabilities: Deployment automation — DORA | <https://dora.dev/capabilities/deployment-automation/> | 研究证据摘要 | 自动化部署输入、脚本纳管、冒烟测试 |
| SRC-201 | Canarying Releases — Google SRE Workbook ch.16 | <https://sre.google/workbook/canarying-releases/> | 工程书籍章节 | 金丝雀定义、人群与时长、指标窗口 |
| SRC-202 | Release Engineering — Google SRE Book ch.8 | <https://sre.google/sre-book/release-engineering/> | 工程书籍章节 | 发布工程、密封构建、频繁发布 |
| SRC-203 | Feature Toggles (aka Feature Flags) — Pete Hodgson / martinfowler.com | <https://martinfowler.com/articles/feature-toggles.html> | 权威工程文章 | 开关分类、测试负担、持有成本与清理 |
| SRC-204 | Blue Green Deployment — Martin Fowler | <https://martinfowler.com/bliki/BlueGreenDeployment.html> | 权威工程文章 | 路由切换、回退、双倍资源与数据库兼容 |
| SRC-205 | Definitions — reproducible-builds.org | <https://reproducible-builds.org/docs/definition/> | 社区标准文档 | 可复现构建的逐位一致定义与哈希验证 |
| SRC-206 | Build track basics — SLSA v1.2 | <https://slsa.dev/spec/v1.2/build-track-basics/> | 行业规范 | Build L1–L3 的来源证明与平台加固 |
| SRC-207 | Deployments — Kubernetes Documentation | <https://kubernetes.io/docs/concepts/workloads/controllers/deployment/> | 项目官方文档 | 滚动更新参数、回滚修订、历史保留与进度期限 |

### 10 可靠性

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-208 | Service Level Objectives（第 4 章），Google SRE Book | <https://sre.google/sre-book/service-level-objectives/> | 工程书籍章节 | 错误预算、目标取舍 |
| SRC-209 | Monitoring Distributed Systems（第 6 章），Google SRE Book | <https://sre.google/sre-book/monitoring-distributed-systems/> | 工程书籍章节 | 四黄金信号、监控与告警 |
| SRC-210 | Alerting on SLOs，Google SRE Workbook | <https://sre.google/workbook/alerting-on-slos/> | 工程实践指南 | 燃烧率、多窗口多燃烧率、page/ticket |
| SRC-211 | Implementing SLOs，Google SRE Workbook | <https://sre.google/workbook/implementing-slos/> | 工程实践指南 | SLI 比率、窗口、错误预算策略与记录 |
| SRC-212 | Incident Response，Google SRE Workbook | <https://sre.google/workbook/incident-response/> | 工程实践指南 | 事故角色、指挥与沟通 |
| SRC-213 | Addressing Cascading Failures，Google SRE Book | <https://sre.google/sre-book/addressing-cascading-failures/> | 工程书籍章节 | 截止时间、重试预算、过载卸载、优雅降级 |
| SRC-214 | Postmortem Culture: Learning from Failure，Google SRE Book | <https://sre.google/sre-book/postmortem-culture/> | 工程书籍章节 | 无责复盘、触发条件、行动项与评审；R14：明确触发条件、无责与模板；负责人、期限与跟踪为规范追加的可检验要求。（另见：实证证据） |
| SRC-215 | On-Call，Google SRE Workbook | <https://sre.google/workbook/on-call/> | 工程实践指南 | 告警 playbook 内容与维护 |
| SRC-216 | Signals，OpenTelemetry Docs | <https://opentelemetry.io/docs/concepts/signals/> | 官方文档 | 遥测信号种类 |
| SRC-217 | Sampling，OpenTelemetry Docs | <https://opentelemetry.io/docs/concepts/sampling/> | 官方文档 | 头部与尾部采样的取舍 |
| SRC-218 | Semantic Conventions，OpenTelemetry Docs | <https://opentelemetry.io/docs/concepts/semantic-conventions/> | 官方文档 | 通用属性命名 |
| SRC-219 | Context propagation，OpenTelemetry Docs | <https://opentelemetry.io/docs/concepts/context-propagation/> | 官方文档 | W3C Trace Context 与跨服务关联 |
| SRC-220 | Observability primer，OpenTelemetry Docs | <https://opentelemetry.io/docs/concepts/observability-primer/> | 官方文档 | 可观测性、SLI/SLO、日志与 span |
| SRC-221 | Logs Data Model，OpenTelemetry Specification | <https://opentelemetry.io/docs/specs/otel/logs/data-model/> | 官方规范 | 日志字段与追踪关联 |
| SRC-222 | Design principles，AWS Well-Architected Reliability Pillar | <https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/design-principles.html> | 云架构官方指南 | 自动恢复、测试恢复、横向扩展、容量与自动化 |
| SRC-223 | REL13-BP02 Use defined recovery strategies to meet the recovery objectives，AWS Well-Architected Reliability Pillar | <https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html> | 云架构官方指南 | RTO/RPO 与灾难恢复策略取舍 |
| SRC-224 | Retry pattern，Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/retry> | 架构模式指南 | 瞬时故障、幂等、重试上限与退避 |
| SRC-225 | Circuit Breaker pattern，Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker> | 架构模式指南 | 三态熔断、Half-Open 探测、适用边界 |
| SRC-226 | Rate Limiting pattern，Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/rate-limiting-pattern> | 架构模式指南 | 节流、429/Retry-After、重试协同 |
| SRC-227 | Bulkhead pattern，Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead> | 架构模式指南 | 资源隔离、代价与适用条件 |
| SRC-228 | Health Endpoint Monitoring pattern，Microsoft Azure Architecture Center | <https://learn.microsoft.com/en-us/azure/architecture/patterns/health-endpoint-monitoring> | 架构模式指南 | 存活与就绪、深度依赖检查 |
| SRC-229 | Logs，The Twelve-Factor App | <https://12factor.net/logs> | 工程方法论文档 | 日志作为事件流、标准输出 |
| SRC-230 | Retry behavior，AWS SDKs and Tools Documentation Reference Guide | <https://docs.aws.amazon.com/general/latest/gr/api-retries.html> | 官方产品文档 | full jitter、重试配额与上限 |
| SRC-231 | Principles of Chaos Engineering | <https://principlesofchaos.org/> | 领域原则文档 | 稳态、假设与受控实验 |
| SRC-232 | Release It! Second Edition，Michael Nygard / The Pragmatic Bookshelf | <https://pragprog.com/titles/mnee2/release-it-second-edition/> | 专业书籍（出版社页） | 稳定性反模式与模式索引（超时、熔断、舱壁、卸载、背压） |

### 11 Skill

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-233 | Agent Skills Specification / Agent Skills | <https://agentskills.io/specification> | 开放规范 | 目录、frontmatter、渐进披露、资源引用与校验 |
| SRC-234 | Best practices for skill creators / Agent Skills | <https://agentskills.io/skill-creation/best-practices> | 官方指南 | 领域取材、上下文节制、具体性校准、模板与易错点 |
| SRC-235 | Evaluating skill output quality / Agent Skills | <https://agentskills.io/skill-creation/evaluating-skills> | 官方指南 | 测试用例、基线、断言、评分与成本记录 |
| SRC-236 | Using scripts in skills / Agent Skills | <https://agentskills.io/skill-creation/using-scripts> | 官方指南 | 脚本接口、非交互、结构化输出、幂等与依赖固定 |
| SRC-237 | Optimizing skill descriptions / Agent Skills | <https://agentskills.io/skill-creation/optimizing-descriptions> | 官方指南 | 触发描述、正负查询、重复运行与训练验证划分 |
| SRC-238 | Equipping agents for the real world with Agent Skills / Anthropic Engineering（2025-10-16） | <https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills> | 厂商工程博客 | 渐进披露、代码确定性、从能力缺口起步、来源安全 |
| SRC-239 | skill-creator/SKILL.md / anthropics/skills | <https://raw.githubusercontent.com/anthropics/skills/main/skills/skill-creator/SKILL.md> | 官方开源技能 | 意图访谈、草稿、基线评测、改进循环、盲评与描述优化 |
| SRC-240 | skills/README.md / anthropics/skills | <https://raw.githubusercontent.com/anthropics/skills/main/README.md> | 官方仓库文档 | 技能目录组织与开放标准归属 |
| SRC-241 | writing-skills/SKILL.md / obra/superpowers | <https://raw.githubusercontent.com/obra/superpowers/main/skills/writing-skills/SKILL.md> | 大型社区技能指南 | TDD 式编写、失败形态分类、措辞微测、描述仅写触发的主张 |
| SRC-242 | agent-skills/README.md / addyosmani | <https://raw.githubusercontent.com/addyosmani/agent-skills/main/README.md> | 社区工程技能包 | 生命周期命令入口与多技能组合的实践 |
| SRC-243 | skills/README.md / vercel-labs | <https://raw.githubusercontent.com/vercel-labs/skills/main/README.md> | 工具官方文档 | 技能 CLI、锁文件内容哈希与提交固定 |
| SRC-244 | skills/README.md / openai | <https://raw.githubusercontent.com/openai/skills/main/README.md> | 官方仓库文档（已弃用） | 仓库迁移与分发形态变化的证据 |
| SRC-245 | plugins/README.md / openai | <https://raw.githubusercontent.com/openai/plugins/main/README.md> | 官方仓库文档 | 插件清单与 skills 目录的打包方式 |
| SRC-246 | Build skills / OpenAI Developers | <https://developers.openai.com/plugins/build/skills.md> | 官方产品文档 | 技能与 MCP 的分工、工作流边界、支持资源与测试类别 |
| SRC-247 | docs/subsystems/skills.md / DeepSeek Harness（公开仓库 master） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/subsystems/skills.md> | 项目官方源码文档 | 技能目录、目录注入、500 字符截断、按需重读正文 |
| SRC-248 | packages/skill/skill-filesystem/README.md / DeepSeek Harness（公开仓库 master） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/packages/skill/skill-filesystem/README.md> | 项目官方包文档 | 本地根目录优先级、扁平形式、扩展字段与变更检测 |
| SRC-249 | .agents/skills/dsh-prose-standard/SKILL.md / DeepSeek Harness（公开仓库 master） | <https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/skills/dsh-prose-standard/SKILL.md> | 仓库内技能实例 | 作用域、输入、排除项与“指导而非脚本”的边界写法 |
| SRC-250 | From Anatomy to Smells: An Empirical Study of SKILL.md in Agent Skills / arXiv:2607.01456 | <https://arxiv.org/abs/2607.01456> | 预印本实证研究 | 真实技能语料中技能异味的普遍性与持续性 |
| SRC-251 | An Empirical Study of Agent Skills' Downstream Utility / arXiv:2610.08875 | <https://arxiv.org/abs/2610.08875> | 预印本实证研究 | 同一技能在不同配置下效果分化，效用的配置依赖性 |
| SRC-252 | Agent Skills Can Be Harmful: An Empirical Study of Skill-Induced Failures in LLM Agents / arXiv:2608.11888 | <https://arxiv.org/abs/2608.11888> | 预印本实证研究 | 技能诱发失败的归因、过度验证与重型流程的成本 |

### 12 项目基线

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-253 | Getting Started（Kubernetes Community） | <https://raw.githubusercontent.com/kubernetes/community/master/contributors/guide/README.md> | 官方贡献指南 | 贡献前置步骤、CLA、行为准则 |
| SRC-254 | Pull Request Process（Kubernetes Community） | <https://raw.githubusercontent.com/kubernetes/community/master/contributors/guide/pull-requests.md> | 官方提交与评审指南 | 本地验证、测试、审批、提交信息、发布说明 |
| SRC-255 | Kubernetes Enhancement Proposals（Kubernetes SIG Architecture） | <https://raw.githubusercontent.com/kubernetes/enhancements/master/keps/README.md> | 官方设计提案规则 | KEP 门槛、共同格式与历史记录 |
| SRC-256 | Kubernetes Security and Disclosure Information（Kubernetes） | <https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/reference/issues-security/security.md> | 官方安全披露政策 | 私密报告、3 个工作日确认、协调披露 |
| SRC-257 | Coding conventions（Rust Compiler Development Guide） | <https://rustc-dev-guide.rust-lang.org/conventions.html> | 官方代码风格指南 | 固定格式化工具、tidy、行宽与豁免 |
| SRC-258 | Adding new tests（Rust Compiler Development Guide） | <https://rustc-dev-guide.rust-lang.org/tests/adding.html> | 官方测试指南 | 缺陷修复回归测试、测试类型选择 |
| SRC-259 | Rust RFCs（rust-lang/rfcs） | <https://raw.githubusercontent.com/rust-lang/rfcs/master/README.md> | 官方设计流程规则 | 实质变更门槛、备选与缺点、最终意见期签署 |
| SRC-260 | Security policy（Rust Programming Language） | <https://rust-lang.org/policies/security/> | 官方安全响应政策 | 私密邮箱、24/48 小时响应、分支修复与公告 |
| SRC-261 | Lifecycle of a pull request（Python Developer’s Guide） | <https://devguide.python.org/getting-started/pull-request-lifecycle/> | 官方贡献流程指南 | PR 测试、提交、CLA、评审、NEWS 与回补 |
| SRC-262 | PEP 1 – PEP Purpose and Guidelines（Python） | <https://peps.python.org/pep-0001/> | 官方设计提案标准 | PEP 类型、赞助、必需章节、评审与归档 |
| SRC-263 | Running and writing tests（Python Developer’s Guide） | <https://devguide.python.org/testing/run-write-tests/> | 官方测试指南 | 测试质量、运行方式、错误路径 |
| SRC-264 | Security policy（Python Developer’s Guide） | <https://devguide.python.org/security/policy> | 官方安全披露政策 | 威胁模型、私密报告、CVE 与安全发布 |
| SRC-265 | Contribution Guide（The Go Programming Language） | <https://go.dev/doc/contribute> | 官方贡献指南 | CLA、Gerrit 评审、gofmt、测试、+2 与合规条件 |
| SRC-266 | Proposing Changes to Go（golang/proposal） | <https://raw.githubusercontent.com/golang/proposal/master/README.md> | 官方设计提案流程 | issue 分流、设计文档、共识与裁决记录 |
| SRC-267 | Go Security Policy（Go Security Team） | <https://go.dev/security/policy> | 官方安全政策 | 7/90 日时效、分流轨道、拒绝 CVSS、回补范围 |
| SRC-268 | Submitting patches（Linux kernel documentation） | <https://docs.kernel.org/process/submitting-patches.html> | 官方贡献指南 | 补丁说明、checkpatch、DCO、评审回应、Tested-by |
| SRC-269 | Linux kernel coding style（Linux kernel documentation） | <https://docs.kernel.org/process/coding-style.html> | 官方代码风格指南 | 制表与行宽、括号风格、人工裁量 |
| SRC-270 | Security bugs（Linux kernel documentation） | <https://docs.kernel.org/process/security-bugs.html> | 官方安全披露政策 | 报告证据、私密联系、公开推迟期限、CVE 政策、AI 报告 |
| SRC-271 | Contributing to Chromium（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/contributing.md> | 官方贡献指南 | 设计文档门槛、CLA、测试、OWNERS、投票与提交队列 |
| SRC-272 | Code Reviews（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/code_reviews.md> | 官方评审政策 | 目录 OWNERS、双人批准、评审期望、覆盖权限 |
| SRC-273 | Testing in Chromium（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/testing/testing_in_chromium.md> | 官方测试指南 | 同笔单元测试、Web 测试、覆盖率参照、稳定性 |
| SRC-274 | Chrome Security FAQ（Chrome Security Team） | <https://chromium.googlesource.com/chromium/src/+/main/docs/security/faq.md> | 官方安全披露问答 | 私密报告、修复约 30 日后公开、匿名保护 |
| SRC-275 | CONTRIBUTING.md（pytorch/pytorch） | <https://raw.githubusercontent.com/pytorch/pytorch/main/CONTRIBUTING.md> | 官方贡献指南 | issue/PR 生命周期、actionable 门槛、lint、测试、机器人合并 |
| SRC-276 | Security Policy（pytorch/pytorch） | <https://raw.githubusercontent.com/pytorch/pytorch/main/SECURITY.md> | 官方安全政策 | 私密 advisory、90 日处理、仅回补当前版本、发布供应链 |

### 实证证据

| 编号 | 来源 | URL | 类型 | 用途 |
|---|---|---|---|---|
| SRC-277 | Parnas, D. L.（1972）. On the criteria to be used in decomposing systems into modules. Communications of the ACM, 15(12). | <https://doi.org/10.1145/361598.361623> | 同行评审期刊论文·概念论证（D） | R1：设计文档说明变化点与模块边界。 |
| SRC-278 | Parnas, D. L., & Clements, P.（1986）. A rational design process: How and why to fake it. IEEE Transactions on Software Engineering, SE-12(1). | <https://doi.org/10.1109/TSE.1986.6312940> | 同行评审期刊论文·概念论证（D） | R2、R3：设计理由与接口文档是必需产物。 |
| SRC-279 | Brooks, F. P.（1975/1995）. The Mythical Man-Month: Essays on Software Engineering, Anniversary Edition. Addison-Wesley（含 1986 年〈No Silver Bullet〉）. | <https://www.pearson.com/en-nz/subject-catalog/p/mythical-man-month-the-essays-on-software-engineering-anniversary-edition/P200000000149/9780201835953> | 经典专著·经验随笔（D） | R4：不得把增加人力当作默认赶工手段；设计需保持概念完整性。 |
| SRC-280 | Nagappan, N., Murphy, B., & Basili, V.（2008）. The influence of organizational structure on software quality: An empirical case study. ICSE 2008. | <https://doi.org/10.1145/1368088.1368160> | 同行评审会议论文·单公司观察（B） | R2、R7：评审应关注跨团队依赖与沟通结构。 |
| SRC-281 | MacCormack, A., Rusnak, J., & Baldwin, C. Y.（2012）. Exploring the duality between product and organizational architectures: A test of the “mirroring” hypothesis. Research Policy, 41(8). | <https://doi.org/10.1016/j.respol.2012.04.011> | 同行评审期刊论文·匹配对比较（B） | R1、R3：模块边界应与团队沟通结构一起设计。 |
| SRC-282 | Rigby, P. C., & Bird, C.（2013）. Convergent contemporary software peer review practices. ESEC/FSE 2013. | <https://doi.org/10.1145/2491411.2491444> | 同行评审会议论文·多组织观察（B） | R6、R7：知识共享应作为评审收益指标。 |
| SRC-283 | Bacchelli, A., & Bird, C.（2013）. Expectations, outcomes, and challenges of modern code review. ICSE 2013. | <https://doi.org/10.1109/ICSE.2013.6606617> | 同行评审会议论文·多方法单公司（B） | R7：评审清单须同时覆盖正确性与可维护性。 |
| SRC-284 | Mäntylä, M. V., & Lassenius, C.（2009）. What types of defects are really discovered in code reviews? IEEE Transactions on Software Engineering, 35(3). | <https://doi.org/10.1109/TSE.2008.71> | 同行评审期刊论文·缺陷分类（B） | R7、R12：评审清单应包含可维护性缺陷类型。 |
| SRC-285 | Sadowski, C., Söderberg, E., Church, L., Sipko, M., & Bacchelli, A.（2018）. Modern code review: A case study at Google. ICSE-SEIP 2018. | <https://doi.org/10.1145/3183519.3183525> | 同行评审会议论文·单公司大样本（B） | R4–R6：默认小变更、单评审人、快反馈，风险高时增评审者。 |
| SRC-286 | SmartBear Software / Cisco（2006）. Code Review at Cisco Systems. In Best Kept Secrets of Peer Code Review. | <https://static1.smartbear.co/support/media/resources/cc/book/code-review-cisco-case-study.pdf> | 厂商案例报告·非同行评审（C） | R4：可作启发式拆分阈值，不得当作因果定律。 |
| SRC-287 | Rafique, Y., & Mišić, V. B.（2013）. The effects of test-driven development on external quality and productivity: A meta-analysis. IEEE Transactions on Software Engineering, 39(6). | <https://doi.org/10.1109/TSE.2012.28> | 同行评审期刊论文·元分析（A） | R8：TDD 作为可选实践，不作全员强制。 |
| SRC-288 | Fucci, D., Erdogmus, H., Turhan, B., Oivo, M., & Juristo, N.（2016）. A dissection of the test-driven development process: Does it really matter to test-first or to test-last? IEEE Transactions on Software Engineering. | <https://doi.org/10.1109/TSE.2016.2616877> | 同行评审期刊论文·受控实验（B） | R8：关注小步粒度与稳定节奏，不强制测试先行顺序。 |
| SRC-289 | Inozemtseva, L., & Holmes, R.（2014）. Coverage is not strongly correlated with test suite effectiveness. ICSE 2014. | <https://doi.org/10.1145/2568225.2568271> | 同行评审会议论文·大样本实验（B） | R9：覆盖率只用于定位缺口，不得单独作充分性门禁。 |
| SRC-290 | Just, R., Jalali, D., Inozemtseva, L., Ernst, M. D., Holmes, R., & Fraser, G.（2014）. Are mutants a valid substitute for real faults in software testing? FSE 2014. | <https://doi.org/10.1145/2635868.2635929> | 同行评审会议论文·实证（B） | R9：变异测试可补充验证，不得代替真实故障评估。 |
| SRC-291 | Sadowski, C., Aftandilian, E., Eagle, A., Miller-Cushon, L., & Jaspan, C.（2018）. Lessons from building static analysis tools at Google. Communications of the ACM, 61(4). | <https://doi.org/10.1145/3188720> | 同行评审期刊论文·行业经验报告（C） | R10：门禁、告警质量、反馈与停用规则要写进规范。 |
| SRC-292 | Zhi, J., Garousi-Yusifoğlu, V., Sun, B., Garousi, G., Shahnewaz, S., & Ruhe, G.（2015）. Cost, benefits and quality of software development documentation: A systematic mapping. Journal of Systems and Software, 99. | <https://doi.org/10.1016/j.jss.2014.09.042> | 同行评审期刊论文·系统映射（A，针对研究格局） | R11：文档要求要写明质量属性、责任人与更新机制，不以数量论质量。 |
| SRC-293 | Aghajani, E., Nagy, C., Linares-Vásquez, M., Moreno, L., Bavota, G., Lanza, M., & Shepherd, D. C.（2020）. Software documentation: The practitioners' perspective. ICSE 2020. | <https://doi.org/10.1145/3377811.3380405> | 同行评审会议论文·问卷（C） | R11：文档须绑定使用者与任务，并明确维护责任。 |
| SRC-294 | Ahmeti, B., Linder, M., Groner, R., & Wohlrab, R.（2024）. Architecture Decision Records in Practice: An Action Research Study. ECSA 2024. | <https://doi.org/10.1007/978-3-031-70797-1_22> | 同行评审会议论文·单公司行动研究（C） | R2：重大决策须有 ADR，写明背景、备选方案、权衡、决定与后果，并考虑存储与发现方式。 |
| SRC-295 | DORA / Google Cloud（2018）. Accelerate State of DevOps Report 2018（与 Forsgren, Humble & Kim 的《Accelerate》同源）. | <https://dora.dev/research/2018/dora-report/> | 行业年度问卷报告（C） | R13：跟踪四项关键指标与能力趋势；行业比较仅作参考。 |
| SRC-296 | Pope, M., & Sillito, J.（2024）. Post-Incident Action Items: Crossroads of Requirements Engineering and Software Evolution. MO2RE 2024 Workshop. | <https://doi.org/10.1145/3643666.3648578> | 同行评审会议论文·探索性研究（C） | R14：复盘应追问行动项是否触达文化、流程等系统条件，不能只统计关闭数。 |
| SRC-297 | Fakhoury, S., Ma, Y., Arnaoudova, V., & Adesope, O.（2018）. The effect of poor source code lexicon and readability on developers' cognitive load. ICPC 2018. | <https://doi.org/10.1145/3196321.3196347> | 同行评审会议论文·受控理解实验（B） | R12：评审检查命名与可读性，可用工具提示语言反模式。 |
| SRC-298 | Muñoz Barón, M., Wyrich, M., & Wagner, S.（2020）. An empirical validation of cognitive complexity as a measure of source code understandability. ESEM 2020. | <https://doi.org/10.1145/3382494.3410636> | 同行评审会议论文·系统检索与元分析（A） | R12：可作筛选难读代码的启发式，不得作唯一硬门禁。 |
| SRC-299 | Menzies, T., Nichols, W., Shull, F., & Layman, L.（2017）. Are delayed issues harder to resolve? Revisiting cost-to-fix of defects throughout the lifecycle. Empirical Software Engineering, 22. | <https://doi.org/10.1007/s10664-016-9469-x> | 同行评审期刊论文·大样本档案分析（B） | R15：不得把「越早修越省」当作普遍定量定律，应以本地数据验证投资。 |

## 补充：调研中的作者副本与全文镜像

以下 URL 出现在调研简报的来源记录中，是同一文献的补充链接（不单独编号）：

- <https://www.cs.umd.edu/~basili/publications/proceedings/P125.pdf> — S04，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Nagappan, N., Murphy, B., & Basili, V.（2008）. The influence of organizational structure on software quality: An empirical case study. ICSE 2008.
- <https://cdn.prod.website-files.com/6844462b1f6c3817fecff64d/68486a5544f40f5751002e34_ee686e_c8745b96a8f0490da0e3b457d0736e58.pdf> — S05，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：MacCormack, A., Rusnak, J., & Baldwin, C. Y.（2012）. Exploring the duality between product and organizational architectures: A test of the “mirroring” hypothesis
- <https://storage.googleapis.com/gweb-research2023-media/pubtools/4476.pdf> — S09，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Sadowski, C., Söderberg, E., Church, L., Sipko, M., & Bacchelli, A.（2018）. Modern code review: A case study at Google. ICSE-SEIP 2018.
- <https://storage.googleapis.com/gweb-research2023-media/pubtools/4365.pdf> — S15，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Sadowski, C., Aftandilian, E., Eagle, A., Miller-Cushon, L., & Jaspan, C.（2018）. Lessons from building static analysis tools at Google. Communications of the AC
- <https://pureadmin.qub.ac.uk/ws/portalfiles/portal/180321024/SM_Documentation_revison_Sept_26.pdf> — S16，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Zhi, J., Garousi-Yusifoğlu, V., Sun, B., Garousi, G., Shahnewaz, S., & Ruhe, G.（2015）. Cost, benefits and quality of software development documentation: A syste
- <https://csnagy.github.io/research/pdfs/2020/Aghajani2020-preprint.pdf> — S17，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Aghajani, E., Nagy, C., Linares-Vásquez, M., Moreno, L., Bavota, G., Lanza, M., & Shepherd, D. C.（2020）. Software documentation: The practitioners' perspective.
- <https://rebekkaa.github.io/files/2024_ECSA.pdf> — S18，[empirical-evidence-register.md](<research/empirical-evidence-register.md>)：Ahmeti, B., Linder, M., Groner, R., & Wohlrab, R.（2024）. Architecture Decision Records in Practice: An Action Research Study. ECSA 2024.

## 随仓库分发的第三方 Skill

`.agents/skills/` 下的三个文档写作 Skill（`dsh-doc-standards`、`dsh-prose-standard`、`dsh-trim-cot-leakage`）改写自 DeepSeek Harness 的 `.agents/skills/`（提交 `f4d1d3fb253d33627ea8f5a33cbe32d38cd433cc`）。上游后来在 `0b5eba0c8d` 中将 `dsh-doc-standards` 重构为 `dsh-doc-writing`；本仓库按用户要求保留原名与原来的三项拆分。原文按 MIT 许可分发，Copyright (c) 2026 DeepSeek；改写说明与许可证全文见 [.agents/skills/README.md](<../.agents/skills/README.md>)。

- 上游源码：<https://github.com/deepseek-ai/deepseek-harness/tree/f4d1d3fb253d33627ea8f5a33cbe32d38cd433cc/.agents/skills>
- 上游许可证：<https://github.com/deepseek-ai/deepseek-harness/blob/master/LICENSE>

## 说明与未覆盖

- 部分来源为书籍、厂商工程实践或作者观点，不是可重复实验；其适用边界在各调研简报中标注。
- 部分页面（如 ACM/CACM、ISO 预览、扫描版 PDF）无法完整自动读取，已在简报的「未覆盖/证据不足」中说明所采用的核对方式与限制。
- 本表不收录仅在项目内部出现、没有公开 URL 的私有材料；如规范需要引用内部文档，应在项目的本地附录登记。
