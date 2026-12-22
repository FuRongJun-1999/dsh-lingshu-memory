"""Generate role-based workspace index without inspecting private artifacts."""
from __future__ import annotations
import argparse
import pathlib

if __package__:
    from .public_candidates import candidates
else:
    from public_candidates import candidates

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIR_ROLES = {".agents": "项目内 agent skills（文档写作规范等，供开发代理按需加载）", "standards": "可跨项目复用的通用开发规范、工程方法与调研依据", "lingshu": "本地记忆内核、可替换部件、存储适配器和中文工作台","sandbox_runtime": "显式隔离合成执行，不接生产",
    "shadow_runtime": "M4/M5纯文本MD真源+JSON结构化索引影子运行时（隔离验证，禁封闭二进制）", ".github": "跨平台公开CI", "docs": "架构、恢复、安全、迁移与ADR", "spec": "结构化契约真源与冻结锁", "framework": "纯参考模型与CCG兼容协议边界（无存储/认证）", "scripts": "规格、索引、合规和门禁工具", "tests": "独立预期样例与变异自证"}
ROOT_FILES = {"打开灵枢.py": "灵枢 1.0 试行版桌面入口", "README.md": "项目入口与状态", "pyproject.toml": "可安装包、lingshu 命令及工作台文本资源", "LICENSE": "MIT许可", "CONTRIBUTING.md": "贡献与验证纪律", "SECURITY.md": "漏洞报告边界", "WORKSPACE_INDEX.md": "本生成索引", ".gitignore": "本地产物排除", ".gitattributes": "文本格式"}


def rendered():
    dirs = {p.name for p in ROOT.iterdir() if p.is_dir() and p.name != ".git"}
    files = {p.name for p in ROOT.iterdir() if p.is_file() and p.name != ".git"} | {"WORKSPACE_INDEX.md"}
    # Keep missing-root checks independent of Git (empty roots in fixtures
    # and a freshly generated index). Only extra roots need classification.
    extra = (dirs - DIR_ROLES.keys()) | (files - ROOT_FILES.keys())
    if extra:
        public = {p.relative_to(ROOT).parts[0] for p in candidates(ROOT)}
        dirs -= extra - public
        files -= extra - public
    if dirs != set(DIR_ROLES) or files != set(ROOT_FILES):
        raise ValueError("unregistered or missing roots: " + repr((dirs ^ set(DIR_ROLES), files ^ set(ROOT_FILES))))
    lines = ["# 工作区索引（生成）", "", "先按职责定位文件；新增根目录/文件须改本脚本登记后重生成。", "", "## 目录", ""]
    lines += ["- " + name + ": " + role for name, role in sorted(DIR_ROLES.items())]
    lines += ["", "## 根文件", ""]
    lines += ["- [" + name + "](<" + name + ">): " + role for name, role in sorted(ROOT_FILES.items())]
    lines += ["", "## 关键入口", "", "- [记忆全景](<docs/MEMORY_ATLAS.md>) / [工作台](<docs/MEMORY_STUDIO.md>) / [插件接口](<docs/KERNEL_PLUGINS.md>) / [验证记录](<docs/STUDIO_EVIDENCE.md>) / [内核](<lingshu/kernel/__init__.py>) / [插件](<lingshu/plugins/search.py>)", "- [规格](<spec/core.json>) / [生成规范](<docs/CONTRACTS.generated.md>)", "- [模型](<framework/model.py>) / [测试](<tests/test_model.py>)", "- [架构](<docs/ARCHITECTURE.md>) / [路线](<docs/ROADMAP.md>)", "- [总门禁](<scripts/check_all.py>)", "- [MCP 适配器](<scripts/lingshu_mcp.py>) / [协议与边界](<docs/MCP.md>)", ""]
    return "\n".join(lines)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    target = ROOT / "WORKSPACE_INDEX.md"
    text = rendered()
    if args.write:
        target.write_text(text, encoding="utf-8", newline="\n")
        print("generated workspace index")
        return 0
    if not target.exists() or target.read_text(encoding="utf-8") != text:
        raise ValueError("workspace index stale")
    print("PASS: workspace index")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as e:
        print("FAIL:", str(e))
        raise SystemExit(1)
