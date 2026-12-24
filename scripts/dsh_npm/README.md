# 灵枢记忆 1.0.7-native.2 · DSH 本机插件

在本机保存独立的 Markdown 原件，按账户和会话授权检索。显式查证会标注未验证的材料，自动调阅只使用仍有资格的已核准记录。个人画布和受管 DSH 账户使用独立目录。

**从 0.12.1 来的用户请先停在这里。** 包名沿用 `@furongjun1999/dsh-memory`，主版本变更。没有旧的 `cg`、`stg`、`mdcg_*`、网页侧栏、`./client`、`lingshu-init` 或兼容旧脚本的命令行。不要在日常 profile 直接覆盖安装。保留原程序、完整旧 profile 和旧库，先在另一目录试接。旧数据须另行授权迁入。使用旧版时将依赖锁定在 `0.12.1`。

本包只含 JavaScript 入口、默认禁用的配置、包清单、说明和许可证。**先安装松笺，再用 `--binary` 指定 `lingshu.exe` 的绝对路径。** 包内没有原生程序、Python 解释器或 wheel，运行时无需 Python。npm 安装不会取得账户授权或启用插件，无需全局安装。

DSH 提供宿主模块。本版支持 DSH 0.2.2-rc.5（Node ≥24.9.0）与 0.3.0-rc.5（Node ^24.22.3 或 ≥26.13.1）。单人本机明文存储，安装包未签名。

## 在空目录试用

以下命令用于 Windows PowerShell。使用可信程序目录和新建的测试项目。请先把已核对的本地 `.tgz` 放入测试目录。逐行检查返回值，失败就停止。不要在模型或会话里执行外部来源的命令。

```powershell
npm install --offline --ignore-scripts --save-exact ./furongjun1999-dsh-memory-1.0.7-native.2.tgz
$CLI = (Resolve-Path '.\node_modules\@furongjun1999\dsh-memory\cli.mjs').Path
$Bin = (Resolve-Path "$env:LOCALAPPDATA\Programs\灵枢\lingshu.exe").Path
$DshRoot = (Resolve-Path '受信任的 DSH 程序根目录').Path
node $CLI check --binary $Bin --dsh-root $DshRoot
```

**先查同名包。** DSH 优先从程序安装目录解析同名包，其次才查 profile。使用测试目录中本版本的 `cli.mjs` 运行检查。若提示冲突，请改用独立的干净宿主安装，保留原环境。旧宿主若先装入旧插件，新插件无法拦截，先核对实际解析路径再启动。

`check` 临时创建合成账户，调用真实 DSH 模块和本包入口，验证拒绝、同意、断开、撤回和卸载。预期 `status=PASS`、`synthetic=true`、`host=isolated`、`activation=BLOCK`。不会加载已有 profile。自检通过后仍需持有人配置绑定。

## 连接一份已授权的受管账户

1. 先阅读[本机授权台](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/LOCAL_ACCESS.md)与[原生接入](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/DSH_INSTALLED.md)。在受信任的测试 profile 内将本包登记为 DSH bundle，确保该 profile 可以按包名解析到本版本。npm 安装本身不负责登记。默认插入的 `furongjun1999-dsh-memory-v1` 条目禁用。新旧工具不得并用。
2. 持有人在独立本机终端按原生接入说明使用 `& $Bin dsh-bridge prepare` 新建私有绑定文件。新账户优先只读。不要把该命令生成的 `file:` 条目再添加一次。
3. 使用同一份安装程序和绑定文件，执行 `node $CLI patch --binary $Bin --dsh-root $DshRoot --binding $Binding`。所有路径均须是绝对路径。命令只在本机输出一段 JSON 补丁数组。核对写入上限后，由持有人把数组中的覆盖项合入测试 profile 的 `cordis.patch.yml`，保留其他条目。勿公开绑定文件和输出。该补丁要求先加载本包的 bundle。
4. 在已登记原会话用 `/lingshu-connect` 并经本人审批。使用 `/lingshu-disconnect` 断开。不要依赖自动同意审批。撤权或授权变更后重新生成绑定，不继承旧会话。

## 本机工具和回退

- 可用 `& $Bin skill check evidence-v1` 试用证据核验。个人库用 `init --workspace <新目录> --project example --owner tester` 时，后续 `status`、`studio` 也要带相同的项目和持有人，否则可能返回 `scope`。
- 停用前先断开，保留并单独核对新增写入。回到原来的程序、profile 和原库。不要让 0.12.1 打开已转换的资料。没有反向同步承诺。
- [旧件迁入](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/MANAGED_IMPORT.md) · [内核来源与历史测评](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/RELEASE_NOTES_1.0.6.md)。工程主线可能变化，请按候选清单核对版本。不同题库、预算和模型的历史成绩不代表本包默认准确率。
