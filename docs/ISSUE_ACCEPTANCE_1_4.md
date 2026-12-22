# Issue #1–#4 验收映射（1.0）

本文件把 GitHub issue 的验收要求映射到当前 1.0 仓库的可复核证据。它区分规格/隔离证据与真实宿主能力，不把合成夹具或 CI 结果写成生产保证。

## 结论总表

| Issue | 当前判断 | 证据范围 | 仍然不能声称 |
|---|---|---|---|
| #1 记忆投毒/指令注入 | PASS（规格与隔离边界） | 正文封装、数据/控制通道分离、伪造边界拒绝和变异测试 | 真实宿主、真实 LLM 或跨进程执行面已证明安全 |
| #2 一库多写者 | PASS（隔离 shadow 状态契约） | writer_id、独立状态槽、句柄归属、过期/损坏 unknown、回执/审计归属、双进程测试 | 生产跨主机认证、接管、断电恢复或共享真实库已验收 |
| #3 规格治理与迁移 gate | PASS（机器门禁） | 验收注册表、spec/** 清单锁及前序摘要链、release gate、S0–S6 gate、变异测试 | S6 production_rollout 或 production/power 发布资格 |
| #4 UI 多语言表驱动重构 | PARTIAL，旧版验收仍阻断 | 1.0 工作台的三种语言文案与分语言检查 | 旧版 39 个操作的原始验收已通过，或当前整套页面可切换语言 |

## #1：数据面不授予指令权限

- [安全模型边界](<SECURITY_MODEL.md#L39-L43>)明确：普通网页、文件、会话片段和工具返回值按数据处理；读取、摘要匹配、来源自报或核验通过不授予执行权限。
- [统一契约](<../framework/contracts.py>)把正文封装为 untrusted_markdown，拒绝伪造控制字符和普通写入声明 instruction authority。
- [隔离接收器](<../sandbox_runtime/source_boundary.py>)只交付不可变数据帧；数据帧不能代替控制 capability。
- [功能测试](<../tests/test_source_boundary.py>)覆盖四类来源、普通写入不能取得 instruction authority、坏记录不得部分交付。
- [变异测试](<../tests/test_source_boundary_mutations.py>)覆盖控制计数、数据交付、通道分离和摘要校验的单点失效。

复核命令：`python -X utf8 -m unittest discover -s tests -p "test_source_boundary*.py" -v`；完整门禁执行 `python -X utf8 scripts/check_all.py`。

边界：这些是规格/隔离行为证据。安全模型仍明确真实宿主、真实模型、跨进程信任根和生产执行面为 NOT_RUN；因此不能把本条解释为已证明抵抗真实提示注入。

## #2：多写者状态归属

- [安全模型边界](<SECURITY_MODEL.md#L45-L51>)禁止把共享状态戳当作某个实例的健康证明，并明确生产多写者状态归属尚未验收。
- [写者状态槽](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/writer_status.py>)按 writer_id 分槽，登记句柄、所有权摘要、序号和新鲜度；同 ID 重复登记、句柄错配、过期、未来时间、损坏和槽位串换均拒绝或返回 unknown。
- [写者测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_writer_status.py>)覆盖两个写者共享根目录时的区分、所有权、过期、损坏和空身份拒绝。
- [回执/审计测试](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_writer_receipt.py>)验证原始 writer_id 穿过重放、治理和审计；缺失或篡改会失败。

复核命令：`python -X utf8 -m unittest discover -s tests -p "test_writer*.py" -v`；Linux 进程实验和完整门禁提供额外证据。

边界：1.0 只对隔离 shadow 运行时声明上述契约，不宣称未经实例认证、接管或跨主机核验的一库多写者生产部署。

## #3：机器验收、规格锁和迁移 gate

- [验收状态](<../spec/acceptance.status.json>)是机器可读的 C01–C10/R01–R09 注册表；[release gate](<../scripts/release_gate.py>)拒绝无证据 PASS，并阻止未完成义务打 release marker。
- [完整 spec 树锁](<../scripts/spec_tree.py>)逐项 hash spec/**；[spec-tree lock](<../scripts/spec-tree.lock.json>)记录文件清单、SHA-256、前序摘要和变更理由；[前序反例](<../tests/test_spec_tree.py>)对缺失、篡改和降级到旧格式报错。
- [迁移 gate](<../scripts/migration_gate.py>)执行 S0–S6；S3/S4/S5 只使用固定合成夹具，S6 明确返回 BLOCK。
- [门禁测试](<../tests/test_release_gate.py>)、[验收变异测试](<../tests/test_acceptance_mutations.py>)和迁移测试覆盖错误状态、证据漂移、跳过测试和 gate 变异。

复核命令：`python -X utf8 scripts/release_gate.py`、`python -X utf8 scripts/spec_tree.py`、`python -X utf8 scripts/migration_gate.py`，以及完整 `python -X utf8 scripts/check_all.py`。

边界：production、power 和 S6 production_rollout 仍由门禁报告 BLOCK/NOT_RUN；本条证明机器判定存在，不证明生产发布资格。

## #4 工作台界面文案

当前试行版在 [工作台文案表](<../lingshu/studio/locale.js>) 登记中文、英文和俄文。原验收时每份表 137 项，加入检索核对后每份 179 项。

| 界面 | 每种语言的条目 | 用法 |
|---|---|---|
| [工作台](<../lingshu/studio/app.js>) | 63 个错误提示、14 个视图、13 个类别、5 个来源、23 个状态、3 个留存标记 | 只按固定编号取词。插件自己提供的标签仍由插件决定。 |
| [记一笔与操作确认](<../lingshu/studio/forms.js>) | 10 个操作说明、4 个确认问题、5 个按钮 | 调用方可给确认框单独指定语言。标题永远沿用记忆原文。 |
| 记一笔与[预算复核](<../lingshu/studio/reading.js>) | 5 个参数说明 | 说明依据分组、费用估计、用途计费、搜索上限和对象条件。 |
| [检索与例外](<../lingshu/studio/recall.js>) | 34 个提示、计数及操作标签 | 显示条件、复核原因、来源数和预算。 |

工作台默认使用中文。页面没有全局切换按钮。正文、备注、用户标签和回执原文不送入文案表。未列出的页面文字仍为中文。

### 怎样增加一种语言

1. 在 `createLocales` 的数据列表末尾新增一个完整条目，填入语言代号和十一组文案。顺序取自列表，第一项同时给出默认值和未知语言的回退值。重复代号、缺键或空白译文会在载入时报告错误。
2. 在组件中用 `locales.select('en').parameters.paths` 读取英文分组说明。表单与预算面板可以传入 `helpLanguage`，仅改变帮助文字。确认框可传入第三个参数指定语言。切换局部文案不改资料库和其他页面。
3. 安装 Playwright 和 Chromium 后运行 `python -X utf8 -B scripts/studio_browser.py -k locale`。[浏览器验收](<../scripts/studio_browser.py>) 逐语种对照独立键表，检查缺项、未知语言、第四种模拟语言、中文画面与原文保留。安装包与服务的资源清单都必须包含文案模块。

### 为什么仍保留 #4

[原议题](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/4) 的验收对象是另一套界面。上游 [#998](https://github.com/FuRongJun-1999/dsh-memory/pull/998) 关闭后，由 [#1088](https://github.com/FuRongJun-1999/dsh-memory/pull/1088) 合入俄语支持。按上游提交 `66044ba` 复核，仍有三项差异。

- [旧界面的语言选择](https://github.com/FuRongJun-1999/dsh-memory/blob/66044ba2e253117c27cbd7706f184d853d98c95d/ui/minimal/payload/web/app.js#L594-L685) 已共用默认值，但仍有七处语言常量比较，[旧测试](https://github.com/FuRongJun-1999/dsh-memory/blob/66044ba2e253117c27cbd7706f184d853d98c95d/test/ui-locale.test.ts#L134) 还要求特定三元表达式。
- [参数说明](https://github.com/FuRongJun-1999/dsh-memory/blob/66044ba2e253117c27cbd7706f184d853d98c95d/ui/minimal/payload/web/app.js#L1217) 现在直接来自字段描述。该路径尚未按语言选择参数译文。
- 按 [旧版测试清单](https://github.com/FuRongJun-1999/dsh-memory/blob/66044ba2e253117c27cbd7706f184d853d98c95d/test/ui-i18n-op-coverage.test.ts#L12-L23) 分别检查两个操作表，英、俄两表都含全部 39 个指定操作。但旧测试仍在整份脚本中查找，单独删去某一语种的操作可能漏检。

本仓没有上述旧界面、操作表与测试。另在固定提交的临时副本中做了原型对照。逐次删除英文和俄文的一个操作译名时，旧检查漏掉了全部 78 次缺失。改成逐语种核对后，中、英、俄共 117 次删除都触发失败。独立原型还复核了 10 个字段译文、语言按钮和第四种模拟语言。这些结果仅适用于该临时副本，未将原型合入上游。1.0 现有界面的验收仅覆盖表中项目。

## 关闭规则

- #1、#2：按原议题允许的边界声明处理；隔离回归只提供补充证据，生产和真实宿主不视为通过。
- #3：检查器及前序反例、全量门禁和候选提交的 PR CI 通过后关闭；生产门禁不变。
- #4：保留 open，直到 UI 源码和对应测试可得并通过验收。
