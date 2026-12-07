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
| 任何具体宿主（DSH、Claude、其它）的注册与握手 | **未实测**：本仓只验证了协议层，没有验证过宿主接线 |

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