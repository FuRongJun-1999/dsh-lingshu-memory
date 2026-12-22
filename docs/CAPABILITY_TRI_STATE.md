# 历史能力图在现行源码中的位置（生成）

> 旧运行时及专属用例已固定到 [研究快照](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。入口存在和同名测试两列仅统计当前主线。

> 由 `scripts/capability_tri_state.py` 从 `spec/capability_graph.json` 生成，`tests/test_capability_tri_state.py` 守漂移。
> 本表只描述**代码位置**与**测试覆盖**，不构成发布资格；发布资格以 `docs/ACCEPTANCE.md` 与 `scripts/release_gate.py` 为准。

## 汇总

| 项 | 值 |
|---|---|
| 能力总数 | 53 |
| 隔离实现（isolated） | 47 |
| 跨层依赖（dependency，无独立入口） | 6 |
| 无独立入口 | 7 |
| 无同名测试 | 48 |

## 明细

| 能力 | 状态 | 入口 | 入口存在 | 实现文件数 | 有同名测试 |
|---|---|---|---:|---:|---|
| `read.get` | isolated | `framework/read_get.py` | 是 | 3 | 否 |
| `policy.read` | dependency | （无） | 否 | 10 | 是 |
| `condition.time` | dependency | （无） | 否 | 7 | 是 |
| `snapshot.body` | dependency | （无） | 否 | 9 | 否 |
| `read.search` | isolated | `framework/read_search.py` | 是 | 7 | 否 |
| `write.token` | isolated | `framework/write_token.py` | 是 | 4 | 否 |
| `govern.recovery` | isolated | `framework/govern.py` | 是 | 3 | 否 |
| `context.recall` | isolated | `framework/context_recall.py` | 是 | 5 | 是 |
| `transaction.storage` | dependency | （无） | 否 | 26 | 否 |
| `recovery.plan` | isolated | `framework/recovery_plan.py` | 是 | 6 | 否 |
| `context.synthetic_port` | dependency | （无） | 否 | 1 | 否 |
| `verify.proof` | isolated | `framework/verification.py` | 是 | 4 | 是 |
| `status.current` | isolated | `framework/read_status.py` | 是 | 2 | 否 |
| `edges.visible` | isolated | `framework/read_edges.py` | 是 | 2 | 否 |
| `stg.time_relation` | isolated | `framework/time_relation.py` | 是 | 2 | 否 |
| `stg.timeline` | isolated | `framework/read_timeline.py` | 是 | 2 | 否 |
| `stg.anchors` | isolated | `framework/time_anchors.py` | 是 | 2 | 否 |
| `stg.time_check` | isolated | `framework/time_consistency.py` | 是 | 2 | 否 |
| `stg.state_chain` | isolated | `framework/state_chain.py` | 是 | 1 | 否 |
| `state.event` | isolated | `shadow_runtime/state_event_port.py` | 否 | 1 | 否 |
| `state.lease` | isolated | `framework/state_lease.py` | 是 | 2 | 否 |
| `audit.evidence` | isolated | `framework/evidence_audit.py` | 是 | 2 | 否 |
| `route.candidates` | isolated | `framework/route_candidates.py` | 是 | 2 | 否 |
| `help.conditions` | isolated | `framework/capability_help.py` | 是 | 1 | 是 |
| `task.progress` | isolated | `framework/task_progress.py` | 是 | 2 | 否 |
| `ref.source` | isolated | `framework/source_ref.py` | 是 | 1 | 否 |
| `index.document_sections` | isolated | `framework/document_sections.py` | 是 | 1 | 否 |
| `index.python_declarations` | isolated | `framework/python_declarations.py` | 是 | 1 | 否 |
| `source.snapshot` | dependency | （无） | 否 | 1 | 否 |
| `recent.window` | isolated | `framework/recent_window.py` | 是 | 1 | 否 |
| `session.resume` | isolated | `framework/session_resume.py` | 是 | 1 | 否 |
| `causal.path` | isolated | `framework/causal_path.py` | 是 | 1 | 否 |
| `protect.current_flags` | isolated | `framework/protection_check.py` | 是 | 1 | 否 |
| `goal.visible_list` | isolated | `framework/goal_list.py` | 是 | 1 | 否 |
| `link.lineage` | isolated | `framework/read_lineage.py` | 是 | 1 | 否 |
| `evolution.condition_history` | isolated | `framework/condition_history.py` | 是 | 1 | 否 |
| `review.records` | isolated | `framework/review_records.py` | 是 | 1 | 否 |
| `consistency.exact_conditions` | isolated | `framework/condition_conflict.py` | 是 | 1 | 否 |
| `export.locator_manifest` | isolated | `framework/export_locators.py` | 是 | 1 | 否 |
| `scrub.verification_age` | isolated | `framework/verification_age.py` | 是 | 1 | 否 |
| `identity.profile_refs` | isolated | `framework/identity_profile.py` | 是 | 1 | 否 |
| `self_state.card` | isolated | `framework/self_state_card.py` | 是 | 1 | 否 |
| `metacognition.calibration` | isolated | `framework/calibration_report.py` | 是 | 1 | 否 |
| `info.index_observations` | isolated | `framework/index_info.py` | 是 | 1 | 否 |
| `theory.declaration_check` | isolated | `framework/theory_declaration.py` | 是 | 1 | 否 |
| `sustain.heartbeat_status` | isolated | `framework/heartbeat_status.py` | 是 | 1 | 否 |
| `ingest.event_preview` | isolated | `framework/ingest_preview.py` | 是 | 1 | 否 |
| `maintain.propagation_preview` | isolated | `framework/propagation_preview.py` | 是 | 1 | 否 |
| `whitebox.readback_probe` | isolated | `framework/whitebox_probe.py` | 是 | 1 | 否 |
| `insight.decided_rate` | isolated | `framework/insight_rate.py` | 是 | 1 | 否 |
| `predict.feedback_stats` | isolated | `framework/prediction_stats.py` | 是 | 1 | 否 |
| `consolidate.promotion_preview` | isolated | `framework/promotion_preview.py` | 是 | 1 | 否 |
| `ccg.review_preview` | isolated | `framework/ccg_review_preview.py` | 是 | 1 | 否 |

## 无独立入口的依赖项

以下能力没有单独入口文件，实现在依赖模块中；这是结构选择，不是缺口，但发布说明不得把它当作独立 API。

- `policy.read`：framework/model.py, framework/scalars.py, framework/security.py
- `condition.time`：framework/conditions.py, framework/contracts.py, framework/migration.py
- `snapshot.body`：framework/read_get.py, shadow_runtime/store.py
- `transaction.storage`：lingshu/adapters/durability.py, shadow_runtime/audit.py, shadow_runtime/store.py
- `context.synthetic_port`：sandbox_runtime/store.py
- `state.event`：shadow_runtime/state_event_port.py
- `source.snapshot`：framework/source_snapshot.py

