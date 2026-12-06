# 代码功能接口说明（给 AI 与开发者）

读者：需要按接口调用、或需要判断"能不能调用"的 AI / 开发者。
本文件讲签名、输入输出、错误与顺序；给普通读者的原理讲解见使用教程。

状态：提案。除隔离的 CCG 兼容参考边界（framework/ccg_compat.py 与其测试）外，下述运行时函数均未实现，不可作为当前服务调用。带"上游实测"的签名与错误码，已对 dsh-memory v0.11.4 固定提交 bc324df921cba3ebb72cc0852e3742dc633c81f2 的源码核对。

## 1. 调用总则

- 每个请求走一个信封：api_version、request_id、caller_token、operation、payload、ccg。
- 身份不由 payload 自报：可信入口单独注入 tenant_id、principal_id、clearance、auth_epoch、policy_generation、auth_method、expires_at。
- 拒绝重复键、未知字段、超限大小与超深嵌套。
- token 与请求语义指纹绑定；同一 token 换内容即拒；提交结果未知时只能用原 token 查回执。
- 结果只有三种：ok、error、unknown。unknown 不等于"没有"。

## 2. 条件写入的三段函数（上游实测签名）

~~~text
compile_dialog(dialog, node_id, actor, *, marks=None, slots=None,
               parser=None, strict_spans=True, cg=None) -> CompileResult
attest(node_id, verdict, verifier, compiled_by, *, slot_corrections=None,
       evidence="", cg=None, ledger=True, verifier_token="") -> AttestResult
link(compiled, attestation, *, cg=None, apply=False, actor="", basis="") -> LinkResult
~~~

- compile_dialog：只编译不落盘。dialog、node_id、actor 任一为空即报 E001–E003；显式 marks/slots 在 strict_spans=True 时同样要过"值必须是原文子串"的名实门；缺槽报 E020；槽值非法报 E021。
- attest：验证方必须不是编译方，自证报 E041；verdict 非 ACCEPT 报 E042；未带可校验 verifier_token 的签章标为自报，link(apply=True) 时按 E052 拒绝落库。
- link：默认 apply=False 即演练；apply=True 需要有效签章、写入者身份、目标修订匹配，并由宿主执行比对后写入与审计。

## 3. 读写与治理（1.0 提案，未实现）

~~~text
create_record(caller_token, operation, node_id, expected_revision, record, durability_request)
modify_record(...)            # 必须精确匹配 expected_revision，不自动合并
get_record(...) / search_records(...) / expand_record(...) / recall_context(...)
forget_record(...) / restore_record(...) / correct_revision(...) / change_policy(...)
attest_verification(...) / get_receipt(...) / run_self_check(...)
~~~

- record 字段：content、content_kind、source_attribution{source_kind, source_id}、declared_sensitivity、reader_ceiling、condition_space、bitemporal、ccg_artifact。
- source_attribution.source_kind 闭集为 human / agent / tool / document（冻结 schema），表示归因载体，不代表可信度；raw / derived / unknown 属来源质量维度，尚未进入冻结 schema。
- 读面顺序：认证 → 当前授权 → 主体/策略代际/快照绑定 → 权限、敏感级、血缘过滤 → 条件与时间判定 → 排序、分页、预算截断。
- 回执只证操作发生过，不授予正文读取权。

## 4. 条件结构（CCG）

- 六行：功能名、生效条件、子功能、执行、验证方式、不适用条件。
- 四个槽：observation_position、time_window、observation_tool、existence_constraint；缺任一不构成生效条件（E020）。
- 全时窗哨兵为 0 到 9999999999；解析器在未取到具体日期时回落该区间并标 synthetic="full_time_window"，不得当作人声明的日期。
- 双时间轴：observed 与 effective 分开；旧 time_window 原值独立保真，不猜轴。

## 5. 错误码

- 上游编译/签章：E001 缺对话源、E002 缺目标、E003 缺主体、E004 源不可读、E010 引用定位失败、E011 值捏造、E020 四槽不全、E021 槽值非法、E030 验证基底非法、E040 无签章、E041 自证、E042 未通过、E052 无凭据签章。
- 1.0 提案：INVALID_ARGUMENT、AUTH_REQUIRED、NOT_FOUND_OR_DENIED、CONDITION_DEFERRED、CCG_COMPILE_REJECTED、ATTESTATION_REQUIRED、SELF_ATTESTATION、REVISION_CONFLICT、TOKEN_PAYLOAD_CONFLICT、RECOVERY_UNCERTAIN、POLICY_CHANGED、SNAPSHOT_EXPIRED、INTEGRITY_FAILURE。
- 建议：调用方按错误码分支，不要按文本匹配。

## 6. 禁止事项

- 不得把 DEFER 当允许；不得把 unknown 当不存在；不得用摘要冒充原文。
- 不得先排序截断再鉴权；不得让 payload 覆盖身份；不得伪造签章或自证通过。
- 不得声称未实现的函数可用；发布前必须过门禁，生产必需项为 NOT_RUN 时只能标预览。

版本：v0.2（随设计包更新）。函数签名以固定提交源码与冻结契约为准，本文不构成实现承诺。
