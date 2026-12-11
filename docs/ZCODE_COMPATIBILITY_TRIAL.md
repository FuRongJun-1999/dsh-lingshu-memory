# lingshu-shadow-runtime 核心 MCP 实测

## 目标与结论

本项目目标是对原灵枢进行瘦身，只保留可审计记忆核心能力。本轮验收对象是 `lingshu-shadow-runtime` 的 MCP 工具面，不包含旧版 `cg/stg` 兼容，也不以旧接口名称作为设计约束。

结论：四个核心 MCP 工具已在隔离临时库上完成真实 stdio 子进程实测，写入、幂等、检索、全文回读、状态和访问边界均通过。当前工具闭集足够组成最小记忆闭环；resources、prompts、streaming、网络服务等非记忆核心能力没有暴露，符合瘦身目标。

| 验收项 | 结果 |
|---|---|
| MCP stdio / JSON-RPC 握手 | PASS |
| 核心工具闭集 | PASS |
| 空库状态 | PASS |
| 写入与提交回执 | PASS |
| 同 token 幂等重放 | PASS |
| token 语义冲突拒绝 | PASS |
| 授权检索与 locator | PASS |
| `memory_get` 全文回读 | PASS |
| 完整性健康状态 | PASS |
| 跨主体检索不泄露 | PASS |
| 跨主体全文读取拒绝 | PASS |
| 写者不在 reader ceiling 拒绝 | PASS |
| 未知参数拒绝 | PASS |
| 非核心 MCP 能力暴露 | NOT EXPOSED |

## 实测对象

入口：`scripts/lingshu_mcp.py`

服务启动参数：

```text
python -X utf8 -B scripts/lingshu_mcp.py \
  --root <initialized-store> \
  --tenant local \
  --principal alice \
  --clearance 2 \
  --session shadow-core-probe
```

协议：stdio、换行分隔 JSON-RPC 2.0，协商版本 `2024-11-05`。

服务版本：`lingshu-shadow-runtime 1.0.4`。

本次使用临时初始化库，所有记忆操作均通过 MCP `tools/call` 完成，不读取或写入现用记忆库。

## 核心工具闭集

`tools/list` 精确返回以下四项：

- `memory_write`
- `memory_read`
- `memory_get`
- `memory_status`

没有注册 `resources/list`、`prompts` 或流式工具；未知工具会被拒绝。这使 MCP 面保持在记忆核心范围内，而不是继续承载原灵枢中的大范围扩展能力。

## 端到端结果

探针按以下顺序执行并全部通过：

1. `initialize`：确认协议版本和服务版本。
2. `tools/list`：确认四工具闭集。
3. `notifications/initialized`：完成 MCP 初始化序列。
4. `memory_status`：空库返回 `integrity_state=empty`、`node_revisions=0`。
5. `memory_write`：写入中文记忆，返回 `committed`、`node_id`、`revision`、审计和实际持久性字段。
6. 使用相同 token 和显式 `at` 重放：返回原始回执，不追加新记录。
7. 使用相同 token 改变正文：返回 `TOKEN_PAYLOAD_CONFLICT`，不覆盖原记录。
8. `memory_read`：按查询命中记录，返回 locator、预览、长度和截断信息。
9. `memory_get`：按 locator 的 node id 回读完整正文，正文与写入内容一致。
10. `memory_status`：写入后返回 `integrity_state=healthy`、`node_revisions=1`。

实测摘要：

```text
scope=lingshu-shadow-runtime MCP core
server=lingshu-shadow-runtime@1.0.4
protocol=2024-11-05
tools=memory_write, memory_read, memory_get, memory_status
empty_status=PASS
write_commit=PASS
idempotent_replay=PASS
token_conflict=PASS
authorized_search=PASS
full_readback=PASS
healthy_status=PASS
```

## 访问边界结果

使用 `alice` 写入、`bob` 作为另一个进程主体验证：

- `bob` 对 `memory_read` 查询不可见记录返回空集，不泄露记录存在性。
- `bob` 对已知 node id 调用 `memory_get` 返回结构化 `NOT_FOUND_OR_DENIED`，不泄露正文。
- `bob` 尝试把 `readers` 设置为仅 `alice` 写入时，调用在参数/授权边界被拒绝。
- 请求携带未知字段时返回 JSON-RPC `-32602`，不静默丢弃。

业务拒绝使用 `result.isError=true` 和结构化文本 payload；协议参数错误使用顶层 `error{code,message}`。调用方必须按这两层协议处理，不能只匹配自然语言错误文本。

## 瘦身边界

当前 MCP 适配器只实现记忆核心所需的 tools 层：

| 能力 | 状态 |
|---|---|
| 写入一条带 token 的记忆 | 已实现 |
| 授权词法检索 | 已实现 |
| 按 locator 全文回读 | 已实现 |
| 状态和完整性检查 | 已实现 |
| 读写主体与 reader ceiling | 已实现 |
| 幂等重放和 token 冲突保护 | 已实现 |
| resources/prompts | 未暴露 |
| streaming | 未暴露 |
| 网络监听与 adapter 认证 | 未实现 |
| 旧 `cg/stg` 兼容 | 不在本项目范围 |
| 生产掉电、跨主机和真实认证保证 | 未验收 |

“不在范围”与“未实现”保持区分：旧 `cg/stg` 不再作为瘦身项目目标；生产认证、跨主机持久性和掉电恢复仍需要另行验收，不能由本次隔离实测外推。

## 回归结果

- `python -X utf8 -B -m unittest discover -s tests -p test_mcp.py`
  - `Ran 49 tests`
  - `OK (skipped=1)`
- 先前完整仓库回归：`Ran 682 tests`，`OK (skipped=11)`。
- `git diff --check`：通过。
- 总门禁脚本的非零结果来自当前会话环境中的未登记 `.zcode`/`state` 根和 `state/_tape` 无扩展名环境对象；不是本次 MCP 核心实测失败。相关环境产物未删除。

## 复现入口

```text
python -X utf8 -B -m unittest discover -s tests -p test_mcp.py
python -X utf8 -B scripts/check_all.py
```

服务协议和边界的权威实现见 `scripts/lingshu_mcp.py`，现有协议回归见 `tests/test_mcp.py`，存储与状态实现见 `shadow_runtime/`。
