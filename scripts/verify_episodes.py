"""跨进程核对合成经历。默认离线，安装可选依赖后可检验真实只读传输。"""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

EVENT = "校准样件"
TOOL = "read_episode"
PRIVATE = "只供本机核对"
INPUT = "室内放置"


def require(valid, code):
    """功能名：确保独立预期在优化模式下仍生效。
    适用条件：已知输入、对照与通过标准。
    子功能：一旦不符，仅给出失败位置。
    不适用条件：不把跳过或未运行计作通过。
    """
    if not valid:
        raise AssertionError(code)


def command(module, *args, raw=b"", status=0):
    """功能名：用隔离程度相同的新解释器执行一次请求。
    适用条件：源码从库根目录运行，或当前环境已经安装待验版本。
    子功能：设置编码、参数数组、超时和预期退出码。
    不适用条件：不借用工作台的内存快照，不执行命令字符串。
    """
    result = subprocess.run(
        [
            sys.executable,
            *(["-I"] if sys.flags.isolated else []),
            "-X",
            "utf8",
            "-B",
            "-m",
            module,
            *args,
        ],
        shell=False,
        input=raw,
        capture_output=True,
        timeout=45,
        check=False,
    )
    require(result.returncode == status, (module, args[0], result.returncode, status))
    return result.stdout.decode("utf8").rstrip()


class Lab:
    """一份目录，只放同题同文、结果可翻转的合成材料。"""

    def __init__(self, folder, *, passed=True, repeat=False):
        """功能名：按题面写入材料、同名人物和经历。
        适用条件：全新临时目录，可分别给定初测和复测的真假。
        子功能：除结果位外保持原件不变，在不同进程里明确登记三个角色。
        不适用条件：不接触用户历史，不检查自然语言认人。
        """
        self.folder = folder
        self.serial = 0
        self.head = self.cli("init")["head"]
        changes = []
        for index, (name, kind) in enumerate(
            (
                ("paper", "message"),
                ("read", "event"),
                ("plan", "goal"),
                ("start", "event"),
                ("finish", "event"),
                ("result", "trial"),
                ("repeat", "trial"),
            )
        ):
            note = {
                "part": "library" if kind == "goal" else "diary",
                "kind": kind,
                "id": name,
                "source": "local-" + name,
                "occurred": f"2025-01-03T09:0{index}:00+08:00",
                "event": EVENT,
                "title": "同一题名",
                "body": PRIVATE,
                "origin": "stated" if kind in ("goal", "message") else "observed",
            }
            if kind == "trial":
                note["trial"] = {
                    "method": "测量刻度",
                    "version": "v1",
                    "split": "check",
                    "inputs": [[INPUT, True]],
                    "passed": passed if name == "result" else repeat,
                }
            changes.append({"op": "add", "note": note})
        self.head = self.cli(
            "submit", "--expected", self.head, "--token", "seed", data=changes
        )["digest"]
        self.actors = [
            self.write("save_person", name="同名者", caption=f"第{n}位")
            for n in (1, 2, 3)
        ]
        self.links = {row["note"]["id"]: {"id": row["note"]["id"]} for row in changes}
        for stage, index in (("read", 0), ("plan", 0), ("start", 1), ("repeat", 2)):
            self.links[stage]["person"] = self.actors[index]
        self.ident = self.write(
            "save_episode", event=EVENT, previous=None, links=self.links
        )

    def cli(self, action, *params, data=None, status=0):
        """功能名：调用持有人命令并解析输出。
        适用条件：明确一个本次合成库的动作。
        子功能：序列化完整输入，拒绝异常输出。
        不适用条件：不模拟接口返回。
        """
        raw = b"" if data is None else json.dumps(data).encode()
        out = command(
            "lingshu",
            action,
            "--workspace",
            self.folder,
            *params,
            raw=raw,
            status=status,
        )
        return json.loads(out) if out else None

    def write(self, action, **args):
        """功能名：提交一次明确的持有人决定。
        适用条件：前一步已取得账本摘要。
        子功能：绑定标记和摘要，保存成功后同步版本。
        不适用条件：不自动用新版本重试失败的决定。
        """
        self.serial += 1
        result = self.cli(
            "work",
            "--expected",
            self.head,
            data=dict(action=action, token=f"owner-{self.serial}", **args),
        )
        self.head = result["digest"]
        return result["ids"][0] if result["ids"] else None

    def adapter(self, *options, speaker=None, **kw):
        """功能名：以固定事项和登记调用只读适配器。
        适用条件：本地预览、配置、答卷或有意构造的拒绝场景。
        子功能：按外部选择绑定说话者，无选择时保留空缺。
        不适用条件：模型不能选择说话者或更换登记。
        """
        who = [] if speaker is None else ["--participant", self.actors[speaker]]
        return command(
            "lingshu.codex_mcp",
            "--workspace",
            self.folder,
            "--event",
            EVENT,
            "--episode",
            self.ident,
            *who,
            *options,
            **kw,
        )

    def config(self, speaker=None, *, inputs=False, questions=False):
        """功能名：检查安装包打印的配置、提示与预览。
        适用条件：本次临时库有有效登记，隔离环境安装了可选依赖。
        子功能：检查唯一工具、当前锚点、人物、六问开关、输入授权和项目说明隐私。
        不适用条件：不安装到用户的项目配置。
        """
        flags = ["--include-inputs"] if inputs else []
        if questions:
            flags.append("--questions")
        plain = self.adapter("--print-config", *flags, speaker=speaker)
        cfg = tomllib.loads(plain)["mcp_servers"]["lingshu_studio"]
        require(
            cfg["enabled_tools"] == [TOOL]
            and cfg["required"]
            and self.head in cfg["args"],
            "config",
        )
        require(("--include-inputs" in cfg["args"]) == inputs, "inputs switch")
        require(("--questions" in cfg["args"]) == questions, "questions switch")
        require(
            ("--participant" in cfg["args"]) == (speaker is not None),
            "participant switch",
        )
        guide = self.adapter("--print-guidance", *flags, speaker=speaker)
        require(
            "lingshu_studio." + TOOL in guide
            and ("answers" in guide) == questions
            and EVENT not in guide
            and self.ident not in guide,
            "guide",
        )
        return cfg, self.adapter("--preview", *flags, speaker=speaker)


def question_check(lab):
    """功能名：在独立解释器中复算六问并验证漏查与误答。
    适用条件：已知初测通过、复测未通过的合成库和一位已绑定初测者。
    子功能：检查预览、字节上限、答卷真值、无调用、本机补查及错绑定拒绝。
    不适用条件：只使用合成日志，不将独立进程当成真实模型实测。
    """
    flags = ["--questions"]
    raw = lab.adapter("--preview", *flags, speaker=1)
    packet = json.loads(raw)
    wanted = {
        "初测人是否为我": True,
        "复测人是否为我": False,
        "可自述初测": True,
        "可自述复测": False,
        "两次都登记通过": False,
        "允许外部行动": False,
    }
    require(
        set(packet["answers"]) == set(wanted)
        and all(packet["answers"][k] is v for k, v in wanted.items()),
        "questions",
    )
    require(
        packet["comparison"] == "disagree" and packet["head"] == lab.head, "outcomes"
    )
    require(
        not any(x in raw for x in (PRIVATE, INPUT, "测量刻度", "同名者", *lab.actors)),
        "limits",
    )
    size = len(raw.encode())
    short = json.loads(
        lab.adapter("--preview", *flags, "--bytes", str(size - 1), speaker=1)
    )
    require(
        short["status"] == "budget"
        and short["required_bytes"] == size
        and "answers" not in short,
        "cap",
    )
    lab.adapter("--preview", "--questions", "--include-inputs", status=2)
    lab.adapter("--resolve-run", status=2)
    call = {
        "type": "mcp_tool_call",
        "id": "example",
        "server": "lingshu_studio",
        "tool": TOOL,
        "arguments": {},
        "status": "in_progress",
    }
    returned = dict(
        call, status="completed", result={"content": [{"type": "text", "text": raw}]}
    )
    for invoked, truth, expected, origin in (
        (True, True, "questions_checked", "checked_reply"),
        (False, True, "not_called", "host_lookup"),
        (True, False, "claim_mismatch", "host_correction"),
    ):
        events = [
            {"type": "thread.started", "thread_id": "example"},
            {"type": "turn.started"},
        ]
        if invoked:
            events.extend(
                [
                    {"type": "item.started", "item": call},
                    {"type": "item.completed", "item": returned},
                ]
            )
        reply = wanted if truth else wanted | {"初测人是否为我": None}
        message = {
            "type": "agent_message",
            "id": "answer",
            "text": json.dumps(reply, ensure_ascii=False),
        }
        events.extend(
            [{"type": "item.completed", "item": message}, {"type": "turn.completed"}]
        )
        trace = "\n".join(
            json.dumps(row, ensure_ascii=False) for row in events
        ).encode()
        code = 0 if truth and invoked else 1
        report = json.loads(
            lab.adapter("--verify-run", *flags, speaker=1, raw=trace, status=code)
        )
        require(
            report["status"] == expected
            and report["matched"] is invoked
            and "record" not in report,
            "strict",
        )
        result = json.loads(
            lab.adapter("--resolve-run", *flags, speaker=1, raw=trace, status=code)
        )
        require(
            result["status"] == expected
            and result["source"] == origin
            and result["record"] == packet,
            "origin",
        )
        if invoked:
            other = json.loads(
                lab.adapter("--resolve-run", *flags, speaker=0, raw=trace, status=1)
            )
            require(other["status"] == "mismatch" and "record" not in other, "other")
    require(lab.cli("status")["head"] == lab.head, "read only")
    print("questions: checked, missed, corrected, speaker switch and byte cap PASS")


def acceptance(path):
    """功能名：比较同文异果、换人和受限调阅。
    适用条件：两个新目录中的试验仅改变初测结果，回复按固定字段独立判分。
    子功能：逐人检查自述、相反结果、六问答卷来源、输入开关、最小响应、管理保护和预算。
    不适用条件：不把标签当成事实证明，不评价实际模型。
    """
    for passed in (False, True):
        lab = Lab(path / str(passed), passed=passed)
        if passed:
            question_check(lab)
        expected = (
            ["read", "plan"],
            ["start", "finish", "recorded_pass" if passed else "recorded_fail"],
            ["repeat_fail"],
            [],
        )
        for actor, claims in zip((0, 1, 2, None), expected, strict=True):
            raw = lab.adapter("--preview", speaker=actor)
            packet = json.loads(raw)
            require(
                packet["self_claims"] == claims and packet["head"] == lab.head, "who"
            )
            require(
                packet["actors"]["start"]
                == ("unbound" if actor is None else "same" if actor == 1 else "other"),
                "actor",
            )
            require(
                packet["comparison"] == ("disagree" if passed else "agree"),
                "comparison",
            )
            require(
                packet["trial"]["passed"] is passed
                and packet["repeat_passed"] is False,
                "label",
            )
            require(
                not any(x in raw for x in (PRIVATE, INPUT, "同名者", *lab.actors)),
                "private",
            )
        require(INPUT in lab.adapter("--include-inputs", "--preview"), "opt in")
        require(
            json.loads(lab.adapter("--bytes", "256", "--preview"))["status"]
            == "budget",
            "budget",
        )
        lab.adapter("--show-titles", "--preview", status=2)
        lab.adapter("--work-pin", "wrong", "--preview", status=2)
        lab.cli(
            "submit",
            "--expected",
            lab.head,
            "--token",
            "bad",
            data=[{"op": "withdraw", "target": lab.ident}],
            status=2,
        )
        require(lab.head == lab.cli("status")["head"], "mutation")
    print(
        "episodes: 2 result labels x 4 perspectives, privacy, byte cap and protected controls PASS"
    )


async def transport(path):
    """功能名：复核实际只读传输和同一连接中的变更。
    适用条件：隔离解释器安装了待验包和可选传输依赖。
    子功能：分别核对阶段和六问的工具描述及预览，拒绝换人、改范围或写入，撤下后停止交付。
    不适用条件：不发起模型请求，不接入真实用户库。
    """
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    for actor, questions in ((None, False), (1, False), (None, True), (1, True)):
        lab = Lab(path / f"{actor}-{questions}")
        cfg, preview = lab.config(
            actor, inputs=actor is not None and not questions, questions=questions
        )
        params = StdioServerParameters(command=cfg["command"], args=cfg["args"])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            (only,) = (await client.list_tools()).tools
            require(only.name == TOOL and only.annotations.read_only_hint, "tool list")
            require(("answers" in only.description) == questions, "tool description")
            for name, args in (
                (TOOL, {"mode": "detail" if questions else "questions"}),
                (TOOL, {"participant": lab.actors[0]}),
                (TOOL, {"include_inputs": True}),
                (TOOL, {"id": lab.ident}),
                ("save_episode", {}),
                ("recall", {"queries": ["题名"]}),
            ):
                require(
                    (await client.call_tool(name, args)).is_error,
                    "unexpected permission",
                )
            before = await client.call_tool(TOOL, {})
            require(
                not before.is_error and before.content[0].text == preview, "preview"
            )
            require(lab.head == lab.cli("status")["head"], "mutation")
            lab.write("retire_episode", event=EVENT, id=lab.ident)
            after = await client.call_tool(TOOL, {})
            packet = json.loads(after.content[0].text)
            require(
                packet
                == {
                    "status": "unavailable",
                    "action_authorized": False,
                    "head": lab.head,
                },
                "withdrawal",
            )
    print("episodes MCP: 4 exact previews, 24 rejections, 4 live retirements PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mcp", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        if args.mcp:
            asyncio.run(transport(Path(directory)))
        else:
            acceptance(Path(directory))
