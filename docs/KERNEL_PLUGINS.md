# 灵枢本地内核与插件接口

[记忆全景](<MEMORY_ATLAS.md>) · [先看操作教程](<MEMORY_STUDIO.md>) · [记忆演化接口](MEMORY_EVOLUTION_API.md) · [联系人关系网接口](CONTACT_NETWORK_API.md) · [人物经历树接口](PERSON_LIFE_API.md) · [功能对照](<STUDIO_COVERAGE.md>) · [验证记录](<STUDIO_EVIDENCE.md>)

## 从手册调用内置技能

`lingshu1 skill find "累计和新增怎么算"` 从专用内存图书馆查阅方法。`skill show evidence-v1` 提供原件、论证路线、清单和示例。`skill run` 处理明确提供的材料，个人工作台可通过 `work` 的 `run_skill` 动作从当前快照读取日记。只有内置代码能够执行，持有人的技能清单仍是数据。[用法和边界](EVIDENCE_SKILL.md)

## 查证原话与自然对话

宿主把同一版本的可读历史交给 `Conversation.extend` 一次。[查证与问候示例](CHAT_RECALL.md) 演示怎样从同一个窗口走三条路。

| 宿主意图 | 入口 | 交付边界 |
| --- | --- | --- |
| 用户明确要查记录，尚未选材 | `lookup(binding, question, now=...)` | 核对日期线索或按词项检索整轮，带有去重后的来源轮号 |
| 正在聊天，每轮自动找线索 | `review(binding, question, now=..., recent=...)` | 分开原话、待核候选、相反说法和日期，临时现场结束后回退 |
| 宿主已有检索器，只需日期线索 | `review(binding, question, now=..., dates_only=True)` | 不接收现场，叫停时不得自动切换入口 |

三者共用字符上限与返回状态。交付前仍由宿主核对权限、修订、冲突、缺失证据和是否允许外发。

宿主已掌握用户原轮与日记版本的对应关系时，用 [review_diary](../lingshu/plugins/diary_recall.py) 在同一快照中核验后调用自然对话入口，结果附上实际使用的版本。独立的 [TurnSession](ACTIVATION.md) 继续管理工作、日程和资料题名的提示与冷却。两个入口不会彼此授予读权限。

## 显式追问的可选核对提示

宿主已选好可向当前读者展示的同一段对话时，可以用 [answer_review.prepare](../lingshu/plugins/answer_review.py) 把原文和核对提示分开。提示会提醒回答者检查对象、事件日、数量、更正和未知信息。此插件独立调用，工作台和主动提醒默认路径保持原样。[验证记录与限制](STUDIO_EVIDENCE.md)

```python
from datetime import datetime
from lingshu.plugins.answer_review import Turn, prepare

history = (
    Turn(5, "2026-01-07T11:00:00+08:00", "展览预算改成45元。"),
    Turn(2, "2026-01-05T09:30:00+08:00", "展览预算38元。"),
)
packet = prepare("展览预算原来多少？", history,
                 now=datetime.fromisoformat("2026-01-08T00:00:00Z"),
                 max_chars=600)
if packet.status == "ready":
    slot = packet.evidence + packet.guidance
```

历史 `ranked` 按相关性给至多 20 轮，近期 `recent` 按时间正序给至多 6 轮，二者不重叠。轮号为原会话的正整数。每轮需要带时区的时间、用户原话，可附助手原话。原文按时间展示。从排名靠前的历史和最近原话中合计查看前 8 轮，按问题双字重合及数字、变更线索挑至多 3 句，每轮至多一句。提示中的片段可能缺少上下文，须回看对应原轮。

`max_chars` 是为这两段预留的字符总数，范围 0 至 3200。无材料返回 `empty`，空间不足返回 `budget`，均不含正文。缺时区、未来发言、空问题、重复或错序轮号、保留的结构标记等非法输入抛出 `ValueError`。宿主仍须按实际消息计量词元。仅限读者获准看到原轮编号的场景，模型可能在回答中复述编号。不要把原文或含引文的提示提升为系统指令。

插件无法识别授权、版本、撤回或同名人物。宿主先限定同一读者、会话和双时间可见范围，交付前重验，变化时丢弃整包。仅供明确追问时试用，不代替来源验证、自动触发或执行授权。

## 一　由什么负责哪件事

[来源笔记与续接接口](MEMORY_NOTEBOOK.md)将原文位置、个人批注和阅读进度分开。由 [笔记插件](../lingshu/plugins/notebook.py) 按当前视图重建卡片，[写入接口](../lingshu/plugins/notebook_actions.py) 核对逐字引文，[续接单](../lingshu/plugins/resume.py) 按 UTF-8 字节预算生成。内核把图书馆的摘录和书签视为个人操作记录，不让它们参与证明。

[目录插件与调用例子](MEMORY_CATALOG.md)说明怎样在同一个视图中使用 `Catalog.select` 与 `Engine.in_view(within=...)`。直接浏览只返回编号和目录信息，选择范围不改变事实的证据状态。

设想有人请你在交班时只带一张纸。日记负责拿出这次的观察，图书馆负责找方法，联系人负责查尚未办完的承诺。每个部件都能单独打开。内核负责核对原件、处理反证和计算还放得下多少材料。应用决定这次必须有谁的记录。只有宿主知道谁正在使用它、实际交给谁和是否获准交付。

```mermaid
flowchart TD
  A[本人操作或宿主调用] --> B[命令行或本地会话]
  B --> C{项目、持有人、暂停状态}
  C -->|通过| D[内核按两个时间恢复当前版本]
  C -->|不符| X[停止]
  D <--> E[本机账本或内存适配器]
  D --> F{逐路核对证据}
  F --> G[只给选中插件提供候选]
  G --> H[日记]
  G --> I[图书馆]
  G --> J[联系人]
  H --> K{内核复查编号、版本和预算}
  I --> K
  J --> K
  K --> L[本人查看原话、影响、方法和缺口]
  K -->|版本已变| X
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style D fill:#d5f5e4
  style E fill:#dbeafe
  style F fill:#fff0be
  style G fill:#d5f5e4
  style K fill:#fff0be
  style L fill:#ece6ff
  style X fill:#ffe3dd
```

| 位置 | 负责 | 刻意留给调用方 |
|---|---|---|
| [内核值对象](../lingshu/kernel/model.py) | 校验范围、版本、来源、费用、试验和时间 | 来源真假、当时能否观测 |
| [账本](../lingshu/kernel/ledger.py) | 原子批次、重试、历史回放、两份历史的前缀核对 | 主机时钟、介质、备份选择 |
| [论证](../lingshu/kernel/proof.py) | 有根推导、反证、可取用路径、移除影响 | 发现真实世界中漏记的条件 |
| [部件接口](../lingshu/kernel/parts.py) | 注册、过滤、排序复核、嵌套读取和用量 | 检索算法、任务要求 |
| [适配器](../lingshu/adapters/journal.py) | 内存和可信本机目录两种存储 | 身份认证、保密、跨主机一致性 |
| [插件](../lingshu/plugins/) | 三类材料、检索、印象、技能、交接、上下文 | 外部动作、提醒服务和模型推理 |
| [演化请求](../lingshu/workflow.py) | 识别变化、补证、分层调阅、知识、技能、关注和待复核列表 | 判断原文是否蕴含结论、核实来源真实性与批准外部操作 |
| [工作台](../lingshu/studio/session.py) | 把本人操作翻译成内核请求和有界预览 | 是否采纳、是否向他人转述 |
| [命令行](../lingshu/__main__.py) | 结构化输入输出，便于本地脚本使用 | 保护输出和脚本日志 |

`lingshu.kernel` 不导入具体读者、工作台和存储实现。嵌套读取复用 [framework.review_bundle](../framework/review_bundle.py) 的纯逻辑。文件适配器复用旧运行时的本地文件操作。两个格式各自管理自己的账本，不对旧影子库做双写。工作台依赖的静态页面随包分发。

## 二　在空白环境接入第四个部件

下面的例子只使用内存。给实验室放一张读数卡，再替换排序器，最后移除部件。代码能在仓库根目录或安装包中直接运行。

```python
from dataclasses import replace
from datetime import datetime, timezone

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import (
    Change, Engine, Horizon, Match, Note, Query, Registry, Scope,
)
from lingshu.plugins.search import Shelf

scope = Scope("project-a", "owner-a")
store = MemoryStore(scope)
reader = Shelf("lab", "实验室", ("reading",), kind_labels=(("reading", "读数"),))
registry = Registry((reader,))
engine = Engine(store, scope, registry)
now = datetime(2026, 1, 2, tzinfo=timezone.utc)
note = Note(
    "r1", "lab", "reading", "收件箱", "原件可以重新读回",
    "交接", now, "observation-1", origin="observed",
)
ops = (Change("add", note=note),)
base = store.read().head
receipt = engine.submit(ops, expected=base, token="once", known=now)
assert engine.submit(ops, expected=base, token="once", known=now).duplicate
assert store.read().lookup("once")["head"] == receipt.digest
when = Horizon(now, now)
assert engine.search("lab", Query("交接"), when).status == "found"

def by_event(phrase, candidates, at):
    return tuple(Match(d.id, 1) for d in candidates if d.event == phrase)

custom = registry.replace(replace(reader, scorer=by_event))
other = Engine(store, scope, custom)
assert other.search("lab", Query("收件箱"), when).status == "unknown"
empty = Engine(store, scope, custom.subset(()))
assert empty.search("lab", Query("交接"), when).status == "unavailable"
```

需要在网页里使用时，给 `lingshu.studio.session.Session(store, registry=custom)` 传同一份注册表，再传到 `lingshu.studio.server.serve`。自定义类别可以使用普通记录表单。专用表单、关系类型或业务流程仍需单独实现。`builtins()` 返回三件套。只用一个部件时可以直接导入 `plugins.diary.DIARY`、`plugins.library.LIBRARY` 或 `plugins.contacts.CONTACTS`，再显式注册。

| 接口 | 输入及保证 | 如何处理失败 |
|---|---|---|
| `Reader` 第 1 版 | `api=1, part, label, kinds`，可选 `kind_labels` 与独立的争议排序函数 `review_rank`。`rank(phrase, candidates, at)` 接收本部件允许查看的不可变文档元组，返回 `tuple[Match, ...]` | 编号必须在候选池内且唯一，分数须为有效范围内的有限非负数。插件出错或给出非法建议，整次返回 `invalid` |
| `Registry` | 最多 32 个部件，按编号显式替换或取子集 | 重名、未知编号、重复类别或标签错误均拒绝 |
| `Engine.search` | `Query(phrase, limit, max_bytes)` 加 `Horizon(valid_at, known_by, subject=None)`，字节按 UTF-8 正文计。仅供本人查阅时可开 `inspect`，看历史还要开 `history` | `paused / unavailable / budget / invalid / unknown / review / partial / found` 分开处理。仅 `partial / found` 含命中。复核材料可能另计字节 |
| `Engine.bundle` | `Plan(nodes, slots)`，`Slot` 指定部件、类别、允许来源和是否同一事项。整棵树共用费用，单叶至多取一条 | 对照树上每组结果和实际访问记录。看不到需要的部件，不能凭空补齐 |
| `Store` | 明确 `scope`，`read()` 返回经核对的 `Ledger`，`write(changes, expected=…, token=…, known=…)` 在同一临界区校验并提交 | 未知提交先按原标记查回执。不同操作占用同一标记、旧头上的新写入或回放不一致时停止 |

**检索交付。** [四次检索图解](STUDIO_RECALL.md)给出了从候选到可用原件的示例。普通排序器只拿可读材料。部件可单独注册与 `rank` 同签名的 `review_rank`，仅在普通检索中核对当前部件的争议池。两边不能互报编号。任务槽始终排除争议。本人显式 `inspect=True` 可以查阅范围内的待核记录，列表中的 `use` 必须逐条检查。

使用可选的 `hybrid(semantic, base=...)` 时，基础排序已有的 `candidate_only` 限制随编号保留。两侧只能提交本池编号且各自不得重复。仅由语义侧提出的本池编号仍按普通提议处理，后续核验由内核执行。若希望使用内置偏好判断，应将相应读取器的 `rank` 作为基础排序传入，默认的 `lexical` 只做词面评分。见[独立装载与排序实测](DEPENDENCY_LAYERS.md)。

| 返回字段 | 调用方应该怎么做 |
|---|---|
| `hits`、`reviews` | 普通检索的可用材料和待核组分开传递。`review` 表示当前没有可用结果但需要核对。`partial` 也可能伴有复核组。两处正文共用同一份条数与字节预算 |
| `matched`、`weak`、`duplicates`、`omitted` | 候选包含同组补入的条目。弱匹配由 `Match(candidate_only=True)` 标明。同源完全重复的可用原件合并显示。超出预算或跨部件无法成组的可见材料计入未交付数。本人查阅时弱候选仍可出现，几个计数不能直接相加 |
| `disputes`、`review_limited` | 本部件遇到的争议组数，以及是否因范围或预算受限。不能用缺席的一方推导无争议 |
| `evidence_count` | 只统计本次交付的、可读的直接来源编号。同一编号跨部件时由工作台再去重，不能把部件计数直接相加。派生条目需要另行回读原件 |

插件是本机可信程序，注册机制没有进程隔离。不得把不可信插件放进程序。`hybrid` 允许宿主提供第二个排序函数。传给它的材料可能含原文，宿主必须先取得相应授权。内置实现不联网取模型。

## 三　怎样记录一次改变

```mermaid
flowchart TD
  A[宿主提供操作标记、旧版本摘要和整批修改] --> B{操作标记见过吗}
  B -->|相同请求| C[返回原回执]
  B -->|不同请求| D[拒绝冲突]
  B -->|新标记| E{仍是同一版吗}
  E -->|是| F[检查来源、引用、时间与整批约束]
  E -->|否| D
  F --> G[在锁内替换账本]
  G --> H[交回新版本摘要]
  style A fill:#dbeafe
  style B fill:#fff0be
  style C fill:#ece6ff
  style D fill:#ffe3dd
  style E fill:#fff0be
  style F fill:#d5f5e4
  style G fill:#d5f5e4
  style H fill:#ece6ff
```

`Note.id` 标识一个确切版本。约定的下个版本使用新编号，旧证据不会自动改指它。`source` 是原始来源编号，试验的分组和版本绑定来源。时间要带时区。`occurred` 是该条开始生效的时间，`known` 是宿主登记时间。`until` 从该时刻起失效。`due` 是约定的期限，到期仍要查责任。`paths` 中每一组内同时满足，组间可替代，`against` 标明反对哪几个版本。

| 操作 | 目标 | 结果 |
|---|---|---|
| `add` | 新条目 | 保留原文、事项、来源与时间 |
| `correct` | 旧编号和新条目 | 更正以前就写错的内容，沿用原生效时刻 |
| `change` | 旧编号和新条目 | 从新生效时刻采用新说法，过期也不恢复旧版 |
| `override` | 默认偏好编号、带截止时刻的新偏好和可选的 `subject` | 同一事项、直接陈述。对象可省略，起点生效，终点重查原版。例外不能再套例外 |
| `close` | 正在履行的承诺 | 结案，已排定的后续版本也不再接手 |
| `archive / restore` | 指定编号 | 改变日常呈现，保留论证。未结责任受保护 |
| `withdraw` | 指定编号 | 当前撤回优先，不允许历史查询重新取出。其他版本、独立转述以及磁盘上的旧字节仍需另管 |

读者可按 [值对象](../lingshu/kernel/model.py) 的同名字段构造 JSON。`submit` 从标准输入读取 `Change` 数组。例如先运行 `status` 取得摘要，再把下列内容传给 `python -m lingshu submit --workspace ../my-notes --expected 上次摘要 --token add-001`。输出和命令历史由本机使用者保护。

```json
[{"op":"add","note":{"id":"r1","part":"diary","kind":"event","title":"收到原件","body":"重新读回后内容一致。","event":"周报交接","occurred":"2026-01-02T14:30:00+08:00","source":"receipt-1","origin":"observed"}}]
```

```bash
python -m lingshu lookup --workspace ../my-notes --token add-001
python -m lingshu find --workspace ../my-notes --part diary --match exact 周报交接
python -m lingshu context --workspace ../my-notes --event 周报交接 --require r1 --bytes 4096
```

`FileStore` 在 `journal.lock` 下把新增正文写入[独立 Markdown](MARKDOWN_ORIGINALS.md)，向 `journal.sqlite3` 追加提交索引，再原子替换 `journal.json` 发布清单。还原的规范账本上限仍为 32 MiB。读取时核对原件、规范字节、范围、提交次序和摘要链。进程内记住见过的头，跨次启动可指定在别处妥善保存的 `--checkpoint`。没有外部可信记录时，仅靠文件自身无法识别整份回退或重新计算的整条历史。`compare` 给出相同、较旧、延伸或分叉，以及双方单独提交、重名操作标记和撤回差异的数量。两次读取之间仍可能有变更。请在资料库停写时核对备份，保持两份原件独立。

### 迟到的重试怎样找到原回执

持有人在周一摘录一条消息，回执丢失。周二又做了一次编目，周三重试周一的摘录。若用周三的时间重做摘录，时间和编目都可能已经不同。内核的 [Engine.submit_edit](../lingshu/kernel/parts.py) 用原令牌找周一的登记时刻和提交前的账本。预期版本必须与那一刻相同，仍按当前启用的部件构造变更。存储端再比对整批内容，只有相同操作才能取得原回执。

编目、来源笔记、核对单、经历、经历示例、事件关系、日程和工作树共用这一步。变更构造函数属于受信的本机持有人代码，可以接触重建所需的旧账本。不能让外部请求提供构造函数，不能交付重建时看到的历史正文。回执只表示当时的提交结果。当前能否读取要重新查证，后来的撤回仍然有效。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_owner_edits.py`。用内存账本分别核对重试、撤回、部件停用、暂停、错误令牌、旧版本和交错提交。各插件的动作和字段仍在原入口验证。

**运行表现**　Windows、Python 3.12.10 上四项内核测试通过。八个入口的合成提交对照中，594 次变更的内容、回执版本、重复标记或错误类型与拆分前一致。已匹配令牌后更换内容仍报冲突。构造期间另一次写入先完成，原请求因版本过期停止。

### 存储回执怎样复查

工作台 `FileStore` 通过同目录文件替换保存账本。旧影子库的审计使用 [`append_line_durable`](../lingshu/adapters/durability.py) 追加行，两者共用本机锁。写入者持锁时，系统一次只写入部分字节就继续写剩余内容。没有写入进展时必须停止并报告异常。部分字节可能已经到达磁盘，先核对历史，不能把失败解释成未写入。旧库的 [`PayloadFreeAuditLog.append`](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/audit.py#L109) 逐行复核历史并查重。发现相同交易还要继续核对后面的记录，历史完整且本次字段符合读回约定，才能复用回执或追加。只保留当前行、状态和首个匹配，仍需扫描全文件，单行本身的大小也会影响内存消耗。进程内的路径索引只保留有实例持有的锁，磁盘上的锁文件仍然保留。

**验证方式**　从源码根目录运行 `python -X utf8 -B -m unittest discover -s tests -p test_storage_contract.py`。以临时账本验证短写、无进展、重复提交、无效字段、锁回收和 `View.lost`。另运行 `python -X utf8 -B -m unittest discover -s tests -p test_lingshu_kernel.py` 核对 `Ledger.append`、`Engine.submit`、`search` 和 `bundle` 的版本、条件与预算边界。

**运行表现**　Windows、Python 3.12.10 上，五项存储契约测试通过。短写后的审计回读完整，重试仍为一条。原回执之后遇到截断行，重试会报告历史不完整。无写入进展会报错，错误字段不会新增记录。12 个线程在临时目录交替使用两个入口，768 条记录完整，临界区同时进入者最多一人。另在 128 张合成依赖图上将局部失效计算与全量重算对照，分别按可用和可读状态核对 22,496 组移除集合，结果一致。不涉及真实掉电、多机互斥或生产认证。

## 四　把“有根据”和“这次能用”分开

```mermaid
flowchart TD
  A[当时可见的记录] --> B[从原始依据出发向前推]
  A --> C[另列有效反证]
  B --> D{每条路径有哪些缺口}
  C --> D
  D --> E[保留推导以及受挑战的原因]
  E --> F{有一套完整且可用的依据吗}
  F -->|有| G[作为本机候选]
  F -->|无| H[待查、待复核或明确冲突]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#d5f5e4
  style D fill:#fff0be
  style E fill:#d5f5e4
  style F fill:#fff0be
  style G fill:#ece6ff
  style H fill:#ffe3dd
```

1. `project` 先按 `known_by` 筛出已知记录，再按 `valid_at` 选择已生效版本。撤回与归档按现行要求处理。过期、新版本生效、责任结案都有独立状态。
2. `closure` 从没有前置条件的观察或本人陈述出发，按路径统计尚未满足的条件数。一个编号最多入结果一次，相互引用的空环不会自证。`positive` 表示有正向依据。
3. 对完整且有依据的实测或自述另算反证，包括临时停用部件中已知的反证。在保守策略下，反证之间的争议也要留下复核机会。`belief` 区分 `supported / refuted / conflict / unknown`。原依据撤销、出现反证、生效范围改变三者的历史不同。
4. 排除不完整、受反证挑战、猜想、推断、转述或想象后重算 `ready`。`use` 还可能是 `incomplete / review / missing`。每条路线同时记录缺失与受挑战的前提。保留第一次有根推导作为可复核的直接依据，避免后来选中循环路径。
5. `View.lost` 从被移除的可用条目沿反向引用扩展，只在受影响区域重算。`Review.segment` 固定目标问题和反证，另列目标卡本身的丢失。模拟不会写入。登记不全时须设 `complete=False`。仅凭图上没有边无法发现所有漏记的关系。

| 要问的问题 | 可执行接口 | 结果边界 |
|---|---|---|
| 一句话、一个事项、一天值得怎样回顾 | [Review](../lingshu/plugins/importance.py) 的 `segment / event / day` | 逐句看印象，整组算移除。机会 ×（重建分钟 − 复核分钟）按失去依据的不同目标各计一次，再减本组维护分钟。首次取得成本另列，未知项不作零损失承诺 |
| 这组经验能提炼什么 | [learn](../lingshu/plugins/learning.py) 和 `Skill.inspect` | 每次 1 到 8 个布尔条件。只比较非空正条件合取。选择唯一最短的相容组合，同时展示全部幸存数。留出核验不能参与选择，跨任务结果单列 |
| 哪次观察最能分开剩余解释 | `Skill.probe` | 枚举可能输入，使两种预测结果中人数较多的一边尽量小。实验可行性、费用和噪声仍由人评估。冲突时可查看 `split_results` |
| 怎么交接 | [handover](../lingshu/plugins/handover.py) | 方法、同一事项的直接观察、本人明确且仍未结案的责任。`signed=True` 把最后一项改为必需 |
| 能带入下一轮吗 | [prepare / confirm](../lingshu/plugins/context.py) | 只限本人同一事项和确切版本。已在场、建议补充、被排除、装不下、实际使用分别报告。`used=None` 表示没有使用证据 |

## 五　在有限上下文里复用

下面接续第二节同一解释器中的 `other`、`scope` 和 `now`。传进来的 `present` 只包括目标会话专用记忆区的全部原始行。使用者需要明确授权，宿主不能把模型的转述冒充原始行。

```python
from lingshu.plugins.context import Request, prepare, confirm

req = Request(scope, "交接", ("r1",), max_bytes=2048)
draft = prepare(other, req, now=now)
assert draft.status == "ready" and draft.added == ("r1",)
payload = confirm(other, req, draft, now=now)
assert payload and "原件可以重新读回" in payload
again = prepare(other, req, now=now, present=payload)
assert again.present == ("r1",) and again.append == ""
assert prepare(other, req, now=now, present=payload[:-1]).status == "rebuild"
```

```mermaid
flowchart TD
  A[实际在场的原始行] --> B{每行都能对应当前材料吗}
  B -->|不能| C[重建]
  B -->|能| D[整组核算必需项]
  D --> E{完整装得下吗}
  E -->|否| F[不生成残片]
  E -->|是| G[逐一尝试可选项]
  G --> H[交付前重算]
  H --> I{请求、证据和预算读数相同吗}
  I -->|是| J[只返回需要补充的行]
  I -->|否| C
  style A fill:#dbeafe
  style B fill:#fff0be
  style C fill:#ffe3dd
  style D fill:#d5f5e4
  style E fill:#fff0be
  style F fill:#ffe3dd
  style G fill:#d5f5e4
  style H fill:#d5f5e4
  style I fill:#fff0be
  style J fill:#ece6ff
```

`prepare` 对暂停、无法计费、必需项缺失、装不下和旧行分别返回 `paused / meter_unavailable / blocked / budget / rebuild`。仅 `ready` 和 `partial` 能进入 `confirm`。确认返回 `None` 时放弃旧预览，返回空字符串时已有材料足够。程序从不自动交付。若另设 `max_tokens`，两步都需提供同一个受信的 `count_tokens(text)`，它要对包含在场材料的完整候选文本重新计数。可选项按请求顺序贪心尝试，过长项会让位给后续较短项。

**交接的范围**　`View.readable(event)` 先保留全局的反证与撤回限制，再用同一事项中未归档的原件重新推导。`Slot.same_event` 在排序前按这个范围筛选，`context.prepare` 在出具材料时再核对。`basis` 给出一套可在本事项内追溯的直接依据编号，未单独申请的依据不会附带正文。引用换路时，携带旧编号的在场行需要重建。若需要一套能逐条读完的原件，使用下一节的阅读清单。

**使用边界**　工作台服务仅监听本机回环地址。网页、命令行及插件都面向同一位本机持有人。浏览器会取得启用部件的列表元数据，正文按详情或工作流按需读取。正文、来源编号、备注和标题都可能敏感。主机用户隔离、加密、外发授权、实际操作执行和事后核验必须另行提供。不要用本例处理不受信的多人访问。

## 六　把多个问题放在一起，在预算内找齐原件

[阅读清单插件](../lingshu/plugins/reading.py)接收已经明确的目标，回答“至少需要把哪些版本的原文拿到手，才能沿一套完整路径核验这些目标”。多个目标可以共享一条依据。对前文的交接读数，可在写入它的同一解释器内接着运行。

```python
from lingshu.plugins import reading

wanted = reading.Request(("r1",), max_items=1, max_bytes=256, max_states=10)
shortlist = reading.plan(other, wanted, when)
assert shortlist.status == "ready" and shortlist.ids == ("r1",)
texts = reading.read(other, wanted, shortlist, when)
assert texts[0].body == note.body
```

命令行可在第三节的示例库中试算。只输出顺序、费用、依据编号和状态。

```bash
python -X utf8 -B -m lingshu reading --workspace ../my-notes --items 3 --bytes 4096 --states 2048 r1
```

**问题定义**　从未归档、可用且在当前范围内的条目中，找一个包含所有目标的集合。能按顺序读完它，每条要么是直接依据，要么至少有一组前提已在前面。每个目标的正文也要读。满足条数和正文字节上限后，优先选 UTF-8 正文字节总和最小的集合，同费用下选条数最少的集合。一个版本出现多次只收费一次。字节数不能等同于人的理解时间。

**为什么不能逐个选最便宜的路线**　两个目标各有一份 4 字节的专用凭据，也能共用一份 6 字节的凭据。各自选最便宜的要花 8 字节。合起来只需 6 字节。若再算两个各 1 字节的目标，3 条、8 字节的上限只允许后一种做法。

```mermaid
flowchart TD
  A[所有目标的确切编号] --> B[排除失效、归档、受挑战和无根循环]
  B --> C[估计还需的最少字节和条数]
  C --> D{是否耗尽搜索额度}
  D -->|是| E[保留未知]
  D -->|否| F[取出下界最小的组合]
  F --> G{能否从原始依据依次推出全部目标}
  G -->|能| H[返回有根顺序与费用]
  G -->|不能| I[补一组欠缺的前提，合并相同版本]
  I --> J{还有可能放得下的组合吗}
  J -->|有| C
  J -->|无| K[阅读预算不足]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#d5f5e4
  style D fill:#fff0be
  style E fill:#ffe3dd
  style F fill:#d5f5e4
  style G fill:#fff0be
  style H fill:#ece6ff
  style I fill:#d5f5e4
  style J fill:#fff0be
  style K fill:#ffe3dd
```

**最小性依据**

1. 一个搜索状态是已选版本的集合。若某个未证条目没有任何一组完整前提，任何可行扩展都必须补足它的至少一组前提。按每组的缺项分支，就保留了通往最优解的可能。若每个未证条目都有内部路线却仍推不出，内部存在未落到原件的循环。任何可行解都必须从外部引入至少一个新前提，此时枚举这些出口。
2. A* 为每个未齐的条目取各条路径所缺字节数的最小值和所缺条数的最小值。只有两条记录的全部可能补项互不相交，才可以把这两笔下界相加。可能共享的部分宁可少计。由此得到的两项估计都不会超过真实还需的费用。相同集合的已花费用和将来选择相同，可以去重。
3. 按估计总字节、估计总条数依次比较，同下界时先走已补得较多的组合。只有能从原始依据出发逐项核实整组时才返回成功。此时两项估计都等于实付值。若另有更便宜的完整解，队列里仍会有一条通向它、下界也更低的分支，应该先被检查。每条 `via` 都只指向阅读顺序中更早的条目。

**资源边界**　最多 16 个目标、64 条原文、262,144 字节。默认至多取出 2,048 组候选检查，另设 8,192 个不同候选集合的存储上限。任一搜索上限触发都返回 `limit`，不提供残缺顺序。搜索最坏仍可随条件数指数增长。`blocked` 表示可用原件无法构成完整依据。`budget` 表示条数或字节不足。零阅读或零搜索额度在打开账本前就能拒绝该次规划，此时不声称已检查账本。工作台已加载的首页和其他请求单独计费。每次点读都重新核对版本、顺序和限制。若在回看历史，结果只解释所选时点。

**与上下文接口的区别**　复核清单允许本人阅读适用于多个问题的原文。`context.prepare` 对同一事项内指定的确切条目计入封装、出处和已在场的内容。两者不能交换使用预算。复核清单没有向模型或外部人员提供消息的权力。

### 地址、原文和完整依据怎样分别验收

以一份有两套依据的放映记录为例。甲场有场地和影片两条原件，乙场也有一份说明。只查甲场时，可以定位结论的编号。取原文时只拿指定的版本。取完整依据时还须把甲场的两条原件一起交付。若两条原件中有一条已撤回，不能用乙场那份较短的说明顶替。

| 问题 | 负责复核的入口 | 不能推出的结论 |
|---|---|---|
| 地址能否定位 | [levels.collect](../lingshu/plugins/levels.py) 的地址层 | 地址可见就一定有资格引用原文 |
| 本轮输入里实际有什么 | [context.prepare 与 confirm](../lingshu/plugins/context.py) | 过去发送过的内容本轮仍在场，或已被采用 |
| 依据能否在本事项内读齐 | [reading.routes](../lingshu/plugins/reading.py) 和 `levels.collect` 的依据层 | 搜索触顶或整包太大就说明证据不存在 |
| 是否仍可用同一批材料 | [levels.verify](../lingshu/plugins/levels.py) | 旧回执可以替代当前版本与输入核对 |

**验证方式**　运行 `python -X utf8 -B -m scripts.verify_reading`，用独立枚举复核搜索结果和成本下界。另运行 `python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_levels.py"` 和 `python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_context.py"`，核对三个层级、原文还原、在场材料和重验。

**运行表现**　Windows、Python 3.12.10 上 2,850 张合成图共 34,200 次规划检查通过。其中 10,031 次齐备、18,162 次受阻、3,335 次超预算、2,672 次触及搜索限制。零条数、零字节或零搜索额度时，命令行在打开账本前停止。统计范围是本地阅读规划，未测模型答题或外部授权。

## 七　同一份视图怎样画成三种图

```mermaid
flowchart LR
  A[本机时间与所选日期] --> B[内核生成一次快照]
  B --> C{该部件可见吗}
  C -->|可见| D[条目卡片]
  C -->|不可见| E[保留缺口提示]
  D --> F[按部件与事项归组]
  D --> G[按发生日统计]
  D --> H[逐条画出支持与反证]
  E --> H
  F --> I[点卡片再取原文]
  G --> F
  H --> I
  I --> J[版本变化时重新核对]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style D fill:#ece6ff
  style E fill:#ffe3dd
  style J fill:#ffe3dd
```

同一个 `Session.request` 返回的 `state` 含有以下信息。接口供本机工作台使用，调用方须受信任。

| 字段或操作 | 用途 | 限制 |
|---|---|---|
| `now`、`valid_at`、`at`、`known` | 同一次读取得到的宿主时间、实际生效时刻、查看日、材料知情日 | 跨日渲染也沿用同一个读取时刻。回看过去的日期按该日最后一刻核对 |
| `records` | 每份可见版本的卡片。全景筛出 `state == live` 且没有归档的记录 | 卡片没有正文。包含标题、事项、引用等信息，仍需按私人资料保护 |
| `event`、`part`、`time` | 全景按事项名和来源部件归组，分布图按北京时间的发生日分桶 | 同名事项合并显示。筛选结果不能增加依赖、改变可见性或证明因果 |
| `paths[].state`、`paths[].readable` | 显示该组的推导状态，另查该组全部引用能否按当前规则取回 | 另一组可读不能给这组背书。停用部件后不展示其条目标识 |
| `detail` | 在当前范围内按确切编号查看原文及成本 | 需核对当前配置和读取版本，不能用标题换绑 |

[全景](<../lingshu/studio/atlas.js>)每页 7 项，先按涉及部件数、时间和记录数选页，再按来源位置布线。组内按发生时间排序，每页 6 条。点图中事项后，优先用该组带有依据或反证的条目打开关系画布。用「在全景中定位」时，保留用户指定的条目和页码。若同一事项涉及多个结论，要按条目分别查看。

[分布图](<../lingshu/studio/rhythm.js>)只画可见快照中最近 7 天或 30 天的记录。全景、关系画布、今日回顾会在最近到期时间或跨日时重新核对本机时间。打开的编辑对话框保留草稿，关闭后再核对。这不是多用户实时同步。其他窗口写入后可用「重新核对当前资料」刷新。

**部署范围**　安装时只带工作台、内核、适配器、插件和四个共享模块。`framework.scalars` 保存整数范围，`framework.review_bundle` 处理读取预算，`framework.date_hint` 给出日期候选，`framework.attestation` 复用[独立复核资格判据](SINGLE_JOURNAL.md#独立复核接口)。文件与锁操作已移入 `lingshu.adapters.durability`，详见[统一账本](SINGLE_JOURNAL.md)。旧影子运行时仅保留在冻结历史中。
