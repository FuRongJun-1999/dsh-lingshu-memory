# 灵枢 1.0.6 · 本机版发布说明

[官方门户](https://github.com/FuRongJun-1999/dsh-memory) · [已发布版本](https://github.com/FuRongJun-1999/dsh-memory/releases) · [升级与回退](UPGRADE.md) · [下载核验与构建](TRIAL_BUILD.md)

版本号用于核对安装内容。是否已正式发布，以门户公开的版本页、工程提交和清单摘要为准。候选包只供隔离复验。门户自动生成的源码下载仅含门户文件，程序源码见工程提交和随附的 `.tar.gz`。

## 可以拿它做什么

- **记下经历，找回原话。** [个人工作台](MEMORY_ATLAS.md)把日记、图书馆和联系人放到同一张图中。打开「周报交接」查原件，看看哪条约定后来被改过。用 [工作树](WORKING.md)保存进度，依靠[日历](PLANNER.md)回看期限。
- **分清可读和已核准。** [本机授权台](LOCAL_ACCESS.md)由持有人在独立终端裁决。受管库中新写入和获准迁入的记录默认未验证，可按授权显式查阅。只有已核准、当前有效且仍可读的记录才有资格自动调阅。更正后重新核验。
- **把经验变成可复用的核验步骤。** [内置技能](EVIDENCE_SKILL.md)检查运算前提、人物和对象、发生与报告时间、单位及结果类型。例子中累计 8 件，后来新增 2 件，重复转述同一入库单只算一次。若同一单的实绩冲突，保留两份出处，暂缓给出总数。

## 从哪一份包开始

| 使用者 | 首次操作 | 使用边界 |
| --- | --- | --- |
| Windows x64 个人用户 | 核对压缩包，解压到新目录，运行灵枢，选择「进入练习」 | 桌面用个人库。练习关闭后清空。包未签名 |
| Python 3.11 以上用户 | [在全新环境装 wheel](UPGRADE.md)，核对 `python -I -B -m lingshu --version` 显示 `lingshu-memory 1.0.6` | 基础包不带外部模型。Codex 或 DSH 的 MCP 入口另装 `[codex]` 依赖 |
| DSH 集成人员 | 先执行下方隔离自检，再查[宿主接入步骤](DSH_INSTALLED.md) | 不读取现役 profile，不自动切换旧插件。实际接入还要账户授权、宿主身份和会话审批 |

```powershell
python -I -B -X utf8 -m lingshu.dsh_bridge check --dsh-root "独立验证用的 DSH 程序根目录"
```

预期 `status=PASS`、`synthetic=true`、`host=isolated`、`activation=BLOCK`。四项都要核对。它验证真实安装模块中的合成会话，不授权连接现役环境。失败时保留旧程序和配置。

**dev12 及更早用户先保留旧库。** 新版使用独立 Markdown 原件，SQLite 管理版本、索引和回执，个人库另有 `journal.json` 发布清单。完整停写备份后，只在独立副本做 [plan、apply、verify](MARKDOWN_ORIGINALS.md)。确认旧版本、撤回、来源和读权仍然一致。直接改动原件会阻断相关交付。回退时使用保留的旧程序与旧目录，切换后若已有新写入须先停写、另存和核对增量。0.12.x 用户另走[旧库迁入](MANAGED_IMPORT.md)，不要混用两条路径。

## 怎样复用一条经过检验的经验

```sh
lingshu1 skill find "盘点时累计和新增该如何对账"
lingshu1 skill show evidence-v1
lingshu1 skill check evidence-v1
```

从日记里的失败找出遗漏前提，把可核对的规则和反例写进图书馆。在新问题上先找方法和适用范围，再按[输入示例](EVIDENCE_SKILL.md)用 `skill run` 核验。遇到归属不明或前提不全时先补证。同一方法重新使用时，仍核对当次的原件、对象和时间。自检含 1 个可算案例和 5 个需阻断的案例。

过去一次[独立交接](STUDIO_EVIDENCE.md#条件化证据核验)中，接收者在限定句式下完成 10 题的 11 项核验。另 3 道自由叙述有 2 道需接收者先明确字段，1 道因材料不足暂缓。没有从任意文本自动生成和执行程序，也不会自动核准新事实。

## 怎样读中英文成绩

下表记录**研发期间、公开合成数据上的本地全卷结果**。分数属于当时的配置。未按本机版默认设置重新答题，没有官方排名或真实用户准确率结论。

| 题库和作答方式 | 实际观察 | 如何解释 |
| --- | --- | --- |
| [Ornn8 2.2 sealed1](https://github.com/Ornn8/chat-memory-benchmark/tree/0d8cde311a0d095f1e2122241294e6ac90b763e9/benchmark-2.2) · DeepSeek Flash | 优化顺序版 **60.566516 分**，宽松联想首轮 **61.945503 分** | 短 1,107 题、长 1,077 题、自然 536 探针。成本调整后加权，单位为分。前一方案自然材料最多 16,000 字符，主动召回 178/476 |
| [旧版 714 题](https://github.com/Ornn8/chat-memory-benchmark/tree/0d8cde311a0d095f1e2122241294e6ac90b763e9/datasets/natural-timegrid-20261101-v2) · DeepSeek Flash | **691/714（96.78%）**，复测 690/714 | 显式查证，含提示上限 3,200 字符。首轮发生一次合成人物私事不当披露 |
| [LongMemEval_S](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/blob/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json) · GPT-6 Luna | **281/500（56.2%）** | 从全历史找材料，3,200 字符。378 题目标会话齐，283/479 题标记原话齐 |
| [LongMemEval Oracle](https://github.com/xiaowu0162/LongMemEval/tree/9e0b455f4ef0e2ab8f2e582289761153549043fc) · GPT-6.1 Terra | **483/500（96.6%）** | 题库提供目标会话。可见作答输入最多 5,000 token。原话齐且答对 **462/500（92.4%）** |

**中文复核。** 在完整工程检出运行 `python -X utf8 -B -m scripts.replay_trial` 复算分项。按[旧卷方法](RELEASE_NOTES_1.0.6.dev11.md#离线复核)传 `--exam` 可重放 714 份材料。它不会重答或重判。历史实验选材、付费作答和公开接口的差别见[测评说明](RELEASE_NOTES_1.0.6.dev11.md#测评与复核)。

**英文复核。** 两次实验使用[早期工程源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/574b1a80d43fd9726bab0f2875b0f3c8caab8ba8)。每题冻结交付材料，答题端不看参考答案，随后用同型号的新会话按题型模板独立复核。按题号去重，对齐逐题的原话标记和判分后再求交集。Oracle 的 479 道可核题原话齐全，其中 17 道答错。其余 21 道无逐句标注，不能算作原话齐全。500 道都已见过，33 道旧错题参与改进。联合结果未达到 95% 研究目标。原答均保留，不能把正确答案归功于答后改写。

原始答卷和研究编排没有随包发布。两次英文实验使用的历史范围、模型与预算不同，不能用分差推断某个技能的单独贡献。

## 哪些承诺仍需另验

全目录为本机明文，含索引、标题和授权信息。请限制操作系统读权、云同步和备份访问。校验可发现与记录不符的原件，不能抵御有权重写整库的本机程序。撤回不等于物理擦除。发布本机包不表示取得生产运行时认证，未覆盖真实掉电、多机同步、真实账户全量迁移或日常 DSH 切换。历史验收登记只适用于其绑定的提交。
