# 单人格改造开工顺序

**1.1.0 开工必读**　每次先读[新任务树](docs/V4_ISSUE_TASKS.md)、[产品决定](docs/V4_PRODUCT_DECISIONS.md)、[24 个场景](docs/V4_REGRESSION.md)和[实测](docs/V4_CHECKS.md)。按 R0 至 R13 首个未通过项推进。旧 P 项只作历史对照，遇到身份、事项、权限与人格规则变化以本次确认为准。每项用独立 DSH 和合成资料实测，禁止本机模型、GPU 与并行压测。不得替人确认日常人格、变更真实配置、合并或发布。

每次开工必须读 [V4 工作任务树](docs/V4_TASKS.md)、[验收记录](docs/V4_CHECKS.md)、[功能基线](docs/V4_BASELINE.md) 和 [贡献约定](CONTRIBUTING.md)。V4 是方案号。

1. 在仓库根运行 `git status --short --branch` 和 `python -X utf8 -B scripts/v4_tasks.py`。先定位首个未完成项，核对当前提交与实测环境。
2. 先为该项确定正常例、反例和原有能力的对照，在隔离的合成资料上实施和复测。不得接入真实记忆或更换日常配置。
3. 仅将有对应实测结果的条目勾选，在验收页写入任务号、版本环境、命令、实际结果和边界。失败先记录并修复，未测保持空框。交接前重跑检查，说明下一步。
4. 发布前另跑 `python -X utf8 -B scripts/v4_tasks.py --strict` 和完整门禁。不得用阶段通过代替宿主实测、旧版回退、发布或用户数据迁移授权。
