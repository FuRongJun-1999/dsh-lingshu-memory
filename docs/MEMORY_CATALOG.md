# 在书坊的记录里，找回一页修复日记

[回到工作台](MEMORY_STUDIO.md) · [人物经历树](PERSON_LIFE.md) · [笔记与续接](MEMORY_NOTEBOOK.md) · [核对检索依据](STUDIO_RECALL.md) · [内核与插件](KERNEL_PLUGINS.md)

**练习目标**　昨天看过一本书，记得修复师提到过补纸，却记不清原话。今天想找回记录，又不想混进讨论底片的那一篇。打开练习空间，点侧栏「分类目录」，再点「载入书坊示例」。也可以先从人物经历树载入同一份示例。每次练习只需载入一次。

## 一　从一本书的两张目录卡开始

把书坊的交接簿放在桌上。两位沈青核对缺页的那一页，既能归入「古籍修复」，也能归入「影像资料」。在任何一个抽屉找到目录卡，翻开的都是同一页。选择上层「书坊」时，这一页只数一次。名称相近的「书坊史」属于另一条路径。

```mermaid
flowchart LR
  A[书坊] --> B[古籍修复]
  A --> C[影像资料]
  B --> D[两位沈青核对缺页影像]
  C --> D
  B --> E[晨检补纸接缝]
  classDef input fill:#dbeafe,stroke:#37629b,color:#213f66
  classDef group fill:#dcfce7,stroke:#186b58,color:#155d4e
  classDef result fill:#ede9fe,stroke:#775184,color:#51355f
  class A input
  class B,C group
  class D,E result
```

点「资料夹」里的「书坊」可以看到 6 条记录。点「物品」，按「卷二底片」右侧的减号，还剩 4 条。点上方橙色条件可以撤销排除。点「清空条件」保留关键词，点「清除关键词」保留分类。点侧栏「分类目录」可以重新开始。

## 二　用编号区分同名会话和人物

点「会话」，可以看到两场名叫「修复例会」的讨论。第一场的短号以 `day1` 结尾，第二场以 `day2` 结尾。选第二场，留下两条。再排除「卷二底片」，剩下「晨检补纸接缝」。点标题打开原文，查看参与人物和具体依据。

```mermaid
flowchart LR
  A[两场同名例会] --> B{选哪一场}
  B -->|第二场| C[晨检接缝和校对影像]
  B -->|第一场| D[接书和试作等记录]
  C --> E{排除卷二底片}
  E --> F[晨检补纸接缝]
  style A fill:#dbeafe
  style B fill:#fef3c7
  style C fill:#dcfce7
  style E fill:#fef3c7
  style F fill:#ede9fe
```

在当前日期只选了一场会话时，点「续接会话」可以查看该场全部可见的当前记录，其他检索条件不跟随。若只需保存筛选结果中的某一句，请直接打开那条原文再点「加入笔记」。

再到「人物经历树」选沈青，认准「古籍修复师」。把两个日期都设为示例当天，选「修复」和「旧书修复」，点「筛选」。在顶部输入「旧书修复」并回车，仍应看到两条。换成「影像」则没有符合项。另一位沈青在同一篇原文里的工作不能算到修复师头上。

人物由人物卡、经历标注、资料和关系依据连接，支持在「人物」内查别名。正文提到姓名不会自动建立关联。在全景里，点选的日期、部件和事项可以带入顶部搜索。第一条自动预览的事项不会限制搜索。顶部漏斗允许不填关键词，直接带范围浏览。

## 三　为资料编目

点「记一笔」，展开「整理分类」。已有原文可以先打开，再展开同名区域。选已有会话编号，或新建会话并填写名称。可以为一条记录选多件物品。用途可填「验收，教学」，资料夹路径可填「研究/古籍，教学/示范」。若一项中本来就有逗号，可在逗号前加反斜线，例如 `作者\,译者` 会保存为同一个词。选中多个标签时，同一栏默认满足任意一个，选择「全部满足」可要求同时具备。不同栏需要一起满足，排除项优先。

```mermaid
flowchart TD
  A[原文及其版本] --> B{已有会话或物品吗}
  B -->|有| C[选已有编号]
  B -->|没有| D[新建并取名]
  C --> E[填写用途与资料夹]
  D --> E
  E --> F[保存本版的目录卡]
  F --> G[原文与原有依据保留]
  style A fill:#dbeafe
  style B fill:#fef3c7
  style C fill:#dcfce7
  style D fill:#dcfce7
  style F fill:#dcfce7
  style G fill:#ede9fe
```

| 要找的东西 | 选哪一栏 | 容易混淆的地方 |
|---|---|---|
| 某几天发生的事 | 发生日期 | 北京时间，首尾都算。右上角的日期控制回看时点。「只用当日已知材料」还会限制获知时间 |
| 同一场讨论、同一个实物 | 会话、物品 | 编号用于区分同名对象。来源编号服务于证据去重。会话编号只用于分类 |
| 某个人的一类经历 | 人物、更多条件 → 经历类型 | 两项要落在同一人身上。没有明确联系的记录不能当作此人的经历 |
| 同一事项 | 事项 | 使用完整事项名匹配。填写时请区分同名项目 |
| 项目分类和用途 | 资料夹、用途、标签 | 路径按斜线逐层归类。标签按完整值匹配，包括原标签和补充标签。仅在正文出现的字样不算标签 |
| 清点未分类资料 | 更多条件 → 归类情况 | 按有无资料夹判断。可以已有标签，尚未放进资料夹 |
| 有可读依据的记录 | 只看可用 | 点击「更多条件」也能按部件、记录类别、材料来源、核验状态、留存意愿或来源编号筛选 |

已归档的记录需先移出归档再整理。重新编目只替换本版的目录卡。清空该卡会移除会话、物品、用途、资料夹和补充标签，保留原文自带的标签。更正原文会产生新版本，请确认新版本仍需哪些分类。会话和物品编号在同一资料库内保持原来的含义。即使原部件已停用，或最后一条关联原文已撤回，也不能把旧编号改用作另一个名称。不会自动扫描聊天软件、抓取会话或猜测物品身份。

## 四　保存一个会自行更新的查询

例如先选「用途 → 验收」，再排除「标签 → 印章」，点「保存检索」，取名「待验收的纸张」。以后在「常用检索」打开它，新加入且符合条件的记录也会出现。移除常用检索时，原文和分类都保留。

```mermaid
flowchart LR
  A[保存名称和条件] --> B[再次打开]
  C[新记录和修订] --> D{今天还满足条件吗}
  B --> D
  D -->|满足| E[当前结果]
  D -->|超期或撤回| F[不列入当前结果]
  style A fill:#dbeafe
  style D fill:#fef3c7
  style E fill:#ede9fe
  style F fill:#ffedd5
```

保存检索需要启用图书馆，且处于今天的视图。仅在启用的部件集合与保存时相同的情况下显示。保存的是明确填写的名称、关键词、筛选规则、匹配模式、查看顺序和是否包含归档。日期是固定日期，读取预算沿用当前设置。练习退出即清空，本机资料库重新打开后仍可使用。保存的查询文字和分类会写入本地明文账本，撤回原文不会替你删除独立保存的查询文字。移除查询是逻辑撤回，历史字节仍在。

## 五　筛掉反证时，结论还能用吗

在一场讨论里登记「已收到」，在另一场讨论里从原文点「补充反证」。限定为第一场会话后，列表只显示符合条件的那一方，并提示还有争议材料。切换到「只看可用」，这条有争议的记录不能充当确认。需要核对另一方时，打开原文查看反证，或放宽筛选范围。

```mermaid
flowchart TD
  A[同一时点可见记录和已知反证] --> B[核对原文依赖与争议]
  B --> C[按目录条件选编号]
  C --> D{有关键词吗}
  D -->|无且浏览全部可见| E[按发生时间列目录]
  D -->|有| F[只对选中候选排序]
  F --> G{争议材料在范围外吗}
  G -->|是| H[保留待复核提示]
  G -->|否| I[按条数与字节预算列出]
  E --> J[点开时重新核对并读原文]
  I --> J
  style A fill:#dbeafe
  style B fill:#dcfce7
  style C fill:#dcfce7
  style D fill:#fef3c7
  style G fill:#fef3c7
  style H fill:#ffedd5
  style J fill:#ede9fe
```

目录数字按关键词匹配前的范围统计。切换某一栏时，会考虑其他栏的限制，便于比较有哪些备选。已排除的选项仍能取消。查看「参与排序」可以知道本次交给本机排序程序的条数。检索界面可能因同组争议、来源去重、候选强弱或预算显示不同数量。浏览目录、打开原文和交付证据是三次不同的判断。目录不会授予访问权。

当条件只留下日记时，工作台会跳过其他部件的排序。检索前后的版本核对仍然保留。即使一页都没选中，返回空结果之前也要确认账本没有改变。

## 六　开发者怎样复核

```mermaid
flowchart LR
  A[读同一份已核对的视图] --> B[目录索引取交集]
  A --> C[独立逐条扫描]
  B --> D{编号和数量相同吗}
  C --> D
  D -->|不同| E[输出样本编号与差异]
  D -->|相同| F[复核排序输入和争议边界]
  style A fill:#dbeafe
  style B fill:#dcfce7
  style C fill:#dcfce7
  style D fill:#fef3c7
  style E fill:#ffedd5
  style F fill:#ede9fe
```

[目录插件](../lingshu/plugins/catalog.py)只处理可见目录信息。使用[现有内核](../lingshu/kernel/parts.py)的调用者可以先确定临时偏好的适用对象，再用同一个视图建立条件和检索。以下函数可直接用于已绑定的本机引擎。

```python
from lingshu.kernel import Query
from lingshu.plugins.catalog import Catalog


def lookup(engine, horizon):
    query = Query("旧书修复", inspect=True)
    view = engine.focus(engine.snapshot(horizon), query.phrase)
    if view is None:
        return None  # 多个临时适用对象，需要先消除歧义
    directory = Catalog(view)
    selected = directory.select({
        "include": {"collection": ["书坊"], "purpose": ["验收"]},
        "exclude": {"object": ["demo-film"]},
    })
    return engine.in_view("diary", query, view, within=selected)
```

| 工作台操作 | 输入与返回 |
|---|---|
| `catalog` | 带上当前 `config` 和 `head`。可提供 `filters`、`history`、`at`、`known`。返回目录选项、计数、编号与复核标记 |
| `find` | 关键词、匹配模式、历史范围、预算和可选 `filters`。返回 `ranked` 及命中信息。有筛选时附当前目录 |
| `write` | 可附 `filing`，与新原文在同一批提交。`session` 是含 `id` 和 `name` 的对象，`objects` 是这种对象的列表。`purposes`、`collections`、`tags` 为字符串列表 |
| `catalog_edit` | 仅当前时点，带提交令牌。`input.action` 可用 `refile` 为指定版本编目、`remember` 保存查询、`forget` 移除查询。命令见[实现](../lingshu/plugins/catalog_actions.py) |

`filters` 使用 `since` 和 `through` 限定发生日。`include` 和 `exclude` 每栏接受 1 至 32 个不同值。`all` 指定同栏要求全部满足的字段，适用于人物、经历类型、物品、资料夹、标签和用途。字段名、可接受的值与上下文计数规则见[实现](../lingshu/plugins/catalog.py)。条件错误会拒绝请求。空选择不会放宽为全库。重新启用部件或换版后，旧视图的编号集合不能重用。

目录索引只保留在当前本机服务的内存中。首次构建、核对账本、原文依赖及复核时间状态仍有成本。排序输入减少不代表磁盘读取量或模型费用等比例变化。旧工作台账本可直接打开。首次写入新分类或保存检索之前先备份，`1.0.6.dev1` 遇到这些新记录会拒绝打开并报告 `integrity`。请用新版程序重开，切勿因此清空账本。

```bash
python -X utf8 -B -m unittest discover -s tests -p "test_lingshu_catalog.py"
python -X utf8 -B scripts/verify_catalog.py
python -X utf8 -B scripts/studio_browser.py -k test_catalog
```

[独立扫描](../scripts/verify_catalog.py)比较 128 条合成原文的 1,000 组选择及 1,200 个分类计数。[单元测试](../tests/test_lingshu_catalog.py)还观察排序器实际收到的记录。浏览器测试需已有 Playwright 和 Chromium，普通使用不需要。

借鉴了 [Zotero 的资料夹与标签](https://www.zotero.org/support/collections_and_tags)和[保存检索](https://www.zotero.org/support/searching)，以及[美国国会图书馆的名称规范记录](https://ask.loc.gov/catalog-feedback/faq/428155)所用的身份区分思路。灵枢在本地为同名者和同名物品分配不同编号，支持人物别名。没有接入外部目录，也不宣称符合完整的图书编目交换标准。

## 七　让脚本也先查目录

设想要让助手在一间装满交接簿的屋子里只查验收用的记录。先请它看目录上有哪些分类和各有多少页。确定用途后，再把同一份条件交给检索命令。目录只给编号、分类和复核提示，检索结果才可能包含原文。

```mermaid
flowchart LR
  A[填写分类条件] --> B[浏览目录和计数]
  B --> C{还有候选吗}
  C -->|没有| D[停下或请本人调整条件]
  C -->|有| E[带原条件检索指定部件]
  E --> F[核对命中与待复核材料]
  style A fill:#dbeafe
  style B fill:#dcfce7
  style C fill:#fef3c7
  style D fill:#ffedd5
  style E fill:#dcfce7
  style F fill:#ede9fe
```

在已安装灵枢的环境里，用 `python -m lingshu catalog --workspace 资料库目录` 查找可用编号。练习空间只存在于内存中。以下函数用于默认项目和使用者的本机资料库，假定已经有标为「验收」的日记。两次调用分别读取当时的状态，期间若有人写入，第二次会重新筛选。需要严格使用同一视图时，用上一节的内核接口。

```python
import json
import subprocess
import sys


def find_acceptance(workspace):
    filters = {"include": {"purpose": ["验收"]}}

    def ask(command, *args):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "lingshu", command,
             "--workspace", str(workspace), "--filters-stdin", *args],
            input=json.dumps(filters).encode("utf-8"),
            stdout=subprocess.PIPE, check=True, timeout=30,
        )
        return json.loads(result.stdout)

    directory = ask("catalog")
    if not directory["ids"]:
        return directory, None
    return directory, ask("find", "清单", "--part", "diary", "--limit", "2")
```

`catalog` 和 `find` 都可以用 `--filters-stdin` 从标准输入读取一份筛选对象，输入上限为 1 兆字节。未找到匹配项时保持空结果。条件拼错时命令会报错。`catalog --history` 可以查归档与旧版，`catalog --saved` 才会额外列出常用检索和其中的关键词，仅限当前视图。`find` 沿用原有部件、匹配模式和预算。`--inspect` 仅供本人浏览待复核材料。

需要为已有记录编目时，用 `python -m lingshu work --workspace 资料库目录 --expected 账本摘要`，将以下结构从标准输入传入。请把摘要换成刚读取的 `head`，把原文编号换成实际值，并为每次新操作分配不同的 `token`。重试同一操作才重用原摘要和原标记。

```json
{
  "action": "catalog_edit",
  "token": "file-example-1",
  "input": {
    "action": "refile",
    "id": "diary-example",
    "filing": {
      "session": {"id": "meeting-2", "name": "修复例会"},
      "collections": ["书坊/古籍修复"],
      "purposes": ["验收"]
    }
  }
}
```

`refile` 替换整张目录卡。未填的分类会被移除，`filing` 为空对象时清空已有编目。`submit` 不接受直接写入、撤销或覆盖目录控制记录。`scripts/verify_catalog.py` 还用独立进程复核命令行的筛选、重试、历史、预算和拒绝路径。
