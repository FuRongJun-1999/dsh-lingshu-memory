"""复核旧 MCP 动作和 DSH 事件清单。只读指定提交的 Git 对象，不安装或执行旧版。"""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from scripts.legacy_contracts import assignment, matrix, sections
from scripts.legacy_routes import GIT_PINS, SOURCES
from scripts.legacy_syntax import MCP, actions, branches, schema

LAST = "271e7d4d441c45f24da48f2c1f25bc2f5133cea0"
VERSIONS = {**SOURCES, "0.12.1": LAST}


def blob(repo: Path, commit: str, path: str) -> bytes:
    """功能名：读取固定源文件。适用条件：门户的完整可信 Git 历史。
    子功能：读取原始字节，不检出，不使用工作树里的同名旧文件。不适用条件：不读取用户记忆或运行旧插件。
    """
    return subprocess.check_output(["git", "-C", str(repo), "--no-replace-objects", "cat-file", "blob",
                                    commit + ":" + path])


def operations(trees: dict) -> set[tuple[str, str, str]]:
    """功能名：核对声明、分派与动作字面量。适用条件：指定旧版 Python 源树。
    子功能：使用旧清单的分支和委托解析器，单独比对 0.12.1 新工具。不适用条件：不外推旧的权限映射。
    """
    server = trees[MCP]
    handlers = {n.name: n for n in server.body if isinstance(n, ast.FunctionDef)}
    tools = branches(handlers["_dispatch"], "name")
    cg = branches(handlers["_cg_dispatch"], "op")
    stg = branches(handlers["_stg_call"], "op")
    ops = ast.literal_eval(assignment(trees["md_cg/op_table.py"], "_OP_TABLE"))
    names = ast.literal_eval(assignment(server, "_MDCG_TOOL_OP"))
    shapes = schema([*assignment(server, "KERNEL_TOOLS").elts, *assignment(server, "TOOLS").elts])
    assert tools.keys() == shapes.keys() == names.keys() | {"cg", "stg"}
    assert cg.keys() == ops.keys()
    if "mdcg_adopt" in names:
        assert names["mdcg_adopt"] == "write"
    keys = set()
    for tool, routes in (("cg", cg), ("stg", stg), ("alias", tools)):
        for op, nodes in routes.items():
            if tool == "alias" and op in ("cg", "stg"):
                continue
            name = op if tool == "alias" else tool
            entry = ops[op] if tool == "cg" else {}
            body = sections(trees, handlers, name, op, nodes, entry)
            candidates = set(entry.get("actions", shapes[name]["actions"])) | set(actions(body))
            if not candidates or (name == "cg" and op == "status"):
                candidates.add("")
            keys.update((name, op, action) for action in candidates)
    return keys


def collect(repo: Path, version: str) -> dict:
    """功能名：重建指定发行版的工具清单。适用条件：源对象存在且包名版本匹配。
    子功能：对登记过的版本复核原摘要，按同一份文件表解析 0.12.1，重算操作与动作集合。
    不适用条件：不能证明同名参数、权限、结果或运行时行为一致。
    """
    commit = VERSIONS[version]
    pins = GIT_PINS.get(version, GIT_PINS["0.12.0"])
    sources = {name: blob(repo, commit, name) for name in pins}
    assert json.loads(sources["package.json"])["version"] == version
    hashes = {name: sha256(value).hexdigest() for name, value in sources.items()}
    assert version not in GIT_PINS or hashes == pins
    trees = {path: ast.parse(raw.decode(), filename=path) for path, raw in sources.items() if path.endswith(".py")}
    keys = operations(trees)
    fingerprint = sha256(json.dumps(sorted(keys)).encode()).hexdigest()
    if version in GIT_PINS:
        assert matrix(trees)["action_sha256"] == fingerprint
    return dict(version=version, commit=commit, files=hashes, keys=keys, action_sha256=fingerprint)


def legacy_gate(repo: Path):
    """功能名：核查新增旧版反馈的适用范围。适用条件：0.12.1 固定源码。
    子功能：定位旧审批、资格、保护和拒收入口。不适用条件：不据此声称重现用户资料或修复旧插件。
    """
    setup = blob(repo, LAST, "src/lib/setup_workflow.ts").decode()
    assert "review:'manual'" in setup and "review:['list','records']" in setup
    print("#1196 manual setup, review read actions list and records")
    assert b"judge_ranking" not in blob(repo, LAST, MCP)
    assert b"judge_ranking" not in blob(repo, LAST, "md_cg/op_table.py")
    assert b"judge_ranking: bool = False" in blob(repo, LAST, "md_cg/mdcos.py")
    print("#1197 no judge_ranking in old server and operation table, optional in backend")
    tree = ast.parse(blob(repo, LAST, "md_cg/protect.py").decode())
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert {"_fm", "_file_newer", "is_protected"} <= functions
    assert not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id == "_file_newer" for n in ast.walk(tree))
    print("#1198 _file_newer declared, no local direct call in protect.py")
    pipeline = blob(repo, LAST, "md_cg/writepipe.py").decode()
    assert 'cg.add_rejected(audit.redact_forbidden(a.get("content") or "")[:200]' in pipeline
    assert b"def _rejected_nid(hypothesis)" in blob(repo, LAST, "md_cg/mdcg.py")
    print("#1199 first 200 characters of redacted rejected content used as hypothesis")


def main():
    """功能名：核对旧入口覆盖。适用条件：工程源码和含旧标签的门户仓。
    子功能：逐版统计旧分派、主要事件和开关，列出七工具并核对验收表。不适用条件：不将静态清单算成旧插件运行或新版接通。
    """
    if not __debug__:
        raise SystemExit("请启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portal", type=Path)
    args = parser.parse_args()
    previous = None
    for version in VERSIONS:
        result = collect(args.portal, version)
        keys = result["keys"]
        print(version, result["commit"], len(result["files"]), "files", len({name for name, _, _ in keys}),
              "tools", len(keys), "actions", result["action_sha256"])
        if previous is not None:
            extra = {("mdcg_adopt", "mdcg_adopt", "")} if version == "0.12.1" else set()
            assert keys == previous["keys"] | extra
            print("changed files", [f for f in result["files"] if result["files"][f] != previous["files"][f]])
        previous = result
    audit = (Path(__file__).resolve().parents[1] / "docs/V4_ENTRY_AUDIT.md").read_text("utf8")
    for group in ("cg", "stg", "mdcg_"):
        listed = [word for cell in re.findall(rf"^\| {group} \| ([a-z_ ]+) \|", audit, re.M) for word in cell.split()]
        actual = {op.removeprefix("mdcg_") for name, op, _ in keys if name.startswith(group)}
        assert set(listed) == actual and len(listed) == len(actual)
        print(group, "documented operations", len(actual))
    hooks = blob(args.portal, LAST, "src/hooks.ts").decode()
    entry = blob(args.portal, LAST, "src/index.ts").decode()
    for event in ("system-prompt/assemble", "session/event", "session/disposed"):
        assert "on('" + event + "'" in hooks
    defaults = re.search(r"\.default\(\{ userMessage: true, (.+?) \}\)", entry)
    assert defaults and "autoRecall: true" in defaults[1]
    print("DSH", defaults[0])
    tools = blob(args.portal, LAST, "src/tools.ts").decode()
    names = {name for name, _, _ in keys}
    for label, count in (("CORE_TOOLS", 2), ("BRAIN_TOOLS", 30)):
        block = tools.split("export const " + label + " = [", 1)[1].split("] as const", 1)[0]
        group = set(re.findall(r"'([a-z_]+)'", re.sub("//.*", "", block)))
        assert len(group) == count and group <= names
        print(label, count, "outside preset", sorted(names - group) if count > 2 else len(names - group))
    legacy_gate(args.portal)
    from lingshu.persona_mcp import TOOLS
    print("current MCP", sorted(TOOLS))
    assert set(TOOLS) == {"identity", "memory_status", "remember", "recall", "reflect", "update_memory", "forget"}


if __name__ == "__main__":
    main()
