# 灵枢 1.0 发布说明

产品版本是 1.0.0（`serverInfo.version`）；`spec/core.json` 里的契约版本仍是 0.2.0。两个数字各管各的事：前者是这次发的包，后者是存储契约的语义版本。

这份说明写给要安装或升级库的人看，不是宣传文案。

## 状态与 schema

- `status_schema` 升到 3，新增四态字段：`integrity_state`（`empty` | `healthy` | `corrupt` | `indeterminate`）与 `integrity_detail`。
- 旧字段（`marker`、`manifest_valid`、`node_revisions`、`expected_nodes`、`expected_revisions`、`broken_count`、`broken_node_ids`、`orphan_revisions`、`store_wide`）含义不变、照旧输出；只认 schema 2 的程序继续能用，只是不看新键。
- `empty` 现在只表示「标记有效、没有清单、没有正文」这一种情形。清单损坏即使没有正文也报 `corrupt`；枚举没能跑完报 `indeterminate`，不再报 `empty`。
- 拿不到一致视图时（例如写锁被别人占着），所有计数为 `null`，不给 `0`。

## 失败语汇

- 锁冲突 → `RESOURCE_EXHAUSTED`，`next_action: query_same_token`。
- I/O 失败可能落在清单替换之后 → `INTEGRITY_FAILURE`，同样提示查同一个 token：提交状态确实未知，先查再重试。
- `at` 超出 `1970-01-01T00:00:00Z` 到 `2030-01-01T00:00:00Z` → `INVALID_INSTANT`。
- `memory_read` 的 `query` 只收 1 到 4096 个字符，越界回 `-32602`。
- 单帧 JSON 最多嵌套 64 层，更深的在解析前就被拒。

## 标记策略（兼容断点）

`store.json` 是符号链接（含悬空链接）时一律拒绝：写入回 `STORE_NOT_INITIALISED`，状态报 `indeterminate / marker_is_symlink`。迁移方式按优先级：

1. 把链接换成普通文件，内容与原目标一致：`{"format": 1, "tenant": "<原 tenant>"}`。
2. 把整个库复制到新目录（跟随链接内容），在新目录跑 `lingshu init`，重建普通标记。
3. 目标必须留在库外时，改成每次同步复制，不要继续用链接。

适配器不跟随标记链接：「这是哪个库」必须能只看库目录就答出来。

## 命令行

- 参数错误也打印一行 JSON（`error_code: INVALID_ARGUMENT`，退出码 2），脚本可以始终按 JSON 解析 stdout。
- CLI 输出的 `next_action` 不再出现 `authenticate`（身份固定，执行不了）；要换身份传 `--as-principal` 与 `--clearance`，回包里有 `hint` 说明。
- `--readers` 用空格分隔多个名字；名字里带逗号会被拒，不会被读成单个读者。

## 演练过的（Linux 容器，非 root）

- 制品按 `git archive --format=tar.gz` 实测：审计前 056dc23 → 643,299 字节 / 374 文件；v1.0.0 → 651,014 / 375；v1.0.1 → 654,100 / 377。四步行为不受影响，差的是数字。
- 审计前的旧代码写出的库，被新代码读出并续写（2 个修订、`healthy`）；旧代码也能读新代码写的库（1 条记录、`status_schema` 为 2）。
- 用升级前快照回滚，库回到原样（1 个修订、`healthy`、正文可读）。

## 这份发布不宣称的事

- 没有断电持久性证据：崩溃测试都是 SIGKILL，不等于掉电后仍可恢复。
- 没有人工审计。外部模型复核（gpt-6.2-sol）在提交的 diff 里发现四态判定确实有缺陷（坏清单 + 零修订曾被报成 `empty`），随后又找出四条「把未知说成已知」的路径：glob 吞掉权限错误、清单被读两次、正文缺失被算成不可读、目录在枚举中途消失、无视图载荷仍带 0。全部修完并由 16 例矩阵覆盖。在看到 diff、真实争锁探针与门禁输出后，复核者对候选 `ea3b182` 解除阻断。这是**一次有范围的模型复核**，不是全项目审计。
- 跨平台只有 Windows 宿主与 Linux 容器两处验证；npm 未发布，本次只发 GitHub Release。
