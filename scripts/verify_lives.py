"""Verify synthetic personal histories by reopening a temporary store in every process.

python -B scripts/verify_lives.py       # source checkout
python -I -B scripts/verify_lives.py    # installed wheel, outside the checkout

No application imports. All timestamps, people and expected rows are explicit.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if not __debug__:
    raise SystemExit("Assertions must be enabled")

BOOK = "校刊制作"
PRINT = "装订练习"
DAY = "2025-04-01"
MARK = "仅原文可见的合成段落"


class CLI:
    def __init__(self, workspace):
        self.workspace = workspace
        self.root = (
            workspace.parent
            if sys.flags.isolated
            else Path(__file__).resolve().parents[1]
        )
        self.base = [sys.executable] + (["-I"] if sys.flags.isolated else [])
        self.base.extend(["-B", "-X", "utf8", "-m", "lingshu"])
        self.calls = 0
        start = self.call("init")
        self.head, self.revision = start["head"], start["revision"]

    def call(self, command, *args, data=None, error=None):
        self.calls += 1
        payload = b"" if data is None else json.dumps(data, ensure_ascii=False).encode()
        result = subprocess.run(
            [*self.base, command, "--workspace", str(self.workspace), *args],
            input=payload,
            cwd=self.root,
            capture_output=True,
            timeout=30,
            check=False,
        )
        op = data["action"] if command == "work" else command
        if error:
            assert result.returncode == 2 and not result.stdout, (op, error)
            assert json.loads(result.stderr) == {"error": error}, (op, result.stderr)
            return
        assert result.returncode == 0, (op, result.stderr[:128])
        return json.loads(result.stdout)

    def work(self, action, *, parts=(), expected=None, error=None, **args):
        readers = ["--parts", *parts] if parts else []
        return self.call(
            "work",
            "--expected",
            expected or self.head,
            *readers,
            data={"action": action, **args},
            error=error,
        )

    def commit(self, receipt):
        assert not receipt["duplicate"] and receipt["revision"] == self.revision + 1
        assert receipt["digest"] != self.head
        self.head, self.revision = receipt["digest"], receipt["revision"]
        return receipt["ids"]

    def submit(self, token, *changes):
        return self.commit(
            self.call("submit", "--expected", self.head, "--token", token, data=changes)
        )

    def write(self, action, token, **args):
        receipt = self.work(action, token=token, **args)
        if receipt:
            return self.commit(receipt)

    def unchanged(self):
        state = self.call("status")
        assert (state["head"], state["revision"]) == (self.head, self.revision)


def sources(page):
    assert MARK not in json.dumps(page, ensure_ascii=False)
    assert all("body" not in r and "utterance" not in r for r in page["rows"])
    ids = [r["source"] for r in page["rows"]]
    assert len(set(ids)) == len(ids)
    return ids


def verify(workspace):
    cli = CLI(workspace)
    [a] = cli.write("save_person", "a", name="林映", caption="主笔")
    [b] = cli.write("save_person", "b", name="林映", caption="校对")

    def life(**args):
        return cli.work("person_life", person=a, **args)

    def reverse(source, **args):
        result = cli.work("life_people", source=source, **args)
        assert MARK not in json.dumps(result, ensure_ascii=False)
        rows = result["people"]
        people = {row["person"]["id"]: row for row in rows}
        assert len(people) == len(rows)
        return people

    assert not sources(life())
    writers = [{"person": a, "role": "作者"}, {"person": b, "role": "复核者"}]
    meeting = {
        "title": "两人核对版心",
        "body": MARK + "，主笔交稿，校对员核对。",
        "matter": BOOK,
        "occurred": "2025-03-31T16:03:04+00:00",
        "origin": "observed",
        "topic": "协作",
        "participants": writers,
    }
    # The second participant is invalid. Neither an orphan diary entry nor
    # the valid first annotation may survive the rejected batch.
    for i, (patch, error) in enumerate(
        (
            ({"participants": [writers[0], writers[0]]}, "participants"),
            (
                {"participants": [writers[0], {"person": "unknown", "role": "旁听"}]},
                "missing_target",
            ),
            ({"occurred": "2025-03-31T16:03:04"}, "time"),
            ({"occurred": "2199-01-01T00:00:00+08:00"}, "future_observation"),
            ({"topic": "待核推断"}, "topic"),
        )
    ):
        cli.write(
            "record_experience", f"rejected-{i}", **(meeting | patch), error=error
        )
    cli.unchanged()
    assert not cli.call("find", meeting["title"], "--part", "diary")["hits"]
    old_head = cli.head
    original, first, second = cli.write("record_experience", "meeting", **meeting)
    assert len({original, first, second}) == 3
    life(expected=old_head, error="stale_snapshot")
    [row] = life()["rows"]
    assert (row["source"], row["day"], row["time"]) == (original, DAY, "00:03")
    assert (row["edition"], row["part"], row["kind"], row["origin"]) == (
        first,
        "diary",
        "event",
        "observed",
    )
    people = reverse(original)
    assert {k: v["edition"] for k, v in people.items()} == {a: first, b: second}
    assert "作者" in people[a]["roles"] and "复核者" in people[b]["roles"]
    # A shared experience alone establishes no relationship or permission.
    assert (
        cli.work("contact_network", start=a, target=b, matter=BOOK)["status"]
        == "disconnected"
    )
    [c] = cli.write("save_person", "c", name="林映", caption="同名旁观者")
    assert not sources(cli.work("person_life", person=c))
    checkpoint = next(
        p["known"] for p in cli.work("contact_directory")["people"] if p["id"] == c
    )

    annotation = {"source": original, "topic": "协作", "role": "主笔"}
    cli.write(
        "save_experience", "dup", person=a, **annotation, error="duplicate_experience"
    )
    cli.write(
        "save_experience",
        "reserved",
        person=c,
        **(annotation | {"topic": "待核推断"}),
        error="topic",
    )
    cli.write(
        "save_experience",
        "swap",
        person=c,
        previous=first,
        **annotation,
        error="wrong_lineage",
    )
    [revised] = cli.write(
        "save_experience", "replace", person=a, previous=first, **annotation
    )
    assert revised != first and reverse(original)[a]["edition"] == revised
    assert life(known_by=checkpoint)["rows"][0]["edition"] == first
    assert reverse(original)[b] == people[b]

    earlier = {
        "id": "draft",
        "part": "diary",
        "kind": "message",
        "title": "第一稿",
        "body": MARK + "，准备排版。",
        "source": "paper",
        "event": BOOK,
        "occurred": "2025-03-31T23:59:59+08:00",
    }
    cli.submit("raw", {"op": "add", "note": earlier})
    [draft] = cli.write(
        "save_experience", "draft", person=a, source="draft", topic="创作", role="执笔"
    )
    later = meeting | {
        "title": "装订练习记录",
        "matter": PRINT,
        "origin": "stated",
        "occurred": "2025-04-01T10:45:00+08:00",
        "participants": [writers[0]],
    }
    last, _ = cli.write("record_experience", "later", **later)
    cli.write(
        "save_experience",
        "cross",
        person=a,
        previous=draft,
        source=last,
        role="执笔",
        topic="创作",
        error="wrong_lineage",
    )
    full = life()
    assert sources(full) == [last, original, "draft"]
    assert (full["days"], full["first"], full["last"]) == (2, "2025-03-31", DAY)
    assert set(full["matters"]) == {BOOK, PRINT} and set(full["topics"]) == {
        "创作",
        "协作",
    }
    assert sources(life(group="topic")) == ["draft", last, original]
    assert sources(life(order="asc")) == ["draft", original, last]
    assert sources(life(topic="创作")) == ["draft"]
    assert sources(life(matter=BOOK, since=DAY, through=DAY)) == [original]
    anchor = life(locate=original, limit=1)
    assert anchor["located"] and anchor["offset"] == 1 and sources(anchor) == [original]
    page = life(since=DAY, through=DAY, limit=1)
    assert (page["available"], page["total"], page["days"]) == (3, 2, 1)
    assert (
        sources(page) == [last]
        and page["more"]
        and page["partial_end"]
        and not page["partial_start"]
    )
    page = life(since=DAY, through=DAY, offset=1, limit=1)
    assert (
        sources(page) == [original]
        and not page["more"]
        and page["partial_start"]
        and not page["partial_end"]
    )
    for value in ("2025-4-1", "2025-02-29", "2025-W14-2"):
        life(since=value, error="date")
    life(since=DAY, through="2025-03-31", error="date")
    life(limit=True, error="budget")

    # A pin, an edge and a personal annotation point to one exact original.
    [pin] = cli.write("pin_contact", "pin", person=a, source=original)
    [edge] = cli.write(
        "save_relation",
        "relation",
        left=a,
        right=b,
        label="交稿",
        symmetric=False,
        matter=BOOK,
        evidence=[original],
    )
    rows = life(matter=BOOK)["rows"]
    [shared] = [r for r in rows if r["source"] == original]
    assert shared["edition"] == revised and shared["pinned"]
    assert set(shared["roles"]) == {"主笔", "资料关联人", "交稿 · 发起方"}
    by_person = reverse(original)
    assert by_person[a]["roles"] == shared["roles"]
    assert set(by_person[b]["roles"]) == {"复核者", "交稿 · 指向方"}
    assert [p["id"] for p in shared["peers"]] == [b]
    cli.write("remove_contact", "unmark", edition=revised)
    assert not sources(life(known_by=checkpoint))
    auto = reverse(original)
    assert auto[a]["edition"] is None and auto[b]["edition"] == second
    assert "主笔" not in auto[a]["roles"] and len(sources(life())) == 3
    cli.write("remove_contact", "unpin", edition=pin)
    assert reverse(original)[a]["roles"] == ["交稿 · 发起方"]
    cli.write("remove_contact", "unlink", edition=edge)
    assert reverse(original) == {b: people[b]}
    [hit] = cli.call("find", meeting["title"], "--part", "diary", "--match", "exact")[
        "hits"
    ]
    assert (
        hit["document"]["id"] == original and hit["document"]["body"] == meeting["body"]
    )

    guess = earlier | {
        "id": "guess",
        "part": "library",
        "kind": "hypothesis",
        "title": "可能持续写作",
        "origin": "inferred",
        "paths": [["draft"]],
    }
    cli.submit("hypothesis", {"op": "add", "note": guess})
    cli.write("pin_contact", "guess", person=a, source="guess")
    assert "guess" not in sources(life())
    [hyp] = life(include_inferences=True, topic="待核推断")["rows"]
    assert hyp["source"] == "guess" and hyp["origin"] == "inferred"
    cli.write(
        "save_experience",
        "unsupported",
        person=a,
        source="guess",
        role="作者",
        topic="创作",
        error="missing_reference",
    )

    objection = earlier | {
        "id": "doubt",
        "part": "library",
        "kind": "claim",
        "against": ["draft"],
    }
    cli.submit("dispute", {"op": "add", "note": objection})
    assert sources(life(include_inferences=True)) == [last]
    assert sources(life(parts=("contacts", "diary"))) == [last]
    [pending] = cli.work("life_review", person=a)["rows"]
    assert (pending["edition"], pending["reason"]) == (draft, "disputed")
    cli.work("life_people", source="draft", error="missing_reference")
    cli.submit("resolve", {"op": "withdraw", "target": "doubt"})
    assert sources(life()) == [last, "draft"]
    cli.submit("archive", {"op": "archive", "target": "draft"})
    hidden = life()
    assert sources(hidden) == [last] and hidden["pending"] == 0
    cli.submit("restore", {"op": "restore", "target": "draft"})
    assert not sources(life(parts=("contacts",)))
    life(parts=("diary", "library"), error="unavailable")
    assert sources(life()) == [last, "draft"]

    # Correction does not silently retarget the old personal annotation.
    cli.submit(
        "correction",
        {
            "op": "correct",
            "target": "draft",
            "note": earlier | {"id": "new", "body": "改正后的稿件。"},
        },
    )
    assert sources(life()) == [last] and not reverse("new")
    [pending] = cli.work("life_review", person=a)["rows"]
    assert (pending["edition"], pending["reason"]) == (draft, "changed")
    cli.work("life_people", source="draft", error="missing_reference")
    [new] = cli.write(
        "save_experience",
        "relink",
        person=a,
        source="new",
        topic="创作",
        role="执笔",
        previous=draft,
    )
    assert sources(life()) == [last, "new"] and reverse("new")[a]["edition"] == new
    cli.submit("withdraw", {"op": "withdraw", "target": "new"})
    hidden = life()
    assert sources(hidden) == [last] and hidden["pending"] == 0
    cli.work("life_people", source="new", error="missing_reference")

    # A profile may mention someone other than its speaker. A pin identifies
    # an association only. The two names must not acquire a speaker role.
    profile = earlier | {
        "id": "statement",
        "part": "contacts",
        "kind": "profile",
        "title": "版画分工",
        "body": "我会绘画，校对员负责装框。",
        "origin": "stated",
        "role": "personal",
    }
    mood = earlier | {
        "id": "mood",
        "kind": "feeling",
        "title": "可能喜欢绘画",
        "origin": "inferred",
        "paths": [["statement"]],
        "until": "2199-01-01T00:00:00+08:00",
    }
    cli.submit("profile", {"op": "add", "note": profile}, {"op": "add", "note": mood})
    cli.write("pin_contact", "author", person=a, source="statement")
    cli.write("pin_contact", "proofreader", person=b, source="statement")
    roles = {k: v["roles"] for k, v in reverse("statement").items()}
    assert roles == {a: ["自述关联人"], b: ["自述关联人"]}

    # An inferred feeling linked in the relation directory stays an inference
    # in both navigation directions, never an independently assignable fact.
    cli.write("pin_contact", "mood", person=a, source="mood")
    assert "mood" not in sources(life())
    assert sources(life(include_inferences=True, topic="待核推断")) == ["mood"]
    back = cli.work("life_people", source="mood")
    [participant] = back["people"]
    assert not back["assignable"] and participant["person"]["id"] == a
    assert participant["topic"] == "待核推断"
    cli.submit("file-profile", {"op": "archive", "target": "statement"})
    assert sources(life(include_inferences=True)) == [last]
    cli.work("life_people", source="mood", error="missing_reference")
    cli.unchanged()
    return {"processes": cli.calls, "commits": cli.revision}


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print("LIVES PASS", verify(Path(folder) / "practice"))
