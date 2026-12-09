# 第二轮自我审计清单（v1.0.2 基线）

审计对象：FuRongJun-1999/dsh-lingshu-memory，基线 origin/main = a0064519bd40（v1.0.2）。

## 协议

1. 每轮在 Linux 容器（python:3.11，非 root，--cap-drop ALL）里跑门禁与对抗探针；读数为准，不猜。
2. 每轮把发现写成条目：编号 / 严重度 / 面 / 现象与复现 / 状态。
3. 累计 10 轮后开始修复；修完复测并把新问题追加回清单。
4. 外部复核用 GPT 单元（gpt-6.2-sol）定向复核，复核意见也进清单。

## 条目

| 编号 | 严重度 | 面 | 现象与复现证据 | 状态 |
| --- | --- | --- | --- | --- |
| V2-01 | P1 | 语义 | 同一 token + 同一内容，换个入口重放会被判成 TOKEN_PAYLOAD_CONFLICT：CLI 写 t1/alpha body → MCP 用同 token 同内容重放 → `{"error_code": "TOKEN_PAYLOAD_CONFLICT", "next_action": "fix_input"}`；反向（MCP 写、CLI 重放）同样。根因：`framework/model.py:160 request_fingerprint` 把整个请求体算进指纹，而 `surface.write_request` 的 `source_attribution.source_id` 一处 `adapter`（CLI）一处 `mcp`，同一次写操作换入口即指纹不同 | OPEN |
| V2-02 | P2 | 一致性 | 同一个错误两边给不同的 next_action：MCP 对 NOT_FOUND_OR_DENIED 回 `next_action: authenticate`，CLI 同一场景回 `none` + hint（`_cli_hint` 改写）。调用方按 MCP 的提示去「认证」是走不通的——身份是命令行参数，不是可交互动作 | OPEN |
| V2-03 | P3 | 一致性 | 正文预览上限两边不同：CLI `body_preview(body, 120)`，MCP 回 `limit: 400`。同一份数据两个入口给出不同截断长度，读回比对时会误判成内容不同 | OPEN |
| V2-04 | P3 | 传输 | 同一语义两种外壳：NOT_FOUND_OR_DENIED 在 CLI 是 rc=1 + JSON 一行，在 MCP 是 -32602/结构化 payload；CONTENT_TOO_LONG 在 MCP 是 -32602 + message，在 CLI 是 rc=1 + error_code。属设计差异，但文档没有一张对照表 | OPEN |

## 轮次记录
### 第 1 轮（2026-12-09，Linux 容器 python:3.11 非 root，基线 a006451 = v1.0.2）

- 门禁基线：本轮未重跑（v1.0.2 发布时同一 tree 上 661 例全过），本轮只做对抗探针。
- 探针：MCP 与 CLI 的一致性矩阵 8 项（同 token 重放、未知节点、低 clearance 写、超长内容、status 字段集、空读、token 冲突、无 session 写）。
- 结论：status 字段集两边完全一致（only_cli/only_mcp 均为空）、空读与 token 冲突语义一致；不一致集中在 V2-01～V2-04。
- V2-01 是实质问题：它让「重试必须复用 token」这条纪律在跨入口场景下失效——复用 token 反而报冲突，调用方只能换 token 重写，可能写出重复记录。
