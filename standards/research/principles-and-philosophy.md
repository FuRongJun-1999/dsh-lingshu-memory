# 软件设计与工程哲学调研简报

## 范围与结论摘要
本简报面向跨语言、跨项目的开发规范，梳理软件设计原则的原始主张、适用边界与常见误用。材料以原始论文、标准、作者原文和讲义为主；它们多为论证或经验总结，不能一律当作实验证据。以下为提炼，不替代原文。

核心结论：
1. 软件设计的首要可检验目标是降低理解与修改系统所需的信息量。信息隐藏、关注点分离、抽象与深模块，都是达到这一目标的手段，而非彼此独立的教条。[S01][S04][S05][S12]
2. 模块划分应围绕“哪些设计决策应当被隐藏、哪些变化应当被隔离”；按执行顺序、框架分层或类/函数数量机械拆分，通常不能得到好边界。[S01][S04]
3. 原则经常互相冲突，必须按变更频率、可逆性、故障代价和验证能力权衡：DRY 与错误抽象、YAGNI 与面向未来、简单与正确、宽容与严格均是例子。[S06][S14][S08][S11]
4. 原则的效力有条件。Brooks 与 Out of the Tar Pit 对“什么是本质复杂度”有实质分歧；“Worse is Better”与“Choose Boring Technology”是情境化的竞争策略，不是质量保证。[S02][S03][S08][S07]
5. 设计必须留下可审查的决策轨迹：问题、备选方案、权衡、证据和复审触发条件，通常以 ADR 等形式随代码版本保存。[S20]

## 关键发现

**复杂度是共同敌人，但对复杂度的定义并不一致。** Brooks 把软件的本质困难界定为概念结构的设计，把表示与机器约束中的困难称为“偶然复杂度”，并认为不存在能在十年内把生产率、可靠性或简洁性提升一个数量级的单一“银弹”[S02]。Moseley 与 Marks 接受这一区分，却反对“当代系统剩余复杂度多为本质复杂度”的判断；他们把“对用户问题并非必需”的复杂度都归为偶然复杂度，并特别批评可变状态、控制流与代码量带来的负担[S03]。这提示规范不要许诺“消除一切复杂度”：应先区分业务固有约束与实现引入的负担，再决定抽象、简化还是接受它。

**信息隐藏与边界是模块化的核心。** Parnas 用 KWIC 系统的两种分解说明：按处理步骤拆分会把数据表示暴露给多个模块，按“隐藏可能变化的设计决策”则会缩小变更影响面；模块是“责任分配”，不只是函数集合，其接口应尽量少透露内部实现[S01]。Dijkstra 的“关注点分离”是一项思维纪律：一次聚焦一个方面，而非同时处理全部方面；他明确说这在实践中“即使无法完美实现”仍是有效梳理思想的方法[S12]。因此，它不能直接被转成“按前端、后端、数据库分层”之类的固定模板。可用操作定义是：耦合度看“修改一个模块需要了解多少别处内部细节”，内聚度看“模块内各元素是否因同一原因、同一不变量而共同变化”。这组术语常被认为来自结构化设计文献；本次只取得 1974 年《Structured Design》的书目与摘要，摘要未给出耦合/内聚分类，也未取得全文，故这里只采用操作定义，不引用其具体等级[S22]。

**抽象要“深”，不能只“小”。** Ousterhout 把模块分成接口与实现，认为好设计应让接口远比实现简单，并让一个模块隐藏大量功能；只有复杂接口、很少功能的“浅模块”会增加整体复杂度，把类拆得过多会造成“classitis”。这里的深度是“功能相对必须理解的接口信息”，不是行数，模块尺寸本身不应成为硬阈值[S04]。抽象泄漏说明接口不可能隐藏所有细节：所有非平凡抽象都会不同程度地泄漏其下层机制，使用者最终仍需理解被抽象之物才能处理异常[S19]。所以接口契约必须写出错误含义、副作用与资源所有权，不能假设“调用者不必知道”。Ousterhout 还认为知识应尽量集中在少数模块中以获得更简单、更深的接口[S05]。

**DRY 约束的是知识，不是文本。** Hunt 与 Thomas 的定义是：每一份知识在系统中应有一个单一、无歧义、权威的表示；重复会使一处修改被漏掉[S18]。文本相似不等于知识相同。Metz 描述“错误抽象”的演化：为一个抽象不断增加参数和条件，最后成为“交织若干模糊概念的流程”；她主张必要时把被抽象的代码重新内联回各调用者，再基于真实差异重新抽象[S06]。因此，“看到两段相似代码就必须合并”是误用；正确的问题是两段代码是否表达同一规则、是否会因同一原因变化。反过来说，DRY 也不是任意复制的许可证，未加说明的复制仍会掩盖共享规则。[S06][S18]

**YAGNI 与未来设计之间需要条件。** Jeffries 的原意是“实际需要时才实现，不要因仅仅预见需要就实现”，因为预见可能错误，而且多余代码会耗费编写、阅读和维护成本[S13]。Fowler 补充：YAGNI 只在“现在增加未来才会用到的额外复杂度”时适用；它要求代码库可塑、可低成本重构，不是忽视代码健康的借口；早期多做的收益案例更难被记住，判断要警惕可得性偏差[S14]。这并不否定为已知变化点设计稳定接口。Ousterhout 建议接口可“稍微通用”，使其更简单并覆盖当前需求；这与 YAGNI 的冲突多为表面：前者约束接口形状，后者反对提前实现没有证据的功能[S04][S14]。把泛化建立在已验证的变化轴上，是可行的折中。

**SOLID 是五条来源不同、需分情境使用的启发式。** Martin 2000 年论文阐述了开闭原则、里氏替换、接口隔离、依赖倒置等；单一职责原则见于他 2014 年的专文，后来才被并称 SOLID[S15][S16]。单一职责原则（SRP）的原意是“把因相同原因变化的事物放在一起，把因不同原因变化的事物分开”，不是“一个类一个文件”或“一个函数只做一件事”；Martin 在 2020 年仍为其适用性辩护[S16][S17]。OCP 要求对扩展开放、对修改关闭，容易诱导无需求的插件化与层层接口；LSP 也不能保证实现正确。适用前应指出具体的变化轴、替换场景与客户端依赖，并用测试验证；不能把 SOLID 当作无需论证的硬门槛。

**最小惊讶、Postel 定律与 Unix 哲学都有明确的作用域。** Unix 哲学经 Raymond 概括为模块化、组合、策略与机制分离、简单、最小惊讶等规则，并引 McIlroy 的三条：每个程序做好一件事、把输出当作下一个程序的输入、尽早试用并丢弃笨拙部分[S09]。最小惊讶仅限定在接口设计；它对不同用户、不同约定可能给出不同答案，不能用来掩盖未写明的副作用，也不能证明现有行为合理。Postel 的鲁棒性原则在 RFC 1122 中是“接收要宽容，发送要保守”[S10]。但 IAB 的 RFC 9413 指出：过度宽容会让实现缺陷成为事实标准，造成协议衰减与生态锁定；更可取的是主动维护规范、明确错误处理，并在合适时用严格报错提供反馈（“virtuous intolerance”）[S11]。可用于软件的一般化规则是：对外输出严格守约，兼容输入在显式边界内处理并设退出条件，不能把不可辨识的畸形输入一律静默合法化。

**“更差但更早”与“选择无聊技术”是竞争与运营论证。** Gabriel 承认他“故意漫画化”了 worse-is-better；该策略把实现简单、尽早可用置于接口完整与一致之上，认为这种设计在生存和扩散上更有优势[S08]。它可解释生态与时间压力，不能论证安全关键、强一致或长期兼容系统应当降低正确性。McKinley 的“创新代币”是明确自承的虚构类比：团队用于尝试新技术的容量有限，应把创新留给真正差异化的问题；这里的“无聊”指已被充分理解、失败模式已知，而不是劣旧[S07]。故引入新技术前应比较总拥有成本与可替代性；对基础设施默认保守，对核心差异化问题则应按证据承担创新风险。

## 争议与边界
- **“本质还是偶然”没有可检验的唯一分界。** Brooks 的论证支持“没有万能工具”，Moseley 与 Marks 则据此主张更激进地移除状态与偶然负担[S02][S03]。规范应要求写明“这是用户问题所必需，还是当前实现选择导致”的判断及证据，而不应把任一学派的分类当作事实。
- **深模块与小函数、注释与 TDD 并无共识。** Ousterhout 与 Martin 共同肯定模块化和避免纠缠，但明确在方法拆分粒度、注释、TDD 上意见不同；他们都承认过度拆分可能存在，却对边界判断不同[S21]。规范不应规定类/函数行数上限，也不应把“小函数”当作免费的正确性。
- **单纯少写代码并不等于低复杂度。** YAGNI 能减少无证据的提前设计，却要求可随时重构、测试和交付的能力；否则会累积难改代码[S14]。同样，“Worse is Better”与“无聊优先”适用于可试错、可替换的决策，不适用于错误不可逆的领域。
- **Postel 定律不是无边界的宽容。** 对安全解析、支付、协议互操作和授权，输入过宽可能扩大攻击面并固化兼容性债务[S11]。兼容代码应集中在边界，规定允许的偏差、测试与移除条件。

## 建议纳入规范的要求（R1…Rn）

R1（MUST）凡涉及新模块、跨模块接口、外部依赖或持久化结构的变更，必须提交决策记录：问题与约束、至少两个可行动方案、关键权衡、选择、验证证据及复审触发条件；记录随版本库保存（ADR 或等价物）。[S20]

R2（MUST）模块边界必须同时写明“隐藏的设计决策与可能变化的原因”和“对外契约”；不得仅按执行顺序、框架分层或类/函数数量划分。[S01][S04]

R3（MUST）每个对外接口的契约必须规定输入域、正常与错误结果、副作用、幂等与重试语义（如适用）和资源所有权；实现变化不得向调用者泄漏契约未规定的细节。[S04][S19]

R4（MUST）新增抽象前必须指出至少两个真实调用点共享同一语义、变化原因与不变量；若必须增加模式参数或条件分支才能容纳新调用点，必须视为抽象失配，回退为重复或重新设计并记录。[S06][S18]

R5（SHOULD）只实现已有证据或已承诺的需求；不得为假想扩展预留配置、接口或通用框架。确需为未来设计时，只隔离已识别且逆转成本高的变化点，并记录假设与复审条件。[S13][S14]

R6（MUST）对外发送必须严格遵守公开协议；接收端不得用无界宽容解析或静默纠错掩盖契约或数据质量问题。确需向后兼容时，应当把转换限制在显式适配层，列明输入范围、测试与退出条件。[S10][S11]

R7（MUST）公共接口的名称、默认值、错误语义与副作用必须遵循项目或领域公开约定；偏离约定时必须在接口文档和迁移说明中显著标注。不得以“用户应当知道”为由省略契约。[S09]

R8（MUST）引入新语言、框架或基础设施前，必须与至少一个现有或成熟备选比较总拥有成本、故障模式、维护负担和退出路径；没有可验证收益时，不得以新颖、流行或个人偏好作为选择理由。[S07]

R9（SHOULD）复杂能力应先用最小可运行切片交付并获取反馈，再以受回归测试保护的增量演进；应当预留重构与清理预算，不得借“简单”“YAGNI”或未核实的格言跳过必要的设计、重构或错误处理。[S02][S14]

## 建议的检查清单
- [ ] 变更前有决策记录，含约束、备选方案、权衡、证据与复审触发条件？
- [ ] 新边界能用一句话说明隐藏的决策、公开的契约和预期变化轴？
- [ ] 接口契约包含错误语义、副作用、幂等/重试语义和资源所有权？
- [ ] 新抽象有至少两个语义一致的调用点，且没有用开关参数硬容纳不同语义？
- [ ] 没有仅凭预感新增的配置、通用框架或“将来会用”的扩展点？
- [ ] 若为未来做了设计，已有具体的变更证据、复审时间与回退方式？
- [ ] 新依赖已有成熟备选比较、运营成本、故障模式和退出路径？
- [ ] 兼容解析位于显式边界，有范围、测试、到期或退出条件，且不会静默接受畸形输入？
- [ ] 公共命名、默认值、错误与副作用符合约定；偏离已写入文档和迁移说明？
- [ ] 评审检查的是可观察的复杂度与修改影响范围，而不是类/函数行数？

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | On the Criteria To Be Used in Decomposing Systems into Modules — David L. Parnas / CACM | https://wstomv.win.tue.nl/edu/2ip30/references/criteria_for_modularization.pdf | 原始论文 PDF（镜像） | 信息隐藏、模块按变化决策划分 |
| S02 | No Silver Bullet—Essence and Accident in Software Engineering — Frederick P. Brooks, Jr. | https://courses.cs.duke.edu/compsci408s/spring13/readings/no_silver_bullet.pdf | 原始论文 PDF | 本质与偶然复杂度、无银弹 |
| S03 | Out of the Tar Pit — Ben Moseley, Peter Marks | https://moss.cs.iit.edu/cs100/papers/out-of-the-tar-pit.pdf | 技术论文 PDF | 对本质复杂度的反驳、状态与控制 |
| S04 | Modular Design — John Ousterhout, CS 190 Lecture Notes, Stanford | https://web.stanford.edu/~ouster/cgi-bin/cs190-winter18/lecture.php?topic=modularDesign | 作者讲义 | 深模块、抽象、信息泄漏、classitis |
| S05 | Managing Complexity — John Ousterhout, CS 190 Lecture Notes, Stanford | https://web.stanford.edu/~ouster/cgi-bin/cs190-spring15/lecture.php?topic=complexity | 作者讲义 | 复杂度积累、设计目标、持续改进 |
| S06 | The Wrong Abstraction — Sandi Metz | https://sandimetz.com/blog/2016/1/20/the-wrong-abstraction | 作者文章 | 错误抽象、恢复重复 |
| S07 | Choose Boring Technology — Dan McKinley | https://boringtechnology.club/ | 作者演讲/文章 | 创新代币、总拥有成本、已知失败模式 |
| S08 | The Rise of Worse is Better — Richard P. Gabriel | https://www.dreamsongs.com/RiseOfWorseIsBetter.html | 作者原文（节选） | 两种设计哲学的对比及自我限定 |
| S09 | Basics of the Unix Philosophy — Eric S. Raymond, The Art of Unix Programming | http://www.catb.org/esr/writings/taoup/html/ch01s06.html | 作者著作章节 | Unix 设计规则、McIlroy 三条 |
| S10 | RFC 1122 — Requirements for Internet Hosts — R. Braden (ed.), IETF | https://www.rfc-editor.org/rfc/rfc1122.html | 互联网标准 | 鲁棒性原则的经典表述 |
| S11 | RFC 9413 — Maintaining Robust Protocols — M. Thomson, D. Schinazi, IAB | https://www.rfc-editor.org/rfc/rfc9413.html | IETF 信息性文档（共识） | 过度宽容的风险、主动维护 |
| S12 | EWD447: On the role of scientific thought — Edsger W. Dijkstra | https://www.cs.utexas.edu/~EWD/transcriptions/EWD04xx/EWD447.html | 作者手稿转录 | 关注点分离的原意 |
| S13 | You're NOT gonna need it! — Ron Jeffries | https://ronjeffries.com/xprog/articles/practices/pracnotneed/ | 作者文章 | YAGNI 原始表述 |
| S14 | Yagni — Martin Fowler | https://martinfowler.com/bliki/Yagni.html | 作者文章 | YAGNI 的条件、与可演化设计的关系 |
| S15 | Design Principles and Design Patterns — Robert C. Martin | https://staff.cs.utu.fi/~jounsmed/doos_06/material/DesignPrinciplesAndPatterns.pdf | 原始论文 PDF | OCP、LSP、ISP、DIP 等 |
| S16 | The Single Responsibility Principle — Robert C. Martin | https://blog.cleancoder.com/uncle-bob/2014/05/08/SingleReponsibilityPrinciple.html | 作者文章 | SRP 的原意与变化原因 |
| S17 | Solid Relevance — Robert C. Martin | https://blog.cleancoder.com/uncle-bob/2020/10/18/Solid-Relevance.html | 作者文章 | 作者对 SOLID 相关性的辩护 |
| S18 | The Evils of Duplication — Andrew Hunt, David Thomas, The Pragmatic Programmer | https://flylib.com/books/en/1.315.1.22/1/ | 图书章节（网络转录） | DRY 的原始定义 |
| S19 | The Law of Leaky Abstractions — Joel Spolsky | https://www.joelonsoftware.com/2002/11/11/the-law-of-leaky-abstractions/ | 作者文章 | 抽象泄漏及其边界 |
| S20 | Documenting Architecture Decisions — Michael Nygard | https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions | 作者文章 | ADR 的形式、内容与用途 |
| S21 | A Philosophy of Software Design vs Clean Code — John Ousterhout, Robert C. Martin | https://github.com/johnousterhout/aposd-vs-clean-code/blob/main/README.md | 公开讨论文档 | 方法粒度、注释、TDD 的分歧 |
| S22 | Structured Design — W. P. Stevens, G. Myers, L. Constantine, IBM Systems Journal (1974) | https://api.openalex.org/works/https://doi.org/10.1147/sj.132.0115 | 书目/摘要记录 | 核对出处；全文未开放，仅作证据限度说明 |

## 未覆盖/证据不足
- Gall 定律（常引作“能工作的复杂系统都从能工作的简单系统演化而来”）通常归于 John Gall 的《General Systemantics》（1975）；本次未能取得并核验原文，故不作为来源或强制要求。它最多支持“先让简单版本工作，再增量演化”，不能推出所有系统必须且只能如此。
- KISS 的缩写起源通常归于 Kelly Johnson，但本次未找到可信的一手文献；本简报只采纳“仅在确有必要时增加复杂度”的工作含义（Unix 的 Rule of Simplicity [S09]），不把它作为独立规则。
- 耦合、内聚的 1974 年原始定义未取得全文，仅据书目与摘要[S22]；正文用的是操作定义，未引用其具体等级分类。
- 没有专项检索到证明“SOLID 整体必然提升可维护性”的高质量对照研究；所引多为作者论证、讲义与经验文章。类似“重复一定比抽象便宜”“三个创新代币”的说法是启发式或虚构类比，不能作数值阈值。
- 本简报不覆盖特定架构风格（微服务、事件驱动等）、度量方法、具体语言惯用法与安全合规要求；这些需在其他专题中单独取证。
- 未系统检索中文文献、非英语来源和未公开的工业实验；结论外部效度有限。
