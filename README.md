# 灵枢记忆 · 1.0 试行版

[下载核对、离线构建与未签名提示](docs/TRIAL_BUILD.md) · 当前验收覆盖 Windows 和 Linux，macOS 桌面入口未验收。

**从一张图找回一件事。** 日记保存经历，图书馆整理方法和结论，联系人记录人物与约定。在全景里选「周报交接」，就能同时看到昨天的承诺、今天的回执和交付依据。

**[下载 1.0.6.dev11 试测版](https://github.com/FuRongJun-1999/dsh-lingshu-memory/releases/tag/v1.0.6.dev11)** · [安装、升级和回退](docs/RELEASE_NOTES_1.0.6.dev11.md)

本版提供[旧会话只读预检和查词](docs/RELEASE_NOTES_1.0.6.dev11.md)及[两套测评的复核步骤](docs/RELEASE_NOTES_1.0.6.dev11.md#测评与复核)。首次试用请打开「经历核对」，选择「试用雨量杯示例」并保存登记。

**使用手册** · [看图上手](docs/MEMORY_ATLAS.md) · [查看可信状态](docs/SINGLE_JOURNAL.md#在画布上查看可信状态) · [工作记忆树](docs/WORKING.md) · [经历核对](docs/EPISODES.md) · [计划日历](docs/PLANNER.md) · [分类目录](docs/MEMORY_CATALOG.md) · [笔记与续接](docs/MEMORY_NOTEBOOK.md) · [人物经历树](docs/PERSON_LIFE.md) · [联系人关系网](docs/CONTACT_NETWORK.md) · [架构与调用图](docs/ARCHITECTURE_1.0.md) · [复跑验证](docs/STUDIO_EVIDENCE.md)

![练习库的记忆全景。左列三个部件连到七件事，右列展开周报交接的六条记录，下方按发生日显示各类记忆。](<docs/memory-atlas.png>)

*实际工作台截图，使用虚构的练习资料。下方柱高表示记录数量，线条表示归组。点「在画布核对依据」才会看到某条结论依赖什么。*

## 先选入口

**需要决定谁能读写、谁能复核**　从当前源码安装后打开[独立本机授权台](docs/LOCAL_ACCESS.md)。持有人在网页登记记忆主体、实际执行人和会话权限，核对影响范围后在启动终端裁决。可用空目录先练习。接管存量账户、重新绑定 DSH 都需要单独办理。

**需要按身份读写或试迁旧原件**　使用当前源码的[受管工作台](docs/MANAGED_MEMORY.md#在受管工作台查原件)。它与 [DSH 受管入口](docs/DSH_MIGRATION.md#受管原件入口)共用一份 `managed.sqlite3`。按[受管账户说明](docs/MANAGED_MEMORY.md)绑定身份，再按[旧原件迁入](docs/MANAGED_IMPORT.md)试迁。旧件可读、默认未验证，核准前不参与自动调阅。该功能在上述下载版之后新增。

**体验个人画布和工作记忆**　使用下方个人资料库。两种目录的权限模型不同，不自动同步或混写。

## 个人资料库的三个入口

当前源码的[统一账本与旧库导入](docs/SINGLE_JOURNAL.md)以工作台的 `journal.json` 为准。桌面打开同一目录，命令行和 Codex 指向它。第一次创建才运行第一行。最后一行需要安装当前源码的 Codex 可选依赖。

```bash
python -m lingshu init --workspace ./my-library
python -m lingshu studio --workspace ./my-library --open
python -m lingshu.codex_mcp --workspace ./my-library --event 周报交接 --print-config
```

## 打开工作台

想试试聊天时记忆会怎样出现，可以在源码根目录运行 `python -X utf8 -B -m lingshu.try_turns`。先说「今天要下雨，怎么办」，再说「继续」或「换个话题」。[连续想起教程](docs/ACTIVATION.md)说明如何接入自己的会话。练习只用虚构资料，已发布的 dev10 安装包不含此入口。

源码版增加了[事件关系](docs/EVENT_RELATIONS.md)。在练习库点「事件关系 → 载入出行示例」，可以逐条核对拼车、购票和随行决定，查看活动取消后哪些安排仍需追问。已发布的 dev10 安装包不含此入口。

源码版也可以试用[常用与最近](docs/SEARCH_HEAT.md)。进入练习，点「开启记录 → 试搜“资料”」，打开第二条，点「这次用上了」。再搜同一个词，切换「结合热度 / 原始顺序」比较名次。记录默认关闭。文件库启用后在本机明文保存查询条件和反馈，可暂停、按条重置或清空。已发布的 dev10 安装包不含此功能。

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

<details>
<summary>查看 1.0 早期源码、独立实验与历史契约</summary>

以下是已发布源码和早期研究的记录。旧版 `--root` 入口已弃用，仅在源码中保留独立格式用于实验复跑。新工作台的读写范围见[内核和插件](<docs/KERNEL_PLUGINS.md>)。

**情境记忆实验** · [从历史回答到有界联想](<docs/CONTEXT_MEMORY_REVIEW.md>)。运行 `python -X utf8 -B scripts/context_memory_demo.py`，对照当时与事后回答，检查感受、约定和主动提及条件。

**使用记忆前的检查** · [来宾在场时能说什么，改期后听哪一张单](<docs/CONDITIONAL_MEMORY_USE.md>)。运行 `python -X utf8 -B scripts/memory_use_demo.py`，试验整句许可、撤权和来源复核。手册还提供按预算追读下一轮的示例。

**只读证据复核实验** · [交接示例与实测](<docs/READ_ONLY_REVIEW.md>)。运行 `python -X utf8 -B scripts/review_demo.py` 查看组合预算、迟到反证和旧草案失效。仅使用临时合成库。

**1.0 重要功能提案** · [使用者身份核验与防冒用](<docs/adr/0006-identity-assurance.md>)。由宿主验证密码或个人密钥，经本人同意后用自述和行为画像识别异常。附隔离反例，真实认证尚未接入。

既有研究入口　[上下文主动取用](<docs/CONTEXT_LOOP.md>)、[隔离存储C1](<docs/CONTEXT_STORE.md>)、[C2可运行动作环](<docs/CONTEXT_ACTION_LOOP.md>)、[C3隔离事件重放](<docs/CONTEXT_REPLAY.md>)、[C4行为基准](<docs/CONTEXT_BENCHMARK.md>)、[C5隔离验收](<docs/CONTEXT_ACCEPTANCE.md>)（隔离闭环通过，未接现用宿主，不证明生产/LLM效果）。

- [方案基线验收单](<docs/BASELINE_ACCEPTANCE.md>)
- [架构总览（人类可读导读）](<docs/ARCHITECTURE_OVERVIEW.md>)
- [项目章程](<docs/CHARTER.md>)、[架构](<docs/ARCHITECTURE.md>)、[理论依据](<docs/SOURCES.md>)
- [安全与血缘](<docs/SECURITY_MODEL.md>)、[恢复与回执](<docs/RECOVERY.md>)
- [Context与输出](<docs/CONTEXT_OUTPUT.md>)、[保留与删除](<docs/RETENTION.md>)
- [结构化规格](<spec/core.json>)、[生成规范](<docs/CONTRACTS.generated.md>)
- [兼容候选清单](<docs/COMPATIBILITY.md>)、[条件与双时间](<docs/CONDITIONS_TIME.md>)
- [受管读写与审阅](<docs/MANAGED_MEMORY.md>)、[旧库迁入检查与回退演练](<docs/MIGRATION_READINESS.md>)、[冻结副本预演](<docs/FROZEN_PLAN.md>)
- [迁移计划](<docs/MIGRATION.md>)、[验收矩阵](<docs/ACCEPTANCE.md>)、[长期路线](<docs/ROADMAP.md>)
- [工作区索引](<WORKSPACE_INDEX.md>)、[贡献约定](<CONTRIBUTING.md>)
- [响应与取消](<docs/RESPONSES.md>)、[事务协议提案](<docs/TRANSACTIONS.md>)
- [四应用字段草案](<docs/API_DRAFT.md>)、[输入schema提案](<spec/api.schema.json>)、[开发运维](<docs/OPERATIONS.md>)
- [v0.11.4 操作盘点种子（M1 未完成）](<docs/OPERATION_INVENTORY_0_11_4_ZH.md>)
- [双仓功能地图](<docs/FUNCTION_MAP.md>)、[接口参考](<docs/INTERFACE_REFERENCE.md>)、[0.11.2核心能力映射与验收缺口](<docs/CORE_COMPATIBILITY_0.11.2.md>)、[隔离复验回执](<docs/V0112_VALIDATION_EVIDENCE.md>)、[Issue #1–#4验收映射](<docs/ISSUE_ACCEPTANCE_1_4.md>)
- [模块化架构设计（中文）](<docs/RUNTIME_MODULE_ARCHITECTURE_ZH.md>)、[核心接口契约（中文）](<docs/RUNTIME_API_CONTRACT_ZH.md>)、[0.11.4→1.0迁移设计（中文）](<docs/MIGRATION_0_11_4_TO_1_0_ZH.md>)、[1.0运行时验收方案（中文）](<docs/RUNTIME_ACCEPTANCE_1_0_ZH.md>)
- [代码功能接口说明（给 AI 与开发者）](<docs/CODE_INTERFACE_SPEC_ZH.md>)、[使用教程 v0.1（中文）](<docs/使用教程_v0.1.md>)、[多智能体派发实测](<docs/MULTIAGENT_DISPATCH_TRIAL.md>)

- Docker Linux 隔离实测：[进程强停](<docs/DOCKER_PROCESS_LAB.md>)、[MCP 与官方 DSH 工具链](<docs/DOCKER_MCP_LAB.md>)。
- [安装 DSH 接入包并做隔离自检](docs/DSH_INSTALLED.md)（从当前源码构建）。独占本机可用 `prepare` 和 `/lingshu-connect` 连接一个已授权会话，无需自写绑定代码。多账户和展示回调仍由宿主接线。不会自动切换配置。
- [DSH 迁移与五种记忆范围](docs/DSH_MIGRATION.md)（源码试验入口，宿主按智能体授权，默认只读私库，可另读项目、指定共享、域内公开与自我记忆）。
- [旧认知图只读核对](docs/GRAPH_REVIEW.md)（检查旧导出、跨库关系和读取权限变化，不执行迁移）。
- [旧认知图分批试迁](docs/GRAPH_STAGE.md)（默认只做计划，显式试迁到独立档案，支持复验和回退）。

- [记忆能力图与迁移判据](<docs/CAPABILITY_GRAPH.md>)。

- [固定上游迁移进度对照](<docs/MEMORY_MIGRATION_STATUS.md>)：区分新版隔离子集与未迁移旧操作。

- [隔离记忆迁移交接](<docs/MIGRATION_HANDOFF.md>)：已验证主线、复验入口和未完成边界。

## 定位

承接 [dsh-memory](https://github.com/FuRongJun-1999/dsh-memory) 的设计与实践，不是它的原地升级或生产替代。
历史分析基线：2d67f0bf44980e211445e710237af2d1597bfd56。
启动观察上游：b450d2f451ed33891e3f6587d238d1d4f5c9ecb9，不代表永久最新。

当前解耦设计基线为 dsh-memory v0.11.4（bc324df921cba3ebb72cc0852e3742dc633c81f2）；对应架构、接口契约与迁移验收文档及教程见上述四份中文草案。已确认的政策选择仅包括嵌入核心 + 独立 MCP adapter、CCG 正式写入须有效独立签章、普通非 CCG 写入无需额外 CCG 签章、按模块迁移。教程示例按用户指示改为空调遥控器说明书（厂家官方帮助页）；四份文档整包仍待用户验收。首个 CCG 兼容边界模块仅为隔离参考实现，不代表完整运行时或发布就绪。

不搬迁生产记忆，不复制原始会话、私有路径或执行日志。旧rev12五项问题在[ADR-0001](<docs/adr/0001-baseline.md>)逐项处置。
规范与工具可以通过验证；真实存储、并发、认证、平台持久化和迁移仍须单独验收。**CI绿不等于运行时已完成。**

- [MCP stdio 适配器](<docs/MCP.md>)：介绍操作员的四个工具、宿主只读入口、可选凭据实验和共享设备换号。
- [ZCode 核心 MCP 实测](<docs/ZCODE_COMPATIBILITY_TRIAL.md>)：瘦身后的四个记忆工具接入、边界与回归结果。
- [工作台接入 Codex](docs/CODEX_STUDIO.md) · [按条件交接与规则换版](docs/CODEX_CHECKLIST.md) · [调用实测](docs/CODEX_STUDIO_TESTS.md) · [六组代码交接对照](docs/CODEX_TRANSFER.md) · [六阶段计划](docs/ROADMAP.md)。使用本机单事项只读查询，日常工作台无需安装可选依赖。
- [早期 Codex 对照实验](<docs/CODEX.md>)仅适用独立的影子库。

</details>

## 本地验证

核心和基础测试使用 Python 3.11+ 标准库。在仓库根运行以下命令。

~~~text
git clone https://github.com/FuRongJun-1999/dsh-lingshu-memory.git
cd dsh-lingshu-memory
python scripts/check_all.py
~~~

要同时验证宿主密码、公钥、会话恢复与本人授权的画像核验，请先在隔离环境运行 `python -m pip install -e ".[host-auth]"`。缺少可选依赖时相关测试模块会明确跳过。CI 在四组环境中安装验签库并检查导入。实验只使用临时凭据和合成标签，详见[宿主测试说明](<docs/MCP.md>)。

需要[中文整词检索](<docs/MCP.md#整词检索>)时，安装 `python -m pip install -e ".[word-search]"`，使用 CLI 的 `--match-mode words` 或 MCP 的 `match_mode: "words"`。默认检索不依赖分词库。

**必须完整克隆**（不要 shallow 克隆）：台账门禁要核对提交行与提交历史，浅克隆会让 25 项检查直接报 `shallow_clone: ledger checks need full git history`。CI 已配 fetch-depth: 0，本地首次跑容易撞上这一条。

核心版本锁针对规范化核心契约；更新须升版本并说明理由。另有[全目录清单](<scripts/spec-tree.lock.json>)与[只读检查器](<scripts/spec_tree.py>)：逐文件核对规格目录的名称和字节摘要，含样例与已生成报告。增删改均需审阅，CI 不会自动重写清单；一致不等于获准发布。不得修改测试来掩盖语义漂移。

许可证：[MIT](<LICENSE>)。
