"""#1210 补测。用三个独立的临时人格比对本机明文原件、恢复前副本与普通查询可见范围。"""

from contextlib import closing
from hashlib import sha256
import sqlite3
from unittest import TestCase

from lingshu.adapters import renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.persona_directory import workspace
from scripts.v11_client import approve
from scripts.v4_b_handoff import request
from scripts.v4_feedback import tools


def example(group, number):
    """功能名：构造题名与正文独立标记。适用条件：合成测试库。
    子功能：三个临时实例的各组数据互不复用。不适用条件：不抽取本机资料。
    """
    token = sha256(f"sample-{group}-{number}".encode()).hexdigest().upper()
    return "题名" + token[:16], "正文" + token[16:32]


def submit(ask, owner, pair, state):
    """功能名：生成批准、待批与拒绝对照。适用条件：此脚本创建的合成人格及默认批准模式。
    子功能：仅通过本次申请和审阅所见版本设置合成状态。不适用条件：不对真实待办做任何操作。
    """
    title, text = pair
    item = ask("remember", title=title, content=text, area="common")
    assert item["status"] == "pending"
    if state == "approved":
        approve(owner, item)
    elif state == "rejected":
        row = next(i for i in owner.dashboard()["pending"] if i["id"] == item["id"])
        owner.decide(row["id"], row["stamp"], False)
    else:
        assert state == "pending"


def inventory(root, approved, pending, declined, absent):
    """功能名：在已关闭宿主的副本里检查文件。适用条件：临时的本机明文工作库、备份或恢复结果。
    子功能：逐个核对 UTF-8 标记与从未写入的对照。不适用条件：没有找到标记不能证明物理清除或保密。
    """
    md = b"\n".join(p.read_bytes() for p in (root / "originals").rglob("*.md"))
    path = root / "journal.sqlite3"
    raw = path.read_bytes()
    assert all(value.encode() in md for pair in approved for value in pair)
    assert all(value.encode() in raw for pair in pending for value in pair)
    assert not any(value.encode() in md for pair in pending + declined for value in pair)
    assert not any(value.encode() in raw or value.encode() in md for pair in absent for value in pair)
    with closing(sqlite3.connect(path.as_uri() + "?immutable=1&mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    return tuple(sum(pair[index].encode() in raw for pair in declined) for index in (0, 1))


def samples(args, number):
    """功能名：原生备份与同人格恢复。适用条件：每次从独立空库启动一个真实宿主。
    子功能：覆盖过期、改动、有效恢复、回退点和前三条查询。不适用条件：不解开或改变外部资料。
    """
    pairs = [example(number, idx) for idx in range(29)]
    approved, pending = pairs[:16], pairs[16:20]
    declined, absent, late = pairs[20:24], pairs[24:28], pairs[28]
    test = TestCase()
    with workspace() as (_, group, store):
        root = store.path.parent
        owner = Persona(store)
        with tools(args, root) as ask:
            assert ask("memory_status")["mode"] == "ask"
            for state, rows in (("approved", approved), ("rejected", declined), ("pending", pending)):
                for pair in rows:
                    submit(ask, owner, pair, state)
        assert len(owner.dashboard()["pending"]) == 4
        data = (approved, pending, declined, absent + [late])
        baseline = inventory(root, *data)
        saved = group.request(store, dict(action="backup"))
        vault = group.folder / "archives" / store.scope.owner
        copy = vault / saved["id"] / "data"
        assert saved["pending"] == 4 and inventory(copy, *data) == baseline
        stale = request(group, store, saved)
        with tools(args, root) as ask:
            submit(ask, owner, late, "approved")
        before = renewal_data.stamp(root)
        with test.assertRaises(Rejected):
            group.request(store, stale)
        assert renewal_data.stamp(root) == before
        assert group.request(store, request(group, store, saved))["restored"]
        store = open_instance(root)
        assert inventory(root, *data) == baseline
        assert len(Persona(store).dashboard()["pending"]) == 4
        snapshots = group.request(store, dict(action="history"))["items"]
        prior, = [entry for entry in snapshots if entry["stamp"] == before]
        inventory(vault / prior["id"] / "data", approved + [late], pending, declined, absent)
        with tools(args, root) as ask:
            assert ask("memory_status")["mode"] == "ask"
            for pair in pairs:
                title, body = pair
                rows = ask("recall", query=title, cross=True, limit=3).get("items", [])
                assert len(rows) <= 3
                if pair in approved:
                    assert any(row["title"] == title and row["content"] == body for row in rows)
                else:
                    assert title not in str(rows) and body not in str(rows)
        damaged = group.request(store, dict(action="backup"))
        was_good = request(group, store, damaged)
        path = next((vault / damaged["id"] / "data/originals").rglob("*.md"))
        path.write_bytes(path.read_bytes() + b"changed")
        before = renewal_data.stamp(root)
        for action in (dict(action="restore_preview", id=damaged["id"]), was_good):
            with test.assertRaisesRegex(Rejected, "history_changed"):
                group.request(store, action)
            assert renewal_data.stamp(root) == before
        print("PASS local", number, "16 exact, 4 pending in SQLite only, 4 declined, 4 absent, 1 rollback only,",
              "declined title/body count in SQLite", baseline, "stale and damaged refused")


def exercise(args):
    """功能名：依次执行反馈中的三组样本。适用条件：指定 DSH 或 Codex 单端环境。
    子功能：逐轮打开工作库、快照和自动副本。不适用条件：不在多个宿主间并发。
    """
    for number in range(1, 4):
        samples(args, number)
    print("PASS #1210 48 approved, 12 pending, 12 declined, 12 absent, 3 later, 3 stale and 6 changed refused")
