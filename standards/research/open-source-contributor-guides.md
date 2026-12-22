# 大型开源项目贡献规范调研简报

## 范围与结论摘要
本简报比较 Kubernetes、Rust、Python、Go、Linux、Chromium、PyTorch 与 GitHub Flow 八类实践，材料为 2026-12-20 实际打开的 25 份官方贡献指南、流程规则和安全政策。官方规则属于规范文本，不是效果对照研究；可迁移的是控制点及其理由，具体时限、票数和组织角色须按项目规模调整。

主要结论如下。
1. 设计评审普遍按风险分级：重大、公共或跨域变更须留书面设计与决策依据，小型修复走轻量路径。
2. 测试是合并门禁，但硬要求不同：回归测试、同笔测试与全量、多平台 CI 各有侧重，不能把编译器的“失败于前、通过于后”机械套到所有变更。
3. 风格、提交和评审靠项目配置、明确职责与升级路径；CLA 与 DCO 是不同法律机制，不能混用。
4. 安全披露均采用私密受理、确认范围、协调修复后再公开，但时效承诺、回补范围和严重度制度差异明显。
5. 文档、发布说明和回补决定被纳入变更闭环；大型组织的层级审批、合规双人条件和机器人队列不宜照搬。

## 关键发现
**设计提案按影响设门槛。** Kubernetes 对争议性变更、多数新功能、重大修改及广覆盖变更要求 KEP，其余由 SIG 决定，KEP 兼作结构化历史记录 [S03]。Go 先把简短提案交给 issue 讨论，再分流为接受、拒绝或要求设计文档；设计文档存入版本库并允许多次修订，无共识时通常拒绝，由架构师或仲裁者裁决并记录理由 [S14]。Rust 对语言语义等实质变更要求 RFC，提案须说明备选方案和缺点；进入最终意见期前须全体子团队签署，期内仍可因实质反对退回 [S07]。Python 的 PEP 须说明备选设计、被否意见、兼容性与安全影响，作为可追溯历史，由赞助人、编辑和指导委员会分工把关 [S10]。Chromium 对关键路径或影响全项目、约超过一人月的技术投入要求设计文档 [S19]。

**测试要求与工程类型相关。** rustc 要求缺陷修复所附回归测试在主分支失败、修复后通过 [S06]。CPython 明确无适当测试不予接受，推荐合并前通过全套测试 [S09]，并强调测试彻底、快速、隔离、可重复及覆盖错误路径 [S11]。Chromium 要求新功能在同一变更中附单元测试，新 Web 标准 API 另需 Web 测试 [S21]；Kubernetes 要求本地验证、端到端测试通过及必要审批 [S02]；Go 以全树测试和多架构 trybot 作为评审依据 [S13]；PyTorch 提供统一的 lint、测试与文档示例测试入口 [S23]。Linux 指南要求补丁序列每一步都能构建和运行，并用 Tested-by 记录实测，但本次材料未见“每个变更必须新增自动化测试”的统一硬规定 [S16]。

**风格、提交与法律签署依赖工具和项目政策。** Rust 固定格式化工具版本，要求 `./x fmt` 与 tidy 检查，未清理的待办注释会被阻断 [S05]；Linux 约定 8 字符制表、80 列上限，checkpatch 分级提示且允许有理由的例外 [S16][S17]；Go 的提交工具检查格式化与提交说明 [S13]；CPython 由 pre-commit 和风格指南约束 [S09]；PyTorch 区分全量快速 lint 与仅变更文件的慢 lint [S23]。Kubernetes、Python、Go、Chromium 均要求事先完成 CLA [S01][S09][S13][S19]；Linux 采用开发者原创证书（DCO）的 Signed-off-by 自我证明，签章链应反映真实传递路径 [S16]。提交说明须回答“做了什么、为何如此”，且一个逻辑变更应可独立评审和回退 [S02][S16][S25]。

**评审核心是具名负责而非单纯表态。** Kubernetes 要求评审者和代码所有者批准 [S02]；Go 须维护者投出 Code-Review +2，且不得存在维护者 Hold [S13]；Chromium 要求每个目录的 OWNERS 批准，未获提交权限的贡献者通常需两名提交者批准，阻断意见须解决或留下覆盖记录 [S19][S20]。CPython 的评审须复现、测试并说明依据，不能只点“通过” [S09]；Linux 要求回应意见并以 Reviewed-by 明示审查责任 [S16]。GitHub Flow 概述分支、拉取请求、评审、检查与合并的轻量闭环 [S25]；PyTorch 用标签和机器人标明下一责任方，在批准且 CI 通过后合并 [S23]。

**安全披露统一“私密受理、协调公开”，参数各异。** Kubernetes 在三工作日内确认 [S04]；Rust 在 24 小时内确认、48 小时内给出下一步 [S08]；Go 承诺 7 日内确认、确认后 90 日内修复或公开 [S15]；Chromium 在修复落地约 30 日后公开 [S22]；PyTorch 在 90 日内公开或驳回，且安全修复只进入当前版本 [S24]。Python 先按威胁模型判断是否属漏洞 [S12]；Linux 要求精确受影响版本、复现条件与复现器，禁发公开列表，修复公开可应请求自发布流程启动起推迟至多 7 日，特殊同意可延至 14 日，且不强制分配 CVE [S18]。Go 不评 CVSS 分数，Linux 不分配 CVE，说明严重度与编号无法一概强制。

**文档与发布属于同一交付物。** CPython 要求同步文档和 NEWS，重要变更写“What’s New”，并决定是否回补维护分支 [S09]；Chromium 文档更新同样要评审 [S20]；PyTorch 用文档测试防止示例失效 [S23]。Kubernetes 要求按需添加发布说明并遵守发布冻结 [S02]；Go 有六个月周期和三个月特性冻结 [S13]。Rust 为受支持分支准备私有安全修复 [S08]；PyTorch 明确规定安全修复不向旧版本回补 [S24]。可见回补属于必须公开说明的策略选择。

## 争议与边界
- 设计门槛没有客观统一阈值。Go 对一般建议可轻量处理，但重大变更必须先讨论；Rust 允许纯重构、缺陷修复绕过 RFC；Chromium 以影响范围和约一人月为参照；Linux 不靠统一设计模板，而重补丁说明中的问题、影响和权衡 [S14][S07][S19][S16]。规则应防止漏审，也应避免把琐碎改动拖入重流程。
- “共识”不等于一致同意。Rust 要求子团队集体签署，并不要求所有参与者同意；Python 由指导委员会作最终决定并保留异议；Go 无共识时通常拒绝，但重大僵局由架构师裁决并记录理由 [S07][S10][S14]。保留反对意见与裁决依据比追求表面一致更重要。
- 法律路径不可互替。Linux 的 DCO 是贡献者自我认证；CLA 还包含向项目或基金会授予许可的协议安排。本批材料未明确 Rust、PyTorch、GitHub Flow 的签署模式，不能据此断言其不存在；采用前须由法务确认。
- 数字承诺依赖编制与治理。三工作日、七日、九十日或 30 日公开均受值班能力、发布火车和供应链协调影响；小团队应先公布可兑现的确认目标，并以延期通知替代高承诺。严重度与 CVE 政策也存在合理分歧 [S15][S18]。
- 自动化不能替代判断。Linux 明言 checkpatch 是辅助而非人工判断的替代 [S16]，Chromium 的覆盖率数值是推荐档位而非统一录用线 [S21]。PyTorch、Go 与 Linux 均要求对 AI 辅助内容负责、避免未核验的报告洪泛 [S23][S15][S18]。
- 不宜照搬的组织特例包括 Kubernetes 的 SIG 赞助、Python 的 PEP 赞助人与指导委员会、Chromium 的分层 OWNERS 与覆盖权限、Go 的维护者 +2 及两名谷歌员工条件、各项目的专用机器人。它们是治理和合规应对，通用规范只应吸收非作者批准、领域负责人、可审计覆盖等机制。

## 建议纳入规范的要求
MUST 为必须满足的最低项，SHOULD 为默认要求，偏离须记录理由。

| 编号 | 级别 | 可检验要求 |
|---|---|---|
| R1 | MUST | 每个变更须在 PR 或变更单中标注类型与影响（缺陷、重构、用户可见、公共接口、跨模块或安全）；凡涉及公共接口、兼容性、不可逆数据、广覆盖或明显争议，须先有书面设计评审结论，再合并实现。 |
| R2 | MUST | 设计记录须包含问题与目标、备选方案及取舍、兼容性与安全影响、测试与发布及回退计划、未决或反对意见，并链接决定者及结论；缺少任一项不得进入“已批准”状态。 |
| R3 | SHOULD | 对不改变外部行为的小修复、重构和文档变更，应允许以 issue 或 PR 说明加评审完成，不强制完整提案；是否补设计记录由负责人裁定并记录。 |
| R4 | MUST | 可自动验证的行为变更须附测试；缺陷修复须有在旧代码失败、在新代码通过的回归测试，新功能须覆盖正常与错误路径；确实无法自动化时须有负责人书面豁免及人工验证步骤。 |
| R5 | MUST | 合并前须通过仓库版本化的格式、lint 与测试门禁，新增阻断级告警为零；任何绕过须记录原因、批准人、补做事项与期限。 |
| R6 | MUST | 一个合并请求只解决一个议题；提交说明须写出改了什么、为何改；提交不得混入无关重构，补丁序列各步应保持可构建、可测试。 |
| R7 | MUST | 合并工具须核验每名提交作者按项目所选机制完成 CLA 或 DCO，且邮箱身份一致；不得代签或伪造 Reviewed-by、Tested-by，新文件许可头遵循项目模板。 |
| R8 | MUST | 合并前须有至少一位非作者且熟悉该领域的具名负责人批准；所有阻断评论须解决，或以公开的负责人裁决、Owners-Override 记录关闭；作者不得自批。 |
| R9 | SHOULD | 项目应公开确认、首次结论和评审升级的服务目标；逾期须通知对方并重新约定或转交责任，不得将未回复视为批准。 |
| R10 | MUST | 披露政策须写明受理范围或威胁模型、私密渠道、响应目标、受影响版本与复现最低信息、修复及公告协调、支持分支与回补规则；公告前不得公开漏洞细节或利用代码。 |
| R11 | MUST | 用户可见变化须在同一变更中包含文档、变更日志或发布说明及迁移或回退信息；文档中的可执行示例须由测试验证，安全修复须记录进入哪些支持版本。 |
| R12 | MUST | 署名人须对 AI 辅助的代码、评审与漏洞报告逐项核验事实、复现与影响；不得提交未去重、无法复现或超出项目威胁模型的批量报告。 |

## 建议的检查清单
- [ ] 变更已分类并说明理由；重大变更已有设计评审结论。
- [ ] 设计记录含备选方案、取舍、兼容与安全影响、测试及发布或回退安排。
- [ ] 回归测试修复前失败、修复后通过；新增行为覆盖错误路径；无法自动化项已有豁免。
- [ ] 格式化、lint、单元与集成测试及规定 CI 均通过；绕过项有批准与期限。
- [ ] 每名作者已按项目机制完成 CLA 或 DCO；提交说明完整，无无关改动。
- [ ] 非作者负责人已批准；阻断评论已解决或已有可审计的覆盖记录。
- [ ] 用户可见变化已更新文档、发布说明和迁移信息；回补分支已列明。
- [ ] 漏洞经私密渠道提交；范围、受影响版本、复现和下一步已记录。
- [ ] 公告前无漏洞细节外泄；安全修复的发布与回补符合已公布政策。
- [ ] AI 辅助内容已由责任人删除未验证结论并保留复现证据。

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Getting Started（Kubernetes Community） | <https://raw.githubusercontent.com/kubernetes/community/master/contributors/guide/README.md> | 官方贡献指南 | 贡献前置步骤、CLA、行为准则 |
| S02 | Pull Request Process（Kubernetes Community） | <https://raw.githubusercontent.com/kubernetes/community/master/contributors/guide/pull-requests.md> | 官方提交与评审指南 | 本地验证、测试、审批、提交信息、发布说明 |
| S03 | Kubernetes Enhancement Proposals（Kubernetes SIG Architecture） | <https://raw.githubusercontent.com/kubernetes/enhancements/master/keps/README.md> | 官方设计提案规则 | KEP 门槛、共同格式与历史记录 |
| S04 | Kubernetes Security and Disclosure Information（Kubernetes） | <https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/reference/issues-security/security.md> | 官方安全披露政策 | 私密报告、3 个工作日确认、协调披露 |
| S05 | Coding conventions（Rust Compiler Development Guide） | <https://rustc-dev-guide.rust-lang.org/conventions.html> | 官方代码风格指南 | 固定格式化工具、tidy、行宽与豁免 |
| S06 | Adding new tests（Rust Compiler Development Guide） | <https://rustc-dev-guide.rust-lang.org/tests/adding.html> | 官方测试指南 | 缺陷修复回归测试、测试类型选择 |
| S07 | Rust RFCs（rust-lang/rfcs） | <https://raw.githubusercontent.com/rust-lang/rfcs/master/README.md> | 官方设计流程规则 | 实质变更门槛、备选与缺点、最终意见期签署 |
| S08 | Security policy（Rust Programming Language） | <https://rust-lang.org/policies/security/> | 官方安全响应政策 | 私密邮箱、24/48 小时响应、分支修复与公告 |
| S09 | Lifecycle of a pull request（Python Developer’s Guide） | <https://devguide.python.org/getting-started/pull-request-lifecycle/> | 官方贡献流程指南 | PR 测试、提交、CLA、评审、NEWS 与回补 |
| S10 | PEP 1 – PEP Purpose and Guidelines（Python） | <https://peps.python.org/pep-0001/> | 官方设计提案标准 | PEP 类型、赞助、必需章节、评审与归档 |
| S11 | Running and writing tests（Python Developer’s Guide） | <https://devguide.python.org/testing/run-write-tests/> | 官方测试指南 | 测试质量、运行方式、错误路径 |
| S12 | Security policy（Python Developer’s Guide） | <https://devguide.python.org/security/policy> | 官方安全披露政策 | 威胁模型、私密报告、CVE 与安全发布 |
| S13 | Contribution Guide（The Go Programming Language） | <https://go.dev/doc/contribute> | 官方贡献指南 | CLA、Gerrit 评审、gofmt、测试、+2 与合规条件 |
| S14 | Proposing Changes to Go（golang/proposal） | <https://raw.githubusercontent.com/golang/proposal/master/README.md> | 官方设计提案流程 | issue 分流、设计文档、共识与裁决记录 |
| S15 | Go Security Policy（Go Security Team） | <https://go.dev/security/policy> | 官方安全政策 | 7/90 日时效、分流轨道、拒绝 CVSS、回补范围 |
| S16 | Submitting patches（Linux kernel documentation） | <https://docs.kernel.org/process/submitting-patches.html> | 官方贡献指南 | 补丁说明、checkpatch、DCO、评审回应、Tested-by |
| S17 | Linux kernel coding style（Linux kernel documentation） | <https://docs.kernel.org/process/coding-style.html> | 官方代码风格指南 | 制表与行宽、括号风格、人工裁量 |
| S18 | Security bugs（Linux kernel documentation） | <https://docs.kernel.org/process/security-bugs.html> | 官方安全披露政策 | 报告证据、私密联系、公开推迟期限、CVE 政策、AI 报告 |
| S19 | Contributing to Chromium（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/contributing.md> | 官方贡献指南 | 设计文档门槛、CLA、测试、OWNERS、投票与提交队列 |
| S20 | Code Reviews（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/code_reviews.md> | 官方评审政策 | 目录 OWNERS、双人批准、评审期望、覆盖权限 |
| S21 | Testing in Chromium（Chromium Project） | <https://chromium.googlesource.com/chromium/src/+/main/docs/testing/testing_in_chromium.md> | 官方测试指南 | 同笔单元测试、Web 测试、覆盖率参照、稳定性 |
| S22 | Chrome Security FAQ（Chrome Security Team） | <https://chromium.googlesource.com/chromium/src/+/main/docs/security/faq.md> | 官方安全披露问答 | 私密报告、修复约 30 日后公开、匿名保护 |
| S23 | CONTRIBUTING.md（pytorch/pytorch） | <https://raw.githubusercontent.com/pytorch/pytorch/main/CONTRIBUTING.md> | 官方贡献指南 | issue/PR 生命周期、actionable 门槛、lint、测试、机器人合并 |
| S24 | Security Policy（pytorch/pytorch） | <https://raw.githubusercontent.com/pytorch/pytorch/main/SECURITY.md> | 官方安全政策 | 私密 advisory、90 日处理、仅回补当前版本、发布供应链 |
| S25 | GitHub flow（GitHub Docs） | <https://docs.github.com/en/get-started/using-github/github-flow> | 官方平台工作流指南 | 分支、原子提交、PR 说明、评审、检查与合并 |

## 未覆盖/证据不足
- 仅核验公开官方文档，未访谈维护者、复现流程或测量缺陷率与评审时延；规则文本与实际执行偏差未评估。
- 未充分覆盖完整发布工程：Rust、Chromium 的完整发布节奏与旧分支政策，以及 Linux 的常规发布流程、PyTorch 的正式设计提案制度，均不能由本次材料完整推断；“未检到”不等于“不存在”。
- Rust、PyTorch 与 GitHub Flow 的 CLA/DCO 机制未在所用材料中明确，不能据此判断其法律政策；GitHub Flow 是平台工作流，不是单一项目治理规范。
- PyTorch 的自动分流与评审流程仍注明分阶段上线 [S23]；AI 辅助贡献和漏洞报告政策变化较快，纳入规范前须按当时版本复核。
- 本简报未评价许可证兼容性、出口管制、行为准则执行与贡献者隐私等治理议题。
