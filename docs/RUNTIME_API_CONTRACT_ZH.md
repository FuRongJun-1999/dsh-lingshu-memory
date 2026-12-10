# 灵枢 1.0 核心功能接口契约（提案）

状态：设计包已获用户整体确认；本接口仍为未实现提案，不是当前可调用服务。实现阶段受M1基线映射和验收阶段门约束。教程示例按用户指示改用家用空调遥控器说明书，原理讲解见使用教程，函数级说明见 CODE_INTERFACE_SPEC_ZH.md。接口未纳入 spec/core.json 或冻结锁，除隔离 CCG 兼容参考边界外尚未实现，不可作为当前服务调用。未实现接口中的“必须/不得”是目标契约。基线见 RUNTIME_MODULE_ARCHITECTURE_ZH.md。 验收层次与阶段阻断条件见 [1.0运行时验收方案](<RUNTIME_ACCEPTANCE_1_0_ZH.md>)。

## 1. 统一调用与响应

每个调用使用 Envelope(api_version, request_id, caller_token, operation, payload, ccg)。可信入口独立注入 CallContext(tenant_id, principal_id, clearance, auth_epoch, policy_generation, auth_method, expires_at)。payload 不得覆盖该 context。拒绝重复 JSON key、未知字段、超限大小和嵌套。token scope 与请求完整语义 fingerprint 绑定；同 token 不同 fingerprint 拒绝；提交 unknown 时查询原 token。

响应 Envelope(api_version, request_id, outcome=ok/error/unknown, result, error, evidence_refs)。unknown 不等于 absent。error 使用 error_code + next_action，不使用含糊 retryable。拒止/非 ok 响应不含正文 records。

## 2. 功能接口面

### Write.create / Write.modify

输入 caller_token、operation、node_id、expected_revision、record(content, content_kind, source_attribution{source_kind,source_id}, declared_sensitivity, reader_ceiling, condition_space, bitemporal, ccg_artifact)、durability_request。冻结 schema 中 source_attribution.source_kind 的闭集是 human/agent/tool/document，表示归因载体/主体，不表示质量或可信度。若 1.0 需要 raw/derived/unknown 来源质量、derived_from 父 revision/hash 等 provenance 质量维度，必须作为独立扩展先版本化 schema/API、定义默认与互操作规则并补独立测试；不得重用 source_kind，也不得把尚未冻结的扩展字段写成当前 API 必需输入。modify 必须精确匹配 expected_revision，不自动合并；reader_ceiling 不超过调用方授权；文本命令仍是数据。普通非 CCG 记录不要求 CCG 签章，但仍需通过来源、权限、schema 与事务验证。凡携带 CCG artifact 的正式写入必须有编译者/来源者之外的有效 verifier token 签章，否则仅可 dry-run 或 DEFER，不可 apply。输出 historical_receipt(commit_status, token_scope_ref, fingerprint, node_id, revision, content_sha, durability_actual, audit_state) 与 projection_state。

### Read.get / Read.search / Read.expand / Context.recall

输入 kind、node_id 或 query、depth、limit、cursor、snapshot_ref、condition_query、显式 time_axis、include_provenance、budget。先当前 ACL/敏感级/来源过滤，再条件/时间，再排序、分页和预算截断。输出 records[{record_ref, content, source_attribution{source_kind,source_id}, provenance, ccg, applicability}]、snapshot_ref、policy_generation、coverage{certified,gaps,raw_available,truncated}、next_cursor。cursor 绑定 tenant/principal/query/snapshot/policy generation；权限变化需重新授权。游标不是凭证：它只固定续页位置与绑定，不授予任何记录——每一页都按当次上下文逐条过滤，伪造续页位置只能移动调用方本就可见结果集的起点。绑定摘要不带密钥，因此能重建绑定值的调用方可自行重算（含签发过期时刻），过期时间是给守规客户端的软边界，不是安全边界；越权由逐条授权保证，不由游标保证。coverage 只表示契约定义的来源/覆盖条件，不代表事实绝对真实。

### Govern.forget / restore / correct_revision / change_policy

输入 caller_token、action、node_id、expected_revision、reason、action_payload。均需当前授权、版本比较与审计。forget 默认是治理事件，不承诺物理清除备份/审计；未实现擦除时必须准确报告范围。restore 不复活过期权限/核验。correct_revision 不得静默降密扩权。

### Verify.attest / Read.receipt / SelfCheck.run

attest 绑定目标 revision/hash、scope、method、credential、verified_at，核验者独立于来源者/编译者；正文改变使旧核验失效。receipt 先检查当前回执权，再回放结果；该权限不等于正文读取权。SelfCheck 返回各判据 PASS/FAIL/NOT_RUN、证据摘要、候选 commit、环境、范围、限制和复核者；必需项 NOT_RUN 阻断对应发布，不得按检查 ID 伪造 PASS。

## 3. CCG 条件化语法接口

### 0.11.4 编译端基线

固定源码 md_cg/ccgc.py 的 v0.11.4 commit bc324df921cba3ebb72cc0852e3742dc633c81f2。公开接口 compile_dialog(dialog,node_id,actor,marks=None,slots=None,parser=None,strict_spans=True,cg=None)，结果包含 success、node_id、actor、六行 lines、slots、spans、sources、errors、warnings、verdict。随后 attest(node_id,verdict,verifier,compiled_by,...,verifier_token)，再 link(compiled,attestation,cg,apply=False,actor,basis)。精确 API 与行为仍须用固定提交源码和测试核对，不能只依赖本文摘要。

适配器的 CompileResult 闭集校验：success 必须是严格布尔值，并且等价于 errors 为合法 List[str] 且为空；每个结果都必须提供结构正确的 verdict 字典，passed 严格布尔且与适配器计算的编译态一致，authority=VERIFICATION_UNIT，reason 为非空字符串。成功结果还必须 requires_attestation=True；失败早退可以不带该键，但若带必须为 True。来源 _src_kind 只接受 explicit/parser/rule。字段形状或一致性错误统一失败关闭，禁止签章；这些规则约束的是适配器对固定上游结果的验收，并不构成对编译器、verifier 或密钥服务本身的信任证明。

1.0 ccg_compat 接口：

    compile(dialog, node_ref, compiler_principal, explicit_marks?, explicit_slots?, parser?, strict_spans=true)
      -> CompileArtifact(six_marks, source_slots, spans, source_kinds, warnings, errors, source_hash)
    attest(artifact_ref, verdict, verifier_credential, evidence, target_revision)
      -> Attestation(artifact_hash, target_revision, verifier_id, signed_token, evidence_hash)
    link(artifact_ref, attestation_ref, apply=false|true, expected_revision, caller_token)
      -> dry-run result | Write receipt

attest 必须调用宿主受信签章服务，产出绑定 artifact hash、node/revision 与 evidence hash 的不透明签名令牌；仅验证身份的回调不算签章。apply 前须提供原 evidence、独立验签并重新匹配 evidence hash、artifact、目标 revision 和 verifier；签章必须由本机/远端密码学服务验证，不接受仅比较自报字符串的适配器。此参考层不自行实现密钥存储或密码算法。六要素必全；生效条件只由完整条件空间合成。缺跨度、伪造值、必需四槽缺失、源不可读需失败/拒止；strict_spans 默认开启，豁免有理由并留痕；DEFER 不签章；编译者不得自证；无可验证签名的断言不得 apply；link 默认 dry-run。apply 必须调用 1.0 Write/Govern 授权、CAS、审计，不得旁路事务。

### 上游四槽到 1.0 条件候选的映射

上游字段名为 observation_position、time_window、observation_tool、existence_constraint；显示标签为载体/位置、时间、方法、约束。

| 0.11.4 槽 | 1.0 保留/候选处理 | 限制 |
|---|---|---|
| observation_position | 保真源槽；待评审映射到 carrier | 原键、值、来源、span 全部留存；字段名相似不证明语义等价 |
| observation_tool | 保真源槽；待评审映射到 method | 保留精确文本；映射策略需版本化，不按近义词扩权 |
| existence_constraint | 保真源槽；待评审映射到 existence | 保留源值及哨兵；“无/不适用”不得擅转 unknown 或 unrestricted |
| time_window | 保真 legacy CCG 条件 | 显式值、full_time_window 与 synthetic 来源均保留；不得映射 observed/effective |

v0.11.4 compile_dialog 对新候选执行四源槽完整性检查；缺必需槽会产生编译错误。默认 RuleParser 在对话未识别具体日期时会补入 time_window=[0,9999999999]，并标记 synthetic=full_time_window；parser=None 会走此内生规则路径，而非“缺 parser 就自动 DEFER”。迁移必须保留 synthetic 来源，不将其改写为用户显式声明。三个语义槽到 1.0 carrier/method/existence 只是待评审候选映射，不构成等价证明；“无/不适用”等哨兵按固定版本判例处理。历史记录缺字段可保存 unknown/DEFER，但不改变新编译规则。

1.0 同时保留 legacy_ccg{source_slots, synthetic, source_hash, spans, mapping_version} 作为兼容条件证据；它与新 ConditionSpace（carrier/method/existence + attributes）并存。CCG 来源条件求值和 1.0 observed/effective 双时间轴是两类独立判定：CCG time_window 不可变成任一 bitemporal 轴；新两轴必须各有来源、区间端点和精度。结构条件沿用 ADR-0005：已知矛盾 NO_MATCH；无矛盾但有 unknown/缺键 DEFER；显式满足才 MATCH。条件文字不 eval，也不授予权限。

### CCG 六要素到接口角色

| CCG | 契约角色 |
|---|---|
| 功能名 | signature（签名）/ operation 签名 |
| 生效条件 | precondition，由完整 condition_space 合成 |
| 子功能 | dependency（依赖）；@node_id 才是跨节点 depends_on |
| 执行 | invocation（调用）与副作用 |
| 验证方式 | postcondition（后置条件）+ tests/evidence |
| 不适用条件 | rejection_domain（拒绝域） |

## 4. CCG 六要素记录模板（说明用，不是已编译记录）

以下仅示意 CCG 六行契约，不声称文本可独立编译。真实 compile 仍需要原始对话、四源槽、字段 span、artifact hash 和独立验证凭据。

    # 功能名：登记药品说明书字段
    # 生效条件：收到与说明书来源及版本匹配的可核验原文
    # 子功能：登记来源；抽取药品名称、用途、用法、成分、反应、禁忌；核验来源状态
    # 执行：保存说明书原句、字段定位、来源 URL 和核验状态；未知内容保留 DEFER
    # 验证方式：独立复核字段与同一版官方说明书一致；来源、revision 和 hash 可读回
    # 不适用条件：原文不可读、来源版本不明、产品身份不符、问题要求个体化用药建议

该样例不是已编译或签章的 CCG 记录。

## 5. 说明书字段映射示例（遥控器按键表）

仅作结构化记录教学，不是产品操作手册，也不代表任何机型行为。示例取自厂家官方帮助页上的智能空调柜机遥控器说明：本轮抓取 2026-12-04，响应在 10 万字符处被截断，只采用已读到的按键表部分，不外推其他机型或按键。

| 字段用途 | 契约字段 | 可核验样例 |
|---|---|---|
| 设备身份（教学字段映射，非冻结 API 字段） | `device_name`、`label_scope` | 鸿蒙智选 美的智能空调 鸿蒙全面风 Pro（柜机）遥控器 |
| 按键与功能（教学字段映射） | `control_spec` | 开关键；模式键循环自动、制冷、抽湿、制热、送风；上下调节键可调 16.0～30.0℃，短按 0.5℃、长按 1℃ |
| 生效条件（教学字段映射） | `conditions` | 遥控器对准室内机信号接收窗、距离 8 米以内、空调已通电 |
| 限制条件（教学字段映射） | `limitations` | 送风模式下温度不可调节；按温度键无效 |
| 来源（教学字段映射） | `source_attribution` | 厂家官方帮助页；本轮抓取 2026-12-04；截断响应，仅采用已读按键表 |

以上仅是教学字段映射，不表示这些字段已进入冻结 API。冻结 schema 的 `source_attribution.source_kind` 闭集为 `human` / `agent` / `tool` / `document`；本例页面来源可标为 `document`，`source_id` 指向该帮助页地址。此归因只说明来源类别，不认证事实真伪。页面地址、抓取时间、响应截断情况可作示例级 provenance 附注；若需成为运行时字段，须先版本化 schema/API 并补独立测试。来源归因与 `raw/derived/unknown` 质量维度分开，后者仍是 migration issue #1005 要求验收的来源质量概念，不是冻结 `source_kind` 枚举。本例的“限制条件”一行正是六要素里的“不适用条件”：缺了它，用户会在送风模式下按温度键而误判设备故障。

## 6. 错误与版本

INVALID_ARGUMENT：修正 schema；AUTH_REQUIRED / NOT_FOUND_OR_DENIED：重新认证或停止且不泄露存在性；CONDITION_DEFERRED：补可核验证据或维持未决；CCG_COMPILE_REJECTED：依错误修复，不绕闸；ATTESTATION_REQUIRED / SELF_ATTESTATION：独立复核；REVISION_CONFLICT：重新授权读取；TOKEN_PAYLOAD_CONFLICT：停止且不换 token 重写；RECOVERY_UNCERTAIN：查同 token；POLICY_CHANGED / SNAPSHOT_EXPIRED：新查询；INTEGRITY_FAILURE：隔离并核验恢复。

用户裁定：带 CCG artifact 的正式写入必须独立令牌签章；普通非 CCG 记忆仍可在其独立来源/权限/事务校验后写入。所有 API、condition_mapping_version、CCG artifact 与 cursor schema 显式版本化。未知版本不得猜解；本文仍是设计契约，不能当作现有服务接口。