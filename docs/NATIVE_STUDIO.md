# 松笺 Windows x64 原生候选

`0.1.0-dev.4` 是供隔离试用的未签名开发版。工作台、命令行、本机浏览器服务和安装向导均运行本机程序。个人库不需要 Node 或 Python，DSH 由宿主提供 Node 和受支持版本的模块。旧 Python 实现仅用于离线对照。当前没有在门户发布此候选。

## 安装与第一次打开

1. 从可信构建取得 `Lingshu-Songjian-0.1.0-dev.4-windows-x64-setup.exe` 与同名 `.sha256` 文件。用 PowerShell 的 `Get-FileHash -Algorithm SHA256` 核对第一列。摘要只检查传输完整性，不能证明来源。若文件来源不明或校验失败，请停止。
2. 双击安装包，核对向导中的程序目录和两个快捷方式选项，按「开始安装」。仅安装到当前用户的 `%LOCALAPPDATA%\Programs\灵枢`，不会更改系统 PATH 或寻找旧资料。安装目录只放程序，资料库另选专用目录。
3. 从「灵枢 · 松笺」打开练习库。按 `Ctrl+J` 选择工具，按 `Ctrl+K` 检索。浅色、深色下均可独立切换玻璃效果。要在浏览器里接着工作，请从桌面点「浏览器」。另起 `studio` 会得到独立会话。遇到版本过期时，先刷新并核对原件，再决定是否重做。
4. 准备长期使用前，保留旧软件、原库和完整备份。先用新库或停写副本试验。安装、更新和卸载不会自动迁入资料、切换宿主或签发账户。

以下示例在 PowerShell 7 中创建一次性个人库。原件包含明文，请勿选择共享目录。若显式设置了项目和持有人，后续访问须沿用同一组参数。

```powershell
$App = Join-Path $env:LOCALAPPDATA 'Programs/灵枢'
$Bin = Join-Path $App 'lingshu.exe'
& $Bin --version
& $Bin --help
$Store = Join-Path ([IO.Path]::GetTempPath()) ("松笺试用-" + [guid]::NewGuid())
& $Bin init --workspace $Store
if ($LASTEXITCODE) { throw '建库失败' }
& (Join-Path $App 'lingshu1.exe') status --workspace $Store
& (Join-Path $App 'lingshu-desktop.exe') --store $Store
```

| 用途 | 入口与限制 |
| --- | --- |
| 浏览器与命令行 | `studio --workspace <目录> --open`，只在本机打开。无库参数时使用内存练习库。原有 19 个一级命令均支持分层帮助，`skill` 与 `skills` 含义不同。 |
| 受管库 | `managed --home <目录> --account <账户> --subject <主体> --session <会话> --open`。只接受已签发身份，勿用个人库代替。 |
| 持有人授权台 | `access --home <绝对目录> --account <账户> --holder <持有人> --key-file <账户外密钥文件> --open`。只在持有人独占的终端操作。另见[授权边界](LOCAL_ACCESS.md)。 |
| DSH | 先看[双版本隔离试接](DSH_INSTALLED.md)。选择直接条目或 npm 插件 `1.0.7-native.2` 之一，显式指定原生程序。撤权或重新签发后需重新准备绑定、再次审批。 |
| Codex 和通用 MCP | `codex-mcp --help`。输出宿主配置用 `--print-config --format toml`、`mcpServers` 或 `vscode`。查询默认只读。仅普通查询显式包含 `--parts library` 时可加 `--with-proposals`。提案进入独立候选箱，由持有人使用 `codex-inbox review` 审核。 |

普通事项查证可选用[五维分级](VALUE_ROUTE.md)。在 `codex-mcp` 启动或生成配置时显式加 `--value-route`，需要标题线索时再加 `--show-titles`。预算不足时优先交付关键目标及其完整依据。返回的 `routing` 跟随标题或查询结果的顺序，空间不足时整段省略。工作单、核对单、经历和独立复核不接受该选项。默认顺序保持不变。

工作台按当前事项显示重要度。热度随时间独立衰减。MCP 默认只在一个连接内暂存最近 256 次直接取回的编号与时刻，关闭连接即释放。标题、间接依据和落选项不计热度。增量评分会重新检查当前读取范围和时间窗，交付前仍复核全库原件。

需要跨连接保留热度时，先在资料库外建立私人目录，再同时指定 `--value-route --heat-dir <已建目录的绝对路径>`。此时宿主会看到工具有库外写入，账本仍保持只读。分区由库址、项目、持有人、事项、部件、标题权限和启动锚点共同确定。文件含范围、版本和账本摘要及时间，请勿放入共享或同步目录。移除 `--heat-dir` 后重启即可停用，旧文件会保留。损坏或历史回退时会拒绝查询，详见[保存范围与异常处理](VALUE_ROUTE.md)。

## 更新、故障与卸载

退出桌面、命令行服务及使用该目录的宿主，核对备份，再启动新版安装程序。程序会检查目录归属、版本、文件与占用情况，拒绝覆盖未知内容或更高版本。先暂存，再切换程序目录。快捷方式冲突等导致切换失败时尝试恢复旧目录。如果发现未完成的切换、程序被占用或校验失败，保留现场，检查提示后再处理，不要强行覆盖。

在 Windows「已安装的应用」中卸载或运行程序目录的 `uninstall.exe`。卸载只处理登记的程序文件和快捷方式，保留资料与无关文件。程序回退不会回退资料格式。需要恢复时请使用原程序和对应的停写备份，避免用旧程序写入已迁入的资料。

## 从源码构建和复验

使用 Windows x64、PowerShell 7、Rust MSVC 工具链、Windows SDK、Node 22 及以上和 Unicode NSIS 3。Node 在构建时提取共享文案和图标。找不到工具时可向构建脚本传 `-MakeNSIS`、`-ResourceCompiler` 指定绝对路径。项目使用锁文件，首次获取依赖需要网络。

```powershell
$env:CARGO_TARGET_DIR = Join-Path $PWD '.work/target'
cargo fetch --locked --manifest-path native/Cargo.toml
if ($LASTEXITCODE) { throw '依赖获取失败' }
pwsh -NoProfile -File scripts/build_native.ps1 -Offline
if ($LASTEXITCODE) { throw '构建失败' }
$Setup = (Resolve-Path '.work/dist/Lingshu-Songjian-0.1.0-dev.4-windows-x64-setup.exe').Path
pwsh -NoProfile -File scripts/verify_native_setup.ps1 -Setup $Setup
if ($LASTEXITCODE) { throw '隔离验收失败' }
```

[构建脚本](../scripts/build_native.ps1)只生成本地文件。向导、工作台和两份同内容的命令行程序为 x64。本次构建内嵌的 NSIS 3.11 安装引擎和卸载程序为 x86，需 Windows x64 的 32 位程序支持。安装目录另含四个 DSH 适配文件、许可证和清单。[隔离验收](../scripts/verify_native_setup.ps1)使用新目录和独立快捷方式，不向本机登记卸载项。不要把隔离开关用于日常升级。

如需跨版本验收，先核对两个安装包的来源和摘要，再给上面的验收命令加 `-PreviousSetup <受信任的旧版安装包路径>`。旧包须支持隔离安装，最低为 `0.1.0-dev.2`。脚本用旧版在新目录建库并写入一条合成原件，升级后反向运行旧安装包，要求拒绝降级并保持程序摘要与原件回执不变。省略参数只做当版验收，不下载历史构建。

离线回归另需完整 Git 历史和 Git 2.45 以上版本。Git 2.43 缺少 `--no-lazy-fetch`，会在读取冻结归档时中断。选做的[两版旧源码核验](LEGACY_ACTION_MAP.md)使用固定提交与文件摘要，独立于运行时。

## 合成验收记录与边界

| 核对内容 | 本机结果 |
| --- | --- |
| Windows 11 x64、Rust MSVC | 86 项常规测试通过，格式检查和全目标 Clippy 零警告。另行执行依赖样本的 10 项测试。20 个工作台页面在 1340 × 810、540 × 530 和四种外观组合下完成渲染检查。 |
| 旧版与原生对照 | 检索 179,853 次、工作流 2,740 次、附加探针 632 次、会话 811 次、多轮 1,204 次、Codex 253 次、授权 194 次、受管版本 1,047 次、DSH 查询 623 次、旧件 1,741 次、工作台 240 步，均为零差异。 |
| 安装后的独立程序 | 5 组双向互验通过，含 82 份核验技能请求。Chromium 的 97 项原生服务用例覆盖跨窗冲突、授权撤回和丢失回执。其中 80 项使用独立程序，16 项使用固定日期的 Rust 练习服务，1 项使用临时 Rust 授权台。实开安装向导与桌面窗口检查中文、窄窗和主题。 |
| 浏览器 | 20 个入口在 1340 × 810 和 360 × 760 下切换四种外观，验证键盘操作、主区显示及横向溢出。阅读纸面不透明，正文对比度浅色约 11.55∶1、深色约 13.95∶1。曾复现保存日历后点击旧标签失效，现延迟状态重读并核对旧控件已撤下。 |
| 宿主 | Node 24.24.0 的 49 项调度与配置测试通过。DSH 0.2.2-rc.5、0.3.0-rc.5 各走直连与离线安装的 npm 包。均返回 `PASS`、`synthetic=true`、`activation=BLOCK`。旧 npm 入口曾因解释器配置与原生接口不符失败，现按原生绑定重新核对。 |
| 安装保护 | 限制 PATH 后进行独立安装、启动、建库、服务中止后重开、进程占用拒绝、从 `0.1.0-dev.2` 实包升级、反向降级拒绝、快捷方式冲突回滚、卸载和重装。重装后按原操作标记复读中文原件回执。未接入个人资料。 |

本机仍安装开发工具。隔离运行时限制了 PATH，并检查了安装清单与已加载模块。尚待在没有 Python 和源码树的全新 Windows 用户环境复验常规安装、系统卸载项、常规升级以及真实用户桌面集成。未验证生产库、真实掉电和多主机使用，未启用现役 DSH。发布前须单独核对来源、签名与上述边界。参见[设计决策](adr/0008-native-studio.md)和[阶段台账](STAGE_LEDGER.md)。
