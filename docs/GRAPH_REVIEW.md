# 旧认知图只读核对

迁移前，先问三件事。资料是否完整，谁能读它，读到相同文字时是否还受原来的条件约束。这个工具只核对已获准的静态副本。它不发现个人目录、不按节点里的路径取文件、不执行旧代码、不连接在线库，也不会写入工作台。

## 一、准备材料

旧版 md_cg 的 graph 或 nodes 导出每行一个 JSON 节点。持有人应保留原文件，并单独记录导出回执中的 written 和 skipped_unreadable。只在受信任本机使用脱敏副本。单个输入上限 32 MiB。超过时按权限和批次拆分，不得因拆分而扩大授权。保留副本及核对清单可能含私人信息，不要公开上传。

提供的每个输入都须为非空普通文件。请准备独立副本，直接父目录和文件本身不能是链接或重定向，文件不能有多个硬链接。与试迁共用[副本读取和旧图检查](DEPENDENCY_LAYERS.md)，调用方仍须确认上级目录可信。

```bash
python -B -m lingshu.graph_review graph.jsonl
python -B -m lingshu.graph_review graph.jsonl --retained retained.jsonl
python -B -m lingshu.graph_review shard.jsonl --catalog graph.jsonl
```

第一条命令按行检查四个条件槽、排除条件、验证方式、密级、保护标记和边。位置、工具、约束按非空文本检查，时间窗按一对有序有限数检查。特殊形式交人工复核。检查不判断条件的实际含义，也不把一条依赖边自动改成证明规则。

第二条按旧编号逐字段比较独立保留副本。节点顺序可以变，数组顺序、布尔值和数字类型变化需要复核。differences 指出正文、条件、边或其他字段的变化，missing_node 和 added_nodes 分别标记缺失与新增。原件编号和正文不随报告输出，行号从 1 开始。

第三条核对分片。分片中的每条记录必须与总图里同编号的记录相同。边在分片内用 to_line 定位。仅在总图找到时标 external_target 和 external_line。两处都找不到时标 unresolved_target。没有总图时也只能判为未定位。总图只供获准的核对人定位，禁止把总图或报告作为普通读者的查询入口。

## 二、同一读者、同一时点并排看

```mermaid
flowchart LR
    A[旧版带权限读回] --> B[旧读者观察清单]
    C[新版独立发布库副本] --> D[重放账本和双时间视图]
    B --> E{身份、范围、时间、摘要对应}
    D --> E
    E -->|否| F[拒绝比较]
    E -->|是| G[按旧编号对照可读性、正文和血缘]
    G --> H[缺口留待复核]
```

只对选定的新版独立发布库做对照。使用本机 local / owner 的 journal.json 静态副本。不要使用会话私库，私库还要求按通道限制来源。不要把旧侧读到的集合当成新版授权。测试者应事先独立确定目标发布库和整库授权，工具从副本复算实际可读记录。

```bash
python -B -m lingshu.graph_review shard.jsonl --catalog graph.jsonl --case case.json --journal journal.json
```

每个读者、每个目标发布库各准备一份清单。以下示例的摘要和编号需要换成对应副本的实际值。reader 表示一次固定权限和角色的身份。domain、reader、session、scope、valid_at、known_by 两侧必须逐字相同。时间要带时区。旧系统不能证明某个历史时点的可见性时，保留 unknown，不能拿今天的答案代替过去。

```json
{
  "export_sha256": "<分片原始字节的 SHA-256>",
  "written": 1,
  "skipped_unreadable": 0,
  "legacy": {
    "domain": "trial", "reader": "guest", "session": "A", "scope": "project:p",
    "valid_at": "2026-01-01T00:00:00Z", "known_by": "2026-01-01T00:00:00Z",
    "results": {
      "old1": {"state": "readable", "body_sha256": "<旧读回正文 UTF-8 原字节的 SHA-256>"}
    }
  },
  "target": {
    "domain": "trial", "reader": "guest", "session": "A", "scope": "project:p",
    "valid_at": "2026-01-01T00:00:00Z", "known_by": "2026-01-01T00:00:00Z",
    "journal_sha256": "<账本原始字节的 SHA-256>",
    "granted": true, "mapping": {"old1": "new1"}
  }
}
```

旧侧状态为 readable、denied、withdrawn、absent 或 unknown。只有 readable 必须并且可以带正文摘要，换行也计入。单纯未命中无法区分拒绝和不存在时填 unknown。映射必须一对一。每条观察可另附 lineage 对象，完整填写 source、previous、occurred、known、withdrawn_at。previous 为前一版旧编号，明确无前版时填 null。withdrawn_at 是撤回登记时间，确认未撤回时填 null。缺证据时省去整个 lineage，报告会列为 unknown。不要由 created_at 补出发生时间或获知时间。

| 结果 | 核对动作 |
|---|---|
| widened / unverified_exposure | 旧侧不可读或未知，新侧却可读。停止该批次，核查授权 |
| lost / changed | 旧侧可读，新侧读不到或正文变化。核查归档、撤回、时间和版本 |
| unmapped / unmapped_visible | 旧记录缺有效目标或新可读原件无人认领。补齐映射 |
| same_text / both_hidden | 此次正文相同或两边均不可读。继续核对原因、条件与来源 |
| unknown / lineage_review | 补旧侧观察或核实来源、版本前驱、发生、获知和撤回时刻 |

退出码 0 只表示生成了报告。**本阶段始终返回 migration 为 blocked**。旧导出不完整表达访问规则、来源历史、前版、撤回和双时间。摘要只能绑定材料，无法认证提供者。旧侧观察和新版 granted 均由可信宿主提供，报告不能证明宿主配置正确。即使比较一致，也不能证明跨库关系能在运行时使用。

## 三、验证记录

运行 `python -B -m unittest discover -s tests -p test_graph_review.py`。七项合成回归检查两种时间截断、事后撤回、来源和前版变化、正文差异、跨片定位、错配及非法输入。核对前后比较输入文件字节。

另在 Windows 上以旧版 dsh-memory 0.12.1（66044ba2）构造临时图。用旧版导出器生成三条合成记录，依次为公开、内部、受限，后两条各有一条边指向前一条。通过 MdCGSecure.get 在当前时点实际读回，使用新版 Ledger 和 View 回放独立目标。比较对象是普通公开访客、内部访客和内部设计者。

| 读者 | 旧侧可读条数 | 三条同库且整库授权时多读 | 按读取资格分库后多读 |
|---|---:|---:|---:|
| 公开访客 | 1 | 2 | 0 |
| 内部访客 | 2 | 1 | 0 |
| 内部设计者 | 3 | 0 | 0 |

分库后六项正文相同，三项两侧均不可读。两条跨片边都能在完整图定位，尚未变成新版推导规则。三条旧记录都只带时间窗，其他三个条件槽和原始历史仍须补证。本次未检测真实个人库、加密资料或长期历史，未执行批量迁移。
