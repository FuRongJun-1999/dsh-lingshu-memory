# I0–I5 逐项验收

[任务与预期](V4_I_TASKS.md) · [前轮脚本与环境](V4_T_CHECKS.md)

共 50 项专项、8 组回归。每个实测分组分别记录工程版本、实现、命令、DSH、Codex、边界和涉及编号的实际读数。隔离数据只记录合成样本，故障注入与真人结果分开。未列出通过记录的任务均未通过。

### I0 原件、联系人和审批回执

- 版本　工程 67c5128c3a，Windows x64、Python 3.12.10，DSH 0.4.1-alpha.1 与 Codex CLI 0.177.4 依次执行。
- 实现　Persona._publish、_interrupted_receipt、batch 和 portrait_index.schedule 分开原件与整理。在原锁内按提交号和申请版本对账。Session._home 复用有版本和可见范围约束的档案计数。
- 命令　`python -X utf8 -B -m scripts.v4_i --only I0 --node NODE --dsh DSH`，再把宿主参数改成 `--codex CODEX`。`python -X utf8 -B -m unittest discover -s tests -p test_contact_projection.py`。另在临时服务分别对 direct_preview、record、start 注入 KeyError、TypeError、RuntimeError。
- DSH　专项 60 次核对，附加提交故障 18 次、批量 29 次工具调用。原版前三项报错却已写入，现均返回 saved，重查和重试始终各一份。
- Codex　同组 60、18、29 次。可隔离异常后两项均返回，六处存储中断逐条对账，未勾选的六项保留。
- 边界　检查的是隔离合成申请、临时服务和故障注入，未模拟真实断电。首轮发现状态有 retry 但缺工作台重试标志，补齐后重跑。14 个联系人单测和工作台源码检查通过。
- I0.1 通过　两端逐项注入 3 类异常及正常对照，同号重试每例只入账 1 条，重开按号核对成功。
- I0.2 通过　每端六组双条批准，整理异常均未阻断后项。未选项保留。
- I0.3 通过　写前写后各三处中断，原结果与重试实存一致。各端 18 份原件，无法核实时显示 unknown，后项不写。
- I0.4 通过　两端启动故障进程由退出 1 变正常退出 0。恢复开关生效，计数错误显示暂时无法统计，恢复为 1。
- I0.5 通过　待批改稿后仅江帆进入联系人。拒绝未写入，暂停及撤权后不能继续读取。

### I1 可见范围与同名选择

- 版本　工程 0a580750a2，Windows x64、Python 3.12.10，DSH 0.4.1-alpha.1 与 Codex CLI 0.177.4 依次执行。
- 实现　People.__init__ 与 portraits.native_ids 按目录限制原生卡，portrait_context.context 同步约束依据。persona_read.recall 核对时效，在小预算内保留歧义提示。
- 命令　依次运行 `python -X utf8 -B -m scripts.v4_i --only scope --node NODE --dsh DSH` 与 `--codex CODEX`。同样分端运行 `python -X utf8 -B -m scripts.v4_t --stage t2 t7`。
- DSH　20 次专项及 22 次原始工具调用。无关事项前后输出相同，范围内确有两人时返回两个备注。过期后同名提示消失。
- Codex　20 次专项及 22 次对照，另一作者、无权会话、停用会话与空实例都未暴露候选。小预算仍说明有同名。
- 边界　24 项联系人及联想单测与两端 T2/T7 通过。时效用受控过期，未等待生产时钟。#324 原文补查、片段及普通提示另见 I3。
- I1.1 通过　两端限定校内时结果与无校外资料相同。校外保留两位候选，改变作者、会话及有效期后重新过滤。
- I1.2 通过　正常预算两人，小预算不超过 256 字节且含同名提示，自动联想不提示未确认身份。
