# 代码评审与协作调研简报

## 范围与结论摘要

本简报覆盖合并前人工代码评审的目标与准绳、变更粒度、双方职责、关注点顺序、异议与语气、PR 描述、审批合并及远程/异步协作；不覆盖 Fagan 式正式检查、结对编程与 AI 辅助评审。来源均于 2026-12-20 实际访问或下载核对。

- 准绳是整体代码健康持续改善，而非零缺陷或完美代码；评审还承担知识传播功能，缺陷发现只是收益之一。[S01][S02][S11][S13]
- 小变更与快速反馈是共同实践：Google 称约 100 行通常合理、1000 行通常过大；SmartBear 的 Cisco 案例建议每次 200–400 行、60–90 分钟；Google 2018 年日志显示中位变更 24 行、整体评审中位延迟不足 4 小时。[S05][S14][S12]
- 关注点按“设计→功能→复杂度→测试→命名→注释→风格→文档”排序，安全与隐私纳入功能检查，纯风格交给自动化。[S02][S17][S23]
- 评论须说明依据并标注阻塞与否；有异议先以技术事实协商，不能收敛则升级，并把结论写回评审记录。[S03][S04][S10]
- 审批意味着共同责任：“请求修改”是否阻断合并取决于分支保护；团队须明示谁批准、依据什么合并、何时重新审批。[S15][S16][S20]

## 关键发现

### 1. 评审目标与准绳

Google 的准绳是：当变更确定能改善整体代码健康时，即使并不完美也应倾向批准；代码健康不得变差，紧急情况除外。技术事实优先于个人偏好，风格以风格指南为准；不能达成共识时先讨论，再升级，并把结论记录在变更中。[S01] 评论应针对代码而非作者，解释理由，并区分阻塞与可选：Google 用 “Nit:”“Optional”“FYI” 等前缀标记严重度。[S03] Microsoft 的 200 个评审线程、570 条评论中，29% 属代码改进、14% 才属缺陷；评审很少发现深层缺陷，其收益还包括知识传递、团队认知与替代方案，最大挑战是理解上下文。[S11] Rigby 与 Bird 测到，评审使开发者了解的“不同文件数”增加 66%–150%。[S13] 仅把评审当作“查 bug”不符合证据；评审有成本：Google 开发者平均每周约用 3.2 小时（中位 2.6 小时）评审。[S12]

### 2. 变更粒度

Google 作者指南要求一次变更只做一件自包含的事并带相关测试；“100 行通常合理、1000 行通常过大”，评审者可仅因过大而要求拆分；整文件删除可按 1 行计，可信的自动重构可放宽。[S05] SmartBear 对 Cisco 团队的案例总结称：每次评审 200–400 行、60–90 分钟，缺陷发现率约 70%–90%；超过 400 行或快于 500 行/小时，发现缺陷能力下降；一次连续评审不宜超过 60 分钟。[S14] Google 2018 年日志显示：中位变更 24 行，35% 以上只改一个文件，约 90% 改少于 10 个文件；中位评审者 1 人，整体中位延迟不足 4 小时。[S12] 

### 3. 职责与关注点顺序

作者负责：写清“改了什么、为什么”，提供上下文、取舍、已知不足与关联工作项；自审；让测试与生产代码同次提交；选择熟悉代码且能及时响应的评审者。[S06][S09][S18] 评审者负责：读完所有改动行，必要时阅读周边代码或请作者补充；指出问题并解释理由；不替作者写实现。[S03][S17] 不因范围外问题阻塞本次变更，应另开任务。[S17]

建议顺序：（1）设计：是否该做、放在这里是否合适、是否过度设计；Google 认为设计最重要。[S02]（2）功能：是否符合意图，并检查边界、并发、错误处理、安全与隐私。（3）复杂度：能否更简单，是否重复或过度抽象。（4）测试：是否会在代码损坏时失败、断言是否有效、是否与实现同次提交。（5）命名。（6）注释：解释“为什么”而非复述“做了什么”。（7）风格。（8）文档。[S02][S17] Microsoft 采用“先设计、后代码质量”的两段式，并把安全与 PII 放入功能项。[S17] 安全不应拖到最后：OWASP 区分全量基线与按 diff 的增量评审，提供输入验证、认证与会话、授权、密码学、业务逻辑等检查表，并强调人工评审弥补 SAST/DAST 难覆盖的上下文。[S23]

### 4. 异议、语气与评论格式

遇到异议时，评审者应先考虑作者是否更有道理；若确信问题成立，应礼貌坚持。不要轻信“以后再清理”，除非已建工单并指派负责人；新增复杂度应在合并前处理。[S04] 作者不应把评论视为人身攻击：能改代码就改代码，不能改就解释理由；回复对事不对人。[S07] Conventional Comments 格式为 `<label> [decorations]: <subject> [discussion]`：label 有 praise、nitpick、suggestion、issue、todo、question、thought、chore、note 等，装饰符 blocking / non-blocking 说明是否阻止接受；它主张 nitpick 本质非阻塞，并建议至少留一条真诚的 praise。[S10] 该约定只是表达意图的社区约定，不替代技术判断。Microsoft 的包容性指南列出应避免的行为：不均衡的评审分配、针对个人的评论、因作者身份预设有偏结论，并要求区分事实、最佳实践与个人偏好。[S19]

### 5. PR 描述、审批与合并

Google 要求 CL 描述回答“改了什么、为什么”：首行是独立完整的祈使句摘要，正文交代问题、方案、不足、背景、缺陷编号、基准数据或设计文档。[S06] Microsoft 作者指南也要求标题可读、关联工作项与作者检查项，并邀请合适评审者；无法避免的大变更应逐块说明。[S18]

在 GitHub，评审决定分为 Comment、Approve、Request changes；CODEOWNERS 可自动请求所有者评审，必需审批由分支保护规则强制。[S15] 但 Request changes 本身只是信息性的，只有配置了相应保护规则才阻止合并；启用后，有写权限者提出请求修改会阻塞，直到同一评审者批准；新提交可按设置使旧批准失效。[S16] GitLab 的流程是评审者通过后由 maintainer 复核并合并，合并前必须确认所有必需批准（含 CODEOWNERS）；批准意味着与作者共同承担责任。[S20] Google 默认只需 1 个 LGTM，并允许在满足条件时“LGTM 附带评论”以减少往返。[S08][S24]

### 6. 远程与异步协作

Google 建议首次响应最长 1 个工作日；深度工作中不必立即打断自己，可晚些回复，但应告知预计时间、推荐替代评审者或先给概括意见。跨时区时，应在作者当天工作结束前或次日开工前回复。[S08] GitLab 的响应 SLO 是团队内 2 个工作日内给出评审反馈；若做不到，应在 36 小时内告知作者并寻找替换评审者。[S21]

GitLab 主张默认异步：状态、提案与背景清晰的决策应写入可检索的文档或评审；写作时假设读者没有你的上下文，明确决策人并设回复期限；同步会议后 24 小时内把结论写回。歧义、冲突与复杂调试若 20 分钟通话能解决，应及时同步。[S22] Google 也建议在争议升级时改面谈或视频，但要把结果记回评审。[S01]

## 争议与边界

1. 行数阈值不是教条：200–400 行来自 SmartBear 对 Cisco 一个团队的案例，70%–90% 是厂商页面总结，并非可直接外推的同行评审结论；它更像“单次评审的注意力量”，而非“PR 超过 400 行一律拒绝”。Google 明说没有硬性规则，实际中位仅 24 行。超过团队约定规模时应拆分或标注“需分段评审”，并允许删除、自动生成等例外。[S05][S14][S12]
2. 最佳评审人数无定论。Rigby 与 Bird 2013 把 2 名评审者列为跨组织收敛实践；Google 2018 年的中位却是 1 名（不到 25% 的变更多于 1 名评审者）。两者工具、变更规模与所有权制度不同，不能简单互斥对错；更稳妥的推论是按风险配置：默认 1 人，高风险增加独立评审者。[S13][S12]
3. 缺陷发现与知识分享并重。Bacchelli 与 Bird 认为不应把评审当作主要质量保证手段，还应看知识传递与理解成本。[S11] 这与严格把关不矛盾：Google 要求持续改进而非完美主义，但不允许代码健康倒退。[S01]
4. 礼貌不等于不坚持。Google 要求对人友善、对问题明确，并允许升级；[S03][S04] Microsoft 的包容性指南反对的是歧视、偏见与人身评论，不是放弃标准。[S19]
5. 来源归属需澄清：常被称为“Rigby & Bird 的 Google 现代代码评审研究”的论文，实际是 Sadowski 等（含 Bacchelli）的 ICSE-SEIP 2018 案例研究；[S12] Rigby 与 Bird 2013 年的论文是涵盖 Android、Chrome 等的收敛研究。[S13]

## 建议纳入规范的要求（R1…Rn）

R1（MUST）每次变更必须有说明“改了什么、为什么”的描述：首行可独立检索，正文含动机、范围、验证结果与关联工作项。检查：PR 模板必填字段与抽样。[S06][S18]

R2（MUST）每个变更必须自包含：可独立构建与回滚，包含相关测试，不夹带无关改动。检查：diff 主题与 CI 结果。[S05]

R3（SHOULD）团队应把 200–400 行设为单次评审的参考预算；超过时作者应拆分或标注“需分段评审”，删除、生成代码等例外须写明理由。检查：PR 规模报告与例外说明。[S05][S14]

R4（MUST）评审者必须按“设计→功能→复杂度→测试→命名→注释→风格→文档”逐项检查，把安全与隐私纳入功能检查；纯格式问题由 lint/format 自动检查。检查：评审清单与意见类型抽查。[S02][S17][S23]

R5（MUST）评审者必须读完全部改动及相关上下文；不确定时应提问，不得对未理解的代码下定论。检查：评审记录抽查。[S17]

R6（MUST）每条评审意见必须说明依据与期望结果，并标注阻塞或非阻塞（Nit、Optional、FYI 等）。检查：评论模板与抽样。[S03][S10]

R7（MUST）评论必须针对代码或行为，不得针对人；作者必须逐条回应：已修改、给出不改的技术理由，或转为后续工作项并指派负责人。检查：未解决讨论数与工单链接。[S03][S07][S19]

R8（MUST）合并前必须满足团队规定的最少独立批准、必需的 CODEOWNER 批准、全部必需检查通过，且没有未解决的阻塞意见。检查：分支保护设置与合并记录。[S15][S16][S20]

R9（MUST）有新提交后，原批准必须失效，或由原评审者确认新内容；不得用旧批准合并新内容。检查：批准对应的提交与合并提交。[S16]

R10（SHOULD）高风险变更（认证、授权、支付、数据迁移、公共接口、依赖升级）应增加独立的领域或安全评审者。检查：风险标签与审批矩阵。[S20][S23]

R11（MUST）作者须在提出评审前自测，并提供可复现的命令与结果；新行为须有能在实现错误时失败的自动化测试。检查：CI 记录与 PR 测试说明。[S02]

R12（SHOULD）首次评审响应应不超过 1 个工作日；无法按时评审时，应在 36 小时内说明并转派。检查：首次响应时间的中位数与高分位。[S08][S21]

R13（SHOULD）跨时区与分布式协作以写入 PR 的异步反馈为主；遇到歧义、冲突或多轮未收敛时应同步，并在 24 小时内把结论写回。检查：会议后的决策评论。[S22]

R14（MUST）安全敏感变更必须使用安全评审清单，覆盖输入验证、认证授权、密码学与业务逻辑；不得只依赖 SAST。检查：安全标签与清单勾选。[S23]

R15（SHOULD）紧急变更可先合入，但事后必须补审并留记录；不得把紧急例外常态化。检查：紧急变更登记。[S01]

## 建议的检查清单

作者（提交前）：
- 只做一件事且可独立回滚？标题与正文是否说清 what、why、验证与风险？
- 是否自审并跑过测试与格式检查？测试是否与生产代码同次提交？
- 是否更新文档、迁移说明与回滚方案？评审者与风险标签是否合适？

评审者（先设计、后代码质量）：
- 设计：该不该做？放对位置了吗？是否复用已有能力？是否过度设计？[S02]
- 功能：是否实现所承诺的行为？边界、并发、错误处理、安全/隐私与兼容性是否覆盖？[S17][S23]
- 复杂度：能否更简单？有重复代码或不必要抽象吗？[S02]
- 测试：断言是否有效？实现出错时测试会失败吗？边界覆盖了吗？[S02]
- 命名与注释：名称是否准确？注释解释“为什么”而非复述“做了什么”？[S02]
- 风格与文档：是否在风格指南内？相关文档是否更新？[S02]
- 每条意见是否有依据、阻塞级别与可执行的下一步？是否也给真诚的肯定？[S03][S10]

合并前：
- 必需批准（含 CODEOWNER）与必需检查是否齐备？未解决的阻塞评论是否清零？
- 新提交后批准是否仍对应最新提交？后续工单是否建立并指派？
- 合并者是否理解变更并对结果承担责任？[S20]

## 未覆盖/证据不足

- AI 辅助或生成代码的评审本轮未检索，不能下结论。
- Conventional Comments 的标签体系缺少对照实验，无法证明它能提高缺陷发现率或改善语气；只能视为约定。
- 200–400 行与 70%–90% 缺陷发现率来自厂商官网对内部案例的总结；Cisco 案例 PDF 本次可下载但为扫描件，未能提取全文核对统计口径，也无公开对照数据支持其普适性。
- 最佳评审人数、审批人数、批准何时失效，多为组织经验或平台机制，缺少跨组织高质量因果证据。
- 评审度量如何影响行为与绩效、评审者疲劳、安全评审实际效果，本轮未覆盖。
- 未验证中文语境下的语气规范；英文字签直译可能失真。


## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | The Standard of Code Review（Google Engineering Practices） | https://google.github.io/eng-practices/review/reviewer/standard.html | 官方工程指南 | 评审首要准绳、技术事实优先、冲突升级 |
| S02 | What to look for in a code review（Google Engineering Practices） | https://google.github.io/eng-practices/review/reviewer/looking-for.html | 官方工程指南 | 关注点及其优先级、设计与复杂度判据 |
| S03 | How to write code review comments（Google Engineering Practices） | https://google.github.io/eng-practices/review/reviewer/comments.html | 官方工程指南 | 评论语气、理由、严重度标签、作者负责修复 |
| S04 | Handling pushback in code reviews（Google Engineering Practices） | https://google.github.io/eng-practices/review/reviewer/pushback.html | 官方工程指南 | 异议处理、“以后再清理”的边界与升级 |
| S05 | Small CLs（Google Engineering Practices） | https://google.github.io/eng-practices/review/developer/small-cls.html | 官方工程指南 | 自包含小变更、约 100/1000 行经验、拆分与例外 |
| S06 | Writing good CL descriptions（Google Engineering Practices） | https://google.github.io/eng-practices/review/developer/cl-descriptions.html | 官方工程指南 | 变更描述的首行与正文要素 |
| S07 | How to handle reviewer comments（Google Engineering Practices） | https://google.github.io/eng-practices/review/developer/handling-comments.html | 官方工程指南 | 作者回应评论的方式与协作态度 |
| S08 | Speed of Code Reviews（Google Engineering Practices） | https://google.github.io/eng-practices/review/reviewer/speed.html | 官方工程指南 | 1 个工作日响应、跨时区、LGTM with comments |
| S09 | Code Review: Introduction（Google Engineering Practices） | https://google.github.io/eng-practices/review/ | 官方工程指南 | 评审流程概览、评审者选择、文档关注点 |
| S10 | Conventional Comments | https://conventionalcomments.org/ | 社区评论约定 | 评论结构、标签、blocking/non-blocking、praise |
| S11 | Expectations, Outcomes, and Challenges of Modern Code Review（Bacchelli、Bird，ICSE 2013） | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/ICSE202013-codereview.pdf | 同行评审论文 | 评审期望与结果差距（29% 改进/14% 缺陷）、理解挑战 |
| S12 | Modern Code Review: A Case Study at Google（Sadowski 等，ICSE-SEIP 2018） | https://storage.googleapis.com/gweb-research2023-media/pubtools/pdf/80735342aebcbfc8af4878373f842c25323cb985.pdf | 同行评审论文 | Google 9 百万评审日志：中位 24 行、1 名评审者、<4 小时、3.2 小时/周 |
| S13 | Convergent Contemporary Software Peer Review Practices（Rigby、Bird，ESEC/FSE 2013） | https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/rigby2013convergent.pdf | 同行评审论文 | 跨组织收敛实践、2 名评审者、知识共享增加 66%–150% |
| S14 | Best Practices for Code Review（SmartBear，Cisco 案例） | https://smartbear.com/learn/code-review/best-practices-for-peer-code-review/ | 厂商研究总结 | 每次 200–400 行、60–90 分钟、70%–90%、<500 行/小时 |
| S15 | Pull request reviews（GitHub Docs） | https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/about-pull-request-reviews | 官方产品文档 | 评审决定类型、CODEOWNERS、必需审批 |
| S16 | Approving a pull request with required reviews（GitHub Docs） | https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews | 官方产品文档 | Request changes 的效力、分支保护、旧批准失效 |
| S17 | Reviewer Guidance（Microsoft Engineering Fundamentals Playbook） | https://microsoft.github.io/code-with-engineering-playbook/code-reviews/process-guidance/reviewer-guidance/ | 大厂公开工程手册 | 先设计后代码质量、读完改动行、范围控制、安全与 PII |
| S18 | Author Guidance（Microsoft Engineering Fundamentals Playbook） | https://microsoft.github.io/code-with-engineering-playbook/code-reviews/process-guidance/author-guidance/ | 大厂公开工程手册 | 作者职责、PR 描述、检查项、链接工作项、评论回应 |
| S19 | Inclusion in Code Review（Microsoft Engineering Fundamentals Playbook） | https://microsoft.github.io/code-with-engineering-playbook/code-reviews/inclusion-in-code-review/ | 大厂公开工程手册 | 包容性语言、非包容行为、评审分配偏差 |
| S20 | Code Review Guidelines（GitLab Docs） | https://docs.gitlab.com/development/code_review/ | 官方贡献指南 | reviewer 与 maintainer 职责、批准、合并前确认 |
| S21 | Code Review Guidelines（GitLab Handbook） | https://handbook.gitlab.com/handbook/engineering/workflow/code-review/ | 企业 Handbook | 2 个工作日响应 SLO、36 小时告知、风险分级评审 |
| S22 | Sync vs. Async Culture（GitLab Handbook） | https://handbook.gitlab.com/handbook/communication/sync-vs-async-culture/ | 企业 Handbook | 默认异步、写作脱离语境、回复期限、24 小时写回、升级同步 |
| S23 | Secure Code Review Cheat Sheet（OWASP） | https://cheatsheetseries.owasp.org/cheatsheets/Secure_Code_Review_Cheat_Sheet.html | 安全指南 | 基线/增量安全评审、检查表、人工评审与 SAST/DAST 互补 |
| S24 | Code Review（Software Engineering at Google 第 9 章，Google） | https://abseil.io/resources/swe-book/html/ch09.html | 公开书章 | 默认 1 个 LGTM、小变更偏好与大型功能的张力、评审收益 |

注：以上链接均于 2026-12-20 由本代理实际抓取或下载并提取正文核对；S11–S13 为论文 PDF，S14 为 SmartBear 官网页面。
