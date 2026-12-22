# 召回探针

以下为来自上游实践的校准样例，用来说明判断方式，不是某项目的硬规则。这些模式用于 [分类](../SKILL.md) 的初筛，每个命中都要做语义判断：它们会过度命中，也会漏掉。每轮评审都要把探针与对范围内最密集正文的无模式阅读配合使用。

## 使用前校准

- 只搜索已经确认的 scope。按项目规则排除依赖、生成物、归档历史和本技能自己的校准文件（其中的样例故意引用泄漏原文）。若文档放在隐藏目录，记得开启隐藏文件搜索；ripgrep 默认跳过点目录。
- 排除规则要放在包含规则之后，后面的包含不能把它重新纳入。以 ripgrep 为例，用 `--glob` 的否定模式排除目录；具体模式按项目实际结构调整。下面的命令省略了这些排除参数，使用时补上。
- 自然语言模式加 `-i`，让句首大小写也能命中的表述不漏；代码模式保持大小写敏感，否则阶段标签之类的模式会产生大量噪声。
- 限定完整短语。例如 `this PR` 不应匹配 “this project”、“this process” 或 “this provider”；用完整的模式或词边界，并先验证边界有效。
- 一个零命中的模式不能证明没有问题，除非它至少命中一个已知正例；一个噪声模式也不能证明有问题，除非它拒绝一个近似的负例。两者校准后再检查整个范围。
- 作者语言探针要指向“对侧”：在其余为英文的文档或代码注释中搜中文残留，在中文译文中搜变更叙事。不要在中文正文里用泛化的 ASCII 搜索找英文残留：代码和标识符会让它噪声很大；应把正文增量与对侧版本比较。

## 英文探针

把 `SCOPE` 设为已确认的范围路径，按上一节的规则补上排除参数。

```sh
rg -n --hidden '\(decision [0-9]+|\(audit [A-Z][0-9]+|design §|plan §|design ledger|\(B ruling|P-I|W[0-9]+|T[0-9]+' "$SCOPE"
rg -n --hidden -i 'this PR|this branch|this stack|later PRs?|previous commits?|this commit' "$SCOPE"
rg -n --hidden -i 'used to|no longer|previously|the old|was renamed|was moved' "$SCOPE"
rg -n --hidden -i 'v1|this cut|cut [0-9]|today|for now|roadmap' "$SCOPE"
rg -n --hidden -i 'rejected in review|review round|reviewer|as of v[0-9]+' "$SCOPE"
rg -n --hidden -i 'probably |should be enough|should suffice|it simply|is safe —|is safe --' "$SCOPE"
rg -n --hidden '§[0-9]' "$SCOPE"
```

## 中文探针

按项目实际的译文文件名后缀调整 glob。

```sh
# 中文译文中的变更或评审叙事。
rg -n --hidden '评审|上一?轮|旧版|老的|不再|以前|本版|遗留' --glob '*.zh.md' "$SCOPE"

# 英文 Markdown 中混入的作者语言。
rg -n --hidden '设计稿|评审|上一?轮|旧版|老的|不再|以前|本版|遗留|私有' --glob '*.md' --glob '!*.zh.md' "$SCOPE"

# 英文代码注释或标识符附近的中文残留；逐条看是否位于注释。
rg -n --hidden '设计稿|评审|上一?轮|旧版|老的|不再|以前|本版|遗留|私有|端' --glob '*.{ts,tsx,js,jsx,mjs,cjs,css,py,go,rs,java,kt}' "$SCOPE"
```

## 常见误报

以下例子在清理时被判定为正常，之后还会再出现：

- **工具性的 “used to”**：“the key used to sign requests” 表示用途，不是时间变化；时间义需要有过去的状态（“colors used to come from…”）。
- **运行时旧/新**：“the old connection drains before the new one accepts” 指切换中的存活对象，不是仓库状态。
- **流程文档中的 “this PR”**：讨论 PR 工作流的文档（“the PR body should…”、模板、流程说明）当然会说 PR；禁令针对的是文档采用某一个 PR 对代码的视角。
- **`v1` 是协议或路径段**：`/v1/chat` 端点和线格式里的名字是标识符，不是版本时点标签。
- **有归属物的 `§N`**：外部标准（如 RFC 9110 §10.1.5）和拥有自己章节编号的已提交文档可以按节引用。
- **对比性的 “actually” 和名词 “wait”**：都是普通英语，不算对冲；没有固定探针能找出全部，必要时扩大对冲模式。
- **运行时的 “today” 与记录的时间戳**：询问当前日期的提示词或测试使用自然时间，不是仓库版本标签；记录下来的 CLI 输出保留其原貌。若文字会到达模型或用户，任何改写仍须遵守行为证据规则。
- **中文译文里的“本版本”**：在带版本的产物语境里是 “this release” 的正常译法；受禁的是像 “this cut” 一样空泛的“本版”。
- **决策记录中的备选方案小节**：“rejected”出现在该小节是获准的体裁，不是评审过程编排。

完整判断规则见 [SKILL](../SKILL.md) 与 [校准样例](examples.md)。