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
| A01 | P1 | MCP/store | 写 at 晚于 2030-01-01T00:00:00Z 回 -32603 INTEGRITY_FAILURE；写 1900、读 1900/2400 回 AUTH_REQUIRED。根因：surface.FAR 固定 2030，REVERSED_INTERVAL 不在 KNOWN_CODES，时间越界没有前置校验 | Linux 探针 at_2030-01-01T00:00:01Z、at_1900、cli_read_1900/2400 | FIXED |
| A02 | P2 | MCP | query 空串或 5 万字符都回 INVALID_ARGUMENT + detail variant，schema 没有 minLength/maxLength，客户端无法自查 | 探针 read_empty_query、read_long_query | FIXED |
| A03 | P3（待验证后决定 WONTFIX） | MCP | arguments: null 被当参数错误（-32602）；MCP 客户端常显式传 null，兼容性风险 | 探针 arguments_null | WONTFIX |
| A04 | P1 | store/status | 删掉 manifest.json、盘上仍有修订时，status 报 node_revisions 0、expected_* null，没有 unusable 之类明示；同一时刻 read 直接 INTEGRITY_FAILURE | 探针 no_manifest_status / no_manifest_read | FIXED |
| A05 | P3 | MCP | 2000 层嵌套 JSON 回 -32700（服务存活，但错误只说 recursion） | 探针 deep_2000 | FIXED |
| A06 | P3 | store/marker | store.json 换成符号链接时被静默忽略（marker false），写入走 manifest 旧库路径成功；行为安全但输出矛盾 | 探针 marker_symlink_status / marker_symlink_write | FIXED |
| A07 | P2 | CLI | argparse 失败（缺必填参数、未知子命令）rc=2 且不输出 JSON，与 QUICKSTART「每条命令都输出一行 JSON」矛盾 | 探针 cli_write_missing_content、cli_unknown | FIXED |
| A08 | P3 | CLI | get 查不到节点回 NOT_FOUND_OR_DENIED + next_action authenticate，而 CLI 身份固定，提示词误导 | 探针 cli_get_missing | FIXED |

| A09 | 已验证通过 | 审计面 | 权限与可见性一致性：公开/私有/不存在三类样本，用所有者与低权限身份跑点查与搜索；断言私有不出现在低权限结果里、不可见与不存在等价、limit=1 不被不可见高排名记录挤掉 | 待第 2 轮探针 | VERIFIED |
| A10 | 基本通过（版本协商无提示，见 A15） | 审计面 | MCP 生命周期与版本契约：每个声明版本跑 initialize → notifications/initialized → tools/list → tools/call；再测初始化前调用、版本不匹配、批量输入 | 待第 2 轮探针 | VERIFIED |
| A11 | 已验证通过 | 审计面 | 跨进程提交与崩溃恢复：两进程同库同键/不同键写入 + 提交边界故障注入重启；断言已确认提交不丢、未确认最多呈现完整旧态或完整新态 | 待第 2 轮探针 | VERIFIED |
| A12 | 已验证通过（有 A14） | 审计面 | stdio 帧预算与恢复：超限帧、未到换行的半帧、客户端短暂停读；断言超限后同进程下一帧可解析或有明确关闭约定 | 待第 2 轮探针 | VERIFIED |
| A13 | P2（候选） | 审计面 | 已初始化库的损坏矩阵：manifest 截断、引用修订缺失、摘要不符、孤立修订，逐个验 status/read/write 的机器可判定性与不被静默重建 | 待第 3 轮探针 | FIXED |

| A14 | P3（复核下调，若宿主因 rc=1 重跑则升 P2） | MCP | 客户端提前关闭 stdout（读取 4KB 后关闭）→ 服务端写 stdout 抛 BrokenPipeError，python 回溯打到 stderr、退出码 1；没有优雅收尾 | Linux 探针 big_response_early_close：rc=1、stderr 有 Traceback（lingshu_mcp.py:315 emit） | FIXED |
| A15 | 不改行为（补契约测试：已支持版本原样返回、未知版本回受支持版本、缺失/类型错误才 -32602） | MCP | initialize 对任意 protocolVersion（含 2025-06-18、1999-01-01）都回 2024-11-05，没有协商失败信号；规范允许，但客户端无法区分「不支持」与「默认」 | 探针 init_2025-06-18 / init_1999-01-01 | VERIFIED |
| A16 | P3（先核对 help 是否承诺逗号分隔；若只少授权则不升级） | CLI | --readers 是 nargs=星号，传 alice,bob 会被当成单个读者名（写者不在其中即被拒），文档没写「空格分隔、不要逗号」 | 探针首次写 pub 失败：readers ['alice,bob'] | FIXED |

| A17 | 已验证（权限不泄漏；发现 A18/A19） | 审计面 | 损坏矩阵的权限冒烟：截断 manifest、元数据 owner/ACL 缺失或类型错、存储不可读三种情形下，私有记录不得被当公开、不可读存储不得被当空库；恢复后复跑 A09 | 待第 3 轮探针（与 A11 共用公开/私有夹具） | VERIFIED |

| A18 | P3（状态查不到；若 status 成为自动恢复唯一信号则升 P2） | store/status | 某节点目录不可读（chmod 000，非 root 下真实生效）→ memory_status 抛 PermissionError，回 -32603 internal error；状态接口本该降级报告「有记录读不出来」，而不是崩 | Linux 探针 unreadable_dir：rpc_error -32603 / msg internal error: PermissionError | FIXED |
| A19 | P2 | store/status | 私有记录的 ACU 元数据（creation_readers/current_readers）被删或置空后，status 仍报 node_revisions=expected=3、broken 0（判定为健康），而 read 已 fail-closed；状态没有把「元数据不全、策略无法落实」算作损坏 | 探针 acl_keys_removed / acl_empty | FIXED |

| A20 | P1（已确认：空库与损坏同签名） | 审计面 | status 损坏判定矩阵：正常库 / 可确认空库 / manifest 缺失或截断 / 必需 ACL 缺失或 null / 节点目录 chmod 000，逐个断言「健康/空库/损坏/不可判定」四态不串（把 A04、A19、A18 收进同一张矩阵） | 待第 4 轮探针 | FIXED |
| A21 | 已验证通过 | 审计面 | ACL 读路径一致性：所有者与 bob 在正常、ACL 损坏、恢复后的点查/搜索行为；断言无效 ACL 不退化成公开、bob 不从响应或诊断里拿到私有内容或未授权元数据 | 待第 4 轮探针 | VERIFIED |
| A22 | 已验证通过（确定性卡点 + retry 前视图断言） | 审计面 | 并发/恢复窗口的状态一致性：提交与重启恢复期间并发采样 status 与 read；断言单次响应不混用不同版本的 manifest/修订/ACL | 待第 5 轮探针 | VERIFIED |

| A23 | P2 | 宿主接线 | DSH 宿主里的常驻适配器会话停止应答（同一时刻直起新进程 status 85ms、write 89ms），而两次 write 都在超时前已落盘 → 客户端超时重试会**重复归档**（同内容两条记录） | 2026-12-08 实测：cg 连续两次 60s 超时；随后记忆里出现两条同内容 round-3 条目；新进程 CLI 写入 89ms 成功 | ENV |

| A24 | 已验证通过（12/12 确认命中） | 审计面 | 确定性卡点：用仓内 fault_hook（manifest:before_replace / manifest:after_replace）真实 SIGKILL，替代调延时碰窗口；已建库与仅 init 两种起点各 ≥3 次确认命中，断言切换前读到完整旧提交、切换后读到完整新提交、下一次写入 2/2 且不误删 | 待第 6 轮（scripts/linux_process_kill.py） | VERIFIED |

| A25 | 已验证通过（r0→r1 跨边界 6/6；历史修订按 id 读不在契约内） | 审计面 | 同一对象 r0→r1 更新跨提交边界：before_replace 后当前版本仍是 r0、r1 不进已提交视图；after_replace 后当前版本是 r1 且（若承诺留历史）r0 仍可按修订 id 读 | 待第 8 轮（复核的 P1 建议） | VERIFIED |

| A26 | 已验证通过（durable cancel 正对照） | 审计面 | 恢复第三态 absent 的正对照缺口：shadow store 的崩溃路径只产出 committed/unknown；absent 来自 sandbox_runtime 的 durable cancel（lifecycle.py 的 return_original_cancel），目前只有单元测试覆盖，没有本审计口径的独立正对照 | 现有证据：tests/test_contracts_v2.py:243、sandbox_runtime/lifecycle.py:192 | VERIFIED |

| A27 | P3 | 流程 | 外部复核服务本轮不可用：连续两次 HTTP 403 Forbidden（同一端点、同一 key），第 7 轮未取得复核意见；按纪律记录为「未取得」，不冒充已复核 | 2026-12-08 实测：gpt_audit7.log / gpt_audit7b.log 均 HTTPError 403 | ENV |

| A28 | P2 | store/错误模型 | 存储层 I/O 失败（manifest rename、修订 rename 注入 EIO）以未捕获 OSError 冒出 store.execute，适配器只能归成 -32603 internal error；没有结构化错误码，也没有显式 commit_status=unknown，调用方分不清「I/O 故障」与「程序 bug」 | 探针 replace_manifest / replace_md：OSError 冒出，旧提交保全（1/1、old body） | FIXED |

| A30 | P2 | store/并发 | 跨进程写冲突时 LockBusyError 以异常冒出 store.execute（探针里两个并发写者直接拿到 LOCK_BUSY 回溯），没有结构化错误码；调用方只能看到 internal error，无法按契约重试 | 探针 round10 首版：两写者 child_error = LockBusyError: LOCK_BUSY | FIXED |

| A31 | P3 | spec | spec/response_full.schema.json 的 error_code 枚举没有 LOCK_BUSY / LOCK_UNAVAILABLE / IO_FAILURE，本修复改走 RESOURCE_EXHAUSTED 与 INTEGRITY_FAILURE 映射；要不要把这些码正式加进 spec 待定（加就要动 spec 链与再基线） | 本轮修复新增的映射决定 | WONTFIX |

| A32 | P3 | store/status | 孤立正文（有 rev_*.md 但目录不在清单）此前不计入 orphan_revisions | Linux 修前 orphans 0；修后 1 | FIXED |
| A33 | P3 | store/status | 截断清单与缺失清单的 detail 混用 manifest_missing_with_data | Linux 修后 truncated 报 manifest_invalid_with_data | FIXED |

| A34 | P2 | 回归矩阵 | 把「四态 × 错误码 × 旧字段」冻成可断言矩阵：真实旧版样本（普通文件 / 链接 / 悬空链接）、锁争用、权限失败、截断清单、提交后断线各一格；旧客户端读 indeterminate 时不许读成健康或空库 | 复核要求；现有 634 例未覆盖旧客户端视角 | FIXED |
| A35 | P2 | 流程 | 取得一次有明确范围的独立复核（针对发布候选提交、查状态判定/文件访问/迁移），留下可追溯结论；拿不到就明确标注「未独立复核」 | 复核服务两轮 403/500 后本轮恢复且给出意见；正式发版仍缺一次针对候选的复核 | FIXED |
| A36 | P2 | 发布 | 用实际发布包演练安装、升级、回滚：干净环境安装候选件，用旧库副本跑升级、备份恢复与回滚，并在发布说明写清旧字段语义、符号链接限制与迁移方式 | 复核第 3 点；目前只有源码树内验证，没有制品演练 | FIXED |
| A37 | P3 | 文档/运维 | store.json 符号链接现在被拒绝：这是与旧部署的兼容断点，需要给显式迁移路径（何时该接受链接、怎么改回普通文件或重新 init） | 复核第 1 点；A06 修复后产生的新兼容面 | FIXED |

| A38 | P1 | store/status | 外部复核发现：marker 正常 + manifest 存在但损坏 + 零修订曾被报成 empty；随后又发现 glob 枚举吞 PermissionError、manifest 两次读取可伪造 invalid、正文缺失被算 scan_error | Linux：坏 manifest 无修订 → corrupt/manifest_invalid；nodes 目录 000（非 root）→ indeterminate，不再 empty；只删正文 → corrupt/broken_revisions；10 例矩阵测试全过 | FIXED |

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
### 第 2 轮（A09 / A10 / A12）

- Linux 容器：check_all 616 tests PASS。
- **A09 权限与可见性：通过**。alice(clearance 3) 见 3 条；bob(clearance 2) 只见到公开 1 条；limit=1 时返回的仍是公开那条（不可见高排名记录没有挤掉可见记录）；bob 查私有节点与查不存在节点回包完全相同（NOT_FOUND_OR_DENIED）。
- **A10 生命周期：基本通过**。init 带 2024-11-05 / 2025-06-18 / 1999-01-01 都回 2024-11-05；init 空 params 也能初始化；批量里混通知只回两个请求（ids 1、2），通知不应答；带 id 的 notifications/initialized 被当请求应答（符合 JSON-RPC：有 id 就是请求）。
- **A12 帧预算与恢复：通过（附 A14）**。截断的半帧回 -32700，同进程随后一条合法帧正常应答。
- **新发现 A14**：客户端提前关闭 stdout 时服务端 BrokenPipeError 未处理（rc=1、回溯入 stderr）。
### 第 2 轮复核（GPT）

- A14 下调 P3：只在协议帧写 stdout/flush 的边界捕获 BrokenPipeError，视为传输关闭；不要在主循环外层吞 OSError；还要处理解释器退出时对已断管道的再次 flush。回归判据：客户端只关读端、stdin 仍开，服务端应及时退出且无回溯；存储与清理错误仍要可见。
- A15 不改行为：单版本服务端对未知版本回受支持版本本身就是协商结果；缺的是契约测试（已支持版本原样返回、未知版本回受支持版本、缺失或类型错才 -32602）。
- A16 先核对 --help 是否承诺逗号分隔：若承诺就修解析并测最终读者名单；若没承诺就写清支持写法，不要静默拆分（逗号可能是合法用户名字符）。误解析只少授权则优先级低。
- 第 3 轮顺序：A11（跨进程/崩溃恢复）主测，A13（损坏矩阵）先做权限冒烟（A17），A11 与 A13 共用公开/私有夹具；进程强杀不等于断电恢复。
### 第 3 轮（A11 / A17）

- Linux 容器：A11 与 A17 探针均在 python:3.11 非 root 环境跑。
- **A11 跨进程与崩溃恢复：通过**。两个进程不同 token 并发写 → 都 committed，status 2/2；同 token 不同载荷并发 → 一个 committed、一个 TOKEN_PAYLOAD_CONFLICT；写入过程中 SIGKILL（0.02–0.3 秒五个延迟）后重启，status 的 node_revisions 与 expected_revisions 始终相等、broken=0，读过得到完整记录，没有半条修订。
- **A17 损坏库权限冒烟：权限面通过，状态面有两个新问题**。manifest 截断或 ACL 元数据被删时，bob 的读一律 -32603（fail-closed），**没有一次泄漏私有记录**；但 ①节点目录不可读时 status 崩成 internal error（A18）②ACL 元数据被删/置空时 status 仍报健康（A19）。
- 恢复后复跑基线：bob 仍只见公开那条。
### 第 3 轮复核（GPT）

- A18 从 P2 降到 P3：状态查不到不等于状态说谎；若 status 将来成为自动恢复的唯一信号再升。
- A19 维持 P2：3/3 可以留作修订计数，但不能据此判整体健康；ACL 缺失必须让状态说「不可判定/损坏」。
- A04 与 A19 同一类缺陷，建议合并修复、分开验收：status 要能区分「可确认的空库 / 健康 / 确认损坏 / 不可判定」四态；已初始化库缺 manifest 应判损坏，无法确认是否初始化时不能仅凭 manifest 不存在就报空库。
- 第 4 轮三项：A20 状态矩阵、A21 ACL 读路径一致性；A22 并发/恢复窗口一致性留到第 5 轮。
### 第 3 轮后（宿主侧观察）

- 归档时 cg 连续两次 60s 超时，但两次写入都已落盘（记忆里出现两条同内容条目）；另起进程直连同一库 status 85ms、write 89ms 正常。
- 含义：超时 ≠ 未提交。重试必须复用 token（适配器的 token 幂等能挡住重复），否则会写两条。
### 第 4 轮（A20 / A21）

- Linux 容器：A20 判定矩阵与 A21 ACL 读路径两组探针。
- **A20 确认（P1）**：正常库报健康；但「init 后一条没写的空库」「有数据但 manifest 缺失」「manifest 被截断」三种情形，status 的输出**完全相同**（marker true / manifest_valid false / node_revisions 0 / expected_* null / broken 0），机器无法区分空库与损坏。
- **A21 通过**：bob 正常只见公开 1 条、locator 只有 node-1；ACL 键被删、ACL 置 null、节点目录 chmod 000 三种情形一律 -32603，**没有一次泄漏私有正文或 locator**；恢复后基线正常。
- 附带确认：目录不可读时 status 仍是 internal error（A18 未修）。
### 第 4 轮复核（GPT）

- A20 修法：新增顶层枚举 integrity_state（empty / healthy / corrupt / indeterminate），旧字段全部保留原义与口径；四态只由新字段表达，必要时通过新版本返回。
  - empty：marker 在、manifest 可确认缺失（允许空库省略）或有效且声明 0 节点，且完整扫描确认没有任何 revision。
  - healthy：marker 在、manifest 有效且非空，预期与磁盘核对一致。
  - corrupt：截断 manifest，或 manifest 缺失但磁盘上存在已发布的 revision（存在任一 nodes 下的 rev_*.md 即可，无需读正文）。
  - indeterminate：权限或 IO 错误阻断必要检查、拿不到一致视图、或缺少足以确认这是库的证据（EACCES 下零匹配不等于空库）。
- 已知残余盲区（写进验收条件）：若 manifest 与所有 revision 都被删、只剩 marker，现有信号无法与「从未写入」区分，只能报 empty 或 indeterminate，不得报 healthy。
- 第 5 轮顺序：先把 A20 的四个样例（健康 / 空库 / 缺 manifest 有数据 / 截断 manifest）固化成回归，再做 A22；判据是「首次写入与并发 status」「中断与恢复窗口」「提交后可见性」三条。
### 第 5 轮（A22）

- Linux 容器：三组探针（并发写 + status 采样、提交窗口 SIGKILL、首次写入窗口）。
- **并发采样**：12 个写进程并发时采样 9 次，状态一律「健康」；终态 12/12、broken 0。
- **提交窗口被杀**：已建库（有 anchor 记录）状态下，在 0.2 秒处 SIGKILL 六个回合，每次都是 anchor 保留（1 个 rev、清单有效、1/1、broken 0），随后写入回到 2/2、orphans 0、anchor 仍可读——没有半条状态，没有丢旧记录。
- **首次写入窗口（并入 A20）**：对只 init 未写过的库，在首次写入的 0.2 秒处 SIGKILL，status 变成 manifest_valid false / node_revisions 0 / expected null——与「从未写入的空库」完全同签名。这是 A20 最尖锐的实例：损坏恰好发生在状态最需要说真话的时刻。
### 第 5 轮复核（GPT）

- A22 判「通过」过宽：拆成「已建库遭 SIGKILL 后旧提交保全、库可继续写入：6/6 通过」与「修订已落位、manifest 未切换时的崩溃一致性：待证」。0.2 秒加 40KB 只提高命中机会，不能证明命中；先前五次未进窗口不计样本。
- 精确窗口改用确定性卡点（A24）：新修订已落最终路径、尚未执行 manifest rename 时暂停，父进程确认新修订可校验、正式 manifest 哈希未变，再 SIGKILL 写进程；测试钩子不得额外 fsync，否则会掩盖生产路径缺陷。判据：切换前完整旧提交可读、未提交修订不出现在已提交视图、下一写入 2/2 且 broken 0。
- 第 6-10 轮：6 确定性卡点补 A22；7 A20 状态对照（仅 init / 首次写入中断 / 已提交库丢 manifest）；8 提交边界两侧（修订落位前、切换后回执前）；9 定点注入 IO 失败（修订写入、rename、目录 fsync）；10 并发读写叠加一次定点崩溃。
- 修复优先级（第 11 轮起）：先修已证实的提交完整性缺陷；否则先修 A20 状态建模（用合法空 manifest 或持久化初始化标记区分「尚无提交」与「提交元数据损坏」，证据不足时报不可判定，不静默初始化）；最后加固恢复与孤儿清理，无缺陷则把卡点固化成回归。
### 第 6 轮（A24 确定性卡点）

- 12 次真实 SIGKILL 全部确认命中目标点（killed_stage 与目标一致、退出码 -9）：已建库与仅 init 两种起点 x manifest:before_replace / after_replace 各 3 次。
- 杀后 retry 之前直接按 node 读已提交视图（不跑 retry）：

| 起点 | 卡点 | status | node-1（anchor） | node-2（victim） |
|---|---|---|---|---|
| 已建库 | before_replace | 1/1、broken 0 | anchor body 可读 | NOT_FOUND_OR_DENIED（未提交不可见） |
| 已建库 | after_replace | 2/2、broken 0 | anchor body 可读 | victim body 可读（提交可见） |
| 仅 init | before_replace | 0/0、broken 0 | 不可见 | 不可见 |
| 仅 init | after_replace | 1/1、broken 0 | victim body 可读 | 不可见 |

- 两条 P0 不变量都对上了：未提交修订不进已提交视图；已提交修订不被恢复误删（anchor 与 victim 正文料号均在）。
- 未做复核建议的 P1 样本（同一对象 r0→r1 更新跨提交边界），已记为 A25 留到第 8 轮。
### 第 7 轮（A20 三态对照）

- 起点只 init（探针未种子 anchor，故本组样本为「空库起点」；已建库基线见第 6 轮）。
- **committed 正对照 3/3**：卡点 after_replace 被杀 → recovery 精确返回 committed；retry 前目标正文即可读（node-1），retry 返回 ok / return_original，视图与 reopened 一致（1/1、broken 0），没有多出修订。
- **unknown 对照 3/3**：卡点 before_replace 被杀 → recovery 与 retry 都精确返回 unknown，retry 带 next_action query_same_token；目标正文在 retry 前后与 reopened 均不可见（0/0、broken 0），已提交集合与基线一致。
- **absent 未取得独立正对照**：崩溃路径不产出 absent；absent 由 sandbox_runtime 的 durable cancel 产生，目前只有单元测试覆盖。记为 A26，留第 8 轮。
- 附带观察：空库起点的 status 在杀前是 counts [0, null]（manifest 未建，A20 同签名），恢复后变 [0, 0]（清单已建）——同一库在窗口前后状态语义不同。
### 第 7 轮复核状态

- **未取得**：GPT 端点连续两次 403 Forbidden（同一 key、同一端点），不是超时也不是格式错误。按纪律第 1.2 条记录为未验证/未取得，不写成「复核通过」。
- 已记 A27；服务恢复后补复核，重点问 absent 正对照的造法。
### 第 8 轮（A25 / A26）

- **A25 同一对象 r0→r1 6/6 通过**：已建库 node-1 为 rev1（old body）。卡点 before_replace 被杀 3/3 → 仍是 rev1、old body、1/1、broken 0（新版本未进已提交视图）；卡点 after_replace 被杀 3/3 → 变成 rev2、new body、2/2、broken 0（新版本可见）。
- 说明：契约里没有「按修订 id 读历史版本」的能力（Read.get 只返回当前修订），文档也未承诺，因此 A25 只按「当前版本切换」判，不再要求 r0 可按 id 读。
- **A26 absent 正对照通过**：Operation.cancel（target_operation=Write.create、fencing_epoch=1）→ 回包 outcome error / error_code CANCELLED / next_action return_original_cancel / target commit_status absent + negative_basis durable_cancel；随后 recover 返回 absent + durable_cancel，同 token 重试仍回 CANCELLED。
- 附带：该取消库的 status 仍是 marker false / manifest invalid / 0 修订（A20 未修，正常）。
### 第 8 轮复核状态

- 仍未取得：同一端点第 8 轮请求返回 HTTP 500 Internal Server Error（第 7 轮是 403）。两种都是服务端故障，不是我的输入问题。
- A27 继续 OPEN；本轮结论仅由探针读数支撑，等复核恢复后补交叉检查。
### 第 9 轮（定点 IO 失败注入）

| 注入点 | 结果 | 落盘状态 |
|---|---|---|
| manifest rename 失败（EIO） | OSError 冒出 store.execute | 旧提交保全：1/1、rev1、old body、broken 0 |
| 修订文件 rename 失败（EIO） | OSError 冒出 | 新节点不可见（NOT_FOUND_OR_DENIED），旧提交完好 1/1 |
| helper：replace 失败 | 抛异常 | 目标文件不存在、临时文件已清理（无半截文件） |
| helper：目录 fsync 失败 | 抛异常 | 目标未创建（注入落在写前 ensure_dir，未覆盖「替换后 fsync 失败」这一档） |

- 结论：**失败不被报成成功、旧提交不被破坏、无半截文件**——这三条都成立。
- 新问题 A28（P2）：失败以裸 OSError 冒出，没有结构化错误码与 commit_status=unknown，适配器只能报 -32603。
- 未覆盖：替换成功之后、目录 fsync 失败这一档（本轮注入落在写前的 ensure_dir fsync）；留第 10 轮或修复阶段补。
### 第 10 轮（并发 + 一次定点崩溃）

| 场景 | 种子 3 条是否保全 | victim 是否可见 | counts | broken | 采样里见过混合状态 |
|---|---|---|---|---|---|
| 卡点 before_replace | 是 | 否 | 3/3 | 0 | 否 |
| 卡点 after_replace | 是 | 是（提交完成） | 4/4 | 0 | 否 |

- 读侧采样只取到 2 次（落点太快），因此「不得见混合状态」这条只有弱样本；下次修复阶段补长时窗采样。
- 新问题 A30（P2）：并发写冲突 LockBusyError 以异常冒出，无结构化错误码。
- **审计 10 轮到此结束**（第 1-10 轮记录见上），进入修复阶段；修复优先级：先修的应当是 A20（状态四态，P1）、A18/A19（status 判损坏的同一族）、A14（BrokenPipe）、A28/A30（错误模型结构化）、A01（at 越界错码）、A07（CLI JSON 承诺）。
### 修复 1（A20 + A04 + A18 + A19）

- 改动：store_status 增 integrity_state / integrity_detail，status_schema 2 → 3；旧字段全部保留。四态判据：empty（初始化过、扫描确认无修订）/ healthy（清单有效且非空、计数一致）/ corrupt（清单截断或缺失但盘上有修订、有坏修订、读者元数据缺失或非法）/ indeterminate（扫描拿不到一致视图或没有 store marker）。
- 顺带修两个权限泄漏：validated_manifest 抛 PermissionError 时改为记 scan_error；异常分支里的 meta.exists() 本身也会抛 PermissionError（用 _exists_quietly 兜住）——这是本轮真正让 status 变 -32603 的第二个源头。
- 读者元数据（creation_readers/current_readers/declared_sensitivity）缺失或非法计为坏修订：策略无法落实就不许报健康。
- Linux 容器复验（非 root）：empty / indeterminate(no_store_marker) / healthy / corrupt(manifest_missing_with_data) / corrupt(truncated) / **indeterminate(scan_error:PermissionError)** 六格全对；chmod 000 不再让接口报 -32603。
- 新增 6 个单元测试（空库、无 marker、健康、缺清单、截断清单、ACL 被删），test_mcp 由 35 → 41 例；status_schema 断言 2 → 3。
### 修复 2（A14 + A28 + A30）

- A14：adapter 主循环捕获 BrokenPipeError，清流后 exit 0。Linux 复验：批量 40 个 tools/list、读 4KB 后关 stdout → rc 0、stderr 空（修前 rc 1 + BrokenPipe 回溯）。
- A30：store.execute 加包装层，LockBusyError → 结构化回包 outcome error / RESOURCE_EXHAUSTED / query_same_token。Linux 复验用真实文件锁占用（父进程持锁、子进程 0.2s 超时）→ 拿到结构化回包，不再抛异常。
- A28：OSError → 结构化 INTEGRITY_FAILURE / query_same_token（I/O 可能落在清单替换之后，提交状态确实未知）。Linux 复验：manifest rename EIO → 结构化回包，调用轨迹显示失败点正是 manifest.json。
- 口径选择（记 A31）：spec 的 error_code 枚举里没有 LOCK_BUSY / IO_FAILURE，所以没有新增码，改用现成的 RESOURCE_EXHAUSTED / INTEGRITY_FAILURE；是否正式加码留待定。
- 门禁：test_shadow_runtime 21 例、test_mcp 41 例通过；全量门禁见本轮读数。
### 修复 3（A01 + A02 + A07）

- A01：surface.parse_instant 加时间域（1970-01-01 到 2030-01-01，含端点），域外一律 INVALID_INSTANT；不再因 REVERSED_INTERVAL 报 INTEGRITY_FAILURE，也不再因 AUTH_REQUIRED 假装是鉴权问题。
- A02：memory_read 的 query 声明 minLength 1 / maxLength 4096，越界由 schema 检查先挡（-32602 + 具体上下界）。
- A07：CLI 用 JsonArgumentParser，参数错误也打印一行 JSON（error_code INVALID_ARGUMENT、rc 2），脚本可以始终按 JSON 解析 stdout。
- 新增测试：test_mcp 41 → 46（时间域 3 例 + query 边界 2 例），test_cli 7 → 9（未知子命令 / 缺必填参数）。
### 修复 4（A05 + A06 + A08 + A16，A15 补测试）

- A05：单帧 JSON 嵌套上限 64，先做括号扫描（跳过字符串内的括号），超限回 -32700 并点名上限；不再只是把 RecursionError 文案透出去。
- A06：store.json 为符号链接时不再静默忽略——store_ready 拒绝、写入回 STORE_NOT_INITIALISED，status 报 indeterminate / marker_is_symlink，两边说法一致。
- A08：CLI 输出的 next_action 不再出现 authenticate（固定身份没法执行），改成 none 并给 hint（用 --as-principal/--clearance）。
- A16：--readers 收到逗号写法时拒绝并说明用空格分隔，避免「一个名叫 alice,bob 的读者」这种静默收窄。
- A15：补三例版本协商契约测试（已支持版本原样返回、未知版本回服务端版本、缺 protocolVersion 也回服务端版本），行为不改。
- 新增测试：test_mcp 46 → 49（深嵌套 / 符号链接 / 版本协商，符号链接在无 symlink 权限的平台上 skip），test_cli 9 → 11（next_action none + hint、逗号 readers）。
### 收口轮（A03 / A13 / A23 / A27 / A31 / A32 / A33）

- A03 WONTFIX：省略 arguments 可用（Linux 探针 healthy），显式 null 被拒符合对象语义。
- A13 收口：损坏矩阵余项都有读数（摘要不符 corrupt、孤立修订计入 orphan、截断/缺失清单分开报、ACL 缺失 corrupt）。
- A23 / A27 记 ENV：环境侧（宿主常驻会话卡死、外部复核服务 403/500），不是仓内代码缺陷，已写复现与规避。
- A31 WONTFIX：不向 spec 增码，沿用 RESOURCE_EXHAUSTED / INTEGRITY_FAILURE 映射。
- A32 / A33 顺手修掉，Linux 复验通过。
- 至此清单 OPEN 归零：修复 16 项、已验证 11 项、结论项 5 项。

### 结项读数（第 15 轮）

- check_all：634 tests PASS、SPECIFICATION TOOLS PASS、STAGE LEDGER PASS。
- Linux 容器 python:3.11（非 root）：test_mcp 49 OK、test_cli 11 OK。
- 审计 10 轮 + 修复 5 组 + 收口 1 轮；缺口只剩 A27（外部复核不可用）与断电持久性未测。
### 第 16 轮（最终复核回灌）

- 复核服务本轮恢复（前两轮 403/500），给出三条联动意见与三件发版前要做的事，已拆成 A34–A37。
- 复核实测两点（Linux 容器）：status 在父进程持锁时仍返回 healthy（status 不取写锁，视图一致）；写入后立刻关闭 stdout → 服务端 rc 0 且提交仍在（2/2、healthy）——「回包丢失 ≠ 未提交」成立。
- 复核提醒：清单归零只表示条目有处置，不代表 WONTFIX/环境项已解决；未取得针对候选提交的独立复核前，不得宣称已独立复核。
### 第 17 轮（A34 回归矩阵 + A37 迁移文档）

- A34：新增 tests/test_status_matrix.py 六例——健康/空库两态、摘要不符 corrupt（并验证坏库拒绝新写）、缺清单 corrupt、无 marker indeterminate、三种标记布局、旧字段在缺清单时不得声称健康；门禁 634 → 640。
- A37：MCP.md 增「迁移：store.json 是符号链接时」小节，写明这是兼容断点、三条迁移路径（换普通文件 / 只读复制重建 / 改同步复制）与不接受的做法（跟随链接）。
- Linux 容器复跑 test_status_matrix：符号链接用例在 Linux 不 skip。
### 第 18 轮（A36 制品演练 + A35/A38 复核回路）

- A36 制品演练（Linux 容器，非 root）：git archive 643299 字节 / 374 文件 → 干净目录安装后 init/write/read/status 正常；旧版 056dc23d 的库被新代码读出并续写（2/2 healthy）；旧代码读新库 records 1、status_schema 2；回滚快照后 1/1 且正文可读。
- A38（复核阻断项，两轮修完）：①单次读取定 manifest 状态（absent/unreadable/unknown/invalid/present），坏 manifest 不再被报成 empty；②scandir 显式枚举 bodies，目录不可枚举 → indeterminate 而非 empty；③FileNotFoundError 区分「确认缺失」（计坏修订）与「无法确认」（scan_error）。
- 新增矩阵用例：坏 manifest 无修订 → corrupt；manifest 不可读 → indeterminate/manifest_unreadable；只删正文 → corrupt/broken_revisions；nodes 目录不可枚举（非 root）→ indeterminate。测试 8 → 10。
- A35 仍 OPEN：复核者明确要求「解阻前覆盖三件事」，我按三件事改了代码并加了用例，但尚未拿到复核者对新补丁的确认。
### 第 19 轮（复核解阻 + 结项）

- 复核者对候选 ea3b182 解除阻断：三项闭环（无视图载荷保留 root 且计数为 null；写入与 status 共用 locks/write.lock，持锁时 status=indeterminate/lock_busy_view、写入=RESOURCE_EXHAUSTED；门禁 650 PASS）。
- 复核提出的后续建议（不阻断）：把真实争锁探针纳入门禁。记录在此，不计入 OPEN。
- 清单状态：OPEN 归零。审计 10 轮 + 修复 8 轮 + 复核 7 次往返（4 次判定阻断，均以代码与用例回应）。
- 未宣称：断电持久性、跨平台、人工审计、npm 发布。
