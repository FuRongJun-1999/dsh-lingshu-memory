# 记忆演化接口 · 从一个输入到一次可检查的结果

[先按图练习](MEMORY_EVOLUTION.md) · [内核与插件](KERNEL_PLUGINS.md) · [运行验算](STUDIO_EVIDENCE.md)

## 一　共用一个请求入口

网页与命令行把同一份输入交给 [`lingshu.workflow.run`](../lingshu/workflow.py)。宿主传入已绑定范围的引擎、核对过的账本摘要和当前时间。面向本地持有人。调用方自行决定是否采纳，接口不会发起外部任务。

```mermaid
flowchart LR
  A[命令行标准输入] --> C[同一份请求]
  B[网页表单] --> C
  C --> D{当前范围和摘要仍匹配吗}
  D -->|否| E[读回当前状态再核对]
  D -->|是| F{是否为明确写操作}
  F -->|否| G[返回只读结果]
  F -->|是| H[重算条件并向账本提交]
  H --> I[返回本批次回执]
  style A fill:#e3f1ff,stroke:#3274ae,color:#103451
  style B fill:#e3f1ff,stroke:#3274ae,color:#103451
  style C fill:#dff3e8,stroke:#30785a,color:#123e2e
  style D fill:#ffeadf,stroke:#c25b2d,color:#672b0f
  style E fill:#efeaff,stroke:#7752ad,color:#3b265d
  style F fill:#fff4cc,stroke:#98721d,color:#44310b
  style G fill:#efeaff,stroke:#7752ad,color:#3b265d
  style H fill:#dff3e8,stroke:#30785a,color:#123e2e
  style I fill:#efeaff,stroke:#7752ad,color:#3b265d
```

**先验证一个只读请求。** 从仓库根目录运行以下独立的 Python 示例。只生成内存示例，打印一条变更候选，不会确认或修改它。

```python
from lingshu.studio.session import Session
from lingshu.workflow import run

studio = Session.practice()
engine = studio.engine()
head = engine.store.read().head
request = {
    "action": "suggest", "event": "读书会",
    "message": "读书会改到周六下午五点，地点还在老书店。",
}
result = run(engine, request, expected=head, now=studio.now())
assert result["candidates"][0]["relation"] == "reschedule"
assert engine.store.read().head == head
print(result["candidates"][0])
```

使用磁盘库时，先运行 `python -B -m lingshu status --workspace DIR` 取得 `head`，将下方命令中的 `DIR` 和 `HEAD` 换成同一个专用目录及刚读回的摘要。在标准输入提供一个 UTF-8 编码的对象，输入结束后从标准输出读取结果。请避免把正文放到命令参数、共享终端历史或外部日志。

```text
python -X utf8 -B -m lingshu work --workspace DIR --expected HEAD
```

```json
{"action":"followups"}
```

若用了自定义 `--project`、`--owner`，各次调用需要保持一致。`--parts diary library contacts` 可缩小到选定部件。命令行的 `work` 输入最多 1 MiB，本机网页请求最多 256 KiB。请求层只接收列出的字段，时间与授权不能由输入补写。写操作都需要本次独用的 `token`，由宿主分配。写入返回 `revision`、`digest`、`ids` 和 `duplicate`。下次可以用这份新的 `digest` 核对最新版本。

遇到写入回执丢失，用 `python -B -m lingshu lookup --workspace DIR --token TOKEN` 查询。`committed` 只说明账本已记下这次操作。`unknown` 不能证明外部结果。请先核对再决定是否重新提交。`work` 不保证在新时间重新提交旧表单能得到原回执。

## 二　输入和输出对照

方括号表示可选字段。词组、目标、步骤和引用在输入中使用数组。需要时间的地方写含时区的完整时刻。`fingerprint` 关联当时所选资料和待核对内容，不能代替身份核验或本人确认。只有下表标有“写”的五行会提交账本。

```mermaid
flowchart TD
  A[消息与事项] --> B[给出变更候选]
  B --> C{人选中目标并确认}
  C --> D[写一批变更]
  D --> E[重新计算待复核列表]
  E --> F[找依据与分层调阅]
  F --> G{原件或试验齐备吗}
  G -->|齐备并经核对| H[可另行保存知识或技能]
  G -->|不齐备| I[保持缺口]
  style A fill:#e3f1ff,stroke:#3274ae,color:#103451
  style B fill:#dff3e8,stroke:#30785a,color:#123e2e
  style C fill:#fff4cc,stroke:#98721d,color:#44310b
  style D fill:#dff3e8,stroke:#30785a,color:#123e2e
  style E fill:#dff3e8,stroke:#30785a,color:#123e2e
  style F fill:#dff3e8,stroke:#30785a,color:#123e2e
  style G fill:#ffeadf,stroke:#c25b2d,color:#672b0f
  style H fill:#efeaff,stroke:#7752ad,color:#3b265d
  style I fill:#efeaff,stroke:#7752ad,color:#3b265d
```

| 操作 `action` | 还需哪些输入 | 能得到什么 |
|---|---|---|
| [`suggest`](../lingshu/plugins/changes.py) | `event, message, [focus, limit]` | `candidates` 含关系、目标、线索、原话片段、排序原因、受影响编号和指纹。`omitted` 是未列出的候选数 |
| `confirm_change` 写 | `event, message, target, fingerprint, token, [title, body, due]` | 重算候选后登记。撤回和结案不填新正文，其余必须写完整标题与正文。原承诺有期限时新承诺也须给出期限 |
| [`trace`](../lingshu/plugins/inquiry.py) | `event, [targets, conditions, related, max_steps, max_depth, max_hits]` | 目标和条件至少填一种。返回地址、各路缺口、查找经过、步数及是否截断 |
| [`collect`](../lingshu/plugins/levels.py) | `event, targets, level, [optional, packing, max_bytes, max_items, max_states, max_tokens]` | `address / original / evidence`。返回实际层次、版本号、可展开的交付内容、完整用量与尝试次数 |
| [`page`](../lingshu/plugins/knowledge.py) | `event` | 同一事项的候选、正式整理条目、版本差异、各套依据现状及来源标识数 |
| `preview_entry` | `event, title, body, paths, [previous, max_bytes]` | 核对所有备选原件。`review` 同时提供证据包和指纹，等待人核对 |
| `publish_entry` 写 | 与预览一致的输入，另加 `fingerprint, token` | 保存新条目或替换 `previous` 指向的现行条目。被替换的版本仍可追查 |
| [`extract_skill`](../lingshu/plugins/assets.py) | `name, version, steps, boundary` | 从通过本地核验的候选提取条件，结合人工填写的步骤和边界，返回 `package, mode, audit, placement` |
| `review_transfer` | `package` | 技能包是完整的 JSON 字符串。接收方另用自己的试验核验。要求 `mode=transfer` 的复核 |
| `pin_skill` 写 | `package, mode, previous, fingerprint, token` | 用同一次预览的 `audit.fingerprint` 保存这一版。使用 `placement.previous`，首次保存明确写 `null`，换版和更新依据时填现行编号 |
| `catalog` | 无 | 按新到旧列出技能版本、边界、依据变化、独立复核和迁移结果 |
| `reevaluate_skill` | `id` | 对 `recheck` 版本用原模式和当前证据再核对，不能自动续用 |
| `export_skill` | `id` | 仅导出当前可用的清单数据和摘要 |
| `use_skill` | `id, version, values` | 输入键是条件名称，值为真、假或未知。仅所需条件全部成立才返回步骤，`executed` 始终为假 |
| [`set_attention`](../lingshu/plugins/attention.py) 写 | `target, preference, deviation, days, token, [previous]` | 在联系人中登记这一版的关注。已有设置时带上其编号。没有偏差读数时写 `null` |
| `clear_attention` 写 | `id, token` | 撤回指定的关注设置，`id` 是设置的编号 |
| `attention` | 无 | 当前可用的设置、目标、期限与已衰减的权重 |
| `compare_attention` | `phrase, [limit, max_bytes]` | 对照相同候选的前后名次、原始分、系数、固定位置和遗漏数。每个部件独立计算限额 |
| `followups` | 无 | 现行知识的复核项与可用前提套数，以及需要重新核对的技能。只读检查，不触发写入 |

### 怎样处理技能复核的返回值

`extract_skill`、`review_transfer` 和 `reevaluate_skill` 共用两项判定。先读 `audit` 看证据。未通过时 `placement` 为空。即便 `audit.status=review`，也要看这一次确认会对版本历史产生什么影响。`placement.current_version` 给出现行版本名，`placement.previous` 给出它的本地编号。版本名只做精确比较，不按数字或字母排序。

| `placement.action` | 界面可以怎样处理 |
|---|---|
| `create` | 等本人确认后首次保存 |
| `replace` | 明示要换下哪一版，确认后另存新版本，旧版可回看 |
| `renew` | 清单和用途不变，重新核对变化后的依据，确认后另存复核记录 |
| `already_saved` | 当前版已经保存，直接回看或试用 |
| `past_version` | 该版已换下，即使试验通过也不提供替换按钮 |
| `new_version_required` | 当前版的条件、步骤、适用边界或用途与提交内容不同，需另设版本并重新验收 |
| `unavailable` | 现行记录不唯一、已归档或格式不可用，先核对当前状态 |

只有前三种可以显示确认框。`pin_skill` 不接收客户端自报的 `placement`，会重新计算。预览基于当前可见记录，账本在提交时还会核对摘要和编号唯一性，撤回隐藏的记录也不能复用原编号。

### 为什么没改账本也可能多出复核待办

比如核验归档技能的一份反例在中午到期。即使账本的版本号没变，下午也不能再借用上午的通过记录。[复核清单](../lingshu/plugins/followups.py)让本机首页的候选和待办共用本次的一轮试验判定。回看过去只列当时的候选。直接调用 `assets.pending(view, learned=...)` 时旧参数仍可传入，核对只采用当前视图。

```mermaid
flowchart LR
    A[本次可见的试验] --> B[按方法与版本核对]
    B --> C[当前候选]
    B --> D{依据仍齐全且与登记时一致}
    D -->|否| E[列入复核待办]
    D -->|是| F[按当前版本核对条件]
    G[接收方自己的用例] --> H[单独重放清单]
    H --> I[报告缺例或反例及覆盖情况]
    classDef source fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef action fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef result fill:#dcfce7,stroke:#15803d,color:#052e16
    classDef gap fill:#ffe4e6,stroke:#be123c,color:#4c0519
    class A,G source
    class B,F,H action
    class C,I result
    class D check
    class E gap
```

[清单格式和独立重放](../lingshu/plugins/skill_package.py)只需要清单文本及接收方的布尔用例。原 `assets.unpack` 和 `assets.replay` 入口继续可用。覆盖通过只说明这些用例符合清单。实际保存仍需本机独立核对，使用步骤仍由持有人决定。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_lingshu_assets.py`。分别让检查材料过期、归档、恢复、撤回或停用所属部件，比较新旧视图。禁用写入工作流后打开首页，在独立进程关掉学习和宿主模块后读包回放。

**运行表现**　Windows、Python 3.12.10 上 12 项通过。此前错误传入过时评估会漏报归档待办，撤回或停用时还可能读取不存在的编号。修订后与独立重算一致。一个方法和版本的首页请求只评估一次。安装包另经 `scripts/verify_evolution.py` 核对 400 张图、800 次移除和 24 组部件配置。未验证真实业务技能是否能跨场景成功。

## 三　边界、反例与停止条件

```mermaid
flowchart LR
  A[准备好的资料] --> B{摘要和当前范围一致吗}
  B -->|否| C[重新读取]
  B -->|是| D[重算版本与依据]
  D --> E{原件和预算都齐备吗}
  E -->|否| F[返回缺口或上限]
  E -->|是| G[供本人核对]
  style A fill:#e3f1ff,stroke:#3274ae,color:#103451
  style B fill:#fff4cc,stroke:#98721d,color:#44310b
  style C fill:#dff3e8,stroke:#30785a,color:#123e2e
  style D fill:#dff3e8,stroke:#30785a,color:#123e2e
  style E fill:#ffeadf,stroke:#c25b2d,color:#672b0f
  style F fill:#efeaff,stroke:#7752ad,color:#3b265d
  style G fill:#efeaff,stroke:#7752ad,color:#3b265d
```

- **识别。** 仅检查当前事项、启用部件中未归档且完整的直接陈述或观察。更正和变更限直接原件。撤回或反证也可针对已有依据的结论。`correct` 更正原生效时间上的说法，`reschedule / update / cancel` 以新的生效时间另记一版，`close` 结束承诺，`withdraw` 限制历史取回，`challenge` 增加反证。`affected` 是保持现有反证不变时可能失去支持的下游条目。`unreadable` 另列仍有支持却失去最后可读路线的条目。两者只覆盖已登记的依赖。
- **追查。** 每个条件可以写成 `{"term":"验收","part":"diary","kind":"event","origin":"observed"}`，只有 `term` 必填。按完整词组在单个标题、正文或标签中匹配，字段约束同时成立。各最多 16 个起点、条件、许可事项。默认 32 步、2 跳、16 条线索，上限各为 512、6、64。`located` 表示已定位目标材料，`leads` 表示条件有线索，`gaps` 表示仍有缺口，`limit` 不能当作查完。
- **跨句说明。** `suggest` 在明确要求本次不记录时返回 `opt_out`。识别到针对这条消息的未核实说明、假设或事后否定时返回 `unconfirmed`。两者都不给候选，不能拿上一段话的指纹继续确认，也不更改之前的任何记录。它们仅是中文建议层的提示。普通编辑器手动保存和底层写入接口不受这项启发式判断限制。
- **调阅。** 最多 16 个必需目标，`optional` 只用于原文层，最多 32 条。默认 8192 字节、16 条、2048 个搜索状态，上限分别为 262144、64、8192。证据层独立限制最多核算 64 套交付内容。按正文费用尝试，不承诺找到交付字节或分词数的全局最小值。字节和条数不够返回 `budget`，搜索未完返回 `limit`。必需材料不齐返回 `blocked`。原文层的 `partial` 只允许缺可选项，`excluded` 与 `oversized` 分别报告不可读和在预算内未选中的编号。
- **原文交付方式。** `packing` 默认 `standard`，先逐条尝试，再合并相同的元数据。原文层还可用 `compact` 尝试按列存储，或用 `conserve` 把每次用量压在这次逐条交付实际会花的额度之内。提供分词器时守住词元数，否则守住字节数。调用者设定的字节、词元、条数上限始终有效。逐条方式装不下必需目标时，`conserve` 返回 `budget`。工作台按字节计量，读原文时默认选 `compact`，勾选限用量后改用 `conserve`。
- **看懂差额。** `baseline` 是在同一输入和上限下逐条交付可装入的 `items`、`bytes_used` 与 `tokens_used`，不适用或装不下时为 `null`。`plain_bytes` 是把本次最终入选的条目逐条展开后的字节数。先前选中的原文会保留，附加原文按输入顺序尝试，不保证数量最多。`encoding` 为 `columns` 时可按列还原，只有所有行两种时间都相同才会用 `same_as` 共用一列。展开结果用于核对。若把展开后的文字再送进模型，需要重新计量。
- **计量。** 只有 Python 调用 `levels.collect(view, request, count_tokens=...)` 能接入宿主分词器。设置分词上限但没有计量器会返回 `meter_unavailable`。按 `levels.expand(packet.encoding, packet.payload)` 展开。用 `levels.verify(engine, request, packet, present=实际内容, now=当前时间)` 重查，计量时需提供相同的分词器。这里的实际内容指尚未展开的完整 `payload`。变更了一个字、版本过期或范围改变，都不能沿用旧确认。
- **知识。** `paths=[["a","b"],["c"]]` 表示前两条同时成立，或第三条独立成立。每次最多核对 16 套、合计 16 条不同的同事项直接原件。默认核对预算 32768 字节。`grounded` 表示全部路线可读，`alternative` 表示还有可读路线，`review` 表示该结论需要复核。对结论本身的反证可使前提齐全的条目进入复核。
- **技能。** [`assets.replay`](../lingshu/plugins/assets.py) 可在不打开资料库的情况下单独验证清单的布尔条件。每个用例按 `(来源编号, 完整布尔输入字典, 实际成功与否)` 提供，外层用元组。接收方仍需登记本地的学习、独立复核和换任务样本。来源编号由宿主负责，程序无法识别同一事实换了编号。清单的文字步骤由人检查，无法由布尔重放证明可行。
- **反馈。** 只对同一版、本人明确提供的有效设置进行排序。设置和技能审批都存为独立的控制记录，不能作为事实引用或写成反证。停用联系人会停止使用关注；停用图书馆会停止保存和调阅知识、技能；停用日记会使依赖日记原件的路线需要复核。已知反证不会随相应部件停用而消失。

**失败后如何处理。** `stale_snapshot / stale_settings` 要求重新获取账本或会话设置。`selection / unreviewed` 要求重新核对目标和预览。`recheck` 要求对本地试验重算。`paused` 要求在工作台恢复后再读写。命令行遇到错误以非零状态退出。完整的临时库流程可运行 `python -X utf8 -B scripts/verify_evolution.py`，查看[验算源码](../scripts/verify_evolution.py)。
