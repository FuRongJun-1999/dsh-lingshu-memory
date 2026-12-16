# 从一句重要的原话，到下次接着做

[工作台](MEMORY_STUDIO.md) · [分类目录](MEMORY_CATALOG.md) · [内核与插件](KERNEL_PLUGINS.md) · [实测与复跑](STUDIO_EVIDENCE.md)

**练习目标**　从两场同名会议里摘出一句观察，另写自己的判断。第二天能翻回那一句，知道还有几条没读，带着待查问题进入一场新对话。

首次写入笔记或阅读位置前，请先关闭旧服务并备份整个资料库。`1.0.6.dev4` 沿用 `dev3` 的笔记格式，也能读取 `1.0.6.dev2` 工作台账本。写入这两类新记录后，`1.0.6.dev2` 无法识别，会拒绝打开。建议先用「进入练习」。练习内容在结束本机服务时清空。

## 一　把铅笔划线留在原来那一页

打开「分类目录」并载入书坊示例。展开「会话」，选编号末尾为 `day2` 的「修复例会」，打开「晨检补纸接缝」。划选「沈师傅用侧光复查」，点「加入笔记」。先看引用框，再点「保存笔记」。不划选会引用整条。原文很长时，划选后按钮会留在屏幕上。

```mermaid
flowchart LR
  A[第二场修复例会] --> B{划选了原文吗}
  B -->|是| C[核对所选片段]
  B -->|否| D[预览整条原文]
  C --> E[保存位置和个人批注]
  D --> E
  E --> F[回到原文并高亮]
  classDef input fill:#dbeafe,stroke:#37629b,color:#213f66
  classDef judge fill:#fef3c7,stroke:#975b20,color:#624223
  classDef check fill:#ede9fe,stroke:#775184,color:#51355f
  classDef output fill:#dcfce7,stroke:#186b58,color:#155d4e
  class A input
  class B judge
  class C,D check
  class E,F output
```

回到详情，点「查看笔记」，再点「回到原文」。同一句出现在两处时，黄色高亮应落在你选的那处。对应页码由原文版本、来源编号、字符起止位置和完整原件摘要共同确定。保存时逐字比对，回读时重新核对摘要。再次收藏同一位置会提示你去编辑原来的笔记。

**小结**　一次划线只多了一张索引卡。原文不被改写，证据也不会多算一份。

## 二　把原话、出处和自己的理解分开

像在书页旁贴一张便笺。选「进展」，在「出处补充」填「修复簿第七页」，在「为什么值得记」填「只试过一张样片」，在「下一步」填「用侧光复查卷二」。也可以只保留引文。笔记可按要点、目标、约束、进展、待确认和下一步筛选。

```mermaid
flowchart TD
  A[日记原文] --> B[版本和来源编号]
  B --> C[逐字引文]
  D[本人填写] --> E[出处补充与批注]
  D --> F[下次要核对的问题]
  C --> G[一张笔记卡]
  E --> G
  F --> G
  G --> H{点开哪一项}
  H -->|核对| A
  H -->|跟进| I[只更新笔记状态]
  style A fill:#dbeafe
  style D fill:#dbeafe
  style C fill:#ede9fe
  style H fill:#fef3c7
  style G fill:#dcfce7
  style I fill:#dcfce7
```

「笔记与续接」里的搜索框能查标题、事项、来源编号、所选原话、补充出处、批注和下一步。顶部搜索框仍用来查原文。从单场会话进入顶部搜索会保留会话范围。「标为已处理」只停止跟进这条便笺，原有承诺仍需单独结案。

**小结**　心得留在笔记里。若要把心得正式整理成知识，请到「记忆演化」核对原始依据。

## 三　从聊天窗口外带进一段资料

点「摘录外部内容」。粘贴希望保存的那几句话，写清来源，例如「馆员手记，第二册第十二页」。可以选已有会话，或新建会话。若暂时没有合适的归属，先保存，随后用「归入会话」给原文和当前笔记编目。

```mermaid
flowchart LR
  A[粘贴片段] --> B{已注明出处吗}
  B -->|没有| C[请补充]
  B -->|有| D[原话按转述记入日记]
  D --> E[可选的会话归类]
  E --> F[保存带出处的笔记]
  F --> G{是否手动允许带出转述}
  G -->|没有| H[续接单保留跳过原因]
  G -->|允许| I[标明尚未核实]
  style A fill:#dbeafe
  style B fill:#fef3c7
  style G fill:#fef3c7
  style D fill:#ede9fe
  style F fill:#dcfce7
  style I fill:#ede9fe
```

日记原文、可选的会话分类与笔记在同一批保存。时间取本次录入时刻。对方真实发言时间可以写入自填出处。程序没有连接聊天软件，不会抓取网页、登录账户或自动核验自填网址。「移除」只撤回笔记，另存的日记原文仍在。如需隐藏原文，另到详情选择「撤回」。

**小结**　本人转述可以帮助找线索。即使手动带入续接单，它仍挂着「尚未核实」的标记。

## 四　用书签记住读到哪里

在「笔记与续接」选第二场「修复例会」，点「会话记录」。在「晨检补纸接缝」旁点「读到这里」。回到这场会话，应看见后面还有一条。点「接着读」从书签处展开。阅读位置要自己标记，翻页不会擅自把记录算作已读。

```mermaid
flowchart TD
  A[两场同名会议] --> B{核对会话编号}
  B --> C[第一场的书签]
  B --> D[第二场的书签]
  D --> E{原记录还在本场且当前可见吗}
  E -->|是| F[定位原处并数后续记录]
  E -->|否| G[本次不显示书签]
  F --> H[继续读或写下后续]
  style A fill:#dbeafe
  style B fill:#fef3c7
  style E fill:#ede9fe
  style F fill:#dcfce7
  style G fill:#fee2e2
  style H fill:#dcfce7
```

「在本会话记一笔」打开普通记录表，预选当前会话，适合写下今天亲眼看到的结果。「接着记」用于从外面粘贴后续消息。会话记录按原文入库顺序排列，同批按写入次序排列。后续条数指当前位置之后仍可见的记录，不能证明你真的读过哪些。

**小结**　阅读位置和重点笔记可以单独使用。对没有笔记的会话，也可以先夹一张书签。

## 五　决定带多少内容去下一场对话

在「重点笔记」中勾选希望带走的条目，点「生成续接单」。未勾选时只取当前页。预览会注明范围。切换会话或重新筛选会清除选择。按需勾选「带上未核实的消息转述」，先看带入条数、未带入的原因和字节数。核对完再复制，或下载 Markdown 文件。

```mermaid
flowchart LR
  A[选定一场会话] --> B[勾选的笔记或当前页]
  B --> C{当前允许带出吗}
  C -->|待核或已处理| D[列出跳过原因]
  C -->|允许| E{完整引文与出处是否放得下}
  E -->|否| D
  E -->|是| F[生成本地预览]
  F --> G{复制前再次核对}
  G -->|已变化| H[停止并重新核对]
  G -->|一致| I[由本人复制或下载]
  style A fill:#dbeafe
  style C fill:#fef3c7
  style E fill:#fef3c7
  style F fill:#dcfce7
  style G fill:#ede9fe
  style H fill:#fee2e2
  style I fill:#dcfce7
```

按最近修改优先，逐条装入。预算按完整文件的 UTF-8 字节计算，含标题、提醒、出处、引文、批注和建议。放不下的条目整条跳过，继续尝试后面的短条目。没有合适材料时禁用复制和下载。发给别人或贴进模型前，请先检查隐私。历史指令只供回顾，执行前还要确认现状和授权。

**小结**　续接单是人工交接材料。工作台不启动模型，不自动发送，也不能撤回已经复制走的文字。

## 六　来源发生变化怎么办

假设昨天记录「已完成」，今天更正为「仅完成样片」。回看昨天的笔记，你仍需要知道当初引用了哪一句，但今天不能按旧进度继续安排工作。

```mermaid
flowchart TD
  A[按编号回查原文] --> B{本版原文还可见吗}
  B -->|撤回或部件停用| C[隐藏关联笔记与阅读位置]
  B -->|可见| D{仍在原会话吗}
  D -->|否| E[在全部笔记中等待确认新归属]
  D -->|是| F{仍可调阅且依据可用吗}
  F -->|更正 归档 到期 争议| G[保留核对入口，停止带出]
  F -->|是| H[由本人选择是否带出]
  style A fill:#dbeafe
  style B fill:#fef3c7
  style D fill:#fef3c7
  style F fill:#ede9fe
  style C fill:#fee2e2
  style G fill:#fee2e2
  style H fill:#dcfce7
```

原文改版后，旧笔记仍指向旧版。需要引用新版时，请重新划选。更换会话归属后，旧批注不自动加入新会话，核对后再点「确认新归属」。资料库按本机单人使用设计，停用、归档和逻辑撤回都不会物理擦除账本历史。回看过去的日期时，请回到今天再使用笔记。

**小结**　是否值得记、是否已有依据、是否允许带入下一次工作，各自独立判断。

## 七　让本机程序也能续接

工作台和命令行共用 [工作流](../lingshu/workflow.py)。图书馆插件保存私有批注和书签。关掉图书馆后，日记和联系人仍可查原文。粘贴外部摘录还需启用日记。需要按会话浏览时要有对应的会话分类。

```mermaid
flowchart LR
  A[桌面工作台或命令行] --> B[核对当前版本与可用部件]
  B --> C{操作类型}
  C -->|保存| D[核对原话和范围]
  D --> E[一次追加到本机账本]
  C -->|回看| F[取原件和有效批注]
  F --> G[按会话定位或生成续接单]
  G --> H[返回前重新核对版本]
  style A fill:#dbeafe
  style B fill:#ede9fe
  style C fill:#fef3c7
  style E fill:#dcfce7
  style H fill:#ede9fe
```

向 `python -m lingshu work --workspace 资料库目录 --expected 当前摘要` 的标准输入提交一个 JSON 对象。先用 `python -m lingshu status --workspace 资料库目录` 取得 `head`。写入成功后用回执中的 `digest` 继续。一项写操作分配一个独立的 `token`，只有原样重试才复用原标记与原摘要。

| 请求 | 必要输入与结果 |
|---|---|
| `notebook` | 可按 `session`、`target`、`phrase`、`category`、`state` 筛选。`offset` 为笔记偏移，`start` 为会话记录偏移，`limit` 为每页 1 至 50 条。返回会话清单、笔记卡、位置及记录窗口 |
| `notebook_edit` | 传 `token` 与 `input`。下表中的操作放在 `input.action` |
| `resume_session` | 必填会话编号 `session`。可传 `selected` 指定至多 50 个当前笔记编号，空列表不选任何条。命令行省略此项时检查整场。`limit` 默认 12，最多 50。`max_bytes` 默认 16384，最多 262144。`include_retold` 默认关闭。返回 `included`、`omitted`、`bytes` 和 `markdown` |

| 操作 | 输入 |
|---|---|
| `clip` | 原文版本 `target`、从零开始的 Unicode 码点位置 `start`、连续原话 `quote`。可附 `comment` 与会话对象 `session` |
| `paste` | `title`、`body`、`comment.locator`，会话对象可选 |
| `edit` | 当前笔记 `id` 和整份 `comment`，未提供的批注字段恢复默认值。尚未归类时可附会话对象 |
| `forget`、`rebind` | 用当前笔记 `id` 分别撤回笔记或明确接受当前会话归属 |
| `mark`、`unmark` | 传会话编号 `session`。标记时还要传同一会话内的原文版本 `target` |

下面是一份合成摘录。`clip` 和 `paste` 的会话对象都使用稳定编号和显示名。`comment` 的类型可选 `key`、`goal`、`constraint`、`progress`、`question`、`next`。笔记筛选状态为 `all`、`open`、`done`、`review`。

```json
{
  "action": "notebook_edit",
  "token": "book-1",
  "input": {
    "action": "paste",
    "title": "晨检来信",
    "body": "接缝干后平整，建议复查。",
    "session": {"id": "check-1", "name": "修复例会"},
    "comment": {
      "category": "question",
      "locator": "练习资料，来信第一段",
      "remark": "只检查了样本",
      "follow": "核对卷二",
      "done": false
    }
  }
}
```

保存后发 `{"action":"notebook","session":"check-1"}` 查看。发 `{"action":"resume_session","session":"check-1"}` 会看到这份转述被跳过。确认想带上转述后才传 `"include_retold":true`。

**小结**　用 [独立复跑脚本](../scripts/verify_notebook.py) 检查字符定位、跨进程续接与撤回。交互思路参考 [LLMnotBook 的引文和跨会话进度说明](https://github.com/TanPowasd/LLMnotBook#readme)。灵枢的续接范围由使用者选择和标记，未接入该项目的宿主、授权或模型问答。
