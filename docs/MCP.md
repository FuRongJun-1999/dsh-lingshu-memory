# MCP adapter（stdio）

`scripts/lingshu_mcp.py` 把隔离影子运行时暴露成 MCP server：**stdio + 换行分隔的 JSON-RPC 2.0**，纯标准库。

## 启动

```text
python -X utf8 -B scripts/lingshu_mcp.py --root ./store --principal alice --tenant local --clearance 2
```

`--root` 指向一个已 `init` 过的目录（`scripts/lingshu_cli.py init --root ./store`）。本进程只服务**一个**调用者身份：principal / tenant / clearance 全部来自启动参数。

## 已实测的范围（不含推测）

| 项 | 状态 |
|---|---|
| 行协议直接驱动（initialize / tools/list / tools/call / ping） | **已实测**（`tests/test_mcp.py` 5 例） |
| 写入→检索→状态往返 | **已实测**（写回 `node_id`/`revision`，读回 1 条并给出 locator） |
| 拒绝走 `isError: true` + `error_code` | **已实测**（`NOT_FOUND_OR_DENIED`） |
| 未知工具/方法/坏行 | **已实测**（`-32602` / `-32601` / `-32700`，坏行后流不断） |
| 官方 SDK 握手（Python mcp 1.30.0 / Node @modelcontextprotocol/sdk 1.32.2） | **由外部复测实测**（2026-12-07），不是本仓自测 |
| 任何具体宿主的注册与整链接线 | **本仓未实测**；`docs/DOCKER_MCP_LAB.md` 跑通的是 lab 适配器（单工具 `shadow_request`）经 DSH 官方桥接，不等于本通用适配器的宿主接线 |

## 读回的截断是显式声明的

- 写入上限 65,536 个 Unicode 码点；超过回 CONTENT_TOO_LONG，error.data.limit 给出上限值。
- memory_read 每个命中带 body（预览）、body_length（截断前长度）、truncated、limit（预览上限，不是命中条数上限）。
- 当前预览上限：MCP 400 码点、CLI 120 码点；超出时 truncated=true 且 body_length 可核对。
- 需要全文时按 locator 走库 API（Read.get）；MCP 目前不提供该工具。

## 协议要点

- 版本：`2024-11-05`；每条消息一行 JSON，没有 `Content-Length` 头
- 方法：`initialize`、`notifications/initialized`（无响应）、`ping`、`tools/list`、`tools/call`
- 响应：成功 → `result`；协议错误 → `error{code,message}`；**业务拒绝**放在 `result.isError = true` 里，正文是 JSON 字符串
- 完整性失败（`INTEGRITY_FAILURE`）走 `error(-32603)`，不是 `isError`——这是运行时异常与结构化拒绝两套风格的现状，见 [RECOVERY](<RECOVERY.md>)

## 工具

| 名称 | 入参 | 返回 |
|---|---|---|
| `memory_write` | `content`、`token`（幂等）、`at`、`readers`、`sensitivity` | `commit_status`、`node_id`、`revision`、`audit` |
| `memory_read` | `query`、`limit`、`at` | `records`、`hits[]`（locator + 正文前 400 字） |
| `memory_status` | — | `node_revisions`、`audit_rows`、`manifest` |

写入者本人**必须**在 `readers` 里，否则运行时拒绝（`NOT_FOUND_OR_DENIED`）——这是设计规则，不是 adapter 的额外限制。

## 边界

1. **无认证**：谁能启动进程谁就是这个身份。不要把它直接暴露到网络。
2. **单写者并发**：并发由运行时的跨进程写锁兜底（`locks/write.lock`），adapter 不额外排队。
3. **只读词法检索**：中文不加空格时整句算一个词项，检索不稳（同 [QUICKSTART](<QUICKSTART.md>))。
4. **不是生产部署**：文件 + fsync，不是 WAL/CAS；掉电未验证。
5. **没有 resources / prompts / 流式**：只实现 tools 这一层。