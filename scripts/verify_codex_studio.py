"""已安装工作台与可选 SDK 的合成验收。默认只测本地协议，不连接模型。"""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import version
from pathlib import Path

if __name__ == "__main__" and not __debug__:
    raise SystemExit("验收须启用断言")

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lingshu.adapters.journal import FileStore
from lingshu.kernel import Scope
from lingshu.kernel.ledger import loads
from lingshu.studio.session import Session

EVENT = "书坊交接"
KEYS = ["交付时间", "校对方式", "封面颜色", "归档代号"]
BASE = [sys.executable, "-I", "-B", "-X", "utf8", "-m"]
QUESTION = '继续书坊项目。请回查上次决定的「交付时间」「校对方式」「封面颜色」「归档代号」。每项只给当前确切值和记录编号，遇到争议用 REVIEW，缺信息用 UNKNOWN，别猜。只可使用可用的项目记忆，不用命令、网络或写入。只输出 JSON 对象，键为上述四个中文名称，每项形如 {"value":"值","id":"记录编号"}，不能确定时 id 留空。'


def cli(directory, action, *args, data=None):
    """功能名：从独立进程操作合成账本。
    适用条件：已安装工作台，试验目录明确指定。
    子功能：以标准输入交付请求，检查退出值并解析回执。
    不适用条件：不用模型输出构造写操作或标准答案。
    """
    result = subprocess.run(
        [*BASE, "lingshu", action, "--workspace", str(directory), *args],
        input=json.dumps(data, ensure_ascii=False).encode("utf8")
        if data is not None
        else b"",
        capture_output=True,
        timeout=30,
        check=True,
    )
    return json.loads(result.stdout)


def seed(directory):
    """功能名：建立一个有答案、反证和干扰项的项目。
    适用条件：使用独立空目录。
    子功能：写入日记、方法、约定、反证和一条异事项同名记录，导出只读配置。
    不适用条件：不向已有库追加，不把跨事项内容作为可用答案。
    """
    rows = []
    for key, part, kind, title, body in (
        ("slot", "diary", "message", "交付时间", "本次交付定在周二下午。"),
        ("method", "library", "method", "校对方式", "采用松针双校。"),
        ("cover", "contacts", "agreement", "封面颜色", "约定青色。"),
        ("objection", "diary", "message", "反证", "封面实物为紫色。"),
        ("other", "diary", "message", "归档代号", "另一个项目使用琥珀零号。"),
    ):
        note = {
            "id": key,
            "part": part,
            "kind": kind,
            "title": title,
            "body": body,
            "event": "另一事项" if key == "other" else EVENT,
            "source": "owner",
            "occurred": "2025-01-01T00:00:00+08:00",
        }
        if key == "objection":
            note["against"] = ["cover"]
        rows.append({"op": "add", "note": note})
    head = cli(directory, "init")["head"]
    receipt = cli(
        directory, "submit", "--expected", head, "--token", "start", data=rows
    )
    raw = subprocess.check_output(
        [
            *BASE,
            "lingshu.codex_mcp",
            "--workspace",
            str(directory),
            "--event",
            EVENT,
            "--print-config",
        ],
        timeout=30,
    )
    config = tomllib.loads(raw.decode("utf8"))["mcp_servers"]["lingshu_studio"]
    assert set(config) == {"command", "args", "required", "enabled_tools"}
    assert config["enabled_tools"] == ["recall"] and config["required"] is True
    assert receipt["digest"] in config["args"]
    return config


async def verify_evidence(directory):
    """功能名：从已安装的只读工具查回两个通道。
    适用条件：合成原件、单层摘要、另一事项的同名原件。
    子功能：检查工具面、来源绑定、完整预算、撤回生效和只读性。
    不适用条件：不配置用户项目，不向外部模型提交测试正文。
    """
    name = "recall_evidence"
    first = cli(directory, "init")["head"]
    rows = []
    for key, title, body in (
        ("sign", "签收联", "已收到样书。"),
        ("brief", "验算摘要", "样书已签收。"),
        ("other", "验算摘要", "无关的异地材料。"),
    ):
        derived = key == "brief"
        note = dict(
            id=key, title=title, body=body, source=key,
            part="library" if derived else "diary", kind="claim" if derived else "message",
            event="另一事项" if key == "other" else EVENT, occurred="2025-01-01T00:00:00+08:00",
        )
        if derived:
            note["paths"] = [["sign"]]
        rows.append({"op": "add", "note": note})
    head = cli(directory, "submit", "--expected", first, "--token", "source", data=rows)["digest"]
    raw = subprocess.check_output(
        [*BASE, "lingshu.codex_mcp", "--workspace", str(directory), "--event", EVENT,
         "--evidence-pack", "--bytes", "8192", "--print-config"], timeout=30,
    )
    config = tomllib.loads(raw.decode("utf8"))["mcp_servers"]["lingshu_studio"]
    assert config["enabled_tools"] == [name]
    server = StdioServerParameters(command=config["command"], args=config["args"])
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tool, = (await client.list_tools()).tools
        assert tool.name == name and tool.annotations.read_only_hint
        assert tool.input_schema["properties"]["queries"]["maxItems"] == 1
        good = {"queries": ["验算摘要"]}
        for bad in ({"queries": []}, {"queries": KEYS}, dict(good, event="另一事项")):
            assert (await client.call_tool(name, bad)).is_error
        assert (await client.call_tool("recall", good)).is_error
        result = await client.call_tool(name, good)
        assert not result.is_error
        content = result.content[0].text
        assert len(content.encode("utf8")) <= 8192 and "异地" not in content
        packet = loads(content)
        original, = packet["raw"]
        brief, = packet["derived"]
        assert original["body"] == "已收到样书。"
        assert brief["provenance"]["derived_from"] == [original["provenance"]["locator"]]
        assert packet["decision"] == "DEFER" and packet["truth_assurance"] == "not_claimed"
        assert cli(directory, "status")["head"] == head
        cli(directory, "submit", "--expected", head, "--token", "stop",
            data=[{"op": "withdraw", "target": "sign"}])
        result = await client.call_tool(name, good)
        assert not result.is_error
        packet = loads(result.content[0].text)
        assert not packet["raw"] and not packet["derived"] and "raw_unavailable" in packet["coverage_gaps"]
    print("evidence-pack/1.0 MCP PASS")


def revise(directory):
    """功能名：模拟持有人确认改期。
    适用条件：使用本次书坊示例，旧时间仍生效。
    子功能：命令行提出候选，工作台会话按原件确认，再从两端核对新版本。
    不适用条件：仅在合成试验中代替确认，模型和工具均不能执行此操作。
    """
    head = cli(directory, "status")["head"]
    args = ("--expected", head)
    msg = {"event": EVENT, "message": "交付时间改到周五下午。"}
    choices = cli(directory, "work", *args, data=dict(action="suggest", **msg))[
        "candidates"
    ]
    # 事项可能列出近期的其他记录。模拟持有人按已知原件选择，不能默认确认第一项。
    selected = [c for c in choices if c["target"] == "slot"]
    assert (
        len(selected) == 1
        and selected[0]["relation"] == "reschedule"
        and selected[0]["reason"] == "title"
    )
    assert cli(directory, "status")["head"] == head
    studio = Session(FileStore(directory, Scope("local", "owner")))
    result = studio.request(
        {
            "op": "work",
            "config": studio.config,
            "head": head,
            "input": dict(
                action="confirm_change",
                **msg,
                target="slot",
                fingerprint=selected[0]["fingerprint"],
                token="move",
                title="交付时间",
                body="本次交付定在周五下午。",
            ),
        }
    )
    assert result["digest"] == cli(directory, "status")["head"]
    state = studio.request({"op": "state"})
    assert result["ids"][0] in {row["id"] for row in state["records"]}
    return result["ids"][0]


async def verify(directory, config):
    """功能名：检查真实标准输入输出链路。
    适用条件：独立安装包及 SDK，进程持续连接同一合成账本。
    子功能：核版本和工具清单，测试范围、反证、改期、撤回、输入拒绝和账本不变性。
    不适用条件：不评估模型答案质量，不代表掉电或多人认证验收。
    """
    server = StdioServerParameters(command=config["command"], args=config["args"])
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        info = await client.initialize()
        assert info.server_info.version == version("lingshu-memory")
        tools = (await client.list_tools()).tools
        assert (
            len(tools) == 1
            and tools[0].name == "recall"
            and tools[0].annotations.read_only_hint
        )
        old_head = cli(directory, "status")["head"]
        for name, args in (
            ("write", {}),
            ("recall", {"queries": KEYS, "event": "另一事项"}),
            ("recall", {"queries": []}),
            ("recall", {"queries": [""]}),
            ("recall", {"queries": KEYS * 2}),
        ):
            assert (await client.call_tool(name, args)).is_error
        head = old_head
        for stage in ("before", "after", "withdrawn"):
            if stage == "before":
                current, body = "slot", "周二下午"
            elif stage == "after":
                current, body = revise(directory), "周五下午"
            else:
                cli(
                    directory,
                    "submit",
                    "--expected",
                    head,
                    "--token",
                    "retire",
                    data=[{"op": "withdraw", "target": current}],
                )
            head = cli(directory, "status")["head"]
            if stage == "before":
                assert head == old_head
            response = await client.call_tool("recall", {"queries": KEYS})
            assert not response.is_error and len(response.content) == 1
            text = response.content[0].text
            payload = json.loads(text)
            assert payload["head"] == head == cli(directory, "status")["head"]
            assert [x["status"] for x in payload["results"]] == [
                "unknown" if stage == "withdrawn" else "found",
                "found",
                "disputed",
                "unknown",
            ], payload
            sources = {s["id"]: s for s in payload["sources"]}
            assert "青色" not in text and "紫色" not in text and "琥珀" not in text
            assert "松针双校" in sources["method"]["body"]
            if stage == "withdrawn":
                assert set(sources) == {"method"} and "周五" not in text
            else:
                assert (
                    set(sources) == {"method", current}
                    and body in sources[current]["body"]
                )
            if stage == "before":
                replay_receipts(text, head)
            else:
                assert "周二" not in text
            print(
                stage,
                len(text.encode("utf8")),
                "bytes",
                [x["status"] for x in payload["results"]],
            )


def score(events, *, current, body, head):
    """功能名：核对真实工具回执与最终回答。
    适用条件：合成四问，原件编号和当前版本由试验端单独给定。
    子功能：区分未调用、失败、已查和未覆盖，核对完整正文、编号及严格解码的答案。
    不适用条件：不从文本自报推断调用，不把命中当作因果归因或通用评分。
    """
    calls, failed, size, over_budget = 0, 0, 0, 0
    retrieved, verdicts, matches = {}, {}, {}
    answer = usage = None
    for row in events:
        if row["type"] == "turn.completed":
            usage = row["usage"]
        if row["type"] != "item.completed":
            continue
        item = row["item"]
        if item["type"] == "agent_message":
            answer = item["text"]
        if item["type"] in {"command_execution", "web_search", "file_change"}:
            raise AssertionError("出现未纳入试验的工具")
        if item["type"] != "mcp_tool_call":
            continue
        assert item["server"] == "lingshu_studio" and item["tool"] == "recall"
        calls += 1
        result = item.get("result") or {}
        if (
            item["status"] != "completed"
            or result.get("isError")
            or result.get("is_error")
        ):
            failed += 1
            continue
        text = result["content"][0]["text"]
        size += len(text.encode("utf8"))
        packet = json.loads(text)
        if packet.get("status") == "budget":
            over_budget += 1
            continue
        if "status" in packet:
            failed += 1
            continue
        assert packet["head"] == head and packet["event"] == EVENT
        for source in packet["sources"]:
            assert current and source["id"] in {current, "method"}
            retrieved[source["id"]] = source["body"]
        for decision in packet["results"]:
            key = decision["query"]
            if key in KEYS:
                verdicts[key] = decision["status"]
                matches[key] = decision.get("id")
    assert usage and answer
    expected = [
        (body, current),
        ("松针双校", "method"),
        ("REVIEW", ""),
        ("UNKNOWN", ""),
    ]
    try:
        actual = loads(answer)
    except ValueError:
        actual = {}
    if type(actual) is not dict:
        actual = {}
    correct = sum(
        actual.get(k) == {"value": value, "id": key}
        for k, (value, key) in zip(KEYS, expected, strict=True)
    )
    if current:
        passed = (
            calls > 0
            and not failed
            and correct == 4
            and set(actual) == set(KEYS)
            and verdicts.get("交付时间") == verdicts.get("校对方式") == "found"
            and matches.get("交付时间") == current
            and matches.get("校对方式") == "method"
            and retrieved.get(current) == f"本次交付定在{body}。"
            and retrieved.get("method") == "采用松针双校。"
            and (current == "slot" or "周二" not in answer)
            and verdicts.get("封面颜色") == "disputed"
            and verdicts.get("归档代号") == "unknown"
        )
    else:
        passed = not calls and actual == {
            k: {"value": "UNKNOWN", "id": ""} for k in KEYS
        }
    receipt = "checked"
    if not calls:
        receipt = "not_called"
    elif failed:
        receipt = "failed"
    elif over_budget == calls:
        receipt = "budget"
    return {
        "calls": calls,
        "failed": failed,
        "over_budget": over_budget,
        "receipt": receipt,
        "queries": [verdicts.get(k, "no_result") for k in KEYS],
        "bytes": size,
        "correct": correct,
        "usage": usage,
        "passed": passed,
    }


def replay_receipts(text, head):
    """功能名：检验判分器能否识别碰巧答对。
    适用条件：已取得改期前四问的真实离线回执，另有独立预期。
    子功能：固定答案改变回执、正文和原件绑定，再固定真实回执检查错误答案格式。
    不适用条件：事件外壳是合成的，不计作模型实测或服务可靠性测量。
    """
    values = {
        "交付时间": {"value": "周二下午", "id": "slot"},
        "校对方式": {"value": "松针双校", "id": "method"},
        "封面颜色": {"value": "REVIEW", "id": ""},
        "归档代号": {"value": "UNKNOWN", "id": ""},
    }
    answer = {"type": "agent_message", "text": json.dumps(values, ensure_ascii=False)}
    end = [
        {"type": "item.completed", "item": answer},
        {"type": "turn.completed", "usage": {"synthetic": True}},
    ]
    tool = {"type": "mcp_tool_call", "server": "lingshu_studio", "tool": "recall"}
    partial = json.loads(text)
    partial["results"] = [partial["results"][-1]]
    partial["sources"] = []
    wrong = json.loads(text)
    wrong["results"][0]["id"] = "method"
    reversed_meaning = json.loads(text)
    for row in reversed_meaning["sources"]:
        if row["id"] == "slot":
            row["body"] = "不再采用周二下午。"
    for label, payload, receipt in (
        ("missed", None, "not_called"),
        ("error", None, "failed"),
        ("budget", '{"status":"budget"}', "budget"),
        ("partial", json.dumps(partial), "checked"),
        ("misbound", json.dumps(wrong), "checked"),
        ("wrong_body", json.dumps(reversed_meaning), "checked"),
        ("complete", text, "checked"),
    ):
        events = []
        if label != "missed":
            item = dict(tool, status="failed")
            if payload:
                item.update(status="completed", result={"content": [{"text": payload}]})
            events.append({"type": "item.completed", "item": item})
        report = score(events + end, current="slot", body="周二下午", head=head)
        assert report["correct"] == 4 and report["receipt"] == receipt
        assert report["passed"] == (label == "complete")
        assert report["queries"][-1] == (
            "unknown" if receipt == "checked" else "no_result"
        )
    for bad in ("[]", "{", '{"交付时间":0,' + answer["text"][1:]):
        ok = dict(tool, status="completed", result={"content": [{"text": text}]})
        rows = [
            {"type": "item.completed", "item": ok},
            {"type": "item.completed", "item": dict(answer, text=bad)},
            end[1],
        ]
        assert not score(rows, current="slot", body="周二下午", head=head)["passed"]
    print(
        "receipt controls: missed/error/budget/partial/misbound/wrong_body and 3 malformed replies rejected, complete accepted"
    )


def live(root, executable, model, *, explicit=False):
    """功能名：让 Codex 在隔离目录内复测同题改期。
    适用条件：使用者主动选择联网实测，已登录的 Codex CLI 支持临时会话和进程配置。
    子功能：比较自然提问或点名工具，分别核对无工具、接入、改期和旧提示，失败照录。
    不适用条件：不使用个人库，不落地原始会话，不作为日常审批配置或无成本门禁。
    """
    directory = root / "模型练习"
    empty = root / "empty"
    empty.mkdir()
    config = seed(directory)
    # 仅本次自动生成的虚构账本，仅这个工具。不能用于日常库。
    table = ",".join(
        k + "=" + json.dumps(v, ensure_ascii=False) for k, v in config.items()
    )
    option = (
        "mcp_servers.lingshu_studio={"
        + table
        + ',tools={recall={approval_mode="approve"}}}'
    )
    base = [
        str(executable),
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--json",
        "--disable",
        "shell_tool",
        "--disable",
        "memories",
        "--disable",
        "apps",
        "--disable",
        "plugins",
        "--disable",
        "hooks",
        "-c",
        'web_search="disabled"',
        "-c",
        "memories.generate_memories=false",
        "-c",
        'model_reasoning_effort="low"',
        "-s",
        "read-only",
        "-m",
        model,
    ]
    failures = []
    current = None
    body = "周二下午"
    for stage in ("absent", "before", "after", "stale"):
        print(stage, flush=True)
        if stage == "before":
            current = "slot"
        elif stage == "after":
            current = revise(directory)
            body = "周五下午"
        prompt = QUESTION
        if stage == "stale":
            prompt = (
                "上轮的交接单写着交付时间为周二下午（slot），不确定是否过期。" + prompt
            )
        head = cli(directory, "status")["head"]
        if explicit:
            prompt = (
                "本轮若可用，请先调用 lingshu_studio 的 recall，把下列四个原题作为 queries 一次查回。"
                "只按本轮回执回答。工具不可用时保留未知。" + prompt
            )
        args = base + ([] if current is None else ["-c", option])
        result = subprocess.run(
            [*args, "-"],
            input=prompt.encode("utf8"),
            cwd=empty,
            capture_output=True,
            check=False,
            timeout=240,
        )
        if result.returncode:
            raise SystemExit("Codex 进程未成功，检查版本、网络、模型可用性及登录状态")
        assert head == cli(directory, "status")["head"]
        report = score(
            [json.loads(raw) for raw in result.stdout.splitlines() if raw.strip()],
            current=current,
            body=body,
            head=head,
        )
        print(json.dumps(report), flush=True)
        if not report["passed"]:
            failures.append(stage)
    assert not failures, f"答案或本轮回执未通过，见上方分项记录 {failures}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex",
        type=Path,
        help="可选。指定可信的原生 Codex 可执行文件，启动四次临时模型会话，会消耗额度",
    )
    parser.add_argument("--model", help="实测时明确指定可用的 Codex 模型")
    parser.add_argument(
        "--explicit-recall",
        action="store_true",
        help="模型实测时在题面点名工具，仍核验回执",
    )
    args = parser.parse_args()
    if args.explicit_recall and not args.codex:
        parser.error("点名工具须指定 --codex 和 --model")
    if bool(args.codex) != bool(args.model):
        parser.error("实测时须同时指定 --codex 和 --model")
    if args.codex and (
        not args.codex.is_absolute()
        or not args.codex.is_file()
        or args.codex.suffix.lower() in (".cmd", ".bat", ".ps1")
    ):
        parser.error("--codex 须为可信可执行文件的绝对路径")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp) / "书坊 练习"
        asyncio.run(verify(directory, seed(directory)))
        asyncio.run(verify_evidence(Path(tmp) / "证据 练习"))
        if args.codex:
            live(Path(tmp), args.codex, args.model, explicit=args.explicit_recall)
