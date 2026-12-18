# 什么时候值得想起一段对话

[内核与插件](KERNEL_PLUGINS.md) · [核对原话](../lingshu/plugins/answer_review.py) · [窗口实现](../lingshu/plugins/chat_recall.py) · [边界测试](../tests/test_chat_recall.py)

这是灵枢 1.0 的可选 Python 读插件。把日历想成夹在日记里的书签。说“早安”时按日翻到今天的约定，追问“当时说了什么”时回到原文，听到“换个话题”时收起历史。插件给出材料，宿主决定是否提及。工作台和 MCP 不会自动导入聊天或设置提醒。

```mermaid
flowchart LR
  A[宿主交付已核准的原轮] --> B[原话与日期分开建索引]
  B --> C{这一轮能提旧事吗}
  C -->|不合适| D[只留现场]
  C -->|适合| E[按话题找原话]
  C -->|有空隙| F[按日找约定]
  F --> G{已改期或取消吗}
  G -->|需核对| H[带来源和时标]
  G -->|已取消| I[不建议提醒]
  E --> J[整条装入预算]
  H --> J
  D --> K[宿主复核后决定]
  J --> K
  classDef input fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef judge fill:#fef3c7,stroke:#b45309,color:#451a03
  classDef process fill:#ede9fe,stroke:#7c3aed,color:#2e1065
  classDef compare fill:#ffe4e6,stroke:#be123c,color:#4c0519
  classDef output fill:#d1fae5,stroke:#047857,color:#022c22
  class A input
  class C judge
  class B,E,F,J process
  class G compare
  class D,H,I,K output
```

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

## 如何接入

1. 每个窗口只给一个可信宿主串行使用。宿主先核对身份、用途、事项、权限、有效时间、获知时间和当前版本。绑定值由宿主生成。换人、撤权、删改原文、换版本或换时区时丢弃旧窗口，重新加载可见前缀。绑定值不能认证身份。
2. `extend` 接受元组，外部轮号为递增正整数，允许跳号。发言时间须有时区，按实际时刻不倒退，年份 1900 至 2199，单个角色最多 3,200 字符。拒收冒充结构的角色标签。调用错误抛出异常，追加校验失败时回退本批。受信历表不可重入。
3. `review` 接受有时区的 `now` 与至多八轮 `recent`。现场原话临时加入，同一探针下一轮要由宿主再次提供已发生的现场对话。自然对话窗口先判断叫停与当前意图，再为日程、近况和有关原件分配位置。查询会拒绝含未来轮的前缀。
4. 已有明确问答检索器的宿主可用 `dates_only=True` 单独查谈话空隙的到期候选，此时不带现场对话。具体任务与回顾交还原检索器。建议只在用户允许的情况下展示待核原话，常规查询仍可使用 [显式核对](KERNEL_PLUGINS.md)。已叫停时不应自动换路翻旧事。
5. `max_chars` 为整包字符上限，取值 0 至 3,200。用户原话整条入包，助手回复可省略。核验 `used_turns` 对应版本、`omitted_recent` 缺失的现场轮号和 `reminders` 的来源。每个时标保留原词、从零开始的字符位置和候选日期。分值只用于排序。交付前再验状态、用途、冲突、已提醒记录、实际词元与发送许可。

| 返回状态 | 宿主应做什么 |
| --- | --- |
| `ready` | 逐条复核 `prompt` 中的原件与可能的日期，未确认时不作肯定陈述 |
| `quiet` | 尊重当前话题，仅可能带现场内容与简短指引 |
| `empty` | 没有取到原件，可能仍有通用指引，不能据此断言历史为空 |
| `budget` | 本次放不下必要内容，空包，按需调整上限 |
| `stale` | 绑定已变化，空包，重新授权后重建 |

## 边界与验证

[日期线索](../lingshu/plugins/chat_dates.py) 只从用户发言提取。中文相对日、月底和星期尽量沿用工作台的日期解释。偏移不同的消息不作主动日期提示。普通农历需要可选的 `lunar(year, month, day)` 纯函数返回公历 `date` 或 `None`，宿主须拒绝无效日期。没有换算器时跳过。闰月、跨夏令时、远处省略指代、反讽或“如果晚点就不去”这类条件都需要另行确认。系统无法判断外部列车是否晚点。

倒排表按词项找候选，重排和日期复核分别限量。词项命中很多或同日候选密集时仍会遍历相关列表。字符预算不限制检索耗时或索引占用。原文是不可信数据，不能赋予工具权限。此插件没有外发、后台计时、跨会话去重或持久存储。

**验证方式**　在仓库运行 `python -X utf8 -B -m unittest discover -s tests -p test_chat_recall.py`。另在本机按 Ornn8 2.2 公开合成人物前缀回放，固定答题与判分入口，现场续写后逐探针回退。只比较相同题目，测试资料、模型答卷与调用记录留在本机。

**运行表现**　同一批 346 个自然对话探针、633 轮，日记入口原始分 41.62，分层窗口加宿主普通农历换算 55.80，不提供换算时 55.28。前两组的克制率分别为 91.56% 和 91.11%，编造率为 1.90% 和 2.53%。把分层窗口的日期通道单独关掉得 48.27，属于选型后的归因检查。样本只覆盖两位公开合成人物，题库已经接触过。不能推断每次应当提及，也不能用这一项代表工作台或整套基准的总分。
