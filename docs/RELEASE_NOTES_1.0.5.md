# 灵枢 1.0.5 发布说明

1.0.4 之后的 25 个主分支提交（#71–#83），加上这次移植进来的**只读 MCP 入口**与两份接入实测。

产品版本 **1.0.5**（`serverInfo.version`，与 tag 同名）；存储契约版本仍是 `spec/core.json` 的 0.2.0；`status_schema` 是 **7**。

## 一、只读 MCP 入口（PR #69 移植）

```text
python scripts/lingshu_mcp.py --root <store> --read-only
```

- `tools/list` 只列 `memory_read`、`memory_get`；**按名字直接调用** `memory_write` / `memory_status` 也回 `-32602 unknown tool`——发现面与派发面用同一张表。
- `memory_status` 有意不暴露：它带 store-wide 元数据，项目级读者不需要。
- 不带 `--read-only` 时行为完全不变（四个工具）。
- **边界**：这个选项只限制 MCP 工具面。底层仍会写审计与锁文件，也不限制 shell 或其它有文件访问权的进程。

配套：`scripts/codex_config.py` 只**打印**项目级 TOML，不改任何用户配置；默认沿用宿主审批，`--approve-reads` 仅供隔离合成库。

## 二、两份接入实测

- `docs/ZCODE_COMPATIBILITY_TRIAL.md`：zcode 侧四个核心工具的写入→检索→全文回读→状态闭环。
- `docs/CODEX.md`：Codex 项目级只读接入，与原生记忆的对照实验（四组：全关 / 仅原生 / 仅灵枢 / 并用）。

## 三、主分支这 25 个提交带了什么（#71–#83）

| PR | 内容 |
|---|---|
| #71 | 凭据支持的用户识别提案（合成反例），未接真实认证 |
| #72 A | 审计链无法核验时阻断普通内容访问 |
| #72 B1 | 普通 MCP 读绑定到宿主拥有的会话（不进操作员身份） |
| #72 B2 | 单进程凭据实验与登录挑战一次性消费 |
| #72 B3 | 本人自述与画像核验（签名确认、冻结与撤回） |
| #72 B4.1 | 共享设备换号与队列隔离 |
| #72 C | 写入重试绑定原始来源，旧回执重放校验 |
| #79 | 普通读取的 locator / 排序 / 翻页可见性隔离 |
| #80 | 当前修订读取的时间范围与权限回归 |
| #81 | 省略时间的创建重试复用首次提交时刻 |
| #82 | 可选整词检索（`--match-mode words` / `match_mode`） |
| #83 | 影子恢复、本地文件处理与 MCP 派发边界加固 |

## 本次我做的验证

```text
门禁                  801 tests PASS（13 skipped）/ SPECIFICATION TOOLS PASS / STAGE LEDGER PASS
台账                  追加 stage-0.2-v74，锚到承载它的提交
只读边界（Linux 容器、非 root、python:3.11）
  --read-only tools/list    → memory_get, memory_read
  --read-only memory_write  → -32602 unknown tool
  --read-only memory_status → -32602 unknown tool
  --read-only memory_read   → 正常 hits + locator
  --read-only memory_get    → 正常全文回读
  默认（不加旗标）          → 四个工具，写入 committed
变异实验              摘掉 if read_only → 两项只读测试同时变红；恢复后通过
```

## 四、状态与限制（务必读）

- **仍然不是生产运行时**：`runtime_released` 为 false。不提供生产存储/MCP 服务，不承诺掉电安全。
- **没有真实认证**：#71–#72 的凭据/画像/换号都只跑在合成环境，未接真实身份提供方。
- **断电持久性**证据只有注入式崩溃与 SIGKILL，无真掉电实证。
- **没有外部人工审计**；规模只量到 800 条，1 万条未测。
- **只在 Windows 宿主 + Linux 容器**验证；macOS 未验。
- 自动提取、长期记忆、v2、桌面端均未验收。

## 五、安装

```text
pip install lingshu_memory-1.0.5-py3-none-any.whl
```

只装库（`shadow_runtime` / `framework` / `sandbox_runtime`）；命令仍走仓库内的 `python scripts/lingshu_cli.py`。**未发布到 PyPI**。
