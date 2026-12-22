# 写入、幂等与恢复

## 三种状态必须拆分

历史提交（token是否提交过）、当前投影（active/tombstoned/superseded/quarantined）和当前授权是三个问题。
forget不抹掉历史receipt，不释放token；modify追加版本而非把旧commit改成没发生。回执查询要按主体作用域鉴权。

## 幂等

唯一键=tenant+authenticated principal+operation+caller token。请求指纹覆盖完整语义字段：内容、安全、来源版本、会话等，而非只正文。
同键同指纹返回原历史回执；不同指纹硬失败。历史残缺无法确认时unknown并阻止同token新写，不能宣称exactly-once。
未来实现须把查重/占位/提交放在同一跨进程临界区；顺序参考模型不证明并发正确。

## 恢复判定

| 证据 | 历史结果 | 限定 |
|---|---|---|
| 匹配正文revision完整存在 | committed | 审计缺失回显missing |
| 正文无、匹配add有 | unknown | payload-free审计不能恢复正文 |
| 恢复后两者全无 | unknown | 扫描无记录不证明从未提交 |
| 明确受理前拒绝或同指纹持久取消且无矛盾证据 | absent | 证据限于本token/请求/受理边界 |
| token、摘要、正文、审计互相冲突 | unknown + integrity failure | 隔离，不补造成功 |
| 单条正文被改坏（摘要不符） | 整库读取抛 INTEGRITY_FAILURE（fail-closed） | 实现比规格更保守：规格要求隔离该条，实现是整库停摆；见下 |
| 台账文件读不出（损坏、编码坏、深嵌套） | 不得按 0 计 | 计数为 0 等于宣称「核验通过」；本实现报 indeterminate / audit_ledger_unreadable |

## 证据不足不等于没有证据

任何「读不出 → 跳过」的处理都必须回答一句：**跳过之后，下游会不会把「不知道」读成「没有」？**

- 审计锚不能把读不出的 token 台账当作少的（那会漏报链被截断），也不能当作多的（那会误报篡改）；两者都只能退到未知。
- 未完成事务的标记若指向一份读不出的 intent，仍应计入「有未完成事务」，而不是「没有」。
- 判断一份记录的语义要看**解析后的值**，不看字节：同一语义可以有多种合法写法（空白、转义），按字节匹配会把合法记录判成不存在。
- 字节预筛若无法证明语义，最多把非目标记录多算为候选，不能把合法目标记录少算掉；更好的做法是直接解析 JSON。
- 派生记账（扫描水位一类）的复用判据必须逐文件：整批摘要能说明「集合变了」，不能说明「哪个文件变了」，也就无法只把本进程写的那一个文件推进到新状态。
- 复用判据的强度分平台：st_ctime 在 POSIX 上随任何写入或权限变化移动，因此「改写后还原 mtime」仍会被发现；Windows 上 ctime 是创建时间，该路径看不见还原 mtime 的改写——按已知边界记，不当作已防护。

若模型用布尔量表达否定证据，只是在假定其权威性；不是已实现的不可伪造证明。封存拒绝/持久取消返回原终结，不释放同token；在线首次受理资格不等于恢复absent。详见[事务协议](<TRANSACTIONS.md>)和[响应元数据](<RESPONSES.md>)。


### 与规格的两处差异（已核实，不是推测）

1. **隔离未落地**：spec/core.json 写的是无效记录「隔离」（invalid_to_quarantine），实现里一条正文摘要不符就**整库读取失败**。对记忆系统这是有代价的取舍——全库停摆运维成本高。
   改为逐条隔离会让现有「完整性失败必须显式报错」的断言松动，属于规格变更，不在 0.1.0 内做，已记录为待办。
2. **校验时机在首次读取，不在构造**：缺 manifest.json 或被改动时构造函数成功，第一次读才抛错。表现是「服务起了但所有请求 500」，接入方应把构造成功视为「尚未自证」。

另：完整性失败以 Python ValueError 抛出，而授权拒绝是结构化响应（error_code + next_action）。两套错误风格并存，adapter 两层都要接；scripts/lingshu_cli.py 已把异常统一折成 {outcome, error_code} 并返回非零退出码。

## 持久化档位

process仅承诺M1进程崩溃后committed正文可读。M2掉电可任意子集丢失，不承诺持久前缀，不把“禁止中间空洞”的测试当物理保证。
strict/power须平台实证才能启用：正文文件与发布目录先持久，审计文件及首次创建/轮转目录后持久。平台未支持/未验证目录持久化则拒绝power，不静默降级仍宣称power。
审计失败必须回显；正文成功不代表审计成功。strict不产生S3的定理只针对相应add revision、模型内故障，不包括合法forget或保留期清理后的历史不可读。

## Shadow process-crash transaction journal

当前 shadow_runtime 为合成后端实现 token-scoped schema-v2 intent；它不是 TRANSACTIONS.md 的生产CAS/WAL实现。

- intent 和 pending token 先落盘；随后写 immutable MD/meta；有效的 manifest 原子替换是该 shadow 事务的提交判定。单文件 os.replace 不等于多文件原子提交。
- 进程重启后，在处理新请求/回执/索引重建/记录核验前扫描 schema-v2 intent。manifest仍匹配提交前摘要：将已写sidecar恢复到before image，删除可校验且未发布的新revision文件，intent标记aborted；原token保持unknown，绝不转为absent或释放同token。回滚要在第一次改盘前核对 token、所有 sidecar 与正文；证据矛盾时保持盘面。记录核验只对 manifest 当前登记的已提交修订出具证明，也允许核验已遗忘的当前修订以申请恢复。
- manifest匹配after image：校验已提交MD/meta，重建JSON派生index，使用原writer/timestamp幂等补齐payload-free audit行，最终化token回执并完成intent。
- manifest既非before也非after，或intent/meta/hash与真源冲突：fail closed为完整性错误，不猜测或补造成功。缺失manifest但仍有truth文件也拒绝重建。
- 崩溃测试使用fault_hook抛出进程级异常并创建新store实例；不是真实SIGKILL、VM强停、目录fsync、短写或掉电试验。Govern档目前durable=False；不提升M2/M3或power保证。
- schema-v1历史intent不被自动转换；新scanner只恢复schema-v2。既有payload-free audit键集仍可验证，新追加行含稳定token-scope SHA-256 transaction_id，链可混合两种行格式；此digest是可关联的假名标识，不替代秘密token或认证。旧token若无法与projection证明一致仍按旧恢复判定unknown。


没有恢复日志不得声称可从全无盘面重建正文。

## 审计链异常时的内容访问（#72 A）

影子库在已有事务恢复之后、同一写锁内检查审计链与成功审计的 token 台账。空库首次写入允许无链。已有记录却缺链、链短于成功审计数、尾部截断、摘要错误或台账无法读取时，阻断搜索、按 ID 读取、扩展、新增、修改和新的治理操作。成功读取在交付前再次检查。失败回 `INTEGRITY_FAILURE` 和 `reconcile_audit`，不返回正文或游标。已提交请求的重放、取消、回执、状态诊断及未决事务恢复沿用各自规则，不把查询失败当作重新写入许可。

发现异常应暂停业务、保存现场，在隔离副本中用可信备份核对原日志、台账、清单和正文。确认恢复原始有效链后复查状态、回执和授权读取。禁止通过清空台账、删除首行或重新编号来消除告警。派生索引单独损坏时搜索失败，按 ID 仍可读取经过授权与摘要校验的正文，重建索引不能修复审计链。

每次校验遍历日志和台账，增加与库大小相关的开销。链和计数没有外部可信锚，不防能同时重写所有文件的攻击者。单笔追加已明确失败的回执仍单独报告，不能据此推断该笔已被审计。见[损坏与恢复反例](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_audit_content_gate.py>)。

另有[Docker Linux 实验](<DOCKER_PROCESS_LAB.md>)在限定的 Write.create 窗口发送真实 SIGKILL，并由新进程通过同一 tmpfs 恢复。它不是断电、VM 强停、短写、磁盘满、目录首次创建或轮转的实证，也不能替代其他环境的独立复验。
