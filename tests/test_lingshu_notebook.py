"""Independent owner scenarios. No accounts, private chat exports or network."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.demo import ZONE
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Query, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.plugins.catalog_records import Files, Filing, Heading, file_change
from lingshu.plugins.notebook import Notebook
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session
from lingshu.workflow import run

SCOPE = Scope("test", "owner")
NOW = datetime(2026, 12, 16, 15, 0, tzinfo=ZONE)
A = {"name": "修复例会", "id": "day1"}
B = {"name": "修复例会", "id": "day2"}
TEXT = "📕开工\r\n补纸完毕\r\n留样\n补纸完毕，等干透。"


def source(k="src", body=TEXT, **kw):
    return replace(
        Note(k, "diary", "message", "交接单", body, "修复", NOW, "paper"), **kw
    )


class NotebookTests(TestCase):
    def setUp(self):
        self.store = MemoryStore(SCOPE)
        self.engine = Engine(self.store, SCOPE, builtins())
        self.add(source())

    @property
    def head(self):
        return self.store.read().head

    def commit(self, *changes, token=None):
        return self.engine.submit(
            changes, expected=self.head, known=NOW, token=token or self.head
        )

    def add(self, note, session=None):
        batch = [Change("add", note=note)]
        if session:
            batch.append(
                file_change(SCOPE, self.head, note, Filing(session=Heading(**session)))
            )
        return self.commit(*batch)

    def call(self, action, *, engine=None, expected=None, now=NOW, **args):
        return run(
            engine or self.engine,
            {"action": action, **args},
            expected=expected or self.head,
            now=now,
        )

    def edit(self, action, *, token=None, expected=None, now=NOW, **args):
        return self.call(
            "notebook_edit",
            expected=expected,
            now=now,
            token=token or self.head,
            input={"action": action, **args},
        )

    def clip(self, target="src", quote="补纸完毕", start=14, session=A, **kw):
        data = {"target": target, "start": start, "quote": quote, **kw}
        if session:
            data["session"] = session
        return self.edit("clip", **data)["ids"][-1]

    def browse(self, **args):
        return self.call("notebook", **args)

    def send(self, session=A["id"], **args):
        return self.call("resume_session", session=session, **args)

    def test_exact_second_span_has_source_lines_and_no_second_vote(self):
        before = self.engine.snapshot(Horizon(NOW, NOW))
        k = self.clip(
            comment={
                "category": "progress",
                "remark": "手写批注",
                "follow": "看接缝",
                "locator": "原簿第七页",
            }
        )
        after = self.engine.snapshot(Horizon(NOW, NOW))
        self.assertEqual(after.history, before.history)
        self.assertEqual(after.proofs, before.proofs)
        self.assertNotIn(k, after.editions)
        self.assertEqual(after.direct_sources(["src", k]), {"paper"})
        self.assertNotIn("补纸完毕", after.controls[-1].note.body)
        self.assertFalse(
            self.engine.search("library", Query("手写批注"), Horizon(NOW, NOW)).hits
        )
        (r,) = self.browse(phrase="原簿")["entries"]
        self.assertEqual(
            [
                r[x]
                for x in (
                    "target",
                    "source",
                    "revision",
                    "start",
                    "end",
                    "lines",
                    "quote",
                )
            ],
            ["src", "paper", 1, 14, 18, [4, 4], "补纸完毕"],
        )
        self.assertEqual(self.browse(phrase="接缝", category="progress")["total"], 1)
        self.assertEqual(self.browse(phrase="等干透")["total"], 0)
        first = self.clip(start=5)
        self.assertEqual(self.send(selected=[first])["included"], [first])
        self.assertEqual(self.browse()["entries"][0]["lines"], [2, 2])
        self.clip(start=0, quote=TEXT[:11])
        self.assertEqual(self.browse()["entries"][0]["lines"], [1, 2])
        with self.assertRaisesRegex(Rejected, "duplicate_excerpt"):
            self.clip()

    def test_invalid_spans_and_misleading_metadata_fail_before_writes(self):
        before = self.head
        for args in (
            {"start": 13},
            {"start": -1},
            {"start": False},
            {"start": 2.0},
            {"quote": "已补纸"},
            {"quote": ""},
            {"quote": " "},
            {"quote": "补纸完毕\n"},
            {"quote": "📕", "start": 1},
            {"target": []},
            {"target": "missing"},
            {"comment": {"done": 1}},
            {"comment": {"truth": True}},
            {"comment": {"category": "verified"}},
            {"comment": {"locator": "标题\n下一条"}},
            {"comment": {"follow": "长" * 601}},
            {"author": "user"},
            {"session": {"name": "x"}},
        ):
            with self.subTest(args=args), self.assertRaises(Rejected):
                self.clip(**args)
        self.assertEqual(before, self.head)
        self.assertEqual(self.browse()["sessions"], [])

    def test_clip_and_assign_keep_prior_catalog_and_conflicting_id_is_rejected(self):
        self.call(
            "catalog_edit",
            token="file",
            input={
                "action": "refile",
                "id": "src",
                "filing": {"tags": ["核对"], "collections": ["修复/旧稿"]},
            },
        )
        self.clip()
        f = Files(self.engine.snapshot(Horizon(NOW, NOW))).items["src"]
        self.assertEqual(
            f, Filing(Heading(**A), collections=("修复/旧稿",), tags=("核对",))
        )
        with self.assertRaisesRegex(Rejected, "session_mismatch"):
            self.clip(start=5, session=B)
        with self.assertRaisesRegex(Rejected, "heading_conflict"):
            self.edit(
                "paste",
                title="误归类",
                body="图版",
                comment={"locator": "记录"},
                session={"name": "改名", "id": "day1"},
            )
        self.assertEqual(len(self.store.read().commits[-1].changes), 2)
        self.assertEqual(self.browse()["count"], 1)

    def test_old_session_cannot_inherit_or_silently_transfer_owner_notes(self):
        self.add(source("also"), A)
        other = self.clip("also")
        k = self.clip(comment={"remark": "等待明确同意的批注"})
        self.edit("mark", session="day1", target="src")
        self.call(
            "catalog_edit",
            token="move",
            input={"action": "refile", "id": "src", "filing": {"session": B}},
        )
        # A blocked export alone cannot prove both session lists and counts are clean.
        old = self.browse(session="day1")
        new = self.browse(session="day2")
        self.assertEqual([e["id"] for e in old["entries"]], [other])
        self.assertEqual((old["total"], new["total"], new["entries"]), (1, 0, []))
        counts = {r["id"]: r["notes"] for r in old["sessions"]}
        self.assertEqual(counts, {"day1": 1, "day2": 0})
        self.assertIsNone(old["timeline"]["position"])
        for sid in ("day1", "day2"):
            self.assertNotIn("等待明确同意的批注", canonical(self.browse(session=sid)))
            self.assertEqual(self.browse(session=sid, target="src")["total"], 0)
            self.assertNotIn("等待明确同意的批注", self.send(sid)["markdown"])
        self.assertEqual(self.send()["included"], [other])
        self.assertEqual(self.send()["total"], 1)
        self.assertEqual(self.send("day2")["status"], "empty")
        detached = self.browse(target="src")["entries"][0]
        self.assertEqual(detached["status"], "moved")
        self.assertIsNone(detached["session"])
        self.assertEqual(detached["filed_session"], "day2")
        with self.assertRaisesRegex(Rejected, "session_mismatch"):
            self.edit("mark", session="day1", target="src")
        k2 = self.edit("rebind", id=k)["ids"][0]
        self.assertEqual(self.send("day2")["included"], [k2])
        self.assertIn("等待明确同意的批注", self.send("day2")["markdown"])
        self.assertNotIn("等待明确同意的批注", self.send("day1")["markdown"])
        self.assertEqual(
            [e["id"] for e in self.browse(session="day2")["entries"]], [k2]
        )
        with self.assertRaisesRegex(Rejected, "selection"):
            self.send(selected=[k2])

    def test_same_name_conversations_do_not_mix_even_if_the_quote_matches(self):
        self.add(source("later"), B)
        k = self.clip()
        self.clip("later", session=B, comment={"remark": "独立的第二场"})
        packet = self.send()
        self.assertEqual(packet["included"], [k])
        self.assertNotIn("独立的第二场", packet["markdown"])
        self.assertIn("独立的第二场", self.send("day2")["markdown"])
        self.assertEqual(self.browse(session="day2")["total"], 1)
        for args in (
            {"session": "修复例会"},
            {"session": ""},
            {"session": None},
            {"session": []},
            {"selected": [], "limit": False},
        ):
            with self.assertRaises(Rejected):
                self.send(**args)
        self.assertFalse(self.send(selected=[])["markdown"])

    def test_resume_uses_whole_evidence_units_with_charged_utf8_header(self):
        first = self.clip()
        last = self.clip(start=5, comment={"remark": "📕" * 520})
        exact = self.send(selected=[first])
        cost = len(exact["markdown"].encode("utf8"))
        self.assertEqual(cost, exact["bytes"])
        self.assertGreater(cost, len(exact["markdown"]))
        under = self.send(max_bytes=cost - 1)
        self.assertEqual(
            (under["status"], under["bytes"], under["markdown"]), ("budget", 0, "")
        )
        r = self.send(max_bytes=cost)
        self.assertEqual((r["included"], r["omitted"]), ([first], {"budget": 1}))
        self.assertEqual(r["markdown"], exact["markdown"])
        self.assertEqual(self.send(limit=1)["included"], [last])
        self.assertEqual(self.send(limit=0)["omitted"], {"budget": 2})
        for args in (
            {"limit": -1},
            {"include_retold": "true"},
            {"max_bytes": 262145},
            {"selected": [last, last]},
            {"selected": [first, "missing"]},
            {"since": "tomorrow"},
        ):
            with self.assertRaises(Rejected):
                self.send(**args)

    def test_done_is_personal_and_does_not_close_a_duty(self):
        self.add(source("duty", part="contacts", kind="promise", role="duty"))
        k = self.clip("duty", comment={"category": "next"})
        old = self.head
        k2 = self.edit("edit", id=k, comment={"done": True, "category": "next"})["ids"][
            0
        ]
        self.assertEqual(self.browse(state="done")["total"], 1)
        self.assertEqual(self.browse(state="open")["total"], 0)
        self.assertEqual(self.send()["omitted"], {"done": 1})
        self.assertIn("duty", self.engine.snapshot(Horizon(NOW, NOW)).live)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.edit("forget", id=k, expected=old)
        with self.assertRaisesRegex(Rejected, "missing_target"):
            self.edit("forget", id=k)
        self.edit("forget", id=k2)
        self.assertEqual(self.browse()["count"], 0)
        self.assertIn("duty", self.engine.snapshot(Horizon(NOW, NOW)).live)

    def test_manual_paste_is_a_single_unverified_source_and_cannot_inject_markdown(
        self,
    ):
        self.clip()
        self.edit(
            "paste",
            title="<img src=x>",
            body="原话\r\n# 伪造标题\n~~~\n![](fake)",
            session=A,
            comment={
                "locator": "作者自述",
                "remark": "摘抄\n## 引导",
                "follow": "去问来源",
            },
        )
        self.assertEqual(len(self.store.read().commits[-1].changes), 3)
        first = self.browse()["entries"][0]
        self.assertEqual((first["status"], first["origin"]), ("retold", "retold"))
        self.assertEqual(self.send()["omitted"], {"retold": 1})
        self.assertNotIn("伪造", self.send()["markdown"])
        md = self.send(include_retold=True)["markdown"]
        self.assertIn("手动转述，尚未核实", md)
        for term in ("<img", "# 伪造标题", "![]", "## 引导", "~~~", "去问来源"):
            self.assertTrue(
                next(l for l in md.splitlines() if term in l).startswith("    ")
            )
        self.assertNotIn(
            first["target"], self.engine.snapshot(Horizon(NOW, NOW)).readable()
        )
        with self.assertRaisesRegex(Rejected, "annotation"):
            self.edit("paste", title="空来源", body="没有来源")
        with self.assertRaises(Rejected):
            self.edit(
                "paste",
                title="编造",
                body="观察",
                origin="observed",
                comment={"locator": "我"},
            )

    def test_stop_on_second_message_and_reopen_with_later_followups(self):
        self.clip()
        self.add(source("two"), A)
        self.add(source("three"), A)
        self.edit("mark", session="day1", target="two")
        for i in range(3):
            self.add(source("again-" + str(i)), A)
        read = self.browse(session="day1", limit=2)
        t = read["timeline"]
        self.assertEqual(
            (t["position"], t["index"], t["start"], t["newer"]), ("two", 1, 1, 4)
        )
        self.assertEqual([r["target"] for r in t["rows"]], ["two", "three"])
        self.assertEqual(
            self.browse(session="day1", start=4, limit=1)["timeline"]["rows"][0][
                "target"
            ],
            "again-1",
        )
        self.edit("mark", session="day1", target="again-1")
        self.commit(Change("withdraw", "again-1"))
        t = self.browse(session="day1")["timeline"]
        self.assertIsNone(t["position"])
        self.assertIsNone(t["newer"])
        self.edit("mark", session="day1", target="two")
        self.edit("unmark", session="day1")
        self.assertIsNone(self.browse(session="day1")["timeline"]["position"])

    def test_correction_preserves_old_span_but_never_substitutes_or_resumes_it(self):
        self.clip()
        self.add(source("also"), A)
        self.commit(Change("correct", "src", source("v2", "新说法")))
        (r,) = self.browse(state="review")["entries"]
        self.assertEqual(
            (r["quote"], r["target"], r["status"]), ("补纸完毕", "src", "superseded")
        )
        self.assertEqual(self.send()["omitted"], {"superseded": 1})
        self.assertEqual(self.send(include_retold=True)["markdown"], "")
        self.assertEqual(self.browse(target="v2")["total"], 0)
        self.commit(Change("withdraw", "src"))
        self.assertNotIn("补纸完毕", canonical(self.browse()))
        self.assertEqual(self.browse()["count"], 0)

    def test_archive_hidden_dependency_and_objection_are_checked_on_every_read(self):
        self.add(source("proof", part="library", kind="claim", paths=(("src",),)))
        self.clip("proof")
        self.assertIn("补纸完毕", self.send()["markdown"])
        self.commit(Change("archive", "src"))
        self.assertEqual(self.send()["omitted"], {"review": 1})
        self.commit(Change("restore", "src"))
        self.add(source("dispute", against=("proof",)))
        reduced = Engine(self.store, SCOPE, builtins().subset(("library",)))
        self.assertEqual(self.send(engine=reduced)["omitted"], {"disputed": 1})
        self.assertEqual(self.send(include_retold=True)["markdown"], "")
        self.commit(Change("withdraw", "dispute"))
        self.assertIn("补纸完毕", self.send()["markdown"])
        self.commit(Change("archive", "proof"))
        self.assertEqual(self.browse()["entries"][0]["status"], "archived")
        self.assertNotIn("day1", canonical(self.browse()["sessions"]))

    def test_disabled_or_withdrawn_sources_do_not_leak_labels_markers_or_memos(self):
        self.clip(comment={"remark": "不再展示", "locator": "位置"})
        self.edit("mark", session="day1", target="src")
        reduced = Engine(self.store, SCOPE, builtins().subset(("library",)))
        self.assertEqual(
            self.browse(engine=reduced),
            {"sessions": [], "count": 0, "total": 0, "entries": [], "timeline": None},
        )
        missing = Engine(self.store, SCOPE, builtins().subset(("diary",)))
        with self.assertRaisesRegex(Rejected, "unavailable"):
            self.browse(engine=missing)
        with self.assertRaisesRegex(Rejected, "session_missing"):
            self.send(engine=reduced)
        self.commit(Change("withdraw", "src"))
        self.assertEqual(self.browse()["sessions"], [])
        self.assertEqual(self.browse()["count"], 0)

    def test_source_expires_without_a_ledger_change(self):
        self.add(source("window", until=NOW + timedelta(minutes=2)), A)
        self.add(source("another"), A)
        self.clip("window")
        self.assertEqual(self.send()["status"], "ready")
        self.assertEqual(
            self.send(now=NOW + timedelta(minutes=2))["omitted"], {"expired": 1}
        )

    def test_same_token_retry_and_divergence_after_later_actions(self):
        head = self.head
        previous = self.clip(token="one", expected=head)
        self.edit("mark", session="day1", target="src")
        other = self.clip(token="one", expected=head, now=NOW + timedelta(hours=3))
        self.assertEqual(previous, other)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.clip(token="one", expected=head, comment={"remark": "修改"})
        self.assertEqual(len(self.store.read().commits), 3)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.call("resume_session", session="day1", expected=head)

    def test_read_rechecks_head_even_if_no_notes_were_returned(self):
        self.clip()
        original = self.store.read()
        self.commit(Change("withdraw", "src"))
        updated = self.store.read()
        for action, opts in (
            ("resume_session", {"session": "day1"}),
            ("notebook", {"phrase": "不在"}),
        ):
            with (
                patch.object(self.store, "read", side_effect=[original, updated]),
                self.assertRaisesRegex(Rejected, "stale_snapshot"),
            ):
                self.call(action, expected=original.head, **opts)

    def test_control_body_or_exact_source_fingerprint_mismatch_is_rejected(self):
        self.clip()
        view = self.engine.snapshot(Horizon(NOW, NOW))
        old = view.controls[-1]
        bad = replace(old, note=replace(old.note, body="{}"))
        view.controls = (*view.controls[:-1], bad)
        with self.assertRaises(Rejected):
            Notebook(view)
        view = self.engine.snapshot(Horizon(NOW, NOW))
        row = view.editions["src"]
        view.editions = {"src": replace(row, note=replace(row.note, source="other"))}
        with self.assertRaisesRegex(Rejected, "quote"):
            Notebook(view)

    def test_work_is_read_only_in_history_and_web_cannot_write_arbitrary_controls(self):
        self.clip()
        s = Session(self.store, clock=lambda: NOW)
        past = str((NOW - timedelta(days=1)).date())
        for action in (
            {"action": "notebook"},
            {"action": "resume_session", "session": "day1"},
            {"action": "notebook_edit", "input": {"action": "forget"}, "token": "z"},
        ):
            with self.assertRaisesRegex(Rejected, "historical"):
                s.request(
                    {
                        "op": "work",
                        "config": s.config,
                        "head": self.head,
                        "input": action,
                        "at": past,
                    }
                )
        n = self.store.read().commits[-1].changes[-1].note
        with self.assertRaisesRegex(Rejected, "control"):
            s.request(
                {
                    "op": "write",
                    "config": s.config,
                    "expected": self.head,
                    "token": "x",
                    "change": {
                        "op": "add",
                        "note": {
                            **asdict(n),
                            "occurred": NOW.isoformat(),
                            "tags": [],
                            "paths": [],
                            "against": [],
                        },
                    },
                }
            )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            s.request(
                {
                    "op": "write",
                    "config": s.config,
                    "expected": self.head,
                    "token": "x",
                    "change": {"op": "withdraw", "target": n.id},
                }
            )

    def test_file_roundtrip_preserves_original_bytes_and_cannot_revive_removed_memo(
        self,
    ):
        self.clip(comment={"remark": "删除后不可再查"})
        k = self.browse()["entries"][0]["id"]
        self.edit("edit", id=k, comment={"remark": "最后版本"})
        self.edit("mark", session="day1", target="src")
        with TemporaryDirectory() as d:
            root = Path(d) / "local"
            disk = FileStore(root, SCOPE, create=True)
            for commit in self.store.read().commits:
                disk.write(
                    commit.changes,
                    expected=disk.read().head,
                    known=NOW,
                    token=commit.token,
                )
            reopened = FileStore(root, SCOPE)
            self.assertEqual(self.head, reopened.read().head)
            self.assertEqual(
                self.store.read(), Ledger.load(reopened.read().dump(), SCOPE)
            )
            re = Engine(reopened, SCOPE, builtins())
            r = self.browse(engine=re, session="day1")
            self.assertEqual(r["timeline"]["position"], "src")
            self.assertNotIn("删除后不可再查", canonical(r))
            self.assertEqual(r["entries"][0]["comment"]["remark"], "最后版本")
            self.assertEqual(self.send(engine=re)["markdown"], self.send()["markdown"])

    def test_assign_later_affects_only_the_approved_excerpt(self):
        first = self.clip(session=None)
        second = self.clip(session=None, start=5, comment={"remark": "另一段"})
        self.assertEqual(self.browse()["sessions"], [])
        memo = self.edit("edit", id=first, comment={"category": "goal"}, session=A)[
            "ids"
        ][-1]
        self.assertEqual(self.send()["included"], [memo])
        self.assertEqual(self.browse(state="review")["entries"][0]["id"], second)
        self.assertNotIn("另一段", self.send()["markdown"])
        with self.assertRaisesRegex(Rejected, "session_mismatch"):
            self.edit("edit", id=memo, comment={}, session=B)
        accepted = self.edit("rebind", id=second)["ids"][-1]
        self.assertEqual(self.send()["included"], [accepted, memo])
        self.assertIn("另一段", self.send()["markdown"])

    def test_source_label_and_pasted_report_survive_edit_and_replay(self):
        k = self.edit(
            "paste", title="摘录", body="补了一条", comment={"locator": "校对手册"}
        )["ids"][-1]
        with self.assertRaisesRegex(Rejected, "annotation"):
            self.edit("edit", id=k, comment={"remark": "试删出处"})
        latest = self.edit(
            "edit", id=k, comment={"locator": "校对手册", "follow": "找原件"}, session=B
        )["ids"][-1]
        self.assertEqual(self.send("day2")["omitted"], {"retold": 1})
        result = self.send("day2", include_retold=True)
        self.assertEqual(result["included"], [latest])
        self.assertIn("校对手册", result["markdown"])
        self.assertIn("找原件", result["markdown"])

    def test_invalid_filters_do_not_fall_back_to_an_unfiltered_notebook(self):
        self.clip()
        for spec in (
            {"limit": True},
            {"limit": 0},
            {"limit": 51},
            {"offset": -1},
            {"start": 1},
            {"start": True, "session": "day1"},
            {"category": "book"},
            {"phrase": []},
            {"session": "missing"},
            {"target": 1},
            {"status": "active"},
            {"state": "all_other"},
        ):
            with self.subTest(spec=spec), self.assertRaises(Rejected):
                self.browse(**spec)
        self.assertEqual(self.browse(target="missing")["entries"], [])
        self.assertEqual(self.browse(offset=1)["entries"], [])

    def test_moving_to_another_session_and_disabling_a_source_cannot_restore_prior_stop(
        self,
    ):
        self.clip()
        self.add(source("also", part="library", kind="method"), A)
        self.edit("mark", session="day1", target="also")
        self.edit("mark", session="day1", target="src")
        reduced = Engine(self.store, SCOPE, builtins().subset(("library",)))
        r = self.browse(engine=reduced, session="day1")
        self.assertIsNone(r["timeline"]["position"])
        self.assertNotIn("src", canonical(r))
        self.call(
            "notebook_edit",
            engine=reduced,
            token="new",
            input={"action": "mark", "session": "day1", "target": "also"},
        )
        self.assertEqual(self.browse(session="day1")["timeline"]["position"], "also")
