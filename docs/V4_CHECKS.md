# V4 逐项实测与接续

**候选状态**　仅供合成资料试用。首轮只测到的内容和最终打包复核分开记录，判断当前覆盖以最后一次复验为准。标题写「未通过」的阶段即使具备实测字段，也不能作为勾选凭据。

## 暂停交接

2026-12-28 已核对留存记录。[任务树](V4_TASKS.md) 已登记 32/38 项，首项 P8.3，详见[剩余六项](V4_TASKS.md#剩余六项)。本页保留历史读数。同一编号有多次记录时，按代码版本和具体场景判断。严格检查仍应阻止发布。

| 阶段 | 实现与对应版本 | 已有证据及边界 |
|---|---|---|
| 初版 | [3187ad5](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/3187ad57b4784470b9391f7f54ca4c4904451775) 的文件树与原本地 `4d17a16` 相同 | 30 项阶段验收、13 道总检查、原工作台 183 项和旧包联验证据属于此前候选。 |
| 续作 | [d8dcc73](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/d8dcc73ea3333aa3d884a68a59a3e6b0b49521e5) 保存了原本地 `c8ff3cd` 的代码和测试 | Windows 包、DSH 会话、P9 及 P10 专项依次开展。P9.2、P9.3 新增两项通过。各阶段未共用同一份最终安装件。 |
| 交接 | [草稿 PR #300](https://github.com/FuRongJun-1999/dsh-lingshu-memory/pull/300) | 仅整理工程进度。门户另有本地文档修改，未随此 PR 提交。原始日志、临时实例、试用包和本机设置不入库。 |

### 核验入口

| 代码位置 | 验证方式与运行表现 |
|---|---|
| `instance.open_instance`、`desktop.session_for`、`connection.configuration` | P1、P8。重复打开同目录，另建独立人格，再用破损清单、缺失或错配的 MCP 程序检查拒绝分支。 |
| `identities.identity`、`correct_job`、`persona_read.recall` | P2、P3、P10。复现同名检索、换窗、重连与交付前改派，在不同数据量下记录首次及重复检索。 |
| `Persona.agent`、`decide`、`batch`、`switch`、`_reconcile` | P4、P6。默认待批，切换开关后创建、订正、提炼、合并与撤回，旧决定及写入中断分别注入。 |
| `persona_mcp.serve`、`Session.request`、`mountPersona` | P5、P7、P8。独立标准流、单连接多会话、窄屏操作与解压后的真实调用。 |
| `upgrade.inventory`、`rehearse` | P9。逐项核对旧副本和临时预演，故意改变来源、保留未决件或打断预演，限制数据不自动迁入。 |
| `transition.plan`、`prepare`、`activate`、`protected_current`、`rollback`、`Launcher.upgrade` | P9.2、P9.3。见 [迁移测试](../tests/test_v4_transition.py)，核对分主体、原授权、备份、冻结和中断后的增量恢复。 |
| `Persona.configure`、`_sync`、`_dispatch`、`Session.request` | P10.1。见 [跨连接开关与请求重放](../tests/test_v4_control.py) 及 [旧场景复验](../tests/test_v4_preserve.py)。 |
| `v4_tasks.check_tree` | P0。检查遗漏、证据、顺序及严格模式。额外逐条模拟勾选 8 个只有部分记录的项目，全部被拒。 |

[任务树](V4_TASKS.md) · [回归表](V4_BASELINE.md)。所有模拟审批只在临时合成实例内进行，未操作现役配置或审批。使用 Windows、Python 3.12，除另注外均从工程根执行。完整记录保存在本机，仓库只放复跑方法与结果。验收范围按小节列出的条目界定。

## P0.1 P0.3 入口与防漏

- 版本环境　2026-12-27，工程 fe10db8、门户 0cf47f7 两个独立工作树。
- 复跑命令　`git rev-parse HEAD`，`python -X utf8 -B -m unittest discover -s tests -p test_v4_tasks.py -v`，`python -X utf8 -B scripts/v4_tasks.py`。
- 实测结果　两处基线与远端提交一致。38 条、12 阶段。两个测试通过，漏项、重复编号、缺实测和仅有标题均被拦截。检查器进入总检查。工程与门户入口指向同一清单。
- 未覆盖　结构检查不能证明记录真实。需复跑对照测试，不自动签发发布结论。

## P0.2 原功能基线

- 版本环境　2026-12-27，工程 fe10db8，Windows x64，Python 3.12.10，Node 24.18.0。
- 复跑命令　`python -X utf8 -B scripts/check_all.py`。隔离环境另装 rfc3339-validator，设置 LINGSHU_M1_SOURCE 指向固定的 0.11.4、0.12.0 签出根，分别运行 `python -X utf8 -B -m unittest discover -s tests -p test_legacy_contracts.py` 和同样命令的 `test_isolated_memory_core.py`。
- 实测结果　12 组退出码 0。1,846 项用时 251.279 秒，1,828 通过、18 跳过。两个缺依赖组 6/6 和 70/70 补测成功，覆盖原跳过中的 13 项。登记 F01–F46，不将旧版结果充当新路径验收。
- 未覆盖　5 项 POSIX 权限、所有者和硬链接检查。未实测生产切换，旧 S6 仍为 BLOCK。

## P1.1 P1.2 实例与原件

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p test_v4_instance.py -v`。
- 实测结果　2/2。open_instance 重开同号、第二实例不同号，旧库拒绝接管。两会话通过同一版本目录读写；同令牌只存一次，撤回后历史隐藏，篡改 Markdown 后拒绝读取。
- 未覆盖　尚需在 MCP 与浏览器各自的实际入口联验。

## P2.1 P2.2 工作匹配

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p test_v4_identity.py -v`。
- 实测结果　2/2。首次把“研究 甲”错归到“研究”，现仅在明确续接语句下做前缀匹配。验证了同名复用、数字差异、歧义新建、独立会话、重开、未知和跨实例凭据拒绝、手工纠正及旧窗口冲突。
- 未覆盖　调用者需交回本窗口首次取得的随机值。没有可信连续性时只续接工作，不开放上一窗口私有内容。

## P1.3 P2.3 P8.1 桌面和 AI 使用同一份原件

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`，另跑 `python -X utf8 -B -m scripts.v4_browser`。
- 实测结果　18 项通过。默认目录首启、二开、独立新建、老目录和损坏目录拒绝均符合预期。AI 新增后桌面按原事件和时间订正，原工作只收到订正版，两笔提交指向同一份原件历史。浏览器修正工作，旧提案失效，旧成果仍保有原归属。
- 未覆盖　新路径不自动转换旧版资料。未在持有人日常目录启动。

## P3.1 P3.2 P3.3 检索时先定范围，交付时重验

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`。
- 实测结果　同名多条在两工作三窗口内按范围和条数返回。跨工作另见三条正式成果，附原工作，不能以此改写目标。其他会话私有项与待批件均没有交付。二次读取时注入工作变更，返回过期错误。过时订正、反证、撤回及归属损坏均挡住旧答案。
- 未覆盖　没有运行在线模型回答。工作名由 AI 归纳并传递。通用 MCP 无可信聊天标识时，依赖客户端保护本窗口凭据。

## P4.1 P4.2 P4.3 权限、待办和并发恢复

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`，配合 `python -X utf8 -B -m scripts.v4_installed <解压目录>`。
- 实测结果　默认待批、拒绝、编辑后批准、多项批准含过期项部分受阻、旧开关失效、完全访问不追批、重复批准、两端竞争和写入前后中断均已验证。桌面和 MCP 进程即刻读取同一开关。七个工具没有批准和换权限操作。
- 未覆盖　模拟进程边界的故障注入，未模拟物理掉电。本机工作台面向独享系统账户。

## P5.1 P5.2 P5.3 同一个 stdio 入口

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`，其中 `test_v4_mcp` 使用 MCP Python SDK 2.3.0。
- 实测结果　同一份程序和参数输出通用 JSON、编辑器 JSON 和 TOML，中文路径及空格可用。实连发现七个工具。两个窗口复用进程时不能互查会话私有项，重启后原凭据仍可找回。假凭据、缺凭据、越权撤回和切换请求被拒。
- 未覆盖　实际宿主产品的行为单列 P10.2，标准客户端复跑不代替产品联验。

## P6.1 P6.2 共同经验保留来源

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`。
- 实测结果　提炼保留原件引用、工作、时间和条件。另一工作可查共同结论，主动查证可读原工作依据。拒绝不存在及私有依据。审批不产生核准标记。订正保留条件，依据发生订正、反证和撤回后共同结论不再交付，撤掉反证后可复查，历史仍在。
- 未覆盖　完整技能演化和长期自我另验 P6.3。

## P4.4 P6.3 完全访问与原有能力复用

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`。
- 实测结果　在单人格磁盘实例上复跑 9 个原有场景的原始断言，覆盖变化识别、主动补证、分层调阅、知识换版、技能、关注偏好、复盘、技能再验及自我六问。自我偏好在独立重开后可续用和订正。可直接提炼、合并同一工作内的重复项并撤回，合并只形成一笔提交。默认审批下列出合并目标，处理前旧版仍可查。
- 未覆盖　AI 自我笔记与原六问依据分别验证。AI 记入偏好不会代人核准六问，不会执行技能。合并不接受带证据的内容、不同范围或已核准资料。

## P7.1 P7.2 工作台实机浏览器

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m scripts.v4_browser`，使用 Playwright 和 Chromium。
- 实测结果　1366×900 和 390×900 均完成首页、修改后批准、批量批准、拒绝、切换、工作过滤和纠正，查看连接配置。逐页操作全景、日记、图书馆、联系人、搜索、计划、经历核对、人物经历树、自我六问、复盘、演化、技能、交接及设置，页面无 JS 异常或整体水平溢出。
- 未覆盖　两种宽度均为桌面浏览器，未覆盖真实手机和各种缩放比例。旧功能的全部编辑路径另按基线核验。

## P9.1 离线升级盘点

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p test_v4_upgrade.py -v`。
- 实测结果　4 项通过。只读统计合成个人、受管和共库副本，计入待审、重复、多主体与未知归属。试放单人历史、订正、反证与撤回后完整读回，与旧字节备份比较一致。写入伴随文件、预览后改变、受限内容和目标已存在均阻断。注入中断后原库及备份可查。
- 未覆盖　只限离线副本。受管和共库只盘点，不能自动迁入。无日常目录切换、增量回退或升级向导。

## P7.3 查找和纠错闭环

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m scripts.v4_browser`。
- 实测结果　两种宽度都点击最近原件和证据面板，修改正文后 MCP 只读回新正文。全局检索结果按工作筛选，打开历史看见两版，关闭只见新版。归档后停止交付，移出归档后恢复，明确撤回后再次不可见。
- 未覆盖　工作台过滤作用于当前检索结果。MCP 范围限制在排序前执行。恢复针对归档，撤回保留原始历史。

## P8.2 连接与首次记忆

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m scripts.v4_windows <新目录>`，再 `python -X utf8 -B -m scripts.v4_installed <解压目录>`。
- 实测结果　PyInstaller 6.22.3 与 MCP 2.3.0。打包的 Tk 窗口在临时应用目录连续两次点击开始使用，默认人类批准且人格保持。Chromium 点击复制配置后以 SDK 实连，另以打包的 stdio 接收两轮请求，浏览器批准和切换、同工作换窗、私有隔离均通过，自动化约 4.5 秒。
- 未覆盖　用浏览器测试替身接收剪贴板文本，未覆盖系统剪贴板。工作台联调使用同版源码启动的页面，冻结 GUI 另跑自检。不是新手计时，未在全新机器上验收。

## 未通过 P9.2 P9.3 受限副本保留原状

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p test_v4_upgrade.py -v`。
- 实测结果　无额外限制的单人副本可核对后预演。受管和共库停在统计阶段，旧提案、重复与异动会阻断。没有默认入口接管。
- 未覆盖　未完成逐主体受众映射及重新授权、带增量回退、旧写入者隔离、分叉恢复与向导。保留未通过。

## 未通过 P10.2 宿主分开记账

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m scripts.v4_codex <codex.exe>`，`python -X utf8 -B -m scripts.v4_client <node.exe> <DSH安装目录> <解压目录>`。
- 实测结果　Codex CLI 0.172.0 使用临时目录和本机无模型端点。首次通过发现后测试脚本未及时退出，增加超时及调用定位后复跑，两个临时线程真实调用成功，覆盖跨工作与换窗、私有隔离、审批和切回。DSH 0.3.0-rc.5 的 McpClientHost 实连发现七个工具并确认断开，随附 JS SDK 写入待批并核对不可见。
- 未覆盖　未让日常 DSH 加载试用配置，DSH 本次只有连接器发现。尚无各宿主完整安装、独立人格及模型自然语言全流程实测。

## 未通过 P10.3 同一合成磁盘样本的原检索与新入口对照

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　安装 psutil 后运行 `python -X utf8 -B -m scripts.v4_scale 10000` 和 `python -X utf8 -B -m scripts.v4_scale 100000`。
- 实测结果　一万条初版热查 0.667 秒，复用原有检索端口与交付前原件核验后，原日记引擎首查/热查 0.397/0.007 秒，单人格多部件 0.409/0.021 秒。十万条 45,781,673 字节，默认 32 MiB 拒绝，独立 64 MiB 压力测试分别 4.337/0.009 和 4.464/0.149 秒，进程驻留约 338 MB。两组命中相同，破坏对应原件后停止交付。
- 未覆盖　单次样本，使用人工共同记录，两个入口的工作量不同。未完成动态身份大库、原模型逐题作答和误用率比较。十万条超出默认上限，热查仍有差距。

## P11.1 P11.2 候选说明与旧版边界

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　工程运行 `python -X utf8 -B scripts/public_guard.py`。双仓比对 `docs/V4_TRIAL.md` 和门户 `V4_TRIAL.md` 的正文，解析门户根目录与工程 V4 文档的本地相对链接，逐项确认目标存在。
- 实测结果　双仓中文操作正文一致，门户中英文指南互链，160 条本地链接检查通过。候选包内含离线说明。保留原版下载，标明新建、接入、首次审批、换窗、模式、故障、退回旧配置和增量限制。
- 未覆盖　仅核对本地文件及相对路径。未发布新页面，未改远端下载或 npm 标签，原有外部网站未逐一再验。

## 未通过 P8.3 P10.4 免安装候选，等待独立使用者

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　在独立构建环境用 `python -X utf8 -B -m scripts.v4_windows <新目录>` 打包并解压，再运行 `python -X utf8 -B -m scripts.v4_installed <解压目录>`。
- 实测结果　Windows 构建 1,163 文件，含 Tk、stdio、程序配对校验值和离线指引。补回启动器标题中的工程版本号后重建，解压后重复首启、配置调用、批准、重新连接和权限切换均通过，本机自动回归耗时 4.97 秒。
- 未覆盖　本机安装过开发工具。没有干净 Windows 机器、独立新手五分钟记录、完整升级失败回退或系统签名验证，自动化耗时不计入新手目标。

## 未通过 P10.2 P11.3 最终解压件复验

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B -m scripts.v4_codex <codex.exe> --bundle <解压目录>` 和 `python -X utf8 -B -m scripts.v4_client <node.exe> <DSH目录> <解压目录>`。
- 实测结果　试用包 SHA-256 为 `e479685dc67c57ac1ee852893f7301df0d1bf0e77343c7e095af825ad696241c`，35,781,033 字节。ZIP 全部成员完整。Codex 两个临时线程、两个独立 MCP 服务均已调用。第一次退出遇到 Windows 临时目录释放滞后，测试中显式取消线程订阅并有限重试后退出为零。DSH 0.3.0-rc.5 的原生连接器已在隔离注册环境中调用工具，覆盖默认审批、完全访问、切回、独立人格、跨工作只读、私有隔离和注销。JS SDK 另验待审不可见。
- 未覆盖　DSH 使用原生连接及工具执行代码和临时工具注册表，未完成整个宿主从安装到自然语言交互的验证。缺新手、受限升级和模型答题对照。维持不发布。

## 未通过 P10.1 跨平台复跑及功能对照

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　`python -X utf8 -B scripts/studio_browser.py`，`python -X utf8 -B scripts/verify_reading.py`，`python -X utf8 -B scripts/verify_evolution.py`。Ubuntu 复跑 Windows 跳过的 `test_journal_open`、`test_markdown_originals`、`test_trial_safeguards` 中 5 个 POSIX 用例，再发现 `test_v4*.py`。
- 实测结果　原浏览器 183 项全部通过。原合成阅读核对通过，含 772,831 个有向边界，演化 1,200 份材料包、768 份原件包和 400 张证据图均通过。Ubuntu 22.04 隔离 Python 3.11.0rc1 补测 5/5，通过。新增测试另跑发现升级副本中间目录权限问题，逐层创建私有目录并重验源文件后，Linux 通过 24 项、跳过 SDK 1 项，Windows 新增 25 项全过。
- 未覆盖　见功能基线逐行范围。原版专项通过不外推到每个新入口。旧限制、宿主导入和自动日记等替代路径未全部核对。

## 未通过 P10.1 P11.3 本轮总检查和发布阻断

- 版本环境　2026-12-27，fe10db8 上的 V4 候选，Windows，Python 3.12，合成实例。
- 复跑命令　将 `LINGSHU_M1_SOURCE` 指向原测试所需的两份固定旧源码副本，安装测试依赖。运行 `python -X utf8 -B scripts/check_all.py`、`python -I -X utf8 -B scripts/verify_shadow_archive.py`、`python -X utf8 -B -m scripts.verify_studio_sources`、`ruff check .` 及 `python -X utf8 -B scripts/v4_tasks.py --strict`。
- 实测结果　Windows 13 道总检查全部通过，1,871 项用时 269.321 秒，1,866 项通过、5 项因平台跳过，后者在 Ubuntu 补测通过。另跑封存 504 项，491 项通过、13 项跳过，与主线有重合。静态检查、工作台脚本说明和两仓相对链接通过。初次失败来自新增七个测试文件的清单漂移，核对所有原样例和 22 项原判据完全一致后补登记摘要并保留上版清单。启动器版本号缺失已修复。打包组件缺失、错配会拒绝生成配置。严格验收返回 1，尚缺 8 项。
- 未覆盖　仅判定本机试用范围通过。完整工作任务树仍有缺口，未替换现役版本，未授权或执行外部发布、真实库迁移或模型费用操作。

## 未通过 P8.3 Windows 包与 DSH 首次启动

- 版本环境　2026-12-27，4d17a16 上的候选，Windows 10，Node 24.22.3，DSH headless，模型端仅本机回环。
- 复跑命令　用 `python -X utf8 -B -m scripts.v4_windows 新目录` 构建，核对摘要后解压。对包目录跑 `scripts/v4_installed.py`、`python -m scripts.v4_recovery 解压目录 --previous 前一试用包目录`，另跑 `python -m scripts.v4_dsh Node路径 DSH安装根目录 试用包.zip`。
- 实测结果　开发机上为子进程指定临时用户目录和应用目录，打包程序 PATH 只留 System32。试用包 SHA-256 为 `d3f683b42c24425e124e4112a670cdf4bf4cfe56b1baed967108e90557513baf`。打包程序与 MCP 联调 7.11 秒。错配格式、损坏页面时两个进程均以 12 退出，逐文件复核未改数据，上一版可重开。DSH 0.3.0-rc.5 两次独立会话从 ZIP 到复述随机值 9.91 秒。最初误把宿主后台请求当成主会话，拆开后通过。模型端使用本机脚本应答器。
- 未覆盖　开发机上隔离进程的自动化记录。尚无独立干净 Windows 计算机和首次使用者的计时，不能据此签发干净机结论。

## P9.2 逐主体迁入与受众复核

- 版本环境　2026-12-27，4d17a16 上的候选，Windows，Python 3.12。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4_*.py' -v`，重点核对 test_v4_upgrade 与 test_v4_transition。
- 实测结果　29 项通过，其中 8 项升级测试。个人副本对照订正、反证、原话、撤回及时间。旧受管两人分别生成两个独立人格，在原权限下核对原件，错人、撤权、错版均拒绝。共库日记全链与受限历史同实例封存，撤回件不可读，完全访问不放宽受众。
- 未覆盖　仅含合成副本。旧受众没有等价身份时只在同库保留历史，不能直接当作共同记忆检索。核对受限原件需原入口仍授权。未接管在用目录。

## P9.3 备份、切换和带增量回退

- 版本环境　2026-12-27，4d17a16 上的候选，Windows，Python 3.12。
- 复跑命令　同 P9.2 并执行 `python -X utf8 -B -c "from scripts.windows_trial import first_use; raise SystemExit(first_use())"`。
- 实测结果　备份、切换、回退三处模拟公布前中断，可继续。旧写入、双侧分叉及原件破坏均停止。回退验证旧格式新增 1 批，完整副本另保留会话私有 1 批和待审 1 项，冻结后旧连接拒绝操作。实际 Tk 按钮配合临时选框走完 2 次向导，返回 0。
- 未覆盖　模拟应用中断，未做物理断电测试。旧受管回退数据不复制凭据、旧授权或密钥，仍需原权限环境。旧格式无法表示的增量可在 return/complete 中完整续用。

## 未通过 P10.1 专项复验与中断位置

- 版本环境　2026-12-27，Windows，Python 3.12，续作代码，合成实例。次日复核中断前输出。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p 'test_v4_*.py' -v`。浏览器单独运行 `python -X utf8 -B scripts/studio_browser.py`，总检查见前文。
- 实测结果　首次专项有 1 个错误和 1 个失败。补回练习入口夹具，确认禁用的目标对调用端显示为 `stale_target` 后修正断言。复跑 31 项通过，用时 7.897 秒。其中一个测试在新实例复用 23 个旧场景，不能累加为 54 项。浏览器仅留下 `test_add_two_alternatives` 和 `test_archive_keeps_evidence_and_challenge_keeps_other_route` 两项 ERROR，缺少完整堆栈。Linux 本轮无可判定输出。
- 未覆盖　不能推断浏览器错误原因。仍需在同一候选完成浏览器、跨平台、完整总检查和 F01–F46 逐项对照。中断后未恢复上述运行。

## 未通过 P10.3 一万条完成，十万条中断

- 版本环境　2026-12-27，Windows，Python 3.12，续作代码。旧入口默认上限 32 MiB，单人格入口改为 64 MiB，旧版指南尚未同步。
- 复跑命令　在独立测试环境分开运行 `python -X utf8 -B -m scripts.v4_scale 10000` 和 `python -X utf8 -B -m scripts.v4_scale 100000`。
- 实测结果　一万条两条路径均命中 `day-0`。旧引擎首查 0.398 秒、热查 0.007 秒，进程驻留 61,382,656 字节。单人格首查 0.416 秒、热查 0.022 秒，进程驻留 61,255,680 字节。破坏原件后单人格查阅返回 `integrity`。十万条仅记录样本为 45,781,673 字节，没有写完、查询或损坏验证的结论。
- 未覆盖　单次读数中热查较慢。仍缺十万条本轮完整对照及 Ornn8 2.2 同题交付、回答、误用和成本。早期手动扩大容量的测试与本轮条件不同。

## P8.3 Windows 免安装与首次接入

- 版本环境　2026-12-28，接续 `1f47041`，Windows 10、Python 3.12.10、PyInstaller 6.22.3、Node 24.22.3、DSH 0.3.0-rc.5。首轮干净索引快照 `d9e5042`，打包输入 SHA-256 `34f339cf96751f9d5301541da495951b28f91932047f3241205271f7ee6cb65c`，ZIP SHA-256 `8718e9c77a44b64c8ef0e2cff8ead822a96f846b8b2546dade231c76ab4f181b`。
- 复跑命令　在构建环境执行 `python -m scripts.v4_windows 新目录`。测试环境安装 MCP SDK、Playwright Chromium、psutil。依次运行 `python -m scripts.v4_bundle_check 包.zip`、`python -m scripts.v4_installed 解压目录`、`python -m scripts.v4_recovery 解压目录 --previous 前一试用包目录`、`python -m scripts.v4_dsh Node路径 DSH安装根目录 包.zip --web`，去掉 `--web` 另跑 headless。
- 实测结果　构建临时文件占用改为有限重试。修正截图变量遮蔽和换窗时阻塞页面的等待方式后复跑。核对 1163 个文件、许可证和随包说明。Tk 默认入口、两次重开、批准与重连联验 6.34 秒。篡改版本、说明或页面时两个入口均以 12 拒绝，实例逐文件摘要未变，旧试用程序可重开。空白 DSH Web 使用逐项复制并实点测试连接，发现七工具，批准前查不到、批准后换窗取回随机值 12.41 秒。另起 headless 10.48 秒。
- 未覆盖　按本轮确认，使用同一台 Windows 的全新 DSH 环境，未测独立裸机或真人用时。软件包进程 PATH 只留 System32，宿主另加 Node。脚本解压并触发打包的 Tk 按钮，接管浏览器打开和剪贴板，Web 表单由自动化填写，headless 自动转入连接配置。浏览器禁用 GPU，全程只用合成资料及固定协议应答，无模型调用。未测签名、杀毒软件放行与真实资料切换。

## P10.1 新旧功能逐项对照

- 版本环境　2026-12-28，在 `99e0663` 上增补回归夹具。改造前基线 `fe10db8` 独立导出，候选打包源码摘要 `6347048408a244f136100ea076b66983d6e6f79e82bfd897ff1fa6340ab3cc1c`。Windows 10、Python 3.12.10、Ubuntu 22.04 临时 Python 3.11.0rc1，浏览器关闭 GPU。
- 复跑命令　先单跑 `python scripts/studio_browser.py BrowserTests.test_add_two_alternatives BrowserTests.test_archive_keeps_evidence_and_challenge_keeps_other_route -v`，再去掉用例名。运行 `python -m scripts.v4_matrix --baseline 旧源码`、`python -m unittest discover -s tests -p "test_v4_*.py" -v`、`python scripts/check_all.py`、`python -I scripts/verify_shadow_archive.py`、`python -m scripts.verify_studio_sources`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -m scripts.v4_browser`、`python -m scripts.v4_installed 解压目录`。在 Linux 补跑 Windows 跳过的 5 项。独立安装同树 wheel 后按 `.github/workflows/spec.yml` 顺序运行阅读至热度、原 MCP 及 Codex 离线专项。
- 实测结果　原两例单跑及整套 183 项通过。13 道总检查全过，Windows 1882 项中 1877 通过、5 项 POSIX 跳过，在 Ubuntu 补验 5/5。V4 专项 Windows 36/36。新旧各 40 个模块、543 项通过、3 项平台跳过，用例名和状态完全相同。[逐项对照](V4_BASELINE.md) 覆盖 F01–F45。新实例补齐事件重建 9 分支、长期热度、日历边界、中文检索、核对单例外、材料缺口和受限交接。首次定位管理入口遗漏「更多」，修正后实连验证暂停、禁用日记、恢复、撤权及旧连接。DSH 旧插件 68/68，原 wheel 专项 21 组通过，1366 与 390 像素无页面异常。
- 未覆盖　F46 多机同步从未提供。Linux 临时环境缺 MCP SDK，单人格 35 通过 1 跳过，已在 Windows 实跑。封存实现另计 504 项中 491 通过、13 跳过。旧角色、发布、历史导入及自动日记按兼容入口回归，不将它们宣称为新增 AI 工具。不含生产断电、真实授权或用户数据迁移。

## P10.2 同包宿主与连接权限

- 版本环境　2026-12-28，Windows，ZIP `9b93009cfad6f10847ead6f454f1f0b8b840663ed5d5476a1d045afa38049227`，与 P10.1 的打包输入一致。Node 24.22.3、DSH 与原生客户端 0.3.0-rc.5、JS SDK 2.2.0、Python SDK 2.3.0、Codex CLI 0.177.4。
- 复跑命令　依次执行 `python -m scripts.v4_dsh Node路径 DSH安装根目录 包.zip --web --extended`、`python -m scripts.v4_client Node路径 DSH安装根目录 解压目录`、`python -m scripts.v4_codex 程序路径 --bundle 解压目录`、去掉 `--web` 的 DSH 联验、`python -m scripts.v4_installed 解压目录`。
- 实测结果　DSH Web 通过四次复制将服务加到空白宿主，实点测试连接共七工具。Web 和 headless 各六个新聊天，批准前不可见，新窗取回随机约定，分别 11.16、7.97 秒。完全访问下的私有内容留在原会话，跨工作明确查证才显示成果及出处。撤权后写入待批，再切回完全访问不追批，拒绝后未交付。原生客户端与 JS SDK 各四阶段，逐次重连并释放，拒绝另一人格的凭据。真实 Codex 应用服务两个临时线程和两个独立服务通过。Python SDK 跨进程重连、部件开关和异人格拒绝通过。
- 未覆盖　DSH 仅固定协议应答，无推理。Codex 仅用临时目录调用应用服务的工具接口，无对话模型请求。未用日常账户，未覆盖其他版本的宿主界面、真实模型选取工具的准确率或操作系统用户之间的隔离。

## 未通过 P10.3 初次完整串行对照

- 版本环境　2026-12-28，`b294b42` 与新计量脚本，DSH 0.3.0-rc.5。固定一条工作、原会话一条私有，其余是普通合成日记。问句和预算固定，先后独立打开同一份账本。旧默认 32 MiB 对超限样本须拒绝，之后单次按 64 MiB 对照。一次只运行一个档位。
- 复跑命令　依次执行 `python -m scripts.v4_scale 数量 --node Node路径 --dsh DSH安装根目录 --bundle 解压目录`，数量依次 100、10000、100000。首查和后续五次分别计时。用本机固定的 Ornn8 2.2 合成抽样与原答卷，费用上限为零。
- 实测结果　命中、范围、损坏拒绝和清理通过。单人格热查五次中位数在一万条为 80.33 毫秒，十万条为 995.58 毫秒，旧引擎分别为 8.36、16.07 毫秒。超出 4096 个可见编号且存在不可见项时反复全量排序，另有归属与依赖扫描。此轮保留为优化前对照。
- 未覆盖　首次对照存在明显性能回退，不作为整体验收凭据。后续按同一规模和查询对照，排序、原文、跨工作、会话和损坏检查都需重跑。
