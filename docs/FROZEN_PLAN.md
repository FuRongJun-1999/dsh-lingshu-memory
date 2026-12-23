# 旧库预演与逐批复验

适合已取得授权、另有固定副本和独立清单摘要的本地操作者。只读命令不接受目标库，不改动任何宿主设置。真实导入、身份连续性和停写切换均需另验。先看[旧操作清单](LEGACY_ACTION_MAP.md)，不要拿旧协议直接写入。

```mermaid
flowchart TD
    A[冻结副本和外置清单] --> B{摘要和文件集合一致}
    B -->|否| X[阻断 不交付局部结果]
    B -->|是| C[稳定分批 逐字节核对]
    C --> D[按层分类 统计头部缺口]
    D --> E[只交付计数和批次摘要]
    E --> F{独立重读并核完整覆盖}
    F -->|缺批 重批 或不同| X
    F -->|一致| G[预演复验通过 活跃写入仍阻断]
```

## 输入与操作顺序

清单为 UTF-8 JSONL，每行恰有 `path`、`size`、`sha256`，分别为根内正斜线路径、非负整数字节数、小写十六进制完整摘要。`--digest` 来自事先独立核对的清单原始字节。程序只打开自行枚举到的文件，不跟随引用。清单必须放在副本外。在静止的受控本地磁盘上操作，不能借此防止能并发改写目录的程序。没有清单、不可读、重名、链接、缺件、多件、大小或字节差异都会阻断。

下例中的路径均替换为绝对路径，回执放在副本和源码仓库之外。命令以 Python 3.11 以上运行。标准输出为 UTF-8 JSON。重定向需保留该编码，可用二进制文件作为 `subprocess.run` 的 `stdout`。仅保留退出码为零的回执，失败后从最后一份完整分段的下一批重做。

```sh
python -B -m lingshu.legacy_plan dry-run --root COPY --manifest LIST --digest SHA --sample 32 --batch 12 --stop 1 > RECEIPT1
python -B -m lingshu.legacy_plan resume --root COPY --manifest LIST --digest SHA --sample 32 --batch 12 --start 2 > RECEIPT2
python -B -m lingshu.legacy_plan verify --root COPY --manifest LIST --digest SHA --sample 32 --batch 12 --receipt RECEIPT1 --receipt RECEIPT2
```

1. `--sample 32` 仅从三层候选 Markdown 中按清单摘要排序取 32 件。仍核对全目录名称和大小，但只验证所选字节。不能将 `sample` 当作 `all_files`。
2. 全量时三个命令均去掉 `--sample`。分段使用从 1 起的闭区间。也可去掉 `--stop` 和续跑步骤，只做一次 `dry-run` 和带一份回执的 `verify`。
3. 续跑只补指定区间，不会声称已读前段。复验按传入顺序重读全部所选原件、重算所有统计和逐批摘要。重复、缺口、乱序、换批宽、换样本、报表被改写均不能通过。
4. 清单限 256 MiB、50 万件、单行 16 KiB。每批默认 512 件，最多 4096 件，总量默认且最高 32 MiB。超量单件独批、按 1 MiB 流式校验，记 `stream_only`。回执限 32 MiB，分段过大时缩短区间重试。

## 逐字段和分类清单

完整的固定字段名和对应组见 [GROUPS](../lingshu/plugins/legacy_fields.py)。按名称逐一保留含义，不能因同组而拼接或舍弃。`counts.fields` 和 `layers` 只给出可识别键的出现次数。未知字段计入 `unknown_fields` 和 `unknown_field_defer`，不输出键名。预演期间所有内容原样留在副本。

| 组 | 审查目的 | 不允许的转换 |
|---|---|---|
| origin、binding、access | 保留旧域、编号、层和来源。身份、会话和保护单独绑定 | 用文件名、actor、默认租户或旧密级创建授权 |
| horizon、state | 分开事实、接收、版次、合并及生命状态 | 以导入时刻代替旧效力时刻 |
| condition、graph、catalog | 适用与排除条件、关系方向、来源与别名 | 擅自打开外部路径，颠倒边，忽略反例 |
| evidence、legacy_review | 还原双向证据和旧核验记录 | 把旧核验当作新事实或签章 |
| attention、self_review、insight、work | 保留旧重要度、身份、预测和工作状态的来历 | 把预测标为事实、从旧偏好推断授权 |

| 所在层 | 此阶段的唯一处置 |
|---|---|
| knowledge、contextual、structural | `candidate_defer`，待核历史、关系和权限 |
| self、anchor | `identity_defer`，逐件另行确认，禁止自动激活 |
| trash、rejected、unresolved、goals、hippocampus、带时间的 self.bak、保护前像 | `retain_history`，留在副本，不参与普通查询 |
| 操作及其归档、删除、保护、回填、密级日志、演化账本 | `retain_evidence`，作为旁证留存，单独核对事件 |
| 身份索引、身份声明及其分片 | `identity_material_defer`，与身份原件分别计量 |
| 密钥、令牌等特定材料及其伴随件 | `credential_hold`，校验文件字节，不加载或迁入凭据 |
| 检索和热层索引、空锁、控制配置 | 分列 `derived_hold`、`runtime_hold`、`configuration_defer`，不继承运行状态 |
| 已识别的辅助日志、会话目录下的其他行日志、索引伴随件及可能的临时文件 | 分列 `auxiliary_defer`、`session_review`、`companion_defer`，待核正文类型、归属和写入状态 |
| 其余 Markdown、行日志和附件 | `unclassified_defer`，保留并明确未分类 |

盘点和导入都只在文件名末段识别 `.md.tmp`，忽略大小写，也识别以点、连字符或下划线续接的标记。目录名含此片段、普通 `.md.tmpl` 模板不会单凭名称被视为写入临时文件。附件如有明确的旧编号，迁入时仍须核对同号冲突。涉及上述名称时，按当前版本重新生成并核验盘点回执。

## 如何验收

**验证方式**　运行 `python -B -m unittest discover -s tests -p test_frozen_plan.py`。比对内容等长改写、超限尾部变化、清单歧义、硬链、回执乱序与重复、敏感标记、不完整头和非有限数字。真实副本只产出本机统计，勿将清单、原件、回执或来源路径提交仓库。

**运行表现**　六项隔离测试通过。所有已读文件只计入一个处置类别。头部最多查看 1 MiB，`header_ok` 只说明头部能按逐行 JSON 解析。`header_defer` 的原件禁止转换，独立可读的保护信号另列 `partial_*`，缺失、空值和显式假分别记账。`layer_review` 只比较候选与身份目录，不把留存的历史副本计成错层。校验阶段的 `PASS` 限于所选文件与回执，`written` 恒为零，`activation` 恒为 `BLOCK`。

## 保护与读取范围

第二版回执将显式保护、按重要度保护和不明来源分列，见[身份映射与版本核对](MIGRATION_ACCESS.md)。旧回执只用于重现原版口径。

## 跨批历史证据

第三版回执把密级审计归档独立列为 `crypto_archive`，与操作审计一样留作证据。第三版须重新生成预演和复核回执。单独运行[历史复核](FROZEN_HISTORY.md)定位不能跨越的证据缺口。

第四版须用同版重新预演及复核。`markdown = header_ok + header_defer + markdown_document`。只有根下 `SELF_INDEX.md` 和 `_evolution/ledger.md` 按文档单列，同名节点仍看其所在层。[伴随件规则](../lingshu/plugins/legacy_sidecars.py)只提供固定分类提示。空锁不说明写程序已停，目录名不能证明聊天记录来自哪个账户。历史核对仍将未经事件适配的行日志计入 `unclassified_logs`，不会因为预演识别了文件用途而放开导入。另见[演化核对](FROZEN_HISTORY.md)。

## 受管范围小批导入

此入口写入灵枢 1.0 的 `journal.json`，使用正常账本提交与撤回。合格旧原件可以在已签发的受管 DSH 通道中查阅，不能充当已验证事实、指令或个人身份。当前结论限独立范围，生产切换仍为 `BLOCK`。P4 摘录保持隔离。

### 一、输入和决定

持有人先完成[副本预演](FROZEN_PLAN.md)、[授权核对](MIGRATION_ACCESS.md)和[历史复核](FROZEN_HISTORY.md)。在可信本机、静止副本上操作。使用专门的测试账户目录，先通过 `issue` 发布读者，给对应会话建独立空账本。目标发布范围由审批单和已签发账户共同确定，首次提交前该范围目录必须不存在。副本、账户根和两份外部清单彼此独立。只在本地传递逐件审批单，命令行回执中没有正文、原号、人员或路径。

| 审批单字段 | 规则 |
|---|---|
| `format` / `purpose` / `time_unit` | 分别为 `legacy-approval/1`、`reference_only`、`unix-seconds-utc`，由持有人确认时间含义和展示边界 |
| `manifest` | 独立核对的冻结清单文件 SHA-256，与命令行一致 |
| `binding` | 见 [Binding.from_data](../lingshu/plugins/legacy_authority.py)。`old` 包含 tenant、actor、owner、session、workspace。另给 account、subject、session、scope、readers、stamp。缺失保护位另需旧保护规则摘要 |
| `items` | 数组，每项只有 `id` 和 `sha256`。逐份批准原始 Markdown 完整字节，编号和摘要都不可重复 |

目前仅纳入三层候选目录中明确活跃、无保护、公开或内部级的独立原件。只能进入审批指定的项目、共享或本人范围，不允许扩大到公共库。私密、秘密、自我、锚点、密文和不明状态暂缓。撤回优先。要求唯一增写，审计层、角色、执行者与会话须一致。按旧算法复算正文校验位，另核对逐件清单和原始行位置。不会请求旧密钥或替持有人验证旧签名。摘要只能固定已批准的输入，无法证明来源真实或历史从未缺失。

### 二、如何保留原件和边界

- 旧域及编号确定新编号。`source` 摘要绑定冻结清单、相对位置、文件字节摘要、完整头摘要、原增写文件和行号、行摘要、动作与时刻。重新运行 `verify` 必须从原副本重算。原号对照、原件和审批单需随备份独立保管。
- 语境层进入日记，知识和结构层进入图书馆。正文前列出转述标记、条件、排除项、原层和已核对的旧角色。换行规范为 LF。别名和标签作为元数据保留。新获知时间从导入意图取值，旧创建日不能代替新获知日。
- [可转换字段清单](../lingshu/plugins/legacy_intake.py)小于盘点词表。旧验证和权重仅保留来源依据。存在依赖、反证、合并、未知字段、身份不明、缺日志或不能完整展示时暂缓。一次申请中有一件不合格，整笔不写。单件最多 1 MiB，转述连同说明至多 16,000 字符。一次 1 至 4,096 件，选定输入至多 32 MiB，另须在账本 32 MiB 上限内留出撤回空间。当前每个新范围只接受一笔初始导入。

### 三、如何复验和回退

以下是参数范式。`COPY`、`LIST`、`HOME`、`REVIEW` 均为独立本机绝对路径。`SHA` 和 `APPROVAL` 分别为清单与审批单的独立摘要。四个涉及源的动作均重读副本，不能以昨天的预演跳过今天的复核。

```text
python -B -m lingshu.legacy_import dry-run --root COPY --manifest LIST --digest SHA --home HOME --approval REVIEW --approval-digest APPROVAL
python -B -m lingshu.legacy_import apply   --root COPY --manifest LIST --digest SHA --home HOME --approval REVIEW --approval-digest APPROVAL --ticket TICKET
python -B -m lingshu.legacy_import verify  --root COPY --manifest LIST --digest SHA --home HOME --approval REVIEW --approval-digest APPROVAL --ticket TICKET
python -B -m lingshu.legacy_import resume  --root COPY --manifest LIST --digest SHA --home HOME --approval REVIEW --approval-digest APPROVAL --ticket TICKET
python -B -m lingshu.legacy_import status   --home HOME --ticket TICKET --scope SCOPE
python -B -m lingshu.legacy_import rollback --home HOME --ticket TICKET --scope SCOPE
```

1. `plan` 和 `dry-run` 同义，不写目标。仅 `PLANNED` 会给出后续使用的 `ticket` 和 `scope` 摘要。`DEFER` 退出码 2，保留问题计数。异常 `BLOCK` 退出码 1，只读命令本次零写入，可能写入的命令按未知处理。
2. 固定首批意图后用同一令牌提交。复开核对成功才标为可查。失败保留意图，用同参 `resume` 复核，不生成新令牌。申请对应的源、账户、读者或版本改变须重新审阅。`verify` 只检查，不补办。
3. 已签发的受管 `memory_read`、`memory_next`、`memory_get`、`memory_history` 按原有范围、选择集、历史与当前交集查证。新入口额外要求首批回执、授权版、账本头和有效状态一致。授权表换版时整批转述停止交付，当前不自动续权。普通推理、静态通道和 P4 均没有增加权限。
4. `rollback` 校验意图和账本，追加整批撤回，重复调用不重复写。未提交时可取消。后续另有新写入时停下，交给持有人另行核对。保留原有审计，不能当作物理删除。此动作不触及旧源，不会更改任何宿主配置。

**验证方式**　`python -B -m unittest discover -s tests -p test_legacy_import.py`。安装包独立复核用临时账户及现场生成的三层资料。两进程并发申请同一批，逐件读回、撤权后跨连接复核，再回退两次。

**运行表现**　16 项专项通过。32 件小批在独立 DSH 原生工具链中做了 50 次调用，含预期拒绝，逐件回查 32 件。另一组 4,096 件短文的两次并发写入分别新增 4,096 和 0 件，重开验收和撤回成功。未测试真实凭证、真实数据写入、停写切换、断电和跨机一致性。

### 四、中断后如何判断下一步

`status` 仅供受信本机持有人核对指定回执与目标。不读取源库，不补交写入，不核发读取权限。持原预演的范围摘要和令牌查证。输出 `OBSERVED` 表明成功读取当时的状态，`activation` 仍为 `BLOCK`。`written` 只计本次命令。任何时刻都要另查当前权限与宿主写入状况。

| `phase` | 当时观测 | 可复核的后续动作 |
| --- | --- | --- |
| `pending_write` | 意图已落盘，首笔未见 | 重新核对源、授权和令牌，选择 `resume` 或取消 |
| `pending_import_receipt` | 首笔已在，回执未结清 | 同一授权下 `resume` 后 `verify`，禁止另建一笔 |
| `ready` | 首笔与回执对应 | `verify` 重查原件和授权，另验实际读取 |
| `pending_rollback_receipt` | 紧随首批的整组撤回在场 | 以同一令牌重试 `rollback` 结清 |
| `cancelled` 或 `rolled_back` | 未提交即取消，或提交后已整批撤回 | 保留两种不同凭据，均不重启原批 |
| `later_writes` | 另有后续提交 | 以 `head` 锁定交接版本，逐笔核对 `later_commits`、`later_actions`，暂停自动回退 |

查无回执、令牌错误、材料损坏或旧版 `rolled_back` 缺少撤回历史，会停止核对。早期该标记兼指提交前取消，此时只能另找独立依据。若已知进程在首次意图替换之前退出，须由持有人确认目标不存在、审批仍有效，再以原参数重试 `apply`。任何时候都不凭“找不到”推断没有写入。

初始化中断时，未决意图允许原锁和至多 16 个符合本机写入器命名、逐字节等于完整空账本的临时文件留在原处。只新建空账，不提升临时文件。截断、陌生内容和其他文件均阻断。意外退出可能留下带正文的临时文件，保留在相同保护范围内另行复核。

**验证方式**　在隔离安装包和合成目录中，对导入的意图、空账、首批、完成回执及回退的撤回、结案回执共六次替换，分别在替换前后退出子进程。再用新进程核对和续办。另按固定长度扩充合成批，分别核对原件、账本、撤回和件数上限。

**运行表现**　初测 11/12，空账替换前的残留阻断续跑。修订后 12/12 通过，均只形成一笔导入和一笔撤回。1,049 件长文在本次夹具中实际写入 33,406,997 字节，撤回后 33,520,502 字节。相同长度下 1,052 件报 `rollback_capacity`，1,064 件报 `journal_capacity`。单件或累计原件超限报 `capacity`，4,097 件报 `approval_capacity`。这几种不足均在写入前暂缓，件数只适用于对应夹具。

### 后续提交如何逐笔交接

`status` 显示 `later_writes` 时，保留本次 `head`。本机持有人用同一范围和原票据查询。旧源可以离线。命令核对原回执和完整账本，不读取旧源，不续签、不写入、不重放新旧操作。

```sh
python -B -m lingshu.legacy_import handoff --home HOME --ticket TICKET --scope SCOPE --head HEAD --start 1 --limit 64
```

1. `start` 从后续提交的第 1 笔计，`limit` 默认 64、范围 1 到 128。交接起点 `base` 是首批摘要。若首批之后紧接着完整迁入撤回，起点改为这笔撤回的摘要。对其他撤回与更正，仍须逐笔交接。
2. `entries` 每项包含实际账本版次 `revision`、前一版 `previous`、本次 `head` 和分动作计数 `actions`。首行接上 `base`，逐行核对写入回执与相邻摘要。续页使用返回的 `next_start`，沿用最初末端。最后一页该值为空，末行应等于固定的 `head`。全部行数和分动作合计分别与 `later_commits`、`later_actions` 比较。两项均为全局合计，不能跨页相加。
3. 只交接当前仍能核定的版本。无后续写入、越界、末端变化或回执不符均阻断，不输出局部明细。重新获取 `status` 后从第一页开始，交接前再核对末端和停写状态。每页重验完整账本，页宽只限制输出。该命令不向模型开放，不包含正文、身份、编号、令牌和时间。摘要仍由本机保管。
4. 同一首批再次预演时，发现另有后续提交或撤回回执未结清会返回 `DEFER`。已结案的范围仍报已占用。首批尚未写入、完成回执未结清时，核对原件与现状后仍可用原票据续办。只有交接摘要并不代表后续提交已在另一侧保存。

**验证方式**　运行 `python -B -m unittest discover -s tests -p test_legacy_handoff.py`。另从全新目录安装，合成 32 件三层首批。分别在首批后、在整批撤回后各追加 130 笔，包含新增、更正、归档、恢复和撤回共 156 次动作。用独立的写入回执对照三页结果，重试令牌和冲突令牌，再插入新提交并重查旧页。

**运行表现**　修订前首批后已有 130 笔仍报 `PLANNED`。修订后两组均暂缓，交接分别为 130/130，核对和拒绝回退前后账本字节不变。追加后旧末端均被拒绝。未将后续提交同步到旧服务，未验生产回退。

## 整库复核哪些条件同时成立

在纯预演和真实小批审批之间运行下列命令。`RECEIPT` 指向本版覆盖全部文件的 `dry-run` 回执，不能用 `verify` 摘要或样本替代。分段预演需按顺序重复 `--receipt`，分批参数保持一致。

```sh
python -B -m lingshu.legacy_plan review --root COPY --manifest LIST --digest SHA --receipt RECEIPT
```

完整核对返回 `frozen-readiness/4` 和退出码 **3**，表示受控复核已结束，真实迁移仍阻断。退出码 **1** 表示输入或复验失败，不能引用局部结果。既有 `verify` 成功仍为 0。命令没有账户、批准、解密、目标或解除阻断入口。只可在持有人授权的静止副本操作。

第四版审阅沿用第四版全量预演回执。每个候选层的 `sessions` 分列坏头、缺键、显式空、格式无效、两种未归属占位、通配选择符和已声明名称，按件数计。缺乏有效会话的可读头进入 `session_and_origin`，坏头单列。名称已声明仍需核实本人。默认字段表继续将写入者和承载端列作暂缓。只有[独立见证首次写入的专用路径](MIGRATION_ACCESS.md#写入者和会话需要两种证据)可另外核对这两个字段。

第三版只排除 `unattributed` 这一种占位。第四版另外分列 `unassigned` 和 `wildcard`（原值 `*`），均不能绑定为单个会话。旧审阅结果要重算。用安装包在新目录为每种名称各生成一份原件、同名审计和审批，运行 `legacy_import dry-run`。修订前两个新增类别都误报 `PLANNED`，修订后三个保留值均为 `DEFER`。另两个完整名称，包括 `unassigned-x`，在其余条件齐全时仍可预演。

1. `verification` 重算每个文件和每批回执，结果可直接与独立 `verify` 比对。`disposition` 与总文件数配平。`events` 包含[历史缺口](FROZEN_HISTORY.md)。`relations` 由同一清单重建，保留有向边和撤回影响。
2. `screening.identity` 逐件统计自我和锚点。无法解析先按坏头保管，已识别秘密或加密材料只保管，密级未知另核，其余仍需持有人逐件确认。各路径都不导入。`identity_overlap_ids` 只核可辨认的编号，不能排除坏头中的碰撞。
3. `screening.field_map` 为每个固定字段给出原组、三层文件频次和首批处置。`stable_id` 绑定域和原号，`part_and_kind` 取部件和种类，`verified_binding_only` 必须对上外部身份。`retold_bounds` 保存旧角色和条件文字，`start_bound` 参与起点计算，`catalog_tags` 仅供检索。`must_have_no_targets` 只容许没有目标的声明，`access_checks`、`source_checks_only` 只作门槛或由原件摘要保留，不继承权限、核验状态和分数。`defer` 即使值是空也不可跳过。未知键只在 `unknown_field_files` 计件，键名、原值和主体均不出表。
4. 各层 `remaining` 按 `step_order` 累计收窄。依次核对头部、旧号及层、与留存材料的同号、当前允许密级、保护、原会话和归属、结构与原件大小、独立性、字段去向、仅有单次增写的历史形态。`blocked_by` 独立计量，可重叠。`combinations` 每件只计一次，能查出究竟只缺字段还是还缺历史。头部不可读的原件不猜其余维度。`would_require` 另列缺键外证和保护判据，禁止自动推定。
5. `source_screen_remaining` 是仍有必要逐件查证的上限。即使没有观察到障碍，正文、原始增写归属及签名、当前时刻、历史覆盖、容量、新授权和持有人意愿仍需单独核验。`written` 恒为 0。无材料、无权限、无历史和未复核分别处理。另行核对 `scripts/migration_gate.py --stage S6`，不能用文件复验成功代替宿主切换资格。

**验证方式**　`python -B -m unittest discover -s tests -p test_legacy_readiness.py`。验证前后不创建目标目录，损坏任一旁文件也要阻断。

**运行表现**　10 项合成回归通过。逐字段去向和导入器白名单一致，跨批反证、未知字段、同号身份、撤回、坏头以及多条件交集均有反例。单件通过来源筛查的正例仍返回退出码 3。

### 为什么回收站和撤回记录要双向核对

第二版审阅沿用第四版全量预演回执，新增三种独立核对。第一版审阅结果不可作为已核对归档同号的证明。

- `screening.retained` 对照回收站、修改前快照、拒绝项、未决项、目标、暂存区和自我备份。逐层分别计文件、不同编号、重复编号、与候选及撤回动作重叠的编号。`withdrawal_without_trash` 与 `trash_without_withdrawal` 方向相反，数量相等仍可能对应不同编号。无副本不能抵消撤回，有副本也不自动确认操作类型。
- `archive_key` 是可辨旧号与历史材料重叠的候选件数。一份审批中任一项与留存材料同号，整批报 `archive_collision`。归档编号不可核报 `archive_key_unknown`，身份层沿用 `identity_collision_or_unknown`。两类材料的未知编号文件总数见 `unresolved_noncurrent_keys`。它是全批检查，不能从单件排除数中相减。仅在无歧义时，不同编号的普通留存件不阻断无关申请。原有缺证、前像和撤回检查仍单独生效。
- 预演旧库导入时，附件不论目录和扩展名，都查开头的旧头起始行（可带 UTF-8 BOM，换行可用 LF 或 CRLF）。若前 1 MiB 内无法完整核号，包括截断和重复字段，报告 `archive_key_unknown` 并暂缓。整份文件仍核对摘要。普通附件不因正文里出现分隔线而触发，未分类 Markdown 仍单列 `unclassified_node`。同一件可以触发多项，不能相加当作文件数。受管入口的[现时资格要求](MANAGED_IMPORT.md)另行核对。
- `screening.additions` 按候选旧号统计未见增写、唯一增写、多次校验位一致、校验位不同或缺失。只计当前可见的旧日志。`only_additions` 表示未见其他动作，`also_withdrawn` 表示还存在撤回。内容校验位不能覆盖条件变化和权限变化，多次同号增写仍须逐件复核。

**验证方式和运行表现**　上节专项包含跨批的七类留存件、未知旧号、同数量不同旧号和多次增写。删除日志为空且回收站有同号的申请从 `PLANNED` 改为 `DEFER`，保留无关归档的正例仍可预演。缺号或同号不触发任何自动恢复。

## 按日与按会话的预览能算两份依据吗

在上节的完整 `review` 命令后追加 `--partitions`，可另核对同一父目录下 `sessions/*.jsonl` 和 `days/*.jsonl`。只看直接子文件且排除正式操作日志，其他格式仍按原分类保管。附加结果在 `partitions` 内，不改变输入回执、候选数、历史缺口或退出码。默认不执行这一步。

1. `line_comparison` 每个父目录只计一项。`same_line_multiset` 表示两边按原始行 SHA-256 及出现次数对应，允许行序和分文件方式不同。保留换行差异。`different` 表示两边都有文件但有差异，`one_sided` 表示缺一侧文件，`empty` 表示两边都有文件但均无行。`unmatched_lines` 按侧累计可核对组中未抵消的行，包含单侧文件。行超 1 MiB 或组内未抵消摘要超过 125 万种时该组为 `indeterminate`。
2. `sides` 分开计行。只按八键预览外形归类，单列坏行、其他形态、空预览和缺号。`references` 把每侧可提取的旧号与候选、身份、回收站和其他历史头部交叉计数。`also_in_trash` 表示同时出现在候选与回收站，不能把各列相加。`unresolved` 是在可解析材料里找不到同号。每侧最多保留 50 万种编号摘要，任一侧超限则两侧都不报告交集。
3. `preview_variants` 的 `sides` 分侧汇总整份副本中可解析、旧号合格且预览非空的行。`counted_rows` 与 `excluded_rows` 合计为总行数。按旧号和解码后的预览原字面去重，`distinct_pairs` 是组合数，`variant_ids` 是出现多种文字的编号数，`extra_texts` 是每个旧号仅留一种文字时会少掉的组合数。日期、标签或时间单独变化不增加组合数。这是跨文件的字面统计，不据同号认人或合并来源。
4. `variant_references` 只对有多种预览的旧号复核同号交集。每侧最多暂存 50 万种组合的摘要。任一侧旧号或组合超限时 `preview_variants` 为 `INDETERMINATE`，单独超过组合限制不取消原有编号核对。排除行未知，不能把已计入的组合数当作完整历史。
5. 两边完全相同的坏行也可能抵消。比对只检验记录分布，无法证明来自哪位用户、原话是否齐全、两份是否独立或旧号仍有效。预览始终 `DEFER`，禁止把会话名充当授权，把搜索摘要充当原话，或用这些行填补被裁剪的审计。

**验证方式**　`python -B -m unittest discover -s tests -p test_legacy_partitions.py`。

**运行表现**　8 项隔离测试通过。覆盖换序拆分、重复次数不同、跨目录反向差异、缺侧、坏行和超限。合成样本一侧六行，两个编号、四种组合，其中一个编号有三种文字。另一侧四行，同两个编号各只有一种文字。去掉附加统计后与默认全量审阅一致，结果未带出合成目录名、旧号、会话名或预览文字。

## 哪些引用需要找回原件

想估计原始文档和代码的复核工作量，可以在全量审阅时加 `--references`。可与 `--partitions` 同用。读取范围仍限于冻结清单里的原件，程序不会按表头给出的路径发起文件或网络访问。

```sh
python -B -m lingshu.legacy_plan review --root COPY --manifest LIST --digest SHA --receipt RECEIPT --references
```

**先看分母。** `screening.references.all` 覆盖三层候选的每份文件。`before_fields` 只计审阅顺序走完 `standalone` 的文件，仍须继续核对字段、增写行和外部授权。两组都将坏头、无引用、仅文档、仅代码、两类都有分开统计。身份和归档材料不参与。默认关闭此项，打开后不会让任何原件进入普通检索。

**再看位置。** 例如两条记录指向同一份手册的第 8 至 11 行，另一条指向第 12 行。外部位置计一处，区间计两段。如果前两条的旧短标记不同，需先查版本和来源，不能按写入次数挑选一条。

| 统计 | 解释 |
|---|---|
| `locations`、`shared_locations` | 根和相对路径逐字一致才合并。前者跨文档和代码去重，后者计两类共同引用的位置。没有打开目标文件，大小写、斜线和路径别名不会自动归一 |
| `doc_ref`、`code_ref` | 文档检查锚点，代码检查名称。各类的 `shape` 按首先遇到的问题分列。必需文字限 4,096 字符，相对路径拒绝冒号及空、当前、父级段。行号须为正整数且首尾有序。合格短标记为 12 位小写十六进制 |
| `spans`、`repeated_spans` | 各类按位置、首行及尾行分组，重复区间只计一次。缺有效短标记时仍计可定位区间。锚点或名称不同但区间相同的记录也要一起复核 |
| `different_marks`、`references_at_different_marks` | 同一区间出现至少两种有效旧标记的区间数，及这些区间涉及的全部引用数。后者包括标记不全的引用。标记相同不能证明原文一致，标记不同也不能直接推出资料已损坏 |
| `precision`、`src_key` | 前者只复述旧版定位精度，缺失或类型不对归为未知。后者只表示附带来源键，不能确认转写完整或原始日志仍可读 |

依据见旧版 [refindex](https://github.com/FuRongJun-1999/dsh-memory/blob/ce0882ce1963717220749c5a26a3d626bc9e79b3/md_cg/refindex.py) 和 [文档引用列](https://github.com/FuRongJun-1999/dsh-memory/blob/ce0882ce1963717220749c5a26a3d626bc9e79b3/md_cg/docindex.py#L314-L371)。这里对新复核使用更窄的结构要求，仍保留旧文件原值。需按授权取得原件，核对实际版本和区间，恢复归属、条件与历史，另行审定。

**验证方式**　`python -B -m unittest discover -s tests -p test_legacy_sources.py`。独立生成 500 个引用并用原始位置分组求交叉计数，再倒序输入。另在同一份临时副本上同时运行分区和引用复核。

**运行表现**　六项专项通过。位次互换不改变计数，禁用文件打开时仍可核对声明。移除新增统计后，其余回执与未启用时一致。报告仅给计数与固定状态。原件引用保持暂缓，外部来源状态为 `NOT_OPENED`。
