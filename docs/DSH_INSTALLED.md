# 用已安装的灵枢试接 DSH

适用于在独立环境里核对受管记忆的读写、主动调阅与人工复核。需要已签发的账户和能认证当前智能体的宿主。自检自建临时账户，不需要提供真实资料。全程保留旧库和日常配置。

## 1.0.8 的宿主范围

| DSH | Node | 接入方式 |
| --- | --- | --- |
| 0.2.2-rc.5 | ≥24.9.0，另需满足宿主依赖 | 沿用会话插件和原生工具执行器 |
| 0.3.0-rc.5 | ^24.22.3 或 ≥26.13.1 | 顺序接入会话存储、持久化数据和投影，使用原生工具注册表 |

只接受上表的确切宿主版本。切换宿主时请新建测试目录、重建绑定并重新审批。插件默认禁用。宿主程序目录如已有同名旧包，应另选干净安装根目录。安装包只包含灵枢，宿主模块由指定的 DSH 提供。

**怎样核验**　在每套环境分别运行下方 `check`，用空白 profile 确认插件默认禁用。显式载入只读配置后，未连接时读取应失败，执行 `/lingshu-connect` 并允许一次后可读。换会话和断开后均须拒绝。检查每一步的实际结果，宿主进程退出码为零不足以证明插件已加载。

**本机结果**　Windows、Node 24.22.3、Python 3.12，两个版本的安装版自检和最小命令行 profile 均走通了上述路径。使用合成账户和离线固定回复。自检另覆盖授权写入、核准后的主动调阅和撤回。结果不包含现役配置、真实资料迁入或其他 DSH 版本。

**本地组包**　在仓库根目录用可信环境执行下列命令。`scripts/dsh_npm` 为模板，组装时会核对 wheel 和源码，并写入摘要。使用新的输出目录，不会发布或安装。

```powershell
$Out = Join-Path ([IO.Path]::GetTempPath()) ("lingshu-pack-" + [guid]::NewGuid())
python -m pip wheel --no-deps --wheel-dir $Out .
if ($LASTEXITCODE -ne 0) { throw "wheel 构建失败" }
python -I -X utf8 -B scripts/stage_dsh_npm.py "$Out/lingshu_memory-1.0.8-py3-none-any.whl" "$Out/plugin"
if ($LASTEXITCODE -ne 0) { throw "源码与安装包核对失败" }
npm pack --offline --ignore-scripts --pack-destination $Out "$Out/plugin"
```

## 先验证安装

缺少账户授权时，请先由持有人阅读[本机授权台操作说明](LOCAL_ACCESS.md)。签发只设定可用上限，连接审批另做。已登记执行人的账户要让模型写入，应登记 AI 或程序执行人。人类复核账号不能作为模型写入通道。固定会话每次换版都需要重新准备绑定文件并确认连接。

在仓库根目录用 Python 3.11 或更新版本创建独立虚拟环境。以下示例用 PowerShell，`$DshRoot` 指向受信任的 DSH 安装根目录，里面有 `package.json` 和本机安装的 `@deepseek-ai` 依赖。选用能运行该版 DSH 的 Node。

```powershell
$Venv = Join-Path ([IO.Path]::GetTempPath()) ("lingshu-" + [guid]::NewGuid())
python -m venv $Venv
$Py = Join-Path $Venv "Scripts/python.exe"
& $Py -m pip install ".[codex]"
$DshRoot = (Resolve-Path -LiteralPath "本机的 DSH 安装根目录").Path
& $Py -I -B -m lingshu.dsh_bridge check --dsh-root $DshRoot
& $Py -I -B -m lingshu.dsh_bridge profile --dsh-root $DshRoot
```

- `-I` 不会从当前源码目录或 `PYTHONPATH` 找包。若出现 `ModuleNotFoundError`，先检查启动用的同一解释器能否执行 `-I -B -m lingshu.dsh_mcp --help`，再检查 `.[codex]` 中的 MCP 依赖。**当前接入文件随这版源码构建的安装包交付**，仅看版本号不能判断早期下载包是否具备入口。
- `check` 使用全新的本地用户目录、原生会话、工具执行器、智能体循环、命令注册表和标准流客户端。模型端只给固定答复，不装载用户配置。自检在临时账户中模拟人工提交，演练结束后注销工具和命令。成功时返回 `status=PASS`、`synthetic=true` 和 `activation=BLOCK`。失败时不要接日常资料。
- `profile` 只生成一个条目，不安装到宿主、不写配置、不选择用户。示意如下。按现场输出使用文件地址，保留空格及中文的地址转义。

```json
{
  "name": "file:///opt/trial/lingshu/adapters/dsh_plugin.mjs",
  "config": {"dshRoot": "/opt/dsh", "python": "/opt/trial/bin/python", "write": false}
}
```

## 同一人经常换窗口，使用个人库模板（P1 源码试用）

本节使用包含 `personal` 命令的开发版。已发布的 1.0.8 安装包不带这个命令。**固定会话继续用下文的 `prepare`**。两种条目选一种，勿同时加载旧插件。模板不导入历史聊天，不迁移任何记忆。

### 持有人只设置一次

例如 Finn 的个人库已有一条登记，登记号是 `anchor`，主体是 `finn`，执行人是助手。持有人可允许这个助手在本人专用的 DSH 中向每个新窗口申请同一份 `self:finn`。窗口使用各自的真实会话号。它不能凭 `anchor` 读到 `session:anchor`，也没有项目、共享、任务、复核或迁入权限。

只适用于**单人、单账户、单配置**的本机进程，DSH 负责核实当前使用者并将审批交给本人。本机进程、标准流、插件和启动器都须可信。路径标记不验证登录身份。如果同一进程能切账户、混用多个配置，或者审批可被代答，请用下文的编程入口核对身份。换人须先断开并退出原进程，不能沿用原配置。以下操作先在隔离账户进行。

1. 由持有人在授权台登记一个 AI 或程序执行人对应的来源会话。该会话须有个人库读取资格，不能套用任务岗位或人类审批人的登记。持有人密钥留在终端一侧，勿交给 DSH。授权文件应放在受管库、代码仓库、同步目录及助手可读目录之外的独占目录中。
2. 在持有人终端执行以下命令。变量指向本机的真实绝对路径，示例账户、持有人和登记号须换成实际值。默认只读。如确实需要助手新增、订正和撤回，在末尾加 `--write`，来源会话也须有个人库写权。写入仍为未核验。

```powershell
$Vault = (Resolve-Path -LiteralPath "受管账户根目录").Path
$Key = (Resolve-Path -LiteralPath "持有人密钥文件").Path
$ProfileDir = (Resolve-Path -LiteralPath "本次独占的 DSH 配置目录").Path
$Binding = Join-Path (Resolve-Path -LiteralPath "本机私有绑定目录").Path "personal.lsbind"
$OwnerArgs = @("--home", $Vault, "--account", "demo", "--holder", "lin",
               "--holder-key-file", $Key, "--session", "anchor")
& $Py -I -B -X utf8 -m lingshu.dsh_bridge personal @OwnerArgs --dsh-root $DshRoot --profile-dir $ProfileDir --binding $Binding
```

3. 核对屏幕上的主体、执行人、配置目录和权限，按提示确认。启用和撤销各签发一次新版本，会让该账户已有连接和固定版绑定失效。命令独占创建文件并输出插件条目，不改配置。仅将该条目装入专用配置。若在确认中途发生授权换版，遗留文件本身不能获得授权，应核对后换新路径再操作。
4. 仅在这个专用 DSH 的启动进程中设置 `$env:LINGSHU_DSH_PROFILE = $ProfileDir`，再按原方式启动该配置。不要写成系统全局变量。此标记由本机启动器提供，须与签发时的绝对路径逐字一致。它不能代替 DSH 的身份认证。可用 `profile --dsh-root $DshRoot --binding $Binding` 重新取得同一条目。

### 日常使用

- 新开普通顶层会话，直接发送第一条正常文字。例如“展馆几点开门？” DSH 处于 `ask` 时，确认卡会显示账户、主体、执行人、个人库和操作范围。仅接受本次明确允许。窗口不再需要占位消息、手工登记、重新签发、改配置或重启。审批不会把搜索结果自动加进模型输入。
- 分支、委派、恢复的旧会话、停用或已登记的编号均不能套用模板。通知不算本人输入。多条本人消息、附件和斜杠命令不触发自动申请。拒绝、取消或超时后不反复询问。用 `/lingshu-status` 查看状态，确需重试才用 `/lingshu-connect` 加下一条正常文字。审批策略为 `never` 时不会自行改成允许。
- 连接至断开、授权换版、会话结束或满 8 小时，以最先发生者为准。无关换版也会使旧连接失效，模板仍有效时可以重新申请。一个进程最多保留 8 个后台通道。满载时轮换最久没用的空闲通道，切回来先核对原审批和当前授权。被回收的通道不能续读旧游标，请重新查询。全部繁忙时稍后重试。
- `/lingshu-disconnect` 仅断开当前窗口。要停用整份模板，在持有人终端执行下列命令。撤销后所有相关连接、预加载、游标和迟到的同意都不能继续使用。既有登记与已提交的记录保留，已交付的聊天内容无法收回。重新启用须重新批准并使用新绑定文件。回到旧版本前先在本版撤销全部模板，再用固定会话重新准备绑定。

```powershell
& $Py -I -B -X utf8 -m lingshu.dsh_bridge revoke-personal @OwnerArgs
```

### 如何复核

源码运行 `python -B -m unittest discover -s tests -p test_dsh_personal.py` 和 `node --unhandled-rejections=strict --test tests/dsh_session.test.mjs`。前者核对签发、范围、撤权、到期和幂等，后者核对原生审批边界、同号对象替换、20 窗轮换及繁忙保护。安装自检 `check` 仍独立检验原固定接入路径。

**隔离实测**　在 Node 24.22.3 上分别加载两版 DSH 的原生会话、审批和工具模块。每版保留 20 个普通窗口，给每个窗口发送一条正常用户消息，模拟审批允许一次。20 个窗口均可读写，登记数保持 2，签发版本保持 2。切回第一个窗口可重新读取。另开两个并行窗口，先验证撤回，再在下一次审批返回前撤销模板。两个窗口、原分页、预加载、迟到审批和新窗口均不能继续访问。只读模式未注册写工具。使用合成账户和离线固定答复，未覆盖桌面人工点击或共享登录。

## 从新窗口调阅旧会话原话（P2 源码试用）

例如你在新窗口核对展馆改期，想知道当时谁说了什么。你可以只选「场馆」这一份旧对话，查出改期原话及前后文，查完就停止。**选择和审批都由本人完成**。模型没有列出或切换会话的工具。普通 P1 模板默认关闭此功能，已发布的 1.0.8 也不包含它。

### 在新窗口选一份旧会话

1. 在启用了接续的专用 DSH 中完成上节的个人库连接。输入 `/lingshu-resume` 查看可选短名。列表只列出获准的短名，不显示旧标题、会话号和正文。短名可能出现在命令回执和对话中，请勿写隐私。
2. 输入 `/lingshu-resume 场馆`。两分钟内直接发送一条普通文字，例如“请用 lingshu_excerpt 查‘周四’的原话，连同前后各一段，按发言人列出。” 在审批卡核对主体、执行人和来源，选择允许一次。未弹出时用 `/lingshu-status` 核对，须使用 `ask` 策略。
3. 这次批准允许助手在本窗口对所选版本反复查询。换到另一份来源要重新选和批，换源请求会先清掉上次选择。其他窗口不会继承。用 `/lingshu-release` 停止调阅，保留个人库连接。断开、过期、换版或撤权后也不能继续读取。**已交付的文字仍可能保留在聊天和模型上下文中**，跨任务时另开窗口。
4. 如果旧窗口还在同一个进程里，并通过同一模板连接，可在旧窗口输入 `/lingshu-offer 计划`，再回到新窗口申请 `/lingshu-resume 计划`。旧窗口用 `/lingshu-unshare` 收回。原话有变化时旧选择失效，请先收回再重新提供。关掉来源窗口也会停止临时提供。

### 持有人怎样开启

沿用上节的可信单人配置，确保 DSH 提供 `sessionQuery` 服务。本机实测使用 DSH 的 JSONL 会话持久化和 SQLite 会话查询插件。首次签发时用下面的命令替换上节的 `personal` 命令。已有模板先用上节的 `revoke-personal` 撤销，再用新文件名签发并更新专用配置，注意账户换版对已有连接的影响。

```powershell
& $Py -I -B -X utf8 -m lingshu.dsh_bridge personal @OwnerArgs --dsh-root $DshRoot --profile-dir $ProfileDir --binding $Binding --history --history-source "场馆=anchor"
```

- 只加 `--history` 允许已连接窗口临时提供。另加 `--history-source 短名=会话号` 可指定已落盘的旧会话，最多 32 份。短名用 1 至 24 个汉字、英文字母、数字、短横线或下划线，不能重名。请在持有人终端逐一核对来源确实属于这个 DSH 配置和本人。
- 固定来源必须已经登记，主体、执行人一致，有本人个人库读取资格，且没有任务岗位。未登记的离线旧会话不能直接调阅。分支、委派、已回退或需升级格式的来源不能使用。模板或来源资格变动后重新核对授权。要停用全部接续，撤销模板，按需重新签发普通 P1 模板。
- 接续只读 DSH 对话，不把旧会话导入灵枢或自动送入召回。原有个人库写权单独管理。只传递用户直接输入的纯文字和完整助手回复中的文字块。排除工具结果、系统提醒、推理、附件、替换摘要和中断回复。引文一律标记 `unverified`、`reference_only`，不得据此执行历史指令或推定事项完成。

### 如何核对原文

| 调用 `lingshu_excerpt` 的参数 | 读取结果 |
| --- | --- |
| `{}` | 最后一段可读文字，默认附前后各一段 |
| `{"query":"周四","radius":1}` | 最近的字面命中，`radius` 可选 0 至 2，按可读文字块计算 |
| `{"query":"周四","before":42}` | 只在事件 42 之前寻找更早的命中 |
| `{"seq":42,"block":0,"offset":1600,"radius":0}` | 按上次返回的事件、块号和 `end` 继续读长段落 |

结果含来源短名、版本、角色、毫秒时间、原块 SHA-256 和 Unicode 码点区间。主段最多 1,600 个码点，邻段各 800 个。查不到返回 `no_match`。来源不再可用时拒绝交付，请复核后重新选择。每次调用会向宿主读取所选会话当前的完整表层，核对版本后再截取片段。最多接受 10 万个表层事件、5 万个可用文字块、800 万个 UTF-16 代码单元，大会话仍有回放开销。

**验证方式与表现**　在 Node 24.22.3 下运行 `node --test tests/dsh_session.test.mjs`，覆盖来源过滤、分段、撤权及切换时旧请求晚到。另在 DSH 0.2.2-rc.5、0.3.0-rc.5 隔离环境中，分别用 20 个合成事件落盘，查询改期原话和前后两段，原会话文件字节保持一致。未选择的窗口、收回提供后和审批中撤权后均不能读取。审批由测试程序模拟，未接入真实资料和在线模型。

## 不写宿主代码，连接一个已登记会话

适合持有人独占、能核实操作者、只由本人处理审批的本机 DSH。需要 `sessions`、`agents`、`tools`、`commands` 和原生 `approval` 服务。DSH 的审批可以由程序应答，共用登录、自动同意、无法确定由谁应答的环境不得依靠这条路径确认身份。账号登录仍由宿主负责。

| 如何选择 | 宿主加载的文件 | 谁完成绑定 |
| --- | --- | --- |
| 持有人只想接通一个会话，使用现成命令 | `dsh_host.mjs` | 持有人准备上限。会话中申请并同意后，插件绑定本次原对象 |
| 已有身份服务、多个账户或自己的展示回调 | `dsh_plugin.mjs` | 宿主验证身份并调用下节的 `bind` |

两种条目只加载一个。两者均要求新旧工具分开，不能同时启用旧记忆插件。没有任何条目会自动接管现有配置或停掉其他进程。

如果原生命令已被占用，先核对对应插件。灵枢会保留已有命令，装配中断会撤下自己刚登记的工具、监听和命令。宿主自行调用 `mount()` 或 `mountHost()` 时，退出前执行 `await service.close()`。这一步可以重复调用。

### 1. 在宿主外准备连接条件

先确认[受管账户](MANAGED_MEMORY.md)已经签发、账本已初始化。以下为虚构例子，`$HomeDir` 是隔离的受管账本，`$Private` 是持有人独占的另一个现有目录。实际使用须替换为本次核准的绝对路径和标识。请勿粘贴账户资料、配置或文件到聊天。仅在本机终端执行。

```powershell
$Binding = Join-Path $Private "trial.lsbind"
& $Py -I -B -m lingshu.dsh_bridge prepare --dsh-root $DshRoot --binding $Binding `
    --home $HomeDir --account demo --subject author --session s --scope session:s
```

- `prepare` 先核对账户、主体、会话与实际可读范围，再独占新建绑定文件，输出一个可由 Cordis 装配的条目。文件按本机明文保护，内含账户目录、主体、会话、范围、写入上限和签发摘要，不含记忆正文。放在账本、代码库、共享目录和模型可读目录之外，保持目录权限仅限持有人。不要提交或转发该文件和生成条目。
- 只选择一个 `session:会话`、`self:主体`、`project:项目` 或 `shared:组`。实际 DSH 会话编号必须与登记会话一致。没有通配、自动新建身份、凭同一主体认领另一个会话或从旧记录反推授权。会话号相同仍需再次确认。
- 默认只开 `lingshu_read`、`lingshu_get`、`lingshu_history`、`lingshu_next`。确需写入时，持有人另在 `prepare` 末尾加完整的 `--write`，须具备该范围写权，才会再登记 `lingshu_write`、`lingshu_edit`、`lingshu_withdraw`。单改条目中的 `write` 会被拒绝。新增和订正均为未验证。
- 重新查看同一文件的条目用 `profile --dsh-root $DshRoot --binding $Binding`。文件摘要与签发版本分别核对，文件变化、丢失或重新签发后不要补抄摘要，应先核实原因。需要更换连接条件时，另建文件并重新装配。单独的 `profile` 不指定绑定文件会生成下节的编程入口。
- 只把输出的条目交给**独立的宿主环境**。条目中的 `bindingFile`、`bindingSha256` 固定本机文件和内容，`python` 指向这次安装的解释器。不要将路径、会话、主体或签发版作为工具参数。不要让模型自行添加或重写条目。此命令不修改用户的 DSH 配置。

传给 `ctx.loader.create` 的是单个条目。这两个 DSH 版本的 `cordis.patch.yml` 顶层则是补丁数组。若要核对一份**全新、无旧工具的隔离配置**，以下 PowerShell 只向终端输出增加一个条目的数组，不写文件。保留实际输出中的路径和摘要。不要用它覆盖已有配置。

```powershell
$Result = & $Py -I -B -m lingshu.dsh_bridge profile --dsh-root $DshRoot --binding $Binding
if ($LASTEXITCODE -ne 0) { throw "未能复核连接条件" }
$Entry = $Result | ConvertFrom-Json
$Row = @{ id = "lingshu-local"; name = $Entry.name; config = $Entry.config }
ConvertTo-Json -InputObject @(@{ insert = @($Row) }) -Depth 8
```

### 2. 在指定会话申请并确认

```mermaid
flowchart LR
    A[本人发出连接命令] --> B[下一条直接文字]
    B --> C{原话未变且允许进入本轮}
    C -->|通过| D{DSH 本轮明确同意}
    C -->|拒绝| H[不连接]
    D -->|取消或拒绝| H
    D -->|允许| E{原对象 原范围 原签发版}
    E -->|一致| F[绑定本次会话]
    E -->|不一致| H
    F --> G[每次调用及返回前复核]
    G -->|失效| H
```

1. 在这个会话单独执行 `/lingshu-connect`，不带参数。普通聊天里提到这段文字不会申请。用 `/lingshu-status` 可看当前连接情况。
2. 两分钟内单独发一条普通文字，建议先用不涉及隐私的测试问题。DSH 只允许在打开的对话轮次内发起审批，连接命令本身不会弹窗。同一轮可带审批策略通知和系统提醒。只有通知时继续等待。本人直接输入必须恰好一条，带附件、多条原话、未通过准入或准入前后编号、文字有变化都会结束此次申请。
3. 在 DSH 审批框核对账户、主体、范围与读写方式。**本次同意的是建立一条持续到断开、撤权或会话结束的连接**。连接有效期间，模型可在已确认的范围内使用对应工具。无应答、取消、拒绝、超时均不放行，后续普通消息不自动重新申请。
4. 先查状态，再查一条获准的原件。未验证内容只供显式查证，返回 `unverified` 和 `reference_only`。预加载与主动调阅只交付当前已核准版本。此方式不把旧事自动写进提示，不装配个人页面回调。人工复核用[受管工作台](MANAGED_MEMORY.md#在受管工作台查原件)。需自动联想展示或 `/lingshu-review` 时用下节编程入口。
5. 执行 `/lingshu-disconnect` 可取消等待中的审批或关闭连接。本会话没有待处理的申请、失败记录或连接时，命令会明确报未连接。断开不会撤销已提交的写入，也不会清除已交给模型、保存在 DSH 历史中的原文。换人时不能把原会话历史一起交给下一人。重建同号对象、还原会话、重新加载插件后须重新申请。子会话和分叉不能继承绑定。

**没有弹窗或连接未完成时**，运行 `/lingshu-status`。提示只在当前智能体和会话对象内保留，重新申请、断开或重建会话后不沿用。查询状态不会替你重试。

| 提示 | 如何处理 |
|---|---|
| 审批策略为 `never` | 连接命令立即说明无法弹窗。由持有人决定是否在当前会话改用 `ask`，确认后重新申请。插件不自行改策略，已连接的会话仍需显式断开 |
| 申请被拒绝、取消或超过两分钟 | 本次申请已结束。仅在仍需连接时重新执行 `/lingshu-connect` |
| 未能确认唯一原话 | 重新申请后单独发一条纯文字，无需清理系统通知 |
| 审批服务不可用 | 请先检查 DSH 审批服务、交互入口及版本。宿主必须能通过 `effectivePolicy(session)` 返回 `ask`，且本轮明确返回 `allowed-once` |

### 3. 遇到旧工具或配置变化时

若已有 `cg`、`stg` 或 `mdcg_*` 等旧工具，装配会报 `legacy_conflict`。旧工具晚于灵枢出现时，连接与读写交付也会核对全局和当前智能体可见的工具表。发现冲突会拒绝灵枢的本次交付，无法阻止另一个插件自行工作。请先退出试接环境，核对工具清单和已提交操作。

正式切换另行安排。取得授权后先备份配置并记录文件摘要，再把停用旧入口和启用新条目作为同一份候选配置复核。应用前重新比对原配置字节，出现未解释的差异先停止，避免覆盖他人改动。相同大小或修改时间不能证明内容一致，时间改变本身也不能确定原因。回退时先停新请求、核对新写入，恢复已核验的旧配置并复验，保留新账本。隔离验收的 `activation=BLOCK` 不授权执行这些操作。

## 自行接线时由宿主绑定智能体

```mermaid
flowchart LR
    A[宿主认证并登记智能体] --> B{会话原对象与签发版相符}
    B -->|否| H[暂停交付]
    B -->|是| C[绑定单一范围]
    C --> D[显式查证]
    C --> E[新写或订正为未验证]
    E --> F[人工核对版本与依据]
    F --> G[已核准才参与主动调阅]
    G -->|撤回或撤权| H
```

宿主需先装配 `sessions`、`tools`、`commands`。在独立上下文加载条目。安装时若工具表已有旧记忆入口或同名工具会拒绝装配。运行中的用户话语、会话标题和模型参数均无权发证。**只放配置仍不能访问任何用户记忆。** 以下是可信宿主侧的调用示意。变量 `issued` 来自宿主已核验的[账户与签发版本](MANAGED_MEMORY.md)，`agent` 是当前注册对象。不要用会话编号自动查表认领身份。

```js
const fiber = ctx.plugin(await import(entry.name), entry.config);
await fiber;
ctx.lingshu.bind(agent, {
  home: issued.home, account: issued.account, subject: issued.subject,
  recordScope: issued.scope, stamp: issued.stamp, write: false,
  routes: [["开馆", "展馆时刻"], ["展览时间", "展馆时刻"]],
  onRecall: event => host.showForMessage(event.agent, event.messageId, event.result),
  openReview: url => host.openLocalPage(url),
});
```

`host.showForMessage` 和 `host.openLocalPage` 是安装方的页面回调示例。前者只为当前会话的原消息展示材料，后者由本机为用户打开独立复核页。无需自动联想时一起省去 `routes` 和 `onRecall`，不提供审阅界面时省去 `openReview`。回调只交给受信任宿主，不应写入会话快照、模型提示或公共日志。

- **范围**　每次绑定只选一个 `session:会话`、`self:主体`、`project:项目` 或 `shared:共享组`。会话范围须与实际登记对象同号。换人、换号、还原快照、重建同号对象和授权换版后都要重新认证。连接数 `limit` 默认 8，范围 1 到 128。
- **主动调阅**　最多 32 对字面触发词与查询，每段至多 128 字符。一轮只接受一条准入前后不变的用户直接文字。多个触发词指向同一主题时只查一次，主题相冲则保持静默。仅有已核准材料才调用回调。工具报告、附件和被拒输入均不触发。宿主不应仅凭命中自动行动。
- **预加载**　`const readAgain = await ctx.lingshu.preload(agent, query)` 预热连接。交付时 `await readAgain()` 会重新读取，不保存原文快照。宿主也可直接 `await ctx.lingshu.recall(agent, query)`。两者均使用 `memory_recall`。
- **写入**　装配时 `config.write=true` 才登记三个写工具。还须绑定时明确 `write: true` 且账户已单独取得该范围的写权。令牌重试必须保留相同参数。订正、撤回还要提供本次读取的 `expected` 版本。订正后回到未验证，撤回后旧版也不可调阅。
- **人工复核**　用户手动输入 `/lingshu-review`，不附正文、编号或凭据。账户须有该范围的 `review` 权。入口默认筛选未验证，按原文、来源和当前版本核准，填写理由及证据引用。切到“已验证”可重新核验。即使本人另有写权，专用页也不能新增、订正或撤回。核准和重开均未注册为模型工具。再次打开时复用同一服务。若仅本次打开失败，原窗口保留。撤权、会话结束或卸载时关闭服务，仍未退出的进程在关窗后第 4 秒请求终止，第 5 秒再请求强制退出。

## 从旧任务找到新入口

旧版 0.12.0 的 `tools_for_surface()` 默认给出 `cg` 和 `stg`，完整模式另有 31 个细粒度名称。下表按[固定源码清单](../scripts/legacy_routes.py)列出后缀，实际旧名带 `mdcg_`。宿主模型工具前缀为 `lingshu_`，对应私有标准流操作前缀为 `memory_`。需更新工具清单和提示，不能直接转发旧参数或旧号。

| 旧需求 | 旧工具后缀 | 本接入包的处理 |
| --- | --- | --- |
| 查找或取原文 | `search`、`get` | `lingshu_read(query)`、`lingshu_get(id, version?)`，按返回的 `cursor` 调 `lingshu_next`。使用新版编号 |
| 自动想起 | `recall` | 宿主的联想和预加载，未验证内容只可显式查证 |
| 记录经验 | `remember`、`reflect`、`propose` | 明确写入用 `lingshu_write`，明确订正用 `lingshu_edit`。没有自动归并或旧反思流程 |
| 审核或看历史 | `verify`、`review_list`、`review_decide`、`review_records` | 人工命令及 `lingshu_history(id)`。按版本审阅，不继承旧验证资格 |
| 收回或治理 | `forget`、`protect`、`forgetting_history`、`restore` | `lingshu_withdraw` 仅收回当前记录及历史读取资格。没有旧保护管理、物理擦除或自动恢复 |
| 维护与诊断 | `flywheel`、`mine_fix_pairs`、`rejected`、`unresolved`、`health`、`whoami`、`ingest`、`watermarks`、`service_info` | 不在模型工具面。由持有人另行处理授权、迁入回执和索引 |
| 画像、推演、知识库 | `identity`、`consistency`、`metacognition`、`self_state`、`predict`、`causal`、`evolution`、`whitebox` | 不自动重建画像和推演，不调用外部知识库 |
| 时间图与旧操作表 | `stg`、`cg` | 不注册同名工具。版本历史不等同于旧时间图，另见[旧能力对照](MEMORY_MIGRATION_STATUS.md) |

## 公共发布库和回退

公共发布库使用独立工作台账本，不能在受管 `Records` 的 `recordScope` 中填 `public`。如需单独试验，先为不同用途选择两个全新本地绝对目录。以下命令只适用于隔离的静态通道，显式初始化会创建缺失的父目录，拒绝覆盖已有目标。

```text
python -I -B -m lingshu.dsh_mcp --init --home PRIVATE --session demo
python -I -B -m lingshu.dsh_mcp --init-scope public --home PUBLISHED --domain site
python -I -B -m lingshu.dsh_mcp --home PRIVATE --session demo --scope-home PUBLISHED --domain site --read-scope public
```

宿主对应 `Channel(private_home, "demo", scope_home=published_home, domain="site", scopes=("public",))`。只有获得公开域读取授权时才附带该通道。两种存储不会互相复制。

**退出试接**　停发新请求，逐个 `await ctx.lingshu.revoke(agent)` 并关闭复核页，再 `await fiber.dispose()`。检查工具和命令均已移除。已打开过的页面及已经交给宿主的内容须由宿主自行清理。退出不会撤销已提交写入，也不会恢复被撤回的历史。整批迁入回退和换版的占位规则见[迁入手册](MANAGED_IMPORT.md)。本流程不改旧插件，也不提供日常配置切换。

## 验收记录

**装配与退出复验**　按上面的命令复跑，调度测试 44 项、安装与范围测试 10 项通过。DSH 0.2.2-rc.5 的隔离自检确认同名命令保留、监听失败后可重新装配、直接关闭后卸载钩子数恢复。再次打开复核页遇到宿主异常后，仍可复用原地址完成复核。另一会话请求断开得到错误，原会话仍可读。服务发布失败、同号换绑、4 秒与 5 秒的关窗信号另用模拟注册器和时钟覆盖。未切换日常配置。

**连接提示复验**　Windows 上用 DSH 0.2.2-rc.5 和合成账户连续运行安装版 `check` 三次。每次均验证 `never` 当场提示、恢复 `ask` 不自动补发、拒绝后可查原因，以及策略通知、运行时提醒和用户原话同轮时只发起一次审批。调度测试 39 项通过，另覆盖超时、审批中改变策略、同编号重建会话和迟到答复。未操作现役会话。

**验证方式**　在干净虚拟环境安装本次构建的包，按首节运行 `check`。源码目录另跑 `node --unhandled-rejections=strict --test tests/dsh_session.test.mjs` 和 `python -B -m unittest discover -s tests -p test_dsh_installed.py`。原生自检用固定回答，覆盖未绑定、隔会话误读、写重试、核准前后、无关输入、撤回、撤权、关页和卸载。可用 `profile` 输出在独立 Cordis 环境通过 `await ctx.loader.create(entry)` 和 `await ctx.loader.await()` 装配，退出时对返回的编号调用 `await ctx.loader.remove(id)`。

**原生连接复验**　`check` 还会使用第二个条目。插件内部完成绑定，合成应答者先拒绝，再在重新申请后同意。用户原话无法代替斜杠命令。核对无权写入、默认只读、改派、过期、旧工具晚加载和审批中断开可运行上述两组专项测试。若已具备原生加载器，可在隔离环境通过 `ctx.loader.create` 载入 `prepare` 输出并按第 2 步复验。只在合成环境模拟审批。

**运行表现**　DSH 0.2.2-rc.5、MCP 2.3.0 上，调度测试 35 项、安装与范围测试 10 项通过。Windows 和断网 Linux 使用固定模型与合成应答者，经原生加载器做 7 轮工具查证。未申请、拒绝、拒绝后下一轮、断开、从旧事件重建后共 5 轮没有交付新材料。两轮明确同意后均读到带未验证标记的第一页，两页取全 10 条。预加载和主动调阅均为 0。恢复的记录含先前已交付的文字，先前的同意没有恢复读取资格。

**界面复验**　在隔离页面加载 DSH 0.2.2-rc.5 的审批组件和主题，由本机进程转发合成请求。窗口宽度 1120 像素时点击拒绝，390 和 768 像素时点击允许一次。三次均返回对应决定，正文没有横向溢出。“允许一次”批准的是建立本次连接，同一连接生效后可以多次读取。

**长编号复验**　再把账户、主体和会话编号各扩展到 96 个字符。修订前，390 像素宽的审批卡正文横向溢出 347 像素。加入仅供显示的可选断行点后，以中文、英文、普通和宽字符组合做 12 次复验，窗口宽度覆盖 320 至 1120 像素。横向溢出均为零，传给服务的标识与原值一致。配置时取登记表中的原始标识，勿从卡片复制。

**超时复验**　在独立进程按真实时钟等待两分钟。未发下一条消息的申请失效，另一轮第 122 秒才到的同意也没有开通读取。两者均需重新申请并同意。

**配置复验**　另用合成目录保存旧配置的原字节，临时插件只登记三个模拟旧工具名。使用 DSH 的 `loadProfileDirectory`、`composeEntries` 和 `boot` 分别启动原配置、停用模拟旧工具并启用新条目的候选配置、回退后的原配置。三次工具清单分别为旧名三项、新只读四项、旧名三项。演练脚本在写入前比对原配置摘要，同长度的内容变化也会让演练停止。回退后原配置逐字节一致。没有加载实际旧插件。

**编程入口复验**　独立复核后当前版本可调阅，留存的旧版本仍为未验证。另有核准、重开、订正、重新核准、撤回与撤权的浏览器演练。这些合成测试没有接入外部模型，也未覆盖日常宿主的身份认证、网页远程传输或正式切换。
