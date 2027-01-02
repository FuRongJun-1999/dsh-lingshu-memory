# 灵枢安装包的下载核对与本机构建

已发布的安装包请查看[官方门户](https://github.com/FuRongJun-1999/dsh-memory)和[升级步骤](UPGRADE.md)。以下历史摘要不能用于验证新版，请按同一版本发布说明里的摘要核对。

## 1.1.4 保存回执、人物关系与安全换机试用包

**[完整 Windows x64 包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.4/lingshu-1.1.4-windows-x64.zip)**　[使用和更新](RELEASE_NOTES_1.1.4.md) · [逐项验收](V4_J_CHECKS.md#release-114) · [打包源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/93d86cd563292b84f7e8dd989313e1658f4ff635) · [门户 Release](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.4)

启动页和「关于灵枢」显示构建号 `45c5223af03e`。ZIP 的 SHA-256 为 `eca6f50d7868c2e6c1c75ed7139271aab69f1e103a5a1cb824f834be6f03882d`。Windows 包未签名，内置 Python 运行环境和所需的 `pyrage==1.4.0`。Python 安装包单独声明该依赖。`build.json` 的 `local` 表示本机构建。npm 候选只用于离线验收。

校验时把 ZIP、wheel、程序源码包、构建信息和校验清单放在同一空目录。GitHub 自动生成的 Source code 属于门户。请在上述工程源码下运行以下命令。

```powershell
python -I -X utf8 -B scripts/trial_release.py verify ../download-1.1.4 --manifest-sha256 363192737a0ba6d0bd3bdfb6680544c04bbe40de6453b8bd3695457205035675
```

## 1.1.3 加密备份和活动场次查询试用包

**[完整 Windows x64 包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.3/lingshu-1.1.3-windows-x64.zip)**　[更新和恢复步骤](RELEASE_NOTES_1.1.3.md) · [逐项验收](V4_B_CHECKS.md) · [打包源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/030b9007219f8ff1f706b20d43cabf08c5ee941b) · [门户 Release](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.3)

启动页和「关于灵枢」显示构建号 `cceb67e8a3f1`。ZIP 的 SHA-256 为 `8ec9c220420ce7c838c533e8027928e8285176cc56f8dc91420cd520c7222801`。Windows 程序未签名。`build.json` 中的 `local` 表示本机构建。Python 安装包声明依赖 `pyrage==1.4.0`，Windows 完整包已内置。只通过门户分发 ZIP、wheel、程序源码包、构建信息和校验清单。npm 候选只做隔离验收。

把这五个附件单独放在一个空目录。GitHub 自动生成的 Source code 属于门户仓库，无需放入。在本版本对应的工程源码下运行以下命令。

```powershell
python -I -X utf8 -B scripts/trial_release.py verify ../download-1.1.3 --manifest-sha256 1dc7c354b3a9dd51c25555a95220e168dd7966fb932cfff91566299d2692c004
```

## 1.1.2 联系人自动整理试用包

**[完整 Windows x64 包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.2/lingshu-1.1.2-windows-x64.zip)**　[试用与备份](RELEASE_NOTES_1.1.2.md) · [逐项验收](V4_T_CHECKS.md) · [打包源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/a7a6aab8c9998f2cdc7ab00367aaaebeb3e96018) · [门户 Release](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.2)

启动页和「关于灵枢」显示构建号 `9c9d49bf2cc3`。ZIP 的 SHA-256 为 `e8756628d117759d20484f8a35c1e6d453e00e726f482c5705bc8528c01db133`。Windows 版未签名。`build.json` 中的 `local` 表示本机构建。本次只分发 ZIP、wheel、源码包、构建信息和校验清单，npm 候选仅在隔离环境测试。将五个附件单独放在空目录，排除 GitHub 另外生成的仓库源码快照。在对应工程源码下执行以下命令。

```powershell
python -I -X utf8 -B scripts/trial_release.py verify ../download-1.1.2 --manifest-sha256 29d668ee07966bb9d65c92f89c30896c40fd1d1abdcaf80d48c141f5c148b048
```

## 1.1.1 群友试用包

**[完整 Windows x64 包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.1/lingshu-1.1.1-windows-x64.zip)**　[使用与退回](RELEASE_NOTES_1.1.1.md) · [逐项验收](V4_S_CHECKS.md) · [工程打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/a1771a6f5004af19c369396c552d0b2006933ff3) · [门户 Release](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.1)

启动页和「关于灵枢」的构建号应为 `4190429eda78`。ZIP 的 SHA-256 为 `87ab7e4d3c9be124dfa1a03932dbe35581881adf6d99be05f034df3e87e2e6c2`。程序未签名。`build.json` 中的 `local` 表示本机构建渠道。只分发 Windows ZIP、wheel、源码包、构建信息和校验清单，不发布 npm。请使用空目录下载这五个附件，自动生成的 GitHub 源码压缩包不在清单内。

```powershell
python -I -X utf8 -B scripts/trial_release.py verify ../download-1.1.1 --manifest-sha256 a227f5ae9ce317a472ebe3526f86f696578887386e7a9b5460ba15df7c050b60
```

## 1.1.0 群友试用包

[门户 Release](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.0) 分发 Windows x64 ZIP、wheel、源码包、`build.json` 和 `SHA256SUMS.txt`。Windows 用户只需[下载 ZIP](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.0/lingshu-1.1.0-windows-x64.zip)，全部提取到新文件夹。请先看[图解](https://github.com/FuRongJun-1999/dsh-memory/blob/v1.1.0/V4_TRIAL.md#under-review)。若用过同名的早期验收包，先退出助手和旧程序，保留旧文件夹及备份。请用虚构资料，不要混装。程序未签名。本轮不更新 npm。

[工程打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/5a43cc4129d1eef9097e163f19d624835d0fd776) 与门户标签分属两个仓库。ZIP 的 SHA-256 为 `ca9a04a64947433f7c54d35bf6705933ffe6edd5e5bc5f739fb7d98c93cfa984`。已有五个附件时，在可信源码目录运行以下命令，下载目录中请只保留这五个文件。

```text
python -I -X utf8 -B scripts/trial_release.py verify ../download-1.1.0 --manifest-sha256 f295f481f6d4400e130b4cc066e1bbd48269f53b3823b5b77f785b355321eef3
```

## 1.0.10 本机版

[1.0.10 发布页](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.10)分发的是已通过 A1 的 pack-3。核对实包请使用[打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/d78b6b67cfd97a9968113b3c942c0b8c7f39cdf2)。该提交的构建输入和离线说明是打包时的快照。发布时保留原始 ZIP，没有重打或修改程序。`build.json` 中的 `local` 指本机版构建通道。发布状态由门户记录。早期试用构建曾和正式版同为 1.0.9，安装工具可能直接保留旧程序。不要将两种 1.0.9 文件混装或覆盖发布。普通使用者按[首次使用指南](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#第一次使用)操作即可，以下命令只供维护者使用。Windows 包、两个程序的文件版本、服务握手、离线指南、wheel 与 DSH 兼容包应同版。归档解压后保留版本目录，禁止单独换掉其中一个程序。

## 历史 1.0.6 本机版

先看[发布与验收](RELEASE_NOTES_1.0.6.md)。构建使用提交中的版本号。对于 `1.0.x`，须再明确给出完全相同的 `--local-candidate`，使用 `1.0.x.devN` 时省略该参数。脚本不负责发布或切换宿主。

## 历史 dev10 下载校验示例

[dev10 发布页](https://github.com/FuRongJun-1999/dsh-lingshu-memory/releases/tag/v1.0.6.dev10) 已附 SHA256SUMS.txt。下表只适用于这次发布的附件。Windows 包没有代码签名。若 SmartScreen 提醒，请先停下核对来源和摘要，有疑问就不要运行。相同摘要只说明文件与参照一致，无法独立证明作者身份或构建过程。

只下载了一个文件时，可在 PowerShell 用 `Get-FileHash -Algorithm SHA256 -LiteralPath .\lingshu-1.0.6.dev10-windows-x64.zip`，将完整结果与下表逐位比较，忽略字母大小写。请从可信提交或独立可信渠道取得参照，勿用同一份待核下载生成参照。

```text
38270b0626ee7c46f3627df4131053ac14c14fc86f5c835450960b1c85ff073a  SHA256SUMS.txt
c7469f9b04f2ea31673c444f8cfe9a41b5fde31b5a3a9cf253f26283a617d084  lingshu-1.0.6.dev10-guide-zh-CN.html
02ad38ad2fc790d70991cf01d54c1d2ed59baa05630a0318a2b18af46c924b52  lingshu-1.0.6.dev10-windows-x64.zip
800b8cba0fc93da902d4680495dabb6b7bcf303601de9fb365fca3484fa814dd  lingshu_memory-1.0.6.dev10-py3-none-any.whl
6ac131260c1bc626a1a5462a23c4ce875a9c34819ad30d28d9ece57c9583a5cf  lingshu_memory-1.0.6.dev10.tar.gz
```

下载齐全时，把以上五个文件单独放到相邻的 dev10-download 目录。在含本脚本的可信源码目录执行下列命令。不要混入 GitHub 自动生成的源码压缩包，也不要把解压结果放在一起。

```sh
python -I -X utf8 -B scripts/trial_release.py verify ../dev10-download --manifest-sha256 38270b0626ee7c46f3627df4131053ac14c14fc86f5c835450960b1c85ff073a
```

## 从当前提交构建新包

[1.1.4 群友试用包](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.4)沿用本机构建通道。以同页 `build.json` 的工程提交和 `SHA256SUMS.txt` 为准，门户标签指向对应的试用文档。此次不发布 npm。先看[备份任务树](V4_B_TASKS.md)、[备份证据](V4_B_CHECKS.md)、[联系人验收](V4_T_CHECKS.md)、[人格任务树](V4_PERSONA_TASKS.md)、[原任务树](V4_ISSUE_TASKS.md)和[分项复验](V4_1_1.md#维护者如何复跑)。仅使用合成资料，验证顺序串行，禁用本机模型和 GPU。

使用干净的 Git 检出和独立 Python 环境。下面两种构建选一种，指定仓库外尚不存在的输出目录。基础构建需要 Python 3.11 或更新版本及 setuptools。安装件使用 pyrage 1.4.0，Windows 打包环境要预装同一版本，成品内含依赖和许可。Windows 便携包另需 x64 Python、Tk 和 PyInstaller。以下是本轮 Windows 实测环境。

```sh
python -m pip install setuptools==84.2.1
python -I -X utf8 -B scripts/trial_release.py build ../candidate-python --local-candidate 1.1.4
```

```powershell
python -m pip install setuptools==84.2.1 pyinstaller==6.22.3 pyinstaller-hooks-contrib==2026.11 mcp==2.3.0 PyYAML==6.0.3
python -I -X utf8 -B scripts/trial_release.py build ../candidate-windows --local-candidate 1.1.4 --windows
```

脚本从 Git 提交提取打包输入，输出源码包、wheel、build.json 和 SHA256SUMS.txt，打印本次清单摘要。Windows 模式还从同次 wheel 生成包含桌面、标准 MCP 和离线说明的 `lingshu-1.1.4-windows-x64.zip`，自检并核对服务版本。对自己刚构建的可信包，在同一个 Python 和 PyInstaller 环境中运行 `python -X utf8 -B -m scripts.v4_bundle_check ../candidate-windows/lingshu-1.1.4-windows-x64.zip`。它核对必需文件及全部工作台资源，只把两个指定程序写入临时目录，检查入口、所有内置模块名，并将随包的项目模块和本次源码编译结果逐一比对。它会解析 Python 内部归档，不能用来检查来历不明的程序。在单独目录执行 `python -I -X utf8 -B scripts/stage_dsh_npm.py ../candidate-windows/lingshu_memory-1.1.4-py3-none-any.whl ../candidate-npm` 可准备保留的 DSH 兼容包，禁止混用旧轮子。将本次摘要另行留存，核对新包时换用新目录和新摘要。构建不生成历史中文指南，不上传，不签名，不保证逐字节复现历史程序。`build.json` 的 `commit` 对应工程源码，`channel=local` 仅表示构建目标。另从可信交接渠道取得本次 `SHA256SUMS.txt` 的 SHA-256，用 `python -I -X utf8 -B scripts/trial_release.py verify ../candidate-windows --manifest-sha256 <实际摘要>` 核对整套下载。

压缩包的构建核对和启动时的目录检查范围不同。前者能发现同版错包，即使有人重算了文件清单。后者用于发现漏解压、覆盖残留、重定向或配对错误。本机清单不提供来源证明。验证独立下载请先用上一段的清单摘要。

<a id="本次草稿的独立联验程序"></a>

## 试用版的独立联验程序

以下步骤只面向维护者，适用于 1.1.4 试用版。每次只用一份可信构建，按[本轮命令表](V4_J_CHECKS.md)分别执行联系人、回归和 0.12.1 验收。1.0 起的测试小版本不做逐版互转。公开的 1.0.10 pack-3 未更新。交付构建在写清单前检查 GUI 和 MCP 的冻结入口。程序保留只读的资源和内存练习自检。测试专用参数和写库自检只由单独构建的测试程序执行。另从 Windows Shell 启动交付程序，在独立目录用浏览器和真实 MCP 核对用户操作。该程序不能放进交付目录、安装包、发布素材或普通用户的接入配置。

在独立 Windows 构建环境中，先核对本轮 ZIP 和对应检出。用新的空目录解压。以下 PowerShell 示例假设解压目录位于 `../unpacked`，验收程序放在同级的 `../validation`。测试进程还要具备 Playwright、Chromium、MCP 和 PyInstaller。单独构建程序与交付件必须来自同一份源码。

```powershell
$bundle = (Resolve-Path ../unpacked/lingshu-1.1.4-windows-x64).Path
python -B -X utf8 -m scripts.v4_qa_build $bundle ../validation
$env:LINGSHU_QA_DRIVER = (Resolve-Path ../validation/lingshu-qa/lingshu-qa.exe).Path
python -B -X utf8 -m scripts.v4_installed $bundle
python -B -X utf8 -m scripts.v4_safety_dsh $node $dsh --bundle $bundle
python -B -X utf8 -m scripts.v4_daily_dsh $node $dsh --bundle $bundle
python -B -X utf8 -m scripts.v4_daily_browser $node $dsh --bundle $bundle
```

`$node` 与 `$dsh` 指向已核实的本机 Node 程序和对应 DSH 目录。只有联验脚本读取上述测试程序位置，传给产品的隔离环境不带它。工作台按钮由独立冻结的同源启动器驱动，配置指向交付目录中的实际 MCP。真实桌面程序另验安装检查、只读自检和旧参数拒绝。测试不能替代使用者亲自双击和审阅确认框。

核对[门户 #1183](https://github.com/FuRongJun-1999/dsh-memory/issues/1183) 和 [#1182](https://github.com/FuRongJun-1999/dsh-memory/issues/1182) 时，分别给 `v4_daily_dsh` 增加 `--issue 1183`、`--issue 1182`。给 `v4_daily_browser` 增加 `--issue 1182`，复验批准、打开计划和排期。以上是缺少宿主来源的显式兼容路径，另验两个凭据的隔离。下面的 `--daily` 才是普通用户一键连接后的真实聊天。反复识别和重新命名不能建立第二个工作身份，批准计划后可在新聊天里按需查回。

如需单测[门户 #1181](https://github.com/FuRongJun-1999/dsh-memory/issues/1181)，给 `v4_daily_dsh` 增加 `--issue 1181`。再运行 `python -B -X utf8 -m scripts.v4_dsh $node $dsh $zip --daily`，其中 `$zip` 是本次完整的 Windows 压缩包。加 `--web` 另验网页版。一键接入会自动识别聊天，工具输入不应出现 `conversation`。故意遗漏 `query`，应只按返回的提示补齐关键词，查到刚批准的约定。应答端按固定规则验证文字说明，不能据此推断不同模型的理解能力。

单独核对[工程 #311](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/311) 时，给 `v4_daily_browser` 增加 `--issue 311`，分别检查 1366 和 390 像素宽度下修改、取消和依据变化。

**历史复现，排除在本轮命令之外**　此前用 `python -B -X utf8 -m scripts.v4_upgrade_dsh $node $dsh $bundle $previousPython --separate-home` 核对[工程 #310](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/310)，其中 `$previousPython` 指向隔离安装的正式 1.0.9 解释器。驱动只操作临时合成副本，检查取消、明确选用、再次切换与找回上次完整副本。

## 构建验收

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_trial_safeguards.py`。`channel` 对照开发号和本机候选号，`check_packages` 逐件核对源码包和 wheel 的产品代码、页面、宿主脚本与共享模块。另用真实构建、独立安装和宿主自检确认能运行。

**运行表现**　Windows、Python 3.12.10 下，新增两项回归通过。未指定或错配本机版号、误用开发号和不支持的版本请求均被拒绝。合成包中删去 DSH 入口、改动共享模块字节、缺少许可文件或混入多余产物均不能通过。既有下载反例保持有效。

## 历史试测记录

- 发布资产。用本地已下载的五份文件逐一核对 GitHub 发布资产摘要，再用上面的 verify 核对清单内四项，均相符。历史 wheel 中 112 份项目文件与提交 `599e774` 对照一致。未据此推断历史 exe 的来源。
- 本机构建。Windows x64、Python 3.12.10 在干净副本中完成两种 Python 产物及便携包构建，程序自检和输出目录复核通过。未使用个人资料库。
- 回归。运行 `python -X utf8 -B -m unittest discover -s tests -p test_trial_safeguards.py`。Windows 通过四项，POSIX 权限项跳过。覆盖修改文件、替换清单、漏项、额外项、路径及重名，检查忽略规则与关闭断言时的退出状态。POSIX 用实际目录、文件权限检查警告与权限保持。
- 界面。在安装 Playwright 和 Chromium 的环境运行 `python -X utf8 -B scripts/studio_browser.py -k workspace_privacy`。练习库不显示提示，模拟提示中的标签按原文显示，浏览器检查通过。Windows 需自行核对文件夹访问账户和云同步范围。POSIX 提示只检查打开时的最终目录和已有明文文件，不替用户改权限。
- 持续集成。工作流固定外部动作提交，约束直接依赖版本，在安装后的 wheel 上检查读取链路。尚未对全部传递依赖锁定哈希，也未提供构建来源签证。
