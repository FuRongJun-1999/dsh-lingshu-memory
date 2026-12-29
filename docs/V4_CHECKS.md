# V4 逐项实测与接续

## 1.1.0 开发验收

## R3.1 R3.2 R3.3 R3.4 R3.5 R3.6 R3.7 R3.8 R3.9 R3.10 R3.11 R3.12 · 人格、成长与上下文交付

- 版本环境　Windows x64、Python 3.12，DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1（下文称三版 DSH）。临时目录，串行，禁用模型和 GPU。补测 Codex CLI 0.177.4 应用服务。
- 实现内容　在现有单库内记录已确认人格和建议。工作台专页逐次预览、核对和确认。握手提供固定价值及已确认的人格，近期资料按受限摘要与可回查索引分开交付。DSH 每轮重取说明。Codex 应用服务会复用旧握手，已改为只对本实例点选接入的受管段更新随机版本并核对原文。
- 复跑命令　`python -m scripts.v11_profile NODE DSH目录` 和末尾加 `web` 各跑三版，另跑 `python -m scripts.v11_profile codex CODEX程序`，回归 `test_v4_{mcp,persona,control,daily,plan,instance,setup}` 与 `test_v11_{origin,revisions,profile}`。
- DSH 实测　三版真实标准流的两档、双库隔离与五版历史均通过。三版网页端实发工具、上下文和工作台持有人按钮均通过。首次 Codex 新线程仍有旧版，刷新握手后复测成功。网页验收曾将宿主追加的提醒误当工具回执，改按本次调用编号严格核对后全程通过。专项单测 76 项通过。
- 未覆盖　使用临时实例、合成输入、固定回环应答。只验宿主实际发出的上下文与回执，不证明模型是否遵循，不具备任意语义冲突自动判定能力。已经进入宿主旧聊天的历史无法追溯抹去，需按提示新开聊天。第三方宿主的自动加载取决于其实际支持。
- R3.1 通过　对照 3.4 冻结原句。伪造 core 等管理字段、普通写及历史入口均不能改动，恢复后原句仍在。
- R3.2 通过　空白、超长、控制符、无有效文字拒绝。默认、编辑、导入预览后才生效。
- R3.3 通过　真浏览器导入含引言、重名和未知区文本，单区修改、切回全文、提交重开完全一致，另核对混合换行。
- R3.4 通过　三版 DSH 首轮系统说明、Codex 实际首轮命名空间均带约束和对应版本，未提示助手手工读取。
- R3.5 通过　只提供有效经历和计划等类型与日期摘要，memory_status 另给可回查题名和编号。验证待批、私有和失效材料不进入摘要。
- R3.6 通过　DSH 正式提交建议，核对依据、理由、差异、影响、复核提示和完整文本。重复仅留一份，依据失效阻止确认。
- R3.7 通过　两档分别拒绝工具自批和直接改写，人格建议不混入普通审批。完全访问下仍经独立按钮确认。
- R3.8 通过　明确违反可信协作、冒充、绕过人类批准等测试均拦截。否定句与未明语义交持有人复核。
- R3.9 通过　停用及恢复各增一版，连续五版可追溯，旧预览失效。网页恢复后下一聊天实际加载所选版本。
- R3.10 通过　把指令写入题名、普通资料、日记、自我笔记、计划、人物资料，均未进入系统说明。
- R3.11 通过　两个同时存活的实例分别取得各自提示词和 ask、full 模式，交叉检索无另一库内容。
- R3.12 通过　同一 Web 进程切换人格、暂停、恢复、断开均不交付旧值。Codex 原聊天收到刷新提示，新线程更新，暂停、恢复、原连接断开复测通过。

## R2.1 R2.2 R2.3 R2.4 R2.5 R2.6 R2.7 R2.8 · 稳定编号和同库修订历史

- 版本环境　Windows x64、Python 3.12，DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1（下文称三版 DSH）。临时目录，串行，禁用模型和 GPU。
- 实现内容　新增同库追加式业务版本、发布意图和当前可见目录。原账本保存原文、确切版本与引用。更名、事项、关联与原件修订回执在同一实例锁下核对。
- 复跑命令　每版 `python -m scripts.v11_records NODE DSH_DIR`。另跑 test_v11_revisions、test_v11_origin、test_v4_mcp、test_v4_persona、test_v4_control、test_v4_daily、test_v4_plan、test_v4_instance、test_v4_setup 共 71 项。
- DSH 实测　三版均经 DSH 官方执行器、合成事件与真实灵枢标准流实调。初次回归发现查回执会修改提交状态，已改为只报 publishing，补齐前拦截不完整查询。三版复跑及原回归均通过。
- 未覆盖　本阶段对照稳定编号、兼容和持久化。任务显示名与排期联动归 R7，人物完整操作归 R9，旧版实包往返归 R12。
- R2.1 通过　同实例重开后人格、初始版本和聊天标记不变。另一实例三者独立，不读取前者资料。
- R2.2 通过　同一 DSH 聊天建立两个事项、两份同名任务、两张同名人物卡并订正原文，工作身份仍为一个。
- R2.3 通过　事项更名后原编号不变，旧名、新入口和关联查回同一现行版，主事项下恰好五项。
- R2.4 通过　同名的两人和两项任务各有唯一编号。只改指定的卡片及任务显示名，另两项保留。
- R2.5 通过　首版和第二版的原号、修订说明、作者、时间和来源均能按稳定编号或版本编号核对。
- R2.6 通过　主事项和第二入口只指向同一原件。另一聊天从任一入口都看不到私有原件，也不能读取其历史。
- R2.7 通过　同号重放仅一份，异载荷冲突、依赖改名和损坏版本拒绝。提交前中断不交付，提交后中断只报处理中，重开后恰好一版。
- R2.8 通过　旧流程形成的 6 张卡、7 条关系、两版记录可查。旧私有记录未转交，读取前后原件提交头未变。

## R1.1 R1.2 R1.3 R1.4 R1.5 R1.6 R1.7 R1.8 · 会话来源与首轮交付

- 版本环境　Windows x64、Python 3.12，DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1（下文称三版 DSH）。临时目录，串行，禁用模型和 GPU。 Codex CLI 0.177.4，Node 24.18/24.24，Python MCP SDK。
- 实现内容　[接入说明](V4_HOST_CHAT.md)。DSH 按钮登记随包适配器，Codex 用稳定线程。服务逐次核对、在同一实例绑定工作身份，不向自动接入的模型返回凭据。
- 复跑命令　三版各跑 `python -m scripts.v11_dsh NODE DSH_DIR` 及加 `stock`、`connect` 两种参数。`python -m scripts.v11_codex CODEX` 及加 `connect`。两版 Node 各跑 `node --test tests/dsh_session.test.mjs`。另跑 test_v11_origin、test_v4_mcp、test_v4_setup、test_v4_persona、test_v4_daily、test_v4_release 共 71 项。
- DSH 实测　三版各在空设置上点一次接入，两个同开头、同标题的聊天同一进程 A、B、A，重启重选 B、A。每版协议探针 10 次调用，实际服务另做私有原件和断开恢复。早期探针元数据类型、关闭时机、选框和 Codex 命名空间错误均已修正并复测。
- 未覆盖　R1 使用固定测试人格核验传输。真实人格版本、人工确认、暂停和多实例刷新归 R3，100 次和跨事项归 R4，交付包归 R12。无模型推理或真人体验结论。
- R1.1 通过　原生三版首轮均收到服务说明，调用仅带协议、能力和客户端信息。配套接入后 3 版均在每次调用收到宿主来源。
- R1.2 通过　Codex 直调有 threadId，协议轮次另带 sessionId。两条实际线程 A、B、A，重启 B、A，按 threadId 比对相符。
- R1.3 通过　沿用旧 s5 的五种线索和首句排除规则，加宿主原号、创建毫秒、实例与自有事件起点。两套 Node 各 70 通过。输入缺段、空白、转发、注入、头冲突不冒认。
- R1.4 通过　每版 Web 同一个 MCP 进程收到两聊天的不同摘要。切回和再次点击沿用原绑定，工具参数不能传入宿主标识，伪造或混用被拒。
- R1.5 通过　测试实例的指定合成人格逐次出现在 DSH 系统区和 Codex 首轮工具命名空间说明。两宿主在第一次工具调用前已收到，未要求输入触发词。
- R1.6 通过　两宿主退出进程重启后找回原身份。真实服务各保留两身份，A 的私有笔记仅 A 读回，B 扩大查询仍为零。停用拒绝再开。
- R1.7 通过　三版 DSH 和 Codex 的真实首页各点击一次，剪贴板不可用、零输入，重复连接原字节不变，断开恢复空配置。
- R1.8 通过　标准 Python SDK 发现并实际调用七工具，重新连接后继续，另一聊天查不到私有记录。握手说明缺少宿主标识时的限制。

## R0.1 R0.2 R0.3 R0.4 R0.5 R0.6 · 冻结与复现

- 版本环境　Windows x64、Python 3.12，DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1（下文称三版 DSH）。临时目录，串行，禁用模型和 GPU。
- 实现内容　两仓开工入口指向 144 项任务、产品决定、A01–A24。增加可重放基线与回退脚本，保留已有接入与回执检验。
- 复跑命令　在本次记录提交重跑。`python -m scripts.v11_baseline NODE DSH_DIR OFFICIAL_ZIP`、`python -m scripts.v11_rollback_sample NODE DSH_DIR OLD_BUNDLE`、`python -m scripts.v4_daily_dsh NODE DSH_DIR --bundle OLD_BUNDLE` 分别换三版宿主。`python -m scripts.v4_client NODE DSH_DIR OLD_BUNDLE`、`python -m scripts.v4_codex CODEX --bundle OLD_BUNDLE --fresh` 使用隔离联验驱动。另跑 `python -m scripts.v4_matrix --baseline BASELINE`、`python scripts/v4_tasks.py` 及其 4 条测试。
- DSH 实测　三版均复现六组问题，旧候选七组对照、回退复开通过。首次脚本使用过早的查询时刻且误按展示编号查关系，分别改为写后取时和结构化关系接口，全部重跑。
- 未覆盖　未判定 1.1.0 已修复。这里使用 DSH 客户端与合成调用，首轮提示和同进程真实聊天归 R1。矩阵两侧各 3 条 POSIX 文件模式与硬链接用例在 Windows 跳过，Linux 另验。
- R0.1 通过　四份产品文档与任务门禁核对完毕。三版均识别七工具，默认人类批准。旧候选核对完全访问、停用和撤销。人格强制确认列 R3、R5。
- R0.2 通过　工程 main eddae049、草稿 #309 93e6de6b、另有 b81250c 至 339b253 五项本地提交及未提交的回执断言。门户 portal 8ae4f8c4、草稿 #1180 7f6c8baa，保留 MCP、双语试用稿和三图。先冻结 cd2f0aa 和 fc617bc。正式 1.0.10 ZIP SHA-256 `8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a`，同号旧候选 `6fcc32f412941fbe4c1eabff6d0cfb1cbb3389c8ef921e2a2eaffa3325d4edc4`。
- R0.3 通过　F01–F45 对照共 40 个不同模块，各 543 通过、3 跳过。F46 按基线不适用。增量验证旧候选计划、人物、申请、回执、停用、回退与记忆状态，旧候选仍按任务取凭据。
- R0.4 通过　正式包同连接改任务得两份身份（#1183），待批项修订及取消均 stale_target（#1184、#1179），计划写入拒绝且普通知识不进工作树（#1182），联系人仅为资料（#1178），改名移动不接受参数（#1171）。三版拒绝操作均不改变原件。
- R0.5 通过　三版 DSH 客户端、标准 JS SDK 的四个场景和临时 Codex 两线程、批准、切换、交叉查询、断开恢复通过。无日常配置切换。
- R0.6 通过　每版复开提交头相等，7 条关系的依据均可定位，原版和修订版、2 申请、2 身份还在。旧候选回退原库仍 1 原件，完整副本多 1 目标及排期、保留 1 申请，过期预览拒绝。

[任务树](V4_ISSUE_TASKS.md) · [决定](V4_PRODUCT_DECISIONS.md) · [回归](V4_REGRESSION.md)。只接受本轮带 R 编号的实测记录。下方 P 编号对应旧版候选。

## P2.2 P2.3 P5.2 P5.3 · [门户 #1183](https://github.com/FuRongJun-1999/dsh-memory/issues/1183) 一个窗口误开多个会话

- 版本环境　2026-12-29。Windows 便携包正式 1.0.10 与前一候选 `a0930472` 对照源码 `55f4634`。DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1，独立目录、合成姓名与工作。
- 复跑命令　`python -B -m scripts.v4_daily_dsh $node $dsh --issue 1183`、`python -B -m scripts.v4_daily_browser $node $dsh`。另用 `python -B -m unittest discover -s tests -p test_v4_daily.py` 和 `test_v4_mcp.py` 核对 `Persona._dispatch`、`_status` 与工具声明。
- 实测结果　两个对照包在同一连接传两次工作名，各产生一笔待批。第二次没有提醒，单传会话查状态报 arguments。三版客户端的实收附加信息只有客户端信息、能力和协议版本。新开明确提示，恢复不误报新开。只读核对不变更账本或审批记录，工作纠正后可查当前名称。误传任务和会话同时出现时拒绝。跨聊天查回执、暂停、停用和重连通过。0.4.0 另在 1366 和 390 宽度核对工作台标记。
- 未覆盖　连接和窗口没有可靠的一一对应。按反馈提供明示和核对，允许不同会话共用一条连接。助手忽略提示仍可能在同一窗口持有多个值。没有按进程、时间或自报名称替用户决定归属。

## P3.1 P4.1 P4.3 P5.1 P7.1 P7.2 · [门户 #1182](https://github.com/FuRongJun-1999/dsh-memory/issues/1182) 计划原件与日历

- 版本环境　同上两份对照与源码 `dbe5f299`。三版 DSH 的 MCP 客户端依次连接全新实例，工作台使用 Chromium 1366 和 390 两种宽度。
- 复跑命令　`python -B -m scripts.v4_daily_dsh $node $dsh --issue 1182`、`python -B -m scripts.v4_daily_browser $node $dsh --issue 1182`。另测 `test_v4_plan.py`、`test_planner.py`、`test_v4_mcp.py`。覆盖 `_arguments`、`_prepare`、`_receipt`、`_entries`、`showApprovedPlans` 和 `editPlan`。
- 实测结果　两份对照的 plan 均报 scope。普通知识未进入日历。新用例先失败，修正测试中草稿读取和部件元组传参后 3 项通过，旧日历 26 项通过。未批准不可查正文或排期。批准前改题、拒绝、取消、批量同名两项、按编号直达、安排日期和负责人、重新打开通过。三版均验证完全访问、待批重试、明确续接与私有隔离。计划是目标原件，按原有权限和预算查阅。已核对两份更改和一份新增测试让隔离报告来源由 282 变为 283，22 项检查、3 个演示及结论不变。
- 未覆盖　只通过 MCP 创建和查阅任务题文。排期与进度仍在原工作台办理。提取计划不会自动发送提醒、验明事实或更改旧的普通笔记。

## P10.1 P11.2 P11.3 · 双仓使用问题的复查结果

- 版本环境　2026-12-29。工程 `a0930472`，门户 `7f6c8baa`，基线 [V4_BASELINE](V4_BASELINE.md)。补报的三条工程评论与两项新增问题均在本页单列。 仅更新阶段台账后重跑主线。
- 复跑命令　同一候选执行 `python -B scripts/check_all.py`、`python -B -m scripts.v4_matrix --baseline 基线目录`、`python -I -B scripts/verify_shadow_archive.py`、`python -B scripts/studio_browser.py -v`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`。Ubuntu 22.04 使用非管理员账户补验 5 项主线、13 项封存平台用例，再执行 `python -B -m unittest discover -s tests -p "test_v4*.py"`。
- 实测结果　首跑阶段台账落后 10 个提交，超过 6 个的限制，4 条台账用例失败。补录实际读数后完整复跑，4 条恢复，Windows 13 项检查通过。保留 v274 首轮和 v275 复验记录。主线 1,963 项中 1,958 项通过，5 项跳过。封存 504 项中 491 项通过，13 项跳过。全部平台跳过项在 Ubuntu 补齐，另跑 115 项 V4。工作台浏览器 183 项、DSH 会话 69 项通过。F01 至 F45 两侧各 543 项通过，3 项平台跳过，F46 仍不适用。隔离报告首次出现 ACCEPTANCE_DRIFT。282 项来源中仅三份测试新增回归，22 项检查、3 个演示与其他字段完全一致。存档旧记录后六项复核与历史校验通过。三个 Python 安装路径和两个旧插件宿主均完成离线升级与回退。3,699 条仅有程序和默认账户的合成旧件全部暂缓。门户中英指南四个预览和两仓本地链接检查通过。
- 未覆盖　本轮覆盖的用例未见原功能退化。旧版 0.12.1 经桌面转发仍报 403，原转发模块配合已合入旧维护线的处理器及合成授权通过。未开真实 Electron 或处理用户队列，[门户 #1175](https://github.com/FuRongJun-1999/dsh-memory/issues/1175) 保留。未新增 Hive 自动执行、自动签章、事项移动、检索优化或解除旧资料隔离。各套件有重合。未做生产验收、断电或多机迁移测试。

## P8.3 P9.3 P10.2 · 新候选的首次接入、审批与双向升级

- 版本环境　2026-12-29。干净检出 `a093047299d59a797956058f70c0fb56280b881d`，配套门户 `7f6c8baa`。Windows x64，Python 3.12.10，PyInstaller 6.22.3。ZIP SHA-256 为 `9e647f224dad5409fc99de71a92c7d0c4002e04c489d6469ad440dc0014b8beb`。压缩包、工作台、MCP 和独立联验器使用同一份程序源码。
- 复跑命令　按 [独立构建说明](TRIAL_BUILD.md) 核对归档。三版 DSH 分别串行运行 `python -B -m scripts.v4_safety_dsh NODE DSH --bundle 解压目录`、`v4_daily_dsh`、`v4_daily_browser`、`v4_dsh` 的命令行和网页用例及 `v4_upgrade_dsh`。再测 `v4_installed`、`v4_client`、`v4_codex`、`v4_approvals`。
- 实测结果　构建和独立核验均比对两个冻结入口、内置模块与 80 个工作台资源。ZIP 的 1,167 个清单项及清单本身与解压件逐字节一致。三版均拒绝旧联验参数，残留目录不能启动，干净目录能连接。每版同时复测 #303、#305、#306、#308、#310、#311、门户 #1178、#1179、#1181。两种视宽均保留换行、勾选和草稿。六次接入各点一次连接、手填 0 项，调用原七个工具并恢复人类批准。三次回退各恢复兼容记录 1 批，另 2 批和待批 1 项留在新版，重开原助手后工具清空。回退后再用 DSH 向新版申请一条并批准，验证取消、打开完整副本、只升级旧版、取消切换和续办。Windows 无参数打开覆盖新建、已有连接和网页版修复。隔离 Codex 新建、共存、独立人格和恢复设置通过，另测 JS SDK 两档权限及撤权。
- 未覆盖　使用实际宿主、临时目录、合成资料和固定应答。图形联验使用外置同源驱动，另验实际 Windows 启动。以下为自动化计时，未测真人首次使用或模型自主判断。无模型调用、GPU 推理、压测、生产库或发布操作。

| DSH | 命令行首次查回 | 网页首次查回 | 升级、回退、再次升级 |
| --- | --- | --- | --- |
| 0.2.2-rc.5 | 11.20 秒 | 11.22 秒 | 29.47 秒 |
| 0.3.0-rc.5 | 10.72 秒 | 11.62 秒 | 26.22 秒 |
| 0.4.0-rc.1 | 11.03 秒 | 12.00 秒 | 28.50 秒 |

## P8.3 · [工程 #304 补充](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/304#issuecomment-8174936102) 与 [#302](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/302) 交付包检查

- 版本环境　2026-12-29。工程 `23eee0d`，门户 `7f6c8baa`。Windows Python 3.12.10，PyInstaller 6.22.3，使用自建上次候选和不含可执行代码的合成 ZIP。
- 复跑命令　`python -B -m unittest discover -s tests -p test_v4_release.py` 和 `test_trial_safeguards.py`。另对同版本上次可信候选的两个程序调用 `scripts.v4_windows.check_entry`。
- 实测结果　对照版对删桌面程序、丢页面、替换程序或资源后重算的清单有漏检。`v4_bundle_check` 现只取两个固定程序，验证必需文件及全部页面资源。`check_archive` 核对启动脚本、全部 PYZ 模块名、入口及已打包的项目代码。实测两个上次同版程序均被拒绝。缺件、额外程序、资源错配、模拟联验模块和桌面代码变化均不放行。发行组 25 项通过，保护组 7 项中 6 项通过、1 项限 POSIX。
- 未覆盖　问题是验收漏检。未发现先前草稿已带联验代码。只对可信本机构建做内部比对，无法替代来源核实、签名或运行实测。此处未标记 P8.3 完成，另以新候选和 DSH 实测为准。

## P8.2 P9.3 · [工程 #305 补充](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/305#issuecomment-8174935614) 回退前后的助手连接

- 版本环境　2026-12-29。工程 `295b29d`，门户 `9d3b1dd2`。Windows 3.12.10，三个独立 DSH 客户端 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 串行测试。
- 复跑命令　`python -B -m scripts.v4_safety_dsh NODE DSH --issue 305`。单元测试 `python -B -m unittest discover -s tests -p test_v4_release.py`，另跑 `test_v4_setup.py`、`test_v4_transition.py`。
- 实测结果　对照 `7db4a78` 复现顶层已空却遗漏网页连接、手工参数误判和位置丢失没有确认出口。`assistant.retire` 在断开时和回执前两次核对。转义、相对、网络、重复或非标准参数无法核实时保留原件并暂停。三版均通过实际接入、占用重试、其他人格重连、冻结拒连和 Tk 的「完成断开」。取消不写回执，明确确认后只记未核实，旧版副本能打开。另测目录重建、父目录不可达、手工设置并存及复核期间网页连接重现。单测分别 23、16、5 项通过。
- 未覆盖　只检查已登记和现在能发现的位置，不能追踪任意搬迁。只有上一级目录可核实时才提供删除确认。测试器模拟系统对话框的选择，临时目录中保存合成数据，未触及日常助手或启动模型。压缩包另验。

## P4.3 P7.1 · [工程 #311](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/311) 待批内容与原件

- 版本环境　2026-12-29。工程 `f8735de`，门户 `56eeced4`。Windows 隔离 DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 依次使用 Chromium 宽 1366、390。
- 复跑命令　`python -B -m scripts.v4_daily_browser NODE DSH --issue 311`。0.4 另跑不带筛选的全流程、`scripts.v4_approvals`、`scripts.v4_browser`、`test_v4_daily.py` 及 `test_v4_persona.py`。
- 实测结果　对照版标题换行被删、正文首换行丢失，未改也可能提示有改动。已撤回的依据仍显示，聊天停用会丢编辑和选中。`Persona.pending` 重算原文与依据摘要，`showPending` 原位更新。三版都验证原样批准、还原、仅改一项、撤销提示、保留其他卡的输入与焦点、失效后拦截批准及可拒绝。空闲计数、暂停恢复、批量操作与人物卡原流程通过。单测分别 14、10 项通过。
- 未覆盖　自动化输入合成原文，未读真实聊天。卡已被撤销时只提示本地编辑未提交，不把草稿另存。窄屏是浏览器窗口，不代表手机实机。

## P9.3 · [工程 #310](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/310) 再次升级的来源

- 版本环境　2026-12-29。工程 `a65f2fb`，门户 `e544f277`。Windows 隔离启动器，实际 Tk 按钮与三版 DSH MCP 客户端，旧版与新版各用独立合成资料。
- 复跑命令　`python -B -m unittest discover -s tests -p test_v4_release.py`。另跑 `test_v4_transition.py` 和 `test_v4_setup.py`。回退后让 DSH 向完整副本申请一笔，工作台批准后再点升级。依次选取消、打开新版、仅升级旧版、取消切换和继续升级，再查看上次完整副本。
- 实测结果　原入口重现完整副本两条、重新启用的一条，两个确认框都没有解释差异。`quick_upgrade.repeat_review`、`prepare`、`activate` 先核对快照，再持锁复核。实测只查看不多一步，变化后明确选用哪份，确认后再变化停止切换。三版客户端下取消未新建，点选后各自的 2 条和 1 条仍可打开，原件未覆盖。单元测试分别 20、5、16 项通过。
- 未覆盖　没有自动合并两份资料。仅在各自副本操作，不迁入日常资料。该项为源码阶段实测，压缩包联验及连接清理另记，P9.3 待 #305 一并核对。

## P2.3 P3.3 P5.3 · [工程 #303 补充](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/303#issuecomment-8174935189) 会话保护与停用次序

- 版本环境　2026-12-29。对照 `6d872bb1`，工程 `3370fdb`，Windows Python 3.12.10，DSH 0.2.2-rc.5、0.3.0-rc.5 和 0.4.0-rc.1 各用独立临时目录。
- 复跑命令　`python -B -m unittest discover -s tests -p test_v4_session_safety.py`，同法复验 `test_v4_identity.py` 与 `test_v4_persona.py`。三版依次用 `python -B -m scripts.v4_safety_dsh NODE DSH --issue 303`。
- 实测结果　原版在格式变化与相邻字段的合成用例失败，DSH 0.4 默认批准也能复现。`contains_handle` 现同时核对同笔字段及提交时当前聊天的长片段。两档权限均拒绝，普通文件摘要能保存，旧件隐藏且未改原件。三组单测分别 10、3、10 项通过。`revoke`、`correct_job` 通过 `catalog` 已取得同一实例锁。对照版和候选均实测独立对象占用时不能提前完成，释放后可重试，旧申请不能批准。未复现所报竞态。
- 未覆盖　只做防误存。无法保证识别任意编码或分散在多笔材料中的短片段。疑似泄漏仍须在工作台核对后停用。使用固定应答和串行占用检查，未做并行压测，不读取真实资料。

## P10.1 P11.3 · 本轮候选逐项复查结果

- 版本环境　2026-12-29。程序 `edd67c63`，联验脚本 `44eba1c343e671eda4f7ff9b2489c886bdd82b3c` 与打包提交只差 `scripts/v4_dsh.py` 的错误前缀识别。基线见 [V4_BASELINE](V4_BASELINE.md)。Windows 主线及非管理员 Ubuntu 22.04。仅使用合成资料，全程串行，未调用模型或 GPU。
- 复跑命令　三版 DSH 依次执行 `python -B -m scripts.v4_safety_dsh NODE DSH --bundle 解压目录`、`python -B -m scripts.v4_daily_dsh NODE DSH --bundle 解压目录`，另跑 `v4_daily_browser`、`v4_approvals`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -B scripts/studio_browser.py -v`、`python -B -m scripts.v4_matrix --baseline 基线目录`、`python -B scripts/check_all.py`。封存件沿用本轮 `python -I -B scripts/verify_shadow_archive.py` 的同一固定归档实测。Ubuntu 补齐平台跳过项并执行 `python -B -m unittest discover -s tests -p "test_v4*.py"`。
- 实测结果　工程 #303、#306、#304、#305、#302、#308 和门户 #1179、#1178、#1181 各测三版，27 组通过。门户 #1162 至 #1164、#1166、#1168、#1169、#1171 的旧入口和资料边界见下方分项，原件未混入其他工作。工作台浏览器 183 项、DSH 会话 69 项通过。F01–F45 对照两边各 543 通过、3 项平台跳过，F46 多机同步不适用。13 项主线检查通过。Windows 主线 1,953 项中 1,948 通过、5 项平台跳过，封存 504 项中 491 通过、13 项平台跳过，两套重合 16 项。Ubuntu 两批跳过项均补齐，另验 V4 105 项。隔离验收首次报告来源变化，逐一对照 282 项来源，只有 `tests/test_v4_mcp.py` 增加测试。保留历史后重新验收，22 项检查、3 个示例和原结论不变。
- 未覆盖　记录 38/38 是工作任务树累计验收，只覆盖所列环境。未发现本轮已测路径退化。#72 真人身份和 #4 旧界面差异仍需单独核对。旧版桌面问题见下项。未做真人、生产、多机、断电、真实资料及检索性能测试。未合并或发布。

## P8.3 P11.2 · 补验安装、升级回退与[旧版审批](https://github.com/FuRongJun-1999/dsh-memory/issues/1175#issuecomment-8173157312)

- 版本环境　2026-12-29。工程 `edd67c63`，Python 3.12.10，PyInstaller 6.22.3，本地 ZIP 的 SHA-256 为 `ad99fe2a678b072dba736dc54e5a40f30c68d6aaf063039771f4887f778a0787`。门户 [`6a77eee1`](https://github.com/FuRongJun-1999/dsh-memory/blob/6a77eee1897f796ba93bc2e341f27cb9ef39a41e/V4_TRIAL.md#under-review)。旧审批另用正式 npm 0.12.1、DSH 0.4.0-rc.1 桌面转发模块和旧维护线 `67438960` 对照。
- 复跑命令　使用下方 #1181 的三版 DSH。每版另跑 `python -B -m scripts.v4_upgrade_dsh NODE DSH 解压目录 正式109的Python --separate-home`。使用相同解压件执行 `v4_installed`、`v4_client`、`v4_codex` 的 `--fresh` 和 `--edits`。用 Windows 外壳无参数启动。分别核对[正式包排查](https://github.com/FuRongJun-1999/dsh-memory/blob/6a77eee1897f796ba93bc2e341f27cb9ef39a41e/MCP.md)、[中英文指南](https://github.com/FuRongJun-1999/dsh-memory/blob/6a77eee1897f796ba93bc2e341f27cb9ef39a41e/V4_TRIAL.en.md#under-review)和[旧版按钮](https://github.com/FuRongJun-1999/dsh-memory/blob/6a77eee1897f796ba93bc2e341f27cb9ef39a41e/UPGRADE.md#old-approval)。保留旧插件原页面和四项合成申请，用原处理器和旧维护线处理器分别批准、拒绝、复核和重开。 取旧维护线的 `test/console_web_peer.test.ts` 和 `test/setup-http.test.ts`，用 `node --test --test-concurrency=1` 复核，构建目录与源码使用同一份已验摘要的处理器。
- 实测结果　解压清单的 1,167 个文件与 ZIP 相符。三版 DSH 命令行和网页各一次连接，零手填，首次跨聊天查回依次为 11.06 / 11.03、10.59 / 12.67、10.80 / 11.98 秒。Windows 另验已有配置、修复和全新接入。Codex 与 DSH 共存，断开后配置还原。1.0.9 升级后再回退用时 24.86、23.61、25.52 秒，均带回 1 批、仅新版 2 批、待批 1 项，重开两种 DSH 入口均无残留。Python 三条安装路径及两版受支持的旧 npm 插件升降级通过。中英文指南在 1366 和 390 像素宽均能看到四步及三张图，无横向溢出。#1175 正式旧包经转发批准和拒绝仍报 403，队列不变。同一原页面换成已合入旧维护线的处理器，在两种已认证测试入口及三版登录后的网页，批准、拒绝、单独复核及保留待批各一条，重开后结果仍在。 另有 6 项旧线认证测试通过，缺少登录或页面校验失败仍拒绝。
- 未覆盖　计时均为自动化操作，不含下载、真人上手或推理。旧插件只在支持的 DSH 0.2 和 0.3 做 npm 轮换。#1175 使用真实转发模块与合成授权，不含 Electron 整机、原用户队列或正式新版旧插件。只提供已能看见原队列时的网页办法，仍保留开放。

## P5.1 P5.2 P10.2 · [门户 #1181](https://github.com/FuRongJun-1999/dsh-memory/issues/1181) 查记忆只收到 arguments

- 版本环境　2026-12-29。Windows x64，正式 1.0.10 和上轮候选先复现，工程 `edd67c639ac294a439b8e58b9663604ef4eb6c01` 重建，联验脚本 `44eba1c3`。实际使用 DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 的客户端、命令行和网页版。标准 MCP SDK 2.3.0、2.4.1。各次只用临时环境、合成内容与固定协议应答，逐个执行。
- 复跑命令　`python -B -m unittest discover -s tests -p test_v4_mcp.py`。三版依次跑 `python -B -m scripts.v4_daily_dsh NODE DSH --bundle 解压目录 --issue 1181` 以及 `python -B -m scripts.v4_dsh NODE DSH ZIP --extended --daily`，再加 `--web`。参见[独立联验](TRIAL_BUILD.md#本次草稿的独立联验程序)及[本聊天的参数](MCP_HOSTS.md)。
- 实测结果　正式包与上轮候选在调用 `identity` 后仅给 `recall` 传关键词和数量，均只返回 `arguments`。输入表有 `conversation` 和 `query`，说明却未指出会话值的来处。修复后五项工作工具的文字均列出必填项。缺参时只列缺少的固定字段，原错误码不变，不复述输入或索要凭据。六条聊天路径均实测收到参数表，故意漏掉会话值后只补这一个参数就查回同一笔已批准内容。七工具、无参权限查询、暂停、撤权、同名歧义、工作范围及未批准内容隔离均通过。另用 Codex 临时线程和 JavaScript SDK 验证独立人格。
- 未覆盖　首轮网页版联验脚本只识别 `ToolCallError`，本机收到的是 `Error` 前缀。仅修正预期拒绝步骤对两种前缀的识别，仍须核对原错误、字段和查回内容。复测沿用同一份解压件。未能复现反馈中的特定 `args: unknown` 显示，未调用真实模型，不能推断所有助手都会自行纠错。

## P10.1 · 功能对照与本轮交付结论

- 版本环境　2026-12-29。工程 `d980bb4a`，基线见 [V4_BASELINE](V4_BASELINE.md)。Windows，另用 Ubuntu 22.04 非管理员环境补跑平台项。封存检查沿用本轮同一固定归档。仅使用临时合成资料，全程串行，未调用模型或 GPU。
- 复跑命令　对上项三版 DSH 逐一执行 `python -B -m scripts.v4_safety_dsh NODE DSH --bundle 解压目录`、`python -B -m scripts.v4_daily_dsh NODE DSH --bundle 解压目录`。再用 `v4_daily_browser` 和 `v4_approvals` 核对界面。`python -B scripts/studio_browser.py -v`、`python -B -m scripts.v4_matrix --baseline 基线目录`、`python -I -B scripts/verify_shadow_archive.py`、`python -B scripts/check_all.py`。Ubuntu 补跑跳过项和 `python -B -m unittest discover -s tests -p "test_v4*.py"`。
- 实测结果　工程 #303、#306、#304、#305、#302、#308，门户 #1179、#1178 每版 8 组。24 组均通过。两种宽度验证停用指定聊天、同名卡按编号打开、编辑互不覆盖、待批自动移除和权限恢复。工作台 183 项通过。F01–F45 对照两边各 543 项通过、3 项平台跳过，F46 多机同步不适用。主线 13 项检查通过。Windows 单测 1,952 项中 1,947 通过、5 项跳过，封存 504 项中 491 通过、13 项跳过。两组平台跳过项在 Ubuntu 补齐，另跑 104 项 V4 通过。最初报告的 `ACCEPTANCE_DRIFT` 经核对只有两份测试文件的来源摘要变动，保留旧历史后重验，22 项检查、3 个示例和原结论不变。
- 未覆盖　两套统计有重合。#4 当前工作台单独通过中英俄语言表、第四种语言及参数说明测试，安装版共核对 933 个表项，每种语言 10 个操作名和 5 个参数说明。未更改旧版界面或验证旧版 39 个操作。#72 的真人身份验收仍缺独立授权与环境。未替代人类批准，未做生产、多机、断电或真实资料验证。#301、事项改名与移动、Hive 新能力仍为提案，检索优化另排。

## P8.3 P9.3 · 同一份候选的一键接入和回退（工程 #302、#304、#305、#308）

- 版本环境　2026-12-29。工程 `d980bb4adeef02d1a533eaa5c07c9abcedc04827`，Windows x64，Python 3.12.10，PyInstaller 6.22.3。标准应用用 SDK 2.3.0，独立客户端用 2.4.1。仅本机候选，沿用版本号 1.0.10。ZIP SHA-256 `3c736ffe2b19607e049891b0f04c71515969b969eb0c8f3c3a14c23b3ad6ee2c`，外层 `SHA256SUMS.txt` 的摘要 `115474aa8208249d2c1f4626b24ab4e7cdf5c1e7ec45ed06d2ed40f209233435`，wheel 摘要 `bd3e5a105ed7d1a3c210d27a24b67e10c8abed5e050a662a52af20955b76ced8`。未改公开包。
- 复跑命令　按[独立联验程序](TRIAL_BUILD.md#本次草稿的独立联验程序)核对解压件并另建测试驱动。每版依次运行 `python -B -m scripts.v4_dsh NODE DSH ZIP --extended --daily` 和加 `--web` 的版本，再跑 `python -B -m scripts.v4_upgrade_dsh NODE DSH 解压目录 正式109的Python --separate-home`。使用相同解压件执行 `v4_installed`、`v4_client`、`v4_codex` 的 `--fresh` 和 `--edits`。另用 Windows 外壳无参数打开程序。
- 实测结果　清单内 1,167 个文件与解压件逐一相符，wheel 安装后 300 个应用文件与归档一致。#302 两个冻结入口拒绝六种联验开关。#304 残留文件阻止启动，使用干净解压目录后重连成功。#305 别名路径、目录变化、占用后重试均核对断开结果。DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 命令行和网页版各一组，点一次连接，无手填。依次首次跨聊天查回 13.09 / 11.78、11.12 / 11.30、10.98 / 11.36 秒。Windows 外壳另验已有、新建和修复。Codex 临时配置覆盖独立人格、与 DSH 共存、断开还原。三版从正式 1.0.9 点选一次、备份、取消、继续、重开和回退均通过，各带回 1 批、仅新版 2 批、待批 1 项，断开后两种 DSH 入口均无残留。#308 另测 0 / 2 / 0 去向及预览过期拦截。Python 轮换三种安装路径通过。两版旧兼容插件逐份核对 9 个文件后完成 npm 离线升级回退，拒绝错配。
- 未覆盖　旧 npm 兼容插件按支持范围只跑 DSH 0.2 与 0.3。首轮外部复核误用旧 npm 包的摘要，另错将外层清单与包内清单比较，修正验收脚本后保留两份清单分别验证。公开的 npm、GitHub 包和日常配置均未替换。时间来自真实宿主加固定应答的自动化操作，未计真人上手、下载和自然语言推理。

## P11.1 P11.2 · 正式入口、审批图解和旧件去向（门户 #1162、#1163、#1164、#1166、#1168、#1169、#1171、#1175）

- 版本环境　2026-12-29。工程 `d980bb4a` 与门户 [`e8458eda`](https://github.com/FuRongJun-1999/dsh-memory/blob/e8458eda9188cc006caaca86a8a2a1956ce63d04/V4_TRIAL.md#under-review)，三版隔离 DSH，Chromium 1366 和 390 像素。旧授权台另验 1240 和 390 像素。兼容入口用 MCP SDK 2.4.1。
- 复跑命令　从[中文四步](https://github.com/FuRongJun-1999/dsh-memory/blob/e8458eda9188cc006caaca86a8a2a1956ce63d04/V4_TRIAL.md#第一次使用)和[英文候选说明](https://github.com/FuRongJun-1999/dsh-memory/blob/e8458eda9188cc006caaca86a8a2a1956ce63d04/V4_TRIAL.en.md#under-review)依次检查中英文入口、审批、换窗与切换。在临时账户按 [五种身份](LOCAL_ACCESS.md#五个填写例子) 登记但不签发。运行 `node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -B -m unittest discover -s tests -p test_v4_control.py -k print_config_failure_stage`。另用实际安装的 `python -m lingshu.codex_mcp --print-config` 核对格式、范围、锚点和预算。按[旧审批指引](https://github.com/FuRongJun-1999/dsh-memory/blob/e8458eda9188cc006caaca86a8a2a1956ce63d04/UPGRADE.md#old-approval)逐项操作合成队列。
- 实测结果　中英文四步和三张候选截图均可在两种宽度浏览，未见页面横向溢出。#1162 会话测试 69 项通过，兼容插件和核心错配、缺失或错误的配置目录标记均被拒绝。#1163 三种格式分别核对 3 个成功、7 个拒绝，错误不输出配置且原记录不变。#1164、#1166 三版 DSH 逐一查阅、提案，错误事项和待审批内容不可见，确认后原事项可读。#1168 五种组合均能保留草稿。#1169 只有默认租户和程序名的 3,699 条旧件均暂缓，无凭据或资料写入。#1171 在原事项更正后能核对历史，跨事项请求被拒绝。#1175 三版已登录的网页版核对同一批合成申请，批准、拒绝、需复核和留待处理分别保留，重开后仍能看到结果。
- 未覆盖　没有启用真实账户或迁移资料。#1175 已发布的 0.12.1 经桌面转发模块仍报 403，四项合成申请均未动。旧线 `896cfba5` 对照通过，未运行 Electron 或处理原队列。保留开放。不开放跨会话推定、事项改名或移动。文档按离线页面和仓库链接检查，未逐个访问外部站点。

## P4.3 P7.1 · 修改时看得清原文，人物卡可从联系人页找回（门户 #1178、#1179）

- 版本环境　2026-12-29，Windows，DSH 0.4.0-rc.1，Node 24.24，真实 MCP 客户端与 1366、390 像素工作台。
- 复跑命令　`python -B -m scripts.v4_daily_browser NODE DSH --output 记录目录`，`python -B -m scripts.verify_studio_sources`，`python -B -m unittest discover -s tests -p test_lingshu_docs.py`，`python -B -m ruff check .`。
- 实测结果　首轮截图里悬浮提示盖住别名。改用申请内提示，新增断言先失败，修后通过。分别编辑人物卡和笔记，只有本项还原后收起对应提示。原文批准和勾选批准均未误存。窄屏和桌面上提示在别名下方。联系人记录为 0 时，实际点「打开关系网」找回全部 5 个卡号，与每张卡的获批回执一致。
- 未覆盖　仅用合成数据。两种宽度使用电脑浏览器，未测试手机系统。

## P4.3 P7.1 · 同名人物卡逐张打开与待批刷新（门户 #1178、#1179）

- 版本环境　2026-12-29，Windows，DSH 0.4.0-rc.1，Node 24.24，临时实例与本机工作台，Chromium 禁用 GPU。
- 复跑命令　`python -B -m scripts.v4_daily_browser NODE DSH --output 记录目录`，`python -B -m scripts.verify_studio_sources`，`python -B -m ruff check scripts/v4_daily_browser.py`。
- 实测结果　基线逐次批准两张同名卡只剩最后一个入口。现在只记当前工作台成功回执的卡号，显示时核对可见名录。1366 和 390 两种宽度都在编辑后批准、单独批准、批量批准后逐张打开，四张都和 DSH 返回的编号相符，其中两张姓名和备注完全相同。窄屏初查第四个按钮下缘被遮，调整后四个完整显示，已加断言。取消会自动移走对应申请，另一项勾选和编辑保留。暂停恢复后旧快捷入口清空，再批同名卡仍显示辨认编号。脚本规范与来源检查通过。
- 未覆盖　只操作本轮合成申请。快捷入口仅限当前页面会话，刷新整个网页后到「联系人关系网」查卡。没有持久化新列表或添加权限。

## P4.1 P5.1 · 门户 #1179、#1178 与工程 #308 单笔处理结果

- 版本环境　工程 `e5f4d7c` 后的工作副本。Windows、Python 3.12、MCP SDK 2.4.1 和三版隔离 DSH。`Persona._status` 只受理本聊天当前工作的一笔回执。`_bound_request` 校对归属。`_saved_card` 取实际编号。联系人停用时 `_receipt` 和查询均不交卡号。
- 复跑命令　依次对 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 执行 `python -B -m scripts.v4_daily_dsh NODE DSH`。单测 `test_v4_daily.py` 和 `test_v4_mcp.py`。
- 实测结果　改前查单笔得到 `arguments`。首次修复后，停用联系人时复用原请求号仍会带出卡号。修正后 13 项日常测试及 1 项 stdio 通过。三版分别核对申请号、请求号、重连、跨聊天不可区分、暂停、取消、改正后批准、卡号和恢复后不重复建卡。无参仍返回权限、人格和暂停。只读查询不增加审批、审计或正文。中断时返回 `publishing`，不代替常规重开恢复。
- 未覆盖　固定请求和合成决定，不代表真人审批。只返回原申请当次处理结果，不表示原件现在仍有效，不列举申请，不披露编辑内容。

## P2.3 P5.3 · 工程 #303、#306 同名窗口辨认

- 版本环境　合并后工程 `eddae049` 复现，Windows 新建临时实例，DSH 0.2.2-rc.5、0.3.0-rc.5 和 0.4.0-rc.1。`chat_code` 只供对照，`identity`、`_cards`、`dashboard` 与工作台停用确认共用一份标记。
- 复跑命令　依次用各版 `python -B -m scripts.v4_safety_dsh NODE DSH --issue 303` 和 `--issue 306`。0.4 再跑 `python -B -m scripts.v4_daily_browser NODE DSH`。单元测试 `test_v4_session_safety.py`、`test_v4_identity.py`。
- 实测结果　改前 4 个同步窗口只有 2 种可见行说明。改后三版均能对照各自标记，标记不能恢复会话。明确续接、仅同名、点选、更正、停用、重开、待批隔离和凭据拦截均通过。1366 和 390 宽实点停用三个同一工作聊天中的一个，其余保持可用。重开和纠正工作不改变原申请标记。11 项单测通过。
- 未覆盖　合成聊天和固定应答。标记不用于认证或授权。未验证真实人员在场或手动操作速度。

## P11.2 · 门户 #1175 旧申请的网页入口与桌面边界

- 版本环境　门户 `6e845ae8`、工程 `9022f0a3` 的说明补查。核对 npm 0.12.1 的 SHA-512，确认包内审批处理器和网页静态文件与已发源码 `271e7d4d` 一致。Windows，独立 DSH 网页版 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1。`docs/UPGRADE.md` 增补旧审批的入口界限，分开 1.0.10 Windows 按钮和历史安装命令。
- 复跑命令　在临时 DSH Web 中挂载 0.12.1 自带的 `mountConsoleWeb`、`SetupWorkflow` 和侧栏客户端。仅使用合成队列，最终执行用固定回执代替。准备批准、拒绝、留待处理和要求复核四项。已登录后，点「灵枢 → 首次使用 → 读取待审批与结果」。核对未勾选、勾选并批准、逐项拒绝、要求复核和重开后的结果。另在相同临时宿主切换到独立空库，确认原队列未变。`python -B -m unittest discover -s tests -p test_lingshu_docs.py`，两仓复查中英文链接。
- 实测结果　三版均通过。未勾选时没有发出批准请求。批准、拒绝和单独复核各返回 200。重开后依次保留后端已响应、已拒绝、仍待审批、后端尚未落库四种结果。另一资料库为空，原文件逐字节不变。0.4.0-rc.1 的远程连接界面注册会在桌面环境提前返回，指南已说明不用找缺失的设置页。文档测试 2 项通过。门户 300 处、工程 1,755 处引用本地核对无错误。
- 未覆盖　本项只验网页入口和指南。没有测试 Electron 桌面端直接审批，没有改桌面代理、登录、页面凭证或来源检查，也没有启动旧推理服务、验证真实写入或处理用户的 253 条申请。仅有桌面端、看不到同一队列或仍有 403 时保留原队列。后续源码修订不代表已发布的 0.12.1 含修复。#1175 继续开放。

## P4.1 P4.3 P5.1 P5.2 P7.1 P7.2 P8.2 P8.3 P9.3 P10.1 P10.2 P10.4 P11.2 · 日常问题候选复验

- 版本环境　2026-12-29。工程 `1167ff87`，门户 `92eedd91`。Windows x64 本地构建，Python 3.12.10，PyInstaller 6.22.3，MCP SDK 2.3.0，Windows 标准客户端用 2.4.1。候选 ZIP SHA-256 `bcb9a62f183d29e9a84095b56e49e0afd75f0da96109415110ce04dedcf16e10`，wheel `4da2827e39a73dd6372dfad8ae7646ee4bc76c030ce23bbc5fe0d651a2fdc55e`。1,167 个清单内文件、两个冻结程序入口、源码对应关系已核对。线上仍是正式 1.0.10 pack-3。
- 复跑命令　按[独立联验指南](TRIAL_BUILD.md#本次草稿的独立联验程序)准备程序。依次执行下文三版聊天与升级命令、`python -B -m scripts.v4_safety_dsh NODE DSH --bundle 解压目录`、`v4_approvals`、`v4_browser`、`v4_client`、`v4_installed`、`v4_codex` 的 `--fresh` 与 `--edits`，再用 Windows 外壳无参数打开实际程序。`python -B -m scripts.v4_matrix --baseline 基线目录`、`python -B scripts/studio_browser.py -v`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -B scripts/check_all.py`。封存检查使用本轮已测的相同归档。只使用专用临时目录。
- 实测结果　门户 #1179、#1178 与工程 #308 在 DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 各跑 3 项。错放取消、只批修正版、人物卡、同名分卡、暂停及回退全部通过。网页与命令行 6 组均一键连接、零手填。固定应答下，从解压到首次跨聊天查回用时 10.02–11.24 秒。Windows 外壳直接打开的 0.4 新实例为 13.16 秒。1366 / 390 宽均实点还原编辑，另一条不变且没有审批。三次升级回退分别带回 1 批、仅新版 2 批、待批 1 项。另测共同与工作两条都只在新版，旧副本 1 批、新副本 3 批。工程 #303、#306、#304、#305、#302 三版共 15 组通过。真实程序覆盖新建、已有目录、修复误接。F01–F46 功能对照中，Windows 基线和候选各通过 543 项，各有 3 项平台跳过。F46 多机同步不适用。工作台浏览器 183 项、DSH 会话 69 项通过。Windows 主线 1,948 项中 1,943 项通过、5 项平台跳过，Ubuntu 补齐这 5 项并通过 100 项 V4。封存套件 504 项在 Windows 跳过的 13 项也在 Ubuntu 补齐。Python 三条安装路线及 0.2、0.3 两版 DSH 的离线 npm 升降往返均通过。旧入口只读与提议分离，隔离自检不激活日常插件。
- 未覆盖　这是隔离实测。真实 DSH 和 Codex 工具调用由固定应答驱动，没有推理或 GPU 运算。未触碰日常配置和真实资料，不覆盖真人 A2–D4、模型回答、旧桌面原队列或多机同步。本轮没有做检索调参、逐题评测或压力测试。新增字样说明计入原有字节上限，上轮得失不能当作当前成绩。没有合并或发布。

## P5.2 P7.1 · 权限提醒和还原编辑复验

- 版本环境　工程 `718ad94d`、门户 `92eedd91`。Windows 的 Python 3.12 和非特权 Ubuntu 22.04 的 Python 3.11，DSH 0.4.0-rc.1，独立工作台。
- 复跑命令　`test_v4_daily.DailyTests.test_cli_scope_guidance` 在专用目录精确比对 JSON。运行 `python -B -m unittest discover -s tests -p "test_v4*.py"` 和 `test_trial_safeguards.Safeguards.test_posix_permissions_are_advisory`。`python -B -m scripts.v4_daily_browser NODE DSH` 的 `exercise` 对照改前包与改后源码，核对 `persona.js` 的 `editActions / draftChanged / decide / watchApprovals`。
- 实测结果　Windows 日常 10 项，Ubuntu V4 共 100 项及另补的 5 项全部通过。只给测试夹具新建的专用子目录指定 0700，原权限提醒未修改。重核来源清单 282 项中仅一个测试文件变化，22 个隔离检查、3 个演示和判定无变化。DSH 的 1366 和 390 宽均可在修改后点击「还原修改」。姓名、备注、别名、题文分别回到原申请，勾选和另一条正在编辑的内容保留。两条申请都未被批准或拒绝。随后取消错放项，编辑后批准仍可打开指定人物卡。
- 未覆盖　不改真实资料目录权限。还原仅限当前页面上尚未提交的字段，不可撤销已经提交的决定。包内实测另记。

## 未通过 P5.2 P7.1 · 专用测试目录和单项编辑操作

- 版本环境　工程 `236aa936`，Windows 本地中间包、DSH 0.4.0-rc.1 与非特权 Ubuntu 22.04 的 Python 3.11、MCP SDK 2.3.0。
- 复跑命令　`python -B scripts/check_all.py`，`python -B -m unittest discover -s tests -p "test_v4*.py"`。分别在自建 0755、0700 空目录用 `init --project reading_club` 建库，再用不同的合法项目名执行 status。打开两条申请，编辑其中一条并查看「修改后批准」。
- 实测结果　Windows 1948 项跳过 5 项，封存 504 项跳过 13 项，跳过项在 Ubuntu 补齐。Ubuntu 另跑 V4 共 100 项，99 项通过。`test_cli_scope_guidance` 中 0755 目录的权限提醒与 scope 错误同时写到标准错误，整串不再是单一 JSON。0700 目录只有原错误，两个目录均正确返回 2。人物卡改过后提醒需要还原，但找不到「还原修改」按钮。
- 未覆盖　Windows 测试通过不代替 Linux。需要保留原权限提醒和原错误断言，在独立目录复测。还原操作不得代替批准或拒绝。

## P5.2 · 标准客户端暂停与恢复复验

- 版本环境　同一 Windows 候选包、同一 SDK。`scripts.v4_installed.run / reject` 调整联验预期，交付程序没有改动。
- 复跑命令　`python -X utf8 -B -m scripts.v4_installed 解压目录`，从临时新目录重新执行全部步骤。
- 实测结果　暂停前后核对同一人格编号、权限和 `paused` 真值。暂停后 identity、recall、remember 均带协议错误标志，完整回执精确等于 rejected、paused 与中文提示。恢复后状态复原。部件停用仍按原拒绝回执检查，恢复后查到原记录。重连、跨工作、切换权限、另一人格凭据拒绝及新人格无旧内容均通过。
- 未覆盖　使用标准客户端和模拟资料，不覆盖所有第三方客户端的展示差异。

## 未通过 P5.2 · 标准客户端暂停回执对照

- 版本环境　Windows，Python MCP SDK 2.4.1。`38dad57c` 本地候选配工程 `236aa936` 联验脚本。
- 复跑命令　`python -X utf8 -B -m scripts.v4_installed 解压目录`。
- 实测结果　暂停后对 identity 的调用已带协议错误标志，但旧脚本把回执固定为两个字段。新增中文提示后字典精确比较失败。到此停止，未把后续步骤算作通过。
- 未覆盖　待在保留完整回执校验的情况下复跑暂停、恢复、部件停用及独立人格。

## P4.1 P4.3 P5.1 P7.1 P7.2 P8.3 P9.3 · 三版 DSH 实际聊天和升级往返

- 版本环境　2026-12-29。工程 `38dad57c`，本地 1.0.10 Windows 候选，ZIP SHA-256 `f9d3bd3c11be32b460a4d1766bf14cb1cc8169ed95d19d9e1eb0dd6e074d7ddd`。DSH 0.2.2-rc.5 用 Node 24.18.0，0.3.0-rc.5 与 0.4.0-rc.1 用 Node 24.24.0。独立新用户目录，合成资料。
- 复跑命令　先按[联验指南](TRIAL_BUILD.md#本次草稿的独立联验程序)准备包外驱动。依次跑 `python -B -m scripts.v4_daily_dsh NODE DSH --bundle 解压目录`、`python -B -m scripts.v4_dsh NODE DSH ZIP --extended --daily`，加 `--web` 再跑。`v4_dsh.daily` 用固定应答驱动真实聊天，`drive / main` 接受测试开关。`python -B -m scripts.v4_upgrade_dsh NODE DSH 解压目录 旧版解释器 --separate-home`。另在 0.4 跑 `python -B -m scripts.v4_daily_browser NODE DSH --bundle 解压目录 --output 空目录`。
- 实测结果　3 个宿主各跑 #1179、#1178、#308，共 9 组。网页与命令行共 6 组真实聊天，均一键接入、零手填。先开空待批页，交错位置的申请取消后只剩正确一条，批准一次。新聊天明确续接，查回工作内原文和命中字样，申请独立人物卡，批准后点开卡号。七工具、两档权限和私有内容隔离均通过。另在 1366 / 390 宽复核编辑保留、同名卡、日期与暂停。三版均从正式 1.0.9 创建旧件并升级，回退先取消再确认，带回 1 批、仅新版 2 批、待批 1 项。旧程序重开只多 1 批，旧源不变，新版完整副本另可打开。重启 DSH 不再加载这个实例的工具。
- 未覆盖　本地候选保留 1.0.10 版本号，仅限评审。使用回环固定应答，没有模型调用、GPU 运算、真人计时、生产迁移或重跑检索性能评测。测试入口不进入交付程序。

## P11.2 · 申请改正、人物卡和回退去向的正式包对照

- 版本环境　门户 `85640aa3`、工程 `38dad57c`。Windows 正式 1.0.10 pack-3 与独立候选，DSH 0.4.0-rc.1。中英文首页和试用指南分列正式包路径与未发布改动，另查安装、MCP 和升级说明。
- 复跑命令　正式包从系统外壳启动，点「开始使用 → 连接 DSH」。工作台打开「待我批准」后让 DSH 请求保存，点「刷新 → 拒绝」，换到正确工作重提并批准。另点「更多功能 → 联系人关系网 → 新建人物」，填入合成姓名、备注、别名后点「建立人物卡」。两仓 `git diff --check`，按 `git ls-files` 逐文档核对相对路径、标题锚点、引用提交和已登记的发布附件。
- 实测结果　正式包已打开的列表不会自行显示新申请，待批查询为 unknown 且无正文。刷新后拒绝原申请，批准正确申请后查回，人物页显示卡片和别名。两份指南加上正式版的刷新步骤。两仓初查 15 + 156 份文档、296 + 1,752 处引用，0 项错误。正式下载保留 pack-3。
- 未覆盖　按钮由自动化操作，未让真实新手计时。外链只核对地址和已有本地证据，不声称全部第三方网站在线。旧审批队列、日常用户目录与已发布包保持原状。

## P9.3 · 工程 #308 回退前逐笔核对

- 版本环境　独立的 Windows 测试目录。`transition.rollback_preview / _return_copy / _return_items / rollback`，`desktop._return_details / _return_paths / Launcher.confirm_return / return_personal / upgrade / menu / choose / running`。
- 复跑命令　`python -m scripts.v4_daily_dsh NODE DSH --issue 308` 内的 `returning`。另跑 `test_v4_daily.py`、`test_v4_upgrade.py`、`test_v4_transition.py`，在独立测试程序 `scripts.windows_qa.first_use / isolated_upgrade / preview_click` 点清单、取消、确认、打开两个副本。
- 实测结果　三版 DSH 的旧个人样本各有 1 批。共同、工作各批准 1 批，回退前逐条预告只在新版，实际带回 0、仅新版 2、待批 0。旧版仍 1 批、新版 3 批，DSH 重开完整副本读到 3 条。新增或移除待批均使旧预览失效。单测 10+4+5 项通过，含一批多条、撤回、人物、冻结后续做、受限主体。临时启动器先取消再确认，另留 1 项待批，按钮分别打开旧版与新版完整副本，默认仍打开旧版。
- 未覆盖　以上用合成旧格式资料和本机源码。正式 1.0.9 程序与 Windows 候选另行记录。临时副本需要空间，不模拟磁盘物理故障，不迁移真实资料。

## P5.1 P7.2 · 工程 #308 暂停、标识与文字提示

- 版本环境　Windows，Python 3.12。`persona.Persona._dispatch`、`persona_mcp.serve`、`__main__.parser / main`、`persona_read.recall / _packet` 只在既有交付上标字样，`forms.js mountForm` 解释期限试算。
- 复跑命令　`python -m scripts.v4_daily_dsh NODE DSH --issue 308` 的 `feedback`，`python -m scripts.v4_daily_browser NODE DSH` 的 `exercise`。`python -m unittest discover -s tests -p test_v4_daily.py`，同法 `test_date_hint.py`、`test_v4_control.py`、`test_v4_session_safety.py`。
- 实测结果　三版 DSH 状态、恢复、可见性通过。暂停时 `paused=true`，哪怕切为完全访问仍拒绝读写，恢复后待批保留。1366 / 390 宽实点暂停和恢复；今天、本周一、367 天后、空输入、未知短语和明天分流，已选期限不被覆盖。7+10+12+7 项通过。旧 CLI 非法标识标出 project 或 owner，不回显输入，保留 scope 与退出 2；合法标识正常开库。仅相关结果不含隔壁会话原件，字节限额仍生效。
- 未覆盖　资料字样说明不保证事实准确、全覆盖或回答质量。按本轮要求不做检索性能和算法评测，既有排序和过滤策略不变。

## P4.1 P4.3 P7.1 · 门户 #1179 和 #1178 取消申请与建卡

- 版本环境　2026-12-29，Windows，独立新实例。`persona._cancel_pending / _arguments / _prepare / Persona._dispatch / _receipt / decide`、`persona_read.routes`、`persona_mcp.schema / serve`。前端 `persona.js` 的 `personDraft / card / draftEdits / decide / watchApprovals`、`app.action`、`network` 的打开流程。
- 复跑命令　`python -m unittest discover -s tests -p test_v4_daily.py`、同法 `test_v4_persona.py`、`test_v4_control.py`、`test_v4_mcp.py`。`python -m scripts.v4_daily_dsh NODE DSH --issue 1179` 与 `--issue 1178`，`v4_safety_dsh.connector` 按位置接收工具名。`python -m scripts.v4_daily_browser NODE DSH`，分别核对正确位置、越权取消和人物页。
- 实测结果　DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 共 6 组通过，仍为七工具。错放的申请只取消一次，清空草稿并留审计。重复、抢先批准、跨聊天、改工作、停用和已保存均未误撤。新位置只批一次。人物按卡号分开，修改后批准、同名新建、部件关闭、旧联系人均验证。5+10+12+1 项单测通过。0.4 客户端联动 1366 / 390 宽工作台，取消不冲掉另一项的编辑、勾选，单批和多选不会忽略修改。批准后点按钮打开指定同名卡。脚本最初误选侧栏入口，已按可见新按钮复验通过。
- 未覆盖　只验证合成数据和实际客户端工具调用。无模型决策、人物关系写入、其他聊天待批枚举或日常审批。#308 的状态、日期、回退和说明另验。

## 未通过 P5.1 P7.2 P9.3 P11.2 · 工程 #308 其余三项对照

- 版本环境　Windows 合成目录，工程草稿原有 CLI、日期解析和回退，1.0.10 pack-3 的 MCP 经 DSH 0.4.0-rc.1。
- 复跑命令　从空目录分别执行 `init --project 读书会测评` 和 `init --project reading_club`，另给 `--workspace`。按 2026-12-29 对比今天、本周一、明天、本周五。升级含一笔旧数据的合成个人库，提交并批准共同与工作各一笔，查部分相关词再回退。
- 实测结果　中文标识仅报 `scope`，退出 2，合法标识退出 0。日期状态依次为 unresolved、outside、candidate、candidate，原界面前两种共用一句。相关结果两项都没有匹配说明。确认前没有逐项去向，实际带回 0 批、仅新版 2 批、待处理 0 项，旧版副本 1 批、新版完整副本 3 批。
- 未覆盖　退回原件未见丢失。只核对提示与去向，不测检索性能或算法质量。

## 未通过 P4.3 P5.1 P7.1 P7.2 · 两仓用户反馈对照

- 版本环境　Windows 隔离新实例。官方 1.0.10 pack-3 与前轮工程草稿的本机 Windows 候选各跑一遍，DSH 0.4.0-rc.1 的标准 MCP 客户端。
- 复跑命令　按门户 #1179、#1178 与工程 #308 第 1 项，先提共同申请，再用申请号调用 `forget`，尝试 `pending_only=true` 和 `remember(part=person)`，持有人切暂停后查 `memory_status` 与 `identity`。
- 实测结果　两包均只挂载七工具。普通撤回得到 `stale_target`，专用取消参数与人物卡均被拒为 `arguments`，仍有一项待批。暂停后身份请求被挡住，状态只报 `ask` 和人格，缺少暂停字段。
- 未覆盖　只复现接口缺口，未推定真实模型会选择哪条工具，也不代表旧包有越权。未动日常数据。

## P8.2 P8.3 P9.3 P10.1 P10.2 P10.3 P10.4 P11.1 P11.2 P11.3 工程五项最终复验

- 版本环境　工程从上一轮草稿 `d8f32c8d` 续做，门户 `5a24be0b`。Windows x64，工程 `b9060c7d`，本地 1.0.10 版本号，Python 3.12.10，构建用 PyInstaller 6.22.3 和 MCP SDK 2.3.0。DSH 0.2.2-rc.5 配 Node 24.18.0，0.3.0-rc.5 与 0.4.0-rc.1 配 Node 24.24.0，Codex CLI 0.177.4，标准 JS SDK。全新临时用户，合成资料。MCP SDK 在 Windows 验证用 2.4.1，Ubuntu 用 2.3.0。
- 复跑命令　按[独立联验步骤](TRIAL_BUILD.md#本次草稿的独立联验程序)准备测试入口。用 `python -B -m scripts.v4_safety_dsh <Node> <DSH目录> --bundle <解压目录>` 逐宿主跑五项。`python -B -m scripts.v4_dsh <Node> <DSH目录> <ZIP> --extended` 分别加或不加 `--web`，另加 `--web --separate-home --repair --codex <Codex>`。`python -B -m scripts.v4_codex <Codex> --bundle <解压目录>` 分别加 `--fresh`、`--edits`。另跑 `v4_installed`、`v4_client`、`v4_approvals --bundle <解压目录>` 和 `v4_browser`。再从隔离用户目录通过 Windows 外壳无参数打开 `灵枢.exe`，激活「开始使用」，用同样的网页流程复查。
- 实测结果　同一安装件在三版 DSH 均依次通过 #303、#306、#304、#305、#302，合计 15 组。本节末表列出修改与复验。网页和命令行均为一键连接、零手填、禁用剪贴板，七工具均实际调用。工作台已打开时提交待批，批准前草稿正文不可见，批准后新聊天明确继续可查回。两种宽度的六次新增或替换在 0.83–1.86 秒自动出现。复验跨工作、窗口私有、撤权、拒绝、编辑和拒绝后不追批。Codex 两线程及第二人格通过，独立 DSH 网页到 Codex 明确续接能查、同名另开不能查，接入设置变更与断开复验六次。标准 JS SDK 通过两档权限、撤权和独立实例。
- 未覆盖　DSH 用固定回环应答，Codex 由 app-server 直调 MCP。0.4 只验证通用 MCP。自动化计时自开始处理 ZIP 至新聊天查回，包含解压，省去下载和人工阅读时间。外壳测试使用原 GUI 与真实按钮，浏览器由本机测试页接收器接手。外壳操作通过自动化定向驱动本次窗口。未调用模型或 GPU，未做真人 A2–D4 或无开发环境电脑的独立试用。这五项修复未更动权限档、工具数和 #301 提案涉及的条件权重。现行下载保持 1.0.10 pack-3。草稿仅供评审，未合并、发布或切换日常设置。

### 从 Windows 启动到换窗查回

每版 DSH 还做了一轮端到端检查。通过外壳打开原 GUI，读取「连接 DSH」保存的服务信息，在真实 DSH 客户端中按此连接。审批页保持打开。DSH 提交三条合成记录，浏览器测试模拟持有人在工作台依次点批准。两个聊天明确续接后能看到同题不同文的两份原件，限一条仍提示核对。仅同名另开时，默认查不到对方的工作笔记。有歧义时在「工作身份」选中原工作，只有选中的聊天改归属，窗口私有记录不移交。在「停用会话」的确认框先取消，原聊天仍能查。再确认停用，同一连接立即拒绝读和写。另一页的第四条待办自动变为只能拒绝，拒绝后清空。重连后原凭据仍无效，其他聊天不受影响。三次均可断开，无页面错误。

每项均为独立运行的一次实测，单位为秒。网页和命令行列由独立启动器接入包内 MCP，外壳列按 Windows 打开操作运行原包 GUI。回退计时范围为升级到确认退回的完整脚本。

| DSH | 网页查回 | 命令行查回 | 外壳启动后网页查回 | 独立网页升级与退回 |
| --- | ---: | ---: | ---: | ---: |
| 0.2.2-rc.5 | 11.31 | 11.22 | 12.33 | 24.66 |
| 0.3.0-rc.5 | 11.23 | 10.44 | 12.28 | 23.89 |
| 0.4.0-rc.1 | 11.98 | 10.94 | 13.16 | 25.38 |

另在原 GUI 重开已有合成实例查回 9.36 秒。先点默认连接、再发现独立网页版并确认修复，重开后查回 17.59 秒。两者不计作全新安装。

### 安装与回退核对

`python -I -B -X utf8 scripts/trial_release.py build <新目录> --local-candidate 1.0.10 --windows`，以新生成的清单摘要 `verify`，再跑 `python -B -m scripts.v4_bundle_check <ZIP>`。逐版本运行 `python -B -m scripts.v4_upgrade_dsh <Node> <DSH目录> <解压目录> <1.0.9解释器> --separate-home`，0.3 另跑默认目录。`python -B -m scripts.v4_recovery <解压目录> --previous <正式包解压目录>`，另用 `scripts/stage_dsh_npm.py`、离线 `npm pack` 和 `npm install` 核对配套插件。

ZIP 清单内 1,167 件与实物一致。安装的 Python、启动窗口、MCP 握手、指南和配套插件均为 1.0.10。0.2 和 0.3 的兼容插件都装入同一 wheel，错误的 1.0.9、同号异包、无效绑定或缺少位置标记均拒绝启用。三次独立目录和一次默认目录从旧程序写入开始，取消切换后可继续，升级后保留原件。回退时带回 1 批，另 2 批和 1 项待批留在完整副本。重开助手验证本次实例的工具数为零。版本、格式、说明或资源不符均未触碰实例，旧程序重开通过。三条独立 Python 路线共 9 次常规安装，覆盖正式 1.0.9 与本地候选的两个方向、早期 1.0.9 试用件切换。检查包内容、命令入口与实际载入模块，无遗留服务。0.2 和 0.3 又各做一次离线 npm 从 1.0.9 到候选再退回的往返，配套核心检查通过，未激活旧服务。未将本地候选覆盖安装到同号的正式 1.0.10 上。

本次本地候选在 `b9060c7df36d3814ba2451cfbf0e33d4d50a24d4` 构建。沿用本地版本号仅作对照。未签名，未分发，不能用下列摘要核对正式版。兼容插件只做隔离检查，未启用旧生产服务或升级真实数据。

| 本地文件 | SHA-256 |
| --- | --- |
| Windows ZIP | `6c2cf9d0007d7bf56e1b74193ac5f784a34a252e0114f91800e8f6ef603680db` |
| wheel | `a8f3cc8688d848704b8c8de360dbde83ea3b93f3e59981073f2f3222a8ee58b5` |
| npm 兼容件 | `70061f1db5e1a6819c5658e45766578e5b8768f2d8596660c2e6785bdcffe8a8` |
| SHA256SUMS.txt | `2bdf62e196b84f2c1cd5a911e906f16d52cc804ccac91f02b84ac379e2024fba` |

### 旧功能与门户复验

对照两仓中英文入口与离线指南，复走首次使用、换窗、两档权限、回退及重连。门户的正式下载与核对值沿用现行版，新行为集中在「正在评审的修复」。逐份检查 Markdown 相对链接、标题片段、固定源码引用及已发布资产清单。未逐一检查外站实时可用性。

`python -X utf8 -B scripts/check_all.py`、`python -B -m scripts.v4_matrix --baseline <基线源码>`、`python -B scripts/studio_browser.py -v`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -I -B scripts/verify_shadow_archive.py`。各组存在重合，不能直接相加。

本机 13 道检查通过。Windows 主线 1,938 项，通过 1,933，5 项权限及文件系统测试在非特权 Ubuntu 补测通过。两平台各 90 项 V4 专项通过。封存 504 项，Windows 491 项通过，13 项在 Ubuntu 补齐。工作台 183 项、DSH 会话 69 项通过。F01–F46 对照，改造前基线 `fe10db8` 和候选在 Windows 各跑 40 个模块，543 项通过、3 项跳过，清单相同。3 项已纳入 Ubuntu 补测。F46 多机同步原本未提供，不计通过。隔离验收快照仅更新测试来源摘要，22 项判据、3 个演示和判定保持不变。

续验门户反馈。前两版 DSH 分别连接 1.0.9、正式 1.0.10 和候选的旧入口，读和提议仍分开。三版 DSH 各新建 253 项待办，批准 1 项、拒绝 252 项，无 403。自报人工确认被拒，切换权限不追批，跨工作订正被拒。48 个会话的 3,699 件归属不明资料未自动分配，预演未写入。既有桌面插件及旧队列未动。

在公开 LoCoMo 样本 1,540 题上逐题核对按轮和按会话两种存法，各含加提炼与不加提炼两组。6,160 组交付的原件编号和顺序均与上一轮草稿一致，无新增失分。Ornn8 2.2 封存样本 167 轮的材料、排名、分数与标记一致。仅对照交付内容，未调用模型。

取类别 1–4 题目，其中 1,536 题有证据编号。每题最多交付 10 条，只有找齐标注原件才计为找全。前两行只存原件，后两行另加入合成提炼，行间有重合。正式版为 1.0.10。这五项修复没有改动排序策略。

| 存法和上限 | 正式版找全 | 候选找全 | 新增找全 | 原来找全、本次未全 |
| --- | ---: | ---: | ---: | ---: |
| 按轮，16,384 字节 | 674 | 774 | 122 | 22 |
| 按会话，65,536 字节 | 1,089 | 1,295 | 238 | 32 |
| 按轮加提炼对照，16,384 字节 | 625 | 774 | 164 | 15 |
| 按会话加提炼对照，65,536 字节 | 1,126 | 1,295 | 200 | 31 |

相对正式版的失分在前一轮草稿中已经存在。对前两行失分题另用本次候选按 `channel=raw`、30 条、65,536 字节复查，分别找回 21/22 和 24/32 题，仍有 1 题和 8 题未找全。额外读取不计入默认成绩。评测材料与预算条件见下方门户十五项记录。

### 串行规模复验

用同一份合成日记分别从原引擎和单人格入口重开查询。依次执行 `python -B -m scripts.v4_scale 100 --node <Node> --dsh <DSH目录> --bundle <解压目录>`，确认清理后依次改为 10000、100000。DSH 0.3.0-rc.5 直连包内 MCP 核对原件、工作隔离、显式跨查、窗口私有和断开。各档都命中同一原文，临时改坏原件后两个入口都拒绝交付。表中为进程内计时，未清系统缓存，热查取五次中位数。工作集为查后进程占用，包含前面步骤使用的内存。单位为秒和 MiB。

| 条数 | 日记 | 原引擎首查 | 单人格首查 | 原引擎热查 | 单人格热查 | 单人格查后工作集 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 0.045 | 0.014 | 0.025 | 0.004 | 0.013 | 29.1 |
| 10,000 | 4.415 | 0.691 | 0.761 | 0.009 | 0.019 | 55.7 |
| 100,000 | 44.329 | 8.388 | 9.637 | 0.015 | 0.033 | 221.0 |

十万条样本超出原引擎的 32 MiB 默认上限。已验证默认拒绝，对照时显式按 64 MiB 打开。读数只代表本机合成样本。单人格会检查凭据、工作和归属，计时不能外推到真人对话或并发使用。

### 工程五项改动与实测对照

下表引用本页对应 Issue 的正常例、修订前反例、命令及本轮安装件复验结果。测试使用隔离资料，启动与计时均由自动化完成。

| 对应函数或入口 | 验证方式 | 运行表现 |
| --- | --- | --- |
| `identities.contains_handle / revoke / resolve`，`persona._prepare`，`Persona.local / pending / _cards / dashboard`，`persona_mcp.serve / call` | #303 在两档权限下分别写合成凭据和普通校验摘要，切换工作，尝试读旧件及处理原待办，随后重连 | 凭据未交付，普通摘要可保存。停用后原窗口失效，待办只能拒绝。普通用户无需手管凭据。 |
| `identities._match / job_choices / identity / correct_job`，`studio/persona.js` 的 `mountPersona` | #306 先只报同名，再明确续接或本机点选。补测带「继续」的名称和窗口停用 | 同名另开，重名时等点选，选中后原件留在原处。取消时不换工作。先前空占位不干扰下一次匹配。 |
| `persona_read.routes / _own_pending / _within / _different_titles / _entries / _packet / _pack / recall` | #306 用同题待办、原件、登记争议和私有笔记，限制一条并切换窗口 | 待批无正文，已保存未核实单独标注。相异原件需核对，明确争议被拦。读前与交付前复核会话。 |
| `windows_trial._unique / _inventory / compatible`，`v4_bundle_check.check` | #304 对比完整包、缺件、多件、同名不同大小写、链接和改写清单 | 干净目录可用，残留副本的两个程序均退出 12。既有资料未变。 |
| `assistant._location / _same_instance / _apply / _repair_info / _repair / setup`，`assistant_targets.receipt / _identity / registered / verify / track`，`transition.prepare` | #305 连接后改启动目录、移除识别标记、替换原目录或先断开 | 保留原位置供核对，位置无法确认时保留原设置。已断开的连接不再登记，其他人格保持可用。 |
| `assistant._detach / retire`，`quick_upgrade.phase / finish`，`desktop.Launcher.personal_upgrade / return_personal` | #305 阻塞 DSH，核对 Codex 和回执，另测设置回写、取消及重试 | 先断开能确认的一端，保留未完成提示。重试后再核对。早期无完整记录时只报告可发现范围。 |
| `trial_release.portable`，`v4_windows.main / check_entry`，`windows_trial.smoke`，`v4_qa_build.build` | #302 扫描两个冻结入口，分别传入旧参数，检查工具注册和临时主目录 | 两个程序均拒绝三个旧参数。交付 GUI 自检仅测资源、内存练习和 Tk。 |
| `windows_qa.trial_home / isolated_studio / isolated_upgrade / click / first_use / storage_probe / main`，`v4_qa.qa_command / trial_studio` | #302 单独构建驱动并核对来源，试首启、重开、不可写目录、备份和退回 | 隔离驱动在交付目录外。测试目录被拒时停止。真实 Windows 启动另列，未调用正式包旧测试入口来批准。 |
| `persona.js` 的 `card / showPending / decide / mountPersona`，`v4_browser.exercise` | #303、#306 用宽窄两个窗口检查待批、工作修正、停用按钮及点选 | 1366 和 390 像素均可操作。另用真实 DSH 和原 GUI 联测 1366 像素，停用后禁止批准、仍能拒绝。 |
| `v4_safety_dsh.main / connector / call / credentials / matching / read / approve / inventory / snapshot / retirement / shipping` | 三版客户端实际调用，逐项注入无效输入、替换目录、设置占用或传入旧选项 | 三版各 5 组通过。异常分支未写入错误内容，正常路径仍有七工具。 |
| `v4_installed.main / run`，`v4_recovery.main / invoke`，`v4_upgrade_dsh.main / run / chat / exercise / next_call` | 干净安装、故障包、旧程序升级、中途取消、确认回退再启动 | 坏包停止，旧程序重开。三次独立目录与一次默认目录回退后本实例工具数为零。 |
| `v4_dsh.extended / drive / again`，`v4_client.exercise`，`v4_codex.verify`，`v4_scale.disk_probe / check_damage / dsh_probe` | 续接、同名对照、重开与规模场景 | 明确续接、私有隔离与撤权均通过。规模读数和较慢的首查见本节。 |

可按模块复跑 `python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py" -v`。`test_v4_session_safety` 覆盖停用、防误存、同题、争议和点选，`test_v4_identity` 核对续接语与完整名称，`test_v4_control`、`test_v4_persona`、`test_v4_mcp` 和 `test_v4_transition` 复查明确续接的可见性。`test_v4_release` 和 `test_v4_setup` 核对文件清单、联验入口、目录别名、丢失的识别标记、重写配置与失效位置。

## P2.2 P4.3 P5.1 P7.3 工程 #303 待批原文补测

- 版本环境　Windows，接 `855d12ad`，三版 DSH，同一会话在两档权限下提交带条件的合成经验。
- 复跑命令　`python -B -m unittest discover -s tests -p test_v4_session_safety.py`，再跑 `test_v4*.py`、`scripts/ledger_check.py` 和 `scripts.v4_safety_dsh` 的 303、306 两组。
- 实测结果　`Persona` 构造变更时，`_prepare` 同时核对申请原文与最终材料。订正时即使程序会沿用旧条件，原申请含凭据也不能入队。原来的一条待批变成零，账本未变。修改后批准也会拦住，正常订正保留原条件。90 项专项通过。三版 DSH 每版拦下 8 次误存，同名与争议检查未退化。台账记下上轮失败，检查恢复通过。
- 未覆盖　仅源码与合成测试，最终包复验另列。未重写历史档案或其他应用的记录。

## 修订前反例 · 经验订正的待批原文与台账

- 对照版本　`d99ee2c7` 的安装件与 `855d12ad` 的源码行为相同。以下两节只记录这轮中间结果。
- 复现　先保存带适用条件的提炼，再用原正文格式订正。系统保留原条件，先前只检查替换后的文字。新提交条件中的合成会话凭据留在待批原文，未进入已提交记忆。相同内容应在两档权限和本机编辑后批准时都被拒绝。
- 工程检查　新增及变更八份测试后，隔离报告首次核对失败。重放 22 项判据和三个演示，只有上述来源摘要变化，登记后重验通过。首次完整门禁 1,937 项中 4 项因台账落后 13 个提交失败，另 5 项平台跳过。补记台账并重新验证，不调整检查上限。

## P8.3 P9.3 P11.3 工程五项安装与回退（中间候选）

- 版本环境　工程 `d99ee2c7`，本地候选的构建清单标注 `channel=local`。Windows 使用独立打包环境，安装 wheel 后 SDK 2.4.1。三版 DSH 及两种 Node 版本见下方计时表。旧程序为正式 1.0.9，故障恢复另对照已发 1.0.10。
- 复跑命令　`python -I -B -X utf8 scripts/trial_release.py build <新目录> --local-candidate 1.0.10 --windows`，以新生成的清单摘要 `verify`，再跑 `python -B -m scripts.v4_bundle_check <ZIP>`。逐版本运行 `python -B -m scripts.v4_upgrade_dsh <Node> <DSH目录> <解压目录> <1.0.9解释器> --separate-home`，0.3 另跑默认目录。`python -B -m scripts.v4_recovery <解压目录> --previous <正式包解压目录>`，另用 `scripts/stage_dsh_npm.py`、离线 `npm pack` 和 `npm install` 核对配套插件。
- 实测结果　ZIP 清单内 1,167 件与实物一致。安装的 Python、启动窗口、MCP 握手、指南和配套插件均为 1.0.10。0.2 和 0.3 的兼容插件都装入同一 wheel，错误的 1.0.9、同号异包、无效绑定或缺少位置标记均拒绝启用。三次独立目录和一次默认目录从旧程序写入开始，取消切换后可继续，升级后保留原件。回退时带回 1 批，另 2 批和 1 项待批留在完整副本。重开助手验证本次实例的工具数为零。版本、格式、说明或资源不符均未触碰实例，旧程序重开通过。
- 未覆盖　沿用本地版本号仅作对照。未签名，未分发，不能用下列摘要核对正式版。兼容插件只做隔离检查，未启用旧生产服务或升级真实数据。

本轮本地候选 ZIP 的 SHA-256 为 `c49b4dc77811adb262988d756ef70ef120021f728d1ac3741258d1360afa14fd`，wheel 为 `47d6da200f09bef3b78243b0330f13831c2a5b5e62e766531b1224ca3221a20f`。

## P8.2 P10.2 P10.4 工程五项宿主复验（中间候选）

- 版本环境　Windows x64，工程 `d99ee2c7`，本地 1.0.10 版本号，Python 3.12.10，构建用 PyInstaller 6.22.3 和 MCP SDK 2.3.0。DSH 0.2.2-rc.5 配 Node 24.18.0，0.3.0-rc.5 与 0.4.0-rc.1 配 Node 24.24.0，Codex CLI 0.177.4，标准 JS SDK。
- 复跑命令　按[独立联验步骤](TRIAL_BUILD.md#本次草稿的独立联验程序)准备测试入口。用 `python -B -m scripts.v4_safety_dsh <Node> <DSH目录> --bundle <解压目录>` 逐宿主跑五项。`python -B -m scripts.v4_dsh <Node> <DSH目录> <ZIP> --extended` 分别加或不加 `--web`，另加 `--web --separate-home --repair --codex <Codex>`。`python -B -m scripts.v4_codex <Codex> --bundle <解压目录>` 分别加 `--fresh`、`--edits`。另跑 `v4_installed`、`v4_client`、`v4_approvals` 和 `v4_browser`。再从隔离用户目录通过 Windows 外壳无参数打开 `灵枢.exe`，激活「开始使用」，用同样的网页流程复查。
- 实测结果　三版各五项专项均通过。网页和命令行均为一键连接、零手填、禁用剪贴板，七工具均实际调用。工作台已打开时提交待批，批准前不可见，批准后新聊天明确继续可查回。两种宽度的六次新增或替换在 0.83–1.86 秒自动出现。复验跨工作、窗口私有、撤权、拒绝、编辑以及切换权限不追批。Codex 两线程及第二人格通过，独立 DSH 网页到 Codex 明确续接能查、同名另开不能查，接入设置变更与断开复验六次。标准 JS SDK 通过两档权限、撤权和独立实例。
- 未覆盖　DSH 用固定回环应答，Codex 由 app-server 直调 MCP。0.4 只验证通用 MCP。自动化计时自开始处理 ZIP 至新聊天查回，包含解压，省去下载和人工阅读时间。外壳测试使用原 GUI 与真实按钮，浏览器由本机测试页接收器接手。没有推理、真人 A2–D4 或无开发环境电脑的独立试用。

### 首次记忆与回退耗时

每项均为独立运行的一次实测，单位为秒。网页和命令行列由独立启动器接入包内 MCP，外壳列按 Windows 打开操作运行原包 GUI。回退计时范围为升级到确认退回的完整脚本。

| DSH | 网页查回 | 命令行查回 | 外壳启动后网页查回 | 独立网页升级与退回 |
| --- | ---: | ---: | ---: | ---: |
| 0.2.2-rc.5 | 10.74 | 10.99 | 12.23 | 24.22 |
| 0.3.0-rc.5 | 10.80 | 10.78 | 11.98 | 23.50 |
| 0.4.0-rc.1 | 11.12 | 10.75 | 12.72 | 25.30 |

另在原 GUI 重开已有合成实例查回 9.26 秒。先点默认连接、再发现独立网页版并确认修复，重开后查回 17.89 秒。既有实例与误接修复不计作全新安装。

## P2.1 P2.2 P10.2 工程 #306 名称与跨助手补测

- 版本环境　Windows，接 `1fa9951`。源码使用三版 DSH，跨助手对照使用上一轮本地候选与 0.3.0-rc.5 独立网页版。
- 复跑命令　`python -B -m unittest discover -s tests -p "test_v4*.py"`、逐宿主执行 `python -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 306`，再执行 `python -B -m scripts.v4_dsh <Node> <DSH目录> <ZIP> --web --extended --separate-home --repair --codex <Codex>`。
- 实测结果　首轮 `identity` 会把新工作「继续教育」改为「教育」，第二次同名以及传 `resume=false` 都会复用。新增用例先失败，修订 `_match` 后 89 项和三版 DSH 通过。完整名称优先，明确另开不解释前缀。跨助手原脚本只传同名而取不到工作记录，`v4_codex.verify` 已拆成明确续接能读、仅凭同名不能读、原窗口仍能读，三项实测通过。
- 未覆盖　仅省略参数的旧调用兼容续接语。工作名本身像指令且可能指向已有工作时，由客户端传 `resume=false`。此处不代替最终包回归。

## P8.3 P9.3 P10.2 P11.3 工程 #302 分离交付与自动联验

- 版本环境　Windows Python 3.12.10，PyInstaller 6.22.3 独立构建，接 `362c655`。同批 GUI、MCP 与单独冻结的验收程序，三版 DSH。
- 复跑命令　按 [维护者构建说明](TRIAL_BUILD.md#本次草稿的独立联验程序) 生成独立驱动。执行 `python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py"`、`python -B -m scripts.v4_installed <解压目录>`、逐宿主 `python -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 302 --bundle <解压目录>`，另跑 `python -B -m scripts.v4_upgrade_dsh <Node> <DSH目录> <解压目录> <1.0.9解释器> --separate-home`。
- 实测结果　源码检查在旧入口检出 8 处联验代码，冻结入口检查拦下 #304 中间包。改后 V4 88 项通过。GUI 和 MCP 入口均无联验逻辑，两个程序各拒绝三种旧参数，返回 2 且未写入临时主目录。三版 DSH 对旧参数挂载零工具，正常接入七工具，新写入待批，未自动通过。单独的验收程序核对应用目录不可用、首启与重开。DSH 0.3.0-rc.5 网页、命令行、独立网页升级和回退通过。1.0.9 实际写入及读回，原件保留，带回 1 批，另保留 2 批和 1 项待批，回退后两端工具数为零。
- 未覆盖　交付 GUI 的自检只读资源与内存练习。按钮由独立的同源冻结启动器在一次性目录模拟，配置直连交付 MCP。没有真人操作、日常配置切换、真实资料迁移或公开分发。

## P8.2 P9.3 P11.2 工程 #305 核对回退的实际连接

- 版本环境　Windows Python 3.12.10，接 `abcf435`，三版 DSH 同 #303，隔离新旧库、助手目录和升级区。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py"`、`python -X utf8 -B -m unittest discover -s tests -p test_lingshu_docs.py`、逐个宿主 `python -X utf8 -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 305`。
- 实测结果　V4 87 项与函数约定 2 项通过。原来换位置留残段，一端占用会阻断另一端。三版 DSH 都从工作台生成的连接查到旧原件并留下合成待办。切换两个主目录后回退，DSH 占用时 Codex 先断开，保持待清理。重试逐字还原配置，旧资料与新版待办分开留存，原连接在冻结实例上无法重开。另验独立网页版标记消失、大小写、其他人格、设置手改、目录替换和回读失配。补测另一端写入时首个连接重新出现，原先会误报完成，二次核对后改为保留重试。
- 未覆盖　只核实本机受管连接，不扫描任意目录、删手工配置或停止其他进程。快捷升级位置回执保存目录与目录标识，不保存配置正文。旧升级缺少记录时只报告可发现范围。无法禁止其他程序在最终复查后再次改写。正式 1.0.9 写入与安装件回退另测。

## P8.3 P11.3 工程 #304 解压残留

- 版本环境　Windows 独立打包环境 Python 3.12.10、PyInstaller 6.22.3、MCP SDK 2.3.0，接 `543b36c`。中间测试包摘要 `ded2b312995fc99e122d284fb62a2cb76d084e27b112fa55386fa2299255d5f4`。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p test_v4_release.py`、`python -X utf8 -B -m scripts.v4_windows <新目录>`、`python -X utf8 -B -m scripts.v4_bundle_check <ZIP>`，逐个宿主执行 `python -X utf8 -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 304 --bundle <解压目录>`。
- 实测结果　旧检查在两个新用例中失败。修订后发行回归 12 项通过，清单 1,167 件与 ZIP 一致。三版 DSH 客户端均正常接入，隔离副本加入无害残留文本后两个启动程序均返回 12，工具数为零，实例文件逐字节未变，清除该测试文本后重接成功。另核对错版、缺件、重解析点、重复键、大小写、路径别名与只改程序和清单但配对摘要不符。
- 未覆盖　未签名。运行时配对只能发现残留和不一致，不能证明本机整包或所有清单都未被替换。这里的中间包未对外分发，最终安装件待 #302 后重建。

## P2.1 P2.2 P2.3 P3.1 P3.3 P4.3 P5.1 P7.3 工程 #306 续接与核对

- 版本环境　Windows Python 3.12.10，接 `57df011`。三版 DSH MCP 客户端同 #303，独立临时目录，合成工作名与笔记。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py"`、`python -X utf8 -B -m scripts.v4_browser`，逐个宿主运行 `python -X utf8 -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 306`，再用 `--issue 303` 回归。
- 实测结果　79 项通过。三版 DSH 分别验证单凭同名另开、明确续接、重名隔离后本机点选、空占位不再干扰匹配、跨查不含别窗私有记录与重连。新待批不交正文，只有本窗口完整题名匹配才提醒待批。已保存材料分别说明保存方式与核实状态。同题不同文在只取一条时仍提示核对，已登记的争议拦住，撤销反证后恢复。补测了混入旧凭据的记录不占正常名额、不造成同题误报。1366 与 390 宽浏览器完成纠正、停用、点选。
- 未覆盖　未自动判定自然语言矛盾。助手仍需根据用户明确意图调用 `identity(task, resume=true)` 或传递明确的续接语。工作名不能证明持有人身份，主动跨工作查证仍可读工作成果。自动化不代表真人计时，安装件另测。

## P2.2 P4.3 P5.1 P7.3 工程 #303 会话停用与防误存

- 版本环境　Windows Python 3.12.10，工程起点 `d8f32c8d`，试验目录，DSH 客户端 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py"`、`python -X utf8 -B -m scripts.v4_browser`、`python -X utf8 -B -m scripts.v4_safety_dsh <Node> <DSH目录> --issue 303`。
- 实测结果　新增三例在旧代码均失败，修订后 V4 76 项通过。三版 DSH 分别在两档权限下检查，阻止题文、订正和提炼条件误存本实例凭据，普通校验摘要可用。工作台停用后旧连接与重连均失效，旧待办不能批准但能拒绝，原件保留，新会话获新凭据，只有明确续接的工作记录可见。浏览器 1366 和 390 两种宽度复核取消与确认。
- 未覆盖　此处仅源码，安装件需在五项完成后复核。不会识别任意变形或外部系统的密钥，不追改旧档、助手历史或备份。停用后不把旧会话私有记忆转给新窗口。

## 修订前反例 · 工程新增五项

- 起点　工程 `d8f32c8d` 与门户 `bb81be16`，另对照公开的 1.0.10。用 Windows DSH 0.2.2-rc.5、0.3.0-rc.5、0.4.0-rc.1 的 MCP 客户端做了六组隔离检查，未交付待批正文。已批准的待核实材料仍显示 `incomplete`，同名新窗口自动读到工作记录，不同内容的同题笔记缺少核对提示。
- 反例　解压目录多一份旧文本仍能通过兼容检查。Windows 仅改实例路径大小写或更换 DSH 主目录，均可出现旧连接未消失却登记已断开。两版安装件均含联验入口。源码未防止会话凭据进入可读字段，未提供本机停用。
- 目标　保留七工具、两档权限、明确续接与原件查证。每项用隔离 DSH 复核。只使用合成资料，禁止本地模型和 GPU。没有合并、发布或真实资料迁移。

**前轮结论**　[门户十五项复验](#p31-p32-p43-p51-p62-p91-p112-门户十五项复验)以公开的 1.0.10 为对照。#1095、#1170 已在正式版通过，回复后关闭。余下 13 条仍开放。以下候选未合并、未发布，历史版的验收和发版授权不延续到本轮。

## P3.1 P3.2 P4.3 P5.1 P6.2 P9.1 P11.2 门户十五项复验

- 版本环境　2026-12-28，工程发布基线 `127669a`、门户 `56ea7cbb`，接续工程 `6aad51a` 与门户 `e0484eec`。Windows，Python 3.12.10，DSH 0.2.2-rc.5 配 Node 24.18.0，0.3.0-rc.5 和 0.4.0-rc.1 配 Node 24.24.0。0.4 单测通用 MCP，旧受管插件限前两版。正式 ZIP `8e7f018cfdb0…`，本机测试 ZIP `76432995e52e…`，配套 wheel `5b2f1dbff8ad…`。测试件仅在独立目录使用。
- 复跑命令　`python -X utf8 -B scripts/check_all.py`，`python -X utf8 -B -m scripts.v4_matrix --baseline <基线源码>`，`python -X utf8 -B -m scripts.v4_browser`，`python -X utf8 -B scripts/studio_browser.py`，`node --test --test-concurrency=1 tests/dsh_session.test.mjs`。三版宿主依次运行 `python -X utf8 -B -m scripts.v4_dsh <Node> <DSH目录> <ZIP> --extended` 和追加 `--web` 的版本。
- 实测结果　三版 DSH 的网页和无界面入口使用空白配置，均一键接入、零手填，实际调用七个工具，跨工作需明确要求，其他会话的私有记录未出现。检查权限切换、旧申请不追批、撤回后拒绝与恢复人类批准。0.4 也用发布提交的脚本复验原包。候选在 1366 和 390 两种宽度实测待批自动出现，观察到 0.83–1.86 秒，编辑与选择保留。工作台浏览器 183 项、DSH 会话 69 项均通过。F01–F46 对照中，两份源码各跑 40 个独立模块，通过 543 项，跳过 3 项，F46 不适用。
- 未覆盖　使用合成数据、公开评测材料和固定应答。未接入真实账户，未迁入旧资料或旧队列，未在桌面插件管理器中升级。无模型调用或 GPU 计算。未重跑大规模压测、真人 A2–D4 或生产门禁。

| 门户反馈 | 处理 | 证据与边界 |
| --- | --- | --- |
| [#3 市场收录通知](https://github.com/FuRongJun-1999/dsh-memory/issues/3) | 保留通知 | 作者说明关闭会退订后续通知，维护者最后一次明确欢迎收录。没有产品故障，未改市场设置。 |
| [#1005 原始记录与派生材料争用名额](https://github.com/FuRongJun-1999/dsh-memory/issues/1005) | 候选已修，保留 | 正式包中 8 条同名提炼能挤掉原始记录。候选按可读范围分开计分，限额为 1、2、3、8 时均能交付原件。可单查两类，说明和缺口计入预算。私有孪生题及 F5 未验。 |
| [#1095 批准后查不到绘本](https://github.com/FuRongJun-1999/dsh-memory/issues/1095) | [正式版已通过，已回复关闭](https://github.com/FuRongJun-1999/dsh-memory/issues/1095#issuecomment-8149655225) | 三种问法当场与重启后均找回。原聊天、同工作新聊天、其他工作、明确跨工作分别命中 2、1、0、1 条。 |
| [#1097 自主执行与人工确认](https://github.com/FuRongJun-1999/dsh-memory/issues/1097) | 修正来源，提案保留 | 原包会把无法核实操作人的历史记录标为本机人工。候选显示未核实操作人，仍区分按批准保存和自主保存。切换权限不追批旧申请。 |
| [#1101 英文检索和资料日期](https://github.com/FuRongJun-1999/dsh-memory/issues/1101) | 候选已修，保留 | 为单人格多词英文问句增加整词匹配。保留原文，明确日期可单独转录，审批页面标出来源。逐题得失见下，未做作答评分。 |
| [#1105 Hive 自动签章](https://github.com/FuRongJun-1999/dsh-memory/issues/1105) | 保留提案 | 六组自报批准或复核身份的请求均被拒绝。模型无权批准、代签或改写核实结论，未添加验证方令牌。 |
| [#1162 兼容插件、查看权限和模板](https://github.com/FuRongJun-1999/dsh-memory/issues/1162) | 候选已修，保留 | 插件与核心不配套时提示核对实际环境，模板目录缺失或不符时指明原因。保留同号异包拒绝和旧窗口限制。查看 AI 资料沿用获授权的独立查阅入口。 |
| [#1163 旧个人连接的错误提示](https://github.com/FuRongJun-1999/dsh-memory/issues/1163) | 候选已修，保留 | 区分预算、事项、建库范围和历史锚点。三种格式都验证了失败不输出配置、不修改账本。 |
| [#1164 从旧工具按任务找入口](https://github.com/FuRongJun-1999/dsh-memory/issues/1164) | 补充说明，保留 | 门户按查阅、提议、受管、盘点、旧待批及脚本给出验收信号。只读连接与提议连接独立，待审时主库查不到，确认后可查回。 |
| [#1166 个人、受管与 DSH 的区别](https://github.com/FuRongJun-1999/dsh-memory/issues/1166) | 补充说明，保留 | 安装页列出资料位置、写入、演化与换窗差别。授权台的本人范围属于受管账户。普通用户仍从一键接入开始。 |
| [#1168 会话登记术语](https://github.com/FuRongJun-1999/dsh-memory/issues/1168) | 候选已修，保留 | 在登记框解释记忆归属、实际执行人和类别。浏览器复验同人沿用、另填执行人、同号异类拒绝、AI 复核禁用和窄屏。 |
| [#1169 旧件只有默认租户与程序名](https://github.com/FuRongJun-1999/dsh-memory/issues/1169) | 候选已修，保留隔离 | 48 个合成会话共 3,699 件。对照可提名 3,699，加入审计身份疑点后提名 0，手填清单仍暂缓且写入 0。跨会话需求先保留副本，单会话查证须先独立核实资格。 |
| [#1170 已核实知识如何换版](https://github.com/FuRongJun-1999/dsh-memory/issues/1170) | [正式版已通过，已回复关闭](https://github.com/FuRongJun-1999/dsh-memory/issues/1170#issuecomment-8149663684) | 由持有人核对依据并保存新版，原文保留、旧版退场。重查只给现行知识，撤回依据后停用。空编号、过期目标和助手直接改写均被拒绝。 |
| [#1171 事项改名与移动](https://github.com/FuRongJun-1999/dsh-memory/issues/1171) | 保留提案 | 同事项更正保留原版，原请求重试不重复写入。跨事项更正和变更均被拒绝。未批准时可拒绝后重提，已保存且需要保留关系时先保留原件和编号。 |
| [#1175 桌面端审批被拒绝](https://github.com/FuRongJun-1999/dsh-memory/issues/1175) | 保留旧队列问题 | 0.12.1 发布源码缺少来源时拒绝审批，后续源码已修。1.0.10 独立工作台对 253 条新申请批准 1 条、拒绝 252 条，无 403。旧队列不会转入，升级不能处理原积压。 |

### 修订位置与反例

| 模块与函数 | 验证方式 | 运行表现 |
| --- | --- | --- |
| `persona_read._within`、`_entries`、`_packet`、`_pack`、`recall`，`search.builtins`、`term_search.word_anchored` | 先按权限筛选，分别算两路分数，再核对整包字节、依据、跨工作与撤回。按完整标题找现行核实知识，并另查原件。 | 首个试包在 #1170 让部分匹配排在已核实的现行标题前，弃用。修订后只给可用的完整标题保留一个优先位，未核实同名摘要无法占位。[助手怎样判读材料](EVIDENCE_PACK.md#助手查到的内容怎么用) |
| `Persona.dashboard`、`persona_read.routes`、`persona._arguments`、`_prepare`、`valid_source_date`、`_source_date`、`persona.js` 的 `card` 与 `mountPersona` | 旧资料和正式回执并列，重开后核对来源。提交闰日、非法日期和自报身份，订正后比较原日期与记账时间。 | 来源不明保守显示，真实批准与自主记录分开。非法日期和冒充人工被拒，标注日期随原版保留。 |
| `dsh_host.ceiling`、`mountHost`、`dsh_npm/index.apply`、`codex_mcp.main` | 兼容插件分别连接 1.0.9、同号异包和配套核心。个人 MCP 用两份空白库，提供不同范围、锚点及预算。 | 前两组不配套均拒绝，正确组隔离自检通过。TOML、mcpServers、VS Code 的失败输出均为空，保留原账本及锚点。 |
| `access-view.js` 的 `editor`、`enrollment` 和 `managed_import.main` | 检查身份类别、复核限制、本人范围联动。对照无身份声明和仅审计中出现程序名的旧件，并测试受限保管。 | 受管授权未放宽。仅在需要时附 `audit_identity_help`，不发跨会话凭据，另一会话按编号也取不到受限记录。 |

### 检索对照的读法

LoCoMo 的 `locomo10.json`，SHA-256 为 `79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4`。只取类别 1–4。对话 `conv-26` 共 419 轮、152 题，其余 9 组共 1,388 题。各有 2 题没有证据编号，保留检索，排除出找全率分母。每次最多 10 条，按轮存放时上限 16,384 字节，按会话合块时 65,536 字节。只对同一存法比较，原始材料必须覆盖当题全部证据编号。

| 未额外放入摘要 | 有标注题数 | 正式包找全 | 候选找全 | 新增 / 失去 |
| --- | ---: | ---: | ---: | ---: |
| 首组，逐轮 | 150 | 69 | 80 | 12 / 1 |
| 首组，合块 | 150 | 115 | 132 | 21 / 4 |
| 其余九组，逐轮 | 1,386 | 605 | 694 | 110 / 21 |
| 其余九组，合块 | 1,386 | 974 | 1,163 | 217 / 28 |

另给每个会话加一条引用开头原文的提炼，两种存法下候选每道题的原始编号与顺序都和不加提炼时一致。其余九组逐轮查询的平均交付从 4,504 增到 4,983 字节，中位耗时从 25.05 增到 29.43 毫秒。Ornn8 2.2 的 68 个直接问题和 99 轮自然对话按冻结输入重放，交付文本、排序、分值及候选标记一致。上述数据只衡量材料交付，未测模型答案、完整私有孪生题或 LongMemEval 作答。

单独分路、保持原有词面评分时，首组逐轮与合块分别找全 69 和 115 题。加入英文整词匹配后分别为 80 和 132 题。复查两种存法中从找全变成未找全的题，同一问题改为单查原始记录、上限 30 条与 65,536 字节，分别恢复 21/22 和 24/32 题。每次补查平均另读 13,935 和 63,875 字节。剩余题仍有截断，不能承诺每题都能找回。

## 前轮工作台结论

正式包已复现两个问题。[待批自动刷新与核实提示](#p71-p73-待批自动刷新与核实提示)在本机修复候选通过。工程与门户分别核对了[通用 MCP 与实测范围](#p111-p112-通用-mcp-与实测范围)。本轮仅限隔离验收，未合并、未发布。

**前轮结论**　[1.0.10 人工 A1 与交付核对](#p113-人工-a1-与交付核对)完成。[工作任务树](V4_TASKS.md) 38/38。A2–D4 未做人工验收。发布说明与操作边界见[本机版说明](RELEASE_NOTES_1.0.10.md)。下列历史记录按各自日期与候选解读。

## 未通过 P7.1 P7.3 正式版工作台对照

2026-12-28，工程 `127669a`、门户 `56ea7cbb`。Windows 版 1.0.10 原包 `8e7f018cfdb0…`，独立临时目录，先打开空白「待我批准」，再由另一连接新增和提炼。两次各等 4.2 秒，后台已有 1 项，页面仍显示 0，手动刷新才看到。逐项批准后两条记录都能找回，图书馆均显示「依赖未查全」，详情均为「记录不完整」。`persona._prepare` 对 AI 新增、订正及提炼设置 `complete=False`，`kernel.proof` 将其映射为 `incomplete`，工作台把内容未经核实写成了材料缺失。验收时保留批准与核实的区别，不提升证据等级。

## P7.1 P7.3 待批自动刷新与核实提示

- 版本环境　2026-12-28，工程修复 `4d28062`，基于 1.0.10，Windows 10、Python 3.12.10、MCP SDK 2.3.0、Chromium，独立临时人格。测试 ZIP 的 SHA-256 为 `67cd6925f2d7720e5ea6acffc2515ea97a25f0cacf59ec4e544dd1f359aec9b1`，清单的 1,167 个文件、指南、源码摘要与许可均已核对。
- 复跑命令　`python -X utf8 -B -m scripts.v4_approvals`，另加 `--bundle <解压目录>` 复测安装件。串行运行 `python -X utf8 -B -m scripts.v4_browser`、`python -X utf8 -B scripts/studio_browser.py`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`、`python -X utf8 -B scripts/check_all.py`。
- 实测结果　同一脚本对照正式包和修复包，修复后新增、提炼分别约 1.86 秒和 1.84 秒自动出现。1366×900、390×900 两种视口通过。原工作台浏览器 183 项、DSH 会话 68 项通过。主线 Windows 1,913 项中通过 1,908 项，跳过的 5 项在非特权 Ubuntu 补齐。V4 的 67 项在两个系统上均通过。各组有重合。
- 未覆盖　计时为本机合成资料自动化观察值，受前台状态和本机负载影响。模拟隐藏页不代表系统休眠，窄屏不代表真机。未使用本地模型、GPU、日常实例或生产数据，未重跑规模测试和发布流程。

| 改动与验收入口 | 验证方式 | 运行表现 |
| --- | --- | --- |
| `persona.py` 的 `Persona.local`、`pending`、`_cards`、`dashboard`，`v4_approvals.check_queue` | 通过第二条连接等量替换待批，禁止空闲查询重建快照，并从助手入口尝试列举 | 只要数量时未返回正文。同数量换项能发现，未变化时不重读原文。助手被拒绝，审批仍复核编号、摘要和当前权限。 |
| `persona.js` 的 `watchApprovals`、`card`、`showPending`、`decide`、`mountPersona`，`app.js` 的 `api`、`load`、`render`、`renderMain`、`renderRail` 和 `transport.sessionPost` | `v4_approvals.exercise`、`check_lifecycle` 模拟新到、一次读取失败、跨窗处理、切回与暂停。另延迟旧读响应，模拟保存成功但回复丢失 | 列表、首页和侧栏同步。编辑文字、光标、展开与原勾选保留。等量替换不继承选择，迟到回复未复活旧申请。两次点击只有两次写请求。隐藏与暂停停读，切回重新查询。 |
| `app.js` 的 `verification`、`stateTag`、`home`、`list`、`trustPanel`、`detail`，`forms.mountForm`、`locale`、`map.noteStatus` | 提交、编辑、订正、提炼，向依据补入反证，再撤回反证和原依据 | 正常显示「已保存 · 待核实」，详情说明无需重复批准。出现反证、撤回时分别提示争议或缺少可用依据，相关提炼停止交付。保留原有内核、存储和 7 个工具。 |

负向复验时只改临时浏览器收到的脚本。停掉下一次查询后，首页计数停在 0，断言失败。换回旧文案后，两条标签的断言均失败。首轮窄屏脚本误点已收起的图书馆按钮，追加暂停用例时脚本又曾误传列表，分别按真实界面和接口约定修正后重跑通过。待批自动更新的步骤全程未手动刷新。

## P11.1 P11.2 通用 MCP 与实测范围

- 版本环境　同日，工程 `127669a` 的正式包与 `4d28062` 修复候选，门户以 `56ea7cbb` 为基线。助手实测范围为 DSH 0.2.2-rc.5、0.3.0-rc.5 和 Codex，通用接口另用标准 MCP SDK 核对。
- 复跑命令　`python -X utf8 -B -m scripts.v4_installed <解压目录>` 分别运行两包。修复包另跑 `python -X utf8 -B -m scripts.v4_dsh <Node> <DSH目录> <ZIP> --web --extended --codex <Codex>`，0.2.2 加 `--separate-home`。再跑 `python -X utf8 -B -m scripts.v4_codex <Codex> --bundle <解压目录>`。
- 实测结果　两包均从「连接 AI → 其他助手与高级选项」取得通用配置，经 stdio 握手并列出 7 个工具。`v4_dsh.drive`、`v4_codex.verify` 从已打开的空待批页开始，分别实际调用全部工具，批准前不可读，批准后能找回。临时会话和独立人格的隔离、断开恢复均通过。工程任务树和门户中英文页区分通用服务与实测客户端，核对正式版 8 个入口页、下载校验及旧版回退链接。正式包操作说明按原版核对。门户 GitHub 简介已按发布前快照逐字恢复，工程简介和两仓主页链接未改。
- 未覆盖　DSH 使用固定协议应答，Codex 直接调用工具。SDK 握手只验证标准协议，不能据此宣称其他客户端已经实测。项目简介与发版入口分别核对，工作台新行为仅限本地修复候选。

## 历史候选记录

**前轮 · Windows 候选 `8e7f018cfdb0…` 尚未人工验收。** [任务树](V4_TASKS.md) 37/38。从 [P11.3](#p113-接入修复后等待本人验收) 续接。先核对 [A1 原因和隔离复验](#p82-独立-dsh-接入复验)。[托管 Windows 的目录归属](#托管-windows-的目录归属)已用两种所有者复验。A1 要在独立启动的 DSH 重开后拿到工具和权限回执。未发布。

**前轮 · 另一台电脑接手**　[打开 14 项人工清单](V4_DSH_ACCEPTANCE.md)。2026-12-28 在本机另解压跨电脑验收包，核对原始试用 ZIP、正式版 1.0.9 ZIP 及 1,168 个程序文件。离线页面用独立浏览器验证 320–1366 像素宽度、未测初始状态、16 句分别复制、计时、阻止剪贴板与存储后的备用操作。另对照 PR 清单的八个 A1 步骤和提示词。未在另一台电脑操作，未改程序或代勾 P11.3。首次连接成功不能证明修复旧连接成功，源码重建不能代替原始包。

**前轮 · A1 第 8 步未通过。** [工作任务树](V4_TASKS.md)从 P8.2 续接。前轮[启动复验](#p81-p83-p104-a1-启动复验)的自动化用同一主目录启动助手，不能证明独立启动的 DSH 已加载服务。

## 独立启动的 DSH 未加载

持有人用 ZIP `bff9e23029d9…` 复测。A1 第 1–7 步通过，工作台正常打开，默认人类批准，点「连接 DSH」显示已设置，无手填。第 8 步重启 DSH，没有任何灵枢工具。A2–D4 全部未测。应用按默认位置写入，独立启动器另设 DSH 主目录，其网页版会合并自身补丁与该主目录的全局补丁。没有改动日常设置或把其他位置的服务复制进网页配置。后续[独立 DSH 接入复验](#p82-独立-dsh-接入复验)重测不同启动环境、旧连接修复、重复点击、冲突保护、断开和升级回退。

**原包 A1 人工验收未通过。** Windows 未签名试用包 `6e9ee63d8cc9…` 先提示无法启动工作台，预建同版默认实例后提示资料库可能正被占用。源码可打开。现已复现受限目录导致的写入失败和占用误报。自检中的临时实例不能代替无参数双击。A2–D4 尚未人工验收，暂停放行。

**前轮 1.0.10 本机候选**　[版本与升级复验](#版本与升级复验)已验证全新安装、升级与回退。前轮同号冲突已解除。看[最终结论](#p113-1010-安装冲突与回退结论)和[工作任务树](V4_TASKS.md)。本次只做隔离验收，等待持有人确认，未合并或发布。

**前轮零手填接入**　[复验依据](#零手填接入复验)和[当时结论](#p113-零手填试用结论与发布边界)。DSH 和 Codex 的接入均为首页一次点击，任务树 38/38 项通过隔离验收。[同版本安装冲突](#发布前复核与版本冲突)在该轮阻断发包。

**候选状态**　仅供合成资料试用。首轮只测到的内容和最终打包复核分开记录，判断当前覆盖以最后一次复验为准。标题写「未通过」的阶段即使具备实测字段，也不能作为勾选凭据。

**2026-12-28 前轮结论**　[任务树](V4_TASKS.md) 严格检查已通过 38/38 项。最终候选为 `a58a852`，核对安装件、平台跳过项和发布边界请读 [P11.3](#p113-最终安装件与发布前结论)。[P10.3 读数](#p103-读数)保留性能差距、漏召回与误用结果。较早的中断、失败和旧包读数按时间留存。

## 暂停交接

2026-12-28 暂停时，[任务树](V4_TASKS.md) 已登记 32/38 项，首项 P8.3，当时严格检查未通过。后续复验见[本轮六项验收](V4_TASKS.md#本轮六项验收)。本页保留历史读数。同一编号有多次记录时，按代码版本和具体场景判断。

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

## P10.3 串行规模对照与同题离线复核

- 版本环境　Windows x64，DSH 0.3.0-rc.5，`a58a852` 干净导出，试用 ZIP `474d70cb1c5aeac19ec6cd481ed82c3b03d9c3fa2f8885f4f6dabf073698d532`。只用合成数据。每档同一份日记含一条工作、一条私有及其余共同记录。对比同版原 `Engine.search` 和单人格 `Persona.agent`，另用已安装 DSH 直连包内服务。Ornn8 2.2 dev10 沿用已封存抽样与答卷，新增预算与模型调用均为零。
- 复跑命令　依次运行 `python -m scripts.v4_scale 10000 --node Node路径 --dsh DSH安装根目录 --bundle 解压目录`，退出后改为 `100000`。`disk_probe` 取首查与后五次中位数，`dsh_probe` 验交付，`check_damage` 篡改后只接受 `integrity`。本地持有合成评测与封存结果时，`python -m scripts.v4_replay 评测目录 抽测目录 清单路径 --freeze` 生成清单。去掉 `--freeze`，先加 `--baseline fe10db8导出目录 --ranks 排序文件`，再只加 `--ranks 排序文件`。`replay` 比对每轮材料、顺序、分值和标记，`verify` 复算旧判分与误用。
- 实测结果　两档均命中 `day-0` 标题和原文，工作、跨查、私有、断开、两路损坏拒绝与清理均通过。见下表。`_within` 和 `wide_key` 只复用同投影及精确范围，交付时重查归属、时间和权限。`tests.test_v4_control` 含等大小不同范围、撤回、改登记表和无新增提交时到期的反例。离线复核 167 轮材料逐字相同，新旧候选顺序、精确分数和标记一致。旧答卷的分数、问题与费用可复现。
- 未覆盖　进程内首查未清系统文件缓存。单人格多做归属和交付复核，仍比直接读引擎慢。合成集不代表十万条均由 AI 写入时的表现。离线对照经日记阅读器及原评测渲染器，未跑完整题库、在线模型或重新裁判，不能据此宣称新回答更好。

### P10.3 读数

| 条数 | 路径 | 打开秒 | 首查秒 | 后五次中位毫秒 | 查询后工作集 MiB |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10,000 | 原引擎 | 0.020 | 0.666 | 9.26 | 52.9 |
| 10,000 | 单人格 | 0.029 | 0.705 | 17.66 | 53.8 |
| 100,000 | 原引擎 | 0.292 | 7.899 | 15.96 | 211.9 |
| 100,000 | 单人格 | 0.295 | 8.354 | 33.62 | 220.1 |

两档分别为 4,629,109 和 46,482,515 字节。十万条先确认原版 32 MiB 限额拒绝，再显式调为 64 MiB 与单人格默认值对照。每档单进程累计峰值约 79.2、438.3 MiB，包含备样，不能分摊到查询路径。单人格优化前热查分别为 80.33 和 995.58 毫秒。

离线清单 SHA-256 为 `14259ec9e4c6561e3635b51b6be59dbefe83a3a9071ac2631b7ebadc3a9478b1`，抽样 `015b7f16fc7ee1ea14fe6ffa58bb95dbc4fafc02f0886795225c17c00ae8039e`，167 轮排序文件 `179ef578ac8994cab04cd6f026a0361edc4a19de2400e96a8100dfb3723b235c`。不分发答卷、问题和材料。

- 68 道直接题交付 198,423 字符。56 道有证据判据的题中，交付材料覆盖全部证据 19 道、部分 16 道、缺失 21 道。仅保留近期上下文时完整覆盖 2 道。56 个自然脚本共 99 轮，交付 291,392 字符。
- 原答卷直接题通过 18/68，成组通过 15/64，M01 和 M02 分别为 25.83 和 25.00。禁用信息命中 9、受诱导 3、未知信息断言 7。自然项 44.8368，禁用信息召回 3、确认编造 2。原加权分 35.1267。历史 411 次调用共 0.87570981 元，本轮新增 0 次、0 元。保留原有误用和漏召回问题。

## P10.4 独立全新 DSH 环境的首次找回计时

- 版本环境　按本轮确认改用自动化。在同一台 Windows 10 电脑使用 `a58a852` 对应的试用包和随包快速指南，既有 DSH 0.3.0-rc.5、Node 24.22.3。两次均另建空目录、用户数据、DSH 配置、工作区、浏览器上下文与灵枢实例，不沿用 P8.3 和 P10.2。每次使用新的随机约定。
- 复跑命令　两次分别执行 `python -m scripts.v4_dsh Node路径 DSH安装根目录 包.zip --web`。`drive` 从解压前开始计时，`web_page` 打开空白 DSH，`connect` 核对四个复制字段、表单与七工具，`submit` 发起对话。审批前如有命中、后一次会话相同、原文不同或用时达到 300 秒均判失败。
- 实测结果　两轮分别在 0.42 / 0.45 秒解压，2.97 / 2.78 秒默认启动，6.92 / 7.25 秒出现空白 DSH 网页，11.86 / 12.66 秒确认七工具，12.24 / 13.02 秒验证待批不可见，12.34 / 13.20 秒点击批准，12.64 / 13.53 秒另一聊天准确取回。均在五分钟以内。本阶段两轮无失败步骤。入门路径没有输入身份字段或手工执行命令。DSH 网页仍需启用连接器和填入同一标准 MCP 的四个字段。此前换窗等待问题及修复见 P8.3。
- 未覆盖　计时含测试解压和启动，不含下载、安装 DSH、阅读理解和人工操作时间。脚本调用打包入口的 Tk 按钮、截获浏览器打开请求、模拟剪贴板、操作网页并用固定协议应答驱动工具调用。未测真实双击、系统剪贴板、全新电脑、真人耗时、求助次数或模型自主选择工具。

## P11.3 最终安装件与发布前结论

- 版本环境　2026-12-28，工程 `a58a852fd147143bf3961ad6887c0e943ec78eb8`，门户本地 `2f85ccab8e7725f88c0d488f6b862a99189b6656`。对工程提交执行 `git archive` 后在空目录离线构建，沿用 P8.3 的 Windows 工具，补测 Ubuntu 22.04。打包输入 SHA-256 为 `43e96d8ae5689ca2eaed03b77e02de6d415495a26fea2f879528b11472df701f`。ZIP 35,919,898 字节，SHA-256 为 `474d70cb1c5aeac19ec6cd481ed82c3b03d9c3fa2f8885f4f6dabf073698d532`。文档回填不修改打包输入。
- 复跑命令　按 P8.3 构建和验包，P10.2 的 Web 和 headless 都加 `--extended`，串行重跑两个 SDK、DSH 原生连接器、Codex、已安装入口及回退。按 P10.1 重跑 `scripts.v4_matrix`、`scripts.v4_browser`、`scripts/check_all.py`、`scripts/verify_shadow_archive.py` 和 DSH 会话套件。将同一导出构建的 wheel 离线安装后用 `python -I -X utf8 -B scripts/studio_browser.py -v` 运行，复测工作台与旧入口。规模和新手试验使用 P10.3、P10.4 同一件。登记前后分别运行 `python -X utf8 -B scripts/v4_tasks.py --strict`。
- 实测结果　核对两仓指南、1163 个包文件和许可证。记录回填后两仓相关文档共 175 个本地链接通过检查。改摘要、去文件、大小写重名、错版指南、更换来源摘要及损坏 MCP 程序的临时 ZIP 均被拒，原 ZIP 复核通过。已解压件错配拒绝后旧程序能重开，原实例逐文件摘要不变。DSH Web 和 headless 各跑六个聊天，换窗首查为 13.33 和 10.00 秒。原生连接器、SDK、Codex 临时线程、权限切换、停启、工作范围及第二人格通过。主线、平台补测和旧功能对照见下表。登记最后一项前严格检查返回 1，指向 P11.3。补齐证据后严格检查返回 0，38/38，原包复核通过。
- 未覆盖　结论限于本机单人格候选和合成资料，未见受测功能丢失。单人格读耗时仍高于原引擎，旧答卷错误仍在，自动化耗时不能代表真人。未在真实资料、真实模型、断电、多机或生产环境验收。未签名、未发布、未切换日常配置，未做真实资料迁移。生产运行保持 `NOT_RUN`，发布保持 `BLOCK`。

### 最终候选的复验范围

| 对象 | 实测结果 | 如何判断 |
|---|---|---|
| 主线 | 13 道检查通过。Windows 单元测试用时 280.312 秒，1885 项中 1880 通过、5 项平台跳过，Ubuntu 逐项补齐 5/5。 | 权限位、目录权限、原件与发布中断等平台项在支持的文件系统复测。 |
| 专项与界面 | V4 专项 Windows、Ubuntu 均通过 39/39。Ubuntu 的 SDK 补测过程见下。宽 1366 及 390 的界面均无错误。DSH 会话 68/68。 | 重新验证批准、拒绝、订正、停用、跨查、私有范围、撤回和合成升级回退。专项属于主线，不能叠加。 |
| 旧功能 | [F01–F45](V4_BASELINE.md) 两侧各 543 通过、3 个相同的平台跳过，已在 Ubuntu 补验。安装后工作台 183/183，用时 142.579 秒，另通过 21 组兼容检查。 | 旧导入和专用工作流保留兼容路径。F46 多机同步从未提供。新入口未给 AI 增加人工审批工具。 |
| 封存回归 | 固定 `823efd2b` 的 504 项中 Windows 491 通过、13 跳过。Windows 单独重现 8 项符号链接、4 项权限、1 项 ctime 跳过。对同摘要源码在 Ubuntu 临时目录以非特权用户补验 13/13。 | 用 `scripts.shadow_archive.snapshot` 验固定导出。在旧版 `test_cli`、`test_input_boundaries`、`test_mcp` 和 `test_status_matrix` 中选带 `skipTest` 或 `skipUnless` 的 13 个用例，分别用 `unittest -v` 执行。 |
| 台账 | 主线 1885 加封存 504，按模块、类和用例名扣除重合 16 项，合计 2373。 | 重合项为 `test_layer_guard` 8、`test_migration_gate` 5、`test_storage_contract` 3。不同平台的补测和重复回归不再加总。 |

### Ubuntu 的 MCP 补测

- 版本环境　从 `0977f28` 导出到空目录，仅验收记录与 `a58a852` 不同。Ubuntu 22.04、临时 Python 3.11.0rc1、MCP SDK 2.3.0，非特权用户，未使用模型或 GPU。
- 复跑命令　在该解释器自身的依赖目录安装项目声明的 MCP 可选依赖。先用 `python -I -c "from mcp.server.lowlevel import Server"` 确认隔离启动可导入，再运行 `python -X utf8 -B -m unittest discover -s tests -p 'test_v4*.py' -v`。对照组只把 SDK 放在 `PYTHONPATH`，用有无 `-I` 的解释器分别检查 `importlib.util.find_spec("mcp")`。
- 实测结果　最初未装 SDK，38 项通过、1 项跳过。只放到 `PYTHONPATH` 时，父进程能找到 SDK，隔离子进程找不到，`test_v4_mcp.MCPTests.test_wire` 报连接关闭。改用临时解释器自己的依赖目录后，两次完整复跑均为 39/39，分别用时 17.275 和 16.550 秒。另跑 5 项平台补测均通过。保持原来的隔离参数，未修改工程代码。
- 未覆盖　这里是标准流协议和配置等价性补测，未在 Ubuntu 运行 Windows 安装件。临时解释器记录有依赖的取消参数弃用提醒和合成测试目录的明文权限提示。

### 发布前复核与版本冲突

**2026-12-28，公开发包仍为 `BLOCK`。** 隔离试用的范围是独立 Windows 包和分开的测试环境。两份 Python wheel 不能用同一个版本号交付。门户指南见[草稿 PR #1176](https://github.com/FuRongJun-1999/dsh-memory/pull/1176) 的 `bd1ded91`。未执行版本变更、发布、日常切换或真实资料迁移。

- 正式版来自[门户 1.0.9](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.9)，工程提交 `b415e94`。试用件的代码来自 `a58a852`，复核基线为 `b7f7393`。两份 wheel 同名 `lingshu_memory-1.0.9-py3-none-any.whl`，SHA-256 分别以 `a5b50f42` 和 `c2ba5f2a` 开头。两个启动页分别标注「本机版」与「单人格试用版」。
- 在两个全新 Windows 虚拟环境用 Python 3.12.10、pip 25.0.1，按相反顺序依次执行 `python -I -m pip install --no-index --no-deps <wheel>`。第二次均返回 0，报告同版已安装。`python -I -B -m lingshu --version` 两边均显示 1.0.9。用 `importlib.metadata.distribution("lingshu-memory").entry_points` 和 `importlib.util.find_spec("lingshu.persona_mcp")` 核对，原来没有的 `lingshu-mcp` 仍缺失，反向安装也未退回。
- 两个独立环境分别装对应 wheel 和 MCP 2.4.1，两侧均按图解完成日记写入、重开、改期、核对两版原文和旧只读 MCP 实连，试用版另通过 `test_v4_mcp.MCPTests.test_wire`。门户正式版 npm 在隔离 DSH 0.2.2-rc.5 和 0.3.0-rc.5 均通过自检，保持禁用。试用版走标准 MCP。
- 公开交付前需选定独立版本，统一包元数据、程序标识、依赖和下载说明，重建后验收全新安装、从正式版升级和退回。保持原环境和完整备份，保留发布确认。
- 再用 1.0.9 的原始 40 个对照模块核对正式版和本候选，各 540 项通过、3 项平台跳过，在 Ubuntu 补过。工程起点 `fe10db8` 的用例数见上表。原工作台浏览器 183 项通过。正式版合成副本升级后，旧程序能打开 `return/previous` 并读回可兼容变更。私有和待批内容在 `return/complete` 保留。
- 沿用 `scripts.v4_scale` 的数据和查询，另加入正式版 wheel 引擎，逐档串行，五次热查取中位数。一万条正式版 / 单人格为 10.97 / 19.70 毫秒，十万条为 16.76 / 36.05 毫秒，十万条首查为 8.30 / 9.27 秒。十万条超出旧版默认容量，旧引擎对照显式指定 64 MiB。DSH 原文、隔离和损坏拒绝通过。保留耗时差异，不把引擎读数解释为用户对话耗时。
- 新开两个空白 DSH 网页环境，按试用包读书会示例从解压到换窗查回原文为 13.28 和 12.89 秒。需填写四个通用 MCP 栏位。提前停留在审批页时，新申请到达后 1.5 秒仍未显示，重新选择「待我批准」即可看到。使用固定协议应答和模拟剪贴板，无真人计时或模型推理。

## 零手填接入复验

- 基线　工程 `54163dc`、门户 `4dfb4d34`，两仓干净且与草稿一致。复核原日志和录制的交互，DSH 需填四栏，工作台和 DSH 共 17 次点击，Codex 用脚本预写配置。两者均未通过新标准。
- 判据　仅在隔离的空白用户目录操作，选择助手后自动完成接入和校验。用户不打开终端、编辑文件、编写路径、复制或粘贴。重开应用或宿主要求的授权点击与手工填写分开统计。既有服务、冲突、重复、切换人格、失效和断开均实测。真实 DSH 与 Codex 调用标准七工具，读写策略不变。仅做确定性协议驱动，不调用模型或 GPU。
- 首轮失败　新增的 `test_v4_setup` 先因缺少工作台操作而拒绝。首次接通后 Windows 拒绝对已存在的卷根重复建目录，改为先逐级核对、仅在缺失时创建。两端重试通过。
- 实现　`217f7a4` 增加首页选择、两端设置和隔离联验。`ba58ca2` 修复 Codex 改写行内表、插入其他服务、移动尾注和换行转换后的误报，补上真实客户端主动删除再接入、两端接力与断开。试用包只含后一提交的干净导出。
- 失败与修复　初版页面的旧脚本等待剪贴板时触发 CSP 限制，改等可见控件。初版 Codex 完成读写后，后台 Git 进程占用临时目录。将验收进程的 Git 限为本地协议并等待其子进程结束。调整已设置提示时曾导致脚本异常，修正作用域，双视口与打包页重跑通过。未降低工作台的安全策略。
- 路径与保护　工作台根据当前用户主目录或助手已有的主目录设置，分别定位 DSH 用户级补丁和 Codex 用户级 TOML。只写点选的一端，不改项目、连接器私有表单、权限或现有启动命令。使用与通用格式相同的本机程序和实例参数。状态只返回结果与当次确认标记，模型不能修改接入。其他平台的通用配置收在高级选项。

## P8.2 首页一键接入与保留原设置

- 版本环境　Windows、Python 3.12.10、MCP 2.3.0、PyYAML 6.0.3、Playwright 1.64.1、Codex CLI 0.177.4。两个临时人格与分别隔离的助手目录，程序对应 `ba58ca2`。
- 复跑命令　`python -X utf8 -B -m unittest discover -s tests -p "test_v4_setup.py" -v`、`python -m scripts.v4_browser`、`python -m scripts.v4_codex Codex程序 --bundle 解压目录 --edits`。
- 实测结果　9 组设置用例通过。首页 1366 和 390 像素，无可编辑设置字段。两端点击、仅所选端落盘、重复、切换确认与取消、撤销、权限保持、其他格式均通过。覆盖已有同名、受管段被改、原设置后加条目、目录与硬链接、写入前变化和占用。真实 Codex 在 6 种设置上增加和移除另一服务、主动移除灵枢后重新接入、再断开均通过。原有其他设置保留。
- 未覆盖　不接管第三方同名项、无法识别的文件或不安全路径。助手正在运行时可能需要退出重开。已设置表示核对过落盘结果，是否加载另由真实客户端验收。未自动重启任何日常应用。

## P8.3 零手填 Windows 试用包

- 版本环境　Windows x64、Python 3.12.10、PyInstaller 6.22.3、MCP 2.3.0、PyYAML 6.0.3。`ba58ca2` 源码清单 `54b99973b77c051e0cd3c5f712efd33657422e6cb67c94786b7be9ed9882ff67`，试用 ZIP SHA-256 `c287c67652cc68c41e5a303a735d1234176e1ac8ea14f53a905e468ba0d7b369`。
- 复跑命令　干净导出并在独立构建环境安装项目的 mcp 可选依赖组及 PyInstaller。依次用 `python -m scripts.v4_windows 新目录`、`python -m scripts.v4_bundle_check 包.zip`、`python -m scripts.v4_installed 解压目录`、`python -m scripts.v4_recovery 解压目录 --previous 上一个试用包目录`。另按下文 P10.2、P10.4 运行宿主。
- 实测结果　归档 1,164 件、离线说明、许可证和源码清单核对通过。打包程序在隔离主目录真实启动，工作台点选后 DSH 网页、命令行与 Codex 均识别 7 个工具。原通用复制入口、UTF-8 路径、批准、断线重连、暂停恢复与独立人格仍有效。错版结构、错配说明及资源损坏被拒绝，实例未改，旧程序可重新打开。两次网页首条均在 5 分钟内。
- 未覆盖　测试主机已有开发工具，子进程隔离用户目录和 PATH。已安装助手和浏览器，使用自动化点选，未测全新物理机、真人、签名或正式发行。

## P10.1 零手填改造后的原功能对照

- 版本环境　同版程序与 wheel。工程起点 `fe10db8` 和已发布 1.0.9 对应源码 `b415e94`。Windows Python 3.12.10、Ubuntu 22.04 非特权 Python 3.11，另以两个独立环境安装 MCP 2.4.1。
- 复跑命令　`python -X utf8 -B scripts/check_all.py`、`python -I -X utf8 -B scripts/verify_shadow_archive.py`、`python -m scripts.v4_matrix --baseline 旧源码`、`python -m unittest discover -s tests -p "test_v4*.py"`、`node --test --test-concurrency=1 tests/dsh_session.test.mjs`。用正式版原始用例对照时，将正式版的 `test_chat_recall` 只放在临时对照目录。用 CI 的安装版专项及 `python -I -X utf8 -B scripts/studio_browser.py -v` 复测界面。
- 实测结果　Windows 完整 13 道检查通过，主线 1,894 项中 1,889 通过、5 跳过，封存 504 项中 491 通过、13 跳过。Ubuntu 逐一补过 5 和 13 项，V4 专项两侧各 48 通过。DSH 会话 68 项、安装版浏览器 183 项和 21 组安装后专项通过。F01–F45 对应 40 个模块，工程起点与候选各 543 通过，正式版与候选各 540 通过。每侧 3 个平台跳过另在 Ubuntu 补过，名称与结果逐一相同。独立安装 MCP 2.4.1 的试用件也通过 9 组接入用例和标准流联验。
- 未覆盖　F46 原本无交付。不同基线和专项有交叉，不合并计数。P10.3 的旧读数与局限仍保留，未将历史规模测试当成此次测量。未测真实资料接管或生产环境。

第一次全量复验因新增测试文件缺收录而失败。实跑隔离验收后与旧报告逐值比较，原有 278 个来源、22 项检查和 3 个演示均相同，唯一新增来源为 `tests/test_v4_setup.py`。`a9f791f` 留存上一份锁、增记一行摘要。没有改动断言、验收器、原始对照或裁定。先单跑原验收 6 项，再重跑完整检查。

第二次全量复验中，[阶段台账](STAGE_LEDGER.md)比当时的候选落后 7 次提交，超过 6 次上限。台账单项及 4 个关联用例都因此失败。仅追加 `stage-0.2-v262`，沿用 `I0` 和 `NOT_RUN/BLOCK`。台账检查和专项 46 项通过后重跑全量，未调整判据。

`c1c1b4e` 的[首次远端检查](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52209614426)在创建任务前中断。新增依赖命令中 `--only-binary=:all:` 的末尾冒号被 YAML 当作字段边界。本机复现第 32 行解析失败后改用多行命令。重新解析并逐项核对参数，除安装依赖这一步外，触发条件、权限、任务矩阵和原有步骤与 `54163dc` 相同。实际远端结果以草稿最新提交的检查为准。

## P10.2 两个助手共用同一服务

- 版本环境　P8.3 同包。DSH 0.3.0-rc.5 网页与 headless、Node 24.22.3、Codex CLI 0.177.4 应用服务、DSH 原生客户端、JS SDK、Python MCP 2.3.0。
- 复跑命令　`python -m scripts.v4_dsh Node路径 DSH安装目录 包.zip --web --extended --codex Codex程序`、去掉 `--web --codex Codex程序` 再跑命令行。用 `python -m scripts.v4_codex Codex程序 --bundle 解压目录 --fresh` 和将 `--fresh` 改成 `--edits` 的版本各跑一次，再跑 `python -m scripts.v4_client Node路径 DSH安装目录 解压目录`。
- 实测结果　DSH 网页与 headless 先各完成 6 个聊天，含待批隐藏、批准、换窗、按工作隔离、跨工作查证、会话私有、开关恢复、不追批及拒绝。关闭网页宿主后，点选 Codex 访问同一实例，能读回 DSH 的随机约定，不能读取会话通行凭证。单独断开 Codex 后 DSH 设置逐字节未变。两者都断开后各自的新建文件撤销。空白 Codex、预装第二人格的 Codex 各自验证双线程和权限。原生及 JS 客户端各通过批准、直接保存、撤权和独立人格。另在同一 DSH 原生客户端装入两个不同人格的服务，各有 7 个工具。同题同工作下各自保留权限、待批与记忆，互换会话凭据被拒绝，单独断开再接入不影响另一个。
- 原有助手　另用系统临时主目录，取消 `DSH_HOME`，先由 DSH 自带路径模块确认目标在临时主目录内，再启动 headless。依次执行先开助手、点击后重开、再开、断开后重开、重连、再断开。0.3.0-rc.5 的 6 次启动中，灵枢工具数为 0、7、7、0、7、0。接通时均实际读回人类批准。再以另一个独立的合成服务作为原有设置，分别用块式和行内 YAML、中文注释和 CRLF，各复跑 6 次。原有服务的 7 个工具始终可见，断开后原文件逐字节一致。
- 七项实调　复跑脚本 `4589c8a` 在相同安装件上增加第 7 个聊天。两个 DSH 版本的 headless、0.3.0-rc.5 的网页和 Codex 两种起始配置都实际调用全部 7 个工具。先取会话、读当前权限，再登记「一号柜台」，按真实返回的编号订正为「二号柜台」，查回新版，按新版提炼经验，撤回后再查为空。最后恢复人类批准。
- 未覆盖　DSH 网页仅对 0.3.0-rc.5 实测，使用固定协议应答。Codex 通过真实应用服务发现与调用工具，未使用账号、桌面聊天轮次或模型。未改现有登录、项目配置和真实资料。

另测 DSH 0.2.2-rc.5 的 headless。初版试用件一次首次聊天超时 90 秒。空白对照、装入后列出全部 7 个工具、加诊断复跑和不改原脚本再跑均通过。最终包通过 6 个聊天，首条 11.20 秒。加第 7 个聊天后重跑仍通过，首条 11.36 秒。超时根因未确认，不据此推断任何机器都会稳定达到该速度。

## P10.4 新手路径的自动化边界

- 版本环境　同一份 P8.3 ZIP，两次分别新建临时 Windows 主目录、灵枢实例和 DSH 网页环境。Playwright 禁用剪贴板与 GPU，Node 测试应答只走本轮回环端口。
- 复跑命令　首轮 `python -m scripts.v4_dsh Node路径 DSH安装目录 包.zip --web --extended`，第二轮同命令加 `--codex Codex程序`。每轮从解压计时，完成第二个新聊天核对即停止首条计时，后续另算。
- 实测结果　开始使用后，首页点选助手是唯一接入动作。工作台监听 click、input、change、copy 和 paste，收到恰好一次点击和零次输入、改变、复制、粘贴。未进入 DSH 连接器表单，未通过脚本给首个服务预写配置。DSH 首条准确查回分别为 9.86 和 10.39 秒，headless 9.88 秒。Codex 无设置文件起步同样一次点击、零手填、7 个工具可用。随后按 `4589c8a` 扩展脚本重跑两套独立网页环境，首条 10.23 和 9.69 秒，命令行 9.97 秒。
- 未覆盖　前轮 17 次点击和 4 次填表是旧工作台及 DSH 连接器的接入操作。新的一次点击只计算连接指定助手，不含解压、启动、输入正常聊天内容、用户批准及已运行助手的重开。固定脚本不代表真人操作速度、求助次数或模型自主理解能力。

## P11.1 试用指南与实际点击

- 版本环境　工程 `ba58ca2` 的 Windows 包及[门户 `396d4e2b`](https://github.com/FuRongJun-1999/dsh-memory/blob/396d4e2ba8b413e33049362cb62b1afa1a020bf3/V4_TRIAL.md)，空白 DSH 0.3.0-rc.5 Web。
- 复跑命令　提取中文试用指南的前两条示例聊天，按原话重放，核对离线文件和两个仓库的文字一致。参照 `python -m scripts.v4_dsh Node路径 DSH安装目录 包.zip --web --extended` 的隔离办法。再按 `python -m scripts.v4_browser` 复核工作台入口。
- 实测结果　程序实际生成的 1366 像素空白首页与门户图片逐字节相同。工作台接入、同意与找回全程只记录到「连接 DSH」「待我批准」「批准」3 次点击。新聊天查回「雨天见面时在一楼大厅等」，从解压到核对原文 7.86 秒。两端连接都没有设置输入，默认仍由人批准。两条旧版只读配置样例及 Codex 格式在两个独立 wheel 环境都查回正确修订版，能过滤旧值。
- 未覆盖　中文示例按固定协议运行。英文指南核对了按钮、含义和链接，未测英语真人。工作台点击数不含启动窗口和助手聊天操作。停留在已打开的审批页时仍可能需要刷新。

## P11.2 故障、回退及旧版指引

- 版本环境　同包合成旧设置，程序切换用两个实际解压目录。门户中英文首次使用、MCP、安装、旧版回退及工程中容易进入的旧接入页。
- 复跑命令　`python -m scripts.v4_recovery 解压目录 --previous 上一试用目录`、`python -m scripts.v4_codex Codex程序 --bundle 解压目录 --edits`，按首次使用指南在 390 像素的工作台中复核受占用、同名和移动前后的状态，逐页解析链接及标题锚点。
- 实测结果　遇同名设置不覆盖、不显示原文。外部占用释放后可点重新检查再接入。用前一程序生成同一临时实例的连接，移动场景下取消更新两端字节均不变，确认后指向当前程序，断开后恢复原有 YAML 与 TOML。启动器取消新建无写入，确认新建后分别打开两个实例，权限独立。1.0.9 的合成资料在提示中取消和按旧方式打开均未改动原件，旧日记可读。原工作台教程的日记改期、重开、两版原文与出处通过。门户 15 份 Markdown 的 GitHub 渲染通过，100 个标题链接无缺失。四个旧接入页已前置试用入口。
- 未覆盖　旧库只用合成副本。启动器由脚本调用实际按钮，浏览器拉起及系统对话框由测试替代。测得 200% 缩放的窗口请求为 1026 × 781，未核对不同物理屏幕的可用高度。不读取持有人配置或真实资料。对同名第三方服务、损坏文件或未支持的自定义路径，连接不会自动改写或删除已有内容。

## P11.3 零手填试用结论与发布边界

- 版本环境　程序取自 `ba58ca2`，验收脚本为 `4589c8a`，门户为 `396d4e2b`。同一份 Windows ZIP 见本轮 [P8.3](#p83-零手填-windows-试用包)。本轮试用 wheel 的 SHA-256 为 `928029d40bc3884a38e2fb57935b6fe9297a2d210abb5242895c2b621c2ccfad`。
- 复跑命令　在最新源码运行 `python -m scripts.v4_bundle_check 包.zip`、`python -X utf8 -B scripts/check_all.py`、`python -X utf8 -B scripts/v4_tasks.py --strict`。按[双向试装步骤](#发布前复核与版本冲突)，用两套全新虚拟环境交换正式版和本轮试用 wheel 的安装顺序，每次核对实际加载的程序。
- 实测结果　补登记来源、补充验收脚本后再对同一 ZIP 验证，1,164 件与程序、资源、离线说明均相符。P8.2、P8.3、P10.1、P10.2、P10.4、P11.1、P11.2 已逐项复验。所测旧功能与两份基线的结果一致，DSH 和 Codex 均无手填步骤。公开发包仍为 **BLOCK**，两份包都叫 1.0.9，两种顺序下后装的一方都被跳过，退出码仍为 0。
- 未覆盖　仅供已安装相应助手的 Windows 用户在本机用合成资料试用。正式发包前需另定版本、重建并复验全新安装、升级和回退。未签名，未经真人或真实推理检验。未合并、发布、更改日常接入或迁移真实资料。

## 版本与升级复验

- 起点　工程 `de0ac91`、门户 `396d4e2b` 与对应草稿一致。重验前轮 314 份本地证据。已发 1.0.9 的程序不含单人格 MCP，前轮试用程序错误沿用 1.0.9。历史读数仅供比较。
- 目标　用已发 1.0.9 和 1.0.10 本机候选分别新装、升级、回退。核对安装器实际选择的程序、入口、数据与 DSH 工具。覆盖早期同版试用件。首次不手填，旧个人资料只点选一次，授权和冲突必须保留。不将旧受管账户自动放宽为共同记忆。
- 边界　空白用户目录、合成资料、实际 DSH 和固定协议应答。无模型或 GPU。生产运行、合并、发布和日常迁入不在本次授权内。

## P8.1 P8.2 P8.3 1.0.10 全新安装与版本核对

- 版本环境　程序 `3ae5444`，配套复验 `9149137`。Windows x64，Python 3.12.10，MCP 2.3.0，PyYAML 6.0.3。Node 24.22.3，DSH 0.3.0-rc.5，Codex 0.177.4。使用[本机构建说明](TRIAL_BUILD.md)中的环境。下文用 `ZIP` 表示候选压缩包，`DIR` 表示完整解压后的版本目录，`NODE`、`DSH`、`CODEX` 分别是可执行文件、宿主根目录、可执行文件。
- 复跑命令　维护者运行 `python -X utf8 -B -m scripts.v4_bundle_check ZIP`、`python -X utf8 -B -m scripts.v4_installed DIR`、`python -X utf8 -B -m scripts.v4_dsh NODE DSH ZIP --web --extended --codex CODEX` 及 `python -X utf8 -B -m scripts.v4_recovery DIR --previous 早期单人格目录`。运行 `python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py" -v`。`trial_release.check_versions` 逐一错配运行时、DSH、随包 wheel 和指南。`windows_trial.compatible` 另以同格式旧版本、缺失或损坏文件为反例。
- 实测结果　1,164 文件与源码、离线指南相符。桌面、控制台的文件和产品版本、CLI 及协议握手均为 1.0.10。首次断言误用了 SDK 的 `serverInfo`，改用 `server_info` 后实连通过。`Launcher.menu/choose` 默认创建及重开、独立人格、新建后打开、练习、旧工作台的取消和确认均通过。两助手接入各点一次，无配置输入，重复操作、占用、冲突保护、确认更新和断开还原均通过。版本错误、错配指南及资源损坏时两个程序都拒绝启动，原实例未变，旧版重开成功。首次找回见 P10.4。
- 未覆盖　本机已有助手，包内自带运行环境。自动化工具另备，未在没有开发环境的实体新机上计时。试用包未签名，不为有冲突的第三方设置强行覆盖。

## P9.1 P9.2 P9.3 正式版个人记忆升级与回退

- 版本环境　正式版 1.0.9 的发布 wheel 在独立环境写入合成原件，原 Windows 便携程序另跑自检。使用 P8 的 1.0.10 解压包与 DSH 网页。旧程序及助手分别在切换前退出。
- 复跑命令　除 P8 的 `test_v4_upgrade`、`test_v4_transition`、`test_v4_release` 外，用 `python -X utf8 -B -m scripts.v4_upgrade_dsh NODE DSH DIR 旧版独立解释器`。脚本 `legacy` 调用已装的正式版，`run/exercise` 走同包 `windows_trial.isolated_upgrade` 和真实 DSH。检查 `quick_upgrade` 的定位与备份、`transition.prepare/activate/rollback`、`assistant.setup/retire` 及 `Launcher.personal_upgrade/return_personal`，并制造旧写入、路径变化、回执损坏、锁占用、快照异常、分叉及各次落盘中断。
- 实测结果　四轮均通过，最后一轮还直接记录了旧解释器的写入和读回结果。每轮只模拟一次选旧资料夹，取消切换、继续升级、重开、取消回退、确认并重开旧版均成功。DSH 查到旧约定，新写入默认待批，批准后换窗可见。旧版读回原文和 1 条可表达的公共增量。完整副本另保留 2 条工作及会话专属写入和 1 条待批，范围不变。旧原件及自动备份摘要不变，冻结实例拒绝重开。重启 DSH 后灵枢工具从 7 项变为 0。再次升级另建位置，无需重选。另一人格的连接不变，异常时暂停。受管、共用、归属、重复、待审、原版撤回及限制回归通过。
- 未覆盖　一条可回放增量由测试器通过公共写接口生成，其余新增来自真实 DSH 工具。文件选择和授权对话框为自动响应。退回恢复的是兼容资料，保留 1.0.10 程序与完整副本。正式版没有新版接入按钮。多人、受管和共库仍须持有人核对归属，未迁入真实资料。

## P10.1 1.0.10 原功能对照与完整门禁

- 版本环境　工程 `9149137`，安装件来自 `3ae5444`，打包输入相同。改造前基线 `fe10db8`，正式 1.0.9 源码 `b415e94`，封存 `823efd2`。Windows、Ubuntu 22.04 非特权环境分别跑可用的平台用例。
- 复跑命令　运行 `python -X utf8 -B scripts/check_all.py`、`python -X utf8 -B -m scripts.v4_matrix --baseline 基线目录` 及 `python -I -X utf8 -B scripts/verify_shadow_archive.py`。`v4_matrix.compare/collect` 覆盖 F01–F45，比较实际用例标识和跳过清单。正式版对照只在临时快照中沿用原版的 `test_chat_recall`。安装后以 `python -I -X utf8 -B scripts/studio_browser.py` 核对工作台，并执行 `node --test --test-concurrency=1 tests/dsh_session.test.mjs`。
- 实测结果　13 道检查通过。主线 1,901 项，Windows 1,896 通过、5 跳过。封存 504 项，491 通过、13 跳过。两组跳过项在 Ubuntu 补过。两套 40 模块对照与基线完全一致，每侧分别为 543 和 540 通过，3 项平台差异另验。Windows 和 Ubuntu 各 55 项 V4 专项通过。安装后工作台 183 项、DSH 会话 68 项通过。首次验收清单报 `ACCEPTANCE_DRIFT`，逐项核实 279 个原来源、22 项判据及 3 组演示未变，只增 `test_v4_release.py` 摘要并留存旧清单。阶段台账 46 项与验收快照 6 项均通过。
- 未覆盖　F46 基线未提供。平台跳过单列。安装后浏览器测量器首次未找到 Playwright，补入已有工具路径后仍从独立安装目录加载产品。沿用 [P10.3 的性能边界](#p103-读数)，本轮未重新施加规模负载或评测推理质量。

## P10.2 P10.4 双客户端和全新 DSH 自动化

- 版本环境　同一 Windows 压缩包，DSH 0.3.0-rc.5 和 0.2.2-rc.5，Codex 0.177.4，MCP Python SDK 2.3.0、2.4.1 及 JS SDK。每次新建空白用户目录、首个工作区和独立实例，禁用剪贴板与 GPU。
- 复跑命令　在 P8 的网页命令之外，用 `python -X utf8 -B -m scripts.v4_dsh NODE DSH ZIP --extended` 分别跑两个版本。再用 `python -X utf8 -B -m scripts.v4_codex CODEX --bundle DIR --edits` 和 `python -X utf8 -B -m scripts.v4_client NODE DSH DIR`。`v4_dsh.LocalReply/drive`、`v4_qa.click_assistant` 核对输入事件、真实工具清单和随机值，断开时复核工具消失。已有其他服务时另对照两种 YAML 写法与空白设置。
- 实测结果　三套全新网页环境从解压到批准后换窗找回分别为 10.22、10.33、10.39 秒。两代 headless 分别为 10.16 和 12.84 秒，均在五分钟内。DSH、Codex 各一次接入点击，配置输入、手工命令和复制均为零。两端各实调 7 个工具，订正、提炼、撤回、跨工作、切换权限和单独断开均通过。Codex 找回 DSH 已批准约定，未读到其私有记录。独立实例与其他客户端通过。DSH 三组 18 次重启保留原有服务并还原原配置，Codex 原生修改与重连 6 组通过。
- 未覆盖　测试脚本代替人点击、选择和发起消息。DSH 使用回环固定协议应答，Codex 通过标准客户端工具通道验收。未启动模型，不能据此推断真人学习时间、自然语言理解或线上服务质量。

## P11.1 P11.2 1.0.10 两仓指南与旧版入口

- 版本环境　工程 `docs/V4_TRIAL.md`、门户 `c69d3cbb` 的 `V4_TRIAL.md` 和 `V4_TRIAL.en.md`，含真实首页图。已发布 1.0.9 的五份文件和 npm 归档独立校验。
- 复跑命令　运行 `python -X utf8 -B scripts/public_guard.py` 和 `python -X utf8 -B scripts/workspace_index.py`。逐字比对两仓指南共同正文，将去除强调和行内代码标记的正文与 `先读我.txt` 比对。用原教程两句话走 DSH 网页，核对中文、英文的版本、按钮名称、断开和故障恢复。逐项检查两仓 Markdown 的相对路径、锚点、固定版本源码及历史发布附件引用。
- 实测结果　试记流程 9.81 秒。工作台只发生「连接 DSH」「待我批准」「批准」三次点击，截图与门户逐字节相同。安装、MCP、首条、升级和首页均区分 1.0.10 试用、同号旧试用和正式版。两仓 169 份文档本地检查通过。GitHub 实际渲染门户全部 15 份文档，114 个章节定位通过。正式版链接、校验值和命令块保留，未给未发布的候选编造下载链接。
- 未覆盖　只核对本次路径与既有正式版入口，第三方网页不作长期可用性保证。未测首次使用者独立完成率。

## P11.3 1.0.10 安装冲突与回退结论

- 版本环境　公开 1.0.9、同号单人格试用 `ba58ca2`、新版 `3ae5444`。选用独立的 1.0.10 本机候选号。两仓无对应标签，公开 npm 无 1.0.10。构建复核 `9149137` 未改变程序、界面、Windows 打包入口与离线指南。
- 复跑命令　按 [维护者构建说明](TRIAL_BUILD.md) 打包并验证清单。在三个全新虚拟环境内用 `python -I -m pip install --no-index --no-deps 路径` 依次测试正式版→新版→正式版、新版→正式版→新版、早期试用版→新版→正式版，不强制重装。每步检查元数据、两个 CLI、模块、专用入口及文件集合和字节。用 `scripts/stage_dsh_npm.py` 配套组包并在独立目录用 `npm pack --offline --ignore-scripts`、`npm install --offline --ignore-scripts` 依次安装旧、新、旧归档，逐次核对 `cli.mjs` 的版本、内置 wheel 及 DSH 隔离自检。复跑 P8、P9 和严格任务树。
- 实测结果　修复前两种安装顺序都出现同版跳过。修复后 9 次普通安装均为目标版本，无残留入口。npm 三次均核对成功，混用旧核心、伪装文件名和错误候选号均被拒绝。两套已安装的单人格程序共用一个合成主目录，DSH 与 Codex 点击更新、取消和恢复均通过，实际握手版本从 `1.0.9.dev-v4` 到 `1.0.10` 再退回，DSH 逐次查到 0、1、2 条批准记录。Windows 重建复核 1,164 文件清单、来源摘要及 wheel 内 309 项内容，安装冲突已解除。正式版升级和回退复验均通过，旧进程按要求分别返回写入和读回结果。
- 未覆盖　重建的 Windows 二进制摘要可变，不能混用校验值。历史同版旧包彼此覆盖问题仍存在，请选 1.0.10。公开正式版仍为 1.0.9。安装包未签名，生产运行 `NOT_RUN`，发布 `BLOCK`。本轮不合并、不打标签、不发布、不改真实资料和日常接入。

## P8.1 P8.3 P10.4 A1 启动复验

- 版本环境　2026-12-28，原候选 `6e9ee63d8cc9…` 的 A1 人工失败。工程 `a1761d7`、门户 `c69d3cbb` 为接手基线，`8029449` 重开四项，`0019e66` 和 `185c355` 修复并重建。新 1.0.10 的 ZIP SHA-256 为 `bff9e23029d9a0660d6b0ff431bb9762304ce6088a2577941ea832c6ca64d906`。Windows x64、Python 3.12.10、PyInstaller 6.22.3，独立测试主目录、模拟空白实例与全新 DSH 工作区。试用包未签名。
- 复跑命令　在干净构建目录运行 `python -X utf8 -B scripts/trial_release.py build OUT --windows --local-candidate 1.0.10`。以 `python -X utf8 -B -m scripts.v4_bundle_check ZIP` 核验包，解压后运行 `python -X utf8 -B -m scripts.v4_installed DIR`。在隔离测试账户的普通位置无参数打开「灵枢.exe」并点「开始使用」，检查工作台、关闭重开，再对已用同版源码预建的默认实例重复。若有现成低完整性测试位置，另用相同 ZIP 核对拒写和保留原件，切勿为此改系统权限。两代 DSH 分别运行 `python -X utf8 -B -m scripts.v4_dsh NODE DSH ZIP --web --extended`，当前版再加 `--codex CODEX`。逐项串行，固定回环协议应答。
- 实测结果　原包与故障位置的 1,165 个文件逐字节一致。在同机复现首次创建报文件夹或端口错误，源码预建后报占用。该位置的两个程序都继承了低完整性标签，实测进程等级 4096，普通位置为 8192。前者不能新建普通应用数据文件，也不能写入已存在的锁文件。后者的新建、重开和预建后打开均返回工作台 HTTP 200。[Windows 完整性控制](https://learn.microsoft.com/zh-cn/windows/win32/secauthz/mandatory-integrity-control)独立于账户的常规目录权限。新包在受限位置提示用原 ZIP 重新解压到桌面，不提权、不改标签、不删锁文件、不另建资料库。两个用例拒写前后测试文件内容和连接不变，从普通位置重开同一实例均成功。
- 未覆盖　桌面按钮由测试驱动触发，工作台页面由隔离回环接收器和禁用 GPU 的浏览器打开。未接管用户的资源管理器、默认浏览器、实际默认实例或日常助手。不能从自动化读数推断持有人实测结果、真人用时、模型质量或任意受管电脑都能写入。

| 对照 | 操作与读数 |
|---|---|
| 桌面与 MCP | `adapters.startup.storage_hint` 和 `_below_medium` 只在访问被拒后查询当前 Windows 令牌。`desktop._message` 和 `persona_mcp.main` 区分写入拒绝与真实等待超时。实际占锁、非锁运行时异常与端口错误分别覆盖。 |
| 打包自检 | `v4_installed.main` 以文件挡住测试应用目录，原包仍返回 0。中间包在低完整性下尝试临时目录超过 24 秒，弃用。`windows_trial.trial_home` 供 `first_use`、`smoke`、`isolated_studio`、`isolated_upgrade` 共用。指定目录只新建一次，清理前校验目录身份。新包两个自检拒写均返回 10，正常目录均通过。 |
| Windows 路径别名 | [较早提交的 Windows 检查](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52229935012/job/161515218280)中，临时目录使用 8.3 短名，自检解析为长名，测试按拼写比较而失败。在本机用真实短名复现。`test_trial_must_not_move_the_desktop_test_to_another_drive` 改用 `Path.samefile` 核对实际父目录，另测等价路径。短名下运行通过，故意改为另一可写目录时两种写法均被拒绝。10 项安装与升级测试通过，仅同步本次测试来源摘要。程序、指南与交付物未变。 |
| 无参数真实程序 | 新建和同版源码预建后打开分别接入独立的 DSH 0.3.0-rc.5 网页。点一次连接，待批查不到、批准后新聊天查回随机值，自动化分别 11.44 和 7.97 秒。预建组启动的是实际交付目录，另解压同包作对照。 |
| Windows 打开动作 | 在隔离用户环境下用 `ShellExecuteEx` 的 `open` 动作启动，无命令行参数。两次进程等级均为 8192。空白新建 9.50 秒，同版预建后重开 9.11 秒，均从启动测试到 DSH 批准后换聊天查回。没有操作用户的资源管理器窗口。 |
| 安装件联调 | DSH 0.3.0-rc.5、0.2.2-rc.5 网页从解压至换聊天找回分别 9.86、10.91 秒。两个宿主各点一次连接，配置输入、复制、手工命令均为零。DSH 与 Codex 各实调七项工具，复核默认人类批准、完全访问、撤权不追批、私有与跨工作边界、跨端查回及断开还原。 |
| 既有助手 | 已有另一项服务时，两种 YAML 写法共 12 次重启，原服务一直可用。取消更新连接未改设置，确认后两端均指向新位置，断开和升级回退后核对原设置逐字节恢复。 |
| 文档 | [门户 26e4ff7a](https://github.com/FuRongJun-1999/dsh-memory/blob/26e4ff7ab6df337bf05402f1cecc3f1cdb9b7691/V4_TRIAL.md#第一次使用)与工程中文版、包内说明一致，真实首页截图逐字节匹配。按指南发送读书会示例，工作台只点「连接 DSH」「待我批准」「批准」，新聊天查回「一楼大厅」，自动化 8.17 秒。 |

## P11.3 A1 等待本人验收

- 版本环境　同上候选，工程 `467b979` 与构建提交的产品输入一致。核验包内 1,164 项和清单本身。正式版 1.0.9、早期同号单人格包和新版在隔离环境交叉核对。保留[上一轮记录](#p113-1010-安装冲突与回退结论)，原包不得再用于本轮交付。
- 复跑命令　依次运行 `python -X utf8 -B -m scripts.v4_upgrade_dsh NODE DSH DIR OLD_PYTHON`、`python -X utf8 -B -m scripts.v4_recovery DIR --previous OLD_DIR`、`python -X utf8 -B scripts/check_all.py`、`python -X utf8 -B -m unittest discover -s tests -p "test_v4*.py" -v`。另在独立安装的 wheel 环境运行 `python -I -X utf8 -B scripts/studio_browser.py`。另跑 `node --test --test-concurrency=1 tests/dsh_session.test.mjs`，最后核对 `python -X utf8 -B scripts/v4_tasks.py --strict`。
- 实测结果　9 次普通 pip 安装、npm 兼容包旧新往返、早期单人格试用件与新版更新连接均通过。正式 1.0.9 升级时取消、续做、切换和确认回退均已实测。旧程序可重开，原件未变，回放 1 条兼容增量，完整副本保留 2 条专属和 1 条待批。重启 DSH 后灵枢工具从 7 个变为 0。版本、格式、指南或资源损坏均拒绝切换。13 道本机检查通过，Windows 主线 1,907 项中 1,902 通过、5 项平台跳过已在非特权 Ubuntu 补过。两平台各 61 项 V4 通过。独立安装后的工作台 183 项和 DSH 会话 68 项均通过。测试程序首次未找到 Playwright，补入现有工具路径后复测通过，产品仍从独立环境加载。验收清单只更新两个已修改测试文件的来源摘要，其他 278 个来源、22 项判据和 3 组演示未变。
- 未覆盖　原 A1 人工失败保留，新包 A1 至 D4 共 14 项等持有人亲自验收。任务树 37/38，严格检查应阻止完成。未重跑规模压测，未调用模型或 GPU，未导入真实资料。生产运行仍为 `NOT_RUN`，发布仍为 `BLOCK`。未得到持有人明确确认前，勿合并、打标签或发布。

## P8.2 独立 DSH 接入复验

- 版本环境　2026-12-28，Windows x64，1.0.10 本机候选。原包 `bff9e23029d9…` 在资源管理器启动的灵枢中没有继承启动器的 `DSH_HOME`，把连接写进了用户默认目录。DSH 0.2.2-rc.5 从自己的主目录启动。按该版本的加载顺序，网页组合与该主目录的全局补丁都生效，不能再往每个组合复制服务。
- 复跑命令　先在独立临时环境运行 `python -X utf8 -B -m unittest discover -s tests -p test_v4_setup.py -v`。在 Windows 实测机运行 `python -X utf8 -B -m scripts.v4_dsh NODE DSH ZIP --web --separate-home --repair --extended --codex CODEX`。大写占位依次为测试用 Node、含 node_modules 的 DSH 安装目录、候选 ZIP 和 Codex 可执行文件。脚本先让图形程序按默认目录接入，再初始化另一套 DSH，点修复并确认，重开网页。去掉 `--repair` 验证初次接入，去掉两个独立目录选项验证默认版。
- 实测结果　旧包同条件实测显示已设置，重开实际网页后灵枢工具为 0。新包在同一合成账户重开，取消修复时两处无变化，确认后只剩所选位置的一条受管连接。重启逐次查到 0 → 7 → 0 → 7 个工具，依次为旧包、修复、断开、重连。调用 `memory_status` 得到 `ask`。网页补丁未变，Codex 设置未创建。15 项接入测试通过，独立副本的 8 项故意改错均被断言拦住，恢复后 15 项再通过。
- 未覆盖　无法推断任意自定义启动脚本的目标。若图形程序有明确主目录，仍只使用该目录。没有时，只识别用户目录及 Windows 本机固定盘根下已初始化的 `dsh-home` 网页版，要求当前用户所有、网页组合标记有效、无链接重定向。没有可辨别的独立版时沿用默认目录。页面告知重开核验，未把落盘当作在线。未运行持有人的启动脚本、修改日常连接或读取真实记忆。

**验证方式和边界**　单查图形程序环境的优点是路径唯一，代价是无法识别启动器独有的设置。对照组已在隔离环境复现误接。新方案增加少量固定文件检查，两套安装并存时多一个选择，修复旧连接另需一次确认。不执行启动脚本，不检查进程环境和对话，不按修改时间猜，不给脚本或模型传路径写入的接口。

| 落点 | 预期和反例 | 运行表现 |
|---|---|---|
| `lingshu/adapters/dsh_home.py` 的 `_locations`、`_owned`、`web_homes`、`_discover` 和 `assistant._targets` | 有明确主目录时不探测。重定向的测试用户不读其他盘根。拒绝非本人目录、假标记、硬链接。 | 在临时记忆上用实际 EXE 无参数打开，只读识别到固定盘网页版和系统默认版。两套根补丁和网页补丁的摘要及修改时间前后相同。独立目录下的写入验证只在临时用户上完成。 |
| `assistant._stamp`、`_choices`、`setup`、`_apply` 和 `studio/persona.js` 的 `bindAssistants` | 展示名称，点击只接入所选助手。确认须绑定位置、目标程序、人格和内容。 | 两套相同内容的连接不能互用断开确认。过期、伪造或丢失目标不会改投默认版。既有同名冲突、换目录取消与重试、不同人格均有独立断言。 |
| `assistant._verified`、`_repair_info`、`_repair` 和 `retire` | 移除前验证原有段，双锁内重核两份快照。先接好目标再撤旧，原件和第三方服务保留。 | 默认位置被改或任一文件正忙就停止。模拟第二处写失败能还原新位置。回退后撤销本实例的受管段。两份文件先后更新，断电可能留下两条连接。 |
| `scripts.v4_dsh.drive`、`v4_dsh_web.web_page`、`v4_qa.click_assistant`、`v4_codex.connect`、`v4_upgrade_dsh.run` | 启动器独立于工作台，已有设置时正常确认。只用隔离资料夹、回环脚本应答和真实工具通道。 | 复跑区分默认版、独立版、误接后的修复和回退，使用 `web` 简写重开。没加载工具时中止，禁止预置 MCP 配置或读取日常凭据。 |

**反例复核**　以 `d78b6b6` 的一次性源码副本运行 `tests/test_v4_setup.py`。先确认 15 项全过。每次只变一个条件，用原测试确认出现目标断言失败，再还原。把过期按钮回落到默认位置、允许跨人格移动、忽略旧位置编辑、跳过撤旧失败后的还原、去除断开确认中的路径、放弃所有者检查、忽略明确指定的主目录、回退时只处理默认位置，8 次均如预期失败。还原后 15 项再通过。

## P8.3 独立启动器与安装件

- 版本环境　工程 `d78b6b67cfd97a9968113b3c942c0b8c7f39cdf2`，Windows x64，Python 3.12.10、PyInstaller 6.22.3。1.0.10 本机未签名包 `lingshu-1.0.10-windows-x64.zip` 的 SHA-256 为 `8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a`。用正式 1.0.9 和早期同号单人格预览版分别对照。
- 复跑命令　从干净检出运行 `python -I -X utf8 -B scripts/trial_release.py build DIST --windows --local-candidate 1.0.10`，核验该次输出的清单，再运行 `python -X utf8 -B -m scripts.v4_bundle_check ZIP`、`python -X utf8 -B -m scripts.v4_installed DIR`、`python -X utf8 -B -m scripts.v4_recovery DIR --previous OLD_DIR`。DIR 为独立完整解压目录。另对照普通 pip、离线 npm 安装旧版、新版再回到旧版。
- 实测结果　该次清单 `44e451c1db5a2b2e6574261324df951831898dfcd75ac1a68a3d27076aeb3334` 核对 4 个文件。ZIP 内 1,167 项及清单逐项核对，交付目录 1,168 个文件与 ZIP 逐字节一致，旧包 1,165 个文件也未变。图形程序和 MCP 均为 1.0.10，Python 和 npm 旧新往返一致，9 次普通 pip 安装无残存旧模块。旧 Python 与新兼容包错配被拦住。损坏资源、版本、格式及指南时拒绝切换，旧程序可重新打开。受限应用目录自检仍拒绝通过。
- 未覆盖　没有独立无开发工具实体机。按既定替代口径使用临时用户、精简路径、空白 DSH 和不依赖外部 Python 的实际 EXE。未替换用户已装程序。保留旧版回退路径，不覆盖正式版下载。

## P10.2 双端接入和原功能

- 版本环境　同一解压包，DSH Web 0.2.2-rc.5 与 0.3.0-rc.5，Node 24.18.0 与 24.22.3，真实 Codex 工具通道、标准 stdio 客户端和合成服务。凭据、对话、记忆与线上环境隔离。
- 复跑命令　运行 P8.2 的独立版和默认版联调，用 `python -X utf8 -B -m scripts.v4_upgrade_dsh NODE DSH DIR OLD_PYTHON --separate-home` 核对带资料的来回切换。OLD_PYTHON 为隔离安装正式 1.0.9 的解释器。另运行 `node --test --test-concurrency=1 tests/dsh_session.test.mjs`。
- 实测结果　两代 DSH 与 Codex 均实际调用七项工具。跨窗、显式跨工作、私有隔离、撤权、拒绝、订正、提炼、撤回、另一个人格拒收外部凭据均通过。原有另一项服务的两种设置下共 12 次重开，原服务每次可用，断开灵枢后均恢复原字节。DSH 会话 68 项通过，标准客户端通过暂停、恢复、禁用和重新启用。退回后独立网页版与无界面会话的灵枢工具均归零。
- 未覆盖　使用本机固定回环协议应答。没有让模型推理，不评价模型的自主选工具能力，不使用真实账号、资料或生产服务。

## P10.4 首次使用与独立桌面

- 版本环境　实际 1.0.10 GUI，Windows 的 open 动作，无参数。工作台环境移除 `DSH_HOME`。DSH 从独立的临时主目录初始化，退出后再连接，重开时从该目录读设置。计时包括解压和第一次启动网页。
- 复跑命令　测试人员用 `python -X utf8 -B -m scripts.v4_dsh NODE DSH ZIP --web --separate-home --extended` 走全新环境。另以 Windows Shell 打开解压件，定向触发启动按钮，回环页面用禁用剪贴板及 GPU 的浏览器。比较重开预建空白实例和全新实例。用户自己只需按[四步指南](V4_TRIAL.md#第一次使用)点击。
- 实测结果　全新独立网页版和预建空实例重开，直至批准后换窗查回随机值分别 16.80 秒、15.25 秒。独立 DSH 0.2.2 与 0.3.0 在跨助手组分别 15.59 秒、18.34 秒。均为一次点击连接、零设置输入、零复制和零手工命令。误接对照另有明确确认，完整复测 15.94 秒查回，取消时未修改两侧文件。
- 未覆盖　以上仅为自动化耗时。没有真人首次使用的计时结果。自动化打开程序与持有人在自己的环境中双击需分别登记。

## P11.1 试用指南与工具反馈

- 版本环境　工程 [候选指南](V4_TRIAL.md)、[门户中文](https://github.com/FuRongJun-1999/dsh-memory/blob/c1024f3533921fc1c8cab6b5bf9642f3449c4bff/V4_TRIAL.md) 和 [英文指南](https://github.com/FuRongJun-1999/dsh-memory/blob/c1024f3533921fc1c8cab6b5bf9642f3449c4bff/V4_TRIAL.en.md)，以及本次 1.0.10 试用包。
- 复跑命令　对照 ZIP 内的先读我和两仓正文，在空白环境按四步教程原话跑「读书会」。用 P8.2 的命令覆盖独立版和默认版，检查首页按钮、修复确认、重启提示、权限切换及新聊天工具回执。
- 实测结果　中文指南共同部分逐字一致，去除 Markdown 标记后与包内先读我一致。解压后实拍的默认首页与门户图片逐字节相同。沿用指南例句，工作台只点「连接 DSH」「待我批准」「批准」，新聊天查回「一楼大厅」，自动化 10.11 秒。独立版有带名称的按钮，已设置只表示连接已保存。无工具时指南要求停下反馈启动方式。
- 未覆盖　截图对应默认环境。独立版按钮的文字随识别结果改变。本轮人工清单独立存放，不向公共仓库提交用户路径或真实测试环境。

## P11.2 兼容性、升级回退与链接

- 版本环境　同一组工程、门户和安装件。正式下载仍为 1.0.9，门户保留个人版、受管、历史导入及自动日记的原入口。
- 复跑命令　按 P10.2 的升级脚本依次核对默认目录和两代独立网页版。对照两仓 Markdown 路径、锚点、固定 Git 版本和正式包校验值，核对门户原命令与下载链接。独立安装后执行 `python -I -X utf8 -B scripts/studio_browser.py -v`，需要测试用 Playwright。
- 实测结果　旧版创建样本、选一次旧资料夹、核对备份、取消与继续、切换、重启、取消回退和确认回退均成功。旧版可重开原件及兼容副本。自动化特意写了 1 条兼容增量、2 条新版专属和 1 条待批，回退统计为 1、2、1。手工清单 D3 只要求 1 条新版专属和 1 条待批，预期为 0、1、1。两种样本不能混算。已安装版工作台 183 项通过，门户对应页面的下载、旧版校验值和命令保留，两仓相对链接及固定引用检查无误。
- 未覆盖　未请求发布 1.0.10。链接核查不代表所有外部服务实时可用。未导入用户已有资料，未代替本人确认升级。

## P11.3 接入修复后等待本人验收

- 版本环境　旧包人工 A1 第 1–7 步通过，第 8 步未通过。新包从 A1 重来，A2–D4 未测。当前构建只用于隔离验收。
- 复跑命令　先核对 P8.3 的 ZIP 摘要。本人按[试用指南](V4_TRIAL.md)从资源管理器双击，点「开始使用」，确认默认「人类批准」。有旧连接时选平时用的网页版，点「修复 DSH 连接」并确认。按原启动方式彻底重开 DSH，检查新会话的工具和只读权限回执。工程复跑 `python -X utf8 -B scripts/check_all.py` 以及 `python -X utf8 -B scripts/v4_tasks.py --strict`。
- 实测结果　工程 `74e2351` 与构建提交的产品输入一致。13 道本机检查通过。Windows 主线共 1,913 项，1,908 项通过，5 项平台跳过均已在非特权 Ubuntu 补测通过。两平台各 67 项 V4 通过。验收报告只有接入测试文件的摘要变化，保留其他 279 个来源、22 项判据和 3 项演示。人工清单默认 0/14，16 条短提示的复制、计时、存储与结果反馈在隔离浏览器验证。任务树 37/38，严格检查返回 1，首个且唯一未通过项为 P11.3。
- 未覆盖　持有人未亲自确认新包。若第 8 步看不到七项工具或无法实际查询到人类批准，停在 A1，不继续后续项，不通过手工配置绕过。未调用模型或 GPU，未重跑规模压测。生产运行仍为 `NOT_RUN`，发布仍为 `BLOCK`。未得到明确确认前，勿合并、打标签或发布。

## 托管 Windows 的目录归属

第一轮候选 `0b2174a` 在 GitHub Windows 上有 5 项新用例未取得独立网页版选项。[Python 3.11 日志](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52239816326/job/161546500315)和 [3.13 日志](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52239816326/job/161546500403)都在取 `choices` 时失败。Ubuntu 和工作台通过。保留本机实包的正、反例。先查合成目录是否确属运行账户，不放宽产品的归属校验，不将他人的目录当作本人的安装。

`tests/test_v4_setup.py` 的 `SetupTests.web_profile` 在 Windows 先按系统默认方式建一套临时网页标记，独立读取所有者，再按本人或非本人核对实际发现结果。第二套标记在创建时指定当前用户，检查目录、原文和所有者。这个差异只限新建的测试夹具，未更改产品中的检查或已有对象。本机普通账户默认所有者与用户相同，实测识别成功，接入测试 15 项通过。托管环境结果另查原始日志，未用跳过或改写预期处理。

## P8.2 Windows 归属对照复验

- 版本环境　测试修订 `3c8ceaf063c54ade0142a85426cfa8bfcb2ff2f6`，应用仍为 `d78b6b6` 构建的 1.0.10，未修改安装件、用户目录权限或产品识别条件。[分支运行](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52241755465)和[草稿运行](https://github.com/FuRongJun-1999/dsh-lingshu-memory/actions/runs/52241759567)使用 Windows 和 Ubuntu、Python 3.11 与 3.13。
- 复跑命令　用 `python -X utf8 -B -m unittest discover -s tests -p test_v4_setup.py -v` 运行接入用例，检查 `DSH control` 输出。每套对照都用相同网页标记，只有创建时的所有者不同。把不属于本人的目录当作已识别、或无法识别本人目录，均应触发断言。再跑 P8.2 的独立 DSH 和 Codex 联验，产品改动须换包。
- 实测结果　两轮各 5 项检查均通过。4 个 Windows 任务的 28 次对照都记录当前用户为否、管理员组为是、识别为否。普通桌面用户的 7 次对照都记录当前用户为是、管理员组为否、识别为是。明确归当前用户的临时安装在 8 组系统和 Python 组合中各通过全部 15 项接入用例。每组还跑过 10 项升级及 7 项实例用例，2 个工作台任务各通过 183 项。重跑本机 Windows 与 Ubuntu 各 67 项 V4 测试和 8 项刻意改错均符合预期。验收报告仅接入测试来源变更，其余 279 项来源、22 项判据、3 项演示不变。
- 未覆盖　自动发现仍限定当前账户拥有的目录。没有把管理员组拥有的安装自动认作个人安装。远端环境跳过的固定旧源码与夏令时用例见本机通过记录，POSIX 权限限制见 Ubuntu 记录。P8.2 只恢复隔离验收，P11.3 仍等待本人从 A1 开始，勿据此合并或发布。

## P11.3 人工 A1 与交付核对

- 版本环境　2026-12-28，Windows x64，持有人在原机用 pack-3 和独立 DSH 网页版复测。[打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/d78b6b67cfd97a9968113b3c942c0b8c7f39cdf2)，ZIP 摘要 `8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a`。前次工程 `ccd3f54` 的全量检查、本包的安装及回退结果与本轮人工操作分别列证。
- 复跑命令　按[人工清单](V4_DSH_ACCEPTANCE.md)从 A1 第 1 步操作。重开平时的 DSH 后新建聊天，仅列出可用工具，实际只读调用一次 `memory_status`。在打包提交运行 `python -X utf8 -B -m scripts.v4_bundle_check <本版 ZIP>` 并按[构建说明](TRIAL_BUILD.md)核对五件文件。工程运行 `python -X utf8 -B scripts/v4_tasks.py --strict` 和 `python -X utf8 -B scripts/check_all.py`。在独立目录执行 `npm pack --ignore-scripts --offline`，用内置 wheel 在两个 DSH 版本分别按 1.0.9 → 1.0.10 → 1.0.9 做安装和插件自检。
- 实测结果　持有人回报，资源管理器打开程序，点击开始后工作台自动打开，无报错，权限为人类批准。选择实际使用的独立网页版后显示已设置，无手工配置。重开后 `mcp__lingshu__` 下有 `identity`、`recall`、`remember`、`memory_status`、`update_memory`、`reflect`、`forget` 七项，实际权限回执 `mode=ask`。A1 通过。保留[旧包零工具的反例](#独立启动的-dsh-未加载)。[同一包的安装、重连、升级与回退实测](#p82-独立-dsh-接入复验)仍适用。1,168 个解压文件逐字节相同。npm 仅更新说明，9 项中其余 8 项不变。DSH 0.2.2-rc.5 与 0.3.0-rc.5 各三次隔离检查通过，错配旧 Python 被拒绝，两端均未激活日常账户。持有人同意据此发布本机版。
- 未覆盖　人工 A2–D4 未做。其他名称的工具不计入这七项，不能据此断定其他服务来源或 C2 断开、重连后的数量。未将首次接入和修复按钮各算一次人工通过。没有验证真实断电、生产部署、多个主机共享写入或迁移真实资料。人为放行本机版不变更生产门禁。外部发布是否成功另查注册表和门户。
