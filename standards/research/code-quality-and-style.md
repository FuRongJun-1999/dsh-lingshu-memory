# 代码与实现质量标准调研简报

## 范围与结论摘要

本简报讨论可跨项目复用的代码与实现质量标准，覆盖命名、模块与函数边界、格式与 lint 自动化、类型与可空性、错误处理、注释与 docstring、日志、依赖与配置、并发基础、魔法值与重复，以及复杂度指标。以下结论不绑定特定项目；所列来源均于 2026-12-20 本次调研中实际访问并确认。

- 可由工具稳定判定的规则应交给格式化器、linter、类型检查器和门禁；需要权衡的判断留给评审。[S15][S03][S07]
- 抽象与边界应看“接口是否比实现简单、是否隐藏信息”，而不是函数或类的行数。[S09][S10]
- 正确性应写进类型、契约和错误路径；禁止静默失败，对缺陷尽早、可见地失败。[S12][S14][S05][S08][S25]
- 复杂度指标是评审信号，不是普适合规阈值。[S18][S05]

## 关键发现

### 自动化与风格：机器负责机械部分

Go 官方把格式化交给 gofmt，以减少风格争论、让差异只显示真实改动。[S15] Google Python 风格指南鼓励使用 Black 或 Pyink 等自动格式化工具并运行 pylint。[S03] PEP 8 强调项目内一致性优先于对指南的机械一致，允许在不适用时有依据地偏离；[S01] Google C++ 风格指南也承认部分规则可经论证豁免。[S04] 因此，工具应阻断无争议的机械问题，豁免必须显式记录理由。DSH 准则 G.3 进一步要求：能用脚本检查的新规则应同时加门禁，存量违规进入只减不增的基线。[S07]

### 命名、抽象与参数：名称和接口表达意图

命名应按语言角色约定，表达领域语义。PEP 8 给出按角色区分的命名约定；[S01] Rust API Guidelines 要求大小写遵循 RFC 430，转换、getter、迭代器各有惯例，概念词序一致。[S06] Alibaba P3C 要求语义完整、见名知意；其中“布尔变量不以 is 开头”是 Java 序列化框架相关约束，不应跨语言照搬。[S05]

抽象质量取决于接口深度。深模块用简单接口提供较多功能并隐藏实现；接口本身也引入复杂度，浅模块和只转发调用的方法只增加理解成本。[S09] 整体行为、副作用、使用约束等非正式接口只能通过注释说明。[S09] 对布尔参数，Fowler 认为 `book(customer, false)` 之类的调用点难以体现意图，倾向改成分别命名的方法；若布尔值直接来自调用方已有的数据源，或保留在私有实现中可消除重复，则可接受。[S11] Rust API Guidelines 主张用类型而非 `bool` 或 `Option` 表达实参含义。[S06]

### 类型、空值与错误：让失败显式且可追溯

TypeScript 手册指出，严格检查关闭时不检查可能为 null/undefined 的值；严格性设置是可调旋钮。[S12] Google Python 风格指南要求至少注解公共 API、容易出错或难以理解的代码。[S03] Rust 的 newtype 可在类型层面区分同一底层类型的不同语义，例如英里与公里。[S06] DSH 要求“让类型无法表示无效状态”，并强调“一个值只陈述一个事实”：未知、为空、缺失应是三种不同表示；可选参数必须在契约中写明存在与不存在两种行为。[S07][S08]

错误必须显式处理。Go 1.13 支持用 `%w` 包装错误，让 `errors.Is`、`errors.As` 检查错误链；但若被包装的错误属于实现细节，就不应暴露给调用方。[S14] P3C 强制要求不忽略、不吞掉异常，捕获具体异常，不用异常做普通控制流，也不捕获 `NullPointerException` 等 JDK 运行时异常。[S05] Go 风格同样要求普通错误不要用 panic。[S13] Fail Fast 的经验是：缺失关键配置应立即、可见地失败，而不是返回默认值把故障推迟；断言应放在模块接缝处，消息要提供修复所需的上下文。[S25] 面向用户的错误不得暴露堆栈和内部信息，详细原因应写入日志。[S20] 多个结果可能同时成立，例如超时与退出码；防御性模式要求每个独立事实各自呈现，不能把一个塞进另一个分支。[S08]

### 注释、docstring 与日志：说明契约和原因

PEP 257 规定模块、类和导出函数的 docstring 写法。[S02] Google Python 风格指南要求公共 API、规模较大或逻辑不明显的函数必须有 docstring，且读者不读实现就能正确调用；它描述调用语法、语义和副作用，而非实现细节。[S03] Google C++ 风格指南要求函数定义处的注释解释非显然的实现选择及原因。[S04] PEP 8 提醒与代码矛盾的注释比没有更糟，复述显而易见的行内注释只会分散注意。[S01] 因此，注释应优先说明契约、不变量和“为什么”。

日志不是调试打印。OWASP 要求日志回答何时、何地、何人、何事，包含事件类型和严重级别；密码、令牌、会话标识、个人身份信息、连接串和密钥等应删除、脱敏、哈希或加密；并须防范日志注入。[S16] Python 官方文档区分 DEBUG、INFO、WARNING、ERROR、CRITICAL 的用途，并建议库记录自己的 logger 用法、在宿主未配置日志时使用空处理器（NullHandler）。[S17]

### 依赖、配置、并发与度量：控制边界条件

12-Factor 主张把配置存于环境变量，只有不随部署变化的内容才留在代码中；[S21] 依赖必须显式声明并与隔离手段配合，不能依赖碰巧存在的系统工具。[S22] 并发正确性不能靠时序：Go 内存模型规定，同一位置的并发读写（原子访问除外）属于 data race，必须用通道或同步原语串行化；[S23] 结构化并发主张任务应在词法作用域内启动并等待结束，子任务未完成时父作用域不退出，未处理异常会取消同域任务后再向上抛出。[S24] DSH 防御性模式同样要求正确性不得依赖微任务或 `setTimeout` 的落点。[S08] P3C 把 `ThreadLocal` 清理、锁顺序等列为并发规则，这类约束适合由检查或评审固定下来。[S05]

魔法值应以命名常量替代：Checkstyle 的 MagicNumber 默认把 -1、0、1、2 以外的未命名数值字面量视为魔法数，并允许按项目配置豁免。[S19] 重复代码也需治理：P3C 建议抽取共享逻辑，[S05] DSH G.4 要求只存状态、用函数计算派生值，避免两份事实发生漂移。[S07] 但只有承载同一知识、因同一原因变化的重复才应合并。复杂度指标要当线索：SonarSource 白皮书指出，圈复杂度能刻画测试路径，却不能充分衡量理解难度；其认知复杂度对打断线性流的结构加分，并对嵌套额外加分。[S18]

## 争议与边界

- 函数粒度与注释。Ousterhout 与 Martin 都认同模块化，分歧在拆分程度：Martin 倾向更小函数，Ousterhout 认为过度拆分会制造纠缠和浅模块；对注释，前者视接口注释为不可替代的规格，后者认为多数注释是负担，但双方都同意实现代码只在非显然处需要注释。[S10] 规范不宜规定统一的行数上限或注释比例。
- 布尔参数并非一律禁止。Fowler 同时给出可接受的情形；判断标准是调用点能否表达意图、是否确有独立行为，而不是参数类型。[S11] Rust 指南也是设计取向，不是语法强制。
- 复杂度与阈值。认知复杂度仍是启发式模型；Alibaba 把嵌套条件不超过 3 层列为强制规则，说明固定阈值可作为组织约定，[S05] 但仍应按团队基线校准：超限应触发解释或重构，而不是自动判定不合格。[S18][S05]
- 严格类型需要迁移路径。存量代码可分批收紧，新增代码不应因此放宽。[S12]
- Fail Fast 有边界：它主要针对缺陷和违反前置条件；可恢复的输入错误、网络失败应作为错误值或异常传播，而不是一律终止进程。[S25][S14]
- 组织规范常含语言特定成因。P3C 的布尔命名禁令和嵌套层数上限应作为实践样例，不宜直接移植。[S05]

## 建议纳入规范的要求

以下 MUST 为强制、SHOULD 为推荐；对应验收证据见检查清单。

- R1（MUST）格式、导入顺序、基础风格与 lint 由仓库内配置的格式化器和 linter 在 CI 中执行，新增违规使检查失败；豁免必须写明理由和范围。
- R2（MUST）能用脚本识别的新规则必须同时带检查；存量违规只能记入只减不增的基线。
- R3（MUST）公共 API 名称遵循语言官方命名约定，表达领域语义而非类型或实现细节，同一概念用词一致。
- R4（MUST）公共模块、类型和函数必须有契约注释，写明职责、参数、返回值、错误、副作用及并发或资源约束；显然的访问器可豁免。
- R5（MUST）新增代码通过项目语言可用的严格类型与空值检查；可为空的值须在类型或契约中声明并由调用方处理，不得用一个空值同时表示未知、为空与缺失。
- R6（MUST）不得静默失败：禁止空 catch、忽略返回的错误、用默认值掩盖必需配置的缺失。无法处理的错误须补充上下文并保留原因链后传播。
- R7（MUST）不得用异常做普通控制流，不得用断言代替运行时输入校验；违反前置条件须立即抛出明确错误。面向用户的错误不得含堆栈、内部路径或秘密。
- R8（SHOULD）公共接口新增布尔参数仅用于区分分支时，用命名方法、枚举、判别联合或选项对象替代；确需保留时须私有化并写明 true/false 的契约。
- R9（SHOULD）按深模块评估抽象：接口应比实现简单并隐藏信息，不出现只转发的 pass-through 方法；不得按固定行数拆函数。
- R10（MUST）除项目明确豁免的惯用值外，业务常量必须命名并集中定义，不得散落魔法值。
- R11（SHOULD）同一知识只保留一处权威实现；仅当语义和变化原因相同才抽取公共代码，不为表面相似强行抽象。
- R12（MUST）日志记录时间、级别、事件、来源及交互或关联标识；不得记录密码、令牌、会话标识、个人敏感信息、连接串和密钥；用户输入须结构化或转义；库代码不得配置应用的全局日志。
- R13（MUST）配置与代码分离并从外部注入；缺失或非法配置在启动时显式失败并指出键名；秘密不得入库或入日志。依赖须显式声明并由锁文件或等效机制固定。
- R14（MUST）共享可变状态须有同步或所有权保证；并发任务须在生命周期明确、可取消、会被等待的作用域内启动，不得靠 sleep、微任务或重试时序保证正确性。
- R15（SHOULD）把认知复杂度、嵌套深度和函数长度作为评审触发信号；阈值按语言与历史基线校准，超限须说明或拆分，不作为唯一门禁。

## 建议的检查清单

**工具与 CI 必须通过**

- [ ] 格式化、lint、类型检查通过，新增违规为零，豁免有理由和范围。
- [ ] 基线未增加；空 catch、魔法值、缺公共 docstring（工具可检部分）等无新增。
- [ ] 依赖已声明并锁定；秘密扫描、敏感字段日志扫描无命中。
- [ ] 公共 API 变更附带文档与错误路径测试。

**评审者需要判断**

- [ ] 模块/函数是否“接口比实现简单”？是否泄漏实现细节或只有转发调用？
- [ ] 拆出的函数是否反而要求读者来回跳读？是否为了行数而拆？
- [ ] 注释解释契约、不变量和原因了吗？是否与代码同步、是否复述代码？
- [ ] 空值与可选语义是否唯一？布尔参数是否表达调用方意图？
- [ ] 每个错误是否被处理、带上下文、保留 cause，且对外不泄密？Fail Fast 位置是否恰当？
- [ ] 重复是否真属同一知识？抽象是否过度或遗漏？
- [ ] 超复杂度阈值的部分来自必要业务规则，还是可由拆分/查表/守卫语句降低？
- [ ] 并发任务的所有者、取消、清理与失败传播是否明确？


## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | PEP 8 — Style Guide for Python Code（Python Software Foundation） | <https://peps.python.org/pep-0008/> | 官方规范（Active） | 命名、注释、格式与项目内一致性优先 |
| S02 | PEP 257 — Docstring Conventions（Python Software Foundation） | <https://peps.python.org/pep-0257/> | 官方规范（Informational） | docstring 的结构与契约 |
| S03 | Google Python Style Guide（Google） | <https://google.github.io/styleguide/pyguide.html> | 官方风格指南 | 异常、docstring、类型注解、自动格式化与 lint |
| S04 | Google C++ Style Guide（Google） | <https://google.github.io/styleguide/cppguide.html> | 官方风格指南 | 接口与函数注释、解释 why、规则豁免 |
| S05 | Alibaba Java Coding Guidelines（黄山版，Alibaba P3C） | <https://alibaba.github.io/Alibaba-Java-Coding-Guidelines/> | 企业编码规范（开源） | 异常、日志、嵌套条件、并发、命名 |
| S06 | Rust API Guidelines（Rust 项目） | <https://rust-lang.github.io/api-guidelines/> | 官方 API 指南 | 命名、用类型表达含义、避免 bool/Option 实参 |
| S07 | DSH Core Guidelines（DeepSeek Harness） | <https://deepseek-harness.atomgit.com/en/core-guidelines/index.html> | 官方工程准则 | G.3 脚本化门禁、G.4 派生状态、G.8 无效状态不可表示 |
| S08 | DSH Defensive Patterns（DeepSeek Harness） | <https://deepseek-harness.atomgit.com/en/defensive-patterns/index.html> | 官方审查规则 | 正交结果独立报告、单值单义、可选输入、时序非正确性 |
| S09 | Modular Design（CS 190 讲义，John Ousterhout，Stanford） | <https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=modularDesign> | 课程讲义（专家经验） | 深模块、信息隐藏、接口注释、拒绝 classitis |
| S10 | A Philosophy of Software Design vs Clean Code（Ousterhout 与 Martin 对话） | <https://github.com/johnousterhout/aposd-vs-clean-code/blob/main/README.md> | 权威工程论辩 | 函数长度与注释争议的双方论据及共识 |
| S11 | FlagArgument（Martin Fowler） | <https://martinfowler.com/bliki/FlagArgument.html> | 权威工程博客 | 布尔标志参数的代价与可接受边界 |
| S12 | TypeScript Handbook — Basics（Microsoft） | <https://www.typescriptlang.org/docs/handbook/2/basic-types.html> | 官方语言文档 | 严格性检查、空值检查与迁移旋钮 |
| S13 | Go Code Review Comments（Go 项目） | <https://go.dev/wiki/CodeReviewComments> | 官方社区规范 | 命名、doc comment、错误处理、禁止用 panic 做常规错误处理 |
| S14 | Working with Errors in Go 1.13（Go 项目） | <https://go.dev/blog/go1.13-errors> | 官方博客 | 错误包装、%w、errors.Is/As、是否暴露底层错误 |
| S15 | go fmt your code（Go 项目） | <https://go.dev/blog/gofmt> | 官方博客 | 自动格式化的收益与风格统一 |
| S16 | Logging Cheat Sheet（OWASP） | <https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html> | 权威安全指南 | 日志字段、敏感信息排除、日志注入 |
| S17 | Logging HOWTO（Python 文档） | <https://docs.python.org/3/howto/logging.html> | 官方文档 | 日志级别、logger 用法、库的 NullHandler |
| S18 | Cognitive Complexity: a new way of measuring understandability（G. Ann Campbell，SonarSource） | <https://www.sonarsource.com/docs/CognitiveComplexity.pdf> | 厂商工程白皮书 | 圈复杂度的局限、认知复杂度的计分规则 |
| S19 | MagicNumber（Checkstyle 文档） | <https://checkstyle.sourceforge.io/checks/coding/magicnumber.html> | 工具官方文档 | 魔法数值检查及默认豁免值 |
| S20 | Error Handling Cheat Sheet（OWASP） | <https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html> | 权威安全指南 | 错误响应不暴露堆栈与内部细节 |
| S21 | The Twelve-Factor App — Config（Adam Wiggins） | <https://12factor.net/config> | 工程方法（广泛采用） | 配置外部化、与代码分离 |
| S22 | The Twelve-Factor App — Dependencies（Adam Wiggins） | <https://12factor.net/dependencies> | 工程方法（广泛采用） | 依赖显式声明与隔离、不依赖隐式系统工具 |
| S23 | The Go Memory Model（Go 项目） | <https://go.dev/ref/mem> | 官方语言规范 | data race、同步原语、happens-before |
| S24 | Notes on structured concurrency, or: Go statement considered harmful（Nathaniel J. Smith） | <https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/> | 工程研究文章 | nursery、任务生命周期、取消与异常传播 |
| S25 | Fail Fast（Jim Shore，IEEE Software，2004） | <https://martinfowler.com/ieeeSoftware/failFast.pdf> | 同行评议工程文章 | 立即显式失败、断言放在接缝处、错误消息上下文 |

## 未覆盖/证据不足

- 本简报没有开展受控实验，无法为函数长度、嵌套深度或复杂度分数给出通用数值阈值；课程讲义、工程论辩和厂商白皮书属于专家经验或工程论证，不等同于因果证据。
- 未取得 McCabe 1976 年原文，对其局限性的陈述转引自 SonarSource 白皮书，故不引用原始阈值数字。
- 未直接阅读 Clean Code 原书；关于 Martin 立场的引述来自 Ousterhout–Martin 对话中的引用与双方总结，可能不涵盖原书全部语境。
- “深模块”与信息隐藏的收益主要见于教学材料与工程经验，缺少大样本对照研究。
- 未覆盖 C#、Kotlin、Swift 等语言的官方风格指南，也未覆盖供应链签名、许可证合规、可观测性后端、国际化与数据保留期限等主题；涉及个人信息与日志留存的要求须结合适用法律和行业规定确认。

