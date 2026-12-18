# 事件关系 · 展览取消了，门票退了吗？

本地试验分支在灵枢 1.0.6.dev10 上增加了「事件关系」。同一次出行里，改期会让旧拼车安排需要重查，取消会让购票进度值得追问。要确认有没有退票，还需要独立的票务原话。

## 一、先在练习库里走一遍

在本分支仓库根目录运行下面的命令，选择「事件关系」，再点「载入出行示例」。练习使用内存里的合成消息，关掉服务后不保留。自己的资料库不会出现载入示例的按钮。

```powershell
python -X utf8 -B -m lingshu studio --open
```

```mermaid
flowchart TD
  m[明天上午九点在南门碰头] --> a[植物展]
  n[和林禾拼车去植物展] --> a
  a --> r[出行安排]
  a --> t[票务]
  a --> g[随行选择]
  r --> r1[已约拼车 · 车费对半分]
  t --> t1[已购票]
  u[另条消息提到林禾] -.归属待核.-> k{是否属于这次出行}
  k -->|确认| t2[票价三十元 · 提到请客]
  k -->|确认| g2[不带团子]
  k -->|排除| b[原话保留 · 不采入分支]
  t --> t2
  g --> g2
  classDef raw fill:#e8f0ff,stroke:#4573aa
  classDef review fill:#fff1d5,stroke:#b27121
  classDef fact fill:#e1f3e9,stroke:#19745d
  class m,n,u raw
  class k,b review
  class a,r1,t1,t2,g2 fact
```

1. **先看依据。** 点「购票进度」。已经有一条原话说门票买好了。另一个摄影展的六十元不能充当植物展票价。
2. **再核对归属。** 紧跟着约定的一句话也提到林禾。先点来源查看整条原文，再选「归入这件事」或「排除这条」。归入后可以看到三十元、请客和不带团子。谁已实际付款仍无从判断。
3. **只问一个问题。** 输入“门票价格是多少”。页面保留同组购票、报价、请客和所选字段的依据。点「查看原件」可主动读完整消息，点「全图」恢复其他分支。
4. **分开确认日历。** 回到主约定，依次点「确认并登记日历」「模拟改期」「确认更新日历」「模拟取消」「确认结案」。模拟只追加消息。每次日历写入都需要单独确认，归属选择不能代替这一步。

| 观察点 | 改期之前 | 改期之后 | 确认取消后 |
| --- | --- | --- | --- |
| 主约定 | 次日九点 | 后天十点 | 日历结案 |
| 拼车与车费 | 约好拼车，费用对半分 | 原安排需重查 | 暂停沿用，未断言车已取消 |
| 购票 | 原话称已购 | 核对适用日期 | 仍显示已购，需核对退票 |
| 票价与请客 | 三十元，有人提到请客 | 核对是否仍适用 | 原报价可回看，不能推断付款或退款 |
| 随行 | 原话称不带团子 | 核对此决定是否仍适用 | 不据此推断实际到场 |

**小结**　把日历、口头安排和执行结果分开。主事件变化会影响接下来该查什么，各分支结论仍要回到自己的来源。

## 二、把任意两份原件连起来

从原件详情点「事件关系」，也可直接选事项和起点。能登记的原件包括日记的消息与事件、图书馆的目标与陈述、联系人的约定与承诺。没有可重建的会合约定，也可以独立使用这张登记图。

```mermaid
flowchart LR
  a[周末出行] -->|包含| b[带上入场凭证]
  b -->|需要| c[核对预约编号]
  a -.- d[附近的餐馆]
  a -.排除.-> e[另一场报价]
  c --> f{原件还能打开吗}
  f -->|能| g[可读 · 验收另查]
  f -->|不能| h[停止下钻 · 保留解除入口]
  style a fill:#dcf1e6,stroke:#19745d
  style f fill:#fff1d5,stroke:#b27121
  style h fill:#f8e5df,stroke:#aa5234
```

| 关系 | 读法 | 核对规则 |
| --- | --- | --- |
| 包含 | 出行包含带凭证 | 子项只有一个直接上级。确认整条原话归属仍需核对题名、场次与当前可见性 |
| 需要 | 带凭证需要核对编号 | 沿箭头继续查前提。找到编号的记录不等于核验已通过 |
| 相关 | 出行与餐馆有关 | 双向展示一跳。同一登记在一张图里只出现一次，不沿相关边继续扩张 |
| 排除 | 这条报价不参与此起点的出行分支 | 保留原话。不会撤回消息、删除记录或改动主日历依据 |

在「已登记的关系」选另一条同事项原件并登记。再次选择同一目标可以更新关系。解除需要再点一次确认，只撤下这条登记。若要反向登记，先解除原关系。原件撤回、归档、停用或换版后，不会把旧关系转接到新版。

「登记路径」最多在当前树上画四层，点节点即可从那里继续查看。下方清单按层展示本次返回的登记。单个事项最多 128 条有效关系。禁止自连、同一对原件重复登记，以及“包含”和“需要”混合成环。

**小结**　这张图记录持有人确认的结构。它可以指出查验路径，不能证明因果、任务完成或所有依赖都已登记。

## 三、哪几条消息可以合在一起

```mermaid
flowchart TD
  a[选定事项与起点版本] --> b{主约定是否唯一}
  b -->|否| c[只看登记关系和缺口]
  b -->|是| d[核对原件角色、题名和当时场次]
  d --> e{有明确关联吗}
  e -->|原话或已确认| f[按字段和随行对象分别复算]
  e -->|紧邻且同伴称呼相同| g[归属待核]
  e -->|已排除或属于别场| h[不作为依据]
  f --> j{同一字段有冲突吗}
  j -->|有| k[保留各方说法 · 暂不定值]
  j -->|无| l[显示原件与变动影响]
  style d fill:#e8f0ff,stroke:#4573aa
  style g fill:#fff1d5,stroke:#b27121
  style k fill:#f8e5df,stroke:#aa5234
  style l fill:#dcf1e6,stroke:#19745d
```

- **选原件。** 自动重建只用同一事项里当前可读、资料完整且没有争议的本人普通消息，跳过转述、拒记和不可用版本。先按[跨消息重建](EVENT_RECONSTRUCTION.md)确定主约定，再检查子项。其他类型的条目只能走明确登记。
- **分场次。** 周一提到“明天的书展”，同日另一条“后天书展门票八十元”不能提供周二票价。改期前的消息按当时计划核对，后续消息按新计划核对。“今天买了明天的门票”要分开交易日期和场次日期。相对日按每条发言的东八区日期解释，问题按本次视图时点解释。
- **保留弱联系。** 没有题名的消息若紧跟主依据、相隔大于零且不超过两分钟、又提到同一同伴称呼，只进入待核。相邻顺序在可用消息中计算。不会再沿待核消息去吸收下一条。称呼不等于联系人身份。
- **逐项更新。** 票价、购退票、请客、拼车、车费、每个随行称呼各有自己的证据。已购到已退等明确进展可更新状态，冲突报价不会按编号或出现次数裁决。明确更正保留旧说法的时间与原文。
- **保护缺口。** 没提取到购票信息，不能说“没买”。“我没买到门票”支持未购票。“正在申请退票”不能证明已退票，退票原话也不能证明款已到账。若问的是另一场、未知类别或无法确认的约定，直接返回缺口。

**小结**　这是有限的中文规则。未登记的别名、隐含指代、同名同日多场、复杂转折及多对象仍可能漏判或误判。含糊时请回看原话。开售时间只留在原件中，当前没有独立的开售提醒。

## 四、把关系接入持有人工作流

```mermaid
flowchart LR
  a[持有人选定原件] --> b[固定账本版本与双时间]
  b --> c[按问题选组]
  c --> d[组装原话、历史和缺口]
  d --> e{整包在预算内吗}
  e -->|否| f[缩小问题或本次扩大预算]
  e -->|是| g[重验版本再交付]
  g -.持有人另行确认.-> h[写入一条管理登记或处理日历]
  style b fill:#e8f0ff,stroke:#4573aa
  style e fill:#fff1d5,stroke:#b27121
  style g fill:#dcf1e6,stroke:#19745d
```

在本机通过 [workflow.run](../lingshu/workflow.py) 调用。每次传入当前账本头 `expected` 和带时区的 `now`。以下编号取自练习示例，先读全图。

```json
{"action":"event_tree","event":"周末看展","message_id":"outing-meet"}
```

收到待核消息后，持有人确认整条原话的归属。写成功后重新取账本头，再查票务。

```json
{"action":"save_event_link","event":"周末看展","source":"outing-meet","target":"outing-price","relation":"contains","previous":null,"token":"review-01"}
```

```json
{"action":"event_tree","event":"周末看展","message_id":"outing-meet","question":"门票价格是多少"}
```

| 接口或字段 | 使用条件与可观察结果 |
| --- | --- |
| `event_tree` | 必填 `event`、`message_id`。可传 `topics`、`question`、`max_bytes`。省略问题查看全图，按问题只返回选中的类别及主活动名、状态 |
| `status` | 全图可返回 `ok` 并在 `appointment.status` 说明主约定的缺口。非约定原件为 `record`。按问题查询会直接返回缺口。无匹配类别或场次不符为 `no_route` |
| `branches` | 交通 `transport`、票务 `tickets`、随行 `company`。每个字段给出状态、值、影响、当前依据和历史。冲突时不填唯一值 |
| `history` 与 `pending` | 字符区间 `[start,end)` 取自原始正文，按 Python 字符计数。附原件编号、批次、发生与获知时刻、关联方式。待核只作线索，不能参与当前结论 |
| `links` | 管理登记编号、方向、深度和可见性。若目标不可用，只保留管理入口，目标编号与题名留空 |
| `save_event_link` | 关系名限 `contains`、`requires`、`related`、`exclude`。新建时 `previous` 必须为 `null`，换版必须提供原登记编号且两端不变 |
| `remove_event_link` | 只传动作、事项、原登记 `id` 和新令牌 `token`。原登记失效要重新查阅 |
| 日历确认 | 仅全图中 `appointment.operation` 可用时，按[确认说明](EVENT_RECONSTRUCTION.md)提交 `confirm_event`。沿用同一题名表、旧约定编号、摘要和重建预算 262144。关系变动后须重新获取摘要 |

**边界与成本**　默认整包 32768 字节，上限 262144，按规范化的返回数据计量。缺一部分就超预算的争议不会被截成一方。工作台可选择仅本次扩大预算。最多扫描 4096 条原话，每条上限 4000 字符，主约定最多 32 条依据，出行分支合计最多 64 条线索，超限返回 `limit`。查一个类别可以减少返回材料，目前仍需核对同一事项的候选消息。

**小结**　只读操作不会改账，管理登记也不能当作事实证据。工作台可显示整条消息，按问题查询仍可能保留同一句里的其他字样。这里没有对外分享权限、自动代理接入、真实身份核验、付款核验或第三方日历同步。

## 五、复验同一批行为

```powershell
python -X utf8 -B -m scripts.verify_event_tree
python -X utf8 -B -m scripts.verify_event_combinations
python -X utf8 -B -m unittest discover -s tests -p test_event_tree.py
python -X utf8 -B scripts/studio_browser.py -k event_tree
```

前三条只用标准库与本项目代码。最后一条需要工作台的浏览器测试环境。

```mermaid
flowchart LR
  a[独立编写合成原话] --> b[逐字段核对与版本重开]
  c[按定义枚举图中的可达关系] --> d[与实际遍历逐条比较]
  b --> e[安装包与浏览器复演]
  d --> e
  e --> f[记录通过、跳过和适用范围]
  style a fill:#e8f0ff,stroke:#4573aa
  style c fill:#e8f0ff,stroke:#4573aa
  style f fill:#dcf1e6,stroke:#19745d
```

| 代码位置 | 验证办法与运行表现 |
| --- | --- |
| [主约定短句](../lingshu/plugins/event_clues.py)与[场次、归属、分支](../lingshu/plugins/event_tree.py) | `test_conditional_scope`、`test_occurrences`、`test_distinct_dates`、`test_pending` 分开假设、会合日、购票日与改期日，确认后复核排除和历史视图 |
| [出行线索](../lingshu/plugins/trip_clues.py) | `test_negation`、`test_competing_claims`、`test_independent_changes`、`test_split_and_exact_quote`、`test_names_and_ambiguity` 逐字段核对否定、冲突、变更、原句和多对象 |
| [登记与遍历](../lingshu/plugins/event_links.py) | `test_nested`、`test_related_is_one_edge`、`test_separate_parent`、`test_bad_topology`、`test_retry`、`test_reopen` 核对跨部件、消重、反查、拒环、重试和三次文件库打开 |
| [调用与边界测试](../tests/test_event_tree.py) | `test_weak_signals`、`test_unavailable`、`test_question_budget`、`test_sources`、`test_limits`、`test_example` 覆盖跨域、缺口、停用、撤回、换版、字节边界和示例隔离 |
| [合成工作台](../lingshu/plugins/event_example.py)与[离线复演](../scripts/verify_event_tree.py) | 在第 9、11、13 版复核日历登记、改期、结案，票务分支始终保留购票原话 |
| [独立组合复算](../scripts/verify_event_combinations.py) | 三个活动名、六种顺序、三种阶段、四种干扰共 216 组。另以 180 张合成图逐起点比较最短距离与登记方向，共 1986 次，全部符合预期 |
| [交互页](../lingshu/studio/event-tree.js)与[浏览器用例](../scripts/studio_browser.py) | `test_event_tree_evidence_calendar`、`test_event_tree_links_mobile`、`test_event_tree_budget_retry` 检查展开路径、全图恢复、更新关系、按问题缩小、日历确认、超预算重查及五个窗口宽度 |

**小结**　这些实验验证已定义的组合和状态转换。它们不能测量真实会话的误关联率，也不代表公开题库成绩或生产可用性。
