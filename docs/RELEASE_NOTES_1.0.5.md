# 灵枢 1.0.5 发布说明

1.0.4 之后的两次接入实测，以及**只读 MCP 接入**。

产品版本 **1.0.5**（`serverInfo.version`，与 tag 同名）；存储契约版本仍是 `spec/core.json` 的 0.2.0。

## 本次带来的东西

### 1. 只读 MCP 接入（`--read-only`）

```text
python scripts/lingshu_mcp.py --root <store> --read-only
```

- 只列出并接受 `memory_read` 与 `memory_get`；`memory_write`、`memory_status` 按名字调用也会被拒（`unknown tool`），**发现面与派发面用同一张表**，不会出现「列表里没有、按名字还能调」。
- `memory_status` 故意不暴露：它带 store-wide 元数据，项目级只读读者不需要。
- 不给 `--read-only` 时行为完全不变（四个工具）。

### 2. 配置生成器 `scripts/codex_config.py`

只**打印**项目级 TOML 片段，不修改任何用户配置；默认沿用宿主审批，`--approve-reads` 只给隔离合成环境用。

### 3. 两份接入实测记录

- `docs/ZCODE_COMPATIBILITY_TRIAL.md`：zcode 侧四个核心工具的写入→检索→回读→状态闭环实测。
- `docs/CODEX.md`：Codex 项目级只读接入与「原生记忆 / 灵枢 / 并用」对照实验。

## 本版我做的验证

```text
门禁            685 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS
只读边界（Linux 容器实测）
  --read-only tools/list        → memory_get, memory_read
  --read-only memory_write      → -32602 unknown tool
  --read-only memory_status     → -32602 unknown tool
  --read-only memory_read       → 正常返回 hits + locator
  --read-only memory_get        → 正常返回全文
  默认（无 --read-only）        → 四个工具，写入 committed
```

## 状态与限制（务必读）

- **仍然不是生产运行时**：`runtime_released` 为 false。不提供生产存储/MCP 服务，不承诺掉电安全。
- **只读限制只作用于这个 MCP 接口**，不限制其它文件访问方式。
- **断电持久性**证据只有注入式崩溃与 SIGKILL，无真掉电实证。
- **没有外部人工审计**；规模只量到 800 条（status 67 ms、写 p50 0.129 s、读 0.196 s），1 万条未测。
- **只在 Windows 宿主 + Linux 容器**验证；macOS 未验。
- 自动提取、长期记忆、v2、桌面端均未验收。

## 安装

```text
pip install lingshu_memory-1.0.5-py3-none-any.whl
```

只装库（`import shadow_runtime` / `framework` / `sandbox_runtime`）；命令仍走仓库内的 `python scripts/lingshu_cli.py`。**未发布到 PyPI**。
