# 把旧原件作为未验证记忆迁入

先按[受管账户说明](MANAGED_MEMORY.md)初始化独立试验账户。受管原件和新写入共用 `Records`，可以查阅、订正、撤回和人工审阅。`legacy_import` 的首笔转述与 P4 查档仍可独立复核。这里不需要旧服务启动，也不沿用旧版的“已验证”资格。

```mermaid
flowchart TD
    A[静止副本和外部清单] --> B[核对全部字节及跨批历史]
    B --> C{未承接保护 撤回 身份冲突}
    C -->|有| H[暂缓 保留原件]
    C -->|无| D{持有人批准明确名单及当前迁入权}
    D -->|不足| H
    D -->|齐备| E[分批提交 暂不交付]
    E --> F{全部批次与原件相符}
    F -->|中断| E
    F -->|通过| G[可读 未验证 仅供查证]
    G -->|无后续修订| I[整单撤销可见性]
    G -->|核对依据| J[只核准本版]
```

## 获取可复核的计划

1. 在库外保管[外部清单及其摘要](FROZEN_PLAN.md)。操作员按持有人授权只读静止副本。`inspect` 不打开目标账户，按目录和拒绝原因计数，`requires_consent` 是待核上限。`conditions` 是可交叠的缺项统计。所有命令只向标准输出给出摘要、计数和状态，切换标记始终为 `BLOCK`。
2. 在签发名单的 `rights` 中给相应会话单独配置 `import`。核实持有人批准来源，独立固定批准文件的摘要。下例为合成结构，省略处均须换成实值。批准文件含身份，只能离线受控保管。文件摘要检查内容一致性，审批资格由宿主核实。
3. 使用 `dry-run`。`DEFER` 按原因返回，整份批准单零写入。`PLANNED` 返回计划号。首次写入前，批准文件、清单、批大小、授权版、目标或内容改变均须重做预演。
4. **首批写入至整单验证结束，暂停非紧急的授权换版**，包括为同一账户增加无关会话。需要紧急撤权时立即撤权并停止导入。已暂存件换版后会在本账户保留旧号占位，回退也不释放。操作前请读[中途换版的处理](#分批期间授权换版怎么办)。

```json
{
  "format": "managed-consent/1", "manifest": "...",
  "account": "demo", "subject": "author", "session": "s", "stamp": "...",
  "scope": "project:P", "readers": ["s", "r"], "owner_ref": "approved-list-7",
  "items": [{
    "id": "sample-1", "sha256": "...",
    "old": {"tenant": "domain", "actor": "agent", "owner": "owner",
            "session": "before", "workspace": "site"}
  }]
}
```

- `stamp` 取当前签发版本摘要，`readers` 必须恰好等于当前范围名单。`old` 是独立核对的旧归属。与已知归属冲突直接拒绝。第一、二版缺失或占位时仅允许 `session:当前会话`。能够独立证实旧归属时每件给出 `attestation`。只核清现时保管资格时，改按[受限保管](#保持过去的身份未知)保留空值。旧原值和缺失字段原样保留，不能按批次猜测。
- 缺显式保护声明时，需核实实际使用了[对应保护规则](MIGRATION_ACCESS.md)，批准单顶层另给 `protection_source`，取 `lingshu.plugins.legacy_fields.PROTECTION_SOURCE`。前三版清单仅接受可确定为非保护的公开或内部材料。持有人另有[保护承接入口](#另行承接保护与缺失会话)。私人、秘密、密级不明、自我、身份锚点、密文、已撤回及其明确依赖继续暂缓。已知撤回不因另见恢复动作而解除。
- 缺少增写日志或旧证明，保留 `unknown` 或缺口。出现无法定位的异常事件，或遇到编号无法核清的旧伴随件时，还须逐件提供独立核对现时读取资格的依据引用 `eligibility`。这两种引用都要求持有人事先核实，不可自拟占位。已知禁止项不能被它们覆盖。未知字段原样留存，无法判断的权限字段暂缓。

## 同一份保管决定覆盖多件原件

持有人核实了一个明确名单的保管和现时阅读资格后，将上例的 `format` 改为 `managed-consent/2`，将范围限定为 `session:s`、读者限定为 `["s"]`。每份决定可以在 `items` 中写成一组。下面的编号和引用仅作示意。

```json
{
  "old": {"tenant": null, "owner": null, "actor": null, "workspace": null, "session": "before"},
  "custody": "owner-decision-4",
  "eligibility": "current-read-list-9",
  "members": [
    {"id": "sample-1", "sha256": "..."},
    {"id": "sample-2", "sha256": "..."}
  ]
}
```

1. 只有旧归属五项完全一致且至少一项未知，两个依据都明确覆盖每件原件，才能合在一组。宿主按持有人确认的名单填入旧号和完整文件摘要，再单独固定整单摘要。可混排多个组和原来的逐件条目。总量按展开后的件数计算，拒绝重复号、重复摘要、目录通配和成员自行覆盖条件。
2. 展开后仍逐件核对保护、历史、归属、撤回及依赖。一件暂缓则整单不写。受限保管只交给指定会话，归属仍为未知，初版仍为未验证。`Records.original` 的 `legacy.origin.group` 保留组摘要和从 1 开始的成员序号。
3. 旧增写审计的 `session` 完全等于 `unattributed` 或 `unassigned` 时，计入 `conditions.audit_session_missing`。没有受限保管或[第四版缺项决定](#另行承接保护与缺失会话)时该项暂缓，其依赖也须等待。两版批准单的受限保管都保留这条缺口及原行坐标。实际冲突仍报 `audit_identity`。此例外只限受管迁入中 `audit` 的 `add`，不适用于其他字段、动作、`*` 或[旧版转述的会话见证](MIGRATION_ACCESS.md)。
4. 第二版依次采用可用的标题、功能名、正文首个非空行、单行文献标签，最后回落到“旧库记录”。正文只取前 2048 字符内的首行，展示标题最多 96 字符，不跟随引用。标题取材位置见 `legacy.origin.title_source`。第一版沿用原有标题算法，以便原票续跑和独立核对。不要为换标题重投已导入的原件。

## 持有人批量确认当前主体

同一个人有几十段旧会话，现在希望换个窗口也能查阅。持有人可以确认这些原件现在归哪个主体、谁有资格读，过去的身份缺项原样保留。第三版清单 `managed-consent/3` 仅处理**尚未迁入，有明确旧 session，缺 tenant、actor、owner、workspace 四项**的原件。程序名不能证明归属。已知归属混杂或历史冲突须另查。旧会话缺失时请先核对[缺项规则](#另行承接保护与缺失会话)。旧 `custody` 不转交，`attestation` 不扩权。

1. 在[本机授权台](LOCAL_ACCESS.md)登记人类持有人。选择一个执行人为持有人的会话，记忆主体可以另有人选。启用本人范围，给操作会话单独授予 `self:主体` 的 `import` 权限。先确认**该主体当前和今后获授权的所有本人范围会话都可读**，包括其他执行人操作的该主体会话。只同意当前窗口时继续用受限保管。
2. 先运行 `python -m lingshu.managed_import --help` 确认有 `draft-self`。下文 SOURCE、HOST 是下一节定义的参数组。提供真实的决定引用和当前阅读资格依据，生成库外待核文件。缺显式保护声明时，只有核实旧保护规则后才可追加 `--protection-source 对应规则摘要`，否则这类件会跳过。
3. 核对账户、主体、读者、来源、各旧会话的原件编号和摘要。疑问项可移除整组或个别成员，不留空组。清单含身份标识，只在本机受控保管。决定只适用于明确列出的原件。修改后重新计算文件 SHA-256，另存最终批准摘要。生成草稿不会授权或导入。
4. 下方 SELF 代表 `--approval 批准文件 --approval-sha256 最终批准摘要 --holder-key 持有人密钥文件 --confirm-self 目标主体`。每次都核对持有人密钥、执行人、当前权限、名单和原件。先检查预演的选件数量和暂缓项，再按票提交。清单或签发版变化须重新核对。中断用同参数 `resume`，回退仍按下节操作。

```text
python -m lingshu.managed_import draft-self SOURCE HOST --approval 待核文件 --holder-key 持有人密钥文件 --owner-ref 决定引用 --eligibility 阅读资格依据
python -m lingshu.managed_import dry-run SOURCE HOST SELF
python -m lingshu.managed_import apply SOURCE HOST SELF --ticket 计划号 --verify-stored
python -m lingshu.managed_import verify SOURCE HOST SELF --ticket 计划号
```

`DRAFT` 的 `proposed` 是最终候选数，`groups` 按旧会话和承接条件分组。旧头部或可定位的审计行有 `author` 时，除空值、空白和已知占位符外一律不自动提名，格式异常也计入 `skipped.other_attribution`。仅有额外署名时，可由持有人独立核实后列入清单。此规则不适用于仅审计声明的身份字段。仅审计声明了身份字段时，在 `candidates.audit_identity` 单列，不能拿它代填原件。`skipped` 列出归属不匹配、缺保护依据、撤回或已占用的件数。再沿依赖向后查，受影响的其余记录计入 `skipped.dependent_hold`，不会让无关分支陪同暂缓。没有候选时返回 `NO_SELECTION`，不写文件。手工改过名单仍需预演，预演逐件核对审计和依赖，有冲突即整单暂缓。

草稿独占新建，成功前核对长度并同步文件。若出现写入错误，先确认输出位置，切勿覆盖已有清单。此入口只在受信本机终端使用，不向模型开放，持有人应独占密钥文件、草稿目录和终端。

迁入后查阅显示 `assigned_subject`，旧归属仍为 `attribution=unknown`。原件详情保留缺项、决定引用、持有人、授权版和批准摘要。初版为 `unverified`，只供显式查证，不参与自动调阅。写入和核准仍需各自权限。撤回旧号或稳定号会阻断所有继承会话。

**验证方式和运行表现**　运行 `python -m unittest discover -s tests -p test_managed_assignment.py`。1.0.8 的 5 项合成测试通过，覆盖删减名单、密钥和执行人不符、换版、分批中断、未验证召回隔离、既有保管拒转交、撤回及回退。另在 48 个合成旧会话的 3,699 件原件上分 15 批核对，已有和新增同主体会话各查回 3,699 件，原件逐字节一致，其他主体与主动召回均为零。

### 为什么填写了批准单仍报 audit_identity

如果旧件是一本旧相册，照片背面的署名、搬运相册的程序名、相册属于谁，是三种不同的线索。先在停写副本核对原件头部和所有能定位到同一旧号的审计行。不要改原件、改审计或用程序名代填身份。

| 看到的情况 | 能做的下一步 |
| --- | --- |
| 仅有额外的 `author` 署名，没有其他身份冲突 | 草稿跳过。由持有人独立核实后，可明确列入手工清单重新预演，其余检查照常执行。 |
| 头部只有旧会话，增写审计另有 `tenant=default`、`actor=dsh-memory`，各行相互一致 | **1.0.9 不允许直接分配到本人范围**。`draft-self` 的 `candidates.audit_identity` 与手填第三版清单的 `holds.audit_identity` 是同一个限制。第四版保护承接、`--confirm-self` 和程序名都不能免除此检查。 |
| 审计与已知头部矛盾，或历次声明互相矛盾 | 停止这批操作。单会话保管也不能解决真实冲突。 |

**只需一个会话查阅时**，持有人另行核实现时保管、阅读资格与允许的旧件名单，可评估[受限保管](#保持过去的身份未知)及[第二版分组](#同一份保管决定覆盖多件原件)。范围为已授权的 `session:会话`，只给该会话，缺失字段保留 `null`。还须分别核实密级、保护、依赖、撤回和来源。迁入后旧归属仍为未知，初版未核验，只能作为参考。

**需要在未来的本人会话中使用时**，保留停写副本，先不要用保管代替归属。已保管的旧件不能经本人归属清单转交，回退也不释放已用旧号。没有把这类审计值当作空值的开关。未获核实时保持暂缓，不能把 `NO_SELECTION` 当成安装故障或迁入完成。

## 另行承接保护与缺失会话

先决定**这批旧件以后由谁保管**。第四版清单 `managed-consent/4` 延用上节的持有人、本人范围、迁入权和逐件摘要，仅处理尚未迁入的旧件。旧域、行为人、所有人、工作区须均为空，不能另有项目归属。原来只由一个会话保管的资料继续只给那个会话。前三版清单没有新增权限。

| 旧件的情况 | 在 `draft-self` 时单独提供 | 迁入后 |
| --- | --- | --- |
| 显式保护，或按已知旧规则判定受保护 | `--inherit-protection 承接决定引用` 和 `--protection-source 旧规则摘要` | `retention=retained` 或 `score`。订正另立版本，原件可追溯 |
| `immutable=true` | 同上，并先核实目标客户端 | `retention=immutable`。拒绝订正，仍可撤回以停止交付 |
| 旧会话缺键、空值、`unassigned`、`unattributed`，或增写审计的会话为这两种占位 | `--missing-session 现时保管决定引用` | `legacy_session_incomplete=true`，旧归属仍未知，不补造过去的会话 |
| 同时落入两类 | 两项决定都需给出 | 分开核对、分别留痕。缺一项就不能迁入该件 |

**使用前先留好停写备份。** 旧规则摘要须与实际核对的 [保护规则](MIGRATION_ACCESS.md) 对应。草稿和预演若有 `requires_guarded_format=true`，请先让全部客户端具备读取 `lingshu-managed/3` 的能力。**首件不可覆盖记录即使只在暂存批次中，也会将格式从 `/2` 升为 `/3`**，防止旧客户端绕过订正限制。已发布的 1.0.8 会拒绝打开整户。`rollback` 只撤销交付，保留原件与占位，不降格式。需要回旧程序时另行启用已核对的升级前备份，先核对期间新增资料。普通编目和索引重建不触发这次格式变化。

下面同时申请两项例外。按需省去未获授权的选项。`SOURCE`、`HOST` 见下节，`SELF` 见上节。以终端输出的 `inheritance` 和清单中的 `safeguards` 核对分组。原会话、保护类别或缺项不同会分开，组内逐件列明编号和摘要。`missing_session` 可与保护重叠，不能将计数直接相加。核对 `skipped`、暂缓原因、每组决定和成员，移除未获准项，再固定最终批准文件摘要。

```text
python -m lingshu.managed_import draft-self SOURCE HOST --approval 待核文件 --holder-key 持有人密钥文件 --owner-ref 决定引用 --eligibility 阅读资格依据 --protection-source 旧规则摘要 --inherit-protection 承接决定引用 --missing-session 现时保管决定引用
python -m lingshu.managed_import dry-run SOURCE HOST SELF --confirm-inheritance
python -m lingshu.managed_import apply SOURCE HOST SELF --confirm-inheritance --ticket 计划号 --verify-stored
python -m lingshu.managed_import verify SOURCE HOST SELF --confirm-inheritance --ticket 计划号
```

中断后把 `apply` 换成 `resume`。第四版在预演、提交、续跑和复验时都要显式确认。仅生成草稿不会导入。会话通配符、已知冲突、保护判据不明、受限密级、身份层、撤回和不满足依赖的原件仍受阻。决定不会代替独立内容核准，也不会变成密钥、作者证明或更宽的分享许可。

**验证方式和运行表现**　同上运行 `test_managed_assignment.py`，本次共 8 项。另用隔离安装包构造互不重叠的 576 件保护样本和 869 件会话缺项样本，按 54 组、6 批核对。前 512 件暂存不可见，续跑后同主体授权会话可查 1,445 件，逐件字节一致。重放新增、另一主体命中、自动调阅和整单回退后可见数均为 0。实际分组取决于每份原件，不可按样本数推断用户的库。

## 分批、复核与回退

命令的路径均为本机绝对路径。`SOURCE` 表示 `--root 副本 --manifest 清单 --sha256 清单摘要`，`HOST` 表示 `--home 独立账户目录 --account 账户 --subject 主体 --session 会话`，`GRANT` 表示 `--approval 批准文件 --approval-sha256 批准摘要 --batch-size 256`。这些是命令模板中的参数组。只在已授权的隔离账户上执行。

```text
python -m lingshu.managed_import inspect SOURCE
python -m lingshu.managed_import dry-run SOURCE HOST GRANT
python -m lingshu.managed_import apply SOURCE HOST GRANT --ticket 计划号 --stop-after 2
python -m lingshu.managed_import resume SOURCE HOST GRANT --ticket 计划号
python -m lingshu.managed_import verify SOURCE HOST GRANT --ticket 计划号
python -m lingshu.managed_import rollback HOST --ticket 计划号
```

`apply` 可省 `--stop-after`。`STAGED` 只表示若干批已经提交。`READY` 表示全部原件已核、可以按权限读取。`MATCHED` 表示重建的计划与各迁入初版相符，`later_writes` 另计有修订的件数。`RECHECK` 表示操作未确认，核对版本、清单、授权及原票后重试。不要在中断后推断已写入零件。

**减少重复扫描**　手头已有授权单时，`dry-run` 会同时给出全库计数和按本单资格计算的暂缓原因，可省去单独盘点。预演通过后执行 `apply SOURCE HOST GRANT --ticket 计划号 --verify-stored`，续跑也可加同一选项。正常两次命令各核一遍完整副本，写前还会重读选件。整单提交后重新打开目标账本，用本次核过的计划检查初版、原始字节、授权和所有批次回执。

| 返回值 | 接下来做什么 |
| --- | --- |
| `STAGED` 和 `stored=PENDING` | 等待续跑，暂不对读者开放 |
| `READY` 和 `stored=MATCHED` | 核对写入数，可在原范围查阅，内容仍待人工核准 |
| `RECHECK` 和 `committed=READY` | 本次提交已完成，后置核对未通过，退出码 2。暂停交付并按原票独立复查 |

同次复核只证明新库与本次计划一致。外部副本可能变化、跨次交接或准备切换前，仍须另跑 `verify`，它重新枚举并校验每个文件，不依赖修改时间或大小缓存。

**验证方式**　运行 `python -B -m unittest discover -s tests -p test_managed_transfer.py`。另用已安装的试测包，在隔离账户按相同旧归属和批准依据分组，构造增写占位、已保护件、历史副本、普通附件，分批暂存、中断、恢复、复验、重建索引及整单回退。

**运行表现**　8 项合成回归通过，包括等长改件、提交后复核失败和两版批准单。另一次本地合成试验有 72,077 个文件、6,293,087,425 字节，3 组共 20,719 件获批，原件共 204,353,425 字节。前两批暂存 2,048 件时不可读，续跑补齐 18,671 件，共 21 批。落库及独立复核相符，重复写入 0 件，回退后检索为空。该规模试验仅为本机观测，未使用真实资料，也未验证日常宿主切换。

已确认旧域的资料按旧域和旧号用 `lingshu.plugins.legacy_authority.record_id` 计算稳定新号。用 `Records.get` 和 `Records.search` 查日常版本。`Records.original` 只在当前版本仍可交付时返回未经改写的 `raw` 字节、旧号、摘要、旧文件位置与原行定位。旧条件、反证、时间、角色以及无法解释的字段都保留在原始头部，原始依据永远按未验证旧件显示。前像、日志和外部文档仍在原保管边界，未自动展开。受管库记录迁入获知时间，不把它冒充为原事件时间。

`rollback` 需要仍有迁入权的原会话，整单停止交付。已迁入的原件、版本、计划号和旧号占位仍在，不会物理删除或自动再激活。有后续提交时先人工交接，不能覆盖。真实切换仍依[切换手册](MIGRATION_READINESS.md)另获批准。

**验证方式**　在仓库运行 `python -m unittest discover -s tests -p test_managed_import.py`。**运行表现**　合成 32 件，分 5 批，前 2 批提交后检索为空，续跑写入余下 18 件。逐件原件字节、旧验证隔离、损坏批次、越权和整批回退均有独立断言。单件上限 4 MiB，单批最多 4096 件且不超过 16 MiB，单份决定至多十万件且不超过 64 MiB，历史定位另限总数及单件容量。

## 分批期间授权换版怎么办

- **没有批次写入**。核对回执，确认没有占位后，以新授权重新绑定会话、取得批准并预演。
- **已有批次暂存**。Python 接口中旧计划的 `resume` 会因 `stale_access` 停止。即使人员和范围未变，新授权摘要也会产生新计划号。整单重投会因 `occupied` 被拒。命令行对这类错误统一返回 `RECHECK`，不能仅靠该状态判定原因。保留冻结清单、批准单、原计划号和各批回执，暂停重试。
- **决定回退**。须用新授权重新绑定原账户、主体及原会话，仍有该范围的迁入权才能用原票 `rollback`。回退后暂存件仍不可见，同一账户没有给这些原件重新投递或换票续跑的入口。不得改号、清占位或退回旧授权。原会话已失权时交持有人核查。
- **另行处理未写入件**。根据原计划的批次内容和已提交回执逐件核对。批次按源文件相对路径排序，还受字节上限约束，不能直接截取批准单的后半段。仅对确认未写入的原件重新审批、预演和验证。无法确定提交范围时停止，保留原副本和目标供复核。

**验证方式与运行表现**　`test_managed_import.py` 的换版用例按逆序列出 10 件，每批 5 件。首批提交后仅新增一个无关会话。旧票续跑失败，整单在回退前后均不能重投。其余 5 件另行批准后能查证，全部为未验证。另有撤销迁入权后拒绝回退的对照。

## 受管目录慢时如何核对

受管旧库请先在停写的工作副本上执行 [Markdown 格式升级](MARKDOWN_ORIGINALS.md#受管账户)。转换时逐字保留迁入的旧 Markdown 到 `originals/legacy/`，原件的初始信任等级、批次及回退状态不因格式变化而变更。下方重建操作用于升级后的库。

检索只用派生目录缩小范围。交付前仍须检查本版权限、撤回、当前指针、版本摘要和核验记录。没有状态列或倒排索引的早期文件仍能查阅。重建只修复标题与正文的检索文本、状态列与索引、可用的全文候选目录、[旧件检索目录](MANAGED_SEARCH.md#按旧件线索查证)，以及仍指向同一完整链中旧版本的指针。若原件、版本链或历史有损坏，停止并从受保管的备份核对。

维护能统计整户资料。仅当保管人明确指定某个已签发会话负责整户维护，才在[授权表](MANAGED_MEMORY.md#先绑定身份)的下一版增加 `maintainers=["s"]`。发布新授权后重新绑定 `Records`，在可信本机运行，禁止把维护权交给模型或根据读写权推断。

```python
from lingshu.adapters.record_index import maintain
from lingshu.adapters.records import Records

account = Records(home, "demo", "author", "s")  # 已获维护权的示例会话
result = maintain(account)
if "terms_before" not in result or "legacy_index" not in result:
    raise RuntimeError("当前安装版缺少所需的候选目录，请先核对工程版本")
if result["status"] == "REBUILD_REQUIRED":
    maintain(account, rebuild=True)
    result = maintain(account)
if result["status"] != "OK":
    raise RuntimeError("请暂停业务并核对备份")
print(result["terms_before"])  # ready 可用，unavailable 时仍按原路径扫描
```

这项维护需要顺序核对整户版本。安排在停止并发业务的维护时段进行，先备份，再检查，失败整体回退。新版报告中的 `terms_before` 描述本次操作前的候选目录。重建后请再次检查。[状态说明与规模实测](MANAGED_SEARCH.md)列出了旧客户端补写、可选组件缺失及磁盘空间的影响。

**验证方式**　运行 `python -m unittest discover -s tests -p test_managed_index.py`。**运行表现**　合成试验中，错误状态列不能把未验证内容作为已验证交付，旧目录能补列，原件损坏时不会写入部分修复。

## 保持过去的身份未知

旧资料缺旧域、所有者等值时，不可用今天的账户填空。通常由保管人另查旧归属。确实无法补齐，但持有人已经逐件核实当前阅读资格并同意指定会话保管时，可在批准单中将 `scope` 设为 `session:s`、`session` 设为 `s`、`readers` 设为 `["s"]`。会话须单独获该范围的 `import`。每项填明保管决定 `custody` 与现时资格 `eligibility` 的独立引用。两者都由可信宿主核实，禁止自动生成。示意如下。

```json
{
  "id": "sample-2", "sha256": "...",
  "old": {"tenant": null, "owner": null, "session": "before",
          "workspace": null, "actor": "agent"},
  "custody": "custody-list-4-item-2", "eligibility": "eligibility-check-2"
}
```

已知字段必须与原件一致。只有原件缺失或明确为占位的值才可用 `null`。保管和归属见证互斥。若原件头部缺行为人、仅审计有声明，记录 `history_attribution`、字段名及原行坐标，不据此自动认领。两行有不同声明或与已知归属矛盾时，仍按 `audit_identity` 暂缓。未确认身份的读者仍然没有权限。保护、密级、同号撤回、明确历史冲突等限制继续生效。旧域缺失时独立分配 `u-` 编号，保留旧号，同一账户不得换域重新导入同号资料。原件状态和持有人决定仍可追溯，旧域已知时沿用原编号算法。

逐行核对整份清单中能定位到旧编号的非轮换事件，包括 `session_note` 和 `propose`。即使没有选入上游原件，若其历史有保护、高密级、身份层或无法辨别的访问限制，也应列为 `audit_restriction`。旧归属相互冲突时列为 `audit_identity`。两类限制都沿明确依赖传递，相关下游标为 `dependent_hold`。写入人的 `clearance` 不改变原件本身的密级。

同号旧副本即使改成其他扩展名，或只留下带编号的写入临时文件，仍会阻止原件及依赖者迁入。留存与身份层的 Markdown 缺号或坏头、无法核号的 `.md.tmp` 伴随件均记入 `archive_key_unknown`。在任何目录，附件只要以旧头起始行 `---` 和换行开头（允许 UTF-8 BOM 和 CRLF），就要从前 1 MiB 核号。缺号、重复字段、解码失败、文件截断或头部超出前缀都保留这个缺口。普通附件或只在正文中出现分隔行不触发这项检查。旧库导入计划遇此暂缓。受管迁入另有逐件现时资格依据才可继续，查证仍显示缺口，原件只供未验证参考。已知重号不能以此放行。临时文件名按[冻结清单规则](FROZEN_PLAN.md)识别，普通 `.md.tmpl` 模板仍按内容核对。

本路径的列表和按号查询返回 `attribution=unknown`、`restricted_to_session=true`。即使同一主体也不能换会话查看。指定审阅人以后可就内容单独登记依据，核准不补造历史归属、不转为共享。执行 `python -m unittest discover -s tests -p test_managed_custody.py` 验收。合成演练中，旧身份空值保持原状，显式查证能读，未经核准的自动调阅为空。缺授权、混入受保护资料、跨会话、同号撤回与更换归属重投均被拒绝。

**验证方式和运行表现**　保管专项 10 项通过。另执行 `python -m unittest discover -s tests -p test_managed_import.py`，受管迁入 17 项通过。`goals` 与 `hippocampus` 中同号副本会阻断导入，留存件坏头和目录外无法核号的附件会显示缺口。不同动作记录的两份归属声明冲突时零写入，声明一致仍保留未知归属。旧库导入另用 `python -m unittest discover -s tests -p test_legacy_import.py` 验证，20 项通过，含改名重号、编号不明、头部超过前缀和普通附件对照。另用 `test_legacy_sidecars.py` 对照盘点与导入，两者对 7 个大小写、目录和相似后缀样例的判定一致。

## 草稿与预演的回归

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_managed_assignment.py`，再将文件名换为 `test_layered_check.py`。前者核对 `Events.compare_unselected`、`examine` 和 `_draft_self`，后者检查 `frozen.write_draft`、`SearchPort.certify` 及 `certify_event`。

**历史运行表现**　Windows、Python 3.12 合成测试分别通过 11 项和 13 项。在 `7fe9634` 上，审核草稿误提名两件，未固定快照直接引发属性错误。修订后仅提名一件，未固定快照统一返回 `stale_snapshot`。另一份草稿跳过一件已撤回的保护件与两级依赖，剩余无关分支预演通过。部分写入可续写，停滞和同步错误后能重试，已有文件与被替换的文件均保留。未操作真实旧库，未测试断电。

**审计单方声明的验证方式**　对 `managed_import.main` 运行上述归属测试，再以 `test_managed_custody.py` 和 `test_managed_import.py` 为筛选条件复核。核对本人草稿、手填批准单、署名对照、受限保管、跨会话拒绝和回退。

**运行表现**　Windows、Python 3.12，四个文件合计 54 项通过。另在一份 48 个旧会话的合成副本上为每件加入相同的程序与租户审计声明，头部均缺这两项。1.0.9 安装版与本次代码均提名 0 件，手填 3,699 件预演均暂缓 3,699 件，均写入 0，预演耗时约 1.7 秒。开发版在草稿或所选件出现该限制时附加 `audit_identity_help`，不输出身份值。独立单会话保管用例读回原始字节且其他会话拒绝。没有核验真实用户资料。
