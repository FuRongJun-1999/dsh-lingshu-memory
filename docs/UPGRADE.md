# 灵枢 1.0 的安装、升级和回退

> **1.0.10 单人格版**　首次点 **开始使用**。旧个人记忆点 **从 1.0.9 升级**，程序自动安排备份和回退位置。请先看[升级和退回](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#升级和退回)。下文保留历史安装包的核对和故障恢复方法。

[官方门户](https://github.com/FuRongJun-1999/dsh-memory) · [查看已发布版本](https://github.com/FuRongJun-1999/dsh-memory/releases) · [工程项目](https://github.com/FuRongJun-1999/dsh-lingshu-memory)

## 第一步　确认实际运行的程序

本页对应 [1.0.6 本机版](RELEASE_NOTES_1.0.6.md)，以官方门户实际可下载的文件为准。`1.0.6.dev12` 把原文放在旧账本中，dev13 起使用独立 Markdown 原件。旧资料请先看[副本升级](MARKDOWN_ORIGINALS.md)。程序、个人工作台账本、受管账户和授权签发版本分别管理。安装新版不导入旧数据、不签发权限、不重启 DSH。安装包不含旧影子运行时。

Windows 便携版解压到一个新目录，运行其中的灵枢程序。桌面包用于个人工作台，DSH 接入请安装 Python 包。两种包都未签名。请从官方发布页校对独立公布的 SHA-256，再核对各文件。

在安装包所在目录使用 Python 3.11 以上的独立环境。以下示例用于 Windows PowerShell。若路径已存在请另选空目录。

```powershell
Get-Command lingshu -All -ErrorAction SilentlyContinue
python -m venv .venv-lingshu106
$Py = ".\.venv-lingshu106\Scripts\python.exe"
& $Py -I -m pip install --no-index --no-deps .\lingshu_memory-1.0.6-py3-none-any.whl
& $Py -I -B -m lingshu --version
& $Py -I -B -m lingshu studio --open
```

在 Linux 把解释器换成 `.venv-lingshu106/bin/python`。未指定资料库时先用练习资料。如果环境内同时装有旧 npm 命令，可用新版独立命令 `lingshu1`，或继续使用完整解释器路径。应显示 `lingshu-memory 1.0.6`。需要接入 DSH 或 Codex 时，在同一环境额外安装可选依赖，运行 `& $Py -I -m pip install ".\lingshu_memory-1.0.6-py3-none-any.whl[codex]"`。仅安装基础包不会安装 MCP。

## 第二步　按目录选升级路线

| 已有资料 | 操作 | 失败或不确定时 |
|---|---|---|
| 无资料 | 在练习模式核对示例，再单独初始化空目录 | 不指向已存在的用户目录 |
| 个人工作台的 journal.json | 停写，完整备份目录。在副本执行 [personal 转换](MARKDOWN_ORIGINALS.md#个人或单范围工作台)，比对摘要、旧版本和撤回，再试新增和重开 | 退出新版，原程序仍使用原目录 |
| 受管账户的 managed.sqlite3 与授权文件 | 停止全部写端，分别备份完整账户及持有人凭据。由维护者在副本执行 [managed 转换](MARKDOWN_ORIGINALS.md#受管账户)，按[受管手册](MANAGED_MEMORY.md)与[授权台](LOCAL_ACCESS.md)核验。单独安装 MCP 依赖并按[宿主手册](DSH_INSTALLED.md)复验 | 不让旧客户端写新账户，不自动接管或重签 |
| 0.12.x 的 md_cg 目录 | 按[旧库迁入](MANAGED_IMPORT.md)先在冻结副本检查归属和读取范围，获准后分批导入、核对、必要时回退 | 未核准记录只供查证，受保护或归属不明的资料继续暂缓 |
| 早期 1.0 影子库的 store.json 与 manifest.json | 仅支持[冻结脚本的离线摘录](SINGLE_JOURNAL.md)，需受信任的完整工程克隆 | 不启动旧服务，不混放两种格式 |
| 无法识别或混合布局 | 停止操作，保留副本，提交脱敏反馈 | 不猜测格式，不重新初始化 |

## 第三步　切换和回退

1. 新旧解释器、旧资料和验证副本分开。核对人员、时间、来源、撤回和未验证状态，不能只比较总数。
2. 先切一个明确授权的隔离会话。用只读查询、拒绝路径、确认、撤权和恢复进行复验。日常切换需另行授权，先保存配置并确认没有并发写入。
3. 明确切换点后只保留一条活动写入路径。记录切换时的账本版本、授权版本和回执。观察期保留原目录和原配置。
4. 回退前停新写入，保存新库副本和切换以来的回执。没有增量时可恢复原配置。有增量时先逐件核对新增、撤回、权限和冲突。无法无损恢复时维持停写，严禁直接用旧备份覆盖。

## 维护者交付与验收

| 阶段 | 可检查的结果 | 回退点 |
|---|---|---|
| 历史固定 | 旧仓库保留 main、legacy/0.12 和既有标签。工程仓库固定 [research/shadow-v1](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8) 并从远端复验 | 原提交仍在，不改写历史 |
| 入口收敛 | 主线只保留指向工作台的旧脚本名，拒绝旧写参数。工作台和受管账户仍有不同数据格式与权限规则 | 可在隔离目录复现上版，不把旧服务重接到日常宿主 |
| 验收构建 | 工程 PR 通过门禁。用合并提交构建并核对 wheel、源码包、Windows 便携包、构建记录、摘要 | 任一资产不符时停止发布 |
| 门户更新 | 门户分支只维护用户文档和反馈入口。版本页写明工程提交、安装范围与回退。源码自动下载指向门户，程序源码另列 | 可把默认分支改回原 main，旧版安装包和用户目录不变 |
| 后续版本 | 每次发布唯一版本，不替换同号资产。安装器、数据格式与索引变化分别声明 | 发现错误追加修订，保留旧回执和发布记录 |

**验证方式**　使用完整 Git 克隆执行 `python -B scripts/check_all.py`。历史运行时在独立临时目录内执行 `python -I -B scripts/verify_shadow_archive.py`，与产品测试分别计数。测试覆盖无效确认、原件不变、重复迁入和新入口读回。旧实现的历史能力图不代表本次产品功能。

**运行表现**　个人和受管 1.0 的[迁移复验与性能记录](MARKDOWN_ORIGINALS.md#同机对照)分别列出了原件、回执和访问边界。本机合成试验中，旧参数不能创建影子库，迁入预览和错误确认未写目标。正确确认后重试仍返回同一回执。未做真实用户切换、生产掉电或多机验收。
