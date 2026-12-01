# Issue #1–#4 验收映射（1.0）

本文件把 GitHub issue 的验收要求映射到当前 1.0 仓库的可复核证据。它区分规格/隔离证据与真实宿主能力，不把合成夹具或 CI 结果写成生产保证。

## 结论总表

| Issue | 当前判断 | 证据范围 | 仍然不能声称 |
|---|---|---|---|
| #1 记忆投毒/指令注入 | PASS（规格与隔离边界） | 正文封装、数据/控制通道分离、伪造边界拒绝和变异测试 | 真实宿主、真实 LLM 或跨进程执行面已证明安全 |
| #2 一库多写者 | PASS（隔离 shadow 状态契约） | writer_id、独立状态槽、句柄归属、过期/损坏 unknown、回执/审计归属、双进程测试 | 生产跨主机认证、接管、断电恢复或共享真实库已验收 |
| #3 规格治理与迁移 gate | PASS（机器门禁） | 验收注册表、spec/** 清单锁及前序摘要链、release gate、S0–S6 gate、变异测试 | S6 production_rollout 或 production/power 发布资格 |
| #4 UI 多语言表驱动重构 | BLOCK（源码不在本仓） | 当前 1.0 工作树没有 ui/minimal/payload/web/app.js 或对应 UI 测试 | UI 已重构；不关闭该 issue |

## #1：数据面不授予指令权限

- [安全模型边界](<SECURITY_MODEL.md#L39-L43>)明确：普通网页、文件、会话片段和工具返回值按数据处理；读取、摘要匹配、来源自报或核验通过不授予执行权限。
- [统一契约](<../framework/contracts.py>)把正文封装为 untrusted_markdown，拒绝伪造控制字符和普通写入声明 instruction authority。
- [隔离接收器](<../sandbox_runtime/source_boundary.py>)只交付不可变数据帧；数据帧不能代替控制 capability。
- [功能测试](<../tests/test_source_boundary.py>)覆盖四类来源、普通写入不能取得 instruction authority、坏记录不得部分交付。
- [变异测试](<../tests/test_source_boundary_mutations.py>)覆盖控制计数、数据交付、通道分离和摘要校验的单点失效。

复核命令：`python -X utf8 -m unittest discover -s tests -p "test_source_boundary*.py" -v`；完整门禁执行 `python -X utf8 scripts/check_all.py`。

边界：这些是规格/隔离行为证据。安全模型仍明确真实宿主、真实模型、跨进程信任根和生产执行面为 NOT_RUN；因此不能把本条解释为已证明抵抗真实提示注入。

## #2：多写者状态归属

- [安全模型边界](<SECURITY_MODEL.md#L45-L51>)禁止把共享状态戳当作某个实例的健康证明，并明确生产多写者状态归属尚未验收。
- [写者状态槽](<../shadow_runtime/writer_status.py>)按 writer_id 分槽，登记句柄、所有权摘要、序号和新鲜度；同 ID 重复登记、句柄错配、过期、未来时间、损坏和槽位串换均拒绝或返回 unknown。
- [写者测试](<../tests/test_writer_status.py>)覆盖两个写者共享根目录时的区分、所有权、过期、损坏和空身份拒绝。
- [回执/审计测试](<../tests/test_writer_receipt.py>)验证原始 writer_id 穿过重放、治理和审计；缺失或篡改会失败。

复核命令：`python -X utf8 -m unittest discover -s tests -p "test_writer*.py" -v`；Linux 进程实验和完整门禁提供额外证据。

边界：1.0 只对隔离 shadow 运行时声明上述契约，不宣称未经实例认证、接管或跨主机核验的一库多写者生产部署。

## #3：机器验收、规格锁和迁移 gate

- [验收状态](<../spec/acceptance.status.json>)是机器可读的 C01–C10/R01–R09 注册表；[release gate](<../scripts/release_gate.py>)拒绝无证据 PASS，并阻止未完成义务打 release marker。
- [完整 spec 树锁](<../scripts/spec_tree.py>)逐项 hash spec/**；[spec-tree lock](<../scripts/spec-tree.lock.json>)记录文件清单、SHA-256、前序摘要和变更理由；[前序反例](<../tests/test_spec_tree.py>)对缺失、篡改和降级到旧格式报错。
- [迁移 gate](<../scripts/migration_gate.py>)执行 S0–S6；S3/S4/S5 只使用固定合成夹具，S6 明确返回 BLOCK。
- [门禁测试](<../tests/test_release_gate.py>)、[验收变异测试](<../tests/test_acceptance_mutations.py>)和迁移测试覆盖错误状态、证据漂移、跳过测试和 gate 变异。

复核命令：`python -X utf8 scripts/release_gate.py`、`python -X utf8 scripts/spec_tree.py`、`python -X utf8 scripts/migration_gate.py`，以及完整 `python -X utf8 scripts/check_all.py`。

边界：production、power 和 S6 production_rollout 仍由门禁报告 BLOCK/NOT_RUN；本条证明机器判定存在，不证明生产发布资格。

## #4：UI 多语言表驱动

Issue #4 指向 ui/minimal/payload/web/app.js 及其 UI 测试，但当前 1.0 工作树目录索引没有 ui/，也没有该文件或对应测试。本次提交不添加来源不明的 UI 副本，不关闭该 issue；需在 UI 源码进入本仓或明确指定 UI 仓库后，按 issue 原有机械验收标准单独处理。

## 关闭规则

- #1、#2：按原议题允许的边界声明处理；隔离回归只提供补充证据，生产和真实宿主不视为通过。
- #3：检查器及前序反例、全量门禁和候选提交的 PR CI 通过后关闭；生产门禁不变。
- #4：保留 open，直到 UI 源码和对应测试可得并通过验收。
