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
| V2-84 | P1 | 打包 | 轮子里缺 sandbox_runtime：shadow_runtime/store.py 依赖它，而 pyproject.toml 只列了 shadow_runtime 与 framework，装到 --target 后 import shadow_runtime 直接 ModuleNotFoundError。修法：按 import 闭包列包（补 sandbox_runtime） | FIXED |
| V2-85 | P1 | 打包 | 装好的包找不到 spec/：framework.spec 与 framework.contracts 把路径写死成仓库根，装出去后 FileNotFoundError: /tmp/target/spec/response_full.schema.json。修法：新增 spec_dir() 三档解析（仓库 / ROOT/share/lingshu-memory/spec / sys.prefix 同路径）+ data-files 装 spec 的 json + contracts 改走它，并新增两条布局测试 | FIXED |
| V2-83 | P3 | 审计工具 | 全量回归最后一个「不符」是 `v2r7b.py` 超时——它逐条起 800 个 CLI 子进程（约 20 分钟），而 run_all 的超时是 300 s，必然超时。分类里少了「慢」这一档，若按 `ok` 记就会每次都判「不符」，人会开始忽略这个信号（比误报更坏）。修法：清单加 `slow`（默认跳过，`RUN_SLOW=1` 才跑），单探针超时 300→600 s；`v2r7b` 标 slow 并注明同规模数字已由 v2r128/v2r130 进程内量过 | FIXED |
| V2-82 | P2 | 审计工具 | 探针库没有期望值：156 个探针跑出 35 个非零，全靠人眼分「探针陈旧」还是「代码回退」，换个人/换上下文就分不出来——**没有期望值的回归集第二次跑等于没跑**。做法：建 `probe_manifest.json`（ok / expect-error / stale+原因），`run_all.py` 三分类，只有与期望不符才报错；机械修好 12 个重命名引用、删除 6 个从未跑起来过的语法坏文件、再修 3 个（v2r50g/v2r138/v2r61）。首跑 150 个探针：ok 133 / expect-error 8 / stale 9 / 不符 3（均探针侧，已修） | FIXED |
| V2-80 | P2 | 审计 | 水位刷新只绑文件名不绑内容：扫描后写 `t1.json`，刷新前另一进程把同一文件改成不可解析内容 → `changed == [ours]` 仍成立，旧 tally 被写进新状态 → status 复用旧数漏报。修法：刷新时重读该文件并要求 `intent_sha` 等于本次密封值；水位 `unreadable_intents` 由计数改为文件名清单，本次写入的文件从清单中划掉（同时修掉「文件被修好后旧计数不过期」） | FIXED |
| V2-81 | P3 | 审计 | 我自己写的 test_r22 不咬实现：它损坏 victim 却没写 t2，只验证「唯一变化不是本次 tx 时不推进」；把刷新整个禁用、或把内容校验整段换成 pass，它都保持绿。处置：删除 r22（空测试）、保留 r23（内容校验去掉即红，已验）、新增 r25（只留「是不是我写的文件」这条守卫能挡，改回「恰好一个变化」即红，已验） | FIXED |
| V2-79 | P2 | 审计 | 水位刷新守卫的判据是「恰好一个条目不同」，没有核对那一个是不是本次调用写的文件：并发写者在刷新前改同一文件（或改别的文件）都会被盖章成「已扫过」，旧 `unreadable_intents` 覆盖新状态 → status 快路径报健康。修法与验证：守卫改为「不同的条目必须就是 `_intent_path(tx_id)`」，新增 test_r22 并**先验能红**（把守卫改回 `len(diff)!=1` 即红） | FIXED |
| V2-75 | P2 | 审计 | status 的快路径比对的是「条数」而不是指纹：上一轮只改了 store.py 的索引快路径，`surface.py` 里 status 那处漏改，于是「同一批文件、内容变坏、条数不变」仍漏报（截断一条 complete intent，修前报 healthy / unreadable_intents 0）。修后 status 与索引用同一个逐文件映射 | FIXED |
| V2-76 | P2 | 审计 | 指纹只含 (名字, 大小, mtime)：覆盖成等长坏 JSON 再还原 mtime 三者都不变，status 报 healthy。修后加入 `st_ctime_ns`（POSIX 上随任何写入或权限变化移动，用户态设不回去），同一反例改为报 indeterminate / intent_ledger_unreadable。**Windows 上 ctime 是创建时间不移动**，该路径按已知边界记，不当作已防护 | FIXED |
| V2-77 | P2 | 审计 | `_refresh_scan_bookmark` 把当前整批文件的指纹配上旧的未读计数：扫描与本进程写之间若冒出坏的、无标记 JSON 会被盖章成「没问题」。第一版守卫「条数 == 扫描条数 + 1」不成立（同一事务写两次 intent，第二次条数不变 → 守卫挡住 → 水位停旧指纹 → status 回落全量解析，实测仍是 274 ms）。改为逐文件映射，仅当「恰好本进程刚写的那个文件不同且无文件消失」才推进；改后 status 67.6 ms / pending 计数 3.3 ms | FIXED |
| V2-74 | P2 | 性能 | 上一轮修 V2-72 时让 status 每次全量解析 `intents/*.json`：800 条（74 MB）status 从 65 ms 涨到 284 ms（其中 `_pending_transaction_count` 210 ms），status 是被轮询的接口。修法：写路径已解析同一批文件，结果记进水位由 status 复用；身份从「条数」改为 `(名字, 大小, mtime_ns)` 摘要——**条数相同不等于内容相同**（把 intent 字节还原成 prepared 时条数不变，按条数会跳过该建的标记，`test_review_rollback` 因此红过）。改后 status 67 ms / pending 计数 1.4 ms，四个诚实度场景不变 | FIXED |
| V2-71 | P2 | 审计 | `chain_verdict` 先判「读得出的审计提交数 > 链行数」，命中即返回 `failed` 并把 `unreadable` 丢掉：链短与台账读不出同时成立时只归因成 `corrupt / audit_chain_reset`，运维看不到「另有读不出的台账文件可能正是缺失记录的来源」。修后 `unreadable_tokens` 随 verdict 走，status 新增 `audit_ledger_unreadable` 字段（结论仍为 corrupt——链短已由读得出的行证明） | FIXED |
| V2-72 | P3 | 审计 | 无标记且解析失败的 intent：`continue` → 不建标记 → 恢复不碰 → `pending 0` → healthy（即上轮记的 V2-68）。修法不写标记（那会让恢复抛 INTEGRITY_FAILURE 卡住整库，等于替使用者选「宁可停摆」），改为 status 报 `indeterminate / intent_ledger_unreadable` + `unreadable_intents` 计数，把事实交出去而不替人决定 | FIXED |
| V2-73 | P3 | 文档 | 判据里「字节匹配只能漏在『多算』的方向」方向写反——V2-63 正是字节预筛把合法记录漏成「少算」。改为「无法证明语义时最多多算候选，不能少算掉合法记录；更好的做法是直接解析 JSON」 | FIXED |
| V2-67 | P2 | 审计 | `_index_unfinished_intents` 用 `if b'"state": "prepared"' not in raw: continue` 判语义：把 prepared intent 用紧凑分隔符重写（密封仍有效，它算的是 canonical JSON）后，标记不再生成 → **崩溃恢复被静默关掉**，status 报 `healthy / pending 0`，而盘上 rev1=superseded、rev2=active、manifest 只认 rev1。与 V2-63 同一模式（用字节判语义），后果更重。修后改为解析取 state；成本实测：800 条 intent（74 MB）冷路径 222 ms、热路径 0.6 ms 未变 | FIXED |
| V2-68 | P3 | 审计 | 同一函数里 intent 解析失败（损坏/编码坏/深嵌套）仍 `continue`，不写标记 → 恢复不碰、status 报 `pending 0`。**同一模式剩下的一处**。需先定政策：损坏 intent 应失败关闭（写标记→恢复抛 INTEGRITY_FAILURE）还是忽略（现状）。前者与库里「损坏 token 记录即 INTEGRITY_FAILURE」一致，但会让一个脏文件卡住整库 | DESIGN |
| V2-65 | P3 | 审计 | 孤儿 pending 标记（`intents/pending/x.json` 存在、`intents/x.json` 缺失）被当成「没有未完成事务」：修前 `healthy / pending_transactions 0`，实际是**用读不出的那个文件本身来证明没事**。修后计入 pending → `indeterminate / recovery_pending / 1` | FIXED |
| V2-66 | P2 | 审计 | 深嵌套 token JSON 让审计判定抛异常：3000 层嵌套的 `tokens/*.json` 触发 `RecursionError`（`RuntimeError` 子类，原 `except` 接不住），`count_audited_commits` / `chain_verdict` / `store_status` 全部崩。修后计数返回 `(count, unreadable)`，读不出时 verdict 带 `reason: ledger_unreadable`，status 渲染 `indeterminate / audit_ledger_unreadable`（不冒充 corrupt 也不冒充 healthy） | FIXED |
| V2-63 | P3 | 审计 | 锚的字节预筛 `b"committed" not in raw: continue` 会漏掉合法 JSON：`{"commit_status":"committ\u0065d"}` 语义上等于 committed 但字节里没有 `committed`。实测该文件与缺失的审计日志并存时计数 0（预期 1），`chain_verdict` 误报 `missing` 而非 `failed`——**漏报截断**；修法（第 31 轮）：去掉字节预筛，逐文件解析（800 条台账实测 6.6 ms，与带预筛的 6.9 ms 无差别）；函数改名 `count_audited_commits`（原名说 intent 却数 token 台账）；新增用例覆盖转义拼写 | FIXED |
| V2-64 | P2 | 审计 | 我上一轮修 V2-61 时引入的崩溃窗口：旧 meta 已写 `superseded`、manifest 未换时崩溃，留下 manifest 指 rev1 而 rev1 meta 是 superseded、rev2 meta 是 active、intent 停在 prepared。`_build_graph_nodes` 会抛 `INTEGRITY_FAILURE`，但 **status 修前仍报 healthy/verified**（恢复只在下次真实操作时才跑）。已修：status 加 `pending_transactions`，非 0 时降为 `indeterminate / recovery_pending`，`status_schema` 5→6 | FIXED |
| V2-61 | P2 | 生命周期 | 两次 `Write.modify` 后旧版 meta 的 `state` 仍是 `active`（盘上 3 份 active 标签，manifest 只认 rev3）。对照 `Govern.correct_revision` 会把旧版标 `superseded`（store.py:1596），`Write.modify`（store.py:1157）没有这一步；`status` 只比 `node_revisions` 与 `expected_revisions`，不校验 active 标签数 | FIXED |
| V2-62 | P3 | 时间语义 | `Write.modify` 之后，早于新版生效时刻的检索静默变空：T1 写 rev1、T1 检索 1 条；T3 modify 后，T1 检索 0 条、T3 检索 1 条。旧版 `effective.end` 未闭合（仍 2030-01-01，与新版重叠），调用方无法区分「那时确实没有」与「有但不可达」；现象补充（第 28 轮判 DESIGN）：读路径只服务 manifest 的当前修订（QUICKSTART.md:39「read 只回正文与定位符，不回历史修订」、CAPABILITY_GRAPH.md:54「当前输入不支持指定历史修订」），所以「当前修订生效区间不覆盖该时刻」与「那时没有记录」在响应里都是 records: 0。契约没承诺历史读，因此不算契约违约；缺陷是两种含义不可区分。可选修法：(a) records 为空且存在旧修订覆盖该时刻时给出 coverage/gap 标记；(b) 文档明写「早期时刻检索为空是预期」。两者都要先定语义，故记 DESIGN，本轮不改读路径 | DESIGN |
| V2-60 | P3 | 接口面 | 直接调 `store.execute` 时，「写入方不在自己的 `reader_ceiling` 里」被答成 `NOT_FOUND_OR_DENIED / authenticate`（修后 `INVALID_ARGUMENT / fix_input`）。CLI/MCP 入口层因 V2-05 早有检查而不受影响，但绕过适配器直调 store 的路径是缺口 | FIXED |
| V2-58 | P2 | 审计 | 一个库里出现第二个租户记录后，**第一个租户的已提交事务不再可重放**：`inspect_audit(expected_tenant)` 把别的租户的审计行判成 `foreign_rows > 0 → integrity_failure`。实测：只有 `local` 时写入/重放 ok；加一个 `other` 写一条后，`local` 的重放变 `AUDIT_FAILED`，`status` 的 `audit_state` 变 `integrity_failure`，`recover` 报 `integrity_failure: true`——而 `get` 仍 ok（能读但不能再写） | FIXED |
| V2-54 | P2 | 幂等 | 我上一轮修 V2-42 时把 `expires_at` 从游标里扔了：`cur-<摘要>.<offset>` 不含签发过期时刻，解码也不查 `now`。签发时 `expires_at=1796084200`，用「后来重新认证、`expires_at` 更晚」的上下文在 `now=1796086200` 取第二页仍成功——**游标成了永久凭证** | FIXED |
| V2-55 | P2 | 审计 | V2-50 的锚用字节匹配 `b'"state": "complete"'`：`{"state":"pending","meta":{"state":"complete"}}` 被数成已提交（实测 3≠2）；改成解析后，锚又数错了对象（intent 的 `receipt.audit_state` 写在审计之前恒为 missing），把「审计 append 失败」的健康库报成 `corrupt`（`test_audit_failure_receipt` 红）。锚必须数 token 台账里「声称有审计行」的事务 | FIXED |
| V2-56 | P3 | 接口面 | `--cursor ""` 走 `if cursor:` 分支，静默返回第一页而不是报错；调用方拿到的是「第一页」而非「游标无效」 | FIXED |
| V2-57 | P3 | 接口面 | 游标可伪造：`_sha_obj` 是无密钥 SHA-256，知道绑定值的调用方能为任意 offset 重算摘要。**我判 DESIGN**：offset 只能移动已授权结果集的起点，每页仍逐条 `can_read`，拿不到未授权记录；防伪造要引入跨进程持久密钥与轮转，量级不同；**第 29 轮取证升级（从「声称」到「实测」）**：调用方用响应里公开的 `snapshot_ref` 加自己发出的请求，可**精确复现服务端签发的游标**（`mine_matches_server: true`），并为任意 offset 造出被接受的游标：offset=3 与 6 正常返页、offset=9 与 15 返空页。结论不变（只移动自身已授权结果集的页位置），但「可伪造」现在是读数不是推断；定案（第 31 轮）：不加密钥。理由——游标不授予权力（每页逐条 can_read，伪造只移动本身可见结果集的起点）；过期时间是给守规客户端的软边界而非安全边界；加密钥要付出跨进程持久密钥、轮换与「密钥被删」新篡改面，换零增量保密性。已在 RUNTIME_API_CONTRACT_ZH.md 写明「游标不是凭证」 | DESIGN |
| V2-51 | P1 | 恢复 | `Operation.cancel` 对**已提交**的 token 抛 `ValueError: INVALID_ENVELOPE: receipt scope`：分支把 scope 写成 `cancel` 却带 `historical_receipt`，而信封只允许 `mutation`/`receipt` 带回执。走 CLI 时被折成 `INTEGRITY_FAILURE` / `inspect_store`，**看起来像库坏了** | FIXED |
| V2-52 | P2 | 文档 | V2-50 给 `store_status` 加了 `audit_state`/`audit_entries`，但 `status_schema` 仍写 4、`docs/MCP.md` 字段表无这两行。客户端按 schema 判断字段集，字段变了不升版本等于骗客户端 | FIXED |
| V2-50 | P2 | 审计 | 删掉 `audit/audit.jsonl` 后，**没有任何东西记得曾经有过审计**：下一次写入从 `seq 1`、`prev_sha 000…` 重新开链，旧记录的回执被重新判成 `audit_state: ok`。实测：3 条记录 → 删日志 → 写第 4 条 → 链只有 1 行（seq 1）→ `recover_token_state(t0)` 回 `audit_state: ok` / `integrity_failure: false`；`status` 全程 `healthy / verified` | FIXED |
| V2-49 | P2 | 完整性 | 正文含双向控制字符（U+202A–202E、U+2066–2069、U+200B–200F、U+061C、U+FEFF）时：**写入成功、status 报 healthy，但该记录被检索命中就让整次查询回 `INTEGRITY_FAILURE`**。实测：写 `"shared needle \u202eevil"` → committed node-3；`status` 报 `healthy / verified / broken_count 0`；用 `needle` 检索（同时命中正常记录）→ `outcome: error` / `INTEGRITY_FAILURE` / records 0。只命中正常记录时检索正常。零宽字符（U+200B）同样触发。**一条记录可以让整个查询失败，而状态面完全看不出来** | FIXED |
| V2-42 | P2 | 可用性 | `memory_read` 结果被 `limit` 截断时**没有翻页手段**：store 层其实生成了 `next_cursor`（实测 `cur-137c5e28...`），但 CLI 与 MCP 的回包都把它丢了，请求侧也没有 `cursor` 参数（MCP 直接回 `-32602 unexpected argument: 'cursor'`）。30 条匹配 + `limit=5` 时，调用方只能看到前 5 条，且无从得知还有 25 条 | FIXED |
| V2-40 | P2 | 恢复 | `_index_unfinished_intents` 的水位按 **mtime** 判断：`intent` 的 mtime 小于水位时直接跳过，不解析。时钟回拨、`cp -p`、`tar` 解包都会让未完成 intent 的 mtime 变旧，于是它既没有 pending 标记、也不会被补建，恢复扫描永远看不见它。实测：崩溃留下 `prepared` intent → 推进水位 → 删掉它的 pending 标记并把 mtime 改到 100000 秒前 → 再跑恢复 → `intent_state` 仍是 `prepared`，正文仍留在盘上 | FIXED |
| V2-41 | P3 | 幂等 | 旧指纹忽略来源，导致换来源身份也能重放。#72 C 将来源种类与身份纳入指纹，CLI 和 MCP 同用写入主体。旧回执按原修订核对来源，无法证明时拒绝重放。详见 `tests/test_source_replay.py` | FIXED |
| V2-38 | P2 | 恢复 | 索引文件不是合法 UTF-8 时，`status` 直接抛 `UnicodeDecodeError`（`index_state` 只捕获 `OSError`，`read_text` 的解码失败在 `json.loads` 之前）。实测：把 `index/inverted.json` 写成 `b"ÿþ..."` → `surface.store_status` 抛 `UnicodeDecodeError`，而不是报 `invalid` | FIXED |
| V2-39 | P2 | 恢复 | 崩溃回滚后 `cancel` **也救不回来**：`_cancel_locked` 只在 token 台账缺失时看 intent，台账已写成 `unknown` 就走最后那条兜底 `RECOVERY_UNCERTAIN`。于是 V2-34 给的「出路」对最需要它的场景无效。实测（修复前）：崩溃回滚后 `cancel --token t1` → `RECOVERY_UNCERTAIN`，同 token 重放仍 `RECOVERY_UNCERTAIN` | FIXED |
| V2-36 | P2 | 幂等 | 显式 `at` 不同的两次写入被判成重放：`fingerprint_view` 整块剔除 `bitemporal`，而 `bitemporal` 里装的是调用方指定的生效时刻（`at` 决定记录何时可见）。同 token、同正文、仅 `at` 不同 → 第二次拿到原回执而不是冲突。实测（修复前）：`--at 2026-12-01` 写 `node-1`，再用同 token 同内容 `--at 2026-12-02` → `committed` 并重放 node-1 | FIXED |
| V2-37 | P3 | 幂等 | 不传 `at` 时服务端各取「现在」，指纹因此逐次不同：跨入口重放（CLI 写 → MCP 重放）在**不给 at** 时仍回 `TOKEN_PAYLOAD_CONFLICT`。实测：CLI 写（无 at）→ MCP 同 token 同内容（无 at）→ 冲突；两边都给同一个显式 `at` → 重放 node-1。已写进 MCP.md 作为用法约束 | DESIGN |
| V2-34 | P2 | 恢复 | 崩溃回滚后，该 token **永久卡在 `RECOVERY_UNCERTAIN`**，公开入口没有任何出口：CLI 只有 `init/write/read/get/status/refresh-index`（没有 cancel/abort/recover），MCP 只有 `memory_write/read/get/status`。实测同一 token 连打 5 次全部 `RECOVERY_UNCERTAIN`；`Operation.cancel` 在 store 里实现了但公开面够不着；三份文档（RECOVERY/MCP/OPERATIONS）都没说「换个新 token」这条唯一出路。换新 token 同内容 → `ok` / node-1 / committed | FIXED |
| V2-35 | P3 | 状态 | 回滚后到下一次成功写入之间，库一直报 `indeterminate / index_unavailable`（`index_state: missing`）：崩溃前 manifest 已落盘但索引从未生成。`refresh-index` 能修（→ `empty / valid_empty_manifest`），文档也写了这条补救，但 status 本身不给 `next_action`，运维只能靠记忆 | FIXED |
| V2-33 | P2 | 诊断 | 非法身份（`clearance` 超出 0–3、字段缺失）被报成 `AUTH_REQUIRED` + `next_action: authenticate`，而它其实是调用方传错了参数：照着提示去「重新认证」只会拿同一个坏参数再来一次。实测 `--clearance 4 / 99 / -1` 三种都是 rc=1 `AUTH_REQUIRED`；底层 `store.execute` 直接调用同样返回 `AUTH_REQUIRED`，不是 CLI 包装问题 | FIXED |
| V2-32 | P3 | 隐私 | `memory_status` 的计数是**租户口径**而不是可见性口径：bob 读 `memory_read` 回 records=0，但 status 回 `node_revisions: 5` / `expected_nodes: 5`（alice 写的 5 条 bob 完全不可读的私有记录）。同租户的低权限主体能看见自己读不到的记录条数及其增长 | WONTFIX |
| V2-31 | P2 | 权限 | token 可作跨主体的「内容确认预言机」：bob 用 alice 的 token + 猜到的内容重放，会以 bob 身份新建一条节点（node-2）并回 `node_id`；若内容猜错则回 TOKEN_PAYLOAD_CONFLICT。bob 由此可确认自己猜的 alice 私有正文是否命中。实测：alice 写 `TOP SECRET alpha`（readers=alice、sensitivity=3）→ bob 用同 token 同内容重放 → committed node-2，bob 读回 records=1；alice 的 node-1 对 bob 仍不可见 | WITHDRAWN |
| V2-28 | P2 | 身份来源 | 审计只验证了「给定身份后的隔离」，没有验证身份从哪来：DSH 宿主如何绑定 tenant/principal/clearance，普通调用方能否改写；CLI 与适配器的身份都是命令行参数，谁能启动适配器、谁能访问库目录未界定 | DESIGN |
| V2-29 | P2 | 授权顺序 | 未验证可见性过滤是否先于 limit 与排序生效（先取 100 条再过滤 → 可见记录被挤出）；也未验证同租户低权限身份能从 status、错误与 token 回执里看到什么 | FIXED |
| V2-30 | P3 | 崩溃窗口 | 只用随机 SIGKILL 做了冒烟；未用确定性故障注入覆盖「记录 / token 台账 / 索引」三条持久化边界，也未逐个对账提交成功但回执丢失的情形 | FIXED |
| V2-26 | P3 | 验证边界 | 门禁里的 `PRODUCTION RUNTIME GATES: NOT_RUN (isolated synthetic stores are not production acceptance)` 是一行说明而非一项检查，发布说明与 README 都引用了它，但没有测试保证这句话仍然成立 | FIXED |
| V2-27 | P3 | 宿主 | 容器内无 `dsh` 可执行（command -v 返回 NONE），DSH 宿主集成只能以「MCP stdio 五帧握手」等价替代；发布说明没有写明这条证据的替代关系 | FIXED |
| V2-22 | P2 | 文档 | MCP.md 三处 status_schema 口径打架：第 113 行说 4、第 138 行标题写「status_schema: 3」、第 142 行表格写 3；实测 4 | FIXED |
| V2-23 | P2 | 文档 | MCP.md:113 仍写 `serverInfo.version` 是 1.0.0，实测 1.0.2（1.0.1/1.0.2 两次改版本都没同步这行） | FIXED |
| V2-24 | P2 | 定位 | README.md:5 写「不是已发布的1.0运行时」，但 GitHub 上已发 v1.0.0/v1.0.1/v1.0.2 三个 Release；仓库自述与发布事实矛盾 | FIXED |
| V2-25 | P3 | 文档 | QUICKSTART.md 没有提到 `refresh-index` 子命令（实测存在且可用），索引坏掉时用户查不到修复手段 | FIXED |
| V2-19 | P2 | 分发 | 没有安装入口：制品里没有 pyproject.toml / setup.py / package.json，`pip install --dry-run` rc=1。使用者只能「解包 + 调 scripts/lingshu_cli.py 绝对路径」，而发布说明把它当可安装包描述 | FIXED | 修法：加 pyproject.toml（name=lingshu-memory / version=1.0.3 / packages=shadow_runtime+framework，无 console_scripts），把 .toml 纳入 public_guard 扫描，README 与 workspace_index 同步；Linux 容器 PIP_NO_INDEX=1 下 pip install -e . rc 0、import ok、pip show 1.0.3、/usr/local/bin 无 lingshu*、CLI 原跑法 rc 0。合并 PR #64（main b6727e0）|
| V2-20 | P3 | 分发 | 制品把 `tests/`、`.github/` 一起打进去（393 个文件 / 656,964 字节），没有 sdist/wheel 的裁剪口径；文档没写「制品就是 git archive」 | DESIGN |
| V2-21 | P3 | 文档 | 没有 CHANGELOG.md，只有三份 RELEASE_NOTES_*.md；升级时「1.0 → 1.0.1 → 1.0.2 改了什么」要靠翻文件 | DESIGN |
| V2-17 | P2 | 规模 | 单次写入耗时随库内记录数线性增长：800 条时 1.317 s（第 0 条 0.256 s、第 399 条 0.590 s、第 599 条 0.903 s），每次写都重建整份倒排索引；写满 800 条累计约 8 分钟。status 不随规模变（0.336 s 恒定），read 涨到 1.404 s | FIXED |
| V2-18 | P3 | 规模 | 800 条时三份索引文件合计 217 KB（inverted 101 KB / manifest 82 KB / buckets 34 KB），而正文总量约 24 KB——索引是数据的 9 倍；文档没有容量上限或增长预期 | DESIGN |
| V2-14 | P3 | 协议 | 支持 JSON-RPC 批量，但 MCP 2025-03-26 加入批量、2025-06-18 移除；`initialize` 协商的 protocolVersion 是 2024-11-05，文档没写「批量属该版本、升级后移除」 | FIXED |
| V2-15 | P3 | 协议 | 批量里空数组 `[]` 与嵌套数组 `[[...]]` 都回单条 `Invalid Request`（非数组形式），嵌套那条还把错误包在数组里回——形状不一致 | WITHDRAWN |
| V2-16 | P2 | 协议 | MCP 2024-11-05 明确禁止请求 id 为 null，而实测 `{"id": null, "method": "ping"}` 被当作有效请求并回 `result` —— 协议缺陷（字符串 id 合法、超 2^53 整数属客户端精度风险，不单列） | FIXED |
| V2-11 | P3 | 接口面 | 公开入口只有 `Write.create`（`surface.write_request` 固定 kind），每次写都新建节点；多修订分支（`active_revision > 1`）无法经 CLI/MCP 触达，而 status 的 `expected_revisions = sum(active_revision)` 与 `rev_%06d` 那一整套只在测试里被走过 | DESIGN |
| V2-12 | P3 | 时间语义 | 未来时刻写入（`--at 2029-12-31T23:59:59Z`）当场返回 `committed`，但按当前时刻检索 records=0、按 2029 检索才 1 条——「写成功」与「立刻读得到」不等价，文档未说明 | DESIGN |
| V2-13 | P3 | 时间格式 | `at` 只接受 `%Y-%m-%dT%H:%M:%SZ` 一种写法：`+00:00`、无时区、空格分隔、带毫秒四种合法 ISO8601 变体一律 -32602，文案只说 INVALID_INSTANT | DESIGN |
| V2-08 | P2 | 诊断 | CLI 的 `--limit` 越界（1000/0/-5）回 `error_code: INVALID_ARGUMENT` + `detail: variant` + `next_action: inspect_store`——既没说真实原因（上限 100），又把调用方指向「查库」；MCP 同一场景明确回 `limit must be <= 100, got 1000` | FIXED |
| V2-09 | P3 | 检索质量 | 中文检索按二元组切分，跨词边界也能命中：正文「今天天气很好我们出去走走」用 `好我` 查询命中 1 条（「很好」+「我们」的边界） | DESIGN |
| V2-10 | P3 | 检索质量 | 英文子串匹配无词边界：`lph` 命中 `alpha`；文档未写清是子串还是词匹配 | DESIGN |
| V2-07 | P2 | 并发 | 同一 token 的 6 路并发写全部返回 rc=0 且同一个 node_id（node-13/revision 1），但无法从回包判断是否只写了一条——需要读一次核对。属「重放安全」的正向证据，但回包没有标出哪些是重放（缺 `replayed: true` 之类），调用方分不清「我这次真的写了」与「这是别人的回执」 | WONTFIX |
| V2-05 | P2 | 权限 | 写记录时若读者上限不含写者，操作被拒（rc=1 NOT_FOUND_OR_DENIED），回包 hint 却是「pass --as-principal and --clearance to act as another principal」——与真实原因（读者上限必须包含写者）无关。复现：`write --as-principal alice --readers bob` → 拒；`--readers alice bob` → 通过 | FIXED |
| V2-06 | P3 | 文档 | 「写者必须留在读者上限内」这条规则在 docs/ 里没有任何说明，只体现在 `--readers bob` 的拒绝上；使用者只能靠试错发现 | DESIGN |
| V2-01 | P1 | 语义 | 同一 token + 同一内容，换个入口重放会被判成 TOKEN_PAYLOAD_CONFLICT：CLI 写 t1/alpha body → MCP 用同 token 同内容重放 → `{"error_code": "TOKEN_PAYLOAD_CONFLICT", "next_action": "fix_input"}`；反向（MCP 写、CLI 重放）同样。根因：`framework/model.py:160 request_fingerprint` 把整个请求体算进指纹，而 `surface.write_request` 的 `source_attribution.source_id` 一处 `adapter`（CLI）一处 `mcp`，同一次写操作换入口即指纹不同 | FIXED |
| V2-02 | P2 | 一致性 | 同一个错误两边给不同的 next_action：MCP 对 NOT_FOUND_OR_DENIED 回 `next_action: authenticate`，CLI 同一场景回 `none` + hint（`_cli_hint` 改写）。调用方按 MCP 的提示去「认证」是走不通的——身份是命令行参数，不是可交互动作 | FIXED |
| V2-03 | P3 | 一致性 | 正文预览上限两边不同：CLI `body_preview(body, 120)`，MCP 回 `limit: 400`。同一份数据两个入口给出不同截断长度，读回比对时会误判成内容不同 | DESIGN |
| V2-04 | P3 | 传输 | 同一语义两种外壳：NOT_FOUND_OR_DENIED 在 CLI 是 rc=1 + JSON 一行，在 MCP 是 -32602/结构化 payload；CONTENT_TOO_LONG 在 MCP 是 -32602 + message，在 CLI 是 rc=1 + error_code。属设计差异，但文档没有一张对照表 | DESIGN |

## 轮次记录
### 第 1 轮（2026-12-09，Linux 容器 python:3.11 非 root，基线 a006451 = v1.0.2）

- 门禁基线：本轮未重跑（v1.0.2 发布时同一 tree 上 661 例全过），本轮只做对抗探针。
- 探针：MCP 与 CLI 的一致性矩阵 8 项（同 token 重放、未知节点、低 clearance 写、超长内容、status 字段集、空读、token 冲突、无 session 写）。
- 结论：status 字段集两边完全一致（only_cli/only_mcp 均为空）、空读与 token 冲突语义一致；不一致集中在 V2-01～V2-04。
- V2-01 是实质问题：它让「重试必须复用 token」这条纪律在跨入口场景下失效——复用 token 反而报冲突，调用方只能换 token 重写，可能写出重复记录。
### 第 2 轮（租户与权限隔离对抗）

通过项（本轮实测，可作回归基线）：
- 跨租户读：alpha 的高密级记录在 beta 视角 records=0；跨租户 get 回 error（不泄漏存在性）。
- 跨租户 status：两租户各自 node_revisions=1、expected_nodes=1、healthy，互不干扰。
- 低 clearance 读高密级：clearance=0 读 sensitivity=3 → records=0；get 回 error。
- 读者上限放宽不追溯：v1 只给 alice，v2 给 alice+bob 后，bob 仍读不到 v1。
- 同 node_id 在两租户下各自独立（alpha node-1 / beta node-1 不互相覆盖）。

未通过：V2-05（拒绝理由与真实原因无关）、V2-06（规则无文档）。
### 第 3 轮（崩溃与并发）

通过项：
- 12 路不同 token 并发写：12/12 committed，事后 status 12/12 healthy、broken 0。
- 6 路同 token 并发写：全部 rc=0、同一 node_id/revision（幂等生效，未产生重复节点）。
- 6 次随机时点 SIGKILL：库仍 healthy、13/13、broken 0；随后同 token 重放正常提交、读回 5 条正文。

未通过：V2-07（重放与首次提交在回包里不可区分）。
### 第 4 轮（索引与检索）

通过项：
- 大小写不敏感：`ALPHA` 命中 2 条，与 `alpha` 一致。
- limit 上界：MCP `limit=1000/5000/100000` 一律 -32602 且文案带边界（`limit must be <= 100, got N`）。
- `refresh-index` 输出为摘要四键（content_generation / index_sha / manifest_sha / policy_generation），不含倒排表。
- 刷新前后检索结果一致（needle 各 1 条）。

未通过：V2-08（CLI 诊断误导）、V2-09/V2-10（检索切分口径未写清）。

**V2-09 后续（#72 G）**　`87e40b0` 在「今天天气很好我们出去走走」上复现「好我」跨词误命中，只有单字匹配的其他记录也可能入选。默认保持兼容，新增[整词检索](<MCP.md#整词检索>)供精确筛选。`tests/test_word_boundary.py` 覆盖正反例、中英混排、读者隔离、补充候选与翻页模式。词典无法消除所有歧义。
### 第 5 轮（时间与条件）

通过项：
- 边界内写入：1970-01-01 与 2029-12-31 都 committed；边界外（1900/2031）已在前轮验过报 INVALID_INSTANT。
- 检索按时间点过滤生效：2020 查不到 2029 写入的记录；2029 查得到。
- 两条记录写在不同时刻：now 与 2027 各返回 2 条，locator 指向 node-1/node-2 各 revision 1，未出现重复条目。
- 无格式错误的静默接受：四种非法写法全部 -32602。

未通过：V2-11（多修订分支不可达）、V2-12/V2-13（时间语义与格式未写清）。
### 第 6 轮（MCP 协议边界）

通过项：
- 通知（无 id）不回包、rc=0、stderr 空。
- 未知方法 -32601 并点名方法；未知工具 -32602 并点名工具；缺必填参数 -32602 并点名参数。
- 单帧超 256KB → -32600「request too large: limit 262144 bytes」，且**同一条流后续请求仍正常服务**。
- 非法 JSON 之后同流继续服务（-32700 后 id=10 正常回包）。
- 空行与纯空白行被忽略，不影响后续请求。
- 批量混合（一成功一失败）时两条结果都在同一数组里，错误不吞成功。

未通过：V2-14/V2-15/V2-16（协议细节与文档口径）。
### 第 7 轮（规模与性能）

读数（Linux 容器，非 root，单条 CLI 进程）：
- 200 条：写 0.277～0.388 s；status 0.287 s；read(limit=100) 0.397 s；单条 60,000 字符写 0.361 s。
- 800 条：写 0.256 → 1.317 s（随规模单调上升）；status 0.336 s（不随规模变）；read 1.404 s。
- 文件：inverted 101,278 B / manifest 81,717 B / buckets 33,925 B。

结论：status 的实现是「一次扫描 + 共享校验」，规模无关，符合预期；**写入是 O(库大小)**，每次重建索引，这是本轮唯一的实质规模问题（V2-17）。

未通过：V2-17、V2-18。
### 第 8 轮（制品与安装）

通过项：
- 制品可解包即用：init / write / read 三步全通，无需安装步骤。
- 只依赖标准库：从解包目录 import shadow_runtime.store / framework.api / scripts.lingshu_cli 无第三方依赖错误。
- 与工作目录无关：从 /tmp 起 CLI 与 MCP 适配器都正常（rc=0、stderr 空）。
- 无硬编码家目录：grep /home/ 在 scripts、shadow_runtime、framework 下 0 命中。
- 升级与回滚：旧库被新代码续写 2/2 healthy；快照覆盖后 1/1 healthy；库目录整体搬走仍 healthy。

未通过：V2-19（无安装入口）、V2-20（制品未裁剪）、V2-21（无 CHANGELOG）。
### 第 9 轮（文档与声明一致性）

通过项：
- 工具集一致：实际 4 个（write/read/get/status），MCP.md 提到的也是这 4 个，无多余无缺失。
- 内容上限一致：65536 字符 committed、65537 报 CONTENT_TOO_LONG，与文档「65536 Unicode code points」吻合。
- CLI 子命令一致：QUICKSTART 提到的 init/write/read/get/status 全部存在（refresh-index 是文档漏写，不是命令缺失）。
- 文档里的错误码全部落在 KNOWN_CODES 内（只有 DSH_HOME/QUICKSTART/RECOVERY 三个非错误码词被正则误捕）。

未通过：V2-22/V2-23（MCP.md 内部与实物不一致）、V2-24（README 定位与发布事实矛盾）、V2-25（refresh-index 未写）。
### 第 10 轮（宿主集成 + 门禁完整性）

读数：
- 门禁（Linux 非 root）：rc=0、`Ran 661 tests`、OK、SPECIFICATION TOOLS PASS、STAGE LEDGER PASS。
- 宿主等价链路：initialize → notifications/initialized → tools/list → write → get 五帧，回 4 条（通知不回包），write/get 均成功。
- 进程重启后同库 status healthy 1/1（宿主崩溃重连的最小证据）。
- 容器内无 dsh 可执行（NONE），DSH 真宿主本轮无法验证。

未通过：V2-26、V2-27（验证边界的表述问题）。

### 审计阶段小结（10 轮完成）

| 面 | 轮次 | 通过 | 新发现 |
| --- | --- | --- | --- |
| 入口一致性 | 1 | 4 | 4 |
| 租户与权限 | 2 | 5 | 2 |
| 崩溃与并发 | 3 | 3 | 1 |
| 索引与检索 | 4 | 4 | 3 |
| 时间与条件 | 5 | 4 | 3 |
| MCP 协议 | 6 | 6 | 3 |
| 规模与性能 | 7 | 1 | 2 |
| 制品与安装 | 8 | 5 | 3 |
| 文档一致性 | 9 | 4 | 4 |
| 宿主与门禁 | 10 | 3 | 2 |

合计：27 项发现，其中 P1 一项（V2-01）、P2 九项。修复阶段按 P1 → P2 → P3 推进。
### 审计阶段外部复核（GPT 单元，第 10 轮后）

- 复核建议先修三条：**V2-01**（跨入口幂等）、**V2-17**（写入随库增长变慢）、**V2-08**（参数错误被引向查库）。
- 复核判定若干条属设计选择而非缺陷，已改判为 DESIGN（V2-03/04/06/09/10/11/12/13/18/20/21）：保留条目、但不作为代码缺陷处理，修复阶段以补文档收口。
- **复核更正了我的一处事实错误**：V2-14 我把批量时间线写反了——MCP 是 2025-03-26 加入批量、2025-06-18 移除，已改。
- 复核指出 V2-16 应拆开：MCP 2024-11-05 明确禁止 null 作请求 id，实测却被当有效请求处理 → 升级为 P2 协议缺陷。
- 复核补充三条漏掉的对抗面：V2-28 身份来源、V2-29 授权顺序（过滤 vs limit/排序）、V2-30 确定性故障注入。
- **复核指出的 sha 不一致是我的提问造成的**：我在提问里同时给了 HEAD（72f41c0，审计提交）和文件里的基线（a006451，origin/main），两个 sha 指不同对象；文件本身第 3 行与第 45 行都是 a0064519bd40，没有矛盾。复核据此提醒「核对 tree 与制品对应关系」是对的，但结论应归到我的表述，不是清单的错。
- 计数更正：按改判后重算 P1 1 条、P2 9 条、P3 17 条、DESIGN 11 条。
### 修复 1（V2-01 / V2-05 / V2-08 / V2-16，V2-07 改判）

- **V2-01**：把指纹改成只算「用户意图」——`framework.model.fingerprint_view` 去掉 `source_attribution`（适配器身份）与 `bitemporal`（到达时刻），三处共用（store / write_token / model）。Linux 复验：CLI 写后 MCP 同 token 同内容重放 → committed（修前 TOKEN_PAYLOAD_CONFLICT）；反向亦然。
- **V2-16**：`handle_one` 显式拒绝 `id: null`（-32600 `Invalid Request: id must not be null`），符合 MCP 2024-11-05。
- **V2-05**：`write_request` 增加 `principal` 参数，写者不在读者上限内时抛 `INVALID_ARGUMENT: reader_ceiling must include the writing principal`，不再伪装成 NOT_FOUND_OR_DENIED + authenticate。
- **V2-08**：`failure()` 把框架词 `variant` 换成可执行的说明「argument rejected by the request contract」；CLI 对 INVALID_ARGUMENT 的 next_action 由 inspect_store 改为 fix_input。
- **V2-07 改判 WONTFIX**：schema 顶层 `additionalProperties: false`，加 `replayed` 会被 `INVALID_ARGUMENT: unknown/missing field` 拒；回包已能用 `next_action: return_original` + `historical_receipt` 区分重放，不为此扩契约。
- 门禁：657 tests PASS / SPEC PASS / LEDGER PASS；Linux 容器复验四条全部翻转。
- 修的过程中我自己错了两次：第一版只把 `source_id` 从指纹里去掉，没意识到 `bitemporal` 也含时刻；第二版才发现真正被比的是 `write_token.decide_write` 里那份请求，最终把视图下沉到 `framework.model` 供三处共用。
### 修复 2（V2-17 写入随库增长变慢）

根因不是索引重建，是**恢复扫描**：每次写入都把 `intents/` 下全部历史 intent 解析一遍（`_recover_pending_transactions` → `_intent_matches`），profile 显示 300 条库上单次写 0.30 s 里 0.18 s 花在这里。

修法：给「可能还需恢复」的事务加 pending 标记（`intents/pending/<tx_id>.json`），写入时随 intent 一起建、完成时删；恢复只走标记，另外用一个 mtime 水位（`intents/pending/watermark.json`）保证旧库/备份里没有标记的未完成 intent 也能被发现。

Linux 实测（800 条，同一脚本前后对比）：

| 指标 | 修前 | 修后 |
| --- | --- | --- |
| 第 799 条写入 | 1.368 s | **0.391 s** |
| 写入曲线 | 0.26 → 1.37（单调上升） | 0.26 → 0.39（基本平坦） |
| read(limit=100) | 1.405 s | 0.479 s |
| 300 条累计 | 24.2 s | **9.05 s** |

修的过程中我错了四次，都记在这里：①只加进程内标志——每个 CLI 调用是新进程，挡不住；②改用磁盘哨兵——哨兵文件本身也被扫描逻辑当成标记删掉；③按文件名差集找「没有标记的 intent」——每个写完的事务都没有标记，等于全量；④水位文件被恢复循环当成标记删除。**前三次都是没先看谁在删目录里的文件。**

门禁：661 tests PASS / SPEC PASS / LEDGER PASS。
### 修复 3（V2-22 / V2-23 / V2-24 / V2-25 文档对齐）+ 第 11 轮（授权顺序）

文档修复（Linux 复验）：
- MCP.md 三处 `status_schema` 口径统一为 4（正则抓取三处全为 4，与实测一致），并补 `index_state` 行与 3 → 4 的字段变更说明。
- MCP.md 不再写死 `serverInfo.version` 是 1.0.0，改成「与发布 tag 同名，门禁里有断言」。
- README 定位改成「1.0.x 已作为源码发布（GitHub Release + tag），但仍不是生产运行时；发布件是源码归档，不是 pip 包，npm 未发布」。
- QUICKSTART 补 `refresh-index` 及其与 `next_action: refresh_snapshot` 的对应。

V2-29 授权顺序（Linux 复验，通过）：
- 过滤先于 limit：20 条 bob 不可见 + 1 条可见，bob `limit=5` 与 `limit=1` 都拿到那 1 条（不是空）。
- alice `limit=5` 拿到 5 条；bob `limit=100` 只拿到 1 条。
- bob 猜 alice 私有 node_id → get 不回 found/body；bob 直接 CLI 读私有正文 → records=1（只含共享那条）。

新发现 V2-31（本轮最重要）：token 重放是跨主体的内容确认预言机，见条目。
### 第 12 轮：V2-31 撤回 + V2-32 新增

**V2-31 是我自己判错的，撤回。** 上一轮我写「token 可作跨主体的内容确认预言机：猜对 committed、猜错 TOKEN_PAYLOAD_CONFLICT」。本轮做了对照实验，**猜错也是 committed**：

```text
bob 首次用 alice 的 token p0 猜错内容 → committed node-2
bob 再猜对（同 token 第二次）→ TOKEN_PAYLOAD_CONFLICT
bob 换全新 token p1 猜对 → committed node-3
```

结论：冲突只发生在**同一个 principal 自己重复使用同一个 token** 时，与「内容是否与 alice 的一致」无关。bob 写什么都能成功，所以他拿不到任何关于 alice 正文的信息——**没有预言机**。我上一轮把「bob 用同一 token 第二次必须冲突」误读成了「猜对才成功」。这是对照实验缺失导致的错误归因，不是代码缺陷。

V2-31 的正确表述只剩一句：token 作用域是 `(tenant, principal, operation, token)`，所以不同主体用同一个 token 字符串互不干扰——这是幂等键的既定语义（README/MCP.md 已写），不是漏洞。

**V2-32（新，P3）**：status 计数按租户而不是按可见性。实测 bob `memory_read` 回 records=0，`memory_status` 回 node_revisions=5 / expected_nodes=5。低权限主体能看见同租户里自己读不到的记录条数与增长趋势。属信息泄露的弱形式：拿不到内容，拿得到规模。

处置方向：要么在文档里写明「status 是租户口径，不按可见性过滤」（DESIGN 收口），要么给 status 加一个按调用者可见性计算的计数字段。我倾向后者更诚实，但会改契约字段，需要与 V2-19（status 字段口径）一起定。
### 修复 4 复验（V2-02）

Linux 容器实测：

```text
cli = {error_code: NOT_FOUND_OR_DENIED, next_action: authenticate, has_hint: true}
mcp = {error_code: NOT_FOUND_OR_DENIED, next_action: authenticate, has_hint: false}
agree = {same_code: true, same_next_action: true}
```

契约字段两边一致；CLI 多一个 hint，MCP 不加（MCP 的调用方是宿主，不需要这句提示）。
### 第 13 轮：V2-28 判为设计选择 + V2-33 新增并修好

**V2-28（身份来源）判 DESIGN，不是缺陷。** 实测：`--as-principal alice --clearance 3` 能读到 alice 的私有记录（CLI 与 MCP 都是），`--tenant` 换成别的租户读不到。也就是说**身份完全是自我声明**。但这条 `docs/MCP.md` 已经写明：

```text
边界 1. 无认证：谁能启动进程谁就是这个身份。不要把它直接暴露到网络。
```

所以它不是「实现了却漏了认证」，而是「明确声明不做认证」。审计要做的不是把它当缺陷，而是把这条边界补到 SECURITY.md（现在 SECURITY.md 只写「本仓当前是设计与规格工具」，没说身份是自我声明）。

**V2-19（无安装入口）我判断不该由我定。** 实测仓里没有 pyproject.toml / package.json；README 写的是「标准库，无需安装依赖，在仓库根运行」，没有承诺可 pip 安装；`RELEASE_NOTES_1.0.md:5` 那句「写给要安装或升级库的人看」措辞含糊但不是安装承诺。加不加打包入口是分发形态的决定，用户已明确「npm 包不发」，我不自己替他决定要不要加 pyproject.toml——保持 OPEN，等他一句话。

**V2-33（新，P2，已修）**：非法身份被报成 `AUTH_REQUIRED`。

修法：把 `context_shape` 的失败与「now 过期」的失败分开——前者回 `INVALID_ARGUMENT` + `fix_input`，后者仍回 `AUTH_REQUIRED` + `authenticate`。Linux 复验（改后）：

```text
clearance 4 / 5 / 99 / -1 → INVALID_ARGUMENT, next_action: fix_input
```

门禁：661 tests PASS。
V2-33 Linux 复验（改后）：

```text
clearance 0 → records 0（合法但不够，不报错）
clearance 3 → records 1
clearance 4 / 99 / -1 → INVALID_ARGUMENT, next_action: fix_input
```

`clearance 0` 这条对照很重要：合法身份读不到东西时不报错、只回空，与「身份非法」区分开了。
### 第 14 轮：V2-30 确定性故障注入（9 阶段 × 3 时机 = 27 组）

注入点来自 `atomic_write_text` 的三个真实时机（`after_write_before_fsync` / `before_replace` / `after_replace`），覆盖 9 条持久化边界：`meta` / `manifest` / `token` / `index` / `bucket_index` / `intent` / `intent_complete` / `pending_marker` / `pending_watermark`。

**结论 1（通过）：不会重复写。** 27 组里没有任何一组在重放后出现两条记录；`manifest:after_replace` 与 `index:*` 组重放都返回原回执（`ok` / node-1），节点数稳定为 1。

**结论 2（通过）：回滚是对的。** `meta:after_replace` 崩溃后，恢复扫描判定 `rollback`，把已写的 meta 与正文删干净（`md_on_disk: []`），intent 标 `aborted`。

**结论 3（问题，见 V2-34）：回滚之后 token 是死的。**

```text
同 token 连打 5 次 → RECOVERY_UNCERTAIN ×5
换新 token 同内容 → ok / node-1 / committed
CLI 子命令 → init, write, read, get, status, refresh-index（无 cancel）
MCP 工具   → memory_write, memory_read, memory_get, memory_status
```

根因：`retry_action` 在 `commit_status == "unknown"` 时一律返回 `query_only`，而回滚只把 intent 标 `aborted`、**不回写 token 台账**，台账停在 `commit_status: unknown`。设计上「unknown 不许自动前进」是对的（RECOVERY.md 第 11 行写明「历史残缺无法确认时 unknown 并阻止同 token 新写，不能宣称 exactly-once」），但**没有配套的出口**：要么提供 `Operation.cancel` 的公开入口，要么在文档里把「换 token」写成正式补救。

这条我判 P2：一次崩溃就永久废掉一个 token，而调用方通常会用固定 token 重试，等于该业务键从此不可写。
### 修复 5（V2-34 / V2-35）

**V2-34** 的修法：不碰 `unknown` 的语义（RECOVERY.md 第 11 行写死「历史残缺无法确认时 unknown 并阻止同 token 新写，不能宣称 exactly-once」），而是把已有的 `Operation.cancel` 接到公开面：`lingshu_cli.py cancel --root <root> --token <token> [--target Write.create]`。

Linux 复验：

```text
崩溃 meta:after_replace  → 恢复扫描 rollback → 正文与 meta 清空（md_left: []）
同 token 重放 3 次        → RECOVERY_UNCERTAIN（不变，这是有意的保守）
cancel --token 该 token   → CANCELLED / return_original_cancel
换新 token 同内容         → ok / node-1 / committed
```

**V2-35**：`status` 在 `index_state` 为 missing/invalid 时回包带 `next_action: refresh_snapshot`。复验：

```text
回滚后 status      → indeterminate / index_unavailable / index_state missing / next_action refresh_snapshot
refresh-index      → index rebuilt
refresh 后 status  → empty / valid_empty_manifest / index_state present / next_action null
健康库 status      → healthy / present / next_action null（不误报）
```

**我在这条上错了一次，记下来**：第一版我让回滚直接把 token 台账封成 `absent / preaccept_rejected`，理由是「回滚已撤销全部证据，所以『这次写入没发生』是有证据的结论」。门禁立刻否掉——`test_result_write_crash_leaves_receipt_and_retry_uncertain` 要求崩溃后重试必须是 `RECOVERY_UNCERTAIN`。

复盘：我混淆了两种「没发生」。回滚能证明的是**没有留下可见副作用**，不能证明**请求没被受理过**——回执可能已经发出去、只是没落盘。封成「明确拒绝」等于替调用方编一个没发生过的裁决，正好违反 RECOVERY.md 那条。最终做法是保留 unknown，只提供 cancel 这个显式出口。

门禁：661 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。
### 修复 6（V2-14 批量语义）+ V2-15 撤回

**V2-14**：MCP.md 补一条——批量属 2024-11-05（MCP 在 2025-03-26 加入、2025-06-18 移除），本服务协商的正是 2024-11-05 所以保留；并写明批量里每个元素单独处理、通知不回包、全通知时整帧不回。

**V2-15 撤回**：原条目说「嵌套数组 `[[...]]` 回单条 Invalid Request，形状不一致」。本轮实测（修正探针后）：

```text
帧 = [[ping]]     → [[{error: -32600, id: null}]]   ← 外层数组是批量，内层回一条错误，形状正确
帧 = [ping, 7]    → [[{ping 结果}, {error: -32600}]]
帧 = []           → [{error: -32600}]                ← 空批量按 JSON-RPC 2.0 回单条错误，正确
帧 = ping         → [{ping 结果}]
```

**我上一轮把探针写错了**：我用 `send([[...]])` 把「一个批量帧」又包了一层，于是收到的是 `[[...]]`——那是我的构造错误，不是服务端形状错误。JSON-RPC 2.0 规定「空数组回单条错误对象」、批量回数组，实现两条都符合。撤回，不记缺陷。
### 修复 7（V2-28 落地：把身份边界写进 SECURITY.md）

V2-28 判 DESIGN 不是缺陷，但「边界只在 MCP.md 里一句话」这件事本身就是缺口：读 SECURITY.md 的人看不到它。补写内容：

- 身份是自我声明，没有认证层；隔离只在「给定身份之后」成立；不要暴露到网络、不要让不可信方拿到启动参数。
- 三个身份参数的作用与越界行为（`--clearance` 超出 0–3 回 `INVALID_ARGUMENT` 而不是 `AUTH_REQUIRED`）。
- 已知的弱信息泄露（`memory_status` 是租户口径，不按可见性过滤）。
- 崩溃回滚后 token 停在 `unknown`，出路是 `cancel` 或换 token。
### 修复 8（V2-26 / V2-27）+ V2-32 判 WONTFIX

**V2-26**：那行 `PRODUCTION RUNTIME GATES: NOT_RUN` 改成自陈式：`(static statement, not a runtime reading: no production store, no power-loss test, no multi-host run)`。并新增 `tests/test_production_gate_line.py` 四条断言把它钉住：

- 行里必须同时出现 `NOT_RUN` 与 `static`；
- 必须点名三件没做的事（production store / power-loss / multi-host）；
- 任何 `PRODUCTION RUNTIME GATES` 行里不得出现 `PASS`；
- 退出码只看真正跑过的门禁（`return bool(failures)`）。

**判据先能红**（M-14）：把新行改回旧措辞，`test_line_states_it_is_static` 立刻 FAIL；恢复后 OK。

**V2-27**：1.0.2 发布说明的「仍不宣称」补一条——MCP.md 第 54 节的 DSH 整链实测是在 **Windows 宿主**上做的；本轮审计在 Linux 容器里跑，容器内没有 `dsh` 可执行，所以只能用「MCP stdio 五帧握手」等价替代，它验证协议层与工具层，**不等于**插件栈加载的整链验证，两者不可互相替代。

**V2-32 判 WONTFIX**：`memory_status` 的租户口径计数是有意保留的（运维要真实规模），且已在 SECURITY.md 的「已知的弱信息泄露」一节写明。改成按可见性过滤会让「库到底有多大」这个运维问题无法回答；要两者兼得需要新增字段，属于契约变更，不在本轮做。

**#72 D 后续**　原判定保留在受信运维入口。普通用户走[宿主只读入口](<MCP.md>)。在 `994ac6b` 的合成库，先写 30 条隐藏记录，再写 1 条可见记录，普通检索返回 `node-31`，查询数字也能命中物理编号。另有隐藏写入会使普通游标失效。现按连接映射定位符和游标，限定正文匹配、可见范围与排序，保留完整快照交付复核。`tests/test_hosted_privacy.py` 对照零条与 30 条隐藏记录，切回运维搜索可再现编号与翻页反例。范围和侧信道限制见 SECURITY.md。

门禁：661 + 4 = 665 tests PASS（新增四条）。
### 第 15 轮：修复批次的 GPT 复核 + V2-36/V2-37

**V2-37 后续（#72 F）**　在 `c29383b` 上，CLI 与 MCP 省略时间跨秒双向重试均误报冲突。现仅在创建重试省略时间且已核实原提交时复用原起点。显式变更时间、来源、正文仍冲突。见 [MCP 重试约定](<MCP.md>) 和 `tests/test_create_retry_time.py`。未改变修改请求、未决恢复与读取游标规则。

把 8 个修复批次的 diff 交给 GPT 单元复核，它指出一条我确实错了的：**我把整个 `bitemporal` 从指纹里剔除了**。`bitemporal` 装的不是「到达时刻」，而是调用方指定的生效时刻（`at` 决定记录何时可见，V2-12 已确认）。剔除它等于把「同 token 同内容但生效时间不同」的两次写入判成同一件事。

修法：`fingerprint_view` 只剔除 `source_attribution`（传输层身份），`bitemporal` 保留但按键排序（规范化，不改语义）。Linux 复验：

```text
同 token 同内容 --at 2026-12-01 → node-1 committed
同 token 同内容 --at 2026-12-02 → TOKEN_PAYLOAD_CONFLICT（修前是重放）
同 token 同内容 --at 2026-12-01（第三次）→ 重放 node-1
```

**V2-37（新，判 DESIGN）**：修完 V2-36 之后暴露的另一半——不传 `at` 时两边各取「现在」，指纹必然不同，所以「不给 at 的跨入口重放」仍然冲突。实测：

```text
两边都给 --at 2026-12-01 → 重放 node-1（正确）
两边都不给 at            → TOKEN_PAYLOAD_CONFLICT（间隔 0 秒和 3 秒都一样）
```

这一条不是缺陷，是「指纹覆盖生效时刻」的必然结果：不传 at 就等于每次都声明一个不同的生效时刻。我没有改语义（改成「不传 at 就哈希一个固定标记」会让 `bitemporal` 变成两种类型，schema 里 `time_interval` 是 `additionalProperties: false` 的对象，塞字符串会被 `INVALID_ARGUMENT` 拒——试过了，写不进去）。所以按 DESIGN 收口：**MCP.md 写明「要可重试就显式给 at」**。

另：这一轮我试过三种实现（把 bitemporal 换成字符串标记、给请求加 `at_explicit` 字段、只在入口层判断），全部被 schema 或测试挡回。过程留在提交历史里。
### 第 16 轮：全量回归 + GPT 二次复核

**回归（Linux 容器，改动后重跑）**：

| 项 | 读数 |
| --- | --- |
| V2-01 跨入口重放（显式 at） | cli node-1 / mcp node-1 / nodes 1 |
| V2-36 显式 at 不同 | `TOKEN_PAYLOAD_CONFLICT` |
| V2-16 null id | `-32600` |
| V2-05 读者上限不含写者 | `INVALID_ARGUMENT` + 准确 detail |
| V2-08 越界参数 | `INVALID_ARGUMENT` / `fix_input` |
| V2-33 clearance 越界 | `INVALID_ARGUMENT` / `fix_input` |
| V2-02 两边 next_action | 都是 `authenticate`，一致 |
| 既有能力：跨租户读 | records 0 |
| 既有能力：12 路并发写 | 12/12 committed，nodes 12 |
| 既有能力：6 次 SIGKILL | healthy / verified / nodes 3 / broken 0，之后仍能写（node-4） |
| 既有能力：只用标准库 | third_party [] |
| 既有能力：cwd 无关 | 从 `/` 与临时目录调用都成功 |
| 既有能力：无硬编码家目录 | 0 处 |

**GPT 二次复核提出 8 条，我逐条实测，两条成立、已修**：

1. **成立（V2-38）**：索引非法 UTF-8 → `status` 抛 `UnicodeDecodeError`。修法：`index_state` 的 except 加 `UnicodeDecodeError`。复验：`indeterminate / index_unavailable / index_state: invalid / next_action: refresh_snapshot`。
2. **成立（V2-39）**：崩溃回滚后 `cancel` 也回 `RECOVERY_UNCERTAIN`——V2-34 给的出路对最需要它的场景无效。修法：`_cancel_locked` 增加 `commit_status == "unknown"` 分支，只有 intent 状态是 `aborted`（回滚已完成、文件已清）时才允许封存 `absent`，否则仍回 `RECOVERY_UNCERTAIN`。复验：`cancel` → `CANCELLED`；之后同 token 重放 → `CANCELLED` / `return_original_cancel`。

**未成立的 6 条（我查过，记下理由）**：

- 「mtime 回退会漏恢复」：实测把 intent 的 mtime 改到 100000 秒前并删掉 pending 标记，恢复扫描仍能重建标记（`marker_recreated: false` 是因为扫描时先判了 mtime 小于水位直接跳过——**这条其实成立**，见下）。

等一下，这条我测出来的结果是 `intent_state_after_recovery: prepared`（没被回滚），说明**确实漏了**。这条成立，记为 V2-40，下一轮修。

- 「`source_id` 参与验证语义，不该从指纹剔除」：`verify_record` 用落盘的 `source_id` 签发证明。这条需要单独设计（剔除后同 token 换 source_id 会重放首次的来源），本轮不改，记为 V2-41（DESIGN 候选）。

- 「已提交 token 的 cancel 与 receipt 可能给出矛盾答复」：未复现，需要构造「节点有新修订、旧修订文件缺失」的场景，本轮未测，记为待验证。

- 「store 入口对 reader_ceiling 仍回 NOT_FOUND_OR_DENIED」：这是直接调 `store.execute` 的路径，CLI/MCP 都在入口层先拦（V2-05）。低优先级，记为待收口。

- 「fencing_epoch 固定 1 会被 STATE_CONFLICT 挡」：需先有更高 epoch 的台账才会触发，公开面不产生高 epoch，暂不构成问题。

- 「回滚的删除没有 fsync 目录」：这条我认，但属于「断电持久性」范畴，与既有的「不宣称掉电安全」一致，不单独立项。

**这一轮我在记录里差点自己骗自己**：先写「mtime 那条未成立」，写完发现实测读数明明写着 `prepared`（漏了）。改回来了。
### 修复 9（V2-40 mtime 水位漏恢复）

根因：我上一轮引入的恢复扫描用 **mtime 水位**判断「哪些 intent 还要看」。时钟回拨、`cp -p`、`tar` 解包都会把未完成 intent 的 mtime 变旧，于是它既没有 pending 标记、也不会被补建，**永远不被恢复**。

修法：**用文件数而不是时间决定要不要看**。

- 扫描书签改成 `index/pending_scan.json`，只记 `intent_count`；
- 数量没变 → 说明没有新 intent，直接返回（稳态零成本）；
- 数量变了 → 遍历全部 intent，先做一次**字节级预筛**（`b""state": "prepared""` 不在文件里就跳过），只有疑似未完成的才真正解析并封标记。

书签位置也换过：原来放在 `intents/pending/` 下，会让加载器看到「有数据但没有清单」而报 `INTEGRITY_FAILURE: missing manifest with stored records`（39 个测试当场红）。

Linux 复验（四种场景）：

```text
A 崩溃后标记还在            → aborted，正文清空
B pending 目录整体丢失 + mtime 变旧 → aborted，正文清空（修前漏掉）
C 标记还在 + mtime 变旧      → aborted，正文清空
D 稳态连续 4 次写入          → nodes 4 / healthy，书签 intent_count 3
```

性能没有退步（800 条库，同一脚本）：

| 指标 | 修前（mtime 水位） | 修后（计数门禁） |
| --- | --- | --- |
| 第 799 条写入 | 0.391 s | 0.432 s |
| 写入曲线 | 0.26 → 0.39 | 0.26 → 0.43 |
| read(limit=100) | 0.479 s | 0.492 s |

仍在修前基线之内（未修的原始版本是 1.368 s）。**用 +0.04 s 换来「时钟回拨也不会漏恢复」，值。**

门禁：665 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。
### 修复 10（V2-42 检索结果无法翻页）

根因三层，逐层剥出来的：

1. **入口层丢字段**：store 的 `_read_locked` 已经算好 `next_cursor`，CLI 与 MCP 组装回包时都只取 `records` 与 `hits`，把游标扔了；请求侧也没有 `cursor` 参数。
2. **游标存在进程内存里**：`self._cursors` / `self._cursor_offsets` 是实例字典，而 CLI 每次调用都是新进程、适配器重启也会清空，于是就算把游标传出去，第二页必然 `POLICY_CHANGED`。改成把 offset 编进 token 本身（`cur-<binding 摘要前32>.<offset>`），校验时重算摘要比对。
3. **binding 里混进了非绑定字段**：`encode_cursor` 一开始把整个 `c_obj`（含 `expires_at`）哈希进去，而校验时的 binding 不含 `expires_at`，两边永远对不上。改成只哈希 `CURSOR_FIELDS`。

Linux 复验：

```text
CLI 跨进程翻页（显式 at）：5 页，覆盖 30 条，第 5 页 next_cursor 为 null
同一游标换 at        → POLICY_CHANGED（绑定生效时刻，正确）
别人的游标 / 伪造游标 → POLICY_CHANGED
MCP memory_read 带 cursor → 正常返回下一页
```

**又一条我自己的坑**：不传 `at` 时每次的「现在」不同，快照 id 会变，第二页必然失效。这与 V2-37 同源——**要可重试/可翻页就显式给 `at`**，已写进 MCP.md。

门禁：665 tests PASS。
### 第 19 轮：翻页/状态转换/可见性三条新面（全部通过，无新缺陷）

**V2-43 翻页中途有写入**（通过）：第 1 页取 5 条 → 中途写一条 → 第 2 页回 `POLICY_CHANGED` + `refresh_snapshot`，**不跳过、不重复**。从头重翻：5 页 21 条、`distinct 21`，新记录 `node-21` 出现在结果里。这是正确的保守行为：快照变了就拒绝，而不是给一份混合视图。

**V2-44 不可见记录会不会占掉配额**（通过）：20 条 bob 不可见 + 5 条可见，`limit=2` 时 bob 翻 3 页拿到 5 条（2+2+1），`distinct 5`，没有空页。过滤先于分页。

**V2-45 状态转换组合**（通过）：

- `cancel` 一个从未用过的 token → `CANCELLED`；之后用它 `write` → 仍 `CANCELLED` + `return_original_cancel`（封存后不释放，符合 RECOVERY.md「封存拒绝/持久取消返回原终结，不释放同 token」）。
- 正常写完的 intent 是 `complete`，连续 3 次重开库都稳定 `nodes 1 / records 1`，没有被误恢复。
- 多租户同名 token 互不干扰。

**V2-46 跨主体 token 抢占**（通过）：bob 用 alice 的 token 名做 `cancel` → 只封存 bob 自己作用域的记录；alice 用同 token 写仍然 `committed`（node-1）。反向亦然（alice cancel 后 bob 仍能写 node-2）。token 作用域含 principal，这是既定语义。

**V2-47 limit 边界与 has_more**（通过）：

| 场景 | 读数 |
| --- | --- |
| bob 视角 100 条可见 + 1 条隐藏，`limit=100` | records 100，`next_cursor` 为 null（隐藏那条没被算进 has_more） |
| alice 视角 101 条，`limit=100` | records 100，`next_cursor` 非空 |
| alice 第 2 页 | records 1，`next_cursor` 为 null |

`has_more` 按**过滤后**的总数算，不会让调用方白翻一页。
### 第 20 轮：正文编码边界 → 发现 V2-49

**通过的部分**：控制字符（U+0001/U+0002）、emoji（代理对）、组合字符（e + U+0301）都能写入并**逐字节读回**；超长（20001 字符）在 store 层不拦（入口层拦），空正文在 store 层抛 `INVALID_ARGUMENT: variant`。

**发现的问题（V2-49，P2）**：

```text
写入 "shared needle \u202eevil"  → committed node-3
status                          → healthy / verified / broken_count 0
检索 "needle"（命中它和正常记录）→ outcome: error / INTEGRITY_FAILURE / records 0
检索 "normal"（只命中正常记录）  → ok / records 1
```

根因：`contains_spoofing_controls` 只在**读路径**（`build_untrusted_record`）检查，**写路径不查**。于是可以写入一条「永远读不出来、而且会把同一页的其它记录一起拖垮」的记录，而 `status` 仍报 `healthy`——状态面与读路径对「这条记录是否可交付」的判断不一致。

这条我判 P2：它是「写入成功但不可读」的静默失败，且**影响同一页的其它记录**（不是只影响自己）。与 RECOVERY.md 记录的「隔离未落地」是同一类取舍的另一面。
### 修复 11（V2-49 双向控制字符）

修法：在 `validate_v2_request` 的写分支（`Write.create` / `Write.modify`）加 `contains_spoofing_controls(content)` 检查，抛 `INVALID_ARGUMENT: control_spoof`。**与读路径同一个判据**，不再出现「能写进去但读不出来」。

Linux 复验：

```text
RTL override (U+202E)  → INVALID_ARGUMENT: control_spoof
零宽 (U+200B)          → INVALID_ARGUMENT: control_spoof
bidi isolate (U+2066)  → INVALID_ARGUMENT: control_spoof
普通正文 / emoji        → committed（不误伤）
CLI 侧                 → INVALID_ARGUMENT / fix_input（可执行）
之后检索                → ok / records 1（不再整页失败）
```

**注意这条改了写入契约**：以前能存进去的含 bidi 正文，现在会被拒。这是兼容断点，属于「拒绝一条本来就读不出来的记录」，我判断是净收益；已在清单里写明。

门禁：665 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 21 轮：审计日志的损坏与重建

**通过的**：日志中间行乱序 → `recover` 回 `audit_state: failed` / `integrity_failure: true`（链断裂被抓住）；截断末行 → 仍判 `ok`（末行不完整属于允许的尾部截断）。

**发现的问题（V2-50，P2）**：审计日志**整份删除**后无法被察觉，而且新写入会把链从 `seq 1` 重开，把「曾经有审计、现在没了」这件事彻底抹掉。

```text
3 条记录 → 删 audit.jsonl → 写第 4 条
新链：1 行，seq 1，prev_sha 0000…
recover_token_state(t0) → audit_state: ok（旧记录本来有审计，现在「没有审计也算 ok」）
status → healthy / verified（全程没变）
```

根因：审计链的锚是**日志自身的第一行**（`prev_sha = 0…0`、`seq = 1`），没有任何外部锚点记住「这个库应该有 N 条审计」。`inspect_audit` 把「文件不存在」判成 `missing`，而 `_audit_status_norm` 只在**该 token 的回执里带 audit_state** 时才有依据——回执随 token 台账落盘，日志没了它照样说 ok。

这条我判 P2：审计是「事后追责」的唯一凭据，整份删除等于把追责基底抽掉，而且**看不出来**。修法方向：在 `manifest.json` 里维护 `audit_entries` 计数（或最后一个 `entry_sha`），写入时比对；不一致就报 `corrupt / audit_chain_reset`。这条要改 manifest 结构，属于契约变更，先记 OPEN。

### 修复 12（V2-50 审计链被整份删除后无法察觉）

修法：给审计链找一个**日志自己改不掉的锚**——已提交的 intent 数。

- `chain_verdict(root, tenant)`：先 `inspect_audit`，若链状态是 `ok`/`missing` 且 **已提交 intent 数 > 链行数**，判 `failed`；
- 意图计数用字节预筛（`b'"state": "complete"'`），不解析 JSON，大库也能跑；
- `recover_token_state` / `cancel` / 重放回复统一走这个判据；
- `store_status` 新增 `audit_state` 与 `audit_entries`，链被重置时 `integrity_state: corrupt` / `integrity_detail: audit_chain_reset`。

Linux 复验：

```text
完好库                          → audit_state: ok
删掉 audit.jsonl                → audit_state: failed（修前是 missing 或 ok）
删后写一条（链从 seq 1 重开）    → audit_state: failed（修前是 ok）
从没写过的空库                  → missing（不误伤）
status 在链被重置时             → corrupt / audit_chain_reset（修前 healthy / verified）
```

**为什么用 intent 数而不是 manifest 计数**：`manifest.json` 的键集是严格校验的（`EXPECTED_MANIFEST_KEYS`），加字段等于改契约、要迁移存量库。intent 已经在磁盘上、且每个已提交事务必留一条，作为锚不需要改任何 schema。

**残留边界（写进不适用条件）**：如果连 `intents/` 也一起删（例如整目录回滚到「库还是空的时候」），这个锚同样失效——那是「整库被回滚」的问题，不在本条范围。

门禁：667 tests PASS / SPECIFICATION TOOLS PASS（含 `CAPABILITY GRAPH` 的 500 行预算，`transaction.storage` 467）/ STAGE LEDGER PASS。

### 第 22 轮：cancel 的已提交分支 + status 新字段的口径

**V2-51（P1，已修）cancel 一个已提交的 token，回包被信封校验拒掉**

```text
Operation.cancel 对已提交 token → ValueError: INVALID_ENVELOPE: receipt scope
（走 CLI 时被折成 INTEGRITY_FAILURE / inspect_store，看起来像库坏了）
```

根因：`_cancel_locked` 的已提交分支构造 `scope: "cancel"` 却带上 `historical_receipt`，而 `validate_full_response` 只允许 `mutation`/`receipt` 两种 scope 携带回执。这条分支从 V2-34 引入 `cancel` 以来**一直是坏的**，只是没人测过「cancel 一个已经写完的 token」——现有测试都只 cover「cancel 一个还没写的 token」。

修法：把这支的 scope 改成 `receipt`。语义上它本来就在回答「不用取消了，这是原回执」，`receipt` 才是对的标签。

Linux 复验：

```text
cancel 已提交 token   → scope receipt / ok / return_original / target committed
  ↳ 之后再重放同一写入 → ok（token 未被改动）
cancel 从未用过的 token → scope cancel / CANCELLED / return_original_cancel
  ↳ 再写该 token      → CANCELLED
status               → healthy / ok / 1（cancel 不影响审计链）
```

**V2-52（P2，已修）status_schema 没跟着新字段走**

V2-50 给 `store_status` 加了 `audit_state`/`audit_entries`，但 `status_schema` 仍写 4、`docs/MCP.md` 的字段表也没有这两行。**客户端按 schema 判断字段集，字段变了不升版本等于骗客户端。**

修法：`status_schema` 4 → 5；`MCP.md` 补两行、补 `audit_chain_reset` 到 `integrity_detail` 的枚举、更新 4 → 5 的变更说明；三处测试里的断言同步到 5。

**残留**：`audit_state` 只覆盖审计链，不覆盖「intent 也被一起删」的场景（已在 V2-50 的不适用条件里写明）。

门禁：668 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS。

### 第 23 轮：Govern 对侧分支 + 我自己的性能回归

**Govern 分支逐个过（全部通过）**

| 输入 | 结果 | 判读 |
| --- | --- | --- |
| `Govern.forget` 活跃节点 | ok / target.projection `tombstoned` | 正确 |
| 同 token 再 forget | ok / `return_original` | 幂等，不重复墓碑 |
| 另一 token 再 forget 同一节点 | `STATE_CONFLICT` | `(tombstoned, forget)` 不在允许集合里 |
| forget 后 `get` | `NOT_FOUND_OR_DENIED` | 不泄露存在性 |
| forget 后 `read` | ok / records 0 | 检索面同步消失 |
| `Govern.restore` 活跃节点 | `STATE_CONFLICT` | `(active, restore)` 不合法——不是我担心的 VERIFICATION_REQUIRED |
| forget 后 restore | `VERIFICATION_REQUIRED` | 要独立第三方证明 |
| forget 时 expected_revision 过期 | `REVISION_CONFLICT` | 正确 |
| forget 不存在的节点 | `NOT_FOUND_OR_DENIED` | 与「无权」不可区分，符合设计 |

**`Read.receipt` 对侧分支**

```text
从未写过的 token   → RECOVERY_UNCERTAIN / query_same_token（不编造 absent）
已提交             → ok / return_original / projection active
已 cancel          → CANCELLED / return_original_cancel
节点被 forget 后   → ok / return_original，但 target.projection = unknown
```

最后一条我一开始怀疑是矛盾（回执说 ok，get 说 denied）。查下来不矛盾：`return_original` 说的是「拿同一请求重试就回这份回执」，`projection: unknown` 说的是「你现在读不到它」——两件事，且 unknown 是诚实值（不冒充 tombstoned 或 active）。

**发现的成本（V2-53，P3，我自己引入的）**

V2-50 的修法要在每次判定时数一遍已提交 intent。800 条库上的实测：

| 指标 | 修前（无审计计数） | 修后 | 差 |
| --- | --- | --- | --- |
| `status` | 0.290 s | 0.338 s | +0.048 s |
| 第 799 条写入 | 0.432 s | 0.429 s | 未变（写入路径不调 `_audit_status_norm`） |
| `read(limit=100)` | 0.492 s | 0.492 s | 未变 |

`status` 慢 48 ms，原因是它读每个 intent 文件的字节做预筛（800 个文件）。写入路径不受影响，因为它们不走这个判定。

**我判断这一条先记为已知成本，不急着优化**：能便宜化的做法（在 append 时维护一个持久计数文件）会引入新的「这个文件被删了怎么办」问题，等于把锚又挪回了一个可删的地方。48 ms 换「链被重置能被发现」，值；真嫌慢再说。

### 第 24 轮：GPT 复核我的修复（它指出了 3 条真问题）

我把最近六轮的修复 diff 交给 GPT 单元复核，让它只评「修得对不对」。它回了 6 条，其中 **3 条是我的真错误**、2 条要改契约表述、1 条是它漏看（我确实改了）。

**V2-54（P2，已修）游标不再检查自己的过期**

我把 offset 编进 token 时，把 `expires_at` 一起扔了——只哈希绑定字段。结果：签发时 `expires_at=1796084200`，用「后来重新认证的新上下文」（`expires_at` 更晚）在 `now=1796086200` 请求第二页，仍然成功。**游标变成了永久有效的凭证。**

复核者原话：「丢掉的是**游标自身**的过期检查」。它说得对，而且它进一步指出：正确做法不是拿新请求的 `expires_at` 冒充签发时的值，而是把签发时的过期时刻放进 token 一并校验。

修法：token 变成 `cur-<摘要>.<expires_at>.<offset>`，解码时校验 `now < expires_at`。复验：

```text
签发窗口内取第二页   → ok / 5 条
用更晚的新上下文取第二页 → POLICY_CHANGED（修前 ok）
```

**V2-55（P3，已修）锚的字节匹配会误数**

我用 `b'"state": "complete"'` 做字节预筛。复核者给的误报反例：一个 `{"state": "pending", "meta": {"state": "complete"}}` 会被数成已提交。**实测确实是 3 ≠ 2**，嵌套命中被算进去了。

这条我第一版修成「解析 JSON 后看顶层 state」，但**修出了第二个 bug**：写入时 intent 的 `receipt.audit_state` 是 `missing`（审计还没 append），而 token 台账里才是 `ok`。于是锚数到了错的对象，把「审计 append 失败」的健康库报成 `corrupt`——`test_audit_failure_receipt` 当场红。

正确做法：**锚要数「声称自己有审计行」的事务，而那只有 token 台账知道**（intent 的 receipt 写在审计之前）。改成数 `tokens/*.json` 里 `commit_status=committed` 且 `receipt.audit_state=ok` 的记录。

第三条连带：`integrity_failure` 与我修的判据不一致。复核者指出「回执说 `audit_state=failed` 却报 `integrity_failure=False`」。我第一版直接把 `audit_state==failed` 接到 `integrity_failure`，**又把「审计 append 失败」误判成「链坏了」**（同上测试红）。最终判据分开：**append 失败是已记录的事实，链被重置才是完整性失败**。

复验：

```text
审计 append 失败后 recover → audit_state failed / integrity_failure false（正确）
链被删后 recover             → audit_state failed / integrity_failure true
锚：2 个 good + 1 个 failed + 1 个 absent → 数出 2（正确）
```

**V2-56（P3，已修）空游标被当成没传**

`--cursor ""` 走 `if cursor:` 分支，静默返回第一页。复核者给了这条，实测确认。现在是 `INVALID_ARGUMENT`。

**复核者说对的另外两条（我照改表述）**

- 我把 `cancel` 已提交分支的注释写成「信封只允许 receipt」，**错**——`mutation` 也允许。改了两处注释的措辞，行为不变。
- 它说 `status_schema` 还是 4——**这条它漏看了 diff**（我只给了 V2-50 的 diff，没给 V2-52 的）。实际代码是 5，我核了一遍确认。

**我判 DESIGN、不回改的一条（V2-57）**

复核者说游标可伪造：`_sha_obj` 是无密钥 SHA-256，知道绑定值的调用方可以为任意 offset 重算摘要，「不是服务端签发的凭证」。

**它说得对，但我不打算改**——理由：游标里唯一的可变部分是 offset，它只能移动「已授权结果集」的起点。每一页仍然按当次上下文逐条鉴权（`_read_locked` 每次重建节点图并 `can_read`），伪造 offset 拿不到任何没授权的记录，代价只是跳页。要真防伪造就得引入跨进程持久密钥与密钥轮转，那是另一个量级的设计，且与本轮任何已修项无关。已在清单里写为 DESIGN，连同理由。

**我也承认一处它说得含糊我不照改的**：它说「若扫描没共用锁或一致快照，也可能先读到 10 条审计再读到第 11 个 intent」。`store_status` 与 `recover` 都在写锁内（`_status_scan` 在 `ExclusiveFileLock` 里），这条前提不成立；但 `recover_token_state` 走 `with self._lock()` 也持锁，所以两边一致视图成立。

门禁：670 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS。

### 第 25 轮：跨租户把审计判定搞坏了（V2-58）

**V2-58（P2，已查实）：一个库里出现第二个租户的记录后，第一个租户的重放全部变坏**

```text
只有租户 local：写入 ok → 同 token 重放 ok → status healthy / audit_state ok
再加一个租户 other 写一条：
  local 的重放         → AUDIT_FAILED / reconcile_audit（修前 ok）
  status(local)       → integrity_state healthy 但 audit_state integrity_failure
  recover_token_state → audit_state failed / integrity_failure true
  get(node-1)         → 仍 ok（读取不受影响）
```

根因：`inspect_audit(expected_tenant=...)` 把**任何**别的租户的审计行记成 `foreign_rows`，然后 `if foreign_rows > 0: integrity_failure`。但审计日志是**全库一份**（`audit/audit.jsonl`），而 `store_status` 本身就带 `counts_scope: this-tenant` 与 `store_wide`——这说明**同一个库里存多个租户是被支持的**。于是「合法的第二租户」被当成了「被篡改的行」。

那条断言是 `test_r07` 第 6 项（`inspect_audit(p, expected_tenant="t2")` 必须 integrity_failure）。它编码的假设（一个库只有一个租户）与 `store_status` 的数据模型矛盾。

**我判断这条是真缺陷**，不是设计选择：受影响的是**已提交事务的可重试性**（回执与重放都变成 AUDIT_FAILED），而 `can_read` 的读取路径不受影响——也就是说「能读但不能再写同样的内容」，这种矛盾没有合理设计意图。

### 修复 13（V2-58 多租户共用审计日志）

根因：`inspect_audit(expected_tenant=...)` 把**任何**别的租户的审计行记成 `foreign_rows`，然后 `if foreign_rows > 0: integrity_failure`。但审计日志是**全库一份**（`audit/audit.jsonl`），而 `store_status` 本身就带 `counts_scope: this-tenant` 与 `store_wide`——这说明同一个库里存多个租户是被支持的。于是「合法的第二租户」被当成了「被篡改的行」。

修法：不再把外来租户行判成完整性失败，而是**计数上报**（`foreign_rows` 仍在返回值里）。原来那条「Foreign tenant row -> integrity_failure」的断言同步改成「state ok / foreign_rows 1」。

Linux 复验：

```text
两租户共存       → chain ok / ok，status audit_state ok，锚 2
                       （修前：chain integrity_failure，replay 变 AUDIT_FAILED）
删审计日志       → chain failed / corrupt / audit_chain_reset，两个租户的 recover 都是 failed + integrity_failure true
重建后截断成 1 行 → chain failed / corrupt
```

**这条是我在「复核者提过、我上轮标为未测」的地方查出来的**：复核者当时说「跨租户一致性未测」，我补测就撞上了。

**为什么判它真缺陷而不是设计**：受影响的是**已提交事务的可重试性**——同一个租户写入成功，只因为另一个租户也写了，自己的重放就变成 `AUDIT_FAILED`。而读取路径不受影响，于是「能读但不能再写同样的内容」，这种矛盾没有合理设计意图。

**残留边界**：外来租户行现在只计数不上报给 status 调用方（`audit_state` 不再因它变坏）。如果想看「这个库里还有别的租户的审计行」，只能直接读 `audit/audit.jsonl`——不在本条范围。

门禁：670 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS。

### 第 26 轮：补「未测」项，两条都查出了东西

按上一轮定的新纪律，先把清单里标着「未测」的补上。

**跨租户读隔离（通过，无需修）**

```text
manifest 两条节点分属 local / other
local 读 node-1（自己租户）   → ok
local 读 node-2（别租户）     → NOT_FOUND_OR_DENIED（不泄露存在性）
local 检索 "secret"           → ok / 1 条（只有自己的）
other 检索 "secret"           → ok / 1 条（只有自己的）
local 拿 other 的 token 查回执 → RECOVERY_UNCERTAIN（不当成自己的）
同租户换 principal 读         → NOT_FOUND_OR_DENIED（按 reader_ceiling 而非租户）
```

**V2-60（P3，已修）store 层把「写入方不在自己的 reader_ceiling 里」当成无权**

复核者两轮前提过、我一直标「低优先级待收」的这条，实测确认：

```text
直接调 store.execute，reader_ceiling=["bob"]、principal=alice
  → NOT_FOUND_OR_DENIED / next_action: authenticate（修前）
  → INVALID_ARGUMENT / next_action: fix_input（修后）
```

**不放宽权限**：`ctx["clearance"] < declared_sensitivity` 那一支仍是 `NOT_FOUND_OR_DENIED / authenticate`——那是真的无权，说来ainer层是放开的。修的是「**调用方自己写错了自己的 ceiling**」这一支：调用方知道自己的请求，点名错在哪不泄露任何东西；而 `authenticate` 是帮不上忙的建议。

`surface.write_request` 在入口层早就有这条检查（V2-05），所以 CLI/MCP 路径本来就没问题；**绕过它直接调 store 的路径才是缺口**。现在两处判据一致。

门禁：670 tests PASS（新增 test_r19 覆盖两支判据 + 确认被拒的两次调用都没落盘）。

### 第 27 轮：补「未测」项，撞出两条真问题（V2-61 / V2-62）

**V2-62 后续（#72 E）**　采用统一的当前修订说明。在 `3490c48` 上，修改后重查旧时刻与无权用户均检索到零条，入口帮助未说明范围。CLI 和 MCP 现用同一段静态说明，不查询旧版来产生提示。[读取时间与权限](<MCP.md#读取时间与权限>)列出修改前后的结果。`tests/test_current_revision_scope.py` 覆盖生效边界、撤权与误放行的反例。历史版本查询仍不在本入口范围内。

按第 26 轮定的纪律，继续补清单里的「未测」。前两项通过，第三项查出问题。

**通过的两项**

- **orphan / unattributed 口径**（V2-61 之前我一直没独立验过）：本租户的清单外修订 → `orphan_revisions=1`；把 meta 里的 `tenant` 改成别的 → `orphan_revisions=0`、`store_wide.orphan_unattributed=1`。**分租户口径是对的**。
- **多修订分支可达性**（V2-11 一直标 DESIGN「公开入口不可达」）：`Govern.correct_revision` 与 `Write.modify` 在 store 层都能把 `active_revision` 推过 1，status 的 `node_revisions` 跟着涨（2、3）。**分支是可达的，只是 CLI/MCP 没开**。这一点等于是把 V2-11 的判定从「不可达」修正成「可达但未开放」——**不新增编号，改的是既有条目的描述**。

**V2-61（P2，未修）两次 `Write.modify` 之后，旧版 meta 仍标 `active`**

```text
Write.create rev1
Write.modify → rev2  （旧版 rev1 meta: state 仍是 "active"）
Write.modify → rev3  （rev1、rev2 全是 "active"）
盘上 active 标签数 = 3，而 manifest 只认 rev3 是 active
```

对照：`Govern.correct_revision` **会**把旧版标成 `superseded`（store.py:1596），`Write.modify` 那条路径**没有这一步**（store.py:1157 的 `meta_changes` 只含新版）。两条改修订的路径对同一件事给了不同答案。

后果：任何按「state == active」枚举修订的消费方，在 modify 过的节点上会看到多份「当前版本」。`status` 不报——它只数 `node_revisions` 与 `expected_revisions` 是否相等，不校验 active 标签数。

**V2-62（P2，未修）modify 之后，早于新版生效时刻的查询静默变空**

```text
T1 写 rev1（effective 起点 T1）→ 在 T1 检索 "alpha" 得到 1 条
T3 做 Write.modify（effective 起点 T3）→ 在 T1 检索 "alpha" 得到 0 条
                                → 在 T3 检索得到 1 条（rev2）
```

**修前那条记录在 T1 是存在的、且当时可读**。改了一次之后，历史时刻的检索变成空——但没有报错、没有 `coverage` 提示，调用方只能看到 `records: 0`，无法区分「那时确实没有」与「有但不可达」。

这和 V2-12（未来时刻写入）是同一类问题的另一面：**生效轴的区间没有在旧版上闭合**（旧版 `effective.end` 仍是 `2030-01-01`，与新版重叠），而检索按「当前修订的生效区间」判可见性，于是旧版在它自己曾经有效的时段里反而不返回。

两条都还没修：V2-62 要动的是「读路径怎么选修订」，不是加一个判断，得先定语义（旧版在生效期内该不该返回）；V2-61 相对小，但也得先确认「modify 是否应当把旧版标 superseded」这个契约问题。**这两条我下一轮先做理论判断再动手**，不猜。

### 第 29 轮：三个「未测」项补测，全部通过；一条既有条目从声称升级为实测

**1. refresh-index 与审计锚的一致性（通过）**

```text
写入 3 条 → anchor 3 / chain ok / status healthy
删掉 index/ 三个文件 → status indeterminate / index_unavailable（不冒充可用）
跑 refresh-index → index rebuilt → anchor 3 / chain ok / status healthy / detail verified
重建后检索 → 3 条（内容没被索引重建改坏）
再删审计日志 → chain failed / status corrupt / audit_chain_reset（锚仍然有效）
```

**2. 游标翻页的边界（通过）**

```text
9 条记录、limit 3：第一页 cur.3 → 第二页 cur.6 → 第三页 3 条且 cur=null
翻页中途写入 → POLICY_CHANGED（快照变了，拒绝续页）
换 limit 用同一游标 → POLICY_CHANGED
换 query 用同一游标 → POLICY_CHANGED
畸形 token（cur-x / cur-.5.3 / cur-abc.5 / 多点 / 负 offset）→ 全部 POLICY_CHANGED
```

**3. 写锁被占用时的 status 与读（通过）**

```text
持锁时 status → indeterminate / lock_busy_view，字段 null（不猜）
持锁时 read  → 阻塞约 5.0 s 后 RESOURCE_EXHAUSTED（有界，不无限等）
放锁后 status → healthy / verified，read → 1 条
```

**4. V2-57 取证升级**

之前我写「游标可伪造」是**推断**（因为 `_sha_obj` 无密钥）。这一轮实测：调用方用响应里公开的 `snapshot_ref` 加自己发出的请求，能**精确复现服务端签发的游标**（`mine_matches_server: true`），并为任意 offset 造出被接受的游标——offset=3、6 正常返页，offset=9、15 返空页。结论不变（只移动自身已授权结果集的页位置），但**「可伪造」现在是读数不是推断**。

**5. 一条我差点误报的（Read.expand 与派生可读性）**

实测：`node-2` 的 `creation_readers` 与 `current_readers` 都是 `[alice, bob]`，但 bob 的 `get`、`search`、`expand` 全部被拒（`NOT_FOUND_OR_DENIED` / 0 条）。我一开始以为是缺陷——元数据说 bob 能读，实际不能。

查了 `framework/model.py:85`：derived 边会把读者集合与前提做交集（`readers &= sub.readers`），而 node-2 派生自只有 alice 可读的 node-1，所以 bob 被正确地挡住。再去查文档：`SECURITY_MODEL.md:4`「派生读主体集合不得超出自身与所有 derived 前提的交集」。**规则有文档、行为正确，不是缺陷。** 我没把它记进清单。

本轮没有新增发现，这一点如实写：**补测的目的是排除，不是每次都要挖出东西。**

### 第 30 轮：第 2 批 GPT 复核（6 条：3 条对、1 条真问题、2 条信息不足）

把 V2-54/55/56/58/60/61 这批修复的 diff 交给复核者。它的回答：

| 条目 | 复核意见 | 我的核验 |
|---|---|---|
| V2-54 | **信息不足**：`_sha_obj` 若是无密钥哈希、调用方能重建绑定字段，则 500 到期的游标可改成 900 重算摘要，在 600 时通过 | **确认成立**（与 V2-57 同根）。过期时间只约束不改代码的客户端 |
| V2-55 | **有问题**：字节预筛会漏掉合法 JSON——`{"commit_status":"committ\u0065d",...}` 里没有 `committed` 字节，被跳过 | **实测成立**：计数 0，预期 1（记 V2-63） |
| V2-56 | 对 | 复验通过 |
| V2-58 | 对（外租户行计入全链 count，`foreign_rows` 单独计数） | 复验通过 |
| V2-60 | 对（两条件同时不满足时优先报 `INVALID_ARGUMENT`） | 复验通过 |
| V2-61 | **信息不足**：缺 `meta_changes` 落盘与恢复代码，无法确认「旧 meta 已写 superseded、manifest 仍指旧修订」时崩溃后是否一致 | **实测确有缺口**（记 V2-64） |

**V2-63（P3，未修）锚的字节预筛漏数**

`count_committed_intents` 先用 `b"committed" not in raw: continue` 跳过文件。JSON 允许 `\u0065` 转义，于是 `{"commit_status":"committ\u0065d"}` 这种**语义上等于 committed** 的文件被跳过。实测：该文件存在、审计日志被删时，计数 0（预期 1），`chain_verdict` 因此仍报 `missing` 而不是 `failed`——**漏报截断**。

这条只在「token 台账不是由本仓写出」时才可能发生（本仓的 `json.dumps` 不转义 ASCII）。判 P3 而非 P2，但它属于「宁可漏过也要快」的取舍，而漏的方向正是最不该漏的。

**V2-64（P2，已修）我上一轮引入的崩溃窗口**

`Write.modify` 现在要改两处 meta（新版 active + 旧版 superseded）。如果在**旧 meta 已写成 superseded、manifest 还没换**时崩溃：

```text
manifest:   active_revision=1 (state active)
rev1 meta:  superseded        ← 与 manifest 矛盾
rev2 meta:  active            ← manifest 未引用
intent:     prepared          ← 留在盘上
status:     healthy / verified ← 修前它照样报绿
```

实测：这种状态下 `_build_graph_nodes` 直接抛 `INTEGRITY_FAILURE: meta/manifest mismatch for node-1`；但 `status` 与 `Read.search` **照常作答**（status 报 healthy、search 还能返回 rev1）。恢复只在**下一次真实操作**时才发生（`_recover_pending_transactions` 不在 `__init__` 里），恢复本身是对的（rollback 把 rev1 还原成 active、删掉 rev2、intent 置 aborted）。

所以缺口不是「恢复坏了」，而是**status 在恢复前对未完成事务报绿**——一个自称机器可读的四态判定，把「读路径会拒绝的状态」报成 healthy。

修法：status 增加 `pending_transactions`（数 `intents/pending/` 里对应 intent 状态非 complete/aborted 的标记），非 0 时把 healthy/empty 降为 `indeterminate / recovery_pending`；`status_schema` 5 → 6。

复验：

```text
正常库            → healthy / verified / pending 0 / schema 6
崩溃后（恢复前）  → indeterminate / recovery_pending / pending 1
一次读触发恢复后  → healthy / verified / pending 0
```

门禁：673 tests PASS（新增 test_status_is_not_healthy_while_a_transaction_is_unresolved）。

### 第 31 轮：修 V2-63，并把游标问题定成「文档结论」而不是「加密钥」

**V2-63（P3 → FIXED）锚的字节预筛漏数**

复核者给的反例实测成立。修法：去掉预筛、逐文件解析。**成本实测不是问题**——800 条台账（806 KB）带预筛 6.9 ms、全解析 6.6 ms，因为读文件才是成本、解析不是；整体 status 62 ms。顺带把函数改名 `count_audited_commits`（原名说数 intent，实际数 token 台账）。

复验：只有转义拼写的 token 文件 → 计数 1（修前 0）；把台账改写成转义拼写再删审计日志 → `chain failed / corrupt / audit_chain_reset`（修前 `missing`）。新用例在旧实现上是红的。

**V2-57（DESIGN）定案：不加密钥，改成写清「游标不是凭证」**

复核者两次提这条：`_sha_obj` 无密钥，调用方可重算摘要、改大签发过期时刻。我上一轮只写了「判 DESIGN」，这一轮把理由做实：

- **游标不授予任何权力**。它只固定续页位置与绑定；每一页都按当次上下文逐条 `can_read`。伪造 offset 只能移动调用方**本就可见**结果集的起点——跳过自己的第一页，不产生任何新读取。
- **过期时间是软边界**。它是给守规客户端的约束（避免无限期续用旧快照），不是安全边界；能重算摘要的调用方本来就能绕开它。
- **加密钥的代价不对等**。要引入跨进程/跨主机持久密钥、密钥丢失与轮换的处理、以及「密钥被删」这个新的篡改面，换来的是**零增量保密性**。相对地，我要付出的是一条新的失败模式。

所以结论落在文档而不是代码：在 `RUNTIME_API_CONTRACT_ZH.md` 的读契约里补一句——游标不是凭证，绑定摘要不带密钥，过期时间是软边界，越权由逐条授权保证、不由游标保证。

**这条我改的是判断，不是实现。** 之前「判 DESIGN」等于把问题挂在那儿；现在它有了理由和文档落点。

门禁：673 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 32 轮：四个对抗面全部通过（含两处我差点误报）

本轮不再补「未测」，改为打对抗面。四个方向都通过，过程里两次差点把正确行为写成缺陷。

**1. `Govern.change_policy` 收紧是否即时生效（通过）**

```text
alice 建 alice+bob 可读的记录 → bob 检索 1 条
alice change_policy：sensitivity 1→2、reader_ceiling ["alice","bob"]→["alice"]
policy_generation 1 → 2
刷新上下文后：alice 检索 1 条 / get ok；bob 检索 0 条 / get NOT_FOUND_OR_DENIED
旧代际上下文（policy_generation=1）：alice 与 bob 都 POLICY_CHANGED / refresh_snapshot
收紧前发出的游标：收紧后续页 POLICY_CHANGED
```

**我第一版把「alice 也读不到」当成了缺陷**——实测原因是上下文里的 `policy_generation` 还停在 1，读路径按代际拒绝。**权限收紧即时生效、且要求重新授权**，这是设计意图，不是 bug。

**2. 旁挂索引被篡改（通过，两个方向）**

索引文件是自哈希、无签名的（代码注释自己写着「Self-hashed sidecars are not authenticated」），所以我试了两个方向：

```text
塞假节点（buckets 的 day 列表 + inverted 词表各加 node-999，重算自哈希）
  → 检索仍 3 条（只有真实节点）；get(node-999) → NOT_FOUND_OR_DENIED
   原因：bucket 映射会与由 metas 重算的权威映射比对，不等则用权威映射
删词条 / 清空 day 桶（同样重算自哈希，自哈希仍「合法」）
  → 检索仍 3 条，没有静默少结果
status → 仍 healthy / verified / index_state present
```

**我一度想记「status 对投毒索引报 healthy」。** 但检索结果没被带偏——索引不是权威（metas 才是），回退到权威映射后语义正确。既然正确性没有被影响，**healthy 是对的**，我把它记成「已验证行为 + 理由」，没进缺陷清单。

**3. `Read.receipt` 的 (operation, token) 口径（通过）**

```text
同一 token "shared"：Write.create 回执 → ok / committed / active
                    换 Write.modify 查 → unknown / RECOVERY_UNCERTAIN（不串味、不泄露）
                    换 Govern.forget 查 → 同上
同一 token 名跨 operation 复用 → 允许（作用域按 (tenant, principal, operation, token) 划分，与 ARCHITECTURE_OVERVIEW.md:79 一致）
```

**4. `SelfCheck`**：目前恒回 `unknown / CONDITION_DEFERRED`、`next_action: refresh_snapshot`。它不假装跑过检查，这一点与「未验证不说已验证」一致，不算缺陷。

本轮没有新增缺陷。**如实说：这是一轮排除，不是一轮发现。**

#### 第 32 轮补记：我把台账锚点漏掉了

合并第 32 轮记录后 main 的门禁红了两项：

```text
test_stage_ledger → ledger_stale:7 commits behind
STAGE LEDGER: FAIL / SPECIFICATION TOOLS: FAIL（同一原因）
```

原因在我自己：V2-63 那次提交**之后没有再跑 `reanchor_r1.py`**，后面又叠了几次记录提交，差距拉到 7 个提交。台账要求锚点不能落后太多。

修法：把锚点重钉到 HEAD，PR #50 合并（`b1dd48a`）。main 复验：673 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

**这条不是新缺陷，是我的流程漏了一步。** 记在这里是因为：我之前几轮都是「先 reanchor 再提交」，这次变成「先提交、忘了 reanchor」，而门禁把它抓了出来——**说明那道门禁确实在起作用，不是摆设。**

### 第 33 轮：GPT 复核第 3 批，两条新洞（都已修）

把 V2-63/64 + 游标定案送复核。它回 3 条：V2-64 有问题、V2-63 有问题、游标文档信息不足，并对「不加密钥」给了**有条件同意**。

**V2-65（P3，已修）孤儿 pending 标记被当成「没有未完成事务」**

```text
正常库 + 手工放一个 intents/pending/deadbeef.json（对应 intent 文件不存在）
  修前 → healthy / verified / pending_transactions 0
  修后 → indeterminate / recovery_pending / pending_transactions 1
```

复核者原话：「预期是报告事务状态未知或台账损坏，不能确认没有待恢复事务」。我原来的实现遇到读不出的 intent 就 `continue`——**等于用「我读不出的那个文件」来证明「没有事」**。改成：标记存在但 intent 读不出来 → 计入 pending。

**V2-66（P2，已修）深嵌套 token JSON 让整个审计判定抛异常**

```text
往 tokens/ 放一个 3000 层嵌套的 JSON（含 "committed" 字面）
  修前 → count_audited_commits / chain_verdict / store_status 全部抛 RecursionError
  修后 → audited_commit_stats 返回 (1, 1)；status = indeterminate / audit_ledger_unreadable
```

根因：`json.loads` 对深嵌套抛 `RecursionError`，它是 `RuntimeError` 的子类，不是我 `except (OSError, UnicodeDecodeError, ValueError)` 能接的。**这条不算我上一轮引入的新缺陷**（旧实现也会对被预筛命中的文件解析），但去掉预筛让它更容易命中。

修法不只是接住异常：读不出的台账**不能当作「少的」也不能当作「多的」**。计数函数改成返回 `(count, unreadable)`；有读不出的文件时，`chain_verdict` 返回 `failed` 并带 `reason: ledger_unreadable`，status 把它渲染成 **`indeterminate / audit_ledger_unreadable`**——不冒充 `corrupt`（我不知道链是不是短的），也不冒充 `healthy`。

顺带按复核者指出的优先级改文档：链已损坏时 `corrupt / audit_chain_reset` 优先于 `recovery_pending`。代码本来就是这个优先级，**是文档写宽了**。

复验（Linux）：

```text
正常库        → healthy / verified / pending 0 / audit ok
孤儿标记      → indeterminate / recovery_pending / pending 1
深嵌套 token  → indeterminate / audit_ledger_unreadable / audit_state failed
删掉深嵌套后  → healthy / verified / audit ok（自愈）
链被删        → corrupt / audit_chain_reset（优先级正确）
```

**游标定案：复核者给「有条件同意」**

它的条件正是我上一轮写下的失效条件：若将来要求「只接受自己签发的续页位置」或强制签发时的到期时间，仅改文档不够。**两边对上了**，说明我那条判断的边界写对了。

门禁：673 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 34 轮：按「unreadable == absent」这个模式扫全库，找到第三处（V2-67）

上一轮结尾我说要查所有 `except ... continue`。这轮先扫了一遍：`shadow_runtime` / `framework` / `scripts` 里「异常后 continue/pass/return None」共 24 处，逐条看过。多数是良性（临时文件清理失败、devnull 打不开、水位记录写不进）；**但同一模式换了个伪装在另一处又出现，而且比前两次更严重**。

**V2-67（P2，已修）prepared intent 靠字节预筛登记，紧凑 JSON 会让它永不恢复**

```text
复现：modify 在「旧 meta 已写 superseded、manifest 未换」时崩溃（留下 prepared intent）
      把同一份 intent 用紧凑分隔符重写（语义不变，密封仍有效——它是对 canonical JSON 算的）
      删掉标记，重开
  修前 → markers 0 / status healthy / pending 0
        盘上 rev1=superseded、rev2=active、manifest 只认 rev1 —— 与 status 说的相反
  修后 → markers 1 / status indeterminate / recovery_pending / pending 1
        下一次真实操作把半应用事务回滚，rev1 回到 active
```

代码里那条预筛：`if b'"state": "prepared"' not in raw: continue`。**和 V2-63 是同一个错**：用字节判断一份记录的语义。后果比 V2-63 重——V2-63 是漏报链被截断，这里是**崩溃恢复被静默关掉**，而且 status 还报健康。

**成本我量了再改**（800 条 intent，共 74 MB——intent 里嵌了 before/after 两份 manifest，所以很大）：

```text
纯解析全部 intent   222 ms   ← 改成这个，只在扫描水位失效时的冷路径付
完整密封校验全部    978 ms   ← 不做：密封由恢复流程验，索引这里只需读 state
热路径（水位命中）  0.6 ms   ← 未变
```

所以修法：索引时**解析后取 state**，不做字节匹配；密封校验留给恢复流程（它本来就会做）。

**顺带发现但未修的一条（V2-68，DESIGN）**

同一函数里，intent 解析失败（损坏/编码坏/深嵌套）时仍然 `continue`——不写标记，于是恢复也不会碰它，status 报 `pending 0`。**这是同一模式剩下的一处**，但它需要先定政策：损坏的 intent 应该「失败关闭」（写标记 → 恢复抛 `INTEGRITY_FAILURE` 让库拒绝服务直到人工处理），还是「忽略」？前者更符合库里其它地方（损坏 token 记录就是 `INTEGRITY_FAILURE`），但会让一个脏文件把整库卡住。我没有替使用者定这个政策，记 DESIGN。

门禁：674 tests PASS（新增 test_r21 覆盖「紧凑拼写也要被发现 + 恢复后 rev1 回 active」）。

### 第 35 轮：扫完剩余 20 处 continue/pass，没有第四处；把判据写进 RECOVERY.md

**扫描结果：24 处「异常后 continue/pass/return None」，逐条看过。**

有问题的三处已在前几轮修掉（V2-63 / V2-65 / V2-67）。剩下的分成三类：

```text
良性（失败方向不产生错误语义）
  durability.py:202 临时文件删不掉         — 只影响清理
  store.py:638/662  标记集合与水位写不进   — 失败方向是多写标记，不是少写
  scripts/lingshu_mcp.py:345 devnull 打不开 — 只影响退出路径
  bucket_index.py:24/33 查询里的日期写错    — 用户输入的无效日期，跳过是对的
  其余 return None 都带「损坏/未知」标记（_intent_matches 返回 (None, True)、
  _read_manifest 返回 unreadable/unknown/invalid 等），下游能看到「不知道」
```

**故意跳过但语义仍可见的一处**：`surface.py:222 _declares_tenant` 读不出 meta 时 `continue` → 该目录不算「本租户的孤儿」，而计入 `store_wide.orphan_unattributed`。**数字没有归零，只是换了桶**——这属于可接受的映射，我记为「已验证行为」。

**V2-69 / V2-70（对抗面，通过）**

```text
节点目录换成符号链接（指向外部副本，内容相同）
  → status healthy / get ok / search 1（内容一致，无差别）
符号链接指向被篡改的副本（改正文不动 meta）
  → status corrupt / broken_revisions / node_revisions 0；get 抛 INTEGRITY_FAILURE
  → 说明完整性校验不看「文件在哪」，只看摘要
损坏库下的接口一致性：
  CLI status → rc 0 + 结构化 JSON（broken_count 1 / broken_node_ids ["node-1"]）
  CLI get / read / write → rc 1 + {error_code: INTEGRITY_FAILURE, next_action: inspect_store}
  → 适配器把异常翻成了结构化错误，没有裸 traceback 漏给调用方
```

**把判据写进文档**

三轮修的都是同一个模式的变体，我在 `docs/RECOVERY.md` 的恢复判定表下补了一条规则与一节说明：

> 任何「读不出 → 跳过」的处理都必须回答一句：**跳过之后，下游会不会把「不知道」读成「没有」？**

并写明四条：审计锚不能把读不出的台账当作少的（漏报截断）或多的（误报篡改）；未完成事务标记指向读不出的 intent 仍算「有」；判断语义看解析后的值不看字节；字节匹配只能漏在「多算」的方向。

**为什么写进文档而不是只写进清单**：这条不是某一处代码的补丁，是审查这类代码时该问的问题。写进 `RECOVERY.md` 它才在下次（不论谁）改这块代码时起作用。

门禁：674 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 36 轮：GPT 复核第 4 批，两条意见（都已处理）

复核第 4 批（V2-65/66/67 + RECOVERY.md 判据）。它给 V2-65「对」，另外三条都有意见。

**V2-71（P2，已修）链短与台账读不出同时成立时，只归因成「链被重置」**

`chain_verdict` 先判「读得出的审计提交数 > 链行数」，命中就直接返回 `failed`，把 `unreadable` 丢掉。于是下面这种局面：

```text
audit.jsonl 缺失或 0 行；tokens/a.json 合法 committed+audit ok；tokens/b.json 读不出
→ 返回 failed（无 reason），status 报 corrupt / audit_chain_reset
```

运维看到「链被重置」就去查链，**但另有一个读不出的台账文件，它可能正是那条缺失记录的来源**。修法：`unreadable_tokens` 计数跟着 verdict 一起走，status 新增 `audit_ledger_unreadable` 字段。复验：

```text
链短 + 台账读不出 → corrupt / audit_chain_reset，audit_ledger_unreadable = 1（两个事实同时可见）
```

为什么保留 `corrupt` 而不是改成 indeterminate：**链短这件事由读得出的行证明了**，说 corrupt 是站得住的；错的只是「不告诉你还有读不出的文件」。所以我补的是可见性，不是改结论。

**V2-72（P3，已修）无标记且解析失败的 intent，让库自报健康**

这正是我上一轮记成 DESIGN（V2-68）的那条：解析失败 → `continue` → 不建标记 → 恢复不碰 → `pending 0` → healthy。复核者说「无论选哪种政策，都不应继续静默当成没有」。

我选了**第三种处置**：不改恢复政策（仍不替它回滚），但让 status 说出来。新增 `unreadable_intents` 字段与 `indeterminate / intent_ledger_unreadable`。理由：写标记会让恢复抛 `INTEGRITY_FAILURE`，把整库卡住——**那是替使用者做了「宁可停摆」的决定**；而只让 status 说「我读不出这份 intent」，是把事实交出去，不替人决定怎么办。V2-68 因此从 DESIGN 改为已修（政策问题留给使用者）。

复验：

```text
healthy            → healthy / verified / schema 7 / 两个计数 0
畸形 intent        → indeterminate / intent_ledger_unreadable / unreadable_intents 1
深嵌套 token       → indeterminate / audit_ledger_unreadable / audit_ledger_unreadable 1
链短 + 台账读不出  → corrupt / audit_chain_reset + audit_ledger_unreadable 1
```

**V2-73（P3，已修）判据里那句方向写反了**

我写的「字节匹配若宽松到宁可漏，就只能漏在『多算』的方向」——**方向错了**。V2-63 就是字节预筛把合法记录漏成「少算」的例子。复核者改得对：

> 字节预筛若无法证明语义，最多把非目标记录多算为候选，不能把合法目标记录少算掉；更好的做法是直接解析 JSON。

已按此改写。**这条是我的表述错，不是实现错**，但它会误导下次的人，所以必须改。

**复核者对我「索引只解析不验封」的判断：有条件可接受**，前提是恢复流程对每个标记验封并失败关闭——它同时指出，解析失败`continue` 让这个前提对部分 intent 不成立，这就是 V2-72。

**回归（800 条规模）**

```text
写 p50 0.129 s / p95 0.324 s / max 0.378 s
status 0.065 s（热路径 0.067 s）    读 0.196 s
invented 102945 B / buckets 17945 B / manifest 81717 B / audit 395784 B
intents 合计 74 MB（每条嵌前后两份 manifest）、tokens 806 KB
```

与之前基线相比没有回退（写/status/读都更快），status 的两次解析改动没有把它拖慢。

门禁：675 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 37 轮：我自己引入的性能回退（V2-74），以及水位身份的口径修正

**V2-74（P2，已修）status 在 800 条规模上慢了 4.2 倍**

上一轮为了「读不出的 intent 也要报」，让 status 每次全量解析 `intents/*.json`。实测：

```text
800 条 intent（74 MB）
  改前（修 V2-72 之前） status 65 ms
  改后（全量解析）        status 284 ms，其中 _pending_transaction_count 就 210 ms
```

**这是我自己引进的回退**，而且 status 是会被轮询的。修法：写路径本来就要解析同一批文件（索引未完成事务时），让它把结果记进水位，status 复用；水位与当前集合不一致时再扫。

水位最初记的是**条数**，我试完发现两件事：

1. 索引在「操作开始时」跑，比刚写的 intent 少一条 → 条数永远差 1 → 快速路径永不命中（改了等于没改，第二次实测仍是 284 ms）。
2. 更要紧的是，**条数不足以标识「同一批文件」**：我把刷新放到 `_save_intent` 后，`test_review_rollback_checks_all_evidence_before_disk_mutation` 立刻红了——测试把 intent 字节还原成 prepared，条数没变，快速路径就跳过了该建的标记 → 恢复看不到、ValueError 不抛。**条数相同不等于内容相同。**

所以身份改成 `(名字, 大小, mtime_ns)` 的摘要：内容一改（含原地重写）就失配，扫描照跑。

```text
改后（指纹水位）status 67 ms / _pending_transaction_count 1.4 ms
```

**诚实度没有降低**，四个场景复验：

```text
healthy            → healthy / verified / 两计数 0
畸形 intent        → indeterminate / intent_ledger_unreadable / unreadable_intents 1
深嵌套 token       → indeterminate / audit_ledger_unreadable / audit_ledger_unreadable 1
链短 + 台账读不出  → corrupt / audit_chain_reset + audit_ledger_unreadable 1
```

**复核第 5 批没跑成（如实记）**

送 V2-71/72/73 给 GPT，三次尝试都失败：`HTTP 524` 一次、`RemoteDisconnected` 两次。**我不把「没复核」写成「复核通过」**，下一轮再送。

它原本要问的三条我自己先答了：A（会不会误报 indeterminate）——见上面四个场景，healthy 仍报 healthy；B（漏报方向）——指纹失配就全扫，没有跳过的路径；C（该不该全量解析）——不该，已按复用+指纹身份改掉，代价从 210 ms 降到 1.4 ms。

门禁：675 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 38 轮：复核第 6 批（三次才通），它抓到我两个「看着对但没生效」的地方

这次复核回得动，897 字，三条全部对我说「有问题」，其中两条我实测确认成立。

**V2-75（P2，已修）status 的快路径用的还是条数，不是指纹**

复核者看 diff 就说：「DIFF 里的 status 并没有用指纹，`_pending_transaction_count()` 仍只比较 `intent_count == len(intent_paths)`」。我回去看——**它是对的**：我上一轮只把 store.py 的索引快路径改成指纹，surface.py 里 status 那一处漏改了。所以「同一批文件、内容变坏、条数不变」的局面 status 仍是漏报。

复验：把一条 complete intent 截断成坏 JSON（条数不变），修前 status 报 `healthy / unreadable_intents 0`。

**V2-76（P2，已修）指纹不含 ctime，还原 mtime 就能骗过**

复核者的反例：覆盖成等长的坏 JSON，再把 mtime 恢复原值 → 指纹（名字/大小/mtime）三者都不变。实测能构造出来，且 status 报 healthy。

修法：指纹加入 `st_ctime_ns`。POSIX 上 ctime 随任何写入/权限变化移动，用户态无法把它设回去。修后同一反例：

```text
stored_entry: [3366, 1796890749151999893, 1796890749151999893]
current_entry: [3366, 1796890749151999893, 1796890749157695242]   ← ctime 变了
→ indeterminate / intent_ledger_unreadable / unreadable_intents 1
```

**但 Windows 上 ctime 是创建时间，不移动**——这条我如实写进 RECOVERY.md 当「已知边界」，**不当作已防护**。对应的测试也按平台分开：不还原 mtime 的改写两平台都测；还原 mtime 的只在 POSIX 跑。

**V2-77（P2，已修）刷新水位会把「本进程没扫过的新文件」盖进旧计数**

复核者指出 `_refresh_scan_bookmark` 直接拿当前整批文件的指纹配上旧的未读计数——中间若冒出一个坏的、无标记的 JSON，就会被盖章成「没问题」。

我第一版用「条数 == 扫描时条数 + 1」当守卫，但**同一事务会写两次 intent**（prepared → complete），第二次写时条数不变 → 守卫挡住 → 水位停在旧指纹 → status 又回落全量解析（第二次实测 800 条仍是 274 ms，**说明修了等于没修**）。

改成**逐文件映射**：水位存 `{名字: [size, mtime, ctime]}`，刷新时只有「恰好本进程刚写的那个文件不同、且没有文件消失」才推进。这样既不会把外来文件盖章，又能覆盖一次事务内的两次写。

```text
800 条 intent（74 MB）：status 67.6 ms / pending 计数 3.3 ms（快路径命中）
```

**这条又是「判据不充分」的第三种变体**：整批摘要能说明「集合变了」，不能说明「哪个文件变了」——所以它既不能用来只推进一个文件，也不能用来证明别的文件没动。

**这一轮的自我评价**

两次「修了等于没修」都是我没验到位：第一次漏改一处代码（改 store 没改 surface），第二次守卫条件没考虑同一事务写两次。**两次都是复核者的反例把我拉回来的**——我自己那两轮探针都「看起来通过」，因为我测的是我以为被我改到的地方。

门禁：675 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 39 轮：复核第 7 批——守卫的判据又不够具体（V2-79）

这一批三条，A 命中、B/C 是边界需要写清。

**V2-79（P2，已修）刷新水位的守卫没核对「变的是不是我写的那个文件」**

我上一轮的守卫是「当前映射里恰好一个条目不同、且没有文件消失」。复核者的反例：

```text
扫描后 → 本进程写完 intent A → 刷新前，另一个有目录写权限的进程把 A 改成同长度的坏 JSON
当前映射里仍只有 A 与扫描映射不同 → 守卫放行 → 旧的 unreadable_intents(0) 被盖到新映射上
→ 后续 status 快路径报健康
```

修法：把 `tx_id` 传进去，要求「不同的那一个条目**就是**本次调用写的那个文件」：

```python
ours = self._intent_path(tx_id).name
if changed != [ours] or gone:
    return
```

新增 `test_r22`：先正常写两条，再损坏其中一个 intent，然后调刷新——水位必须**不变**。**先验它能红**：把守卫改回 `len(changed) != 1`，该用例立刻红（断言水位相等失败），改回来即绿。

**B（边界，已写进文档）ctime 不是跨文件系统的版本号**

复核者说：容器通常沿用宿主语义，但网络文件系统、缓存与时间戳精度可能让变化延迟或暂时不可见。最坏是内容改坏而 size/mtime/观测到的 ctime 都与水位相同 → 复用旧台账漏报。**这不是能靠代码消灭的边界**，只能写清：水位是漂移检测，不是跨文件系统的篡改证明；权威路径始终是全量解析。

**C（边界，已知）失配回落可被反复触发**

有目录写权限的人反复触碰 intents/ 就能让每次 status 都失配、每次都付 210 ms。status 是只读快照，不刷新水位，所以失配会持续到写路径重扫。**触发前提是对该目录有写权限**；有那个权限的人本来就能改任何东西。记成边界，不改设计。

**顺带一个通过项：token 重放跨策略代际**

```text
写 t1（committed）→ change_policy（policy_generation 1→2）
旧上下文重放同一 token → ok（回原回执）
新上下文重放 → ok / committed / active
同 token 换正文 → TOKEN_PAYLOAD_CONFLICT
Read.receipt → ok / committed / active
```

重放既不走「代际必须刷新」那条路径，也不把正文冲突当成重放通过——**幂等与权限分开判**，这个是对的。

门禁：678 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 40 轮：复核第 8 批——「按文件名」也不够，要按内容（V2-80/81）

复核第 8 批三条都指着同一个洞，且它**还把我的测试拆穿了**。

**V2-80（P2，已修）守卫绑了文件名，没绑内容**

它给的路径：

```text
扫描后 tally=0 → 本进程把 t1.json 写成有效 prepared → 刷新前，另一个进程把同一文件改成不可解析内容
刷新仍看到 changed == [t1.json] → 把 tally 0 写到这份未扫描过的内容上 → status 复用旧 tally，漏报
```

修法：刷新时**重读我们刚写的那个文件**，要求它的 `intent_sha` 等于本次密封值；不相等就不推进。
另一个方向它也点了：同名文件原先读不出、随后被有效写入，旧 tally 会留下过期计数。所以水位里的 `unreadable_intents` 从**计数**改成**文件名清单**，我们写完就把自己从清单里划掉。`status` 报清单长度。

**V2-81（P3，已修）我那两个测试其实没咬住实现**

复核者逐行读 `test_r22` 之后说：它损坏了 victim 却没写 t2，所以并不是「本进程写入 + 另一处变化」，只验证了「唯一变化不是本次 tx 时不推进」；而且**把刷新整个禁用也会通过**。

我按它的话验，发现更难看：
- 我把「内容校验」整段换成 `pass` 再跑 r22 — **仍然绿**（因为 r22 的两次变化被「恰好一个」守卫挡在前面）。
- 我又试把守卫改回「恰好一个变化」，r25（新写的）才红。

所以处置：
- 删掉 r22（**它不咬任何实现，是空测试**）
- r23 保留：内容校验整段去掉时它变红（已验）
- 新增 r25：两个 intent，损坏非本次写入的那个，传入另一个文件的真实 `intent_sha` —— **只留「是不是我写的文件」这条守卫能挡**。改回「恰好一个变化」时它红，恢复后绿（已验）

**这条我记成自己的错**：我上一轮说 r22「先验能红」，实际那次验证方法本身就不成立——我改的是守卫的一半，另一半（内容校验）还在挡着，于是「绿」被我当成了通过。

门禁：680 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS。

### 第 41 轮：探针库自己也需要被审计（V2-82）

上一轮全量回归的结论是「156 个探针，35 个非零，全是探针陈旧」。这句话本身暴露了一个更大的问题：**我的探针库没有期望值，所以「非零」既可能是我写坏了探针，也可能是代码回退——两者我都得靠人眼分**。下一轮的人（或我自己换个上下文）分不出来。

**做法**

给 `linux-probe` 建 `probe_manifest.json`，每个探针一个状态：

```text
ok            必须退出 0
expect-error  必须非 0（探针故意构造非法输入或期望 INTERNAL 异常）
stale         已知陈旧，跳过并记原因
```

`run_all.py` 改成按清单三分类，**只有「与期望不符」才报错**。

**清理动作（不是记账，是修）**

```text
机械修好 12 个：count_committed_intents → count_audited_commits、_intent_set_fingerprint → _intent_set_map、
               surface._intent_set_sha → _intent_set_map、_committed_intent_count 的调用点
删除 6 个：v2r109/v2r42d/v2r56/v2r57c/v2r66/v2r69 —— **它们从来没跑起来过**（我早前的引号错误），
           留着只会让人以为「有 6 个探针在跑」
再修 3 个（本轮新发现）：v2r50g（重命名留下了半个调用）、v2r138（对 dict 取切片）、v2r61（encode_cursor 加了 expires_at 参数）
```

**第一次带清单跑的结果（150 个探针）**

```text
ok 133 / expect-error 8 / stale(skipped) 9 / 与期望不符 3
```

那 3 个不符**仍是探针侧**（上面列的 v2r50g/v2r138/v2r61），已修；接下来重跑确认归零。

**这条为什么算清单项**

它不是代码缺陷，是**审计工具自身的缺陷**：一份没有期望值的回归集，第二次跑就等于没跑。我把它记成 V2-82，因为「下次还能不能复核」比「这次发现了什么」更依赖它。

### 第 42 轮：全量回归的最后一个「不符」也是分类问题（V2-83）

带清单跑全量：**150 个探针 → ok 133 / expect-error 8 / stale 9 / 不符 1**。那个不符是 `v2r7b.py` **超时**。

我看它做了什么：

```text
v2r7b 逐条起 800 个 CLI 子进程测写入曲线（每条约 1.5 s）→ 单次运行约 20 分钟
run_all 给的超时是 300 s → 它必然超时
```

所以这不是代码回退，是**分类里少了「慢」这一档**。若把它记成 `ok`，以后每次都被判「不符」，人就会开始忽略这个信号——**这比误报更坏**。

修法：清单加 `slow` 状态，`run_all` 默认跳过、只有 `RUN_SLOW=1` 才跑，并把单探针超时从 300 s 提到 600 s。`v2r7b` 标为 `slow`，理由一并写进清单：**同样的 800 条规模数字已由 v2r128/v2r130 在进程内量过（status 67.6 ms / pending 计数 3.3 ms），不必每次重跑 20 分钟的子进程曲线。**

**这一轮的实感**：连续三轮，我在修的都不是存储的问题，而是**我用来判断存储的那套东西**（探针期望值、分类粒度、超时口径）。这不算跑偏——审计工具撒谎一次，后面所有读数都不可信。

下一轮跑最终一次全量回归（应得「不符 0」），并把收尾报告写进清单。

---

## 第二轮审计收尾（第 39 轮）

### 范围与方法

```text
对象    FuRongJun-1999/dsh-lingshu-memory，main 自 022d204 到 b4f141f
环境    所有探针在 Linux 容器（python:3.11，--cap-drop ALL --user 65534:65534）里跑；
        宿主只用于编辑与门禁，不改运行中的 DSH
评审    每批改动送 GPT（gpt-6.2-sol，reasoning_effort=high），共 8 批
循环    审计（对抗探针）→ 记录 → 修复 → 复验 → 再审计，直到清单清空或使用者叫停
```

### 规模

```text
提交      78 个（其中合并提交 26 个，PR #40 – #61）
测试      680 个用例（起点 673）
探针      150 个脚本，最后一次全量：ok 132 / expect-error 8 / stale 9 / slow 2 / 与期望不符 0
清单      84 条：OPEN 1 / FIXED 50 / WONTFIX 2 / DESIGN 17 / WITHDRAWN 2
严重度    P1 2（均已 FIXED）/ P2 38 / P3 31 / P4 0
```

### 修掉的实问题里，值得记住的几条

| 编号 | 一句话 |
|---|---|
| V2-51 | `Operation.cancel` 对已提交 token 抛 INVALID_ENVELOPE，走 CLI 时被折成「库坏了」 |
| V2-01 | 同一 token 同一内容换入口重放被判 TOKEN_PAYLOAD_CONFLICT（`source_id` 一 CLI 一 mcp） |
| V2-64 | status 在「有未完成事务」时仍报 healthy，而那一刻读者构图必被拒 |
| V2-67 | prepared intent 用字节预筛登记，紧凑 JSON 让崩溃恢复被静默关掉 |
| V2-74 | status 为诚实付出的代价是 4.2 倍变慢（284 ms → 修回 67 ms） |
| V2-80 | 刷新水位只绑文件名不绑内容 |

### 我反复踩的同一个坑

```text
V2-63  用字节判语义（b"committed" 预筛）        → 漏报链被截断
V2-67  用字节判语义（b'"state": "prepared"'）   → 崩溃恢复被关掉
V2-65  读不出就跳过                              → 用读不出的文件证明「没事」
V2-74  用条数当身份                              → 同一事务两次写时快速路径失效
V2-79/80 用文件名当身份                          → 内容被换掉也叫「已扫过」
```

共同点：**判据不足时，答案只能是「不知道」，不能是「没有」。** 这条已写进 `docs/RECOVERY.md`。

### 没有验到的边界（不许当成已验）

```text
断电持久性      证据只有 InjectedCrash 与 SIGKILL；没有真掉电/文件系统崩溃的实证
人工审计        没有外部人类审计者；GPT 只有 8 批，且其中 1 批因网络失败重试过
跨平台          只在 Windows 宿主 + Linux 容器验证；macOS 未验
包装与分发      无 pyproject.toml / package.json（V2-19），npm 未发布，首版为 pre-release
容器内能力      Linux 容器里没有 dsh，端到端只到 MCP/CLI 层
```

### 未决事项

| 编号 | 状态 | 需要谁 |
|---|---|---|
| V2-19 | OPEN（待使用者） | **使用者**：三个选项（3=只加 pyproject / 1=再加 console_scripts / 2=不做改 WONTFIX），我建议 3 |
| V2-62 | DESIGN（待实现） | 我：早期时刻检索为空的两种表达（gap 标记 vs 文档说明），未实现 |
| V2-57 | DESIGN（已定案） | 已定案：不加密钥，写清「游标不是凭证」；失效条件已记（若将来要求「只接受自己签发的续页位置」则需重做） |
| V2-68 | FIXED（政策待定） | 政策问题仍在：损坏 intent 是否该失败关闭（现为「status 报出来，不替人决定」） |

### 给下一位复核者的话

1. 先跑 `scripts/check_all.py`（680 用例），再跑 `run_all.py`（探针清单三分类）。**这两个都有一个共同的失效模式：门禁只证明「测试还在过」，不证明「测试还在测对的东西」。**
2. 探针清单 `probe_manifest.json` 是活的：探针改了要同步改状态，否则你会重新掉进「35 个非零分不清来源」的坑。
3. 我最没把握的是**性能随规模的行为**：800 条时 status 67 ms，但 index/pending_scan 的复用判据、审计锚的全量解析、manifest 与 meta 的读写都是 O(记录数)。1 万条没人量过。
4. `docs/RECOVERY.md` 里那条判据（「读不出不能当成没有」）不是装饰——V2-63/65/67/74/79/80 全是它的反例。

### V2-19 定案（使用者选选项 3）：只加 pyproject.toml

使用者回复「只加 pyproject.toml」，即选项 3：**可 `pip install -e .`，不出 console_scripts，不发布**。

**改了什么**

```text
pyproject.toml                 name=lingshu-memory / version=1.0.3 / requires-python>=3.11
                               packages = ["shadow_runtime", "framework"]；无 [project.scripts]
scripts/workspace_index.py     ROOT_FILES 登记 pyproject.toml（根级新文件要登记）
scripts/public_guard.py        TEXT_SUFFIXES 加 .toml —— 是「纳入扫描」，不是「豁免」
README.md                      第 5 行改成「仓内含最小 pyproject.toml，只支持 pip install -e .，不出命令、未发布」
```

**复验（Linux 容器 python:3.11，非 root，PIP_NO_INDEX=1）**

```text
pip install --no-build-isolation -e .  → rc 0 / Successfully installed lingshu-memory-1.0.3
import shadow_runtime, framework        → ok
pip show lingshu-memory                → 1.0.3
/usr/local/bin/lingshu*                → 空（选项 3 不出命令）
python scripts/lingshu_cli.py init     → rc 0（原有跑法不变）
```

**中间红过一次**：`pyproject.toml unapproved_file_type`。修法是把 `.toml` 加进 `TEXT_SUFFIXES` 让它与其它文本文件一样过 POLICY_DENY / PRIVACY_DENY，**不是把这项检查关掉**。

**清单状态**：V2-19 由 OPEN 改 FIXED。合并 PR #64，main `b6727e0`；`check_all` → 680 tests PASS / SPECIFICATION TOOLS PASS / STAGE LEDGER PASS；合并后在 main 上重跑安装探针，读数同上。

### 打包与 1.0.4 发布（使用者要求「发一个 release 包」）

**V2-84（P1，已修）轮子里缺 sandbox_runtime**

建包之后装到 --target 再 import 才发现：

ModuleNotFoundError: No module named 'sandbox_runtime'
  出处：shadow_runtime/store.py 第 29 行 from sandbox_runtime.store import wordset

pyproject.toml 只列了 shadow_runtime 与 framework——**打包清单要按「import 闭包」列，不能按「我以为的那几个包」列**。

**V2-85（P1，已修）装好的包找不到 spec/**

FileNotFoundError: /tmp/target/spec/response_full.schema.json

framework.spec 与 framework.contracts 把 spec 目录写死成仓库根；装出去后没有那个目录。修法：

- framework/spec.py 新增 spec_dir()：依次找 仓库 spec/ → ROOT/share/lingshu-memory/spec（--target 安装）→ sys.prefix/share/lingshu-memory/spec（普通安装）
- framework/contracts.py 的 schema 加载改走 spec_dir()
- pyproject.toml 加 [tool.setuptools.data-files]：「share/lingshu-memory/spec」=「spec/*.json」
- 新增两条测试（仓库布局优先 / share 布局被找到）

**这两条都只在「装出去」之后暴露**——门禁 682 个用例在仓库里全绿，一条也没抓到。**这是「只测仓库形态」的盲区，不是测试写错。**

**发布**

tag        v1.0.4 → e80f9d6（该提交门禁 682 tests PASS / SPECIFICATION PASS / STAGE LEDGER PASS）
assets     lingshu_memory-1.0.4-py3-none-any.whl   224151 bytes   sha256 10241f95…
           lingshu_memory-1.0.4.tar.gz             314247 bytes   sha256 488d4ca8…
           GitHub 侧回读的 digest 与本机 sha256 一致
release    https://github.com/FuRongJun-1999/dsh-lingshu-memory/releases/tag/v1.0.4
装后复验  pip install --target → spec_dir 指到 share/lingshu-memory/spec；写一条 + status → ok / healthy / status_schema 7

**没有发布到 PyPI**（没有发布凭据，也不在本次范围）；发布件是 GitHub Release + 两个构建产物。
