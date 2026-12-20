# 版本、发布与变更交付调研简报

## 范围与结论摘要

本简报覆盖从代码合并、版本确定、制品构建到生产发布、渐进放量与回退的流程；不展开值班、告警、容量等运行可靠性内容。所引来源均于 2026-12-20 实际访问。

1. 主干开发和短存活变更使“随时可发布”成为可能；GitHub Flow 与 trunk-based development 的关键差别在分支寿命和集成频率，而非是否使用 Pull Request。[S01][S03][S14][S16]
2. 版本、提交、变更日志与发布说明应构成可追溯链：先定义公共 API，再让版本号、变更记录和升级说明表达同一组兼容性事实。[S05][S06][S07]
3. 可重复交付依赖一次构建、多环境晋级、唯一且不可变的发布标识，以及可追溯的构建环境；可复现构建是应声明范围并验证的属性。[S11][S19][S22][S23]
4. 渐进发布（开关、金丝雀、蓝绿）和回滚必须与数据兼容性一起设计；开关有持有成本和到期清理责任。[S18][S20][S21]
5. 质量门禁应固化在分支保护和必需检查中；DORA 五项指标适合团队级趋势观察，不适合直接做个人绩效指标。[S02][S12]

## 关键发现

### 分支应以短寿命、频繁集成和可发布主干为约束

GitHub Flow 的步骤是建分支、提交、开 PR、按评审修改、合并、删除分支；其文档建议每个提交是一个独立完整变更，以便回退 [S01]。GitHub 分支保护可要求评审、状态检查、线性历史、部署成功和解决讨论，也可禁止强推与删除 [S02]。

Trunk-based development（TBD）要求团队在唯一主干上协作，允许直接提交或极短 PR；只有经过优先评审并尽快集成的 PR 才算 TBD，等待评审时间也计入分支寿命 [S03][S04]。TBD 社区文档提出“至少每 24 小时向主干集成一次” [S03]；DORA 的表述更强：分支通常只存活数小时，至少每日合并一次，少于三个活跃分支，极少或无代码冻结期 [S14][S16]。DORA 的“小批量”能力建议把工作拆到数小时至数天，并每日集成多个可发布的小变更 [S15]。

可检查约束因此是分支年龄、集成频率、主干红灯时长与可发布状态，而非分支名。

### 版本、提交与面向用户的变更记录

SemVer 2.0.0 以“声明公共 API”为前提：不兼容变更升 MAJOR，向后兼容新功能升 MINOR，向后兼容缺陷修复升 PATCH；预发布和构建元数据为后缀 [S05]。规范还要求先更新弃用文档，在至少一个次版本保留弃用提示，之后才能在主版本移除 [S05]。

Conventional Commits 1.0.0 规定 `<type>[scope]: <description>`，正文和页脚可选；`fix` 对应 PATCH，`feat` 对应 MINOR，带 `BREAKING CHANGE:` 页脚或 `!` 的提交对应 MAJOR。其他类型不隐含 SemVer 效果，且规范未定义 revert 提交应如何影响版本 [S06]。因此，自动由提交推导版本时必须在 CI 校验信息和映射规则；它提供机器可读的意图，不是“提交即等于正确版本”的保证。

Keep a Changelog 1.1.0 强调变更日志是给人看的，不是 Git 日志转储；保留 `Unreleased`，按 Added、Changed、Deprecated、Removed、Fixed、Security 分类，并记录版本与日期 [S07]。GitHub 可依据已合并 PR 和标签自动生成发布说明，包含 PR、贡献者与完整变更日志链接；文档仍要求发布前检查其完整性 [S08]。

### 可复现构建、不可变发布与供应链追溯

12-Factor 将构建、发布、运行严格分离：构建从特定提交生成制品，发布把制品与该环境的配置绑定，运行只执行选定发布；每个发布有唯一 ID，发布台账只增不改，任何变更必须产生新发布 [S11]。配置（随部署而变的部分）应放在环境中；文档给出的试金石是：代码库被公开时不应泄露凭据 [S10]。这要求制品与环境配置分离，同一制品晋级、只替换配置。

Google SRE 将“密封构建”描述为：不依赖构建机预装库，依赖已知版本工具与库，自包含且不调用外部服务；频繁发布使版本间差异更小 [S19]。Reproducible Builds 的定义更严格：相同源代码、构建环境和构建指令下，任何一方都能逐位重建相同制品，并用安全哈希比对 [S22]。SLSA 1.2 的 Build Track 提供阶梯：L1 是说明“如何构建”的来源证明（provenance），L2 是由托管构建平台生成的签名证明，L3 进一步加固构建平台 [S23]。

### 渐进发布、回滚与弃用

Feature toggle 分为发布、实验、运维、权限等类型。发布开关让未完成代码可进入主干而不暴露；开关带来条件逻辑与测试负担，应把开关当库存管理，用清理任务、到期日或到期即失败的测试主动清理 [S20]。SRE Workbook 将金丝雀定义为对变更的“部分且限时”的部署与评估，并强调人群、时长、指标窗口要共同设计；发布频率、流量和指标粒度决定可用方案，宜从满足目标的最简模型开始 [S18]。蓝绿部署用两套环境切换路由，回退是切回旧环境，代价是双倍资源；数据库结构变更应先演化为新旧应用都兼容，再升级应用 [S21]。

Kubernetes Deployment 是滚动更新的例子：`maxUnavailable` 与 `maxSurge` 限制不可用和超出副本数，`kubectl rollout undo --to-revision` 可回到旧修订；默认保留 10 个旧副本集，`progressDeadlineSeconds` 只报告停滞（不是自动回滚）[S24]。因此“能发新版本”不等于“能安全回退”：回滚路径、历史保留和数据库兼容必须在上线前明确。

弃用方面，SemVer 要求在移除前至少发布一个含弃用说明的次版本 [S05]；Kubernetes 的政策按稳定级别分级：GA API 可标记弃用但不得在同一 major 内移除，Beta 与 Alpha 有更短的公开窗口，并须给出警告与发布说明 [S25]。具体年限是项目选择；可借鉴的是“稳定级别决定窗口、公告先于移除、给出替代与迁移路径”。

### 门禁、仪表与度量

分支保护把评审、必需状态检查、部署成功等变成合并条件 [S02]。GitHub 文档还指出，默认情况下管理员等可绕过分支保护，需主动把规则适用于管理员并关闭绕过 [S02]。因此“门禁可绕过”是配置问题，不应靠流程约定弥补。部署自动化串起包、部署脚本、环境配置和部署后冒烟测试，并建议脚本与环境配置纳入版本控制、包来自制品仓库 [S17]。

DORA 当前用五项团队级指标：变更前置时间（从提交到生产）、部署频率、失败部署恢复时间、变更失败率（需要立即干预的部署占比）、部署返工率（事故导致计划外部署的占比）[S12]。DORA 2024 报告称，AI 采用能提升个人生产力、心流和满意度，但也会拖累交付稳定性与吞吐量，并提醒小批量与稳健测试仍是基础 [S13]。这些是群体层面的预测性/相关性证据，不应改写为个人 KPI 或因果结论。

## 争议与边界

1. **分支模型的争论被夸大。** GitHub Flow 文档没有给分支寿命阈值，也没有要求每个功能单独 PR 与每日集成；“短分支”是其实践含义而非明文门槛 [S01]。TBD 网站是倡导性材料 [S03]，DORA 则是基于调研的能力框架 [S14]。是否采用 PR、是否允许发布分支应按团队规模、评审时延和发布维护需求决定；若采用 GitHub Flow，应自行设定分支年龄与集成频率上限并度量验证。
2. **SemVer 的适用以公共 API 为前提。** 未定义公共 API 时，版本号只是标签，MAJOR/MINOR/PATCH 不承诺兼容性 [S05]。Conventional Commits 不规定 revert 的版本含义，也不规定非 fix/feat 类型的作用 [S06]；Keep a Changelog 的分类与自动生成发布说明都需要人工判断 [S07][S08]。
3. **渐进发布有前提。** 金丝雀的时长与流量取决于发布频率、流量规模和指标间隔，低流量服务可能得不到统计信号 [S18]。蓝绿需要双倍资源，数据库切换不能只靠切路由 [S21]。开关降低发布耦合，却增加测试组合和持有成本 [S20]。回滚也不能撤销已经写坏的数据。
4. **方法论与证据强度。** 12-Factor 是面向 SaaS 的工程方法论，不是正式标准 [S09]；可复现的范围由发布者定义，逐位一致未必适用于所有制品 [S22]；SLSA L1 的来源证明可被绕过，梯度提升才有更强保证 [S23]。DORA 的能力关系基于调查与相关性分析，本次未核验原始方法学，不能推断因果；其指标用于改进，不用作个人考核。

## 建议纳入规范的要求

- **R1（MUST）决策记录。** 选择分支模型、版本方案、发布节奏、灰度与回滚方式时，必须留下书面决策记录，包含背景、备选方案、取舍、负责人和复审日期。
- **R2（MUST）主干保护。** 默认分支必须禁止直接推送和强制推送；合并前必须至少有一名非作者批准并通过必需检查，保护规则不得对管理员留绕过通道。
- **R3（SHOULD）小批量集成。** 项目必须定义分支寿命与集成频率上限（可参考分支不超过一个工作日、每日至少集成一次），并报告超限率；超限分支必须拆分、用开关或抽象隔离，或登记豁免。
- **R4（MUST）主干可发布。** 每次合并后主干必须可构建、通过必需测试并可部署；主干失败时，修复或回退的优先级必须高于新功能。
- **R5（MUST）一次构建、逐级晋级。** 测试、预发、生产必须使用同一制品摘要；不得在各环境重新构建同一版本。发布记录必须包含 commit、工具链与依赖版本、构建指令和制品摘要。
- **R6（SHOULD）可复现构建。** 承诺逐位可复现的制品应当用独立重建和哈希比对验证；条件不具备时，至少必须保证构建密封性和依赖版本可追溯。
- **R7（MUST）版本号。** 对外公共 API 必须声明边界并遵循 SemVer；已发布版本不得重打标签或覆盖制品；版本变更必须能对应到 API 兼容性检查或评审结论。
- **R8（MUST）提交规范。** 由提交自动推导版本或变更日志的项目必须采用 Conventional Commits 并在 CI 校验；破坏性变更必须写明影响范围与迁移说明。
- **R9（MUST）变更日志与发布说明。** 每个面向用户的发布必须记录版本、日期和用户可感知变化，并按新增、变更、弃用、移除、修复、安全分类；发布说明必须列出破坏性变更、升级步骤、已知问题与回滚入口。
- **R10（MUST）不可变发布。** 每个发布必须有唯一且不可变的标识或版本；禁止复用版本号或覆盖已发布制品，任何变更都产生新发布。
- **R11（MUST）回滚预案。** 发布单必须写明回滚触发条件、决策人、目标版本、操作步骤和数据恢复方式，并在预发或演练中验证；无法回滚的数据迁移必须单独审批。
- **R12（MUST）开关治理。** 每个功能开关必须有负责人、用途类型、默认状态和过期或清理日期；删除前必须覆盖开、关两条路径的测试；过期开关必须清理或续期登记。
- **R13（SHOULD）渐进发布。** 高风险变更应当使用开关、金丝雀或蓝绿分阶段发布，并预先写明流量比例、观察窗口、成功指标和停止/回滚阈值；低流量场景必须说明为何无法使用及替代验证手段。
- **R14（MUST）数据兼容。** 持久化结构变更必须采用“先扩展、后迁移、再收缩”的向前兼容步骤，保证新旧应用可并存，并验证回滚后旧版本仍能读写。
- **R15（MUST）弃用公告。** 公共接口弃用必须公布替代方案、迁移路径、最早移除版本或日期并跟踪使用量；至少提前一个次版本公告，只允许在主版本移除，或遵守项目明示的更长窗口。
- **R16（MUST）配置与密钥分离。** 环境相关配置与密钥不得进入源码或镜像，必须按环境注入；同一制品在不同环境只能替换配置，不得重新构建。
- **R17（SHOULD）交付度量。** 应当按团队和服务持续统计 DORA 五项指标的趋势与样本口径，并定期评审；不得直接作为个人排名依据。
- **R18（SHOULD）构建来源证明。** 发布应当归档来源证明（commit、构建平台、构建参数、制品摘要）；关键项目应从托管构建平台生成签名证明，并按需要逐步采用更高的 SLSA Build Track 级别。

## 建议的检查清单

- [ ] 最近合并的 PR 是否有问题、方案、验证证据与回滚说明？
- [ ] 默认分支是否保护，管理员是否也不能绕过，必需检查是否绑定最新提交？
- [ ] 分支年龄 P90、每日集成次数、主干最长红灯时长是否受控？
- [ ] 各环境部署摘要是否一致，发布记录是否包含 commit、工具链、依赖与构建指令？
- [ ] 版本号、API 兼容性检查、CHANGELOG 与发布说明是否一致且有日期？
- [ ] 回滚条件、负责人、目标版本与数据兼容性是否演练过？
- [ ] 每个开关是否有人负责、有到期日、开关两条路径有测试？
- [ ] 弃用是否有替代方案、迁移路径、移除日期和调用量？
- [ ] 源码、镜像与制品中是否没有密钥，环境配置是否注入式？
- [ ] 是否按团队或服务评审 DORA 五项指标，而非考核个人？

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | GitHub flow — GitHub Docs | https://docs.github.com/en/get-started/using-github/github-flow | 官方文档 | PR 工作流、提交粒度与分支生命周期 |
| S02 | About protected branches — GitHub Docs | https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches | 官方文档 | 必需评审、状态检查、线性历史与管理员绕过 |
| S03 | Trunk Based Development: Introduction — trunkbaseddevelopment.com | https://trunkbaseddevelopment.com/ | 社区实践指南 | 单主干、24 小时集成一次、始终可发布 |
| S04 | Short-Lived Feature Branches — trunkbaseddevelopment.com | https://trunkbaseddevelopment.com/short-lived-feature-branches/ | 社区实践指南 | 短生命周期分支的界定与评审等待时间 |
| S05 | Semantic Versioning 2.0.0 — semver.org | https://semver.org/ | 社区规范 | 公共 API、版本递增规则、预发布与弃用 |
| S06 | Conventional Commits 1.0.0 — conventionalcommits.org | https://www.conventionalcommits.org/en/v1.0.0/ | 社区规范 | 提交语法与 SemVer 的对应及未定义项 |
| S07 | Keep a Changelog 1.1.0 — keepachangelog.com | https://keepachangelog.com/en/1.1.0/ | 社区规范 | 变更日志原则、Unreleased、六类变化 |
| S08 | Automatically generated release notes — GitHub Docs | https://docs.github.com/en/repositories/releasing-projects-on-github/automatically-generated-release-notes | 官方文档 | 从 PR 与标签生成发布说明、人工复核 |
| S09 | The Twelve-Factor App: Introduction — 12factor.net | https://12factor.net/ | 工程方法论 | 方法论性质与 SaaS 适用背景 |
| S10 | III. Config — 12factor.net | https://12factor.net/config | 工程方法论 | 配置定义、环境变量与凭据试金石 |
| S11 | V. Build, release, run — 12factor.net | https://12factor.net/build-release-run | 工程方法论 | 三阶段分离、唯一发布 ID、不可变发布台账 |
| S12 | DORA’s software delivery performance metrics — DORA | https://dora.dev/guides/dora-metrics-four-keys/ | 研究机构指南 | 五项指标定义与团队级用法 |
| S13 | Accelerate State of DevOps Report 2024 — DORA | https://dora.dev/research/2024/dora-report/ | 年度研究报告 | AI 采用与交付稳定性、吞吐量的关系 |
| S14 | Capabilities: Trunk-based development — DORA | https://dora.dev/capabilities/trunk-based-development/ | 研究证据摘要 | 分支时长、每日合并与活跃分支数 |
| S15 | Capabilities: Working in small batches — DORA | https://dora.dev/capabilities/working-in-small-batches/ | 研究证据摘要 | 小批量、每日集成、暗发布与开关 |
| S16 | Capabilities: Continuous delivery — DORA | https://dora.dev/capabilities/continuous-delivery/ | 研究证据摘要 | 可部署状态、少于三个活跃分支与快速反馈 |
| S17 | Capabilities: Deployment automation — DORA | https://dora.dev/capabilities/deployment-automation/ | 研究证据摘要 | 自动化部署输入、脚本纳管、冒烟测试 |
| S18 | Canarying Releases — Google SRE Workbook ch.16 | https://sre.google/workbook/canarying-releases/ | 工程书籍章节 | 金丝雀定义、人群与时长、指标窗口 |
| S19 | Release Engineering — Google SRE Book ch.8 | https://sre.google/sre-book/release-engineering/ | 工程书籍章节 | 发布工程、密封构建、频繁发布 |
| S20 | Feature Toggles (aka Feature Flags) — Pete Hodgson / martinfowler.com | https://martinfowler.com/articles/feature-toggles.html | 权威工程文章 | 开关分类、测试负担、持有成本与清理 |
| S21 | Blue Green Deployment — Martin Fowler | https://martinfowler.com/bliki/BlueGreenDeployment.html | 权威工程文章 | 路由切换、回退、双倍资源与数据库兼容 |
| S22 | Definitions — reproducible-builds.org | https://reproducible-builds.org/docs/definition/ | 社区标准文档 | 可复现构建的逐位一致定义与哈希验证 |
| S23 | Build track basics — SLSA v1.2 | https://slsa.dev/spec/v1.2/build-track-basics/ | 行业规范 | Build L1–L3 的来源证明与平台加固 |
| S24 | Deployments — Kubernetes Documentation | https://kubernetes.io/docs/concepts/workloads/controllers/deployment/ | 项目官方文档 | 滚动更新参数、回滚修订、历史保留与进度期限 |
| S25 | Kubernetes Deprecation Policy — Kubernetes | https://kubernetes.io/docs/reference/using-api/deprecation-policy/ | 项目官方政策 | 按稳定级别分级的弃用窗口、警告与迁移 |

## 未覆盖/证据不足

本次未覆盖 CI 与构建系统配置、制品仓库、SBOM/VEX、签名密钥管理，以及内部服务、monorepo、移动端和多版本维护的策略，数据库在线迁移实操未涉及。未见对照试验证明 TBD 能因果性提升交付绩效；DORA 的能力关系只能作预测性证据。金丝雀的最优流量与时长无统一答案，SRE 指出其取决于发布频率、流量与指标粒度；分支模型与团队规模的精确阈值也存在实践者分歧。12-Factor 未展开密钥轮换、访问审计与秘密分发实现，亦未核验其与专用密钥管理服务的取舍。
