# 灵枢 1.0.2 发布说明

1.0.1 的修订版。上一轮复核（`灵枢1.0.1-复核.md`）确认六项修复全部落地、门禁转绿，同时指出三处必须改与若干可再收项；1.0.2 把它们补齐。

产品版本 **1.0.2**（`serverInfo.version`，与 tag 同名，门禁里有断言）；存储契约版本仍是 `spec/core.json` 的 0.2.0。

## 本轮修了什么

1. **版本能自我识别**：`SERVER_VERSION` 改为 1.0.2；新增测试在 HEAD 正好落在 tag 上时断言 `serverInfo.version == tag`，手改版本号会在门禁里被抓住。
2. **索引判据复用读路径**：`validate_index(idx, manifest, evidence)` 从 `_load_valid_index` 抽成共享校验（键集、schema_version、evidence 标志、index_sha、manifest_sha、两个 generation）。`status` 的 `index_state` 由它派生：内容被改但未重封 → `invalid` → `indeterminate / index_unavailable`，不再报 `healthy`。
3. **meta 判据同源**：`validate_meta_record` 把字段集、`created_at`/`session_id` 类型、`state` 取值与摘要一起校验，`_read_meta_verified` 与 `status` 共用。删字段再重算 `meta_sha` 也会被报成 `corrupt / broken_revisions`。
4. **空目录不再被碰**：对已存在但不是库的目录查 `status`，不建 `locks/`、不建任何东西，计数全 `null`。
5. **孤儿只算一次，未归属的另记**：目录级孤儿改名后只计一次；没有元数据的孤立正文进 `store_wide.orphan_unattributed`，不混进本租户的 `orphan_revisions`。
6. **无视图载荷字段稳定**：`tenant`、`counts_scope`、`store_wide.scope: all-tenants` 两态一致。
7. **`refresh-index` 只回摘要**：只输出 `index_sha` 与两个 generation，不再把整份倒排表写进 stdout。
8. **`status_schema` 升到 4**：字段集变了就给客户端一个能看出来的信号。
9. **`next_action` 与命令对齐**：CLI 在 `refresh_snapshot` 时附 `hint`，指明跑 `lingshu_cli.py refresh-index`。
10. **制品数字按实物**：056dc23 → 643,299 / 374；v1.0.0 → 651,014 / 375；v1.0.1 → 654,100 / 377。

## 验证读数（Linux 容器 python:3.11，非 root）

- `check_all` → 全部通过（例数与上一轮相比只增不减），`SPECIFICATION TOOLS: PASS`、`STAGE LEDGER: PASS`
- 索引内容篡改（不重封）→ `indeterminate / index_unavailable`、`index_state: invalid`
- meta 删字段并重算 `meta_sha` → `corrupt / broken_revisions`
- 已存在空目录 → `indeterminate / no_store_marker`、计数 `null`、目录下无 `locks/`
- 孤儿：`orphan_revisions` 单次计数；无元数据正文 → `store_wide.orphan_unattributed`
- `refresh-index` 输出为摘要（不含 `inverted`）

## 仍不宣称

- 断电持久性未测（崩溃证据只有 SIGKILL）
- 无人工审计；跨平台仅 Windows 宿主 + Linux 容器
- **DSH 宿主证据的替代关系**：MCP.md 第 54 节的 DSH 整链实测是在 Windows 宿主上做的；本轮审计在 Linux 容器里跑，容器内没有 `dsh` 可执行（`command -v dsh` 返回空），所以容器里只能用「MCP stdio 五帧握手」等价替代——它验证的是协议层与工具层，**不等于** DSH 插件栈加载本适配器的整链验证。两者不可互相替代，发布说明不得只引其一。
- npm 未发布
- 复核是模型复核，范围限于提交的 diff 与实测读数
