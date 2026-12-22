# 验收矩阵

PASS / FAIL / NOT_RUN分别报告。规格工具绿不会自动更新运行时状态；必需项NOT_RUN阻止对应发布。

生产发布由[资格登记表](<../spec/acceptance.status.json>)和[只读判定器](<../scripts/release_gate.py>)判定。登记的是**候选提交的发布证据**，不是最近一次单测的计数。未登记候选及其证据时，C01–C10、R01–R09 均标 NOT_RUN；这不否认已有隔离测试。常规生产档要求全部 C 项和除 R04 外的 R 项；power 档还要求 R04。删项或改弱必需范围视为无效。

仓根运行 `python scripts/release_gate.py` 检查登记表自身一致性；它可以在发布被阻断时返回 0。运行 `python scripts/release_gate.py --profile production --candidate <40位提交SHA>` 判定外部选定的候选：0 表示证据齐全，3 表示缺必需 PASS，2 表示登记、证据或参数无效。两种命令均不执行发布。每个 PASS 引用独立保存、以 SHA-256 命名的 JSON 证据；检查文件字节、项目 ID、提交、环境范围、数据/策略摘要、命令、输出、退出码、故障/恢复对照及不同复核人。登记表是对候选的事后审阅，不要求其自身的 Git SHA 等于候选；输出与复核身份须由可信外部采集，哈希不能认证生产现场。临时合成证据只测试判定逻辑。

## 规格工具

| ID | 必需判据 |
|---|---|
| C01 | JSON重复键、未知字段、非法枚举必须拒绝 |
| C02 | 生成规范与索引逐字校验 |
| C03 | 完整规格摘要；量词/操作数/ACL方向变异均红 |
| C04 | 悬空旁证/矛盾MAX及derived下游继承 |
| C05 | 环拒绝、菱形通过、非法记录隔离 |
| C06 | tenant、主体交集、策略收紧、前提版本绑定 |
| C07 | 全无不推absent；历史与当前状态拆分 |
| C08 | 同token同指纹幂等、不同指纹拒绝 |
| C09 | 所有原地边撤销拒绝、不隐式降密 |
| C10 | 本地链接、索引、公开内容与凭据扫描 |

API提案的shape、cursor、治理、未知提交与聚合由[独立测试](<../tests/test_api.py>)和[7类API变异](<../tests/test_api_mutations.py>)覆盖；[复核裁决](<reviews/API-proposal.md>)列明未实现边界。[响应/取消独立断言](<../tests/test_responses.py>)与[行为变异](<../tests/test_response_mutations.py>)覆盖终结token不复用、授权先于回放和审计正交；[事务实验](<TRANSACTIONS.md>)仍全部NOT_RUN。[迁移规划独立反例](<../tests/test_migration.py>)与[7类变异](<../tests/test_migration_mutations.py>)覆盖字节保真、能力拒绝与双轴边界；[兼容清单](<COMPATIBILITY.md>)仅44个顶层op候选。[可信输出/保留独立反例](<../tests/test_security.py>)与[9类变异](<../tests/test_security_mutations.py>)覆盖降权、页绑定、到期与保留阻断。核心冻结规范保持不变。

测试独立预期由反例编写，不能从模型输出生成。变异既要测试锁也要测试模型行为，避免只证明hash会变。

## 运行时（隔离影子运行时已实跑 R01–R09；生产接入仍 NOT_RUN）

> 注：在 [shadow_runtime](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/store.py>)（纯文本 Markdown 真源 + JSON 结构化索引/账本，零二进制 DB）上，[R01–R09 故障注入测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_shadow_runtime.py>) 与 [影子变异测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_shadow_runtime_mutations.py>) 已实跑通过；下表为生产真实环境挂接门禁，生产接管前仍保持 `NOT_RUN`。

| ID | 门禁 | 发布必需 | 状态 |
|---|---|---|---|
| R01 | 安装后治理必经、过滤先于截断 | 是 | NOT_RUN |
| R02 | M1 kill点、同token跨进程竞争、响应丢失 | 是 | NOT_RUN |
| R03 | process M2诚实未知，不编造absent | 是 | NOT_RUN |
| R04 | strict文件/目录/审计/轮转真实持久化 | power档必需 | NOT_RUN |
| R05 | forget/restore/modify历史权限证据一致 | 是 | NOT_RUN |
| R06 | 索引重建、代际、主体缓存隔离 | 是 | NOT_RUN |
| R07 | 审计损坏/降级/外国行的明确区分 | 是 | NOT_RUN |
| R08 | legacy格式与回滚拒绝矩阵 | 是 | NOT_RUN |
| R09 | 固定查询、性能与资源预算 | 是 | NOT_RUN |

每项附固定commit+数据摘要、命令、原始输出、退出码、一次注入FAIL与一次撤销PASS、独立复核。模型形式成立不证明平台前提成立。
