# 安全、隐私与供应链调研简报

## 范围与结论摘要

本简报面向通用软件项目，回答安全要求从何而来、何时以何种可验证方式落地、供应链与隐私的最低门禁是什么。来源为官方标准、经典论文、权威工程指南与开源项目文档，不绑定具体组织。

- 安全必须前移：用威胁建模与决策记录显式化信任边界、权衡与残余风险 [S01][S05]；上线前扫描不能替代设计控制。
- 最小权限、默认拒绝、完整中介与开放设计等原则可转成可检验门禁 [S01]；ASVS 5.0.0 与 OWASP Cheat Sheet 提供验证条目 [S06][S07]。
- 供应链可信度来自可验证来源：SLSA、签名 provenance、SBOM、部署前签名验证与 Scorecard 应组合使用 [S14][S15][S17][S16][S24]。
- 漏洞按可利用性与暴露面排序；KEV、CWE Top 25 2026 与事件响应形成闭环 [S21][S13][S20]。
- 隐私以目的限定、数据最小化和存储期限为底线，日志与遥测默认脱敏 [S25][S11]。

## 关键发现

### 1. 安全设计原则的原始出处

Saltzer 与 Schroeder（1975）在《The Protection of Information in Computer Systems》第一部分列出八项保护机制设计原则：机制经济、fail-safe defaults、完整中介、开放设计、特权分离、最小权限、最小公共机制与心理可接受性 [S01]。其可操作含义是：缺省无权限；每次访问都检查；机制尽量简单而小；安全不依赖设计保密；只授予完成工作所需的最小权限 [S01]。作者亦坦言尚不存在适用于大型通用系统的完备安全构造方法 [S01]。

「纵深防御」不是上述八项原文条目。本简报将其操作化为：同一威胁由两种以上不共享失效点的控制覆盖，且不因网络位置授予隐式信任 [S02]。攻击面最小化对应机制经济与最小权限；fail secure 比 fail-safe defaults 更窄，强调故障或异常路径同样不得放行 [S01][S09]。NIST SP 800-207 同样不因物理或网络位置、资产归属授予隐式信任，主体与设备的认证授权是建立会话前的独立职能 [S02]。

### 2. 威胁建模

OWASP 以四问组织威胁建模：正在做什么、会出什么问题、准备怎么处理、做得够不够好；对应系统分解、威胁识别与排序、缓解、复核验证四步 [S05]。Microsoft 的 STRIDE 把威胁分为仿冒、篡改、抵赖、信息泄露、拒绝服务与权限提升六类 [S04]。OWASP 同时明确没有适合所有场景的唯一方法，PASTA、OCTAVE 等也有其适用者 [S05]。

### 3. 输入校验、认证与授权

输入校验须同时检查语法与语义，优先固定取值与允许清单；必须在服务端校验，客户端校验可绕过；内部 API、队列、文件与已存数据都可能跨信任边界；结构化数据应先安全解析再校验，并参数化查询 [S07]。认证上，NIST SP 800-63B 要求单因素口令至少 15 字符、多因素口令至少 8 字符，应允许至少 64 字符，不得施加其他组合规则；AAL2 必须提供抗钓鱼认证选项 [S03]。OWASP 还建议比对已泄露口令库并启用多因素认证 [S08]。授权上，OWASP 要求最小权限、默认拒绝、逐请求验证权限、集中授权逻辑并测试授权逻辑 [S09]。ASVS 5.0.0（2025-05-30 发布）用“章.节.条目”编号要求，便于测试追溯 [S06]。OWASP Top 10:2025 将失效的访问控制列首位，并列入软件供应链失效与异常条件处理不当 [S12]。

### 4. 密钥、日志与隐私

OWASP 密钥指南要求集中管理密钥与凭据的存储、审计、轮换和吊销；对密钥基础设施按具体密钥与操作实施最小权限，分离平台管理员与凭据读取者；机器凭据和 API 密钥应自动轮换；应避免用环境变量传递密钥（可经进程列表、子进程继承、崩溃转储与诊断日志暴露），不得经未加密渠道传输 [S10]。

日志应覆盖输入校验失败、认证成功与失败、授权失败、会话失败、系统事件、管理操作与敏感数据访问；口令、会话标识、令牌、密钥、连接串与敏感个人信息等须移除、掩码、哈希或加密，并防范日志注入、保护日志完整性 [S11]。OWASP 也提醒按风险确定日志内容，避免机械照单记录造成“告警雾” [S11]。GDPR 第 5 条要求个人数据“充分、相关且限于处理目的所必需”，并遵守目的限定、存储限制与完整性保密 [S25]。

### 5. 供应链、披露与漏洞治理

SLSA v1.1 Build track 中，L1 只要求存在说明构建过程的 provenance，易被绕过或伪造；L2 要求托管构建平台生成并签名 provenance；L3 要求加固的构建平台 [S14]。provenance 谓词含 buildDefinition（buildType、externalParameters、resolvedDependencies 等）与 runDetails（builder、metadata 等）[S15]。Sigstore 用临时签名密钥签署构件，并把签名事件记入防篡改公开日志，支持发布件、镜像与 SBOM 的签名和验证 [S24]。OpenSSF Scorecard 以 18 项自动检查覆盖整体安全实践、源代码风险与构建风险，含已知漏洞、依赖更新、分支保护、代码审查、危险工作流、固定依赖、令牌权限与签名发布等 [S16]。

SBOM：CISA 2026 最低元素更新并替代 NTIA 2021 指南 [S17]；NTIA 报告给出七项字段（供应商、组件名、版本、其他唯一标识、依赖关系、SBOM 作者、时间戳），并要求自动化支持及生成频率、深度、已知未知项与分发等流程说明 [S18]。SBOM 是透明度工具，不证明软件无漏洞 [S17]。

漏洞披露：OWASP 区分私下、完全公开与协调披露，建议在 /.well-known/security.txt（RFC 9116，至少含 Contact 与 Expires）公布入口，并以 Project Zero 的 90 天修复期作为实践示例而非通用规则 [S23]。CISA BOD 26-04 仅约束美国联邦民事机构，按资产是否公开暴露、是否列入 KEV、利用能否自动化、技术影响四变量确定修复时限，并提到三天取证分诊 [S21]。NIST SP 800-61 Rev.3 把事件响应嵌入 CSF 2.0 风险管理全过程 [S20]；NIST SSDF 以 PO.1 定义安全要求、PS.1 保护代码免受未授权访问与篡改、RV.1 持续识别漏洞等实践构成框架 [S19]。OWASP 供应链指南按源代码、构建环境、依赖、部署与运行时归类威胁，推荐 lockfile 与版本固定、代码签名、验证 provenance、隔离构建并限制构建参数 [S22]。

## 争议与边界

- 八项原则是经验性启发式，非完备可认证方法，作者亦承认不存在完整构造方法 [S01]，须用测试与度量补足。威胁建模亦无唯一方法，STRIDE 是清单而非穷尽 [S05]。
- 失败安全与可用性可能冲突：认证授权应默认失败关闭，确需降级放行的路径须经建模、风险接受与监控补偿，不得静默 fail open（工程判断，综合 [S01][S09]）。
- ASVS 面向 Web 应用与 Web 服务 [S06]，不覆盖桌面、嵌入式、云平台等全部领域。SLSA Build track 只衡量构建来源与完整性，不保证代码无漏洞；L1 可伪造，L2/L3 依赖平台可信度 [S14]。SBOM 仅提供组件透明度 [S17]；Scorecard 自动评分是风险信号，不宜作唯一准入依据。
- BOD 26-04 时限仅约束美国联邦民事机构，其他组织可借鉴风险变量，不应照搬天数 [S21]。90 天披露期是部分项目实践，非普遍规则 [S23]。
- GDPR 来源为非官方镜像，适用取决于具体场景与当地法律 [S25]。安全审计日志与数据最小化存在张力，应登记目的与保留期限，而非一律少记或永久保留 [S25][S11]。

## 建议纳入规范的要求

R1（MUST）设计评审必须含数据流图、主体—资源—信任边界清单与访问矩阵；每条访问路径在服务端集中授权并默认拒绝。验证：设计文档齐备；匿名、越权与跨租户测试全部拒绝。[S01][S09]

R2（MUST）新系统、新外部接口或信任边界、认证授权/加密/多租户变更、新增关键依赖或第三方服务、上线前、重大事故后，必须新建或更新威胁模型，至少回答 OWASP 四问并按 STRIDE 分类。验证：记录含日期、参与人、缓解措施、残余风险与责任人，并关联变更。[S05][S04]

R3（MUST）重大安全选择（协议、加密、租户隔离、外部信任、密钥与日志策略）必须记录备选方案、取舍、残余风险、责任人与复审日期，不得以“已评估”代替。验证：评审确认被否决方案与理由已写明。[S05]

R4（SHOULD）关键威胁应由两项以上不共享失效点的控制覆盖（输入校验、服务端授权、数据层约束、审计告警等），不得只依赖网络边界、前端校验或单一库。验证：控制矩阵中每项威胁均有独立缓解。[S01][S02]

R5（MUST）认证、授权和输入校验在异常、超时、空配置或依赖不可用时必须拒绝，不得捕获异常后放行。验证：故障注入与异常路径测试显示拒绝并告警。[S01][S09]

R6（MUST）跨信任边界的数据（含内部 API、消息队列、文件与存储记录）必须按字段校验语法与语义，优先允许清单；结构化查询必须参数化。验证：每个入口有规则及正反向测试。[S07]

R7（MUST）单因素口令至少 15 字符，多因素口令至少 8 字符，应允许至少 64 字符且不得附加组合规则；应启用多因素认证，AAL2 必须提供抗钓鱼选项；须拒绝已泄露口令。验证：配置检查与注册、改密、登录测试记录。[S03][S08]

R8（MUST）授权必须默认拒绝并逐请求验证对象级权限，不得以隐藏菜单或不可猜测的 ID 代替授权，授权逻辑应集中并有越权回归测试。验证：跨用户、跨租户用例通过，ASVS 适用条目有测试映射。[S09][S06]

R9（MUST）密钥、令牌、口令不得进入源码、构建日志或工单，必须存入集中密钥管理系统，按最小权限访问并自动轮换，不得明文传输。验证：secret scan 无命中，访问与轮换审计可查。[S10]

R10（MUST）必须记录认证成功与失败、授权失败、管理操作、敏感数据访问和配置变更；口令、令牌、会话值、密钥与敏感个人信息必须掩码、哈希或移除；须防日志注入并保护完整性。验证：日志样例评审与自动扫描无敏感字段。[S11]

R11（MUST）个人数据字段必须登记处理目的、必要性与保留期限，只收集实现目的所必需的数据，到期删除或匿名化。验证：字段—目的—期限清单完整，抽测删除或匿名化生效。[S25]

R12（MUST）新依赖合入前必须评估维护状态、已知漏洞、许可证与来源，并固定版本与完整性哈希、启用自动依赖更新。验证：准入记录、锁文件与更新合并请求可查。[S16][S22]

R13（MUST）每次发布必须生成机器可读 SBOM，至少含组件名、版本、依赖关系、作者与时间戳，能对应发布构件并保留历史。验证：发布产物可下载、可解析，构件与 SBOM 一致。[S17][S18]

R14（MUST）发布构件应由托管 CI 生成并签名 provenance（至少 SLSA Build L2，关键发布以 L3 为目标）；部署前必须验证签名与来源，失败不得发布。验证：验证日志与失败拦截测试。[S14][S15][S24]

R15（MUST）必须有公开漏洞报告入口与披露政策，写明受理、确认、修复与披露时限；KEV 与高危问题优先修复，不能及时修复须有缓解与经审批的风险接受记录；必须有事件响应流程与复盘。验证：政策可访问，工单含时限字段，复盘有跟踪项。[S23][S21][S20]

R16（MUST）CI 必须执行静态分析、依赖与密钥扫描及关键安全回归，并把 ASVS 5.0.0 适用条款和 CWE Top 25 映射到测试与缺陷分类；未关闭的严重问题不得发布。验证：流水线报告、映射表与发布拦截记录。[S06][S16][S13]

## 建议的检查清单

- [ ] 设计评审有数据流图、信任边界、访问矩阵、威胁模型及带日期的决策记录。
- [ ] 输入入口具备服务端校验、参数化查询与负向测试；异常路径失败关闭。
- [ ] 口令、多因素认证、抗钓鱼选项与泄露口令检查已配置并测试。
- [ ] 默认拒绝与逐请求授权生效；匿名、越权与跨租户测试通过。
- [ ] secret scan 通过；密钥集中管理、最小权限、可轮换。
- [ ] 安全日志字段齐全、已脱敏、防注入且完整性受保护。
- [ ] 个人数据目的与保留期已登记，删除或匿名化可验证。
- [ ] 依赖准入、版本与哈希固定、自动更新已启用；SBOM 已生成归档。
- [ ] provenance 已签名且部署前验证通过；CI 门禁与漏洞修复时限有效。

## 来源

| 编号 | 标题/机构 | URL | 类型 | 用途 |
|---|---|---|---|---|
| S01 | The Protection of Information in Computer Systems, Part I: Basic Principles of Information Protection / Saltzer & Schroeder（MIT） | https://web.mit.edu/Saltzer/www/publications/protection/Basic.html | 经典论文 | 安全设计八原则原始出处 |
| S02 | SP 800-207, Zero Trust Architecture / NIST | https://csrc.nist.gov/pubs/sp/800/207/final | 官方标准 | 零信任、无隐式网络信任 |
| S03 | SP 800-63B, Digital Identity Guidelines: Authentication and Lifecycle Management / NIST | https://pages.nist.gov/800-63-4/sp800-63b.html | 官方指南 | 口令长度、组合规则、AAL2 抗钓鱼选项 |
| S04 | Threat Modeling Tool — Threats / Microsoft Learn | https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats | 厂商官方文档 | STRIDE 六类威胁定义 |
| S05 | Threat Modeling Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html | 权威工程指南 | 威胁建模四问、步骤与方法多样性 |
| S06 | OWASP Application Security Verification Standard 5.0.0 / OWASP | https://asvs.owasp.org/ | 开放标准 | 安全验证要求与编号方式 |
| S07 | Input Validation Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html | 权威工程指南 | 语法/语义校验、允许清单、服务端校验 |
| S08 | Authentication Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html | 权威工程指南 | 口令长度、多因素、已泄露口令 |
| S09 | Authorization Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html | 权威工程指南 | 默认拒绝、逐请求授权、授权测试 |
| S10 | Secrets Management Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html | 权威工程指南 | 密钥生命周期、最小权限、轮换、环境变量风险 |
| S11 | Logging Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html | 权威工程指南 | 日志事件、敏感字段脱敏、防注入与完整性 |
| S12 | OWASP Top 10:2025 / OWASP | https://top10.owasp.org/2025/ | 社区共识标准 | 十大应用安全风险类别 |
| S13 | 2026 CWE Top 25 Most Dangerous Software Weaknesses / MITRE | https://cwe.mitre.org/top25/archive/2026/2026_cwe_top25.html | 弱点排名 | 弱点优先级与利用相关指标 |
| S14 | SLSA Specification v1.1 — Security levels | https://slsa.dev/spec/v1.1/levels | 开放规范 | Build L1–L3 的定义与保证范围 |
| S15 | SLSA Specification v1.1 — Provenance | https://slsa.dev/spec/v1.1/provenance | 开放规范 | provenance 谓词字段 |
| S16 | OpenSSF Scorecard / OpenSSF | https://scorecard.dev/ | 开源安全评估 | 18 项检查与依赖风险评估 |
| S17 | 2026 Minimum Elements for a Software Bill of Materials (SBOM) / CISA | https://www.cisa.gov/resources-tools/resources/2026-minimum-elements-software-bill-materials-sbom | 官方指南 | SBOM 最新最低元素（替代 NTIA 2021） |
| S18 | The Minimum Elements For a Software Bill of Materials (SBOM) / NTIA（报告 PDF） | https://www.ntia.gov/report/2021/minimum-elements-software-bill-materials-sbom | 官方报告 | SBOM 七项数据字段、自动化与流程要求 |
| S19 | SP 800-218, Secure Software Development Framework (SSDF) Version 1.1 / NIST | https://csrc.nist.gov/pubs/sp/800/218/final | 官方标准 | PO.1、PS.1、RV.1 等开发实践 |
| S20 | SP 800-61 Rev.3, Incident Response Recommendations and Considerations / NIST | https://csrc.nist.gov/pubs/sp/800/61/r3/final | 官方指南 | 事件响应纳入风险管理全流程 |
| S21 | BOD 26-04: Prioritizing Security Updates Based on Risk / CISA | https://www.cisa.gov/news-events/directives/bod-26-04-prioritizing-security-updates-based-risk | 官方指令（仅约束美国联邦民事机构） | 风险变量、KEV、修复时限与三天取证分诊 |
| S22 | Software Supply Chain Security Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Software_Supply_Chain_Security_Cheat_Sheet.html | 权威工程指南 | 供应链威胁分类、固定依赖、验证 provenance |
| S23 | Vulnerability Disclosure Cheat Sheet / OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Vulnerability_Disclosure_Cheat_Sheet.html | 权威工程指南 | 披露方式、security.txt、90 天实践 |
| S24 | Sigstore Documentation — Overview / OpenSSF | https://docs.sigstore.dev/ | 开源项目官方文档 | 临时密钥签名、透明日志、构件验证 |
| S25 | Art. 5 GDPR — Principles relating to processing of personal data / gdpr-info.eu（非官方条文镜像） | https://gdpr-info.eu/art-5-gdpr/ | 法规条文镜像 | 数据最小化、目的限定、存储限制 |

注：S18 的正文取自该落地页链接的 PDF，本次通过程序下载并以 pypdf 解析；其余链接均通过网页访问确认。

## 未覆盖/证据不足

- 合规：仅覆盖 GDPR 第 5 条一般原则，未覆盖行业监管、跨境传输与数据主体权利；S25 为非官方镜像，正式引用应核对官方公报。
- 标准深度：SP 800-207 仅核对摘要页；SLSA 仅 v1.1 Build track，未覆盖 v1.2 或 Source track；CISA 2026 SBOM 字段差异未取得可解析文本；SSDF 仅抽取部分实践。
- 量化证据：未检索威胁建模、SAST/SCA、Scorecard 与缺陷率或事故率之间的因果效果，故不设量化收益目标；检出率与误报率亦缺一手证据。
- 缺口：云原生 IAM、容器与镜像安全、AI/LLM 特有风险、后量子迁移、许可证合规与供应链攻击案例未纳入。
- BOD 26-04 的具体分级时限表未能在当前环境读取原文，引用具体天数应查指令全文。