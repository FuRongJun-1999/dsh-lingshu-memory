# 灵枢 1.1.2 · 逐项验收

[任务树与预期](V4_T_TASKS.md)。按编号列实现、复跑命令、实测结果与未覆盖范围。独立宿主使用固定协议及合成资料，自动操作不计为真人或模型表现。

### T0.1 T0.2 T0.3 T0.4 T0.5

- 实现　首先提交开工纪律 6c81df0 和门户 33d01ed6，核对 V4_PRODUCT_DECISIONS、V4_S_TASKS、V4_TRIAL、CONTACT_NETWORK、PERSON_LIFE、两仓 README 与门户 INSTALL。
- 命令　工程 95bce112、门户 a28e4285，git status -sb，gh api repos/{owner}/{repo}/commits/HEAD，python -B scripts/v4_tasks.py。用 scripts.v4_feedback.tools、v4_s_views.screen 新建合成空库，开启完全访问，记「张伟是我的大学同学，他喜欢摄影。」，查 kind=people，再单独写五张卡。
- 实测　DSH 0.4.0-rc.1 与 Codex CLI 0.177.4 的 app-server 各自复现。原始日记命中，人物空，5 卡侧栏零。工程与门户的 1.1.1 指引把这两者分开，按 01/03/10 修正。
- 边界　自动化协议及本机浏览器。基线缺陷转 T1、T2、T4、T9，初始失败不作为新版通过证据。
- T0.1 通过　开工页能定位 0/85、首项 T0.1。
- T0.2 通过　两仓默认提交与隔离起点一致，S 轮 142 项为历史记录。
- T0.3 通过　v0.12.1 指向 271e7d4d，核对六模块，沿用提取及来源规则，停用姓名直并。
- T0.4 通过　两个宿主各复现 5 人 0 记录，两个独立入口。
- T0.5 通过　两端工具握手，初始 ask，两聊天工作码不同。

### T1.1 T1.2 T1.3 T1.4 T1.5

- 实现　统一工作台 app.js、people.js、persona.js 与 Session._home 的可见人物统计。
- 命令　用 v4_feedback.tools 逐端写五张卡，v4_s_views.screen 进名录、原始记录并返回。追加 person_info 并尝试用 session 资料作为共享依据。
- 实测　DSH 0.4.0-rc.1 和 Codex 0.177.4 各通过 5 人 0 记录及授权反例。
- 边界　隔离源码与自动化浏览器，自动提取在 T2 起验。
- T1.1 通过　无重复人物导航，名录和原始记录可互返。
- T1.2 通过　五个编号与读取结果逐个相等。
- T1.3 通过　资料对应原件编号相同。
- T1.4 通过　两端侧栏、列表都是五位，原始记录为零。
- T1.5 通过　拒绝私有依据，另一聊天未见私有标题。
