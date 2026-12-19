# 能力三态表（生成）

> 由 `scripts/capability_tri_state.py` 从 `spec/capability_graph.json` 生成，`tests/test_capability_tri_state.py` 守漂移。
> 本表只描述**代码位置**与**测试覆盖**，不构成发布资格；发布资格以 `docs/ACCEPTANCE.md` 与 `scripts/release_gate.py` 为准。

## 汇总

| 项 | 值 |
|---|---|
| 能力总数 | 53 |
| 隔离实现（isolated） | 47 |
| 跨层依赖（dependency，无独立入口） | 6 |
| 无独立入口 | 6 |
| 无同名测试 | 5 |

## 明细

| 能力 | 状态 | 入口 | 入口存在 | 实现文件数 | 有同名测试 |
|---|---|---|---:|---:|---|
| `read.get` | isolated | `framework/read_get.py` | 是 | 3 | 是 |
| `policy.read` | dependency | （无） | 否 | 10 | 是 |
| `condition.time` | dependency | （无） | 否 | 7 | 是 |
| `snapshot.body` | dependency | （无） | 否 | 9 | 是 |
| `read.search` | isolated | `framework/read_search.py` | 是 | 7 | 是 |
| `write.token` | isolated | `framework/write_token.py` | 是 | 4 | 是 |
| `govern.recovery` | isolated | `framework/govern.py` | 是 | 3 | 否 |
| `context.recall` | isolated | `framework/context_recall.py` | 是 | 5 | 是 |
| `transaction.storage` | dependency | （无） | 否 | 25 | 否 |
| `recovery.plan` | isolated | `framework/recovery_plan.py` | 是 | 6 | 否 |
| `context.synthetic_port` | dependency | （无） | 否 | 1 | 否 |
| `verify.proof` | isolated | `framework/verification.py` | 是 | 4 | 是 |
| `status.current` | isolated | `framework/read_status.py` | 是 | 2 | 是 |
| `edges.visible` | isolated | `framework/read_edges.py` | 是 | 2 | 是 |
| `stg.time_relation` | isolated | `framework/time_relation.py` | 是 | 2 | 是 |
| `stg.timeline` | isolated | `framework/read_timeline.py` | 是 | 2 | 是 |
| `stg.anchors` | isolated | `framework/time_anchors.py` | 是 | 2 | 是 |
| `stg.time_check` | isolated | `framework/time_consistency.py` | 是 | 2 | 是 |
| `stg.state_chain` | isolated | `framework/state_chain.py` | 是 | 1 | 是 |
| `state.event` | isolated | `shadow_runtime/state_event_port.py` | 是 | 1 | 是 |
| `state.lease` | isolated | `framework/state_lease.py` | 是 | 2 | 是 |
| `audit.evidence` | isolated | `framework/evidence_audit.py` | 是 | 2 | 是 |
| `route.candidates` | isolated | `framework/route_candidates.py` | 是 | 2 | 是 |
| `help.conditions` | isolated | `framework/capability_help.py` | 是 | 1 | 是 |
| `task.progress` | isolated | `framework/task_progress.py` | 是 | 2 | 是 |
| `ref.source` | isolated | `framework/source_ref.py` | 是 | 1 | 是 |
| `index.document_sections` | isolated | `framework/document_sections.py` | 是 | 1 | 是 |
| `index.python_declarations` | isolated | `framework/python_declarations.py` | 是 | 1 | 是 |
| `source.snapshot` | dependency | （无） | 否 | 1 | 否 |
| `recent.window` | isolated | `framework/recent_window.py` | 是 | 1 | 是 |
| `session.resume` | isolated | `framework/session_resume.py` | 是 | 1 | 是 |
| `causal.path` | isolated | `framework/causal_path.py` | 是 | 1 | 是 |
| `protect.current_flags` | isolated | `framework/protection_check.py` | 是 | 1 | 是 |
| `goal.visible_list` | isolated | `framework/goal_list.py` | 是 | 1 | 是 |
| `link.lineage` | isolated | `framework/read_lineage.py` | 是 | 1 | 是 |
| `evolution.condition_history` | isolated | `framework/condition_history.py` | 是 | 1 | 是 |
| `review.records` | isolated | `framework/review_records.py` | 是 | 1 | 是 |
| `consistency.exact_conditions` | isolated | `framework/condition_conflict.py` | 是 | 1 | 是 |
| `export.locator_manifest` | isolated | `framework/export_locators.py` | 是 | 1 | 是 |
| `scrub.verification_age` | isolated | `framework/verification_age.py` | 是 | 1 | 是 |
| `identity.profile_refs` | isolated | `framework/identity_profile.py` | 是 | 1 | 是 |
| `self_state.card` | isolated | `framework/self_state_card.py` | 是 | 1 | 是 |
| `metacognition.calibration` | isolated | `framework/calibration_report.py` | 是 | 1 | 是 |
| `info.index_observations` | isolated | `framework/index_info.py` | 是 | 1 | 是 |
| `theory.declaration_check` | isolated | `framework/theory_declaration.py` | 是 | 1 | 是 |
| `sustain.heartbeat_status` | isolated | `framework/heartbeat_status.py` | 是 | 1 | 是 |
| `ingest.event_preview` | isolated | `framework/ingest_preview.py` | 是 | 1 | 是 |
| `maintain.propagation_preview` | isolated | `framework/propagation_preview.py` | 是 | 1 | 是 |
| `whitebox.readback_probe` | isolated | `framework/whitebox_probe.py` | 是 | 1 | 是 |
| `insight.decided_rate` | isolated | `framework/insight_rate.py` | 是 | 1 | 是 |
| `predict.feedback_stats` | isolated | `framework/prediction_stats.py` | 是 | 1 | 是 |
| `consolidate.promotion_preview` | isolated | `framework/promotion_preview.py` | 是 | 1 | 是 |
| `ccg.review_preview` | isolated | `framework/ccg_review_preview.py` | 是 | 1 | 是 |

## 无独立入口的依赖项

以下能力没有单独入口文件，实现在依赖模块中；这是结构选择，不是缺口，但发布说明不得把它当作独立 API。

- `policy.read`：framework/model.py, framework/scalars.py, framework/security.py
- `condition.time`：framework/conditions.py, framework/contracts.py, framework/migration.py
- `snapshot.body`：framework/read_get.py, shadow_runtime/store.py
- `transaction.storage`：lingshu/adapters/durability.py, shadow_runtime/audit.py, shadow_runtime/store.py
- `context.synthetic_port`：sandbox_runtime/store.py
- `source.snapshot`：framework/source_snapshot.py

