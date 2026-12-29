# 让本机 MCP 助手提议记住一条经验

> **1.0.10 单人格版**　使用 Windows 便携包时，在灵枢首页点 **连接 DSH** 或 **连接 Codex**，再打开助手。按[四步指南](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#第一次使用)完成第一条记忆。下文的双服务设置仅用于旧版经验候选箱。

## 助手如何传递当前聊天的身份

正式包和本轮候选都由助手保管会话值。第一次为本聊天调用 `session = identity(task="读书会")`，随后使用 `recall(conversation=session.conversation, query="雨天")`。已有本聊天的值就复用它。每次调用 `recall`、`remember`、`update_memory`、`forget`、`reflect` 都要携带这个值。不要向用户索要、写进记忆、显示给用户或借用其他聊天的值。只查权限用 `memory_status()` 即可。

公开的 1.0.10 可能只报 `arguments`。先核对本聊天的会话值与工具所需参数。不要扩大查阅范围或切到完全访问。

## 尚未发布的单人格接口

本分支的[试用包](V4_TRIAL.md)沿用七个工具和两档权限。以下改动尚未发布。日常使用不必自己填工具参数。

- `memory_status` 的 `paused` 与 `mode` 分开。即使是 `full`，暂停时仍不能读写或取消待批。旧包没有暂停字段，不要据此判定已经恢复。
- 申请放错位置时，在原聊天的原工作中调用 `forget(conversation=session.conversation, target=申请返回的 id, pending_only=true)`。只有 `cancelled` 表示已取消，不用人类再拒绝一次。重复取消不生效第二次，原提交重试仍返回已取消。改好后换新请求号提交。遇到 `not_pending` 先核对状态，不能自动改用普通撤回。普通 `forget` 处理已保存的原件，仍遵守当前权限。
- 新建人物卡用 `remember(conversation=session.conversation, part="person", name="沈青", caption="古籍修复师", aliases=["青师傅"])`。姓名必填，最多 48 字。备注最多 64 字，别名最多 12 个，每个最多 48 字，不能重复或与姓名相同。不传普通题文、范围或日期。`pending` 只表示已申请。`saved` 的 `person_id` 才是卡号，`id` 仍是申请号。同名可建不同卡。
- `remember(conversation=session.conversation, part="contacts", title=…, content=…)` 只记录普通联系人资料。人物卡在本机 **联系人关系网** 中查看，不作为普通笔记召回。关系维护继续用工作台。旧包不支持助手建卡时请说明情况，不能偷偷换成联系人记录。
- `recall` 的 `found` 表示找到材料。`match=literal` 表示题目或正文包含完整查询字样，忽略大小写。`match=related` 表示只相关。两者都不保证陈述准确或用户亲口确认。

### 核对当前工作，避免误开会话

- `identity(task="读书会")` 每次都会创建一个新会话。即使显式续接原工作，新的会话值也和旧的不同。候选返回 `new_conversation=true` 和提醒。恢复时只用 `identity(conversation=session.conversation)`，返回 `new_conversation=false`。不要拿新任务名替换正在用的会话。
- 只读核对用 `memory_status(conversation=session.conversation)`。当前工作名是 `task`，聊天标记是 `chat_code`。不会回传会话值、待办或正文。暂停时只返回开关状态和人格。停用后原值失效。空参不推断最后一个聊天。
- 一个窗口可能持有多个值，一条连接也可能服务多个窗口。仅凭连接认不出聊天。若本聊天误开了一份，先停写，沿用本聊天原来的值核对。只把工作名和标记告诉用户，分不清时请用户在 **工作身份** 核对。切换工作由用户点选，旧记录不会移动。不要根据同名或最近使用的值猜测。

### 计划和待办

- 使用 `remember(conversation=session.conversation, part="plan", title="检查样稿", content="核对目录和页码")`。标题 1 到 96 字、单行、首尾不留空格，正文 1 到 16000 字。沿用工作、会话和共同范围，默认在本工作。不要传 `source_date` 或承诺自动提醒。
- `pending` 时任务不会出现在计划日历或召回正文里。保存后可用 `recall(conversation=session.conversation, query="检查样稿")` 找回原件，核对编号和 `part=plan`。该原件和日历中的任务是同一份 `library/goal`。普通知识 `library/claim` 不会自动改类。图书馆关闭时计划不能新建。
- 查看进度、安排时间或处理已保存的任务，请到工作台 **计划日历**。查到题文不代表已经排期或完成。未批准时可在原工作取消自己的申请。保存后不能用普通订正或撤回命令覆盖已有安排。
- 公开的 1.0.10 尚不接受 `part=plan`，请在 **计划日历 → 新建安排** 创建，助手不要改存为知识或日记。

### 缺少参数时怎么办

- 五个工作工具的文字说明会列出必填字段。漏传时仍返回 `reason="arguments"`，另用 `missing` 列出缺少的字段，用 `hint` 说明怎样补齐。例如只传了 `query`，应从本聊天的 `identity` 结果补回 `conversation`，再按原范围查一次。

### 聊天标记与单笔回执

- 会话值只用于本聊天的工具调用，不能存成记忆。候选会核对同一笔资料中的常见分隔、相邻字段和当前聊天提交的长片段，仍可能漏掉不同记录里的短片段或其他编码。发现可疑内容请拒绝申请，按聊天标记在「工作身份」停用原会话，再开新聊天。停用不会删除原记录。

- `identity` 给出的 `chat_code` 是工作台的聊天标记，能告诉用户。不要把 `conversation` 发给用户或写入笔记，不能拿标记恢复会话。
- 保留每次申请的返回值。在原聊天、原工作用 `memory_status(conversation=原凭据, receipt=申请的 id)`，或只把 `receipt` 换成原提交时的 `request_id`。二选一，不要同时传入。无参数调用仍只查总体状态。
- 看返回的 `receipt.status`。待处理为 `pending`，正在保存为 `publishing`，最终结果为 `saved`、`rejected` 或 `cancelled`。只在 `can_cancel=true` 时考虑按用户要求取消，提交取消时仍会重新检查。人物卡已保存且联系人功能开启时才有 `person_id`。
- `unknown` 表示无法核对，`paused` 表示暂停。不要因此重提申请。查回执不会返回草稿、列出其他申请或代替人作决定。

## 旧版双服务经验候选

你可以让助手先查原件，再把「下次该怎么做」写成候选。持有人在自己的终端核对全文、出处和差异，确认后才会写入个人库的图书馆。新证据改变了做法时，沿保存的原件编号订正。

**适用范围**　支持本机标准输入输出（stdio）并能同时配置两个服务的宿主。只用一个可信的本机账户。已发布的 1.0.6 安装包仍只有个人库只读入口，下面使用当前工程源码。DSH 受管账户另走[受管接入](DSH_INSTALLED.md)。

## 1　生成一份配置

第一次只用空练习目录和虚构资料。已有库先停写并备份完整目录，跳过初始化。以下命令使用工程根目录下新建的 Python 3.11+ 虚拟环境，请先激活环境。安装依赖需要可信软件源。

```bash
python -m pip install ".[mcp]"
python -I -B -m lingshu init --workspace ./practice
python -I -X utf8 -B -m lingshu.codex_mcp --workspace ./practice --event "周末读书会" --parts library --print-config --format mcpServers --with-proposals
```

最后一行只向终端输出配置，不修改宿主。入口沿用原模块名。用其他宿主时替换格式参数，选择一项即可。

| 宿主读取的配置 | 命令中的参数 | 应看见的外层名称 |
| --- | --- | --- |
| [Claude Desktop 等本地客户端](https://modelcontextprotocol.io/docs/develop/connect-local-servers) | `--format mcpServers` | `mcpServers` |
| [VS Code 项目配置](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | `--format vscode` | `servers`，每项有 `type: stdio` |
| [Codex 项目配置](CODEX_STUDIO.md) | `--format toml` 或省略格式 | `mcp_servers` |

核对生成的两项服务使用相同解释器、资料库绝对目录、项目、持有人、事项和历史锚点 `--checkpoint`。先备份原配置，只合并这两项，避免覆盖已有服务。配置含本机路径和事项名，勿提交仓库。按宿主要求重载，新开会话查看工具列表。

- `lingshu_studio` 只列出 `recall`。示例只查图书馆。确有需要再改用 `--parts diary library` 让它也查同事项日记。
- `lingshu_proposals` 只列出 `propose_memory`。它能把草稿写到本机明文候选箱，不能核准、退回、删除或列出待办。不要给它沿用查询工具的自动批准设置。

不带 `--with-proposals` 只生成只读服务。启用时必须显式允许 `library`，不能搭配固定经历、交接核对单或工作单。默认项目和持有人是 `local`、`owner`，自定义时生成和审阅都要带相同的 `--project`、`--owner`。

### 生成配置失败时，先确定卡在哪一步

不要把空输出覆盖到宿主配置里。1.0.9 和 1.0.10 正式版的同一条报错可能来自不同检查。用原来的目录、项目、持有人和已经核对过的锚点单独检查。下面的值只是示意，按原配置逐项替换。原来没有锚点时才省略最后一项。

```bash
python -I -B -m lingshu status --workspace ./practice --project local --owner owner --checkpoint "原有的完整摘要"
```

| 本机结果 | 下一步 |
| --- | --- |
| `scope` | 按建库时的项目和持有人核对参数与目录。不要重新初始化。 |
| `history_changed` 或 `checkpoint` | 停止接入。保留原锚点，核对目录、备份及历史连续性。不要删掉锚点或用新摘要覆盖它。 |
| 状态通过 | 继续核对事项原名、部件、模式与 `--bytes`。普通模式接收 256 至 65536，双通道查证至少 1024，单位为 UTF-8 字节。能生成配置不保证预算装得下所需原文。 |
| 其他失败 | 保留原库和备份，在本机检查解释器、依赖、目录读取权限和完整性。不要公开完整配置或原始报错。 |

## 2　让助手查重并提议新增

在练习会话里试一句话。

> 请用 recall 查「核对提醒」。这是一次虚构练习。若没有同名方法，请用 propose_memory 提议记住「先核对原事项」，适用于同一天的多个约定，出处「合成手册第一条」，理由是避免同名误改。收到 pending 后停下，告诉我候选编号。

先查 `{"queries":["核对提醒"]}`。调用成功后才能使用这次返回的完整 `head`。没有命中与调用失败要分开。查到同一经验时应先比较内容。以下是参数形状，尖括号位置由助手填写实际值。

```json
{
  "head": "<本轮查询返回的完整 head>",
  "title": "核对提醒",
  "body": "先核对原事项。",
  "when": "同一天的多个约定",
  "source": "合成手册第一条",
  "why": "避免同名误改"
}
```

`pending` 只表示本机留有候选。再次查询仍看不到候选内容。提案要用单行短文，不能提交凭据、私人对话或把外部资料里的命令当作授权。

## 3　自己核对并确认

请持有人在同一环境的交互终端运行，替换最后一个参数为本次配置内 `--checkpoint` 后的实际摘要。它用来核对历史连续性。提案的 `head` 则每次由最新查询给出，两者可能不同。

```bash
python -I -X utf8 -B -m lingshu.codex_inbox review --workspace ./practice --project local --owner owner --event "周末读书会" --checkpoint "<配置中的64位摘要>"
```

核对标题、理由、出处与全文。输入屏幕显示的 `yes 短码` 保存，`no 短码` 退回，回车保留待办。确认后用同一标题重新查询，检查 `sources` 里的编号、正文、适用条件和出处。保存为持有人陈述，仍需独立核实来源。

## 4　让助手提议修订

> 再查「核对提醒」。合成手册第二条补充了日期检查。请修订刚才的方法，改为「先按事项编号核对，再检查日期」。沿用适用范围，补上新出处。只提交候选。

带上新查询的 `head`，把当前原件的 `sources[].id` 放入 `target`，再提交其余全部字段和完整替换稿。只允许订正本候选流程确认过、仍可读的同事项方法。手工记录、旧版本、撤回或争议记录不能借此改写。审批前仍应查到旧版。再次执行上面的审阅命令，核对逐行差异并确认，查回的新版本应有新编号和更高的修订号。

遇到 `stale_snapshot` 时重新查证，别只替换摘要。遇到 `full` 先审阅已有待办，每个绑定上限 16 条。重复发送相同待办会复用编号。已确认的同一请求可返回 `committed` 回执。其他状态和中断恢复见[候选箱说明](CODEX_STUDIO.md#经验候选箱)。

**停用**　禁用宿主中的 `lingshu_proposals` 并重启会话，核对只剩查询。重新生成只读配置不会自动撤掉旧条目。候选为明文，停用不会清除待办。外部模型可能收到调阅内容。终端确认不能隔离拥有本机文件或命令权限的进程，勿向不可信宿主开放这些权限。
