# 文档体系与写作调研简报

## 范围与结论摘要

本文调研可跨项目复用的文档体系与写作规范，覆盖文档分类、README、API 参考、ADR、changelog、注释与文档字符串、docs-as-code、同步与校验、所有权、语言风格、无障碍与包容性、翻译与多语言。来源按证据层级区分：WCAG 2.2 是 W3C 正式建议书；Diátaxis 是方法框架；Google、Microsoft 与 DeepSeek Harness（DSH）的指南是组织规范或示例实践；其余为社区约定、平台文档或实践文章。所列链接均经本次实际读取，访问日期为 2026-12-20，返回 HTTP 200。

核心结论：（1）先按读者需求选择文档类型，再组织结构；（2）质量靠单一事实归属和可执行的校验，而非口头约定；（3）README、API 参考、ADR、changelog 各有最小契约；（4）语言、无障碍、包容性与多语言要求必须进入写作与评审流程。

## 关键发现

### 1. 按读者需求选类型
Diátaxis 区分四种文档：教程以学习为导向，读者在引导下完成有意义的活动；操作指南以目标为导向，应从用户问题而非工具功能出发；参考只描述机器或 API，保持中性并采用稳定结构；解释围绕“为什么”，交代背景、联系、取舍和视角。[S01][S02][S03][S04][S05] Diátaxis compass 用两个问题定位内容：行动还是认知，获取技能还是应用技能；四个组合分别对应四类文档。[S06] 教程与操作指南常被混淆，但读者需求不同，混写会削弱两者。[S03]

### 2. README 是入口，不是完整手册
GitHub 文档指出，README 通常说明项目做什么、为什么有用、如何开始、从哪里获得帮助、谁维护与贡献。[S16] Good Docs 的 README 模板还要求说明目标读者、适用场景与前置条件，并定期复审；模板可裁剪、可重排，不要求机械套用。[S15] 应让 README 指向教程、操作指南和参考，而不是复述它们；这与“一处一事实”一致。[S23]

### 3. API 参考与文档字符串覆盖公开契约
Google 的 API 参考评论指南要求每个公开类、接口、结构、常量、字段、枚举和 typedef 都有说明，每个方法要说明各参数、返回值和可能抛出的异常；它强烈建议每页给出约 5–20 行示例，类说明首句应简短、独特并与签名互补。[S09] PEP 257 约定模块、导出的函数和类、公开方法应有 docstring；函数 docstring 应概述行为，并记录参数、返回值、副作用、异常和调用限制。[S22] 注释与 docstring 陈述契约，不写推导过程，也不复述代码字面。[S23]

### 4. ADR 记录理由，changelog 说明影响
Nygard 的 ADR 模板包含 Title、Context（作用力，价值中立）、Decision（主动语态）、Status（proposed、accepted、deprecated、superseded）与 Consequences（正面、负面和中立后果）；按顺序编号且不复用，旧决策被取代时保留并标记 superseded。[S17] ADR 组织进一步说明：ADR 捕捉单个决策及其理由、权衡与后果，集合构成 decision log，也可用于一般设计决策。[S18] Changelog 是给人看的版本说明：每版有记录、同类变更分组、最新在前并标日期；Keep a Changelog 给出六类变更和 Unreleased 约定。[S19] Common Changelog 自称是 Keep a Changelog 的更严格子集，增加引用与作者、强调破坏性变更，并反对逐字抄写内容、批评 Conventional Commits 增加认知负担。[S20]

### 5. docs-as-code：同一工作流，单一事实归属
Write the Docs 把 docs-as-code 描述为用与代码相同的工具写文档：issue tracker、版本控制、纯文本标记、代码评审、自动化测试；其好处包括写作者与开发者共同拥有文档、功能合入前可要求文档齐备。[S14] DSH 的组织实践是：每个事实只有一个归属地，其余位置链接；各层级文档各管一类事实；被记录的类型发生变化时，所属页面在同一变更中更新；代码围栏可编译、链接有效、超出字数预算由校验拒绝。[S23][S24] 其文档写作规程要求在检出代码上实际执行每条新增的操作性声明，删除无法复现的内容，并先更新事实源头，再更新派生文档。[S24]

### 6. 语言风格与可测试的无障碍底线
Google 技术写作课程把术语一致、主动语态、清晰短句、合适列表、段落主旨、受众与范围列为基础要求，并强调先陈述要点、识别读者已知与未知。[S07] 主动语态并非绝对：为强调对象、弱化行为者或行为者不重要时，被动语态可接受。[S08] Google 无障碍指南建议英文句子尽量少于 26 个词、首次出现时定义缩写、重要信息前置，并用屏幕阅读器和键盘测试。[S10] WCAG 2.2 的准则可测试：1.1.1 非文本内容需等价替代（A），1.3.1 结构关系需可程序化确定（A），2.4.4 链接目的需可从文本及上下文确定（A），2.4.6 标题与标签需描述主题或目的（AA），3.1.1、3.1.2 要求页面和语言片段可识别，3.1.5 阅读水平属于 AAA。[S21]

### 7. 包容性与多语言是写作约束
Microsoft 要求避免以 he、she、his、her 作泛指，改用第二人称、复数或 they；提到真实人物时遵循其自称代词，避免 he/she 写法；示例和图片应避免刻板印象与文化中心主义。[S11] 为便于翻译和本地化，Microsoft 建议短句与简单句、保留 that/who 和冠词、避免习语、口语、文化特定引用和修饰语堆叠、同一概念用同一词。[S12] DSH 规定中英文本同等权威，译文与原文在同一变更中更新，配套文件记录各节一致性，术语以单一术语表为准。[S25]

## 争议与边界

Diátaxis 是启发式方法框架，不是正式标准；一页可承载少量跨类型内容，但应明确主类型或拆页，不宜为凑四象限制造空页。[S01][S06] Microsoft 的“更短总是更好”不能删除前置条件、失败模式、限制和所有权信息；DSH 明确字数上限是护栏而非压缩指标，超限先迁移、再压缩，确需扩充才提高上限并说明理由。[S13][S23][S24] 主动语态有合理例外，不宜写成绝对禁令。[S08] Changelog 方面，Keep a Changelog 与 Common Changelog 对 Unreleased、变更分类、是否要求引用存在分歧，但二者都反对把提交日志当 changelog；一个仓库应选定一种格式，不应混用。[S19][S20] docs-as-code 的收益主张多来自社区指南与组织经验，尚无本简报可确认的对照实验证据；工具链不能替代按读者需求组织内容。[S14] WCAG 是有层级、面向 Web 内容的规范，不覆盖所有文档载体，也不承诺满足全部用户需求；其 AAA 条款可作为方向，不宜全部当作基线。[S21] PEP 257 自述是约定而非法律。[S22]

## 建议纳入规范的要求

以下每条均可通过评审或自动检查验证；MUST 为必须，SHOULD 为应当。

- R1（MUST）每个软件项目根目录必须有 README，写明项目目的与适用读者、最短可运行起点、获取帮助的渠道、维护者及贡献入口；细节链接到专门文档。验证：上述五项齐全，按 README 从干净环境可完成快速开始。[S15][S16]
- R2（MUST）每篇文档必须标注一个主类型（教程、操作指南、参考或解释），并用 Diátaxis compass 回答“行动/认知、获取/应用”以说明归类；教程与操作指南不得合并成一篇含糊文档。[S01][S03][S06]
- R3（MUST）影响结构、非功能特性、依赖、接口或构建技术的决策，必须在合入前形成 ADR，包含 Context、Decision、Status、Consequences，并列出负面后果；被取代的旧 ADR 必须保留、标记 superseded 并链接新记录。[S17][S18]
- R4（MUST）每个公开类、接口、常量、字段、枚举和方法必须有说明；方法须描述参数、返回值与异常；示例必须随源码或参考页维护并可编译。[S09][S22][S23][S24]
- R5（MUST）导出的模块、类、函数和公开方法必须有 docstring；函数 docstring 须给出行为、参数、返回值、副作用、异常和调用限制；注释不得复述代码字面或记录推导过程，只陈述契约与非显然原因。[S22][S23]
- R6（MUST）CHANGELOG.md 必须为每个稳定版本提供条目，按最新在前排列、标注日期并按变更类型分组；只能写经人工整理的显著变化，不得直接转储提交日志。格式须在仓库内选定 Keep a Changelog 或 Common Changelog 之一并说明例外。[S19][S20]
- R7（MUST）改变公开行为、配置、API、CLI 或文档中所述限制的变更，必须在同一变更集中更新其归属文档；评审未附文档更新时不得合入，除非 PR 明确说明不需要文档及理由。[S14][S23][S24]
- R8（MUST）每个当前事实必须有一个权威归属页或生成源；其他文档仅链接，不复述；生成区域不得手改。重复规则、越界历史、手抄目录和段落墙应作为评审拒绝项。[S23]
- R9（MUST）持续集成必须检查内部链接与锚点、行号式链接、代码围栏编译、生成物是否漂移；新增命令和示例必须在当前分支实际执行。无法验证的陈述必须删除，不得当作当前行为描写。[S23][S24]
- R10（MUST）每份常驻文档必须有一个负责角色和评审责任，并在唯一清单中登记目标字数与上限；CI 必须拒绝超限、缺失、无效或未登记的文档；超限时先迁移或压缩，确需提高上限须在 PR 中说明理由。[S14][S23]
- R11（MUST）面向用户的文档必须使用主动语态（允许已说明的例外）、短句、一致的术语，缩写首次出现时定义，重要信息前置；公开 HTML 文档必须至少满足 WCAG 2.2 的适用 A 级准则，并应当达到 AA；用自动检查加键盘、屏幕阅读器抽测验证。[S07][S08][S10][S21]
- R12（MUST）文档不得使用带性别偏向的泛指、he/she 写法、残障歧视隐喻、习语或文化特定引用；示例和截图不得强化刻板印象。真实人物须使用其自称代词。[S10][S11][S12]
- R13（MUST，多语言项目）必须明确各语言版本的权威关系与源文流程（例如以英文为源，或两种语言同等权威但须一致），并维护单一术语表；译文与源文须在同一变更中更新；无法同步时须标注未翻译或待更新，不得静默保留过期译文。[S25]

## 建议的检查清单

- [ ] README 的五项信息齐全，且在干净环境可按快速开始走通。
- [ ] 文档主类型明确；教程、操作指南、参考、解释没有混成同一篇。
- [ ] 公开 API 的类、方法、常量、参数、返回值、异常均有说明；示例可编译。
- [ ] 重大决策有 ADR，背景、状态、后果与负面后果完整；旧记录已标 superseded。
- [ ] 版本有 CHANGELOG 条目；日期、分类、顺序正确；未直接粘贴提交日志。
- [ ] 行为变更与对应文档、译文处于同一变更集；没有无理由的文档缺失。
- [ ] 同一事实只在一个权威位置维护；其他位置只链接；生成区域未手改。
- [ ] 链接、锚点、代码围栏、示例命令均通过检查；没有行号式易腐链接。
- [ ] 每份常驻文档有负责人、目标字数和上限；超限已有迁移、压缩或获批理由。
- [ ] 主动语态、短句、术语一致、缩写已定义；无习语、文化特定引用与歧视性语言。
- [ ] 标题层级、替代文本、链接文本、语言标记正确；键盘与屏幕阅读器抽测通过。
- [ ] 多语言项目的术语表、源版本对应关系和译文同步状态可追溯。

## 来源

访问日期：2026-12-20。所有条目均经本次实际访问，返回 HTTP 200；“类型”一列标明规范层级或实践来源。

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Diátaxis（Daniele Procida） | https://diataxis.fr/ | 方法框架 | 四类文档与需求导向的总览 |
| S02 | Diátaxis — Tutorials | https://diataxis.fr/tutorials/ | 方法框架 | 教程的学习导向与教学责任 |
| S03 | Diátaxis — How-to guides | https://diataxis.fr/how-to-guides/ | 方法框架 | 操作指南的目标导向及与教程的区别 |
| S04 | Diátaxis — Reference | https://diataxis.fr/reference/ | 方法框架 | 参考文档的中性描述与结构 |
| S05 | Diátaxis — Explanation | https://diataxis.fr/explanation/ | 方法框架 | 解释类文档的背景、理由与取舍 |
| S06 | Diátaxis — The compass | https://diataxis.fr/compass/ | 方法框架 | 用两个问题判定文档类型 |
| S07 | Google for Developers — Technical Writing One | https://developers.google.com/tech-writing/one | 组织课程 | 清晰写作、受众与范围的基础要求 |
| S08 | Google developer documentation style guide — Active voice | https://developers.google.com/style/voice | 组织风格指南 | 主动语态及例外条件 |
| S09 | Google developer documentation style guide — API reference code comments | https://developers.google.com/style/api-reference-comments | 组织风格指南 | API 参考的覆盖范围与示例要求 |
| S10 | Google developer documentation style guide — Accessibility | https://developers.google.com/style/accessibility | 组织风格指南 | 句长、缩写、屏幕阅读器与语义化建议 |
| S11 | Microsoft Writing Style Guide — Bias-free communication | https://learn.microsoft.com/en-us/style-guide/bias-free-communication | 组织风格指南 | 性别中立、代词与包容性示例 |
| S12 | Microsoft Writing Style Guide — Writing tips（Global communications） | https://learn.microsoft.com/en-us/style-guide/global-communications/writing-tips | 组织风格指南 | 面向翻译与本地化的写作规则 |
| S13 | Microsoft Writing Style Guide — Top 10 tips for mastering Microsoft style and voice | https://learn.microsoft.com/en-us/style-guide/top-10-tips-style-voice | 组织风格指南 | 简短的表达与“更短总是更好”的主张 |
| S14 | Write the Docs — Docs as code | https://www.writethedocs.org/guide/docs-as-code/ | 社区工程指南 | docs-as-code 的工具、评审与共同所有权 |
| S15 | The Good Docs Project — README template guide | https://www.thegooddocsproject.dev/template/readme | 社区模板指南 | README 的目标读者、前置条件与复审 |
| S16 | GitHub Docs — About the repository README file | https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes | 官方平台文档 | README 的五项典型内容 |
| S17 | Michael Nygard — Documenting Architecture Decisions | https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions | 奠基性实践文章 | ADR 的动机、格式、状态与编号 |
| S18 | Architectural Decision Records（adr.github.io） | https://adr.github.io/ | 社区知识库 | ADR 定义、decision log 与一般设计决策 |
| S19 | Keep a Changelog 1.1.0 | https://keepachangelog.com/en/1.1.0/ | 社区约定 | changelog 原则、变更分类与 Unreleased |
| S20 | Common Changelog | https://common-changelog.org/ | 社区约定 | 更严格的 changelog 格式及与前者分歧 |
| S21 | W3C — Web Content Accessibility Guidelines (WCAG) 2.2 | https://www.w3.org/TR/WCAG22/ | W3C 正式建议书 | 可测试的无障碍成功准则与级别 |
| S22 | Python — PEP 257 Docstring Conventions | https://peps.python.org/pep-0257/ | 语言社区约定 | docstring 的内容、结构与非强制性质 |
| S23 | AGENTS.md — The documentation standard（DeepSeek Harness） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/AGENTS.md | 开源项目官方规范 | 一处一事实、结构层级、字数预算与链接校验 |
| S24 | dsh-doc-writing SKILL.md（DeepSeek Harness） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/skills/dsh-doc-writing/SKILL.md | 开源项目官方规范 | 事实核查流程与文档变更校验 |
| S25 | Bilingual documentation — docs/i18n/README.md（DeepSeek Harness） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/i18n/README.md | 开源项目官方规范 | 双语同权威、同步更新与一致性记录 |

## 未覆盖/证据不足

未检索到对照实验或大样本研究证明 Diátaxis、docs-as-code 或特定写作规则能直接降低缺陷率；所引方法指南和组织实践属于经验性证据，不能当作因果结论。未取得 ISO/IEC/IEEE 软件文档类标准的正文，故未核验、不引用其条款；也未纳入非英语写作标准。未比较 OpenAPI、Sphinx、JSDoc 等文档生成工具，未实测常见屏幕阅读器与 PDF 的无障碍，也未评估机器翻译和翻译记忆的质量。文档字数的跨组织通用阈值证据不足：除个别组织的 target/ceiling 机制外，不能把其数值外推为普适上限。文档所有权的不同模型（集中团队、开发者负责、两者混合）对质量的影响，本简报未找到直接证据，只给出可检查的责任归属要求。
