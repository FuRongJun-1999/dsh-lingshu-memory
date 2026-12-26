# 旧操作迁移清单 · M1 静态分派

从这里决定哪些旧命令需要重写。两个源版本分别是 [0.11.4](https://github.com/FuRongJun-1999/dsh-memory/tree/bc324df921cba3ebb72cc0852e3742dc633c81f2) 和 [0.12.0](https://github.com/FuRongJun-1999/dsh-memory/tree/ce0882ce1963717220749c5a26a3d626bc9e79b3)。旧版 44 项状态表保留原版本证据，不能外推到这两版。这里的分派链限定于旧 Python MCP，插件钩子、命令行和宿主提示另验。

```mermaid
flowchart LR
    A[固定版本源码] --> B{逐文件摘要一致}
    B -->|否| C[拒绝出表]
    B -->|是| D[对照声明与分派分支]
    D --> E[逐动作核参数和检查点]
    E --> F[选新接口或待建扩展]
    F --> G[独立实测前禁止旧请求直通]
```

## 如何取得完整逐行表

把两份源代码按版本号展开到仓库外的同一目录，保留原始换行。可以用 `git archive` 提取指定提交，不用安装旧依赖。每版的 17 份文件须整套匹配同一份清单，支持 Git 原件（LF）和已登记的 Windows 签出（CRLF）。不要把两种来源混在一个版本目录。命令从新仓库根目录执行。下面的 `SOURCE` 是源码父目录，不能指向数据目录。在 Windows PowerShell 5 中可用 `cmd /c` 运行重定向命令以保留 UTF-8，或直接用 Python 的 `subprocess.run` 将标准输出写到以二进制打开的外部文件。

```sh
python -B -m scripts.legacy_contracts --source SOURCE/0.11.4 --version 0.11.4 > actions-0114.json
python -B -m scripts.legacy_contracts --source SOURCE/0.12.0 --version 0.12.0 > actions-0120.json
```

`_source_snapshot` 逐文件核对原始字节，不替换换行。`inventory` 在 `source_sha256` 中记录本次实读摘要。仅解析校验过的字节，不导入旧模块。文件缺失、摘要变化、分派覆盖或动作集合变化将返回非零。只接受退出码为零的完整输出。大表留在本机。

| 查哪一项 | 查表顺序 |
|---|---|
| 每个操作和动作 | 在 `rows` 按 `tool, op, action` 定位。空动作表示无动作入口或 status 的缺省路径。`declared` 与 `action_tests` 分列。动作参与比较不保证能到达或成功 |
| 参数与默认值 | `schemas[tool].params` 给出类型、必填和约束，`operation_table[op]` 给出声明，`parameter_reads` 和 `forwarded_arguments` 保留短路、显式零、缺省表达式及行号。`without_schema` 是待核差异 |
| 路由和权限 | `shared`、`rules` 给出前置流程。核对 `signature_order`、`default`、`action_defaults`、`fallthrough`，再看 `dispatch_permission`、`guards` 和 `library.methods` 中的基类与受管类检查 |
| 副作用和失败 | `possible_effect` 是保守上界，`calls`、`errors`、`return_fields` 关联直接调用、显式异常和错误返回。库方法的 `raises` 另列。不假定动态分支、嵌套调用和宿主异常转换已覆盖 |
| 证据和去向 | `source` 给出来源行段，`source_sha256` 核对原件。`test_*_mentions` 只定位测试字面量。`parameter_plan` 记录逐参数去向，`target_review_only` 标示待核的新操作或扩展。所有旧请求的 `decision` 都是 `unsupported` |

## 如何改写日常请求

| 旧意图 | 新接口或待补部件 | 不能沿用的部分 |
|---|---|---|
| cg read、route，旧搜索、召回 | 宿主重新绑定后用 `memory_read`，指定历史必须给 `memory_history` 两个时间点 | 不接收客户端声明的身份、路径、隐含范围、旧排序和预算 |
| 按旧编号访问、续读 | 先查受管编号对照，再走 `memory_get`。续页只认 `memory_next` 新游标 | 禁止把旧编号当新引用，禁止换账户后沿用偏移 |
| write、remember | 先核对原件、审查条件，再由所有者构造 `Engine.submit` | 受管只读通道不补写，不默许缺失条件 |
| review、verify、forget、protect | 复核和治理扩展 | `review` 末尾可以落入裁决，`forget` 还能走表外 `restore`。调用方不得兜底执行 |
| stg 的 relation、timeline、anchors、consistency、state_chain | 时空图扩展 | 缺操作报错，观察轴和效力轴不能互代，普通搜索不能顶替 |
| 其他工具和钩子 | 查逐行表并停用无映射路径 | 维护、画像、导出、链接和旧脚本都不转发 |

## 验收记录

**验证方式**　将 `LINGSHU_M1_SOURCE` 设为上述源码父目录，运行 `python -B -m unittest discover -s tests -p test_legacy_contracts.py -v`。每版核验 17 份文件，交叉检查操作表、工具、权限词、分派和委托，并锁定完整的操作动作键集合。未提供源码时旧树测试显式跳过。

**运行表现**　两个版本分别得到 40 个 cg 操作、5 个 stg 操作、31 个独立旧工具。展开各为 313 + 5 + 111 = 429 行，其中 cg 在表内 260 行外还有 52 个参与比较的动作和 1 个 status 缺省路径。5 项专项含双版本实测通过。`mdcos.py` 第 231、234 行的默认召回总量和单条上限分别从 1200、250 改到 40000、2000。`mdcg_recall` 读取这组默认值，`cg.read` 缺预算有独立分支。不要把旧 token 数直接套用到新字符预算。

**退出边界**　该静态清单不能证明每种参数组合的可达性、错误、事实与副作用等价。M1 的运行证据未齐，旧协议接入和生产切换仍为 BLOCK。

### 归档与签出的对照

**验证方式**　对照上述两个固定提交，每版各取一套 Git 原件和一套原先登记的签出，分别运行上面的清单命令和测试。逐文件复算摘要，再比较扣除 `source_sha256` 后的清单。每版另在隔离副本中单独替换一个文件的换行形式、只改一处换行、改一个字节、截尾或移走一份文件，预期全部拒绝且不输出部分清单。

**运行表现**　Windows、Python 3.12.10 下，修订前两套 Git 原件都被拒绝。修订后四次静态盘点每次约 0.6 秒，每份都是 429 行。同一版本两种来源的逐项结果一致，原 Windows 报告逐字节不变。十个异常副本全部被拒绝。未运行旧服务，未授权实际迁移。

## 小批试接后的解释

静态表记录两个原版本的完整请求范围。单独的[受管试接](DSH_MIGRATION.md#p53-隔离会话的旧读请求试接)可翻译指定批次的五种只读请求形状。它使用新回执和授权，不计入完整旧协议的等价项。
