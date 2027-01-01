"""Check 1.0 Python import boundaries without importing the scanned application."""

from __future__ import annotations

import argparse
import ast
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

if __package__:
    from .public_candidates import candidates
else:
    from public_candidates import candidates

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("framework", "shadow_runtime", "sandbox_runtime", "lingshu", "scripts")

# Application modules cannot depend on tools or tests. Only composition roots
# assemble the journal, readers and UI. Transports have narrower permissions.
ALLOWED = {
    "namespace": set(),
    "shared": {"shared"},
    "logic": {"logic", "shared"},
    "kernel": {"kernel", "shared"},
    "plugin": {"plugin", "kernel", "shared"},
    "workflow": {"workflow", "kernel", "plugin", "shared"},
    "disk": set(),
    "journal": {"journal", "kernel", "disk"},
    "session": {"kernel", "plugin", "workflow", "journal", "shared"},
    "http": set(),
    "studio_wire": set(),
    "dsh_wire": set(),
    "launcher": {"session", "http", "studio_wire", "dsh_wire", "kernel", "plugin", "workflow", "journal", "shared"},
    "shortcut": {"launcher"},
    "index": {"index", "disk", "logic", "shared"},
    "engine": {"engine", "index", "disk", "logic", "shared"},
    "surface": {"engine", "index", "disk", "logic"},
    "port": {"port", "surface", "engine", "index", "disk", "logic", "shared"},
    "host": {"host", "surface", "logic"},
    "config": {"wire"},
    "wire": {"surface", "host"},
    "sandbox": {"sandbox", "logic", "shared"},
}
EXACT = {
    "打开灵枢": "shortcut",
    "lingshu": "namespace",
    "lingshu.plugins": "namespace",
    "lingshu.adapters": "namespace",
    "framework": "namespace",
    "sandbox_runtime": "namespace",
    "sandbox_runtime.acceptance": "tool",
    "shadow_runtime": "namespace",
    "lingshu.desktop": "launcher",
    "lingshu.studio.backup_window": "session",
    "lingshu.persona": "session",
    "lingshu.persona_mcp": "launcher",
    "lingshu.reminder_worker": "launcher",
    "lingshu.codex_mcp": "launcher",
    "lingshu.self_mcp": "launcher",
    "lingshu.codex_inbox": "launcher",
    "lingshu.dsh_mcp": "launcher",
    "lingshu.dsh_bridge": "launcher",
    "lingshu.dsh_diary": "session",
    "lingshu.record_channel": "session",
    "lingshu.dsh_read": "workflow",
    "lingshu.adapters.dsh_wire": "dsh_wire",
    "lingshu.__main__": "launcher",
    "lingshu.legacy": "launcher",
    "lingshu.legacy_plan": "launcher",
    "lingshu.legacy_compare": "launcher",
    "lingshu.legacy_history": "launcher",
    "lingshu.history_scan": "session",
    "lingshu.legacy_network": "launcher",
    "lingshu.legacy_import": "launcher",
    "lingshu.managed_import": "launcher",
    "lingshu.import_run": "session",
    "lingshu.network_scan": "session",
    "lingshu.partition_scan": "session",
    "lingshu.graph_review": "launcher",
    "lingshu.graph_stage": "launcher",
    "lingshu.try_turns": "launcher",
    "lingshu.turns": "session",
    "lingshu.demo": "workflow",
    "lingshu.workflow": "workflow",
    "lingshu.studio": "namespace",
    "lingshu.studio.server": "http",
    "lingshu.studio.mcp": "studio_wire",
    "lingshu.studio.proposals": "studio_wire",
    "lingshu.studio.session": "session",
    "lingshu.studio.managed": "session",
    "lingshu.studio.unified": "session",
    "lingshu.studio.edit_flow": "workflow",
    "lingshu.studio.access": "session",
    "framework.attestation": "shared",
    "framework.scalars": "shared",
    "framework.protection_flags": "shared",
    "framework.date_hint": "shared",
    "framework.evidence_delivery": "shared",
    "framework.review_bundle": "shared",
    "shadow_runtime.durability": "disk",
    "lingshu.adapters.durability": "disk",
    "shadow_runtime.audit": "index",
    "shadow_runtime.writer_status": "index",
    "shadow_runtime.bucket_index": "index",
    "shadow_runtime.word_boundary": "index",
    "shadow_runtime.surface": "surface",
    "shadow_runtime.host_credentials": "host",
    "shadow_runtime.host_profile": "host",
    "shadow_runtime.host_session": "host",
    "shadow_runtime.shared_host": "host",
    "scripts.codex_config": "config",
    "scripts.lingshu_cli": "wire",
    "scripts.lingshu_mcp": "wire",
}
# Importer, module, symbol. File accesses use the exact normalized expression.
# A new call or import is a new edge even if its spelling duplicates another.
# Every listed edge must be needed exactly once. Delete it with its last use.
EXCEPTIONS = (
    ("scripts.codex_config", "lingshu.codex_mcp", "main"),
    ("scripts.lingshu_cli", "lingshu.__main__", "main"),
    ("scripts.lingshu_mcp", "lingshu.codex_mcp", "main"),
    ("lingshu.studio.server", "importlib.resources", "files"),
    ("lingshu.codex_mcp", "importlib.metadata", "version"),
    ("lingshu.self_mcp", "importlib.metadata", "version"),
    ("framework.api", "pathlib", ""),
    ("framework.contracts", "pathlib", ""),
    ("framework.spec", "pathlib", ""),
    ("framework.spec", "sys", ""),
    ("framework.api", "<file>", "path.read_text(encoding='utf-8')"),
    ("framework.contracts", "<file>", "p.read_text(encoding='utf-8')"),
    ("framework.migration", "<file>", "(ROOT / 'spec/compatibility.json').read_text(encoding='utf-8')"),
    ("framework.responses", "<file>", "p.read_text(encoding='utf-8')"),
    ("framework.spec", "<file>", "pathlib.Path(path or spec_dir() / 'core.json').read_text(encoding='utf-8')"),
    ("lingshu.studio.server", "<file>", "files('lingshu.studio').joinpath(name).read_bytes()"),
)
# Governance takes context as an argument. No implicit account, process, device
# or environment discovery in the policy, kernel or ranking paths.
TRANSPORT = {"http", "wire", "studio_wire", "dsh_wire", "config"}
STORE_TYPES = {"ShadowMarkdownStore", "FileStore", "MemoryStore"}
PURE = {"namespace", "logic", "shared", "kernel", "plugin", "workflow"}
LIBRARIES = frozenset(
    [
        "__future__",
        "ast",
        "base64",
        "bisect",
        "calendar",
        "collections",
        "copy",
        "dataclasses",
        "datetime",
        "fractions",
        "functools",
        "hashlib",
        "heapq",
        "itertools",
        "json",
        "math",
        "operator",
        "re",
        "types",
        "typing",
        "unicodedata",
    ]
)


def layer(name):
    """功能名：按模块名查职责层。适用条件：已将源码路径转换为包名。
    子功能：先匹配特例再按包和端口后缀归类。不适用条件：未知位置返回空值，不推测权限。
    """
    if name in EXACT:
        return EXACT[name]
    root, _, rest = name.partition(".")
    if root == "lingshu":
        return {"kernel": "kernel", "plugins": "plugin", "adapters": "journal"}.get(rest.split(".")[0])
    if root == "shadow_runtime":
        return "port" if name.endswith("_port") else "engine"
    return {"framework": "logic", "sandbox_runtime": "sandbox", "scripts": "tool"}.get(root)


def sources(root):
    """功能名：读取待检查的 Python 源码。适用条件：给定当前仓库根目录。
    子功能：复用公开候选清单，只读入口及登记源码目录，逐一核对必需位置。
    不适用条件：不导入应用，缺目录或不可读时终止。
    """

    files = {}
    missing = {*PACKAGES, "打开灵枢.py"} - {"shadow_runtime"}
    for path in candidates(root):
        rel = path.relative_to(root)
        if rel.suffix != ".py" or (len(rel.parts) > 1 and rel.parts[0] not in PACKAGES):
            continue
        if rel.parts[0] == "shadow_runtime":
            raise ValueError("retired runtime in product tree")
        missing.discard(rel.parts[0])
        files[rel.as_posix()] = path.read_text(encoding="utf8")
    if missing:
        raise ValueError(f"missing Python sources: {sorted(missing)}")
    return files


def dependencies(tree, package, modules, owner):
    """功能名：提取可定位的导入和受限操作。
    适用条件：已有语法树、所在包、已知模块名和调用方层次。
    子功能：解析相对及延迟导入，标出受限内置操作、插件直接引用存储的属性和文件访问。
    不适用条件：不能追踪改名、任意反射、运行时赋值或回调。
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, ""
        elif isinstance(node, ast.ImportFrom):
            parent = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                child = parent + "." + alias.name
                if child in modules:
                    yield node.lineno, child, ""
                else:
                    yield node.lineno, parent, alias.name
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in {"__import__", "eval", "exec"}:
                yield node.lineno, "<builtin>", node.id
        elif (
            isinstance(node, ast.Attribute)
            and (
                owner in {"plugin", "workflow"} and node.attr in {"_load", "store"}
                or owner == "session" and node.attr == "_load"
            )
        ):
            yield node.lineno, "<engine-storage>", node.attr
        elif isinstance(node, ast.Attribute) and owner in TRANSPORT and node.attr in STORE_TYPES:
            yield node.lineno, "<store>", node.attr
        elif isinstance(node, ast.Call) and owner in PURE | TRANSPORT:
            func = node.func
            method = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if method in {"open", "read_text", "read_bytes", "write_text", "write_bytes", "unlink", "touch"}:
                yield node.lineno, "<file>", ast.unparse(node)


def violation(modules, source, target, symbol):
    """功能名：判断单条依赖是否越层。适用条件：使用规范化的来源、目标和符号。
    子功能：核对层方向、引擎存储边界和受限库，返回原因或空值。
    不适用条件：不在这里消耗例外名额，也不判断多条边形成的环。
    """
    owner = layer(source)
    if target.split(".")[0] == "shadow_runtime" and "shadow_runtime" not in modules:
        return "retired runtime"
    if owner == "tool":
        return None
    if target == "<file>":
        return "direct file operation"
    if target == "<builtin>":
        return "forbidden builtin"
    if target == "<engine-storage>":
        return "direct engine storage access"
    if target == "<store>":
        return "transport store reference"
    top = target.split(".")[0]
    if target in modules:
        if symbol == "*":
            return "wildcard project import"
        if layer(target) not in ALLOWED[owner]:
            return f"forbidden {owner} -> {layer(target)}"
        if owner in TRANSPORT and symbol in STORE_TYPES:
            return "transport store reference"
    elif top in (*PACKAGES, "tests"):
        return "unresolved project import"
    elif owner in PURE and top not in LIBRARIES:
        return "outside the policy library set"
    elif top == "importlib":
        return "dynamic loader outside verification"
    return None


def application_cycle(edges: list[tuple[str, str, str]]) -> tuple[str, ...]:
    """功能名：找出工作台内的一条循环导入路径。
    适用条件：已收集所有静态导入，包括同层和函数内的依赖。
    子功能：按导入方到依赖方连边，无环时返回空元组，有环时返回首尾相同的路径。
    不适用条件：不把外部库、旧运行时或工具算作工作台模块，不穷举所有环。
    """
    graph = TopologicalSorter()
    for source, target, _ in edges:
        if source.startswith("lingshu.") and target.startswith("lingshu."):
            graph.add(target, source)
    try:
        graph.prepare()
    except CycleError as exc:
        return tuple(exc.args[1])
    return ()


def scan(files, exceptions=EXCEPTIONS):
    """功能名：复核源码分层、例外使用和工作台循环依赖。
    适用条件：源码按仓库相对路径给出，例外只允许每个精确符号使用一次。
    子功能：登记模块，逐边判定，检查冗余例外，最后核对工作台有向图。
    不适用条件：例外不能豁免循环导入，静态通过也不证明调用者有读取资格。
    """
    modules = {}
    for path in files:
        name = path[:-3].replace("/", ".").removesuffix(".__init__")
        if name in modules or not layer(name):
            raise ValueError(f"unmapped or duplicate module: {path}")
        modules[name] = path

    errors, edges, unused = [], [], set(exceptions)
    if len(unused) != len(exceptions):
        raise ValueError("duplicate layer exception")
    for name, path in sorted(modules.items()):
        owner = layer(name)
        package = name if path.endswith("/__init__.py") else name.rpartition(".")[0]
        tree = ast.parse(files[path], filename=path)
        for line, target, symbol in dependencies(tree, package, modules, owner):
            if target not in modules and "scripts." + target in modules:
                target = "scripts." + target
            edge = (name, target, symbol)
            if target in modules or edge in exceptions:
                edges.append(edge)
            reason = violation(modules, *edge)
            if reason and edge in unused:
                unused.remove(edge)
            elif reason:
                where = f"{path}:{line} {target}" + (f".{symbol}" if symbol and target != "<file>" else "")
                errors.append(f"{where} {reason}")
    errors.extend("stale layer exception: " + " ".join(edge) for edge in sorted(unused))
    cycle = application_cycle(edges)
    if cycle:
        errors.append("application import cycle: " + " -> ".join(cycle))
    return modules, edges, errors


def main():
    """功能名：从命令行检查依赖。适用条件：可读的源码检出。
    子功能：按需打印边及例外，报告异常和层间问题，返回进程状态。
    不适用条件：不修改层规则或自动登记例外。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--list", action="store_true", help="show layers, project imports and reviewed exceptions"
    )
    args = parser.parse_args()
    try:
        modules, edges, errors = scan(sources(ROOT))
    except (ValueError, OSError, SyntaxError, ImportError) as exc:
        print("LAYER CHECK: FAIL", exc)
        return 1
    if args.list:
        for name in sorted(modules):
            print(layer(name), name)
        for src, dst, symbol in sorted(edges):
            tag = " [exception]" if (src, dst, symbol) in EXCEPTIONS else ""
            print(src, "->", dst + (("." + symbol) if symbol else "") + tag)
    for error in errors:
        print("FAIL:", error)
    if not errors:
        print(f"LAYER CHECK: PASS ({len(modules)} modules, {len(edges)} edges, {len(EXCEPTIONS)} exceptions)")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
