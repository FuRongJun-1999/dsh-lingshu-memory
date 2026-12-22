# 检查清单

这些清单把规范条款转为可逐项勾选的评审步骤。清单不替代判断：不适用项要写「不适用」及理由；未满足的「必须」项要写明整改责任人、期限，或按项目偏离机制记录批准的风险接受。

| 清单 | 何时使用 | 主要依据 |
|---|---|---|
| [项目基线](<project-baseline.md>) | 新项目启动、存量项目年度对照 | [12 项目基线](<../12-project-baseline.md>) |
| [设计评审](<design-review.md>) | 重大设计/架构变更、设计文档与 ADR 评审 | [02 设计](<../02-design.md>)、[03 接口与数据](<../03-api-data-and-state.md>)、[08 安全](<../08-security.md>)、[10 可靠性](<../10-reliability.md>) |
| [代码评审](<code-review.md>) | 每次合并请求 | [04 代码](<../04-code.md>)、[05 测试](<../05-testing.md>)、[06 评审](<../06-review.md>)、[09 交付](<../09-delivery.md>) |
| [文档评审](<docs-review.md>) | 新增或修改 README、指南、参考、ADR、注释 | [07 文档](<../07-documentation.md>) |
| [发布就绪](<release-readiness.md>) | 任何对外或高风险发布 | [09 交付](<../09-delivery.md>)、[10 可靠性](<../10-reliability.md>)、[08 安全](<../08-security.md>) |
| [Skill 评审](<skill-review.md>) | 新增、修改或引入第三方 Agent Skill | [11 Skill](<../11-skills.md>) |

清单中的「必须」项视为该类型变更的底线。高风险、受监管或涉及个人数据的项目可加项，不应删项来让检查通过。
