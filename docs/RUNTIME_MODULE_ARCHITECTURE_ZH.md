# 灵枢 1.0 可安装运行时：模块化架构设计（提案）

状态：用户已整体确认本设计包作为实施基线（D0）；待决项按文档保留。确认不等于M1完成、运行时实现、生产验收或真实数据迁移授权；基线矩阵仍部分未核。教程示例按用户指示改用家用空调遥控器说明书（厂家官方帮助页，可核验原页）；药品说明书示例不再作为教程主例。CCG 兼容边界仅有隔离参考实现，不代表完整运行时或生产验收通过。基线：dsh-memory v0.11.4，tag commit bc324df921cba3ebb72cc0852e3742dc633c81f2。目标：可嵌入独立记忆核心 + MCP/宿主适配器；DSH 优先，接口可扩多宿主。

## 1. 决策摘要

- 先明确模块职责、接口契约、依赖方向和验收，再迁英文代码。
- 核心不得依赖 DSH 生命周期、MCP SDK、UI 或宿主私有 API；通过端口接入身份、存储、时钟、审计、检索和密钥能力。
- CCG 保留为条件化输入语法。记录 0.11.4 四个源槽、六要素、span、explicit/parser/rule 和 synthetic 来源；通过版本化适配层生成 1.0 条件候选，不将同名字段视为天然等价。新 observed/effective 双时间与旧 time_window 分开。不把自然语言解析器当权限判定器。
- 缺失或无法证明的旧语义保留原文和 hash，落 unknown / DEFER；不得转换为无条件适用。
- 教程说明书只作结构化记忆教学，不提供诊断、处方或个体用药建议；所选阿莫西林为处方抗菌药，不适用于普通病毒性感冒。

## 2. 目标与非目标

目标：可安装、配置、启动、检查、升级/回滚和卸载；至少提供 MCP 入口与 DSH 适配；先闭合受信写入、当前授权读取/搜索/上下文召回、条件判定、治理、审计及回执；逐项登记 0.11.4 能力的迁移/重写/适配/延后/不支持决定。

首发非目标：复制整个 DSH 插件生态、GUI、蜂巢或会话钩子；承诺 0.11.4 所有 cg/stg operation 与参数逐字兼容；自动读取或迁移生产库；宣称模型或记忆事实绝对真实。可信保证限于来源、血缘、版本、授权、覆盖/冲突状态和拒止行为。

## 3. 分层与依赖方向

    DSH Adapter ─┐
    MCP Adapter ─┴─ Application/API Facade
                       └─ Core Use Cases
                          ├─ Identity & Policy Port → Auth Adapter
                          ├─ Memory Domain / CCG Port
                          ├─ Repository & Transaction Port → Storage Adapter
                          ├─ Retrieval / Index Port
                          ├─ Audit & Receipt Port
                          └─ Clock / ID / Key Port

依赖只能由外向内：Adapters → Application → Domain。Domain 不得 import adapters。可信 principal / tenant / clearance / policy generation 必须来自认证端口，不接受业务 payload 自报身份。

| 模块 | 职责 | 禁止事项 |
|---|---|---|
| runtime_domain | Memory、revision、provenance、sensitivity、condition、bitemporal、verification、governance event | 宿主SDK、网络/文件 I/O |
| runtime_application | Write、Read、Govern、CCG、Health 用例编排和授权顺序 | 自行声明认证通过、把 DEFER 变允许 |
| runtime_contracts | API DTO、schema、错误码、版本与 cursor 契约 | 访问存储或隐藏兼容变化 |
| ccg_compat | v0.11.4 CCG 输入、六要素、槽位映射、保真载体和差异报告 | eval 条件文本、自行签章 |
| policy_auth | 身份、主体、租户、权限代际接口 | 用 session_id 代替身份 |
| storage | 记录、revision、token 幂等、CAS、事务、备份恢复 | 猜测提交结果或虚称文件 rename 为多文件原子事务 |
| retrieval | 授权先行过滤、搜索、来源/派生分通道、coverage/预算 | 先排序/截断再授权、摘要冒充原话 |
| governance_audit | 核验、外部签章、策略变更、遗忘/保留、回执 | 自证、隐藏审计失败 |
| mcp_adapter | MCP 到版本化核心 DTO 的协议转换 | 复制权限或领域规则 |
| dsh_adapter | DSH 生命周期、身份映射、工具注册、安装集成 | 把宿主私有字段写进核心模型 |
| installer_ops | 配置、健康探针、脱敏日志、升级/回滚 | 默认扫描目录或自动迁移 |

用户裁定（本轮）：首发采用可嵌入核心并同时提供独立 MCP 适配器；DSH 优先，核心保持宿主中立。两种入口共用 application/core contract，不复制领域规则。具体包格式、Windows 服务化和监听参数仍由接口/安全验收决定。

## 4. 领域对象与安全顺序

MemoryRecord：node_id、revision、正文/摘要、content hash、来源归因、来源质量、sensitivity、reader ceiling、CCG marks/artifact、ConditionSpace、bitemporal、edges、verification refs。LegacyCcgArtifact 独立保存 v0.11.4 四槽原值、每槽来源/span、synthetic 标记、CCG 六要素、源摘要及 mapping version，禁止只有渲染后的单行条件。
SourceAttribution（归因）沿冻结 `api.schema.json`：`source_kind` ∈ human/agent/tool/document，另有 `source_id`；它回答“由谁/何种载体提供”，不代表可信等级。SourceQuality（质量）为提案中的独立维度 raw/derived/unknown：derived 必须指向父 revision 与 hash，unknown 不可升格为 raw；不得把这些质量值塞进冻结归因枚举。SourceQuality / provenance 扩展尚未进入冻结 API schema，正式纳入需版本化 schema、更新生成规范和独立反例测试。ConditionSpace：carrier/method/existence、受限 attributes，unknown 与 declared 分离。Bitemporal：observed/effective 两轴，遵守 ADR-0005；不得从旧 CCG time_window 猜轴。HistoricalReceipt：token、fingerprint、revision、hash、durability、audit；回执授权与正文读取授权分开。

写入规则（用户裁定 C）：普通非 CCG 记忆按 schema、source/provenance、权限和事务规则写入；凡携带 CCG artifact 的正式写入，必须先有独立于来源者/编译者的有效签章。顺序为可信认证 context → schema/size/token → CCG 编译与 span 验证 → 独立签章 → 授权/CAS/token 事务写入 → audit/projection。0.11.4 parser=None 走带来源标记的 RuleParser；新编译缺必需四槽报错。无 verifier token 的自报签章仅可 dry-run、apply 必须拒绝；条件/证据未定则 DEFER，不写正式记忆。提交结果 unknown 只能查原 token。

读取顺序：认证 → 当前授权 → 主体/策略代际/快照绑定 → ACL、敏感级和血缘过滤 → CCG/条件与显式时间轴判定 → 排序、分页、预算截断 → 返回 provenance 和 coverage。DEFER 阻止依赖其条件的确定结论；隐藏节点数不泄露。

Govern：逻辑遗忘、投影隐藏、正文物理擦除、备份到期、审计保留分开定义。未有后端证据不得宣称彻底删除。restore 不复活过期权限或失效凭据。

## 5. 可安装交付面

首发装配已裁定为可嵌入核心 API + 独立 MCP adapter；两者复用 host-neutral core/application contract。交付核心英文包、MCP server、DSH adapter、配置 schema/样例、安装/卸载、升级/回滚、健康探针、数据目录/权限说明、兼容矩阵和依赖/许可证清单。安装必须显式配置存储根和认证；默认不读旧库、不自动迁移、不监听未授权接口。包格式与 Windows 服务形态仍需安装验收确认。

## 6. 分期与退出门

| 阶段 | 退出条件 |
|---|---|
| D0 已确认的政策选择（非整套文档验收） | 已确认的政策：嵌入核心 + MCP adapter；CCG artifact 正式写入需独立令牌签章；普通非 CCG 不额外要求；按模块迁移。教程示例当前为厂家帮助页中的家用空调遥控器，不再把 NMPA 索引列为本轮教学候选。该政策选择不代表架构/API/迁移/教程整套通过；设计与迁移阶段门以 [1.0验收方案](<RUNTIME_ACCEPTANCE_1_0_ZH.md>) 为准 |
| D1 基线 | 固定 0.11.4 tag/commit/source hashes；能力逐项分类 |
| D2 契约 | 英文 schema/reference model、独立预期、反例和变异测试，不宣称生产 |
| D3 核心 | host-neutral core、可替换存储/认证端口，真实认证、持久化、并发/恢复证据 |
| D4 适配安装 | 干净环境安装、配置、启动、重启、升级、回滚、卸载及 DSH 集成实测 |
| D5 迁移试点 | 授权备份、只读差异、影子转换、回滚演练和使用者验收 |
| R1 发布 | 必需 C/R 门禁全绿、候选 SHA 绑定证据、内容/隐私与包门禁通过 |

## 7. 主要风险及后续范围

兼容漂移以固定基线和拒绝未知控制；跨宿主身份混淆由可信 adapter context 控制；部分提交放大由 token/fingerprint/receipt 控制；真实数据迁移先备份并需单独授权。Issue #1005 仍 OPEN，不得把 raw/derived 独立通道说成已实现。

后续范围：首发扩展能力仍按迁移矩阵逐项裁定；#1005 的外部 holdout 是宣称来源可信的前置证据。教程当前以厂家官方帮助页的空调遥控器按键说明为例（本轮抓取 2026-12-04；页面较大，读取在 10 万字符处截断，只采用已读到的按键表）。该示例只讲六要素怎么写、条件与不适用条件为何必须写，不外推其他机型或按键；医疗类示例已移出教程。
