# 灵枢 1.0.1 发布说明

这是 **1.0.0 的修订版**：1.0.0 发布后的一次外部复核发现，发布 tag 自带的门禁是红的（台账锚点指向一个不可达的提交），并且状态判据与读路径口径不一致、CLI 侧缺少入口守卫。1.0.1 把这些都补齐，门禁全绿。

产品版本 1.0.1（`serverInfo.version`）；存储契约版本仍是 `spec/core.json` 的 0.2.0。

## 修了什么

1. **记录自身摘要入判据**：`memory_status` 现在复算每条修订的 `meta_sha`。改一个 `created_at` 字段会让状态从「五项全绿」变成 `corrupt / broken_revisions`，与读路径一致。
2. **索引入判据**：新增 `index_state`（present / missing / invalid）。索引缺失或损坏时报 `indeterminate / index_unavailable`，不再报 `healthy`；新增命令 `lingshu_cli.py refresh-index` 可重建，刷新后回到 `healthy`，也让 `next_action: refresh_snapshot` 有了可执行的落点。
3. **入口守卫一致**：CLI 的 `write` / `read` / `get` 现在也先判 `store_ready`。符号链接标记（含悬空链接）在 CLI 上同样回 `STORE_NOT_INITIALISED`，不再「MCP 拒绝、CLI 照写」。
4. **标记不可信时不给计数**：`store.json` 是链接时，`memory_status` 走无视图分支——`integrity_state: indeterminate`、五个计数全 `null`，不再在同一行里既说不可信又给确定数字。
5. **孤儿按租户**：`orphan_revisions` 只统计本租户的节点目录；别的租户写入不会让 alpha 视角的数字变化（此前 beta 写 3 条会让 alpha 的 `orphan_revisions` 变成 3）。
6. **不凭空造库**：对不存在的根做状态查询不再创建目录；CLI 写错 `--root` 会得到 `STORE_NOT_INITIALISED` 而不是「写入成功、读回 0 条」。
7. **台账与制品数字**：台账锚点改到本分支真实提交，测试数改为实测 657；发布说明里的制品大小按实物更正。

## 验证读数（Linux 容器 python:3.11，非 root）

- `check_all` → **657 tests PASS**、`SPECIFICATION TOOLS: PASS`、`STAGE LEDGER: PASS`
- 复核六条的复现探针：meta 篡改 → `corrupt/broken_revisions`（1）；删索引 → `indeterminate/index_unavailable` → `refresh-index` → `healthy`；CLI 符号链接写入 → rc 1 + `STORE_NOT_INITIALISED`；跨租户写入后 alpha 视角 `node_revisions=1, orphan_revisions=0`；不存在的根 → `indeterminate/no_store_marker` 且目录不存在

## 仍然不宣称

- 断电持久性未测（崩溃证据只有 SIGKILL）
- 无人工审计；跨平台仅 Windows 宿主 + Linux 容器
- npm 未发布
- 1.0.0 的发布说明本体保留原样，只在文中把「制品大小」与「候选 sha」两处按实物更正；1.0.1 以本文件为准
