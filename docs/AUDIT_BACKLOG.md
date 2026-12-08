# 审计待处理清单

本文件由长期审计任务维护：每轮审计把新发现追加进来，修复后更新状态。编号规则：

| 编号 | 严重度 | 领域 | 证据 | 状态 |
|---|---|---|---|---|
| 格式 | P0 阻断 / P1 正确性 / P2 可用性 / P3 打磨 | MCP / CLI / store / docs / gates | 复现命令或读数 | OPEN / FIXED / WONTFIX |

## 审计协议（每轮固定动作）

1. **Linux 容器**里跑 `python3 scripts/check_all.py`（非 root、独立挂载、不碰 DSH），读数记到本轮小节。
2. 静态审计：未覆盖分支、文档与实现口径、TODO/FIXME、登记表。
3. 对抗探针：协议边界、输入类型、并发、存储边界，每项都要能给出复现命令。
4. **GPT 单元复核**本轮清单：判严重度是否合理、有没有漏项。
5. 审计满 10 轮开始修复；每修一项把状态改成 FIXED 并写验证读数；修完继续审计新问题。

## 待处理项

| 编号 | 严重度 | 领域 | 问题 | 证据 | 状态 |
|---|---|---|---|---|---|
| A01 | P1 | MCP/store | 写 at 晚于 2030-01-01T00:00:00Z 回 -32603 INTEGRITY_FAILURE；写 1900、读 1900/2400 回 AUTH_REQUIRED。根因：surface.FAR 固定 2030，REVERSED_INTERVAL 不在 KNOWN_CODES，时间越界没有前置校验 | Linux 探针 at_2030-01-01T00:00:01Z、at_1900、cli_read_1900/2400 | OPEN |
| A02 | P2 | MCP | query 空串或 5 万字符都回 INVALID_ARGUMENT + detail variant，schema 没有 minLength/maxLength，客户端无法自查 | 探针 read_empty_query、read_long_query | OPEN |
| A03 | P3（待验证后决定 WONTFIX） | MCP | arguments: null 被当参数错误（-32602）；MCP 客户端常显式传 null，兼容性风险 | 探针 arguments_null | OPEN |
| A04 | P1 | store/status | 删掉 manifest.json、盘上仍有修订时，status 报 node_revisions 0、expected_* null，没有 unusable 之类明示；同一时刻 read 直接 INTEGRITY_FAILURE | 探针 no_manifest_status / no_manifest_read | OPEN |
| A05 | P3 | MCP | 2000 层嵌套 JSON 回 -32700（服务存活，但错误只说 recursion） | 探针 deep_2000 | OPEN |
| A06 | P3 | store/marker | store.json 换成符号链接时被静默忽略（marker false），写入走 manifest 旧库路径成功；行为安全但输出矛盾 | 探针 marker_symlink_status / marker_symlink_write | OPEN |
| A07 | P2 | CLI | argparse 失败（缺必填参数、未知子命令）rc=2 且不输出 JSON，与 QUICKSTART「每条命令都输出一行 JSON」矛盾 | 探针 cli_write_missing_content、cli_unknown | OPEN |
| A08 | P3 | CLI | get 查不到节点回 NOT_FOUND_OR_DENIED + next_action authenticate，而 CLI 身份固定，提示词误导 | 探针 cli_get_missing | OPEN |

| A09 | P1（候选） | 审计面 | 权限与可见性一致性：公开/私有/不存在三类样本，用所有者与低权限身份跑点查与搜索；断言私有不出现在低权限结果里、不可见与不存在等价、limit=1 不被不可见高排名记录挤掉 | 待第 2 轮探针 | OPEN |
| A10 | P1（候选） | 审计面 | MCP 生命周期与版本契约：每个声明版本跑 initialize → notifications/initialized → tools/list → tools/call；再测初始化前调用、版本不匹配、批量输入 | 待第 2 轮探针 | OPEN |
| A11 | P1（候选） | 审计面 | 跨进程提交与崩溃恢复：两进程同库同键/不同键写入 + 提交边界故障注入重启；断言已确认提交不丢、未确认最多呈现完整旧态或完整新态 | 待第 2 轮探针 | OPEN |
| A12 | P2（候选） | 审计面 | stdio 帧预算与恢复：超限帧、未到换行的半帧、客户端短暂停读；断言超限后同进程下一帧可解析或有明确关闭约定 | 待第 2 轮探针 | OPEN |
| A13 | P2（候选） | 审计面 | 已初始化库的损坏矩阵：manifest 截断、引用修订缺失、摘要不符、孤立修订，逐个验 status/read/write 的机器可判定性与不被静默重建 | 待第 3 轮探针 | OPEN |

## 轮次记录

### 第 1 轮（2026-12-08）

- Linux 容器 `python:3.11`（非 root、独立挂载）：`check_all.py` → **616 tests, OK, SPECIFICATION TOOLS: PASS**。
- 探针覆盖：协议面（params/method/id 类型、通知、批量混合、200 条批量、重复 id、深嵌套）、帧面（CRLF、非 UTF-8、空行）、写入面（token/content 边界、readers、sensitivity、at）、读取面（limit 0、空 query、超长 query）、清单缺失、标记软链、CLI 四种失败、并发同 token × 6。
- 本轮新增 8 项（A01–A08）；A01 是唯一会把人引去查磁盘的错码。
- 通过项：批量与坏消息不打死服务、同 token 并发 6 路全 committed、`at` 恰为 2030-01-01T00:00:00Z 可写、limit/token/content 上界文案清楚。
### 第 1 轮复核（GPT）

- 校准：A01 维持 P1 并拆成写域/读域两个验收；A02 维持 P2；A03 降到 P3（先验证省略 arguments 可调用再决定 WONTFIX）；A04 升 P1（状态要能机器区分「未初始化 / 健康空库 / 有数据但不可用」）；A05 维持 P3；A06 暂维持 P3（先钉死 marker 与 manifest 的权威关系）；A07 升 P2；A08 保持 P3（CLI 的 authenticate 没有可执行动作）。
- 复核补充 5 个审计面（A09–A13），第 2 轮起逐轮做。
- 复核对「通过项」的反例：坏帧之后同连接要能正确应答（需在同一进程断言 id 与结果）；批量混合通知时通知不得产生响应。
