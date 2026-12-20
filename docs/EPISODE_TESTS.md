# 经历核对的实测和函数索引

[经历核对教程](EPISODES.md) · [工作记忆](WORKING.md) · [核对单的判分边界](CODEX_CHECKLIST_TESTS.md)

## 一　怎样复跑

使用合成材料。从项目根目录执行以下命令。浏览器和只读传输分别需要已安装的 Chromium、Playwright 与可选的 `codex` 依赖。安装包复测在另建的空白环境安装当前版本，使用该环境的解释器。

```sh
python -X utf8 -B -m unittest discover -s tests -p test_episodes.py -v
python -X utf8 -B -m unittest discover -s tests -p test_working.py
python -X utf8 -B -m unittest discover -s tests -p test_checklist.py
python -I -X utf8 -B scripts/verify_episodes.py
python -I -X utf8 -B scripts/verify_episodes.py --mcp
python -I -X utf8 -B scripts/studio_browser.py -k episode
```

## 二　读数与局限

| 问题 | 独立预期 | 观察到的表现 |
|---|---|---|
| 哪些阶段组合可以保存 | 资料和阅读有 3 种进度，计划有 2 种，执行有 7 种。扣掉全空，允许 41 种 | 枚举 256 种，允许 41 种，拒绝 215 种，逐项相符 |
| 文本相同，初测结果翻转 | 二种标签分别让阅读者、执行人、复测人和未绑定者查看 | 跨进程 8 次，初测值和各自能转述的经历均符合题面 |
| 预览和真实工具是否一致 | 阶段详情、六问各测未绑定与指定人物，阶段详情另附输入 | 4 份返回与预览逐字一致，24 次改参数或错工具均拒绝，4 次撤下后原连接停止提供材料 |
| 有结果就能说自己测过吗 | 替换未绑定、计划者、初测者和复测者，组合四种初复测标签，另设五种部分记录 | 完整 16 格与部分 20 格均符合手写预期。仅登记完成或缺少署名时，初测归属未知 |
| 漏查和误答如何区分 | 让正确答卷缺少工具调用，再让实际回执与错误答卷同在 | `not_called` 与 `claim_mismatch` 都不通过。仅主动补查时可另取有来源标记的当前登记 |
| 换人后还能用旧回执吗 | 一份无署名试验轮流指定同名两人和未指定，六个判断完全相同 | 绑定摘要有三种。持有人的新选择和旧回执不匹配，拒绝作为本轮答卷 |
| 六问更省吗 | 比较同一个安装包的标准编码，输入开关关闭 | 雨量杯初测者的 553 字节变为 488 字节。只有无署名合成试验时 469 变为 482 字节。不得默认更省 |
| 引用正确，答错结果怎么办 | 引用和工具回执固定，只反转初测、人物或分歧 | 引用仍可核对，限定字段不符。用数字 1 代替真也不通过 |
| 依据改变后还能做什么 | 旧判断、执行指令、长期目的分别检查 | 绑定失效时旧理由、等待原话和原步骤不再外发。新版目的保留。换人、失效和用户验收单独判断 |

这些对照只说明登记结构、读取范围和有限字段检查的表现。未让程序识别现实人物，未证明来源独立、资料真实或通用问答准确。传输测试只启动本机客户端和服务。单轮答卷夹具为合成事件，没有调用模型。真实 Codex 会话需另行选择合成项目和模型，自行决定是否交付材料。

## 三　六要素后两项

函数处写功能名、适用条件、子功能、不适用条件。下表按文件和具名函数记录其余两项。界面中的匿名事件回调随所属入口一起验证。

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/kernel/model.py` | `control_kind` | 将经历和日记原件放进同一视图 | 只有原件参与证据与普通调阅 |
| `lingshu/__main__.py` | `run`、`annotation` | 经普通提交尝试撤下管理记录 | 命令拒绝，账本摘要不变 |
| `lingshu/workflow.py` | `run` | 交替调用工作、经历、人物动作 | 统一入口按动作分派，未知字段拒绝 |
| `lingshu/plugins/checklist.py` | `_bindings` | 对照有无经历种类的两份视图 | 旧核对单部件绑定相同 |
| `lingshu/plugins/episode_records.py` | `source_roles`、`validate` | 让同题名的计划、消息、观察、试验交换角色 | 错类型、错事项、未知人物和同件多用均拒绝 |
| `lingshu/plugins/episode_records.py` | `_sequence` | 穷举阶段，另改顺序、方法、版本、分组、人物、输入与来源 | 41 种允许组合逐项匹配，输入字段换序可用，口径变化拒绝 |
| `lingshu/plugins/episode_records.py` | `__init__`、`_decode` | 低层写入损坏、重叠和先登记后出现的材料，停用联系人 | 涉及的登记暂停，未受影响者可用，停用后仍不能重复认领 |
| `lingshu/plugins/episode_records.py` | `trial`、`requirement` | 测单次通过、未通过、缺初测、缺复测与复测分歧 | 两类前提分别判定，共有分歧时均暂缓 |
| `lingshu/plugins/episodes.py` | `_relation`、`_facts` | 换人、改名、只登记结果以及复测不一致 | 保留未知、他人和本人差异，不从标签推出亲历 |
| `lingshu/plugins/episodes.py` | `packet` | 同一快照比较阶段、六问和合看，对照恰好足够、少一字节、停用与撤回 | 同版结果相符，超限只给预算提示，失效时无旧信息 |
| `lingshu/plugins/episodes.py` | `_questions` | 从登记推导，并在阶段与结果之间注入错误自述、数值标签和意外授权 | 归属未定仍保留未知，错误的自述与真假类型被拒绝，不附方法、姓名或输入 |
| `lingshu/plugins/episodes.py` | `_owner`、`_edit`、`build_episode`、`run` | 经持有人入口保存、回读、重试、换版和撤下 | 目录不交付输入和正文，重试返回原编号，旧版不再交付 |
| `lingshu/plugins/episode_example.py` | `load_example`、`_example_changes` | 临时库加载后重放同一请求，在正式空间再试 | 练习只准备材料和待确认草稿，正式空间拒绝 |
| `lingshu/plugins/work_records.py` | `brief` | 新旧说明分别写入，再同时传入两个目的字段 | 旧格式可读，同时提供被拒绝 |
| `lingshu/plugins/work_view.py` | `episodes`、`requirement`、`work_tree` | 选定同事项经历，切换部件后复查 | 可指定单次或双人通过，失效时只报缺口 |
| `lingshu/plugins/work_view.py` | `context`、`order` | 改正依据、替换登记、再选新版 | 保留新目的，旧理由受限，原分工单停止交付 |
| `lingshu/studio/session.py` | `summary`、`request` | 切换部件、回看过去、暂停再请求 | 随部件显示入口，只允许当前、未暂停的会话办理 |
| `lingshu/studio/mcp.py` | `serve` | 真实客户端查工具，尝试换人和写入 | 单个无参数只读工具，参数和写入均拒绝 |
| `lingshu/codex_mcp.py` | `_read_batch`、`respond` | 切换人物、回读期间换版，混入其他模式 | 返回完整单项或拒绝，变更时不拼包 |
| `lingshu/codex_mcp.py` | `config`、`main`、`guidance`、`_work_support` | 打印绑定配置与提示，在隔离环境打开唯一工具 | 固定事项、登记与可选人物，提示不含库路径和人物编号 |
| `lingshu/plugins/turn_receipt.py` | `_answers`、`resolve_questions` | 逐一改动六问，移除工具回执，再换绑定、截断日志和缩小预算 | 严格类型逐项匹配。漏调与答错由宿主分别标记，异版、无关答卷与坏日志都没有补充材料 |
| `lingshu/plugins/turn_receipt.py` | `_receipt`、`verify`、`_episode` | 固定回执，分别改引用、结果、人物、分歧及真假类型，另传入溢出指数 | 引用与限定判断分别计分，`1e999` 判为 `bad_answer`，旧核对单的引用语义不变 |
| `lingshu/studio/app.js` | `pageName`、`renderRail`、`load`、`render`、`configure` | 在练习空间导航、重载、切换部件 | 当前范围提供核对入口，不复用旧人物选择 |
| `lingshu/studio/app.js` | `list`、`detail`、`action` | 从日记和经历页分别登记并回查，沿来源返回 | 既有登记按版本打开，未登记试验只预选初测，新增原件不替换旧登记 |
| `lingshu/studio/forms.js` | `mountForm` | 在空库登记试验，再追加一条并手动改填事项 | 只带入本页事项，不预设结果和其他方法，实际保存遵从使用者的修改 |
| `lingshu/studio/episodes.js` | `people`、`personName`、`summary` | 三人分别查看同一登记 | 各自能认领的内容不同，分歧保留，初测与复测各提一次 |
| `lingshu/studio/episodes.js` | `decisions` | 四个说话者的画面逐格对照本机接口，窄屏再查 | 24 项吻合，未知与否分开呈现，未作姓名推断 |
| `lingshu/studio/episodes.js` | `outcome`、`timeline`、`label`、`detail` | 展开示例，点回第二份试验原件 | 七份材料可定位，进度和两次结果分开显示 |
| `lingshu/studio/episodes.js` | `preview`、`select`、`draw`、`mountEpisodes` | 切换人物，展开与关闭输入，重新打开和清空事项 | 只有一个已登记事项时自动定位，人物与输入重置，明确清空后不回跳 |
| `lingshu/studio/episodes.js` | `field`、`group`、`edit` | 同人复测后清空来源 | 拒绝同人复测，保留表单，清空旧人物 |
| `lingshu/studio/episodes.js` | `retire`、`submit` | 版本替换，显式确认撤下 | 新编号生效，旧绑定暂停，原件仍可读 |
| `lingshu/studio/work-editor.js` | `options`、`editBrief` | 填写目的并挑选双人复测 | 角色只给对应经历，目的和依据分开写入 |
| `lingshu/studio/working.js` | `requirements`、`guidance`、`branch`、`act` | 从任务回查经历并撤下 | 步骤栏先报分歧并请核对两份原件，撤下后提示重选，长期目的保留 |
| `scripts/verify_episodes.py` | `require`、`command`、`__init__`、`cli`、`write` | 独立进程建立两库后重新打开 | 各提交可回读，拒绝操作不改变摘要 |
| `scripts/verify_episodes.py` | `adapter`、`acceptance` | 两个结果位乘四种说话视角 | 八题自述与试验标签均符合预写结果 |
| `scripts/verify_episodes.py` | `config`、`transport` | 安装包启动四个只读客户端，逐一改人、改范围再撤下 | 回执与预览匹配，参数被拒，撤下及时生效 |
| `scripts/verify_episodes.py` | `question_check` | 在不同进程预览、核验及补查合成答复，再尝试切换人物 | 三种答卷的核验状态和来源分别吻合，切换人物后不交付旧答复 |
| `scripts/studio_browser.py` | `test_episode_six_questions_and_preview` | 换人、展开与关闭、切预览、查字节、缩窗、撤下 | 320 至 1320 像素五种宽度可读。先展开再立即换人曾丢失展开状态，改为直接读取后通过 |
| `scripts/studio_browser.py` | `test_episode_first_trial_from_empty_workspace` | 320 像素空库从首份试验开始，取消草稿、回查原件、再记两条并重开 | 三份试验、两份用户确认的登记，第一版编号未改变，两个事项由本人选择 |
| `scripts/studio_browser.py` | `_episode_example`、`test_episode_speakers_and_readback` | 真实浏览器保存、换人、展开输入、刷新和查看原件 | 不更改原登记，人物编号和姓名不出现在只读包中 |
| `scripts/studio_browser.py` | `test_episode_edit_retire_and_mobile`、`test_episode_work_roundtrip` | 窄屏纠错，联动工作树，撤下并重开 | 视口宽 320 至 1024 的选定样本无横向溢出，旧任务条件失效 |
| `tests/test_episodes.py` | `original`、`setUp`、`add`、`call`、`save` | 每题重建同名人物、同题原件和独立读数 | 原件、试验和管理编号分开，按输入重放 |
| `tests/test_episodes.py` | `test_roles_and_change_of_speaker`、`test_partial_experience_never_implies_success`、`test_conflict_and_anonymous_trial` | 同名换人、未完成、匿名和复测分歧 | 明确归属前无第一人称，完成仍可未通过 |
| `tests/test_episodes.py` | `test_schema_wrong_roles_and_missing_transitions`、`test_repeat_requires_matched_independent_labels`、`test_all_stage_subsets` | 反转角色、比较口径、枚举阶段 | 拒绝错配，允许集合与独立列举相等 |
| `tests/test_episodes.py` | `test_stale_disabled_ambiguous_and_release`、`test_edition_change_archive_and_objection`、`test_expiry_disables_only_linked_records` | 分别停用、改正、归档、质疑和到期 | 失效登记停止交付，其他条目可读 |
| `tests/test_episodes.py` | `test_retry_version_clock_and_malformed_control`、`test_budget_and_two_reads` | 原标记重试、错时、坏记录、限额和并发变化 | 重试结果稳定，失效和短预算均不发部分资料 |
| `tests/test_episodes.py` | `transcript`、`test_structured_answer_checks_meaningful_fields` | 逐项改动合成模型答卷，令一项溢出 | 正确材料配错误结论不能通过，溢出时仍能报告引用是否一致 |
| `tests/test_episodes.py` | `test_current_condition_separate_from_purpose`、`test_work_trial_gates`、`test_job_rechecks_every_bound_episode`、`test_trial_is_not_a_schedule` | 前提通过后换版，撤回，漏填日程信息 | 旧单失效，试验不能代替日期与负责人 |
| `tests/test_episodes.py` | `test_generic_routes_and_old_bindings_unchanged`、`test_session_permissions_and_example` | 比较新旧部件集合、通用检索和不同会话 | 旧核对单未失效，管理信息未并入普通结果 |
| `tests/test_episodes.py` | `test_questions_roles_and_trial_table`、`test_questions_incomplete_and_not_owned` | 独立真值表核对四种口吻及阶段缺项 | 36 格符合预期，未通过也可如实自述测过 |
| `tests/test_episodes.py` | `test_question_projection_and_byte_limits`、`test_question_disputed_roles_rejected` | 比对详情与合看，缩小预算，注入内部矛盾 | 缺一个字节和自述错误都无法交出半份登记 |
| `tests/test_episodes.py` | `resolve`、`no_call`、`test_question_receipt_and_host_lookup`、`test_question_identical_answers_cannot_switch_people` | 合成有无工具两种轨迹，换同名人，复核原始退出状态与输出上限 | 正确答卷无工具也不通过。补查有标识，错人和过期回执不补查 |
| `tests/test_episodes.py` | `test_episode_function_evidence` | 比较源代码和本表的文件、函数、四项说明及两列实测 | 漏列、多列、空值或重复项均不通过 |
