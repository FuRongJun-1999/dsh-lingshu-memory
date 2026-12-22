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

受管账户可连接[DSH 显式查证和自动调阅](DSH_MIGRATION.md#受管原件入口)。

## 先绑定身份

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
| `scopes`、`search`、`get`、`history` | 已签发，账户、主体和会话相符 | 只在可读范围内按标题和正文查找。翻页传回 `snapshot` 和 `offset`，有新写入时重新查。旧版只供回看 |
| `add`、`edit`、`withdraw` | 在指定范围有 `write` | 图书馆 `library`、日记 `diary`、联系人 `contacts`。修改须带 `id` 和 `expected`，不得换范围。撤回立即停止按号、历史和检索交付 |
| `verify`、`reopen` | 有 `review`，注明依据、目标版本，核准另需证据引用 | 留下审阅人、时间和所审版本。依据真实性由审阅者负责。重开及编辑均回到未验证 |
| [旧资料迁入](MANAGED_IMPORT.md) | 专门的 `import` 权限 | 不由可读、可写或审阅推断。保留旧来源，原先评分、验证标签和相似度均无权核准 |

操作权只授予该范围的读者，缺项即无权。`session:会话` 只给该会话。`self:主体` 要求登记该主体，同一主体可跨已登记会话读取。`project:项目` 和 `shared:组` 同时检查写入时及当前读者。无全局公开写入。换号或撤权要发布下一版授权，旧连接和旧分页作废。撤回清单只增不减。[授权表说明](MIGRATION_ACCESS.md)

同一账户、主体和会话以 `token` 重试相同提交，可取得首次回执。更换参数报冲突。回执里的 `committed_state` 指提交时状态，当前资格用 `get` 重新检查。每次调用都与发证共用锁，在事务内重查。重试前先区分版本过期与提交结果未知。

## 存在哪里

受管账户用 `managed.sqlite3` 保存逐版记录、回执和批次，使用本地明文和 SQLite 事务。各入口共用这份受管存储。桌面个人 `journal.json`、旧式首笔转述和 P4 档案没有这套授权，不自动合并或双写。没有把检索命中接入事实推导或执行。审阅只确认所审版本，行动仍需独立授权。没有防范能改写整个本机账户的程序，未验收掉电和生产身份。

**验证方式**　在仓库根运行 `python -m unittest discover -s tests -p test_managed_records.py`。**运行表现**　合成账户可分权查阅和审阅，撤权后旧连接停止服务。两个写入人同时修改同版只有一人成功，提交前失败可用原令牌重试。生产切换另按[回退与门禁](MIGRATION_READINESS.md)验收。
