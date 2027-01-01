# 灵枢记忆 1.1.3 · 加密备份、独立恢复和活动场次查询

**[下载 Windows x64 完整包](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.3/lingshu-1.1.3-windows-x64.zip)**　[四步入门](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#under-review) · [升级与退回](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#preview-upgrade) · [English](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.en.md#under-review)

换电脑前，现在可以给当前人格导出加密备份。到新电脑先看副本，核对人格、记忆和待批准的内容，再决定是否启用。灵枢仍是通用 MCP 记忆服务，本轮实测了 DSH 和 Codex。

## 第一次用或从旧版更新

- **第一次用**　把 ZIP 全部提取到空文件夹，双击 **灵枢.exe**，核对 **1.1.3** 和构建号 **cceb67e8a3f1**。点 **进入练习** 可以先看界面。要接入助手，点 **开始使用 → 连接 DSH** 或 **连接 Codex**，看到已设置后彻底退出并重开助手。默认由你逐条批准记忆。
- **保留日常助手**　选 **人格管理 → 创建新人格 → 打开新聊天**，在新窗口里试用。单独换解压目录仍会打开原来的默认库。
- **已经在用 1.1 系列**　先在旧工作台为每个人格单独备份。保留旧程序和资料，退出助手与灵枢，在新目录解压。打开原人格核对记忆，点 **更新 DSH 连接** 或 **更新 Codex 连接**，确认后重开助手。其他版本请按[原版本对应步骤](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/V4_TRIAL.md#preview-upgrade)操作。

## 怎么留备份

在 **人格管理 → 备份与恢复** 核对当前人格。多个库需要分别备份。

| 你的用途 | 选择 |
| --- | --- |
| 在本机留一个回退点 | **本机备份（明文）**。恢复前保留另一份明文副本。 |
| 用原电脑、原 Windows 账户恢复 | **导出加密备份 → 这台电脑用**。换账户或重装后可能无法打开。 |
| 换电脑、重装系统或准备放到同步盘 | **导出加密备份 → 带到另一台电脑**。保存备份，再把配套的恢复文件存到另一处。 |

**换机必须保留两份文件。** `.lingshu` 是加密备份，`.lingshu-key` 是恢复文件。拿到两份就能打开备份。建议把恢复文件放在单独的离线设备上，避免两份文件同步到同一处。恢复文件遗失无法补发，原库还在时请重新导出。

1. 在新电脑的启动页点 **从文件恢复**，选中配套文件。无需先建库、连接助手或配置参数。
2. 确认来源可信，核对临时文件位置，点 **在本机核验 → 查看副本**。已有相同人格或无法排除重复时，只能查看或移除副本。原库不会被覆盖或合并。
3. 确认无误后点 **启用此人格**，再从 **已恢复的记忆** 打开。新库从 **人类批准** 开始。历史、暂停和待批保留，旧会话和授权不会跟过来。需要时再连接助手。

**只有导出的加密文件受保护。** 工作库、本机备份、恢复前副本和核验临时文件可能含有明文，包括待批的题名和正文。用 **查看保存位置与明文范围** 核对位置。[完整备份说明和中断处理](https://github.com/FuRongJun-1999/dsh-memory/blob/portal/BACKUP_PREVIEW.md)

## 查活动场次

同一活动只有一个明确场次时，问「读书会第二场」也能优先找到写成「读书会第2场」的原件。适用一到九的中文、半角和全角数字。检索范围和权限保持原样。活动别名、多个场次以及复杂的排除说法仍需核对原件。

## 实测范围与反馈

- 在独立 DSH 0.4.1-alpha.1 与 Codex CLI 0.180.0 环境使用虚构资料。通过 Windows 实际程序和宿主工具检查备份、还原、会话隔离和场次查询。涉及助手首答时采用固定协议回放。未调用本地模型或 GPU。测试覆盖工具能否收到资料，真实助手是否采纳仍受宿主和模型影响。
- 工作台直连覆盖 DSH 0.2.2-rc.5、0.3.0-rc.2 至 rc.5、0.4.0-rc.1、0.4.0-rc.2 和 0.4.1-alpha.1。灵枢旧插件只对 0.12.1 做兼容验收。1.0 起的测试版本按现行文档核对。
- 本次为 Windows 未签名试用包，仅通过 GitHub Release 分发，npm 未更新。在线助手可能向其模型服务传送资料。请先用虚构内容体验。[反馈问题](https://github.com/FuRongJun-1999/dsh-memory/issues/new/choose)时请提供「关于灵枢」里的版本、构建号和脱敏步骤，勿上传真实备份、恢复文件、原件、凭据或完整日志。
- [打包源码 030b9007](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/030b9007219f8ff1f706b20d43cabf08c5ee941b) · [逐项验收](https://github.com/FuRongJun-1999/dsh-lingshu-memory/blob/main/docs/V4_B_CHECKS.md) · [场次修订](https://github.com/FuRongJun-1999/dsh-lingshu-memory/pull/342) · [备份修订](https://github.com/FuRongJun-1999/dsh-lingshu-memory/pull/344)

## 下载核对

Windows ZIP 的 SHA-256 为 `8ec9c220420ce7c838c533e8027928e8285176cc56f8dc91420cd520c7222801`。

[校验清单](https://github.com/FuRongJun-1999/dsh-memory/releases/download/v1.1.3/SHA256SUMS.txt) 的 SHA-256 为 `1dc7c354b3a9dd51c25555a95220e168dd7966fb932cfff91566299d2692c004`。需要 Python 源码请选 `lingshu_memory-1.1.3.tar.gz`。GitHub 自动生成的 Source code 只包含门户文档。
