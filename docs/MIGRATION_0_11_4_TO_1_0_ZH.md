# dsh-memory 0.11.4 → 灵枢 1.0 迁移设计与验收（提案）

状态：计划稿，不是已执行迁移或兼容承诺。来源：dsh-memory v0.11.4 tag commit bc324df921cba3ebb72cc0852e3742dc633c81f2；release note 明确 issue #1005 仍 open，raw/derived 独立通道和外部 twin holdout 未完成。旧 0.11.2 证据只作历史，不替换版本号冒充新矩阵。

## 1. 迁移原则

1. 固定 tag/commit、目录清单、源文件 SHA-256、包 manifest、测试和 release caveat；不跟随浮动 main 作证据。
2. 逐 operation/action/参数/默认值/错误/权限/副作用判兼容；同名工具或字段不等价。
3. 原始 payload 保真封装及 hash。缺失、非法或语义未知不自动修补，解释为 unknown/DEFER。
4. 不扫描用户目录；正式迁移须独立授权、明确范围、先备份、只读报告后才允许写入。
5. 不支持就显式 unsupported；不关 ACL、CCG、来源、时间或门禁来制造兼容。
6. PASS / FAIL / NOT_RUN；无实际证据不得由设计推论生产通过。

## 2. 功能组与目标模块

| 0.11.4 能力组 | 盘点源 | 1.0 模块 | 建议首发 |
|---|---|---|---|
| 记忆写入/修订/读取/搜索/召回 | op_table、MCP schema、调用点、测试 | Domain + Write/Read API | 核心闭环，逐字段映射 |
| CCG 条件 | ccgc.py、nodefile.py、CCG tests | ccg_compat + condition_space | 保留语法；不明映射 DEFER |
| 身份/权限/私密域/令牌 | auth/token/privacy/review tests | Auth/Policy + Audit | 生产必需，缺认证 fail closed |
| raw/derived、血缘、核验/复核 | source/edges/verify/review/protect | Provenance + Verify/Govern | #1005 未完成，禁止宣称已可信闭环 |
| 遗忘/恢复/保护/保留 | forget/restore/tombstone/audit | Govern + Retention/Recovery | 逻辑治理与物理删除分开验收 |
| stg 时空图 | stg operations/tests | Graph extension | 首发可延期，不用普通 Read 假装支持 |
| session/task/goal/state/hooks | 会话、任务、状态和自动转录 | Host adapter / extension | 核心不持有宿主生命周期，自动导入默认关闭 |
| 预测/飞轮/自我状态/常驻维护 | predict/insight/metacognition/sustain | Extension | 后续里程碑 |
| 图像/UI/文档索引 | image/UI/index modules | Optional adapters | 逐项评审，不复制 DSH UI |

以上是功能组，不是逐 API 结论。M1 的退出前置是完成新 0.11.4 逐项矩阵，至少逐 operation/action 记录参数组合、默认值、权限、副作用、错误语义、数据字段、source path/line、测试证据与 decision；缺行、无源或无去向时，M1 未完成，不得进入 M2/M3，也不得声称已全量盘点。冻结 commit 引用须更新至 0.11.4，不能复用旧 0.11.2 结果。

## 3. CCG 迁移矩阵

v0.11.4 compile/attest/link 是编译、外部签章、写入准入三段。保留 source hash/span、编译者、explicit/parser/rule 来源、六要素、四槽、错误/警告、验证者凭据、attestation token ref、dry-run/apply、目标 revision 与 audit 状态。

| 字段/步骤 | 决定 | 验收 |
|---|---|---|
| 六行 marks | 保留原文和来源；不只存渲染文本 | 缺失/重复/换行注入拒绝 |
| 四个 CCG 源槽 | 全部保真；完整候选按 mapping version 处理 | 新编译缺必需槽依上游规则拒绝；历史记录缺字段可保留 unknown/DEFER；不得判无条件 PASS |
| spans/source hash | 与原文 hash 绑定 | 伪造 span 红；源改使旧 span 失效 |
| parser / strict_spans | parser=None 走内生 RuleParser；strict_spans 默认 true，豁免需 reason/actor/audit | 规则来源标记可追溯；静默关闭变异红 |
| attest（仅 CCG 记录） | verifier 独立于 compiler/source；令牌验证并绑定主体、artifact hash 与目标 revision | 带 CCG 的正式写入必须有效独立签章；self-reported 仅 dry-run，apply 拒绝；DEFER/过期/hash 变化拒绝 |
| 非 CCG 记忆写入 | 不伪造空 CCG artifact；独立检查来源、权限、schema、CAS/token/audit | 满足通用 Write 门禁可写，不额外要求 CCG verifier |
| 部署装配 | 同一核心 contract 同时支持可嵌入 API 与独立 MCP adapter | 两入口共享核心规则；安装/DSH/MCP 分别验收，不得实现成两套语义 |
| link apply | 默认 dry-run；apply 走 1.0 Write/Govern token/CAS/audit | 旁路写入、崩溃和 unknown 重试变异红 |

上游槽名 observation_position、time_window、observation_tool、existence_constraint。v0.11.4 新编译要求四槽完整；RuleParser 无具体日期时生成 full_time_window 并标 synthetic=full_time_window。迁移须保留四槽原值、value/span/source 与 synthetic 标记。三个语义槽仅是 carrier/method/existence 的待评审映射候选，不天然等价。历史迁移中确实缺失字段可在旧载体标 unknown/DEFER，但新编译缺槽仍依上游规则拒绝。time_window 原值独立保真，不写入 observed/effective 双时间轴；字段/哨兵语义未经批准判例不得标 exact。

### 上游事实核对（固定提交 `bc324df9`）

本组断言逐条对照固定提交源码，文件均整份读取、未截断：`md_cg/nodefile.py`（41,581 字符／1,088 行）、`md_cg/ccgc.py`（47,482 字符／1,074 行）。

- 四槽顺序与必需性：`nodefile.py` L767 `CONDITION_SLOTS` 为 observation_position、time_window、observation_tool、existence_constraint；L774 `CONDITION_SLOTS_REQUIRED` 取全部四槽。
- 全时窗哨兵：`nodefile.py` L777–778 `FULL_TIME_WINDOW_MIN = 0.0`、`FULL_TIME_WINDOW_MAX = 9999999999.0`；`ccgc.py` L344 引用这对常量，RuleParser 未识别到具体日期时回落该区间并标 `synthetic="full_time_window"`。
- 四槽不全不构成生效条件：`ccgc.py` L62 定义 `E020`。
- 编译结果结构：`ccgc.py` L97 `class CompileResult`，字段含 success、node_id、actor、lines、slots、spans、sources 等，success 与 errors 同口径。
- verdict 恒带签章要求：`ccgc.py` L411 `requires_attestation=True`。
- 三段入口：`ccgc.py` L412 `compile_dialog`、L634 `attest`、L742 `link`。

判读：以上与本文第 3 节和《核心功能接口契约》第 3 节的表述一致，本轮无需更正；但它们只是**源码断言级**核对，未运行上游测试、未覆盖并发/性能/故障注入，行为级结论仍以 M1 逐项核验为准。

## 4. 迁移阶段

| 阶段 | 动作与交付 | 停止条件 |
|---|---|---|
| M0 基线封存 | tag/commit、package manifest、源码/测试 hash、发布说明 | 来源或 hash 不符 |
| M1 全量盘点 | 从 op_table/schema/tests 抽 operation-action-params-defaults-permissions-effects | 任一入口无源或无去向 |
| M2 映射裁决 | exact/transform/extension/deferred/unsupported，记录 loss 与批准人 | 语义未知且迁移将改状态 |
| M3 只读影子转换 | 授权副本输入，输出逐项差异，不写 runtime | 未授权、备份不可证、源不明 |
| M4 核心和 CCG | 合成与授权脱敏样本闭环、独立正反例/变异/性能 | 安全变异未被测试杀死 |
| M5 生产后端资格 | 认证、事务、并发、恢复、审计、删除/保留真实证据 | 必需生产门禁未通过 |
| M6 人工迁移试点 | 显式授权、备份、差异签认、影子导入、回滚 | 未确认不可逆后果或用户未授权 |
| M7 安装发布 | clean install、DSH 调用、重启/升级/回滚/卸载、候选 SHA 证据 | 任一必需门禁红/NOT_RUN |

## 5. 1.0 验收建议

| 类别 | 必需判据 | 证据 |
|---|---|---|
| 设计 | 架构、API、迁移、CCG mapping 与部署/签章政策经用户确认 | 部分已确认政策：嵌入核心+MCP adapter；带 CCG 的正式写入须独立签章；普通非 CCG 写入无需额外 CCG 签章；按模块迁移。教程主例为厂家帮助页中的家用空调遥控器；药品模板仅留接口映射说明，不作普通读者教程主例。四份设计提案已获用户整体确认（D0）；M1仍未完成，尚不构成兼容结论或迁移授权。验收层次与阻断条件见 [1.0运行时验收方案](<RUNTIME_ACCEPTANCE_1_0_ZH.md>) |
| 基线 | 核心能力映射到 0.11.4 源、hash、独立测试 | 固定 commit 与测试输出；固定提交源码断言核对见 §3 末“上游事实核对” |
| 模块隔离 | Domain/Application 无 DSH/MCP/UI import | 依赖图、架构测试、变异 |
| CCG | 六要素/四槽/span/外部签名令牌/dry-run/apply/DEFER | CCG 兼容参考适配器当前聚焦套件 20 项通过（蜂巢 job h_dsh端_灵枢运行时设计_记录单元_0078）；apply 注入验签服务；不证明生产密钥设施、完整签名实现或存储事务 |
| 授权 | 多租户、主体边界、reader ceiling、代际撤权 | 交叉主体/过期策略反例 |
| 来源归因与来源质量 | 冻结归因 `human/agent/tool/document`；另行评审 raw/derived/unknown 质量、derived 父 revision/hash、分通道预算与 coverage 重算 | 归因值误塞质量枚举、raw/derived 竞争、悬空/hash drift、截断/ACL反例；外部 holdout 单独列；质量字段正式进入 API 前版本化 schema/API 并补独立测试 |
| 事务恢复 | token 冲突、CAS、进程中断、unknown回执、审计失败 | 故障注入 fail/pass、独立复核 |
| 安装宿主 | 干净环境安装、配置、启动、健康、DSH、升级回滚卸载 | 支持 Windows/宿主版本的机器证据 |
| 数据治理 | 逻辑遗忘、物理擦除、备份和审计保留区分 | 权限/到期/残留介质核验 |
| 迁移回滚 | 只读 diff、loss report、备份恢复和授权试点 | 授权、输入/备份 hash、回滚实测 |
| 发布 | 候选 commit、CI、包件、门禁证据绑定 | evidence manifest 与全绿报告 |

当前 acceptance.status.json 中 C01-C10、R01-R09 是 NOT_RUN；这不否定隔离测试，表示尚无具体生产候选的发布证据。生产必需项 NOT_RUN/FAIL 不得发 stable 1.0；可发 preview 时须明确非生产用途。DSH 未真实安装集成前不宣称 DSH 支持。

## 6. Issue #1005 前置

v0.11.4 release 明示 #1005 未完成。若 1.0 宣称“来源可信”，须实现 raw/derived/unknown 闭集、derived 父 revision/hash、双通道预算/缺失 raw 报告、过滤/截断后 coverage 重算、独立确定性与变异测试，并由题库持有人提供外部 twin holdout 的可审计 runner/hash。题库不可得则 NOT_RUN。以上只证明可审计来源/覆盖/拒止，不证明事实绝对真实。

## 7. 安全回退

任何不明映射只输出只读差异，不写入。真实迁移另需授权。存储或授权主路不可用时 DEFER/fail closed，不能静默换格式/算法/权限默认。用户确认范围变化须重新裁定。

## M1 的后续证据

见[旧操作迁移清单](LEGACY_ACTION_MAP.md)。按两个固定提交生成逐操作和动作的本地表，独立登记表外分支和缺省差异。运行时等价、活动库导入和宿主切换仍然各自受阻。

## 冻结副本预演

见[逐字段分类、分段续跑和独立重读](FROZEN_PLAN.md)。此命令仅核对现有副本，不能把归档材料提升为当前记忆。另有独立范围的首批转述试验。正式迁移还需核对[十二项缺口、生产门禁与回退证据](MIGRATION_READINESS.md)。
