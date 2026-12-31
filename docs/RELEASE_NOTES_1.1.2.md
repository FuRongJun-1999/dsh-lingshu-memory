# 灵枢记忆 1.1.2 · 从记忆自动整理联系人、经历和关系

**[下载 Windows x64 完整包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.2/lingshu-1.1.2-windows-x64.zip)**　[图解入门](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#under-review) · [English](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.en.md#under-review) · [更新与退回](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#preview-upgrade)

记住一件事，之后就能从 **联系人** 找到相关的人、经历和依据。已有的有效记忆也会整理，日常使用无须手动建卡。灵枢是通用 MCP 记忆服务，目前实测接入 DSH 和 Codex。

## 第一次试用

1. 把 ZIP **全部提取**到新的空文件夹，双击 **灵枢.exe**，核对 **1.1.2** 和构建号 **9c9d49bf2cc3**。只想看界面可点 **进入练习**。
2. 点 **开始使用**。空白助手可点 **连接 DSH** 或 **连接 Codex**，看到已设置后彻底退出并重开助手。需要保留日常助手时，请用[人格管理中的独立新聊天](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#personas)。只换解压目录仍会打开原来的默认资料。
3. 在新聊天说「请记住，张伟是我的大学同学，他喜欢摄影」。按默认的 **人类批准**，去 **待我批准** 核对原话和整理提示，批准最终内容一次即可。
4. 打开 **联系人** 找张伟，点 **查看原件** 核对出处。点 **打开关系网** 看全图，或从人物详情点 **以此人为中心**。想看大家一起做过什么，可切换到 **共同经历**。

## 这版会怎样整理

- **一个入口看人和事**　名录按可见人物计数，联系人笔记单列在 **原始记录**。可按时间、事项、地点和关系筛选，从活动查回当事人及分工。历史整理期间可以先查关心的人，未查全会说明。已整理的小库恢复时会先核对索引，工作台和 MCP 退出时会等当前批次释放文件。
- **有疑问就留线索**　一次普通提及先留线索。多份独立记忆明确指向同一人，或已有明确关系、重要资料、约定等依据时再建档。同名、指代不清时可以等新依据，也可点 **核对归属**。
- **区分看法与关系**　判断会标明来历。单方评价、共同出席或经第三人相连都不能证明两人互为朋友。关系的方向、适用事项和结束时间以原件为准。
- **改错能查回原话**　可直接告诉助手，或在详情点 **纠正原件**。合并、调整归属和撤销保留历史。失去依据的内容会停用，其他独立来源继续有效。
- **沿用权限和七个工具**　档案、数量、路径和联想只使用当前可见的依据。人类批准和完全访问两档不变。人格变化仍须人类确认。暂停记忆仍保留人格，助手停止记忆读写与联想。自动联想依赖宿主提供本轮问题，Codex 需先点 **允许自动联想**。

## 已有资料

先逐个人格完整备份，保留旧程序和原目录，退出助手和工作台。用新目录打开完整包，核对人格及连接，再按界面更新。避免让两个版本同时写同一份资料。需要退回时保留新版副本，用原程序配原备份，两侧后续更改不会自动合并。**恢复完整程序**只处理程序文件，资料仍需自行备份。

本次旧版兼容只验证 **灵枢插件 0.12.1**，使用合成资料。1.0 起的测试小版本按文档核查当前功能，不承诺任意版本互换数据。保留旧库和旧入口，连接本身不会自动导入外部旧库。

## 实测范围与反馈

- 使用独立 DSH 和 Codex 环境、虚构资料、自动点击和固定协议应答。DSH 直连覆盖 0.2.2-rc.5、0.3.0-rc.2 至 rc.5、0.4.0-rc.1 与 rc.2、0.4.1-alpha.1。Codex 为 0.177.4。未调用本地模型或 GPU。真实助手是否采纳提示、任意表述能否准确识别，仍需结合原件核对。
- 这是给群友试用的 GitHub Release，**未发布 npm**。程序未签名，资料与备份是明文，在线助手可能把收到的内容交给服务提供方。请用虚构资料试用。[反馈问题](https://github.com/FuRongJun-1999/dsh-memory/issues/new/choose)时请提供「关于灵枢」中的版本、构建号和脱敏步骤，请勿上传真实记忆、密钥、配置或完整日志。
- [构建源码 a7a6aab8](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/a7a6aab8c9998f2cdc7ab00367aaaebeb3e96018) · [逐项验收及边界](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/V4_T_CHECKS.md) · [联系人说明](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/V4_CONTACTS.md)
- Windows ZIP 的 SHA-256 为 `e8756628d117759d20484f8a35c1e6d453e00e726f482c5705bc8528c01db133`。
- [校验清单](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.2/SHA256SUMS.txt) 的 SHA-256 为 `29d668ee07966bb9d65c92f89c30896c40fd1d1abdcaf80d48c141f5c148b048`。
