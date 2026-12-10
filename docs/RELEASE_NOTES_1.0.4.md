# 灵枢 1.0.4 发布说明

1.0.3 之后的第二轮自我审计收尾，以及**第一个可安装的包**。

产品版本 **1.0.4**（`serverInfo.version`，与 tag 同名）；存储契约版本仍是 `spec/core.json` 的 0.2.0。

## 本次发布的包

| 文件 | 说明 |
|---|---|
| `lingshu_memory-1.0.4-py3-none-any.whl` | 轮子，含 `shadow_runtime` 与 `framework` 两个包 |
| `lingshu_memory-1.0.4.tar.gz` | 源码包（sdist） |

**只装库，不出命令行**：安装后可以 `import shadow_runtime` / `import framework`；命令仍用仓库内的 `python scripts/lingshu_cli.py`（0.2.0 起就是这个跑法，本次不改）。**未发布到 PyPI**。

```text
pip install lingshu_memory-1.0.4-py3-none-any.whl
```

## 这一轮修了什么

第二轮审计（40 轮、Linux 容器门禁与对抗探针、8 批外部复核）共修 51 项。几个要点：

1. **跨入口重放不再误判冲突**（V2-01）：同一 token 同内容，CLI 写、MCP 重放，指纹只剔除传输层身份。
2. **status 不再把「有未完成事务」的库报成健康**（V2-64）：那状态下读者构图必被拒，status 现报 `indeterminate / recovery_pending`。
3. **崩溃恢复不再被静默关掉**（V2-67）：prepared intent 按解析出的状态登记，不再用字节预筛。
4. **读不出的东西不再被当成「没有」**（V2-63/65/66/71/72）：读不出的 token 台账与 intent 分别计数并显式报出，`status_schema` 升到 7。
5. **水位复用不再撒谎**（V2-74/79/80）：status 复写扫描水位时，指纹改为逐文件（size/mtime/ctime）并核对「变的是不是我刚写的那个文件、内容还对不对」。
6. **性能修复**：800 条规模上 status 从 284 ms 回到 67 ms（为诚实付出的代价被收回）。

逐条证据在 `docs/AUDIT_BACKLOG_V2.md`。

## 状态与限制（务必读）

- **仍然不是生产运行时**：`runtime_released` 为 false。不提供生产存储/MCP 服务，也不承诺掉电安全。
- **断电持久性的证据只有注入式崩溃**（`InjectedCrash`）与 SIGKILL，**没有真掉电/文件系统崩溃实证**。
- **没有外部人工审计**；外部复核是 GPT 单元，8 批。
- **只在 Windows 宿主 + Linux 容器**验证过，macOS 未验。
- **规模只量到 800 条**：status 67 ms、写 p50 0.129 s、读 0.196 s；1 万条没量过。
- 容器里没有 dsh，端到端只到 MCP/CLI 层。

## 校验

```text
门禁：680 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS
探针：150 个（Linux 容器）→ ok 132 / expect-error 8 / stale 9 / slow 2 / 与期望不符 0
安装复验：pip install 轮子 → import ok；脚本原跑法 rc 0
```
