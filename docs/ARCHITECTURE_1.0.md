# 灵枢记忆 1.0 架构总图

## 现行入口与存储边界

```mermaid
flowchart LR
  A[桌面 / 命令行 / Codex] --> B[个人工作台] --> C[journal.json 发布清单]
  C --> J[(journal.sqlite3 提交与版本)] --> M[个人目录的 Markdown 原件]
  D[DSH / 受管工作台] --> E[按授权访问] --> F[(managed.sqlite3 检索与管理)]
  F --> R{资格和版本相符}
  R -->|是| K[受管目录的 Markdown 原件] --> V[读回校验后交付]
  R -->|否| X[不交付]
  G[独立本机授权台] -->|持有人批准| E
  H[早期影子库副本] -.离线核对与确认.-> B
  I[旧版原件副本] -.审批与分批核对.-> E
```

[独立原件](MARKDOWN_ORIGINALS.md)按内容摘要存放。SQLite 维护对应版本、范围和检索信息，交付正文还须读回文件。主线不再提供影子运行时。个人工作台和受管账户分开存储，不互相继承权限。下文涉及影子库的图表仅供历史核对。[升级路线](UPGRADE.md)列出不同来源和停止条件。

## 试行版从哪里开始

用户从[打开灵枢](<../打开灵枢.py>)进入。首页默认显示[记忆全景](<MEMORY_ATLAS.md>)，已有固定任务时先打开[工作记忆](WORKING.md)。构建编号以[包定义](../pyproject.toml)为准。这个版本沿用 1.0 的项目名和试行定位，桌面、命令行与 [Codex 工作台只读入口](CODEX_STUDIO.md)共用 `lingshu` 内核、插件和账本。早期影子库的文件格式与本机工作台分开，两个系统均未完成生产验收。

[计划日历](PLANNER.md)从三个部件读取当前可用的事件、任务、约定和承诺。各部件只追加自己的排期控制记录。日程插件在同一快照核对当前版本、工作树、材料角色和独立读数，月历与日程表按日期节点列出，四象限、工作树、交接表按原件归组。模型不能直接操作日历。单独绑定工作位置后可读该分支的日期、进度和实测摘要。

[工作记忆](WORKING.md)复用日程的任务层级与独立复核。图书馆保存固定位置、说明、分工和回报等控制记录。前置材料按角色与当前版本核对，切换焦点保留其他分支的工作。接手方只读指定分工单，实际调度与授权留给宿主。

[交接核对单](CODEX_CHECKLIST.md)沿用同一账本。图书馆只保存控制记录，日记、图书馆、联系人按启用范围提供原件。模型只读固定单号的当前结果。核对单、原件、工具回执和任务验收分别判断。

[分类目录](MEMORY_CATALOG.md)把同一版原文挂到多个资料夹、会话、物品与用途下。目录插件先给出当前范围内的编号集合，内核在交给各部件排序前取交集。核对争议和来源始终依据同一时点的完整视图。

![桌面练习空间的全景、事项清单与按日分布](<memory-atlas.png>)

### 一　从打开工作台到找到原文

```mermaid
flowchart TD
  A[桌面选择窗口或命令行] --> B{练习还是本机资料库}
  B -->|练习| C[内存中的虚构材料]
  B -->|本机| D[核对专用目录与明文账本]
  C --> E[启动本机工作台]
  D --> E
  E --> F[按项目、持有人和启用部件建立视图]
  F --> G[按发生时间与获知时间核对版本]
  G --> H[日记、图书馆、联系人]
  H --> Q{有固定工作位置吗}
  Q -->|有| R[工作记忆重查上级和前置条件]
  R --> S[下一步、分工进度或暂停原因]
  S --> M
  Q -->|没有| I[全景归组与按日分布]
  I --> J{想查什么}
  J -->|为什么成立| K[关系画布逐组核对依据]
  J -->|和谁有关| L[人物经历树与联系人关系网]
  J -->|原话是什么| M[按编号核对并读取原文]
  K --> M
  L --> M
  M --> N{需要修改吗}
  N -->|本人提交| O[内核检查版本与请求标记]
  O --> P[追加一批变更并重建视图]
  P --> F
  style A fill:#dbeafe
  style B fill:#fff0be
  style G fill:#d5f5e4
  style Q fill:#fff0be
  style R fill:#d5f5e4
  style S fill:#ece6ff
  style I fill:#ece6ff
  style J fill:#fff0be
  style M fill:#ece6ff
  style N fill:#fff0be
  style P fill:#ffe3dd
```

| 负责什么 | 实际调用位置 | 能换掉什么 |
|---|---|---|
| 启动和退出 | [桌面入口](<../lingshu/desktop.py>)里的 `LocalStudio` 或[命令行](<../lingshu/__main__.py>) | 无图形窗口时直接启动本机网页 |
| 接收请求 | [本机服务](<../lingshu/studio/server.py>)把请求交给 [Session.request](<../lingshu/studio/session.py>) | 其他宿主可按相同内核调用，自行管理身份和权限 |
| 保留记录 | [账本适配器](<../lingshu/adapters/journal.py>)负责内存或本机文件，[账本](<../lingshu/kernel/ledger.py>)保留版本 | 练习用内存，个人资料库用本地文件 |
| 作出判断 | [Engine.snapshot 与 submit](<../lingshu/kernel/parts.py>)、[View.readable](<../lingshu/kernel/proof.py>) | 更换登记的读取部件，仍须遵守版本和依据规则 |
| 展示不同问题 | [全景](<../lingshu/studio/atlas.js>)、[按日分布](<../lingshu/studio/rhythm.js>)、[依据布局](<../lingshu/studio/evidence-graph.js>)、[关系画布](<../lingshu/studio/map.js>) | 布局根据可见关系排列节点，画布处理查看与试算。图中筛选不写回账本 |

**小结**　全景用同一个事项名归组，画布按明确登记的依赖判断，人物树按人物编号和参与记录整理。这三种连线含义不同。接口和替换方式见[内核与插件](<KERNEL_PLUGINS.md>)。

### 二　安装包与研究源码的边界

```mermaid
flowchart LR
  A[完整源码] --> B[本机试行版]
  A --> C[历史契约、影子库和隔离实验]
  B --> D[内核、适配器、插件、工作台]
  B --> E[计数范围、日期提示、读取预算、文件操作]
  D --> F[可安装的工作台]
  E --> F
  C --> G[从源码复跑合成验证]
  style A fill:#dbeafe
  style B fill:#d5f5e4
  style C fill:#fff0be
  style F fill:#ece6ff
  style G fill:#ece6ff
```

本机安装包按[明确文件清单](<../pyproject.toml>)构建。旧库、模型验证、全量规格和测试留在源码内。桌面入口只选择工作台资料库，不能用来升级旧数据。默认持有人标识用于对照范围，不能验证身份。二次开发请先看[功能边界](<STUDIO_COVERAGE.md>)。

**小结**　当前代码的导入方向、20 条精确例外和读写兼容回放见[分层依赖与迁移复核](<DEPENDENCY_LAYERS.md>)。现行总门禁在单元测试前增加依赖检查，共 11 步。下文数字保留 1.0.5 的历史口径。

在电脑上试用看上面两节。需要追溯已发布的 1.0.5、MCP、存储契约或故障注入时，再读下面的历史结构。

---

# 早期源码图 · 1.0.5 影子库

以下数字、模块数量和调用链以 1.0.5 时的源码为准，仅用于复核当时的结构。

> 版本锚：产品 **1.0.5** ｜ 存储契约 `spec/core.json` **0.2.0** ｜ `status_schema` **7** ｜ 能力表 **53 项**
> 状态：`runtime_released = false` —— 这是**隔离影子实现**，不是生产运行时。

下文回顾当时有哪些功能，以及它们如何依赖和调用。

---

## 0. 一句话

**六层加一条门禁带**：入口层只做协议与身份转换，适配层把外部请求翻译成契约请求，运行时层把所有状态收进一个目录，纯逻辑层（`framework`）不向下依赖任何运行时代码，契约层（`spec`）是双方共同的判据，最底下是盘上的 Markdown + JSON。

---

## 1. 总图

```mermaid
flowchart TB
  subgraph ENTRY[入口层 · 谁在调用]
    CLI[lingshu_cli.py<br/>7 个子命令]
    MCP["lingshu_mcp.py<br/>stdio JSON-RPC 2.0<br/>4 工具 / --read-only 时 2 个"]
    HOSTED[serve_hosted<br/>宿主绑定只读入口]
    SHARED[serve_shared<br/>共享设备换号]
    GEN[codex_config.py<br/>只打印配置]
  end

  subgraph ADAPTER[适配层 · 协议与请求构造]
    DISPATCH[MCP dispatch<br/>工具表 / 参数校验]
    SURFACE[shadow_runtime/surface.py<br/>请求构造 + 库状态读写判据]
  end

  subgraph RUNTIME[运行时层 · 有状态]
    STORE["ShadowMarkdownStore<br/>store.py 1968 行<br/>execute / get / rebuild_index / verify_record"]
    DUR[durability.py<br/>跨进程锁 / 原子替换 / 落盘探针]
    AUD[audit.py<br/>无载荷哈希链 JSONL]
    IDX[bucket_index.py<br/>可重建的词项投影]
    HOST[host_session / host_credentials / host_profile / shared_host<br/>宿主侧会话与合成凭据]
    PORTS[各 *_port.py<br/>显式合成库端口]
  end

  subgraph PURE[纯逻辑层 · 无状态、无 IO]
    FW[framework/ 59 模块<br/>53 项能力参考实现<br/>对运行时零反向依赖]
  end

  subgraph CONTRACT[契约层]
    SPEC[spec/ 19 个 json<br/>core.json 0.2.0]
  end

  subgraph DISK[存储层 · 一个目录]
    MARK["store.json 租户标记"]
    MAN["manifest.json 提交清单"]
    NODES["nodes/&lt;hash&gt;/ rev_*.md + .meta.json"]
    AUDITF["audit/audit.jsonl"]
    INDEXF["index/inverted.json + buckets.json"]
    INTENT["intents/ + intents/pending/"]
    TOKENS["tokens/&lt;sha&gt;.json"]
  end

  subgraph GATE[门禁带 · 不在运行时里]
    CHECK[scripts/check_all.py<br/>9 道检查 + 全部单元测试]
  end

  CLI --> SURFACE
  MCP --> DISPATCH
  DISPATCH --> SURFACE
  HOSTED --> DISPATCH
  SHARED --> DISPATCH
  GEN -.读取.-> SURFACE
  SURFACE --> STORE
  STORE --> DUR
  STORE --> AUD
  STORE --> IDX
  STORE --> HOST
  STORE --> PORTS
  STORE --> FW
  SURFACE --> FW
  FW --> SPEC
  STORE --> SPEC
  STORE --> DISK
  GATE -.只读校验.-> DISK
  GATE -.校验.-> SPEC
```

同一张图的文字版（终端里看这版）：

```text
入口层   CLI(7)  MCP(4/2)  serve_hosted  serve_shared  codex_config
            \       |          |             |            /
适配层        lingshu_mcp.dispatch  →  shadow_runtime.surface
                              |
运行时层            ShadowMarkdownStore（单目录、有锁、有 WAL）
                     ├─ durability  ├─ audit  ├─ bucket_index
                     ├─ host_*（会话/凭据/画像/换号）  └─ 各 *_port
                              |
纯逻辑层                 framework/（59 模块，53 项能力，纯函数）
                              |
契约层                      spec/（19 个 json，core.json 0.2.0）
                              |
存储层        nodes/ audit/ index/ intents/ tokens/ locks/ manifest.json

门禁带   check_all：spec_tools / spec_tree / capability_graph / 迁移状态 /
         台账 / 发布资格 / 迁移闸 / 工作区索引 / 公开面守卫 / 116 个测试文件
```

---

## 2. 每层是什么

| 层 | 职责 | 真实体量 | 关键文件 |
|---|---|---|---|
| 入口 | 把外部协议/身份转成一次契约调用 | CLI 7 子命令；MCP 4 工具（只读模式 2 个）；两个程序化入口 + 一个配置生成器 | `scripts/lingshu_cli.py`、`scripts/lingshu_mcp.py`、`scripts/codex_config.py` |
| 适配 | 校验参数、构造请求、把库状态翻译成四种裁定 | `surface.py` 33 个函数 | `shadow_runtime/surface.py` |
| 运行时 | 唯一持有状态的一层：事务、锁、审计、索引、恢复 | `store.py` 1968 行 / 58 个方法，全包 25 个模块 | `shadow_runtime/store.py` |
| 纯逻辑 | 所有判据的参考实现，无 IO、无状态 | 59 个模块，53 项能力，27 个被运行时直接 import | `framework/*.py` |
| 契约 | 双方共同承认的判据（schema 与规则词表） | 19 个 json | `spec/core.json` 等 |
| 存储 | 一目录一库；正文是 Markdown，元数据是 JSON | 7 类文件/目录 | 见第 11 节 |
| 门禁 | 只在提交前跑，不进运行时 | 9 道检查 + 116 个测试文件 / 801 用例 | `scripts/check_all.py` |

---

## 3. 四个应用契约（功能的真正分母）

`spec/core.json` 的 `application_contracts` 只承认**四个**契约，其余能力都是围绕它们的读侧或辅助判据：

| 契约 | 语义 | 代码落点 | 谁能触发 |
|---|---|---|---|
| **Write** | 一次带 token 的幂等写入，产出提交回执 | `store._write_locked` → `_prepare_transaction` → `_run_prepared_transaction` → `_finish_transaction` | CLI `write`、MCP `memory_write` |
| **Read** | 授权检索 / 单条回读 / 状态 | `_read_locked`、`_get`、`read_status` | CLI `read`/`get`/`status`、MCP `memory_read`/`memory_get`/`memory_status` |
| **Govern** | 治理受理（谁能改、改到什么程度） | `_govern_locked` + `framework/govern.py` | 仅程序化调用，无 CLI 子命令 |
| **SelfCheck** | 库自检（四种裁定） | `_selfcheck_locked` + `surface.store_status` | CLI `status`、MCP `memory_status` |

另有两条**不属于四契约、但会改变状态**的运维动作：`cancel`（把崩溃后未知的 token 结清）与 `refresh-index`（重建索引）。它们只在 CLI 上，MCP 不暴露。

---

## 4. 功能清单：53 项怎么分

能力表是生成的（`scripts/capability_tri_state.py` 从 `spec/capability_graph.json` 生成，测试守漂移），权威表在 [`CAPABILITY_TRI_STATE.md`](<CAPABILITY_TRI_STATE.md>)。汇总：

| 项 | 值 | 含义 |
|---|---:|---|
| 能力总数 | 53 | 图里登记的能力 |
| 隔离实现（isolated） | 47 | 有独立入口文件，可单独测试 |
| 跨层依赖（dependency） | 6 | **没有独立入口**，实现在依赖模块里；发布说明不得当成独立 API |
| 无同名测试 | 5 | 有实现但测试文件不同名 |

按用途分组（同一能力只归一组）：

| 组 | 能力 | 说明 |
|---|---|---|
| 写与幂等 | `write.token`（+ `policy.read`、`transaction.storage` 两个依赖项） | 指纹判定、token 复用、回执 |
| 读与可见性 | `read.get`、`read.search`、`status.current`、`edges.visible`、`snapshot.body` | 授权候选、排序、正文交付 |
| 条件与时间 | `condition.time`、`stg.timeline`、`stg.anchors`、`stg.time_check`、`stg.time_relation`、`stg.state_chain`、`state.event`、`state.lease` | 双时间轴、单槽投影、租约 |
| 恢复与一致性 | `govern.recovery`、`recovery.plan`、`audit.evidence`、`verify.proof`、`consistency.exact_conditions` | 崩溃恢复方向、审计证据、证明资格 |
| 上下文与回顾 | `context.recall`、`recent.window`、`session.resume`、`causal.path`、`link.lineage` | 受信窗口与路径 |
| 索引与引用 | `index.document_sections`、`index.python_declarations`、`ref.source`、`source.snapshot` | 章节引用、声明引用、源区间 |
| 治理与评审 | `review.records`、`evolution.condition_history`、`protect.current_flags`、`goal.visible_list`、`ccg.review_preview` | 裁决元数据、条件演化、保护投影 |
| 自我与元认知 | `self_state.card`、`metacognition.calibration`、`identity.profile_refs`、`theory.declaration_check` | 薄状态卡、校准差、画像引用 |
| 维生与预测 | `sustain.heartbeat_status`、`scrub.verification_age`、`insight.decided_rate`、`predict.feedback_stats`、`maintain.propagation_preview`、`consolidate.promotion_preview` | 心跳时效、验证老化、命中统计 |
| 辅助 | `help.conditions`、`route.candidates`、`task.progress`、`info.index_observations`、`export.locator_manifest`、`ingest.event_preview`、`whitebox.readback_probe`、`context.synthetic_port` | 条件披露、路由建议、导出清单、摄取预演 |

> 6 个 dependency 项（`policy.read`、`condition.time`、`snapshot.body`、`transaction.storage`、`context.synthetic_port`、`source.snapshot`）在能力表里标的是「无独立入口」。这是结构选择，不是缺口，但**不能对外说成独立 API**。

---

## 5. 依赖关系（实测，不是画出来的）

跨包 import 统计（`ast` 扫全仓，按包去重）：

| 从 | 到 | 引用数 | 涉及文件数 | 说明 |
|---|---|---:|---:|---|
| `shadow_runtime` | `framework` | 55 | 21 | 运行时用纯逻辑做判据：`api`、`conditions`、`contracts`、`read_*`、`security`、`spec`、`state_*`、`time_*`、`verification`、`write_token` 等 27 个模块 |
| `shadow_runtime` | `sandbox_runtime` | 3 | 2 | 只有两处：`store.py` 取 `wordset`，`recall_port.py` 走合成端口 |
| `sandbox_runtime` | `framework` | 27 | 11 | 合成验收/基准/控制器复用纯逻辑 |
| `scripts` | `framework` | 13 | 11 | 门禁与生成器读判据（`spec`、`migration`） |
| `scripts` | `shadow_runtime` | 9 | 4 | CLI/MCP/进程演练 |
| `scripts` | `sandbox_runtime` | 5 | 3 | 合成验收与基准脚本 |
| `framework` | 任何运行时代码 | **0** | 0 | **纯逻辑层是叶子**：不 import `shadow_runtime`/`sandbox_runtime`/`scripts` |

这张历史表显示 `framework` 没有直接反向导入，因而能脱离存储单独测。运行时仍可能受判据变化影响，规格加载器也会读取词表文件。当时影子库与合成验收装置存在上表列出的跨包引用。当前已移走 `store.py` 对合成分词的依赖，`recall_port.py` 的合成接口仍逐项登记。

---

## 6. 一次写入到底发生了什么

`memory_write`（或 CLI `write`）的真实调用链，方法名取自 `store.py`：

```text
surface.write_request(token, content, at, readers, sensitivity, principal)
  → ShadowMarkdownStore.execute(request, context, now, trusted_session_id)
      → _lock()                      跨进程写锁（durability.py）
      → _execute_core()              按 request 的契约分发：write/read/get/cancel/govern/selfcheck
      → _write_locked():
          _prepare_transaction()     写 intent + token 记录 + 新 manifest（WAL 的“预写”）
          _run_prepared_transaction() 落 rev_*.md 与 rev_*.meta.json（原子 temp→fsync→replace）
          _finish_transaction()      _verify_transaction_files → _rebuild_index_locked
                                     → _finalize_audit（追加 audit.jsonl + 写 token 回执）
                                     → 清 intent
      → 返回回执 {commit_status, node_id, revision, audit, durability_actual}
```

关键点：**先写 intent 再动正文**，所以任何一步崩溃都留下「未完成事务」的证据，下次开库时由 `_recover_pending_transactions` 收尾；token 决定幂等（同 token 同内容 → 原回执，同 token 不同内容 → 冲突）。

---

## 7. 一次读取发生了什么

```text
surface.read_request(query, at, limit, cursor)
  → execute → _read_locked()
      → 授权与条件过滤（framework/model.py、security.py、conditions.py）
      → 候选来自 index/inverted.json（词法）+ bucket_index（按天/会话）
      → 排序与截断（framework/ranking.py，可选整词过滤 word_boundary.py）
      → 返回 hits：正文预览 + body_length + truncated + locator

memory_get(locator.id)  → _get → 按 locator 精确回读，仍检查实时身份/权限/条件/时间
```

**读不出分三种**，不许混成一个「没有」：不存在（NOT_FOUND_OR_DENIED）、条件未满足（CONDITION_DEFERRED）、库坏了（INTEGRITY_FAILURE / inspect_store）。

---

## 8. 状态与恢复：四种裁定

`memory_status` 只回答四态之一，`status_schema = 7`：

| 裁定 | 什么时候 | 关键子字段 |
|---|---|---|
| `empty` | 库已初始化但无节点 | `store_wide` |
| `healthy` | 标记、清单、索引、审计链、token 台账全部可核验，且无未完成事务 | 计数类字段 |
| `corrupt` | 审计链断裂 / 正文与摘要不符 / 清单无效 | `broken_count`、`broken_node_ids`（样本 10）、`audit_ledger_unreadable` |
| `indeterminate` | **判据不足**：读不整的 intent、未完成事务、标记是符号链接、读不整的 token 台账 | `recovery_pending`、`intent_ledger_unreadable`、`pending_transactions` |

这一层的纪律写在 [`RECOVERY.md`](<RECOVERY.md>)：**判据不足时答案只能是「不知道」，不能是「没有」**。所以「读不出」在字段上必须显式出现，不能被折成 0。

---

## 9. 三种入口的差别（最容易被误读的一节）

| | CLI `lingshu_cli.py` | MCP 操作员 `lingshu_mcp.py` | `serve_hosted` / `serve_shared` |
|---|---|---|---|
| 身份从哪来 | 命令行 `--as-principal` / `--clearance` | 命令行旗标 | **宿主提供的 resolver / 连接**，不解析操作员旗标 |
| 认证 | **无** | **无**（`--read-only` 只是裁工具面，不是认证） | 宿主侧凭据/签名/口令（合成实现） |
| 工具面 | 7 个子命令（含 cancel/refresh-index） | 4 个工具；`--read-only` 时 2 个 | 只有 `memory_read`、`memory_get`，且 ID/cursor 是不透明句柄，绑连接 |
| 适用 | 可信本地实验 | 项目级接入（Codex/zcode 等） | 私有宿主连接 |
| 不适用 | 不可用于多租户或生产 | 同上：`memory_status` 在只读模式下不暴露（带全库元数据） | 需要真实身份提供方时 |

一句话：**没有任何一个入口提供生产级认证**；`--read-only` 是便利开关，底层仍会写审计与锁文件。

---

## 10. 门禁带（`scripts/check_all.py`）

| # | 检查 | 守什么 |
|---:|---|---|
| 1 | `spec_tools.py check` | 契约 JSON 是否符合词表 |
| 2 | `spec_tree.py` | 规格目录逐文件名称+摘要不漂移（冻结清单） |
| 3 | `capability_graph.py` | 53 项能力图与三态表 |
| 4 | `memory_migration_status.py` | 迁移状态表 |
| 5 | `ledger_check.py` | 阶段台账：行序、锚点、测试数单调、滞后 ≤6 提交 |
| 6 | `release_gate.py` | 发布资格（只读判定，不跑生产） |
| 7 | `migration_gate.py` | 迁移闸 |
| 8 | `workspace_index.py` | 工作区索引不陈化 |
| 9 | `public_guard.py` | 公开面无敏感路径/凭据/超范围文件类型 |
| 10 | `unittest discover` | 116 个测试文件 / 801 用例 |

输出末行固定声明 `PRODUCTION RUNTIME GATES: NOT_RUN`——它只跑合成库上的检查，不声称生产。

---

## 11. 盘上一个库长什么样

```text
<root>/
  store.json            租户标记（符号链接视为不可信）
  manifest.json         提交清单（一次提交的权威记录）
  nodes/<hash>/
    rev_000001.md       正文（Markdown，人可读）
    rev_000001.meta.json 元数据（读者、敏感度、时间、摘要）
  audit/audit.jsonl     无载荷哈希链审计
  index/
    inverted.json       词项倒排
    buckets.json        按天/会话分桶
    pending_scan.json   扫描水位（逐文件 size/mtime/ctime）
  intents/              未完成事务的预写记录
    pending/            未收尾的标记
  tokens/<sha>.json     幂等 token 台账（回执）
  locks/write.lock      跨进程写锁
```

---

## 12. 边界：这张图**不说明**什么

- **不是生产运行时**：`runtime_released=false`，不承诺掉电安全；持久性证据只有注入式崩溃与 SIGKILL。
- **没有真实认证**：`host_credentials` / `host_profile` / `shared_host` 都是合成实现（#72 B2/B3/B4.1），未接身份提供方。
- **`framework` 里 6 个 dependency 能力没有独立入口**，不能当 API 宣传。
- **只在 Windows 宿主 + Linux 容器验证**，macOS 未验；规模只量到 800 条。
- 53 项能力里 **5 项没有同名测试**（见能力表），它们的证据强度低于其余项。
- 这张图描述**代码结构与依赖方向**，不构成发布资格；资格看 `docs/ACCEPTANCE.md` 与 `scripts/release_gate.py`。
