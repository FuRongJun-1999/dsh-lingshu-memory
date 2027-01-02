"""J9 实测备份内容边界。所有资料均为现场合成。"""
from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from tempfile import TemporaryFile
import sqlite3
from unittest import TestCase

from lingshu.adapters import backup_package as package, backup_restore as restore, backup_scope, backup_seal as seal
from lingshu.adapters.activity import ActivityStore
from lingshu.adapters.instance import open_instance
from lingshu.adapters.instance_data import catalog
from lingshu.kernel import Rejected, Change, Note
from lingshu.persona import Persona
from lingshu.plugins import heat, heat_actions
from scripts.v11_client import confirmed
from scripts.v4_b import mode
from scripts.v4_feedback import tools
from scripts.v4_j7 import temporary
from scripts.v4_s_drafts import patch as amend
from scripts.v4_s_roles import role


def signals(owner, unverified):
    """功能名：合成有使用记录的历史。适用条件：测试时间与原件已知。
    子功能：覆盖多次反馈和未找到，区分本机查询与允许随包的摘要。不适用条件：不访问个人活动记录。
    """
    now = datetime.now(UTC)
    store = owner.store
    target = "observed-j9"
    note = Note(target, "diary", "event", "实点页数", "一百页", "印刷", now, "count", origin="observed")
    owner.engine.submit((Change("add", note=note),), expected=store.read().head, token="count", known=now)
    view = backup_scope.snapshot(store, datetime.now(UTC))
    assert target in view.readable() and unverified not in view.readable()
    parts = heat.audience(view)
    at = now.isoformat()
    query = heat.recipe(dict(phrase="J9-SECRET-QUERY", filters={}, mode="related", order="all", limit=20, bytes=262144))
    rows = [dict(id=f"use{i}", at=at, parts=parts, query=query, result="found" if i else "miss",
                 marks={unverified if i == 3 else target: dict(kind="used", at=at, importance=None)} if i else {}, unresolved=not i)
            for i in range(4)]
    state = dict(enabled=True, epoch="J9-OLD-SESSION", rows=rows)
    heat_actions.validate(state)
    ActivityStore(store).write(state, head=view.head, expected=None)


def contents(c):
    """功能名：从原件到全新环境逐条比对。适用条件：独立用户及两台等效的隔离主目录。
    子功能：校正身份、审稿历史、续办任务、重置权限、拒绝旧私有访问。不适用条件：不让新会话接管旧作者。
    """
    owner, store = c.owner, c.owner.store
    confirmed(owner)
    role(c, "现在换成面向技术同事只读审阅", "审阅者")
    chat, = owner.dashboard()["conversations"]
    owner.local("correct_role", dict(sid=chat["sid"], role="测试者", expected=chat["work_role"]["revision"]))
    first = c.note("分色", area="common")
    second = c.note("油墨", area="common")
    c.lesson("印刷工艺", first, second)
    c.write("亲历", "只供本次聊天查阅 J9-PRIVATE", area="session")
    c.write("习惯", "写作前校对", part="self")
    task = c.task("印样校读", next="二读")
    mode(owner, "ask")
    refusal = c.send("remember", title="不用", content="J9-REFUSED", area="common")
    item, = owner.dashboard()["pending"]
    owner.decide(refusal["id"], item["stamp"], False)
    ref = c.send("remember", title="工序", content="初稿", area="common")["id"]
    latest = amend(c, ref, content="J9-FINAL", area="work", matter="制版")
    assert latest["id"] != ref
    abandoned = c.send("remember", chat="already-off", title="已撤权申请", content="J9-NO")["id"]
    disabled = next(r for r in owner.dashboard()["conversations"] if r["sid"] != chat["sid"])
    from lingshu.adapters.identities import revoke
    revoke(store, disabled["sid"], disabled["job"])
    mode(owner, "full")
    with catalog(store, write=True) as db:
        db.execute("INSERT INTO decisions(action,ref,at) VALUES('codex_link','J9-OLD-DEVICE',?)",
                   (datetime.now(UTC).isoformat(),))
    signals(owner, first)
    before = owner.dashboard()
    with temporary() as (box, key):
        result = package.export(store, box, key, owner_for=Persona)
        counts = result["summary"]
        assert counts["pending"] == 2 and counts["rejected"] == counts["signals"] == 1, counts
        assert counts["active"] == len(before["records"])
        with temporary(), closing(restore.Preview(box, key, owner_for=Persona)) as review:
            review.review()
            assert all(review.info[k] == v for k, v in counts.items())
            assert review.info["mode"] == "full" and review.info["profile"]["confirmed"]
            text = (review.copy / "search-activity.json").read_text("utf8")
            assert "J9-" not in text and first not in text and "observed-j9" in text
            with closing(sqlite3.connect(review.copy / "journal.sqlite3")) as db:
                rows = db.execute("SELECT role,via FROM work_corrections").fetchall()
                assert ("测试者", "工作台纠正") in rows
                assert not db.execute("SELECT 1 FROM host_chats WHERE anchor<>'' OR length(salt)>0").fetchone()
                assert not db.execute("SELECT 1 FROM decisions WHERE ref='J9-OLD-DEVICE'").fetchone()
                assert db.execute("SELECT current FROM draft_links WHERE old=?", (ref,)).fetchone() == (latest["id"],)
            active = review.activate()
            new = Persona(open_instance(active))
            assert new.dashboard()["mode"] == "ask" and new.settings()[:2] == owner.settings()[:2]
            gone = next(row for row in new.dashboard()["pending"] if row["id"] == abandoned)
            assert gone["inactive"]
            with TestCase().assertRaises(Rejected):
                new.decide(gone["id"], gone["stamp"], True)
            new.decide(gone["id"], gone["stamp"], False)
            final, = new.dashboard()["pending"]
            assert not final["inactive"] and not final["unavailable"]
            assert final["stamp"] == latest["version"] and len(final["history"]) == 2
            assert new.decide(final["id"], final["stamp"], True, context=final["context"])["status"] == "saved"
            assert new.pending()["count"] == 0
            with tools(c.opts, active) as send:
                if c.opts.dsh:
                    assert send("memory_status")["reason"] == "chat_disabled"
                assert send("memory_status", chat="fresh")["mode"] == "ask"
                for value in ("J9-PRIVATE", "J9-REFUSED", "初稿"):
                    assert value not in str(send("recall", chat="fresh", query=value, cross=True).get("items"))
                assert task in str(send("recall", kind="plans", chat="fresh", cross=True))
                assert "J9-FINAL" in str(send("recall", query="工序", chat="fresh", cross=True))
                assert send("remember", title="换机", content="新待批", chat="fresh")["status"] == "pending"
                mode(new, "full")
                assert send("memory_status", chat="fresh")["mode"] == "full"
        assert owner.dashboard()["pending"] == before["pending"]
        assert "J9-SECRET-QUERY" in (store.path.parent / "search-activity.json").read_text("utf8")
        print("owner, corrected work, self, lesson, tasks, approval chain, protected scope and 4 samples -> 1 signal", counts)


def external(c):
    """功能名：核对不同外部来件。适用条件：同一原件，重新生成完整清单和密封配套。
    子功能：拒绝越界、损坏和未知结构，已知可重建缓存清理后重验。不适用条件：不改动用户来件。
    """
    target = c.note("留档票据")
    mode(c.owner, "ask")
    rid = c.send("remember", title="试稿", content="旧稿")["id"]
    amend(c, rid, content="新稿")
    store = c.owner.store
    with temporary() as (box, key):
        package.export(store, box, key, owner_for=Persona)
        home = box.parent
        cases = [
            "INSERT INTO contact_ranges VALUES('foreign','foreign')",
            "UPDATE host_chats SET salt=x'11'",
            "UPDATE host_chats SET anchor='foreign'",
            "UPDATE host_chats SET sid='foreign'",
            "UPDATE draft_edits SET request='missing'",
            "CREATE TABLE unknown_history (value TEXT)",
            package.structures(True)["search_frames"],
        ]
        for i, sql in enumerate(cases):
            tmp = home / f"package{i}"
            new_box, new_key = home / str(i), key.parent / str(i)
            with TemporaryFile(dir=home) as plain:
                seal.unseal(box, plain, key)
                package.unpack(plain, "portable", tmp)
            with closing(sqlite3.connect(tmp / "journal.sqlite3")) as db, db:
                db.execute(sql)
                if i == len(cases) - 1:
                    db.execute("INSERT INTO search_frames VALUES('old',x'01',x'02')")
            with TemporaryFile(dir=home) as plain:
                package.pack(tmp, plain, "portable", at=package.moment())
                seal.seal(plain, new_box, new_key, key_target=key.parent.stat())
            original = sha256(new_box.read_bytes()).digest()
            with closing(restore.Preview(new_box, new_key, owner_for=Persona)) as review:
                if i == len(cases) - 1:
                    review.review()
                    assert "search_frames" not in restore.database(review.copy)[0]
                    assert "留档票据" in str(review.info)
                else:
                    with TestCase().assertRaises(Rejected):
                        review.review()
                    assert not review.ready
            assert original == sha256(new_box.read_bytes()).digest()
    assert target in str(c.read(query="留档票据"))
    print("6 structurally sealed invalid inputs rejected; known derived table removed only from staging")


CASES = (contents, external)
