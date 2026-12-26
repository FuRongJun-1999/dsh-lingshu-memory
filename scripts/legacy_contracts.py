"""M1 静态盘点。用 python -m scripts.legacy_contracts --help 查看用法。"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

from scripts.legacy_routes import (
    ALIASES,
    DELEGATES,
    DESTINATIONS,
    GIT_PINS,
    PINS,
    SOURCES,
    destination,
    parameter_plan,
)
from scripts.legacy_syntax import MCP, actions, branches, facts, literal, ref, schema


def _source_snapshot(root: Path, version: str):
    """功能名：核对一整套旧源码的原始字节。
    适用条件：固定提交的 Git 原件或已登记的 Windows 签出。
    子功能：每读一份便排除不匹配的清单，全部通过才解析同一份字节并返回实际摘要。
    不适用条件：不转换换行，不接受混搭，不导入旧代码或访问记忆库。
    """
    sources = {}
    candidates = [PINS[version], GIT_PINS[version]]
    if candidates[0].keys() != candidates[1].keys():
        raise ValueError("source_digest")
    for path in PINS[version]:
        with (root / path).open("rb") as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        digest = hashlib.sha256(raw).hexdigest()
        candidates = [pins for pins in candidates if pins[path] == digest]
        if not candidates:
            raise ValueError("source_digest")
        sources[path] = raw
    if json.loads(sources["package.json"])["version"] != version:
        raise ValueError("version")
    trees = {
        path: ast.parse(raw.decode("utf-8"), filename=path)
        for path, raw in sources.items()
        if path.endswith(".py")
    }
    return trees, dict(candidates[0])


def fixed_sources(root: Path, version: str):
    """功能名：读取核过来源的旧语法树。适用条件：只需要树的既有调用方。
    子功能：按整套摘要核对并取树。不适用条件：需要附带摘要时使用 inventory。
    """
    return _source_snapshot(root, version)[0]


def assignment(tree, name):
    """功能名：定位唯一声明。适用条件：模块顶层赋值。
    子功能：检查重名和缺项。不适用条件：导入模块求值。
    """
    (value,) = [
        s.value
        for s in tree.body
        if isinstance(s, ast.Assign)
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id == name
    ]
    return value


def function(trees, module, name):
    """功能名：定位委托处理。适用条件：唯一同名定义。
    子功能：覆盖类方法和模块函数。不适用条件：动态替换。
    """
    path = f"md_cg/{module}.py"
    (item,) = [
        n
        for n in ast.walk(trees[path])
        if isinstance(n, ast.FunctionDef) and n.name == name
    ]
    return path, item


def evidence(trees):
    """功能名：索引测试中的字面调用线索。适用条件：已校验的五个旧测试文件。
    子功能：分别标出操作和动作出现位置。不适用条件：断言该测试已运行或已经覆盖对应组合。
    """
    mentions = {}
    for path, tree in trees.items():
        if path.startswith("md_cg/test_"):
            for n in ast.walk(tree):
                if word := literal(n):
                    mentions.setdefault(word, set()).add(ref(n, path))
    return {k: sorted(v) for k, v in mentions.items()}


def sections(trees, handlers, tool, operation, nodes, entry):
    """功能名：关联声明、分派与下游。适用条件：旧版静态入口。
    子功能：兼容工具只追踪实际委托，时空图追到相应算子。不适用条件：按近似名称合并权限。
    """
    result = [(MCP, node) for node in nodes]
    delegate = None
    if tool == "stg":
        delegate = ("stg", operation)
    elif tool == "cg":
        if entry["impl"] != "inline":
            result.append((MCP, handlers[entry["impl"]]))
        delegate = DELEGATES.get(operation)
    else:
        for node in nodes:
            for part in node.body:
                if isinstance(part, ast.Return) and isinstance(part.value, ast.Call):
                    callee = ast.unparse(part.value.func)
                    if callee.endswith("_call") and callee in handlers:
                        result.append((MCP, handlers[callee]))
                        if callee == "_whitebox_call":
                            delegate = DELEGATES["whitebox"]
    if delegate:
        result.append(function(trees, *delegate))
    return result


def describe(
    trees, handlers, signatures, mentions, tool, operation, nodes, entry, permission
):
    """功能名：逐操作和动作生成静态映射。适用条件：已确认分派和旧工具形状。
    子功能：列声明外动作、各参数、缺省、检查点、失败和证据。不适用条件：生成可执行转发。
    """
    parts = sections(trees, handlers, tool, operation, nodes, entry)
    comparisons = actions(parts)
    shape = signatures[tool]
    declared = set(entry.get("actions", shape["actions"]))
    candidates = declared | set(comparisons)
    if not candidates or (tool == "cg" and operation == "status"):
        candidates.add("")
    implicit = entry.get("default_action")
    for action in sorted(candidates):
        target, effect = destination(tool, operation, action)
        body = facts(parts, action)
        params = set(entry.get("params", ())) | set(body["parameter_reads"])
        if tool != "cg":
            params.update(shape["params"])
        else:
            params.add("op")
            if action or declared:
                params.add("action")
            params.update(key for key, _ in entry["sigs"])
        yield {
            "tool": tool,
            "op": operation,
            "action": action or None,
            "declared": action in declared,
            "action_tests": comparisons.get(action, []),
            "source": [ref(node, path) for path, node in parts],
            "schema": tool,
            "parameters": sorted(params),
            "parameter_plan": {
                k: parameter_plan(tool, operation, k) for k in sorted(params)
            },
            "without_schema": sorted(params - shape["params"].keys()),
            "default": implicit,
            "signature_order": entry.get("sigs", ()),
            "fallthrough": (
                ref(nodes[-1].body[-1])
                if (operation, action)
                in {
                    ("review", "decide"),
                    ("forget", "forget"),
                    ("goal", "list"),
                    ("recent", "list"),
                }
                else None
            ),
            "dispatch_permission": permission,
            "possible_effect": effect,
            "target_review_only": target,
            "decision": "unsupported",
            "test_op_mentions": mentions.get(operation, []),
            "test_action_mentions": mentions.get(action, []),
            **body,
        }


def library(trees, rows):
    """功能名：核对库层默认值和权限重载。适用条件：旧 cg 直接调用。
    子功能：同时保留基类和受管类实现、签名、常量与异常位置。
    不适用条件：由分派词推断真正生效的身份、预算或下游行为。
    """
    path = "md_cg/mdcos.py"
    methods, defaults = {}, {}
    tree = trees[path]
    for name in ("DEFAULT_BUDGET", "DEFAULT_MAX_ITEM_TOKENS"):
        value = assignment(tree, name)
        defaults[name] = {"value": ast.literal_eval(value), "at": ref(value, path)}
    for path, class_name in (
        ("md_cg/mdcg.py", "MdCG"),
        ("md_cg/mdcos.py", "MdCGOS"),
        ("md_cg/mdcos.py", "MdCGSecure"),
        ("md_cg/security.py", "Principal"),
    ):
        (owner,) = [
            s
            for s in trees[path].body
            if isinstance(s, ast.ClassDef) and s.name == class_name
        ]
        for fn in owner.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            prefix = "cg.principal." if class_name == "Principal" else "cg."
            methods.setdefault(prefix + fn.name, []).append(
                {
                    "owner": owner.name,
                    "source": ref(fn, path),
                    "signature": ast.unparse(fn.args),
                    "checks": [
                        ref(n, path)
                        for n in ast.walk(fn)
                        if isinstance(n, ast.Call)
                        and any(
                            w in ast.unparse(n.func)
                            for w in ("require", "check", "allowed")
                        )
                    ],
                    "raises": [
                        ref(n, path) for n in ast.walk(fn) if isinstance(n, ast.Raise)
                    ],
                }
            )
    used = {"cg.principal.require_op"}
    for row in rows:
        calls = {s.split(" ", 1)[1] for s in row["calls"] if " cg." in s}
        # 此处是已加载字典的取值，另给出索引来源，不伪造同名库方法。
        row["index_origin"] = "cg._load_index" if "cg.index.get" in calls else None
        if row["index_origin"]:
            calls.remove("cg.index.get")
            used.add("cg._load_index")
        row["library_methods"] = sorted(calls & methods.keys())
        row["unresolved_methods"] = sorted(calls - methods.keys())
        used.update(row["library_methods"])
    return {"defaults": defaults, "methods": {k: methods[k] for k in sorted(used)}}


def matrix(trees):
    """功能名：构建只读 M1 清单。适用条件：两份核对过的语法树集合之一。
    子功能：交叉核对入口、工具声明、权限表和分派覆盖。不适用条件：动态调用等价验收。
    """
    server = trees[MCP]
    funcs = {n.name: n for n in server.body if isinstance(n, ast.FunctionDef)}
    schemas = schema(
        [*assignment(server, "KERNEL_TOOLS").elts, *assignment(server, "TOOLS").elts]
    )
    table = assignment(trees["md_cg/op_table.py"], "_OP_TABLE")
    ops = ast.literal_eval(table)
    permission = ast.literal_eval(assignment(server, "_MDCG_TOOL_OP"))
    aliases = ast.literal_eval(assignment(server, "_REQUIRE_ALIAS"))
    tools = branches(funcs["_dispatch"], "name")
    cg = branches(funcs["_cg_dispatch"], "op")
    stg = branches(funcs["_stg_call"], "op")
    if not (
        cg.keys() == ops.keys() == DESTINATIONS.keys()
        and stg.keys()
        == {"relation", "timeline", "anchors", "consistency", "state_chain"}
        and tools.keys() == schemas.keys() == permission.keys() | {"cg", "stg"}
        and permission.keys() == {"mdcg_" + k for k in ALIASES}
    ):
        raise ValueError("dispatch_coverage")
    mentions = evidence(trees)
    rows = []
    for tool, operation_set in (("cg", cg), ("stg", stg), ("alias", tools)):
        for op, nodes in operation_set.items():
            if tool == "alias" and op in {"cg", "stg"}:
                continue
            if tool == "cg":
                need = None if op == "help" else aliases.get(op, op)
            elif tool == "stg":
                need = "delegate:stg"
            else:
                verb = permission[op]
                need = ops.get(verb, {}).get("require") or verb
            rows.extend(
                describe(
                    trees,
                    funcs,
                    schemas,
                    mentions,
                    op if tool == "alias" else tool,
                    op,
                    nodes,
                    ops[op] if tool == "cg" else {},
                    need,
                )
            )
    action_keys = sorted((r["tool"], r["op"], r["action"] or "") for r in rows)
    fingerprint = hashlib.sha256(json.dumps(action_keys).encode()).hexdigest()
    if len(set(action_keys)) != 429 or fingerprint != (
        "a75cfbef2f9e0f2087ea9d6ce717c97cdd841d67d33b42a9824de474a160af3d"
    ):
        raise ValueError("action_coverage")
    return {
        "schemas": schemas,
        "library": library(trees, rows),
        "operation_table": {
            literal(k): {"at": ref(v, "md_cg/op_table.py"), **ops[literal(k)]}
            for k, v in zip(table.keys, table.values)
        },
        "shared": {
            key: ref(funcs[key])
            for key in (
                "tools_for_surface",
                "_tool_call_input_error",
                "call_tool",
                "_dispatch",
                "_op_require",
                "_action_sig",
                "_cg_call",
                "_cg_dispatch",
                "_stg_call",
            )
        },
        "rules": {
            "cg": "缺 op 时按 content、query 或 node_id、intent、兜底依次走 write、read、route、read。"
            "先显式 action，再按 signature_order 首个非 None 键，最后由处理器定缺省。"
            "ingest 非空 path 按 patterns、.jsonl、其余依次走 dir、jsonl、file。"
            "ccg 内层动作优先。status 省略动作按编号分流。read 和 route 缺 strict_conditions 填 False。"
            "root 仅 ref、index_code、index_doc 可指定。未知操作抛 ValueError。",
            "stg": "op 缺失或未知抛 ValueError。time_axis 缺省 observed。权限由下游复核。",
            "alias": "旧工具独立分派，无 cg 的动作推导。未知工具抛 ValueError。",
            "all": "call_tool 处理 as_unit 和 session，_dispatch 进行运行期复核。"
            "权限词只代表入口检查，须另验下游主体和数据范围。旧参数默认禁止透传。",
        },
        "action_sha256": fingerprint,
        "counts": {tool: sum(r["tool"] == tool for r in rows) for tool in schemas},
        "rows": rows,
    }


def inventory(root: Path, version: str):
    """功能名：绑定版本与盘点结果。适用条件：源码和测试齐备。
    子功能：记录证据、静态判定和关闭状态。不适用条件：授权迁移或接通旧工具。
    """
    trees, observed = _source_snapshot(root, version)
    return {
        "format": "legacy-actions-v1",
        "version": version,
        "commit": SOURCES[version],
        "source_sha256": observed,
        "runtime_equivalence": "NOT_RUN",
        "activation": "BLOCK",
        **matrix(trees),
    }


def main():
    """功能名：输出单版本清单。适用条件：只读源码目录。
    子功能：仅成功时写标准输出，失败不回显路径。不适用条件：传入旧数据目录。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--version", choices=tuple(SOURCES), required=True)
    args = parser.parse_args()
    try:
        report = inventory(args.source, args.version)
    except (OSError, KeyError, ValueError, SyntaxError, AttributeError, TypeError):
        print("BLOCK: fixed source or inventory mismatch", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(
        (
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode()
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
