# MCP adapter（stdio）

**[1.1.4 群友试用包](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.1.4)**　[人格选择与隔离](V4_TRIAL.md#看到人格冲突时) · 本次不更新 npm。　[四步使用](V4_TRIAL.md) · [聊天来源](V4_HOST_CHAT.md) · [七工具接口和复验步骤](V4_1_1.md) · [反馈与限制](V4_ISSUES_1_1.md)

本轮仍提供七个标准工具。按[1.1.4 接口说明](V4_1_1.md)了解聊天来源、当前工作身份、跨会话修改与缺项补查。可从[本轮验收](V4_J_CHECKS.md)、[备份核对](V4_B_CHECKS.md)和[联系人验收](V4_T_CHECKS.md)核对可用范围。以下单独保留旧实验记录。

> 文中影子库入口、命令与分层均对应[冻结源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。主线已移除旧运行时。当前请看[升级说明](UPGRADE.md)、[个人工作台接入](CODEX_STUDIO.md)与[受管宿主接入](DSH_INSTALLED.md)。

> 此页记录旧版实验。新接入请停用旧的 `--root` 配置，参见[统一账本与旧库导入](SINGLE_JOURNAL.md)。

`scripts/lingshu_mcp.py` 把隔离影子运行时暴露成 MCP server：**stdio + 换行分隔的 JSON-RPC 2.0**，纯标准库。

## 受信宿主的只读入口（#72 B1）

宿主先通过独立控制通道核验用户，再为每条私有连接启动一个专用进程。宿主固定代码、解释器、库路径、时钟和输入输出管道，清理启动环境。调用者只能发送 MCP 消息。以下为接线示意，`authority` 由宿主实现，`connection_handle` 由宿主保存。

```python
from scripts.lingshu_mcp import serve_hosted
from shadow_runtime.host_session import Grant, SessionDenied

def resolve():
    live = authority.lookup_live(connection_handle)
    if live is None:
        return None
    return Grant(live.session_id, live.tenant, live.principal, live.clearance,
                 live.auth_epoch, live.policy_generation, live.expires_at)

try:
    exit_code = serve_hosted(store_root, resolve=resolve, stream=private_input)
except SessionDenied:
    exit_code = 1
```

- 标准输出只接这条连接。解析器每次查询权威会话状态，过期时间使用 Unix 整秒。禁止从请求、启动参数、环境变量或画像中拼出授权。连接失效后关闭进程，重新核验再建立新连接。
- 入口只提供 `memory_read` 和 `memory_get`，同时受读者名单和敏感度 0 限制。默认敏感度 1 的记录在此不可读。游标不能转移到另一条连接。工具没有写入、来源展开、运维状态或登录能力。
- 建连时锁定完整会话和库标记的租户。查询参数 `at` 只选择记录的时间点。读取中和整批回复发送前重新核验，发现到期、时钟回退、授权变化或解析异常时丢弃结果。发送前检查与操作系统写出之间仍有时间窗口，无法撤回已交给管道的数据。
- 运行账户必须独占库目录和控制通道。能直接读文件、替换解释器、注入代码或以运行账户启动旧 CLI 的人可以绕开此入口。应使用独立系统账户和目录权限隔离，禁止给普通用户透传旧命令。库自身仍为合成数据影子运行时。

`tests/test_host_session.py` 用合成解析器和独立进程测试边界。下节覆盖凭据验证，真实账号部署与画像辅助核验仍待验收。

### 普通用户的定位符与翻页（#72 D）

`serve_hosted` 和 `serve_shared` 只把本页可见条数放在 `records`。旧版普通客户端需重新检索，取 `hits[i].locator.id` 原样传入同一连接的 `memory_get.node_id`。不再返回修订号、摘要或物理编号。保存的旧编号、其他连接的引用、已失效的修订和不再可读的记录都返回 `{"found": false}`。每次回读仍会检查实时身份、权限、条件与时间。完整性故障仍阻断交付。

- 引用和游标按连接生成，合计最多保留最近使用的 4096 个，仅保存定位和翻页信息。重连、换号或淘汰后需重新检索。不得将引用当作凭据或跨会话书签。
- 翻页保持原查询、页长和时间，省略 `at` 沿用上一页的查询时刻。游标绑定当前可见且条件、时间明确匹配的修订集合。隐藏记录的增改不影响翻页。可见集合变化或游标无效时收到 `POLICY_CHANGED`，应重新检索。每次交付仍核对完整快照与实时授权。
- 检索只用正文参与词项匹配与评分。条件未确定的记录不参与普通检索、日期桶选择或翻页。先过滤再按桶截断，同分按分配先后排序，避免第 9 和第 10 条在字符串排序时反转。正文中实际包含的数字或编号仍可被搜到。

独立启动的 CLI 和 MCP 继续使用原物理编号、游标和租户级诊断。它们以及进程内的 `HostReader.read` 响应仅限受信宿主使用。普通入口不隐藏执行时间、全库完整性故障或正文中主动披露的信息。用 `python -X utf8 -B -m unittest discover -s tests -p "test_hosted_privacy.py" -v` 复验。

## 单进程凭据实验（#72 B2）

在隔离环境安装 `python -m pip install -e ".[host-auth]"`，然后运行
`python -X utf8 -B -m unittest discover -s tests -p "test_host_credentials.py" -v`。
测试现场生成合成口令、Ed25519 密钥和恢复码。缺少可选依赖时本地会跳过该模块，不能据此认定凭据测试通过。

受信宿主预先选定一个合成账号，独占一个 [Authority](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/host_credentials.py>) 实例。下面演示单个进程内的一条私有连接。注册、签名和恢复均走宿主的独立控制通道。示例中的 `control` 由测试宿主提供。

```python
from scripts.lingshu_mcp import serve_hosted
from shadow_runtime.host_credentials import Authority
from shadow_runtime.host_session import SessionDenied

# 仅在建立合成账号时执行一次。公钥由受信宿主预先审核并绑定到该账号。
host, code = Authority.enroll(tenant, principal, password=control.initial_password(),
                              public_key=control.registered_key())
control.deliver_recovery_code(code)
del code

try:
    attempt = host.begin()
    signature = control.sign_login_challenge(attempt.challenge)
    session = host.login_key(attempt, signature)
    try:
        exit_code = serve_hosted(store_root, resolve=session, stream=private_input)
    finally:
        session.close()
except SessionDenied:
    exit_code = 1
```

- 密码路径用 `host.login_password(attempt, control.read_password())` 替代上面的签名和验签两行。口令为 15 至 1024 字节，使用随机盐、scrypt（N=131072、r=8、p=1）和恒时摘要比较。每次派生约需 128 MiB。两条路径任选其一，只允许普通只读操作。没有多因素认证、通行密钥或真人在场证明。
- 签名覆盖用途、实例、租户、主体、认证代际、只读范围、到期时间和随机数。宿主保留原始尝试对象，对签名端仅传递挑战字节。挑战有效 60 秒，验证失败也会消费。连续五次核验失败暂停登录 60 秒，未完成尝试和有效会话合计上限为 64。会话有效 300 秒，登出后不再签发授权。
- 恢复码为随机的 32 字节，单独交付并保管。通过受保护的恢复入口调用 `host.recover(code, password=new_password, public_key=new_registered_key)`，须提供与当前值不同的密码和已审核公钥。成功后旧码、旧凭据、待验证挑战和已登录会话均失效，返回的新码须重新独立交付。
- 禁止把任何凭据、恢复码、签名或会话句柄交给模型、工具参数、启动参数、环境变量、记忆或日志。宿主必须控制公钥注册、密钥归属验证和输入输出。不要把任意上传的公钥当成已审核的密钥。

**验收边界**　本实验在单一进程内用同一把锁串行处理核验、签发与恢复。测试覆盖 8 线程并发重放以及恢复和登录竞争。状态只在内存中，进程退出后丢失，复制进程不能接管会话。不要为同一账号启动多个独立签发实例。跨进程共享撤销、持久化、可信恢复通知、登录界面和真实用户效果均未验证。已有独立认证服务的宿主继续使用上节的实时解析器。

## 本人自述与画像核验（#72 B3）

此实验复用上一节的单进程 `Authority`，仅处理合成标签。默认关闭。所有资料操作均在独立的受信界面中完成，MCP 工具不接收画像、签名或来源参数。宿主负责确认来源，在释放记忆前把本次获准的证据交给 `check_profile`，并始终使用该账号的实时 `session` 解析器。没有可比样本时仍执行凭据和普通权限检查。

每次查看或变更均须单独签名。以下示例只演示启用操作。宿主须让本人看到并核对签名对应的账号、用途、操作、值和版本，不能自动批准模型发来的指令。

```python
version = host.profile_revision(session)
message = host.prepare_profile(session, purpose="identity_check",
                               revision=version, action="enable")
signature = control.confirm_and_sign(message)
host.confirm_profile(session, message, signature)
# 变更使旧连接失效。后续操作须重新登录。
```

| 操作 | 条件与效果 |
|---|---|
| `enable` | 明确授权身份核验，采集范围限下列两种合成标签。个性化授权在此无效。 |
| `view` | 本人签名后返回只读副本，分开展示自述、观察、版本和是否待复核。 |
| `declare` / `forget_declaration` | 本人签名建立、纠正或清除语言自述。值仅限 `zh`、`en`。当前输入无法直接改写基线。 |
| `confirm_observation` / `forget_observation` | 观察值仅限 `interactive`、`batch`。至少两个已核验会话的样本一致，再由另一个会话签名确认。清除时同时丢弃候选。 |
| `review` | 冲突后须重新登录并独立签名解除冻结。保留原基线，须再次登录才可读。 |
| `withdraw` | 即使处于冻结状态也可签名退出。清空基线和候选，旧会话、待签操作与未完成登录失效。可继续使用密码或公钥登录。 |

宿主以 `host.check_profile(session, source="owner", value="zh")` 比较本人当前语言自述，以 `source="host"` 比较宿主观察到的交互模式。两类来源不能混用。模型推断、转述、网页和工具输出均不能提交为证据。宿主不得根据请求里的来源声明给数据重新贴标签。确认前，观察候选最多 32 条，每条有效 600 秒，每个会话只计一次。若同一会话给出相反值，则移除它原来的样本。确认挑战绑定证据摘要，待签期间样本改变或过期会使签名失效。

签名挑战有效 60 秒，绑定主体、会话、代际、用途、版本、操作、值和随机数。任何变更都推进版本并撤销现有会话。匹配不改变权限。任一已确认字段冲突时，宿主冻结该账号的普通读取并清除候选，直至独立签名复核或撤回。控制界面应在 `SessionDenied` 后停止当前读取，不向对话透露冲突字段。恢复账号会清空该进程的画像并重新默认关闭。

运行 `python -X utf8 -B -m unittest discover -s tests -p "test_host_profile.py" -v` 复测。实现只保留进程内当前版本，不保留历史画像或撤回前的副本。宿主需自行丢弃已取得的视图与缓存。测试覆盖发送前撤回，无法收回已发送内容。尚未验证多进程同步、真实界面、备份恢复和真人误判率。

### 一样的信号能分辨两个人吗（#72 B4.2 合成对照）

假设两次登录都持有有效测试凭据。两个人都声明使用中文，也都选择交互模式。宿主目前看到的信息一样，不能仅靠这两项特征断言是谁。反过来，本人换了语言也会产生冲突。

[对照用例](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_host_profile.py>)给两个模拟身份各安排相同的九个输入。语言取相符、不同、缺失三种状态，模式也取这三种状态。每条都从临时密码或临时密钥登录，实际通过受限读取接口核对结果。评分标签不会传给宿主。表内每行是一种凭据、一个身份的九次观测。

| 已确认的辅助信息 | 可以读取 | 触发复核 | 两项都缺失时 |
|---|---:|---:|---|
| 未启用 | 9 | 0 | 仍按凭据和授权判断 |
| 仅语言自述 | 6 | 3 | 同上 |
| 仅交互模式 | 6 | 3 | 同上 |
| 两项都用 | 4 | 5 | 同上 |

合计 144 个合成场景，100 次读取、44 次复核。前五种输入保留原有的 80 个场景，另 64 个只缺一项。再用四个独立对照反转完整信号的到达顺序，结果一致。出现冲突时，原会话、并行会话和新登录都不能读。测试端签署复核后，旧连接仍然失效，只有再次登录才可读。

```bash
python -X utf8 -B -m unittest discover -s tests -p test_host_profile.py -k test_synthetic_owner -v
```

需要安装可选的 `host-auth` 依赖。缺少依赖时会跳过，不计作通过。只保留合成授权实验，不读取真实档案或真人登录记录。两组相同的人工输入无法估计真实误判率，自动签署也不能衡量人工复核效果。真实验收还需独立测试宿主、参与者明确同意、按参与者和时间隔离的评测及撤回机制，本项仍开放。

## 共享设备换号（#72 B4.1）

共享同一个展示界面的账号使用同一份 [SharedHost](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/shared_host.py>)。在单进程合成实验中，宿主为每次登录提供新的私有输入流、独立输出队列和上节的实时会话。切换由受信界面发起，不能从 MCP 消息触发。两个独立的账号登录不会自动互相登出。

```python
from scripts.lingshu_mcp import serve_shared
from shadow_runtime.shared_host import SharedHost

# 每个共享界面只建立一次。以下控制接口和队列由受信宿主提供。
display = SharedHost(store_root, purge=control.clear_display_and_queues)

def serve_account(private_input, private_output):
    connection = display.switch(authenticate=control.fresh_login,
                                deliver=private_output.try_enqueue)
    return serve_shared(connection, stream=private_input)
```

1. 首次接入、换号和 `display.sign_out()` 都会清理界面。旧会话先失效，然后 `purge()` 必须清空宿主的预览、授权缓存、游标及待发队列，阻止后台任务重新显示旧结果。只有明确返回 `True` 才能继续登录。失败时须保持界面锁定，不能恢复旧会话。
2. `authenticate()` 在独立控制通道返回新登录的 `Session`。等待期间再次换号或退出，会取消尚未完成的登录。旧连接晚到的关闭操作不会关闭新连接。宿主须同时停用旧输入管道，唤醒仍在等待读取的线程，禁止把同一条输入流交给下一个账号。
3. `deliver(frame)` 接收带换行符的 JSON 字节串。包括解析错误在内的所有响应都经私有队列发送。入队前重新检查当前连接、权限、会话和画像冻结状态。仅成功入队时返回 `True`，失败会终止连接。流结束时也会撤销会话并清理界面。
4. 入队与换号互斥，入队期间还持有账号锁。清理和入队回调必须快速、不可重入，禁止在其中等待网络、调用账号或换号接口。队列消费者须配合清理屏障，避免在换号后显示已经取出的旧帧。已交给外部客户端的副本无法远程撤回。

共享入口只有普通检索和回读权限。它不提供导出、状态、写入或换号工具。独立 CLI 仍接受操作员指定身份，必须通过系统账户和库目录权限隔离。导出清单另由 `framework/export_locators.py` 检查导出授权、快照和逐节点权限，不能用一次普通读取替代。

运行 `python -X utf8 -B -m unittest discover -s tests -p "test_shared_host.py" -v`。测试使用合成账号和宿主回调，覆盖换号时清理失败、旧批量回复、迟到登录、队列拒绝、权限撤销、游标重放和 CLI 隔离边界。实际设备的缓存清理、跨进程协调和真人识别效果仍需独立验证。

## 独立启动（仅限可信操作员的隔离实验）

以下旧入口允许操作员自行指定身份和权限，不能作为多用户认证服务。下文四工具说明均针对这个入口。

```text
python -X utf8 -B scripts/lingshu_mcp.py --root ./store --principal alice --tenant local --clearance 2
```

`--root` 指向一个已 `init` 过的目录（`scripts/lingshu_cli.py init --root ./store`）。本进程只服务**一个**调用者身份：principal / tenant / clearance 全部来自启动参数。

## 写入重试的来源边界（#72 C）

独立 CLI 与 MCP 写入时把操作员指定的写入主体作为 `human` 来源，不再把入口名称写成来源。直接调用存储接口时仍可提供不同的原始来源。调用者须自行核实主体与归因，指纹只检查请求是否一致。

- 同一租户、写入主体、操作和 token 下，`source_kind` 或 `source_id` 改变会返回 `TOKEN_PAYLOAD_CONFLICT`。独立 CLI 和 MCP 可以双向重试。
- 对旧版忽略来源的已提交指纹，先核对旧摘要、回执及对应历史修订，再逐项比对落盘来源。通过后返回原回执，不重写旧摘要或来源。证据残缺时不会当作新写入。
- 老版本可能把 `adapter` 或 `mcp` 记成来源。无法据此推断当时的真人身份。升级后以不同来源重试会冲突，可用原操作、原 token 和原租户及主体调用存储层 `Read.receipt` 查询，避免另换 token 重复写入。不要把入口名当成通配符。

### 创建请求的首次时间与重试（#72 F）

首次调用 `write` 或 `memory_write` 时，省略 `at` 使用该入口的当前 UTC 秒。也可指定时间。首次提交成功后，无论当初是否指定时间，同一作用域的重试都可省略 `at`，空字符串和纯空白也按省略处理。重试会在写锁内核验原回执和对应修订，复用首次写入的时间起点，再比较完整指纹。

| 重试输入 | 其他参数与首次一致时的结果 |
|---|---|
| 省略时间，跨秒或换入口 | 返回原回执 |
| 显式指定首次时间 | 返回原回执 |
| 显式指定不同的有效时间 | `TOKEN_PAYLOAD_CONFLICT` |
| 时间格式非法 | `INVALID_INSTANT` |

复用时间不会恢复过期身份，也不会覆盖正文、读者、密级、来源或区间终点。直接调用存储接口仍默认严格比较两条时间轴。此规则限已提交的创建请求，不扩展到修改或检索翻页。遇到取消、恢复未决或证据损坏时，先用原作用域查询回执并处理异常，避免换 token 重复写入。

## 已实测的范围（不含推测）

| 项 | 状态 |
|---|---|
| 行协议直接驱动（initialize / tools/list / tools/call / ping） | **已实测**（`tests/test_mcp.py`，35 例，跑法与门禁同） |
| 写入→检索→状态往返 | **已实测**（写回 `node_id`/`revision`，读回 1 条并给出 locator） |
| 拒绝走 `isError: true` + `error_code` | **已实测**（`NOT_FOUND_OR_DENIED`） |
| 未知工具/方法/坏行 | **已实测**（`-32602` / `-32601` / `-32700`，坏行后流不断） |
| 官方 SDK 握手（Python mcp 1.30.0 / Node @modelcontextprotocol/sdk 1.32.2） | **由外部复测实测**（2026-12-07），不是本仓自测 |
| DSH 宿主整链接线 | **已实测（2026-12-07）**：用 `dsh <profile> --patch <overlay> <任务>`（headless 是 profile 名，不要写进任务文本） 真实加载 @deepseek-ai/dsh-mcp-client，工具以 mcp__lingshu-memory__memory_{write,read,get,status} 暴露，写入回 node-1/rev 1，读回同 content_sha；web profile 已登记，需重启 DSH 生效 |

## 整词检索

默认 `legacy` 模式沿用现有索引和召回策略。中文倒排按单字取候选，日期或会话补充还会使用子串。因此搜「好我」甚至可能命中只有「好」的正文。

要启用可选的 `words` 模式，在受信环境安装 `python -m pip install -e ".[word-search]"`。无需重建索引。CLI 例子如下。

```text
python -X utf8 -B scripts/lingshu_cli.py read --root ./store --query "天气 我们" --match-mode words
```

独立和宿主 MCP 的 `memory_read` 都接受 `{"query":"天气 我们","match_mode":"words"}`。翻页时保持模式一致。缺少可选依赖或模式不合法时明确报错，客户端需主动选择是否改用默认模式。

- 连续汉字作为一个查询词，连续英文字母、数字和下划线作为一个词，英文忽略大小写。其他字符分隔词项。全部查询词都必须命中正文，词序不限。纯分隔符查询会被拒绝。
- 正文中独立的连续词段可直接命中。对连续汉字，还接受 jieba 0.42.1 搜索模式输出的词及词典子词，关闭 HMM。对「今天天气很好我们出去走走」，「天气」「我们」「走走」都能命中，「好我」不能。正文若明确写有独立的「好我」则仍能命中。
- 先校验读者、密级、条件与时间，再对候选正文分词，最后排序和分页。整词模式不使用物理编号、会话子串或日期补齐，也不把正文或查询加入共享词典。
- 词典边界可能有歧义，长句和专业词可能漏召回。可把长句拆成多个词查询。首次调用需加载本地词典，后续按进程复用。此选项不改变授权或提供语义检索。

## 读取时间与权限

CLI 的 `read`、`get` 和两种 MCP 入口的 `memory_read`、`memory_get` 均只检查清单中的当前修订。`at` 按 UTC 过滤该修订的生效区间，包含起点、排除终点。查询过去的时刻不会切换到旧版本或恢复旧权限。

例如 1 日写入「兰花旧址」，3 日修改为「兰花新址」并立即生效。在读者始终有权、其他条件不变时，检索「兰花」和按有效定位符回读的结果如下。

| 发起查询的阶段 | 查询时刻 | 检索 | 回读 |
|---|---|---|---|
| 修改前 | 1 日生效后 | 1 条 | 兰花旧址 |
| 修改后 | 同一个 1 日时刻 | 0 条 | 未找到 |
| 修改后 | 3 日生效起点 | 1 条 | 兰花新址 |

普通连接在修改后需重新检索获取定位符。`records: 0` 或 `found: false` 不能证明历史上没有记录。无匹配、无权和旧修订不可达时，普通入口不会附加旧版存在性、条数或时间缺口提示。运维入口的拒绝和完整性错误仍须按错误处理。

## 读回的截断是显式声明的

- 写入有两个上限，先到者生效：65,536 个 Unicode 码点，或规范化请求 131,072 字节（中文约 4.3 万字）。超限回 CONTENT_TOO_LONG，error.data 给 limit_chars 与 limit_bytes。
- memory_read 每个命中带 body（预览）、body_length（截断前长度）、truncated、limit（预览上限，不是命中条数上限）。
- 当前预览上限：MCP 400 码点、CLI 120 码点；超出时 truncated=true 且 body_length 可核对。
- 需要全文时把 memory_read 返回的 `hits[i].locator.id` 传给 memory_get 的 `node_id`。

## 帧与入参的硬限制

- 所有 stdio 入口在执行工具前解析整帧。对象中出现重复键（包括转义后相同的键）时整帧返回 `-32700`。无 `id` 的通知不会执行工具，也不返回结果。写入请使用带唯一请求 ID 的 `tools/call`。
- 每批最多 16 项，包括通知。超限时整批不执行，返回 `-32600`，纯通知批次仍保持静默。客户端应拆分更大的批量。单帧通过预检后，各请求仍分别提交，不提供跨请求事务。

- 单帧上限 262,144 字节（**不含行尾换行**）：正好 262,144 字节的帧通过，262,145 被拒并回 -32600（message 为 request too large: limit 262144 bytes），流继续可用（旧 lab 的 256KB 上限已搬过来）。
- 入参只接受 schema 里声明过的键，多余键回 -32602（unexpected argument: ...），不做静默忽略。
- 参数类型错（如 limit 传字符串）回 -32602，客户端 SDK 侧表现为 MCPError。

## 官方 SDK 握手（本仓 2026-12-07 实测记录）

用 Python 官方 SDK 的真实 stdio_client + ClientSession 跑通。本机装的是 mcp 2.3.0，外部复测环境装的是 1.30.0，两个版本都在同一组四工具上握手成功：

~~~text
protocolVersion: 2024-11-05
serverInfo: lingshu-shadow-runtime 0.1.0
tools: ['memory_write', 'memory_read', 'memory_get', 'memory_status']
write is_error: False   {"audit": "ok", "commit_status": "committed", "durability": "process", "node_id": "node-1", "revision": 1}
read  is_error: False   {"hits": [{"body": "night shift banana", "body_length": 18, "truncated": false, "limit": 400}]}
get   is_error: False   {"found": true, "body": "night shift banana", "body_length": 18}
refused is_error: True  {"error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate", "outcome": "error"}
typed call raised: MCPError limit must be an integer
~~~

边界：这一节只覆盖客户端 SDK 层；宿主整链见下一节（DSH 已实测，其它宿主未实测）。

## DSH 宿主接线实测（2026-12-07）

用 DSH 自身插件栈加载本适配器（先用 overlay 验证，不改 web 配置）：

~~~text
node bin.js <profile> --patch lingshu_mcp_overlay.yml headless "<任务>"   # headless 本身就是 profile，别再传 --profile
→ 工具名: mcp__lingshu-memory__memory_get / memory_read / memory_status / memory_write
→ memory_status: root=<store 根>, node_revisions=0, marker=true, manifest_valid=false, store_wide{manifest=true}
→ memory_write: commit_status=committed, node_id=node-1, revision=1, durability=process, audit=ok
→ memory_read: records=1, body=dsh-wiring-probe, body_length=16, truncated=false, locator id=node-1
~~~

web profile 已登记同一服务（<DSH_HOME>/profiles/web/cordis.patch.yml 的 mcp-lingshu-memory 块，改前备份为 .bak-mcp-lingshu-<时间戳>）；patchReload=startup，重启 DSH 后才生效。

## 协议要点

- 版本：`2024-11-05`；每条消息一行 JSON，没有 `Content-Length` 头
- 方法：`initialize`、`notifications/initialized`（无响应）、`ping`、`tools/list`、`tools/call`
- 响应：成功 → `result`；协议错误 → `error{code,message}`；**业务拒绝**放在 `result.isError = true` 里，正文是 JSON 字符串
- 直接抛出的完整性异常走 `error(-32603)`。运行时检测到审计链异常并拒绝内容操作时走 `isError: true`，正文含 `INTEGRITY_FAILURE` 和 `reconcile_audit`，见 [RECOVERY](<RECOVERY.md>)。

## 工具

启动时可选 `--read-only`：此时仅列出并接受 `memory_read`、`memory_get`；按名字直接调用写入或全库状态返回 -32602。该选项只限制这个 MCP 工具面，底层仍会写审计与锁文件，也不限制 shell 或其它拥有文件访问权的进程。默认仍提供下表四项。

| 名称 | 入参 | 返回 |
|---|---|---|
| `memory_write` | `content`、`token`（幂等）、`at`、`readers`、`sensitivity` | `commit_status`、`node_id`、`revision`、`audit` |
| `memory_read` | `query`、`limit`、`at` | `records`、`hits[]`（locator + 正文前 400 字） |
| `memory_get` | `node_id`、`at` | `found`、`locator`、完整 `body`、`body_length` |
| `memory_status` | — | `node_revisions`、`counts_scope`、`marker`、`manifest_valid`、`broken_node_ids`、`shared{manifest,unreadable_revisions}` |

写入者本人**必须**在 `readers` 里，否则运行时拒绝（`NOT_FOUND_OR_DENIED`）——这是设计规则，不是 adapter 的额外限制。

## 边界

1. **无认证**：谁能启动进程谁就是这个身份。不要把它直接暴露到网络。
2. **单写者并发**：并发由运行时的跨进程写锁兜底（`locks/write.lock`），adapter 不额外排队。
3. **只读词法检索**：中文不加空格时整句算一个词项，检索不稳（同 [QUICKSTART](<QUICKSTART.md>))。
4. **不是生产部署**：文件 + fsync，不是 WAL/CAS；掉电未验证。
5. **没有 resources / prompts / 流式**：只实现 tools 这一层。


## 库的「已初始化」怎么判定

- `scripts/lingshu_cli.py init --root <dir>` 会在根下写 `store.json`（`{"format": 1, "tenant": ...}`）。
- 没有 `store.json` 时，只有**加载器自己也认的清单**才算旧库：`manifest.json` 必须是对象、
  键集完整（schema_version / node_seq / content_generation / policy_generation / graph_epoch /
  nodes / manifest_sha）、`nodes` 是对象、`manifest_sha` 与内容一致。这条判据由
  `shadow_runtime.store.validated_manifest` 提供，加载器与门禁共用。
- 两者都不满足 → `STORE_NOT_INITIALISED`（`-32602`，`data.next_action` 给补救命令），**且不创建目录**。
- 老库两条出路：库里有合法清单就直接可用；一条都没写过则重跑一次 `init` 补标记。
- 换租户重跑 `init` 会改写 `store.json`，输出报 `state: tenant-changed` 与 `previous_tenant`；
  旧记录不丢，新租户看不到它们。

## 三个行为约定

- `readers` 传空数组等同「没给」：实际读者上限是服务端 principal，本服务不提供「谁都不可读」的写入。
- 正文被改过一条时**整库读失败**（fail-closed，`INTEGRITY_FAILURE`；MCP 侧只给 `code/message`，`next_action: inspect_store` 只出现在 CLI 的输出里）；
  `memory_status` 把该条记进 `broken_node_ids` 并从 `node_revisions` 里扣掉，按原始字节写回即可恢复。
- `token` 是 1–128 字符，`content` 至少 1 字符且必须能编码成 UTF-8；越界回 `-32602` 并说明字段与边界。
- 重试已提交的创建请求时保留原 token，省略 `at` 或传首次时间。显式改变生效时刻会产生冲突。
- `memory_status` 的 `status_schema` 目前是 7；字段集换过两次，客户端应按它判断版本，`serverInfo.version` 取自当前源码的 `pyproject.toml`，与工作台安装包使用同一个版本定义。每次测试都检查初始化响应。当前提交带有版本标签时，还会核对去掉 `v` 前缀的标签。存储契约版本仍见 `spec/core.json` 的 0.2.0。
- 损坏规模看 `broken_count`（本租户坏条总数），`broken_node_ids` 只给 10 个样本；`store_wide` 明确标 `scope: all-tenants`，里面的计数不按租户过滤。

- 单帧 JSON 嵌套上限 64 层；更深一律 -32700 并在消息里点名上限（先做括号扫描，不进 json.loads）。
- 支持 JSON-RPC 批量（数组帧）。批量**属 2024-11-05**：MCP 在 2025-03-26 加入批量、2025-06-18 又移除，本服务协商的协议版本是 2024-11-05，所以保留。批量里每个元素单独处理，通知不回包；空数组 `[]` 回一条 `Invalid Request`；嵌套数组 `[[...]]` 同样回一条 `Invalid Request`（不把数组包进数组回，否则调用方对不上请求序号）；全是通知时整帧不回。
- store.json 若是符号链接，视为不可信：memory_status 报 indeterminate / marker_is_symlink，写入回 STORE_NOT_INITIALISED（-32602）。
## 迁移：store.json 是符号链接时

旧部署可能把 `store.json` 指向仓外文件。0.2.x 起这种布局被**明确拒绝**（写入回 `STORE_NOT_INITIALISED`，status 报 `indeterminate / marker_is_symlink`），因为无法确认它指的是这个库。这是与旧部署的兼容断点，不是 bug。

迁移方式（任选其一，都不改数据）：

1. 把标记换成普通文件：删掉链接，写入 `{"format": 1, "tenant": "<原 tenant>"}`，内容与原目标一致。
2. 只做只读迁移：复制整个库到新目录（跟随链接内容），在新目录上跑 `lingshu init` 重建普通标记。
3. 若原目标在仓外且必须共享，改为每次同步复制，而不是继续用链接。

不接受的做法：让适配器跟随链接读写（会绕过「这是哪个库」的判断）。


- `next_action: refresh_snapshot` 在 CLI 侧对应 `lingshu_cli.py refresh-index`（重建 `index/inverted.json`）。status 的 `index_state` 为 present / missing / invalid；缺失或损坏时 integrity_state 报 indeterminate（`index_unavailable`），刷新后回到 healthy。

## 时间域与查询边界

- `at` 只接受 1970-01-01T00:00:00Z 到 2030-01-01T00:00:00Z 之间的整数秒时刻；越界一律回 `INVALID_INSTANT`（-32602），不再表现为完整性故障或鉴权失败。
- `memory_read` 的 `query` 限 1 到 4096 个字符，越界回 -32602 并在消息里写明上下界。

## memory_status 字段口径（status_schema: 7）

| 字段 | 作用域 | 含义 |
|---|---|---|
| `status_schema` | 契约 | 7；6 → 7 加 `unreadable_intents` 与 `audit_ledger_unreadable`（读不整的 intent 与 token 台账分别计数——一个进不了恢复流程，一个让链无法核验，两者都不能让库自报健康）；5 → 6 加 `pending_transactions`（未完成事务数，非 0 时 integrity_state 报 indeterminate / recovery_pending，链已损坏时 corrupt/audit_chain_reset 优先）；4 → 5 加 `audit_state` 与 `audit_entries`；1 → 2 起用 `expected_nodes` 并把 `shared` 改名 `store_wide`，2 → 3 加 `integrity_state` 与 `integrity_detail`，3 → 4 加 `index_state`，4 → 5 加 `audit_state` 与 `audit_entries` |
| `root` / `marker` / `manifest_valid` | 库级 | 根路径、标记是否有效、清单是否被加载器认 |
| `node_revisions` | 本租户 | 验证通过的本租户修订数（与 `expected_revisions` 同口径，按修订计） |
| `broken_count` | 本租户 | 验证失败的修订数（缺文件、元数据不符、摘要不符都计入） |
| `expected_nodes` / `expected_revisions` | 本租户 | 清单声明的节点数 / 修订数（后者是 `active_revision` 之和）；清单不可用时为 `null` |
| `broken_count` / `broken_node_ids` | 本租户 | 摘要不匹配的修订总数 / 最多 10 个样本 id |
| `orphan_revisions` | 本租户 | 盘上存在但清单没有认领的修订数；清单无效时为 null |
| `integrity_state` | 本库 | 四态：empty / healthy / corrupt / indeterminate |
| `integrity_detail` | 本库 | 短因由：initialised_without_records / valid_empty_manifest / manifest_missing_with_data / broken_revisions / revision_count_mismatch / audit_chain_reset / audit_ledger_unreadable / intent_ledger_unreadable / recovery_pending / no_store_marker / scan_error:<异常名> |
| `audit_state` | 本库 | ok / missing / failed。日志行少于成功审计的 token 数时报告 audit_chain_reset，截断或摘要错误为 audit_chain_invalid，已有记录却缺链且无充分台账为 audit_chain_missing。后三种均阻断内容访问。 |
| `audit_entries` | 本库 | 审计链当前行数 |
| `index_state` | 本库 | 检索索引 present / missing / invalid；缺失或损坏时 integrity_state 为 indeterminate（`index_unavailable`），用 `lingshu_cli.py refresh-index` 重建 |
| `store_wide` | 全库 | `scope: all-tenants`；无法按租户归属的计数（`unreadable_revisions`、`orphan_unattributed`、清单是否存在） |

计数口径的边界：`expected_nodes` 来自清单（权威），`node_revisions` 与 `broken_count` 来自扫描；
两者的差就是坏修订数（`expected_revisions - node_revisions`）——同一节点的历史修订、清单外残留文件都不在这两个口径里。

## 帧分隔符

- 一帧以 `\n` 结束；文件尾（EOF）也结束一帧，最后一行不需要换行。
- 上限量的是**去掉行尾 `\n` 之后**的字节数：262,144 通过、262,145 拒。
- CRLF 不在约定内：末尾的 `\r` 会被当成载荷字节，于是 262,144 字节正文 + CRLF 会被判超限。
- 超限帧回 -32600 并把该行剩余字节丢弃，下一帧照常解析。

四态口径：

- empty：初始化过但没有任何已发布修订（清单可省略或声明零节点），且完整扫描确认没有修订文件。
- healthy：清单有效且非空，预期修订数与已验证修订数一致，无坏修订。
- corrupt：清单截断或缺失但盘上仍有修订文件；有坏修订（含读者元数据缺失或非法——此时策略无法落实）。
- indeterminate：拿不到一致视图（权限或 I/O 错误）、或无法确认这是库（没有 store marker）；零匹配不等于空库。
