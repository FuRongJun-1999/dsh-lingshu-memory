# 改造前基线与保留能力

[返回任务树](V4_TASKS.md)。工程起点 [fe10db8](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/fe10db8ec99ce92c50b12fbafe988605af3b5c74)，门户起点 [0cf47f7](https://github.com/FuRongJun-1999/dsh-memory/tree/0cf47f748c68e77fcfa7d5203ab4d07999d4bdec)。开发采用独立分支，未切换旧数据。回归时用相同合成输入对照基线检出，保留候选及新增资料，切勿用旧程序直接写新格式。

## 原入口及处置

- 保留 `FileStore → Ledger → Engine → Session` 的 Markdown 原件、SQLite 版本目录、条件、证据、撤回和工作台全功能作为统一基础。保留原练习和专用命令作兼容对照。
- 新建实例使用同一份账本，权限、工作身份和审批只附加管理信息。替代日常 `studio / managed / unified / access` 选择，旧受管和共库的读取、限制及版本另做保真迁移测试。
- 通用 MCP 替代新用户分别配置 `codex_mcp`、候选服务和 DSH 原生绑定的步骤。宿主特有的旧历史导入、来源选择、自动日记和旧授权仍须有兼容路径，不能将去掉配置算成功能迁移。
- 原有专用权限、接入、跨主体和公开能力按原合同回归，限制材料只可经迁移核对再决定去向。下表是对照入口，功能本身的新版复验在 P10 另计，测试名不表示覆盖全部场景。

## 逐项回归清单

用 `python -X utf8 -B -m unittest discover -s tests -p test_名称.py -v` 运行单组，再跑完整检查。

下表「Windows 整组」来自早期候选日志，复用同一模块的行不能累加。当时跳过的 5 项已在 Ubuntu 22.04 的独立临时环境补验。最右列补记续作专项覆盖。最新候选的浏览器和 Linux 结果仍不完整，详见[交接记录](V4_CHECKS.md#暂停交接)。不能根据旧模块通过判定新版全部等效。

| 编号 | 旧能力 | 对照测试模块 | Windows 整组 | 单人格候选所验范围与缺口 |
|---|---|---|---|---|
| F01 | 启动与入口 | [test_lingshu_desktop](../tests/test_lingshu_desktop.py) | 9 通过 | 启动器自检，首开、二开和另建实例（P8） |
| F02 | 首次选择与模式 | [test_lingshu_studio](../tests/test_lingshu_studio.py) | 16 通过 | 首次进入统一首页，原布局设置可开（P7） |
| F03 | 暂停与部件开关 | [test_lingshu_studio](../tests/test_lingshu_studio.py) | 16 通过 | [跨连接与重开专项](../tests/test_v4_control.py) 已验，待同包宿主复验 |
| F04 | 谁能读取 | [test_unified_read](../tests/test_unified_read.py) | 19 通过 | 人格、工作、会话与跨查隔离。旧受众保留原权复核，普通检索不可读（P9.2） |
| F05 | 跨窗与共享 | [test_dsh_personal](../tests/test_dsh_personal.py) | 16 通过 | 同任务换窗、其他工作显式查阅、另一实例拒绝（P2/P5） |
| F06 | 角色、密级与任务 | [test_task_roles](../tests/test_task_roles.py) | 6 通过 | 原角色和密级限制保留在旧入口，受限副本不自动接管（P9） |
| F07 | 核准与撤权 | [test_access_console](../tests/test_access_console.py) | 15 通过 | 审批与核准分开，切回立即生效。原授权撤回后受限原件拒读（P9.2） |
| F08 | 公开发布 | [test_dsh_mcp](../tests/test_dsh_mcp.py) | 18 通过 | 保留原版，单人格入口未新增公开分发 |
| F09 | 原文与出处 | [test_markdown_originals](../tests/test_markdown_originals.py) | 8 通过，3 跳过 | 原件与历史读回，损坏时拒绝交付（P1/P7） |
| F10 | 新增与重试 | [test_lingshu_store](../tests/test_lingshu_store.py) | 8 通过 | 并发审批、中断恢复、同会话同请求号重放与冲突拒绝已验 |
| F11 | 纠错和改期 | [test_lingshu_changes](../tests/test_lingshu_changes.py) | 17 通过 | 新实例复跑改期保留原时间及更正历史 |
| F12 | 例外与结案 | [test_lingshu_kernel](../tests/test_lingshu_kernel.py) | 31 通过 | 新实例复跑取消保留历史、只结清当前义务，其他例外仍需对照 |
| F13 | 多时点回放 | [test_lingshu_changes](../tests/test_lingshu_changes.py) | 17 通过 | 旧版时间边界回归，新入口可查历史（P7） |
| F14 | 撤回和保护 | [test_managed_records](../tests/test_managed_records.py) | 10 通过 | 身份约束、撤回、过时目标拒绝（P3/P4） |
| F15 | 可信判定 | [test_lingshu_knowledge](../tests/test_lingshu_knowledge.py) | 5 通过 | 审批未升级为核准，争议资料受阻（P6） |
| F16 | 变更传播 | [test_lingshu_knowledge](../tests/test_lingshu_knowledge.py) | 5 通过 | 订正、反证和撤回影响共同经验（P6） |
| F17 | 核验与自动使用 | [test_managed_channel](../tests/test_managed_channel.py) | 5 通过 | 旧版验证逻辑保留，受限资料禁止自动迁入 |
| F18 | 分类与筛选 | [test_lingshu_catalog](../tests/test_lingshu_catalog.py) | 20 通过 | 工作筛选、全局检索和身份纠正（P7） |
| F19 | 关键词与线索 | [test_term_search](../tests/test_term_search.py) | 3 通过 | 多窗口同题先过滤后排序（P3），中文扩展词表待比较 |
| F20 | 补证与分层 | [test_evidence_pack](../tests/test_evidence_pack.py) | 21 通过 | 新实例追证和分层实际复用（P6） |
| F21 | 材料预算与缺口 | [test_chat_budget](../tests/test_chat_budget.py) | 2 通过 | 范围、条数和完整结果编码字节边界已验，任务缺口待测 |
| F22 | 热度与遗忘 | [test_heat](../tests/test_heat.py) | 23 通过 | 原版浏览器回归，单人格长期热度待复验 |
| F23 | 中文日期提示 | [test_date_hint](../tests/test_date_hint.py) | 10 通过 | 日期提示沿用旧逻辑，未单独复验日历边界 |
| F24 | 排序与自动联想 | [test_chat_recall](../tests/test_chat_recall.py) | 30 通过 | 原版回归，无模型自动联想对照 |
| F25 | 回答核对 | [test_answer_review](../tests/test_answer_review.py) | 4 通过 | 仅原版核对，未接入付费模型 |
| F26 | 导入与分段 | [test_legacy_import](../tests/test_legacy_import.py) | 20 通过 | 仅原版导入分段，不导入日常资料 |
| F27 | 情景和上下文 | [test_episodes](../tests/test_episodes.py) | 25 通过 | 经历核对可进入，旧版问答用例回归 |
| F28 | 事件重建 | [test_reconstruction](../tests/test_reconstruction.py) | 9 通过 | 新实例复跑时间线场景，其余重建分支待补 |
| F29 | 感受与反馈 | [test_feedback_boundaries](../tests/test_feedback_boundaries.py) | 5 通过 | 原版感受和反馈未删，未新增 AI 专用工具 |
| F30 | 人物、关系与经历树 | [test_lingshu_network](../tests/test_lingshu_network.py) | 21 通过 | 联系人写入和经历树可访问（P4/P7） |
| F31 | 承诺、偏好与注意力 | [test_lingshu_attention](../tests/test_lingshu_attention.py) | 5 通过 | 关注设置、偏好修订及重开复用（P6） |
| F32 | 自我六问 | [test_self_personal](../tests/test_self_personal.py) | 4 通过 | 原自我六问依赖失效及独立自我偏好均已验（P6） |
| F33 | 笔记与续接 | [test_lingshu_notebook](../tests/test_lingshu_notebook.py) | 22 通过 | 原版笔记和续接已回归，新版私有续接依赖会话值 |
| F34 | 知识演化 | [test_lingshu_knowledge](../tests/test_lingshu_knowledge.py) | 5 通过 | 知识演化与实际失效传播（P6） |
| F35 | 技能资产 | [test_experience_skills](../tests/test_experience_skills.py) | 9 通过 | 技能复盘和保存重放（P6） |
| F36 | 复盘与经验 | [test_experience](../tests/test_experience.py) | 8 通过 | 原复盘用例与跨工作提炼（P6） |
| F37 | 日历与四象限 | [test_planner](../tests/test_planner.py) | 26 通过 | 日历可开，原版四象限回归 |
| F38 | 核对单与交接 | [test_checklist](../tests/test_checklist.py) | 16 通过 | 交接入口和旧用例回归，受管交接迁入待验 |
| F39 | 工作树与改派 | [test_working](../tests/test_working.py) | 24 通过 | 原版工作树回归，身份纠正影响后续记录（P2） |
| F40 | 全景与图表 | [test_lingshu_studio](../tests/test_lingshu_studio.py) | 16 通过 | 首页、原件与全景两种视口（P7） |
| F41 | 通用 MCP 与 Codex | [test_project_recall](../tests/test_project_recall.py) | 10 通过 | 实际 Codex 两个临时线程及 SDK 通过（P5/P10） |
| F42 | 新建与修订提案 | [test_codex_inbox](../tests/test_codex_inbox.py) | 7 通过 | 七工具共用审批入口，旧提案只做盘点（P4/P9） |
| F43 | DSH 会话与断开 | [test_dsh_installed](../tests/test_dsh_installed.py) | 11 通过 | 早期包已验原生连接、断开及 headless 换窗，模型端为脚本应答，仍需同包联验 |
| F44 | 原件升级和旧库迁入 | [test_managed_import](../tests/test_managed_import.py) | 17 通过 | [合成副本专项](../tests/test_v4_transition.py) 已验旧权限复核、分叉阻断、冻结与增量回退 |
| F45 | 原件检查与索引 | [test_markdown_migration](../tests/test_markdown_migration.py) | 8 通过 | 个人原件与提交链重验，受限历史逐版核对。原受管授权环境仍须保留 |
| F46 | 多端同步 | 未提供多机同步 | 无 | 本机版边界，不计通过 |
