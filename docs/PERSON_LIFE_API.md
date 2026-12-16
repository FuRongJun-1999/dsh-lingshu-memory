# 人物经历树 · 接口、分层和验证

[六节图解](PERSON_LIFE.md)　·　[联系人接口](CONTACT_NETWORK_API.md)　·　[内核与插件](KERNEL_PLUGINS.md)　·　[跨进程验收](../scripts/verify_lives.py)

## 一　先跑一遍两人共用原文的最小例子

目标是让两位同名人物分别以“校核人”和“摄影人”出现在同一篇日记里。下例只用内存，需 Python 3.11 或更新版本。在仓库根目录运行，或在已安装的环境中运行。

```mermaid
flowchart TD
  A["两张独立的同名卡"]:::input --> B{"批次是否仍是当前版本"}:::decide
  B -->|是| C["提交一篇原文和两份标注"]:::work
  B -->|否| D["刷新后核对草稿"]:::check
  C --> E["按人物查一天"]:::out
  C --> F["按原文反查两人"]:::out
  classDef input fill:#e7f1ff,stroke:#4371a3,color:#173c66
  classDef decide fill:#fff3c8,stroke:#a67c20,color:#5b3d0d
  classDef work fill:#e2f4eb,stroke:#27846d,color:#104c3d
  classDef out fill:#f2e9fc,stroke:#8464a3,color:#48305e
  classDef check fill:#ffe8dc,stroke:#b4653e,color:#6f310d
```

```python
from datetime import datetime, timedelta, timezone

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Engine, Scope
from lingshu.plugins.search import builtins
from lingshu.workflow import run

scope = Scope("practice", "reader")
store = MemoryStore(scope)
engine = Engine(store, scope, builtins())
now = datetime(2026, 1, 3, 10, tzinfo=timezone(timedelta(hours=8)))


def ask(action, **fields):
    return run(engine, {"action": action, **fields}, expected=store.read().head, now=now)


a = ask("save_person", name="沈青", caption="修复师", token="first")["ids"][0]
b = ask("save_person", name="沈青", caption="摄影人", token="second")["ids"][0]
receipt = ask(
    "record_experience", token="third", title="校对影像", matter="修复",
    body="一人翻页，一人核对底片。", occurred="2026-01-01T16:00:00+00:00",
    origin="observed", topic="校对",
    participants=[{"person": a, "role": "校核人"}, {"person": b, "role": "摄影人"}],
)
source, label_a, label_b = receipt["ids"]
ask("save_experience", person=b, source=source, role="摄影人",
    topic="影像", previous=label_b, token="fourth")
one = ask("person_life", person=a, since="2026-01-02", through="2026-01-02")
other = ask("person_life", person=b, group="topic", locate=source, limit=1)
two = ask("life_people", source=source)
assert one["rows"][0]["edition"] == label_a and "body" not in one["rows"][0]
assert other["located"] and other["rows"][0]["source"] == source
assert one["rows"][0]["topic"] == "校对" and other["rows"][0]["topic"] == "影像"
print(one["rows"][0]["day"], one["total"], two["total"])
```

**小结**　预期输出为 `2026-01-02 1 2`。原文按北京时间归入二日，三日才登记。一次写入须持有读到的账本头。示例在一个进程中顺序操作，多窗口应保存当时的版本，遇到变化后重读并核对。不可直接换用最新版本重交旧草稿。

## 二　写入需要哪些条件

命令行使用 `python -X utf8 -B -m lingshu work --workspace <专用目录> --expected <账本头>`，从标准输入读取一份含 `action` 的对象。写入还需唯一的 `token`。工作台经 `Session.request` 的 `work` 转交相同命令。主体由本机单人会话限定。

```mermaid
flowchart TD
  A["本机持有人的操作"]:::input --> B{"新日记还是已有原文"}:::decide
  B -->|新日记| C["核对时间、来源和一至十六人"]:::work
  B -->|已有原文| D["核对可见版本、人物和前版标注"]:::work
  C --> E["内核整批提交"]:::out
  D --> E
  D -->|原版不再可用| F["保留待复核状态"]:::check
  classDef input fill:#e7f1ff,stroke:#4371a3,color:#173c66
  classDef decide fill:#fff3c8,stroke:#a67c20,color:#5b3d0d
  classDef work fill:#e2f4eb,stroke:#27846d,color:#104c3d
  classDef out fill:#f2e9fc,stroke:#8464a3,color:#48305e
  classDef check fill:#ffe8dc,stroke:#b4653e,color:#6f310d
```

| 操作 | 输入 | 结果与边界 |
|---|---|---|
| `record_experience` | `title, body, matter, occurred, origin, topic, participants` | `origin` 取 `observed` 或 `stated`。`occurred` 带时区且不晚于当前时刻。每位参与者只给 `person, role`。返回 `ids` 首项为日记原文版本，其后按顺序为标注版本。任一人不合要求整批不写 |
| `save_experience` | `person, source, role, topic, previous?` | 新增或修订一人的标注。`source` 是原文的确切版本编号，取自查询结果的 `source` 或原始记录的 `id`。不要传原始记录的出处字段。`previous` 是当前标注版本。换绑须保持人物和事项。每人每个原文版本仅一份手工标注 |
| `remove_contact` | `edition` | 复用联系人撤回操作。传标注版号会撤回这条标注的各版。传人物卡、资料或关系的版号会操作相应对象，调用前须区分 |
| `life_example` | 仅工作台练习空间，`op, config, head, token` | 三个内置部件启用时，一次载入四张人物卡、九份原文、十五份标注、三份资料关联、两条关系。使用专用编号，不能重复载入 |

标题和事项各至多 96 字，正文至多 16000 字。类型至多 32 字，角色至多 24 字。“待核推断”保留给系统。标题、事项、角色和类型为单行，首尾不得留空。类型和角色只是整理用的文字。控制记录不能充当证据、授予权限或更改责任。姓名、别名与正文均不用于自动配对。

**小结**　新日记需要日记与联系人部件。给已有资料补标注需要联系人及该资料实际所属部件。日记的感受和试验须是直接可读的原始记录，可以单独归入人物树，这条操作不扩大[关系网可用的连线依据](CONTACT_NETWORK_API.md)。

## 三　怎样得到一页可复查的经历

读取走工作台的 `contact_read` 或命令行的 `work`。下表中的四项都只读，支持 `offset` 和 `limit`。默认从零开始取四十条，单次上限一百条。工作台每页取二十四条经历。所有编号均来自当前工作区，读取仍须核对账本头。

```mermaid
flowchart TD
  A["指定人物、时间和已启用部件"]:::input --> B["内核重建当时视图"]:::work
  B --> C{"原文版本还可读吗"}:::decide
  C -->|可读| D["按人物和版本合并收录依据"]:::work
  D --> E["先筛选分组，再确定所在页"]:::work
  E --> F["补入本页角色、关系与同篇人物"]:::out
  C -->|不适用| G["复核或隐藏"]:::check
  classDef input fill:#e7f1ff,stroke:#4371a3,color:#173c66
  classDef decide fill:#fff3c8,stroke:#a67c20,color:#5b3d0d
  classDef work fill:#e2f4eb,stroke:#27846d,color:#104c3d
  classDef out fill:#f2e9fc,stroke:#8464a3,color:#48305e
  classDef check fill:#ffe8dc,stroke:#b4653e,color:#6f310d
```

| 读取操作 | 必需参数 | 可选参数和主要结果 |
|---|---|---|
| `person_life` | `person` 为固定人物编号 | `group=day` 或 `topic`，`order=desc` 或 `asc`。`since, through` 为含两端的北京时间日期。`matter, topic` 精确筛选。`include_inferences` 默认关闭。`locate` 指定原文版本，若仍匹配，自动返回包含它的整页 |
| `life_people` | `source` | 反查 `people` 和 `assignable`。每人有独立的角色、类型和可选标注版号。推断只能反查，不能转成手工标注 |
| `life_sources` | 无 | `query` 在标题和事项中查找。`matter` 可精确限制事项。只列可标注的原文版本，不返回正文。按发生时刻从新到旧选取 |
| `life_review` | `person` | 列出尚可核对的手工标注。`disputed` 表示原文有反证，`changed` 包括换版、到期等不能继续取用的情况。关系和资料的复核使用 `contact_review` |

`person_life` 返回的 `available`、`topics`、`matters` 体现当前人物和推断开关下的筛选前范围。`total, days, topic_counts, first, last` 跨越筛选后的全部页。`more` 表示还有后页。`partial_start, partial_end` 仅指同日同类型的组跨过页边。`located` 未请求时为空，未命中时为假，不能据此区分原文不存在与当前不可用。`inferences` 和 `pending` 是该人物待核推断、待复核手工标注的总数，两者分开。

树的日期优先顺序为日期、类型、时刻、原文编号。类型优先顺序为类型、日期、时刻、原文编号。日期和时刻随选项倒序或正序，类型与同刻编号保持字符顺序。每条记录的 `role` 为手工角色，`roles` 汇总手工、资料、关系所产生的角色。`role_count, link_count, peer_count` 给出各自总数，`roles, links, peers` 最多各十六项。超出时用 `life_people` 或 `contact_references` 按原文分页。关系清单包含这篇原文关联的所有可见关系，使用时核对双方编号。

**小结**　日历页不携带正文，打开原文时另取详情。系统仍需重建可见视图，查询总数和筛选范围仍有扫描开销。分页约束的是展示和单页展开量，不能据此承诺固定的读取时间或内存。

## 四　推断、过期和撤回怎样影响结果

把一次补录分成三个问题。事发生在哪天，什么时候知道，今天是否还允许沿这条线取用。命令行可对只读操作传 `valid_at, known_by`，均为不晚于现在的带时区时间。工作台使用 `at, known` 选择自然日。日期筛选只作用于已选定的视图。

```mermaid
flowchart TD
  A["一份原文"]:::input --> B{"关联来自哪里"}:::decide
  B -->|手工标注| C["原文换版后只列待复核"]:::check
  B -->|人物卡资料| D["推断单列，默认关闭"]:::work
  B -->|关系线| E["逐一核对所引的全部原文"]:::work
  E --> F["任何一项到期就重算"]:::check
  A --> G["当前撤回或归档优先"]:::out
  classDef input fill:#e7f1ff,stroke:#4371a3,color:#173c66
  classDef decide fill:#fff3c8,stroke:#a67c20,color:#5b3d0d
  classDef work fill:#e2f4eb,stroke:#27846d,color:#104c3d
  classDef out fill:#f2e9fc,stroke:#8464a3,color:#48305e
  classDef check fill:#ffe8dc,stroke:#b4653e,color:#6f310d
```

- 人物树复用[关系网](../lingshu/plugins/network.py)核验过的资料和生效关系。关系引了两份原文，其中任何一份失效，这条关系在两篇原文上的角色都会消失。其他有效标注继续保留。
- `as_of` 给出当前观察时刻。`next_expiry` 提示可见原文、推断依据、关系及共同依据的最近期限。即使账本头未变化也要在到期后重查。它不预测未来会新增或恢复什么。
- 手工标注只能绑定可用的直接记录。推断须由人物卡明确关联，并有完整可核对的同事项依据。关联某人的自述不证明那个人就是发言者。
- 当前归档、撤回、停用及缺少人物卡都能阻断导航。旧标注不会自行指向新原文。不得把“没列出来”当成“从未发生”。

**小结**　写入前核对最新状态。`stale_snapshot` 表示账本已变化，`stale_target` 表示所选标注已变化，`wrong_lineage` 表示跨人或跨事项，`duplicate_experience` 表示该人已经标注过同一版原文。重新核对后再决定下一步。

## 五　复跑和定位问题

```mermaid
flowchart TD
  A["临时合成库"]:::input --> B["单元测试核对规则"]:::work
  A --> C["每次另起进程重开资料"]:::work
  A --> D["浏览器操作两位同名人物"]:::work
  B --> E{"三条路径的预期都满足吗"}:::decide
  C --> E
  D --> E
  E -->|否| F["回到相应输入和原文版本"]:::check
  E -->|是| G["支持本地单人预览的结论"]:::out
  classDef input fill:#e7f1ff,stroke:#4371a3,color:#173c66
  classDef decide fill:#fff3c8,stroke:#a67c20,color:#5b3d0d
  classDef work fill:#e2f4eb,stroke:#27846d,color:#104c3d
  classDef out fill:#f2e9fc,stroke:#8464a3,color:#48305e
  classDef check fill:#ffe8dc,stroke:#b4653e,color:#6f310d
```

```bash
python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_biography.py"
python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_life*.py"
python -X utf8 -B scripts/verify_lives.py
python -X utf8 -B scripts/studio_browser.py -k test_life
```

浏览器测试另需 Playwright 和 Chromium。验安装包时，先在单独环境安装构建出的轮子，再给后两个脚本的解释器加 `-I`。命令行脚本在临时库中核对补录、分页、同名人物、原文换版、推断、争议和撤回。它在不同进程中共用一个临时目录，不读用户资料。浏览器测试还覆盖迟到的原文响应、待提交草稿和短时失效。

| 要改的规则 | 入口与反例 |
|---|---|
| 人物标注与原子保存 | [写入逻辑](../lingshu/plugins/life_events.py) · [同一人不能重复参加](../tests/test_lingshu_biography.py) |
| 归日、排序和定位 | [日历切片](../lingshu/plugins/life_calendar.py) · [午夜、闰日和跨页](../tests/test_lingshu_life_calendar.py) |
| 多来源与双向核对 | [人物索引](../lingshu/plugins/biography.py) · [旧关系与新标注](../tests/test_lingshu_life_example.py) |
| 表单、跳转和迟到响应 | [工作台](../lingshu/studio/life.js) · [浏览器验证](../scripts/studio_browser.py) |

**小结**　这套测试检查的是确定性索引与本机操作。它没有评估自然语言识人、真实人物身份、多人授权、掉电恢复或生产服务。
