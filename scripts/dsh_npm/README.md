# 灵枢记忆 1.0.10 · DSH 兼容插件

**第一次使用 DSH 或 Codex**　请从[发布页](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.10)下载 Windows x64 便携包。全部提取，双击 **灵枢.exe**，点 **开始使用**，再点 **连接 DSH** 或 **连接 Codex**。如果列出多套 DSH，选平时打开的那一套。彻底退出助手，按原方式重开，在新聊天里检查灵枢工具和记忆权限。[看图操作](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#第一次使用)。这条路径无需安装 npm、Python 或填写参数。

**维护已有受管接入**　以下说明供继续使用 DSH 原生插件的维护者参考。新版一键接入用标准 MCP，本包保留原来的授权和绑定流程。不要让不同服务重复写同一份资料。使用 `@furongjun1999/dsh-memory@1.0.10` 可明确安装本版，`next` 用于 1.x，`latest` 保留在 0.12.1。

在本机保存独立的 Markdown 原件，按账户和会话授权检索。显式查证会标注未验证的材料，自动调阅只使用仍有资格的已核准记录。个人画布和受管 DSH 账户使用独立目录。

**从 0.12.1 来的用户请先停在这里。** 包名沿用 `@furongjun1999/dsh-memory`，主版本变更。没有旧的 `cg`、`stg`、`mdcg_*`、网页侧栏、`./client`、`lingshu-init` 或兼容旧脚本的命令行。不要在日常 profile 直接覆盖安装。保留原程序、完整旧 profile 和旧库，先在另一目录试接。旧数据须另行授权迁入。使用旧版时将依赖锁定在 `0.12.1`。

本包带有原样的 Python 核心 wheel 和原生审批入口。没有安装钩子，无需全局安装。**只装 npm 包不会自动安装 Python、取得账户授权或启用插件。** DSH 自带的模块由宿主提供。本版的宿主范围为 DSH 0.2.2-rc.5（Node ≥24.9）与 0.3.0-rc.5（Node ^24.22.3 或 ≥26.13.1），Python ≥3.11，需独立虚拟环境。单人本机明文存储，安装包未签名。

**看到 `core_mismatch`**　只更新插件不会同步它实际使用的 Python 核心。保留旧程序和配置，按[更新排查](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/DSH_INSTALLED.md)核对独立环境、核心文件和依赖。模板的来源会话仍需按固定绑定检查。

## 在空目录试用

以下命令用于 Windows PowerShell。使用可信程序目录和新建的测试项目。用 `npm pack @furongjun1999/dsh-memory@1.0.10 --ignore-scripts` 取回压缩包，按[发布页](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.10)中的 npm TGZ 摘要核对后再使用。逐行检查返回值，失败就停止。不要在模型或会话里执行外部来源的命令。

```powershell
npm install --offline --ignore-scripts --save-exact ./furongjun1999-dsh-memory-1.0.10.tgz
$CLI = (Resolve-Path '.\node_modules\@furongjun1999\dsh-memory\cli.mjs').Path
$Wheel = node $CLI wheel
if ($LASTEXITCODE -ne 0) { throw '请核对安装包' }
python -m venv .venv
$Py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $Py -I -B -m pip install "$($Wheel)[codex]"
& $Py -I -B -m pip check
$DshRoot = (Resolve-Path '受信任的 DSH 程序根目录').Path
node $CLI check --python $Py --dsh-root $DshRoot
```

`pip` 这步默认联网获取 MCP 依赖。离线演练可加 `--no-index --find-links <与解释器和平台匹配的依赖目录>`。Linux 可用 `python3 -m venv .venv` 创建环境，改用 `.venv/bin/python` 和对应绝对路径。随包 wheel 的 SHA-256 为 `__WHEEL_SHA256__`，摘要不能认证发布者。

**先查同名包。** DSH 优先从程序安装目录解析同名包，其次才查 profile。使用测试目录中本版本的 `cli.mjs` 运行检查。若提示冲突，请改用独立的干净宿主安装，保留原环境。旧宿主若先装入旧插件，新插件无法拦截，先核对实际解析路径再启动。

`check` 临时创建合成账户，调用真实 DSH 模块和本包入口，验证拒绝、同意、断开、撤回和卸载。预期 `status=PASS`、`synthetic=true`、`host=isolated`、`activation=BLOCK`。不会加载已有 profile。自检通过后仍需持有人配置绑定。

## 连接一份已授权的受管账户

1. 先阅读[本机授权台](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/LOCAL_ACCESS.md)与[原生接入](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/DSH_INSTALLED.md)。在受信任的测试 profile 内将本包登记为 DSH bundle，确保该 profile 可以按包名解析到本版本。npm 安装本身不负责登记。默认插入的 `furongjun1999-dsh-memory-v1` 条目禁用。新旧工具不得并用。
2. 持有人在独立本机终端按原生接入说明使用 `python -I -B -m lingshu.dsh_bridge prepare` 新建私有绑定文件。新账户优先只读。不要把该命令生成的 `file:` 条目再添加一次。
3. 使用同一个虚拟环境和绑定文件，执行 `node $CLI patch --python $Py --dsh-root $DshRoot --binding $Binding`。所有路径均须是绝对路径。命令只在本机输出一段 JSON 补丁数组。核对写入上限后，由持有人把数组中的覆盖项合入测试 profile 的 `cordis.patch.yml`，保留其他条目。勿公开绑定文件和输出。该补丁要求先加载本包的 bundle。
4. 在已登记原会话用 `/lingshu-connect` 并经本人审批。使用 `/lingshu-disconnect` 断开。不要依赖自动同意审批。撤权或授权变更后重新生成绑定，不继承旧会话。

## 本机工具和回退

- 可用 `& $Py -I -B -m lingshu skill check evidence-v1` 试用证据核验。个人库用 `init --workspace <新目录> --project example --owner tester` 时，后续 `status`、`studio` 也要带相同的项目和持有人，否则可能返回 `scope`。
- 停用前先断开，保留并单独核对新增写入。回到原来的程序、profile 和原库。不要让 0.12.1 打开已转换的资料。没有反向同步承诺。
- [旧件迁入](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/MANAGED_IMPORT.md) · [内核来源与历史测评](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/RELEASE_NOTES_1.0.6.md)。工程主线可能变化，请按本版发布清单核对版本。不同题库、预算和模型的历史成绩不代表本包默认准确率。
