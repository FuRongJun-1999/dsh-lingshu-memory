# MCP adapter（stdio）

`scripts/lingshu_mcp.py` 把隔离影子运行时暴露成 MCP server：**stdio + 换行分隔的 JSON-RPC 2.0**，纯标准库。

## ZCode 核心实测

瘦身后的核心 MCP 面已按标准 stdio 客户端形态完成隔离实测：`memory_write`、`memory_read`、`memory_get`、`memory_status` 四工具组成写入→检索→全文回读→状态闭环；幂等重放、token 冲突、主体隔离、reader ceiling 和未知参数拒绝均通过。完整结果见 [ZCode 核心 MCP 实测](<ZCODE_COMPATIBILITY_TRIAL.md>)。本记录不包含旧 `cg/stg` 兼容，生产认证、跨主机持久性与掉电恢复仍未验收。

## 启动

```text
python -X utf8 -B scripts/lingshu_mcp.py --root ./store --principal alice --tenant local --clearance 2
```

`--root` 指向一个已 `init` 过的目录（`scripts/lingshu_cli.py init --root ./store`）。本进程只服务**一个**调用者身份：principal / tenant / clearance 全部来自启动参数。

## 已实测的范围（不含推测）

| 项 | 状态 |
|---|---|
| 行协议直接驱动（initialize / tools/list / tools/call / ping） | **已实测**（`tests/test_mcp.py`，35 例，跑法与门禁同） |
| 写入→检索→状态往返 | **已实测**（写回 `node_id`/`revision`，读回 1 条并给出 locator） |
| 拒绝走 `isError: true` + `error_code` | **已实测**（`NOT_FOUND_OR_DENIED`） |
| 未知工具/方法/坏行 | **已实测**（`-32602` / `-32601` / `-32700`，坏行后流不断） |
| 官方 SDK 握手（Python mcp 1.30.0 / Node @modelcontextprotocol/sdk 1.32.2） | **由外部复测实测**（2026-12-07），不是本仓自测 |
| DSH 宿主整链接线 | **已实测（2026-12-07）**：用 `dsh <profile> --patch <overlay> <任务>`（headless 是 profile 名，不要写进任务文本） 真实加载 @deepseek-ai/dsh-mcp-client，工具以 mcp__lingshu-memory__memory_{write,read,get,status} 暴露，写入回 node-1/rev 1，读回同 content_sha；web profile 已登记，需重启 DSH 生效 |

## 读回的截断是显式声明的

- 写入有两个上限，先到者生效：65,536 个 Unicode 码点，或规范化请求 131,072 字节（中文约 4.3 万字）。超限回 CONTENT_TOO_LONG，error.data 给 limit_chars 与 limit_bytes。
- memory_read 每个命中带 body（预览）、body_length（截断前长度）、truncated、limit（预览上限，不是命中条数上限）。
- 当前预览上限：MCP 400 码点、CLI 120 码点；超出时 truncated=true 且 body_length 可核对。
- 需要全文时调用 memory_get（把 memory_read 返回的 locator.id 传给 node_id）。

## 帧与入参的硬限制

- 单帧上限 262,144 字节（**不含行尾换行**）：正好 262,144 字节的帧通过，262,145 被拒并回 -32600（message 为 request too large: limit 262144 bytes），流继续可用（旧 lab 的 256KB 上限已搬过来）。
- 入参只接受 schema 里声明过的键，多余键回 -32602（unexpected argument: ...），不做静默忽略。
- 参数类型错（如 limit 传字符串）回 -32602，客户端 SDK 侧表现为 MCPError。

## 官方 SDK 握手（本仓 2026-12-07 实测记录）

用 Python 官方 SDK 的真实 stdio_client + ClientSession 跑通。本机装的是 mcp 2.3.0，外部复测环境装的是 1.30.0，两个版本都在同一组四工具上握手成功：

~~~text
protocolVersion: 2024-11-05
serverInfo: lingshu-shadow-runtime 0.1.0
tools: ['memory_write', 'memory_read', 'memory_get', 'memory_status']
write is_error: False   {"audit": "ok", "commit_status": "committed", "durability": "process", "node_id": "node-1", "revision": 1}
read  is_error: False   {"hits": [{"body": "night shift banana", "body_length": 18, "truncated": false, "limit": 400}]}
get   is_error: False   {"found": true, "body": "night shift banana", "body_length": 18}
refused is_error: True  {"error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate", "outcome": "error"}
typed call raised: MCPError limit must be an integer
~~~

这一节只覆盖客户端 SDK 层。DSH 整链见下一节，[Codex 接入与实测](<CODEX.md>)单独记录。

## DSH 宿主接线实测（2026-12-07）

用 DSH 自身插件栈加载本适配器（先用 overlay 验证，不改 web 配置）：

~~~text
node bin.js <profile> --patch lingshu_mcp_overlay.yml headless "<任务>"   # headless 本身就是 profile，别再传 --profile
→ 工具名: mcp__lingshu-memory__memory_get / memory_read / memory_status / memory_write
→ memory_status: root=<store 根>, node_revisions=0, marker=true, manifest_valid=false, store_wide{manifest=true}
→ memory_write: commit_status=committed, node_id=node-1, revision=1, durability=process, audit=ok
→ memory_read: records=1, body=dsh-wiring-probe, body_length=16, truncated=false, locator id=node-1
~~~

web profile 已登记同一服务（<DSH_HOME>/profiles/web/cordis.patch.yml 的 mcp-lingshu-memory 块，改前备份为 .bak-mcp-lingshu-<时间戳>）；patchReload=startup，重启 DSH 后才生效。

## 协议要点

- 版本：`2024-11-05`；每条消息一行 JSON，没有 `Content-Length` 头
- 方法：`initialize`、`notifications/initialized`（无响应）、`ping`、`tools/list`、`tools/call`
- 响应：成功 → `result`；协议错误 → `error{code,message}`；**业务拒绝**放在 `result.isError = true` 里，正文是 JSON 字符串
- 完整性失败（`INTEGRITY_FAILURE`）走 `error(-32603)`，不是 `isError`——这是运行时异常与结构化拒绝两套风格的现状，见 [RECOVERY](<RECOVERY.md>)

## 工具

启动时可选 `--read-only`，此时仅列出并接受 `memory_read`、`memory_get`。直接调用写入或查看全库状态返回 -32602。该选项限制 MCP 工具面，底层仍可写审计、锁等运行数据。默认仍提供下表四项。

| 名称 | 入参 | 返回 |
|---|---|---|
| `memory_write` | `content`、`token`（幂等）、`at`、`readers`、`sensitivity` | `commit_status`、`node_id`、`revision`、`audit` |
| `memory_read` | `query`、`limit`、`at` | `records`、`hits[]`（locator + 正文前 400 字） |
| `memory_get` | `node_id`、`at` | `found`、`locator`、完整 `body`、`body_length` |
| `memory_status` | — | `node_revisions`、`counts_scope`、`marker`、`manifest_valid`、`broken_node_ids`、`shared{manifest,unreadable_revisions}` |

写入者本人**必须**在 `readers` 里，否则运行时拒绝（`NOT_FOUND_OR_DENIED`）——这是设计规则，不是 adapter 的额外限制。

## 边界

1. **无认证**：谁能启动进程谁就是这个身份。不要把它直接暴露到网络。
2. **单写者并发**：并发由运行时的跨进程写锁兜底（`locks/write.lock`），adapter 不额外排队。
3. **只读词法检索**：中文不加空格时整句算一个词项，检索不稳（同 [QUICKSTART](<QUICKSTART.md>))。
4. **不是生产部署**：文件 + fsync，不是 WAL/CAS；掉电未验证。
5. **没有 resources / prompts / 流式**：只实现 tools 这一层。


## 库的「已初始化」怎么判定

- `scripts/lingshu_cli.py init --root <dir>` 会在根下写 `store.json`（`{"format": 1, "tenant": ...}`）。
- 没有 `store.json` 时，只有**加载器自己也认的清单**才算旧库：`manifest.json` 必须是对象、
  键集完整（schema_version / node_seq / content_generation / policy_generation / graph_epoch /
  nodes / manifest_sha）、`nodes` 是对象、`manifest_sha` 与内容一致。这条判据由
  `shadow_runtime.store.validated_manifest` 提供，加载器与门禁共用。
- 两者都不满足 → `STORE_NOT_INITIALISED`（`-32602`，`data.next_action` 给补救命令），**且不创建目录**。
- 老库两条出路：库里有合法清单就直接可用；一条都没写过则重跑一次 `init` 补标记。
- 换租户重跑 `init` 会改写 `store.json`，输出报 `state: tenant-changed` 与 `previous_tenant`；
  旧记录不丢，新租户看不到它们。

## 三个行为约定

- `readers` 传空数组等同「没给」：实际读者上限是服务端 principal，本服务不提供「谁都不可读」的写入。
- 正文被改过一条时**整库读失败**（fail-closed，`INTEGRITY_FAILURE`；MCP 侧只给 `code/message`，`next_action: inspect_store` 只出现在 CLI 的输出里）；
  `memory_status` 把该条记进 `broken_node_ids` 并从 `node_revisions` 里扣掉，按原始字节写回即可恢复。
- `token` 是 1–128 字符，`content` 至少 1 字符且必须能编码成 UTF-8；越界回 `-32602` 并说明字段与边界。
- **要可重试，就显式给 `at`**。指纹覆盖生效时刻：不传 `at` 时服务端各取「现在」，两次请求的时刻不同，于是同 token 的重试会被判成 `TOKEN_PAYLOAD_CONFLICT`（不是重放）。跨入口重放（CLI 写、MCP 重放，或反之）在 `at` 相同且显式时成立。
- `memory_status` 的 `status_schema` 目前是 6；字段集换过两次，客户端应按它判断版本，`serverInfo.version` 与发布 tag 同名（门禁断言：HEAD 落在 tag 上时两者必须相等）；契约版本见 spec/core.json 的 0.2.0。
- 损坏规模看 `broken_count`（本租户坏条总数），`broken_node_ids` 只给 10 个样本；`store_wide` 明确标 `scope: all-tenants`，里面的计数不按租户过滤。

- 单帧 JSON 嵌套上限 64 层；更深一律 -32700 并在消息里点名上限（先做括号扫描，不进 json.loads）。
- 支持 JSON-RPC 批量（数组帧）。批量**属 2024-11-05**：MCP 在 2025-03-26 加入批量、2025-06-18 又移除，本服务协商的协议版本是 2024-11-05，所以保留。批量里每个元素单独处理，通知不回包；空数组 `[]` 回一条 `Invalid Request`；嵌套数组 `[[...]]` 同样回一条 `Invalid Request`（不把数组包进数组回，否则调用方对不上请求序号）；全是通知时整帧不回。
- store.json 若是符号链接，视为不可信：memory_status 报 indeterminate / marker_is_symlink，写入回 STORE_NOT_INITIALISED（-32602）。
## 迁移：store.json 是符号链接时

旧部署可能把 `store.json` 指向仓外文件。0.2.x 起这种布局被**明确拒绝**（写入回 `STORE_NOT_INITIALISED`，status 报 `indeterminate / marker_is_symlink`），因为无法确认它指的是这个库。这是与旧部署的兼容断点，不是 bug。

迁移方式（任选其一，都不改数据）：

1. 把标记换成普通文件：删掉链接，写入 `{"format": 1, "tenant": "<原 tenant>"}`，内容与原目标一致。
2. 只做只读迁移：复制整个库到新目录（跟随链接内容），在新目录上跑 `lingshu init` 重建普通标记。
3. 若原目标在仓外且必须共享，改为每次同步复制，而不是继续用链接。

不接受的做法：让适配器跟随链接读写（会绕过「这是哪个库」的判断）。


- `next_action: refresh_snapshot` 在 CLI 侧对应 `lingshu_cli.py refresh-index`（重建 `index/inverted.json`）。status 的 `index_state` 为 present / missing / invalid；缺失或损坏时 integrity_state 报 indeterminate（`index_unavailable`），刷新后回到 healthy。

## 时间域与查询边界

- `at` 只接受 1970-01-01T00:00:00Z 到 2030-01-01T00:00:00Z 之间的整数秒时刻；越界一律回 `INVALID_INSTANT`（-32602），不再表现为完整性故障或鉴权失败。
- `memory_read` 的 `query` 限 1 到 4096 个字符，越界回 -32602 并在消息里写明上下界。

## memory_status 字段口径（status_schema: 6）

| 字段 | 作用域 | 含义 |
|---|---|---|
| `status_schema` | 契约 | 7；6 → 7 加 `unreadable_intents` 与 `audit_ledger_unreadable`（读不整的 intent 与 token 台账分别计数——一个进不了恢复流程，一个让链无法核验，两者都不能让库自报健康）；5 → 6 加 `pending_transactions`（未完成事务数，非 0 时 integrity_state 报 indeterminate / recovery_pending，链已损坏时 corrupt/audit_chain_reset 优先）；4 → 5 加 `audit_state` 与 `audit_entries`；1 → 2 起用 `expected_nodes` 并把 `shared` 改名 `store_wide`，2 → 3 加 `integrity_state` 与 `integrity_detail`，3 → 4 加 `index_state`，4 → 5 加 `audit_state` 与 `audit_entries` |
| `root` / `marker` / `manifest_valid` | 库级 | 根路径、标记是否有效、清单是否被加载器认 |
| `node_revisions` | 本租户 | 验证通过的本租户修订数（与 `expected_revisions` 同口径，按修订计） |
| `broken_count` | 本租户 | 验证失败的修订数（缺文件、元数据不符、摘要不符都计入） |
| `expected_nodes` / `expected_revisions` | 本租户 | 清单声明的节点数 / 修订数（后者是 `active_revision` 之和）；清单不可用时为 `null` |
| `broken_count` / `broken_node_ids` | 本租户 | 摘要不匹配的修订总数 / 最多 10 个样本 id |
| `orphan_revisions` | 本租户 | 盘上存在但清单没有认领的修订数；清单无效时为 null |
| `integrity_state` | 本库 | 四态：empty / healthy / corrupt / indeterminate |
| `integrity_detail` | 本库 | 短因由：initialised_without_records / valid_empty_manifest / manifest_missing_with_data / broken_revisions / revision_count_mismatch / audit_chain_reset / audit_ledger_unreadable / intent_ledger_unreadable / recovery_pending / no_store_marker / scan_error:<异常名> |
| `audit_state` | 本库 | 审计链状态：ok / missing / failed。`failed` 包含「链被重置」——链行数少于已提交 intent 数，说明 `audit/audit.jsonl` 被删过或从未追上；此时 `integrity_state` 报 corrupt / `audit_chain_reset` |
| `audit_entries` | 本库 | 审计链当前行数 |
| `index_state` | 本库 | 检索索引 present / missing / invalid；缺失或损坏时 integrity_state 为 indeterminate（`index_unavailable`），用 `lingshu_cli.py refresh-index` 重建 |
| `store_wide` | 全库 | `scope: all-tenants`；无法按租户归属的计数（`unreadable_revisions`、`orphan_unattributed`、清单是否存在） |

计数口径的边界：`expected_nodes` 来自清单（权威），`node_revisions` 与 `broken_count` 来自扫描；
两者的差就是坏修订数（`expected_revisions - node_revisions`）——同一节点的历史修订、清单外残留文件都不在这两个口径里。

## 帧分隔符

- 一帧以 `\n` 结束；文件尾（EOF）也结束一帧，最后一行不需要换行。
- 上限量的是**去掉行尾 `\n` 之后**的字节数：262,144 通过、262,145 拒。
- CRLF 不在约定内：末尾的 `\r` 会被当成载荷字节，于是 262,144 字节正文 + CRLF 会被判超限。
- 超限帧回 -32600 并把该行剩余字节丢弃，下一帧照常解析。

四态口径：

- empty：初始化过但没有任何已发布修订（清单可省略或声明零节点），且完整扫描确认没有修订文件。
- healthy：清单有效且非空，预期修订数与已验证修订数一致，无坏修订。
- corrupt：清单截断或缺失但盘上仍有修订文件；有坏修订（含读者元数据缺失或非法——此时策略无法落实）。
- indeterminate：拿不到一致视图（权限或 I/O 错误）、或无法确认这是库（没有 store marker）；零匹配不等于空库。
