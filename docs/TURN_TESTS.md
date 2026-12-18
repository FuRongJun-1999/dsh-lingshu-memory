# 连续想起 · 复跑和读数

[接入与练习](ACTIVATION.md) · [专项测试](../tests/test_turn_session.py) · [逐句反例及读取量复验](../scripts/verify_turns.py) · [单轮查证](../tests/test_activation.py)

## 一、怎样复跑

从本分支源码根目录运行。使用 Python 3.11 及以上，不加优化选项，不访问个人聊天、不发外部请求、不要求向量库。前两条练习和单轮复演只使用内存库。专项用例还在临时目录中跨进程打开合成文件库。

```powershell
python -X utf8 -B -m lingshu.try_turns --example
python -X utf8 -B -m scripts.verify_activation
python -X utf8 -B -m scripts.verify_reconstruction
python -X utf8 -B -m scripts.verify_turns
python -X utf8 -B -m unittest discover -s tests -p test_turn_session.py -v
python -X utf8 -B -m unittest discover -s tests -p test_activation.py -v
python -X utf8 -B scripts/check_all.py
```

练习中的「继续」应得到等待清单，「早上好」应带回原话。「今天要下雨，怎么办」应能从送样找到包装方法，「外面有降雨」不再重复。第二天日历已空时，出门与下雨同句仍能触发联想。完整流程中每轮只给至多一组材料。

## 二、先记住失败，再看复跑

| 材料 | 第一次检查 | 修订后回归 |
| --- | --- | --- |
| 开发时编写的 50 句直接意图 | 37/50 | 50/50 |
| 另写 46 句，固定空日程与两条知识 | 44/46 | 46/46 |
| 再另写 40 句，沿用相同知识 | 40/40 | 40/40 |
| 追加 49 句同名、续接与否定的反例 | 34/49 | 49/49 |

46 句中曾把「会不会下雨」误当否定，也把「安排版面」当成日程。现在区分反复问句与否定，并收窄「安排」触发的上下文。另加的 49 句中，停提错了 1 句、续接漏了 5 句、无关误触了 6 句、日程漏了 1 句、联想漏了 2 句。修订时单独检查继续的宾语、分隔片段后半段的否定和天气语境。四组都是作者手写的合成句，保留在仓库里作为回归样例。不能合计成真实用户准确率，也不能代替最终回答、长期打扰程度或第三方盲测。

## 三、同账本的时间和读入量

在同一台 Windows 主机，以基线 `7e7a15c` 与当前代码先后启动独立解释器。用复验脚本的 `_store(4096, directory)` 只创建一次库，含 4,095 条合成对话和一条雨天知识。文件 1,872,925 字节，摘要前十二位 `642255ab3e9b`。两次复核文件完全相同。旧版已给出「雨天」话题，新版自动发现，两版均允许相同三个通道，排除冷却干扰。时钟每轮前进一秒，先输入「午饭吃面」建表，再按表中顺序逐组重复二十次。仅比较路由取材，单位毫秒。

| 消息 | 旧版结果 | 新版结果 | 旧版读取次数 → 新版 | 旧版中位 → 新版 | 旧版第 95 百分位 → 新版 |
| --- | --- | --- | --- | --- | --- |
| 午饭吃面 | 空 | 空 | 40 → 0 | 22.362 → 0.052 | 24.986 → 0.092 |
| 雨天怎么办 | 原文 | 原文 | 40 → 40 | 30.751 → 1.609 | 34.945 → 1.861 |
| 今天要下雨，怎么办 | 空 | 原文 | 40 → 40 | 24.375 → 1.579 | 27.557 → 1.986 |

首次冷查询分别用时 23.565 与 19.691 毫秒，均发生两次账本读取。正向命中仍完整读取两次，二十轮共 74,917,000 字节。只在可复用的视图中跳过重复投影，未实现文件增量校验。时延受系统缓存和进程调度影响，基线与改版的执行顺序固定，不能由此估计长期总体加速比。

脚本 `verify_turns` 另以 64、512、2,048、4,096 条资料，分别对内存库和文件库交错运行二十对无关与正向输入。八组都断言无关消息零次读账本，二十次正向交付共四十次读取，命中的目标、原文和知悉时刻正确，热查询未重做投影。4,096 条文件库的独立复跑中，无关轮第 95 百分位约 0.1 毫秒，正向轮约 1.7 毫秒。复验不以耗时作为硬门槛。

## 四、各功能怎样验

下表对应函数注释中的功能名、适用条件、子功能和不适用条件，补充验证方式与运行表现。未加路径的测试名来自 `tests/test_turn_session.py`。

| 实现 | 验证方式 | 本地结果 |
| --- | --- | --- |
| `turn_signals.interpret`、`_phrase`、`_negated` | `test_intent_before_read` 和 `verify_turns.controls`，比对停提、转题、工作、日历与无触发 | 单说「继续」走工作，雨还在继续不续接，主动静默不读取账本 |
| `Lexicon.__init__`、`fold`、`_matches`、`explicit_topics` | `test_message_only`、`test_keywords_are_not_cross_word_or_cross_sentence`，输入近义、否定、分隔词、英文长标识 | 原文保留，否定、跨句拼接和英文词中词均不返回材料 |
| `_person_context`、`_rain_sense`、`_query_phrases` | `test_weather_and_person_are_not_interchangeable`，天气和两个相似姓名共存 | 逐项核对原件编号与正文。裸称呼无依据时不返回，人物与天气同时命中保留多解，否定和正反问句分开处理 |
| `TopicIndex.__init__`、`choose` | `test_scope_and_explicit_allowlist`、`test_two_hops_and_permissions`、`test_late_objection_and_tag` | 有连接才跨事项，指定话题后不扩展，多解不选，后到反证可阻止旧建议 |
| `turn_routes.Routes.__init__`、`select`、`_work`、`_associate` | `test_activation_choice`、`test_activation.test_work`、`test_activation.test_associate` | 空日历可以退回联想，缺证、拒绝与已提醒不改道。工作等待时不提供可执行步骤 |
| `_Calendar.__init__`、`choose`、`turn_routes.marker` | `test_calendar_date_index`、`test_calendar_and_work_feedback` | 再次查询只取当天尚未过去的时段，跨日、换显示时区与改期后重选。两个约定可依次展示 |
| `turn_routes.marker` 的时区复核 | `test_rezone_is_not_reschedule`，改显示时区、真正改期、登记单独的准备项 | 首测换区后重复交付。修订后同一建议跨显示日仍抑制，新约定和准备项可以分别出现。冷却到期按新的当地时刻显示 |
| `activation.Cue.__post_init__`、`route`、`_preview` | `test_rolling_seen`、`test_denial_and_invalid_session`、`test_activation.test_budget` | 长列表保留近期记录，整包超额、出包前撤权均无正文 |
| `_Router.__init__`、`clear`、`run`、`_read` | `test_zero_read_and_reindex`、`test_warm_permission_and_change` | 连续三十轮无关消息不访问账本，追加与撤回生效，版本变化不能沿用原文 |
| `turns.Cooldown.__post_init__`、`TurnSession.__init__`、`_advance`、`turn`、`feedback`、`close` | `test_display_feedback_and_expiry`、`test_rolling_seen`，切换说法、反馈、会话、午夜及 135 条不同建议 | 展示十分钟、采用一天后可再次出现，迟到回执不能压住新展示，重复反馈不续期，已关闭或倒退的时钟拒绝处理 |
| `turn_reads.ReadBudget.__post_init__`、`reserve`、`ProjectionWindow.covers`、`snapshot` | `test_time_boundaries_without_writes`、`test_cached_vs_fresh`，关闭展示冷却，交错归档、恢复、追加、到期 | 42 个时点各 7 句，共 294 对完整预览与逐次新建会话一致。获知、生效与失效边界重建 |
| `Engine._load`、`snapshot`、`validate`、`Ledger.load` | `test_input_and_candidate_limits`、`test_denial_and_invalid_session` | 变更超限在创建投影前停止。缺计量器、候选截断、存储端不支持受限读取各自报告 |
| `journal._decode`、`FileStore.__init__`、`_read`、两种存储的 `revision_hint` 和 `read_bounded` | `test_file_budget_and_equal_length_change`，限制启动、首轮与重验字节，再等长换正文并还原修改时间 | 输入不足不放行，元数据相同也不能借旧目录交付已变的正文 |
| `planning_rules.offset`、`moment`、`priority`、`Board` 和 `work_view` | `test_timezone_and_day_boundary`、`test_daylight_transitions`、[日程测试](PLANNER_TESTS.md) | 同一瞬间可落在两个不同的当地日，无偏移排期单独解释，夏令时跳过和重叠均拒绝猜测 |
| `appointment.calendar_day`、`_time`、`propose`、`confirm`、`reconstruction._merge` | `test_offsets_in_originals` 以及两个单轮与跨消息复演脚本 | 保留原偏移，不混拼时区。手工和候选两条路径分别返回 1,055 与 1,131 字节。跨消息的确认、改期、取消依次在第 4、6、8 版生效 |
| `__main__.parser`、`_zone`、`_turns`、`run`、`workflow.run` | `test_owner_stream`、`test_scope_and_explicit_allowlist` | 独立进程连续消费六行，拒绝另一会话的回执和逐行修改事项，原账本字节不变 |
| `try_turns._practice`、`_summary`、`main` | `test_practice_conversation` 和十步示范 | 有原文与来源，等待时没有交付步骤，采用、忽略、恢复和推时钟均可实际操作 |
| `verify_turns.controls`、`first_turns`、`_store`、`timings`、`main` | 运行完整离线脚本，对照上两节的手写预期 | 四组逐句回归和八组存储规模检查均通过 |

`bind` 和 `append` 仅用于构造测试授权与变更。另在 `test_guards_detect_counterexamples` 中暂时替换有效期检查、意图识别和展示抑制。三个反例分别触发过期知识、违反静默和重复提示，恢复后与正确预期一致。共享实现之间结果相同不足以排除共同错误，所以另保留手写预期。
## 五、本次环境与未覆盖范围

首轮实现 `42277a6` 的 Windows 完整门禁检测到 1,539 项，1,523 项通过，16 项跳过，单元测试用时 281.970 秒，12 步门禁通过。跳过涉及文件权限、目录权限、所有权、时间戳、符号链接、缺图形桌面或时区数据。另以本机隐藏窗口复跑启动器，9 项通过。Linux 的非管理员容器装入离线可选依赖后，1,539 项中通过 1,538 项，仅隐藏窗口跳过。首轮新增的 24 项均通过，包括夏令时的不存在时刻和重复时刻。隔离安装包另跑 137 项浏览器测试，全部通过。追加姓名与天气的独立测试后，专项用例共 25 项。

第二次提交 `7bdd50d` 按固定版本分别检出。Windows 3.12 和 3.13、Linux 3.11 各发现 1,540 项，分别跳过 16、15 和 1 项，其余通过。Linux 只跳过图形窗口，Windows 3.13 已覆盖该项。隔离安装包的 137 项浏览器回归通过。以上读数早于换时区重复提醒的修正。追加改显示时区与实际改期对照后，专项用例共 26 项。

第一次总门禁曾因新练习入口没有登记而失败。补齐入口、把随机回执放到会话层、登记二分查找计算库后，单独复跑 8 项分层测试并重跑完整门禁，没有增加特殊依赖例外。规格报告只新增和更新专项测试文件摘要，22 项隔离判据和 3 个演示结果不变。

未进行生产运行时验收、掉电测试、后台推送、真实聊天接入、付费答题或自然对话盲测。频繁写入、密集的同名标签、负向重复输入及来源不完整的场景仍需在目标工作量下单独测量。
