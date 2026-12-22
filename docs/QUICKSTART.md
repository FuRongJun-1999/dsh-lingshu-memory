# 快速上手（隔离影子运行时）

> 文中影子库入口、命令与分层均对应[冻结源码](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。主线已移除旧运行时。当前请看[升级说明](UPGRADE.md)、[个人工作台接入](CODEX_STUDIO.md)与[受管宿主接入](DSH_INSTALLED.md)。

本页只说已经实测跑通的事；发布资格另见[验收矩阵](<ACCEPTANCE.md>)，不在本页承诺。

## 依赖

- Python 3.11+（本仓不含第三方依赖）
- 工作目录：仓根

## 五步

```text
python -X utf8 -B scripts/lingshu_cli.py init  --root ./store
python -X utf8 -B scripts/lingshu_cli.py write --root ./store --content "夜班前记得吃香蕉" --token tok-1 --at 2026-12-07T10:00:00Z
python -X utf8 -B scripts/lingshu_cli.py read  --root ./store --query 香蕉 --at 2026-12-07T12:00:00Z
python -X utf8 -B scripts/lingshu_cli.py get   --root ./store --node-id node-1 --at 2026-12-07T12:00:00Z
python -X utf8 -B scripts/lingshu_cli.py status --root ./store
```

每条命令都输出一行 JSON，非零退出码表示失败。read 只给正文前 120 字并声明 body_length / truncated。要全文用 get，把 read 返回的 `hits[i].locator.id` 传给 `--node-id`。

同一租户和写入主体重试已提交的 `write` 时，沿用原 token 和其他参数，可省略 `--at` 自动复用首次时间。显式改变时间会返回 `TOKEN_PAYLOAD_CONFLICT`。跨 CLI 与 MCP 重试同样适用。

## 数据落点

`--root` 目录下：

| 路径 | 内容 |
|---|---|
| `nodes/<key>/rev_000001.md` | 正文真源（纯 Markdown） |
| `nodes/<key>/rev_000001.meta.json` | 该修订的元数据（租户、读者、条件、时间区间） |
| `manifest.json` | 原子替换的清单 |
| `index/inverted.json`、`index/buckets.json` | 可重建索引 |
| `audit/audit.jsonl` | 不含载荷的哈希链审计 |
| `locks/write.lock` | 跨进程写锁 |

## 已知限制（实测所得，不是推测）

1. **默认检索允许部分命中**。例如查询「好我」可能召回「今天天气很好我们出去走走」。需要整词匹配时，安装 `python -m pip install -e ".[word-search]"`，在 `read` 命令后加 `--match-mode words`。用空格分隔多个关键词，详见[整词检索](<MCP.md#整词检索>)。
2. **时间区间是半开区间**：写入用 `--at` 作为起点、默认开放到远期；查询用 `--at` 落点，落点必须在区间内才命中。
3. **`read` 和 `get` 只检查当前修订**。例如 1 日写入、3 日修改并生效，修改后再查 1 日会得到空结果。空结果仅表示当前权限和查询条件下没有匹配，不能证明当时不存在记录。详见[时间与权限示例](<MCP.md#读取时间与权限>)。
4. **不是生产部署**：持久化是文件 + fsync，不是 WAL/CAS；断电与强停只在容器里实测过。

## 通过 MCP 调用

需要从 MCP 宿主调用时，见 [MCP 适配器](<MCP.md>)（stdio、换行分隔 JSON-RPC 2.0）：

~~~text
python -X utf8 -B scripts/lingshu_mcp.py --root ./store --principal local-user
~~~


## 自检

```text
python -X utf8 -B scripts/check_all.py
python -X utf8 -B -m unittest discover -s tests -p "test_cli.py" -v
```

参数错误也会打印一行 JSON（`error_code: INVALID_ARGUMENT`、退出码 2），所以脚本可以始终按 JSON 解析 stdout。

- `--readers` 用空格分隔多个名字（不要逗号）；逗号写法会被当作参数错误拒绝。
- CLI 的 next_action 不会出现 authenticate（身份固定）；要换身份就传 `--as-principal` / `--clearance`。

- 检索索引坏了（status 报 `index_unavailable`）时跑 `lingshu_cli.py refresh-index --root <root>` 重建；只回 `index_sha` 与两个 generation，不打印倒排表。
- 该命令对应 MCP 回包里的 `next_action: refresh_snapshot`。
