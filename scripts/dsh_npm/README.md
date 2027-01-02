# 灵枢记忆 1.1.3 · DSH 兼容插件

**第一次使用 DSH 或 Codex**　请从[发布页](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.3)下载 Windows x64 便携包。全部提取，双击 **灵枢.exe**，点 **开始使用**，再点 **连接 DSH** 或 **连接 Codex**。如果列出多套 DSH，选平时打开的那一套。彻底退出助手，按原方式重开，在新聊天里检查灵枢工具和记忆权限。[看图操作](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#under-review)。这条路径无需安装 npm、Python 或填写参数。

**维护已有受管接入**　以下说明供继续使用 DSH 原生插件的维护者参考。新版一键接入用标准 MCP，本包保留原来的授权和绑定流程。不要让不同服务重复写同一份资料。本包为工程内构建的 1.1.3 兼容候选，本轮只发布 GitHub Release，不发布 npm 或变更标签。

## 已在 DSH 使用插件

在 DSH 原来的插件管理页检查更新。只在看到同版完整包时点更新或启用。**本轮没有把 1.1.3 放上 npm**。若看不到、版本不匹配或安装失败，请保留旧版，直接用上面的 Windows 入口。不要放宽版本检查。新版不会代你转换或合并原资料。

已验收 0.2.2-rc.5、0.3.0-rc.2、0.3.0-rc.3、0.3.0-rc.4、0.3.0-rc.5、0.4.0-rc.1、0.4.0-rc.2 和 0.4.1-alpha.1。完整候选包含 Windows 程序。启用时先核验完整性，已直连则不重复添加。旧受管账户仍走原授权入口。配套核心不符时在独立副本核对，失败保留原环境。[受管入口与恢复](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/DSH_INSTALLED.md)。

原 0.12.1 的 cg、stg、mdcg_*、侧栏、./client、lingshu-init 和旧命令行不随新版提供。仍需要它们时保留旧版及完整环境。新旧写入不会反向同步。切换前保留程序、整个 profile 和原库。

## 维护者在空目录验证原生受管入口

旧受管账户使用已签发的凭据、独立的 Markdown 原件和原有授权。此入口有 Python ≥3.11 独立环境和匹配的 Node 要求，npm 不执行安装钩子。开发用纯 wheel 组包不含完整 Windows 入口。单人本机明文，安装包未签名。

以下命令用于 Windows PowerShell。使用可信程序目录和新建的测试项目。使用本地验收过的同版 tgz 和 wheel。以下仅用于独立测试目录。

```powershell
npm install --offline --ignore-scripts --save-exact ./furongjun1999-dsh-memory-1.1.3.tgz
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
