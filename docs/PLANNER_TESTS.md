# 计划日历与任务验收实测

[从示例学操作](PLANNER.md) · [交接核对单的边界](CODEX_CHECKLIST_TESTS.md) · [长期路线](ROADMAP.md)

## 一　先把会判错的例子写下来

设计起点为 `80b4a3b`。固定东八区 2026 年 12 月 31 日上午九时，上一版在新增计划时返回 `action`。事前约定如下。

| 例子 | 应当看到的区别 |
|---|---|
| 今天备料，后天交付 | 两个日历节点，一个优先区。改准备日不改交付期限 |
| 明天九时，明天九时零一分 | 一个已紧急，一个还差一分钟。整日事项至当日结束前不超时 |
| 未定日任务和昨天已发生的事情 | 前者待安排，后者保留发生日。两者都不能自动判成迟交 |
| 两个独立来源，事实和规则放反 | 即使没有来源重复，也要指出哪一种角色错误 |
| 目标十二件，填十二千克或十一件 | 前者单位不符，后者数值不符。操作人已勾选处理也不能改变判据 |
| 改派后旧人回报，或者新规则与旧规则同题 | 旧回报无效。新版本必须重新绑定，改回原名也要复查 |

**第二轮发现的反例**　两天的排班把北场、南场对调。数量、单位、来源都看似正常，初版的数量检查给出通过，而独立比对原文件失败。现在只报「数量符合」。需要精确交付时，在收取成果前登记标准样件的完整摘要。仍不检查标准样件本身是否合理。

## 二　复跑与读数

在仓库根目录可先跑以下两条。只用 Python 标准库。安装包复验用 `python -I -X utf8 -B scripts/verify_planner.py`。界面需另装 Playwright 和 Chromium，运行 `python -I -X utf8 -B scripts/studio_browser.py`。隔离模式读取已安装的包。不要把个人资料库作为测试目录。

```bash
python -X utf8 -B -m unittest discover -s tests -p test_planner.py
python -X utf8 -B -m scripts.verify_planner
```

2027-01-01 用 1.1.2 安装包复查。在 12 份临时文件中，旧检查命中的 35 个日期全部是时间戳。现在核对日期后紧跟的 CSV 分隔符，两天的原始排班行都要检查。Windows、Python 3.12、Chromium 下计划单测 26 项和浏览器 10 项通过，独立进程交付检查通过。另在扫描前注入仅含第二天排班的一行临时文件，检查按预期报 `no attachment`。仅验证固定样例，不覆盖任意附件编码。

开发试验版 `1.0.6.dev7`。本机 Windows、Python 3.12、Chromium，合成资料。记录行为读数，完整跨平台结果以对应提交的工作流为准。

- 共用工作流发出 20 个请求，核对 7 个日期例子、3 例拒绝、3 种读数和一次撤回。安装包程序也能独立复跑。
- 排班文件从 16 个新进程操作临时资料库。两个不合格请求被拒。五次交付分别为同数错场、错单位、少一行、换行符变动和正确文件。仅最后一次同时满足数量、单位与样件要求。验收程序另按实际文件字节判断。字节比对使用合成文本与固定摘要，不依赖工作流给出的状态造期望。
- 本机副本做 12 次单点变异。首次改坏时间边界、单位、读数、样件、换版、归档、成环、上级、未来版本、同日时刻、完成后加急等 11 项均被断言发现。去掉角色比较却仍通过，因为原试题同时重复了来源。补入两个独立实录、两条独立方法、角色互换三种情形后，12 项均能触发断言。原版单独复跑。变异仅在临时副本做，未纳入持续集成。
- 补充规模试验用固定种子 317，每四项依次为事件、约定、承诺、任务。64、512、4,096 项分别有 96、768、6,144 个日期节点，逐项对照独立的时差和象限表，未见差异。最大组四区为 1,065、1,016、1,030、985 项。六次完整读取的本机一次中位数约 112 毫秒，工作流序列化为 2,222,493 字节，未含初始工作台快照。
- 在同一 4,096 项样本上以浏览器切换视图并读取布局高度。按页绘制前后，工作树内容区元素从 48,745 个到 486 个，交接表从 47,112 个到 461 个。此处只测浏览器元素和合成读取。尚未实现服务器按页读取、系统通知、跨时区协作或生产负载验收。

`1.0.6.dev11` 的补测用 48 份临时账本，组合九个读取时刻和八种部件开关。对每个未来日期单独生成“到时生效、当前已知”的视图，再核对日历预告。在 3,456 次读取的 8,416 行日程中，3,100 条预告逐项一致。换用内核的预告接口后，日程返回内容与修改前一致，预告结构只含七项元数据。标题和事项名本身仍可能含有私人信息，不能据此转交给其他人。

## 三　按文件和函数查六要素的后两项

前四项见定义处。日程模块、日程测试、改动的原有入口和页面具名函数列在下面。内联列表映射与表单回调归入所属函数。

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/kernel/model.py` | `control_kind` | 把排期当普通记忆构造，另从会话读取录入种类 | 非管理角色被拒，三个部件的录入菜单都不含日程控制种类 |
| `lingshu/kernel/ledger.py` | `scheduled` | 对三条改期链逐日用全量投影比较，含同刻纠正、撤回及结案 | 连续 17 个未来时点的版本集合一致，关闭的承诺无预告 |
| `lingshu/kernel/parts.py` | `schedule_view` | 同次取得当前视图和预告，切换联系人种类及日程开关 | 准备只读一份账本，预告只含编号、种类、标题、事项和三个时间字段 |
| `lingshu/__main__.py` | `run`、`annotation` | 用独立进程新建、重读，再用普通提交尝试撤回计划 | 同库可重放，普通操作被 `control` 拒绝 |
| `lingshu/workflow.py` | `run` | 分别调用五个动作并插入越界字段 | 读写共用同一派发，越界字段被拒 |
| `lingshu/plugins/checklist.py` | `_bindings`、`_sheets`、`_edit` | 用不含日程的三部件保存旧核对单，再换新阅读器和单部件读取 | 新版按旧编号可读，缺部件仍不能打开 |
| `lingshu/studio/session.py` | `summary`、`request` | 空库、练习库、暂停、历史截点分别试用 | 练习库才可载入书展，暂停与回看均拦截操作 |
| `lingshu/plugins/planner_example.py` | `load_example` | 同标记载入两次并核对父子编号、优先区 | 第二次为原回执，四区与三层分工均存在 |
| `lingshu/plugins/planning_rules.py` | `offset` | 运行 test_turn_session 的跨日与偏移边界用例 | UTC 与固定偏移按本地日期筛选，越界偏移被拒 |
| `lingshu/plugins/planning_rules.py` | `label`、`moment` | 输入空名称、换行、非闰日、周序日和无日期的时刻 | 拒绝无效值，合法闰日和跨月生效 |
| `lingshu/plugins/planning_rules.py` | `measurement`、`settings`、`result` | 逐字段缺省、浮点和布尔冒充整数、加入通过标志、损坏摘要 | 非法输入被拒，声明与实测的摘要要求一致 |
| `lingshu/plugins/planning_rules.py` | `normalize`、`role`、`conditions` | 两个独立同角色原件互代，混用来源大小写与人员空格 | 角色、范围、重复来源分别可检出，自验被拒 |
| `lingshu/plugins/planning_rules.py` | `judge` | 用同数错单位、错场次、正确量、正确样件交付 | 数量匹配与文件相符分开报告，未产生签章 |
| `lingshu/plugins/planning_rules.py` | `priority` | 交叉六种时间、三种重要性、加急与处理两位 | 72 个组合的象限与超时标志符合独立表 |
| `lingshu/plugins/planner.py` | `_available`、`__init__`、`item` | 只启用一个部件，另外引入争议、断链和归档 | 本部件可独立调整，失效引用不泄露原编号 |
| `lingshu/plugins/planner.py` | `_entries` | 连续调整优先级和进度，改派再改回，另加入重复排期 | 首两次保留原报告，改派后须重验，重复记录被拒 |
| `lingshu/plugins/planner.py` | `_ancestry` | 构造 1,200 层分工和跨事项链接 | 正常链可读，首尾成环、跨事项及无效上级被拒 |
| `lingshu/plugins/planner.py` | `read` | 核对跨时区日期、下一次进入紧急的时刻及唯一编号 | 时间换算到东八区，计划与截止同属一个版本 |
| `lingshu/plugins/planner.py` | `_new`、`_write`、`run` | 新建、改期、解除、提交实测、重试旧标记，读取时切换版本 | 失败无部分写入，重试拿原回执，竞争拒绝旧视图 |
| `lingshu/studio/app.js` | `pageName`、`renderRail`、`render`、`load` | 从侧栏与直达地址进计划日历，切换部件范围 | 入口与标题一致，暂停后收起，重载按当前范围重查 |
| `lingshu/studio/app.js` | `detail`、`action`、`handover` | 从原件排期再去交接复核并回到交接表 | 保留原件编号和事项，核对单仍可单独使用 |
| `lingshu/studio/app.js` | `configure`、`watchDates` | 禁用两部件并让宿主跨夜 | 日记可单用，未提交表单保留，关闭后换日 |
| `lingshu/studio/planner.js` | `shift`、`dayLabel`、`calendar` | 周一起始，键盘跨年、跨月和回今天 | 选择焦点、节点与标题同步，侧栏分开安排与发生 |
| `lingshu/studio/planner.js` | `dates`、`entry`、`agenda`、`matrix` | 把同一交付在日期和象限中分别计数 | 准备日与截止日分列，象限内只出现一次 |
| `lingshu/studio/planner.js` | `tree`、`handoff`、`includesDay` | 收起三层分工，按天、七天、责任人转换视图 | 筛选保留上级作为定位信息，交接数不多算祖先 |
| `lingshu/studio/planner.js` | `pageWindow`、`draw`、`controls` | 在 85 项任务四个列表逐页收集编号，末页搜第一项 | 页内上限 20 或 40，查全无重号，末页可回到首项 |
| `lingshu/studio/planner.js` | `mountPlanner`、`problem`、`commit` | 提交前撤回当前条目，交付后回看实测结果 | 过期写入被拒，重读不再出现已撤回目标 |
| `lingshu/studio/plan-editor.js` | `option`、`choices`、`editPlan` | 输入含尖括号的标题，选择同事项的上级和两类依据 | 标题原样显示，方法不会列入实录，编辑可按编号回填 |
| `lingshu/studio/plan-editor.js` | `measures`、`sample`、`assess` | 核对新表单为空，选择标准样件、错件和正件，检查请求 | 浏览器只送摘要，未发现测试文件名和原始排班行，结果分别标错和相符 |
| `lingshu/studio/plan-editor.js` | `submit` | 双次确认改派与解除，模拟同时发生的原件撤回 | 第一次说明损失，第二次才写，旧快照未覆盖新账 |
| `scripts/verify_planner.py` | `require`、`audit`、`work`、`rows` | 从合成输入发出请求，对照事前表 | 20 次请求符合独立预期，三次非法提交均拒绝 |
| `scripts/verify_planner.py` | `has_sample_row` | 对照跨年两天的时间戳与正序、错序样件的每一行 | 同日时间戳通过。两份样件的四条单行均能检出，另在临时库仅留下第二行时，交付检查拒绝 |
| `scripts/verify_planner.py` | `delivery`、`cli` | 独立进程分别送入五种文件摘要和两次违规请求 | 16 次进程调用完成，只有正确文件通过全部约定 |
| `scripts/studio_browser.py` | `_plan_example`、`test_planner_calendar_and_matrix`、`test_planner_empty_new_and_clear` | 示例和空库分别操作 | 翻月、四区、新建、重载、解除均按约定，截止仍在 |
| `scripts/studio_browser.py` | `test_planner_date_tree_and_handoff`、`test_planner_typed_entry_from_original` | 跨视图定位，回到原件编辑 | 切换后责任与日期可见，原件不串位 |
| `scripts/studio_browser.py` | `test_planner_independent_report`、`test_planner_local_file_comparison` | 实测与文件对照两次独立练习 | 自验拒绝，异单位与同数错件分别拦下 |
| `scripts/studio_browser.py` | `test_planner_stale_and_paused`、`test_planner_mobile_and_boundaries`、`test_planner_keyboard_and_single_part` | 撤回、暂停、360 像素宽、跨夜、键盘跨年、单部件 | 旧版不写，输入保留，窄屏无横向溢出，日记可单用 |
| `scripts/studio_browser.py` | `test_planner_page_after_filter` | 在 375 像素宽页面翻完四个列表 | 85 个编号逐个一致，跳页与末页再检索正常 |
| `tests/test_planner.py` | `note`、`setUp`、`submit`、`work`、`rows`、`seed`、`measure` | 隔离每个同名试题，用独立的时间、提交和期望 | 原件、计划、报告分批完成，编号无重复 |
| `tests/test_planner.py` | `test_priority_truth_table`、`test_day_clock_and_rollover`、`test_no_fabricated_date`、`test_important_diary_without_action` | 交叉 72 例再加入时刻边界与重要往事 | 精确到期未算拖欠，过去发生未自动建立待办 |
| `tests/test_planner.py` | `test_deadline_order_and_close`、`test_upcoming_changes_and_closure` | 期限同日缺钟点、已晚于期限和未来承诺链 | 区分未知与已知迟交，结案移除预告 |
| `tests/test_planner.py` | `test_schedule_shares_current_view_but_projects_only_announcement_fields` | 核对预告字段并把时钟向前推进一天 | 约定到时进入当前视图，预告只剩尚未生效的承诺 |
| `tests/test_planner.py` | `test_schedule_respects_kind_and_schedule_switches` | 分别关闭日程、原件类别、承诺和约定 | 两组预告为空，另两组只显示已启用的类别 |
| `tests/test_planner.py` | `test_planner_rejects_unrecognized_input_before_read` | 直接传递未知动作、列表、空参数或多余令牌 | 四种请求各自按动作或字段拒绝，均未读取账本 |
| `tests/test_planner.py` | `test_malformed_plans_atomic`、`test_replay_versions_and_race` | 非法输入和版本竞争 | 无半笔提交，过期读写被拒 |
| `tests/test_planner.py` | `test_forest_and_cycles`、`test_long_forest`、`test_one_shelf_at_a_time` | 上级失效、长链成环和单部件读写 | 保留可见子项，缺口与拒绝码符合预期 |
| `tests/test_planner.py` | `test_mandatory_roles`、`test_reports_not_self_approval`、`test_sample_requirement_cannot_disappear` | 漏条件、同角色互代、自验、同数错件 | 类型和来源分别受检，不能省略事前要求 |
| `tests/test_planner.py` | `test_assessment_follows_contract_not_progress`、`test_criterion_changes_and_replay` | 修改进度、责任、日期、上级、目标与单位 | 只对未改验收约定的连续版本保留报告 |
| `tests/test_planner.py` | `test_withdraw_correct_and_rebind`、`test_archive_disable_and_dispute`、`test_stale_target_and_readable_dependencies` | 改规则、撤回、停部件、反证与同名替换 | 受影响结论暂停，旧版本不自动跟随 |
| `tests/test_planner.py` | `test_old_checklist_and_control_isolation`、`test_history_pause_and_demo`、`test_disabled_reference_and_duplicate_control` | 旧单重开、回看写、重复排期与绕过专用入口 | 原范围可用，非法提交与重号均拒绝 |
| `tests/test_planner.py` | `test_planner_function_evidence` | 扫描定义和上表，逐项核对四行注释与两列记录 | 文件与具名函数须双向一致，只检查说明存在，不证明结论正确 |
