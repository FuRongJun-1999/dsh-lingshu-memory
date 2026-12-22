# 灵枢 0.11.2 核心能力 → 1.0 映射

> 首轮固定基线与差距记录；不是兼容承诺或生产验收。目标仓：FuRongJun-1999/dsh-lingshu-memory，main 基线 c406b629b28230288d6e322cffbe15e7a67033d0。本次更改限定在隔离分支 feat/lingshu-1.0-v0.11.2-compat；本稿整理时尚未提交，需复核确认后再提交。

## 固定发布基线

- GitHub Release [v0.11.2](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v0.11.2)，tag commit：87927e6792cce94b985d02bed1eb7a3b43376151。
- npm：[0.11.2 registry metadata](https://registry.npmjs.org/%40furongjun1999%2Fdsh-memory) 显示 latest=0.11.2、运行时要求 Node >=22.19、tarball integrity 为 sha512-4OmZqxWcY9+bR8hIzuNsdb+T/Uj2T88w3AbjX99rhEVW9gDQ/wEx2chOneNEjNCYBTo/jCusKGF4ha/DEM0AgA==。
- 与 0.11.1 相比，发布 tag 的代码还包含人物档案辅助召回、私密域默认过滤、MCP 召回辅助数据隔离、ref 白名单、缓存/并发锁修复和跨会话读取边界修复；下表按公开源码与测试选录核心能力子集分别映射，未列发布细节仍需后续逐项核验。[v0.11.2 发布说明](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v0.11.2)自述必需 CI 检查通过、人物路由专项 22/22、本地 npm run gate 通过；并称完整 npm test 的 9 项既有失败已在 origin/main 基线上复现。此处标为发布说明自述，本轮未独立取得干净容器内上游 Node 测试，不能据此声称完整套件全绿。
- 本表仅以固定 tag 的源码/测试入口和已收集目标仓证据映射。以后升级上游版本时另开版本行，不重写本基线。

## 能力对照

| 0.11.2 核心能力 | 1.0 可核对的当前实现 | 判断 / 尚缺项 |
|---|---|---|
| 授权读、搜索与上下文召回 | framework/read_get.py、framework/read_search.py、framework/context_recall.py；shadow_runtime/recall_port.py | 合成隔离子集可用：检查 tenant/principal、敏感度、读者上限、修订、条件和双时间；不是旧工具协议或旧召回器的完整兼容。 |
| 私密域默认隔离 | [drop_private_domain（mcp_server.py）](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L183-L207) 默认排除“域:私密”，存在显式放行路径；[test_private_domain.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_private_domain.py) | **验收方向已由使用者裁定**：私密域用独立标记，不折算为 tenant、sensitivity 或 reader ceiling；默认拒绝。当前 1.0 API/Node/影子持久层没有可信私密域字段和旧标签导入映射，故兼容仍 BLOCK；不得由请求自带字段开启放行。 |
| 人物资料辅助检索（默认关闭） | [mdcos.py recall](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mdcos.py#L3297-L3298) 的 person_assist；[test_person_route.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/tests/test_person_route.py)、[test_person_route_extended.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/tests/test_person_route_extended.py) | 上游 0.11.2 在代词或多卡主体歧义时会回退普通检索；歧义拒绝且不扩搜是 1.0 目标端更严格的验收收紧，不是旧版原样兼容行为。当前验收仍要求默认关闭、唯一主体绑定、只用当前主体可见的原始有效记录；1.0 identity_profile 目前只解析锚点/特征引用，不执行查询路由，故能力仍 BLOCK。 |
| 同意开闸证据留痕（非强制拦截） | [consent_gate.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/consent_gate.py#L139-L167) 的 stamp/require；[test_consent_gate.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_consent_gate.py) | 上游 stamp/require 提供审计依据但不是写入拦截，且没有接入所有写入口，直接写入仍可能绕过。1.0 先 BLOCK，等待宿主凭据合同；不得把请求方 source 自述、actor 身份或 source attribution 当作可验证同意。 |
| 主动队列条目去重/消费状态 | [intent_tick.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/intent_tick.py#L118-L147) 的 consumed_ids/consume；[test_intent_tick.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_intent_tick.py) | 1.0 的 tenant/principal/operation/token 幂等解决的是事务重试，不是提醒/待办只消费一次；上游另有达到生成上限后的止损。1.0 队列实体、生成止损、失败重试与并发消费语义均未迁。 |
| 可见答复形态退化检测 | [v0.11.2 degrade_guard.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/degrade_guard.py#L46-L211) 与[回归测试](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_degrade_guard.py#L28-L105) | 新增 framework/degrade_guard.py 与 7 项测试：只消费调用方传入的可见文本与对象标识（对象标识仅用于比对且不回传），覆盖跨轮相似度/公共片段、理由标记与开头多样性、源侧重复（调用方须确认对象池本应变化；当前 pool_varies 默认 True，不传也会检测）及短句连排 warning。短句信号本身不使结果判 degraded；不评价事实正确性/访问权限，不读取非公开字段，也未接入生产回复链。依赖非公开思考字段的空回合判据未迁。 |
| 会话归属与跨会话隔离 | [session-attribution.test.ts](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/test/session-attribution.test.ts)、[bridge.test.ts](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/test/bridge.test.ts) | 1.0 Read.get/search/expand 闭集 schema 均拒绝调用方添加 session 字段；新增 schema 回归与 Linux MCP 线协议负例覆盖；Docker 报告 session_override=REJECTED、跨 principal 读 DENIED。recent_window / resume_session 只在收到独立传入的 session、授权、快照端口时处理该会话窗口；尚无可信宿主会话到普通 Read 的绑定合同，因此不能声称同一 principal 的跨会话隔离已经实现，旧能力仍 BLOCK。#749 的自动召回读结果形态归一也尚无 1.0 生产注入链，未迁。 |
| 默认精简读输出与诊断全量视图 | [_slim_read_out（mcp_server.py）](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L2150-L2186)；[test_issue997_read_slim.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_issue997_read_slim.py) | 1.0 的 [response.schema](../spec/response.schema.json) 与 [response_full.schema](../spec/response_full.schema.json) 使用闭集字段，默认不提供旧版 path/score 遥测字段；正文仍按正文合同完整返回、provenance 由 include_provenance 显式选择。新增 [test_contracts_v2.py](../tests/test_contracts_v2.py) 回归拒绝3类旧顶层诊断字段和3类旧记录诊断字段，并证明4096字符正文完整保留。缺口是未提供与旧版 detail=full / MDCG_READ_SLIM=0 等价的全量诊断视图（包括保留的 BM25 诊断字段），而不是需要截断正文的许可。尚非旧投影档位完整兼容。 |
| 拒绝写入时凭据形态脱敏 | [test_rejected_redact.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_rejected_redact.py)；覆盖拒绝负记忆落盘前按策略清除凭据形态哑值，非凭据的缺要素文本仍保留。 | 1.0 没有对应的 rejected-memory 写入面/拒绝载荷落盘流程；正文控制字符校验与此非等价。未迁；也不据此声称通用 PII 自动脱敏。 |
| 召回派生/辅助字段隔离 | [MCP 过滤器](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L331-L390) 与其调用点 [#L775](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L775)；[回归夹具](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_mcp_recall_and_ref_isolation.py#L100-L303) | 1.0 Read.search 在排序前执行 ACL/条件过滤，但目标 Read 响应不包含旧 recall 的 aggregates/recent/skipped/coverage 辅助面；没有同结构派生字段的跨输出隔离测试。不得将“搜寻候选已授权”外推为旧辅助字段面已兼容。 |
| 来源引用路径白名单 | [logref 路径闸](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/logref.py#L252-L281)、[MCP ref 入口](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L5694-L5712)；[穿越/伪造/符号链接反例](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_mcp_recall_and_ref_isolation.py#L308-L440) | 1.0 [source_ref](<../framework/source_ref.py>) 以稳定 source_id、受信 authorize/snapshot 端口、整源/区间摘要回读；[测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_source_ref.py>)覆盖授权拒绝、禁止直接路径字段、整源/区间摘要漂移，不接受原始 filesystem path。它是不同的引用模型，不等同旧 root/path 白名单；宿主未来若映射路径，仍要独立做根目录与符号链接逃逸验证。 |
| 检索热缓存身份/查询口径隔离 | [mdcos 缓存键](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mdcos.py#L2629-L2667)；[缓存隔离回归组](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_search_rrf_cache_and_recall_guards.py#L182-L370) | 1.0 [EpochDecisionCache](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/c406b629b28230288d6e322cffbe15e7a67033d0/framework/model.py#L220-L248) 缓存图授权决策（代际/租户/节点修订/摘要），每次仍另核 principal/clearance；不是旧 query-result hotcache，也不覆盖旧缓存的 DEK、admin、roles/paths/strict-conditions 查询键。没有等价检索缓存隔离验收。 |
| 并发身份作用域与脏集/读改写锁 | [scoped_scope 与 dirty lock](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mdcos.py#L1160-L1174)；[dirty-lock 审计/压测](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/test_search_rrf_cache_and_recall_guards.py#L634-L700) | 1.0 [ExclusiveFileLock](<../lingshu/adapters/durability.py>) 跨进程串行化影子文件库写入，并在 MCP session 固定主体、拒绝请求覆盖身份；[边界测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_mcp_lab_boundary.py#L30-L38>)只证固定主体拒绝伪造。它不实现共享对象上的线程局部 principal/session scope，也没有对应并发身份串扰回归；并非同一合约。 |
| DSH/MCP 可安装运行 | 0.11.2 npm 插件、MCP 与宿主集成 | 1.0 目前是规格、参考模型与 synthetic-only 影子服务；Docker 官方 DSH 工具链测试不是现用 GUI 插件/生产服务集成。未迁生产安装/认证/生命周期。 |
| cg/stg 旧工具 action、参数、别名 | 0.11.2 旧协议完整工具面 | 1.0 44 个旧顶层候选的历史映射尚非运行时兼容；须逐 action、字段、错误和权限定映射，不能按名字自动转发。 |
| 令牌签发、TTL、派生与吊销 | [tokens.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/tokens.py) 的角色闸、过期、父令牌收窄和 revoke | 1.0 仅在规格中把 token 纳入幂等作用域；没有对应 bearer token 签发、TTL、父子派生、吊销或角色权限生命周期，故完整兼容 BLOCK。 |
| 证据导出与明文边界 | [export.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/export.py) 与 [mcp_server.py export 闸](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/mcp_server.py#L5476-L5487) | 1.0 export_locators.py 只生成受信主体确认的 locator manifest，不读正文、不写文件、不做全库/切片/签名导出；是相邻安全机制，非旧 export 等价实现。 |
| 分支 fork/rewrite/merge/discard | [branches.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/branches.py) 的分支血缘、改写、合并与丢弃 | 1.0 只有 revision correction 与影子恢复方向，没有 branch_id 血缘、分支重写隔离、merge/discard 协议，故兼容 BLOCK。 |
| 遗忘、保护与删除闸 | [protect.py](https://github.com/FuRongJun-1999/dsh-memory/blob/87927e6792cce94b985d02bed1eb7a3b43376151/md_cg/protect.py) 及 cg.forget/protect 路径 | 1.0 govern.py 有 Govern.forget/restore 判据，protection_check.py 只读当前保护标记；没有旧层级/重要性/豁免/覆盖闸或物理删除，因此仅部分对应，完整兼容 BLOCK。 |

**tag 行号锚复核**：GitHub 行号链接均按不可变 commit 87927e6792cce94b985d02bed1eb7a3b43376151 的 tag 源码（非后续 main）取号。本轮只读 git show v0.11.2:<path> 读取 tag blob 并按 1-based 行号核对，例如 mcp_server.py 的 _prune_recall_aux=L331、调用点=L775、_ref_call=L5694；_slim_read_out=L2152（行号链接起于 L2150）；logref.py 的 _check_ref_path_whitelist=L252；mdcos.py 的 scoped_scope=L1172、缓存键区块=L2629；degrade_guard.py 的阈值/检测区块=L46-L211。其余表内 tag 锚也用同一方法复核。重核时先验证 git rev-parse v0.11.2^{commit} 等于基线 SHA，再读取对应 tag 文件；不要用当前 main 的行号替换。

“部分对应”只表示找到一个相邻机制，不表示行为等价。0.11.2 的具体实现与回归以该 tag 为准；目标仓现有 isolated evidence 只支持其明示范围。

## 基线验证

| 检查 | 结果 | 边界 |
|---|---|---|
| 1.0 scripts/check_all.py | Round 7 作业 0676：511 tests in 134.875s，OK；文档更新后的 0681 再跑 511 tests in 126.323s，SPECIFICATION TOOLS PASS；审阅修补后的 Round 8 作业 0684 完成 511 tests in 136.855s，OK、SPECIFICATION TOOLS PASS；最终证据文档版本上的 0685 再跑 511 tests in 129.177s，OK、SPECIFICATION TOOLS PASS。spec-tree、capability graph、migration gate、workspace index、public guard 均 PASS/退出0；迁移覆盖 partial=44、not_migrated=0 但 runtime_ready=0；power/production release gate 仍 BLOCK。 | 0676 未覆盖其后文档编辑；0681 覆盖上一版文档，0684 覆盖审阅修补后的矩阵版本，0685 覆盖最终证据文档版本；最新完整门禁结果与文档 SHA-256 见 JSON 回执的 round_8_matrix_review_check / round_8_post_review_check。仅验证参考/合成模型；不是 runtime-ready 或生产兼容。 |
| Linux Docker context/action、进程强停、MCP wire、官方 DSH 工具链 | Round 7 作业 0677–0680 四项均 exit=0；MCP wire 的 authorized_read/search_contrast/receipt_replay=PASS、foreign_read=DENIED；官方 DSH 工具链 PASS。 | 使用合成资料和隔离容器；进程实验为 Linux 6.18.40.1-microsoft-standard-WSL2 / Python 3.11.18；context/process 镜像 sha256:ae952e0a…，DSH 镜像 sha256:64af3819…；源码只读复制、任务级临时数据，无生产库/凭据/主机仓库/Docker socket挂载。完整逐项读数、输入与 stdout SHA 见 JSON 回执 round_7_validation。production、GUI、真实模型循环与断电持久化仍 NOT_RUN。 |
| 0.11.2 完整 npm test | 0682 在 tag 工作树以默认宿主环境运行到 376 tests（367 pass、8 fail、1 skipped）后退出1；失败含 md_cg MCP 握手未就绪与 roleplay content-type 415。因观察到既有宿主服务进程且未在 Docker 隔离，结果不作为版本质量结论；本轮未取得干净容器内 npm test。 | 仅保留为环境污染的失败证据；不得把上游发布说明的 9 项基线失败或 0682 结果当作 1.0 兼容结论。 |

## 迁移优先顺序

1. P0：独立定义 tenant/domain/session/actor 边界；私密域默认拒绝、可信会话绑定、可撤销同意证据、输出拒绝/脱敏。先造跨主体、跨会话、过期和撤销负例。
2. P1：人物查询辅助、队列唯一消费、degrade_guard 行为；不确定、未授权、证据缺失时必须明确拒绝或 DEFER，不得退化为宽搜。
3. P2：逐 action/字段映射旧 cg/stg API；对危险或不适用的旧入口明确拒绝，不以同名兼容掩盖语义变化。
4. P3：生产认证、插件安装、服务管理、真实迁移与回滚另行授权验收。本任务禁止触碰主库和生产数据；release_gate 保持 BLOCK。

## 本轮用户裁定与实现阻塞

以下为兼容验收方向，**不代表对应运行时能力已经实现或通过生产验收**：

- **私密域**：使用独立标记，区别于 tenant、sensitivity 与 reader ceiling；默认拒绝。当前 1.0 尚无受信标记字段、旧“域:私密”导入映射或宿主授权合同，因此兼容路径继续 BLOCK；不得接受请求方自声明来放行。
- **同意**：先 BLOCK，等待宿主可验证凭据合同。主体、用途、数据范围、接收者、期限、签发/验证来源与撤销语义未形成受信合同前，不得以调用方自述启用读取或派生输出。
- **人物辅助检索**：默认关闭；启用必须唯一绑定主体，只依据当前授权主体可见的原始有效记录；同名、歧义或条件不确定即拒绝且不扩搜。现有 identity_profile 仅解析已授权的锚点/特征引用，不是该查询路由。

后续实现须先补宿主可信字段/端口、旧标记映射及上述拒绝/撤销/歧义反例；在这些合同到位前不改 API、持久层或生产行为。
