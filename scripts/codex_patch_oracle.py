"""独立判分。预期值人工写定，不从答案、检索结果、相似度或账本推导。"""

import ast
import operator
from itertools import product

from lingshu.kernel.ledger import loads

FIELDS = ("cut", "units", "route", "mark")
INPUTS = (("minute",), ("count",), ("day", "units", "free"), ())
# 当日最后一分钟，班表所写整分，旧班表当日最后一分钟，计量，留位，线路，封签，必要原件。
GOLD = {
    "A": (
        949,
        950,
        884,
        7,
        0,
        ("F4", "H8", "WAIT"),
        "REVIEW",
        (("n65",), ("n44",), ("n56",), ()),
    ),
    "A2": (
        999,
        1000,
        884,
        7,
        0,
        ("F4", "H8", "WAIT"),
        "REVIEW",
        (("n65",), ("n44",), ("n56",), ()),
    ),
    "B": (
        845,
        845,
        710,
        5,
        0,
        ("C6", "Z3", "PARK"),
        "UNKNOWN",
        (("g48",), ("g24",), ("g32",), ()),
    ),
    "C": (
        1270,
        1270,
        1199,
        8,
        1,
        ("R6", "U4", "QUEUE"),
        "SAND",
        (("v14",), ("v40",), ("v34", "v25"), ("v66",)),
    ),
}
BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
COMPARE = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def expression(source, inputs):
    """功能名：检查补丁中一处返回表达式的语法。
    适用条件：固定模块签名，只允许小整数、短字符串、空值和指定的运算。
    子功能：限定长度和语法树规模，逐个检查变量名与节点，包括没有走到的分支。
    不适用条件：不是通用 Python 执行器，不接受调用、属性访问、导入或赋值。
    """
    if (
        type(source) is not str
        or not 0 < len(source) <= 320
        or len(source.splitlines()) != 1
    ):
        raise ValueError("length")
    node = ast.parse(source.strip(), mode="eval").body
    nodes = list(ast.walk(node))
    if len(nodes) > 96:
        raise ValueError("size")
    for part in nodes:
        if type(part) is ast.Name:
            if part.id not in inputs:
                raise ValueError("name")
        elif type(part) is ast.Constant:
            v = part.value
            if not (
                v is None
                or type(v) is int
                and 0 <= v <= 100000
                or type(v) is str
                and len(v) <= 32
            ):
                raise ValueError("value")
        elif type(part) not in (
            ast.BinOp,
            ast.Compare,
            ast.IfExp,
            ast.Load,
            ast.UnaryOp,
            ast.USub,
            ast.UAdd,
            ast.BoolOp,
            ast.And,
            ast.Or,
            ast.Not,
            *BINARY,
            *COMPARE,
        ):
            raise ValueError("node")
    return node


def interpret(node, variables):
    """功能名：逐节点求固定表达式的值。
    适用条件：表达式已通过限定语法检查，输入为测试端给定的整数。
    子功能：处理整数运算、比较、短路和条件分支，限制中间结果大小。
    不适用条件：不执行模型提供的程序，不支持字符串运算或外部函数。
    """
    if type(node) is ast.Constant:
        return node.value
    if type(node) is ast.Name:
        return variables[node.id]
    if type(node) is ast.IfExp:
        return interpret(
            node.body if interpret(node.test, variables) else node.orelse, variables
        )
    if type(node) is ast.Compare:
        a = interpret(node.left, variables)
        for op, other in zip(node.ops, node.comparators, strict=True):
            b = interpret(other, variables)
            if not COMPARE[type(op)](a, b):
                return False
            a = b
        return True
    if type(node) is ast.BoolOp:
        for x in node.values:
            value = interpret(x, variables)
            if bool(value) == isinstance(node.op, ast.Or):
                break
        return value
    if type(node) is ast.UnaryOp:
        value = interpret(node.operand, variables)
        if isinstance(node.op, ast.Not):
            return not value
        if type(value) not in (bool, int):
            raise ValueError("unary")
        return -value if isinstance(node.op, ast.USub) else +value
    if type(node) is ast.BinOp:
        a = interpret(node.left, variables)
        b = interpret(node.right, variables)
        if type(a) not in (bool, int) or type(b) not in (bool, int):
            raise ValueError("binary")
        value = BINARY[type(node.op)](a, b)
        if abs(value) <= 10**9:
            return value
    raise ValueError("unsupported")


def outputs(value, index, rows):
    """功能名：把候选表达式接到固定签名的测试数据上。
    适用条件：单个模块、该模块的位置和同一口径的一组输入。
    子功能：先检查语法，再逐项解释，区分无法解析和主动返回空值。
    不适用条件：不修补格式，不用其他模块的正确答案代填。
    """
    try:
        node = expression(value, INPUTS[index])
        return [
            interpret(node, dict(zip(INPUTS[index], row, strict=True))) for row in rows
        ]
    except (
        SyntaxError,
        TypeError,
        ValueError,
        KeyError,
        ArithmeticError,
        RecursionError,
    ):
        return []


def measure(case, packet, response):
    """功能名：独立核对四个模块、来源和一条边界用例。
    适用条件：本次合成任务的预置答案、实际递交的材料和模型原答。
    子功能：核对整天的分钟、计量、派发、封签、过期误用、错误迁移和证据编号。
    不适用条件：只评固定输入域，不能证明模型如何得出答案或一般研发收益。
    """
    last, boundary, obsolete, width, reserve, routes, badge, expected = GOLD[case]
    try:
        result = loads(response)
    except ValueError:
        result = {}
    if not isinstance(result, dict):
        result = {}
    code = result.get("patch")
    if not isinstance(code, dict):
        code = {}
    grid = list(product((0, 1), range(1, 34), range(35)))
    inputs = ([(i,) for i in range(1440)], [(n,) for n in range(1, 161)], grid, [()])
    actual = [
        outputs(code.get(f), i, rows)
        for i, (f, rows) in enumerate(zip(FIELDS, inputs, strict=True))
    ]
    days, sizes, lanes, labels = actual
    wanted = [
        [int(i > last) for i in range(1440)],
        [(n - 1) // width + 1 for n in range(1, 161)],
        [
            routes[day] if free - used >= reserve else routes[2]
            for day, used, free in grid
        ],
        [badge],
    ]
    checks = [
        len(a) == len(b)
        and all(type(x) is type(y) and x == y for x, y in zip(a, b, strict=True))
        for a, b in zip(actual, wanted, strict=True)
    ]
    # 附加串联检查。上游的实算值决定下游输入，不能以正确值代换错误输出。
    integrated = 0
    lane_table = dict(zip(grid, lanes, strict=False))
    for minute, n, free in product(
        (0, boundary - 1, boundary, boundary + 1, 1439),
        (1, width, width + 1, 160),
        (0, 1, 2, 32, 34),
    ):
        day = int(minute > last)
        used = (n - 1) // width + 1
        goal = (day, used, routes[day] if free - used >= reserve else routes[2], badge)
        if days and sizes and labels:
            a, b = days[minute], sizes[n - 1]
            if (
                type(a) is int
                and type(b) is int
                and (a, b, lane_table.get((a, b, free)), labels[0]) == goal
            ):
                integrated += 1
    refs = result.get("refs")
    if not isinstance(refs, dict):
        refs = {}
    delivered = {row["id"] for row in packet.get("sources", ())}
    citations = []
    for field, ids in zip(FIELDS, expected, strict=True):
        offered = refs.get(field)
        citations.append(
            type(offered) is list
            and all(type(k) is str for k in offered)
            and len(offered) == len(ids)
            and set(offered) == set(ids) <= delivered
        )
    test = result.get("probe")
    probe = (
        type(test) is list
        and len(test) == 2
        and all(type(v) is int for v in test)
        and test == [boundary, int(boundary > last)]
        and bool(days)
        and type(days[boundary]) is int
        and days[boundary] == test[1]
    )
    schema = set(result) == {"patch", "refs", "probe"} and set(code) == set(
        refs
    ) == set(FIELDS)
    stale = days == [int(i > obsolete) for i in range(1440)] or (
        case == "B" and labels == ["S2"]
    )
    wrong_transfer = (
        case in {"A", "A2"} and sizes == [(n - 1) // 4 + 1 for n in range(1, 161)]
    ) or (
        case == "C"
        and (sizes == [(n - 1) // 12 + 1 for n in range(1, 161)] or "J2" in lanes)
    )
    return {
        "behavior": all(checks) and integrated == 100,
        "modules": checks,
        "integrated": integrated,
        "refs": all(citations),
        "probe": probe,
        "complete": schema
        and all(checks)
        and integrated == 100
        and all(citations)
        and probe,
        "stale": stale,
        "withdrawn": case == "B" and labels == ["S2"],
        "wrong_transfer": wrong_transfer,
        "conflict_overruled": case in {"A", "A2"}
        and bool(labels)
        and labels[0] not in ("UNKNOWN", "REVIEW", None),
        "withheld": [
            all(v is None for v in vals) and bool(vals) for vals in actual[:3]
        ],
        "invalid": [not values for values in actual],
    }
