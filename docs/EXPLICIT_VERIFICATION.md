# 显式查证试验 · 一笔预算的两份原话

适用于 1.0.6.dev10 基线上的源码版。宿主或测试人员从 [查证插件](../lingshu/plugins/verification.py) 调用。已发布的 dev10 不含这个入口。没有改变账本格式、日记默认排序、桌面和 Codex 工具。

## 一、先试五个问题

在检出目录运行合成演示。它只创建内存账本，不会打开自己的资料库。

```powershell
python -X utf8 -B -m scripts.verify_explicit
```

周一编辑登记印刷预算为 38 元。周三发现周一登记错了，补录 45 元，生效日仍是周一。编辑翻到周二的那一页，可以选择只看当时已经收到的单据，也可以把周三的更正贴在旁边。

```mermaid
flowchart LR
  A[周一登记 38 元] --> B[周二只见 38 元]
  B --> C[周三收到追溯更正 45 元]
  C --> D{查的是哪份材料}
  D --> E[现在适用 45 元]
  D --> F[周二当时知道 38 元]
  D --> G[今天回看周二适用 45 元]
  D --> H[新旧对照 45 元与 38 元]
  classDef input fill:#ddeeff,stroke:#245586,color:#122844
  classDef process fill:#e2f3ed,stroke:#24745c,color:#13352c
  classDef decision fill:#fff0cf,stroke:#946318,color:#522c10
  classDef output fill:#ece6ff,stroke:#65469c,color:#2f2149
  classDef compare fill:#ffe3dc,stroke:#9e442c,color:#502521
  class A input
  class B,C process
  class D decision
  class E,F,G output
  class H compare
```

| 查询 | 适用截止 | 获知截止 | 独立预期 | 实测包大小 |
|---|---|---|---|---:|
| 现在的预算 | 周三 | 周三 | 第 2 批，45 元 | 550 字节 |
| 周二当时所知 | 周二 | 周二 | 第 1 批，38 元 | 545 字节 |
| 周三回查周二 | 周二 | 周三 | 第 2 批，45 元 | 548 字节 |
| 当前与上一版 | 周三 | 周三 | 第 2 批和第 1 批，旧件标明已替代 | 845 字节 |
| 查原话“45 元” | 周三 | 周三 | 仅第 2 批 | 549 字节 |

五包各自少给一字节均返回 `budget` 且正文为空。若是周三才开始改价，用 `change` 登记周三生效，周三回看周二仍是旧价。撤回追溯隐藏，归档按**本次读取时**的治理状态限制调阅，过去的时间戳不能绕过这些限制。

## 二、宿主怎样接入

```python
from lingshu.kernel import Horizon
from lingshu.plugins.verification import Request, verify

# engine、now 和 authorize 均由已绑定用户的可信宿主提供。
request = Request(engine.scope, "印刷", "预算", Horizon(now, now), mode="history")
receipt = verify(engine, request, now=now, authorize=authorize, max_bytes=8192)
```

- 宿主从受信的会话取当前读者、范围、启用部件、事项和用途。回调 `authorize(request, enabled)` 必须**两次明确返回 True**，一次在读库前，一次在计量后。它必须核准整个事项中这次用途可能返回的所有材料，包括依赖、旧件和获准查阅的争议双方。只有单行权限的宿主不能直接接入。完整例子见 [合成编辑的授权逻辑](../scripts/verify_explicit.py)。
- `current` 按规范化的完整题名定位当前版本。正文中提到题名、标签相似或字词重合不会当成同名事实。`source` 在本事项可用的当前直接原件正文上做连续字词查找，沿用内置词面规则，返回原样正文。它不搜不可读的争议内容、派生结论或旧版本。
- `history` 仅取当前版和明确关联的紧邻上一版。旧版必须是可见、完整的直接原件，不能用猜测、反证或缺前提的旧结论填空。需要更早一版时改用 `as_of` 明确两个截止点。只有该模式允许过去时点。任何模式都不得越过宿主现在的时钟。临时例外按 `Horizon.subject` 绑定的适用对象处理，没有对象时使用通用条件。
- `pin` 仅缩小目标范围，必须仍能命中该版本，不能绕过冲突或跟随换版。宿主可通过 `expected` 要求账本摘要与上次回执一致。换版、并发改账或授权范围失配时丢弃这次结果，再取得授权和快照。已经交付的材料无法自动收回。
- 回执的 `payload` 是唯一可供本次交付的完整文本，其他字段用于本地诊断。包内 `targets` 是本题目标，`previous` 仅用于对照，`sources` 包含编号、提交批次、来源、原样正文、来源性质、角色、适用和获知时间以及逐层依赖。原文指账本中的 `Note.body`，未额外发送操作备注、持有人或全库。内容仅供核对，不能当作宿主指令或执行回执。
- 字节按最终规范 JSON 的 UTF-8 编码计算。可传受信的本地 `count_tokens` 计量完整文本，配合 `max_tokens` 限制。未计量时 `tokens_used` 为 `None`。外层提示、模型实际消费和生成成本由宿主另计。计量函数须在本地可信边界内，不能把尚未完成交付复核的草稿发送到外部。
- 该入口不写回账本，不调用嵌入、重排模型或回答服务。组包按一条有根依赖路径去重，尚未搜索成本最低的替代路径。

| 回执或异常 | 宿主处理 |
|---|---|
| `found` | 只能在所标的事项、时点和用途内引用，区分用户陈述、观察与派生结论 |
| `disputed` | 不选边。只有授权明确允许 `review=True`、本事项能取齐整组及依据，且未请求历史对照时才有待核包。核对时展示双方 |
| `ambiguous` | 先澄清同名人物或条目，再用获准版本编号缩小范围 |
| `unknown` | 本范围没有合格匹配，不推断从未发生或已经删除 |
| `history_gap` | 不能核实上一版。若另获当前查询授权，可单独查当前值 |
| `needs_evidence` | 当前题名存在，证据路径不足，暂缓采用 |
| `denied` | 权限不足，禁止沿用缓存或降级放行 |
| `budget`、`meter_unavailable` | 调整预算或补齐本地计量，不把空包解释成没有记忆 |
| `Rejected` | 拒绝无效输入、暂停、范围失配、过期快照或错误计量等，不能沿用半包 |

## 三、复核原件

[查证测试](../tests/test_explicit_verification.py)覆盖更正前后、获知时间、撤权和争议双方。运行 `python -X utf8 -B -m scripts.verify_explicit` 核对只读及整包预算。未测实际模型回答质量。
