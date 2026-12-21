"""旧版 Python 分派语法取证。只读固定源码，分支裁剪只接受可判定的动作比较。"""

from __future__ import annotations

import ast
from collections import defaultdict

MCP = "md_cg/mcp_server.py"


def ref(node, path=MCP):
    """功能名：标注源码范围。适用条件：有位置的语法节点。
    子功能：保留首末行和文件。不适用条件：运行时调用栈。
    """
    return f"{path}:{node.lineno}-{node.end_lineno}"


def literal(node):
    """功能名：读取字面文本。适用条件：语法树。子功能：排除表达式。
    不适用条件：解释代码或推断动态值。
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def branches(function, key):
    """功能名：定位入口分派。适用条件：顶层等值分支。
    子功能：同名分支全部保留。不适用条件：递归推测运行路径。
    """
    result = defaultdict(list)
    for statement in function.body:
        if not isinstance(statement, ast.If):
            continue
        test = statement.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == key
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and (name := literal(test.comparators[0]))
        ):
            result[name].append(statement)
    return dict(result)


def action_test(node):
    """功能名：提取动作字面量。适用条件：动作等值或集合判断。
    子功能：保留别名和反向比较。不适用条件：把不等排除项当作已支持动作。
    """
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        return None
    left = node.left
    if not (
        (isinstance(left, ast.Name) and left.id in ("act", "action"))
        or (isinstance(left, ast.Call) and "get('action'" in ast.unparse(left))
    ):
        return None
    op, other = node.ops[0], node.comparators[0]
    if isinstance(op, (ast.In, ast.NotIn)) and isinstance(
        other, (ast.Tuple, ast.List, ast.Set)
    ):
        names = tuple(literal(n) for n in other.elts)
    elif isinstance(op, (ast.Eq, ast.NotEq)):
        names = (literal(other),)
    else:
        return None
    if names and all(name is not None for name in names):
        return names, isinstance(op, (ast.Eq, ast.In))
    return None


def actions(sections):
    """功能名：列出分派中出现的动作。适用条件：已固定的处理段。
    子功能：区分比较位置和正反方向。不适用条件：把声明等同于可执行性。
    """
    result = defaultdict(list)
    for path, section in sections:
        for node in ast.walk(section):
            if test := action_test(node):
                names, positive = test
                for name in names:
                    if name:
                        result[name].append(
                            {"at": ref(node, path), "positive": positive}
                        )
    return result


def selected(node, action):
    """功能名：取可能经过的语句。适用条件：固定动作。
    子功能：仅裁剪单一动作判据的互斥分支，其他判断全部保留。
    不适用条件：证明可达性或断定某个调用必然发生。
    """
    yield node
    if action and isinstance(node, ast.If) and (test := action_test(node.test)):
        names, positive = test
        for child in node.body if (action in names) == positive else node.orelse:
            yield from selected(child, action)
    else:
        for child in ast.iter_child_nodes(node):
            yield from selected(child, action)


def argument(node):
    """功能名：识别取参表达式。适用条件：字典索引、辅助函数、缺省取值。
    子功能：保留显式默认和 or 短路语义。不适用条件：执行表达式。
    """
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return argument(node.values[0])
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id in {"a", "args", "o", "params", "kwargs", "opts", "options"}:
            return literal(node.slice)
    if isinstance(node, ast.Call) and node.args:
        if isinstance(node.func, ast.Attribute) and node.func.attr in {
            "get",
            "pop",
            "setdefault",
        }:
            if ast.unparse(node.func.value) in {
                "a",
                "args",
                "o",
                "params",
                "kwargs",
                "opts",
                "options",
            }:
                return literal(node.args[0])
        if (
            isinstance(node.func, ast.Name)
            and node.func.id.endswith("_arg")
            and len(node.args) > 1
        ):
            return literal(node.args[1])
    return None


def facts(sections, action):
    """功能名：生成参数、检查、错误和调用证据。
    适用条件：单一动作在分派段内的静态盘点。子功能：关联行号、保留缺省判据和错误响应。
    不适用条件：推断下游所有副作用或承诺异常等价。
    """
    reads, guards, errors, calls, fields = defaultdict(set), set(), set(), set(), set()
    choices, supplied = set(), set()
    for path, section in sections:
        for node in selected(section, action):
            if key := argument(node):
                reads[key].add(f"{ref(node, path)} {ast.unparse(node)}")
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in ("act", "action")
                for t in node.targets
            ):
                choices.add(f"{ref(node, path)} {ast.unparse(node.value)}")
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                if any(
                    s in name
                    for s in (
                        "require",
                        "principal",
                        "can_",
                        "guard",
                        "check_path",
                        "check_export",
                    )
                ):
                    guards.add(f"{ref(node, path)} {ast.unparse(node)}")
                if name.startswith(("cg.", "stg.", "_ex.", "whitebox.", "sources.")):
                    calls.add(f"{ref(node, path)} {name}")
                    supplied.update(
                        f"{ref(k, path)} {name} {ast.unparse(k)}" for k in node.keywords
                    )
            if isinstance(node, ast.Raise):
                errors.add(f"{ref(node, path)} {ast.unparse(node)}")
            if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
                for k, v in zip(node.value.keys, node.value.values):
                    if name := literal(k):
                        fields.add(name)
                        if name in {"error", "errors", "denied", "reason"}:
                            errors.add(f"{ref(v, path)} {name}={ast.unparse(v)}")
    return {
        "parameter_reads": {k: sorted(v) for k, v in sorted(reads.items())},
        "guards": sorted(guards),
        "errors": sorted(errors),
        "calls": sorted(calls),
        "return_fields": sorted(fields),
        "action_defaults": sorted(choices),
        "forwarded_arguments": sorted(supplied),
    }


def schema(tools):
    """功能名：提取旧工具的参数形状。适用条件：两份固定版本的 _s 和 _p。
    子功能：必填、类型、额外约束、旧工具动作声明。不适用条件：调用描述构造函数。
    """
    result = {}
    for tool in tools:
        record = {literal(k): v for k, v in zip(tool.keys, tool.values)}
        name, shape = literal(record["name"]), record["inputSchema"]
        if not name or name in result or ast.unparse(shape.func) != "_s":
            raise ValueError("schema")
        params, declared = {}, []
        for pair in shape.keywords:
            p = pair.value
            if not pair.arg or ast.unparse(p.func) != "_p" or len(p.args) not in (2, 3):
                raise ValueError("parameter")
            params[pair.arg] = {
                "type": ast.literal_eval(p.args[0]),
                "at": ref(p),
                "required": len(p.args) == 3 and ast.literal_eval(p.args[2]) is True,
                "constraints": {k.arg: ast.unparse(k.value) for k in p.keywords},
            }
            if pair.arg == "action" and name.startswith("mdcg_"):
                declared = literal(p.args[1]).split("|")
        result[name] = {"at": ref(tool), "params": params, "actions": declared}
    return result
