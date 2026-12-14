# 三类抽象记忆：不变量与可证伪判据

> 本文是合成数据隔离原型的稳定判据摘要，不是产品 API 规格或运行日志。

|不变量|可证伪判据|边界|
|---|---|---|
|语义隔离|library、diary、contacts 对已列出的角色专属字段做互斥拒绝；任一已登记字段错位时拒绝整条记录|有限原型字段校验，不是完整生产授权|
|命中不等于适用|scope 键缺失不等同显式 null；版本/条件不匹配不借相似记录兜底|prototype scope 精确相等；产品条件 API 另有 MATCH/NO_MATCH/DEFER 合约|
|来源不等于真值|同一来源重复转述只计一次；提案不升级为 verified|仅按显式来源 ID 去重，不证明来源真实性或独立性|
|权限不可由关联键获得|相同 event_id 不跨越组件 reader view|reader view 由调用方预先注入；fixture 的 tester 是合成主体，不证明宿主身份认证或真实授权|
|更正不抹历史|correction 必须 supersedes 既有记录；按 recorded_at 回放旧视图，当前视图折叠已更正项|候选记录 supersedes 与产品 revision correction 不等价|
|预算有限|零预算不读取；子调用共享预算；required 缺失 blocked、optional 缺失 partial|单一合成整数预算，不代表产品 token/货币计量|
|回执可追责|输入或输出被变更不反向改写冻结回执；非法记录不得回显为有效结果|不等于跨进程/持久化事务收据|
|跨组件写入非原子|故障注入后如实报告 succeeded/blocked/partial 和局部写入状态|合成 writer 注入，不证明真实存储原子性或耐久性|

联系人候选的 subject_ref 是裸引用，不认证身份；commitment/fulfillment 关系、状态迁移、裁决人、保留删除策略均未冻结。Schema 结构通过不证明真实性、权限或结清。候选 Schema adapter 只投影有限 legacy 键；其结果不等同可直接送入旧 prototype read 的完整记录，跨格式字段仍需显式映射。未知扩展字段不做语义归属判定。
