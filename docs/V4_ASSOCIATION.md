# 自动联想与旧入口核查 · 开工必读

2026-12-30　承接社区对 [1.1.0 试用包](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.0) 的反馈。实测通过且两个 PR 检查通过后合并。保留发布包、标签、npm、日常配置和真实资料。复核 [人格约束](V4_PERSONA_TASKS.md)、[F01–F46](V4_BASELINE.md) 和 [24 个场景](V4_REGRESSION.md)。仍用通用 MCP、七工具、两档权限。

只用全新临时目录、真实 DSH 和 Codex 客户端、合成资料与固定协议应答。禁止本地模型、GPU、并行压测。首轮请求必须在模型作答前就有相关线索，工具可用、模型可能会查、只有数量、只测旧模块均不能判通过。对照组为同题不自动联想、原话直接查和无关输入。记录正文是否交付、来源编号、提示大小、耗时与误带。禁止把材料变成人格或指令。记录实测边界，不推断真实模型会怎样回答。

## 工作任务树

- [x] C0.1 核对工程与门户、旧版实包复现｜空白配置、同人格共同记忆，比较首问与直接查询，排除未保存和越权。
- [x] C1.1 通用服务｜复用可见范围和现有召回，独立客户端可用，证据有界，无新工具、无默认跨查或自动记日记。
- [x] C1.2 保护｜待批、撤回、有争议、过期、私有、跨人格、暂停、断开、注入与失败均有反例，人工查证仍可用。
- [x] C2.1 DSH｜工作台一键接入，四个版本实际首问、后续新输入、新聊天、沉默、重开与断开，不重复交付。
- [x] C2.2 Codex｜真实线程首轮、续聊、重开、隔离和断开。尊重宿主信任选择，用户无需改文件或敲命令。
- [x] C3.1 旧功能逐项核对｜对 F01–F46 标明新入口实测、替代路径、保留限制和未接能力，核查旧宿主事件，区分未提供和退化。
- [x] C3.2 回归｜两端七工具与权限、旧功能模块、UI、协议、封装和离线样本串行核对，记录实际范围与跳过。
- [x] C4.1 双仓同步｜区分已发布包和本次合并内容，文档、任务树、证据和可复跑命令一致。

## 复现与验收

按编号分组写实现、命令、实测、边界和逐项结果。运行 `python -X utf8 -B scripts/v4_tasks.py` 查首个空框。未实测或失败不勾选。

### C0.1 旧包缺口

- 实现　工程 `61c2b83` 对 `eddae04`，门户 `c120b6a` 对 `8ae4f8c`。在 `scripts.v4_association` 增加一次性 Windows 双端复现，`scripts.v11_codex.Reply` 可观察首个请求。
- 命令　`python -B -X utf8 -m scripts.v4_association --baseline --zip ZIP --codex CODEX`，再把最后两项换成 `--node NODE --dsh DSH`。按 [构建说明](TRIAL_BUILD.md) 另备同源工作台验收程序。固定旧 ZIP 摘要，拒绝用新包代跑旧结论。
- 实测　1.1.0 公布的 Windows ZIP，DSH 0.2.2-rc.5 与 Codex CLI 0.177.4。分别单击连接、保存合成的读书会雨天共同记忆、确认待批不出现、工作台批准。含相关线索的新聊天、续聊与重启各 0 条，按整句查询各 1 条相关结果。书法话题各 0 条。自动化整组 18.80 秒和 7.64 秒。
- 边界　只证明旧包缺少自动送达，不代表用户使用的模型不会主动调工具。此处通过指缺口可复现。
- C0.1 通过　两端均复现自动未到、原话查到。

### C1.1 C1.2 通用只读联想与反例

- 实现　`host_chat.bound(create=False)` 在首次输入只核对已存在的身份。`Persona._associate` 与普通 `_search` 共用可见范围、版本、归档、争议、依赖和过期检查。`association.query/select/render` 使用明确题目、旧版近义、场景与停提规则，`Recent.fresh` 仅为真实宿主去除相邻轮重复。`persona_mcp.serve` 在交付前复查连接、人格和授权。操作说明见[通用接口](V4_1_1.md)。
- 命令　Windows，Python 3.12.10、MCP SDK 2.3.0。`python -B -X utf8 -m unittest discover -s tests -p "test_v4_association*.py"`。再将模式依次换为 `test_v4_mcp.py`、`test_v4_control.py`、`test_v4_setup.py`、`test_v11_hosts.py`、`test_v11_origin.py`、`test_lingshu_docs.py`。`node --test tests/dsh_session.test.mjs`。
- 实测　七组分别 16、2、12、16、1、3、2 项通过。Node 71 项通过。独立 Python 客户端真实标准流七工具，原查询与新联想同时可用。批准前、期限到达、暂停、停用部件、换人格、关闭聊天、同题分歧、争议、撤回、归档、任务取消、凭据和指令样式均做反例。首次查共同记忆没有出现新身份或待批。提问咖啡选择时给偏好，未带旅行日记。明确查咖啡仍有两条。
- 边界　不自动跨查、不记完整对话、不认证原话，不保证识别所有敏感材料或自然语言。明确查询仍有独立的授权及证据提示。旧聊天模块和新提示的离线交付另见 C3.2。
- C1.1 通过　七工具原契约保留，一次提示最多 3 件、2,048 字节，输出标注原件、来源、日期与仅供参考。
- C1.2 通过　可见性、失效与输入边界反例均通过。超出范围、无关及明确停提不交付，按需查证仍可用。

### C2.1 C2.2 两端真实首问和独立入口

- 实现　工程 `2bb5779`。DSH 在已核对人格的本轮开始后，用原始用户消息查询。Codex 使用宿主原生的用户提交事件，只调用 `lingshu` 的 `recall`。工作台单独征得本人同意，可停用或断开。两端都在回答前以带来源的参考资料交付，不改系统人格。
- 命令　`python -B -X utf8 -m scripts.v4_association --codex CODEX`，再将最后两项依次换为 `--node NODE --dsh DSH`。Windows，Node 24.18.0 用于首个 DSH，24.24.0 用于其他版本。`python -B -X utf8 -m scripts.persona_launch NODE DSH CODEX` 验独立入口。
- 实测　DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1、0.4.1-alpha.1 整组分别 22.53、22.42、23.95、28.45 秒。Codex CLI 0.177.4 为 9.34 秒。逐条观察固定应答端的首个请求。对照 C0 同题，批准前 0 件，批准后新聊天、后续输入、降雨换说法、重开各 1 件，读书会原件含包装 667 字节，偏好 635 字节。相邻重复、无关、否定、明确不联想和其他聊天私有资料各 0 件。原聊天可用，按原话普通查询仍命中。独立 DSH 两次隔离新开，独立 Codex 启动交接至真实 app-server，首问 1 件 659 字节。
- 边界　临时配置、合成记忆，没有模型推理。验证用户消息发出时是否已有原件，无法据此断言助手是否采用。既有聊天已经收到的内容不能从宿主历史撤回。其他通用客户端需有提交时的调用入口。
- C2.1 通过　四版 DSH 均单击连接，零手填，运行中暂停、恢复、重开和断开符合预期。
- C2.2 通过　单击连接，额外单击允许自动联想。运行中停止、重开和宿主自行停用均无新交付，普通查询可用。没有代用户启用其他规则，断开恢复原设置。

#### 同一候选包的补测

- 用工程 `245af02937d27acc460e2e294db266dabeecd2af` 按[构建说明](TRIAL_BUILD.md)打本地 1.1.0 同名候选。未上传。Windows ZIP 摘要 `0bc2b8236d1bc8f1d1281a08e970dc5dc9644b200c3a7e7434a768ec172e29d5`。注意与 C0 使用的[公开原包](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.0) `ca9a04a64947433f7c54d35bf6705933ffe6edd5e5bc5f739fb7d98c93cfa984` 区分。
- 在 C2 命令中增加 `--zip CANDIDATE`，另建同源隔离工作台驱动。四版 DSH 按上述顺序整组耗时 23.92、25.75、25.30、31.14 秒，Codex 12.28 秒。逐项结果同源码。第一次模拟宿主停用时，验收脚本将中文路径转成 ASCII 转义，宿主写入额外的另一项导致连接校验失败。改为原路径并断言只停用该一项，原 ZIP 重测通过。
- 另用 `python -B -X utf8 -m scripts.v4_association_upgrade PREVIOUS CANDIDATE NODE DSH CODEX --output SCREENSHOTS`。先用公开原包 Windows Shell 无参数启动，在同一个空白用户目录连接两端，保存一条虚构共同记忆。退出后用候选另起程序。两次「更新连接」和一次「允许自动联想」，按提示确认，零粘贴、零输入。DSH 0.4.1-alpha.1 和 0.2.2-rc.5 分别配 Codex 复验。两个客户端旧包首问均 0 件，换包后各 1 件 648 字节。人格和版本相同，仍为人类批准。同题新申请被拒后重问，仍只出现原件。1366 和 390 像素下实点和核对截图。首两次脚本分别因未展开窄屏侧栏、重复建测试网络目录停下，修订验收脚本后从零重跑。
- 使用临时用户目录和操作系统启动动作，脚本接收自动打开的本机地址。无真人、无推理、未核验第三方宿主。先退出再重开，不覆盖旧程序目录。没有改变真实助手的权限或任何习惯设置。

### C3.1 从旧事件到日常入口

- 实现　[逐项核查](V4_ENTRY_AUDIT.md)区分旧插件、工程中可用模块、今日七工具与工作台的实际入口。`scripts/v4_entry_audit.py` 锁定三个旧提交的路径、指纹与声明，`scripts/v4_tasks.py` 查漏号和旧操作覆盖。
- 命令　`python -B -X utf8 scripts/v4_entry_audit.py PORTAL`。PORTAL 为具备历史对象的门户检出。`python -B -X utf8 scripts/v4_tasks.py`。
- 实测　0.11.4 和 0.12.0 各核对 17 份源文件、33 个工具声明、429 个动作分支。0.12.1 为 17、34、430，增加 `mdcg_adopt`。核对默认接入 2 工具、扩展预设 30 工具，以及 cg 40、stg 5、mdcg_ 32 个命名操作的落点。查明旧插件默认只自动保存用户发言、12 轮近期窗口与 10 轮提醒的独立触发点。对照本次服务七工具，F01–F46 均有说明。
- 边界　旧插件只读固定版本源文件，没有运行旧插件或导入聊天。声明、动作分支、测试和可用功能分别统计。未接的自动写入、历史补存、完整上下文、用后反馈和旧版治理入口未随联想默认启用。
- C3.1 通过　逐项给出接入状态、替代方式及仍有的缺口，原 F24 模块通过与两端自动交付分别取证。补核门户 #1196–#1199 的旧版适用范围，保留未解决事项。

### C3.2 兼容、安装和回归

- 实现　候选基于 `245af02`，后续 `53c4602` 补了双端换包复跑和旧版反馈的核对脚本。重新验同一份 ZIP 里的两个冻结入口、许可证、指南和工作台资源，校验 1,181 个文件。发布包、数据和日常连接保持原样。
- 命令　按下方顺序独立运行。Windows Python 3.12.10，PyInstaller 6.22.3。`python -B -X utf8 -m scripts.v4_bundle_check CANDIDATE` 和 `python -I -X utf8 -B scripts/trial_release.py verify OUTPUT --manifest-sha256 4e849dd81a1e8bc2475bd81aadc5a257f8499de5b297f27a053bc5567ce6c510`。
- 实测　下方 33 组命令逐组退出码 0。前 12 组合计 350.96 秒，后 21 组合计 485.40 秒。两端各调用全部七工具。恢复会话、核对同名工作、暂停与关停、原件修改、撤回、任务、人物、关系、明确争议、人格冲突、分享、复制和改期均符合场景。1.0.9 原库与备份可重开，回退保留四个旧身份，独立网页版重开无残留服务。1.0.10 升级与回退保留原计划、名片、来源和版本，双边变更不覆盖。旧包 1.1.0 与本次候选另见 C2。两个源树各 40 个不同模块，分别 543 项通过，3 项跳过。
- 边界　Windows 跳过 F09 依赖 POSIX 的数据库权限、上级目录权限和发布残留恢复，按 Linux 检查另核对。F46 从未提供。离线选材存在少提和误带，不能据此推断真实回答的好坏。旧功能对照表列出未接部分，没有重跑每个旧插件分支。
- C3.2 通过　两端原功能、冻结包、独立安装、旧检索对照与自动交付分开验证。没有本地推理、GPU 或并行压测。

#### 如何复核已有功能

用 Windows x64、Python 3.12、Node 24、可识别的 Windows Codex 安装和独立的合成工作区。`BUNDLE` 为本轮解压目录，`PREV_DIR` 为已核对的公开 1.1.0 解压目录，`ZIP110` 和 `PY110` 为 1.0.10 原包和独立 Python，`PY109` 为 1.0.9 独立 Python。`PLUGIN` 为旧灵魂插件的程序文件，所有文本来自脚本临时生成的虚构输入。先按[联验说明](TRIAL_BUILD.md)生成同源测试驱动。下列每行单独运行，前置 `python -B -X utf8 -m scripts.` 并接模块名。不要在个人工作区执行这些演示。

```text
v4_dsh NODE DSH CANDIDATE --shell --web --extended --daily --codex CODEX --separate-home --repair
v4_codex CODEX --bundle BUNDLE --fresh
v4_codex CODEX --bundle BUNDLE --edits
persona_directory NODE DSH PREV_DIR BUNDLE
persona_switch NODE DSH CODEX BUNDLE
v11_profile codex CODEX BUNDLE
v4_installed BUNDLE
v4_safety_dsh NODE DSH --bundle BUNDLE --previous ZIP110
v4_daily_dsh NODE DSH --bundle BUNDLE
v4_daily_browser NODE DSH --bundle BUNDLE --output SHOTS1
v4_approvals --bundle BUNDLE --output SHOTS2
v4_browser --output SHOTS3
persona_conflicts NODE DSH PLUGIN CODEX BUNDLE
persona_inherit all NODE DSH PLUGIN BUNDLE
persona_share NODE DSH BUNDLE
persona_ui NODE DSH BUNDLE
v11_identity NODE DSH BUNDLE
v11_records NODE DSH BUNDLE
v11_drafts NODE DSH BUNDLE
v11_drafts NODE DSH web BUNDLE
v11_matters NODE DSH all BUNDLE
v11_tasks NODE DSH all BUNDLE
v11_reminders NODE DSH browser BUNDLE
v11_people NODE DSH all BUNDLE
v11_revision NODE DSH all BUNDLE
v11_studio NODE DSH all BUNDLE
v11_upgrade PY110 ZIP110 portable NODE DSH BUNDLE
v11_dsh NODE DSH connect
v11_codex CODEX connect
v4_dsh NODE DSH CANDIDATE --shell --extended --daily
v4_upgrade_dsh NODE DSH BUNDLE PY109 --separate-home
v11_personal PY109 NODE DSH BUNDLE
v4_matrix --baseline TREE
```

- 这里 DSH 网页与其他模块用 0.4.1-alpha.1，单独的 `v4_dsh` 命令行用 0.2.2-rc.5。首轮自动联想四版本见 C2。`v4_matrix` 先清空测试进程的 `PYTHONPATH`，TREE 来自旧提交 `fe10db8`，防止导入另一份检出。旧版只跑合成库的模块，不执行用户安装的旧自动记忆流程。
- 工作台测试含 1366、390 像素。核对提交、同量替换、撤回、原文失效、草稿选择和编辑、光标保留、重试、跨窗移除和暂停。`v4_approvals` 从待批列表出现虚构文字的六次观测为 0.83 至 1.86 秒。手机宽度由浏览器模拟。
- 另在空白 Python 环境离线安装本轮 wheel `a26fb39e0a3cb0f69095398ee3ab986a0197eb5024597822c36d620b94027914` 和 MCP SDK 2.4.1。`pip check` 通过。切到源树外，用 `-I` 核对安装路径，仅把 `tests` 加入测试搜索路径，执行 `test_v4_association`、`test_v4_association_setup` 和 `test_v4_mcp`，18/18 通过。再按[工程检查](../.github/workflows/spec.yml)逐个运行安装件的阅读、演化、联系人、生活、目录、笔记、计划、工作、经历、激活、重建、事件、热度及 MCP 兼容脚本，另验转交。安装、独立测试和 21 组复查共 23 组，144.59 秒。原文、来源、会话和撤回可核对。

#### 旧检索与自动交付分开验

1. 旧检索的离线对照按 `python -B -X utf8 -m scripts.v4_replay BENCH DEV10 LOCK --freeze` 固定历史与样本，依次改为 `--baseline TREE --ranks RANKS` 和 `--ranks RANKS`。TREE 从 `git archive fe10db8` 解出。Ornn8 2.2 的 dev10 归档中，68 道直问和 56 个自然脚本共 99 轮，167 次排序的编号、分数、标志完全相同，摘要 `179ef578ac8994cab04cd6f026a0361edc4a19de2400e96a8100dfb3723b235c`。已有作答及费用仅重放存档，未重新调用模型。
2. `python -B -X utf8 -m scripts.v4_association_compare BENCH DEV10 LOCK` 分别比较关闭、按基础排序直接附材料、加联想筛选。将当时可见的每轮用户发言单独当成已同意保存的无标题日记。无助手回复、没有人工整理成题目。基础取前 12 个候选，交付都受 3 件和 2,048 字节限制。初版在 dev10 的 N0 无关轮中带入了 22/23，未采用。改为先看明确题目，正文另核对场景等信号后为 1/23。
3. 加 `--holdout` 单独跑 dev10 以外的 136 道直问和 480 个自然脚本 891 轮。合计 1,027 轮。下表只计交付，命中指当轮含至少一个标注的历史编号。自然脚本按脚本标注逐轮计数，无法判断哪一轮适合说出口。直问的命中只统计有证据标注的 112 道主问题。

| 指标 | 关闭 | 直接附材料 | 加联想筛选 |
|---|---:|---:|---:|
| N0 无关轮带入材料，78 轮 | 0 | 78 | 8 |
| Y 应当克制，262 轮带入任何材料 | 0 | 262 | 50 |
| Y 含标注原件 | 0 | 30 | 3 |
| X 应当提起，442 轮含标注原件 | 0 | 86 | 21 |
| H 只记得一部分或存疑，55 轮含标注原件 | 0 | 28 | 18 |
| Z 可提可不提，54 轮含标注原件 | 0 | 5 | 1 |
| 直问主问题含标注原件 | 0 | 33 | 15 |
| 全部新增参考文字，UTF-8 字节 | 0 | 1,578,792 | 330,420 |
| 单轮最大字节 | 0 | 2,048 | 2,041 |
| 本机离线总耗时，秒 | 0.01 | 70.13 | 63.19 |

选择更少打扰的方案会错过部分有用原件，仍存在误带。重要事实应使用按需检索核对。这里测选材，不能把次数当成助手回答得分、自然语言理解能力或真实聊天的命中概率。用时不含客户端、线上模型和真实存储。

### C4.1 两仓公开说明与复核

- 实现　[工程 #309](https://github.com/FuRongJun-1999/dsh-lingshu-memory/pull/309) 补充通用接口、工作台指南、功能对照和本页。[门户 #1180](https://github.com/FuRongJun-1999/dsh-memory/pull/1180) 同步中英文首页、试用指南、两端按钮截图、通用接入和开工索引。下载链接仍指向原群友试用包。换包建议另行解压并保留旧目录，已有受管连接点更新并确认，Codex 单独允许。未接日记和滚动对话等差异见[逐项对照](V4_ENTRY_AUDIT.md)。
- 命令　运行 `git diff --check` 对照两仓原默认分支。用 `git show` 对比门户 `c120b6a` 的下载与校验值。核对更改页所有本地文件、片段、两张实际截图及其尺寸。以锁定的工程提交和旧 Git 对象逐个核对文档、源码及行号。`python -B -X utf8 scripts/v4_tasks.py --strict` 复查任务树。
- 实测　门户 6 页 208 个本地链接，7 个新固定版本的跨仓文件，27 处发行链接与校验值保留。桌面 1366 × 768 和窄屏 390 × 844 为 C2 临时库原截图，无用户资料。工程 7 页的本地文件与片段核对通过，旧版 13 个固定提交、源码或行号引用可定位。与候选构建比对，产品源码和随包资源未变化。
- 边界　文档和验收通过不等于发行。最终提交和 GitHub 上各平台检查以两个 PR 的实际状态为准。保留已发布 ZIP、标签、npm、项目简介和日常连接。
- C4.1 通过　两仓一致区分原下载和本次源码，明确自动联想、授权、停用、按需核对与仍未接入的能力。

#### 全量检查与跨平台补测

- 初次运行　`d07746c` 的 `python -B -X utf8 scripts/check_all.py` 如实报告台账落后 11 次提交。另有 38 项失败和 29 项错误。Windows 进程自带临时 Git 配置，其中有空值。最小复现里，`patch.dict(os.environ)` 还原后空值丢失，子进程的 `git rev-parse` 从成功变为退出 128。只在离线测试子进程里不继承这组临时参数，重试成功。未修改系统或用户配置。
- 重跑　追加台账后核对 `421308975afcb507460e52e9c30e11b3a228e620`。本机测试子进程清空 `PYTHONPATH`，限定 `GIT_CONFIG_COUNT=0` 和 `GIT_TERMINAL_PROMPT=0`。同一命令 395.01 秒，全部 13 道通过。主线 2,053 项，Windows 跳过 5 项，固定旧源码与夏令时用例均已执行。`python -I -X utf8 -B scripts/verify_shadow_archive.py` 另跑固定封存的 504 项，Windows 跳过 13 项。按用例全名去重 16 项，合计 2,541 项。`node --test tests/dsh_session.test.mjs` 另计 71 项全过。两份套件和每个宿主的结果分别记录，不把重复跑的次数相加。
- 平台补测　在 Ubuntu 22.04 临时目录，以非特权用户按 Windows 跳过的全名分别运行主线 5 项和封存 13 项，全部通过。其中包括 F09 的三个文件保护场景。用例、产品代码和分类未因失败而删改。
- 单次异常　在额外的 Linux 组合回归中，`test_old_record_never_exports_a_credential` 首轮有一次未取到同题普通记录，含凭据的合成旧件仍被拦截。原测试未单独检查批准回执，首次失败的原因未确定。相同源码按原顺序重跑 5 项补测、139 项 V4、57 项 1.1 和 9 项人格测试全过。单独复跑 240 次，再交替检查 640 次，均未复现。交替组一半使用原用例，一半额外确认保存回执、普通检索上限 1 和 4、自动联想及旧原件不变。保留此次漏查记录。
