# 一次 Codex 查询经过的工作台函数

[接入教程](CODEX_STUDIO.md) · [模型实测和新接口](CODEX_STUDIO_TESTS.md) · [独立复跑程序](../scripts/verify_codex_path.py)

## 怎样复核

在开发分支的仓库根目录执行。只用标准库和临时合成数据，不登录、不启动模型，不打开个人资料库。

```bash
python -X utf8 -B -m scripts.verify_codex_path
python -X utf8 -B -m unittest discover -s tests -p test_project_recall.py
python -X utf8 -B -m unittest discover -s tests -p test_lingshu_kernel.py
python -X utf8 -B -m unittest discover -s tests -p test_lingshu_store.py
python -X utf8 -B -m unittest discover -s tests -p test_lingshu_context.py
python -X utf8 -B -m unittest discover -s tests -p test_lingshu_recall.py
```

**实测路径**　从本轮研发接力中抽出一张九条记录的依赖图，换成虚构的工坊。首批写入旧目标和另一事项的同名目标，第二批加入漏查与接续的观察，第三批提出验证办法和新目标。保留首批摘要，重开最新库查“下一步”。两条路都要用到同一份漏查原件，只交付一次。

```mermaid
flowchart LR
    a[漏查] --> b[回执]
    a --> c[边界]
    d[接续] --> c
    e[成本] --> f[验证办法]
    b --> f
    c --> f
    g[权限] --> h[路线]
    h --> i[下一步]
    f --> i
```

**计数方法**　在 Windows、Python 3.12 中，从构造范围、重开文件到组装完本次回执，按模块、类和嵌套函数的完整名称去重。只计工作台 Python 源码的函数进入事件。排除生成的构造器、匿名表达式、其他线程、协议和模型内部。先取样，再单独运行反例，反例不会扩大取样范围。已有函数的四项说明见定义处，另两项见下表。出现同名方法时按所属类型区分。

**运行表现**　同一查询进入 105 个依赖定义（含存储范围检查和资料库权限提示），另有 5 个新查询定义在[入口表](CODEX_STUDIO_TESTS.md)复核。新目标引用验证办法和路线，九个编号、每组直接依据、来源、正文与目标批次均命中预先写定的值。完整结果 2,516 个字节，预算仅 2,515 个字节时没有交付残缺正文。这里是可公开复跑的小样本，和实际研发试用库的原文字节数不同。

**怎样读表**　“进入”只表示本例经过该定义。涉及完整回放的行报告共同的可观察结果，并未单独证明每个内部步骤的充分性。其他边界分别由脚本内的输入检查、读取器检查及上列单元测试覆盖。脚本会对照实测经过的函数名与表中名单，检查四项注释和两列记录，不替代人工复核或签章。

**独立复核**　2026 年 12 月 17 日，本机五组专项测试依次通过 10、31、8、14、32 项。另以 Windows Python 3.14.7 复跑第一条命令，函数名单和字节数一致。相对 `a5aad61`，只剔除函数的文档字符串再逐文件比较语法树，九个工作台模块的其余结构均相同。变化的 70 个文档字符串与两次查询进入的旧定义名单相同。

另在临时输入中逐次移去 `Ledger.load` 的一行、清空 `check` 的适用条件、清空 `View.direct_sources` 的运行表现、从验证办法的预期依赖中移去回执。前两种分别触发名单和字段检查，第三种触发空值检查，第四种触发九项关系比对。还原后正常复跑通过。这四次专门验证检查器，不计入上述 95 项。

## 一　哪些输入可以成为记录

[打开本节源码](../lingshu/kernel/model.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.kernel.model.control_kind` | 比较图书馆与日记中的 excerpt | 前者为管理记录，后者未占用此类型名 |
| `lingshu.kernel.model.check` | 分别传入空项目名和缺少时区的时间 | 拒绝码分别为 scope、time |
| `lingshu.kernel.model.text` | 同一份三字符换行文本分别限三、二，并输入空字符 | 三字符通过，超限与空字符均不通过 |
| `lingshu.kernel.model.key` | 输入 a-1、点号开头的串、97 位串 | 仅 a-1 通过 |
| `lingshu.kernel.model.number` | 输入零、布尔假和正无穷 | 零通过，另两项拒绝 |
| `lingshu.kernel.model.instant` | 从同一时刻移去时区 | 带时区通过，移去后不通过 |
| `lingshu.kernel.model.parse_time` | 对照东八区下午四点和世界时上午八点，再传入仅日期 | 前两者相等，仅日期报 time |
| `lingshu.kernel.model.keys` | 比较两个唯一编号、重复编号和列表 | 唯一元组通过，其余不通过 |
| `lingshu.kernel.model.Scope.__post_init__` | 用既定范围开库，再构造空项目名 | 合法范围可打开示例，空项目名报 scope |
| `lingshu.kernel.model.Note.__post_init__` | 由同一条新目标分别构造自引及空正文 | 依次报 reference 和 content，正常目标保存在第三批 |
| `lingshu.kernel.model.Note.references` | 新目标引用两项，另设仅引用自己的对照 | 正常组被接受，自引组在写入前被拒绝 |
| `lingshu.kernel.model.Note.archive_only` | 对照普通原件与旧库导入的来源和编号 | 普通起点不受影响，旧摘录不可用于推导或反证 |
| `lingshu.kernel.model.Note.root` | 从四份无前提原件和五项派生结论回查目标 | 推导最终落在四个起点，九条记录没有遗漏 |
| `lingshu.kernel.model.Change.__post_init__` | 提交指定目标的换版，再构造未指明目标的撤回 | 换版成功，空目标撤回报 target |
| `lingshu.kernel.model.Horizon.__post_init__` | 给获知截止时间移去时区，再用同一合法时刻读取 | 前者报 time，后者显示第三批目标 |

## 二　怎样从落盘历史复原当前版本

[打开本节源码](../lingshu/kernel/ledger.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.kernel.ledger.unique` | 向解码器提供含两个 x 字段的对象 | 解码入口报 json，没有采用后写的值 |
| `lingshu.kernel.ledger.loads` | 解码正常回执、重复字段和 NaN | 正常读回九份材料，另两项报 json |
| `lingshu.kernel.ledger.canonical` | 对调两个字典键的次序并比较摘要，另传未支持的类型 | 两份摘要一致，未支持类型报 value |
| `lingshu.kernel.ledger.canonical.encode` | 分别编码固定世界时和普通对象 | 前者保留 +00:00，后者报 value |
| `lingshu.kernel.ledger.digest` | 以不同键顺序提交相同内容 | 摘要相等 |
| `lingshu.kernel.ledger.sequence` | 传列表和普通字符串 | 列表顺序保留，字符串报 sequence |
| `lingshu.kernel.ledger.note_from` | 重新打开三批文件，再读第三批新目标 | 目标、正文、来源和两条直接引用均与预期一致 |
| `lingshu.kernel.ledger.change_from` | 重放换版动作，另传多余字段 | 换版按目标生效，多余字段报 change_fields |
| `lingshu.kernel.ledger.check_batch` | 对照三批有效变更与空元组 | 三批均通过，空批报 changes |
| `lingshu.kernel.ledger._Index.__init__` | 从空索引打开含三批提交的库 | 重放后可找到第三批对首批目标的换版 |
| `lingshu.kernel.ledger._Index.apply` | 按顺序重放两个旧批次和一次换版 | 第三批能够引用前两批的原件，原目标被替换 |
| `lingshu.kernel.ledger._Index.validate` | 运行三批回放及存储套件中整批拒绝用例 | 合法换版可重放，非法批次没有留下部分提交 |
| `lingshu.kernel.ledger._change_data` | 用没有原话和对象的三批记录往返文件 | 回放重编码与原文件完全相符 |
| `lingshu.kernel.ledger._row` | 对照旧版逐层展开的存档字节，包含 0.0 成本 | 还原后的字段、数值类型和摘要相同 |
| `lingshu.kernel.ledger.Ledger.head` | 以空账本起步，重开后与第三次回执比较 | 当前摘要等于第三批摘要 |
| `lingshu.kernel.ledger.Ledger.includes` | 分别用首批摘要、全零摘要重开第三批账本 | 首批锚点被承认，全零值报 history_changed |
| `lingshu.kernel.ledger.Ledger.dump` | 将三批记录写入再重开，执行逐字比较 | 重编码通过，交付的原件仍只含当前依赖 |
| `lingshu.kernel.ledger.Ledger._replay` | 对照三批回执、清单头和规范字段完整性 | 头摘要相同，省去必填字段的批次被拒绝 |
| `lingshu.kernel.ledger.project` | 取同一标题的首批、第三批及另一事项版本，再跑历史撤回用例 | 当前目标只收到 new，历史回查也遵守撤回 |

## 三　怎样把查询限定在当前范围

[打开本节源码](../lingshu/kernel/parts.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.kernel.parts.Query.__post_init__` | 对照零条、布尔值充当上限、单独打开历史 | 零条可构造，另两项分别报 budget 和 query |
| `lingshu.kernel.parts.Selection.__post_init__` | 放入不在视图中的编号，再以合法集合查询 | 错误集合报 selection，正常查询排除了同名干扰项 |
| `lingshu.kernel.parts.Registry.__init__` | 登记三个内置读取器，再重复登记同一部件 | 正常得到三个部件，重复时报 duplicate_part |
| `lingshu.kernel.parts.document` | 核对普通文档的编号、题名和可用字段 | 保留记录编号和题名，排序文档无来源编号和依赖组字段 |
| `lingshu.kernel.parts.Engine.__init__` | 用同一文件端口构造原范围和错项目引擎 | 原范围可创建，错项目报 scope |
| `lingshu.kernel.parts.Engine.check_active` | 用正常范围读账，再换存储绑定并检查提交时刻和预览 | 正常范围命中，改变绑定后在调用存储前报 scope |
| `lingshu.kernel.parts.Engine._load` | 暂停后请求快照，再用正常引擎重查 | 暂停时报 paused，恢复正常引擎可读 |
| `lingshu.kernel.parts.Engine.snapshot` | 在第三批时刻建立快照 | 当前目标进入可见集合，旧版不在当前集合 |
| `lingshu.kernel.parts.Engine.validate` | 运行查询中途撤回和交付前撤回两项用例 | 旧快照不能交付，重查按新的可读集合返回 |
| `lingshu.kernel.parts.Engine.focus` | 示例无临时对象，另跑对象范围和优先级用例 | 普通查询沿用原视图，明确对象的例外没有覆盖其他对象 |
| `lingshu.kernel.parts.Engine.in_view` | 查新目标，另把一个视图的筛选集用于另一视图 | 新目标唯一命中，跨视图使用报 selection |
| `lingshu.kernel.parts._propose` | 运行内核的越界提名用例 | 读取器提出池外编号时返回 invalid，无可用原件 |
| `lingshu.kernel.parts._hit` | 核对命中材料的可用状态，并检查筛选范围外存在反证的情形 | 本例正确命中新目标，反证样本仍列为待核，不能凭热度改判 |
| `lingshu.kernel.parts._select` | 同一目标分别按正文长度和少一个字节检索 | 刚好够时命中，少一个字节时报 budget 且不交付正文 |

## 四　哪些结论仍有可读依据

[打开本节源码](../lingshu/kernel/proof.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.kernel.proof.closure` | 运行有根与无根循环用例，再查共享漏查原件的九条记录 | 无根环未自证，正常路径能回溯到四个起点 |
| `lingshu.kernel.proof._disputes` | 运行跨部件反证和同一原件多次导入用例 | 停用一侧没有恢复旧结论，等价副本仍被要求复核 |
| `lingshu.kernel.proof.View.__init__` | 运行反证并存及部件停用用例 | 原来的正向推导仍可回查，争议项不能据此直接使用 |
| `lingshu.kernel.proof.View._eligible` | 将一份必需原件归档后查可读范围 | 归档原件不能交付，相关结论还需重算路径 |
| `lingshu.kernel.proof.View._events` | 在另一事项放置同名目标 | 本事项可读名单中没有 other |
| `lingshu.kernel.proof.View._retrievable` | 对比归档前后，并跑替代路径用例 | 只有一套原件时失去可读性，另有可用路径时可以改走另一套 |
| `lingshu.kernel.proof.View.conditional_subjects` | 在未指定对象时查找“下一步”并核对限定事项 | 返回当前事项的新目标，未借用另一事项的同名记录 |
| `lingshu.kernel.proof.View.readable` | 核对每个直接依赖编号，另跑跨事项缺口用例 | 九项依据关系全部吻合，缺少本事项原件时不会借用其他事项 |
| `lingshu.kernel.proof.View.direct_sources` | 用一个目标、一份原件及该原件的重复编号计数 | 派生目标不增加来源，重复来源只保留一次 |

## 五　怎样按原题寻找候选

[词面判据与读取器](../lingshu/plugins/matching.py) · [装配入口](../lingshu/plugins/search.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.plugins.matching.clean` | 给全角大写字母前后和中间加多处空格 | 结果为小写 a b，中间只保留一个空格 |
| `lingshu.plugins.matching.tokens` | 分解“工坊交接” | 得到工坊、坊交、交接三个片段 |
| `lingshu.plugins.matching.names_of` | 为文档指定一个标签和一个对象 | 依次得到标题、事项、标签、对象四项 |
| `lingshu.plugins.matching.lexical` | 给相同时间的两项分别设置题名全中和仅正文含词 | 完整题名的得分更高，两项都保留原编号 |
| `lingshu.plugins.matching.Shelf.rank` | 调用内置图书馆读取器检索下一步 | 得到 new 的匹配提议，未加入同名的另一事项记录 |
| `lingshu.plugins.search.builtins` | 传入 exact 与未定义的模式名 | 前者产生三个读取器，后者报 match_mode |
| `lingshu.plugins.search.builtins.score` | 用 exact 查普通标题及两条相反的饮食描述 | 普通结果保留，方向不一致的描述只能作为待核候选 |

## 六　怎样确认文件仍属同一份历史

[打开本节源码](../lingshu/adapters/journal.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.adapters.journal.workspace_notice` | 运行 test_trial_safeguards 的本机目录用例，重新打开临时资料库并读取工作台状态 | Windows 返回共享及同步提示，练习库无提示，查询仍交付九份原文 |
| `lingshu.adapters.durability.ExclusiveFileLock.__exit__` | 退出后重新打开同一账本 | 后续读取完成 |
| `lingshu.adapters.durability.ExclusiveFileLock.__enter__` | 受锁读取并核对当前版本 | 读到预期九份材料 |
| `lingshu.adapters.durability.ExclusiveFileLock.__init__` | 构造文件库 | 初始深度为零 |
| `lingshu.adapters.durability._open_local` | 通过工作台读取取得锁 | 可用文件描述符进入系统加锁 |
| `lingshu.adapters.durability.check_local_file` | 打开和再次读取账本 | 单链接文件通过 |
| `lingshu.adapters.durability.check_directory` | 核对已建临时目录 | 实际目录可用 |
| `lingshu.adapters.durability._thread_lock_for` | 同进程重复打开 | 同一路径复用互斥对象 |
| `lingshu.adapters.journal.check_layout` | 检查新旧目录互斥 | 旧目录拒绝初始化，新账本读入成功 |
| `lingshu.adapters.journal._marker` | 重开和交付前重读发布清单，对照首次保存的检查点 | 三次提交连续，错误检查点被拒绝 |
| `lingshu.adapters.journal._decode` | 运行等长改写并恢复修改时间的存储用例 | 仍能检出文件变化，损坏内容未被当作旧快照 |
| `lingshu.adapters.journal.FileStore.__init__` | 用首批摘要重新打开第三批库，再传入错误的项目范围 | 正确范围能读到新版，错误项目报 scope |
| `lingshu.adapters.journal.FileStore._read` | 以错误锚点重开，并运行回退到撤回前备份的用例 | 均拒绝改接无法延续的版本 |
| `lingshu.adapters.journal.FileStore.published_head` | 以首批摘要重开，后续替换旧清单 | 只接受能延续已固定版本的批次 |
| `lingshu.adapters.journal.FileStore._capacity` | 按默认容量重开九件样本，另以过小上限打开个人试验库 | 默认重开成功，过小上限报 journal_limit |
| `lingshu.adapters.journal.FileStore.read` | 检查合并查询的文件端口读取次数，并注入交付前变更 | 稳定批次两次读取，变更批次要求重查 |

### Markdown 原件与 SQLite 提交目录

当前工程版的同一道查询还要经过下列 18 个函数。使用上方第一条命令核对实际调用名，用 `python -B -m unittest discover -s tests -p "test_markdown*.py"` 核对文件、迁移与拒绝路径。源代码见[提交目录](../lingshu/adapters/journal_documents.py)和[原件读写](../lingshu/adapters/originals.py)。

| 函数 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.adapters.journal_documents.restore` | 从三批清单恢复并逐字回放旧格式 | 新目标能找到，重组的个人账本与迁移前字节一致 |
| `lingshu.adapters.journal_documents._refs` | 在完整输入、首读额度不足两种情况下重开 | 全额能读，超额在取原文前报告 input_budget |
| `lingshu.adapters.journal_documents._marker` | 改掉清单字段，追加空格后再查 | 不接受不规范的清单 |
| `lingshu.adapters.journal_documents._manifest` | 用另一项目范围读同一份清单 | 目录阶段即拒绝，未交付条目 |
| `lingshu.adapters.journal_documents._database` | 用同一工作台、错误范围及缺失目录表分别重开 | 同范围读回，异范围或缺表停止 |
| `lingshu.adapters.journal_documents._entry` | 把 SQLite 的元数据换成等长空字节 | 已打开的工作台也拒绝交付 |
| `lingshu.adapters.journal_documents._load_batch` | 交错保存中文、换行、表情和空格后重开 | 正文原样恢复，文件头没有混入原话 |
| `lingshu.adapters.journal_documents._pieces` | 同时写日记、来源原话、订正和撤回原话 | 生成四份可核对的文件，撤回状态保留 |
| `lingshu.adapters.journal_documents._warm` | 缓存命中后分别改文件和元数据 | 两类错误均被检出，未复用损坏的快照 |
| `lingshu.adapters.journal_text._row` | 缺少检索表时重开旧版目录 | 回到原件核对，读操作不建表 |
| `lingshu.adapters.journal_text.directory` | 以同一范围重开完整三批索引 | 只给出待核目录，未把目录数量当作已核准条数 |
| `lingshu.adapters.journal_text.fields` | 改动检索列并同步改变列校验值 | 提交链比对仍失败，交付前改用原件复算 |
| `lingshu.adapters.originals.ReadTree.__init__` | 用同一资料库建立不同读会话 | 每次从当前目录重新检查 |
| `lingshu.adapters.originals.ReadTree.locate` | 用已登记的分类和摘要查找原件 | 从对应分类与两位分片取得本次文件 |
| `lingshu.adapters.originals.ReadTree.finish` | 同一批次复用目录，再把受检目录换成同名副本 | 正常目录可交付，目录身份改变则中止 |
| `lingshu.adapters.originals._validate` | 给出上级目录、非法摘要和错误长度 | 均拒绝定位 |
| `lingshu.adapters.originals._private` | 增加硬链接，Linux 另加组读权限和链接目录 | 对应路径被拒绝，未返回正文 |
| `lingshu.adapters.originals.verify_content` | 从原件读取和分层核验两条路径提交等长改写的字节 | 摘要不符即拒绝，正常正文逐字匹配 |
| `lingshu.adapters.originals._read_bytes` | 正文等长替换后恢复原修改时间 | 摘要不符，即使时间与长度相同仍拒绝 |
| `lingshu.adapters.originals.check_address` | 仅有检索列时先检查原件地址 | 合法地址仍须读取原件，目录和摘要格式错误时停止 |
| `lingshu.adapters.originals.recheck` | 重复查询后更换一份 Markdown | 不能以清单相同为由跳过复读 |
| `lingshu.adapters.originals._verify_group` | 同批核对多份原件，改动其中一份 | 本轮交付整体停止，恢复后九份依据仍完整 |

## 七　交付原件时要带哪些信息

[打开本节源码](../lingshu/plugins/context.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.plugins.context.line` | 逐项比较九条原文、来源、直接依据，核对目标批次 | 全部字段符合预期，目标来自第三批 |

## 八　偏好方向不同时如何处理

[打开本节源码](../lingshu/plugins/preference.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.plugins.preference.assess` | 用普通题名和两条方向不同的含糖说明对照 | 普通题名结果不变，方向不符的一项被降为候选 |

## 九　连续匹配的边界在哪里

[打开本节源码](../lingshu/plugins/term_search.py)

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `lingshu.plugins.term_search.literal` | 同一份文档依次检索完整标题与缺中间字的简称 | 完整标题命中，非连续简称不命中 |

## 十　复跑程序怎样验证自己

| 完整函数名 | 验证方式 | 运行表现 |
|---|---|---|
| `scripts.verify_codex_path.boundaries` | 对照合法与非法值、重复字段和日期时区 | 各拒绝码符合预期，键顺序不改变摘要 |
| `scripts.verify_codex_path.seed` | 在临时目录分三批写入，再用初始批次的摘要重新开启 | 生成第三批新版，拒绝空正文和自引用 |
| `scripts.verify_codex_path.readers` | 另测暂停、同名部件、视图错用、偏好方向、精确预算和归档 | 越界查询被拒，归档后正向推导仍在，本次查询无法取齐依据 |
| `scripts.verify_codex_path.measure` | 逐条核对预置图和完整包，少一字节重试 | 九条齐全，少一字节时拒绝整组，错误锚点不能重开 |
| `scripts.verify_codex_path.measure.observe` | 记录函数限定名，与另一次本机研发库的查询名单比较 | 原复核的 70 个名称一致，本轮另经过资料库权限提示，未记录函数参数 |
| `scripts.verify_codex_path.check_cards` | 对照实测函数名、文档行、四项注释，另用缺行和缺项副本做反例 | 正常样本通过，缺行与缺项均被拒绝 |
