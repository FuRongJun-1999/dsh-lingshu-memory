# J 轮复验索引 · 1.1.4

[验收条件](V4_J_TASKS.md) · [逐项结果和覆盖边界](V4_J_CHECKS.md) · [确认的 71 项选择](V4_J_DECISIONS.md)

## 怎样复验一条反馈

先在下表查对应的工程提交及触发条件。用阶段号运行该组全部用例，按下方的子任务号定位到具体断言，对照同号验收条件与实测结果。以 J3.5 为例，运行阶段 3，核查 `undo_missing`、`suspended` 和该阶段的关联回归。原始缺陷以 J0 或各阶段的可复现材料为准，未复跑过的旧包不推定失败。

本次程序来自 [`93d86cd`](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/93d86cd563292b84f7e8dd989313e1658f4ff635)，Windows x64 构建号 `45c5223af03e`。在继承设备屏蔽的 Windows 终端中，使用已准备好的离线验收依赖，将 NODE、DSH、CODEX、PACKAGE 分别替换为 Node 程序、隔离宿主目录、Codex CLI 和完整解压目录。仅供开发复验，用户不需要运行命令。

```powershell
python -B -X utf8 -m scripts.v4_j --node NODE --dsh DSH --bundle PACKAGE --full 0 1 2 3 4 5 6 7 8 9 10 11 12
python -B -X utf8 -m scripts.v4_j --codex CODEX --bundle PACKAGE --full 0 1 2 3 4 5 6 7 8 9 10 11 12
python -B -X utf8 -m scripts.v4_j6_repair PACKAGE NODE DSH CODEX
python -B -X utf8 -m scripts.v4_i_setup --node NODE --dsh DSH --codex CODEX --bundle PACKAGE
```

## 双端核对

逐端用新建临时库，DSH 0.4.1-alpha.1 先完成，随后运行 Codex CLI 0.180.0。列内数字为用例包装器核对的调用数，包括明确期望拦截的调用，不等于通过的子任务数。文件故障、桌面回调、直接状态核对及其他专项独立计证。Windows 成品的客户端请求走打包的程序，测试夹具和部分工作台断言由同一提交的 Python 代码驱动。真实桌面入口另见 J13。

| 阶段与实现提交 | 反馈 | 重现和对照条件 | DSH | Codex |
| --- | --- | --- | ---: | ---: |
| [J0 · 80bb4b1](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/80bb4b1be51bb16972b508a524865d679b6b4cd9) | 开工 | 1.1.3 的空库、重开及四项复现 | 12 | 12 |
| [J1 · 3de7e56](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/3de7e56ce2ec6f8d5c9937419b028a2edad33f5c) | [#357](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/357) | 申请落库后断开、重复发送或统计失败 | 75 | 75 |
| [J2 · c021a68](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/c021a68ab7584c3be33532292dd7241307291e9e) | [#355](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/355) | 按完整姓名问职责，核对旧提示和原件 | 199 | 199 |
| [J3 · 37dbea0](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/37dbea0f6e2359346ebe530118f2a9b25b03aa2c) | [#356](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/356) | 移动关系依据、停用、恢复、撤回或一方不可见 | 167 | 167 |
| [J4 · 9c37a0c](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/9c37a0c4a2132ab7f258666a184035617853b8cd) | [#359](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/359) | 跨聊天引用、同名另建、改挂任务和二次审批 | 207 | 207 |
| [J5 · 359f45f](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/359f45f3949646d360a848d28dddabb0acd93b69) | [#354](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/354) | 同段引用多个人的说法或切换行动主体 | 130 | 130 |
| [J6 · 0af6be5](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/0af6be5a1cc00b48ee72571d140509aa17b2ac9e) | [#358](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/358) | 程序变动、旧配置仍在、多个助手入口或已撤权 | 5 | 5 |
| [J7 · 5e0aafc](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/5e0aafc12c5d229ccbf313cbbdea74cf72937e0c) | [#350](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/350) | 快照后继续保存、关闭窗口、取消及进程异常 | 15 | 15 |
| [J8 · ea2ef64](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/ea2ef648f0b908b1b082746b10f7d2beb4af99a3) | [#347](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/347) | 第二件未交付、换名换件、离线、残件或清理失败 | 13 | 13 |
| [J9 · 46c141e](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/46c141e5594a1b924ae441aac78aa6b72d563ea6) | [#346](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/346) | 恢复含私有、待批、争议和旧授权的资料 | 20 | 20 |
| [J10 · d67892c](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/d67892c297ec7fdc753d7c2ddee9275202aeaa8e) | [#345](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/345) | 同名异人、同一库的外部副本、迁移变更和两支有分歧 | 8 | 8 |
| [J11 · 88d8c2b](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/88d8c2b0a6cf293cc063689074774e17dc3479a2) | [#349](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/349) | 两窗口切换编辑、设备能力缺失、暂停时任务在途 | 57 | 57 |
| [J12 · 183320f](https://github.com/FuRongJun-1999/dsh-lingshu-memory/commit/183320fffc8e033b12ea12ab82e3c446c88579bd) | [#348](https://github.com/FuRongJun-1999/dsh-lingshu-memory/issues/348) | 同场不同主题、地域不同、取消后恢复或问历史 | 868 | 868 |
| 两端分别合计 | | | 1776 | 1776 |

## 按子任务找断言

下表主用例用于定位同一阶段的双端场景。部分故障通过专项演练或本机故障注入触发，必须合看各阶段的命令、回归和边界，不能用一次状态查询代替故障验收。J0 八项分别记录在开工基线，J13 五项见文末交付记录。

| 阶段 | 子任务 → 主用例 | 同时核对 |
| --- | --- | --- |
| [J1 保存、待批和回执核对](../scripts/v4_j1.py) | J1.1 → `acknowledgements`<br>J1.2 → `submission`<br>J1.3 → `submission` | 断点注入及批量申请、统计和设置失败 |
| [J2 按人查阅、职责和提示纠正](../scripts/v4_j2.py) | J2.1 → `gift`, `literal`, `mixed`<br>J2.2 → `mixed`, `portions`<br>J2.3 → `plans`, `assignments`<br>J2.4 → `assignments`, `plans`<br>J2.5 → `prior_material` | 角色和引用提示、旧材料重放 |
| [J3 关系方向、范围与依据](../scripts/v4_j3.py) | J3.1 → `native`, `ties`<br>J3.2 → `accepted`, `relations`<br>J3.3 → `movement`<br>J3.4 → `relations`, `suspended`<br>J3.5 → `undo_missing`, `suspended`<br>J3.6 → `native`, `movement` | 移动、同名、撤销与分组 |
| [J4 工作身份和协作](../scripts/v4_j4.py) | J4.1 → `routes`<br>J4.2 → `routes`, `collaboration`<br>J4.3 → `collaboration`, `draft`<br>J4.4 → `routes`<br>J4.5 → `indirect`, `draft` | 23 组协作去向及任务回归 |
| [J5 分句与经历归属](../scripts/v4_j5.py) | J5.1 → `speech`, `references`<br>J5.2 → `speech`, `references`<br>J5.3 → `subjects`<br>J5.4 → `subjects`<br>J5.5 → `narration`, `events`<br>J5.6 → `narration`, `events` | 同轮重跑 J2–J4 |
| [J6 接回、修复及真实响应](../scripts/v4_j6.py) | J6.1 → `discovery`<br>J6.2 → `discovery`<br>J6.3 → `order`, `discovery`<br>J6.4 → `order`<br>J6.5 → `discovery`<br>J6.6 → `discovery` | v4_i link、v4_j6_repair、v4_i_setup 和配置并发测试 |
| [J7 窗口、快照和中断](../scripts/v4_j7.py) | J7.1 → `retire`, `monitor`<br>J7.2 → `snapshot_access`<br>J7.3 → `retire`<br>J7.4 → `retire`<br>J7.5 → `read_only`<br>J7.6 → `monitor` | B5 异常进程及真实窗口 |
| [J8 备份成套交付及清理](../scripts/v4_j8.py) | J8.1 → `resume`<br>J8.2 → `resume`<br>J8.3 → `resume`<br>J8.4 → `cleanup`<br>J8.5 → `cleanup`<br>J8.6 → `single`<br>J8.7 → `visible` | B2、B3、B5 及交付记录 |
| [J9 备份范围和恢复授权](../scripts/v4_j9.py) | J9.1 → `contents`<br>J9.2 → `contents`<br>J9.3 → `contents`<br>J9.4 → `contents`<br>J9.5 → `contents`<br>J9.6 → `external`<br>J9.7 → `contents` | 导出原库和隔离恢复副本逐项比对 |
| [J10 原人格、迁移和独立继承](../scripts/v4_j10.py) | J10.1 → `stable`<br>J10.2 → `stable`, `move`<br>J10.3 → `stable`, `branches`<br>J10.4 → `branches`<br>J10.5 → `move`<br>J10.6 → `branches`<br>J10.7 → `separate` | 还原启用、旧句柄和原库断开 |
| [J11 桌面、浏览器和暂停](../scripts/v4_j11.py) | J11.1 → `windows`<br>J11.2 → `windows`<br>J11.3 → `windows`<br>J11.4 → `platforms`<br>J11.5 → `platforms`<br>J11.6 → `platforms`<br>J11.7 → `existing`, `restrictions`, `at_boundary` | 两端旧会话及 B1–B5 |
| [J12 活动场次、状态和顺序](../scripts/v4_j12.py) | J12.1 → `changes`<br>J12.2 → `changes`, `conditions`<br>J12.3 → `ordering`, `matrix`<br>J12.4 → `conditions`, `matrix`, `host`<br>J12.5 → `conditions`, `ordering`, `host`<br>J12.6 → `conditions`, `ordering` | 正反写入、取 1 与取 3、4,096 条对照 |

## 回执摘要

以下为两端完整运行日志的 SHA-256，便于持有本机验收记录的维护者核对。每次重跑会产生新标识和不同摘要，复验以实际断言为准。公开仓库不保存个人路径、连接内容或原始日志。

- DSH `dd6ba90a6ca65ebbbf339a6298c5713baeb526cafb94f35f432dc78a6a87592a`
- Codex `2833bc48a97dc71db321a83f7e9a43f548f30fb0b25911726628eee70b2b784c`

[J13 交付记录](V4_J_CHECKS.md#release-114)另列干净安装、七工具、离线插件、恢复演练、旧库兼容、自动检查与未覆盖的情形。
