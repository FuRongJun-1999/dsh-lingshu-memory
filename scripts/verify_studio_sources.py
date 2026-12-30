"""在开发环境核对工作台依赖与函数说明。读取语法树，不加载应用。"""

import re
from collections.abc import Iterator, Mapping
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from tree_sitter import Language, Node, Parser
import tree_sitter_javascript

from scripts.function_notes import incomplete_fields


_ROOT = Path(__file__).resolve().parents[1]
_PARSER = Parser(Language(tree_sitter_javascript.language()))


def _walk(node: Node) -> Iterator[Node]:
    """功能名：遍历语法树。
    适用条件：已成功解析一个脚本。
    子功能：依次返回定义、方法、导入及其嵌套节点。
    不适用条件：不执行代码或追踪变量值。
    """
    yield node
    for child in node.named_children:
        yield from _walk(child)


def _definition(node: Node) -> tuple[str, Node] | None:
    """功能名：找到具名定义和它的说明位置。
    适用条件：声明函数、方法或直接绑定到变量的函数表达式。
    子功能：按变量名或声明名标识，导出声明向前找到整个导出语句。
    不适用条件：不把行内回调和事件属性赋值当作单独声明。
    """
    owner = node
    if node.type in {"arrow_function", "function_expression", "generator_function"}:
        if node.parent.type != "variable_declarator":
            return None
        owner = node.parent.parent
        name = node.parent.child_by_field_name("name")
    elif node.type in {
        "function_declaration",
        "generator_function_declaration",
        "method_definition",
    }:
        name = node.child_by_field_name("name")
    else:
        return None
    if owner.parent.type == "export_statement":
        owner = owner.parent
    return name.text.decode(), owner


def _comment(owner: Node) -> str:
    """功能名：取定义紧前的注释。
    适用条件：定义上方紧邻一段注释或多行连续注释。
    子功能：沿同级节点回读，遇到代码、空行或上一句的行尾注释就停止。
    不适用条件：不接受字符串、函数内部注释或隔着另一项定义的说明。
    """
    notes = []
    previous = owner.prev_sibling
    while previous and previous.type == "comment":
        if previous.end_point.row + 1 != owner.start_point.row:
            break
        before = previous.prev_sibling
        if before and before.end_point.row == previous.start_point.row:
            break
        notes.append(previous.text.decode())
        owner, previous = previous, before
    return "\n".join(reversed(notes))


def _source(node: Node) -> Node | None:
    """功能名：提取工作台的直接依赖。
    适用条件：静态导入、从其他脚本再导出或动态导入。
    子功能：返回来源语法节点，动态加载保留首个实参供路径核对。
    不适用条件：不执行导入表达式，不匹配注释和字符串里的示例。
    """
    if node.type in {"import_statement", "export_statement"}:
        return node.child_by_field_name("source")
    if (
        node.type == "call_expression"
        and node.child_by_field_name("function").type == "import"
    ):
        args = node.child_by_field_name("arguments")
        return next((n for n in args.named_children if n.type != "comment"), args)
    return None


def _inspect(name: str, source: bytes, *, studio: bool = True) -> tuple[int, set[str]]:
    """功能名：检查一个脚本的函数说明和直接依赖。
    适用条件：输入工作台脚本或单独核对注释的会话适配器。
    子功能：解析语法，定位字段错误并收集同目录的静态及按需加载路径。
    不适用条件：不判断函数实现的正确性，不向会话适配器施加浏览器的路径规则。
    """
    root = _PARSER.parse(source).root_node
    if root.has_error:
        raise ValueError(f"{name} 无法解析脚本")
    definitions, targets = set(), set()
    for node in _walk(root):
        entry = _definition(node)
        if entry:
            label, owner = entry
            missing = incomplete_fields(_comment(owner))
            if missing:
                raise ValueError(
                    f"{name}:{node.start_point.row + 1} {label} 请核对{'、'.join(missing)}"
                )
            if owner.id in definitions:
                raise ValueError(
                    f"{name}:{node.start_point.row + 1} 请分开声明并说明每个函数"
                )
            definitions.add(owner.id)
        target = _source(node) if studio else None
        if target is not None:
            path = target.text.decode()[1:-1]
            if target.type != "string" or not re.fullmatch(r"\./[\w-]+\.js", path):
                raise ValueError(
                    f"{name}:{target.start_point.row + 1} 需要明确的同目录脚本名"
                )
            targets.add(path[2:])
    return len(definitions), targets


def _graph(edges: Mapping[str, set[str]], roots=("app.js",)) -> None:
    """功能名：核实工作台脚本依赖。
    适用条件：收齐所有页面的直接依赖，个人及受管页面有独立入口。
    子功能：检查缺少的文件、有向环以及入口无法到达的脚本。
    不适用条件：不承诺所有页面都已在浏览器中打开，静态检查也不证明导出内容正确。
    """
    missing = set(roots).union(*edges.values()) - edges.keys()
    if missing:
        raise ValueError(f"缺少脚本 {sorted(missing)}")
    try:
        order = list(TopologicalSorter(edges).static_order())
    except CycleError as error:
        raise ValueError(f"脚本相互依赖 {' → '.join(error.args[1])}") from error
    reachable = set(roots)
    for name in reversed(order):
        if name in reachable:
            reachable.update(edges[name])
    if unused := edges.keys() - reachable:
        raise ValueError(f"入口无法到达 {sorted(unused)}")


def _examples() -> None:
    """功能名：用内存中的脚本核对检查器。
    适用条件：语法解析器已经可用。
    子功能：核实嵌套、再导出和按需加载，并要求错误的说明与依赖被拒绝。
    不适用条件：不执行这些脚本，不把合成例子计作页面测试。
    """
    note = "// 功能名：看。适用条件：开放。子功能：翻页。不适用条件：未开放。\n"
    entry = (
        note
        + "export function list() {\n"
        + note
        + "const next = () => import('./a.js');\n}"
    )
    sample = entry + "\nexport {item} from './b.js';\nimport './c.js';"
    if _inspect("app.js", sample.encode()) != (2, {"a.js", "b.js", "c.js"}):
        raise AssertionError("嵌套定义或脚本来源计数错误")
    for bad in (
        entry.replace("适用条件：开放。", ""),
        entry.replace("翻页", "……"),
        entry.replace(note, note * 2, 1),
        entry.replace(note, note + "\n", 1),
        entry.replace(note, "", 1),
        entry.replace(note + "const", "const"),
        note + "const x = () => 1, y = () => 2;",
        "const previous = 1; " + entry,
        entry.replace("'./a.js'", "path"),
        entry.replace("./a.js", "../a.js"),
    ):
        try:
            _inspect("app.js", bad.encode())
        except ValueError:
            continue
        raise AssertionError("未识别错误说明或错误引入")
    _graph({"app.js": {"a.js"}, "a.js": set()})
    for bad in (
        {"app.js": {"a.js"}},
        {"app.js": {"a.js"}, "a.js": {"app.js"}},
        {"app.js": set(), "a.js": set()},
    ):
        try:
            _graph(bad)
        except ValueError:
            continue
        raise AssertionError("未识别脚本依赖错误")


def main() -> None:
    """功能名：核对工作台与会话适配器的脚本。
    适用条件：开发环境已安装语法解析器。
    子功能：核对安装包内的宿主脚本和源码入口，统计声明与脚本边并报告遗漏。
    不适用条件：不在安装后的应用中运行，不替代浏览器或宿主测试。
    """
    _examples()
    studio = _ROOT / "lingshu" / "studio"
    adapters = _ROOT / "lingshu" / "adapters"
    total, edges = 0, {}
    for file in sorted(studio.glob("*.js")):
        count, edges[file.name] = _inspect(file.name, file.read_bytes())
        total += count
    _graph(edges, ("app.js", "managed.js", "access.js", "unified.js"))
    count = 0
    for file in (
        _ROOT / "scripts" / "dsh_session.mjs",
        adapters / "dsh_session.mjs",
        adapters / "dsh_plugin.mjs",
        adapters / "dsh_diary.mjs",
        adapters / "dsh_history.mjs",
        adapters / "dsh_host.mjs",
        adapters / "dsh_check.mjs",
        adapters / "dsh_chat.mjs",
    ):
        count += _inspect(file.name, file.read_bytes(), studio=False)[0]
    print(
        f"STUDIO SOURCES: PASS ({total} studio + {count} DSH declarations, "
        f"{len(edges)} modules, {sum(map(len, edges.values()))} edges)"
    )


if __name__ == "__main__":
    main()
