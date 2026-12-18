# 显式查证试验 · 一笔预算的两份原话

适用于 1.0.6.dev10 基线上的本地试验分支。宿主或测试人员从 [查证插件](../lingshu/plugins/verification.py) 调用。已发布的 dev10 不含这个入口。没有改变账本格式、日记默认排序、桌面和 Codex 工具。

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

## 三、验收与运行表现

基线 `599e774`，Windows x64、Python 3.12.10，使用内存和临时文件库。源码和临时离线构建后安装在全新环境中的 wheel 各通过 13 项专项测试和五问演示。安装包比对了插件字节。没有发布该试验包。

```powershell
python -X utf8 -B -m unittest discover -s tests -p test_explicit_verification.py -v
python -X utf8 -B -m scripts.verify_explicit
python -X utf8 -B scripts/check_all.py
```

下表与 [专项测试](../tests/test_explicit_verification.py) 的函数注释合用。验证方式列中的测试名省略 `test_`。

| 模块与函数 | 验证方式 | 运行表现 |
|---|---|---|
| verification.Request.__post_init__、verify | scope_role_and_revocation、file_reopen_and_stale。错误持有人、只准当前、撤权、并发换版、旧摘要 | 无授权时没有读库，计量中撤权只得到 denied，文件重开后拒绝过期快照 |
| verification._matches | ambiguity_and_pin、no_external_ranker_or_control、conditions_and_dormant_dispute。两位同名者，禁用网络和排序扩展，含同文管理记录、推论和临时例外 | 重名未选边，跨事项钉选未命中，只调阅合格正文，例外到期后按争议处理 |
| verification._history | three_versions_matrix、correction_two_clocks_and_source、reschedule_pending_then_superseded、withdraw_and_archive、no_fabricated_history | 3 种治理选择 × 3 个版本 × 4 个生效日 × 4 个获知日共 144 组符合手写预期，旧件不可见时没有拼出替代原话 |
| verification._review、_assemble | conflicts_all_or_none、shared_roots_and_unsupported。隐藏反证依据、关闭部件、跨事项、两路共享原件 | 完整争议包包含双方和发票，缺一项不交付，依赖共用原件仅出现一次 |
| verification._prepare | meter_and_atomic_history。含中文、引号和换行，按字符计数替身验证计量接口 | 整包等于上限时通过，少一字节或少一个计量单位时无正文。未测实际模型分词 |
| scripts.verify_explicit.main、authorize | 核对五组独立预期并核对读前读后摘要 | 见第一节。只读，五次正常交付和五次预算拒绝均符合预期 |
| test_explicit_verification.note、save、sample、allowed、ask、person、pair、revoke、change 及上列测试方法 | 在九份独立临时变体中逐个改坏时点、归档、二次授权、摘要重验、消歧、全包预算、争议组、事项限制及原件资格 | 九种变体均至少使一项专项断言失败。变体不进入产品源码 |

内存计时使用一个目标和同事项干扰记录，三轮预热后取 30 次，含授权、快照、检索和组包，排除写入。256 条时题名查询与原文查询的第 95 百分位分别为 0.95 和 1.38 毫秒。4096 条时分别为 17.49 和 24.63 毫秒。仅是本机合成读数，未测文件库吞吐、多用户并发或生产环境。

本次未涉及自然对话主动提及、双粒度召回、外部答案质量、模型费用和基准榜单。不能据此推断聊天分数发生变化。
