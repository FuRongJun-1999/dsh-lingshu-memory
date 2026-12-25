# 受管记忆，读到之后能不能用

读者可以查到一条“明天开门”的旧消息。它可以帮助找到公告，只有指定审阅人核对具体版本并登记依据后，才能显示为已验证。消息改成“后天开门”时，旧公告不会替新内容背书。

```mermaid
flowchart LR
  U[已认证的会话] --> A{当前范围和权限}
  A -->|缺失或撤销| B[拒绝]
  A -->|写入| C[未验证 仅供查阅]
  C -->|指定身份核对本版并留下依据| D[已验证]
  D -->|编辑或重新打开| C
  C -->|撤回| E[停止交付 含旧版]
  D -->|撤回| E
```

受管账户可以[安装 DSH 接入包并自检](DSH_INSTALLED.md)，在受信任的宿主中按已核身份绑定。需要自己接线时，参见[DSH 显式查证和自动调阅](DSH_MIGRATION.md#受管原件入口)。

## 先绑定身份

图形入口见[本机授权台](LOCAL_ACCESS.md)。持有人可新建空账户、接管已签发但未登记持有人的账户，以及停用会话。本文末尾的受管记忆工作台负责查证和复核。两页独立启动，后者没有签发能力。

下面保留给自行认证的可信宿主。已登记持有人的账户须追加原持有人密钥证明才能改版，不能用下面的旧表覆盖。请勿将密钥交给模型。

在空白、独占的本机账户目录里运行下例。`home` 是绝对路径。凭据和身份由可信宿主核实，账户、主体、会话及授权文件均不得取自模型参数。

```python
from lingshu.adapters.issued_access import issue
from lingshu.adapters.record_store import initialize
from lingshu.adapters.records import Records

table = dict(
    account="demo", revision=1, status="current", public=False,
    sessions={"s": "author", "r": "reviewer"}, identities=[],
    projects={"P": ["s", "r"]}, shares={}, withdrawn={},
    rights={"project:P": {"write": ["s"], "review": ["r"]}},
)
policy = issue(home, table, expected=None)
initialize(home, expected=policy.stamp)  # 每个空白账户初始化一次
author = Records(home, "demo", "author", "s")
reviewer = Records(home, "demo", "reviewer", "r")
receipt = author.submit("add", token="n1", scope="project:P", part="library",
                        title="开放日", content="明天开门")
hit = reviewer.search("开门")["hits"][0]
assert hit["verification"] == "unverified" and hit["use"] == "reference_only"
assert not reviewer.search("开门", verification="verified")["hits"]
reviewer.submit("verify", token="v1", scope=hit["scope"], id=hit["id"],
                expected=hit["version"], basis="核对日期和地点", evidence="公告-7")
assert author.get(receipt["id"])["verification"] == "verified"
```

| 操作 | 必要条件 | 返回与边界 |
|---|---|---|
| `scopes`、`search`、`get`、`history` | 已签发，账户、主体和会话相符 | 只在可读范围内按标题、正文和[旧件线索](MANAGED_SEARCH.md#按旧件线索查证)查找。翻页传回 `snapshot` 和 `offset`，有新写入时重新查。旧版只供回看 |
| `add`、`edit`、`withdraw` | 在指定范围有 `write` | 图书馆 `library`、日记 `diary`、联系人 `contacts`。修改须带 `id` 和 `expected`，不得换范围。撤回立即停止按号、历史和检索交付 |
| `verify`、`reopen` | 有 `review`，注明依据、目标版本，核准另需证据引用 | 留下审阅人、时间和所审版本。依据真实性由审阅者负责。重开及编辑均回到未验证 |
| [旧资料迁入](MANAGED_IMPORT.md) | 专门的 `import` 权限 | 不由可读、可写或审阅推断。保留旧来源，原先评分、验证标签和相似度均无权核准 |

操作权只授予该范围的读者，缺项即无权。`session:会话` 只给该会话。`self:主体` 要求登记该主体，同一主体可跨已登记会话读取。`project:项目` 和 `shared:组` 同时检查写入时及当前读者。无全局公开写入。换号或撤权要发布下一版授权，旧连接和旧分页作废。撤回清单只增不减。[授权表说明](MIGRATION_ACCESS.md)

同一账户、主体和会话以 `token` 重试相同提交，可取得首次回执。更换参数报冲突。回执里的 `committed_state` 指提交时状态，当前资格用 `get` 重新检查。每次调用都与发证共用锁，在事务内重查。重试前先区分版本过期与提交结果未知。

## 存在哪里

受管账户把新写入和订正的正文分版写入 `originals/` 下的独立 Markdown。`managed.sqlite3` 保存归属、原件定位、检索列、状态、回执和批次。两者都是明文，必须按完整账户保管。各入口先核对读者再从原件取文。旧格式账户须由整户维护者在[副本升级](MARKDOWN_ORIGINALS.md)后再写入。桌面个人 `journal.json`、旧式首笔转述和 P4 档案没有这套授权，不自动合并或双写。没有把检索命中接入事实推导或执行。审阅只确认所审版本，行动仍需独立授权。没有防范能改写整个本机账户的程序，未验收掉电和生产身份。

**验证方式**　在仓库根运行 `python -m unittest discover -s tests -p test_managed_records.py`。**运行表现**　合成账户可分权查阅和审阅，撤权后旧连接停止服务。两个写入人同时修改同版只有一人成功，提交前失败可用原令牌重试。生产切换另按[回退与门禁](MIGRATION_READINESS.md)验收。

### 记录多了，怎样加快查找

当前开发分支支持[受管索引与检索](MANAGED_SEARCH.md)。支持相应 SQLite 模块时，新建库随写入编目。旧库可以照常查询，需要加速时由持有人指定维护者，先备份，再按[整户核对步骤](MANAGED_IMPORT.md#受管目录慢时如何核对)重建一次。普通读者无需维护权。已发布的 dev12 安装包仍使用原有查询路径。

## 在受管工作台查原件

**查看或确认自我说明**　已由持有人登记的账户可在本人范围查看[自我六问](SELF_VIEW.md)。普通窗口只读六问。如需确认或修订关联，持有人还需在本机启动命令中指定 `--holder-key-file`，操作会话须有本人范围复核权。下方按项目绑定的例子只用来核对原件。

以下命令使用与上例相同的账户。`--home` 指向已经签发、初始化的受管目录，必须使用绝对路径。会话由可信本机操作员选定。命令中的账户和会话名称仅标识已经核实的身份，不是登录凭据。本机共用账号无法隔离时不要使用。

```bash
python -m lingshu managed --home /absolute/path/to/account --account demo --subject author --session s --open
```

- 先确认右上角的主体与会话。按范围、图书馆／日记／联系人和验证状态过滤，用标题、正文片段、旧标签、同义词或功能名搜索。顶部进度只统计当前页。
- 展开「日期、用途与旧件条件」，选择本版记入日或事件发生日，填单边或两端日期，按「应用筛选」。日期含首尾。用途按整项精确匹配。旧件可另填观测位置、工具与观测日，列表区分原文命中与目录线索，条件待核只供查证。「清除条件」只清除这组筛选。旧件没有注明发生日或用途时，选定对应条件就不会命中。
- 同样的条件可传给 `author.search(purpose="校对", date_by="occurred", since="2026-04-01", through="2026-04-30")`。默认 `date_by="known"` 按当前修订的 UTC 记入日筛选，核准、重开都会留下新修订。发生日按明确填写的日历日查询，与原文中的相对时间无关。新增可传 `occurred_on="2026-04-01"` 和 `purpose="校对"`（最多 64 字符）。订正时省略沿用原值，传 `None` 清除。
- 打开详情看状态、审阅依据和版本。旧库记录可点「旧库原件」查看旧编号、原文条件、反证和文件定位。旧版标注即使写着 `verified`，原件仍只供查证。
- 作者新增或订正后，新版本回到「未验证」。上例中的审阅人另以 `--subject reviewer --session r` 打开，同一版本只有核对依据后才可核准。核准内容有疑问时选「重新核验」。人工确认撤回后不再交付整条历史。
- 同一版被抢先修改时，旧表单停止提交，可先复制输入再重开。撤权、撤回等导致无法确认读权时清空旧视图。服务逐次检查授权。页面打开期间约每四秒复查，恢复可见时也复查，后台休眠会延迟清屏，已复制内容无法收回。换号请停止服务后重新绑定。

**验证方式**　在源码目录运行 `python -m unittest discover -s tests -p test_managed_studio.py` 和安装浏览器测试依赖后的 `python scripts/studio_browser.py -k managed`。**运行表现**　合成账户能区分作者与审阅者。窄屏读写、旧状态展示、证据引用、撤回、过期表单及撤权清屏均有断言。页面只服务本机，不能用来签发授权、批量迁移或维护整户索引。

## 同时查阅个人库和受管库

在含有 `unified` 的源码或安装版中，持有人可以给一个本机只读页面绑定两个已有目录。先用 `python -m lingshu unified --help` 确认入口。以下示例里的目录、人员和会话都需要替换为已经登记的值。

```text
python -m lingshu unified --workspace ./personal --project local --owner lin --home ./account --account demo --subject lin --session desk --holder-key-file ./keys/holder.key --open
```

两个目录不能互相包含，凭据须独立保管。个人所有者、受管主体、实际操作人和持有人必须一致，还要核对持有人凭据、人工会话和本人范围。任务角色或代理会话不能借此打开个人库。页面每次只查一个来源，切换后原选项和引用失效。

### 看懂同一篇记录的不同版本

例如周三的排练改到了周六。点开详情里的「查看记录编号、版本与来源」，先看来源和前一版本，再看发生与获知时间，最后查依据。核准过周三的排练单，不代表周六也已经核准。

| 详情中的信息 | 个人库 | 受管库 |
| --- | --- | --- |
| 原件 | 正文与当时说的原话分开 | 订正后的正文与旧库原文件分开 |
| 版本 | 订正产生新编号。仅连接可见的前身 | 同一编号下有不同版本。核准指向当时核对的版本 |
| 时间 | 保留发生时间的偏移，另列获知时间 | 发生日只有日期，不能补成零点。记入时间另列 |
| 证据 | 各条依据路径独立，路径内的条件共同成立。反证、缺件和可读性分开 | 核准、审阅依据与当前可用范围分开。历史只供参考 |

`get` 原有的 `item` 保持原样，旁边的 `material` 提供 `original`、`version`、`evidence`。正文摘要按未规范化的 UTF-8 计算，查旧件时按原始文件字节计算。缺少的判据留空，个人论证不会生成受管核准。可见性由两边的原入口复核。撤回件和已失效的引用不能靠摘要读取。

### 隔离副本对账

`lingshu.kernel.material.reconcile` 只处理已获准查阅的版本。在固定查询条件和视图下，为每份来源指定独立清单号，以来源、记录号、版本号、原件类型核对一组材料。副本须与重新核读的整份详情逐字节一致。正文没变但审阅或适用状态变了也要停下复核。对账件含明文，留在授权范围内，不向浏览器开放打包或导入。调用方仍需检查权限和快照。

这一步不证明清单之外的记录完整。不可读历史、撤回、提交、旧回执及未知扩展字段仍须从原账本保存，不能从查询结果反建。不要复制持有人凭据或用旧会话恢复授权。双库入口不搬库，也不接管 DSH。

运行 `python -m unittest discover -s tests -p test_unified_read.py` 可复验双库详情、个人账本重放、漏件与重号、同文不同条件、换版、撤回及交付前撤权。
