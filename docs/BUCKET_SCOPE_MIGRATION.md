# 日桶与会话桶能力迁移（合成影子运行时）

## 状态

本文说明 `shadow_runtime` 的合成验证能力，不代表生产适配器、真实认证或生产发布已完成。原型基线只读；桶索引是从已验证 meta 派生的可重建投影。

## 口径

- 日桶以写入时服务端传入的 `now`（Unix 秒）按宿主本地日期派生为 `YYYY-MM-DD`；既有元数据无日期时迁移为 `created_at=null` 并不进入日桶，不会伪造1970日期。
- 会话桶仅使用 `ShadowMarkdownStore.execute(..., trusted_session_id=...)` 的可信适配器参数；请求 JSON 内没有 session 字段，也不能用来覆写。缺省和 `unattributed` 不进会话桶。该字段是检索作用域标签，不是身份、租户、ACL 或授权凭证。
- 新节点创建时固定 `created_at/session_id`；Write.modify 的修订继承原值，避免改正文改变记忆发生时间或归属。
- 隔离元数据写入内容 SHA 保护；桶侧车 `index/buckets.json` 包含版本、content/policy generation、manifest 摘要和自校验 SHA。每次倒排索引重建时从已验证 meta 一并重建。读到缺失、损坏或与manifest generation不匹配的桶侧车时，只从当前已验证 meta 在内存重建；不把桶索引当真源。

## 召回顺序

- 词面BM25结果保持原排序；之后补桶结果，整体最多8条。session桶整体先于日桶；普通查询session桶最多4条，早段意图查询最多2条；候选按基线中文/分段词面命中数降序、created_at降序和id确定性排序，日桶按日期轮询。
- 桶成员只产生候选，不绕过 `model.can_read`、tenant/principal/clearance、条件匹配或显式双时间匹配。过滤发生在读取正文和输出前；条件 `DEFER` 仍阻断。桶侧车自哈希只用于发现意外损坏，不构成认证；使用前还须与从已验证metadata重建的完整投影逐项比对，不一致即忽略侧车并使用权威重建结果。每条候选仍按已验证meta核对tenant、session或派生日期。明确绝对日期/月日只调整有界候选桶顺序，不做硬过滤。
- 桶补召回按分段/中文二元查询词筛选，以命中词数和创建时间排序，不修改 BM25 分数或抢排名。任何未授权、条件不匹配、双时间不匹配或不存在的成员不能通过桶索引进入结果。

## 已知差异与后续

- 基线单桶最多扫描800个id，按分段查询词（长中文段补二元词）、命中数、时间排序；一般近14日日桶补召回已迁移。早段意图（最早/那回等）先以查询词证据排序取16日，再把缺失的端点日追加兜底，最多24日；证据只由当前主体可读且条件/双时间均匹配的节点贡献。候选证据索引现有独立 evidence_inverted，分词按冻结 bm25.tokenize（汉字单字+相邻二元词），查询按 bucket_query_terms（分段、长中文二元词）；普通BM25 inverted保持不变。倒排schema升至3并记录evidence_with_content模式；旧schema及模式不匹配的sidecar fail-closed，须rebuild_index重建。专用Unicode token生成已对齐。冻结构建仅在with_content=True时才把每节点正文前3200字符纳入词表，并只取分词序列前400个token；默认with_content=False时正文不进TERMS_FILE。候选现新增同名语义模式，默认False，显式True才索引正文；模式切换会使旧sidecar失效。源端另合并tags、bucket_zh、bucket、role、content_kind元数据，候选meta无这些字段，仍缺。session补召回配额为2。已迁移可确定性解析的YYYY-MM-DD、YYYY/MM/DD与月日（年份取注入now）日期桶优先级；该顺序调整不做硬过滤，常规日期池为14日，早段证据候选最多16日并可追加端点至24日。相对日期/星期解析与共现状态推断选桶仍未迁移。候选已新增受信selected_fill_days：早段选入日期、或查询明确指出且确实被选中的日期桶，在授权/条件/双时间过滤后先保留词面命中，再按桶内created_at新到旧补无词面命中；普通最近日期桶不回填。填充通过受信查询派生的日期集合控制，不更改day/session公开标签；仍未逐项复刻冻结源每桶三轮、每轮per_day配额算法，须经正式效果回放再判等价。
- 基线会话归属源于其 `frontmatter.session`；本目标仓没有宿主适配器，只有显式的合成 trusted parameter。生产session来源、主机时区约定、旧真实记忆迁移与回滚须在生产适配阶段另行设计、审批与实测。
- 当前单进程合成 store 的 `execute` 参数由调用方声明可信；不能将其暴露成不可信 HTTP/MCP payload 字段。在正式服务中必须由已认证宿主适配层注入，并在重新授权时核验会话绑定。
- 兼容旧 meta 时，仅依据旧 meta 哈希校验后添加 `created_at=null, session_id=null` 的兼容默认值；不假造历史会话归属。

## 验证

`tests/test_bucket_index.py`（17项）覆盖本地日期、会话优先、早段池、证据权限/条件/双时间及中文posting；`tests/test_read_search.py`（9项）覆盖中文查询词、session配额、selected-day fill优先级及授权/条件/双时间过滤；定向影子存储及变异测试分别为21项和2项。候选新增构造期evidence_with_content布尔模式，默认False，显式True时才对有桶节点索引正文前3200字符/前400 token；模式随索引schema=3持久化，旧schema或模式不匹配时拒用并重建。正文模式已对应冻结build开关；冻结源元数据词（tags、bucket_zh、bucket、role、content_kind）目标结构暂无字段，默认模式下该词表尚未等价。最新完整检查共542项，541项通过、1项因固定验收快照漂移（ACCEPTANCE_DRIFT）失败；spec_tree、workspace_index、public_guard亦因工作区既有source.lock/state内容未登记或文件类型不允许而失败；生产运行时门禁未运行，发布状态仍为BLOCK。能力图、规格摘要、迁移覆盖、台账及迁移门禁通过；spec_tree因source.lock.json新增未登记、workspace_index因state/未登记、public_guard因state/_tape对象文件类型不允许而失败。production runtime gates未运行、发布状态为BLOCK。
