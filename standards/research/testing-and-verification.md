# 测试与验证调研简报

## 范围与结论摘要

本简报覆盖通用软件项目的测试层级、测试设计、测试替身、覆盖率、flaky tests、回归、性能基准、CI 门禁与 LLM/统计系统 eval，不绑定特定语言或组织。来源均于 2026-12-20 实际打开或下载核对。结论如下。

1. 层级与形状是风险与反馈成本的启发式，不是固定配比；可执行的是按资源隔离度分层并强制执行约束。[S02][S03][S04][S05]
2. 有效测试证据来自行为/状态断言、边界与 property-based 设计、变异测试和可重复回放；覆盖率只是风险信号。[S07][S11][S12][S13][S17]
3. 测试替身和 TDD 都有适用边界：优先真实实现、用契约测试校验边界；TDD 对质量有小幅正向证据，对生产率影响不清。[S08][S10][S19]
4. flaky tests 是信任与成本问题（Google：约 1.5% 运行、近 16% 测试、约 84% 的通过转失败涉及 flaky），重跑不能代替修复。[S18]
5. “测试完成”最低必须是可复现证据包：变更级回归测试、覆盖率及未覆盖说明、CI 门禁记录；性能与统计 eval 另须报告不确定性和可检出差异。[S23][S24][S25]

## 关键发现

### 层级、形状与测试边界

Google 2015 年把 70/20/10（单元/集成/端到端）称为“a good first guess”，同时把倒金字塔和沙漏列为反模式 [S04]。Fowler 强调广栈测试通常慢、脆、贵，但也明确例外：若高层测试快、稳定、低成本，底层测试可不必要 [S02]。2021 年 Fowler 更指出，honeycomb、trophy 等形状的第二大问题是 unit/integration 语义不清：solitary 与 sociable 的单元测试常被混为一谈；他眼中最大的问题是为比例而争论 [S03]。相比之下，Google 的小/中/大测试按隔离约束命名：小测单进程、无网络/数据库/文件系统；中测可用本机 localhost；大测可依赖外部系统；时间上限分别约 60、300、900 秒以上 [S05]。组织应要求测试标注层级，并由 CI 验证这些约束（如小测禁真实网络）。大测能补足保真度但更易非确定 [S09]；跨服务边界用契约测试 [S10]。

### 测试设计：先定义预期，再选工具

ISTQB CTFL v4.0.1 将等价类划分定义为：按测试对象处理方式相同的预期把数据划为非空、不重叠的类，每类取一个代表值；边界值分析仅适用于有序划分，分 2 值与 3 值，3 值更严格，不适用时不得滥用 [S17]。property-based 测试要求“对描述范围的所有输入成立”，由工具随机选择含边缘情况的输入 [S14]；QuickCheck 展示了随机生成和缩小反例的机制 [S16]；Hypothesis 会自动保存失败输入，并可用 @example 或 @reproduce_failure 回放 [S15]。变异测试向代码植入故障，测试失败即“杀死”mutant，否则其存活；它比只知执行未检查结果的行/分支覆盖更能暴露“执行过但没断言” [S13][S11]。golden/approval/snapshot 测试把稳定输出作为基线，适合字段很多的对象或大结构，但基线的审批、diff 审查和易变值规范化必须显式管理，不能代替针对性断言与契约测试 [S21]。pytest fixture 的作用域、yield 清理与 autouse 说明共享状态和顺序耦合是隔离风险 [S22]。

### 测试替身、契约与 TDD 证据

Google 的单元测试经验是“测行为不测方法、通过公有 API、测状态而非交互” [S07]。测试替身章指出，真实实现通常优先，过度 mock 会导致测试脆弱、维护高而漏检多；fake 必须保持 API 契约保真度，交互测试只在特定场景有价值 [S08]。Fowler 的契约测试解决“替身是否仍是真实服务”的问题：让消费者驱动的契约测试在提供者侧运行，可发现契约漂移 [S10]。TDD 的 27 项研究元分析结论是：总体上对外部质量有较小正向效应，对生产率几乎无可辨别影响；但工业研究的质量提升与生产率下降都更大，测试投入差异大时生产率下降更明显 [S19]。因此，证据支持把 TDD 作为可选的设计方法，而不支持强制所有任务采用，也不能宣称其必然提高交付速度。

### 覆盖率、flaky 与统计证据

Google 的实践文章认为覆盖率是有损的间接指标：高覆盖率不保证测试质量，项目级超过 90% 的目标大多不值得，而“每次提交 90% 是较低门槛、99% 是合理目标”是 Google 的具体建议 [S11]。Inozemtseva 与 Holmes 对 5 个 Java 项目的研究发现，在控制测试套件规模后，覆盖率与有效性仅低到中等相关，更强的覆盖准则也未提供更多洞见，故不应把覆盖率当质量目标 [S12]。因此，覆盖率用于发现未测代码和防倒退，断言质量另用变异测试与评审补证 [S13]。flaky 上，Google 2016 报告约 1.5% 的测试运行 flaky、近 16% 的测试有某种 flakiness、约 84% 的通过转失败涉及 flaky；自动重跑和隔离能减少阻塞，却可能掩盖真实竞态 [S18]。性能方面，Kalibera 与 Jones 指出现代系统非确定，单次结果不可靠，应该做足够重复并用效应量置信区间报告 [S24]。LLM/统计 eval 也应当作实验：报告标准误、相关问题用聚类标准误、模型比较用题目级配对差值、并用功效分析规划样本量；否则小的分数差可能只是题目抽样波动 [S23]。

### 什么证据才算“测试完成”

“全部测试通过”只说明被执行的断言未失败，不足以证明正确或可交付。最低证据应包括：可追溯至 commit 的执行记录与复现命令；新增/变更行为的断言和已修缺陷的回归测试；未覆盖语句、存活 mutant 或残余风险的解释与责任人；CI 必需检查结果；性能与统计 eval 的重复次数和不确定性。探索性测试发现的问题同样要补自动化测试 [S06]。flaky 重试通过不得算通过；隔离须登记并限期。高风险变更缺失上述证据时，应判定验证未完成，而不是“无证据表明有问题”。

## 争议与边界

- **测试杯（Test Cup）**：SeleniumConf 2020 的提案主张从测试金字塔演进到 test automation cup，以现代测试栈重新设计自动化组合 [S20]。公开提案仅有提纲，未给出样本、检出率、成本或对照；只能记为实践主张，不能据此得出“应取代金字塔”。
- **形状与比例**：Fowler 认为百分比之争会分散注意力，关键是测试能否建立清晰边界、快速稳定、只因有用原因失败 [S03]。金字塔、honeycomb、trophy 各有前提，选择取决于架构、风险、反馈成本与缺陷史，不能把 70/20/10 当普适硬标准 [S02][S04]。
- **覆盖率门槛**：Google 的 90/99 建议是特定组织的经验 [S11]，ICSE 研究质疑控制套件规模后的覆盖率与有效性相关性 [S12]。覆盖率可作风险指示与防倒退门槛，不能证明测试质量；把 100% 当目标尤其证据不足。
- **TDD**：单一元分析显示小幅质量收益且生产率证据不清 [S19]，不能据此强制采用。
- **测试替身**：classic 与 mockist 无普适赢家 [S03][S08]；优先真实实现并用契约测试降低漂移风险 [S08][S10]。
- **统计 eval**：所引论文是预印本，提供了抽样误差的统计方法，但不解决数据污染、基准效度、评分者偏差、分布外泛化与安全性；这些需另行验证。

## 建议纳入规范的要求

R1（MUST）每项缺陷修复必须添加修复前稳定失败、修复后通过的自动回归测试；探索性测试或线上事故发现的问题同样补自动化测试；无法自动化时，PR 必须记录理由、替代验证和批准人。[S06]

R2（MUST）每个变更必须声明所增/改测试的层级、依赖和运行命令；小/中/大测（或等价隔离级别）必须能由 CI 按是否访问外部网络、数据库、文件系统等约束自动检查；层级选择按风险与反馈成本，不得以固定 70/20/10 或任一形状比例作为通用门禁。[S02][S04][S05][S06]

R3（MUST）测试必须优先通过公有接口断言可观察行为和状态；仅在跨边界交互本身是契约（协议、命令、审计）时断言调用顺序；使用替身时必须有明确契约依据，外部服务边界必须有契约测试校验替身与真实提供者的一致性。[S07][S08][S10]

R4（MUST）对于每条业务规则，测试设计必须列出有效/无效等价类，并按每个等价类至少一个代表值取例；对于有序边界必须写明采用 2 值或 3 值策略并覆盖边界及相邻值；用例、预期和需求来源必须可追溯。[S17]

R5（SHOULD）对于可表达为“所有合法输入均成立”的不变式应当添加 property-based 测试；使用后必须记录随机种子、工具版本与失败输入，将收缩后的最小反例固化为显式回归用例；生成策略不得依赖未重置的外部状态。[S14][S15][S16]

R6（SHOULD）高风险或断言薄弱模块应当定期运行变异测试，报告 mutation score、存活 mutant 和等价性评审结论；未做变异测试时，不得仅以行覆盖率宣称断言充分。[S11][S13]

R7（MUST）变更必须报告新增/变更代码的覆盖率及主要未覆盖原因；阈值须写入仓库配置并经评审（Google 的每次提交 90%/99% 只是组织经验）；不得以项目总体覆盖率、100% 目标或覆盖率作为唯一证据判定测试质量。[S11][S12]

R8（MUST）golden/approval/snapshot 基线必须与代码同评审、同入库；必须禁止无评审的自动 UPDATE；基线 diff 必须在 PR 中可见并说明属于有意行为变化；时间、随机数、路径、地址等易变值必须显式规范化，不得用宽松过滤掩盖语义变化。[S21]

R9（MUST）测试必须可重复且顺序无关：必须固定时钟、时区、locale、随机种子和可控外部依赖；fixture 必须清理状态并限制共享作用域；同一 commit 按记录命令重复或逆序运行必须得到相同结果。[S01][S05][S15][S22]

R10（MUST）CI 不得把默认重试后通过当作证据；flaky test 必须登记、指派 owner 和期限，隔离出阻塞门禁并继续修复；短期重试只能作隔离手段，隔离清单必须可见，长期隔离不得掩盖真实竞态。[S18]

R11（MUST）每个变更必须由 CI 自动构建并运行相关测试，失败或未完成的必需检查必须阻止合并；主干必须保持可发布状态，构建失败优先修复，反馈时长以分钟级为目标，慢测单独调度。[S25]

R12（MUST）交付证据必须包含 commit SHA、执行命令、依赖/环境版本、测试数据或生成方式、随机种子、通过/失败数和日志/报告位置；他人须能按记录从干净环境重放关键失败样例；证据不足时不得宣称“已验证”。[S15][S23][S24]

R13（MUST，若性能是需求）基准必须使用代表性工作负载，在受控环境中重复运行，并报告运行次数、离散度、效应量置信区间及软硬件版本；不得用单次最好成绩或未重复的最小值判定回归；须在运行前约定最小有意义差异。[S24]

R14（MUST，对进入发布门禁的 LLM/统计 eval）必须报告数据/抽样单位、样本量、评分规则与评分器版本、模型版本与解码参数；报告均值时必须报告标准误或置信区间；相关题目用聚类标准误，模型比较用题目级配对差值，并用功效分析说明可检出的最小差异；不得把“不显著”写成“等效”；原始输出必须可复核。[S23]

## 建议的检查清单

- [ ] PR 写明变更、测试层级、运行命令、commit SHA、环境与结果。
- [ ] 新增/修改行为有断言；缺陷修复有修复前失败的回归测试；探索性发现已补测。
- [ ] 等价类、边界和业务规则有映射；高风险属性有 property-based 反例和随机种子。
- [ ] 无未评审 golden 更新；fixture 清理与隔离约束的自动检查通过。
- [ ] 变更代码覆盖率和未覆盖说明齐全；高风险模块有变异测试或等价人工评审。
- [ ] 同一 commit 重复运行、逆序运行稳定；时钟、时区、随机和外部依赖已固定。
- [ ] 无默认重试放行；flaky 有 owner、期限和隔离记录。
- [ ] CI 必需检查已通过；无失败项被跳过或静默忽略。
- [ ] 性能报告有重复次数、离散度和置信区间；单次跑分未作为结论。
- [ ] LLM/统计 eval 有样本量、方差或置信区间、评分规则和版本，原始输出可复核。
- [ ] 未覆盖风险有责任人和书面接受；否则不标记完成。

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Test Desiderata（Kent Beck 等） | https://testdesiderata.com/ | 工程经验清单 | 测试的 12 项属性及相互取舍 |
| S02 | Test Pyramid（Martin Fowler，2012） | https://martinfowler.com/bliki/TestPyramid.html | 技术博客 | 金字塔的原意、成本假设与例外 |
| S03 | On the Diverse And Fantastical Shapes of Testing（Martin Fowler，2021） | https://martinfowler.com/articles/2021-test-shapes.html | 技术博客 | 金字塔、honeycomb、trophy 争议与术语问题 |
| S04 | Just Say No to More End-to-End Tests（Mike Wacker，Google Testing Blog，2015） | https://testing.googleblog.com/2015/04/just-say-no-to-more-end-to-end-tests.html | 大厂工程博客 | 70/20/10 的原始表述与反模式 |
| S05 | Test Sizes（Simon Stewart，Google Testing Blog，2010） | https://testing.googleblog.com/2010/12/test-sizes.html | 大厂工程博客 | 小/中/大测试的隔离约束与时间上限 |
| S06 | Testing Overview，Software Engineering at Google 第 11 章（Google） | https://abseil.io/resources/swe-book/html/ch11.html | 书籍公开章节 | 测试规模、覆盖率局限、自动化回归测试 |
| S07 | Unit Testing，Software Engineering at Google 第 12 章（Google） | https://abseil.io/resources/swe-book/html/ch12.html | 书籍公开章节 | 公有 API、行为与状态断言、测试可维护性 |
| S08 | Test Doubles，Software Engineering at Google 第 13 章（Google） | https://abseil.io/resources/swe-book/html/ch13.html | 书籍公开章节 | 替身类型、保真度、优先真实实现 |
| S09 | Larger Testing，Software Engineering at Google 第 14 章（Google） | https://abseil.io/resources/swe-book/html/ch14.html | 书籍公开章节 | 大测的保真度价值与不确定性 |
| S10 | Contract Test（Martin Fowler，2011） | https://martinfowler.com/bliki/ContractTest.html | 技术博客 | 替身漂移与消费者驱动契约测试 |
| S11 | Code Coverage Best Practices（Google Testing Blog，2020） | https://testing.googleblog.com/2020/08/code-coverage-best-practices.html | 大厂工程博客 | 覆盖率的用途、阈值经验与变异测试 |
| S12 | Coverage Is Not Strongly Correlated with Test Suite Effectiveness（Inozemtseva、Holmes，ICSE 2014） | https://www.cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf | 同行评审论文 | 控制套件规模后覆盖率与有效性相关性弱 |
| S13 | PIT Mutation Testing | https://pitest.org/ | 开源项目官方文档 | 变异测试原理及对行覆盖的局限说明 |
| S14 | Welcome to Hypothesis!（Hypothesis 文档） | https://hypothesis.readthedocs.io/en/latest/ | 开源项目官方文档 | property-based 测试的随机输入与边缘情况 |
| S15 | Replaying failures（Hypothesis 文档） | https://hypothesis.readthedocs.io/en/latest/tutorial/replaying-failures.html | 开源项目官方文档 | 失败输入保存、收缩与可重复回放 |
| S16 | QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs（Claessen、Hughes，ICFP 2000） | https://users.cs.northwestern.edu/~robby/courses/395-495-2009-fall/quick.pdf | 同行评审论文 | 随机性质测试与反例缩小 |
| S17 | ISTQB Certified Tester Foundation Level Syllabus v4.0.1（ISTQB，2024） | https://istqb.org/wp-content/uploads/2024/11/ISTQB_CTFL_Syllabus_v4.0.1.pdf | 行业认证大纲 | 等价类、2/3 值边界分析的权威定义 |
| S18 | Flaky Tests at Google and How We Mitigate Them（John Micco，Google Testing Blog，2016） | https://testing.googleblog.com/2016/05/flaky-tests-at-google-and-how-we.html | 大厂工程博客 | flaky 的规模、成本、成因与隔离风险 |
| S19 | The Effects of Test-Driven Development on External Quality and Productivity: A Meta-Analysis（Rafique、Mišić，IEEE TSE，2013） | https://raidoninc.com/assets/research/tddMetaAnalysis.pdf | 同行评审论文（全文副本） | TDD 的 27 项研究元分析证据；DOI:10.1109/TSE.2012.28 |
| S20 | From Test Pyramid to Test Cup: Evolution of Modern Testing Stack（Irfan Ahmad，SeleniumConf 2020） | https://confengine.com/conferences/selenium-conf-2020/proposal/13799/from-test-pyramid-to-test-cup-evolution-of-modern-testing-stack | 会议提案 | 测试杯模型的主张与证据边界 |
| S21 | ApprovalTests for C++（ApprovalTests.cpp 文档） | https://approvaltestscpp.readthedocs.io/en/latest/ | 开源项目官方文档 | Golden Master、审批基线与快照测试 |
| S22 | How to use fixtures（pytest 文档） | https://docs.pytest.org/en/stable/how-to/fixtures.html | 开源项目官方文档 | fixture 的作用域、清理与共享状态风险 |
| S23 | Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations（Evan Miller，arXiv:2411.00640，2024） | https://arxiv.org/html/2411.00640 | 预印本 | LLM eval 的标准误、聚类、配对比较与功效分析 |
| S24 | Rigorous Benchmarking in Reasonable Time（Kalibera、Jones，ISMM 2013） | https://kar.kent.ac.uk/33611/45/p63-kaliber.pdf | 同行评审论文 | 基准重复、非确定性与效应量置信区间 |
| S25 | Continuous Integration（Martin Fowler，2024 更新） | https://martinfowler.com/articles/continuousIntegration.html | 技术博客 | 自动构建、自测试、主干门禁与快速反馈 |

## 未覆盖/证据不足

- 测试杯只有会议提案摘要，未找到公开的完整构成、样本、成本或缺陷检出率对照数据，不能支持“取代金字塔”的结论。
- TDD 元分析纳入截至 2011 年 2 月发表的研究，未覆盖现代 AI 辅助开发，也未在此评估发表偏倚；不能把其结论外推到所有团队。
- LLM eval 所引文献为预印本，只处理统计估计，不覆盖数据污染、基准效度、评分者偏差、安全性与多轮 Agent 评测；这些不应由本简报的统计建议背书。
- Google 的覆盖率阈值与 flaky 数据均来自单一组织，本次未核验跨组织普适性；覆盖率、TDD 等论文也未由本简报独立复现。
- 未调研形式化验证、安全测试、移动与嵌入式专项测试、测试数据隐私合规及可用性测试。
