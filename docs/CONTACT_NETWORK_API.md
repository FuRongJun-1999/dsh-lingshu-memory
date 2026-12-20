# 联系人关系网 · 接口、适用条件与复跑

[跟随虚构案例操作](CONTACT_NETWORK.md) · [日记与人物的双向索引](PERSON_LIFE_API.md) · [内核和插件](KERNEL_PLUGINS.md) · [完整命令行试验](../scripts/verify_contacts.py)

## 一　先让两个陌生的进程认出同一张卡片

在仓库根目录用 Python 3.11 或更新版本执行下面一段程序。它创建临时资料库，每次读写都新开进程，退出时清除练习资料。注意两张卡都叫叶灯。最后能准确找到送样人，靠的是编号。

```mermaid
flowchart TD
  A["依次保存两张同名卡"] --> B["叶灯 · 排版 · 编号一"]
  A --> C["叶灯 · 装订 · 编号二"]
  B --> D["一次提交亲历与关系"]
  C --> D
  D --> E["新进程核对版本"]
  E --> F["沿箭头找到同一份原文"]
```

```python
import json
import subprocess
import sys
import tempfile
from pathlib import Path


with tempfile.TemporaryDirectory() as folder:
    root = str(Path(folder) / "practice")

    def call(op, *args, body=None):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "lingshu",
             op, "--workspace", root, *args],
            input=json.dumps(body).encode() if body else b"",
            stdout=subprocess.PIPE, check=True,
        )
        return json.loads(result.stdout)

    def work(head, action, **fields):
        return call("work", "--expected", head, body={"action": action, **fields})

    a = work(call("init")["head"], "save_person",
             token="first", name="叶灯", caption="排版")
    b = work(a["digest"], "save_person",
             token="second", name="叶灯", caption="装订")
    left, right = a["ids"][0], b["ids"][0]
    link = work(b["digest"], "save_relation", token="proof",
                left=left, right=right, label="交样", symmetric=False,
                matter="画册", evidence=[], observation="排版员把样书交给装订员。")
    graph = work(link["digest"], "contact_network",
                 start=left, target=right, matter="画册", direction="out")
    assert left != right and graph["status"] == "found"
    assert graph["edges"][0]["evidence"] == [link["ids"][1]]
    print(graph["status"], graph["steps"], graph["edges"][0]["label"])
```

应输出 `found 1 交样`。实际调用 `python -m lingshu work --workspace DIR --expected HEAD` 时，用标准输入提交一份 UTF-8 编码的 JSON 对象。所有动作都要填 `action`。用 `init` 或 `status` 获取最新的 `head`。用 `--parts contacts` 可只开联系人，涉及其他部件的依据需要相应部件可用。

**小结**　写入返回 `revision / digest / duplicate / ids`。下一次使用新的 `digest`。写入结果不确定时先用 `lookup --workspace DIR --token TOKEN` 查原回执。遇到 `stale_snapshot` 先重新读取并核对意图。不要用另一个标记重复提交同一笔。

## 二　把人物、关系和原文分开

```mermaid
flowchart TB
  A["本机使用者明确标注"] --> B["保存人物卡"]
  B --> C["用两张卡建立关系"]
  B --> D["把一份资料关联到此人"]
  C --> E{"所有原文仍然适用吗"}
  E -->|"是"| F["可进入本事项的关系网"]
  E -->|"有变"| G["暂停使用，另行核对"]
  D --> H["自述、互动、承诺或推断"]
  H -.-> I["推断不能作为连线依据"]
```

写入额外要求 `token`，为本次操作选择一个新标记。标记和编号以英文字母或数字开头，其余可用英文字母、数字、下划线、点和短横线，总长不超过 96 个字符。下表中的问号表示可以省略。

| 写动作 | 字段 | 约束与结果 |
|---|---|---|
| `save_person` | `name, caption?, aliases?, previous?` | 姓名和每个别名最多 48 字，备注最多 64 字。别名最多 12 个，卡内归一后不重名。两个同名者有两张卡 |
| `save_relation` | `left, right, matter, label, symmetric, evidence, observation?, until?, previous?` | 两个不同的人物固定编号。关系名最多 32 字。`symmetric` 是布尔值。明确指定一至八个互异原文版本编号。或传空数组和不超过 4000 字的亲历，日记启用时一并提交，`ids` 依次为关系版、日记版。修改关系时保持双方顺序和事项，需继续限期时再传 `until` |
| `pin_contact` | `person, source, previous?` | 明确选择一张人物卡和一份资料版本。同一张卡不能重复关联同一原文。修订时保持人物和事项 |
| `end_relation` | `edition` | 当前生效的关系从现在起结束，结束时刻必须晚于本版开始时刻。早于结束的有效区间仍可回看 |
| `remove_contact` | `edition` | 撤回整条标注的历次版本，含已结束的关系。不会删除日记、替承诺结案或移交责任 |

`id` 指第一版的固定编号，`edition` 是本版编号。传 `previous` 要用当前版编号。修改一张卡时不必重写其他连线。原文则始终引用确切版本。相同事项、端点、方向、归一化关系名与依据集合视为同一条活动关系。对称关系交换左右也算重复。不同的独立依据集合允许并列登记。

可作为连线依据的原文限于日记的 `message / event / feedback`、联系人的 `profile / agreement / preference / promise` 和图书馆的 `claim`。它们须是同一事项、能直接取用、当前没有有效反证的亲历或自述根记录。`profile` 中明确自述的资料归到自述，`promise` 归到承诺，其余直接记录归到互动。推断另列，要求有完整推导、没有反证、每份依赖都通过同事项原文检查。

**小结**　标注使用内核的控制记录，不会给事实多投一票。摘要绑定资料库范围、内容与前版，用来发现错配，不能验证使用者或证明原文含义。普通写入入口不接收这些标注。姓名不授予权限，关系链也不传递信任。

## 三　按事项、时间和预算查找

```mermaid
flowchart TD
  A["选择有效时刻和知晓时刻"] --> B["找出当前可见人物与精确事项"]
  B --> C["逐份核对依据，排除不可用边"]
  C --> D{"指定终点了吗"}
  D -->|"没有"| E["返回邻域，说明是否截断"]
  D -->|"指定了"| F{"按层查找"}
  F -->|"找到"| G["返回一条最短路径"]
  F -->|"预算用尽且有遗漏"| H["只返回起点，仍未查清"]
  F -->|"可达部分已查完"| I["只返回起点，本范围不连通"]
```

命令行的读动作另可传 `valid_at` 和 `known_by`。前者指定想了解的时刻，后者规定最晚使用何时获知的资料。默认均为现在，不能晚于宿主当前时钟。时间用带时区的完整时间串，例如 `2026-02-03T09:00:00+08:00`。失效时刻本身不含在有效区间。已撤回内容不会因选择更早时刻而重新出现。

| 读动作 | 字段 | 返回内容 |
|---|---|---|
| `contact_directory` | `query?` | `people` 含姓名、别名、备注与辨认短号。`matters` 列出可用事项，`review_matters` 补充只有待复核或结束记录的事项。查名只筛选人物 |
| `contact_sources` | `person?` | 原文候选的编号、事项和类别。传入人物后排除已关联资料并允许合格推断 |
| `contact_view` | `person, matter, include_relations?` | 人物、事项、`status / items / relations / review / ended`。`include_relations=false` 省去邻边列表。反证待复核时为 `disputed`，仍可有其他独立关系。否则有直接材料或可用关系为 `known`，只有推断或没有直接依据为 `unknown` |
| `contact_review` | `person, matter, edition` | 显式复核仍看得见的旧标注。`changed` 表示依据有变，`disputed` 表示存在有效反证。重新绑定时主动选择整组依据 |
| `contact_references` | `source, offset?, limit?` | 从原文精确版本反查活动关联与 `more`。偏移从零开始，默认 16 条，最多 64 条。翻页时材料可到期 |
| `contact_network` | `start, matter, target?, direction?` 和下列预算 | `status / nodes / edges / steps / truncated`。保留并列关系和原始箭头，不返回正文 |
| `contact_scene` | 与上相同，另可传 `selected` | 在同一时点返回 `graph / selected / detail / as_of / next_expiry`。选择对象含 `kind`（`person` 或 `relation`）及固定 `id`。选项不在图中时回到中心。点关系由图读出连线，此时 `detail` 为空。刷新时同时考虑可见原文的下次到期和每条连线自身的 `until` |

`matter` 与原文 `event` 精确匹配，最多 96 字。人物详情和查图允许显式传 `null`，得到空事项，不会合并所有事项。`direction` 默认 `both`，也可沿箭头 `out` 或逆向 `in`。对称边始终双向。按步数逐层查找，同长时按经过的关系编号序列选择一条。

| 预算 | 默认值 | 范围 | 计数对象 |
|---|---:|---:|---|
| `max_depth` | 2 | 0 至 6 | 由起点向外的层数 |
| `max_nodes` | 32 | 1 至 128 | 包括起点和查过的旁支人物 |
| `max_edges` | 64 | 0 至 256 | 返回的邻域边数或路径长度 |
| `max_steps` | 256 | 0 至 8192 | 实际检查的不同可用边，含查环和层界检查 |

邻域返回 `neighborhood`，遗漏看 `truncated`。目标查询返回 `found / limit / disconnected`。起点就是终点时零步可达。仅在已查完可达部分时才报告不连通。所谓“不连通”只针对所选事项、版本、范围和方向。

**小结**　预算只控制走图。会话仅复用一份不可变标注的解析结果，每次仍核对原文、反证和期限。准备视图、建索引、排序、读人物资料、访问磁盘和绘制界面的成本另计，不能用步数承诺整体时延。

## 四　怎样检验这些承诺

```mermaid
flowchart LR
  A["独立列举小图"] --> B["对拍方向和最短路径"]
  C["修订、反证、到期和撤回"] --> D["重开进程读同一资料库"]
  E["切换事项、日期、预算和设备宽度"] --> F["在真实浏览器中打开原文"]
  B --> G["与预先写出的结果核对"]
  D --> G
  F --> G
```

在源码根目录运行以下检查。最后一项需要 Playwright 和 Chromium，安装方式见[验证记录](STUDIO_EVIDENCE.md)。命令行脚本不接触已有资料库。

```bash
python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_contact*.py"
python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_network*.py"
python -X utf8 -B -m unittest discover -s tests -p test_contact_boundaries.py
python -X utf8 -B scripts/verify_contacts.py
python -X utf8 -B scripts/studio_browser.py -k network
```

| 必须分开的情况 | 应观察到什么 |
|---|---|
| 一条线的两份共同依据只剩一份，另一条线独立成立 | 第一条暂停，复核时无预选。第二条仍可走 |
| 过去已结束，原文后来又过期 | 能看见的历史标注仍可撤回，标明依据有变，不参加查找 |
| 依据归档、撤回或其部件停用 | 不通过计数、路径、反查或暂停列表展示。已知反证仍会阻止有问题的依据 |
| 改变期限、同名人物切换回看日期、从原文返回一个超出预算的关系 | 不依赖一次新写入才重验。按编号找同一人，超出范围时说明尚未定位 |
| 另一处修改账本后，旧窗口提交或重新预览原文 | 拒绝旧读写。只允许复制本次已改动的文字，不保留旧原文或可提交的选项 |
| 关系拥挤、窄屏或键盘使用 | 可逐行看两端、方向与标签，也可点开原文。关系图仍可能有交叉 |

**验证方式**　[拆装与动作检查](../tests/test_contact_boundaries.py)单独关掉人物经历、关系网或寻路，分别用 `contact_actions.run` 查询联系人与关系、列出可标注的原件、登记并查看一条经历。[原件资格](../lingshu/plugins/contact_sources.py)供关系和经历共用，感受与试验只在经历中放行。另在测试中给动作表加上同形的新名称，验证只有字段说明时不能触发人物详情或撤回。

**运行表现**　Windows、Python 3.12.10 上，拆分前三组操作均因导入其他模块中断。拆分后三组完成，未实现的两个测试动作都明确拒绝，账本版本和传入参数不变。联系人、经历、目录及其拆装测试共 96 项通过。安装包独立执行 `verify_contacts.py`，59 个进程完成核对，共 16 次提交。

**小结**　这些检查使用合成人物和本机单人资料库。没有测试真实身份、多人共享权限、物理擦除或断电恢复。多窗口同时编辑时，请刷新并核对新版本。本机明文资料库和练习空间的边界见[使用教程](MEMORY_STUDIO.md)。
