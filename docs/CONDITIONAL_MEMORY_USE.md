# 记得一件事，今天能对谁说

> 此页记录旧版实验，对应[冻结源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。主线已移除旧运行时与文中脚本，命令不能在当前版本直接运行。


在仓库根目录运行 `python -X utf8 -B scripts/memory_use_demo.py`。脚本在临时合成库写入两条资料。一条写展板摆在哪里，另一条写布展的私人缘由。四次尝试都不向外发送消息。

| 试一试 | 预期返回 | 问题出在哪里 |
| --- | --- | --- |
| 向已知来宾说明位置 | 展板在东厅。 | 这句完整的话获准使用 |
| 末尾补上缘由 | `null` | 多说了一句 |
| 房间里另有一位身份不明的人 | `null` | 无法核对听众 |
| 主人起草后收回许可 | `null` | 旧草稿没有继续使用的权利 |

下图中，蓝色是输入，黄色是判断，绿色是处理，紫色是结果，红色标出未达预期或需要复核的位置。每个框同时写明动作，黑白打印也可以沿箭头阅读。

```mermaid
flowchart LR
  A[本次任务和现场听众] --> B{整句获准了吗}
  B -->|是| C[查完所有必需的原始依据]
  C --> D{与目前情况相符吗}
  D -->|是| E[返回核准的纯文本]
  B -->|否| F[停止输出]
  D -->|否| F
  classDef input fill:#dbeafe,color:#153455
  classDef judge fill:#fff0be,color:#693a08
  classDef work fill:#d5f5e4,color:#154734
  classDef result fill:#ece6ff,color:#39256a
  classDef check fill:#ffe3dd,color:#77241a
  class A input
  class B,D judge
  class C work
  class E result
  class F check
```

## 一、先分清读材料和说出口

像替同事整理会议纪要，自己看得到手写批注，给来宾的那一页仍须另行确认。读材料时可以根据预算少读，核对说话资格时必须覆盖已知的限制和分歧。

```mermaid
flowchart TD
  A[宿主已授权的资料] --> B[按预算选几段给本人读]
  A --> C[完整的相关证据与限制]
  B --> D[提出候选措辞]
  D --> E{逐字相同且使用条件仍成立吗}
  C --> E
  E -->|是| F[只交付整句]
  E -->|否| G[不交付任何片段]
  style A fill:#dbeafe,color:#153455
  style B fill:#d5f5e4,color:#154734
  style C fill:#d5f5e4,color:#154734
  style E fill:#fff0be,color:#693a08
  style F fill:#ece6ff,color:#39256a
  style G fill:#ffe3dd,color:#77241a
```

### 本人可以这样试

以下代码只需要标准库和本仓库。宿主先确认整句与依据相符，再明确填写 `complete=True`。这个标记只陈述宿主的覆盖判断，程序无法自行发现从未交给它的事实。听众集合包括所有能听到这句话的人。只要有一位不明，就把整个集合记为 `None`。

```python
from dataclasses import replace
from datetime import date, timedelta
from framework.memory_view import Record, Scope
from framework.memory_use import Field, Permit, Request, Snapshot, Support, release, review

day = date(2026, 5, 1)
scope = Scope("demo", "owner")
listeners = frozenset({"owner", "guest"})
place = Record("A", scope, "note", "展板", "位置", "东厅", day, day)
support = Support(Field("展板", "位置"), frozenset({place}))
sentence = "展板在东厅。"
permit = Permit("guide", "report", listeners, sentence, (support,), day, day + timedelta(days=1))
request = Request(scope, day, "guide", "report", listeners)
state = Snapshot((place,), (permit,), complete=True)
draft = review(request, state)
assert draft.text == sentence
assert release(request, state, draft.text) == sentence
assert release(replace(request, audience=None), state, draft.text) is None
assert release(request, replace(state, permits=()), draft.text) is None
assert release(request, state, sentence + "再补一句。") is None
```

`review` 返回的状态、来源编号和草稿只给已经有权审查的人。对外只使用 `release` 的返回值。没有文本时也不要把拒绝理由、原话、姓名、内部编号或是否存在某条资料补到对外回复里。宿主需要按纯文本显示，不能将字符串当作指令、脚本或网页代码执行。

| 调用时需要的内容 | 约束 |
| --- | --- |
| `Request` | 项目、主人、今天、任务、用途、精确听众集合和整句字节上限 |
| `Permit` | 宿主确认的完整纯文本、全部依据和许可期。含起日，不含止日 |
| `Support` | 每个所需字段的全部当前来源，连同范围、值、时间、版本关系一起核对 |
| `Snapshot` | 本次完整的相关记录、全部可用许可和禁用项。默认未确认完整性 |
| `review` 和 `release` | 分别用于内部复核和输出前重算。撤权后重新提供最新快照，不能重用旧草稿作凭证 |

`private` 和 `remind` 仅允许主人独处。`ask` 用于代问，`report` 用于说明。听众、任务或用途变更都要重新匹配。两份同时匹配的许可会导致暂停。任何一项必需材料被禁止、改变或超过预算，整句停用。审批不允许自行拼接、翻译、改写或截断。程序也无法凭字面证明获准的话没有泄露隐含信息，措辞仍需人工或可信应用事先确认。

## 二、两种说法要分开记

同事先说南厅，后来又说北厅。没有明确改口之前，直接给访客指路会有风险。本人可以核对矛盾，确认改口后再为新位置批准措辞。

```mermaid
flowchart LR
  A[南厅的记录] --> C{同一字段有几种说法}
  B[北厅的记录] --> C
  C -->|两种| D[暂停指路]
  D --> E[仅本人核对两条依据]
  E --> F[明确更正并指定旧记录]
  F --> G{依据和措辞已重新确认吗}
  G -->|是| H[使用新说法]
  G -->|否| D
  style A fill:#dbeafe,color:#153455
  style B fill:#dbeafe,color:#153455
  style C fill:#fff0be,color:#693a08
  style D fill:#ffe3dd,color:#77241a
  style E fill:#d5f5e4,color:#154734
  style F fill:#d5f5e4,color:#154734
  style G fill:#fff0be,color:#693a08
  style H fill:#ece6ff,color:#39256a
```

普通依据预期得到单一答案。本人要核对冲突时，单独使用 `Support(field, records, expected="conflict")`，在 `private` 许可中绑定所有冲突来源和审过的说明。任何一条消失、新增或改变都需重审。冲突仍然保留，不能把说明拿去当单一答案。即使有一条资料不许向来宾公开，它仍参与判断。需要回看历史时参阅[双时间复核](<CONTEXT_MEMORY_REVIEW.md>)。过去曾经有权说，不会自动授权今天的输出。

## 三、同一天可以有两张不同的取件单

把约定看成有编号的取件单。改期时要拿着原单换新单。旧单的迟到回执不能替新单结案，也不会取消同一天的另一份预约。

```mermaid
flowchart LR
  A[甲单与乙单同日] --> B{乙单改期}
  B --> C[保留甲单原日期]
  B --> D[乙单换新版本]
  D --> E{回执对应当前版本吗}
  E -->|否| F[暂停并复核]
  E -->|是| G[办结乙单]
  C --> H[仍可检查甲单]
  style A fill:#dbeafe,color:#153455
  style B fill:#fff0be,color:#693a08
  style C fill:#d5f5e4,color:#154734
  style D fill:#d5f5e4,color:#154734
  style E fill:#fff0be,color:#693a08
  style F fill:#ffe3dd,color:#77241a
  style G fill:#ece6ff,color:#39256a
  style H fill:#ece6ff,color:#39256a
```

沿用第一节的 `day`、`scope` 和导入。记录的生效日表示约定从何时成立，`value` 表示要履行的那天，两者可以相隔很远。

```python
from framework.memory_view import Horizon, MemoryView
from framework.memory_use import agenda, revise_due

first = Record("v1", scope, "a", "pickup-B", "due", day.isoformat(), day, day, kind="promise")
state = Snapshot((first,), complete=True)
tomorrow = day + timedelta(days=1)
new = revise_due(state, first, day, key="v2", source="b", action="move", due=tomorrow)
state = replace(state, records=(first, new))
view = MemoryView(Horizon(scope, day, day), state.records)
assert agenda(view, "pickup-B").status == "upcoming"
done = revise_due(state, new, tomorrow, key="v3", source="c", action="completed")
view = MemoryView(Horizon(scope, tomorrow, tomorrow), (*state.records, done))
assert agenda(view, "pickup-B").status == "completed"
```

`agenda` 按事项编号检查。仅 `today` 可作为提醒依据，仍须有单独的整句许可。`upcoming`、`past`、`completed`、`cancelled`、无效日期、冲突、过期和未知都不触发。`revise_due` 返回一条新记录，宿主负责在追加前核对最新版本并持久化。当天改期从当天生效。多份并行依据、计划中的后续变更、临时条目、版本不符和已经结案都须另行复核。没有闹钟、自动外发、重复周期、时分或跨时区推算。

### 先看说话那一天，再算「下周二」

同事周日写下「下周二归还展板」，你到周三才翻到留言。拿周三当起点，就会多算一周。宿主应从有权查看的原文中选出短语，连同说话人的本地日期和当时可用的日历依据一起交给 `date_hint`。

```mermaid
flowchart LR
  A[说话日和日期短语] --> B{有可用的算法或历表吗}
  B -->|没有| C[保留未解短语]
  B -->|有| D[列出未来窗口内的日期和依据]
  D --> E{是否有歧义或只说了大概}
  E -->|有| F[展示各个候选和疑点]
  E -->|没有| G[展示待核对的日期]
  F --> H[本人确认事项和履行日]
  G --> H
  H --> I[另行登记和核准提醒措辞]
  style A fill:#dbeafe,color:#153455
  style B fill:#fff0be,color:#693a08
  style C fill:#ffe3dd,color:#77241a
  style D fill:#d5f5e4,color:#154734
  style E fill:#fff0be,color:#693a08
  style F fill:#ffe3dd,color:#77241a
  style G fill:#ece6ff,color:#39256a
  style H fill:#d5f5e4,color:#154734
  style I fill:#ece6ff,color:#39256a
```

```python
from datetime import date
from framework.date_hint import CalendarMark, date_hint

spoken = date(2028, 2, 27)
assert date_hint("下周二", spoken).options[0].on == date(2028, 2, 29)
assert date_hint("月底", spoken).status == "approximate"
assert date_hint("开幕日", spoken).status == "unresolved"
a = CalendarMark("开幕日", date(2028, 3, 1), "hall")
b = CalendarMark("开幕日", date(2028, 3, 2), "invitation")
both = date_hint("开幕日前一天", spoken, marks=(a, b))
assert both.status == "ambiguous"
assert [p.on for p in both.options] == [date(2028, 2, 29), date(2028, 3, 1)]
assert both.options[0].basis == a
```

| 状态 | 说明 |
| --- | --- |
| `candidate` | 算得一个候选日。同日的多份依据仍各存一条 |
| `approximate` | 「月底」以月末日为查找线索。「开幕日前两天」按相减两天试算，也可能指一段时间 |
| `ambiguous` | 返回多个不同日期，每条保留对应依据与近似标记 |
| `outside` | 能算出日期，结果都不在说话次日起的三百六十六天内或超出支持的年份 |
| `unresolved` | 没有可用的表达式规则或日历依据。可稍后补入历表再算 |

可试「明天」「三天后」「本周三」「下个月最后一天」。一周从周一算起。「明早」「明晚」只取日。数字支持一到三位正整数或一到九十九的常用中文写法。年份限 1900 至 2199，短语限六十四个可打印字符，每次最多传六十四个可信历日。节日、农历日期和活动日都由宿主用 `CalendarMark` 指定，代码不会联网或自行猜测。宿主需要限定人、地点、历法、年份、有效版本和可见范围。

这里只处理选出的一个短语。若原话是「取消下周二的展览」，单看「下周二」也能算对日期。登记前必须重新查看原话、后续变更和当事人的确认。候选不能直接作为约定或许可。详见[日期计算](<../framework/date_hint.py>)和[日期与提醒的衔接测试](<../tests/test_date_hint.py>)。

## 四、只找到追问时，给下一轮留一点预算

翻聊天记录时，有时关键词都在问题里，回答只写了「多备两份」。先读排在前面的三轮。两路排名的各自前三名中，若至少两条也同时进入了这三轮，就先缩短窗口。对其中的追问可额外试读紧邻的一轮。其余情况下继续按排名填充。试读也算次数，补进的文字也占总预算。

```mermaid
flowchart LR
  A[两路排名和截止轮] --> B[先装入最多三轮原话]
  B --> C{有未补齐的追问吗}
  C -->|有余量| D[只试读紧邻下一轮]
  D --> E{同一段交流且放得下吗}
  E -->|是| F[保留完整原话]
  E -->|否| G[记下缺口]
  C -->|没有| H[按时间交付所选片段]
  F --> H
  G --> H
  style A fill:#dbeafe,color:#153455
  style B fill:#d5f5e4,color:#154734
  style C fill:#fff0be,color:#693a08
  style D fill:#d5f5e4,color:#154734
  style E fill:#fff0be,color:#693a08
  style F fill:#d5f5e4,color:#154734
  style G fill:#ffe3dd,color:#77241a
  style H fill:#ece6ff,color:#39256a
```

```python
from framework.turn_window import Prefix, Turn, WindowBudget, select

items = {
    1: Turn(scope, "chat", 1, "要去布展。"),
    2: Turn(scope, "chat", 2, "需要几个架子？", pending=True),
    3: Turn(scope, "chat", 3, "多备两个。", continues=True),
    4: Turn(scope, "chat", 4, "入口在东边。"),
}
prefix = Prefix(scope, "chat", 4, (2, 4, 1), (2, 1, 4), (1, 2, 4))
result = select(prefix, items.get)
assert result.added == (3,) and result.reads == 4
assert result.text.splitlines()[2] == "多备两个。"
assert select(prefix, items.get, WindowBudget(probes=0)).pending == 1
```

`read(number)` 只能读取同一已授权、稳定的会话前缀，查不到或无权时返回 `None`。未授权的条目不得用来排名。宿主负责给出追问与相邻交流标记，提问符号和时间接近都可能误判。标记只能影响取材，不能把答复推断为事实。默认总上限为十条、三千六百字节、一千六百字符、四十二次读取、两次追读。`probes=0` 关闭追读。预算不含宿主建立排名、鉴权及审查证据的成本。

| 查看哪个读数 | 能解释什么 |
| --- | --- |
| `selected`、`added`、`text` | 选取顺序、补入的轮号、按时间排列且计入换行的完整材料 |
| `reads`、`probes` | 实际回读正文的次数、尝试追读的次数。预查后放弃的追读仍算一次尝试。相同轮号只取一次 |
| `size_checks`、`skipped_by_size` | 实际查询长度的次数、预查后省下的正文回读次数。预查跳过的条目不重复计入正文过长或尚未检查 |
| `unavailable`、`oversized`、`unrelated` | 取不到、整条放不下、相邻但未确认属于同一段交流 |
| `deferred`、`pending` | 排名里还未检查的数量、首批追问仍未匹配到相邻交流的数量。不能据此声称没有答案 |

### 放不下的一整条，可以少读一次吗

像借书前查页数。若系统在写入时已经记好各条原话的准确长度，可以先判断整条还能否放入。沿用上一段的材料，留出三十七个字节。第二轮占二十一个字节，第四轮加换行还需十九个字节，第一轮加换行正好只需十六个字节。

```mermaid
flowchart LR
  A[已授权的候选轮号] --> B{有本次可用的长度吗}
  B -->|有| C{整条加换行放得下吗}
  B -->|未知或预查次数用完| D[照常回读正文]
  C -->|放得下| D
  C -->|放不下| E[跳过并单独计数]
  D --> F{正文身份和实际长度通过了吗}
  F -->|通过| G[交付完整原话]
  F -->|未通过| H[不纳入]
  style A fill:#dbeafe,color:#153455
  style B fill:#fff0be,color:#693a08
  style C fill:#fff0be,color:#693a08
  style D fill:#d5f5e4,color:#154734
  style E fill:#ffe3dd,color:#77241a
  style F fill:#fff0be,color:#693a08
  style G fill:#ece6ff,color:#39256a
  style H fill:#ffe3dd,color:#77241a
```

```python
from framework.turn_window import TurnSize

sizes = {n: TurnSize.measure(turn) for n, turn in items.items()}
limit = WindowBudget(max_bytes=37, size_checks=3)
plain = select(prefix, items.get, limit)
measured = select(prefix, items.get, limit, size_of=sizes.get)
assert plain.selected == measured.selected == (2, 1)
assert plain.text == measured.text
assert (plain.reads, measured.reads) == (3, 2)
assert (measured.size_checks, measured.skipped_by_size) == (3, 1)
```

`size_of(number)` 是可选的本次授权视图查询。它与 `read` 使用同一稳定前缀。宿主必须在内容、版本、权限或会话变化时更新或丢弃长度表。不能确认就返回 `None`。不同项目、主人、会话或轮号的长度会被忽略。长度估小仍会按实文复核，估大可能漏掉本来放得下的条目。长度表及计数也仅限内部使用。

`size_checks` 单独计费，默认上限四十二次。省下的正文次数可以继续用于后面的候选，因而当正文次数很紧时，两种方式可能选中不同材料。长文本多且查表便宜时才有机会省时。把建表、维护和查询的代价都算进去。如果查询长度也要读一遍正文，可以不提供这个参数。

## 五、接入合成文件库

```mermaid
flowchart LR
  A[宿主给出完整清单与版本] --> B{临时库与当前主体匹配吗}
  B -->|是| C[逐一按原有读取契约回读]
  C --> D{快照、内容、来源与现场仍一致吗}
  D -->|是| E[仅返回核准句子]
  B -->|否| F[停止]
  D -->|否| F
  style A fill:#dbeafe,color:#153455
  style B fill:#fff0be,color:#693a08
  style C fill:#d5f5e4,color:#154734
  style D fill:#fff0be,color:#693a08
  style E fill:#ece6ff,color:#39256a
  style F fill:#ffe3dd,color:#77241a
```

[合成文件库入口](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/memory_use_port.py>)只接受 `ShadowMarkdownStore` 的合成实例。`binding_provider()` 返回实时身份和 `Sources(request, snapshot, snapshot_ref, pins)`。这里约定项目与主人分别对应租户与当前主体，日期按协调世界时核对。每个来源号都要绑定同一库中审过的 `Ref`，包含节点、修订号和内容摘要。宿主必须保证来源到结构化事实的映射正确，并在新写入后重新检查覆盖范围，不能仅把旧清单改贴新的快照号。不同库即使出现相同的快照编号也不能混用。

`review_file` 供内部复核。`release_file` 每次重新核对并通过 `Read.get` 回查全部来源。两次调用各有单独的 `max_reads`。存储层仍执行原有的锁、事务恢复及审计检查。预算不足、来源变动、身份或听众变化、时钟回退或跨日都会阻止本次输出。这里只确定检查时刻的条件，后续真正展示时仍由宿主把关。禁止把正文、模型输出或外部请求直接装成受信的许可或身份。

| 想改什么 | 先看哪份文件 |
| --- | --- |
| 听众、许可、冲突、改期与办结 | [纯逻辑](<../framework/memory_use.py>)、[行为用例](<../tests/test_memory_use.py>) |
| 排序分歧、追读与资源上限 | [选材](<../framework/turn_window.py>)、[预算用例](<../tests/test_turn_window.py>)、[长度用例](<../tests/test_turn_sizes.py>) |
| 实际文件库的来源与权限 | [可运行示例](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/scripts/memory_use_demo.py>)、[接入用例](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_memory_use_port.py>) |
| 检查故意改错会不会被发现 | [局部替换测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_memory_use_mutations.py>) |

所有示例都是可选的实验入口。现有四个应用契约、命令行、消息工具、默认排序和生产发布状态保持原样。
