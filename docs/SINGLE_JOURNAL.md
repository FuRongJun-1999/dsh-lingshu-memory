# 统一账本与旧库导入

## 选一个目录

当前主线使用单人本地明文工作台。桌面打开已有资料库，命令行和 Codex 都填写同一绝对路径，项目和所有者也要一致。默认是 local 和 owner。未选资料库的内存演示不会保存。已经在用工作台的人无需迁移。已发布的旧安装包不会自动更新。

```mermaid
flowchart LR
  A[桌面工作台] --> K[内核与文件适配器]
  B[命令行] --> K
  C[Codex 按事项只读] --> K
  K --> J[(工作台账本)]
  D[已停写的旧库] --> S[副本自检与原文回读]
  S --> P{计划一致且用户确认}
  P -->|是| K
  P -->|否| X[停止]
```

在当前源码根目录用专用环境安装 `python -m pip install ".[codex]"`。下例仅首次创建执行第一行。配置生成后，请按[接入说明](CODEX_STUDIO.md)核对宿主配置，停用旧服务，避免重复召回。

```bash
python -m lingshu init --workspace ./my-library
python -m lingshu status --workspace ./my-library
python -m lingshu studio --workspace ./my-library --open
python -m lingshu.codex_mcp --workspace ./my-library --event 旧库导入 --print-config
```

源码的 `scripts/lingshu_cli.py`、`scripts/lingshu_mcp.py` 和 `scripts/codex_config.py` 带 `--workspace` 时分别转交现行命令、只读服务和配置生成器。请按新命令的帮助调整参数。弃用的 `--root` 仍可写旧格式，仅用于复现实验。新版安装包只包含工作台这一套存储实现。文件锁与落盘逻辑位于 `lingshu/adapters/durability.py`，旧源码通过别名复用同一模块。

## 离线接收合成原件

先停止两端服务，分别备份完整目录，核实旧 local-user 与目标 owner 属于同一操作者。目录必须分开且不能互相嵌套。只在可信本机使用源码工具。旧库必须已有写锁文件。先查看条数、目标版本和计划摘要，确认后将第二行的 PLAN 替换为返回的 plan 值。

```bash
python -X utf8 -B scripts/import_shadow.py --source ./old-lab --workspace ./my-library
python -X utf8 -B scripts/import_shadow.py --source ./old-lab --workspace ./my-library --confirm PLAN
```

- 预检在临时副本上核验完整性、审计、事务与原件读取资格。仅接收默认 local 租户、local-user 单读者和人工来源、敏感度 1、默认会话 lingshu-cli 或 mcp、无依赖、默认条件、两个时间区间相同且当前有效的首版原件。只处理非空库，最多 4096 条，快照上限 128 MiB、40000 项，目标账本上限 32 MiB。
- 任一条不适配则整批停止。若计划变动，请重新预检。不要为通过检查而删改旧权限、历史或条件。保留原库供独立查验。此工具不转移身份、治理记录、审计链或旧写入凭据。
- 确认后按一笔事务写入。工作台日记在「旧库导入」事项下记载旧库收录过的原文。原编号和版次见标题，内容摘要见来源，保留发生时间和有效期，获知时间为本次导入。旧库里的话不代表当事人现在仍持相同意见。
- 相同路径和相同批次重试返回 already_imported。目录路径参与来源编号，移动旧库后不要重新导入。导入不提供增量同步。确认后若输出中断，先在原路径重查回执。回退前保存当前目录，在独立目录核对备份，避免覆盖后续记录。

## 验证方式与运行表现

`python -X utf8 -B -m unittest discover -s tests -p test_single_journal.py` 在 Windows 使用临时合成库通过五项测试。预检与确认均保持源文件内容不变，重试没有重复写入。旧计划、非默认会话、损坏正文和混用目录均被拒绝。

从不含旧运行时的源码副本构建安装包，在独立环境运行 `python -I -X utf8 -B scripts/verify_codex_studio.py`。变更前、变更后、撤回后三次回读均符合预期。另以同一份临时导入结果启动模块和兼容脚本两个标准输入输出服务，两次 recall 的原文及账本版本均与工作台一致。未调用外部模型，未验证多机同步或生产权限迁移。
