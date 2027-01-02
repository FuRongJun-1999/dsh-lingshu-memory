"""单人格待批修正、人物卡与状态的日常操作回归。"""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import test_v4_transition
from lingshu.adapters import transition
from lingshu.adapters.journal import local_store
from lingshu.desktop import _return_details

from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.persona_read import routes
from lingshu.kernel import Change, Horizon, Rejected
from lingshu.kernel.ledger import canonical
from lingshu.plugins.network import Network
from lingshu.persona import Persona


class DailyTests(TestCase):
    def setUp(self):
        """功能名：隔开助手和桌面。适用条件：独立临时实例。
        子功能：使用两个独立连接和合成工作。不适用条件：不连接个人资料库。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Persona(open_instance(self.root, create=True))
        self.desk = Persona(open_instance(self.root))
        self.who = self.api.agent("identity", {"task": "装裱"})["conversation"]
        self.note = dict(conversation=self.who, title="集合点", content="古籍室北门", request_id="first")

    def test_chat_check_is_private_and_read_only(self):
        """功能名：核对给定会话当前绑定的工作。适用条件：同一服务承载多个临时聊天。
        子功能：只凭原会话查标记和工作，纠正后读新归属，暂停不查，停用拒绝，空参不猜最后会话。
        不适用条件：不能回传会话值、待批内容或其他工作，也不能把标记用作凭据。
        """
        other = self.api.agent("identity", {"task": "试印"})
        self.assertTrue(other["new_conversation"])
        self.assertIn("沿用", other["hint"])
        self.assertNotIn("装裱", str(other))
        one = {"conversation": self.who}
        two = {"conversation": other["conversation"]}
        linked = self.api.agent("identity", one)
        self.assertFalse(linked["new_conversation"])
        base = self.api.agent("memory_status", {})
        self.assertEqual(set(base), {"mode", "persona", "paused"})
        self.api.agent("remember", self.note)
        before = self.desk.dashboard()
        head = self.desk.store.read().head
        with catalog(self.desk.store) as db:
            audit = db.execute("SELECT * FROM decisions").fetchall()
        for args, intent in ((one, linked), (two, other), (one, linked)):
            result = self.api.agent("memory_status", args)
            self.assertEqual(result, dict(base, task=intent["task"], chat_code=intent["chat_code"]))
        for value in ("", None, linked["chat_code"], "0"*64):
            with self.assertRaisesRegex(Rejected, "conversation"):
                self.api.agent("memory_status", {"conversation": value})
        for value in (None, self.who):
            with self.assertRaisesRegex(Rejected, "conversation"):
                self.api.agent("identity", {"task": "试印", "conversation": value})
        self.assertEqual(before["conversations"], self.desk.dashboard()["conversations"])
        self.assertEqual(before["pending"], self.desk.dashboard()["pending"])
        self.assertEqual(head, self.desk.store.read().head)
        with catalog(self.desk.store) as db:
            self.assertEqual(audit, db.execute("SELECT * FROM decisions").fetchall())
        match, = (c for c in before["conversations"] if c["chat_code"] == linked["chat_code"])
        self.desk.local("correct", dict(sid=match["sid"], expected=match["job"], task="配色"))
        self.assertEqual(self.api.agent("memory_status", one), dict(base, task="配色", chat_code=linked["chat_code"]))
        _, parts, version = self.desk.settings()
        revision = self.desk.configure(True, parts, version)
        self.assertEqual(self.api.agent("memory_status", one), dict(base, paused=True))
        self.desk.configure(False, parts, revision)
        moved, = (c for c in self.desk.dashboard()["conversations"] if c["chat_code"] == linked["chat_code"])
        self.desk.local("revoke", {"sid": moved["sid"], "expected": moved["job"]})
        with self.assertRaisesRegex(Rejected, "conversation"):
            self.api.agent("memory_status", one)
        self.assertEqual(self.api.agent("memory_status", two)["task"], "试印")

    def test_pending_context_tracks_the_original_and_sources(self):
        """功能名：待批申请不变时仍核对原文和依据。适用条件：同一实例两个独立连接。
        子功能：先查未变的版本，再从另一连接撤回原件，保留草稿，刷新展示并阻止过期批准。
        不适用条件：不向助手下发待批正文。
        """
        rid = self.api.agent("remember", self.note)["id"]
        self.desk.batch(self.desk.dashboard()["pending"], True)
        for action, extra in [("update_memory", {"target": rid}), ("reflect", {"basis": [rid], "condition": "修复时"})]:
            self.api.agent(action, dict(conversation=self.who, title="变更", content="补充", **extra))
        before = self.desk.pending("")
        version = before["version"]
        self.assertEqual(before["pending"][0]["before"]["content"], self.note["content"])
        self.assertEqual(before["pending"][1]["sources"][0]["id"], rid)
        self.assertEqual(self.desk.pending(version), dict(version=version, count=2))
        self.desk.switch("full", 0)
        self.api.agent("forget", dict(conversation=self.who, target=rid))
        self.desk.switch("ask", 1)
        after = self.desk.pending(version)
        self.assertNotEqual(after["version"], version)
        self.assertEqual(after["count"], 2)
        self.assertEqual([(r["id"], r["stamp"]) for r in before["pending"]],
                         [(r["id"], r["stamp"]) for r in after["pending"]])
        self.assertIsNone(after["pending"][0]["before"])
        self.assertEqual(after["pending"][1]["sources"], [])
        self.assertTrue(all(r["unavailable"] for r in after["pending"]))
        self.assertEqual(after, self.desk.pending(""))
        self.assertEqual([r["status"] for r in self.desk.batch(before["pending"], True)], ["blocked"]*2)
        self.assertEqual([r["status"] for r in self.desk.batch(after["pending"], False)], ["rejected"]*2)

    def test_receipt_is_exact_and_private(self):
        """功能名：无须重提就能核对自己的一笔申请。适用条件：同一工作有多个聊天。
        子功能：验证无参兼容、两种编号、跨会话遮蔽、暂停、换工作、撤销和只读性。
        不适用条件：不列队列，不交付草稿或批准能力。
        """
        peer = self.api.agent("identity", dict(task="装裱", resume=True))["conversation"]
        request = self.api.agent("remember", self.note)
        rid = request["id"]
        query = dict(conversation=self.who, receipt=rid)
        retry = dict(conversation=self.who, request_id="first")
        base = self.desk.agent("memory_status", {})
        self.assertEqual(set(base), {"mode", "persona", "paused"})
        pending = dict(status="pending", id=rid, action="remember", can_cancel=True)
        before = self.desk.store.read().head
        with catalog(self.desk.store) as db:
            audit = db.execute("SELECT * FROM decisions").fetchall()
        for args in (query, retry):
            self.assertEqual(self.api.agent("memory_status", args), dict(base, receipt=pending))
            for wrong in (dict(args, conversation=peer), dict(conversation=self.who, receipt="absent"),
                          dict(conversation=self.who, request_id="absent")):
                self.assertEqual(self.api.agent("memory_status", wrong), dict(base, receipt={"status": "unknown"}))
        for wrong in (dict(receipt=rid), dict(conversation=self.who, receipt=None), dict(retry, receipt=rid), dict(query, accept=True),
                      dict(query, receipt=[]), dict(query, receipt=""), dict(retry, request_id=None)):
            with self.assertRaisesRegex(Rejected, "arguments"):
                self.api.agent("memory_status", wrong)
        self.assertEqual(before, self.desk.store.read().head)
        with catalog(self.desk.store) as db:
            self.assertEqual(audit, db.execute("SELECT * FROM decisions").fetchall())
        self.assertEqual(self.desk.pending()["count"], 1)
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(True, enabled, version)
        self.assertEqual(self.api.agent("memory_status", query),
                         dict(base, paused=True, receipt={"status": "paused"}))
        self.desk.configure(False, enabled, version)
        self.api.agent("forget", dict(conversation=self.who, target=rid, pending_only=True))
        self.assertEqual(self.desk.agent("memory_status", retry)["receipt"],
                         dict(pending, status="cancelled", can_cancel=False))
        mine, = (item for item in self.desk.dashboard()["conversations"] if item["reason"] == "new")
        self.desk.local("correct", dict(sid=mine["sid"], expected=mine["job"], task="装订"))
        for args in (query, retry):
            self.assertEqual(self.api.agent("memory_status", args)["receipt"], {"status": "unknown"})
        self.assertEqual(self.desk.pending()["count"], 0)
        self.assertEqual(before, self.desk.store.read().head)

    def test_receipt_waits_for_publication_and_never_decides(self):
        """功能名：中断时单笔查询保持只读。适用条件：临时实例正在提交，尚未取得最终回执。
        子功能：只报处理中，未写入的请求由常规重开恢复，拒绝和普通撤回仍按人工决定。
        不适用条件：不通过查状态触发恢复，不凭请求号猜测原件当前有效性。
        """
        with patch.object(self.api, "_publish", side_effect=RuntimeError("interrupted")):
            self.desk.switch("full", 0)
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.api.agent("remember", self.note)
        args = dict(conversation=self.who, request_id="first")
        for _ in range(2):
            working = self.api.agent("memory_status", args)["receipt"]
            self.assertEqual(working["status"], "publishing")
            self.assertFalse(working["can_cancel"])
        reopened = Persona(open_instance(self.root))
        after = reopened.agent("memory_status", args)["receipt"]
        self.assertEqual(after, dict(working, status="pending", can_cancel=True))
        pending, = self.desk.pending("")["pending"]
        self.desk.decide(pending["id"], pending["stamp"], False)
        self.assertEqual(reopened.agent("memory_status", args)["receipt"]["status"], "rejected")
        saved = self.api.agent("remember", dict(self.note, request_id="another"))
        self.desk.switch("ask", 1)
        withdraw = self.api.agent("forget", dict(conversation=self.who, target=saved["id"]))
        pending, = self.desk.pending("")["pending"]
        self.desk.decide(pending["id"], pending["stamp"], True)
        result = self.api.agent("memory_status", dict(conversation=self.who, receipt=withdraw["id"]))["receipt"]
        self.assertEqual(result, dict(action="forget", status="saved", can_cancel=False, id=withdraw["id"]))
        self.assertEqual(self.api.agent("recall", dict(conversation=self.who, query=self.note["title"]))["items"], [])

    def test_receipt_after_approval_without_replay(self):
        """功能名：直接用申请编号查人手确认的结果。适用条件：提交时没有请求号。
        子功能：同名卡片只回对应卡号，编辑不披露，拒绝和普通联系人无卡号，停用后拒绝查询。
        不适用条件：回执不表示原件可用，不提供人物页、全库查询或人员身份。
        """
        data = dict(conversation=self.who, part="person", name="林乔")
        card_ids = set()
        for caption in ("修复", "摄影", "暂缓"):
            rid = self.api.agent("remember", dict(data, caption=caption))["id"]
            query = dict(conversation=self.who, receipt=rid)
            row, = self.desk.dashboard()["pending"]
            ok = caption != "暂缓"
            answer = self.desk.decide(rid, row["stamp"], ok, dict(caption="人工订正") if ok else None)
            receipt = Persona(open_instance(self.root)).agent("memory_status", query)["receipt"]
            if ok:
                self.assertEqual(receipt, dict(id=rid, status="saved", action="remember", can_cancel=False,
                                               person_id=answer["person_id"]))
                card_ids.add(receipt["person_id"])
                saved = query
            else:
                self.assertEqual(receipt, dict(id=rid, status="rejected", action="remember", can_cancel=False))
        self.assertEqual(len(self.people()), 2)
        self.assertEqual(set(self.people()), card_ids)
        self.desk.switch("full", 0)
        contact = self.api.agent("remember", dict(self.note, part="contacts"))
        exact = self.api.agent("memory_status", dict(conversation=self.who, receipt=contact["id"]))["receipt"]
        self.assertEqual(exact, dict(id=contact["id"], status="saved", action="remember", can_cancel=False))
        _, _, rev = self.desk.settings()
        self.desk.configure(False, ("diary",), rev)
        self.assertNotIn("person_id", self.api.agent("memory_status", saved)["receipt"])
        mine, = self.desk.dashboard()["conversations"]
        self.desk.local("revoke", dict(sid=mine["sid"], expected=mine["job"]))
        with self.assertRaisesRegex(Rejected, "conversation"):
            self.api.agent("memory_status", saved)

    def test_cancel_and_resubmit(self):
        """功能名：取消放错位置的申请，批准正确的一条。适用条件：默认人类批准。
        子功能：重开、重复、回执冲突、旧按钮和审计逐项复核。不适用条件：不允许取消成为审批。
        """
        start = self.api.store.read().head
        old = dict(self.note, area="common")
        a = self.api.agent("remember", old)
        first, = self.desk.pending("")["pending"]
        cancel = dict(conversation=self.who, target=a["id"], pending_only=True, request_id="cancel")
        response = self.api.agent("forget", cancel)
        self.assertEqual(response, dict(status="cancelled", id=a["id"]))
        self.assertEqual(self.desk.decide(first["id"], first["stamp"], True), response)
        fresh = Persona(open_instance(self.root))
        self.assertEqual(fresh.agent("remember", old), response)
        self.assertEqual(fresh.agent("forget", cancel), response)
        self.assertEqual(fresh.agent("forget", dict(cancel, request_id="again")), response)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            fresh.agent("remember", dict(self.note, request_id="cancel"))
        self.assertEqual(fresh.pending("")["pending"], [])
        self.assertEqual(fresh.store.read().head, start)
        self.assertEqual(fresh.agent("recall", dict(conversation=self.who, query="集合点"))["status"], "unknown")
        with catalog(fresh.store) as db:
            self.assertEqual(db.execute("SELECT state,actor,draft FROM requests").fetchall(),
                             [("cancelled", "requester", None)])
            self.assertEqual(db.execute("SELECT ref FROM decisions WHERE action='cancel_request'").fetchall(),
                             [(a["id"],)])
        b = fresh.agent("remember", dict(self.note, area="work", request_id="correct"))
        item, = self.desk.pending("")["pending"]
        self.assertEqual((item["id"], item["area"]), (b["id"], "work"))
        self.assertEqual(self.desk.decide(item["id"], item["stamp"], True)["status"], "saved")
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [b["id"]])

    def test_cancel_belongs_to_one_session_and_job(self):
        """功能名：核对待批取消的归属。适用条件：同工作新聊天、换工作或停用。
        子功能：未知编号和他人申请同样拒绝，暂停及无效凭据不能改变队列。不适用条件：不枚举他人申请。
        """
        row, = self.desk.dashboard()["conversations"]
        rid = self.api.agent("remember", self.note)["id"]
        cancel = dict(conversation=self.who, target=rid, pending_only=True)
        peer = self.api.agent("identity", dict(task="装裱", resume=True))["conversation"]
        for data, reason in ((dict(cancel, conversation=peer), "not_pending"), (dict(cancel, target="absent"), "not_pending"),
                             (dict(cancel, pending_only=1), "arguments"), (dict(cancel, pending_only="true"), "arguments"),
                             (dict(cancel, accept=True), "arguments")):
            with self.assertRaisesRegex(Rejected, reason):
                self.api.agent("forget", data)
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(True, enabled, version)
        with self.assertRaisesRegex(Rejected, "paused"):
            self.api.agent("forget", cancel)
        self.desk.configure(False, enabled, version)
        self.desk.local("correct", dict(sid=row["sid"], expected=row["job"], task="古籍编目"))
        with self.assertRaisesRegex(Rejected, "not_pending"):
            self.api.agent("forget", cancel)
        current = next(c for c in self.desk.dashboard()["conversations"] if c["sid"] == row["sid"])
        self.desk.local("revoke", dict(sid=row["sid"], expected=current["job"]))
        with self.assertRaisesRegex(Rejected, "conversation"):
            self.api.agent("forget", cancel)
        self.assertEqual(self.desk.pending(), {"count": 1})

    def test_decision_wins_and_cancel_never_withdraws(self):
        """功能名：人工先裁决与中途改权限。适用条件：批准、拒绝或待批修改。
        子功能：取消只针对申请，原件的撤回依旧需要按当前权限处理。不适用条件：不能在完全访问下误删已批准记忆。
        """
        for approval in (False, True):
            a = self.api.agent("remember", dict(self.note, request_id=f"submit-{approval}"))
            row, = self.desk.dashboard()["pending"]
            self.desk.decide(a["id"], row["stamp"], approval)
            with self.assertRaisesRegex(Rejected, "not_pending"):
                self.api.agent("forget", dict(conversation=self.who, target=a["id"], pending_only=True))
        ordinary = dict(conversation=self.who, target=a["id"])
        for tool, args in (("update_memory", dict(ordinary, title="改期", content="周日")),
                           ("reflect", dict(conversation=self.who, basis=[a["id"]], title="经验", content="集合", condition="值班")),
                           ("forget", ordinary)):
            change = self.api.agent(tool, args)
            self.assertEqual(change["status"], "pending")
            self.assertEqual(self.api.agent("forget", dict(ordinary, target=change["id"], pending_only=True))["status"],
                             "cancelled")
        self.desk.switch("full", 0)
        with self.assertRaisesRegex(Rejected, "not_pending"):
            self.api.agent("forget", dict(ordinary, pending_only=True))
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [a["id"]])
        self.assertEqual(self.desk.pending(), {"count": 0})
        self.assertEqual(self.api.agent("forget", ordinary)["status"], "saved")
        self.assertEqual(self.desk.dashboard()["records"], [])

    def people(self):
        """功能名：核对真实人物目录。适用条件：已打开本机工作台实例。
        子功能：解码人物页和普通记忆各自的实际索引。不适用条件：不从回执推断建卡成功。
        """
        now = datetime.now(UTC)
        return Network(Persona(open_instance(self.root)).engine.snapshot(Horizon(now, now))).people

    def test_person_distinct_from_contacts(self):
        """功能名：新建、修改后批准与重放同名卡。适用条件：默认审批，切换完全访问后提交第二张。
        子功能：校验原卡号、工作来源、姓名、备注、别名与普通联系人互不替代。不适用条件：不赋予模型人物页读取权限。
        """
        params = dict(conversation=self.who, part="person", name="沈青", caption="古籍修复师",
                      aliases=["青师傅"], request_id="person1")
        first = self.api.agent("remember", params)
        self.assertEqual((first["status"], first["part"]), ("pending", "person"))
        self.assertNotIn("person_id", first)
        self.assertEqual(self.people(), {})
        pending, = self.desk.dashboard()["pending"]
        self.assertEqual(pending["data"], dict(part="person", name="沈青", caption="古籍修复师", aliases=["青师傅"]))
        for edits in (dict(previous="other"), dict(part="contacts"), dict(content="替换"),
                      dict(aliases=["沈青"]), dict(caption=self.who)):
            with self.assertRaises(Rejected):
                self.desk.decide(first["id"], pending["stamp"], True, edits)
        self.assertFalse(self.people())
        self.desk.decide(first["id"], pending["stamp"], True, dict(caption="纸张修复", aliases=["小沈", "青师傅"]))
        saved = Persona(open_instance(self.root)).agent("remember", params)
        self.assertEqual((saved["status"], saved["id"]), ("saved", first["id"]))
        card = self.people()[saved["person_id"]]
        self.assertEqual((card["name"], card["caption"], card["aliases"]), ("沈青", "纸张修复", ("小沈", "青师傅")))
        assigned = routes(self.api.store, self.api.store.read())[saved["person_id"]]
        self.assertEqual((assigned.name, assigned.actor), ("装裱", "edited"))
        self.assertEqual(self.desk.dashboard()["records"], [])
        self.assertEqual(self.api.agent("recall", dict(conversation=self.who, query="沈青", cross=True))["items"], [])
        self.desk.switch("full", 0)
        other = dict(params, caption="装帧", request_id="person2")
        second = self.api.agent("remember", other)
        self.assertEqual(second, self.api.agent("remember", other))
        self.assertNotEqual(second["person_id"], saved["person_id"])
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(False, ("diary",), version)
        self.assertEqual(self.api.agent("remember", other), dict(id=second["id"], status="saved", part="person"))
        self.desk.configure(False, enabled, version)
        self.assertEqual(self.api.agent("remember", other), second)
        self.assertEqual(set(self.people()), {saved["person_id"], second["person_id"]})
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.api.agent("forget", dict(conversation=self.who, target=second["person_id"]))
        contact = self.api.agent("remember", dict(self.note, part="contacts", title="沈青"))
        self.assertEqual(contact["part"], "contacts")
        self.assertNotIn("person_id", contact)
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [contact["id"]])
        self.assertEqual(len(self.people()), 2)

    def test_person_fields_and_permissions(self):
        """功能名：核对人物卡申请限制。适用条件：字段错、会话无效、部件停用、中断和拒绝。
        子功能：验证错误不会降级成联系人记录，审批时重验权限，取消后没有人物卡。不适用条件：不支持关系或改卡。
        """
        base = dict(conversation=self.who, part="person", name="江澄")
        for patch in (dict(name=""), dict(name="张"*49), dict(aliases=["江澄"]), dict(caption=self.who),
                      dict(aliases=["ab", "AB"]), dict(aliases=[str(i) for i in range(13)]), dict(aliases=["张"*49]),
                      dict(aliases="其他"), dict(caption="修"*65), dict(previous="old"), dict(source_date="2018-04-01"),
                      dict(title="联系人", content="新建"), dict(area="common"), dict(part="contacts"),
                      dict(conversation="a"*64), dict(approve=True)):
            with self.subTest(fields=list(patch)), self.assertRaises(Rejected):
                self.api.agent("remember", dict(base, **patch))
        self.assertEqual(self.desk.pending(), dict(count=0))
        item = self.api.agent("remember", base)
        row, = self.desk.pending("")["pending"]
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(False, ("diary",), version)
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.api.agent("remember", base)
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.desk.decide(item["id"], row["stamp"], True)
        self.desk.configure(False, enabled, version)
        self.desk.decide(item["id"], row["stamp"], False)
        pending = self.api.agent("remember", base)
        self.api.agent("forget", dict(conversation=self.who, target=pending["id"], pending_only=True))
        self.assertEqual(self.desk.pending(), dict(count=0))
        self.assertEqual(self.people(), {})
        self.assertEqual(self.desk.dashboard()["records"], [])

    def test_cli_scope_guidance(self):
        """功能名：定位旧命令行的非法标识。适用条件：临时目录、UTF-8 标准错误输出。
        子功能：检验错误码、字段、中文示例、合法标识和已有目录的范围冲突。不适用条件：不自动修改原标识。
        """
        workspace = self.root / "old"
        # 单独核对 CLI 错误回执。宽权限目录的独立提醒由 test_posix_permissions_are_advisory 覆盖。
        workspace.mkdir(mode=0o700)
        for field, bad in (("project", "读书会测评"), ("project", "-wrong"), ("owner", "中文用户"),
                           ("owner", "a" * 97)):
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "lingshu", "init", "--workspace",
                                     str(workspace), f"--{field}={bad}"], capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, 2)
            report = json.loads(result.stderr)
            self.assertEqual((report["error"], report["field"]), ("scope", field))
            self.assertIn("--" + field, report["hint"])
            self.assertIn("96", report["hint"])
            self.assertNotIn(bad, result.stderr)
            self.assertFalse(list(workspace.iterdir()))
        for cmd, project, rc in (("init", "reading_club", 0), ("status", "reading_club", 0), ("status", "different", 2)):
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "lingshu", cmd, "--workspace",
                                     str(workspace), "--project", project], capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, rc)
            if rc:
                self.assertEqual(json.loads(result.stderr), {"error": "scope"})

    def test_paused_and_matching_descriptions(self):
        """功能名：显示实时暂停和原文字样。适用条件：另一个本机端修改开关。
        子功能：保留权限、恢复后可读，大小写和局部相关分别提示，严格遵守原有字节限额。不适用条件：不评估排名或回答。
        """
        status = self.api.agent("memory_status", {})
        self.assertIs(status["paused"], False)
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(True, enabled, version)
        self.assertEqual(self.api.agent("memory_status", {}), dict(status, paused=True))
        with self.assertRaisesRegex(Rejected, "paused"):
            self.desk.switch("full", 0)
        self.assertEqual(self.api.agent("memory_status", {}), dict(status, paused=True))
        with self.assertRaisesRegex(Rejected, "paused"):
            self.api.agent("remember", self.note)
        self.desk.configure(False, enabled, version)
        self.desk.switch("full", 0)
        self.assertEqual(self.api.agent("memory_status", {}), dict(status, mode="full"))
        self.api.agent("remember", dict(self.note, title="Book 约定", content="古籍修复"))
        for query, kind in (("book", "literal"), ("古籍修复", "literal"), ("古籍修复周一", "related")):
            data = dict(conversation=self.who, query=query)
            packet = self.api.agent("recall", data)
            item, = packet["items"]
            self.assertEqual(item["match"], kind)
            self.assertEqual("仅供参考" in packet["reading_policy"], kind == "related")
            exact = len(canonical(packet).encode("utf8"))
            self.assertEqual(self.api.agent("recall", dict(data, budget=exact)), packet)
            small = self.api.agent("recall", dict(data, budget=exact-1))
            self.assertLess(len(canonical(small).encode("utf8")), exact)
            self.assertTrue(small["truncated"])


class ReturnTests(TestCase):
    def setUp(self):
        """功能名：准备个人与受限升级前的样本。适用条件：复用原来的独立合成账本夹具。
        子功能：测试结束按夹具清理资料。不适用条件：不读取日常目录。
        """
        self.case = test_v4_transition.TransitionTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.old, self.dest = self.case.origin, self.case.dest

    def test_preview_destinations_and_stale_pending(self):
        """功能名：核对回退去向及过期确认。适用条件：先写普通原件，后写共同、工作和待批。
        子功能：批次和每项对齐，待批单独变化也要重看，取消申请与正文不进入清单。不适用条件：不改原件。
        """
        store = self.case.create(self.old)
        owner = Persona(store)
        original = transition._fingerprint(self.old)
        before = transition._fingerprint(self.dest / "instance")
        self.assertEqual(transition.rollback_preview(self.old, self.dest)["items"], [])
        self.assertEqual(before, transition._fingerprint(self.dest / "instance"))
        now, note = self.case.t.now, self.case.t.note
        store.write((Change("add", note=replace(note, id="local1", title="首条")),
                     Change("add", note=replace(note, id="local2", title="次条"))),
                    expected=store.read().head, token="local", known=now)
        who = owner.agent("identity", {"task": "装裱"})["conversation"]
        for area in ("common", "work"):
            owner.agent("remember", dict(conversation=who, title=area + "约定", content="正文不应出现在清单", area=area))
        self.assertTrue(all(r["status"] == "saved" for r in owner.batch(owner.dashboard()["pending"], True)))
        first = transition.rollback_preview(self.old, self.dest)
        self.assertEqual((first["replayed"], first["preserved"], first["pending"]), (1, 2, 0))
        self.assertEqual([r["title"] for r in first["items"]], ["首条", "次条", "common约定", "work约定"])
        self.assertEqual([r["batch"] for r in first["items"]], [1, 1, 2, 3])
        self.assertEqual([r["destination"] for r in first["items"]], ["replayed"]*2 + ["preserved"]*2)
        self.assertNotIn("正文不应出现在清单", str(first))
        self.assertNotIn(who, str(first))
        pending = owner.agent("remember", dict(conversation=who, part="person", name="沈青"))
        self.assertEqual(first["head"], store.read().head)
        with self.assertRaisesRegex(Rejected, "preview_changed"):
            transition.rollback(self.old, self.dest, expected=first["stamp"])
        self.assertFalse((self.dest / "instance/v4-frozen.json").exists())
        self.assertFalse((self.dest / "return").exists())
        second = transition.rollback_preview(self.old, self.dest)
        self.assertIn("人物卡 · 沈青", _return_details(second))
        self.assertEqual((second["pending"], second["items"][-1]["destination"]), (1, "pending"))
        owner.agent("forget", dict(conversation=who, target=pending["id"], pending_only=True))
        with self.assertRaisesRegex(Rejected, "preview_changed"):
            transition.rollback(self.old, self.dest, expected=second["stamp"])
        current = transition.rollback_preview(self.old, self.dest)
        self.assertNotIn("沈青", str(current))
        recovered = transition.rollback(self.old, self.dest, expected=current["stamp"])
        self.assertEqual(recovered, {key: current[key] for key in recovered})
        self.assertNotIn("约定", str(recovered))
        self.assertEqual(transition._fingerprint(self.old), original)
        self.assertEqual(transition._fingerprint(self.dest / "return/complete"), current["snapshot"])
        self.assertEqual(len(local_store(self.dest / "return/previous").read().commits), 2)
        self.assertEqual(len(open_instance(self.dest / "return/complete").read().commits), 4)

    def test_preview_frozen_retry_and_title(self):
        """功能名：核对撤回、同名人物和中断后续做。适用条件：先由助手申请，批准后回退。
        子功能：清单列目标题名，普通提交不能越过不兼容批次，冻结后可以重新预演。不适用条件：不替用户批准日常记忆。
        """
        store = self.case.create(self.old)
        owner = Persona(store)
        owner.switch("full", 0)
        who = owner.agent("identity", dict(task="读书会"))["conversation"]
        owner.agent("remember", dict(conversation=who, part="person", name="沈青"))
        owner.agent("remember", dict(conversation=who, part="person", name="沈青"))
        owner.agent("forget", dict(conversation=who, target="one"))
        store.write((Change("add", note=replace(self.case.t.note, id="later", title="后续本机记录")),),
                    expected=store.read().head, token="later", known=datetime.now(UTC))
        owner.switch("ask", 1)
        owner.agent("forget", dict(conversation=who, target="later"))
        view = transition.rollback_preview(self.old, self.dest)
        self.assertEqual((view["replayed"], view["preserved"], view["pending"]), (0, 4, 1))
        labels = _return_details(view)
        self.assertEqual(labels.count("人物卡 · 沈青"), 2)
        self.assertIn("撤回《旧约定》", labels)
        self.assertIn("撤回《后续本机记录》", labels)
        self.assertIn("尚未生效", labels)
        self.assertIn("不会改变旧版", labels)
        with patch.object(transition, "_publish", side_effect=OSError), self.assertRaises(OSError):
            transition.rollback(self.old, self.dest, expected=view["stamp"])
        retry = transition.rollback_preview(self.old, self.dest)
        self.assertTrue(retry["frozen"])
        self.assertEqual(retry["items"], view["items"])
        self.assertNotEqual(retry["stamp"], view["stamp"])
        transition.rollback(self.old, self.dest, expected=retry["stamp"])
        self.assertEqual(len(local_store(self.dest / "return/previous").read().commits), 1)

    def test_preview_never_includes_restricted_history(self):
        """功能名：核对高级回退的目录和旧权限。适用条件：合成的双主体受限账户。
        子功能：不列出任何旧受限历史，拒绝冒用旧预览标记。不适用条件：不替原持有人授予权限。
        """
        shared, _ = self.case.shared()
        old = shared.t.home
        self.case.create(old, "lin")
        view = transition.rollback_preview(old, self.dest)
        self.assertEqual(view["items"], [])
        self.assertNotIn("另一份", str(view))
        self.assertNotIn(shared.t.note.body, str(view))
        with self.assertRaisesRegex(Rejected, "preview_changed"):
            transition.rollback(old, self.dest, expected="stale")
        transition.rollback(old, self.dest, expected=view["stamp"])
        self.assertEqual(transition._fingerprint(old), transition._fingerprint(self.dest / "return/previous"))
