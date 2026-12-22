# 文档写作 Skills

本目录包含三个用于说明文本写作与评审的 Agent Skill：`dsh-doc-standards`（文档结构、归属与篇幅）、`dsh-prose-standard`（说明文本的契约与取舍）和 `dsh-trim-cot-leakage`（清理推理过程残留）。

## 来源与改写

- 来源：DeepSeek Harness（`deepseek-ai/deepseek-harness`）的 `.agents/skills/`，提交 `f4d1d3fb253d33627ea8f5a33cbe32d38cd433cc`。上游后来在 `0b5eba0c8d` 中把 `dsh-doc-standards` 重构为 `dsh-doc-writing`；本目录按用户要求保留原名称与三项拆分。
- 改写：保留通用的判断标准、分类、工作流和校准样例；移除对上游仓库内部文档、命令与术语体系的依赖；正文与描述改为中文，并把对项目专有路径的引用改为“读取目标项目自己的规范”。校准样例与检索探针仍来自上游实践，只用于说明判断方式。
- 来源提交：<https://github.com/deepseek-ai/deepseek-harness/tree/f4d1d3fb253d33627ea8f5a33cbe32d38cd433cc/.agents/skills>
- 许可：MIT。原始版权声明：Copyright (c) 2026 DeepSeek。

## MIT License

```text
MIT License

Copyright (c) 2026 DeepSeek

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
