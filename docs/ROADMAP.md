# 长期路线

**M6 前的身份评审提案** · [ADR-0006](<adr/0006-identity-assurance.md>) 依次验证密码与密钥接入、画像及自述治理、防冒用效果与回退。当前仅有隔离决策模型，不改变下表状态。

| 里程碑 | 退出条件 | 状态 |
|---|---|---|
| M0公开起点 | 新仓、MIT、章程、来源、边界 | complete |
| M1规格闭环 | 五项处置、结构化规则、模型、独立样例与变异 | complete（规格工具限定范围） |
| M2独立复核 | 安全/恢复/测试复核，高风险修正或阻断 | complete（非形式证明） |
| M3公开验证 | 跨平台CI、文档/索引/隐私检查，证据绑定commit | complete（首批84c1b75四矩阵通过） |
| M4运行时设计 | 事务、认证、日志、并发、平台协议 | complete（统一api_v2/response_full契约、core 0.2.0、MD+JSON原子协议与平台持久化探针已落地；真实认证尚未接入） |
| M5影子实现 | 合成隔离库，运行时FAIL/PASS证据 | complete（shadow_runtime 纯文本MD真源+JSON索引；token-scoped intent以manifest为process-crash提交判定，前滚/回滚覆盖Write与Govern；隔离故障/变异测试通过。非多文件原子、非掉电或生产WAL；生产接入与真实认证仍pending） |
| M6迁移试点 | 授权备份、回滚与真实验收，不自动执行 | pending |

后续队列：完整records输出与错误码；旧action/参数逐项映射（顶层39+5候选已列）；条件语言与旧时间精度显式转换（保真载体已建）；策略索引快照原子性（输出绑定纯谓词已建）；token唯一性；审计与删除保留期（资格矩阵已建，物理清理未实现）；MCP/DSH兼容清单；VM故障设施。
状态只在实测后更新，保留未知与未执行，不把首批工具绿表述为重构结束。

新增[上下文C0-C5](<CONTEXT_LOOP.md>)：同仓DSH先行，当前C0契约与[隔离存储C1](<CONTEXT_STORE.md>)已建立；[C2隔离动作环](<CONTEXT_ACTION_LOOP.md>)本地已验证；[C3归一化事件重放](<CONTEXT_REPLAY.md>)本地已验证；[C4固定合成基准](<CONTEXT_BENCHMARK.md>)已实测；[C5隔离闭环验收](<CONTEXT_ACCEPTANCE.md>)已实跑通过，不代表通用生产M5完成。

阶段封版与自指验证见[自指迭代与分阶段封版协议](<SELF_ITERATION_VALIDATION.md>)（proposal）：stage-0 仅定义流程与独立性分级，未改变 core 版本、release gate 或生产资格。
