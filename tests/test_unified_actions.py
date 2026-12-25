"""持有人统一写入协议。对照既有个人与受管读取，全部使用临时合成库。"""

from unittest import TestCase
from unittest.mock import patch

import test_unified_read as fixture
from lingshu.adapters.records import Records
from lingshu.adapters.shared_journal import SharedJournal
from lingshu.kernel import Rejected
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk


class Actions(TestCase):
    def setUp(self):
        """功能名：准备两库。适用条件：临时凭据。子功能：显式启用编辑。不适用条件：不读取现役库。"""
        t = self.t = fixture.Twins()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.readonly = t.desk
        t.desk = UnifiedDesk(t.old, t.m, t.key, edit=True)

    def draft(self, source, part="diary"):
        """功能名：填写新增。适用条件：指定一个来源。子功能：传本库适用字段。不适用条件：不是裁定。"""
        self.t.select(source)
        params = dict(scope="self:lin") if source == "managed" else dict(event="春游")
        return self.t.read(
            "propose",
            action="add",
            part=part,
            title="芦苇",
            content="看芦苇🌱\n第二行",
            **params,
        )

    def decide(self, row, choice="approve"):
        """功能名：裁定预览。适用条件：冻结内容。子功能：核对本窗口回执。不适用条件：不查其他用户。"""
        token = row["proposal"]
        result = self.t.read("decide", proposal=token, decision=choice)
        self.assertFalse(result["replayed"])
        self.assertEqual(
            result["receipt"], self.t.read("receipt", proposal=token)["receipt"]
        )
        self.assertEqual(result["receipt"]["decision"], choice)
        return result["receipt"]

    def ref(self, query="鹭湾"):
        """功能名：当前原件定位。适用条件：已选来源。子功能：获取短期引用。不适用条件：不使用裸编号。"""
        return self.t.read("search", query=query)["hits"][0]["ref"]

    def test_default_closed(self):
        t = self.t
        t.desk = self.readonly
        for src in ("personal", "managed"):
            opened = t.ok(dict(op="open", source=src))
            self.assertTrue(opened["readonly"])
            self.assertNotIn("propose", opened["actions"])
            t.select(src)
            t.deny(
                t.request(
                    "propose",
                    action="add",
                    part="diary",
                    title="示例",
                    content="内容",
                    **(
                        {"event": "活动"}
                        if src == "personal"
                        else {"scope": "self:lin"}
                    ),
                )
            )

    def test_preview_reject_and_repeat(self):
        t = self.t
        for src in ("personal", "managed"):
            before = t.p.read().head, t.m.snapshot()
            draft = self.draft(src)
            self.assertEqual(t.read("watch")["active"], True)
            self.assertEqual(before, (t.p.read().head, t.m.snapshot()))
            receipt = self.decide(draft, "reject")
            self.assertNotIn("id", receipt)
            self.assertEqual(before, (t.p.read().head, t.m.snapshot()))
            draft = self.draft(src)
            ack = self.decide(draft)
            after = t.p.read().head, t.m.snapshot()
            repeated = t.read("decide", proposal=draft["proposal"], decision="approve")
            self.assertTrue(repeated["replayed"])
            self.assertEqual(ack, repeated["receipt"])
            self.assertEqual(after, (t.p.read().head, t.m.snapshot()))
            item = t.read("get", ref=self.ref("芦苇"))["item"]
            self.assertEqual(item["content"], draft["after"]["content"])
            self.assertEqual(item["version"], ack["version"])
            self.assertEqual(
                item["use"], "incomplete" if src == "personal" else "reference_only"
            )

    def test_personal_revision_keeps_original(self):
        t = self.t
        t.select("personal")
        draft = t.read(
            "propose", action="edit", ref=self.ref(), title="新排练", content="鹭湾周五"
        )
        self.assertEqual(draft["before"]["content"], t.note.body)
        ack = self.decide(draft)
        self.assertEqual(ack["committed_state"], "personal_entry")
        history = t.read("history", ref=self.ref())["versions"]
        self.assertEqual([h["id"] for h in history], [ack["id"], "A"])
        self.assertEqual(
            t.read("get", ref=history[1]["ref"])["item"]["content"], t.note.body
        )
        t.deny(
            t.request(
                "propose",
                action="edit",
                ref=history[1]["ref"],
                title="旧",
                content="改旧",
            )
        )
        t.select("personal")
        t.deny(
            t.request(
                "propose",
                action="verify",
                ref=self.ref(),
                basis="依据",
                evidence="附件",
            )
        )

    def test_shared_store(self):
        t = self.t
        shared = SharedJournal(t.m, t.p.scope, t.key)
        shared.transfer(t.folder, expect=shared.transfer(t.folder)["expect"])
        t.desk = UnifiedDesk(Session(shared), t.m, t.key, edit=True)
        before = t.p.read().head
        for part in ("diary", "library", "contacts"):
            self.decide(self.draft("personal", part))
        self.assertEqual(len(t.read("search", query="芦苇")["hits"]), 3)
        self.assertEqual(before, t.p.read().head)
        t.select("managed")
        self.assertFalse(t.read("search", query="芦苇")["hits"])

    def test_review_bound_to_edition(self):
        t = self.t
        t.select("managed")
        for action in ("reopen", "edit"):
            d = t.read(
                "propose",
                action="verify",
                ref=self.ref(),
                basis="对照排练单",
                evidence="排练单第七行",
            )
            self.assertEqual(self.decide(d)["committed_state"], "verified")
            item = t.m.get(t.a["id"])
            self.assertEqual(item["review"]["reviewed_version"], d["before"]["version"])
            params = (
                dict(basis="需要重验")
                if action == "reopen"
                else dict(title="修订", content="鹭湾周五")
            )
            draft = t.read("propose", action=action, ref=self.ref(), **params)
            self.assertEqual(self.decide(draft)["committed_state"], "unverified")
            self.assertEqual(t.m.get(t.a["id"])["use"], "reference_only")
            self.assertFalse(t.m.search("鹭湾", verification="verified")["hits"])

    def test_no_review_or_self_write(self):
        t = self.t
        second = Records(t.home, "demo", "lin", "second")
        t.desk = UnifiedDesk(t.old, second, t.key, edit=True)
        t.select("personal")
        t.deny(
            t.request(
                "propose",
                action="add",
                event="活动",
                part="diary",
                title="例子",
                content="越权",
            )
        )
        t.select("managed")
        t.deny(
            t.request(
                "propose",
                action="verify",
                ref=self.ref(),
                basis="对照",
                evidence="原单",
            )
        )
        t.select("managed")
        t.deny(
            t.request(
                "propose", action="edit", ref=self.ref(), title="示例", content="越权"
            )
        )
        for actor, sid in (("lin", "agent"), ("yu", "other")):
            with self.assertRaises(Rejected):
                UnifiedDesk(
                    t.old, Records(t.home, "demo", actor, sid), t.key, edit=True
                )

    def test_missing_evidence_and_wrong_scope(self):
        t = self.t
        for evidence in ("", t.a["id"], t.a["version"]):
            t.select("managed")
            t.deny(
                t.request(
                    "propose",
                    action="verify",
                    ref=self.ref(),
                    basis="比对",
                    evidence=evidence,
                )
            )
        for more in (
            dict(scope="session:second"),
            dict(scope="self:lin", verification="verified"),
        ):
            t.select("managed")
            t.deny(
                t.request(
                    "propose",
                    action="add",
                    part="diary",
                    title="示例",
                    content="例子",
                    **more,
                )
            )

    def test_expiration_switch_and_forgery(self):
        t = self.t
        before = t.p.read().head, t.m.snapshot()
        for src in ("personal", "managed"):
            d = self.draft(src)
            t.deny(
                t.request(
                    "decide", proposal=d["proposal"], decision="approve", content="替换"
                )
            )
            d = self.draft(src)
            with patch(
                "lingshu.studio.unified.monotonic",
                return_value=t.desk.pending.expires + 1,
            ):
                t.deny(t.request("decide", proposal=d["proposal"], decision="approve"))
            d = self.draft(src)
            t.select("managed" if src == "personal" else "personal")
            t.deny(t.request("decide", proposal=d["proposal"], decision="approve"))
        self.assertEqual(before, (t.p.read().head, t.m.snapshot()))

    def test_concurrent_change(self):
        t = self.t
        for src in ("managed", "personal"):
            d = self.draft(src)
            if src == "managed":
                t.m.submit("add", **dict(t.args, token="elsewhere"))
            else:
                t.put(
                    fixture.Change(
                        "correct", "A", fixture.replace(t.note, id="B", body="周日")
                    )
                )
            before = t.p.read().head, t.m.snapshot()
            t.deny(t.request("decide", proposal=d["proposal"], decision="approve"))
            self.assertEqual(before, (t.p.read().head, t.m.snapshot()))

    def test_revoke_after_preview(self):
        t = self.t
        before = t.p.read().head
        a = self.draft("personal")
        desk = t.desk
        req = t.request("decide", proposal=a["proposal"], decision="approve")
        t.desk = UnifiedDesk(t.old, t.m, t.key, edit=True)
        b = self.draft("managed")
        t.revoke()
        t.deny(t.request("decide", proposal=b["proposal"], decision="approve"))
        t.desk = desk
        t.deny(req)
        self.assertEqual(before, t.p.read().head)
        self.assertFalse(
            Records(t.home, "demo", "lin", "second").search("芦苇")["hits"]
        )
