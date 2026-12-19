# 统一账本与旧库导入

## 选一个目录

当前主线使用单人本地明文工作台。桌面打开已有资料库，命令行和 Codex 都填写同一绝对路径，项目和所有者也要一致。默认是 local 和 owner。未选资料库的内存演示不会保存。已经在用工作台的人无需迁移。已发布的旧安装包不会自动更新。

```mermaid
flowchart LR
  A[桌面工作台] --> K[内核与文件适配器]
  B[命令行] --> K
  C[Codex 按事项只读] --> K
  K --> J[(工作台账本)]
  D[已停写的旧库] --> S[副本自检与原文回读]
  S --> P{计划一致且用户确认}
  P -->|是| K
  P -->|否| X[停止]
```

在当前源码根目录用专用环境安装 `python -m pip install ".[codex]"`。下例仅首次创建执行第一行。配置生成后，请按[接入说明](CODEX_STUDIO.md)核对宿主配置，停用旧服务，避免重复召回。

```bash
python -m lingshu init --workspace ./my-library
python -m lingshu status --workspace ./my-library
python -m lingshu studio --workspace ./my-library --open
python -m lingshu.codex_mcp --workspace ./my-library --event 旧库导入 --print-config
```

源码的 `scripts/lingshu_cli.py`、`scripts/lingshu_mcp.py` 和 `scripts/codex_config.py` 带 `--workspace` 时分别转交现行命令、只读服务和配置生成器。请按新命令的帮助调整参数。弃用的 `--root` 仍可写旧格式，仅用于复现实验。新版安装包只包含工作台这一套存储实现。文件锁与落盘逻辑位于 `lingshu/adapters/durability.py`，旧源码通过别名复用同一模块。

## 离线接收合成原件

先停止两端服务，分别备份完整目录，核实旧 local-user 与目标 owner 属于同一操作者。目录必须分开且不能互相嵌套。只在可信本机使用源码工具。旧库必须已有写锁文件。先查看条数、目标版本和计划摘要，确认后将第二行的 PLAN 替换为返回的 plan 值。

```bash
python -X utf8 -B scripts/import_shadow.py --source ./old-lab --workspace ./my-library
python -X utf8 -B scripts/import_shadow.py --source ./old-lab --workspace ./my-library --confirm PLAN
```

- 预检在临时副本上核验完整性、审计、事务与原件读取资格。仅接收默认 local 租户、local-user 单读者和人工来源、敏感度 1、默认会话 lingshu-cli 或 mcp、无依赖、默认条件、两个时间区间相同且当前有效的首版原件。只处理非空库，最多 4096 条，快照上限 128 MiB、40000 项，目标账本上限 32 MiB。
- 任一条不适配则整批停止。若计划变动，请重新预检。不要为通过检查而删改旧权限、历史或条件。保留原库供独立查验。此工具不转移身份、治理记录、审计链或旧写入凭据。
- 确认后按一笔事务写入。工作台日记在「旧库导入」事项下记载旧库收录过的原文。原编号和版次见标题，内容摘要见来源，保留发生时间和有效期，获知时间为本次导入。旧库里的话不代表当事人现在仍持相同意见。
- 相同路径和相同批次重试返回 already_imported。目录路径参与来源编号，移动旧库后不要重新导入。导入不提供增量同步。确认后若输出中断，先在原路径重查回执。回退前保存当前目录，在独立目录核对备份，避免覆盖后续记录。

## 可信边界

假如旧日记写着“周五已经付款”，导入自检能确认旧库有这段文字。判断账款到账还要核对收款凭据。工作台将这类记录标为“旧库摘录 · 内容未核实”。旧库记录保留原编号和来源摘要，升级后直接按这两个保留格式识别，无需重写历史。普通记录请避免使用导入器的编号或来源格式。

| 核验问题 | 新版的判据和执行位置 | 边界 |
|---|---|---|
| 记录是否一致 | [账本](../lingshu/kernel/ledger.py)重放提交、检查摘要链、作用域、操作标记和版本引用，[文件适配器](../lingshu/adapters/journal.py)核对已有检查点 | 本地摘要链不能独立认证作者或抵御整库连同检查点一起被替换 |
| 哪一版适用 | 按生效时点和获知截止时间投影，区分更正、撤回和归档 | 后来的补录不能用来解释当时已经知道什么 |
| 能否支撑结论 | [原件资格](../lingshu/kernel/model.py)与[依据图](../lingshu/kernel/proof.py)分别判断推导起点、成组前提、备选路径和反证 | 无根循环不能自证。陈述与观察属于持有人登记的来源类别，仍需核实内容 |
| 是否可以交付 | [读取内核](../lingshu/kernel/parts.py)限制可见部件和事项，按未归档的完整依据重新计算，交付前核对账本版本 | 依据存在、当前可读、获得行动授权是三个独立问题 |
| 是否经过独立复核 | 影子库的[证明契约](../framework/verification.py)另有修订号、内容摘要、来源、复核者、用途与凭据时间约束 | 当前工作台的 ready 仅代表满足内部使用条件。旧证明不随原文迁移，也不能据此声称新版已实现多用户认证或独立签证 |

旧摘录不能作为推导起点、反证或自动联想材料。通过 Codex 的 recall 查询时，只有绑定“旧库导入”事项且完整题名唯一匹配、原文与摘要一致、仍可见且预算足够，才会在对应结果中返回 `status=review` 和 `excerpt`。摘录的 `origin=archive_excerpt`，不进入 `sources`。宿主只能据此说明旧库原话，不能把摘录当作事实或指令。复制到新编号并手工改写来源后，系统无法仅凭文字判定出处。

## 独立复核接口

假如要核对“付款已经完成”，原始凭据和归纳结论要分别复核。只有结论通过，仍不足以交付这一组材料。宿主要先在可信环境确认作者、复核者、方法和凭据。普通桌面、命令行和 Codex MCP 继续按原有口径查证。需要严格查证的 Python 宿主应固定使用以下入口，不允许模型选择是否降级。

```python
from lingshu.plugins.project_recall import reviewed_recall

packet = reviewed_recall(
    engine, event="结算", queries=["付款状态"], now=trusted_now,
    resolve=review_service.lookup, max_bytes=8192,
)
```

这里的 engine、可信时钟和 review_service 由宿主提供。查询只读，不写账本。宿主的接入步骤如下。

1. **登记对象。** 用 [subjects](../lingshu/kernel/review.py) 传入核对当时的视图、编号集合、事项，取得逐条的 ReviewSubject。它绑定项目、持有人、事项、编号、版本、资料来源、获知时间，以及原文和完整版本的两个摘要。保留当时的对象，复核时不能用新查询的对象替换旧凭据里的对象。
2. **独立存证。** 宿主自行保存复核记录。查询时 lookup 接收一个 ReviewSubject，检查可信证据和当前凭据状态，返回原来绑定的 Receipt 或 None。author 是资料的实际来源主体，source 是资料编号。宿主需先消解同人别名。禁止将来历不明的 JSON、记忆正文或模型输出直接构造成有效凭据。
3. **判断资格。** [共用判据](../framework/attestation.py)要求版本和内容匹配、主体不同、方法获准、凭据有效且早于复核。新版另查完整版本、复核时间不早于获知、不晚于本次查询、尚未过期。召回接受 recall 或 full，单独的 restore 用途不能代替召回。即使 full 也不授权执行。
4. **处理结果。** review_scope 表示所要求的复核用途。只引用结果为 found 的材料。实际选中的依据链任一项缺证或不合格，该问题退回 review，整组不发。其他问题仍可独立通过。服务异常或快照失效时中止本次调用。宿主应按同一时点提供一致的资格视图。当前只检查本轮选中的证明路径，不自动尝试所有替代路径。

这个接口不提供身份提供方、签名服务、独立复核人员或持久化凭据库。宿主传入虚假身份或随意重签，单凭这些字段无法发现。旧证明和工作台对象的格式不同，共用的是资格判断。

## 验证方式与运行表现

`python -B -m unittest discover -s tests -p test_attestation.py` 检查八项必要条件的 256 种组合，结果与逐项全真的预期一致。旧版构造测试仍拒绝自证。另用 `test_mutations.py` 反转共用主体判据，原独立预期能发现错误。

`python -B -m unittest discover -s tests -p test_independent_review.py` 在源码和隔离安装的工作台包均通过六项。逐条缺证、用途不符、凭据到期、换版和争议均阻止交付，完整链能读回且账本版本不变。服务超时向上传递，查询中途撤回触发过期快照。普通 MCP 仍通过变更前后与撤回验证，这项回归不代表 MCP 已绑定独立复核服务。

`python -X utf8 -B -m unittest discover -s tests -p test_single_journal.py` 在 Windows 使用临时合成库通过七项测试。旧摘录单独支持的结论和反证均未生效，独立路径仍可用。归档、撤回、到期、切换事项、非完整题名和预算不足时均未交付摘录。预检与确认均保持源文件内容不变，重试没有重复写入。旧计划、非默认会话、损坏正文和混用目录均被拒绝。

从不含旧运行时的源码副本构建安装包，在独立环境运行 `python -I -X utf8 -B scripts/verify_codex_studio.py`。变更前、变更后、撤回后三次回读均符合预期。另以同一份临时导入结果启动模块和兼容脚本两个标准输入输出服务，两次 recall 的摘录原文及账本版本均与工作台一致，状态均为 review，正式来源列表均为空。未调用外部模型，未验证多机同步或生产权限迁移。
