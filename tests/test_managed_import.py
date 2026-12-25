"""受管旧件迁入验收。只在独立临时目录生成输入。"""

import io
import sqlite3
from contextlib import closing, redirect_stdout
from hashlib import sha256

from test_frozen_plan import Copy, markdown
from test_managed_records import table

from lingshu.adapters import issued_access, managed_batches, record_store
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import canonical
from lingshu.kernel.model import Rejected
from lingshu.managed_import import main, prepare
from lingshu.plugins.legacy_authority import record_id


class Trial(Copy):
    def setUp(self):
        """功能名：隔离受管试迁。适用条件：合成旧件。
        子功能：签发账户，允许项目或单会话迁入。不适用条件：真实资料。
        """
        super().setUp()
        self.home = self.lab / "home"
        self.home.mkdir(mode=0o700)
        config = table()
        config["rights"]["session:a"]["import"] = ["a"]
        self.policy = issued_access.issue(self.home, config, expected=None)
        record_store.initialize(self.home, expected=self.policy.stamp)
        self.account = Records(self.home, "home", "owner", "a")
        self.judge = Records(self.home, "home", "judge", "d")
        self.peer = Records(self.home, "home", "peer", "b")
        self.foreign = Records(self.home, "home", "owner", "e")
        self.approval = self.lab / "consent"
        self.old = dict(
            tenant="domain",
            actor="agent",
            owner="user",
            session="previous",
            workspace="site",
        )
        self.items = []
        self.originals = {}

    def node(self, ref, *, layer="knowledge", choose=True, body=None, **changes):
        """功能名：合成未核声明。适用条件：已有明确出处。
        子功能：插入未知字段、旧认证、条件、引用、反证和多种换行。不适用条件：外部来源验真。
        """
        fm = dict(
            self.old,
            id=ref,
            layer=layer,
            sensitivity="internal",
            protected=False,
            condition_space={"time_window": [100, 10000]},
            non_applicable_conditions=["节假日"],
            aliases=["绿色"],
            title="松林" + ref,
            negative_evidence=2,
            custom={"v": 4},
            verification_state="verified",
            created_at=123,
            doc_ref="other",
            role="user",
        )
        fm.update(changes)
        raw = markdown(**fm).replace(b"\n", b"\r\n") + ("展览 " + ref + "\n\n").encode()
        if body is not None:
            raw = raw.replace(b"private-body-marker", body.encode())
        self.put(layer + "/" + ref + ".md", raw)
        if choose:
            self.items.append(
                dict(id=ref, sha256=sha256(raw).hexdigest(), old=self.old)
            )
            self.originals[record_id("domain", ref)] = raw

    def plan(self, *, private=False, batch_size=7, **options):
        """功能名：独立固定持有人决定。适用条件：旧目标已经列齐。
        子功能：按当前会话或项目锁定所有原件和清单。不适用条件：凭命令行扩大范围。
        """
        self.seal()
        body = dict(
            format="managed-consent/1",
            manifest=self.inputs[-1],
            scope="session:a" if private else "project:P",
            owner_ref="review-1",
            readers=["a"] if private else list("abcd"),
            account="home",
            subject="owner",
            session="a",
            stamp=self.policy.stamp,
            items=self.items,
        )
        body.update(options)
        raw = canonical(body).encode()
        self.approval.write_bytes(raw)
        self.args = (*self.inputs, self.account, self.approval, sha256(raw).hexdigest())
        return prepare(*self.args, batch_size=batch_size)


class Import(Trial):
    def test_multi(self):
        """功能名：演练分批续跑。适用条件：缺少历史、未知字段和旧验证标签并存。
        子功能：校验整批可见、断点、来源、分权和回退。不适用条件：断电或生产上线。
        """
        for i in range(32):
            self.node(
                "ref-" + str(i),
                layer=("contextual", "structural", "knowledge")[i % 3],
                depends_on=["ref-0"] if i else [],
            )
        self.put("_audit.jsonl", b'{"op":"add","id":"ref-0","t":70}\n')
        plan, info = self.plan()
        self.assertEqual(info["status"], "PLANNED", info)
        self.assertEqual(plan.execute("apply", stop_after=2)["written"], 14)
        self.assertEqual(self.peer.search()["hits"], [])
        rid = record_id("domain", "ref-0")
        with self.assertRaises(Rejected):
            self.account.get(rid)
        with self.assertRaises(Rejected):
            plan.execute("verify")
        again, _ = prepare(*self.args, batch_size=7)
        self.assertEqual(plan.ticket, again.ticket)
        done = again.execute("resume")
        self.assertEqual(done["written"], 18)
        self.assertEqual(again.execute("verify")["batches"], done["batches"])
        self.assertEqual(again.execute("apply")["written"], 0)
        self.assertFalse(self.foreign.search()["hits"])
        with self.assertRaises(Rejected):
            self.foreign.original(rid)
        hits = self.peer.search("展览", limit=100)["hits"]
        self.assertEqual(len(hits), 32)
        self.assertEqual(self.judge.search(verification="verified")["hits"], [])
        for item in hits:
            self.assertEqual(
                (item["verification"], item["origin"], item["use"]),
                ("unverified", "legacy", "reference_only"),
            )
            self.assertIn("unknown_fields", item["issues"])
            source = self.peer.original(item["id"])
            self.assertEqual(source["raw"], self.originals[item["id"]])
            self.assertTrue(
                self.originals[item["id"]].endswith(item["content"].encode())
            )
            self.assertEqual(source["legacy"]["manifest"], self.inputs[-1])
        self.assertEqual(self.peer.original(rid)["legacy"]["events"][0]["line"], 1)
        self.assertFalse(
            managed_batches.rollback(self.account, plan.ticket)["duplicate"]
        )
        self.assertTrue(
            managed_batches.rollback(self.account, plan.ticket)["duplicate"]
        )
        self.assertFalse(self.peer.search()["hits"])
        with self.assertRaises(Rejected):
            self.peer.original(rid)
        with self.assertRaises(Rejected):
            plan.execute("resume")

    def test_revision(self):
        """功能名：分别核准原文和修订。适用条件：迁入以后。
        子功能：人审核准只影响所读版本，撤回切断旧原件，拒绝丢失新改动的回退。
        不适用条件：自动批准历史。
        """
        self.node("x")
        plan, _ = self.plan()
        plan.execute("apply")
        item = self.peer.search()["hits"][0]
        target = dict(scope=item["scope"], id=item["id"])
        out = self.judge.submit(
            "verify",
            token="v",
            expected=item["version"],
            basis="复核日历",
            evidence="notice",
            **target,
        )
        self.assertEqual(self.peer.get(item["id"])["verification"], "verified")
        self.assertEqual(self.peer.original(item["id"])["verification"], "unverified")
        self.account.submit("withdraw", token="w", expected=out["version"], **target)
        with self.assertRaises(Rejected):
            self.account.original(item["id"])
        self.assertEqual(plan.execute("verify")["later_writes"], 1)
        with self.assertRaisesRegex(Rejected, "later_writes"):
            managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.peer.search()["hits"])

    def test_blocked(self):
        """功能名：逐类拒绝。适用条件：不同层、审计撤回和归属冲突同批。
        子功能：保护、撤回后恢复、依赖、同号和误归属均不能靠审批单跳过。不适用条件：人工改写目录。
        """
        self.node("approved")
        self.node("withdrawn")
        self.node("indirect", depends_on=["withdrawn"])
        self.node("private", sensitivity="private")
        self.node("secret", sensitivity="secret")
        self.node("protected", protected=True)
        self.node("untrusted", untrusted=True)
        self.node("privilege", access_control="custom")
        self.node("old", lifecycle_state="archived")
        self.node("dup")
        self.node("dup", layer="contextual", choose=False)
        self.node("trash")
        self.node("trash", layer="trash", choose=False)
        self.node("closed", layer="self")
        self.node("wrong", owner="someone-else")
        self.node("wrong-audit")
        self.put(
            "_audit.jsonl",
            b'{"op":"forget","id":"withdrawn","t":120}\n{"op":"restore","id":"withdrawn","t":130}\n{"op":"add","id":"wrong-audit","actor":"other","t":140}\n',
        )
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(
            report["holds"],
            dict(
                history_hold=1,
                dependent_hold=1,
                sensitivity=2,
                protection=1,
                untrusted=1,
                access_unknown=1,
                inactive=1,
                duplicate=1,
                retained=1,
                not_current=1,
                identity_conflict=1,
                audit_identity=1,
            ),
        )
        self.assertNotIn("private-body-marker", canonical(report))
        self.assertEqual(self.account.search()["hits"], [])

    def test_unknown_owner(self):
        """功能名：保留缺失身份。适用条件：独立确认归属。
        子功能：缺确认不写，共享范围拒绝，限定在已批准会话且不改写旧归属。
        不适用条件：根据旧占位符扩大可见性。
        """
        self.node("private-copy", session="unattributed", owner=None)
        self.assertEqual(self.plan()[1]["holds"], dict(unresolved_owner=1))
        self.items[0]["attestation"] = "separate-check-1"
        with self.assertRaisesRegex(Rejected, "attestation"):
            self.plan()
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        result = self.account.search()["hits"][0]
        self.assertEqual(self.foreign.search()["hits"], [])
        self.assertEqual(self.peer.search()["hits"], [])
        raw = self.account.original(result["id"])
        self.assertIn(b"unattributed", raw["raw"])
        self.assertEqual(raw["legacy"]["origin"]["missing"], ["owner", "session"])

    def test_unreadable_action(self):
        """功能名：严格区分来源缺项与可能遗漏撤回。适用条件：无法定位动作的坏行。
        子功能：单独复核现时资格，仍标示缺口并拒绝缺标记的原件。不适用条件：据坏行恢复已知撤回。
        """
        self.node("i")
        self.put("_audit.jsonl", b"{\n")
        self.assertEqual(self.plan()[1]["holds"], {"ambiguous_events": 1})
        self.items[0]["eligibility"] = "current-read-check"
        plan, _ = self.plan()
        plan.execute("apply")
        item = self.peer.search()["hits"][0]
        self.assertEqual(item["verification"], "unverified")
        self.assertIn(
            "audit_invalid_line", self.peer.get(item["id"])["legacy"]["history_gaps"]
        )

    def test_torn(self):
        """功能名：拒绝损坏的已提交批。适用条件：临时更改分批原件。
        子功能：续跑必须复核已迁部分，失败仍整单不可见。不适用条件：修复原始字节。
        """
        for i in range(8):
            self.node(str(i))
        plan, _ = self.plan()
        plan.execute("apply", stop_after=1)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("UPDATE records SET original=?", (b"broken",))
            db.commit()
        with self.assertRaises(Rejected):
            plan.execute("resume")
        self.assertFalse(self.peer.search()["hits"])

    def test_approval_and_revoke(self):
        """功能名：绑定账号和凭证。适用条件：断点之后改变授权。
        子功能：核对来源摘要、范围人员、迁入权限及旧计划号。不适用条件：发布新权限。
        """
        for i in range(8):
            self.node(str(i))
        with self.assertRaisesRegex(Rejected, "readers"):
            self.plan(readers=["a", "b"])
        plan, _ = self.plan()
        with self.assertRaisesRegex(Rejected, "approval"):
            prepare(*self.args[:-1], "a" * 64)
        with self.assertRaisesRegex(Rejected, "binding"):
            prepare(*self.inputs, self.peer, *self.args[-2:])
        plan.execute("apply", stop_after=1)
        issued_access.issue(
            self.home, table(revision=2, rights={}), expected=self.policy.stamp
        )
        with self.assertRaisesRegex(Rejected, "stale_access"):
            plan.execute("resume")
        new = Records(self.home, "home", "owner", "a")
        self.assertEqual(new.search()["hits"], [])
        with self.assertRaises(Rejected):
            managed_batches.rollback(new, plan.ticket)

    def test_reissue_after_staging_keeps_claims(self):
        """功能名：区分换版前后的迁入资格。适用条件：仅增加无关会话，操作人仍有迁入权。
        子功能：旧票失效，暂存件回退后仍占位，未写件经独立审批可迁入。
        不适用条件：禁止以新授权接管旧票或抹去旧记录。
        """
        for i in reversed(range(10)):
            self.node(f"r-{i}")
        plan, _ = self.plan(batch_size=5)
        result = plan.execute("apply", stop_after=1)
        self.assertEqual((result["status"], result["written"]), ("STAGED", 5))
        update = table(revision=2)
        update["rights"]["session:a"]["import"] = ["a"]
        update["sessions"]["f"] = "outside"
        self.policy = issued_access.issue(self.home, update, expected=self.policy.stamp)
        with self.assertRaisesRegex(Rejected, "stale_access"):
            plan.execute("resume")
        self.account = Records(self.home, "home", "owner", "a")
        self.peer = Records(self.home, "home", "peer", "b")
        self.assertFalse(self.peer.search()["hits"])
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan(batch_size=5)
        self.assertFalse(
            managed_batches.rollback(self.account, plan.ticket)["duplicate"]
        )
        self.assertTrue(
            managed_batches.rollback(self.account, plan.ticket)["duplicate"]
        )
        self.assertFalse(self.peer.search()["hits"])
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan(batch_size=5)
        # 核对已提交的批次，不依据批准文件的排列猜测哪些编号尚未写入。
        staged = {s.identity["old_id"] for s in plan.groups[0]}
        self.items = [r for r in self.items if r["id"] not in staged]
        rest, _ = self.plan(batch_size=5)
        self.assertEqual(rest.execute("apply")["written"], 5)
        self.assertEqual(rest.execute("verify")["status"], "MATCHED")
        hits = self.peer.search()["hits"]
        self.assertEqual({h["old_id"] for h in hits}, {i["id"] for i in self.items})
        self.assertTrue(all(h["verification"] == "unverified" for h in hits))

    def test_commands(self):
        """功能名：核对命令输出。适用条件：合成批准和计划号。
        子功能：错票不交付，摘要不含旧号、文件、正文或旧权限。不适用条件：外部签名。
        """
        self.node("no-echo")
        plan, _ = self.plan()
        files = [
            "--root",
            str(self.root),
            "--manifest",
            str(self.manifest),
            "--sha256",
            self.inputs[-1],
        ]
        host = [
            "--account",
            "home",
            "--subject",
            "owner",
            "--session",
            "a",
            "--home",
            str(self.home),
        ]
        args = (
            files
            + host
            + [
                "--approval",
                str(self.approval),
                "--approval-sha256",
                self.args[-1],
                "--batch-size",
                "7",
            ]
        )
        ok = ["--ticket", plan.ticket]
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["inspect", *files]), 0)
            self.assertEqual(main(["dry-run", *args]), 0)
            self.assertEqual(main(["apply", *args, "--ticket", "bad"]), 2)
            self.assertFalse(self.peer.search()["hits"])
            self.assertEqual(main(["apply", *args, *ok]), 0)
            self.assertEqual(main(["verify", *args, *ok]), 0)
            self.assertEqual(main(["rollback", *host, *ok]), 0)
        for phrase in ("private-body-marker", "no-echo", "review-1", str(self.lab)):
            self.assertNotIn(phrase, out.getvalue())

    def test_known_bad_event(self):
        """功能名：拒绝错时撤回。适用条件：可以辨认旧号。
        子功能：即使另有资格复核也不能解除已知疑点。不适用条件：补造时间。
        """
        self.node("ref")
        self.items[0]["eligibility"] = "checked"
        self.put("_audit.jsonl", b'{"id":"ref","op":"withdraw","t":null}\n')
        self.assertEqual(self.plan()[1]["holds"], {"history_hold": 1})

    def test_preflight(self):
        """功能名：检查预演和目标一致。适用条件：同号已迁或批次变动。
        子功能：名单变更不重发，撤销后不重新开放。不适用条件：将版本冲突自动合并。
        """
        self.node("one")
        plan, _ = self.plan()
        plan.execute("apply")
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan(owner_ref="another")
        managed_batches.rollback(self.account, plan.ticket)
        with self.assertRaisesRegex(Rejected, "cancelled"):
            self.plan()

    def test_non_addition_audit_restriction(self):
        """功能名：非增写行限制同样暂缓。适用条件：审计含明确限制或身份冲突。
        子功能：session_note/propose 行不因 op 不同被放行。不适用条件：采信限制字段之外的推断。
        """
        self.node("sample")
        self.put(
            "_audit.jsonl",
            b'{"op":"session_note","id":"sample","t":101,"sensitivity":"private"}\n',
        )
        self.assertEqual(self.plan()[1]["holds"], {"audit_restriction": 1})

    def test_non_addition_audit_propagates(self):
        """功能名：复查批内外的非增写事件。适用条件：审计和声明可定位到旧编号。
        子功能：比较待审、受保护、冲突归属和仅有操作员权限的记录，沿两层依赖暂缓。
        不适用条件：不能以持有人另附的读取见证覆盖明确冲突。
        """
        events = []
        for index, fields in enumerate(
            (
                {"protected": True},
                {"sensitivity": "private"},
                {"tenant": "conflict"},
                {"actor": "other"},
                {"clearance": "private", "actor": "agent"},
            )
        ):
            upstream = f"outer-{index}"
            local = f"local-{index}"
            middle = f"middle-{index}"
            self.node(upstream, choose=False)
            self.node(middle, choose=False, depends_on=[upstream])
            self.node(f"result-{index}", depends_on=[middle])
            self.node(local)
            self.items[-1]["eligibility"] = "holder-check"
            for ref in (upstream, local):
                events.append(dict(op="propose", t=110, id=ref, **fields))
        self.put(
            "_audit.jsonl", b"".join((canonical(row) + "\n").encode() for row in events)
        )
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(
            report["holds"],
            dict(audit_restriction=2, audit_identity=2, dependent_hold=4),
        )
        self.assertEqual(report["written"], 0)
        self.assertFalse(self.account.search()["hits"])

    def test_renamed_legacy_sources(self):
        """功能名：受管导入也识别改名副本。适用条件：身份、留存层与写入伴随件。
        子功能：同号原件和依赖者均暂缓，普通二进制附件与其他编号不扩大范围。
        不适用条件：不能把伴随件当成独立候选。
        """
        for index, name in enumerate(
            ("self/x.txt", "trash/x.txt", "knowledge/x.md.tmp")
        ):
            ref = f"old-{index}"
            self.node(ref)
            self.node(f"next-{index}", depends_on=[ref])
            self.put(name, markdown(id=ref))
        self.node("clear")
        self.items[0]["eligibility"] = "holder-check"
        self.put("trash/picture.bin", b"\x89PNG\r\n")
        self.put("knowledge/text.txt", markdown(id="other"))
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"retained": 3, "dependent_hold": 3})
        self.assertEqual(report["written"], 0)
        self.assertFalse(self.account.search()["hits"])

    def test_retained_layers_and_broken_headers(self):
        """功能名：留存层同号与坏头不因扩展名放行。适用条件：goals 等留存层。
        子功能：同号 .md 副本暂缓，无法核号的留存件记编号缺口。
        不适用条件：不据此消除已知同号冲突。
        """
        self.node("old-goal")
        self.put("goals/copy.md", markdown(id="old-goal"))
        self.node("old-hippo")
        self.put("hippocampus/copy.md", markdown(id="old-hippo"))
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"retained": 2})
        self.items.clear()
        self.node("ready")
        self.put("trash/broken.md", b"---\nid: ready\nid: ready\n---\nbody\n")
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"archive_key_unknown": 1})
        self.assertEqual(report["conditions"]["archive_key_unknown"], 1)

    def test_other_directory_damaged_headers(self):
        """功能名：核对节点目录外改名件的编号。适用条件：只有冻结前缀可供判头。
        子功能：重复编号、字节截断和超长头须补资格，已知同号即使补证仍拒绝。
        不适用条件：从文件名或途中出现的分隔行猜测编号。
        """
        self.node("ready")
        self.put("misc/duplicate.txt", b'---\nid: "ready"\nid: "other"\n---\n')
        self.put("misc/partial.bak", b'\xef\xbb\xbf---\r\nid: "rea')
        self.put("misc/large.txt", markdown(text="x" * 1024**2, id="ready"))
        self.put("misc/empty.md", b"---\n")
        self.put("misc/doc.txt", b'intro\n---\nid: "ready"\n---\n')
        self.put("misc/other.txt", markdown(id="different"))
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["conditions"]["archive_key_unknown"], 4)
        self.assertEqual(report["holds"], {"archive_key_unknown": 1})
        self.assertFalse(self.peer.search()["hits"])
        self.items[0]["eligibility"] = "manual-check"
        plan, _ = self.plan()
        self.assertIsNotNone(plan)
        self.put("misc/copy.txt", markdown(id="ready"))
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"retained": 1})

    def test_unknown_companion_keeps_qualification_gap(self):
        """功能名：区分无法核号与已知重号。适用条件：旧伴随件有头部但无法辨认编号。
        子功能：缺独立现时资格时暂缓，补证后原件仍未验证，保留缺口并可撤回。
        不适用条件：不据此消除已知同号、保护或身份冲突。
        """
        self.node("ready")
        self.put("trash/file.MD.TMP", markdown(title="unknown"))
        plan, report = self.plan()
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"archive_key_unknown": 1})
        self.assertEqual(report["conditions"]["archive_key_unknown"], 1)
        self.items[0]["eligibility"] = "holder-check"
        plan, _ = self.plan()
        plan.execute("apply")
        (item,) = self.peer.search()["hits"]
        self.assertIn("archive_key_unknown", item["issues"])
        self.assertEqual(
            (item["verification"], item["use"]), ("unverified", "reference_only")
        )
        self.assertEqual(
            self.peer.original(item["id"])["raw"], self.originals[item["id"]]
        )
        self.assertFalse(self.peer.search(verification="verified")["hits"])
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.peer.search()["hits"])
