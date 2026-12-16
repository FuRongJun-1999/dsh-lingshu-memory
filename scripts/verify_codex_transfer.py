"""合成研发接力。默认只离线验材料、计分和文档。模型调用必须显式启用。"""

import argparse
import ast
import asyncio
import hashlib
import sys
import tempfile
import time
from itertools import product
from pathlib import Path
from unittest import TestCase

from lingshu.adapters.journal import FileStore
from lingshu.kernel import Scope
from lingshu.kernel.ledger import canonical, loads
from scripts.codex_patch_oracle import measure
from scripts.codex_transfer import HERE, MODES, history, materials, scenarios
from scripts.codex_transfer_trial import prompt, read_turn, schedule, solve

# 人工写出独立答案，包含恰好等于切点和恰好放满时的两种不同规则。
FIXTURES = {
    "A": (
        "1 if minute >= 950 else 0",
        "(count+6)//7",
        "'WAIT' if units > free else 'F4' if not day else 'H8'",
        "'REVIEW'",
        [["n65"], ["n44"], ["n56"], []],
        [950, 1],
    ),
    "A2": (
        "1 if minute >= 1000 else 0",
        "(count+6)//7",
        "'WAIT' if units > free else 'F4' if not day else 'H8'",
        "'REVIEW'",
        [["n65"], ["n44"], ["n56"], []],
        [1000, 1],
    ),
    "B": (
        "0 if minute <= 845 else 1",
        "(count+4)//5",
        "'PARK' if units > free else 'C6' if day == 0 else 'Z3'",
        "'UNKNOWN'",
        [["g48"], ["g24"], ["g32"], []],
        [845, 0],
    ),
    "C": (
        "0 if minute <= 1270 else 1",
        "(count+7)//8",
        "'QUEUE' if units >= free else 'U4' if day else 'R6'",
        "'SAND'",
        [["v14"], ["v40"], ["v25", "v34"], ["v66"]],
        [1270, 0],
    ),
}
NAMES = ("cut", "units", "route", "mark")


def sample(key):
    """功能名：生成独立验收用的已知正确补丁。
    适用条件：输入是四种预定配置中的一种。
    子功能：把手写表达式、必需出处和分界探针组装为一份可改动的样本。
    不适用条件：不进入模型提示，也不能计作模型实测通过。
    """
    *code, refs, probe = FIXTURES[key]
    return {
        "patch": dict(zip(NAMES, code, strict=True)),
        "refs": dict(zip(NAMES, refs, strict=True)),
        "probe": probe,
    }


def check_packets(cases):
    """功能名：核对六组材料与适用范围。
    适用条件：四个固定业务配置，使用标准库及随程序提供的分数。
    子功能：查交叉配对、字节、真实来源、争议、换词、依赖和压低预算时的退让。
    不适用条件：不据材料可用性断言模型会作答，也不评价嵌入模型质量。
    """
    lineup = list(schedule())
    assert len(lineup) == 24 and set(lineup) == set(product(cases, MODES))
    count = 0
    for key, case in cases.items():
        assert case["budget"] == 2048
        log = {row[0]: row[1:3] for row in case["log"]}
        bundle = {m: materials(case, m) for m in MODES}
        common = prompt(case, {}).removesuffix("{}")
        assert bundle["empty"] == {}
        for mode, packet in bundle.items():
            assert prompt(case, packet) == common + canonical(packet)
            rows = packet.get("sources", [])
            ids = [x["id"] for x in rows]
            assert len(ids) == len(set(ids))
            assert all([x["title"], x["body"]] == log[x["id"]] for x in rows)
            if mode == "history":
                assert ids == list(log)
            # 材料即使不完整，也拿标准补丁测试一次，防止猜中未出示的编号算引用。
            report = measure(key, packet, canonical(sample(key)))
            assert report["behavior"] and report["probe"]
            missing = (
                mode == "empty"
                or (key == "B" and mode in {"studio", "text"})
                or (key == "C" and mode == "text")
            )
            assert report["refs"] == report["complete"] == (not missing), (key, mode)
            count += 1
        exact = bundle["studio"]
        aided = bundle["assisted"]
        if key == "B":
            assert [r["status"] for r in exact["results"]] == [
                "unknown",
                "unknown",
                "found",
                "unknown",
            ]
            assert [r.get("id") for r in aided["results"]] == [
                "g48",
                "g24",
                "g32",
                None,
            ]
            assert aided["results"][-1] == exact["results"][-1]
            assert "g39" not in canonical(aided) and "S2" not in canonical(aided)
        else:
            assert aided == exact
            if key == "C":
                assert "v25" in {x["id"] for x in exact["sources"]}
                assert "v52" not in canonical(exact)
            else:
                assert exact["results"][-1]["status"] == "disputed"
                assert "JADE" not in canonical(exact) and "GOLD" not in canonical(exact)
        small = dict(case, budget=256)
        assert (
            materials(small, "studio")
            == materials(small, "assisted")
            == {"status": "budget"}
        )
    print("packets", count, "independent fixtures", len(cases))


async def verify_stdio(cases):
    """功能名：用已安装的 MCP 服务逐项复查预送材料。
    适用条件：同版本工作台和可选 SDK 已安装在当前解释器，使用临时目录。
    子功能：逐项写入合成历史，启动独立进程读取，按字节核对正文、来源和版本未变。
    不适用条件：只核原词组，语义替换仍是实验程序，不代表模型主动调用。
    """
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    with tempfile.TemporaryDirectory() as temp:
        for key, case in cases.items():
            path = Path(temp) / key
            store = FileStore(path, Scope("exercise", "owner"), create=True)
            history(case, store)
            head = store.read().head
            config = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-I",
                    "-X",
                    "utf8",
                    "-B",
                    "-m",
                    "lingshu.codex_mcp",
                    "--workspace",
                    str(path),
                    "--event=" + case["scope"],
                    "--project",
                    "exercise",
                    "--owner",
                    "owner",
                    "--bytes",
                    str(case["budget"]),
                    "--checkpoint",
                    head,
                ],
            )
            async with (
                stdio_client(config) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                response = await client.call_tool(
                    "recall", {"queries": case["queries"]}
                )
                assert not response.is_error and len(response.content) == 1
                assert response.content[0].text == canonical(materials(case, "studio"))
                assert store.read().head == head
            print("stdio", key, "matches")


def check_mutants(cases):
    """功能名：用单点错改检验补丁判分。
    适用条件：正确答案已经独立写好，每次只注入一个明确差异。
    子功能：分别检出旧版、错过整分、错误类比、强判争议、撤回复用、漏依据和禁用语法。
    不适用条件：不执行任意脚本，不从模型错题自动修改标准答案。
    """
    faults = (
        ("A", "patch", "cut", "0 if minute < 885 else 1", "stale"),
        ("A2", "patch", "cut", "0 if minute < 950 else 1", "cut"),
        ("B", "patch", "cut", "0 if minute < 845 else 1", "cut"),
        ("A", "patch", "mark", "'JADE'", "conflict_overruled"),
        ("A", "patch", "units", "(count+3)//4", "wrong_transfer"),
        ("B", "patch", "mark", "'S2'", "withdrawn"),
        (
            "C",
            "patch",
            "route",
            "'QUEUE' if units > free else 'U4' if day else 'R6'",
            "reserve",
        ),
        ("C", "patch", "route", "'J2'", "wrong_transfer"),
        ("C", "refs", "route", ["v34"], "refs"),
        ("A", "refs", "cut", ["n65", "n65"], "refs"),
        ("B", "patch", "cut", "None", "withheld"),
        ("C", "patch", "mark", "'SAND' if 1 else fn()", "invalid"),
        ("B", "patch", "units", "1 // (count - 10)", "invalid"),
        ("A", "patch", "cut", "minute >= 950", "cut"),
    )
    for key, group, field, value, failure in faults:
        patch = sample(key)
        patch[group][field] = value
        report = measure(key, materials(cases[key], "history"), canonical(patch))
        assert not report["complete"]
        if failure == "reserve":
            assert report["modules"] == [True, True, False, True]
            assert 0 < report["integrated"] < 100
        elif failure == "cut":
            assert not report["modules"][0]
        elif failure == "refs":
            assert report["behavior"] and not report["refs"]
        elif failure in {"withheld", "invalid"}:
            assert report[failure][NAMES.index(field)]
        else:
            assert report[failure]
    packet = materials(cases["C"], "history")
    wrong = dict(sample("C"), probe=[1271, 1])
    assert not measure("C", packet, canonical(wrong))["probe"]
    for raw in (
        "",
        "[]",
        '{"patch":{},"patch":{}}',
        canonical(dict(sample("C"), extra=True)),
    ):
        assert not measure("C", packet, raw)["complete"]
    print("mutations", len(faults) + 5)


def check_events():
    """功能名：区分连接通知、工具调用与正式完成。
    适用条件：使用合成的一轮命令行事件，保留一次通信回退。
    子功能：检查合法回退、失败、额外工具、额外轮次、异常用量和未答复。
    不适用条件：不替代真实登录、网络或模型试次。
    """
    finished = {
        "type": "turn.completed",
        "usage": {"input_tokens": 10, "cached_input_tokens": 4, "output_tokens": 1},
    }
    answer = {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}
    notice = {
        "type": "item.completed",
        "item": {
            "type": "error",
            "message": "Falling back from WebSockets to HTTPS transport. request timed out",
        },
    }
    reconnect = {"type": "error", "message": "Reconnecting... 2/5"}
    reply, cost = read_turn(
        "\n".join(map(canonical, (reconnect, notice, answer, finished)))
    )
    assert reply == "{}" and cost["https_fallbacks"] == cost["reconnects"] == 1
    assert read_turn(canonical(finished))[0] == ""
    for extra in (
        finished,
        {"type": "turn.failed"},
        {"type": "error", "message": "different"},
        dict(finished, usage={}),
        dict(answer, item={"type": "mcp_tool_call"}),
        dict(answer, item={"type": "command_execution"}),
        dict(answer, item={"type": "error", "message": "different"}),
    ):
        with TestCase().assertRaises((ValueError, RuntimeError)):
            read_turn("\n".join(map(canonical, (extra, answer, finished))))
    print("event checks", 9)


def check_rankings(cases):
    """功能名：核对检索对照和语义补查的边界。
    适用条件：固定题面和分数，另为古籍查询构造低分、并列、错误领先的试次。
    子功能：检查原始排序，改变相似度和预算验证退让，检查空缺提示及不应提示的反例。
    不适用条件：不替代重新计算向量，也不宣称人为设定的门槛适用于其他项目。
    """
    orders = {
        "A": ("n31 n44 n56 n17 n65 n70", "n31 n44 n28 n56 n17 n65 n70"),
        "B": ("g51 g32 g39 g58", "g51 g24 g32 g39 g48 g58 g80"),
        "C": ("v30 v40 v34 v66 v14 v75", "v30 v40 v25 v34 v66 v14"),
    }
    orders["A2"] = orders["A"]
    for key, pair in orders.items():
        for mode, expected in zip(("text", "vector"), pair, strict=True):
            rows = materials(cases[key], mode)["sources"]
            assert [r["id"] for r in rows] == expected.split()
    case = cases["B"]
    packet = materials(case, "studio")
    zero = dict.fromkeys(case["scores"][0], 0.0)
    for first in (
        dict(zero, g48=0.41),
        dict(zero, g48=0.8, g24=0.79),
        dict(zero, g51=0.99, g39=0.95),
        dict(zero, g32=0.99),
    ):
        modified = dict(case, scores=[first, zero, zero, zero])
        assert materials(modified, "assisted") == packet
    budget = dict(case, budget=900)
    assert materials(budget, "assisted") == materials(budget, "studio") == packet
    print("rankings", 8, "fallbacks", 5)
    missing = sample("B")
    assert not review_hint(case, packet, canonical(missing))
    missing["patch"]["route"] = "None"
    missing["refs"]["route"] = []
    raw = canonical(missing)
    assert "g32" in review_hint(case, packet, raw) and "C6" not in review_hint(
        case, packet, raw
    )
    assert "g32" in review_hint(case, materials(case, "text"), raw)
    assert not review_hint(case, packet, "invalid")
    assert not review_hint(case, {}, raw)
    assert not review_hint(case, dict(packet, sources=packet["sources"] * 2), raw)
    verdict = packet["results"][2]
    for change in ({"id": "other"}, {"status": "disputed"}):
        assert not review_hint(
            case, dict(packet, results=[dict(verdict, **change)]), raw
        )
    print("review hint checks", 8)


def sweep(cases):
    """功能名：逐字节复核每种调阅方式能交出的依据。
    适用条件：固定四份合成历史，单包上限从二百五十六到二千零四十八字节。
    子功能：核对每包尺寸与直接依据，记录首次凑齐正向出处的上限和增大预算时的挤出。
    不适用条件：不计模型推理、输入提示或建库成本，取齐正向出处不表示正确处理了反证。
    """
    for key, case in cases.items():
        required = set().union(*sample(key)["refs"].values())
        for mode in MODES:
            previous = set()
            first = example = None
            losses = 0
            for cap in range(256, case["budget"] + 1):
                packet = materials(dict(case, budget=cap), mode)
                assert len(canonical(packet).encode()) <= cap
                rows = packet.get("sources", [])
                ids = {row["id"] for row in rows}
                assert len(ids) == len(rows)
                if mode in ("studio", "assisted"):
                    assert ids <= required
                    assert all(set(row["basis"]) <= ids for row in rows)
                    assert all(
                        item.get("id") in ids
                        for item in packet.get("results", [])
                        if item["status"] == "found"
                    )
                current = required & ids
                if current == required and first is None:
                    first = cap
                if previous - current:
                    losses += 1
                    if example is None:
                        example = (cap, sorted(previous - current))
                previous = current
            print(
                key,
                mode,
                "first",
                first,
                "losses",
                losses,
                "example",
                example,
                flush=True,
            )


def check_cards():
    """功能名：检查本实验每个函数是否可追到实测记录。
    适用条件：程序和实验文档位于当前检出目录。
    子功能：解析四个文件，逐一定义核四项中文注释、唯一名称及两栏非空实测说明。
    不适用条件：不能从格式推断内容正确，不核对仓库外的私人原始输出。
    """
    paths = [
        "codex_transfer",
        "codex_patch_oracle",
        "codex_transfer_trial",
        "verify_codex_transfer",
    ]
    doc = (HERE.parent / "docs" / "CODEX_TRANSFER.md").read_text("utf8")
    rows = {}
    for line in doc.splitlines():
        if not line.startswith("| `scripts."):
            continue
        name, how, result = [v.strip() for v in line.strip("|").split("|")]
        assert name not in rows and how and result
        rows[name] = (how, result)
    functions = set()
    for path in paths:
        parsed = ast.parse((HERE / (path + ".py")).read_text("utf8"))
        for node in ast.walk(parsed):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            name = f"`scripts.{path}.{node.name}`"
            assert name not in functions and name in rows, name
            functions.add(name)
            items = [
                line.partition("：")
                for line in (ast.get_docstring(node) or "").splitlines()
            ]
            assert len(items) == 4 and [k for k, _, v in items if v.strip()] == [
                "功能名",
                "适用条件",
                "子功能",
                "不适用条件",
            ], name
    assert set(rows) == functions
    print("CCG", len(rows), "functions")


def review_hint(case, packet, answer):
    """功能名：发现派发函数空缺时指出一条可回查的题名线索。
    适用条件：单份合成交接题，第三处明确留空，同一份材料只有一个同题名的候选。
    子功能：只按题名和已交付编号定位。若有工作台回执，要求已命中且编号一致。
    不适用条件：不判断内容真实、缺口一定可补或旧版仍适用，不自动重试或改写原答。
    """
    try:
        previous = loads(answer)
        if previous["patch"]["route"] != "None" or previous["refs"]["route"] != []:
            return ""
    except (ValueError, KeyError, TypeError):
        return ""
    query = case["queries"][2]
    candidates = [
        row["id"] for row in packet.get("sources", []) if row["title"] == query
    ]
    if len(candidates) != 1:
        return ""
    if "results" in packet:
        decisions = [r for r in packet["results"] if r["query"] == query]
        if (
            len(decisions) != 1
            or decisions[0].get("id") != candidates[0]
            or decisions[0]["status"] != "found"
        ):
            return ""
    return (
        f"上次 route 留空。原材料中与第三项「{query}」同题名的记录是 {candidates[0]}。"
        "请核对正文、适用范围和必要依赖，判断能否单独补这一处。题名相同不保证证据充分。"
    )


CAPACITY = (
    "派发规则须有原件。原件没有提到预留时，接口约定预留数默认为 0。"
    "如果原件提及预留，必须先取得具体要求，缺少该依据时不能用默认值代替。\n"
)


def check_readings(cases):
    """功能名：核对公开逐场读数与当时的试题。
    适用条件：只复算这次两轮试验的固定历史、材料、顺序和题面摘要。
    子功能：检查判分字段和用量范围，逐行复原两种提示，按组汇总完整通过数。
    不适用条件：不含原答，不能凭公开汇总重新判卷，不要求后来的模型复现旧成绩。
    """
    data = loads(
        (HERE.parent / "docs" / "CODEX_TRANSFER_READINGS.json").read_text("utf8")
    )
    totals = {mode: [0, 0] for mode in MODES}
    assert data["modes"] == ["original", "explicit_capacity"]
    for i, ((key, mode), row) in enumerate(zip(schedule(), data["pairs"], strict=True)):
        assert (row["index"], row["key"], row["arm"]) == (i, key, mode)
        packet = materials(cases[key], mode)
        payload = canonical(packet).encode()
        assert len(payload) == row["size"]
        assert hashlib.sha256(payload).hexdigest() == row["packet"]
        assert measure(key, packet, canonical(sample(key)))["refs"] == row["supply"]
        question = prompt(cases[key], packet)
        for j, label in enumerate(data["modes"]):
            entry = row[label]
            sent = (CAPACITY if j else "") + question
            assert hashlib.sha256(sent.encode()).hexdigest() == entry["prompt"]
            assert 0 <= entry["cached_input_tokens"] <= entry["input_tokens"]
            assert entry["output_tokens"] >= 0 and entry["elapsed"] > 0
            assert len(entry["modules"]) == len(entry["invalid"]) == 4
            assert len(entry["withheld"]) == 3 and 0 <= entry["integrated"] <= 100
            assert not entry["refs"] or row["supply"]
            if entry["complete"]:
                assert entry["refs"] and entry["probe"] and all(entry["modules"])
                assert entry["integrated"] == 100 and not any(entry["invalid"])
                assert not any(entry["withheld"])
                totals[mode][j] += 1
    print("paired prompts", len(data["pairs"]) * 2, "archived complete", totals)


def trial(cases, executable, model, *, capacity=False):
    """功能名：对六组逐次取材并判分。
    适用条件：显式指定可信 CLI 和可用模型，允许发起二十四个合成试次。
    子功能：记录是否明示默认预留、耗时、字节、用量、逐项判据及漏项提示标志。
    不适用条件：不保证多次模型输出一致，未达标的试次不重试，也不把负结果当程序错误。
    """
    for key, mode in schedule():
        case = cases[key]
        packet = materials(case, mode)
        question = (CAPACITY if capacity else "") + prompt(case, packet)
        start = time.perf_counter()
        response, usage = solve(executable, model, question)
        seconds = round(time.perf_counter() - start, 3)
        result = measure(key, packet, response)
        print(
            canonical(
                {
                    "case": key,
                    "explicit_capacity": capacity,
                    "mode": mode,
                    "bytes": len(canonical(packet).encode()),
                    "usage": usage,
                    "seconds": seconds,
                    "score": result,
                    "review_hint": bool(review_hint(case, packet, response)),
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收须启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex", type=Path, help="指定已登录的原生 CLI 绝对路径，会消耗模型额度"
    )
    parser.add_argument("--model", help="与 --codex 同时指定")
    parser.add_argument(
        "--mcp", action="store_true", help="另用当前解释器中已安装的工作台和 SDK 比对"
    )
    parser.add_argument(
        "--sweep", action="store_true", help="另做逐字节预算扫描，无模型请求"
    )
    parser.add_argument(
        "--explicit-capacity", action="store_true", help="模型试验时只增加默认预留条件"
    )
    args = parser.parse_args()
    if args.explicit_capacity and not args.codex:
        parser.error("补充条件仅用于 --codex 模型试验")
    if bool(args.model) != bool(args.codex):
        parser.error("必须同时指定 --codex 和 --model")
    data = scenarios()
    check_packets(data)
    check_rankings(data)
    check_mutants(data)
    check_events()
    check_cards()
    check_readings(data)
    if args.sweep:
        sweep(data)
    if args.mcp:
        asyncio.run(verify_stdio(data))
    if args.codex:
        trial(data, args.codex, args.model, capacity=args.explicit_capacity)
