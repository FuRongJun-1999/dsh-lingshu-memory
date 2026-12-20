# 推理过程泄漏的校准样例

以下为来自上游实践的校准样例，用来说明判断方式，不是某项目的硬规则。样例故意引用泄漏措辞；其中的路径、编号和名称均为示意。

用它们辨认背后的原则，不要当作可套用的模板。[召回探针](recall-batteries.md) 的排除规则会跳过本技能自己的校准文件，因此这里引用的泄漏原文不是在别处继续使用的许可。

## 失效引用

### 有已提交归属物的决策序号

**泄漏：** “Slash input resolves against the visible catalog (decision 21).”

**修正：** “Slash input resolves against the visible catalog — the plain-text reference decision, owned by the web input pipeline decision record.”

序号在当前版本无法解析；决策的名称和归属文档可以。每份文件首次提及时给出归属物的名称与路径（在支持链接的位置用链接），之后可用可检索的名称。

### 无归属物的决策序号

**泄漏：** “The registry rejects duplicate names (decision 7: names are flat, no namespacing).”

**修正：** “The registry rejects duplicate names; names are flat, with no namespacing.”

没有已提交的归属物，所以删掉编号；但它的事实从句（名称是扁平的）必须独立重述，不能连事实一起删。

### 审计项代码

**泄漏：** “Rendering is pure: same snapshot, same string (audit R3).”

**修正：** “Rendering is pure: same snapshot, same string.”

仓库中没有该审计文档；审计代码不承载任何命题。

### 未提交草稿的章节号

**泄漏：** “Layering follows the design (v2 §3.2): `src/core/` is the pure core.”

**修正：** “Layering: `src/core/` is the pure core.”

未提交草稿的 §N 无法解析。对比：“escapes per RFC 9110 §10.1.5”可以保留，因为外部标准在仓库外按设计可解析；拥有自己章节编号的已提交文档也可按章节引用。

### 计划阶段标签

**泄漏：** “`src/client/` is the shell (T4); the P-I migration owns the adapters.”

**修正：** “`src/client/` is the shell; the adapters live in `src/client/adapters/`.”

阶段标签指向没有落地的计划。用该阶段产生的东西替换标签。

## PR 与堆叠视角

### 持久正文里的堆叠位置

**泄漏：** “A future remote backend implements this interface (the sandbox backend is a later PR in this stack).”

**修正：** “A remote backend can implement this interface without changing the render layer.”

持久正文看不到 PR 堆叠。保留扩展点契约；待完成的工作归 PR 本身、有归属的待办或 issue。

### README 中的 “this PR”

**泄漏：** “This PR adds cursor-based pagination to the session list.”

**修正：** “The session list paginates by cursor.”

README 比任何 PR 活得久；把机制写成当前事实。

## 变更叙事与时点标签

### 带 PR 号的旧事

**泄漏：** “Colors used to come from `--widget-*` tokens, which nothing defined, so it always rendered the fallbacks; the alias tokens fixed that (PR #88).”

**修正：** “Colors come from the alias tokens; an undefined token renders the fallbacks.”

两个仍然成立的事实（当前机制与持续存在的失败行为）保留为现在时。bug 的生平属于 PR 和决策记录。

### 移除叙事

**泄漏：** “The `probe` field is gone with the removal cut; badges ride the generic projection pair now.”

**修正：** “Badges use the generic projection pair.”

没见过 `probe` 的读者不会从“它不在了”获得信息；“now” 与已删除的过去对比也是时点标签。

### 已修复回归改为现在时反事实

**泄漏：** “This used to double-encode multibyte labels.”

**修正：** “Without the byte-length guard, multibyte labels double-encode.”

回归钉子保留为现在时反事实，并点名守卫条件；“used to”让钉子变成仓库考古。

### 索引式时点标签

**泄漏：** “Batch rendering is synchronous this cut; the async path is roadmap work.”

**修正：** “Batch rendering is synchronous.” 待办放在有归属的跟踪项或项目允许的待办标记里。

“this cut”、“v1”、“today”会在合并后立即过时。决策记录的历史小节里可以使用历史阶段名（“the first cut shipped X”）；索引式形式在哪都不过关。

## 评审过程

### 评审结论当正文

**泄漏：** “Rejected in review: caching the resolved spec. We keep resolution per-call.”

**修正（在决策记录的备选方案小节）：** “**Caching the resolved spec.** Rejected: the spec depends on per-call cwd, so a cache keyed by request would serve stale roots.”

“备选方案”是获准的体裁；评审者和评审轮次不是理由的一部分。

### 草稿序号

**泄漏：** “As of v5 of this note, the loader also validates manifests.”

**修正：** “The loader validates manifests.”

已实施的记录陈述已交付的现实；它自己的修订史属于版本控制。

## 写给审稿人的辩解

### 为类型转换辩护

**泄漏：** “The cast is safe — the SDK constructed the object, it simply doesn't declare the optionals strictly enough.”

**修正：** “The SDK constructs this object with every optional populated; the declared type is looser than the runtime guarantee.”

写出维护者不能破坏的不变量。代码里能看到该不变量时，删掉注释；“it simply…”是在回答一个当前版本并不会提出的反对意见。

### 求助评审权威

**泄漏：** “This is correct because the reviewer confirmed the wrapping order.”

**修正：** 删除；包裹顺序已经写在函数的 `@returns` 里。

正确性断言应引用不变量或测试，不引用人。

## 复述和推导

### 控制流旁白

**泄漏：** “First we normalize the label, then we truncate it, then we wrap it.”

**修正：** 删除；下面的三行代码已经说明同一件事。

### 测试走查

**泄漏：** “This test creates a session, sends two messages, waits for the second reply, and then asserts the log has four entries.”

**修正：** “Two round-trips must produce exactly four log entries — the projection dedupes the shared prefix.”

只保留非显然的断言理由；走查复述了测试主体。

## 对冲与规划残留

### 无归属的推迟

**泄漏：** “Probably fine to render eagerly for now.”

**修正：** 删除；这次推迟已经有有归属的待办标记。没有标记时，建立有负责人的跟踪项，不要留下对冲词。

### 模糊的容量判断

**泄漏：** “A 64 KiB buffer should be enough for most cases.”

**修正：** “64 KiB holds the largest observed frame (48 KiB) with headroom; a larger frame fails loudly in `decode`.”

用实际边界和越界时的失败行为替换对冲。

## 作者语言混入

**泄漏：** “The renderer runs on the client 端; see the 设计稿 for spacing. ---- 私有 ----”

**修正：** “The renderer runs on the client side; spacing follows the Figma frame `widget-badges`.”

工作语言的碎片和会话分隔符是转写残留。Figma 帧名保留：它是设计上可解析到仓库外的来源。

### 多语言版本中的代码块

**两边都泄漏：** 逐字代码块里写着 `// 更新这里 before returning`。

**两边都修正：** 改成 `// Update this before returning.`

同一段代码在多个语言版本中逐字一致。修正一次并复制到各版本；给中文版单独翻译代码注释会破坏一致性，即使两边各自都通顺。

## 行为可见的候选

**可疑：** 一段导出的 API 注释说 “available for now”，而生成器把这句复制进模型可见的目录。

**错误做法：** 在纯文案清理里只改源句，或只手改生成的目录。

**正确做法：** 追踪源句生成出的所有表面，更新拥有者，重新生成所有派生物，并更新所属的行为测试或快照。对于界面字符串，还要包含项目要求的界面验证。如果授权范围内没有拥有该行为的场景，保持原样并报告延后。

## 不删的项

### Issue 引用在任何表面都持久

**保留：** “The cap applies to the complete rendered value, wrappers included (issue #1470 owns the follow-up).”

一次没有校准的清理删过它，理由是 issue 引用属于决策记录。方向反了：issue 从当前版本的任何表面都可解析，而 “#N owns the follow-up” 正是 README 中推迟工作的合法去处。决策记录和事故复盘额外允许的是把已合并 PR 当证据引用。

### 失效的域名不是“点出归属”

**删除：** “Badge renderer over the widget seam (see the widget-rendering RFC).”

有人把它当作“按主题点出归属文档”而留下。测试看的是可解析性，不是形式：没有已提交文件叫 “the widget-rendering RFC”，所以这是死指针。有已提交归属物就改指它，否则删除。

### 抑制指令的理由

**保留（改正后）：** `// lint-disable-next-line some-rule -- the one-element literal guarantees index 0.`

理由从句是必需文字。若理由为假（例如原文声称“上面的循环守卫保证帧存在”，但代码里没有这个循环），改正理由，绝不删除。

### 实测边界

**保留：** “Depth cap (measured: 512 nests ≈ 0.15s synchronous; 4096 blocks the loop).”

测量把常数钉在有依据的数值上；“measured” 是区分数据和猜测的来源信息。

### 运行时旧/新不是变更历史

**保留：** “The old connection drains before the new one accepts.”

这里的 “old” 和 “new” 指切换中的两个存活对象，不是仓库的两个历史状态。变更叙事禁令针对仓库历史，不针对生命周期词汇。

### 运行时自然时间不是时点标签

**保留：** “What is today's date?”

提示词问的是运行时时钟；“today” 并没有与仓库过去对比。因为文本到达模型，任何改写仍然需要对应的行为证据。

## 过度纠正陷阱

以下每一类都在上游清理中出现过，并在评审时被发现。删减前先列出该段的事实命题。

### 把义务改成背书

**原文：** “These direct registrations are exceptions pending migration to slots.”

**过度纠正：** “These direct registrations are sanctioned exceptions.”

**正确：** 同原文。

“pending migration” 是义务；“sanctioned” 祝福了现状。删短时把句子的强度反转了。

### 把假想升格为已交付功能

**原文：** “A future IPC-based shell subclasses the executor and overrides spawn.”

**过度纠正：** “An IPC-based shell subclasses the executor and overrides spawn.”

**正确：** “A hypothetical IPC-based shell — no such shell exists — would subclass the executor and override spawn.”

只删未来标记，会把设计示意变成“这个类已经交付”。明确标出它是假想，而不是只去掉未来时态。

### 连推导旁边的事实一起删

**原文：** “The gate notice narrates the check order; the notice text is also what the docs type-check compiles against.”

**过度纠正：** 整句删除。

**正确：** “The notice text is what the docs type-check compiles against.”

半句是叙事，另一半是承载耦合。命题共享一行时，删从句，不删整句。

### 保留数字却丢掉来源

**原文：** “The 4 MiB ceiling is measured: the largest generated Python typing module is 3.1 MiB.”

**过度纠正：** “The ceiling is 4 MiB; the largest generated Python typing module is 3.1 MiB.”

**正确：** 保留 “measured”。

没有 “measured”，3.1 MiB 读起来像定义而不是观测，也没人会在提高上限前重新测量。
