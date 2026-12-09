# 灵枢 1.0.3 发布说明

1.0.2 之后的第二轮自我审计与修复。审计过程与全部条目在 `docs/AUDIT_BACKLOG_V2.md`。

产品版本 **1.0.3**（`serverInfo.version`，与 tag 同名，门禁里有断言）；存储契约版本仍是 `spec/core.json` 的 0.2.0。

## 本轮修了什么

1. **跨入口重放不再误判冲突**（V2-01）：指纹只剔除传输层身份（`source_attribution`），CLI 写、MCP 重放的同一请求返回原回执。
2. **显式生效时刻参与指纹**（V2-36）：同 token 同内容但 `at` 不同，现在回 `TOKEN_PAYLOAD_CONFLICT` 而不是重放——`at` 决定记录何时可见，两次写入不是同一件事。
3. **写入不再随库增长变慢**（V2-17/V2-40）：恢复扫描不再逐条解析历史 intent，改为「intent 数量门禁 + 字节预筛」。800 条库上一次写入从 1.368 s 降到 0.432 s，曲线基本平坦。
4. **崩溃后的 token 能收尾**（V2-34/V2-39）：回滚后 token 停在 `unknown` 是有意的保守（不替调用方编造「没发生」），但新增 `lingshu_cli.py cancel --root <root> --token <token>` 让运维显式关闭它。修复前这条出路对最需要它的场景无效。
5. **非法身份报参数错误**（V2-33）：`--clearance` 超出 0–3 回 `INVALID_ARGUMENT` + `fix_input`，不再是 `AUTH_REQUIRED` + `authenticate`。
6. **非法 UTF-8 索引不再抛异常**（V2-38）：`status` 报 `invalid` 并给 `next_action: refresh_snapshot`。
7. **MCP 协议边角**（V2-16）：显式拒绝 `id: null`（2024-11-05 不允许）；批量语义写进 MCP.md。
8. **门禁那行自陈**（V2-26）：`PRODUCTION RUNTIME GATES: NOT_RUN` 现在写明「这是静态陈述，不是运行时读数」，并有测试钉住。
9. **安全边界写进 SECURITY.md**（V2-28）：身份是自我声明、没有认证层、隔离只在给定身份之后成立。

## 验证读数（Linux 容器 python:3.11，非 root）

- `check_all` → 665 tests PASS / `SPECIFICATION TOOLS: PASS` / `STAGE LEDGER: PASS`
- 12 路并发写 12/12 committed
- 6 次 SIGKILL 后 `healthy / verified / broken 0`，之后仍能写
- 800 条库：write 0.432 s、status 0.290 s、read 0.492 s
- 只用标准库（`third_party []`）、cwd 无关、无硬编码家目录

## 仍不宣称

- 断电持久性未测（崩溃证据只有 SIGKILL）
- 无人工审计；跨平台仅 Windows 宿主 + Linux 容器
- npm 未发布；没有 pip 安装入口（见 `docs/AUDIT_BACKLOG_V2.md` 的 V2-19，待定）
- **DSH 宿主证据的替代关系**：MCP.md 的 DSH 整链实测是在 Windows 宿主上做的；容器内没有 `dsh` 可执行，只能用「MCP stdio 五帧握手」等价替代，它验证协议层与工具层，不等于插件栈加载的整链验证。

## 撤回与改判（也记在清单里）

- 撤回 2 条我自己探针构造错误导致的误判（V2-15 批量形状、V2-31 重放预言机）。
- 判 2 条 WONTFIX（V2-07 回包加字段会被 schema 拒；V2-32 status 计数是租户口径且已写进 SECURITY.md）。
- 14 条判 DESIGN：文档口径、设计选择、需要契约变更的项。
