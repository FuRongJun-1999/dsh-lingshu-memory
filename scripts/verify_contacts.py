"""Exercise one synthetic directory through a fresh CLI process at every step.

python -B scripts/verify_contacts.py       # source checkout
python -I -B scripts/verify_contacts.py    # installed wheel, outside the checkout

No application imports, external services, existing workspaces or user data.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if not __debug__:
    raise SystemExit("Assertions must be enabled")

SHOW = "纸灯画展"
TRIP = "河岸采风"


def original(id, body, event=SHOW, **fields):
    return {
        "op": "add",
        "note": {
            "id": id,
            "part": "diary",
            "kind": "message",
            "title": "分工记录",
            "body": body,
            "event": event,
            "occurred": "2025-06-01T09:00:00+08:00",
            "source": f"source-{id}",
            **fields,
        },
    }


def verify(workspace):
    root = (
        workspace.parent if sys.flags.isolated else Path(__file__).resolve().parents[1]
    )
    base = [sys.executable] + (["-I"] if sys.flags.isolated else [])
    base.extend(["-B", "-X", "utf8", "-m", "lingshu"])
    processes = 0

    def call(operation, *args, data=None, fail=None):
        nonlocal processes
        payload = b"" if data is None else json.dumps(data, ensure_ascii=False).encode()
        result = subprocess.run(
            [*base, operation, "--workspace", str(workspace), *args],
            cwd=root,
            input=payload,
            capture_output=True,
            timeout=30,
            check=False,
        )
        processes += 1
        action = data.get("action") if isinstance(data, dict) else operation
        if fail:
            assert result.returncode == 2 and not result.stdout, (action, fail)
            assert json.loads(result.stderr) == {"error": fail}, (action, result.stderr)
            return
        assert result.returncode == 0, (action, result.stderr[:128])
        return json.loads(result.stdout)

    initial = call("init")
    head = initial["head"]
    revision = initial["revision"]

    def commit(receipt):
        nonlocal head, revision
        assert not receipt["duplicate"] and receipt["revision"] == revision + 1
        assert receipt["digest"] != head
        head, revision = receipt["digest"], receipt["revision"]

    def submit(token, *changes):
        commit(call("submit", "--expected", head, "--token", token, data=changes))

    def work(action, *, parts=(), expected=None, fail=None, **args):
        readers = ["--parts", *parts] if parts else []
        response = call(
            "work",
            "--expected",
            expected or head,
            *readers,
            data={"action": action, **args},
            fail=fail,
        )
        if not fail and "token" in args:
            commit(response)
            if action == "remove_contact":
                assert response["ids"] == []
                return
            [edition] = response["ids"]
            return edition
        return response

    assert not work("contact_directory")["people"]
    # Only the contact workflow may create owner annotations.
    raw = original(
        "draft", "{}", part="contacts", kind="person", role="control", complete=False
    )
    call("submit", "--expected", head, "--token", "raw", data=[raw], fail="control")
    submit(
        "originals",
        original("guide", "插画组的叶灯指导校对组的叶灯。"),
        original("team", "校对组的叶灯与方苇共同布展。"),
        original("trip", "采风时方苇指导插画组的叶灯。", TRIP),
    )
    a, b = [
        work("save_person", name="叶灯", aliases=["小灯"], caption=role, token=token)
        for role, token in (("插画", "first"), ("校对", "second"))
    ]
    c = work("save_person", name="方苇", token="third")
    assert len({a, b, c}) == 3
    for query in ("叶灯", "小灯"):
        people = work("contact_directory", query=query)["people"]
        assert len(people) == 2
        assert {p["id"]: p["caption"] for p in people} == {a: "插画", b: "校对"}

    guide = {"left": a, "right": b, "symmetric": False, "label": "指导", "matter": SHOW}
    work(
        "save_relation",
        **guide,
        evidence=["trip"],
        token="mixed",
        fail="missing_reference",
    )
    ab = work("save_relation", **guide, evidence=["guide"], token="ab")
    bc = work(
        "save_relation",
        left=b,
        right=c,
        symmetric=True,
        label="合作",
        matter=SHOW,
        evidence=["team"],
        token="bc",
    )
    work(
        "save_relation",
        left=c,
        right=b,
        symmetric=True,
        label="合作",
        matter=SHOW,
        evidence=["team"],
        token="reversed",
        fail="duplicate_relation",
    )
    ca = work(
        "save_relation",
        left=c,
        right=a,
        symmetric=False,
        label="指导",
        matter=TRIP,
        evidence=["trip"],
        token="ca",
    )
    pin = work("pin_contact", person=a, source="guide", token="pin")
    assert set(work("contact_directory")["matters"]) == {SHOW, TRIP}
    # The graph is for navigation. None of the controls may turn up as facts.
    assert not call("find", "", "--part", "contacts", "--inspect")["hits"]

    endpoints = {ab: {a, b}, bc: {b, c}, ca: {c, a}}

    def route(start, target, status, ids=(), *, matter=SHOW, direction="out", **args):
        graph = work(
            "contact_network",
            start=start,
            target=target,
            matter=matter,
            direction=direction,
            **args,
        )
        assert graph["status"] == status, (status, graph)
        assert graph["truncated"] is (status == "limit")
        assert [edge["id"] for edge in graph["edges"]] == list(ids), graph
        expected = {start}.union(*(endpoints[k] for k in ids))
        assert {n["id"] for n in graph["nodes"]} == expected, graph
        assert len(graph["nodes"]) == len(expected)
        return graph

    path = route(a, c, "found", (ab, bc))
    first, second = path["edges"]
    assert (first["left"], first["right"], first["symmetric"]) == (a, b, False)
    assert first["evidence"] == ["guide"] and second["symmetric"] is True
    assert [n["id"] for n in path["nodes"]] == [a, b, c]
    assert route(c, b, "found", (bc,))["edges"] == [second]
    route(b, a, "disconnected")
    assert route(b, a, "found", (ab,), direction="in")["edges"] == [first]
    [trip] = route(c, a, "found", (ca,), matter=TRIP)["edges"]
    route(c, a, "disconnected")
    limited = route(a, c, "limit", max_steps=1)
    assert limited["steps"] <= 1
    route(a, c, "disconnected", parts=("contacts",))
    work("contact_directory", parts=("diary", "library"), fail="unavailable")
    assert call("status")["head"] == head

    def view(status, **args):
        detail = work("contact_view", person=a, matter=SHOW, **args)
        assert detail["status"] == status, detail
        return detail

    [item] = view("known")["items"]
    assert (item["id"], item["source"]) == (pin, "guide")
    saved_head = head
    submit(
        "challenge",
        original(
            "contrary",
            "分工记录尚有争议。",
            part="library",
            kind="claim",
            against=["guide"],
        ),
    )
    work("contact_directory", expected=saved_head, fail="stale_snapshot")
    work(
        "save_person",
        name="旧表",
        token="old",
        expected=saved_head,
        fail="stale_snapshot",
    )
    view("disputed")
    route(a, b, "disconnected")
    # A disabled reader cannot make a known objection disappear or disclose its id.
    restricted = ("diary", "contacts")
    assert "contrary" not in json.dumps(view("disputed", parts=restricted))
    route(a, b, "disconnected", parts=restricted)
    submit("release", {"op": "withdraw", "target": "contrary"})
    route(a, c, "found", (ab, bc))
    submit("store", {"op": "archive", "target": "team"})
    route(c, b, "disconnected")
    route(a, b, "found", (ab,))
    submit("restore", {"op": "restore", "target": "team"})

    # Ask both what was known at the time and what we know now about that time.
    end = work("end_relation", edition=ca, token="end")
    before = {"valid_at": trip["since"], "known_by": trip["known"]}
    past = route(c, a, "found", (ca,), matter=TRIP, **before)
    assert past["edges"] == [trip] and trip["until"] is None
    past = route(c, a, "found", (ca,), matter=TRIP, valid_at=trip["since"])
    [ended] = past["edges"]
    assert ended["edition"] == end and ended["until"]
    route(c, a, "disconnected", matter=TRIP, valid_at=ended["until"])

    updated = work(
        "save_person", name="方苇", caption="策展", previous=c, token="update"
    )
    assert updated != c
    # A generic withdrawal of the newest edition would leave older names behind.
    call(
        "submit",
        "--expected",
        head,
        "--token",
        "raw-withdraw",
        data=[{"op": "withdraw", "target": updated}],
        fail="control",
    )
    work("save_person", name="旧名", previous=c, token="stale", fail="stale_target")
    [person] = work("contact_directory", query="方苇")["people"]
    assert person["id"] == c and person["edition"] == updated
    route(a, c, "found", (ab, bc))
    submit("revoke", {"op": "withdraw", "target": "guide"})
    route(a, b, "disconnected")
    route(c, b, "found", (bc,))
    assert "guide" not in json.dumps(view("unknown"))
    work("remove_contact", edition=updated, token="remove")
    assert not work("contact_directory", query="方苇")["people"]
    assert not work("contact_directory", query="方苇", **before)["people"]
    nearby = work("contact_network", start=b, matter=SHOW)
    assert nearby["status"] == "neighborhood" and not nearby["edges"]
    assert c not in json.dumps(nearby)
    final = call("status")
    assert (final["head"], final["revision"]) == (head, revision)
    return {"processes": processes, "commits": revision}


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print("CONTACTS PASS", verify(Path(folder) / "practice"))
