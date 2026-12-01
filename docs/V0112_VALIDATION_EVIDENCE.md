# 0.11.2 兼容性隔离验证回执

> 本回执只描述指定发布源码与合成隔离测试；不构成生产、发布或现用 GUI 验收。当前特性分支尚未提交。

## 固定来源

- 上游：v0.11.2 解析到 87927e6792cce94b985d02bed1eb7a3b43376151；仅依据这个 immutable tag blob 校对源码/测试锚，不依据后续 main 的同号行。
- 目标：dsh-lingshu-memory main 基线 c406b629b28230288d6e322cffbe15e7a67033d0，在专用隔离分支工作；主 checkout 保持不变。
- npm registry 核验版本为 0.11.2、latest 为 0.11.2，Node 要求 >=22.19。人物测试数、gate 和 npm test 基线失败是[发布说明自述](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v0.11.2)，不是本轮上游执行结果。

## 隔离验证记录

| 内容 | 作业记录 | 结果与可复核输入 |
|---|---|---|
| Round 7/8：完整门禁、四项 Docker/Linux 实测与审阅修补后复验 | h_dsh端_灵枢迭代_验证单元_0676–0685 | 0676：Ran 511 tests in 134.875s，OK；SPECIFICATION TOOLS PASS；spec-tree/capability graph/migration gate/workspace index/public guard 均退出0。迁移覆盖 partial=44、not_migrated=0，但 runtime_ready=0，power/production release gate 均 BLOCK。0677 context、0678 Linux process kill/recovery、0679 MCP wire、0680 官方 DSH 工具链全部 exit=0。wire：authorized_read/search_contrast/receipt_replay PASS，foreign_read DENIED，session_override REJECTED；官方工具链 PASS。真实模型循环、production、GUI 与 power-loss 均 NOT_RUN。0681 是上一版文档更新后的 511 项复验（126.323s）；0684 是矩阵审阅修补后的 511 项复验（136.855s，OK，SPECIFICATION TOOLS PASS）；0685 是最终证据文档版本上的 511 项复验（129.177s，OK，SPECIFICATION TOOLS PASS）。完整结构化结果、文档 SHA-256 与每项 stdout SHA-256 位于 [JSON回执](<validation_receipt_current.json>) 的 round_7_validation、round_7_post_document_check、round_8_matrix_review_check、round_8_post_review_check。
| C5 完整隔离验收及冻结报告 | h_dsh端_灵枢迭代_验证单元_0601 | 重新运行 22 项合成检查与 3 个 demo，全部通过；spec-tree 校验无 added/changed/missing。冻结报告 SHA-256：ce66df51322cf77d60b7e6959ff82d8781a4d779a2c22ee6d728d84f2b87acd8。 |
| 上游 0.11.2 npm test（环境污染，未采纳） | h_dsh端_灵枢迭代_验证单元_0682 | tag HEAD 校验通过；外部 npm test 运行到 376 tests（367 pass、8 fail、1 skipped）后退出1。2项宿主集成因 md_cg MCP 握手未就绪失败，roleplay 负例出现 content-type 415；日志同时观察到既有宿主服务进程。该作业未在 Docker 隔离中运行，故不作为上游完整测试或兼容结论，也未据此改动任何源码。 |
| 最终完整目标仓验证 | h_dsh端_灵枢迭代_验证单元_0602 | 所有步骤退出 0：冻结 C5 复验、spec-tree、check_all、公开隐私/链接守卫、workspace_index、diff check 和四项 Docker Linux 实验。[完整 JSON 输出摘要/哈希/输入源](<validation_receipt_current.json>)记录各命令退出码、stdout/stderr SHA-256、Docker 输入哈希、隔离分支与主 checkout 状态。check_all 运行 509 tests in 135.364s，结果 OK；退出码 0。0602 公开面守卫扫描 283 个候选并通过。 |
| 文档修订后的最终回归检查 | h_dsh端_灵枢迭代_验证单元_0603 | Ran 509 tests in 125.493s，OK；check_all、spec-tree、public guard、workspace_index、diff check 和 main HEAD 检查均退出 0。0603 公开面扫描为 284 个候选；本 job 未复跑 Docker。各步骤 stdout/stderr 哈希及退出码见 JSON 回执。 |
| 完整复验（后续回执路径问题之前） | h_dsh端_灵枢迭代_验证单元_0605 | Ran 509 tests in 128.905s；OK；check_all、SPECIFICATION TOOLS、spec-tree、public、workspace-index 与 diff 门禁均通过；未重跑 Docker。精确输出摘要与哈希见 JSON 回执。 |
| 文档修订后完整回归失败并纠正 | h_dsh端_灵枢迭代_验证单元_0606 → 0608 | 0606 的 509 个 unittest 均通过，但聚合门禁因公开面守卫拒绝回执中的本机日志路径而失败；移除此路径后，0608 全量复验通过。失败尝试保留说明，不作为全绿结果。 |
| 路径修正后的完整复验 | h_dsh端_灵枢迭代_验证单元_0608 | Ran 509 tests in 122.053s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index 与 diff check 均退出 0；未重跑 Docker。逐项 stdout/stderr SHA-256 与隔离状态见 JSON 回执。 |
| 证据文档更新后的全套复验 | h_dsh端_灵枢迭代_验证单元_0609 | Ran 509 tests in 123.109s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index 与 diff check 均退出 0；原始 main checkout 仍干净且基线未变；未重跑 Docker。确切输出和 SHA-256 收录于 JSON 回执。 |
| 0610 完整复验 | h_dsh端_灵枢迭代_验证单元_0610 | Ran 509 tests in 123.453s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 全部退出 0；main checkout 干净、HEAD 未变。未重跑 Docker；命令输出与 SHA-256 见 JSON 回执。 |
| 0611 检查及回执汇总器问题 | h_dsh端_灵枢迭代_验证单元_0611 | 完整 check_all 的 509 项测试与 SPECIFICATION TOOLS 均通过；spec-tree、public guard、workspace index、diff check 五个实际命令也均退出 0。外层回执汇总器在各命令完成后因摘要字段提取错误退出；因此 Hive 总作业标记失败，但不是检查命令失败。后续最终复验见 JSON 回执。 |
| 0612 完整复验（修正 0611 记录器问题后） | h_dsh端_灵枢迭代_验证单元_0612 | Ran 509 tests in 120.349s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；main checkout 干净且基线未变。Docker 未重跑；准确输出与哈希见 JSON 回执。 |
| 完整复验（修正 0611 回执汇总问题后） | h_dsh端_灵枢迭代_验证单元_0613 | Ran 509 tests in 119.948s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 全部退出 0；main checkout 干净且基线未变。未重跑 Docker；详细摘要与哈希见 JSON 回执。 |
| 0614 完整复验 | h_dsh端_灵枢迭代_验证单元_0614 | Ran 509 tests in 125.753s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；main checkout 干净且基线未变。未重跑 Docker；明细及 stdout/stderr SHA-256 见 JSON 回执。 |
| 0615 完整复验 | h_dsh端_灵枢迭代_验证单元_0615 | Ran 509 tests in 126.166s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；main checkout 干净且基线未变。该次完整作业记录于 JSON 回执 final_full_validation。未重跑 Docker；Docker 证据仍来自 0602。 |
| 0616 完整复验（用户边界决策记录前） | h_dsh端_灵枢迭代_验证单元_0616 | Ran 509 tests in 137.243s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；main checkout 干净且基线未变。未重跑 Docker。 |
| 记录用户边界决策后的完整复验 | h_dsh端_灵枢迭代_验证单元_0617 | Ran 509 tests in 133.580s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；主 checkout 干净且基线未变。回执写入后 public guard 再扫仍为 284 并通过；未重跑 Docker。用户确认的三项边界已写入兼容矩阵，相关运行时能力仍按 BLOCK 记录。 |
| 0618 完整复验（边界文档更新后） | h_dsh端_灵枢迭代_验证单元_0618 | Ran 509 tests in 124.216s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后再次运行 public guard 仍退出 0；feature/main 基线隔离保持，main checkout 干净。未重跑 Docker；Docker 实测记录仍为 0602。 |
| 0619 完整复验（文档记录对齐前） | h_dsh端_灵枢迭代_验证单元_0619 | Ran 509 tests in 131.940s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；main checkout 干净且隔离基线未变；回执写入后 public guard 仍通过。未重跑 Docker；文档对齐后的当前完整结果见 JSON 回执 final_full_validation。 |
| 0620 完整复验（文档记录同步前） | h_dsh端_灵枢迭代_验证单元_0620 | Ran 509 tests in 126.405s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写后 public guard 仍为 284 且通过；主 checkout 干净、隔离基线未变。未重跑 Docker；Docker证据仍来自0602。 |
| 0621 完整复验（0620证据记录更新后） | h_dsh端_灵枢迭代_验证单元_0621 | Ran 509 tests in 121.602s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 仍通过；主 checkout 干净且目标基线隔离。未重跑 Docker。 |
| 0622 Docker Linux 四项合成实测复跑 | h_dsh端_灵枢迭代_验证单元_0622 | context、process kill/recovery、独立 MCP wire、官方 DSH 工具链四项全部退出 0；镜像、源/依赖输入和 stdout/stderr SHA-256 见 JSON 回执。运行负载容器无网络、非 root、只读源码、任务级临时存储；官方 DSH 依赖在独立临时容器按锁文件从公开 npm 准备并禁用生命周期脚本。没有挂载生产库、凭据、主机仓库或 Docker socket。仅验证合成环境。 |
| 0623 完整复验（Docker 证据与验证说明更新后） | h_dsh端_灵枢迭代_验证单元_0623 | Ran 509 tests in 122.927s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净且隔离基线未变。未重跑 Docker；Docker 证据见 0622。 |
| 0624 完整复验 | h_dsh端_灵枢迭代_验证单元_0624 | Ran 509 tests in 123.631s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净且隔离基线未变。未重跑 Docker；Docker 证据见 0622。 |
| 0625 完整复验 | h_dsh端_灵枢迭代_验证单元_0625 | Ran 509 tests in 127.887s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净、隔离基线未变。未重跑 Docker；四项 Docker 证据见 0622。 |
| 0626 完整复验（0625证据文档更新后） | h_dsh端_灵枢迭代_验证单元_0626 | Ran 509 tests in 125.668s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净、隔离基线未变。未重跑 Docker；四项 Docker 证据见 0622。 |
| 0627 完整复验（0625/0626记录更新后） | h_dsh端_灵枢迭代_验证单元_0627 | Ran 509 tests in 129.111s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净，隔离基线未变。未重跑 Docker；四项合成 Docker/Linux 证据见 0622。 |
| 0628 完整复验（0627证据记录更新后） | h_dsh端_灵枢迭代_验证单元_0628 | Ran 509 tests in 125.764s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净、隔离基线未变。未重跑 Docker；四项合成 Docker/Linux 证据见 0622。 |
| 0629 完整复验（Docker网络边界措辞修订后） | h_dsh端_灵枢迭代_验证单元_0629 | Ran 509 tests in 126.684s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净、隔离基线未变；Docker 0622 证据仍包含四项通过结果。 |
| 0630 完整复验（0628/0629记录更新后） | h_dsh端_灵枢迭代_验证单元_0630 | Ran 509 tests in 129.499s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净且隔离基线未变。未重跑 Docker；四项Docker实测见0622。 |
| 0631 完整复验（0630记录同步后） | h_dsh端_灵枢迭代_验证单元_0631 | Ran 509 tests in 126.053s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出 0；回执写入后 public guard 再次通过；主 checkout 干净且隔离基线未变。未重跑 Docker；四项 Docker 合成实验见 0622。 |
| 0635 新增响应回归后的首次全套 | h_dsh端_灵枢迭代_验证单元_0635 | Ran 510 tests；1项验收失败，SPECIFICATION TOOLS: FAIL，原因为冻结 context_acceptance 来源摘要漂移。检查器已确认 behavioral checks、demos、contract 摘要未变；独立聚焦 contract 测试通过。失败未记为通过。 |
| 0639 验收快照重基线后的全套 | h_dsh端_灵枢迭代_验证单元_0639 | 510项unittest为OK，但spec-tree报 changed=[context_acceptance.json]，故总门禁失败；public guard、workspace index、diff check通过。随后只按重新核对的实际SHA更新spec-tree.lock对应条目；0641随后全套通过，详见下行。 |
| 0641 新增会话边界测试前的完整基线复验 | h_dsh端_灵枢迭代_验证单元_0641 | Ran 510 tests in 120.525s，OK；SPECIFICATION TOOLS: PASS；spec-tree、public guard（284 candidates）、workspace_index、diff check 全退出0；回执写后 public guard 再通过。主 checkout 干净且隔离基线未变；Docker未重跑，四项合成 Linux 实测仍为0622。先前0635/0639失败分别保留于JSON failed_verification_history。 |
| 0644 会话 schema 回归编辑中的部分失败 | h_dsh端_灵枢迭代_验证单元_0644 | 成功增加三个 Read schema 对 caller session 字段的拒绝回归；随后 wire 编辑器因其预期输出锚点与当前源码不符而停止，MCP 负例当时尚未添加。该步没有声称验证通过；详情留在 JSON 回执 failed_verification_history。 |
| 0645 会话绑定 MCP wire 负例修复 | h_dsh端_灵枢迭代_验证单元_0645 | 根据读取到的实际代码锚添加线协议 spoof session 拒绝检查，退出0。 |
| 0646 会话定向验证与 Docker MCP 复跑 | h_dsh端_灵枢迭代_验证单元_0646 | test_contracts_v2（7项）、test_recent_window（3项）、test_session_resume（3项）均通过；Docker MCP wire 与官方 DSH 工具链均退出0。wire 明确报告 session_override=REJECTED、foreign_read=DENIED；官方工具链 PASS，模型循环和生产 NOT_RUN。 |
| 0647 会话绑定负例后的完整测试与四项 Docker/Linux 实验 | h_dsh端_灵枢迭代_验证单元_0647 | Ran 511 tests in 133.389s，OK；SPECIFICATION TOOLS、spec-tree、public guard（284 candidates）、workspace_index、diff check 均退出0；回执写后 public guard 两次通过。四项 Linux Docker 实验均退出0：MCP wire 的 session_override=REJECTED、foreign_read=DENIED；官方 DSH 工具链 PASS；production 与真实模型循环 NOT_RUN。主 checkout 干净、隔离基线未变；完整命令输出、摘要和源哈希见 docker_linux_replay_current 与 final_full_validation。 |
| 0602 Docker Linux 初始基线实测（历史） | h_dsh端_灵枢迭代_验证单元_0602 | 四个脚本全部退出 0。context 输入摘要 88693b22d8c2c2d8f6350aa2e352509be767b56eb78ea40f75c14d3a5ce10074；process 2697ea3a6fddbb00c5fb415f76c71785cfe0705dadbb0cca3ba337d5e945a2c5；MCP 675e0a02d84a61cd3345227dbed208f169de5371a80ac75b8cc057716b5f44d1；DSH pipeline 7028186c409265a97c10177a6f8d6b8d8cb41f531d20b6a66ac2664bb94f5f5b。Python 镜像 sha256:ae952e0a57138a4317b9b61caaa19a8217c2f356803f8d7e63aad08769950937；Node 镜像 sha256:64af3819f9275802414d7cdc38c27e9d82bd564dec4d4da87d008255d36c63b4。每步stdout摘要及更多运行字段见 JSON 回执。 |

历史计数注记：中间作业 h_dsh端_灵枢迭代_验证单元_0597 的聚焦组曾记录 8 项；后续将聚焦组输入收敛到调用方可见文本时移除了 1 项超出该输入范围的用例。当前 [test_degrade_guard.py](../tests/test_degrade_guard.py) 有 7 项；0602至0631记录的完整套件为509项。新增回归位于 [test_contracts_v2.py](../tests/test_contracts_v2.py)；0635/0639期间分别暴露验收摘要和 spec-tree 锁漂移，0641通过510项；新增会话绑定负例后，0647通过511项全套与四项Docker复跑。0597仅作历史记录，不代表当前测试数量。

完整回执文件：[本轮 JSON 结果与散列](<validation_receipt_current.json>)。扫描记录按时间为：0602 有 283 个候选，0603 及之后文档更新扫描均为 284 个；0602之后的 public guard 扫描均为284候选并退出0；0617记录用户边界决策后的复验通过；0618/0619/0620/0621/0623/0624/0625/0626/0627/0628/0629/0630/0631/0641/0647为历史完整复验；0635/0639失败原因如实列入JSON回执。0622 Docker/Linux 四项复跑均通过。0676–0680为本轮完整门禁与四项 Docker 复跑，0681为上一版文档更新后的 511 项复验，0684为矩阵审阅修补后的 511 项复验，0685为最终证据文档版本上的再复验；当前最新文档改动后的门禁结果以后续复验记录为准。回执 round_7_validation / round_7_post_document_check 保存逐项 stdout SHA-256；工作区索引通过，diff check 退出0（仅 Git 换行提示）。分支为 feat/lingshu-1.0-v0.11.2-compat，工作树未提交；目标 main HEAD 为 c406b629b28230288d6e322cffbe15e7a67033d0 且干净。不要将旧的 510 项测试摘要当作当前结果。

Docker 实验仅使用合成资料；未覆盖产品安装、生产持久化/断电、现用 GUI、真实模型或用户记忆。MCP/process 实验的 working_tree_changes=true 是隔离测试自身报告；Docker 只复制专用源码/规格到容器，不挂载生产库。生产与 GUI/LLM 接线均 NOT_RUN。

## 保留未决条件

- 生产运行/迁移/发布：BLOCK / NOT_RUN。
- 用户已裁定兼容验收方向，但实现仍 BLOCK：私密域采用独立标记并默认拒绝；同意能力等待宿主可验证凭据合同；人物辅助检索默认关闭，只能以唯一主体绑定和当前可见原始有效记录为证据，歧义时拒绝不扩搜。当前 1.0 尚缺私密域可信字段/旧标记映射、同意签发与撤销合同、人物证据路由；不以请求自述或默认放宽替代。
- 所有测试记录来自尚未提交的隔离工作区；提交后必须在目标提交上重跑适用门禁。
