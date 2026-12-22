# Agent Skill 编写规范调研简报

## 范围与结论摘要

本简报考察 Agent Skills 开放规范、Anthropic 与 OpenAI 官方文档、代表性开源技能库、DeepSeek Harness（DSH）实现及三篇预印本实证研究。来源均于 2026-12-20 读取；DSH 材料取自本地检出 22ddee3792（0.2.1-rc.3），与桌面运行时 0.3.0-rc.4 可能不同。

- Skill 是目录而非长提示词。`SKILL.md` 承载元数据与核心流程，脚本、参考资料、模板按需加载。[S01][S06]
- 主要质量杠杆是触发准确与上下文节制。描述决定是否加载；正文只应写模型不知道的内容。[S01][S02]
- 可重复的判定与计算应交给脚本，模型负责选择、解释与异常处理。[S06][S04]
- 发布前必须在目标模型与宿主上做带基线的评测；实证研究提示，相关技能未必带来正收益，还可能形成执行负担。[S03][S20][S21]
- Skill 适用于有条件启用的程序性判断；机械约束用代码，固定产物用模板，始终生效的约定放在 AGENTS.md 或规则文件中。[S09][S14][S15]

## 关键发现

### 1. 目录结构与 frontmatter

规范要求技能目录至少包含 `SKILL.md`，可附带 `scripts/`、`references/`、`assets/`。frontmatter 中 `name` 必填，1–64 字符，仅用小写字母、数字和连字符，不得首尾或连续使用连字符，且与父目录同名；`description` 必填，1–1024 字符；`license`、`compatibility`（不超过 500 字符）、`metadata` 可选；`allowed-tools` 为实验字段，支持度因实现而异。[S01] Anthropic 与 OpenAI 的技能库以 `skills/<name>/SKILL.md` 为单位组织，插件另以清单与 `skills/` 目录打包。[S08][S13][S14]

宿主可扩展字段。DSH 本地提供方接受目录包或扁平 `<name>.md`，另读 `disable-model-invocation`、`user-invocable`、`whenToUse`；名称不合 kebab-case 等规则的文件被警告并跳过，模型目录只看到 `name` 与 `description`。[S16][S17] 因此可移植技能应以规范字段为契约，扩展字段只在目标宿主验证后使用。

### 2. 触发设计：description 是路由接口

规范要求描述同时说明技能做什么、何时使用，并包含具体关键词。[S01] 官方指南要求以“Use when…”口吻面向用户意图，不写内部实现，可略带主动提示并保持数句以内；触发是否准确须用真实查询实测，而非凭语感。[S05]

描述还有宿主预算。DSH 默认截断到 500 字符，且不向模型目录暴露 `whenToUse` 等路由提示；故最关键的能力与触发条件应在前 500 字符内，不能只写在扩展字段。[S16]

### 3. 渐进披露与正文组织

元数据常驻上下文（约 100 token），激活后整份 `SKILL.md` 载入，资源按需读取。规范建议正文少于 5000 token、500 行，详细材料移入 `references/`。[S01] 引用用相对路径且保持一层深；每份文件须写明加载时机，如“API 返回非 200 时读 `references/api-errors.md`”，优于笼统的“详见 references”。[S01][S02] DSH 加载后返回正文与资源基址，不枚举目录，未显式引用的文件不可见。[S16]

正文只补模型缺少的内容：项目约定、非显然边界、特定工具用法；通用定义、冗长教程与模型已会的步骤应删去。每个技能应封装一个连贯工作单元，过窄会导致一次任务加载多个技能，过宽则难以触发。[S02] 官方指南推荐用示例、易错点、输出模板、清单与验证循环承载判断，并给出一个默认方案而非并列菜单。[S02]

### 4. 资源与脚本的确定性

`references/` 放文档，`assets/` 放模板、图片与数据，`scripts/` 放可执行代码。[S01] 脚本适合确定性计算、文件处理与机械校验，无需读入源码即可运行；[S06] 若指令与现有工具已能可靠完成，不应新增脚本。[S14] 评测轨迹中模型反复编写的同一辅助逻辑，应固化为经测试的脚本并放入 `scripts/`。[S02][S07]

面向代理的脚本必须非交互，输入经参数、环境变量或标准输入传入；具备 `--help`、可纠错的报错、结构化标准输出、独立诊断、幂等与明确退出码；拒绝歧义输入，破坏性操作须 dry-run 或显式确认，并限制输出规模或支持分页。[S04] 一次性命令应固定版本；环境依赖写入 `compatibility`；需要分发的脚本应自带依赖声明与锁文件。[S04]

### 5. 评测、迭代与行为约束

技能应从真实任务、用户纠正、运行手册、事故与评审意见中提炼，不能只凭模型一般知识生成，否则只得“妥善处理错误”式空话。[S02][S07] 评测采用全新上下文，每个任务跑有技能与无技能（改版用旧版）基线；先从 2–3 个真实提示起步，覆盖不同措辞与边界；首轮产出后再写断言，机械条件用代码判定，主观质量须有证据，并记录通过率、token 与耗时。[S03][S07] 必须读执行轨迹而非只看最终产物，识别含糊指令导致的无效尝试、无关指令与重复劳动，并删去不起作用的段落。[S02][S07]

约束强度应按任务脆弱性校准：存在多种可行做法时给原则与理由，顺序或参数敏感时写明精确命令并禁止擅改。[S02] `skill-creator` 主张解释原因、避免通篇大写 MUST/NEVER，并从反馈中概括而非针对样例打补丁。[S07] 另一路线主张纪律失效用禁令、合理化对照表与红旗信号，输出形状问题用正面配方；其措辞微测试在所读页面无独立数据，只属实践主张。[S09] 实证研究显示，看似相关的流程常使模型错误实现或遗漏必需元素；两项基准共 125 个功能失败与 182 个效率回退，过度验证与重型实现流程是“过度流程”主因。[S21]

常见失败模式包括：描述过宽或过窄、缺少领域材料导致内容泛化、通篇教程式堆砌、引用文件却不说明加载条件、规则相互冲突、脚本等待交互、依赖未锁定、只针对样例过拟合。[S02][S04][S05][S07] 一项预印本自动检测称，超过 99% 的真实 `SKILL.md` 至少有一种“技能异味”，且引入后很少消失；该数字限于其语料，但支持自动检查与定期复审。[S19]

### 6. 何时做成 skill、工具或模板

OpenAI 的边界较清楚：实时数据、认证授权与受控动作交给 MCP 服务；技能负责工具调用顺序、决策点、输出要求、示例与模板。[S14] 社区指南还建议，一次性解法、已有充分文档的标准做法、项目专属约定，以及能用校验器机械约束的规则，都不必做成技能。[S09] 判定：确定性检查、计算与数据访问做成工具或脚本；固定格式产物做成模板或资源；始终生效的项目事实放入 AGENTS.md；有条件启用的方法、工具编排与异常恢复写成技能。大体量技能包可用命令入口组合多个小技能，而非把全部流程塞进一个文件。[S10] DSH 也把 skill 限定为可复用工作流与决策标准；其 `dsh-prose-standard` 声明适用范围、输入、排除项，并自述“指导而非脚本”。[S15][S18]

### 7. 版本、分发与维护

规范未强制版本字段，`metadata.version` 只是示例，不能作为唯一治理机制。[S01] Vercel 的技能 CLI 用 `skills-lock.json` 记录内容哈希与 Git 提交，支持检查、更新与冻结安装，可供借鉴。[S11] DSH 每次加载都重读正文，正文改动无需目录刷新；资源变化也不触发目录更新，而非法 frontmatter 只被跳过并警告。热更新不等于已发布、已验证。[S16][S17] OpenAI 的旧技能仓库已弃用并迁至插件仓库，提示宿主与打包格式会演进。[S12][S13] 发布应绑定不可变提交或内容哈希，记录已验证的宿主与模型，并在模型、工具或依赖变化后重评。

## 争议与边界

**描述写不写“做什么”。** 规范、`skill-creator` 与 OpenAI 文档主张同时写能力与触发条件；`superpowers` 则只写何时使用，理由是代理可能照摘要行事而不读正文。[S01][S07][S14][S09] 缺少受控比较，证据不足；本简报建议写“能力或用户结果 + 何时使用”，不写步骤；若代理停留在摘要，再削减过程信息。

**强约束还是解释理由。** Anthropic 指南倾向按脆弱性校准、说明原因；`superpowers` 对纪律型技能主张铁律、禁令与反合理化条目。[S02][S07][S09] 后者是单一社区项目的经验，非独立验证。可行边界：对反复出现的具体违规用明确禁令并复测；对开放判断保留自主空间，避免把偏好写成普遍禁令。

**具体与泛化。** 教方法不排斥具体性：特定易错点、字段名、输出模板与工具参数应保留，因为这些是模型缺少的事实；不应固化的是单次任务答案与仅对单例成立的步骤。[S02]

**阈值与外部效度。** 500 行、5000 token、3 次重复、60/40 划分都是经验值，不是强制标准；评测结果依赖模型、宿主与任务分布。[S01][S05][S20] 平台扩展字段、`allowed-tools` 与目录优先级也因宿主而异，必须实测。

## 建议纳入规范的要求

- **R1 准入（MUST）**：创建前记录目标用户任务、触发条件、目标宿主与模型，并说明现有工具、模板或项目规则为何不足；一次性示例与通用知识不得单独成技能。
- **R2 格式（MUST）**：采用 `name/SKILL.md`；`name`、`description` 满足规范字符与长度限制且目录同名；CI 运行规范校验器，非法 frontmatter 必须阻止发布。
- **R3 描述（MUST）**：说明能力或用户结果，并以“Use when…”列出用户意图层面的触发条件；关键触发词前置到前 500 字符；不得写入完整操作步骤。
- **R4 渐进披露（MUST）**：正文以 500 行、5000 token 为上限，超出须记录理由；资源以相对路径引用、保持一层深，并写明读取或执行条件；任务所需文件必须从正文可达。
- **R5 内容节制（MUST）**：每个段落须对应已观察到的模型失误、非显然事实或必要程序；通用定义、叙事、重复的长文档不得保留。评审须判断删去后模型是否会错。
- **R6 约束写法（MUST）**：逐节标注脆弱性。脆弱步骤给出精确命令与禁止变体；开放判断说明目的与默认方案，允许合理替代；多条规则冲突时写明优先级，非显然约束须给出理由。
- **R7 脚本与资源（MUST）**：分发脚本须非交互，有 `--help`、结构化输出与独立诊断、明确退出码、锁定依赖及测试；破坏性操作必须具备 dry-run 或显式确认。仅当逻辑重复或需要确定性时新增脚本（SHOULD）。
- **R8 发布前评测（MUST）**：在全新上下文比较有技能与无技能或旧版本；至少含 2–3 个真实正向任务与近似误触负例；机械断言用代码，主观质量须有证据；记录通过率、token 与耗时，行为改动后重跑受影响用例。
- **R9 触发优化（SHOULD）**：用约 20 条均衡查询、每条至少 3 次运行评估触发率；只用训练集指导修改，以验证集选版，并保留未参与优化的留出查询；不得堆砌失败查询中的词。
- **R10 通用性与解绑（MUST）**：不得包含密钥、私有路径或某次任务的答案；项目相关命令与约定须参数化或引用项目自身的权威文档；至少用两个不同输入或项目样本验证泛化。
- **R11 安全与来源（MUST）**：引入第三方技能须审查脚本、依赖、网络访问与许可证并记录来源；不得含隐蔽指令、凭据外传或未声明的副作用；实验性的 `allowed-tools` 不得当作安全边界。
- **R12 发布与维护（MUST）**：每次发布绑定不可变提交或内容哈希，记录已验证的宿主与模型；模型、工具或依赖变化后重跑评测并更新；为技能指定维护者与复查周期（SHOULD）。
- **R13 可移植性（MUST）**：声明支持的宿主；核心行为只依赖规范字段，非标准字段缺失时仍应可运行；每新增支持宿主，须实际安装并抽查触发与执行。

## 建议的检查清单

- [ ] R1：准入记录齐全，替代方案已比较。
- [ ] R2–R3：名称匹配、校验通过；描述含能力、触发与边界，关键内容前置。
- [ ] R4–R5：正文未超预算；资源链接与加载条件齐全；无常识铺陈、叙事或重复。
- [ ] R6：脆弱步骤可原样执行；开放部分有默认方案与理由；优先级明确。
- [ ] R7：脚本非交互、可解析、可重试；依赖固定；破坏性操作受保护且测试通过。
- [ ] R8–R9：有/无技能基线与正负例、证据和成本已记录；训练/验证/留出集隔离。
- [ ] R10：无密钥与私有路径；项目差异参数化；跨样本验证通过。
- [ ] R11：来源、许可证、依赖与网络已审查；无隐藏副作用。
- [ ] R12–R13：发布哈希、支持宿主、已测模型与维护者已登记；目标宿主实装通过。

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | Agent Skills Specification / Agent Skills | https://agentskills.io/specification | 开放规范 | 目录、frontmatter、渐进披露、资源引用与校验 |
| S02 | Best practices for skill creators / Agent Skills | https://agentskills.io/skill-creation/best-practices | 官方指南 | 领域取材、上下文节制、具体性校准、模板与易错点 |
| S03 | Evaluating skill output quality / Agent Skills | https://agentskills.io/skill-creation/evaluating-skills | 官方指南 | 测试用例、基线、断言、评分与成本记录 |
| S04 | Using scripts in skills / Agent Skills | https://agentskills.io/skill-creation/using-scripts | 官方指南 | 脚本接口、非交互、结构化输出、幂等与依赖固定 |
| S05 | Optimizing skill descriptions / Agent Skills | https://agentskills.io/skill-creation/optimizing-descriptions | 官方指南 | 触发描述、正负查询、重复运行与训练验证划分 |
| S06 | Equipping agents for the real world with Agent Skills / Anthropic Engineering（2025-10-16） | https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills | 厂商工程博客 | 渐进披露、代码确定性、从能力缺口起步、来源安全 |
| S07 | skill-creator/SKILL.md / anthropics/skills | https://raw.githubusercontent.com/anthropics/skills/main/skills/skill-creator/SKILL.md | 官方开源技能 | 意图访谈、草稿、基线评测、改进循环、盲评与描述优化 |
| S08 | skills/README.md / anthropics/skills | https://raw.githubusercontent.com/anthropics/skills/main/README.md | 官方仓库文档 | 技能目录组织与开放标准归属 |
| S09 | writing-skills/SKILL.md / obra/superpowers | https://raw.githubusercontent.com/obra/superpowers/main/skills/writing-skills/SKILL.md | 大型社区技能指南 | TDD 式编写、失败形态分类、措辞微测、描述仅写触发的主张 |
| S10 | agent-skills/README.md / addyosmani | https://raw.githubusercontent.com/addyosmani/agent-skills/main/README.md | 社区工程技能包 | 生命周期命令入口与多技能组合的实践 |
| S11 | skills/README.md / vercel-labs | https://raw.githubusercontent.com/vercel-labs/skills/main/README.md | 工具官方文档 | 技能 CLI、锁文件内容哈希与提交固定 |
| S12 | skills/README.md / openai | https://raw.githubusercontent.com/openai/skills/main/README.md | 官方仓库文档（已弃用） | 仓库迁移与分发形态变化的证据 |
| S13 | plugins/README.md / openai | https://raw.githubusercontent.com/openai/plugins/main/README.md | 官方仓库文档 | 插件清单与 skills 目录的打包方式 |
| S14 | Build skills / OpenAI Developers | https://developers.openai.com/plugins/build/skills.md | 官方产品文档 | 技能与 MCP 的分工、工作流边界、支持资源与测试类别 |
| S15 | docs/AGENTS.md / DeepSeek Harness（公开仓库 master） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/AGENTS.md | 项目官方文档 | 文档分层；skill 层承载可复用工作流与决策标准 |
| S16 | docs/subsystems/skills.md / DeepSeek Harness（公开仓库 master） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/docs/subsystems/skills.md | 项目官方源码文档 | 技能目录、目录注入、500 字符截断、按需重读正文 |
| S17 | packages/skill/skill-filesystem/README.md / DeepSeek Harness（公开仓库 master） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/packages/skill/skill-filesystem/README.md | 项目官方包文档 | 本地根目录优先级、扁平形式、扩展字段与变更检测 |
| S18 | .agents/skills/dsh-prose-standard/SKILL.md / DeepSeek Harness（公开仓库 master） | https://raw.githubusercontent.com/deepseek-ai/deepseek-harness/master/.agents/skills/dsh-prose-standard/SKILL.md | 仓库内技能实例 | 作用域、输入、排除项与“指导而非脚本”的边界写法 |
| S19 | From Anatomy to Smells: An Empirical Study of SKILL.md in Agent Skills / arXiv:2607.01456 | https://arxiv.org/abs/2607.01456 | 预印本实证研究 | 真实技能语料中技能异味的普遍性与持续性 |
| S20 | An Empirical Study of Agent Skills' Downstream Utility / arXiv:2610.08875 | https://arxiv.org/abs/2610.08875 | 预印本实证研究 | 同一技能在不同配置下效果分化，效用的配置依赖性 |
| S21 | Agent Skills Can Be Harmful: An Empirical Study of Skill-Induced Failures in LLM Agents / arXiv:2608.11888 | https://arxiv.org/abs/2608.11888 | 预印本实证研究 | 技能诱发失败的归因、过度验证与重型流程的成本 |

访问日期：2026-12-20。S01–S14 为公开网络来源；S15–S18 为本地源码文件。

## 未覆盖/证据不足

- 描述写法、正文长度与约束强度的优劣未找到独立受控比较，相关阈值属厂商或社区经验；版本字段与语义化版本也未标准化。
- 三篇实证均为预印本，限于其语料、基准、模型与配置；缺长期维护与跨组织采用数据。
- 未实际运行 `skill-creator` 的打包、评审或描述优化脚本，自动化能力未独立复现。
- 未验证跨宿主权限隔离、供应链签名与运行时沙箱；`allowed-tools` 仍属实验支持。
- DSH 结论仅代表本地检出，未核验公开分支或与 0.3.0-rc.4 的差异。
