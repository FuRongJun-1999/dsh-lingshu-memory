# 架构与设计流程调研简报

## 范围与结论摘要

本简报讨论通用软件项目的架构设计与设计流程，不涉及具体 API 契约与代码风格。核心结论有五：

1. 架构设计的起点是可验证的质量属性与约束，不是模式或技术选型。ISO/IEC 25010:2023 给出九类产品质量特性 [S01][S02]，但没有规定如何取舍；优先级须由利益相关者的关注点和可度量场景确定 [S03][S11]。
2. 最小闭环是：问题与约束 → 质量场景 → 备选方案与权衡 → 决策记录 → 边界、接口、数据与失败模式 → 轻量架构描述 → 评审 → 适应度函数复查。
3. 决策与理由必须留痕；ADR 的生命周期、备选方案和后果比结论本身更重要 [S04][S05][S06]。
4. 边界要从领域语言与数据所有权推导，并用可执行的依赖规则守住；架构描述只服务沟通，不是文档负担 [S07][S08][S15][S19]。
5. 架构随环境演进；在拆分服务与引入分布式复杂性之前，应先尝试模块化程度良好的单体 [S17][S18]。

## 关键发现

### 1. 质量属性决定结构

ISO/IEC 25010:2023 的九项产品质量特性为功能适合性、性能效率、兼容性、交互能力、可靠性、信息安全、可维护性、灵活性、安全性 [S01][S02]。相较 2011 版，新增安全性，以交互能力替代可用性、以灵活性替代可移植性 [S01]。该标准提供的是分类词汇与定义，不是优先级算法；可维护性的子特性包括模块化、可修改性、可测试性等 [S02]，恰是架构决策最常影响的部分。ISO/IEC/IEEE 42010:2022 把架构描述组织在利益相关者及其关注点周围，用视图与视点表达，并包括决策与理由 [S03]。ATAM 则以质量属性场景（效用树）为输入，产出风险、敏感点和权衡点 [S11]。因此规范应要求把“可靠性高”改写为可度量的刺激—响应场景；只有能测量的属性才可检验。

### 2. 轻量级设计流程

综合上述来源，建议的最小流程为八步：①写清问题、目标/非目标、约束与利益相关者；②为最高优先级质量属性写可验证场景；③列出至少两个备选方案及权衡；④对架构上重要的决策写 ADR；⑤划定上下文/模块边界与依赖方向；⑥说明接口职责、数据所有权与一致性；⑦列出远程调用与外部依赖的失败模式；⑧形成最小架构描述并评审。Google 的设计文档结构可作模板：背景与范围、目标与非目标、实际设计、考虑过的备选方案、横切关注点 [S09]；多数团队要求重大项目动工前审批设计文档，并把设计讨论当作编码前的评审 [S10]。文档应聚焦权衡，而不是照抄接口定义、完整 schema 或伪代码 [S09]。

### 3. 决策记录

AD 是有理由的设计选择，ADR 记录单个决策及其理由、权衡和后果；项目中的 ADR 集合即决策日志 [S04]。AWS 指南要求至少包含背景、决策与后果，并建议状态、变更记录和责任人；已接受的 ADR 不可变，新决策通过新 ADR 取代旧 ADR [S06]。决策范围包括结构模式、非功能要求、组件依赖、接口契约与构建技术 [S06]。MADR 提供更结构化的模板：背景与问题陈述、备选方案、决策结果（所选方案与理由）、后果，以及各选项的利弊 [S05]。可规定采用其一，但不得缺少备选与权衡。

### 4. 架构描述：C4 与 arc42

C4 用软件系统、容器、组件、代码四级抽象及对应图描述静态结构，另有系统全景、动态、部署图；它与记法和工具无关 [S07]。arc42 是可按需裁剪的十二节模板：引言与目标、约束、上下文与范围、解决方案策略、构建块视图、运行时视图、部署视图、横切概念、架构决策、质量要求、风险与技术债、词汇表；它适合 docs-as-code，并另有单页画布 [S08]。两者互补：C4 适合搭图，arc42 适合组织结构化说明；42010 提醒每个视图要有对应的视点并回应特定关注点 [S03]。规范宜要求“最小视图集”：系统上下文、容器/构建块边界、关键运行时场景与部署，不强制写满十二节。

### 5. 模块边界、依赖规则与领域建模

限界上下文把大模型切成各自一致的小模型；Fowler 引用 Evans 指出，大系统的领域模型总体统一既不可行也不经济 [S15]。每个上下文可以有各自的通用语言；同一词语在不同上下文含义不同，应当显式说明 [S13]。通用语言由开发者与领域专家共同建立，要求严格、无歧义，并随理解加深而演进 [S16]。Microsoft 指出，DDD 只应用于具有显著业务规则的复杂领域，简单 CRUD 可用更简单的方式 [S14]；服务应围绕业务能力、以高内聚低耦合为判据，而非按技术层拆分 [S13]。依赖方向必须明确：例如 DDD 分层中领域层不依赖其他层，各层只与特定层通信 [S14]。要求可执行：ArchUnit 通过字节码分析检查包、类、层与切片间依赖，发现循环依赖，并可作为普通单元测试运行 [S19]。

### 6. 演进式架构与适应度函数

演进式架构强调在多个维度上支持受引导的增量变化；适应度函数是对某架构特性的客观完整性评估，可用测试、指标、监控、日志等实现，分为触发式与持续式、原子式与整体式等类型 [S20]。ArchUnit 的架构测试就是可落地的一例 [S19]。规范可要求为最高优先级质量属性各设一个 fitness function，写明阈值、触发频率与负责人；不能自动化的，保留人工评审作为显式检查。

### 7. 反模式与分布式误区

《Big Ball of Mud》把“泥球”定义为随意堆砌、由权宜而非设计主导的系统，并列出一次性代码、逐步生长、保持可用、剪切层、扫到地毯下、重建等促成力量 [S12]。它提示：边界失守往往不是一次错误，而是长期局部最优的累积。分布式设计还常犯八项错误假设：网络可靠、延迟为零、带宽无限、网络安全、拓扑不变、只有一个管理员、传输成本为零、网络同构 [S22]。Waldo 等人更早指出，分布式对象与本地对象本质不同，程序员必须处理延迟、不同的内存访问模型、并发与部分失败；试图掩盖这些差异的系统难以满足健壮性与可靠性要求 [S21]。因此，远程交互必须在设计中说明失败模式与恢复策略。Fowler 提醒微服务有额外复杂度与成本，除非系统复杂到单体难以管理，否则不应考虑微服务 [S18]；他观察到成功的微服务故事多由过大的单体拆分而来，而从零搭建常陷入麻烦 [S17]。

## 争议与边界

设计文档的收益是共识、早期发现问题与组织记忆，但写文档有成本；Google 的实践文章明确建议在问题或方案不复杂、文档沦为实施手册时不要写 [S09]。文档篇幅也有弹性：大项目约 10–20 页，小改动可用 1–3 页，这些是经验值而非标准 [S09]。ATAM 是重型评审（通常 3–4 天，含九个步骤），适合高风险系统，不应机械套用于每次变更 [S11]。微服务的采用同样是条件判断，而非先进性的标志 [S17][S18]。DDD 的边界不一定等于微服务边界：Microsoft 的示例把二者对应，其他团队可先做同一进程内的模块边界 [S14]。标准与论文的证据强度也不同：ISO 25010 是质量分类，42010 是描述规范，本身不提供流程有效性的证据；ATAM 的来源是方法说明，本次未核到对其效果的独立对照评估；Fowler 的观察是经验性总结，可能受幸存者偏差影响。适应度函数虽被称为“客观”，但阈值选择与度量方式仍含主观判断，且自动化的可行性取决于语言与工具生态。以上边界应在规范中以“应当/可以”而非一律“必须”表述。

## 建议纳入规范的要求

- **R1（MUST）** 每项非平凡设计必须写明问题、目标与非目标、约束、利益相关者及其关注点，并为至少三个最高优先级质量属性给出可度量的场景。检查：文档缺任一项或场景不可测量，则评审不通过。
- **R2（MUST）** 影响结构、质量属性、依赖、接口、成本或难以回滚的决策，必须有一份 ADR，含背景、备选方案、决定、后果与状态。检查：正文能追溯到 ADR；被取代的旧 ADR 保留并链接新 ADR。
- **R3（SHOULD）** ADR 采用 `提议→接受/拒绝→被取代` 的生命周期；已接受后若需改变决定，应新写 ADR 而非改写原记录。[S06]
- **R4（MUST）** 每个模块或限界上下文必须写明职责、公开接口、数据所有权、允许与禁止的依赖。检查：边界清单与目录/构建模块一致。
- **R5（SHOULD）** 依赖规则应当用静态检查或架构测试在 CI 中执行；违反分层、切片或出现循环依赖应使构建失败。无法自动化时须记录理由。
- **R6（SHOULD）** 每个限界上下文应维护术语表，使同一术语在对话、文档与代码中一致；同词异义须显式标注。
- **R7（MUST）** 对每个跨进程或外部依赖，设计必须列出失败模式（超时、重试、重复、部分失败、降级）及恢复方式；不得默认本地调用语义适用于远程调用。
- **R8（SHOULD）** 拆分服务或模块前，应先写明数据所有权、事务边界与一致性要求；缺乏充分收益与运维条件时，优先保持模块化的单体。
- **R9（SHOULD）** 为最高优先级的质量属性各定义一个适应度函数，写明定义、阈值、触发频率与负责人；可自动化的纳入 CI，关键项失败时阻断合并或发布。
- **R10（MUST）** 重大设计在编码前须经评审；评审记录须包含结论、未解决风险、责任人与复核期限。检查：设计文档或工单可检索到记录。
- **R11（SHOULD）** 架构描述应以文档即代码维护，并有负责人和最后复核日期；关键视图至少覆盖系统上下文、构建块边界、关键运行时场景与部署。
- **R12（MUST NOT）** 不得无记录地合入已知的边界违反或依赖违规；例外须有 ADR 或风险记录并设定到期时间。

## 建议的检查清单

- [ ] 问题、目标与非目标、约束、利益相关者已写明。
- [ ] 最高优先级质量属性有可度量场景，其余明确的列为非目标。
- [ ] 关键决策均有 ADR，含备选方案、后果与状态。
- [ ] 架构描述包含上下文、构建块边界、关键运行时场景和部署视图，且标明读者与关注点。
- [ ] 模块职责、公开接口、数据所有权、依赖方向明确。
- [ ] 依赖规则已自动化检查；无未登记的循环依赖。
- [ ] 术语表与代码、文档一致；同词异义已标注。
- [ ] 数据一致性、事务边界与跨服务失败模式已写清。
- [ ] 关键质量属性有适应度函数、阈值与负责人。
- [ ] 设计评审已记录，风险有责任人与期限。
- [ ] 文档有负责人和复核日期，采用文档即代码。
- [ ] 分布式设计逐项检查了八项误区与本地/远程差异。


## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | ISO/IEC 25010:2023（Product quality model）/ ISO、IEC | https://cdn.standards.iteh.ai/samples/78176/13ff8ea97048443f99318920757df124/ISO-IEC-25010-2023.pdf | 国际标准（官方预览 PDF） | 质量特性定义、2023 版变更 |
| S02 | ISO/IEC 25010 页面 / ISO 25000 Portal | https://iso25000.com/index.php/en/iso-25000-standards/iso-25010 | 标准说明门户 | 九项特性及子特性清单 |
| S03 | ISO/IEC/IEEE 42010:2022（Architecture description）/ ISO、IEC、IEEE | https://cdn.standards.iteh.ai/samples/74393/fc7b7f103d8446a4b87a3261e31370d3/ISO-IEC-IEEE-42010-2022.pdf | 国际标准（官方预览 PDF） | 架构描述、利益相关者、视图与视点、决策理由 |
| S04 | Architectural Decision Records (ADRs) / adr.github.io | https://adr.github.io/ | 社区知识库与规范入口 | AD、ADR、决策日志的定义 |
| S05 | MADR — Markdown Architectural Decision Records / adr.github.io | https://adr.github.io/madr/ | 模板规范 | MADR 模板字段与示例 |
| S06 | Architectural decision record process / AWS Prescriptive Guidance | https://docs.aws.amazon.com/prescriptive-guidance/latest/architectural-decision-records/adr-process.html | 云厂商官方工程指南 | ADR 内容、状态、评审与生命周期 |
| S07 | The C4 model for visualising software architecture / Simon Brown | https://c4model.com/llms.txt | 方法官方网站文本 | C4 四级抽象、图种与工具无关性 |
| S08 | arc42 模板总览与文档 / Gernot Starke、Peter Hruschka | https://arc42.org/overview | 架构文档模板官方站点 | arc42 十二节结构、裁剪与 docs-as-code |
| S09 | Design Docs at Google / Malte Ubl（Google 工程师） | https://www.industrialempathy.com/posts/design-docs-at-google/ | 大型组织实践文章 | 设计文档的结构、篇幅、权衡与不写的情形 |
| S10 | Software Engineering at Google，第 10 章 Documentation / Google | https://abseil.io/resources/swe-book/html/ch10.html | 官方书籍章节 | 设计文档先于编码、评审方式与横切关注点 |
| S11 | Architecture Tradeoff Analysis Method® Collection / CMU SEI | https://www.sei.cmu.edu/library/architecture-tradeoff-analysis-method-collection/ | 研究机构方法说明 | ATAM 的场景评估、风险、敏感点与权衡点 |
| S12 | Big Ball of Mud / Brian Foote、Joseph Yoder（PLoP 1997） | https://www.laputan.org/mud/ | 模式语言论文 | 泥球定义与促成力量 |
| S13 | Use Domain Analysis to Model Microservices / Microsoft Learn | https://learn.microsoft.com/en-us/azure/architecture/microservices/model/domain-analysis | 厂商官方文档 | 限界上下文、通用语言、按业务能力划分 |
| S14 | Designing a DDD-oriented microservice / Microsoft Learn | https://learn.microsoft.com/en-us/dotnet/architecture/microservices/microservice-ddd-cqrs-patterns/ddd-oriented-microservice | 厂商官方文档 | DDD 适用范围与分层依赖 |
| S15 | Bounded Context / Martin Fowler | https://martinfowler.com/bliki/BoundedContext.html | 权威实践者术语页 | 限界上下文的动机与模型统一的代价 |
| S16 | Ubiquitous Language / Martin Fowler | https://martinfowler.com/bliki/UbiquitousLanguage.html | 权威实践者术语页 | 通用语言的定义与演进 |
| S17 | Monolith First / Martin Fowler | https://martinfowler.com/bliki/MonolithFirst.html | 权威实践者文章 | 单体优先的经验观察及其限定 |
| S18 | Microservice Premium / Martin Fowler | https://martinfowler.com/bliki/MicroservicePremium.html | 权威实践者文章 | 微服务的额外成本与适用条件 |
| S19 | ArchUnit User Guide 1.5.1 / ArchUnit | https://www.archunit.org/userguide/html/000_Index.html | 开源项目官方文档 | 架构依赖规则的可执行检查与循环依赖检测 |
| S20 | Building Evolutionary Architectures / Neal Ford、Rebecca Parsons、Patrick Kua | https://nealford.com/books/buildingevolutionaryarchitectures.html | 作者书籍页 | 演进式架构与适应度函数的定义 |
| S21 | A Note on Distributed Computing（SMLI TR-94-29）/ Waldo、Wyant、Wollrath、Kendall（Sun Microsystems） | https://sites.cc.gatech.edu/classes/AY2010/cs4210_fall/papers/smli_tr-94-29.pdf | 技术报告（大学课程镜像 PDF） | 本地与远程调用的差异、部分失败 |
| S22 | The Eight Fallacies of Distributed Computing / Peter Deutsch（James Gosling 站点） | https://nighthacks.com/jag/res/Fallacies.html | 原始清单（一手短文） | 八项分布式错误假设 |

## 未覆盖/证据不足

- ISO 官网对自动访问返回 403；S01、S03 经 iTeh Standards 的标准预览 PDF 核对，只读到前言、目录、部分定义与正文，未核全文；S02 是 ISO 25000 门户的说明页。九项特性的中文名为本报告译名。
- 本次未找到关于 ADR、C4、arc42 或适应度函数采用效果的对照实验或统计证据；相关判断来自标准文本、官方文档、实践者文章与书籍，不能当作因果结论。
- ATAM 的成本与收益缺少可比较的量化数据；本文的轻量评审是结合实践提出的，不是 SEI 的结论。
- 自动化的架构适应度函数只在 Java 生态的 ArchUnit 上核验，其他语言生态未覆盖。
- 未覆盖：团队拓扑与组织设计、API 契约细节、威胁建模与安全架构、数据架构、成本建模、AI/ML 系统、前端架构、可访问性。
- S22 是 Peter Deutsch 的八项误区原始清单（由 James Gosling 站点转载）；清单形成较早，本报告未核其后来的实证研究。
- 访问时间 2026-12-20；标准版本为 ISO/IEC 25010:2023 与 ISO/IEC/IEEE 42010:2022；网页内容以该日所见为准。
