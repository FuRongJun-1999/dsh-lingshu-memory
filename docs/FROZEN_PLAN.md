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
| 操作及其归档、删除、保护、回填、密级日志 | `retain_evidence`，作为旁证留存，单独核对事件 |
| 其他 Markdown、行日志和附件 | `unclassified_defer`，保留并明确未分类 |

## 如何验收

**验证方式**　运行 `python -B -m unittest discover -s tests -p test_frozen_plan.py`。比对内容等长改写、超限尾部变化、清单歧义、硬链、回执乱序与重复、敏感标记、不完整头和非有限数字。真实副本只产出本机统计，勿将清单、原件、回执或来源路径提交仓库。

**运行表现**　六项隔离测试通过。所有已读文件只计入一个处置类别。头部最多查看 1 MiB，`header_ok` 只说明头部能按逐行 JSON 解析。`header_defer` 的原件禁止转换，独立可读的保护信号另列 `partial_*`，缺失、空值和显式假分别记账。`layer_review` 只比较候选与身份目录，不把留存的历史副本计成错层。校验阶段的 `PASS` 限于所选文件与回执，`written` 恒为零，`activation` 恒为 `BLOCK`。

## 保护与读取范围

第二版回执将显式保护、按重要度保护和不明来源分列，见[身份映射与版本核对](MIGRATION_ACCESS.md)。旧回执只用于重现原版口径。

## 跨批历史证据

第三版回执把密级审计归档独立列为 `crypto_archive`，与操作审计一样留作证据。第三版须重新生成预演和复核回执。单独运行[历史复核](FROZEN_HISTORY.md)定位不能跨越的证据缺口。
