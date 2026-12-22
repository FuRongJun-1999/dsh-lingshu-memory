# 用已安装的灵枢试接 DSH

适用于在独立环境里核对受管记忆的读写、主动调阅与人工复核。需要已签发的账户和能认证当前智能体的宿主。自检自建临时账户，不需要提供真实资料。全程保留旧库和日常配置。

## 先验证安装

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

## 宿主绑定谁，谁才能读写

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
- **人工复核**　用户手动输入 `/lingshu-review`，不附正文、编号或凭据。账户须有该范围的 `review` 权。入口默认筛选未验证，按原文、来源和当前版本核准，填写理由及证据引用。切到“已验证”可重新核验。即使本人另有写权，专用页也不能新增、订正或撤回。核准和重开均未注册为模型工具。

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

**验证方式**　在干净虚拟环境安装本次构建的包，按首节运行 `check`。源码目录另跑 `node --unhandled-rejections=strict --test tests/dsh_session.test.mjs` 和 `python -B -m unittest discover -s tests -p test_dsh_installed.py`。原生自检用固定回答，覆盖未绑定、隔会话误读、写重试、核准前后、无关输入、撤回、撤权、关页和卸载。可用 `profile` 输出在独立 Cordis 环境通过 `await ctx.loader.create(entry)` 和 `await ctx.loader.await()` 装配，退出时对返回的编号调用 `await ctx.loader.remove(id)`。

**运行表现**　Windows 上用 DSH 0.2.2-rc.5 和 MCP 2.3.0 试接，原生自检返回 `PASS`，调度测试 24 项、安装和范围测试 4 项通过。另在隔离宿主加载默认只读条目，受限保管的两条原件只在指定会话可查。项目原件经独立复核后可调阅，留存的旧版本仍为未验证。浏览器演练了核准、重开、订正、再次核准、撤回和撤权。没有读取真实记忆、接入外部模型、确认日常宿主身份或执行正式切换。
