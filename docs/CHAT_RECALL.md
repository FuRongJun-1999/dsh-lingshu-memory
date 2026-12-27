# 什么时候值得想起一段对话

## 在工作台选择材料上限

打开「插件管理 → 对话记忆」，点选低（默认 3,200 字符）、中（16,000）或高（32,000）。选一个日记事项、输入话题，点「预览材料」核对原话及实际用量。仅使用当前可读、本人陈述的普通原始消息。切换立即生效，同一个本机服务内刷新保留，重启服务恢复低档。不会自动发送给模型。

档位限制整个对话材料包，包含提示和日期。中高档沿话题和相邻经历补证，把补充记录放在前面。静默、证据不足和争议仍可减少交付。单轮原话输入限制、目录搜索字节预算和显式查证不变。独立 Python 宿主通过 `Conversation.review(..., max_chars=16000)` 选择档位，工作台不会更改其他进程。

用 `python -m unittest discover -s tests -p "test_chat_budget.py"` 核对边界。同一组 160 条带间隔轮号的合成记录，低、中、高分别交付 2,385、15,989、31,980 字符。该检查不衡量答题质量。

[内核与插件](KERNEL_PLUGINS.md) · [核对原话](../lingshu/plugins/answer_review.py) · [窗口实现](../lingshu/plugins/chat_recall.py) · [边界测试](../tests/test_chat_recall.py)

这是灵枢 1.0 的可选 Python 读插件。把日历想成夹在日记里的书签。说“早安”时按日翻到今天的约定，追问“当时说了什么”时回到原文，听到“换个话题”时收起历史。插件给出材料，宿主决定是否提及。工作台和 MCP 不会自动导入聊天或设置提醒。

```mermaid
flowchart LR
  A[宿主交付已核准的原轮] --> B[原话与日期分开建索引]
  B --> C{这一轮能提旧事吗}
  C -->|不合适| D[只留现场]
  C -->|适合| E[按原词、别称和现场找多条原话]
  C -->|有空隙| F[按日找约定]
  F --> G{已改期或取消吗}
  G -->|需核对| H[带来源和时标]
  G -->|已取消| I[不建议提醒]
  E --> L{本人原话、对象和条件都对得上吗}
  L -->|不明或已撤销| M[跳过此条，继续核对其余候选]
  L -->|存在分歧| N[追问时成组展示，放不下就暂缓]
  L -->|通过| J[整条装入预算]
  H --> J
  D --> K[宿主复核后决定]
  J --> K
  M --> K
  N --> K
  classDef input fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef judge fill:#fef3c7,stroke:#b45309,color:#451a03
  classDef process fill:#ede9fe,stroke:#7c3aed,color:#2e1065
  classDef compare fill:#ffe4e6,stroke:#be123c,color:#4c0519
  classDef output fill:#d1fae5,stroke:#047857,color:#022c22
  class A input
  class C judge
  class B,E,F,J process
  class G,L compare
  class M,N process
  class D,H,I,K output
```

## 没有提问也能想起

出门前只说了一句“外面有降水”。“下雨”和“雨天”可以带出几条备忘。防水袋的约定已经取消，穿短靴和带伞仍可核对。宿主把每条消息交给 `review`，无需预先猜出记忆的名字。若助手刚提醒了蓝伞，下一轮只把短靴列为待提及的线索。

```python
from datetime import datetime
from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_recall import Conversation

now = datetime.fromisoformat("2026-03-02T11:00:00+05:30")
key = "reader-a/v3"
chat = Conversation(key)
chat.extend(key, tuple(Turn(i, now.isoformat(), text) for i, text in enumerate((
    "雨天我必须穿短靴。", "雨天我必须带蓝伞。",
    "下雨还要记得带防水袋。", "只取消防水袋的约定。",
), 1)))
first = chat.review(key, "外面有降水。", now=now)
assert {cue.turn for cue in first.associations} == {1, 2}
tail = (Turn(5, now.isoformat(), "外面有降水。", "记得带上蓝伞。"),)
next_reply = chat.review(key, "那我还得准备什么？", now=now, recent=tail)
assert [cue.turn for cue in next_reply.associations] == [1]
```

每个候选返回原轮号、用途和能在该轮用户原文中逐字查到的线索。用途分为条件、待核约定、过往经历和续写设定。一次最多列三条，长原件放不下就继续看短原件。相反偏好被识别时，日常建议暂缓，追问才用 `disputed_turns` 交付成组的说法。其余原始背景、现场与日期依据另列，`used_turns` 涵盖整包，不能用它统计建议数。

### 怎样判断这一条该不该用

| 当下的说法 | 可用的依据 | 应当怎样回应 |
| --- | --- | --- |
| 同事那边断网了。我这边下雨了。 | 用户自己的雨天习惯 | 只考虑眼下的出行需要，不把同事的处境套给用户 |
| 电影里正在下雨。 | 没有用户遇到雨天的依据 | 继续聊电影 |
| 前天说“今天下雨要带证件”，现在又下雨了 | 这句话只限定了发言当天 | 不将过期的一次性要求当成长期习惯 |
| 用户说过两种相反的偏好 | 追问时两条原话都能放下 | 说明分歧，留给用户确认 |

能还原发言、该条件适用于此刻、允许执行，是三次独立判断。窗口里用词和语境做初筛，正式记忆还要核对账本。识别依赖有限的词表和句式，复杂转述、语气和同名对象仍可能误判。

## 从日记版本核对依据

已有灵枢日记时，宿主将用户轮号与确切版本绑定一次，再逐轮传入消息。哪怕当前只挑了两条，也要查整份授权快照里是否已有反证。下面只有短靴保留。蓝伞和相反记录都不能作为建议。

```python
from datetime import datetime
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins.diary_recall import review_diary
from lingshu.plugins.search import builtins

now = datetime.fromisoformat("2026-03-02T11:00:00+05:30")
scope = Scope("demo", "reader")
engine = Engine(MemoryStore(scope), scope, builtins("exact"))
entries = (
    ("a", "雨天我必须穿短靴。", ()),
    ("b", "下雨我一定带蓝伞。", ()),
    ("c", "下雨不用带蓝伞。", ("b",)),
)
changes = tuple(Change("add", note=Note(
    name, "diary", "message", "原话", body, "出门", now, name, against=against,
)) for name, body, against in entries)
head = engine.store.read().head
engine.submit(changes, expected=head, token=head, known=now)
bound = ((1, "a"), (2, "b"))
out = review_diary(engine, scope, "出门", bound, "外面有降水。", horizon=Horizon(now, now))
assert out.sources == ((1, "a"),) and out.packet.associations[0].turn == 1
```

日记入口要求同事项、同读者、可读、完整的用户陈述原件。宿主负责确认作者，不能从一句“我说过”推断身份。已换版的映射不会自动跳到新版。交付前账本变化会引发 `stale_snapshot`，须重新获取授权和映射。此入口每次重建窗口，适合小范围回查。高频服务可由宿主维护已核准的前缀，权限或版本变化时立即重建。

## 查证一件事的前后说法

一张桌牌，先报了一个价，随后只说“桌牌改成……”。明确问起灯塔时，先找带有“灯塔”的原轮，再看前后是否有值得一起核对的原话。下面特地隔开六轮日常聊天，让更正离开最近对话。

```python
from datetime import datetime
from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_recall import Conversation

key = "demo-reader/diary-v4"
chat = Conversation(key)
now = datetime.fromisoformat("2026-03-02T11:00:00+05:30")
chat.extend(key, (
    Turn(11, "2026-03-02T10:35:00+05:30", "灯塔桌牌的预算是38元。"),
    Turn(12, "2026-03-02T10:36:00+05:30", "不对，桌牌改成45元。"),
    *(Turn(n, now.isoformat(), "读古诗。") for n in range(13, 19)),
))
packet = chat.lookup(key, "灯塔", now=now)
assert packet.status == "ready" and packet.used_turns[:2] == (11, 12)
assert "38元" in packet.prompt and "45元" in packet.prompt
assert chat.lookup(key, "不提以前", now=now).status == "quiet"
assert chat.lookup(key, "灯塔", now=now, max_chars=80).status == "budget"
```

1. **按用途选入口。** 宿主知道用户要查记录时用 `lookup`。日常聊天用 `review`。已有选好的原轮时可直接用 [核对提示](KERNEL_PLUGINS.md)。显式查证先服从叫停，日期通道返回 `empty` 时才继续找原文。
2. **在可读范围内找候选。** [查证插件](../lingshu/plugins/_chat_lookup.py) 复用倒排表，按中文单字、连续双字和英文数字串计算整轮 BM25。问视力也查用户说过的“眼镜”等关联词，每轮只加最强的一项关联分。先取最多 160 轮，再按词项稀有度和时间重排，新近程度的倍率最多为三倍。只对靠前的 16 个候选尝试补查前后两轮。邻轮须在 25 分钟内、轮号连续且有共同线索。前三项直接命中用户原话的双字词时，也可补入紧接的一句省略主语的回复。追问进展或矛盾时，再从前三项各联查最多四条，至少两个共同词项各自出现于不超过十二轮，允许跨日，不继续展开。示例中的“桌牌”和“不对”让第 12 轮一起入选。
3. **带原件回看。** 查词结果分为原话和最近对话两组，合计最多 20 条历史加 6 条近况。每组按原轮号展示，保留用户全文。显式追问助手建议时保留对应回复，放不下可跳过整轮。没有匹配返回 `empty`。字符上限预留了核对提示、分隔符和近况，放不下匹配则返回 `budget`。核对提示不再摘抄候选。助手承诺、转述和用户确认分开看，第三人沿用原话，不自动认人。明确纠错才改判，矛盾未解时并列请证。公开表达还要核对听众、场合和保密条件。这些提示不能代替宿主的隐私过滤。
4. **再决定能说什么。** `used_turns` 列出实际交付的轮号，含辅助近况。它不能证明已找全更正或反证。例中两条记录支持复述前后报价，是否付款还要查别的凭据。只有一条时不要断定另一条从未存在。换说法、长距离指代和同名物件仍会漏查或错配。

**显式查证实测**　Ornn8 旧版 714 题（题库 `0d8cde3`），按每个合成人物的截止轮和提问时间调用 `lookup`，原文和提示合计不超过 3,200 字符。DeepSeek Flash 关闭思考，温度为零，分别作答和判分，题库计分器复算。基线 `a29c2a1` 通过 574 题。改动后相同材料重新生成两轮，分别通过 691、690 题，190 个事实组中分别有 172、171 组在所有时点通过。两轮都错 18 题，首轮仍有一次不当私事披露。题目已用于开发，判分有波动，不能当作盲测、自然对话或隐私保障。用下方测试命令离线复核原件和边界，不会重跑付费模型。

## 试一次问候和撤销

```python
from datetime import datetime
from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_recall import Conversation

key = "demo-reader/diary-v1"
chat = Conversation(key)
chat.extend(key, (Turn(11, "2026-01-01T11:00:00-05:00",
                       "提醒我明天上午去星桥面试，别忘了。", "我会提醒你。"),))
now = datetime.fromisoformat("2026-01-02T09:00:00-05:00")
packet = chat.review(key, "早安，刚起床。", now=now)
assert packet.status == "ready" and packet.reminders[0].turn == 11
assert packet.reminders[0].hint.on == now.date()
change = Turn(23, now.isoformat(), "星桥面试取消了")
test = chat.review(key, "早安，刚起床。", now=now, recent=(change,))
assert not test.reminders
assert chat.review(key, "早安，刚起床。", now=now) == packet
chat.extend(key, (change,))
assert not chat.review(key, "早安，刚起床。", now=now).reminders
```

第 23 轮先作为临时对话参与本次核对。退出后原先的窗口不变。最后一次追加才让后续查询也看见取消。真实更正须先进入宿主认可的记录，窗口只在内存里存在。

## 试用原话和自动整理两路查证

拿同一份已授权对话，给 `lookup` 传入 `evidence=Quota()` 即可试用。省略此参数保持原行为。以下示例在工程版安装包上运行，不写入文件库，不调用模型。

```python
from datetime import datetime
from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_recall import Conversation
from lingshu.plugins.evidence import Quota

scope = "demo"
when = datetime.fromisoformat("2026-01-02T12:00:00+08:00")
chat = Conversation(scope)
chat.extend(scope, (
    Turn(1, "2026-01-02T10:00:00+08:00", "我打算周五送样书。", "我猜已经送到了。"),
    Turn(2, "2026-01-02T10:05:00+08:00", "改到周六送样书，还没送。"),
))
question = "样书送到了吗"
answer = chat.lookup(scope, question, now=when, evidence=Quota())
if answer.status == "ready":
    packet = answer.evidence
    print(packet["decision"], packet["coverage_gaps"])
    print(answer.prompt)
    for item in packet["raw"]:
        p = item["provenance"]
        assert chat.expand_evidence(scope, question, p, now=when) == item["body"]
else:
    print(answer.status)
```

**验证方式**　检查两条用户原话、助手推测、改期和跨轮索引。核对 `answer.receipt` 的整包、两路和包头字节。可用 [专项测试](../tests/test_delivery.py) 复核原件换版、限制轮次和预算不足的情况。

**运行表现**　示例返回 `ready` 和 `DEFER`，可读到用户说“还没送”。索引只提示两轮都提到样书。按出处展开每条原话，内容一致。发言时间不代表送达时间。两路材料都进包，仍缺独立的立场核验。

- 接入只作用于显式 `lookup`。账本和窗口的权限仍由宿主负责。换读者、换会话授权、撤权和修订后必须重建可见前缀。来自外部的文字都按引文处理。
- `answer.prompt` 是可交给模型的实际文本，含判读说明和缺口，默认不超过 3,200 字符。原件供核对，摘句和跨轮索引供定位。原话按发言方单独登记。没有可交付包时先处理 `status`，不能用以前的结果兜底。
- `answer.evidence` 与回执保留在宿主侧。[双通道契约](EVIDENCE_PACK.md#实际入口) 的字节预算和展示字符预算分别检查。`used_turns` 只计算交付原轮。单条摘句可用 `parent=True` 查回父原话，跨轮索引要分别按各原件出处回查。回查是再次读取，追加给模型前要重新计量。

## 如何接入

1. 每个窗口只给一个可信宿主串行使用。宿主先核对身份、用途、事项、权限、有效时间、获知时间和当前版本。绑定值由宿主生成。换人、撤权、删改原文、换版本或换时区时丢弃旧窗口，重新加载可见前缀。绑定值不能认证身份。
2. `extend` 接受元组，外部轮号为递增正整数，允许跳号。发言时间须有时区，按实际时刻不倒退，年份 1900 至 2199，单个角色最多 3,200 字符。拒收冒充结构的角色标签。调用错误抛出异常，追加校验失败时回退本批。受信历表不可重入。
3. `review` 接受有时区的 `now` 与至多八轮 `recent`。现场原话临时加入，同一探针下一轮要由宿主再次提供已发生的现场对话。自然对话窗口先判断叫停与当前意图，再为日程、近况和有关原件分配位置。查询会拒绝含未来轮的前缀。
4. 已有明确问答检索器的宿主可用 `dates_only=True` 单独查谈话空隙的到期候选，此时不带现场对话。具体任务与回顾交还原检索器。建议只在用户允许的情况下展示待核原话，常规查询仍可使用 [显式核对](KERNEL_PLUGINS.md)。已叫停时不应自动换路翻旧事。
5. `max_chars` 为整包字符上限，常规取值 0 至 3,200，自然对话另可选 16,000 或 32,000。用户原话整条入包，助手回复可省略。核验 `used_turns` 对应版本、`omitted_recent` 缺失的现场轮号和 `reminders` 的来源。每个时标保留原词、从零开始的字符位置和候选日期。分值只用于排序。交付前再验状态、用途、冲突、已提醒记录、实际词元与发送许可。

| 返回状态 | 宿主应做什么 |
| --- | --- |
| `ready` | 逐条复核 `prompt` 中的原件与可能的日期，未确认时不作肯定陈述 |
| `quiet` | 尊重当前话题，仅可能带现场内容与简短指引 |
| `empty` | 没有取到原件，可能仍有通用指引，不能据此断言历史为空 |
| `budget` | 本次放不下必要内容，空包，按需调整上限 |
| `stale` | 绑定已变化，空包，重新授权后重建 |

## 边界与验证

[日期线索](../lingshu/plugins/chat_dates.py) 只从用户发言提取。中文相对日、月底和星期尽量沿用工作台的日期解释。偏移不同的消息不作主动日期提示。普通农历需要可选的 `lunar(year, month, day)` 纯函数返回公历 `date` 或 `None`，宿主须拒绝无效日期。没有换算器时跳过。闰月、跨夏令时、远处省略指代、反讽或“如果晚点就不去”这类条件都需要另行确认。系统无法判断外部列车是否晚点。

例如，周四说 `上星期五出差。提醒我明天去面试。`，前半句回顾过去，后半句要求次日提醒。检查日期时分开两句，交付仍保留整轮和「明天」的原始位置。只对新句直接请求的相对时标做这项区分，含引号或疑问时仍按原规则处理。没有历表就不把「农历」后的月日猜成公历。取消、改期、静默与读者范围仍要另查。

倒排表按词项找候选，重排和日期复核分别限量。词项命中很多或同日候选密集时仍会遍历相关列表。字符预算不限制检索耗时或索引占用。原文是不可信数据，不能赋予工具权限。此插件没有外发、后台计时、跨会话去重或持久存储。

**验证方式**　在仓库运行 `python -X utf8 -B -m unittest discover -s tests -p "test_chat*.py"`。用[候选和来源测试](../tests/test_chat_lookup.py)核对单条撤回、多候选、争议、同名、叫停和版本变化。另在本机按 Ornn8 2.2 公开合成人物前缀回放，固定答题与判分入口，现场续写后逐探针回退。只比较相同题目，测试资料、模型答卷与调用记录留在本机。

**运行表现**　同一批 346 个自然对话探针、633 轮，日记入口原始分 41.62，分层窗口加宿主普通农历换算 55.80，不提供换算时 55.28。前两组的克制率分别为 91.56% 和 91.11%，编造率为 1.90% 和 2.53%。把分层窗口的日期通道单独关掉得 48.27，属于选型后的归因检查。样本只覆盖两位公开合成人物，题库已经接触过。不能推断每次应当提及，也不能用这一项代表工作台或整套基准的总分。

### 入口边界验收

日期卡和问候回退都跳过保密原轮、关联与近况。主动询问原话的 lookup 仍在本人已授权前缀内查证，不能代替宿主鉴权。晚间可预告明日。明确改期按新日期复核，明年、后年只按明确年月日解释。

到期原轮先于现场分配额度。部分交付时 omitted_due 列出未装入的到期轮，整包放不下仍返回 budget。日记预览跳过无法渲染的长文和含保留标签的原件，omitted_format 只计格式省略，不改日记。多路径联想按不同编号计命中额度，步数仍单独受限。

使用 test_chat_recall、test_chat_lookup、test_turn_session 检查保密过滤、改期、原轮留位、单条隔离和九个别名。旧版 714 题按相同前缀离线重放，两入口逐题材料与 #127 一致，未重新调用模型。

### “明天到医院复查”和“明天到后天”怎么区分

**验证方式**　用 `test_chat_recall.py` 中的 `DateCues` 比较整条直接提醒、日期区间、转述和取消。按原时区在约定日问早，核对原句、日期和字符位置。

**运行表现**　“提醒我明天到医院复查”可在次日提取原话，后续取消便停止提醒。“提醒我明天到后天值班”仍只保留后天。新判据只覆盖整条原话直接请求的相对日期和明确动作，包括到期、到站、去医院复查或复诊、去图书馆还书和到车站或机场接人。含其他句子、引文或未知目的地时沿用原有过滤。记下日期也可能达不到主动调阅的门槛，例如单说“提醒我明天到车站接妹妹”。

### 什么时候应该停掉原约的提醒

“面试提前到 4 号”会替换旧日。“面试教材提前到货”“没约到 4 号”“能否换到 4 号”都要保留原日。只说“改到下周”可以停用旧日，但没有具体日期可供提醒。连续三个“下”超出支持范围，不能截成两个。

**验证方式**　按上面的命令分别检查同一条消息、随后补充一条消息，以及在旧日和新日问候时返回的原轮。给可读日记混入保留标记和仿角色行，检查 `omitted_format` 和剩余原件的轮号。

**运行表现**　七种明确改期都只在新日返回改期原轮。七种否认、询问或无关说法都只在原日保留旧约。格式不合的日记被逐件省略，后续可用原件的轮号未变。限于本地规则可以识别的表达，未向外发送通知。

追加核对“拒绝改到 4 号”“改到 4 号了吗”“别再提前到 4 号”等说法。无论与原约同轮还是隔轮出现，均保留原日，未生成新约。“已改到 4 号。你能提醒我吗？”仍按 4 号处理。疑问识别限于日期后的短分句。

直接调用 `review_diary` 时，宿主给出的轮号必须递增。时刻早于上一条已接收原件时，预览跳过该件，`omitted_order` 单独计数。混入一件不可读和一件时间倒退的原件，实测只计一次，保留后续原轮号。工作台在调用前按发生时间排序。直接向对话窗口追加逆序记录仍整批拒绝。
