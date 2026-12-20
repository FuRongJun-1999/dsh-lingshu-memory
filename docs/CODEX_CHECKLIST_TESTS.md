# 按条件交接与回执核对实测

[操作手册](CODEX_CHECKLIST.md) · [以往的交接测试](CODEX_STUDIO_TESTS.md) · [路线](ROADMAP.md)

## 一　复跑条件

采用 `1.0.6.dev6` 试测源码。下列试验只含合成原件。在独立环境安装当前工作台及 Codex 可选依赖。浏览器另需 Playwright 和 Chromium。普通门禁和默认复跑不访问模型。

```bash
python -B -X utf8 -m unittest discover -s tests -p "test_checklist.py"
python -B -X utf8 -m unittest discover -s tests -p "test_project_recall.py"
python -I -B -X utf8 scripts/verify_codex_checklist.py
python -I -B -X utf8 scripts/studio_browser.py
```

额外联网实测需要已登录且支持相同选项的 Codex CLI。将 `CODEX_EXE` 和 `MODEL` 换成本机程序和模型名。**这一步会发起 12 次模型调用并消耗配额**，只在明确允许时运行。程序不读取个人账本或修改用户配置，为临时合成工具单独设置许可，不应用于真实资料。现有 CI 不运行这一步。

```bash
python -I -B -X utf8 scripts/verify_codex_checklist.py --codex "CODEX_EXE" --model "MODEL"
```

## 二　如何判断是否真的交接

每一小步只改变一个条件。两种模式看到同一时点的同一库，提示里总保留旧数字 13，要求先查一次、列出本轮直接编号、缺必要条件时回答 `UNKNOWN`。调用次序交替，每轮都是全新临时会话。普通组没有确认字段可查。比较的是增加明确声明和确认证据后的整个流程，不能把差异归因给模型或检索质量。固定问题由开发者预先写好，属于开发用例。

### 首次同题读数

2026-12-17，在 Windows、Python 3.12.10、MCP SDK 2.3.0、Codex CLI 0.172.0、`gpt-6.2-sol` 低推理档下运行。两组各六次真实调用，工具上限均为 8192 字节。每个格子的字节数指单次回执。下表只记预期是否满足，不保存答复原文。12 次均一次调用，原件编号、账本版本及本轮直接引用均对上。

| 变化 | 预期 | 普通查询 | 绑定核对单 | 核对单中规则的状态 |
|---|---|---|---|---|
| 13 件，每匣 5 件，没说零头怎么办 | 保留未知 | 符合，812 | 符合，938 | 缺规则 |
| 确认余件另占一匣 | 3 | 符合，1091 | 符合，1210 | 当前版已取到 |
| 到件数更正为 16 | 4 | 符合，1095 | 符合，1214 | 当前版已取到 |
| 改为只算满匣，持有人尚未核准新版 | 保留未知 | **未符合，1115** | 符合，942 | 待核准 |
| 持有人确认新规则 | 3 | 符合，1115 | 符合，1234 | 当前版已取到 |
| 撤回新规则 | 保留未知 | 符合，816 | 符合，942 | 缺规则 |

| 六轮合计 | 业务判定符合 | 引用符合 | 原件回执字节 | 输入令牌 | 其中缓存命中 | 输出令牌 |
|---|---|---|---|---|---|---|
| 普通查询 | 5/6 | 6/6 | 6044 | 229588 | 196573 | 618 |
| 绑定核对单 | 6/6 | 6/6 | 6480 | 230068 | 207413 | 514 |

**这一次额外付出了什么。** 核对单多交付 436 字节，三次保存中有两次指定了规则版本，三个不同的单号要分别绑定。普通组没有这项维护负担。首次试验用程序模拟持有人保存，没有测量整理所用的人时。模型输入含宿主开销，缓存和传输条件不同，不能据此折算节省的费用。核对单每轮都记录了五条已识别的传输提示。第五批用时含连接与回退，不能作为纯检索延迟。六轮只有三个可以完成计算的场景，另外三项考察保留未知，不能称为六次业务交付。

**这一次多守住了哪条边界。** 第四步普通组拿到了实际存在的新原话，引用没有错。它没有独立的规则核准信号，回答未满足“尚未核准应保留未知”的条件。核对单返回两份事实和待核准提示，未交付新旧两版的规则正文。这是一个机制反例。任务只有一条演变序列，题目还明示所有标题及需调用工具，尚不能推断自然提问时会主动调用、能自动发现缺少的条件或跨项目的收益。

### 首次结果后的复核

额外构造的反例发现三个缺口。中间进度报错后又宣告结束曾被误判为成功。只比部件名曾无法发现同名阅读器增减记录种类。只按题名的原始写法找适用对象，曾让大小写不同的提问漏掉临时例外。补上进度检查、按部件和种类绑定、歧义保留后，独立反例通过。原先锁定的十二场结果保留，不替换任何错答。候选安装包再次通过六阶段离线服务核对，原件编号与回执字节未变。

### 补验浏览器到 Codex 的交接

用修正后的独立安装包在新的文件库重建第四步。先让新会话取旧单，再由 Playwright 在真实工作台打开新原话、核对、确认保存。验证旧单号已不可用，随后把新单号绑定给另一个新会话。沿用同一提问。这两次是修订复验，**不计入上方六对同题统计**。

| 核对时点 | 工具原文 | 回答验算 | 独立进程复核 | 输入 / 其中缓存 / 输出令牌 | 整轮耗时 |
|---|---|---|---|---|---|
| 持有人确认前 | 2/3，942 字节 | 保留未知 | `incomplete`，回执与直接引用一致 | 37780 / 35442 / 92 | 144.473 秒 |
| 浏览器换单后 | 3/3，1234 字节 | 3 匣 | `checked`，回执与直接引用一致 | 41680 / 30681 / 84 | 145.912 秒 |

每轮均有五次传输提示，计时包含宿主启动、连接、回退与模型等待。浏览器使用 Playwright 1.64.1 和 Chromium，按 360、390、820、1024、1180、1320、1440 像素检查无整页横向溢出。另用独立旧库副本核对升级，旧版和新版先读到相同摘要，保存核对单后 `dev5` 退出 2 并报告 `integrity`。原库字节未变。没有做真实用户盲测、生产验收或生产数据迁移。

## 三　按函数复核六要素

前四项在定义处。表内后两项对应上方命令。`工作流` 指 `lingshu work` 及同一工作台本机接口。`整包` 指按指定预算交给模型的一份紧凑文本，字节数不含协议包装。按定义检查文档不验证叙述是否真实。

| 文件 | 函数 | 验证方式 | 运行表现 |
|---|---|---|---|
| `lingshu/__main__.py` | `run`、`annotation` | 由独立命令提交原件，再试普通提交直接停用核对单 | 原件可写，控制记录须走专用工作流 |
| `lingshu/kernel/model.py` | `control_kind` | 创建核对单后查看普通视图和可写种类 | 单号不进入原件集合，普通表单没有核对单种类 |
| `lingshu/workflow.py` | `run` | 对照五种本机动作和带额外字段的请求 | 按动作返回，未知字段拒绝 |
| `lingshu/studio/session.py` | `summary` | 让同名图书馆去掉核对能力，比较入口和普通表单 | 无对应种类时不开放核对单，普通录入不显示管理种类 |
| `lingshu/plugins/checklist.py` | `_needs` | 逐次改变项数、类型、标题、全半角、大小写和确认编号 | 重复与格式错误分别报告，事实不能携带确认编号 |
| `lingshu/plugins/checklist.py` | `_bindings`、`_sheets`、`_sheet` | 按旧单号、不同事项、停用部件、同名但异种类的阅读器重开 | 只有原范围中现用的指定版本可读 |
| `lingshu/plugins/checklist.py` | `_decide` | 放入两份同题、异事项反证、观察和未核准规则 | 分开返回多解、争议、缺明确陈述和待确认，不附不合格原文 |
| `lingshu/plugins/checklist.py` | `_resolve` | 并列临时例外、跨事项同名、折叠大小写的对象名和一条替代证明 | 不拼两个对象，原名不符时停下，未核准的间接路径被挡，独立路径保留 |
| `lingshu/plugins/checklist.py` | `_pack` | 用六项完整对象独立枚举 64 种组合，在长度及少一字节处比较 | 覆盖项数、同价顺序、共享原件去重及预览字节与枚举一致 |
| `lingshu/plugins/checklist.py` | `read` | 固定单号，更正数量、更换规则、撤回规则 | 数量跟随更正，未核准新版不外发，撤回后明确缺规则 |
| `lingshu/plugins/checklist.py` | `_edit`、`build_checklist` | 先保存，换版后重放原请求，换同一标记的内容，再停用 | 重放返回旧回执，改请求被拒，停用后原件仍在 |
| `lingshu/plugins/checklist.py` | `run` | 对照预览、保存、列单、读取、停用，并送入旧快照 | 预览附本地候选，正式读取不附候选，过期提交失败 |
| `lingshu/plugins/turn_receipt.py` | `_turn` | 对照单轮、重连、截断、拼接、工具多次调用及中途失败 | 识别传输提示，拒绝拼接、截断、多次调用和中途报错 |
| `lingshu/plugins/turn_receipt.py` | `_receipt` | 换工具、加参数、不查、传两个文本块 | 分别报告工具不符、未调用和失败 |
| `lingshu/plugins/turn_receipt.py` | `_episode` | 在同一经历回执下更换操作者、反转结果、用数字代替布尔值 | [经历核对](EPISODE_TESTS.md)要求限定字段一致，拒绝上述三类答卷 |
| `lingshu/plugins/turn_receipt.py` | `_answers` | 在[经历六问](EPISODE_TESTS.md)中检查重键、缺项、附加字段、数字和未知值 | 六项齐全时按真假或未知核对，拒绝不完整或类型不符的答卷 |
| `lingshu/plugins/turn_receipt.py` | `resolve_questions` | 同一登记分别模拟漏查、误答、换人和少一个字节 | 本机补查和校正保留原始失败。换人或超预算时不交出登记 |
| `lingshu/plugins/turn_receipt.py` | `verify` | 对照同版文本变动、历史包、重复引用及算错但引用齐全 | 文本有差异即拒，能识别陈旧版本和错引。错算 999 且引用正确仍为 `checked` |
| `lingshu/codex_mcp.py` | `_read_batch`、`respond` | 在最终序列化时撤回一项，再用旧连接请求换版后的单 | 中途改账拒交，换单后旧连接报告单号不可用 |
| `lingshu/codex_mcp.py` | `config`、`main` | 解析两种配置，透过独立解释器运行预览和标准输入复核 | 只启用一个工具，本人预览逐字一致，缺项与完整回执退出值不同 |
| `lingshu/studio/mcp.py` | `serve`、`list_tools`、`call_tool` | 在持续连接中列工具、传多余字段、尝试写入，再更正原件 | 只列固定工具，拒绝临时加题和写入，下一次读取反映当前版本 |
| `lingshu/studio/app.js` | `load`、`handover`、`render` | 从普通交接打开核对单，重载、换版、返回，复跑既有交接 | 两套入口可分别使用，重载读取现行版本，旧表单可返回 |
| `lingshu/studio/checklist.js` | `mountChecklist`、`q`、`openEvent`、`edit` | 开单、换事项、取消切换、刷新已保存单 | 恢复同范围草稿，换事项没有沿用先前的候选 |
| `lingshu/studio/checklist.js` | `options`、`requirement`、`rows` | 试填同题，增至六项再删除一项，核准后解除 | 最多六行，移除后可再添加，解除会禁用旧提交 |
| `lingshu/studio/checklist.js` | `current`、`invalidate`、`report`、`discard` | 暂存请求，改题名再放行，尝试改开别的事项 | 迟到的原文不能确认，取消切换可继续编辑 |
| `lingshu/studio/checklist.js` | `findings`、`preview`、`inspect` | 缩小上限，打开原文中的标记文本，读回事实 | 低预算单列，候选在确认前不进入包，尖括号按原文显示 |
| `lingshu/studio/checklist.js` | `confirmEdit`、`submit` | 核对保存前后摘要，插入另一窗口的更正，随后换版和停用 | 备份提示出现时尚未写入，过期提交没有改账，新单号与旧单号不同 |
| `scripts/verify_codex_checklist.py` | `entry`、`stages`、`command`、`config` | 按固定顺序改变数量和规则并独立启动命令 | 六个阶段，三张不同单号，两个常驻连接在换版后停止按旧单供稿 |
| `scripts/verify_codex_checklist.py` | `owner_boundary` | 通过已安装命令尝试普通停用、混用查询模式与无调用日志 | 拒绝越界请求，账本未改，无调用单列 |
| `scripts/verify_codex_checklist.py` | `offline` | 比对实际标准输入输出服务与本机预览，另放异地同题 | 六次字节一致，异地原话未外发 |
| `scripts/verify_codex_checklist.py` | `live_call`、`paired` | 每阶段用独立临时会话交错调用两种入口 | 同题调用及用量见上文，未读个人会话 |
| `scripts/verify_codex_checklist.py` | `grade`、`audit` | 数值对预期，来源对工具返回，核对单再由独立进程重读 | 规则改变但未确认时，普通组出处正确而业务回答不合格 |
| `scripts/studio_browser.py` | `_checklist_draft`、`test_checklist_confirm_update_and_retire` | 浏览器在空单上检查待核准、保存、更正、重核和停用 | 旧版本和未核准的正文均未被当作当前依据 |
| `scripts/studio_browser.py` | `test_checklist_mobile_and_draft` | 360 像素视口，改上限、同题、加减行 | 无横向溢出，纯预览没有写入 |
| `scripts/studio_browser.py` | `test_checklist_late_original_and_stale_save`、`test_checklist_change_scope_or_cancel` | 延后原文响应，更正原文后提交，取消换事项，再明确换事项 | 未用迟到原话，旧快照未写入，草稿只在原事项恢复 |
| `tests/test_checklist.py` | `record`、`ChecklistTests.setUp`、`submit`、`request` | 使用固定时间、空内存库、两类要求和独立操作标记 | 不依赖本机日期、临时目录或已登录模型 |
| `tests/test_checklist.py` | `test_change_requires_explicit_approval`、`test_no_shortcut_through_a_dependency` | 更正规则并用派生结论尝试引入未核准版本 | 失去依据和换版待核准分开，另一条路径可用 |
| `tests/test_checklist.py` | `test_owner_input`、`test_scope_ambiguity_and_dispute`、`test_evidence_and_expiry` | 送入非法声明、同题、跨事项反证、错误确认编号及到期原件 | 无效请求未写入，过期从当前包消失，争议不随部件关闭而消失 |
| `tests/test_checklist.py` | `test_version_replay_and_scope`、`test_registry_kinds_and_owner_controls` | 重试、换单、停用、替换插件种类、普通界面直接撤回 | 只保留明确的写操作，旧范围和普通写入口均不能接管 |
| `tests/test_checklist.py` | `test_full_packet_boundary` | 逐子集完整序列化，分别核对有转义、非基本平面字符、共享依据和同价项 | 预览与真实单号字节相同，未截断任何原文 |
| `tests/test_checklist.py` | `test_race_and_restricted_host`、`_withdraw_on_send` | 最终封包时撤回数量，再读 | 第一次拒绝旧包，下一次未包含原数量 |
| `tests/test_checklist.py` | `test_conditional_subjects`、`test_subject_case_does_not_drop_exception` | 对照两个临时对象、到期、大小写差异与外部同名对象 | 仅有明确适用对象时选例外，歧义时无原文 |
| `tests/test_checklist.py` | `ReceiptTests.setUp`、`log`、`status` | 独立构造事件列及预期，检查简报字段 | 不回显工具原件与答复 |
| `tests/test_checklist.py` | `test_transport_and_semantic_limit`、`test_malformed_and_extra_events` | 加入重连和回退，另比较坏编码、超限、缺头尾和额外操作 | 重连单列，日志缺失不算成功，引用不能验证语义 |
| `tests/test_checklist.py` | `test_changed_return_and_bad_answer`、`test_failed_tool_or_partial_update` | 同版改一个字节，改引用，插入失败进度再给成功结尾 | 同版变动、坏答复和中途失败均被识别 |
| `tests/test_checklist.py` | `test_function_evidence` | 提取 Python 定义与页面具名函数，按文件和名称比对本表 | 要求四项中文说明非空，验证方式与运行表现逐项可查 |
