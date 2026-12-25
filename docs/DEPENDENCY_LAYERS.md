# 灵枢 1.0 的代码依赖与迁移复核

> 文中影子库入口、命令与分层均对应[冻结源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。主线已移除旧运行时。当前请看[升级说明](UPGRADE.md)、[个人工作台接入](CODEX_STUDIO.md)与[受管宿主接入](DSH_INSTALLED.md)。

[架构总图](<ARCHITECTURE_1.0.md>) · [内核和插件](<KERNEL_PLUGINS.md>) · [检查脚本](<../scripts/layer_guard.py>) · [总门禁](<../scripts/check_all.py>)

## 一　谁能直接去取原件

想象图书馆把办事窗口和书库分开。窗口收到问题，借阅员按读者权限取书。整理主题的人只看交给他的材料。假如主题插件自己跑到书库里找，换掉插件就可能改变可见范围。灵枢把这条分工落实到导入关系，同时用带权限的读写回放核对行为。

```mermaid
flowchart LR
  A[桌面或命令行] --> B[组装本机会话]
  A --> C[启动浏览器服务]
  C -.请求交给已注入的会话.-> B
  B --> D[应用与插件]
  B --> E[账本适配器]
  D --> F{内核核对范围与证据}
  E --> F
  E --> G[文件操作]
  F --> H[共享判据]
  D -.禁止直接取件.-> X[直接读取账本文件]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#dbeafe
  style D fill:#d5f5e4
  style E fill:#d5f5e4
  style F fill:#fff0be
  style G fill:#ece6ff
  style H fill:#ece6ff
  style X fill:#ffe3dd
```

实线从使用方指向它可以导入的部件。虚线标出运行时传递和应拒绝的捷径。浏览器服务使用外部传入的会话，不自行寻找个人目录。插件能提出候选，要读哪份原件仍由内核按当前范围决定。

### 现行分工

下表右栏是仓内直接依赖的允许集合，未列的方向默认禁止。层名与程序输出一致，具体文件可用 `--list` 查看。表内“自身”表示同一层的其他模块。

| 目录或模块 | 层与责任 | 可以导入 |
|---|---|---|
| `打开灵枢.py` | `shortcut` 启动按钮 | launcher |
| `lingshu.desktop`、`lingshu.__main__`、`lingshu.codex_mcp`、`lingshu.dsh_mcp`、`lingshu.try_turns`、`lingshu.legacy`、`lingshu.graph_review`、`lingshu.graph_stage` | `launcher` 组装入口 | session、http、studio_wire、dsh_wire、kernel、plugin、workflow、journal、shared |
| `lingshu.adapters.dsh_wire` | `dsh_wire` DSH 本机标准流传输 | 不导入其他项目模块，只按本连接的工具表派发 |
| `lingshu.studio.mcp` | `studio_wire` 本机只读标准输入输出传输 | 不导入其他项目模块，只调用启动器注入的读取函数 |
| `lingshu.studio.server` | `http` 浏览器协议 | 不导入项目业务模块，只把完整消息交给绑定的会话 |
| `lingshu.studio.session`、`lingshu.turns` | `session` 组装会话、派发请求 | kernel、plugin、workflow、journal、shared |
| `lingshu.workflow`、`lingshu.demo`、`lingshu.dsh_read` | `workflow` 业务步骤、练习及按绑定范围检索 | 自身、kernel、plugin、shared |
| `lingshu.plugins.*` | `plugin` 按任务分析材料 | 自身、kernel、shared |
| `lingshu.kernel` 及子模块 | `kernel` 值对象、账本协议、依据核对 | 自身、shared |
| `lingshu.adapters.*` | `journal` 账本适配器 | 自身、kernel、disk |
| `framework.scalars`、`review_bundle`、`date_hint`、`attestation`、`evidence_delivery` | `shared` 安装包共享的计数、阅读、日期和证据交付判据 | 自身 |
| 其余 `framework.*` | `logic` 参考模型、契约、治理、排序 | 自身、shared |
| `lingshu.adapters.durability` | `disk` 本地文件操作 | 无 |
| `shadow_runtime.durability` | `disk` 旧模块别名 | 仅转交工作台同一锁模块 |
| `shadow_runtime.audit`、`writer_status`、`bucket_index`、`word_boundary` | `index` 审计、状态、索引和分词 | 自身、disk、logic、shared |
| `shadow_runtime.surface` | `surface` 请求构造与检查 | engine、index、disk、logic |
| `shadow_runtime.host_credentials`、`host_profile`、`host_session`、`shared_host` | `host` 绑定合成身份与连接 | 自身、surface、logic |
| `shadow_runtime.*_port` | `port` 合成适配端口 | 自身、surface、engine、index、disk、logic、shared |
| 其余 `shadow_runtime.*` | `engine` 影子库执行与存储 | 自身、index、disk、logic、shared |
| `sandbox_runtime.*` 中除验收驱动以外的代码 | `sandbox` 合成验收库 | 自身、logic、shared |
| `scripts.lingshu_cli`、`scripts.lingshu_mcp` | `wire` 影子库传输入口 | surface、host |
| `scripts.codex_config` | `config` 输出配置 | wire |
| 其余 `scripts.*` 和 `sandbox_runtime.acceptance` | `tool` 离线复核与生成 | 可跨层检查。上述业务层都不得回引这些工具 |
| 各包的空 `__init__.py`，内核公开接口除外 | `namespace` 仅声明包 | 无 |

[连续想起](ACTIVATION.md)的练习入口只创建虚构资料。会话层保存短期回执并为每次展示生成独立标识。插件不取随机数，使用标准库 `bisect` 在排好的日程中定位尚未过去的时刻。

新入口须登记实际职责。根目录和 `lingshu` 中不认识的 Python 位置会报错。测试、浏览器脚本、样例、规格数据、文章和生成物不承担这份 Python 分层契约。浏览器本身另跑交互测试，多语言见 [#4](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/4)。

Codex 入口只有启动器能创建本机账本和绑定查询条件。它通过 `importlib.metadata.version` 核对已安装的工作台和可选 SDK 版本，这一处导入单独登记。传输层只拿到查询回调，不能选择路径或切换操作者。检索与整组证据预算仍由插件完成。

## 二　怎样阻止例外越放越宽

```mermaid
flowchart LR
  A[枚举实际源码] --> B[解析绝对与相对导入]
  B --> C{允许这个方向吗}
  C -->|允许| D[核对剩余例外]
  C -->|越层| E{有完全相同的例外吗}
  E -->|有| F[消费一次登记]
  F --> D
  E -->|没有或重复| X[检查失败]
  D -->|有陈旧登记| X
  D -->|每条都恰好一次| G[通过这项检查]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style D fill:#fff0be
  style E fill:#fff0be
  style F fill:#d5f5e4
  style X fill:#ffe3dd
  style G fill:#ece6ff
```

[依赖守卫](<../scripts/layer_guard.py>)从[公开候选清单](<../scripts/public_candidates.py>)读取根目录和五个代码目录下的 Python 源码并解析语法树。缺少启动文件或任一代码目录时直接报错。只统计仓内导入和需单独复核的例外。同一行导入两个名字计两次，条件分支和函数内的延迟导入也计入。改别名不会增加名额。登记精确到导入方、目标模块和目标符号。常见文件操作按语法树规范化后的完整表达式登记。重复登记、超额使用、删代码留登记，或放宽层规则后遗留不再需要的登记都会失败。

| 登记位置 | 为什么需要 | 何时删除 |
|---|---|---|
| `scripts.codex_config`、旧 CLI 和 MCP | 保留旧命令到工作台入口的显式转交 | 移除对应兼容入口后删除 |
| `codex_mcp` | 通过安装元数据检查版本 | 版本核对移出启动器时删除 |
| `shadow_runtime.durability` | 旧入口和工作台使用同一套文件锁 | 旧导入名退出后删除 |
| 影子库的 `recall_port` | 合成回放要借用控制器的 `AlertSink`、`Controller`、`RecallPorts` 与观察器 `Probe` | 回放改由外部组装并传入这些能力后逐项删 |
| 本机浏览器服务 | 读取安装包内置网页，只允许指定资源接口和读取表达式 | 资源改由宿主提供后删除 |
| 影子库协议入口 | 共用严格的 `parse`，关闭管道时可将标准输出改到空设备 | 解析或管道收尾移出该入口时删 |
| 规格读取 | `api`、`contracts`、`spec`、`migration`、`responses` 读取固定词表和契约，`spec` 还查找安装前缀 | 规格完全由调用方注入后删相应导入和读取表达式 |

内核、插件、治理和工作流只允许指定计算库。租户、主体、权限与有效时间应由调用方明确给出。直接导入环境变量、当前账号、文件库或运行时，都会在这些层被拒。检查能识别常见的直接动态导入和文件调用。传输入口也不能直接从转引的模块取出已知的存储类。守卫无法追踪任意反射、函数参数的真实能力或全部间接调用，仍要审查行为测试和实际授权。工具及合成验收程序需要动态装载测试，另行审查。

## 三　一次已经执行的迁移

```mermaid
flowchart TD
  W[写入两条相同主题的记录] --> O[旧索引借用合成库分词]
  W --> N[新索引使用参考排序分词]
  O --> R[换用另一种分词重开]
  N --> R
  R --> Q{只读者搜索并回读}
  Q --> V[只返回允许查看的原文]
  V --> T{核对版本、摘要和索引字节}
  T -->|不变| Y[保留原格式]
  T -->|不同| X[拒绝迁移]
  style W fill:#dbeafe
  style O fill:#d5f5e4
  style N fill:#d5f5e4
  style R fill:#d5f5e4
  style Q fill:#fff0be
  style T fill:#fff0be
  style V fill:#ece6ff
  style Y fill:#ece6ff
  style X fill:#ffe3dd
```

旧版 `2d99d32` 中，[影子库](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/shadow_runtime/store.py>)依赖合成库的 `wordset`，读取排序已采用[参考排序](<../framework/ranking.py>)的同义函数。先恢复并检查这一条旧边，守卫指出 `engine -> sandbox` 违规。迁移只换了该导入，影子库建索引与检索现在共用排序层的分词。合成库独立保留，旧索引无须改写。

[索引回放](<https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/823efd2bd1783814469f0f223b1eb9eb9862acc8/tests/test_index_replay.py>)用两位虚构读者，写入仅作者可见和双方可见的两条记录。先写隐藏记录，再让另一位读者只取一条，检查大小写、下划线、汉字区间两端、无结果、精确编号、修订、摘要和原文。迁移前后都用同一份断言。合入后的测试还会交叉使用旧写新读、新写旧读、当前自读，确认读后索引字节未变。另一次故意漏记可见记录里的混合词，回放应当报告索引不一致。[分层测试](<../tests/test_layer_guard.py>)另在隔离进程里屏蔽整个合成包，检查影子库能独立载入。

```bash
python -X utf8 -B scripts/layer_guard.py --list
python -X utf8 -B -m unittest discover -s tests -p test_layer_guard.py -v
python -X utf8 -B -m unittest discover -s tests -p test_index_replay.py -v
python -X utf8 -B scripts/check_all.py
```

依赖守卫在公开内容检查后、全部单元测试前执行。四组平台与解释器组合都运行这份清单。查看对应提交的自动检查日志时，依赖检查通过、回放通过和主机条件跳过要分别记录。这里的回放只覆盖合成资料和指定索引操作。异常掉电、多机共享、生产宿主认证均未运行，`runtime_released` 仍为 `false`。

## 四　桌面与 DSH 共用开库检查

两条入口共用 [`journal.local_store`](<../lingshu/adapters/journal.py>) 的开库检查。它检查本机目录，新建只接受空目录，打开时先预读历史，再在锁内确认历史延续。桌面 `session_for` 负责练习和工作台会话，DSH 的 `_open_engine` 直接装配内核和内置检索器。两边的 `local / owner` 表示本机账本范围。会话身份、共享范围、撤回和交付前复核仍由 DSH 通道负责。

**验证方式**　在仓库根目录运行下列命令。第一项在禁用桌面、工作台和浏览器模块的新进程里初始化临时库，写入后由只读通道和桌面分别回读。预读版本与历史不符时，两边都应拒绝打开并保留原账本。第二项只用合成库核对运行和停止、目录选择及失败收尾。

```bash
python -X utf8 -B -m unittest discover -s tests -p test_dsh_headless.py
python -X utf8 -B -m unittest discover -s tests -p test_lingshu_desktop.py
python -X utf8 -B scripts/layer_guard.py
```

**运行表现**　在 Windows、Python 3.12.10 上，基线 `3cad7a5` 屏蔽桌面后 DSH 导入失败。改动后两项隔离检查通过，DSH 冷导入加载的 `lingshu.` 子模块从 65 个降到 41 个，删除一条启动器间的依赖例外。模块数受环境影响，不代表延迟或权限等级。未接入日常会话。

### DSH 如何区分工具声明与读取资格

```mermaid
flowchart LR
  A[宿主绑定会话和读写开关] --> B[生成本连接工具表]
  B --> C{本轮请求在表内}
  C -->|否| D[不可用]
  C -->|是| E[通道核对范围和原件]
  E --> F{快照和读取资格仍有效}
  F -->|否| D
  F -->|是| G[交付原文或正常空结果]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style D fill:#ffe3dd
  style E fill:#d5f5e4
  style F fill:#fff0be
  style G fill:#ece6ff
```

`dsh_mcp.serve` 把通道的调用函数和四个开关交给传输层。工具声明和派发共用 `dsh_wire.specifications` 的结果。`respond` 遇到未公布的工具不会调用通道。受管连接每次读取仍由 `ManagedChannel.call` 复查授权。静态通道的写入开关必须是布尔值，默认只读。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_dsh_wire.py`。分别核对十六种开关组合、空命中、通道拒绝、误填开关和四条禁止的反向导入。再运行 `python -X utf8 -B scripts/layer_guard.py`。

**运行表现**　Windows、Python 3.12.10 下四项测试通过。十六种组合中八种允许，八种拒绝。单独导入传输层只需要适配器包和该模块本身。用 MCP 2.3.0 通过标准流对照十种合成配置，安装包的 34 项工具声明和 74 次调用结果与拆分前相同，比较时只排除每次随机生成的翻页句柄。另用临时库在 DSH 原生执行器上复核十次步骤、三次联想交付，账本版本未变。未接入用户会话。

### 静态会话与受管只读通道如何共用查询

`Channel` 与 `ManagedChannel` 分别装配。受管通道不再继承静态通道的私库写入分支。两边都把完整范围名、来源和引擎合成 `dsh_read.Source`，由各自持有的 `Reader.page` 查找。旧的静态入口仍要确认本地未启用动态授权表。受管连接须先由宿主绑定授权，按本次允许范围和可选的历史时点缩小原件集合，复验快照后再核对授权。检索部件不能自己开库或签发下一页。

每条连接分别保留候选索引和最多十六个续页句柄。授权改变或暂时无法核对时，受管通道丢弃索引和待续的查询。六十秒到期的句柄在下次查权时清理，空闲期间没有后台计时器。清除引用不保证物理擦除。旧页的查找结果也不会自动从宿主已经取得的会话里消失。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p "test_dsh*.py"`。在关闭静态构造器后验证受管读完两页，在关闭复核、自动编目和倒排模块后验证基础私库可用。给两个续页设置不同签发时间，查询到期前后分别回读。用弱引用核对授权换版和暂不可用后旧索引可释放。

**运行表现**　Windows、Python 3.12.10 下，`dsh_mcp` 冷导入的灵枢子模块由 42 个减为 16 个。预先规定两时点、五个合成会话与十二种选定范围，对照有无编目索引，共核对 2,304 次调用，含 198 次首屏清单。原件集合符合预期，排除随机句柄后内容和顺序与拆分前一致。未用真实账户测授权。

## 五　基础读取器可以不装配整套检索

```mermaid
flowchart TD
  A[检索装配 search] --> B[日记、图书馆、联系人]
  A --> C[词频、偏好、编目联想]
  B --> D[词面匹配与读取器 matching]
  C --> D
  A --> D
  D --> E[内核匹配提议 Match]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style D fill:#ece6ff
  style E fill:#dbeafe
```

过去 `search` 创建三类读取器，读取器又要回到 `search` 取 `Shelf`。同层互相导入可以通过层级表，却迫使单个部件依赖整套装配。现在基础部件直接取用 [词面判据与读取器](<../lingshu/plugins/matching.py>)，已有宿主仍可从 [检索入口](<../lingshu/plugins/search.py>) 导入原名称。`application_cycle` 检查 `lingshu.` 子模块间包括延迟导入在内的静态依赖，发现环就返回一条首尾相连的路径。旧运行时与动态回调不在这项检查范围。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_plugin_boundaries.py`。禁用装配入口后，分别加载三个读取器和词频插件。另用三个合成模块从单向链改为函数内回引，要求守卫只在闭环时拒绝。对 `hybrid` 用相反的两条饮品陈述检索，检查外部留空、忽略弱项、将弱项排首三种情况，以及重复或池外编号。

**运行表现**　Windows、Python 3.12.10 上四项通过。原先九个插件互相依赖，现有工作台静态图无环。查询“拿铁不加糖”时，旧混合排序把“拿铁加糖”也作为普通结果交付，修订后三种次序均只交付前者，记录一项弱候选。默认检索与原版在三类部件、三种模式、两种编目条件、64 份候选子集和 18 个查询的 20,736 个组合中完全一致。只用了本地固定次序，没有测在线语义模型的相关性。

## 六　工作台在何时接收消息

```mermaid
flowchart LR
  A[本机页面] --> B{来源与会话唯一且匹配}
  B -->|是| C{长度合规且收齐正文}
  B -->|否| X[拒绝并结束连接]
  C -->|否| X
  C -->|是| D[会话严格解码]
  D -->|有效| E[分派一次并编码]
  D -->|无效| F[返回原因码]
  E -->|成功| G[返回完整结果]
  E -->|拒绝| F
  style A fill:#dbeafe
  style B fill:#fff0be
  style C fill:#fff0be
  style D fill:#d5f5e4
  style E fill:#d5f5e4
  style F fill:#ece6ff
  style G fill:#ece6ff
  style X fill:#ffe3dd
```

[网页服务](<../lingshu/studio/server.py>) 的 `StudioHandler.do_POST` 只接受本机工作台使用的固定长度 JSON 消息。请求上限为 262,144 字节。[会话](<../lingshu/studio/session.py>) 的 `Session.request_json` 接收完整字节，复用内核的编解码规则。成功交给网页一份结果，拒绝只交给网页原因码。未收到响应不能推断写入未发生，重试仍须使用原写入令牌。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_studio_boundary.py`，用内存流分别核对正常中文、上限、缺项或重复、未收齐、读取中断、编解码及会话错误。运行 `python -X utf8 -B scripts/studio_browser.py` 核对本地页面的实际读写，需安装项目测试使用的 Playwright 和 Chromium。

**运行表现**　Windows、Python 3.12.10 上六项边界测试通过，正常请求只分派一次，格式或长度不合约定时不分派，系统异常文本未进入响应。浏览器 140 项通过。去掉三条网页服务到内核的依赖例外。试验范围限单人本机，不涵盖远程接入、主机账户隔离或生产认证。

## 七　先核对旧图，还是先生成试迁计划

```mermaid
flowchart LR
  A[获准的本机副本] --> B{文件和大小合规}
  B -->|否| X[停止]
  B -->|是| C[按原行号核对编号、条件和边]
  C --> D[只读复核]
  C --> E[按授权清单生成计划]
  D --> F{另有成对回放材料}
  F -->|是| G[按已登记部件比较可读范围]
  F -->|否| H[只报告行号和缺口]
  E --> I[计划回执]
  style A fill:#dbeafe
  style B fill:#fff0be
  style X fill:#ffe3dd
  style C fill:#d5f5e4
  style D fill:#d5f5e4
  style E fill:#d5f5e4
  style F fill:#fff0be
  style G fill:#ffe3dd
  style H fill:#ece6ff
  style I fill:#ece6ff
```

[只读复核](GRAPH_REVIEW.md)和[试迁](GRAPH_STAGE.md)共用两项检查。[副本读取](../lingshu/adapters/graph_copy.py)核对直接父目录、普通文件和大小。[格式检查](../lingshu/plugins/graph_format.py)只处理已经读到的字节或对象，保留原始行号，关系边只供定位。试迁还核对总量及来源摘要。审计可以为空，传入的总图必须非空。生成计划不写试迁仓。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p "test_graph*.py"`。其中 `test_graph_boundaries.py` 在新解释器中分别禁用另一条命令和检索装配，核对行号、未定位关系、计划状态与原件字节。另在临时目录缩小读取上限，核对刚好到限、超过上限和输入合计超过上限。

**运行表现**　Windows、Python 3.12.10 上 30 项通过。拆分前，移除复核命令会阻止试迁启动，移除检索装配会阻止普通核对。拆分后两者分别返回预期计划和核对表。成对回放仍依赖内置部件的登记，不推断未提供的访问资格。

## 八　没有联系人，能否保存一次查询

日记里只有一条送件记录，也可以按事件筛选、保存这个条件、摘录签收原话并生成会话续接单。目录只在启用联系人后才检查人物标注，资料齐备才展示人物选项。浏览目录仍然使用本次视图。

```mermaid
flowchart LR
    A[当前视图] --> B{启用联系人}
    B -->|否| C[人物选项留空]
    B -->|是| D[核对所需人物标注]
    C --> E[按事件查目录]
    D --> E
    E --> F[保存条件]
    E --> G[按版本摘录与续接]
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef work fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    class A input
    class B check
    class C,D,E work
    class F,G output
```

单行名称和别名由 `kernel.model.short` 检查。自动编目不需要导入关系网。检索条件依赖 `plugins.matching` 中的模式定义，真正排序时才需要装配检索器。旧导入位置继续可用。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_catalog_boundaries.py`。三个独立进程分别屏蔽人物投影、联系人记录或排序装配，实际写入合成日记，核对筛选、保存、摘录、续接或热度条件。再运行 `scripts/verify_catalog.py` 和 `scripts/verify_notebook.py` 交叉核对分类与摘录。

**运行表现**　Windows、Python 3.12.10 上三组操作从导入失败恢复为通过。安装包复核 1,000 次选择、1,200 个分面计数、1,024 个精确区间及等量的改动摘录。这里只验证按需装配，不保证删除任意模块后整套工作台仍能启动。

## 九　单个页面能否单独加载

打开「今日回顾」时，工作台只取导航、公共控件和常驻页面。点开日历时，`pages.js` 按固定表取回日历的显示函数。此时用户如果已经转到工作记忆，旧请求即使回来，也只能把函数放入缓存。它既不能更换主区，也不能清掉搜索框内的新内容。

```mermaid
flowchart LR
    A[选择页面] --> B{本次需要装入吗}
    B -->|已准备好| C[按当前快照显示]
    B -->|需要| D[按固定名称取脚本]
    D --> E{仍是这一轮查看吗}
    E -->|否| F[保持新页面]
    E -->|是且已就绪| C
    E -->|是但装入失败| G[主区显示提示，保留导航]
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef work fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    class A input
    class B,E check
    class D work
    class C,F,G output
```

**验证方式**　运行 `python -X utf8 -B scripts/studio_browser.py`，检查「今日回顾」请求、延迟切页、加载途中输入和单页缺件。再用 `python -X utf8 -B -m unittest discover -s tests -p test_lingshu_studio.py -k unavailable_asset` 模拟资源缺失与暂时不可读，分别核对 404 和 503、固定错误正文及其余资源的可用性。

**运行表现**　Windows 的 Chromium 156 在合成空间对十二个入口冷启动共三十次。「今日回顾」五次均从 23 份脚本、545,943 字节降到 11 份、255,942 字节。「记忆全景」五次均从 23 份降到 13 份、278,021 字节。字节按浏览器记录的脚本响应正文统计，后续注释或脚本调整会改变大小。这里没有测量首次可操作时间。单页故障隔离只覆盖按需加载的脚本，入口与公共控件仍需可用。

## 十　一次登记需要读几次账本

例如把河边的日记归到一次会话名下，并附上前一篇日记为依据。工作台 `Session._write` 负责识别表单与整理分类。内核 `Engine.submit` 把同一份账本和一个时刻交给本机持有人的检查函数，核对会话名、引用和发生时间。引擎再检查部件及目标，文件库加锁后独立重读。即使另一窗口刚好先保存，新登记也不会沿用过时的预检。

```mermaid
flowchart LR
    A[原件与可选分类] --> B{当前版本与表单一致吗}
    B -->|一致| C[用同一份账本检查条件]
    B -->|不同且无已提交令牌| D[拒绝过期登记]
    B -->|不同但有旧回执| E[仅允许核对旧批次]
    C --> F{部件与引用可用吗}
    E --> F
    F -->|否| G[拒绝]
    F -->|是| H[存储加锁复核版本和内容]
    H --> I[新回执、原回执或拒绝]
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef work fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    class A input
    class B,F check
    class C,E,H work
    class D,G,I output
```

**接口范围**　`submit(..., check_current=...)` 用于待写内容已经固定的本机命令。附加检查只在版本相符时运行，成功返回 `None`，拒绝抛出 `Rejected`。检查函数会接触完整的本机账本，只能由可信代码提供，不写入、不外传、不给页面或外部脚本选择。依赖旧状态才能重建变更的命令仍用 `submit_edit`。重复回执不授予读取旧原文的资格。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_owner_edits.py` 和 `python -X utf8 -B -m unittest discover -s tests -p test_lingshu_studio.py -k filed_note`。记录预备读取和取时次数，插入另一笔已提交的写入，分别检查原提交、过期批次、令牌冲突和回执重放。

**运行表现**　Windows、Python 3.12.10。在六种库状态、十六种操作、六种编目与五种请求次序上，比对 2,880 次合成调用，回执、拒绝原因和账本摘要一致。预备读取总计从 2,831 次减至 1,480 次。另在 256 条和 1,024 条的临时文件库逐项写入，包含锁内重读在内，普通新增由三次降至两次，引用或归档由四次降至两次。计数是文件库读取方法的调用次数，不能换算为硬盘访问次数或生产吞吐量。

## 十一　练习与联想能否不接触存储对象

联系人练习只要知道固定编号是否已经用过。跨日重试日程练习时，需要原操作的首次登记时刻。联想路径只需要一个提示，判断已有索引是否值得复用。这三种请求无须把存储对象交给插件。

```mermaid
flowchart LR
    A[持有人明确选择] --> B{这次需要什么}
    B -->|固定编号首次载入| C[当前版本准备并核对编号]
    B -->|时钟相关的重试| D[查首次登记时刻]
    C --> E[存储复核整批提交]
    D --> E
    B -->|联想| F[按需取版本提示]
    F --> G{有候选吗}
    G -->|有| H[重读、复核权限和版本]
    G -->|无| I[保持静默]
    H --> J[交付建议或拒绝]
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef work fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    class A input
    class B,G check
    class C,D,F,H work
    class E,I,J output
```

| 内核操作 | 适用场合 | 约束 |
| --- | --- | --- |
| `check_active`、`revision_hint` | 授权后核对范围，存储可选地提示一次变化 | 暂停或绑定改变时停止。提示一致也不能批准展示 |
| `empty_head` | 初始化空白练习空间 | 取得起点后只接自己的回执。其他写入插队时停止后续批次，不回滚已完成的登记 |
| `submitted_at` | 日程和事件练习的跨日重试 | 原时刻用于还原日期。原提交内容仍由存储复核 |
| `submit_initial` | 以固定编号添加联系人或人物经历练习 | 在当前版本识别重复，构造函数是可信的本机代码，可以接触整本账。禁止外传、写入或把这些函数作为用户参数 |
| `submit_edit` | 根据当时状态重建可重试的编辑 | 仍以首次提交前的版本重建并核对内容 |

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_plugin_ports.py` 和 `python -X utf8 -B scripts/layer_guard.py`。替身只提供公开操作。另用不变的版本提示测试撤回，模拟范围改变和初始化中途的另一笔写入。分层检查保留直接属性名约束，插件与工作流不使用 `.store` 和 `._load`，会话不使用 `._load`。静态规则不能识别所有转交、别名或动态访问，也不隔离同进程代码。

**运行表现**　Windows、Python 3.12.10。修订前另一笔提交后演示仍继续载入，修订后只保留已完成的演示批次与插入的提交。合成对照覆盖 100 次练习和 1,056 轮联想，除一次性随机回执编号外，前后结果一致，练习预读总计均为 100 次。版本提示固定时，撤回后自动与指定版本的读取都停止展示。存储绑定改为另一持有人后，查提交时刻、联想提示、预览和初始化均在读账前拒绝。

## 十二　两个窗口同时提交，回执该给谁

两个请求最初都没有查到操作编号。先到者把登记时间写进了日记。后到者即使填写同样的内容，因取时相差一分钟也可能得到不同的变更批次。反过来，同样的一段文字还可能是基于不同版本提交的。

```mermaid
flowchart TD
  A[按操作编号查账] -->|已有提交| D[定位首次登记之前的版本]
  A -->|没有提交| B[按当前版本准备并提交]
  B -->|新提交成功| C[交付新回执]
  B -->|回执重复或编号冲突| R[仅重查一次]
  R -->|已登记| D
  R -->|仍未登记| X[停止]
  D -->|与请求指定版本相同| E[按原时刻和当前部件重建整批]
  D -->|不同| X
  E --> F{提交端确认整批相同吗}
  F -->|是| G[交付原回执]
  F -->|否| X
```

窗口只传原版本、操作编号和内容。插件给出可以重复调用的准备函数。内核负责重查时机，存储在锁内比对完整批次。只有第一次准备时没有查到操作编号，提交又得到重复回执或编号冲突，才有这次额外检查。暂停、无关版本变化和其他异常不触发重试。这里沿用单机追加账本的假设。直接提交固定批次的 `submit` 和一次性装入的 `submit_initial` 保持原规则。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_owner_edits.py -v`。分别安排同一编号先于本次操作提交、另一版本上提交相同批次和存储报告冲突但账本没有记录，逐项核对构造次数、提交前版本及最终摘要。

**运行表现**　Windows、Python 3.12。修订前，时刻不同的同一请求误报冲突，另一版本的相同批次则拿到重复回执。修订后十一项测试通过。另以两个独立文件库实例同时提交日记和两份角色标注。同编号同内容、不同编号、同编号不同内容、登记时间相差一分钟各十二组。48 组均只追加一个完整批次，重开后原请求均能取回原摘要。这是单机双线程对照，没有覆盖多机或掉电。

## 十三　工作台脚本和 DSH 说明

```mermaid
flowchart LR
  A[应用入口] --> B[直接引用]
  A --> C[按需加载]
  B --> D[逐一核对实际文件]
  C --> D
  D --> E[检查相互引用和未接入脚本]
  F[工作台和会话脚本] --> G[按定义定位说明]
  G --> H[与主包共用字段检查]
```

**验证方式**　依照[贡献约定](../CONTRIBUTING.md)运行 `scripts.verify_studio_sources`。语法分析器检查工作台脚本的直接导入、再导出、按需加载和具名定义。会话适配器由宿主运行，只检查说明。脚本自检包含故意缺项、借用相邻说明、动态拼接路径、模块缺少、未接入和成环的例子。打包内容和实际页面流程仍由独立测试核对。

**运行表现**　Windows、Python 3.12、Tree-sitter 0.25.2。工作台 579 个定义，DSH 18 个，工作台 36 个脚本从入口均可到达，91 条有向依赖无环。本地另用 1,196 段合成脚本核对注释和导入边界，枚举一至四个脚本的 66,066 种引用图并按可达关系复算，判断全部一致。数字对应本轮源码，后续以实际输出为准。检查不评判注释是否准确，也不能由导入图推出页面没有共享状态。

## 十四　浏览笔记为什么不需要启动日程处理器

```mermaid
flowchart LR
    A[本机持有人请求] --> B[核对动作名]
    B --> C{分给独立插件吗}
    C -->|是| D[按名称加载一个处理器]
    D --> E[插件核对字段和版本]
    C -->|否| F[按原有流程区分提交和预览]
    F --> G[只读笔记等共用快照]
    G --> H[交付前复核版本]
```

`workflow.run` 是持有人入口。`_owner_handler` 明确列出七组直接交给插件的动作。插件和工作流都要同意开放相同的名称。新增处理器时要同步复核分派清单，不能把请求中的文字当成导入路径。普通读取由 `_read` 在给定视图中处理，`run` 在交付前调用 `Engine.validate`。预览、约定和技能各自核对输入。工作台的部件启用状态与模块是否已经载入是两个判断。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_plugin_boundaries.py`。用新解释器导入工作流，遮蔽日程、工作树、技能、激活、关系与交接处理器，再浏览合成空笔记本。另查旧版本被拒、未写入数据、七组共 45 个动作没有重名或改派。动作本身的正常写入由各自功能测试验收。

**运行表现**　Windows、Python 3.12。装配基础读取器后，首次进入下表各路径，分别统计新载入的 `lingshu.plugins` 子模块。每次使用独立进程。数字不代表内存节省或耗时比例。

| 首次操作 | 调整前 | 调整后 |
| --- | ---: | ---: |
| 仅导入工作流 | 39 | 0 |
| 查看关注 | 39 | 1 |
| 浏览笔记 | 39 | 2 |
| 查看日历 | 39 | 3 |
| 查看联系人名单 | 40 | 4 |
| 打开工作树 | 39 | 8 |

另在空库和练习库上，按三个部件八种开关组合、当前及过期版本，各发 167 条合成请求。源码和安装包分别与原入口对照，312 次正常结果和 5,032 次拒绝均相同。该批以参数和版本边界为主，不能用作日常成功率。

## 十五　操作面板缺一件工具，还能看原文吗

用户要查记录时，即使不能摘录，也应能看原话。工作台把显示原文放在公共记录组件，把归档、撤回等操作的确认保留在公共面板。编辑表单、笔记工具和阅读计划各自在用到时加载。`panelTool` 只把工具或载入失败的提示交给仍在等待的操作。上一条记录的摘录按钮不能挂到新记录上。

```mermaid
flowchart LR
    A[查看记录] --> B[先显示原文和已有操作]
    B --> C[需要时加载笔记工具]
    C --> D{仍在查看这版原件吗}
    D -->|否| E[保留新操作]
    D -->|是| F{工具可用吗}
    F -->|是| G[显示摘录操作]
    F -->|否| H[提示缺件并保留原文]
    classDef input fill:#dbeafe,stroke:#1d4ed8,color:#172554
    classDef check fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef work fill:#ede9fe,stroke:#6d28d9,color:#2e1065
    classDef output fill:#dcfce7,stroke:#15803d,color:#052e16
    class A input
    class D,F check
    class C work
    class B,E,G,H output
```

**验证方式**　运行 `python -X utf8 -B scripts/studio_browser.py -k test_panel_script -k test_inactive_page_modules`。一次让三个脚本取不到，检查原话和取消归档。再单独延迟表单和笔记脚本，核对迟到的成功或失败不会覆盖新打开的阅读计划和编辑内容。

**运行表现**　Windows、Chromium 156，安装包五轮共二十项通过。旧入口在三件工具同时不可用时停在初始加载提示。沿用第九节的冷启动口径，本轮改动前后「今日回顾」由 13 个脚本、292,894 字节降至 10 个、247,872 字节。「记忆全景」由 15 个、320,570 字节降至 12 个、275,548 字节。首次使用对应工具时仍需请求脚本，未推算操作耗时或多页总流量。

## 十六　查交接日前一天，为什么不用打开阅读计划

日历和阅读计划都要检查短标识。日历要知道「交接日」出自哪条安排，阅读计划要知道哪些节点属于同一组。共用的检查只要求标识是非空白的短文本。日历还要求来源可打印、首尾无空白。阅读计划则要检查节点有没有重名、父组是否正确。

```mermaid
flowchart LR
    A[交接日前第一天] --> B[日历标记]
    C[按顺序读取三个部件] --> D[阅读计划]
    B --> E{短标识符合要求吗}
    D --> E
    E -->|否| F[拒绝该输入]
    E -->|日历来源| G[核对来源格式与日期]
    E -->|节点编号| H[检查先后、分组与预算]
    G --> I[保留候选日期和原标记]
    H --> J[按次序返回各组结果]
    classDef input fill:#dbeafe
    classDef check fill:#fff0be
    classDef work fill:#d5f5e4
    classDef output fill:#ece6ff
    class A,C input
    class E check
    class B,D,G,H work
    class F,I,J output
```

[scalars.identifier](../framework/scalars.py) 和 `integer` 只判断字段。[date_hint](../framework/date_hint.py) 和 [review_bundle](../framework/review_bundle.py) 分别调用。旧入口 `review_bundle.identifier` 依然指向同一个函数。应用使用整份阅读计划时仍需安装阅读模块。

**验证方式**　运行 `python -X utf8 -B -m unittest discover -s tests -p test_layer_guard.py -k test_calendar_mark`。独立进程停用阅读模块，在 2028 年 2 月 27 日查「交接日前第一天」，3 月 1 日的交接标记应给出 2 月 29 日并保留依据。再按[贡献约定](../CONTRIBUTING.md)运行函数说明检查。用 `test_date_hint.py` 复查过期和多来源日期，用 `test_review_bundle.py` 复查预算不足和分组阻断。

**运行表现**　原日期模块单独加载时找不到阅读模块，修订后独立用例通过。扩展检查到安装清单时发现 12 个定义缺少说明，已按各自的输入和拒绝条件补齐。Windows 本地构建的试行包有 115 个 Python 文件、868 个函数和方法定义，含局部函数。四个共享模块的 13 个函数逐一比对，除说明和标识函数所在位置，函数体未变化。这里未测试在线日历和自动提醒。
