"""Synthetic checks for excerpt coordinates, on-disk replay and bounded handoffs."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.kernel import Note, Rejected
from lingshu.plugins.notebook import Anchor


def ranges():
    """Construct line and character coordinates as text is generated, before selection."""
    rng = random.Random(82281)
    at = datetime(2020, 4, 1, tzinfo=UTC)
    for _ in range(1024):
        chars = []
        lines = []
        spans = []
        for number in range(1, 10):
            content = rng.choice(
                ("甲乙", "𠮷", "📘", "e\u0301", "资料\t栏", "晨检", "重合句")
            )
            start = len(chars)
            chars.extend(content)
            spans.append((start, content))
            if number < 9:
                chars.extend(rng.choice(("\r\n", "\n", "\r")))
            lines.extend([number] * (len(chars) - len(lines)))
        body = "".join(chars)
        left, right = sorted(rng.sample(list(range(len(spans))), 2))
        first = spans[left][0]
        last = spans[right][0] + len(spans[right][1])
        if right < 8 and rng.randrange(2):
            last = spans[right + 1][0]
        n = Note("one", "diary", "message", "页", body, "阅览", at, "source")
        quote = body[first:last]
        anchor = Anchor.select(n, first, quote)
        if (anchor.start, anchor.end) != (first, last) or anchor.lines(body) != [
            lines[first],
            lines[last - 1],
        ]:
            raise AssertionError("anchor changed")
        try:
            Anchor.select(n, first, quote[:-1] + "错")
        except Rejected as e:
            if str(e) != "quote":
                raise
        else:
            raise AssertionError("accepted altered text")
    print("PASS: 1024 exact ranges and 1024 altered excerpts")


def exercise(workspace):
    count = 0
    root = (
        workspace.parent if sys.flags.isolated else Path(__file__).resolve().parents[1]
    )
    base = [sys.executable] + (["-I"] if sys.flags.isolated else [])
    base += ["-B", "-X", "utf8", "-m", "lingshu"]

    def call(op, *args, data=None, error=None):
        nonlocal count
        count += 1
        proc = subprocess.run(
            [*base, op, "--workspace", str(workspace), *args],
            input=json.dumps(data, ensure_ascii=False).encode(),
            cwd=root,
            capture_output=True,
            timeout=30,
            check=False,
        )
        if error:
            if (
                proc.returncode != 2
                or proc.stdout
                or json.loads(proc.stderr) != {"error": error}
            ):
                raise AssertionError((op, error, proc.returncode, proc.stderr))
            return None
        if proc.returncode:
            raise AssertionError((op, proc.stderr))
        return json.loads(proc.stdout)

    head = call("init")["head"]
    room = {"id": "meeting-a", "name": "校对"}
    other = {"id": "meeting-b", "name": "校对"}

    def read(action, *args, **params):
        return call(
            "work", "--expected", head, *args, data={"action": action, **params}
        )

    def write(token, **data):
        nonlocal head
        r = read("notebook_edit", token=token, input=data)
        head = r["digest"]
        return r["ids"][-1]

    def reject(error, **data):
        call(
            "work",
            "--expected",
            head,
            data={"action": "notebook_edit", "token": "rejected", "input": data},
            error=error,
        )
        if head != call("status")["head"]:
            raise AssertionError("bad operation changed ledger")

    batch = [
        {
            "op": "add",
            "note": {
                "id": k,
                "part": "diary",
                "kind": "message",
                "title": "对照",
                "body": "上册📘\r\n原句\n原句",
                "event": "书坊",
                "occurred": "2020-04-01T12:00:00+08:00",
                "source": k,
            },
        }
        for k in ("one", "two", "three")
    ]
    head = call("submit", "--token", "first", "--expected", head, data=batch)["digest"]
    before = head
    first = {
        "action": "clip",
        "session": room,
        "target": "one",
        "start": 8,
        "quote": "原句",
        "comment": {
            "category": "goal",
            "locator": "第九页",
            "remark": "甲场批注",
            "follow": "核对页码",
        },
    }
    k = write("clip-one", **first)
    write("mark", action="mark", session=room["id"], target="one")
    write(
        "clip-two",
        action="clip",
        session=other,
        target="two",
        start=5,
        quote="原句",
        comment={"remark": "乙场批注"},
    )
    write(
        "clip-three",
        action="clip",
        session=room,
        target="three",
        start=5,
        quote="原句",
        comment={"done": True},
    )
    pasted = write(
        "paste",
        action="paste",
        session=room,
        title="电话",
        body="尚未核实",
        comment={"locator": "转述记录"},
    )
    duplicate = call(
        "work",
        "--expected",
        before,
        data={"action": "notebook_edit", "token": "clip-one", "input": first},
    )
    if not duplicate["duplicate"] or duplicate["ids"][-1] != k:
        raise AssertionError("retry did not return original receipt")
    reject("quote", **{**first, "quote": "改写"})
    reject("session_mismatch", action="mark", session=room["id"], target="two")
    current = read("notebook", session=room["id"])
    timeline = current["timeline"]
    if (timeline["position"], timeline["newer"], current["total"]) != ("one", 2, 3):
        raise AssertionError("reading position or session membership")
    card = current["entries"][-1]
    if (card["target"], card["start"], card["lines"], card["source"]) != (
        "one",
        8,
        [3, 3],
        "one",
    ):
        raise AssertionError("wrong citation")
    hidden = read("notebook", "--parts", "library")
    if hidden["count"] or hidden["entries"] or hidden["sessions"]:
        raise AssertionError("disabled originals still visible")
    packet = read("resume_session", session=room["id"])
    doc = packet["markdown"]
    if (
        packet["included"] != [k]
        or packet["omitted"] != {"done": 1, "retold": 1}
        or "乙场批注" in doc
        or "甲场批注" not in doc
        or "第 3" not in doc
        or "核对页码" not in doc
        or "尚未核实" in doc
        or packet["bytes"] != len(doc.encode())
    ):
        raise AssertionError("scope or attribution")
    small = read("resume_session", session=room["id"], max_bytes=packet["bytes"] - 1)
    if small["bytes"] or small["markdown"] or small["included"]:
        raise AssertionError("truncated or uncharged output")
    manual = read(
        "resume_session", session=room["id"], include_retold=True, selected=[pasted]
    )
    if manual["included"] != [pasted] or "尚未核实" not in manual["markdown"]:
        raise AssertionError("manual selection")
    for op in ("archive", "withdraw"):
        call(
            "submit",
            "--token",
            "raw-" + op,
            "--expected",
            head,
            data=[{"op": op, "target": k}],
            error="control",
        )
    head = call(
        "submit",
        "--token",
        "withdraw",
        "--expected",
        head,
        data=[{"op": "withdraw", "target": "one"}],
    )["digest"]
    final = read("notebook", session=room["id"])
    remaining = read("resume_session", session=room["id"])
    if (
        final["timeline"]["position"]
        or remaining["markdown"]
        or "甲场批注" in json.dumps(final, ensure_ascii=False)
        or head != call("status")["head"]
    ):
        raise AssertionError("withdrawn source or mark reappeared")
    print(f"PASS: {count} fresh CLI processes, exact source, resume and withdrawal")


if __name__ == "__main__":
    ranges()
    with TemporaryDirectory() as directory:
        exercise(Path(directory) / "试验资料库")
