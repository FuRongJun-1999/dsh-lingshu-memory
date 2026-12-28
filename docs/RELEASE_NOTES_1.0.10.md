# 灵枢记忆 1.0.10 · 单人格本机版

[下载 Windows x64 便携包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.0.10/lingshu-1.0.10-windows-x64.zip) · [图解指南](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#第一次使用) · [从 1.0.9 升级或退回](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#升级和退回)

## 第一次使用

1. 将 ZIP **全部提取**到桌面的新文件夹。双击 **灵枢.exe**，点 **开始使用**。
2. 点 **连接 DSH** 或 **连接 Codex**。有多套 DSH 时选平时打开的那套。之前误连系统默认版，可点 **修复 DSH 连接** 并确认。
3. 彻底退出助手并按原方式重开。新建聊天，请助手检查灵枢工具和当前记忆权限。显示已设置只代表连接已保存。重开后能查到 **人类批准** 才算接通。
4. 告诉助手「这是读书会的工作。请记住，雨天见面时在一楼大厅等。」回工作台核对并批准。新开聊天再问「继续读书会的工作，下雨时在哪里见面？」

每个实例服务一个 AI 人格，DSH 和 Codex 都走标准 MCP。不同会话按工作取用记忆。默认写入需要本人批准，可切换为完全访问。切换不会自动批准旧待办。需要另一个人格时单独启动另一实例。

## 已有旧版

- **1.0.9 正式版**　保留旧程序和备份，先用测试副本核对。关闭助手和旧程序，在 1.0.10 点 **从 1.0.9 升级**，选一次旧个人资料夹，核对备份并确认。回退前退出助手，点 **结束服务 → 退回 1.0.9**。工作专属、私有及待批记录留在新版完整副本。不要两侧同时写入。
- **早期单人格版**　已有连接按钮时不用再迁入。换目录后按提示点 **更新连接**，重开助手。已在用同一份 pack-3 时无需重装。早期同名 ZIP 请核对下方摘要。
- **DSH 原生插件**　普通 Windows 用户无需安装 npm 包或 Python。保留原受管流程的用户可在独立项目试用 [@furongjun1999/dsh-memory@1.0.10](https://www.npmjs.com/package/@furongjun1999/dsh-memory/v/1.0.10)。本次沿用 `next`，`latest` 保留在 `0.12.1`。[插件自检与兼容说明](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/INSTALL.md#dsh-npm)。不要覆盖日常 profile 或重复连接同一份资料。

## 文件与版本

本次直接分发经人工核对的 pack-3。启动窗口仍写着「灵枢 1.0.10 · 单人格试用版」，包内「先读我」的「未发布」和 `build.json` 中的 `local` 保留打包时的状态。核对版本请以[发布页](https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v1.0.10)及下表为准。Windows 程序未签名，记忆以明文保存在本机。遇到系统安全警告，请先停下核实来源。接入在线助手后，交给它的资料可能随请求发出。

| 文件 | SHA-256 |
| --- | --- |
| Windows x64 ZIP | `8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a` |
| SHA256SUMS.txt | `44e451c1db5a2b2e6574261324df951831898dfcd75ac1a68a3d27076aeb3334` |
| 独立与 npm 内置的 Python wheel | `fada9ba14f262532d31efaffb4ef55f5b52cf34b608fcdac3a045d242f785820` |
| npm TGZ | `ff6072b2d9912f29d8301ac7dccfafdabe2b32f1d6fe394b6f3616a278de9755` |

GitHub 五件附件包括 Windows ZIP、Python 3.11+ wheel、源码包、构建信息和校验清单。先核对清单本身，再逐件核对。npm 包由注册表单独分发。程序源码请取 `lingshu_memory-1.0.10.tar.gz` 或[工程打包提交](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/d78b6b67cfd97a9968113b3c942c0b8c7f39cdf2)。GitHub 自动生成的 Source code 只包含门户快照。

## 验收范围

持有人在 Windows 上完成了 A1。重开独立网页版 DSH 后，新会话有 7 个灵枢 MCP 工具，调用 `memory_status` 返回 `mode=ask`，全程没有手填连接参数。A2–D4 未做人工验收。另用隔离环境验证了两代 DSH、Codex、切换权限、跨会话找回、断开重连、升级及回退。未用真实资料做迁移，未验证断电恢复或多主机共享写入。

[详细验收边界](V4_CHECKS.md#p113-人工-a1-与交付核对) · [构建与校验](TRIAL_BUILD.md#1010-本机版) · [工作任务树](V4_TASKS.md)
