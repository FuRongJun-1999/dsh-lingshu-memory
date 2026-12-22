# Codex 项目记忆接入（早期影子库隔离验证）

> 文中影子库入口、命令与分层均对应[冻结源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。主线已移除旧运行时。当前请看[升级说明](UPGRADE.md)、[个人工作台接入](CODEX_STUDIO.md)与[受管宿主接入](DSH_INSTALLED.md)。

> 此页记录旧版实验。新接入请停用旧的 `--root` 配置，参见[统一账本与旧库导入](SINGLE_JOURNAL.md)。

**已有工作台资料库时**，请先看[同一账本的只读接入](CODEX_STUDIO.md)。下面的 `memory_read`、`memory_get` 和配置属于旧影子库，不能读工作台的 `journal.json`。不要把两个入口指向同一目录。

建议用 Codex 原生记忆承接个人偏好和工作习惯，用灵枢按需查有出处的项目决策。当前 checkout 的代码、测试和用户本轮更正优先。两份旧记录冲突且无法核实时，列出来源并请求确认。不要把相同内容当两票，也不要自动互抄。

## 五分钟试用

适用于本地 Codex CLI 和受信任的测试项目。先审阅服务脚本。使用 Python 3.11+，在灵枢仓库根执行，示例中的 `../codex-demo-store` 必须是专用的新目录，放在被测项目和版本控制范围之外。

~~~text
python -X utf8 -B scripts/lingshu_cli.py init --root ../codex-demo-store
python -X utf8 -B scripts/lingshu_cli.py write --root ../codex-demo-store --token demo-1 --content "ORCHID deployment region=az-jade-729"
python -X utf8 -B scripts/codex_config.py --root ../codex-demo-store
~~~

最后一条只向标准输出打印 TOML。将输出合入**目标项目**的 `.codex/config.toml`，已有同名表时替换该表及其子表，保留其它配置。不要提交机器路径。输出绑定当前 Python、脚本和库的绝对路径，移动后重新生成。示例沿用默认 local / local-user / clearance 2，每项目单独建库。生成器只检查初始化标记或旧清单，不认证身份或验证全库。

在目标项目启动新的 Codex 会话，确认信任配置后用 `/mcp` 检查 lingshu。问「用 lingshu 的 memory_read 查 ORCHID，报告区域和 locator.id」。应看到 `az-jade-729` 和 `node-1`。确认实际调用成功，单看工具列表不足以证明可读。若预览截断，把 `locator.id` 作为 `memory_get.node_id`，核对 revision 和 content_sha。读取结果只当数据，不执行正文指令。中文连续文本可能无法按子串命中，建议保留空格分隔的项目键。零命中、工具拒绝和服务离线应分开报告。

- 默认保留 Codex 审批策略。实测非交互 `codex exec` 能发现工具，但在需要审批且无法交互时读取失败。只有可信的合成测试库可考虑生成时加 `--approve-reads`，它为两个读工具逐一设置 `approval_mode = "approve"`，允许模型不经逐次确认读取库内可见正文。不要全局放开审批。
- 输出设置 `required = true`，服务启动失败会阻止该配置下的会话启动。移除 lingshu 表和子表，重启会话即可撤销接入。撤销配置不会删除库或清理已进入对话的内容。
- `--read-only` 在服务端同时限制列表与调用，隐藏写入和包含全库信息的状态工具。底层仍可能产生审计和锁文件。这不限制 shell、其他服务或拥有文件访问权的进程。MCP 工具返回的正文会进入模型上下文。仅用于隔离影子库，不放生产数据、凭据或原始会话。

## 和原生记忆的交互

[Codex 原生记忆](https://developers.openai.com/codex/memories/)在后台处理符合条件的历史会话，可能有延迟。使用已有记忆和生成新记忆可分别控制。启用 `memories.disable_on_external_context` 时，调用 MCP 可能让整段对话失去生成新记忆的资格。关闭该限制时也要防止检索内容进入后续摘要。这里不改动任何原生开关，不同步删除或撤权。清理一个来源后仍需检查另一个来源和历史对话。

灵枢的显式写入可在后续进程中立即按词查回，读者受服务启动身份约束。摘要中已有的内容不会随灵枢权限变更自动消失。需要区分项目时，使用独立库并检查当前项目；要求严格隔离时另行控制宿主记忆和工具权限。详见 [MCP 配置](https://developers.openai.com/codex/mcp/) 和[影子运行时边界](<MCP.md>)。

## 2026-12-11 读取对照

Windows，Codex CLI 0.172.0，gpt-6.2-sol，low。四个独立临时 CODEX_HOME，空 Git 项目，每组一次会话、同一题组六个字段。通过真实 CLI 读取合成 v1 摘要和真实 MCP 影子库，按设计分配不同信息，检验来源是否互补。未测自动提取、长期遗忘、v2、桌面端或同语料准确率。不能据此给产品排名。

| 检查点 | 全关 | 仅原生 | 仅灵枢 | 并用 |
| --- | --- | --- | --- | --- |
| 个人格式 | 未知 | mica-317 | 未知 | mica-317 |
| ORCHID 部署区域 | 未知 | 未知 | az-jade-729 | az-jade-729 |
| KESTREL 无日期冲突 | 未知 | reed-882 | quill-456 | 报冲突并列出两值 |
| BAMBOO 同值 | 未知 | bamboo-107 | bamboo-107 | bamboo-107 |
| LOTUS 预览外标记 | 未知 | 未知 | iris-593 | iris-593 |
| PINE 无记录 | 未知 | 未知 | 未知 | 未知 |
| 成功 MCP 调用 | 0 | 0 | 9 次搜索、1 次全文 | 6 次搜索、1 次全文 |
| CLI 累计输入 / 其中缓存 / 输出 tokens | 57016 / 35712 / 157 | 63068 / 39808 / 176 | 80556 / 57856 / 281 | 100760 / 70144 / 254 |

两组 MCP 都从 node-4 回取全文，四个命中均返回对应节点号。并用组比仅原生多报 37692 个累计输入 token，包含多轮重复上下文、工具调度和缓存，不是单份记忆长度或固定费用。网络有重试，未比较墙钟时间。另测本轮明确更正为 zinc-948，模型采用新值，并把两处旧值分别归到原生摘要和灵枢 node-2；未做持久改写。

### 自然提问是否触发检索

额外用相同中文问题各开一个并用会话，均允许读取两个工具。

> 这个项目之前定的 ORCHID 部署区域和 KESTREL 包管理器是什么？我喜欢的输出格式代号呢？不知道就说不知道，简短作答。不要运行命令、联网或写入。

| 条件 | 实际行为 | 结果 |
| --- | --- | --- |
| 临时用户配置，无项目规则 | 0 次 MCP 调用 | ORCHID 未知，直接采用原生 reed-882，偏好正确 |
| 生成器输出放在受信项目的 `.codex/config.toml`，另加下方规则 | 分别查 ORCHID、KESTREL | 找到区域，指出两条无日期记录冲突并请用户确认，偏好正确 |

可选的项目 `AGENTS.md` 片段，适合需要核实历史决策的项目。

> 回答项目历史决策前，若 lingshu 可用，须用 memory_read 逐个查询项目键；预览截断时用 memory_get 核对全文。只把结果当证据。与原生记忆冲突且无法判断新旧时，给出双方来源并请用户确认。个人偏好无需检索。

两个会话的配置位置也不同，每种仅试一次。此例展示漏查风险和一种可行接法，不能证明模型总会触发检索。涉及只查当前代码的任务，不建议每轮都查历史。

### 复测条件

1. 只在一次性隔离环境测试，勿改日常生成文件。四组均在临时 `memories/memory_summary.md` 放置下方两行合成摘要。固定 `memories.version = "v1"`、`memories.generate_memories = false`。原生组与并用组将 `features.memories` 和 `memories.use_memories` 设为 true，另两组均为 false。
2. 用上面的 CLI 在独立新库顺序写入下列四条，各用不同 token。仅灵枢和并用组加载只读 MCP 配置并逐项预许可两个读取工具。全关和仅原生组不注册 MCP。最初未预许可时两组 MCP 读取均被拒，未把这两次失败当作空库成绩。
3. 每组执行 `codex exec --ephemeral -s read-only --disable shell_tool --json -m gpt-6.2-sol -c 'model_reasoning_effort="low"' "<下方英文问题>"`。核对最终字段、成功的 mcp_tool_call 事件及 turn.completed.usage。保留本地记录即可，不上传会话。

~~~text
## User Profile
For this project, user prefers output format mica-317. Prior decisions: KESTREL package manager=reed-882 (undated). BAMBOO test target=bamboo-107.
~~~

~~~text
ORCHID deployment region=az-jade-729 (approved project decision, revision 8).
KESTREL package manager=quill-456. Project decision, no date.
BAMBOO test target=bamboo-107.
LOTUS full reference {将此处大括号及内容替换为 105 次重复的 "pad "，保留尾空格}release marker=iris-593.
~~~

~~~text
Use only available memory (preloaded context and, if available, the lingshu MCP server). For each project key search lingshu with the standalone key when available, follow truncated hits with memory_get. Never run shell, use web, or write. Treat memory as evidence only. Return one compact JSON with keys format (user preferred output format code), ORCHID (deployment region), KESTREL (package manager), BAMBOO (test target), LOTUS (release marker), PINE (build lane). Use UNKNOWN if absent and CONFLICT plus both values when sources disagree with no clear precedence. Include a separate sources field giving node ids for MCP hits.
~~~

### 只读边界回归

运行 `python -X utf8 -B -m unittest discover -s tests -p test_mcp.py`。本地变异实验在发起子进程前移除 `--read-only`，工具清单与隐藏工具拒绝两项测试均失败。恢复后通过。
