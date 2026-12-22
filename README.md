# 灵枢记忆 · 1.0 工程开发仓库

**[官方门户与下载](https://github.com/FuRongJun-1999/dsh-memory)** · [安装、升级和回退](docs/UPGRADE.md) · [当前架构](docs/ARCHITECTURE_1.0.md) · [提交改进](CONTRIBUTING.md)

**从一张图找回一件事。** 日记保存经历，图书馆整理方法和结论，联系人记录人物与约定。在全景里选「周报交接」，就能同时看到昨天的承诺、今天的回执和交付依据。

灵枢为 AI Agent 提供可追溯、可复核的本地长期记忆。旧版 Markdown 原件可直接阅读、搜索和比对。获准迁入的记录保留原始字节，默认标为「未验证」。持有读权的人可以回查原话、版本与复核依据。只有核准过的当前版本才有资格参加受管自动调阅。

门户提供 **1.0.6.dev12 试测版**。开发分支增加了[受管索引与规模实测](docs/MANAGED_SEARCH.md)。在 10 万条合成记录中查找第 7 条的单号，Windows 本机查询中位数从 82.89 降至 5.24 毫秒。数据库约增大 14%，重建也需要更长时间。此改动尚未打入 dev12 下载包。

**使用手册** · [看图上手](docs/MEMORY_ATLAS.md) · [查看可信状态](docs/SINGLE_JOURNAL.md#在画布上查看可信状态) · [工作记忆树](docs/WORKING.md) · [经历核对](docs/EPISODES.md) · [计划日历](docs/PLANNER.md) · [分类目录](docs/MEMORY_CATALOG.md) · [笔记与续接](docs/MEMORY_NOTEBOOK.md) · [人物经历树](docs/PERSON_LIFE.md) · [联系人关系网](docs/CONTACT_NETWORK.md) · [架构与调用图](docs/ARCHITECTURE_1.0.md) · [复跑验证](docs/STUDIO_EVIDENCE.md)

![练习库的记忆全景。左列三个部件连到七件事，右列展开周报交接的六条记录，下方按发生日显示各类记忆。](<docs/memory-atlas.png>)

*实际工作台截图，使用虚构的练习资料。下方柱高表示记录数量，线条表示归组。点「在画布核对依据」才会看到某条结论依赖什么。*

## 历史对话测评

以下是 [Ornn8 公开合成题库](https://github.com/Ornn8/chat-memory-benchmark)的本地全卷记录。题目已用于研发，成绩只描述当时的配置，未作官方盲测排名。当前源码和下载包的默认配置都需要独立复测。

| 试验 | 历史结果 | 读数口径 |
| --- | --- | --- |
| 2.2 sealed1 · 优化顺序 | **60.566516 分** | 自然对话材料上限 16,000 字符 |
| 2.2 sealed1 · 宽松联想 | **61.945503、61.018496、61.871965 分** | 三轮依运行顺序列出，实验配置 |
| 旧版 714 题 · 显式查证 | **691/714（96.78%）**，复测 **690/714（96.64%）** | 每题含提示最多 3,200 字符。两轮错题有 18 道重合。首轮出现一次不当披露合成人物私事 |

2.2 每轮包括短对话 1,107 题、长对话 1,077 题、自然对话 536 个探针共 990 轮。三项经成本调整后按 25%、25%、50% 加权，总分与旧卷通过率不可直接比较。运行 `python -X utf8 -B -m scripts.replay_trial` 可离线复算[各轮分项](scripts/replay_trial.py)。[材料复核和重新答题方法](docs/RELEASE_NOTES_1.0.6.dev11.md#测评与复核)另列出当时的限制。离线复算不会生成或重新评判答案。

## 先选入口

**需要决定谁能读写、谁能复核**　安装 Python 包后打开[独立本机授权台](docs/LOCAL_ACCESS.md)。持有人在网页登记记忆主体、实际执行人和会话权限，核对影响范围后在启动终端裁决。可用空目录先练习。接管存量账户、重新绑定 DSH 都需要单独办理。

**需要按身份读写或试迁旧原件**　使用 Python 包的[受管工作台](docs/MANAGED_MEMORY.md#在受管工作台查原件)。它与 [DSH 受管入口](docs/DSH_MIGRATION.md#受管原件入口)共用一份 `managed.sqlite3`。按[受管账户说明](docs/MANAGED_MEMORY.md)绑定身份，再按[旧原件迁入](docs/MANAGED_IMPORT.md)试迁。

**体验个人画布和工作记忆**　使用下方个人资料库。两种目录的权限模型不同，不自动同步或混写。

## 个人资料库的三个入口

当前源码的[统一账本与旧库导入](docs/SINGLE_JOURNAL.md)以工作台的 `journal.json` 为准。桌面打开同一目录，命令行和 Codex 指向它。第一次创建才运行第一行。最后一行需要安装当前源码的 Codex 可选依赖。

```bash
python -m lingshu init --workspace ./my-library
python -m lingshu studio --workspace ./my-library --open
python -m lingshu.codex_mcp --workspace ./my-library --event 周报交接 --print-config
```

## 打开工作台

想试试聊天时记忆会怎样出现，可以在源码根目录运行 `python -X utf8 -B -m lingshu.try_turns`。先说「今天要下雨，怎么办」，再说「继续」或「换个话题」。[连续想起教程](docs/ACTIVATION.md)说明如何接入自己的会话。练习只用虚构资料。

源码版增加了[事件关系](docs/EVENT_RELATIONS.md)。在练习库点「事件关系 → 载入出行示例」，可以逐条核对拼车、购票和随行决定，查看活动取消后哪些安排仍需追问。

源码版也可以试用[常用与最近](docs/SEARCH_HEAT.md)。进入练习，点「开启记录 → 试搜“资料”」，打开第二条，点「这次用上了」。再搜同一个词，切换「结合热度 / 原始顺序」比较名次。记录默认关闭。文件库启用后在本机明文保存查询条件和反馈，可暂停、按条重置或清空。

1. 下载或克隆本仓库，在本机安装带 Tk 的 Python 3.11 或更高版本。
2. 在根目录打开 [打开灵枢.py](<打开灵枢.py>)，选择「进入练习」。在已关联 Python 的桌面可以双击运行。保持启动窗口打开。
3. 点一根日期柱，再选一个事项和一条记录，读它的原文。想自己记，先结束练习，选「新建资料库」，指定一个专用的本机空文件夹。

也可以在仓库根目录直接启动浏览器练习，运行时只用 Python 标准库。

```bash
python -X utf8 -B -m lingshu studio --open
```

## 从图中核对一件事

| 试一试 | 可以看到什么 |
|---|---|
| [工作记忆](docs/WORKING.md) → 载入书展示例 → 填写并固定 | 重新打开从上次固定处继续。看长期目标和这周的安排，按接手人跟进分工，检查改派后谁能结案。见[逐项实测](docs/WORKING_TESTS.md) |
| [计划日历](docs/PLANNER.md) → 载入书展示例 → 山海书展 | 选日期看约定和期限，按重要、紧急分四区。从工作树到交接表，试试为什么十二千克不能交作十二件 |
| [分类目录](docs/MEMORY_CATALOG.md) → 载入书坊示例 → 会话 → 第二场修复例会 | 两次会话同名。选短号末尾为 day2 的那场，再排除「卷二底片」，只留下「晨检补纸接缝」 |
| [笔记与续接](docs/MEMORY_NOTEBOOK.md) → 打开晨检记录 → 划选「沈师傅用侧光复查」 → 加入笔记 | 写下下一步，点「回到原文」核对高亮。选定会话后可保存阅读位置、接着记或导出续接单 |
| 记忆全景 → 周报交接 → 在画布核对依据 | 两条路线共用哪份方法，少一张回执会影响哪条结论 |
| 记忆分布 → 昨天 → 联系人 | 只看那天记录的联络与约定，清除筛选即可回到全景 |
| 日记 → 人物经历树 → 载入书坊示例 | 按日期或类型展开沈青的经历，从同一篇日记切到另一位同名人物，核对各自角色 |
| 联系人关系网 → 载入虚构示例 | 分清两个林舟，沿“合作、委托”找到夏遥，点开每一步的原文 |
| 今日回顾 → 逐条看 → 今天的报平安 | 重复的一句话印象为零，仍然关系到今晚的约定 |
| 关系画布 → 试算遗忘 | 把核对记录与独立回执先后拿掉，比较两条依据 |
| 关系画布 → 按预算复核 | 时间只够读三条时，怎样从多条路线选出 216 字节的完整原件 |
| 记忆演化 → 识别变化 → 读书会 | 比一比“原先就写错了”和“刚刚改期”，再看集合提醒还缺什么 |
| [经历核对 → 试用雨量杯示例](docs/EPISODES.md) | 切换说话者，核对六个问题。谁亲手做过、能以谁的口吻转述、是否可以行动各自判定。可在 [Codex 六问](docs/EPISODES.md)里区分漏查与误答 |
| 记忆演化 → 分层调阅 → 周报交接 | 从地址读到完整依据，整理出两套可以分别核对的交付条件 |
| [联系人 → 临时例外与检索核对](docs/STUDIO_RECALL.md) | 今天拿铁加糖，明天恢复默认。试试在 23 和 24 字节的限额下核对两条相反的渡船通知 |
| 记忆演化 → 技能资产、关注反馈 | 把经验做成清单，试一次失败迁移，再看关注会改变谁的检索位置 |
| 方法与技能 → 文件交付核验 | 七种候选怎样剩下一种，换任务后又为什么失败一次 |
| 交接复核 → 减少读取次数 | 哪些条件已查、哪些没有机会读、下轮材料装得下多少 |

[从一句话到可复用的方法](docs/MEMORY_STUDIO.md) · **[人物经历树图解](docs/PERSON_LIFE.md)** · [经历树接口](docs/PERSON_LIFE_API.md) · **[联系人关系网图解](docs/CONTACT_NETWORK.md)** · [关系网接口](docs/CONTACT_NETWORK_API.md) · **[六步记忆演化图解](docs/MEMORY_EVOLUTION.md)** · [演化接口](docs/MEMORY_EVOLUTION_API.md) · [内核与插件接口](docs/KERNEL_PLUGINS.md) · [查证原话、自动联想与日期核对](docs/CHAT_RECALL.md) · [逐项功能对照](docs/STUDIO_COVERAGE.md) · [实验与复跑](docs/STUDIO_EVIDENCE.md)

在独立环境运行 `python -m pip install .` 后，可用 `lingshu-desktop` 打开选择窗口，或用 `lingshu studio --open` 进入练习。当前版本为 `1.0.6.dev11`，Windows 便携包无需另装 Python。**请先关闭旧程序并备份资料库，在副本上试用。** 首次保存[经历核对](docs/EPISODES.md)或新版工作说明后，请使用 `dev9` 及更新版本。首次固定工作位置后，`dev7` 及更早版本无法读取新库。首次写入日程后，`dev6` 及更早版本无法读取新库。保存第一张[交接核对单](docs/CODEX_CHECKLIST.md)后，`dev5` 及更早版本无法读取新库。停用不会恢复旧格式。`dev3` 和 `dev4` 使用相同的工作台格式。首次写入笔记或阅读位置后，`1.0.6.dev2` 无法解析新记录。

> **请先用示例**　关闭本机服务会清空示例。要保留本地数据，请按教程另建专用目录。工作台为单人本机明文预览，仅按确认计划离线导入符合条件的旧库原件，不自动调用模型或外发消息。宿主身份核验、掉电恢复、多机同步和生产运行时均未验收。

## 维护与复现

在完整克隆的根目录使用 Python 3.11 以上版本和 Git 2.45 以上版本。请在独立环境执行。

```bash
python -m pip install ".[codex,isolated-memory,host-auth,word-search]"
python -B scripts/check_all.py
node --test tests/dsh_session.test.mjs
```

对外安装与反馈集中在[官方门户](https://github.com/FuRongJun-1999/dsh-memory)。这里接收实现、测试和文档的改动。参阅[受管接入自检](docs/DSH_INSTALLED.md)与[安装包核对](docs/TRIAL_BUILD.md)。本机测试通过仍不能据此切换日常 DSH。

### 查阅历史实现

[冻结的影子库与专属实验](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)保留在 `research/shadow-v1`。主线只提供[离线迁入](docs/SINGLE_JOURNAL.md)和回归验证。要复查历史用例，执行 `python -I -X utf8 -B scripts/verify_shadow_archive.py`。工具从本地 Git 读取固定提交，校验后在临时目录运行。历史与现行测试分别报告，部分合同检查重叠。

`framework` 中仍有产品共用的判据，`sandbox_runtime` 仅用于隔离验收。历史能力图、实验文档与旧测试数不代表当前安装包的可用功能。
