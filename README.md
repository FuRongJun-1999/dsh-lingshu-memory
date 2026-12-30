# 灵枢记忆 · 1.1.0 本机试用版

灵枢是通用 MCP 记忆服务。每个人格一份独立私有库，只有你能决定启用、继承或更改人格。新聊天自动取得自己的工作身份，同一聊天能处理多个事项。普通记忆默认人类批准，可一键切换完全访问。当前重点实测 DSH 和 Codex。

**群友试用 1.1.0**　从[门户发布列表](https://github.com/FuRongJun-1999/dsh-memory/releases)认准 1.1.0 的 Windows x64 ZIP，全部提取后双击 **灵枢.exe**，点 **开始使用**。没有对应版本时请勿将早期验收包当作本轮试用包。本轮不更新 npm。第一次使用请看[接入、人格选择与退回](docs/V4_TRIAL.md)。先用虚构资料，保留原程序和完整备份。

要分开体验，可在 **人格管理** 创建新人格，点 **打开新聊天** 选择独立助手。发现两套提示，请先核对再选择。连接设置、人格交付和模型首答分开核对。详见[接口和架构](docs/V4_1_1.md)、[相关反馈](docs/V4_ISSUES_1_1.md)和[本轮实测](docs/V4_PERSONA_CHECKS.md)。

**核对你手上的版本**　[1.1.0 试用包的打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/5a43cc4129d1eef9097e163f19d624835d0fd776) · [1.0.10 正式包的打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/d78b6b67cfd97a9968113b3c942c0b8c7f39cdf2) · [两轮试用反馈与逐项验收](docs/V4_FEEDBACK.md)。后续 Windows 构建在启动页和工作台左侧「关于灵枢」显示构建号。旧包没有这一项，反馈时写版本、下载入口和“无构建号”即可。

**自动联想的修复在后续源码中，已发布的 1.1.0 试用包尚未包含。** 原包可直接请助手「查一下灵枢」。新版在回答前按当前话题查找相关原件。DSH 在连接后启用，Codex 连接后可点 **允许自动联想**。无需填写配置。[了解使用范围](docs/V4_TRIAL.md) · [旧功能接入对照](docs/V4_ENTRY_AUDIT.md) · [实测与限制](docs/V4_ASSOCIATION.md)

## 保留的 1.0.10 下载与说明

[下载 Windows x64 便携包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.0.10/lingshu-1.0.10-windows-x64.zip) · [首次使用](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#第一次使用) · [升级或退回 1.0.9](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#升级和退回) · [发布文件与校验值](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.10)

把 ZIP **全部提取**到桌面的新文件夹，双击 **灵枢.exe**，点 **开始使用**，再点 **连接 DSH** 或 **连接 Codex**。有多套 DSH 时选平时使用的那套。彻底退出助手并重新打开，新建聊天检查灵枢工具和记忆权限。默认 **人类批准**。无需安装 npm、Python 或手工填写连接参数。

1.0.10 分发包与当时人工复测的 pack-3 完全相同。启动窗口仍显示「单人格试用版」，包内「先读我」保留构建时的说明。请按[本版说明](docs/RELEASE_NOTES_1.0.10.md)确认文件和功能边界。已在使用同一份 pack-3 时不用重装。

## 开发与历史资料

继续开发前先读[两轮反馈任务与验收](docs/V4_FEEDBACK.md)、[自动联想](docs/V4_ASSOCIATION.md)、[人格管理任务树](docs/V4_PERSONA_TASKS.md)和[1.1.0 工作任务树](docs/V4_ISSUE_TASKS.md)、[产品决定](docs/V4_PRODUCT_DECISIONS.md)、[回归场景](docs/V4_REGRESSION.md) 和 [验收记录](docs/V4_CHECKS.md)。[原 V4 工作任务树](docs/V4_TASKS.md)保留旧功能与交付核对。

**[官方门户与下载](https://github.com/FuRongJun-1999/dsh-memory)** · [安装、升级和回退](docs/UPGRADE.md) · [当前架构](docs/ARCHITECTURE_1.0.md) · [提交改进](CONTRIBUTING.md)

**从一张图找回一件事。** 日记保存经历，图书馆整理方法和结论，联系人记录人物与约定。在全景里选「周报交接」，就能同时看到昨天的承诺、今天的回执和交付依据。

灵枢为 AI Agent 提供可追溯、可复核的本地长期记忆。工程版把原文分版写入独立的 Markdown 文件，SQLite 管理索引、版本与回执。获准迁入的旧版 Markdown 保留原始字节，默认标为「未验证」。持有读权的人可以回查原话、版本与复核依据。只有核准过的当前版本才有资格参加受管自动调阅。

**工程主线新增，1.0.8 安装包未包含**　已经迁入的旧件可[重建目录，按标签、同义词、功能名和条件查证](docs/MANAGED_SEARCH.md#按旧件线索查证)。尚未迁入的旧件，可由持有人[分组承接保护与缺失会话](docs/MANAGED_IMPORT.md#另行承接保护与缺失会话)。迁入不可覆盖记录会升级受管库格式，旧客户端将拒绝打开，请先核对备份和全部客户端。

**1.0.8 的两项变化**　旧版单人库若只有会话标识，持有人可[按旧会话分组确认当前归属](docs/MANAGED_IMPORT.md#持有人批量确认当前主体)。仅限符合条件、尚未迁入的原件，同主体获授权会话可查证，初版仍未验证。另修复了 [reading 命令通过预检后报错](https://github.com/FuRongJun-1999/dsh-memory/issues/1156)，无需重建资料库。

**[1.0.8 与 DSH 双版本试接](docs/DSH_INSTALLED.md)**　支持 DSH 0.2.2-rc.5 与 0.3.0-rc.5。新版请先在隔离目录核验，已发布的 1.0.6 仅适配前者。

**[1.0.6 本机版与发布验收](docs/RELEASE_NOTES_1.0.6.md)**　[查找 Markdown 原件与升级已有的 1.0 资料库](docs/MARKDOWN_ORIGINALS.md) · [受管检索索引](docs/MANAGED_SEARCH.md) · [1 万、10 万条同机对照](docs/MARKDOWN_ORIGINALS.md#同机对照)。可下载版本以[门户发布页](https://github.com/FuRongJun-1999/dsh-memory/releases)为准。dev12 使用内联格式。请保留完整备份，先在停写副本上预演。旧格式可查阅，升级后才能用新版写入。

[个人库冷启动实测](docs/MANAGED_SEARCH.md#个人库冷启动)　Windows 上 10 万条合成记忆，打开目录从 12.14 秒降到 0.23 秒，打开到首次精确结果从 13.75 秒降到 5.39 秒。打开目录读 0 份 Markdown，首次精确交付核对 1 份，整库核验仍读 101,000 份。试验上限 64 MiB，日常默认 32 MiB。[已有 Markdown 库可在副本上补建检索列](docs/MARKDOWN_ORIGINALS.md#已有独立原件的个人库)。SQLite 中的压缩文字按明文保护。

[按范围、日期和用途查原件](docs/MANAGED_SEARCH.md#原件读取实测)。在 Windows 的 10 万条合成记忆上，个人库重复精确查找从 303,000 次原件读取降到 1 次，中位耗时从 10.55 秒降到 7.27 毫秒。受管库重复查早期单号从 5.47 降到 2.96 毫秒，两版都读 1 份原件。热页只复用位置，交付时重新检查读权、版本和原件。

**使用手册** · [看图上手](docs/MEMORY_ATLAS.md) · [查看可信状态](docs/SINGLE_JOURNAL.md#在画布上查看可信状态) · [工作记忆树](docs/WORKING.md) · [经历核对](docs/EPISODES.md) · [自我六问](docs/SELF_VIEW.md) · [内置核验技能](docs/EVIDENCE_SKILL.md) · [计划日历](docs/PLANNER.md) · [分类目录](docs/MEMORY_CATALOG.md) · [笔记与续接](docs/MEMORY_NOTEBOOK.md) · [人物经历树](docs/PERSON_LIFE.md) · [联系人关系网](docs/CONTACT_NETWORK.md) · [架构与调用图](docs/ARCHITECTURE_1.0.md) · [复跑验证](docs/STUDIO_EVIDENCE.md)

![练习库的记忆全景。左列三个部件连到七件事，右列展开周报交接的六条记录，下方按发生日显示各类记忆。](<docs/memory-atlas.png>)

*实际工作台截图，使用虚构的练习资料。下方柱高表示记录数量，线条表示归组。点「在画布核对依据」才会看到某条结论依赖什么。*

## 中英文历史测评

**这些是本地研发记录。** 选材预算、题库和作答模型不同，不能合成一个准确率。发布候选只做离线复核，没有重答全卷。[测量条件与复核方法](docs/RELEASE_NOTES_1.0.6.md#怎样读中英文成绩)。

| 英文 LongMemEval | 找齐标记原话 | 答对 | 给了哪些线索 |
| --- | ---: | ---: | --- |
| S 全历史 · GPT-6 Luna | 283/479 | **281/500（56.2%）** | 灵枢从全历史找相关会话，每题上限 3,200 字符 |
| Oracle · GPT-6.1 Terra | 479/479 | **483/500（96.6%）** | 题库已给目标会话，研究方案在其中选材，每题上限 5,000 token |

两卷各有 21 题无逐句标注。Oracle 中有标记且答对的为 **462/500（92.4%）**。33 道旧错题已用于迭代。Oracle 的材料、模型和任务都变了，两个答对率的差值无法归因给一项功能。

**从错题留下可执行的方法。** 用 `lingshu1 skill find "盘点时累计和新增该如何对账"` 找到[条件化证据核验](docs/EVIDENCE_SKILL.md)。它检查角色、必要前提、事件时间和结果类型。遇到冲突就保留出处并暂缓。[独立接手实测](docs/STUDIO_EVIDENCE.md#条件化证据核验)说明它能处理的句式与仍需人工判断的情况。

### 中文对话与查证

以下是 [Ornn8 公开合成题库](https://github.com/Ornn8/chat-memory-benchmark)的本地全卷记录。题目已用于研发，成绩仅描述当时的配置，未作官方盲测排名。当前源码和下载包的默认配置仍需独立复测。

| 2.2 sealed1 历史方案 | 总分，按运行顺序列出 | 首轮自然对话原始分 | 首轮主动召回率 |
| --- | ---: | ---: | ---: |
| 优化材料顺序，自然对话上限 16,000 字符 | **60.566516** | **59.69** | **178/476（37.39%）** |
| 宽松联想 | **61.945503**、61.018496、61.871965 | 56.29 | 154/476（32.35%） |
| 标准联想 | 60.654745、61.132224、60.955250 | 54.15 | 145/476（30.46%） |
| 逐条核验联想 | 58.699147、59.327478、60.379318 | 50.16 | 99/476（20.80%） |
| 早期对照 | 52.803542 | 55.14 | 143/476（30.04%） |

每轮包含短对话 1,107 题、长对话 1,077 题、自然对话 536 个探针共 990 轮。总分对三项计入成本后按 25%、25%、50% 加权。主动召回率只看需要回忆的 476 轮，要求提到目标记忆且回应当下问题。宽松联想首轮总分最高，优化材料顺序版在自然对话中想起目标记忆的次数更多。

**旧版 714 题显式查证**　每题连同提示最多 3,200 字符。首轮通过 **691/714（96.78%）**，复测 **690/714（96.64%）**，两轮错题有 18 道重合。首轮出现一次不当披露合成人物私事。旧卷通过率与 2.2 总分不能直接比较。

运行 `python -X utf8 -B -m scripts.replay_trial` 可从[历史分项](scripts/replay_trial.py)离线复算总分和旧卷通过率。[材料复核和重新答题方法](docs/RELEASE_NOTES_1.0.6.dev11.md#测评与复核)另列出当时的限制。离线复算不会生成或重新评判答案。

## 先选入口

**需要决定谁能读写、谁能复核**　安装 Python 包后打开[独立本机授权台](docs/LOCAL_ACCESS.md)。持有人在网页登记记忆主体、实际执行人和会话权限，核对影响范围后在启动终端裁决。可用空目录先练习。接管存量账户、重新绑定 DSH 都需要单独办理。

**需要按身份读写或试迁旧原件**　使用 Python 包的[受管工作台](docs/MANAGED_MEMORY.md#在受管工作台查原件)。它与 [DSH 受管入口](docs/DSH_MIGRATION.md#受管原件入口)共用受管账户的 `managed.sqlite3` 和 `originals/`。按[受管账户说明](docs/MANAGED_MEMORY.md)绑定身份，再按[旧原件迁入](docs/MANAGED_IMPORT.md)试迁。

**体验个人画布和工作记忆**　使用下方个人资料库。两种目录的权限模型不同，不自动同步或混写。

**在同一页整理个人与受管记忆**　[双库工作台](docs/MANAGED_MEMORY.md#同时查阅个人库和受管库)默认只读。当前源码支持持有人启用 `unified --edit`，先看原文和修改内容，再确认或驳回。保存和核准分开。

**想分清「我想做、我做过、我会做」**　源码版的[自我六问](docs/SELF_VIEW.md)把同一主体的原则、目标、实测、经历和关系连到原件。个人工作台可从雨量杯示例开始，受管工作台由持有人逐条确认。另有只读 MCP，不能凭自述取得权限。已发布的 1.0.8 包不含这个入口。

## 个人资料库的三个入口

**让 MCP 助手提交经验**　[生成 Claude Desktop、VS Code 或 Codex 配置](docs/MCP_HOSTS.md) · [Codex 项目示例](docs/CODEX_STUDIO.md#经验候选箱)。助手先查重，持有人在本机逐条核对原文和修订差异。只有确认后的经验才进入图书馆。本功能需要当前工程源码，已发布的 1.0.6 安装包仅提供只读接入。

[个人资料库](docs/SINGLE_JOURNAL.md)用 `journal.json` 发布清单，首次非空提交后还需 `journal.sqlite3` 和对应的 `originals/`。桌面、命令行和 Codex 都指向同一完整目录。第一次创建才运行第一行。最后一行需要安装当前源码的 Codex 可选依赖。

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
| [经验复盘](docs/EXPERIENCE.md) → 从原件复盘 → 待裁定 | 从一次单位纠正提炼教训。三次同类纠正产生一份待审提名，由持有人决定是否采纳 |
| [经验复盘 → 技能草稿](docs/EXPERIENCE.md) | 从一次成功试验摘录步骤，核对独立正反例后由持有人批准本机技能，不覆盖旧版 |
| 记忆演化 → 识别变化 → 读书会 | 比一比“原先就写错了”和“刚刚改期”，再看集合提醒还缺什么 |
| [经历核对 → 试用雨量杯示例](docs/EPISODES.md) | 切换说话者，核对六个问题。谁亲手做过、能以谁的口吻转述、是否可以行动各自判定。可在 [Codex 六问](docs/EPISODES.md)里区分漏查与误答 |
| 记忆演化 → 分层调阅 → 周报交接 | 从地址读到完整依据，整理出两套可以分别核对的交付条件 |
| [联系人 → 临时例外与检索核对](docs/STUDIO_RECALL.md) | 今天拿铁加糖，明天恢复默认。试试在 23 和 24 字节的限额下核对两条相反的渡船通知 |
| 记忆演化 → 技能资产、关注反馈 | 把经验做成清单，试一次失败迁移，再看关注会改变谁的检索位置 |
| 方法与技能 → 文件交付核验 | 七种候选怎样剩下一种，换任务后又为什么失败一次 |
| 交接复核 → 减少读取次数 | 哪些条件已查、哪些没有机会读、下轮材料装得下多少 |

[从一句话到可复用的方法](docs/MEMORY_STUDIO.md) · **[人物经历树图解](docs/PERSON_LIFE.md)** · [经历树接口](docs/PERSON_LIFE_API.md) · **[联系人关系网图解](docs/CONTACT_NETWORK.md)** · [关系网接口](docs/CONTACT_NETWORK_API.md) · **[六步记忆演化图解](docs/MEMORY_EVOLUTION.md)** · [演化接口](docs/MEMORY_EVOLUTION_API.md) · [内核与插件接口](docs/KERNEL_PLUGINS.md) · [查证原话、自动联想与日期核对](docs/CHAT_RECALL.md) · [逐项功能对照](docs/STUDIO_COVERAGE.md) · [实验与复跑](docs/STUDIO_EVIDENCE.md)

维护者在独立环境运行 `python -m pip install ".[mcp]"` 后，可用 `lingshu-desktop` 打开选择窗口，或用 `lingshu studio --open` 进入练习。门户 Windows 便携包无需另装 Python。**不要把已转为 Markdown 的库交给旧程序。** 下列说明只用于核对转存前的历史格式。 首次保存[经历核对](docs/EPISODES.md)或新版工作说明后，请使用 `dev9` 及更新版本。首次固定工作位置后，`dev7` 及更早版本无法读取新库。首次写入日程后，`dev6` 及更早版本无法读取新库。保存第一张[交接核对单](docs/CODEX_CHECKLIST.md)后，`dev5` 及更早版本无法读取新库。停用不会恢复旧格式。`dev3` 和 `dev4` 使用相同的工作台格式。首次写入笔记或阅读位置后，`1.0.6.dev2` 无法解析新记录。

> **请先用示例**　关闭本机服务会清空示例。要保留本地数据，请按教程另建专用目录。工作台供单人本机使用，数据以明文保存，仅按确认计划离线导入符合条件的旧库原件，不自动调用模型或外发消息。宿主身份核验、掉电恢复、多机同步和生产运行时均未验收。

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
