# 灵枢记忆 1.0.6.dev11 · 旧会话迁移试测版

[下载文件](https://github.com/FuRongJun-1999/dsh-lingshu-memory/releases/tag/v1.0.6.dev11) · [旧影子库导入说明](SINGLE_JOURNAL.md) · [对话记忆](CHAT_RECALL.md)

## 从旧版开始

先关闭写入程序，分别备份旧库、宿主会话和目标工作区。只在副本上操作。Windows 用户完整解压 windows-x64.zip，运行灵枢.exe 进入工作台。便携版未签名，请先比对本次发布的 SHA256SUMS.txt。下面的旧会话入口需要 Python 3.11 或更新版本，可用源码或 wheel，未集成到桌面按钮。

### 旧版 dsh-memory 会话

仅使用本人有权阅读、已排除撤回与受限内容的单会话 UTF-8 JSONL 副本。不能直接读取旧库权限、恢复被删除内容或从摘要生成原话。不要对整个库做目录扫描。工具不联网、不执行历史指令、不写入 journal.json。查词会把命中全文打印到终端，避免共享屏幕和终端日志。

```sh
python -m pip install ./lingshu_memory-1.0.6.dev11-py3-none-any.whl
python -X utf8 -B -m lingshu.legacy session.jsonl
python -X utf8 -B -m lingshu.legacy session.jsonl --find 青桥
```

第一条查看命令只给计数，第二条按字面查找并返回源行号、序号、用户或助手角色与文本。用下面两行保存为 session.jsonl 即可演练。

```json
{"type":"session","id":"sample"}
{"type":"user/message","seq":1,"data":{"content":"明天去青桥"}}
```

只支持不超过 32 MiB 的单文件，首行须为会话头。支持 user/message 的 data.content 和 assistant/message 的 data.message.content。文本块用换行连接。缺序号、非纯文本、工具与未知事件计入 omitted，不用部分块冒充完整消息。出现倒序、第二个会话头或损坏行时整批拒绝。计数不能证明来源完整。压缩流、图谱导出、私密域、会话摘要及写入新版账本均未开放。没有合适副本时请保留旧程序与原库。

### 早期 1.0 影子库与现行工作台

影子库仅支持单人、单版等受限子集，按[统一账本说明](SINGLE_JOURNAL.md)从 GitHub 源码运行 scripts/import_shadow.py，先预检再核对摘要。此脚本不接收 dsh-memory 目录。已有 journal.json 的用户可直接用工作台打开备份副本。回退请恢复旧程序与旧备份，新写入另存，避免覆盖。

## 测评与复核

以下为公开合成开发集的历史全卷实测，非官方排名。两套量纲不同。本次只复核离线材料、计分和适配器，未重新付费答题。

|试验|成绩|范围|
|---|---|---|
|Ornn8 2.2 sealed1，优化顺序版|60.566516 分|短 1107 题，长 1077 题，自然 536 探针共 990 轮。自然材料上限 16000 字符|
|同卷宽松联想实验首轮|61.945503 分|历史实验单轮，非默认配置|
|旧版 714 题显式查证|691/714（96.78%），复测 690/714（96.64%）|每题最多 3200 字符，含提示，两轮均错 18 道。首轮仍有一次不当私事披露|

优化顺序版短、长、自然原始分分别为 57.45、58.51、59.6934，成本调整后为 59.233134、64.510000、59.261465。自然主动召回 178/476，克制率 88.51%，编造率 2.02%。宽松版调整分依次为 59.853134、63.350000、62.289439。按 25%、25%、50% 加权。不得将总分读作百分比。

### 离线复核

下载本次标签的 GitHub Source code，进入仓库根目录。另取[旧卷固定版本](https://github.com/Ornn8/chat-memory-benchmark/tree/0d8cde311a0d095f1e2122241294e6ac90b763e9)，把下面路径换成其真实目录。

```sh
python -X utf8 -B -m scripts.replay_trial
python -X utf8 -B -m scripts.replay_trial --exam ../chat-memory-benchmark/datasets/natural-timegrid-20261101-v2
python -X utf8 -B -m unittest discover -s tests -p test_legacy_preview.py
```

第一条仅复算已列分项。第二条按人物、截止轮递增，逐题调用 Conversation.lookup，对 714 份提示按顺序做摘要核对。实测为 99c7f67ec79322304476833943e687e756e36b400505bb45604106b7942a019c。第三条验证迁移入口不改文件、隔离非文本和拒绝坏尾部。试题、密钥和模型答卷不随包分发。

### 2.2 接入与重新测量

另取[官方 2.2 题库和计量程序](https://github.com/Ornn8/chat-memory-benchmark/tree/main/benchmark-2.2)，按其 harness/README.md 安装依赖。下面从本仓库源码根目录使用 PowerShell，先执行不调用模型的未来信息检查。

```powershell
$b=(Resolve-Path '../chat-memory-benchmark/benchmark-2.2').Path
$env:PYTHONPATH="$b/harness;$PWD"
$run='from scripts.bench22_trial import Trial; from bench22 import runner; runner.REGISTRY[Trial.name]=Trial; runner.main()'
python -B -c $run --release "$b/dataset" --system lingshu-dev11 --split dev --run trial11 --sentinel
```

实测 24 个检查点中 0 个读到未来内容。当前适配器逐轮 ingest，主榜用 lookup，探针用 review 并在结束时 rewind。它使用本版公开接口，不包含历史宽松分支与优化顺序实验的完整选材代码。

重新答题会产生费用。按题库规则单独配置网关、费用上限和评测令牌，使用独立运行名，移除 --sentinel 并改用 --split sealed，按官方 harness 的自然对话与 report 步骤完成三赛道。旧 714 题按上面的逐题提示加当前时间、问题交给 DeepSeek Flash，关闭思考、温度 0，冻结答卷后按原卷 grading/grade.py 的 prepare、逐题模型复核与 score 统计。历史题目均已用于开发，提示、模型和判分波动会改变答案。离线脚本不复原付费答卷，也不保证精确重现历史分数。
