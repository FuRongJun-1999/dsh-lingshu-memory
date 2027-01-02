# 阶段台账（Stage Ledger）

本文件是**可机检**的阶段冻结记录：每一行对应一次已提交的候选、其验证读数、以及**当时被明确排除在外的结论**。
校验脚本：`scripts/ledger_check.py`，已接入 `scripts/check_all.py`（CI 会跑），并由 `tests/test_stage_ledger.py` 覆盖。

## 台账规则

1. 每行必须给出 40 位提交 id、测试总项数、以及 `independence` 上限。
2. `independence` 只能是 `I0`–`I4` 之一；**I0/I1/I2 行不得出现 production/power 放行、`M6` 迁移判定或 release gate 变更类结论**——这类结论要求 `I3` 及以上（见 `docs/EXTERNAL_ANCHORS.md`），且提级须先补设施、再改 `MAX_GRADE`（当前 `I1`）。
3. 行一旦写入不得修改（只可追加）；需要更正时追加新行并注明 `supersedes`。
4. `gates` 列只能是 `NOT_RUN`（生产运行时门禁）或 `BLOCK`（发布门禁），本仓库当前两者都是这两值。
5. 行必须按提交祖先序排列（后一行的提交须包含前一行的提交），以此检出历史改写与插队。
6. 每行的提交里必须确有 `scripts/stage_gate.py`（行与提交内容绑定，防止追认伪造阶段）；`tests` 必须为正且单调不减。
7. 行数不得少于 12 行（`MIN_ROWS`），防止“只留好看的行”。
8. 台账不得落后超过 6 个提交（`MAX_LAG`），否则报 `ledger_stale`——防止“台账停在旧阶段”。

## 冻结记录

| stage | commit | tests | independence | gates | 说明 |
|---|---|---|---|---|---|
| stage-0.1-v3 | ee422804cc18cb09685f2b99c260d903fcfb8a14 | 262 | I1 | NOT_RUN/BLOCK | 证据锚定提交字节、必需注册表、固定根、production 读回 |
| stage-0.1-v4 | 7e39884e176850b0d2e4a2a2e0250b998f4f256a | 262 | I1 | NOT_RUN/BLOCK | 外部钉住、ref 包含、正文失败标记、时间窗 |
| stage-0.1-v5 | 37c568715227ca1066a1ca2871265771a8bc572c | 268 | I1 | NOT_RUN/BLOCK | tz 硬化、ref 形态与钉住、base/drift、git 硬化、RESULT 行 |
| stage-0.1-v6 | 8cbfcda4c1557ae2c7a6d0c4114e88254c3538b9 | 274 | I1 | NOT_RUN/BLOCK | 纯标准库 Ed25519 与签名 attestation |
| stage-0.1-v7 | fac9cb4ab0833e6a0229a1b01352d8d174cbdf49 | 283 | I1 | NOT_RUN/BLOCK | 复核者签名、RFC 8032 向量回归 |
| stage-0.1-v8 | 0252c17c99ed765f80ec336616b2d79af41c90cd | 290 | I1 | NOT_RUN/BLOCK | 小阶点/单位元伪造修复、动态 CHECKS RUN |
| stage-0.1-v9 | 461d3795cb44a4686cb53f015fa2ddf318d53b37 | 294 | I1 | NOT_RUN/BLOCK | production 证据提交字节绑定与显式错误码 |
| stage-0.1-v10 | 58d02a9af58dc3170c4c6f53b7d45ab1f5758aa2 | 300 | I1 | NOT_RUN/BLOCK | 可机检阶段台账与证据上限声明 |
| stage-0.1-v11 | 4ed9d8b4e6902c3ef60ddf0bbe2f65bb193363bb | 301 | I1 | NOT_RUN/BLOCK | 台账入主链与祖先序校验 |
| stage-0.1-v12 | 2c0403dc6a866e6a94a3e688488f1d5ff2fe4d8c | 316 | I1 | NOT_RUN/BLOCK | 等级上限 I1、措辞归一化、22 分支覆盖 |
| stage-0.1-v13 | c7ce8a47c8afd23c73a0d29ae2b1d4f4b3179c18 | 319 | I1 | NOT_RUN/BLOCK | 台账行与提交产物绑定、测试数单调 |
| stage-0.1-v14 | e4dc23ee7e845387ad9864707935f87ac5294d6c | 323 | I1 | NOT_RUN/BLOCK | 全文档越界声明扫描与撤词检测 |
| stage-0.1-v15 | ec7d66021284fa2746d388fb2adb50fe072d9fae | 325 | I1 | NOT_RUN/BLOCK | 台账滞后检测 MAX_LAG=6 |
| stage-0.1-v16 | 537ee8ddeb4b00bdf8f76b05a5cd1cab44a7a89b | 328 | I1 | NOT_RUN/BLOCK | 外部锚清单与机检约束 |
| stage-0.1-v17 | 2c69ff0a7d3cc6324111ef05ba979a4c67f72752 | 333 | I1 | NOT_RUN/BLOCK | 组件级复核修复：真负例、fail-closed、复核台账 |
| stage-0.1-v18 | 9d7933b8fe8265dbcca431ff80d77639876d65a1 | 336 | I1 | NOT_RUN/BLOCK | 同形字折叠与行为级接线断言 |
| stage-0.1-v19 | e5cbe8ee2cca634c665a0f4cb3127fb0309a4319 | 338 | I1 | NOT_RUN/BLOCK | 复核签名与证明的域分离 |
| stage-0.1-v20 | a250e1ef7e6d6a443da84cedfedd83fd967a1699 | 341 | I1 | NOT_RUN/BLOCK | 阶段冻结说明与三节机检 |
| stage-0.2-v1 | 2bfd549bb3abb77a3e46f03135dd1fd6942bb713 | 345 | I1 | NOT_RUN/BLOCK | 同一主体复验 Docker 三条隔离路径与完整门禁；不提升证据等级 |
| stage-0.2-v2 | dce2ced23b34513cb3efdfb5d062dd6828e4630b | 350 | I1 | NOT_RUN/BLOCK | 按标识回读独立化；四矩阵及 Docker 两条接入路径 |
| stage-0.2-v3 | a4d69ecaff604b3f1bdad9351f765c6d22d0cf3d | 355 | I1 | NOT_RUN/BLOCK | 候选检索独立化，冻结排序与两条 Docker 对照 |
| stage-0.2-v4 | 14a795ca66ccc252b09f6a8ce2e73ceb7b4b872c | 358 | I1 | NOT_RUN/BLOCK | 写入幂等裁决隔离验收，三条 Docker 复验 |
| stage-0.2-v5 | ef0334dc3f974b2f57a605068f3d9c17cbce3123 | 362 | I1 | NOT_RUN/BLOCK | 治理与恢复方向独立化；文件事务在容器中实测 |
| stage-0.2-v6 | b14845f4987c022775a916d35641f527d8c9be51 | 364 | I1 | NOT_RUN/BLOCK | 主动取用核心解耦，冻结调用轨迹和容器实测 |
| stage-0.2-v7 | 404944e761ec48886d9f85585079817cfc961280 | 370 | I1 | NOT_RUN/BLOCK | 文件端口实测与共享实现行数机检 |
| stage-0.2-v8 | 63e3db5c6072fdd56148126fc16257be7a47b85b | 372 | I1 | NOT_RUN/BLOCK | 冻结旧入口与隔离能力覆盖对照 |
| stage-0.2-v9 | 2281e11580a8b2f37c56c193d96f9af826f16d98 | 375 | I1 | NOT_RUN/BLOCK | 版本绑定证明子集与容器复验 |
| stage-0.2-v10 | 0ea1bc313a90182e2edaa075c1b20b1924485904 | 378 | I1 | NOT_RUN/BLOCK | 授权节点核验态与容器复验 |
| stage-0.2-v11 | f4866e5ac78b2dfbd82bb5e4e8a75374d0015f9a | 381 | I1 | NOT_RUN/BLOCK | 授权来源出边投影及容器复验 |
| stage-0.2-v12 | 8fe5c3256ecba2f8d4e00111ded26040a201f93b | 384 | I1 | NOT_RUN/BLOCK | 授权双节点时间关系，三容器及四矩阵 |
| stage-0.2-v13 | 64a8bd2b89f3a0ed78cbf29518c3de10ed5b5b03 | 387 | I1 | NOT_RUN/BLOCK | 显式时点授权时间线及容器/四矩阵 |
| stage-0.2-v14 | de0e8a01cc5e2851a3f65fe23eac02c368253861 | 390 | I1 | NOT_RUN/BLOCK | 授权时间窗锚点及容器和四矩阵 |
| stage-0.2-v15 | 9732a0eaeca9814c4d7bffa6298e9d165903612f | 393 | I1 | NOT_RUN/BLOCK | 单节点时间检查与公开四矩阵 |
| stage-0.2-v16 | 617949909dc131ead74b6ae9857e52559f160754 | 397 | I1 | NOT_RUN/BLOCK | 受信单槽状态投影与容器四矩阵 |
| stage-0.2-v17 | d6d5af66fadefd6f307cdbb9555f7feed77b8e37 | 401 | I1 | NOT_RUN/BLOCK | 授权单槽状态事件追加与跨进程验收 |
| stage-0.2-v18 | 61125c806d971bb0fe49666112b230b64ff22669 | 404 | I1 | NOT_RUN/BLOCK | 单槽租约、到期边界及容器/四矩阵 |
| stage-0.2-v19 | b2bae6bd470b3fd13f43464656a4992b7404c6e8 | 407 | I1 | NOT_RUN/BLOCK | 授权节点证据审计与公开四矩阵 |
| stage-0.2-v20 | e5f886ff05f6fe5391e019189b3c6a580eef238f | 410 | I1 | NOT_RUN/BLOCK | 隔离授权路由建议与公开四矩阵 |
| stage-0.2-v21 | 9a6149e54e7cbe207cef0700f0603dbb51f1f0b9 | 413 | I1 | NOT_RUN/BLOCK | 公开条件查询与四矩阵复验 |
| stage-0.2-v22 | 798050f82ff044ab6f1fbfa94b8b245c54c08540 | 416 | I1 | NOT_RUN/BLOCK | 授权任务状态子集及公开四矩阵 |
| stage-0.2-v23 | 8fe0527562924c8336d5bdab5498a5675b0ed1e4 | 419 | I1 | NOT_RUN/BLOCK | 授权源区间回读及公开四矩阵 |
| stage-0.2-v24 | 9674eb1a382b4e1e8f6a3541b19920f508619249 | 422 | I1 | NOT_RUN/BLOCK | 文档章节定位闭环及公开四矩阵 |
| stage-0.2-v25 | 27dc7c2ff6cf3e2cdbec4c1fcf38d1dfa37d71e8 | 425 | I1 | NOT_RUN/BLOCK | 静态 Python 引用闭环与公开四矩阵 |
| stage-0.2-v26 | 201d3fa428124370211981e332ed1856419c3ed5 | 425 | I1 | NOT_RUN/BLOCK | 共享源版本闸门、四路 Docker 与交接 |
| stage-0.2-v27 | 99aae6afe772b85ba7b4d8ef34c39cf8d1a45228 | 428 | I1 | NOT_RUN/BLOCK | 授权近期窗口与公开四矩阵 |
| stage-0.2-v28 | 5f41556293819790a867c9553c07b336fdd6471f | 431 | I1 | NOT_RUN/BLOCK | 授权会话续接及公开四矩阵 |
| stage-0.2-v29 | 55d7406afd82fde21d3172a8a4c53a027ad92f22 | 434 | I1 | NOT_RUN/BLOCK | 显式条件依赖路径及公开四矩阵 |
| stage-0.2-v30 | 1f8d6c0638b79dddf58ac2b6139ee4f15f78f5ac | 437 | I1 | NOT_RUN/BLOCK | 显式保护检查及公开四矩阵 |
| stage-0.2-v31 | 93c3466f5e9f7982f693e19b1dc2c5e5cbb30518 | 440 | I1 | NOT_RUN/BLOCK | 授权目标列表与公开四矩阵 |
| stage-0.2-v32 | b4fed3b126224fb89b3a47370b9674bb2253619e | 443 | I1 | NOT_RUN/BLOCK | 授权派生谱系与公开四矩阵 |
| stage-0.2-v33 | 218e8d21ebb72eeea39fb337cb4dccde66378d0e | 446 | I1 | NOT_RUN/BLOCK | 授权条件历史与公开四矩阵 |
| stage-0.2-v34 | f1c1bddb994f3b5a4acfcf28074ac0d8ea3e61d7 | 449 | I1 | NOT_RUN/BLOCK | 授权裁决记录与公开四矩阵 |
| stage-0.2-v35 | 09e5142286e33c93a7792a8b22f17d407bf272d7 | 452 | I1 | NOT_RUN/BLOCK | 精确条件对照与公开四矩阵 |
| stage-0.2-v36 | c032efbe9b29ba16e49e539a0e9b3f5f80366f05 | 455 | I1 | NOT_RUN/BLOCK | 授权定位符清单与公开四矩阵 |
| stage-0.2-v37 | 0b3f0d0de5dad7bb0252337ca7cabe0d162fbebe | 458 | I1 | NOT_RUN/BLOCK | 长期未验证诊断与公开四矩阵 |
| stage-0.2-v38 | a79d16c33aa0a62154e751e3976fca589b563d95 | 461 | I1 | NOT_RUN/BLOCK | 主体画像与四路 Docker，本地验收；公开 CI 排队 |
| stage-0.2-v39 | ac2bc7f6fad06559b197d30381b9d2100c80fa05 | 464 | I1 | NOT_RUN/BLOCK | 五维状态卡与四路 Docker，本地验收 |
| stage-0.2-v40 | 7bfc76814c4d60ea7a8fd4817cbda0ab9c7d8cf3 | 467 | I1 | NOT_RUN/BLOCK | 样本校准差与四路 Docker，本地验收 |
| stage-0.2-v41 | 2b876b310dde0abfcc139c36ebb70d0a5e219e45 | 470 | I1 | NOT_RUN/BLOCK | 索引快照对照与四路 Docker，本地验收 |
| stage-0.2-v42 | a318bd89b753414d2ec6b6aa19ec5b38cf39453f | 473 | I1 | NOT_RUN/BLOCK | 理论声明核对与四路 Docker，本地验收 |
| stage-0.2-v43 | d6565a75a36559a5209bd35094917024f74cf369 | 476 | I1 | NOT_RUN/BLOCK | 心跳状态诊断与四路 Docker，本地验收 |
| stage-0.2-v44 | 6e8f2a77a78acf3083a277a4825b99e9c98446d3 | 479 | I1 | NOT_RUN/BLOCK | 事件摄取预演与四路 Docker，本地验收 |
| stage-0.2-v45 | 73c584917e769a85425bd818059bac6399ace70e | 482 | I1 | NOT_RUN/BLOCK | 失效传播预演与四路 Docker，本地验收 |
| stage-0.2-v46 | d0edb22be6c8b70d6e278a4acd0468a4c567bebe | 485 | I1 | NOT_RUN/BLOCK | 白箱回读与四路 Docker，本地验收 |
| stage-0.2-v47 | f4411c2cdf20685a4b4599ba02ea5c6085f0bfab | 488 | I1 | NOT_RUN/BLOCK | 洞察裁决率与四路 Docker，本地验收 |
| stage-0.2-v48 | 0327068c0fa6bda539bf11dd69d7806476a565bd | 491 | I1 | NOT_RUN/BLOCK | 预测反馈统计与四路 Docker，本地验收 |
| stage-0.2-v49 | 3ec5a98a5e1768a924ce3088f34a2dc69ed97eb3 | 494 | I1 | NOT_RUN/BLOCK | 提升预演与四路 Docker，本地验收 |


## 证据等级定义（与 SELF_ITERATION_VALIDATION.md §5 一致）

| 等级 | 含义 |
|---|---|
| I0 | 同一次会话、同一模型、同一上下文自评 |
| I1 | 不同上下文/不同模型复核，但**不执行**、不读原始字节 |
| I2 | 独立方在**自己的环境**执行门禁并核对提交字节 |
| I3 | 独立方使用**带外信任根**（签名注册表/CI 回执）复核 |
| I4 | 不同时间、不同组件、不同主体的延迟复现 |

## 当前边界声明（不得省略）

- 本仓库所有阶段门的 `PASS` 至多记 **I1**：`--trusted-key`、`--pin-*`、`--require-ref` 均来自**同一条命令行**，验证方与被验证方未分离；
- 因此 `PASS` **不得**用于 production/power 放行、`M6` 迁移判定、release gate 变更，也不得表述为“已独立验证”；
- 达到 I2 的必要条件：由独立方在其环境执行 `scripts/check_all.py` 并核对候选提交字节；
- 达到 I3 的必要条件：带外注册表或 CI 侧签名回执，且验证方不自行提供钉住值；
- 达到 I4 的必要条件：不同时间点、不同组件路径、不同主体的延迟复现，且三次结论一致。

## 已知共因风险

1. 全部复核与被复核对象由同一模型家族产生（共因失效风险）；
2. 测试与实现由同一方编写，变异体锚点也可能与实现同步漂移（已发生：`body`→`lowered_body`、`valid`→`attestation_valid` 撞车）；
3. 门禁脚本与被审仓库同仓同 PR，改动可同时触及两者；
4. 本机 `cryptography` oracle 交叉验证不进 CI，Verifier 互通性证据仅一次性。
| stage-0.2-v50 | 40afebdae640200d2438afd62b2016eb11ecfd62 | 497 | I1 | NOT_RUN/BLOCK | 六要素复核预演、44 项隔离覆盖及四路 Docker，本地验收 |
| stage-0.2-v51 | 8e3514068c14ae9be8e90fd93863991723daef91 | 497 | I1 | NOT_RUN/BLOCK | 五条主线证据交接，本地四路验收 |
| stage-0.2-v52 | 0089632268654975d46784324c05dd65ecac30c5 | 512 | I1 | NOT_RUN/BLOCK | PR #10 精确 head 的兼容矩阵与规格门禁，CI 四矩阵全通过 |
| stage-0.2-v53 | 13d53298cc28ab4b467a3594539aef01a587b21d | 562 | I1 | NOT_RUN/BLOCK | 日/会话桶召回迁移合并主线：README 索引冲突消解、0.11.4 设计包与 CCG 兼容边界入库、隔离验收快照重基线、规格树锁链接前序 |
| stage-0.2-v54 | 57f734a2cab0718bdf52b88a22095d8570ef62a9 | 565 | I1 | NOT_RUN/BLOCK | 能力三态表入仓（生成式文档 + 守漂移测试）；隔离验收快照重基线、规格树追链 |
| stage-0.2-v55 | 8158e2bffe31a0e0244da87cfa38d81a5c5561e0 | 565 | I1 | NOT_RUN/BLOCK | 19 项发布证据登记（C01–C10 + R01–R09 全 PASS，候选 8158e2b）；release_gate 两档 ELIGIBLE |
| stage-0.2-v56 | c558fce93a4938119557ee3806097818f88070f0 | 568 | I1 | NOT_RUN/BLOCK | 新增 CLI 入口（init/write/read/status）与端到端测试、QUICKSTART；runtime_ready 仍未置 1 |
| stage-0.2-v57 | 3697196670ff0cba430c349795a0e8734985bc9b | 579 | I1 | NOT_RUN/BLOCK | 按外部测评修正 CLI 拒绝路径（退出码+error_code）、补 durability 错误分支 9 例、README 完整克隆说明、RECOVERY 差异记录 |
| stage-0.2-v58 | 1293689cfaaa39b9824bd10572f42685b6a3f990 | 584 | I1 | NOT_RUN/BLOCK | 新增 stdio MCP adapter（memory_write/memory_read/memory_status）、共享请求构造 surface；CLI 与 MCP 共用同一构造 |
| stage-0.2-v59 | f8e9720cbb9a5d02569a50fc7874beeeb8dd2c8c | 584 | I1 | NOT_RUN/BLOCK | 台账锚定 main 提交（v58 锚在未合并分支尖端，合并裁判下 stale）；MCP adapter 在本分支 |
| stage-0.2-v60 | c8a0d31d81379b4bc75721523679aa719138b34d | 589 | I1 | NOT_RUN/BLOCK | 按 MCP 复测修 P0（批量/标量打死进程）、P1（截断显式声明）、P2（错误码归一）、P3（文档登记）；台账行锚定 main |
| stage-0.2-v61 | c5b56211b10853a2626b0946711057787acbef61 | 591 | I1 | NOT_RUN/BLOCK | MCP: memory_get（全文读回）、单帧 262144 字节上限、未知入参键拒绝；官方 Python SDK 握手实测记录写入 MCP.md；行锚定 main |
| stage-0.2-v62 | e80f9d6605a7de7526b1b473805f5d9a6b5a2c54 | 657 | I1 | NOT_RUN/BLOCK | 关闭 1.0 复核六项：meta 摘要入判据、index 入判据并给 refresh-index、CLI 也守 store_ready、孤儿按租户、链接标记不给计数、status 不凭空建目录 |
| stage-0.2-v63 | f2420c7e481445d6ac6cf789e3ecd9965b7cceb6 | 689 | I1 | NOT_RUN/BLOCK | #71 身份核验提案与合成反例，主分支四矩阵通过，未接真实认证 |
| stage-0.2-v64 | 29eb2365bff24e345a25a4a5563ff4c1c53d54aa | 694 | I1 | NOT_RUN/BLOCK | #73 审计链异常阻断内容读写，主分支四矩阵通过，限合成影子库 |
| stage-0.2-v65 | c002520d9ecedd0e9ac7b0c1df53f1e6480188b3 | 703 | I1 | NOT_RUN/BLOCK | #74 宿主绑定的只读入口，主分支四矩阵通过，使用合成会话 |
| stage-0.2-v66 | 6f7d13995cdf95e516d60abe80e96522888a9d8e | 714 | I1 | NOT_RUN/BLOCK | #75 单进程合成账号凭据与重放验证，主分支四矩阵通过 |
| stage-0.2-v67 | 074cea2b26c0d32bb74323638f9a1eed790930a3 | 728 | I1 | NOT_RUN/BLOCK | #76 合成画像签名确认、冻结与撤回，主分支四矩阵通过 |
| stage-0.2-v68 | 99bba522187630bddd188cf341321f71a8a5e1df | 740 | I1 | NOT_RUN/BLOCK | #77 共享宿主账号切换与队列隔离，主分支四矩阵通过 |
| stage-0.2-v69 | 994ac6b5a6cede7b75316fb5023b597085d529d6 | 748 | I1 | NOT_RUN/BLOCK | #78 来源身份绑定与旧回执重放，主分支四矩阵通过 |
| stage-0.2-v70 | 3490c48777616cdb97de497fb38bd0056c4c844a | 758 | I1 | NOT_RUN/BLOCK | #79 普通读取的定位符、排序与翻页隔离，主分支四矩阵通过 |
| stage-0.2-v71 | c29383b54cbd14395064ad806324be73799fe071 | 763 | I1 | NOT_RUN/BLOCK | #80 当前修订的时间范围和权限回归，主分支四矩阵通过 |
| stage-0.2-v72 | 87e40b04b8e839dc6954303154cbbd95b7c97c32 | 772 | I1 | NOT_RUN/BLOCK | #81 省略时间的创建重试复用首次时间，主分支四矩阵通过 |
| stage-0.2-v73 | d735766d1cbdd22ed2c34ef1f28b85e67cde159e | 781 | I1 | NOT_RUN/BLOCK | #82 可选整词检索与授权过滤，主分支四矩阵通过 |
| stage-0.2-v74 | bf3081f25400ccccf9b78c4b6f986bec96332273 | 801 | I1 | NOT_RUN/BLOCK | #69/#70 只读 MCP 入口与两次接入实测，主分支四矩阵通过 |
| stage-0.2-v75 | 9f3ea1c4f6f3e5f948e9c9e0448b6517846e562f | 867 | I0 | NOT_RUN/BLOCK | #88 初始合成原型，本地发现 867 项，专项 66 项通过。初次 PR 检查因依赖缺失和台账滞后失败，未接产品运行时 |
| stage-0.2-v76 | 9864355ceea7a280b93a1a8f0858923eaf3f2389 | 901 | I0 | NOT_RUN/BLOCK | #89 复用召回初检、优化 BM25 和合成库只读证据复核。同步 #88 后本地发现 901 项，两条 PR 的 100 项专项测试全部通过 |
| stage-0.2-v77 | a032f5db48b9577deb1814751c3459f08a434246 | 981 | I0 | NOT_RUN/BLOCK | #91 情境复核、按听众和用途检查整句、约定改期与有界追读。本地 Windows 运行 981 项，跳过 13 项。首次合并预检时台账落后 7 个提交，本行补记已测候选 |
| stage-0.2-v78 | 571c1b170171ba8394282db9d06e99cd8a674fda | 1062 | I0 | NOT_RUN/BLOCK | 内核与插件、工作台和合成复跑。本地 Windows 十步通过，发现 1062 项，跳过 13 项。单人预览，未做生产验收 |
| stage-0.2-v79 | f23ed884cd04adbd10ab8dcbd5c0a33b5960d2ab | 1110 | I0 | NOT_RUN/BLOCK | 记忆演化六项和本地工作台。首轮发现 1110 项，台账与新增测试摘要待同步。专项 111 项和浏览器 26 项通过，限合成资料 |
| stage-0.2-v80 | db265f5aaa1f2529275fe20bf5ec0453e01ac80e | 1121 | I0 | NOT_RUN/BLOCK | 记忆演化六项、首页待复核与安装包复跑。Windows 十步通过，发现 1121 项，跳过 13 项。合成预算 1200 组、400 张图、浏览器 29 项。未做生产验收 |
| stage-0.2-v81 | f76e613d642898e4ebb22429fb48ca12e50e796c | 1121 | I0 | NOT_RUN/BLOCK | #93 首次草稿候选。同名条目标批次，Windows 本机十步通过，跳过 13 项。推送和拉取请求各五项通过，含 Linux 和 Windows 矩阵。未做生产验收 |
| stage-0.2-v82 | 1b4086bd752fafec96ea9c2e3f777b00d5dafd17 | 1123 | I0 | NOT_RUN/BLOCK | #93 补充中文改期、称呼与易混淆对照。Windows 本机十步通过，跳过 13 项。浏览器 30 项，部件组合 24 项，推送和拉取请求各五项通过。未做生产验收 |
| stage-0.2-v83 | 4678808ae4a2ae49deede1712b7abb7c29ccde34 | 1126 | I0 | NOT_RUN/BLOCK | #93 原文按列交付与逐次用量。Windows 本机十步通过，跳过 13 项。安装包 768 次原文交付与浏览器 31 项通过。推送和拉取请求各五项通过，未做生产验收 |
| stage-0.2-v84 | 2002baaa1051908226344b59a0fbabe8ef5f1d86 | 1166 | I0 | NOT_RUN/BLOCK | 联系人关系网首轮。Windows 本机十步通过，发现 1166 项，跳过 13 项。安装包通过 59 个联系人命令进程及 42 项浏览器测试，未做生产验收 |
| stage-0.2-v85 | 1915d6a12a50227e6d69b3992759fb4bb81bd73f | 1170 | I0 | NOT_RUN/BLOCK | #94 首轮草稿。原文变化后重选共同依据，保留回看时的人物选择。Windows 本机十步通过，跳过 13 项。安装包联系人 59 个命令进程和浏览器 45 项通过。未做生产验收 |
| stage-0.2-v86 | e8c1a703be6bb8c3685ebdfba10459657a83c0a8 | 1170 | I0 | NOT_RUN/BLOCK | #94 历史范围重选。本机 Windows 十步通过，跳过 13 项。推送和拉取请求各五项成功，Ubuntu 各运行全部测试，Windows 各跳过 5 项，安装包浏览器 46 项通过。未做生产验收 |
| stage-0.2-v87 | 8404896f96289daae2a42dadb1c47522d23b47d3 | 1198 | I0 | NOT_RUN/BLOCK | 人物经历树。Windows 本机十步通过，发现 1198 项，跳过 13 项。安装包经历复核 97 个命令进程、27 次提交和 63 项浏览器测试通过。仅合成资料，未做生产验收 |
| stage-0.2-v88 | b08bc6d415292c2c85c1df3a17538504e0e7bb20 | 1216 | I0 | NOT_RUN/BLOCK | 灵枢 1.0 试行版。Windows 本机十步通过，跳过 13 项。候选安装包通过 78 项浏览器测试及阅读、演化、关系网与经历树合成复核。未做生产验收 |
| stage-0.2-v89 | 3cbf7b44afc0a0b39043563575bc538cafbd7c60 | 1216 | I0 | NOT_RUN/BLOCK | #96 补记回归。推送与拉取请求各五项通过。Ubuntu 两版本各跳过无显示器的 1 项，Windows 两版本各跳过 5 项，安装包浏览器 79 项通过。未做生产验收 |
| stage-0.2-v90 | 3be447627660deb00f2d6f78bce33e6ef36a6564 | 1216 | I0 | NOT_RUN/BLOCK | 灵枢 1.0 试行版合入主分支。Ubuntu 两组零跳过，Windows 两组各跳过 5 项，安装包浏览器 81 项通过。#90 初次试合并触发台账滞后 7 次提交，补录本次主分支实测，不调整阈值。未做生产验收 |
| stage-0.2-v91 | cbc912fea1e9567747dbd64966033c79287fc7d8 | 1219 | I0 | NOT_RUN/BLOCK | #90 只读复核。推送和拉取请求各五项通过。Ubuntu 各运行全部用例，Windows 各跳过 5 项，安装包浏览器 81 项通过。本机补齐可选依赖后跳过 13 项。四千组对照额外替换从 42 条降为 0，回读字节数未必下降。未做生产验收 |
| stage-0.2-v92 | 5f4c9b562800821ac7fb7f51787cfad9f83126f9 | 1229 | I0 | NOT_RUN/BLOCK | #97 本机状态清单。Ubuntu 各运行全部用例，托管 Windows 各跳过 5 项，安装包浏览器 81 项通过。两个临时库核对 51 个运行文件，强制纳入的对象被拒。本机 Windows 十步通过，跳过 13 项。未做生产验收 |
| stage-0.2-v93 | bdad79d500d3f4910ab07fcaec2c90fcc12ed478 | 1240 | I0 | NOT_RUN/BLOCK | #98 将分层检查接入总门禁，索引迁移回放通过。Ubuntu 各运行全部用例，托管 Windows 各跳过 5 项，安装包浏览器 81 项通过。本机 Windows 11 步通过，跳过 13 项。未做生产验收 |
| stage-0.2-v94 | bac9fb1e7c710b297738d9877f6234d02dbb29df | 1240 | I0 | NOT_RUN/BLOCK | #99 工作台三语内置文案。推送与拉取请求各五项通过，Ubuntu 各运行全部用例，Windows 各跳过 5 项，安装包浏览器 86 项通过。默认页面仍为中文，未做生产验收 |
| stage-0.2-v95 | a29f66a66202d3149dd640e4eb482e3d2a1e79f9 | 1261 | I0 | NOT_RUN/BLOCK | #100 分开交付原件和派生证据，新增 21 项验证。推送与拉取请求各五项通过，Ubuntu 各运行全部用例，Windows 各跳过 5 项，安装包浏览器 86 项通过。外部孪生题库与生产运行时未验收 |
| stage-0.2-v96 | a82935c825f6313da9588796ef806e95854819a8 | 1262 | I0 | NOT_RUN/BLOCK | #101 画像复核的 144 项合成场景。推送及拉取请求各五项通过，Ubuntu 全部执行，Windows 各跳过 5 项，工作台 86 项通过。生产宿主未验收 |
| stage-0.2-v97 | e655a5e830ac99bd8c4818270c1b5db173a83152 | 1294 | I0 | NOT_RUN/BLOCK | #103 临时偏好、成组争议、来源去重与中文检索。主分支五项检查通过，Ubuntu 两版各执行全部用例，Windows 两版各跳过 5 项，工作台浏览器 90 项通过。未做生产验收 |
| stage-0.2-v98 | 616783346157aad6409cbc6a88310688035799c8 | 1314 | I0 | NOT_RUN/BLOCK | #104 统一分类目录、筛选与常用检索。主分支五项检查通过，Ubuntu 两版各执行全部用例，Windows 两版各跳过 5 项，安装包工作台浏览器 96 项通过。未做生产验收 |
| stage-0.2-v99 | e224dbe4e708b411c47feea81faccf45a85ecd1c | 1336 | I0 | NOT_RUN/BLOCK | #105 来源笔记、会话书签和续接单。合并时主分支五项通过，Ubuntu 两版各执行全部用例，Windows 两版各跳过 5 项，工作台 104 项通过。后续 dev3 标签复核暴露 MCP 产品版本未同步，四组各失败 1 项，未创建 dev3 预发行版。未做生产验收 |
| stage-0.2-v100 | 777a3841a0782ef6906130ad64fb1661919c555a | 1336 | I0 | NOT_RUN/BLOCK | #106 试测版功能整理与 MCP 版本校验。dev4 主分支和标签各五项检查通过，Ubuntu 两版各执行全部用例，Windows 两版各跳过 5 项，工作台 104 项通过。未做生产验收 |
| stage-0.2-v101 | a1622d5f41c8e310fb77297ad77cbfd8af080597 | 1346 | I0 | NOT_RUN/BLOCK | Codex 同库只读试验与查询路径六要素。本机 Windows 运行规格门禁，13 项平台跳过，浏览器 104 项通过。Linux 两版各补验 108 项。记录实测中漏查与不可推断的边界，未做生产验收 |
| stage-0.2-v102 | d64ee69412e5b90c588627b37c8018ce1e5ff0b6 | 1346 | I0 | NOT_RUN/BLOCK | 两轮六组 Codex 交接。Windows 三版各跳过 13 项，Linux 两版各执行全部用例。两平台各通过安装包浏览器 104 项。此后在回放中发现跨列连线遮挡，另补回归。未做生产验收 |
| stage-0.2-v103 | ac19ffca8cdf26487369bae9d343589f53e1fe30 | 1346 | I0 | NOT_RUN/BLOCK | 复核前版交接与画布。Windows 三版各跳过 13 项，Linux 两版全跑，两个平台各通过 105 项安装后浏览器用例。远端五项通过，Windows 各跳过 5 项。未做生产验收 |
| stage-0.2-v104 | 80b4a3b07d6f20489e5ed5c627c15ad1db47b49c | 1362 | I0 | NOT_RUN/BLOCK | 交接核对单与引用复核。Windows 三版各跳过 13 项，Linux 两版全跑，两个平台各通过 109 项安装后浏览器用例。远端五项通过，Windows 各跳过 5 项。未做生产验收 |
| stage-0.2-v105 | 6de14f87125252aa3e7d6056e06d03645803f7a9 | 1385 | I0 | NOT_RUN/BLOCK | 计划日历、工作树和交接表。Windows 三版各跳过 13 项，Linux 两版全跑，两平台各通过 119 项安装后浏览器用例。远端五项通过，Windows 各跳过 5 项。未做生产验收 |
| stage-0.2-v106 | a73e78a816f77adc4c6517bf4b11218bf610acda | 1428 | I0 | NOT_RUN/BLOCK | 工作记忆和经历核对。本机 Windows 三版各跳过 13 项，Linux 两版全跑，两平台各通过 128 项安装后浏览器用例。远端五项通过，Windows 两版各跳过 5 项。经历署名未作身份认证，未做生产验收 |
| stage-0.2-v110 | 0a5d7699d54745c6a65f5488d746fdabae9544a1 | 1541 | I0 | NOT_RUN/BLOCK | 连续想起、显式查证、事件关系与可选搜索热度。Windows 3.12 总门禁通过，跳过 16 项。未做生产验收 |
| stage-0.2-v112 | 181c9c04c12853cdb14f91a120fe8944020b383a | 1548 | I0 | NOT_RUN/BLOCK | #112 显式追问的可选核对提示。主线运行 50326257462 五项通过。Python 3.13 的 Ubuntu 测试全跑，Windows 跳过 7 项。未做生产验收 |
| stage-0.2-v113 | 0d9f7134a14f9229c40cd875576de9e98d34ecc1 | 1568 | I0 | NOT_RUN/BLOCK | #113 分层对话窗口、日期核对与现场回退。主线运行 50414547102 五项通过。本机 Windows 3.12 总门禁跳过 16 项。未做生产验收 |
| stage-0.2-v117 | 64eb265906dec85968f1bd668588e48c6974a2bb | 1603 | I0 | NOT_RUN/BLOCK | #117 统一工作台账本入口、文件锁与旧单人原件预检导入。本机 Windows 3.12 完整门禁通过，跳过 27 项。独立安装后两种 MCP 入口读回同一合成原件。未做生产验收 |
| stage-0.2-v119 | 3134e53446872f2151c7f351cae8370e32dfebac | 1613 | I0 | NOT_RUN/BLOCK | #119 复核资格共用与严格查证。Windows 本地跳过 27 项，分支与合并预检十项通过。仅绑定合成宿主，未做生产身份认证 |
| stage-0.2-v127 | 472f543452d89b1b59e6fab36d70968906d4a233 | 1620 | I0 | NOT_RUN/BLOCK | #127 显式查证按角色与跨日线索补证。Windows 本机跳过 27 项，分支和合并预检十项通过。未做生产验收 |
| stage-0.2-v129 | d74e65582666eb9314c2177978bd0c3cf104a239 | 1630 | I0 | NOT_RUN/BLOCK | #129 旧会话只读迁移预检、材料回放与 2.2 接入。Windows 本机跳过 27 项，十项检查通过。未做生产验收 |
| stage-0.2-v131 | aeca0c9a9ed9c78d1d213643ad7f3b766229c616 | 1635 | I0 | NOT_RUN/BLOCK | #131 原生工具分派、会话注销及撤权。Windows 本地跳过 26 项，另有五项 Node 调度测试通过。未做生产验收 |
| stage-0.2-v134 | 6ae43cf09fa64322763c76d48737539bf4d32658 | 1646 | I0 | NOT_RUN/BLOCK | #134 旧认知图只读核对、跨片定位与权限对照。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v135 | d2c07a51a91deced30a22f24544e56008b58c908 | 1656 | I0 | NOT_RUN/BLOCK | #135 旧图隔离试迁和回退。Windows 本机跳过 26 项，浏览器 139 项通过。未做生产验收 |
| stage-0.2-v137 | 1bcc3834b39baebe5f99c69545176d3ca7a0c8d7 | 1670 | I0 | NOT_RUN/BLOCK | #137 身份与当前读取资格对齐。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v139 | eb35dc8335249e2f693ddd704426084af8d020bd | 1684 | I0 | NOT_RUN/BLOCK | #139 原件编目、同义候选与旧标签预览。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v141 | 622e7add38064124024f0844e3aadcd7c0322f86 | 1698 | I0 | NOT_RUN/BLOCK | #141 受管会话联想与知识原件只读预检。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v143 | 3f5be15bf712cc6996ebb6d33b418c1c2dbb8fec | 1706 | I0 | NOT_RUN/BLOCK | #143 双库原件与结构对照、亲属归属。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v144 | bf1bfa962a7104ac474bc5f84ee43193fe9e8422 | 1711 | I0 | NOT_RUN/BLOCK | #144 中文复合问句查证与原文定位。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v145 | 6a4cee71bdf28d5c4e84ebfc64d5bd876db26b81 | 1713 | I0 | NOT_RUN/BLOCK | #145 DSH 独立开库与桌面历史连续性核对。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v147 | f786fbe409b9e5eb0ae999442bf18715afc07228 | 1723 | I0 | NOT_RUN/BLOCK | #147 本机消息完整性与会话交付，另有 140 项浏览器用例通过。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v148 | 8d9c49d667ecbcd9371a0c528ab15201666a2b04 | 1728 | I0 | NOT_RUN/BLOCK | #148 本机写入、流式审计与内核依据复核，事务共享实现 498 行。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v150 | 9c72c3e850b9d904d2e89a4d68863606f0d7a6fb | 1732 | I0 | NOT_RUN/BLOCK | #150 分层调阅与阅读路径说明，复核原件、预算和回执边界。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v151 | dfb813bb9e654faf9cf1a878068f2753c40e8719 | 1736 | I0 | NOT_RUN/BLOCK | #151 八个写入入口共用持有人提交与重试核对，594 次合成提交结果一致。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v152 | 3115cb3ed236603ef427dcf3e4c5fad261f6026c | 1739 | I0 | NOT_RUN/BLOCK | #152 目录与摘录独立装配，离线检索两组共 1,428 次回放结果一致。Windows 本机跳过 26 项，十项检查通过。未做生产验收 |
| stage-0.2-v153 | 45d39a581f1dd2fb927347581cd8d4164147a192 | 1742 | I0 | NOT_RUN/BLOCK | #153 人物经历与关系装配分开，未知动作拒绝执行。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v154 | cb5ef062f6e6a4f4b71e43ec1e090dd2723b991e | 1746 | I0 | NOT_RUN/BLOCK | #154 便携技能可独立重放，技能待办只按本次可读视图复核。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v155 | a0b4f8d84a650a599c1f83f15daf0ad072b200de | 1751 | I0 | NOT_RUN/BLOCK | #155 单条反馈只计算本次所需下界，复核外接评分和更正候选。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v156 | aaabe87caf9b1d91e83bb9b4c38f87a6c009844a | 1753 | I0 | NOT_RUN/BLOCK | #156 主包函数四项说明回归，核对 DSH 授权和检索语义。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v157 | 5f9d2353b714d6ceaac54a1ad69e740d96dde4fe | 1757 | I0 | NOT_RUN/BLOCK | #157 DSH 工具传输独立，工具表与写入开关一致。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v158 | 7e13279d739c1460b6dd1e5b7be76f35b5826dc3 | 1757 | I0 | NOT_RUN/BLOCK | #158 DSH 会话关闭只执行一次，装配失败时归还已取得的资源。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v159 | fd5ee87c712d65eee6a0b2cbd49b11525243ab0a | 1760 | I0 | NOT_RUN/BLOCK | #159 分开受管通道与静态写入，复核读取权限、索引和续页。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v160 | 167302199524cfce87e46d9fa68ffb41aafe87e4 | 1761 | I0 | NOT_RUN/BLOCK | #160 工作台按需载入页面，单页资源不可用时保留导航。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v161 | 68a9391b22f0342cc534e6e2f6ead9f614fbba39 | 1761 | I0 | NOT_RUN/BLOCK | #161 等待回执时保护原面板，按表单和输入轮次撤下过期日期建议。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v162 | 64b444fc39d9e0f987dafe3295f7bb80651a679f | 1761 | I0 | NOT_RUN/BLOCK | #162 工作台按快照清理同名索引，成组分页并保留空结果提示。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v163 | a3ab2a4a9cb3abfb4f6ea574da929947557d2e48 | 1765 | I0 | NOT_RUN/BLOCK | #163 工作台练习限定专用内存库，常用操作按需装配并清理旧反馈凭条。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v164 | 23a54dd9fdace2b0d05d5c83e016e48c57251f37 | 1770 | I0 | NOT_RUN/BLOCK | #164 工作台共用一个写入预检版本，文件库在锁内独立复核内容和回执。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v165 | 90bfa0d6d2a880cbc343c30d3ede1021765d006f | 1773 | I0 | NOT_RUN/BLOCK | #165 日程读取分开当前视图与七项预告字段，按同一表检查动作和参数。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v166 | ea1ff97034eac4a9f0815ff0e9a1e8d895ffa6b9 | 1779 | I0 | NOT_RUN/BLOCK | #166 插件通过内核取得登记时刻和版本提示，练习初始化核对连续回执。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v167 | bf4e4064c349af4ff2bfdeb8df49dff9cef986da | 1779 | I0 | NOT_RUN/BLOCK | #167 依据图布局与试算脱离页面，按需加载。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v168 | 49a3869212f88cec415a684425619983158cd228 | 1779 | I0 | NOT_RUN/BLOCK | #168 目录和笔记只缩写可区分的编号，编目详情保留完整编号。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v169 | f174dca64bee3cd7db4fd0e0054ca115a3c6b175 | 1779 | I0 | NOT_RUN/BLOCK | #169 笔记和编目保留回执编号，列表等待新草稿关闭。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v170 | 3d55b2a28d337c5de6c9fb91059bebaacc9c6296 | 1783 | I0 | NOT_RUN/BLOCK | #170 执行人姓名边界与否定复核，合成题型能随仓复跑。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v171 | b0c00eeb6bd8d3867223b15c412f2514c9d94ca4 | 1783 | I0 | NOT_RUN/BLOCK | #171 关系图、分行和详情统一同名人物的辨认编号。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v172 | c6f0d6e6577c0ff564388a648e7ac22f63245f4c | 1785 | I0 | NOT_RUN/BLOCK | #172 查证用途中明确的否认优先于同条编目补充。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v173 | b980f22e28c25963b32833d7b26973d2de12f3fd | 1786 | I0 | NOT_RUN/BLOCK | #173 人物与经历表单复用原操作编号，按原版本重取回执。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v174 | 64b0bc5b0317fab61be1e1262cd13c25db782e1d | 1789 | I0 | NOT_RUN/BLOCK | #174 并发提交时核对版本、回执和原登记时刻。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v175 | 90aca8d5bb1a7fa4076a04d9ef4a53422dea7347 | 1789 | I0 | NOT_RUN/BLOCK | #175 统一人物经历树和关系图的姓名标注。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v176 | 32de362155bb864ab1db8184e32a14ef3b7b60bd | 1789 | I0 | NOT_RUN/BLOCK | #176 保护复核换页后的草稿并绑定原配置。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v177 | 73bcbb4e62a2e19eff96a967c4d9522cf14b4c04 | 1789 | I0 | NOT_RUN/BLOCK | #177 核对工作台脚本依赖与前端和会话脚本注释。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v178 | ca8a5f164f3472f0989a22247c336856b4e2dace | 1791 | I0 | NOT_RUN/BLOCK | #178 按持有人明确动作装入工作流插件。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v179 | fcb4926248eccd43fbc81aa6e9f7b59e79abf4df | 1792 | I0 | NOT_RUN/BLOCK | #179 核对 DSH 多范围编目检索与撤回，并区分现行入口与旧契约。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v181 | 07ecf89b5d7f8f1c855ef48f4e364f11c89204d0 | 1793 | I0 | NOT_RUN/BLOCK | #181 按安装清单核对说明，独立加载日期判据。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v182 | c6ac8da05c47f78135c0402fb97aba9e9d9518da | 1798 | I0 | NOT_RUN/BLOCK | #182 双版本静态分派盘点，本机含两版旧树，CI 未提供旧源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v183 | d3894e939d803e7cf1cb5c0070265e8499a7a1fe | 1804 | I0 | NOT_RUN/BLOCK | #183 冻结副本只读复验，CI 缺外部旧树时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v184 | 24e53bb62627a473e13d2bc1f414e3fbe90c62fc | 1811 | I0 | NOT_RUN/BLOCK | #184 受管身份映射、保护复核和持久版本，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v185 | 2dc8b11ad27a6fea8fc4d367242fdc1b6d8f17bd | 1818 | I0 | NOT_RUN/BLOCK | #185 旧操作历史和撤回复核，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v186 | ceedb6c3f846a83c8bcf4d15e4f60a67e4ab567b | 1825 | I0 | NOT_RUN/BLOCK | #186 冻结副本关系和撤回影响复核，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v187 | 63dd3598e1a5c3667b65e73cebc08952e24727da | 1836 | I0 | NOT_RUN/BLOCK | #187 授权小批导入、转述查证和撤回，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v188 | 3265dae702399889b51bd37774837fbce498f436 | 1839 | I0 | NOT_RUN/BLOCK | #188 转载查证的五种旧读请求与隔离试接，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v189 | 56b272c9f1e2d2638f1a696d17e6b05faf599d65 | 1846 | I0 | NOT_RUN/BLOCK | #189 原版身份缺键和首批日志的外部核对，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v192 | 99a99c31dacfd428423bf1ef941489fd05b00c45 | 1852 | I0 | NOT_RUN/BLOCK | #192 旧伴随文件、演化状态与冻结投影分列，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v196 | b11a11b3c957822a8d1c87f01e87f98d7024267c | 1857 | I0 | NOT_RUN/BLOCK | #196 受管授权容量、撤权余量和双端交付核对，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v197 | b520976ceed5a4c18c7e15226dad2cbfc6972071 | 1863 | I0 | NOT_RUN/BLOCK | #197 受管读取隔离回执损坏及首批不符，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v198 | 636825a96a195b9f291973504625c0176676d858 | 1869 | I0 | NOT_RUN/BLOCK | #198 全量复验、身份材料分流与逐字段导入前提核对，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v199 | 4194b9c0f35c22978b5a6b7f90a61ae936809e7c | 1874 | I0 | NOT_RUN/BLOCK | #199 自选核对会话与日期预览的重复次数和归档同号，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v200 | b038867e82d25e2277c0e33ff9aa01ded6c74052 | 1879 | I0 | NOT_RUN/BLOCK | #200 迁入中断恢复、结案、后续操作和容量复核，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v201 | 26ba04677e2fa2c0e332f6d49eac45a448390d91 | 1883 | I0 | NOT_RUN/BLOCK | #201 对齐冻结历史材料、同号增写和撤回缺口，CI 无双版本源码时另跳过 1 项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v202 | 517266a7be90b048a1361e7033b80bf7baef24c2 | 1887 | I0 | NOT_RUN/BLOCK | #202 受管连接逐轮复核原件和读者后复用已验账本解析。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v203 | 24a897a6cf1272ab16ff5818ba75e190d3db2325 | 1887 | I0 | NOT_RUN/BLOCK | #203 十二项切换条件与临时宿主回退演练。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v204 | aaabc5bfd05963929814a85cfbeff3485966e39a | 1901 | I0 | NOT_RUN/BLOCK | #204 未归属会话和原生带身份写入的独立来源核对。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v205 | 0f09ee044c3c241ce4df11322f6f26fe27d0c702 | 1907 | I0 | NOT_RUN/BLOCK | #205 冻结副本核对文档和代码引用的区间与标记，仅查看表头。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v206 | e5870122e2565ebc9763aab9e3830a9e8dd92995 | 1914 | I0 | NOT_RUN/BLOCK | #206 首批后逐笔交接，新写入后不再复用预演。非特权 Linux 另验 181 项并补跑 Windows 跳过项。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v207 | 0378bcfea10f09c0ff044f9d943306ece8e8ce82 | 1917 | I0 | NOT_RUN/BLOCK | #207 分开核对宿主的无会话占位、查询选择符与明示会话，复核旧宿主写入入口。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v208 | 52686fbe6f0d9ae8458d5044363d78f8d34f9fc9 | 1917 | I0 | NOT_RUN/BLOCK | #208 同范围的延迟刷新保留编辑控件，换范围不沿用未提交的搜索词。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v209 | 5b20503deb2bbc3e7e3edf1b27c49ebeeb8418ff | 1922 | I0 | NOT_RUN/BLOCK | #209 交错核对两份完整副本，分开记录仅清单差异、内容变化与不可核验的状态。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v210 | c18a07bdb4d2a5d1ebe080d76e0d8f5e6f46af09 | 1925 | I0 | NOT_RUN/BLOCK | #210 分侧汇总同号不同预览与回收站交集。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v211 | 6e39f2e82cdeae41b7c9293967313163428d5c43 | 1932 | I0 | NOT_RUN/BLOCK | #211 受管记录按身份读写、逐版审阅和撤回。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v212 | 599c8d19aa8aad35717795c376a0d1ae550309ba | 1942 | I0 | NOT_RUN/BLOCK | #212 受管旧件分批迁入、未验证交付和回退。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v213 | dd434bcbfa76d211db19427703ed9c1e0698e2ad | 1947 | I0 | NOT_RUN/BLOCK | #213 DSH 受管读写与主动调阅分开。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v214 | cb30bf45db413b9337aff03b1cc7d6b57be71360 | 1952 | I0 | NOT_RUN/BLOCK | #214 按状态筛选与授权重建索引。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v215 | 988d5c28257ddcc30e35714a7d96bddac3424415 | 1955 | I0 | NOT_RUN/BLOCK | #215 独立受管工作台按身份查阅、核准、订正和撤回。Windows 本机跳过 14 项，十项检查通过。未做生产验收 |
| stage-0.2-v216 | 20085b4cfb9c181689aae62f9357dc7be00e8368 | 1963 | I0 | NOT_RUN/BLOCK | #216 缺失旧归属时保留原值，按逐件现时许可和核验状态限制可读会话。Windows 本机跳过 14 项，全仓规格检查通过。未做生产验收 |
| stage-0.2-v217 | f1958c5be73ebb0348fc804016bf463ecead1f47 | 1970 | I0 | NOT_RUN/BLOCK | 整合 #193、#194、#195，复核否定查证、日记、改期、旧图数值、调用和初始化。Windows 发现 1970 项，涉及的六个测试文件 84 项通过。未做生产验收 |
| stage-0.2-v218 | 7ea58b7289e85150dfe573f1df22383e9e0eef5e | 1973 | I0 | NOT_RUN/BLOCK | #217 复查否定查证、保留被拒改期的原约，日记分列时间倒序。Windows 发现 1973 项，跳过的 14 项均在 Linux 通过。未做生产验收 |
| stage-0.2-v219 | 8875f81d70b75a520d7536149af4ca534dfbda46 | 1983 | I0 | NOT_RUN/BLOCK | 整合 #218、#219、#220，检查旧事件身份与限制、改名副本和紧急停用。Windows 发现 1983 项，涉及的四个测试文件 49 项通过。未做生产验收 |
| stage-0.2-v220 | e6e22ab34a66691e51f1e9286ea3260f0b089f68 | 1985 | I0 | NOT_RUN/BLOCK | #221、#222 补验授权槽恢复与中途换版后暂存件占位。Windows 发现 1985 项，相关四个文件 51 项通过。仅隔离演练，未做生产验收 |
| stage-0.2-v221 | 104b2654f2f56c456e54621f92f6c7b8d6009e0c | 1986 | I0 | NOT_RUN/BLOCK | #219 盘点和两条导入路径共用临时文件名判断。Windows 发现 1986 项，相关五个文件 58 项及附件对照 56 项通过。未做生产验收 |
| stage-0.2-v222 | 07b63a67be61071b4a7415128e6449c33ec97603 | 1994 | I0 | NOT_RUN/BLOCK | 按明确名单保管原件，区分旧增写会话占位和身份冲突，核对标题、续跑与落库复查。Windows 发现 1994 项，迁入专项 33 项通过。仅合成隔离试验，未做生产验收 |
| stage-0.2-v223 | 78868e0046c236b22098bc2f746ad96dfbade897 | 1998 | I0 | NOT_RUN/BLOCK | 安装 DSH 受管接入，按智能体绑定范围、已核原件调阅、人工复核与卸载。Windows 发现 1998 项，DSH 调度 24 项通过。仅隔离宿主与合成资料，未接日常配置或做生产验收 |
| stage-0.2-v224 | 75484c02a7b7883c0674780aecb4a5a02e7058e4 | 2002 | I0 | NOT_RUN/BLOCK | 双副本按外置名单标注已知新增，保留全部差异、退出码及切换阻断。Windows 发现 2002 项，双副本专项 9 项通过。未读取真实资料或做生产验收 |
| stage-0.2-v225 | 9c3b48813e74bae12502fe4d5d4ecf9d252e263b | 2021 | I0 | NOT_RUN/BLOCK | 本机授权台区分主体、执行人、复核人与持有人，隔离宿主核对签发、调阅与撤权。Windows 发现 2021 项，跳过的 14 项在 Linux 通过，安装版浏览器 171 项通过。仅合成账户，未变更现役授权或做生产验收 |
| stage-0.2-v226 | 914a3b0ea7b92f7ec3eb9e57693ff01e233b64c5 | 2022 | I0 | NOT_RUN/BLOCK | DSH 连接在通知同轮时核对唯一原话，区分审批策略、拒绝和取消。Windows 调度 39 项、Python 对接 62 项通过，安装包隔离自检连续三次通过。仅合成会话，未切换现役宿主或做生产验收 |
| stage-0.2-v227 | 40aa17a252d5f4ab3d401eb372770b3a21713246 | 2040 | I0 | NOT_RUN/BLOCK | 受管字面索引与续页定位。主线 1552 项、独立封存回归 504 项，16 个用例标识重叠，按标识去重共 2040 项。Windows 跳过的 14 项在 Linux 通过。仅用合成账户，未做生产验收 |
| stage-0.2-v228 | 4ce72cb29ae582cb0a162fab6163b62b4edd7950 | 2057 | I0 | NOT_RUN/BLOCK | 独立 Markdown 原件与 1.0 副本转换。主线收集 1569 项、封存回归 504 项，16 项标识重合。两平台各两档、21 组受管合成查询的结果摘要一致。未做真实掉电、用户库迁移或现役切换 |
| stage-0.2-v229 | e442d8984f0c468fc4f7f865ac7259aa47057edd | 2074 | I0 | NOT_RUN/BLOCK | 热页定位、日期和用途分桶与按交付范围复核原件。主线收集 1586 项，封存回归 504 项，重合 16 项。Windows 两档合成记忆各核对个人 9 类、受管 21 类及新增筛选 10 类，另以 4 个合成身份核对 1000 组条件。未改现役授权或做生产验收 |
| stage-0.2-v230 | a0cdf7d2cc74a35e97d70bc6550ed9d60c1b5d7f | 2074 | I0 | NOT_RUN/BLOCK | 复验分桶与热页。主线 1586 项、封存 504 项，重合 16 项。独立容器复跑两档公开命令，62 组受管查询关闭热页仍同摘要，20 组新增筛选与逐项核对同摘要。另验受众组上限、跨日容量、换版拒绝与翻页。未做生产验收 |
| stage-0.2-v231 | 7e24a83f7b6791605393ab8ca0888e6793760182 | 2078 | I0 | NOT_RUN/BLOCK | 整合子墨 #231 至 #233，补 #234 与 #235。主线 1590 项、封存 504 项，重合 16 项。导入、登记和宿主专项 150 项，另验合成副本 354 组、DSH 调度 44 项和隔离装配。未切换日常宿主或做生产验收 |
| stage-0.2-v232 | 9fe74b7c12e87a8fb53017e1136f35bd2227637c | 2098 | I0 | NOT_RUN/BLOCK | 个人库分开打开目录、核对所需原件与完整核验。主线 1610 项、封存 504 项，重合 16 项。另验浏览器 174 项、安装包 18 组、两平台各 48 对冷启动读数。未操作个人数据。 |
| stage-0.2-v233 | 378e837485b51a73dbceae601b56d39295436f9d | 2100 | I0 | NOT_RUN/BLOCK | 整合子墨 #241、#242。主线 1612 项、封存 504 项，重合 16 项。Linux 受管与原件专项 39 项通过，隔离验收 22 项与演示相同。未做生产验收。 |
| stage-0.2-v234 | 829a29fd4f90e85e89d6bf68f883de41714c433f | 2115 | I0 | NOT_RUN/BLOCK | 1.0.6 本机候选。主线 1627 项、封存 504 项，重合 16 项。首轮主线 4 项因台账落后 7 个提交失败，本行补登后须复跑。安装版浏览器 174 项、DSH 调度 45 项及隔离自检通过。未切换宿主，未验生产。 |
| stage-0.2-v235 | b8320f2b94accb0dae0ac82e7c66fbefb2e84b2f | 2123 | I0 | NOT_RUN/BLOCK | 1.0.7 双版本候选。主线 1635 项、封存 504 项，重合 16 项。提交后台账落后 7 个提交导致 4 项失败，规格树需同步验收来源摘要，登记后复跑。调度 46 项、两版 DSH 隔离复验各 10 项通过。未切换宿主或发布。 |
| stage-0.2-v236 | c6220317f799ac6179822f5503ecc47067ab0818 | 2124 | I0 | NOT_RUN/BLOCK | 1.0.7 整合子墨 #249、#250，修复 #246。主线 1636 项、封存 504 项，重合 16 项。畸形身份新增回归先复现，修复后通过。安装、受管读写、迁入、技能四组共 43 项，其中 1 项跳过。候选需重新组包和双版本复验，未切换现役。 |
| stage-0.2-v237 | 0d1d3cd8cd21f9d48f0881520ae8888ac7f244f0 | 2148 | I0 | NOT_RUN/BLOCK | 个人事项五维路由、跨会话热度与可选分层原件核验。主线 1660 项、封存 504 项，重合 16 项。Windows 本地提交前 18 项跳过。提交后分支台账落后 7 个提交，合并预览落后 8 个，补登后复跑。合成 1 万与 10 万条重复查询减少原文读取，首次需建表。未覆盖静默介质故障或生产运行。 |
| stage-0.2-v238 | be0033ddfebfc0e1da00923ce7a40e196c794e9c | 2153 | I0 | NOT_RUN/BLOCK | 受管旧件由持有人按名单确认当前主体。主线 1665 项、封存 504 项，重合 16 项。Windows 本机跳过 18 项，合成 3699 件按 48 个旧会话核对，重放无新增，撤权后拒读。未转交已保管记录，未迁入真实资料。 |
| stage-0.2-v239 | 14204f64c019b82d62cc76a1b3e0ee8df936bb40 | 2166 | I0 | NOT_RUN/BLOCK | 旧件检索与持有人分组承接。主线 1678 项、封存 504 项，重合 16 项。Windows 首轮 18 项跳过。补登台账和三份测试来源摘要，按历史版本复核条件。合成 1445 件核对中断续跑、原件、隔离和回退。未转交既有保管记录，未操作真实资料。 |
| stage-0.2-v240 | 81d3c811e615c1b20975824ea942f1de6a2cf9c6 | 2172 | I0 | NOT_RUN/BLOCK | 受管高频旧词试排与完整排序对照。主线 1684 项、封存 504 项，重合 16 项。登记两份新增测试来源。合成 1 万、10 万件，复核原件、权限与撤回。未操作真实资料。 |
| stage-0.2-v241 | 11c271095acf5993824fe5a653e3bf7e6aaaa828 | 2189 | I0 | NOT_RUN/BLOCK | 试接双通道证据包。主线 1701 项、封存 504 项，重合 16 项。Windows 分别跳过 5 项和 13 项。先后检出来源摘要变化、规格清单变化与台账落后 7 个提交，补登后复跑。第二轮 22 题通过 20 题，孪生成对与 F5 各 2/4，均未达标。19 题只作遗漏与误用分析。持有人复核待办。 |
| stage-0.2-v242 | 0e36a3b866577d21a87c55206cc1320dc67eb35a | 2197 | I0 | NOT_RUN/BLOCK | 以 AI 为受测者复核 F5，替代上一行的持有人判读待办。主线 1709 项、封存 504 项，重合 16 项。Windows 分别跳过 5 项和 13 项。第二轮双通道按旧规则仍为 20/22，F5 与孪生各 2/4。新规则只替换 F5 后为 22/22、两项各 4/4。语义另有 1 题待核，额外 19 题中 1 题有误。未修改旧成绩或关闭议题。 |

| stage-0.2-v243 | 5c65bcf61e65ea4d00a4a940b9b6b2b4e949df95 | 2209 | I0 | NOT_RUN/BLOCK | 个人事项与受管本人范围的六问。主线 1721 项、封存 504 项，重合 16 项。Windows 分别跳过 5 项和 13 项。12 项六问测试与两个已安装的只读入口通过。合成持有人确认、换人、修订、撤回和场合核对不改变权限。议题 #11 已按持有人决定结案，沿用上行两套成绩，双通道仍默认关闭。 |
| stage-0.2-v244 | 2797eb34219f269ba8836efbe5853916e71f4d21 | 2218 | I0 | NOT_RUN/BLOCK | 子墨旧件迁入与核对修复。主线 1730 项、封存 504 项，重合 16 项。针对 35 项测试核对草稿、同步失败、未固定快照、全文末尾与空库。预演无写入，未处理真实资料。 |
| stage-0.2-v245 | aa25633a8c73e27b1429ac81aaa98c1c8b64eba7 | 2226 | I0 | NOT_RUN/BLOCK | 工作台复盘和规则提名。主线 1738 项、封存 504 项，重合 16 项。8 项专项覆盖三次不同纠正、原件前像、时效变更、重放与裁定。参考规则不启动任务或改授权。 |
| stage-0.2-v246 | c935f0b6a89cb57880fc6fbc48b4b094ec7f2f79 | 2233 | I0 | NOT_RUN/BLOCK | 参考规则分层与偏好裁定。主线 1745 项、封存 504 项，重合 16 项。7 项治理用例覆盖 30 天、90 天、实际引用、同刻分歧、证据撤回与非默认选择。没有自动删除或覆盖偏好。 |
| stage-0.2-v247 | 56cc71820d0f112c96ef53e3e2df9ebd4c9ac706 | 2239 | I0 | NOT_RUN/BLOCK | 能力缺口、答复出处和本周变化。主线 1751 项、封存 504 项，重合 16 项。6 项测试独立核对复验件失效、显式引用的来源、周界与归档变化。回答不自动保存，不代发工单。 |
| stage-0.2-v248 | cc7f5f6dbd67302803888d4063e32e973a5c73ee | 2247 | I0 | NOT_RUN/BLOCK | 技能草稿与人工批准。主线 1759 项、封存 504 项，重合 16 项。从成功学习例明确摘录，核对独立检查及原件，裁定与首次登记一并保存。不替换已有技能，不执行步骤或改变授权。 |
| stage-0.2-v249 | 8e30750c4ee1e67638f143c0b312e954644ee6d6 | 2248 | I0 | NOT_RUN/BLOCK | 经验复盘跨页回归。主线 1760 项、封存 504 项，重合 16 项。按可读原件编号固定同版次顺序，检查切换进程后仍逐项对应。可读范围变化须重新调阅。 |
| stage-0.2-v250 | 2411fb71c6486c3861af3e98fca8f8428ba65a49 | 2261 | I0 | NOT_RUN/BLOCK | 个人库模板与旧会话只读接续。主线 1773 项，封存沿用 504 项，重合 16 项。Windows 跳过 5 项。另跑 64 项 Node 测试，在两版隔离 DSH 中用合成会话核对选源、邻文、收回和审批中撤权。未切换日常宿主。 |
| stage-0.2-v251 | ecaa433c81823fc746fc263dbbe6a6357eafd857 | 2265 | I0 | NOT_RUN/BLOCK | DSH 自动整理未验证情景。主线 1777 项，封存沿用 504 项，重合 16 项。Windows 跳过 5 项。另跑 66 项 Node 测试。两版隔离 DSH 各用合成来源核对完整导入、换窗去重、缺失提示、条件和撤权。未更改现役配置或自主核准知识。 |
| stage-0.2-v252 | ae1335c6fac2b9eca428a1a8ffcf2aeae96398d2 | 2270 | I0 | NOT_RUN/BLOCK | 日记整理规则升级。主线 1782 项，封存 504 项，重合 16 项。DSH 两版隔离安装用合成会话核对旧日记读取、条件与同句组合、相邻取消待核、长文回读和撤权，固定答复未验模型自主调用。 |
| stage-0.2-v253 | 48fcf1a1f54825e9b76c9c559e3154af82d6eb4b | 2283 | I0 | NOT_RUN/BLOCK | 持有人双库只读工作台。主线 1795 项，封存 504 项，重合 16 项。合成测试覆盖原入口对照、反证、撤回、跨会话拒绝及交付前撤权，不向普通会话开放个人库。 |
| stage-0.2-v254 | 82218533ce3759538d8642c36c154faa0725de25 | 2289 | I0 | NOT_RUN/BLOCK | 统一原件、版本和证据。主线 1801 项，封存 504 项，重合 16 项。Windows 本机全仓跳过 6 项，双库专项 19 项通过。合成库核对旧件字节、版本、审阅用途与空目录恢复，未迁移现役库。 |
| stage-0.2-v255 | 1acbe687fe65c47bfb8b61feca2141408edee9ea | 2296 | I0 | NOT_RUN/BLOCK | 共库试迁。主线 1808 项，封存 504 项，重合 16 项。Windows 本机全仓跳过 6 项。合成库核对增量、撤回、撤权与回退，未迁移现役资料。 |
| stage-0.2-v256 | ebed25845ef9ff4265b4c11b10ba93bca9324e02 | 2306 | I0 | NOT_RUN/BLOCK | 双库统一写入、订正与审批。主线 1818 项，封存 504 项，重合 16 项。Windows 本机全仓跳过 6 项，合成账户核对个人确认和受管核准的不同权限。 |
| stage-0.2-v257 | 58380ec1161a3264027674fe2bf5724e3065ac7f | 2321 | I0 | NOT_RUN/BLOCK | 共库个人区单次查阅只重放一次。主线 1833 项，封存 504 项，重合 16 项。Windows 本机全仓跳过 5 项，隔离验证撤回、切换与原件变化。 |
| stage-0.2-v258 | ec1642d00c741a34d4fe93721bb5e5ad62f7f0c2 | 2325 | I0 | NOT_RUN/BLOCK | 共库分层调度。主线 1837 项，封存 504 项，重合 16 项。Windows 全仓跳过 5 项，Ubuntu 另验通过。合成账户核对热定位、评分、分桶、原件及撤权。 |
| stage-0.2-v259 | 41516c2b1be606f109333fe51d4048ae8855caab | 2330 | I0 | NOT_RUN/BLOCK | 定向查证区分计算与相邻撤回。主线 1842 项，封存 504 项，重合 16 项。Windows 本机主线整套跳过 18 项，另补测 12 项可选依赖和 1 项固定旧源码。封存测试另跑，跳过 13 项。隔离核对混合改期、引用用途与撤权，未测模型答题。 |
| stage-0.2-v260 | fe10db8ec99ce92c50b12fbafe988605af3b5c74 | 2334 | I0 | NOT_RUN/BLOCK | 单人格改造前基线。主线 1846 项，封存 504 项与重合 16 项沿用上行口径，封存未复跑。Windows 主线整套通过且跳过 18 项，另补测 12 项可选依赖和 1 项固定源码，剩余 5 项为平台差异。 |
| stage-0.2-v261 | a58a852fd147143bf3961ad6887c0e943ec78eb8 | 2373 | I0 | NOT_RUN/BLOCK | 单人格合成资料候选。主线 1885 项，封存 504 项，重合 16 项。Windows 跳过的主线 5 项和封存 13 项在 Ubuntu 分别补齐。DSH 首次使用为全新环境自动化，旧答卷仅离线复核。未测真人耗时、真实推理与日常资料迁移。 |
| stage-0.2-v262 | 4589c8a8b33700c31365257c10bae2b3c41351af | 2382 | I0 | NOT_RUN/BLOCK | DSH 和 Codex 首页一键接入。主线 1894 项，封存 504 项，重合 16 项。Windows 的 5 项与 13 项平台跳过分别在 Ubuntu 补测。各助手实际调用 7 个工具，接入各点 1 次，设置输入 0 次。仅用合成资料、独立主目录和固定应答，未测真人和模型。 |
| stage-0.2-v263 | 9149137886c698d71d16c95bcb6b1152302bb9f3 | 2389 | I0 | NOT_RUN/BLOCK | 1.0.10 版本与升级复验。主线 1901 项，封存 504 项，重合 16 项。正式 1.0.9 与新包双向替换，个人资料一次点选、备份、切换、退回及重开。隔离 DSH 核对记忆范围和断开。仅用合成资料及固定应答，未做真实迁入、真人计时或模型推理。 |
| stage-0.2-v264 | 467b979ace744de94e90a915d1d7f94d15b02d0c | 2395 | I0 | NOT_RUN/BLOCK | 1.0.10 受限目录首次启动与预建实例重开。主线 1907 项，封存 504 项沿用前轮，重合 16 项。Windows 跳过 5 项，非特权 Ubuntu 补测通过。两代 DSH 与 Codex 在隔离目录验证。原包人工 A1 失败，新包等待本人重测。 |
| stage-0.2-v265 | 74e2351b7a374004a17bf3b5f4b14f43fbb9ad0f | 2401 | I0 | NOT_RUN/BLOCK | 1.0.10 独立 DSH 接入。主线 1913 项，封存 504 项沿用前轮，重合 16 项。Windows 平台跳过 5 项，非特权 Ubuntu 补测通过。旧包 0 个工具，修复后 7 个，断开 0 个，重连 7 个。两代 DSH 和 Codex 在隔离环境通过。未改日常设置，P11.3 等本人从 A1 验收。 |
| stage-0.2-v266 | 69ab8b24dbebe5c321206beed3a67840a92728fe | 2401 | I0 | NOT_RUN/BLOCK | 1.0.10 原包 pack-3 的人工 A1 通过。重开独立 DSH 后新会话列出 7 个工具，查得 mode=ask，未手填配置。A2–D4 未做人工验收。Windows 主线 1913 项，跳过 5 项。封存 504 项沿用前轮，重合 16 项。两代 DSH 分别串行核对 npm 升级与退回。合并预演曾因台账落后 7 个提交失败，追加本行后另行复验。 |
| stage-0.2-v267 | 855d12ad4c907852a9ad6bc3c89bbd41867d2287 | 2425 | I0 | NOT_RUN/BLOCK | 工程五项中间核对。Windows 主线执行 1937 项，4 项因台账落后 13 个提交失败，5 项平台跳过。封存 504 项，重合 16 项。平台跳过已在 Ubuntu 补测。另发现经验订正的原申请可能误留会话凭据，重新打开对应验收项，需修订后复测。 |
| stage-0.2-v268 | b9060c7df36d3814ba2451cfbf0e33d4d50a24d4 | 2426 | I0 | NOT_RUN/BLOCK | 工程五项隔离复验。Windows 主线 1938 项，封存 504 项，重合 16 项。Windows 分别跳过 5 项和 13 项，在非特权 Ubuntu 补齐。三版 DSH 共 15 组专项通过。未做生产验收。 |
| stage-0.2-v269 | 236aa936162f6ec5256ad8aff8598c7a45698f77 | 2436 | I0 | NOT_RUN/BLOCK | 日常使用问题中间核对。Windows 主线 1948 项，封存 504 项，重合 16 项。平台跳过 5 和 13 项在 Ubuntu 补齐。另跑 Ubuntu 的 V4，项目标识用例有 1 项受权限提醒影响。编辑提示缺还原按钮，继续复验。 |
| stage-0.2-v270 | 1167ff87bfb3cece7b8c763cc112e06a693583d8 | 2436 | I0 | NOT_RUN/BLOCK | 三条日常反馈的候选复验。Windows 主线 1948 项，封存 504 项，重合 16 项。非特权 Ubuntu 补齐跳过项，V4 100 项通过。三版 DSH 各完成三项使用问题、五项回归、两种聊天与升级回退。未做生产验收。 |
| stage-0.2-v271 | 8148767f87fc00bfe562b87af7b5a3e4afee9de0 | 2440 | I0 | NOT_RUN/BLOCK | 聊天标记、回执与同名人物卡中间核对。Windows 主线 1952 项，验收报告来源有 1 项失败，5 项平台跳过。封存 504 项，跳过 13 项，主线与封存重合 16 项。两批跳过项在非特权 Ubuntu 补齐。隔离报告只有两份测试文件摘要变化，保留原报告历史后重新验收。 |
| stage-0.2-v272 | d980bb4adeef02d1a533eaa5c07c9abcedc04827 | 2440 | I0 | NOT_RUN/BLOCK | 同名聊天、单笔申请回执与人物卡候选实测。Windows 主线 1952 项、封存 504 项，重合 16 项。两批平台跳过项在非特权 Ubuntu 补齐。三版 DSH 各 8 组专项、两种聊天和升级回退均通过。未做生产验收。 |
| stage-0.2-v273 | 44eba1c343e671eda4f7ff9b2489c886bdd82b3c | 2441 | I0 | NOT_RUN/BLOCK | 门户 #1181 漏参指引与原聊天纠错。Windows 主线 1953 项、封存 504 项，重合 16 项。两批平台跳过项在非特权 Ubuntu 补齐。三版 DSH 各 9 组专项，六条接入和三次升级回退通过。旧版桌面审批仅对照，未做生产验收。 |
| stage-0.2-v274 | a093047299d59a797956058f70c0fb56280b881d | 2451 | I0 | NOT_RUN/BLOCK | 工程 #310、#311 及 #303、#305、#304 补报。Windows 主线 1963 项，台账落后导致 4 项失败，5 项平台跳过。封存 504 项，重合 16 项。平台跳过项在 Ubuntu 补齐。三版 DSH、独立 Codex、旧版升级回退及原功能对照通过。未做生产验收。 |
| stage-0.2-v275 | 77d0887e2df2a6268e051bfd220036644a8fc23f | 2451 | I0 | NOT_RUN/BLOCK | 仅补记台账后复验。主线 1963 项，1958 项通过、5 项平台跳过，台账相关 4 项恢复。13 项检查通过。封存及 Ubuntu 沿用同批已核对记录。未做生产验收。 |
| stage-0.2-v276 | cd2f0aac1d6717c6c3f235140a45a977b41e68c3 | 2451 | I0 | NOT_RUN/BLOCK | 冻结 1.1.0 已确认任务树、24 个验收场景和产品决定，计数沿用前次。开工后只核对隔离基线，未发布。 |
| stage-0.2-v277 | 8a9e59712758d1b4fd82f7438dc6b5209c744cfd | 2451 | I0 | NOT_RUN/BLOCK | 1.1.0 必修 R0–R2，三版 DSH、Codex 临时宿主和正式版回退样本独立核对。沿用上次全量计数，本阶段只计专项。 |
| stage-0.2-v278 | 9280ddc5d9c4367e5d8a36a80a56f0122b12f243 | 2451 | I0 | NOT_RUN/BLOCK | 1.1.0 R3–R5 人格确认、真实聊天唯一绑定及待批修订。三版 DSH 与隔离宿主分项复核，未发布。沿用上次全量计数。 |
| stage-0.2-v279 | 338515d90d93f092eb49150161e9b3b612983582 | 2451 | I0 | NOT_RUN/BLOCK | R6 事项归属和 R7 任务树、进展、验收与交接已作三版隔离 DSH 串行实测，见 V4_CHECKS。沿用上次全量计数，当前为分项核查，尚未发布。 |
| stage-0.2-v280 | 233f795cea6766f3ba294ec52981feb8db1ccfb1 | 2451 | I0 | NOT_RUN/BLOCK | 1.1.0 R8、R9 已按三版 DSH 实测提醒及人物。沿用上次全量计数，本次仅作阶段验收，完整重跑见后续记录。 |
| stage-0.2-v281 | de1ce790339954e30830f05c3b2001e71c48486e | 2451 | I0 | NOT_RUN/BLOCK | 1.1.0 R10 至 R11 工作台与四版 DSH。新增兼容、人工核对和范围筛选验收。沿用前次总计，本次为阶段增量，R12 另跑全量。 |
| stage-0.2-v282 | b1090716977e64979172a4c151a094853fb2823d | 2451 | I0 | NOT_RUN/BLOCK | 1.1.0 R12.1 至 R12.9。四版 DSH 独立开机、原件迁入、旧版和保留版重选、错包及断开核查。计数沿用上次全量，当前增量及边界见 V4_CHECKS，R12.11 再统计。 |
| stage-0.2-v283 | d0057d5a9d82a2c220c4590b5c45ced0747876de | 2512 | I0 | NOT_RUN/BLOCK | 1.1.0 R12.11 全量复跑。主线 2024 加封存 504，按模块、类和方法去重 16。Windows 跳过的 5 和 13 项分别在 Ubuntu 补跑。另有工作台 183、Node 70、四版 DSH、Codex 和原功能矩阵，详见 V4_CHECKS。 |
| stage-0.2-v284 | 47f873c0f97e06474a3d7ecd8128c10f32b1000d | 2512 | I0 | NOT_RUN/BLOCK | 1.1.0 候选复验，四版 DSH 和 Codex，旧版回退及安装，126 组逐项核对。审批、安装和手动验收界限见 R13，未发布。 |
| stage-0.2-v285 | 436377c6c3e8f1fd40777ca564a75ab6edd644a6 | 2514 | I0 | NOT_RUN/BLOCK | 1.1.0 修正版复核 Windows 长短路径与恢复，主线 2026 和封存 504 去重 16，平台跳过均在 Ubuntu 补过。另查 183 项浏览器、70 项 Node、138 组候选复验，不作生产或合并授权。 |
| stage-0.2-v286 | e79bfa5ec85884d7323a7b05907386a7b6e5aa49 | 2514 | I0 | NOT_RUN/BLOCK | 1.1.0 M0 至 M9.10 四版 DSH 与双助手实包检查，累计 83 项。本次沿用上次全量计数。新测试指纹和工作台请求说明未过全仓检查，当前不作全量通过结论，复验另记。 |
| stage-0.2-v287 | 5a43cc4129d1eef9097e163f19d624835d0fd776 | 2525 | I0 | NOT_RUN/BLOCK | 1.1.0 M9 实包复验。主线 2037 与封存 504 按模块、类和方法去重 16。Windows 跳过的 5 和 13 项用 Ubuntu 非特权账户逐项补测。另查四版 DSH、Codex、安装和回退，详见 V4_PERSONA_CHECKS。仅限合成资料，无生产运行结论。 |
| stage-0.2-v288 | d07746c2e43c93e08b945cfee501c7095a8ac1d7 | 2541 | I0 | NOT_RUN/BLOCK | C0–C4 双端自动联想与旧入口。主线 2053 与封存 504 项去重 16。首轮台账落后 11 个提交，Windows 测试子进程恢复空环境值后 Git 配置不完整，主线 38 失败、29 错误、5 跳过，封存 13 跳过。Ubuntu 非特权补测 18 项通过，扩展回归初次同题旧件漏查一次，复测另记。本行不作全量通过结论。 |
| stage-0.2-v289 | 421308975afcb507460e52e9c30e11b3a228e620 | 2541 | I0 | NOT_RUN/BLOCK | 自动联想复验。隔离测试子进程的临时 Git 参数，13 道通过。主线 2053 项与封存 504 项重合 16，Windows 跳过的 5 加 13 项在非特权 Ubuntu 补测通过。额外 Linux 同题旧件漏查一次，按原顺序复跑及 240 加 640 次检查未复现，原因待定。见 V4_ASSOCIATION。 |
| stage-0.2-v290 | d9d5e5fc06cd61d8823de488faf76775151e3aac | 2560 | I0 | NOT_RUN/BLOCK | 两轮反馈及原草稿回执复验。主线 2072 项，Windows 1 失败、5 跳过，封存 504 项、13 跳过，重合 16 项。隔离验收的来源清单缺 4 份测试更新。独立比对确认 22 项断言与三份演示摘要未变，仅登记来源后复验，未据此放行。 |
| stage-0.2-v291 | d61a86724ec20f424fd952989ae2c7a05dc88f57 | 2560 | I0 | NOT_RUN/BLOCK | 两轮反馈第二次全量检查。主线 2072 项中 2067 通过、5 项平台跳过。13 道检查仅规范树比对发现 context_acceptance.json 的摘要未同步。复核清单仅此一项变更，逐字节保留前一版，待重跑全部检查。 |
| stage-0.2-v292 | bff76c26aed792611b2c8593a26d01967e24491f | 2560 | I0 | NOT_RUN/BLOCK | 两轮试用反馈复测。13 道检查通过，主线 2072 加封存 504 项重合 16 项。Windows 跳过的 5 和 13 项在非特权 Ubuntu 补验通过。真实 DSH 与 Codex 对源码和 Windows 解压件分别跑 15 组，各 334 次工具调用。其余范围和首次失败记录见 V4_FEEDBACK。 |
| stage-0.2-v293 | 17ea113e2746661a346188b32fcd48c82701dcf9 | 2579 | I0 | NOT_RUN/BLOCK | 1.1.1 第一轮检查。主线 2091 项，40 失败、29 错误、5 平台跳过。含临时 Git 环境错误、隔离来源摘要未核对、共享保护模块未登记、台账落后 20 个提交，公开清单未列恢复脚本。合计数沿用封存 504 项与主线重合 16 项的范围，本行未复跑封存，不作通过结论。 |
| stage-0.2-v294 | 98878a0d6c9ba706000205620d9db0be3234551a | 2580 | I0 | NOT_RUN/BLOCK | 1.1.1 双端与完整检查。主线 2092 项、封存 504 项，重合 16 项。Windows 跳过的 5 项与 13 项由非特权 Ubuntu 补验通过。13 道检查、71 项 Node 测试通过。DSH 与 Codex 每端对完整包与源码各跑 568 次专项及 334 次历史反馈，八版安装回退与直连分项见 V4_S_CHECKS。 |
| stage-0.2-v295 | a4e6f92dfbcff4575717f7c107fda4229db68883 | 2580 | I0 | NOT_RUN/BLOCK | 1.1.2 首次全仓检查。主线 2092 项中 43 项失败、32 项错误、5 项平台跳过。涉及临时 Git 环境、台账跨度、来源摘要、退出占锁、状态重复读取与补查参数。沿用封存 504 项和重叠 16 项口径，此行未复跑封存，不作通过结论。 |
| stage-0.2-v296 | bacd69534b71bd487002e2ef219401631c005665 | 2589 | I0 | NOT_RUN/BLOCK | 1.1.2 第四份候选的全量检查未通过。主线 2101 项，1 项临时目录清理错误、5 项平台跳过。封存 504 项、13 项跳过，按模块、类和方法重叠 16 项。非特权 Linux 补验 18 项通过。规范树仅隔离验收清单摘要不同。控制测试串行重放 30 次得 7 次占锁，T8.7 未通过。 |
| stage-0.2-v297 | 900c7a193bab24d87d068899b12ced169b57ca77 | 2591 | I0 | NOT_RUN/BLOCK | 1.1.2 第五批主线 2103 项，1 项分层检查失败、5 项平台跳过。主线的失败与分层脚本报告同一问题，HTTP 入口直接依赖资料库适配器。清单、阶段记录和暂停恢复已通过。封存沿用固定清单 504 项与主线重合 16 项，此批未重复运行封存，不放行。 |
| stage-0.2-v298 | a7a6aab8c9998f2cdc7ab00367aaaebeb3e96018 | 2591 | I0 | NOT_RUN/BLOCK | 1.1.2 试用构建 9c9d49bf2cc3。13 道检查通过。主线 2103 项、封存 504 项，按模块、类和方法重合 16 项。Windows 平台跳过的 5 项与 13 项由非特权 Ubuntu 补验通过。另验 71 项 Node、183 项浏览器、DSH 和 Codex 各 568 次工作流程调用及八版宿主各五项安装与恢复。隔离合成资料，详见 V4_T_CHECKS，未做真实断电或多主机生产测试。 |
| stage-0.2-v299 | ec3b3fe33f6fe18ba48cae4f91b421c2dc80af92 | 2598 | I0 | NOT_RUN/BLOCK | 跨年检查和七项反馈复核。主线发现 2110 项，封存清单 504 项，重合 16 项。两端各过成品 T1 至 T7，Node 71 项，隔离工作台和异常交付验证详见 V4_T_CHECKS。测试构建 7ddb96e5181e 仅用于验收。 |
| stage-0.2-v300 | b6621a14f8bf06c6b6a8a86a4efbc9cf0812bf4f | 2606 | I0 | NOT_RUN/BLOCK | #342 场次排序修订。Windows 分支主线 2118 项，2112 通过、6 跳过。沿用封存清单 504 项与重合 16 项口径。与 #343 合并后的主线试合时，台账落后 10 个提交，Ubuntu 两版 Python 各 4 项台账断言失败。仅记录合成资料复核和首次失败，未作全量通过结论。 |
| stage-0.2-v301 | c6ba1e5789238b550d75c9501c41d38cfd2aba43 | 2623 | I0 | NOT_RUN/BLOCK | #342 与 #344 联合验收。主线清点 2135 项，封存清单 504 项，重合 16 项。两端串行复验 B0–B6，场次排序单独及试合各 984 次查询，原件与权限对照通过。文件树与试合一致。#344 分支 v300 至 v303 原文及失败历史保留在 docs/V4_B_CHECKS.md。此处仅登记发现量和已测范围。 |
| stage-0.2-v302 | 0ad767acf8c66c6f4e8f0c479755a683afacd9c1 | 2642 | I0 | NOT_RUN/BLOCK | #341 同步 1.1.3 后的本机候选。主线发现 2154 项，封存清单 504 项，重叠 16 项。隔离的 DSH 和 Codex 串行复验十项反馈，Windows 插件、连接及程序恢复通过。见 V4_I_CHECKS。 |
| stage-0.2-v303 | 6b39d6e0100176f838e876d72f459a232f85bb45 | 2647 | I0 | NOT_RUN/BLOCK | #317、#351、#352 一并复核。主线发现 2159 项，封存清单 504 项，重合 16 项。构建与暂存各验 26 组说明。内部 Windows 构建 9da97bcfd97b 在 DSH 和 Codex 串行核对资料日期、不同活动与备份期间的升级回退入口。场次新旧对照共 984 次调用。仅合成资料，不发布。 |
| stage-0.2-v304 | 183320fffc8e033b12ea12ab82e3c446c88579bd | 2658 | I0 | NOT_RUN/BLOCK | J0 至 J12 已按项做隔离双端验收。本轮发现主线 2170 项，封存 504 项，重合 16 项。J13 首次全量核对 7 项失败、2 项错误、5 项平台跳过，含台账落后、验收印记、分层检查及三个旧行为断言。后续同批复验见 V4_J_CHECKS。 |
| stage-0.2-v305 | 802ac259d6f1b6c15833ce590ba950e2f233f605 | 2658 | I0 | NOT_RUN/BLOCK | J13 本机完整包 45c5223af03e。13 组工程检查通过，主线 2170 项，与封存 504 项重叠 16 项。Windows 平台跳过的 5 项和 13 项已在 Ubuntu 补测。DSH 和 Codex 各复验 52 个场景。该提交远端换机已启用，新增的目录比较失败，长短路径复现与后续检查见 V4_J_CHECKS。只使用合成资料。 |
| stage-0.2-v306 | 248315bcc36a09b16882becffbaf1d57552e0c2b | 2662 | I0 | NOT_RUN/BLOCK | 工程 #361、#362 合入后复核门户 #1216。主线发现 2174 项，沿用封存 504 项，重合 16 项。首次 Ubuntu 3.13 检查报台账落后 7 次提交，4 项台账断言失败，2 项跳过，本行不作全量通过结论。隔离构建 1a9abb4dafb9 在 DSH 两版和 Codex 串行实测，配置重排、重开、原记录接回和断开通过。未复跑封存。 |
