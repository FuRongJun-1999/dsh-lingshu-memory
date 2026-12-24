# 条件化证据核验

如果一张收货单被两个人转述，新增两件该算几次？若一人说两件，另一人说三件，还能报出总数吗？灵枢按同一业务单号核对原件。实绩完全一致时只算一次，引用报告日较早的一份，同日按出处编号选取。互相矛盾的实绩会留下双方出处并暂缓。

## 从问题找到方法

安装包含本功能的工程版后，可以在没有个人资料库的环境使用。用 `python -I -B -X utf8 -m lingshu` 也能代替下面的 `lingshu1`。首次使用先确认 `skill` 出现在帮助里，早期同版本号的开发包可能没有这个入口。

```sh
lingshu1 skill find "盘点时累计和新增该如何对账"
lingshu1 skill show evidence-v1
lingshu1 skill check evidence-v1
```

`list` 列出内置方法。`find` 在专用内存图书馆检索。`show` 返回方法、五份规则原件、依据路径、可携带清单、使用说明和一份 `example`。这里的 `grounded` 表示能读齐规则原件，它们来自同一份手册。`check` 在接收端实际跑一例成功和五例阻断。

清单和方法页随安装包分发，每次在内存重建，不向个人库写入。`skills --workspace` 仍然检查持有人积累的方法。只有包内固定版本的 Python 程序可执行。导入清单、记忆里的文字及模型给出的代码都不能注册执行器。

## 试算和核稿

下面的示例可以在安装环境直接运行。说话人是仓管，实际入库的人是阿沐。报告期初盘点的消息到得更晚。

```python
from lingshu.plugins.evidence_skill import run

role = {"actor": "阿沐", "action": "入库", "object": "雨衣"}
question = {
    "ask": dict(role, op="balance", returns="quantity", unit="件"),
    "complete": True,
    "records": [
        dict(role, id="r1", event="a", speaker="仓管", reported="2026-06-05",
             text="2026-06-01，阿沐已入库雨衣，累计8件。"),
        dict(role, id="r2", event="b", speaker="仓管", reported="2026-06-04",
             text="2026-06-03，阿沐已入库雨衣，新增2件。"),
    ],
}
receipt = run("evidence-v1", question)
assert receipt["deliverable"] and receipt["result"]["value"] == 10
wrong = dict(question, candidate={"type": "quantity", "value": 10, "unit": "箱"})
assert run("evidence-v1", wrong)["status"] == "mismatch"
```

从终端调用 `lingshu1 skill run evidence-v1 --require-result` 时，将 `question` 对应的单份 UTF-8 JSON 送入标准输入。上限 1 MiB、64 条记录。只有 `deliverable=true` 且 `status=computed` 才读取 `result`。`used` 和 `excluded` 说明采用及排除的出处。`checks` 中 `null` 表示该步还没有执行。`input_sha256` 用于比对输入内容，不能证明身份。

| 结果 | 接下来怎么做 |
| --- | --- |
| `computed` | 按编号核对原件，再决定是否采用。若传入 `candidate`，还要看 `candidate_checked`。 |
| `incomplete` | 依 `reason` 和 `next` 补齐条件。未读取或不能交付的出处不列入 `refs`。 |
| `conflict` | 保留互相矛盾的凭据，另行查证。 |
| `mismatch` | 检查问法、返回类型、数值与单位。去掉 `candidate` 可以单独复算。 |
| `unsupported` | 所问运算或限制超出本版能力。不要删掉限制再作答。 |

默认退出码 0 表示返回了业务回执。`--require-result` 在未得到可交付结果时保留回执并退出 3。格式、未知技能版本等错误退出 2。任何回执均不改变核准状态或授权。

## 怎样准备依据

先写明 `ask`。每次只问一种运算，指定 `op`、`returns`、`actor`、`action`、`object`，有物主再给 `owner`。一条原件对应一个 `id`。同笔业务的复述共用 `event`，独立业务使用不同单号。归属未明、候选不齐、检索截断或缺页时，传 `complete=false`。

| 需求 | `op` → `returns` | 必须核对 |
| --- | --- | --- |
| 当前余额 | `balance` → `quantity` | `unit` 一致。从期初累计按日增减，后续累计用于对账。同日的盘点与变动缺少先后则暂缓。 |
| 纯新增合计 | `sum` → `quantity` | 指定 `unit`。只收逐笔新增，不将累计和减少混入。 |
| 不同成员数 | `count` → `count` | 每条实绩要有成员编号，汇总量不能代替清单。 |
| 发生日期 | `when` → `date` | 对应唯一日期。 |
| 两个动作间隔 | `elapsed` → `days` | `action` 和 `end_action` 分别对应唯一事件，按自然日相减，不计首日。 |
| 谁最早或最晚 | `first` 或 `last` → `person` | 用 `actors` 数组代替 `actor`。2 到 16 人均须有实绩，极值同日并列时暂缓。 |

**原句核对**。用 `text` 提供一条原始单事件回执，如上例。格式、状态词、字段与上限见 `show`。程序按完整句子检查给定角色与字面是否一致，区分 `已`、`计划`、`未`、`待确认`，数量只收非负整数。它无法单凭文字判断是否同名、单号是否真实、原件是否漏交。

**结构化材料**。已有独立记录可用 `fact` 代替 `text`，例如 `{"on":"2026-06-03","state":"done","kind":"add","amount":2,"unit":"件"}`。遇到自由叙述，接收者要保留原话和映射理由。整包只要包含结构化转述就标为 `host_mapped`，程序只核对映射后的条件和计算。不得把不明确的指代、时间或业务单号补成确定值。

## 直接从个人工作台读原件

把一组消息放在专用事项下。先从目录取得当前 `head` 和事项数量，再核对检索结果中的事项名、`matched`、`omitted` 和确切版本。漏项时补读或暂缓。

```sh
lingshu1 catalog --workspace ./demo
lingshu1 find --workspace ./demo --part diary --limit 16 "收货"
```

假设事项是“收货”，两张单的日记版本为 `r1`、`r2`，上文的 `question` 已准备好。通过 `lingshu1 work --workspace ./demo --expected 当前head` 送入以下 `message` 对应的 JSON。把命令中的“当前head”替换成目录返回的值。

```python
mappings = [dict(role, id="r1", event="a"), dict(role, id="r2", event="b")]
message = dict(action="run_skill", event="收货", skill="evidence-v1",
               request=dict(question, records=mappings))
```

- 外层用 `action="run_skill"`、`event="事项名"`、`skill="evidence-v1"` 和 `request`。`request` 沿用上面的问法和覆盖声明。
- `request.records` 必须列齐该事项当前可见、未归档的全部日记消息。每条只传 `id`（确切版本）、`event`（业务单号）、`actor`、`action`、`object` 和可选 `owner`。
- 工作台按原件资格和同一事项的依据包核查，最多 16 条、65,536 字节。直接使用消息的 `body`、`occurred` 日期与 `source` 来源标识。来源标识不能证明现实中的发言人身份。
- 交付前复核快照。旧版、撤回、漏件、争议或跨事项请求不能借此取得部分答案。`complete` 仍由持有人确认，当前资料库范围可能小于现实问题的范围。

本版只在明确调用时运行，不自动接入 DSH、MCP、主动召回或日常聊天。[验证方式和运行表现](STUDIO_EVIDENCE.md#条件化证据核验) · [程序](../lingshu/plugins/evidence_skill.py) · [回归用例](../tests/test_lingshu_evidence_skill.py)
