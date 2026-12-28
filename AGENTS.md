# 单人格改造开工顺序

每次开工必须读 [V4 工作任务树](docs/V4_TASKS.md)、[验收记录](docs/V4_CHECKS.md)、[功能基线](docs/V4_BASELINE.md) 和 [贡献约定](CONTRIBUTING.md)。V4 是方案号。

1. 在仓库根运行 `git status --short --branch` 和 `python -X utf8 -B scripts/v4_tasks.py`。先定位首个未完成项，核对当前提交与实测环境。
2. 先为该项确定正常例、反例和原有能力的对照，在隔离的合成资料上实施和复测。不得接入真实记忆或更换日常配置。
3. 仅将有对应实测结果的条目勾选，在验收页写入任务号、版本环境、命令、实际结果和边界。失败先记录并修复，未测保持空框。交接前重跑检查，说明下一步。
4. 发布前另跑 `python -X utf8 -B scripts/v4_tasks.py --strict` 和完整门禁。不得用阶段通过代替宿主实测、旧版回退、发布或用户数据迁移授权。
