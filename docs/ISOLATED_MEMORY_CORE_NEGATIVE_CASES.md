# 候选记录 Schema 负例矩阵 v0.1

状态：草案；不是发布门禁。验证器为 Draft 2020-12，并启用 format_checker。

|ID|反例|预期|规则|
|---|---|---|---|
|N1|缺 record_id|拒绝|身份完整|
|N2|diary 带 library claim|拒绝|载荷字段隔离|
|N3|contacts 带 reader_ceiling|拒绝|字段不在候选 Schema|
|N4|library 带 permissions|拒绝|授权字段不属于记录契约|
|N5|source_attribution.source_kind=verified_truth|拒绝|来源类别不代表真值|
|N6|diary 缺 observed_at/effective_at|拒绝|时间轴显式|
|N7|出现任意额外字段|拒绝|unevaluatedProperties=false|
|N8|library 缺 counterexample_refs|拒绝|反例槽必需|
|N9|contacts 缺 subject_ref|拒绝|对象明确|
|N10|recorded_at 格式错误|拒绝|日期格式|
|N11|version=0|拒绝|版本正整数|
|N12|record_id 空串|拒绝|标识非空|
|N13|library record_kind=proposal|拒绝|部件语义一致|
|N14|自报 review_state=verified|拒绝|评审需外部依据|
|N15|diary 带 library 专属 evidence_refs|拒绝|载荷字段不得跨 role|
|N16|contacts.record_kind=reusable_claim|拒绝|联系人语义不能冒充图书馆知识|

|ID|正例|预期|
|---|---|---|
|P1|library 完整主张，允许空条件/证据列表|接受|
|P2|diary 事件，两时间显式为 unknown 对象|接受|
|P3|contacts proposal，有 subject_ref 和 statement|接受|

schema 只负责结构，不证明条目真实、权限成立、证据独立或生产适用。