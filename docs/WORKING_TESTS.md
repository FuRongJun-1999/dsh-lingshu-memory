# 工作记忆树实测手册

本页保留灵枢 1.0 开发试测版 `1.0.6.dev8` 的原始读数。新版长期目的和经历前提另见[经历核对实测](EPISODE_TESTS.md)。[操作教程](WORKING.md)先介绍怎样固定一件事。本页写明哪些判断能用重复试验核对，哪些只在一次试用中观察到。

## 一　如何复验

在完整源码根目录运行前两条。后面三条在已安装本版 `.[codex]` 和 Playwright、可启动 Chromium 的独立环境运行。`-I` 隔开源码搜索路径。运行不需要个人资料或模型密钥。浏览器还会复验其他页面。

```sh
python -X utf8 -B -m unittest discover -s tests -p test_working.py
python -X utf8 -B -m scripts.verify_working
python -I -X utf8 -B scripts/verify_working.py
python -I -X utf8 -B scripts/verify_working.py --mcp
python -I -X utf8 -B scripts/studio_browser.py -k working
```

在合成库分别观察主持人与接手方。本机表单、文件库、独立命令行进程、标准输入输出服务和浏览器都有各自的观察点。通过界面操作后，从日历、另一连接或新进程复读，检查实际保存了什么。

| 观察点 | 实测读数 | 结论边界 |
|---|---|---|
| 命令行独立进程 | 24 次操作，拒绝直接撤掉控制记录、验收迟报、接手方自验。改派后留档一条迟报 | 证明文件库重开与操作顺序，人员均为合成名称 |
| 两个 MCP 服务 | 各只列出一个工具，两份返回逐字等于预览。共拒绝 6 个越界请求，保持连接时看见两次条件变化 | 更换位置使原绑定失效，改派使旧单停止交付。已经交付的文本无法收回 |
| 浏览器 | 5 个工作页情景，包括子任务、等待、改派、独立复核、跨分支跟进与窄屏操作 | 检查页面和保存结果，不推断所有设备都合用 |
| 深层树 | 在 1050 层的固定样例中，本机查到 1049 个上级。主会话只列根与直接上级，标明略去 1047 层。改动第 501 层后要求重查 | 减少交付文本。仍须读取账本并核对完整路径，不能据此推断常数时间或费用 |
| 三项前置链 | 甲已验收，乙需要甲，丙需要乙。只给甲重新分工，日历留有相符读数，丙仍回到暂缓。普通日历补测也无法替新单复核 | 只沿明确声明的边传播。未登记的依赖需要人补充 |

### 一次真实宿主试用

在隔离的临时项目，用 Codex CLI `0.172.0`、`gpt-6.2-sol` 和虚构的目录校对任务做试用。每题开新会话，限定一个只读工具，关闭其他记忆和联网搜索，不给模型执行命令的权限。先在本机按绑定生成预览，随后从工具回执核对调用次数、返回内容和答案字段。原始对话与本机路径不进入仓库。

| 操作 | 当次观察 | 如何理解 |
|---|---|---|
| 只说“继续吧”，项目没有续接约定 | 工具调用 0 次，未按指定位置恢复 | 仅连接一个工具无法保证被调用 |
| 同样的一句话，临时项目加入续接约定 | 调用 1 次，读数与本机预览一致，找回校对任务和红色目录 | 每种条件各一次，不能给出可靠的平均成功率或归因 |
| 分别明确要求恢复位置、读取本单、改派后读旧单、撤回方法后续接 | 4 次各调用 1 次，取回内容与预览一致，答案字段符合预写判据 | 仅覆盖这四个合成问题。未验收桌面端自动唤醒、长期收益、任意自然语言回答或真实外部执行 |

模型试用不属于离线门禁。`--print-guidance` 只输出建议文字。换项目、配置、模型或提示词，应单独重测。从事先写好的目标推导出的答案无法用来评价开放任务中的真实正确率。

## 二　函数与证据对照

函数附近的四行说明记录功能名、适用条件、子功能和不适用条件。这里的后两栏给出验证方式和运行表现。使用相同题目的函数合在一行。表格覆盖本轮列出的具名函数和编辑入口，匿名事件回调随所属页面实测。

### 账本与持有人操作

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/kernel/model.py` | `control_kind` | 保存理由并查通用检索、日历和可见原件 | 工作记录作为控制信息保存，未被列成事实依据 |
| `lingshu/__main__.py` | `run`、`annotation` | 用通用提交尝试直接撤回固定记录，再由正式入口读取 | 通用操作被拒，原位置仍在 |
| `lingshu/workflow.py` | `run` | 从命令行交错调用日程、工作读取与写入 | 进入对应处理路径，重开后读回同一版本 |
| `lingshu/plugins/checklist.py` | `_bindings` | 带工作控制记录重新查看交接核对单 | 工作说明没有成为核对单原件或替换绑定 |
| `lingshu/plugins/work_records.py` | `brief`、`allocation` | 调换原件角色、重复候选、超数、预算输入布尔和边界值 | 非法结构被拒，确切候选可领取整数分钟预算 |
| `lingshu/plugins/work_records.py` | `returned`、`fingerprint` | 对按样件验收的单子试交缺摘要或错误版本 | 缺必填摘要不能交付，真实交回的错件仍能记录并得到不符读数 |
| `lingshu/plugins/work_records.py` | `__init__`、`_version`、`change` | 轮换位置、改派、恢复旧任务，另读一个格式不明的控制记录 | 说明分任务保存，单号递增，未知格式不被当作有效计划 |
| `lingshu/plugins/working.py` | `_enable`、`build_work_changes`、`run` | 停用图书馆、重复原请求、替换旧摘要和多给字段 | 缺部件或请求失配被拒，同一提交可找回原回执 |
| `lingshu/plugins/working.py` | `_pin`、`_changes` | 先看后存，取消固定、切回原任务、明确收回一张单 | 浏览无写入，取消位置保留派单，收回后停止交付 |
| `lingshu/plugins/working.py` | `_dispatch`、`_receive` | 甲乙依次接手，甲迟交，乙重复交付 | 单号区分责任，甲可留档，乙无法覆盖首次回报 |
| `lingshu/plugins/working.py` | `_review` | 用同人、同源、错摘要和独立结果分别复核 | 前三类不能冒充独立交付；合法实测与派单关联在同一提交，进度未自动勾选 |

### 当前分支与前提

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/plugins/work_view.py` | `_point`、`_goal`、`menu`、`work_tree` | 两个事项各固定同名目标，再撤回其中一个目标 | 等待人工选择，失效处提示重选，不泄露旧标题 |
| `lingshu/plugins/work_view.py` | `__init__`、`row`、`path` | 对照日历读取同一编号，逐层查看 1050 项 | 本机顺序完整，缺上级时不跳过断口 |
| `lingshu/plugins/work_view.py` | `_anchor`、`basis` | 改上级责任人再改回，另试只调整优先级 | 前者要求重核，后者保留依据 |
| `lingshu/plugins/work_view.py` | `episodes` | 在同一任务绑定两次试验读数，依次换版和停用日记 | 同一快照复用目录，下次读取阻断失效的前提，见[经历实测](EPISODE_TESTS.md) |
| `lingshu/plugins/work_view.py` | `requirement`、`validate_needs` | 把转述当实录，跨事项取规则，设相互等待或共同前项 | 拒绝前三类，允许多个任务依赖同一前项 |
| `lingshu/plugins/work_view.py` | `inspect`、`_evaluate` | 三项前置链换一单，再从普通日历补测 | 逐级阻断，旧读数不能让新单通过 |
| `lingshu/plugins/work_view.py` | `latest`、`current_job`、`job_info` | 相同人员再次接手，旧单迟交，另试显式收回 | 区分原单、新单、迟报和收回，日历读数不会复制成新单实测 |
| `lingshu/plugins/work_view.py` | `context`、`milestones` | 比对本机跟进、按日视图、处理进度和主会话子项 | 负责人和接手人可分别查，接手摘要留在本机清单，主会话不带子项分工 |
| `lingshu/plugins/work_view.py` | `packet`、`order` | 复算 UTF-8 字节，下调一字节，再改派读旧单 | 必要资料整份交付或明确报预算不足，可选子项有遗漏计数，旧单失效不交正文 |

### 主会话与接手人

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/codex_mcp.py` | `_read_batch`、`respond` | 固定位置后读一次，另在交付前改变账本 | 正常回执等于预览，读中有变动则整批停止交付 |
| `lingshu/codex_mcp.py` | `_work_support` | 从新源码生成配置，让隔离入口分别指向旧版和本版 | 原来可生成无法启动的连接。加检查后，旧版提前停止，本版可生成并连接 |
| `lingshu/codex_mcp.py` | `config`、`main`、`guidance` | 分别打印位置与单号两种配置、预览和约定，重读摘要 | 每份只对应一个工具，约定不含任务内容，账本未被改写 |
| `lingshu/studio/mcp.py` | `serve`、`list_tools`、`call_tool` | 启动两个标准输入输出进程，请求换事项、写入和自由查询 | 工具清单各一项，6 个额外请求被拒，连接存续时能识别换单与换位置 |
| `lingshu/studio/session.py` | `summary`、`_inspect` | 在空位置、固定后和部件停用时分别从界面读 | 当前入口、再次打开的首页和原件可见性随实际状态变化 |
| `scripts/verify_working.py` | `command`、`__init__`、`cli`、`require` | 用新目录发起互相隔离的命令，核对标准输出与拒绝码 | 目标与干扰项分开，真实子进程可从文件重开 |
| `scripts/verify_working.py` | `read`、`write`、`send`、`acceptance` | 按保存回执串联 24 次命令，改变候选和来源 | 新单号替代旧单，迟交不能复核，撤回原件后旧建议消失 |
| `scripts/verify_working.py` | `config`、`transport` | 解析打印配置，在进程外逐字比对回执和预览 | 两种连接均可复核，重读没有生成新提交 |

### 界面

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/studio/app.js` | `pageName`、`renderRail`、`load`、`render` | 从侧栏打开并固定，再从无路径首页进入 | 页面名与高亮一致，重开直接落在工作记忆 |
| `lingshu/studio/app.js` | `detail`、`action`、`configure` | 从计划原件进入工作记忆，调整资料范围 | 以确切编号预览，范围改变后重新读取 |
| `lingshu/studio/plan-editor.js` | `editPlan`、`sample` | 在计划编辑器建立子任务，运行日历文件摘要浏览器题 | 上级正确预选，内容摘要随实际选件更新 |
| `lingshu/studio/working.js` | `taskLine`、`hierarchy`、`agenda` | 折叠上级，按标题和接手人筛选，切换日期和分工 | 命中项保留上级，改派后按最新接手人显示 |
| `lingshu/studio/working.js` | `requirements`、`branch`、`guidance` | 选待验前项、填等待理由、先录 11 件再录 12 件 | 条件可回查，等待有原因，实测不符单独提示 |
| `lingshu/studio/working.js` | `crew`、`jobLine`、`preview` | 两次分工，打开单据，登记原单迟报 | 预览没有另一候选及目标数值字段，迟报原单没有验收入口 |
| `lingshu/studio/working.js` | `firstSteps`、`draw`、`select` | 从选择事项进入，返回全部事项，试窄屏 | 可重新选分支，当前任务在前，选择其他任务可聚焦检索框 |
| `lingshu/studio/working.js` | `act`、`mountWork`、`problem`、`commit` | 建任务、修改、撤销固定、重新固定、刷新 | 预览不改位置，保存后读出新记录，缺项按本次操作提示 |
| `lingshu/studio/work-editor.js` | `options`、`addLine`、`editBrief`、`send` | 添加验收条件，输入带标签字符的理由 | 待验前项有标记，输入按文字展示 |
| `lingshu/studio/work-editor.js` | `dispatch`、`collect`、`cancelJob` | 登记 15 分钟预算、回报及另单收回 | 原因可见，收回后无法再查看有效交接包 |
| `lingshu/studio/work-editor.js` | `planning` | 从当前目标添加子项，再从分工单独立复核 | 保留上级编号，日历和当前单都显示新读数 |

### 自动核验的题目

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `scripts/studio_browser.py` | `_work_example`、`_work_send`、`test_working_open_reload_and_tree` | 练习库固定核对样书数量，切换日期、预览、重开 | 明确固定优先，恢复姓名、目标与理由 |
| `scripts/studio_browser.py` | `test_working_reassign_late_and_independent`、`test_working_follow_separate_from_calendar` | 切两位接手人并回报，检查新旧读数和分工筛选 | 迟报不能替代，历史数量相符不能当新单确认 |
| `scripts/studio_browser.py` | `test_working_create_and_edit_from_calendar`、`test_working_mobile_wait_and_cancel` | 新建子项、改条件、窄屏暂停并收回 | 变更要重查，等待时不出现派单按钮，受测区域未横向溢出 |
| `tests/test_working.py` | `note`、`setUp`、`append`、`call`、`task`、`plan` | 预设三层同名任务，按编号核对日历和统一入口 | 各题使用新库，事前标准和时间可复算 |
| `tests/test_working.py` | `pin`、`dispatch`、`receive`、`examine` | 串接前一步回执，分别切换说明、派单、交回与复核 | 单号、回报和实测可独立定位 |
| `tests/test_working.py` | `test_explicit_position_persists_and_browsing_is_inert`、`test_no_cross_event_and_unavailable_target` | 同名任务切换，多事项同时固定后撤回 | 选择不写入，绑定不跨事项，失效不回退到同名任务 |
| `tests/test_working.py` | `test_stale_token_retry_and_fields`、`test_roles_scope_and_input_limits`、`test_unknown_control_format_fails_closed` | 重试、错版本、错类别、超量、旧记录未知字段 | 原请求可重取，非法输入不产生有效工作记录 |
| `tests/test_working.py` | `test_wait_and_missing_fields_are_separate`、`test_loss_and_conflict_do_not_follow_names`、`test_parts_pause_history_and_controls` | 延后时钟，停用部件，更正或质疑原件 | 等待不自动解除，缺少与本人处理分开，同名材料不补位 |
| `tests/test_working.py` | `test_plan_lineage_and_parent_break`、`test_deep_path_and_hidden_intermediate_change` | 变更祖先、断开上级、重开长路径 | 需复核，断点不会拼接，省略层数可重算 |
| `tests/test_working.py` | `test_dependencies_and_independent_results`、`test_reject_explicit_cycles_but_not_branching`、`test_shared_requirement_is_not_a_cycle`、`test_transitive_prerequisite_and_unrelated_schedule_report` | 重验共享前项，构造循环和多级依赖，再改派首项 | 放行取决于实际前提，显式循环拒绝，能沿链暂停 |
| `tests/test_working.py` | `test_late_delivery_and_independent_review`、`test_wrong_delivery_cannot_be_substituted` | 改派迟交、姓名变体自验、偷换样件 | 迟交留档，复核人和来源受检，错件不能替换 |
| `tests/test_working.py` | `test_blocked_report_and_expired_order`、`test_active_orders_survive_a_different_foreground`、`test_revoked_still_reports_late` | 受阻、切前台、收回、晚交 | 前台位置和后台分工分开，收回后迟报只保留记录 |
| `tests/test_working.py` | `test_atomic_budget_and_visibility_of_sender_and_worker`、`test_child_budget_never_hides_omissions`、`test_fixed_tool_and_concurrent_change` | 字节临界点、子项遗漏和交付前变更 | 预算不足可见，不发半份条件，旧绑定不能跟随新目标 |
| `tests/test_working.py` | `test_config_uses_isolated_interpreter` | 替换隔离进程的帮助、退出码和超时状态 | 只有帮助明确列出所需选项时才接受，参数不含资料库和身份 |
| `tests/test_working.py` | `test_working_function_evidence` | 枚举具名函数，逐项核对四行说明及两列实测记录 | 漏项、多项、重复、空栏都会使核对失败。程序不替人裁定事实 |
