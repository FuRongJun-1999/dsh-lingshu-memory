# 从旧认知图分批试迁到隔离档案

这一步让持有人在桌面工作台核对旧原文，保留条件、版本线索和跨库关系。**不会把旧内容接到正在使用的智能体。** 只用明确获准的本机静态副本，先完成[只读核对](GRAPH_REVIEW.md)。本工具不代替旧版验签、权限判定、脱敏或备份。

## 一、准备一批材料

```mermaid
flowchart LR
  A[脱敏导出与原件] --> B[逐条核对授权和摘要]
  C[操作审计、前像和删除清单] --> B
  B -->|受保护或曾撤回| H[仅记录暂缓原因]
  B -->|可以查档| D[按范围分开建立工作台]
  D --> E[核对账本、关系和回执]
  E -->|完整| F[完成批次]
  F -->|回退| G[保留撤回副本]
```

在可信本机准备两个互不嵌套的目录。来源目录存清单和所有输入副本，试迁仓使用独立空目录。两者都应限制为持有人可访问，避免云同步。不要把日常 DSH 根目录或工作台当试迁仓。仓内文件是明文。

准备一份 UTF-8 的 plan.json。示例只标出一个旧节点。每个 file 都相对清单所在目录，用正斜线分隔。sha256 是对应文件的完整原始字节摘要，示例占位需替换。Windows 可用 `Get-FileHash -Algorithm SHA256 -LiteralPath .\rows.jsonl` 查看，填入时转为小写。

```json
{
  "format": "graph-trial/1",
  "batch": "b001",
  "domain": "demo",
  "captured": "2026-01-01T08:00:00+08:00",
  "reviewed": true,
  "catalog": {"file": "rows.jsonl", "sha256": "<摘要>"},
  "audits": [{"file": "_audit.jsonl", "sha256": "<摘要>"}],
  "deletions": [{"file": "_deletions.jsonl", "sha256": "<摘要>"}],
  "snapshots": [{"file": "_protected_audit.jsonl", "sha256": "<摘要>"}],
  "approved": {
    "first": {
      "scope": "project:p",
      "node": {"file": "contextual/first.md", "sha256": "<摘要>"},
      "versions": [
        {"file": "_protected_history/first/v1.md", "sha256": "<摘要>"}
      ]
    }
  }
}
```

- catalog 采用旧版含正文的 JSONL 导出。只列入已获授权的记录，单批最多 4096 行，清单和实际读取的文件合计最多 32 MiB。大图按读取资格和批次拆分。同一 domain 内旧编号必须稳定且唯一。
- audits、deletions、snapshots 分别列操作审计分片、删除清单、前像审计。确认无相关记录时可填空数组。清单不能证明没有遗漏日志。若无法确认日志范围、撤回或授权，不应将对应编号放入 approved。reviewed 是持有人的复核声明。
- node 指当前 Markdown 原件，文件头各值为 JSON。工具只读取清单指定的文件，不按旧图中的路径自动扫描。正文按旧版换行规则比对，核对关键元数据和最后一次 add 的旧版短指纹。旧短指纹只核对兼容性。versions 可为空，所列前像须在前像审计中有对应记录。
- scope 可用 session:a、shared:pair、project:p、public。仅处理 contextual、knowledge、structural 层中获准的 public 和 internal 原件。internal 不进入 public。自我和身份锚点、受保护、其他密级、缺写入证据、过长正文、曾删除或恢复的记录暂缓。若原件与清单、审计、导出不一致，整个批次停止。
- captured 是采集副本的时刻。档案记录在该时刻形成，不能从它推断旧事件的发生时间或最初的获知时间。来源、版本和撤回仍需独立复核。

## 二、先计划，再试迁

从已包含本功能的源码根目录执行。以下命令假定来源目录为 input，兄弟目录 vault 已建立。

```bash
python -B -m lingshu.graph_stage input/plan.json
python -B -m lingshu.graph_stage input/plan.json --action stage --vault vault
python -B -m lingshu.graph_stage input/plan.json --action verify --vault vault
```

默认计划不写文件。先核对 archived、held、withdrawal_ids 和 edges，再执行 stage。只要有记录暂缓，就需单独解释；全部暂缓时不会建库。清单、输入和程序版本应整批冻结。保留计划输出的 receipt_sha256，与完成及复验结果对照。

每个批次以 domain 和 batch 定位。同批重试逐字节核对，已有文件不同就停止。只有整套文件齐备，才将 .partial 目录改名为 .ready。进程强停后用原清单重跑 stage。中断留下的 transfer 临时文件可能含明文，不属于已完成批次。这里没有验证物理掉电或网络文件系统。

### 持有人怎样查看

进入试迁仓的 trial-….ready 目录，查看 index.json 的 entries，按 scope 找到 folder。在桌面打开该子目录，就能在图书馆查看原文。记录显示为旧库摘录，不进入常规可读集合。**仅用作查档。** 桌面仍有编辑能力，试迁期间不要编辑，也不要把这些目录挂为 DSH 发布库。编辑后复验和回退会拒绝覆盖。

index.json 只供持有人离线核对。它包含旧编号、原件摘要、条件、来源线索、操作时间和已核前像摘要。历史正文留在原副本。索引中的旧版验证状态及正反证计数仍保持原义，不转换成新版事实。skipped 按导出行号记录暂缓原因。receipt.json 记录各文件的摘要。

## 三、跨库与跨批关系

edges 保留方向、类型和附加字段，incoming 按目标引用列出边的零起始位置。local 表示同一范围，external 表示本批另一范围，unresolved 表示本批没有已归档的目标。旧版 tension 只表明存在分歧，不能直接解释为新版反证。定位目标不增加读取权。

```bash
python -B -m lingshu.graph_stage input/plan.json --action verify --vault vault --join input/next.json
```

可重复指定最多 15 个其他已完成批次。linked_elsewhere 统计主批未决边中能在其他批次定位的数量。重复旧编号、删除痕迹与其他批次已归档记录冲突、回执变化或关联批次已撤回都会阻止这次复验。它不会修改原索引或替你撤回先前的批次。请在无并发编辑与回退时核对。

## 四、回退与复验

```bash
python -B -m lingshu.graph_stage input/plan.json --action rollback --vault vault
python -B -m unittest discover -s tests -p test_graph_stage.py
```

先关闭工作台。回退需要完整且未改的原始清单、输入及已完成档案，复验后将目录标为 .retired。重复回退有效，同一批次不能重新发布。不会删除文件、擦除原文或改动现用库。输入丢失、档案被改时保留现场，人工核查。

十项合成回归覆盖原件和快照核对、撤回、权限、跨批定位、冲突、中断恢复、重放、回退以及拒绝覆盖现用库。Windows 上另用旧引擎 0.12.1 建立三条记录，其中一条先拍前像再改写，一条在导出后删除。两条归档，一条因删除暂缓，一条跨库边被保留。写首份账本时强停子进程，重跑后的回执与计划一致，重复回退成功，源文件摘要未变。六个进程同时提交同批只形成一个完成目录。另在浏览器查看了更新后的合成通知。以上没有迁移真实用户资料，也未验证生产切换。
