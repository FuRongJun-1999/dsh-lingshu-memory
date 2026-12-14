## 三类抽象记忆隔离原型（研究投影）

本目录提供图书馆、日记、联系人三类语义视图的**合成数据隔离原型**，不连接产品存储或认证系统。字段契约仍是候选草案，不属于灵枢 1.0 API。

普通合成读取、日记和预算组合仅使用标准库。首次调用候选适配器时才加载随包提供的 Schema。运行完整专项测试前，请在虚拟环境中执行 `python -m pip install -e ".[isolated-memory]"`，安装 `jsonschema` 和日期时间校验组件 `rfc3339-validator`。缺少可选组件时，本地跳过 12 项适配器测试，调用适配器会明确报错。CI 安装两项依赖并先检查日期时间校验能力，再运行全部用例。

- [候选 JSON Schema](<../sandbox_runtime/记忆记录_schema_v0.1.json>)、[负例矩阵](<ISOLATED_MEMORY_CORE_NEGATIVE_CASES.md>)与[不变量追踪](<ISOLATED_MEMORY_CORE_INVARIANTS.md>)给出结构和局部可证伪判据。
- 原型测试：`python -X utf8 -B -m unittest discover -s tests -p test_isolated_memory_core.py -v`。完整安装后共 70 项，含嵌套布尔与数值区分、非法记录类型、无效日期和普通事件冒充更正等反例。
- Schema 检查：`python -X utf8 -B sandbox_runtime/verify_schema_v0_1.py`；预期 3 个正例通过、16 个负例拒绝。`sandbox_runtime/refine_schema_v0_1.py` 会按候选定义更新派生 Schema；确认输出可重复时报告 unchanged。
- 设计边界及未决事项见[echo 验收页](<ISOLATED_MEMORY_CORE_ECHO.md>)。

**限制：** 这些结果只证明本仓合成内存路径的局部行为，不证明生产集成、身份认证、授权、联系人实体治理、持久化、物理删除、跨库恢复或掉电安全。
