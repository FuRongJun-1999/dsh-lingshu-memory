"""仅合成旧件和一次性账户。旧身份缺失与当前归属分别断言。"""

import io
import json
import secrets
import sqlite3
from contextlib import closing
from contextlib import redirect_stdout
from hashlib import sha256

from test_managed_import import Trial, markdown
from test_managed_records import table

from lingshu.adapters import issued_access, managed_batches, record_store
from lingshu.adapters.records import Records
from lingshu.kernel.model import Rejected
from lingshu.managed_import import main, prepare
from lingshu.plugins.legacy_fields import PROTECTION_SOURCE
from lingshu.record_channel import RecordChannel


class Inheritance(Trial):
    def setUp(self):
        """功能名：登记合成持有人。适用条件：独立密钥和空账本。
        子功能：裁决人、主体与其他会话执行人分开。不适用条件：替真实用户发证。
        """
        super().setUp()
        self.secret = secrets.token_bytes(32)
        self.key = self.lab / "holder"
        self.key.write_bytes(self.secret)
        self.key.chmod(0o600)
        self.config = table()
        self.config["rights"]["self:owner"]["import"] = ["a"]
        self.config["rights"]["session:a"]["import"] = ["a"]
        self.config["governance"] = dict(
            holder="keeper",
            fingerprint=sha256(self.secret).hexdigest(),
            principals=dict(
                keeper="human", owner="ai", peer="human", editor="human", judge="human"
            ),
            operators=dict(a="keeper", b="peer", c="editor", d="judge", e="owner"),
            at="2026-01-01T00:00:00Z",
        )
        self.issue()

    def issue(self):
        """功能名：换版后重新绑定。适用条件：持有人批准。
        子功能：用新表重开两位读者。不适用条件：沿用旧票。
        """
        self.config["revision"] += 1
        self.policy = issued_access.issue(
            self.home, self.config, expected=self.policy.stamp, owner_key=self.secret
        )
        self.account = Records(self.home, "home", "owner", "a")
        self.peer = Records(self.home, "home", "peer", "b")
        self.foreign = Records(self.home, "home", "owner", "e")

    def legacy(self, ref, session="before", **changes):
        """功能名：模拟缺四项声明的头部。适用条件：单人旧库。
        子功能：保留程序名、换行和旧核验标记。不适用条件：推断人物。
        """
        fm = dict(
            id=ref,
            layer="knowledge",
            session=session,
            writer="host",
            sensitivity="internal",
            verification_state="verified",
            title="旧约定",
        )
        raw = markdown(**(fm | changes)).replace(b"\n", b"\r\n") + ref.encode()
        self.put("knowledge/" + ref + ".md", raw)
        return raw

    def invoke(self, cmd, *options, code=0):
        """功能名：运行本地入口。适用条件：冻结副本。
        子功能：固定主体验证退出码和非敏感回执。不适用条件：外部调用。
        """
        self.seal()
        args = [
            cmd,
            "--home",
            self.home,
            "--account",
            "home",
            "--subject",
            "owner",
            "--session",
            "a",
            "--root",
            self.root,
            "--manifest",
            self.manifest,
            "--sha256",
            self.inputs[-1],
            "--approval",
            self.approval,
            "--holder-key",
            self.key,
        ]
        if cmd == "draft-self":
            args += [
                "--owner-ref",
                "decision-7",
                "--eligibility",
                "check-4",
                "--protection-source",
                PROTECTION_SOURCE,
            ]
        else:
            args += [
                "--approval-sha256",
                sha256(self.approval.read_bytes()).hexdigest(),
                "--confirm-self",
                "owner",
            ]
        with redirect_stdout(io.StringIO()) as receipt:
            result = main(list(map(str, [*args, *options])))
        self.assertEqual(result, code, receipt.getvalue())
        self.assertNotIn("private-body-marker", receipt.getvalue())
        return json.loads(receipt.getvalue())

    def plan_self(self, **options):
        """功能名：独立重算批准摘要。适用条件：检查核准内容与当前表。
        子功能：调用与终端相同的计划构造器。不适用条件：生成正式批准。
        """
        args = dict(holder_key=self.key, confirm_self="owner", batch_size=1)
        return prepare(
            *self.inputs,
            self.account,
            self.approval,
            sha256(self.approval.read_bytes()).hexdigest(),
            **(args | options),
        )

    def test_roundtrip(self):
        """功能名：多会话按名单继承。适用条件：持有人明确确认本人范围。
        子功能：复核原件、历史缺项、主动召回、既有和新增会话、撤权及回退。不适用条件：核准结论。
        """
        raw = {
            name: self.legacy(name, session)
            for name, session in zip("xyz", ("first", "first", "second"))
        }
        self.legacy("blocked", protected=True)
        self.legacy("elsewhere", owner="outside")
        self.legacy("hidden", sensitivity="private")
        draft = self.invoke("draft-self")
        self.assertEqual((draft["proposed"], draft["groups"]), (3, 2))
        self.assertEqual(draft["skipped"], {"other_attribution": 1})
        self.assertEqual(
            draft["draft_sha256"], sha256(self.approval.read_bytes()).hexdigest()
        )
        self.invoke("draft-self", code=2)
        self.assertNotIn(b"private-body-marker", self.approval.read_bytes())
        form = json.loads(self.approval.read_bytes())
        form["items"][0]["members"].pop()
        self.approval.write_text(json.dumps(form), encoding="utf8")
        self.invoke("dry-run", "--approval-sha256", draft["draft_sha256"], code=2)
        ticket = self.invoke("dry-run", "--batch-size", "1")["ticket"]
        args = ["--ticket", ticket, "--batch-size", "1"]
        self.assertEqual(
            self.invoke("apply", *args, "--stop-after", "1")["status"], "STAGED"
        )
        self.assertFalse(self.foreign.search()["hits"])
        self.assertEqual(
            self.invoke("resume", *args, "--verify-stored")["stored"], "MATCHED"
        )
        self.assertEqual(self.invoke("verify", *args)["status"], "MATCHED")
        channel = RecordChannel(str(self.home), "e", "home", "owner", "self:owner")
        hits = channel.call("memory_read", {"query": "旧约定"})["hits"]
        self.assertEqual({h["old_id"] for h in hits}, {"x", "z"})
        self.assertFalse(channel.call("memory_recall", {"query": "旧约定"})["hits"])
        for hit in hits:
            self.assertEqual(hit["verification"], "unverified")
            self.assertEqual(hit["use"], "reference_only")
            self.assertEqual(hit["attribution"], "unknown")
            self.assertEqual(hit["assigned_subject"], "owner")
            rid = hit["id"]
            source = self.foreign.original(rid)
            self.assertEqual(source["raw"], raw[hit["old_id"]])
            origin = source["legacy"]["origin"]
            self.assertEqual(
                set(origin["missing"]), {"actor", "tenant", "owner", "workspace"}
            )
            self.assertEqual(origin["holder"], "keeper")
            self.assertIsNone(origin["attestation"])
            self.assertEqual(
                origin["approval"], sha256(self.approval.read_bytes()).hexdigest()
            )
            self.denied(self.peer, rid)
            with self.assertRaises(Rejected):
                self.foreign.submit(
                    "withdraw",
                    scope=hit["scope"],
                    id=rid,
                    expected=hit["version"],
                    token="no",
                )
        self.config["sessions"]["new"] = "owner"
        self.config["governance"]["operators"]["new"] = "owner"
        self.issue()
        later = Records(self.home, "home", "owner", "new")
        self.assertEqual(len(later.search()["hits"]), 2)
        del self.config["sessions"]["new"]
        del self.config["governance"]["operators"]["new"]
        self.issue()
        with self.assertRaises(Rejected):
            later.get(rid)
        with self.assertRaises(Rejected):
            Records(self.home, "home", "owner", "new")
        managed_batches.rollback(self.account, ticket)
        self.denied(self.foreign, rid)

    def denied(self, reader, rid):
        """功能名：交叉检查拒绝。适用条件：对方没有可见记录。
        子功能：覆盖搜索、按号、历史与原件。不适用条件：检查外部缓存。
        """
        self.assertFalse(reader.search()["hits"])
        for get in (reader.get, reader.original, reader.history):
            with self.assertRaises(Rejected):
                get(rid)

    def test_withdrawals(self):
        """功能名：切断已继承访问。适用条件：调阅后撤回。
        子功能：覆盖单件撤回、跨范围旧号和稳定号禁令、过期绑定。不适用条件：物理擦除。
        """
        for ref in "xyz":
            self.legacy(ref)
        self.invoke("draft-self")
        plan, _ = self.plan_self()
        plan.execute("apply")
        hits = {h["old_id"]: h for h in self.foreign.search()["hits"]}
        h = hits["x"]
        self.account.submit(
            "withdraw", scope=h["scope"], id=h["id"], expected=h["version"], token="now"
        )
        self.assertEqual(len(self.foreign.search()["hits"]), 2)
        stale = self.foreign
        self.config["withdrawn"] = {"project:P": ["y"], "session:a": [hits["z"]["id"]]}
        self.issue()
        with self.assertRaises(Rejected):
            stale.search()
        for h in hits.values():
            self.denied(self.foreign, h["id"])
        with self.assertRaises(Rejected):
            self.plan_self()

    def test_holder_and_list(self):
        """功能名：检查本人审批边界。适用条件：逐项改变已生成清单和持有人条件。
        子功能：拒绝无钥、替换目标、读者变化、重复、成员错配与非持有人代签。不适用条件：验证外部依据内容。
        """
        self.legacy("x")
        self.invoke("draft-self")
        bad = self.lab / "wrong"
        bad.write_bytes(secrets.token_bytes(32))
        bad.chmod(0o600)
        for changes in (
            dict(holder_key=None),
            dict(holder_key=bad),
            dict(confirm_self="peer"),
            dict(confirm_self=None),
        ):
            with self.assertRaises(Rejected):
                self.plan_self(**changes)
        raw = self.approval.read_bytes()
        for changes in (
            dict(scope="project:P", readers=list("abcd")),
            dict(readers=["a"]),
            dict(subject="peer"),
            dict(format="managed-consent/2"),
            dict(owner_ref="unknown"),
        ):
            self.approval.write_text(
                json.dumps(json.loads(raw) | changes), encoding="utf8"
            )
            with self.assertRaises(Rejected):
                self.plan_self()
        for key, value in (
            ("assignment", "session"),
            ("eligibility", "*"),
            ("custody", "other"),
        ):
            form = json.loads(raw)
            form["items"][0][key] = value
            self.approval.write_text(json.dumps(form), encoding="utf8")
            with self.assertRaises(Rejected):
                self.plan_self()
        form = json.loads(raw)
        group = form["items"][0]
        group["members"] *= 2
        self.approval.write_text(json.dumps(form), encoding="utf8")
        with self.assertRaisesRegex(Rejected, "duplicate"):
            self.plan_self()
        group["members"].pop()
        group["old"]["session"] = "other"
        self.approval.write_text(json.dumps(form), encoding="utf8")
        self.assertEqual(self.plan_self()[1]["holds"], {"identity_conflict": 1})
        self.approval.write_bytes(raw)
        self.config["sessions"]["delegate"] = "owner"
        self.config["governance"]["operators"]["delegate"] = "peer"
        self.config["rights"]["self:owner"]["import"].append("delegate")
        self.issue()
        with self.assertRaisesRegex(Rejected, "binding"):
            self.plan_self()
        self.account = Records(self.home, "home", "owner", "delegate")
        with self.assertRaisesRegex(Rejected, "holder"):
            self.plan_self()

    def test_holds(self):
        """功能名：逐件核对已列成员。适用条件：审批误列不符合条件的旧件。
        子功能：混入保护项、已声明身份、审计冲突及依赖，整批暂缓。不适用条件：人工推翻禁令。
        """
        self.legacy("x")
        self.legacy("locked", protected=True)
        self.legacy("other", tenant="elsewhere")
        self.legacy("child", depends_on=["locked"])
        self.legacy("conflict")
        self.put(
            "_audit.jsonl",
            b'{"op":"add","id":"conflict","t":115,"session":"another"}\n',
        )
        self.assertEqual(self.invoke("draft-self")["proposed"], 1)
        form = json.loads(self.approval.read_bytes())
        for row in self.rows[1:5]:
            form["items"][0]["members"].append(
                dict(id=row["path"][10:-3], sha256=row["sha256"])
            )
        self.approval.write_text(json.dumps(form), encoding="utf8")
        plan, report = self.plan_self()
        self.assertIsNone(plan)
        self.assertEqual(
            report["holds"],
            dict(protection=1, dependent_hold=1, audit_identity=1, identity_conflict=1),
        )
        self.assertFalse(self.account.search()["hits"])

    def test_preserve_custody(self):
        """功能名：保留已保管记录的会话上限。适用条件：两份计划竞争同一个旧号。
        子功能：迁入前后检查跨范围重复申请，回退也不释放占位。不适用条件：转交已有原件。
        """
        raw = self.legacy("held")
        self.invoke("draft-self")
        form = self.approval.read_bytes()
        pending, _ = self.plan_self()
        old = json.loads(form)["items"][0]["old"]
        self.items.append(
            dict(
                id="held",
                sha256=sha256(raw).hexdigest(),
                old=old,
                custody="custody-1",
                eligibility="holder-3",
            )
        )
        custody, _ = self.plan(private=True, protection_source=PROTECTION_SOURCE)
        custody.execute("apply")
        self.approval = self.lab / "fresh"
        skipped = self.invoke("draft-self", code=2)
        self.assertEqual(skipped["skipped"], {"occupied": 1})
        self.assertFalse(self.approval.exists())
        with self.assertRaisesRegex(Rejected, "occupied"):
            pending.execute("apply")
        self.approval.write_bytes(form)
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan_self()
        hit = self.account.search()["hits"][0]
        self.assertTrue(hit["restricted_to_session"])
        self.denied(self.foreign, hit["id"])
        managed_batches.rollback(self.account, custody.ticket)
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan_self()

    def denied_one(self, reader, rid):
        """功能名：只拒绝被撤回的原件。适用条件：同一读者另有可读资料。
        子功能：列表不交付此件，按号、原件与历史一并拒绝。不适用条件：全库无访问权。
        """
        self.assertNotIn(rid, {h["id"] for h in reader.search()["hits"]})
        for get in (reader.get, reader.original, reader.history):
            with self.assertRaises(Rejected):
                get(rid)

    def test_separate_decisions(self):
        """功能名：分开承接保护和缺失会话。适用条件：持有人已授权本人范围。
        子功能：比对默认、两种单独依据与组合，核对不可覆盖、只读跨会话、原件、分批回执和撤回。
        不适用条件：推断旧作者、发证或自动核准。
        """
        inputs = {
            "ordinary": self.legacy("ordinary"),
            "absent": self.legacy("absent", None),
            "marked": self.legacy("marked", protected=True),
            "high": self.legacy("high", importance=0.7),
            "both": self.legacy("both", "unassigned", immutable=True, aliases=["北塔"]),
            "audit": self.legacy("audit", protected=True),
        }
        self.put(
            "_audit.jsonl",
            b'{"op":"add","id":"audit","t":115,"protected":true,"session":"unattributed"}\n',
        )
        protect = ("--inherit-protection", "keep-policy")
        missing = ("--missing-session", "review-source")
        for n, (args, wanted) in enumerate(
            (((), 1), (protect, 3), (missing, 2), (protect + missing, 6))
        ):
            self.approval = self.lab / f"set-{n}"
            draft = self.invoke("draft-self", *args)
            self.assertEqual((draft["proposed"], draft["written"]), (wanted, 0))
        self.assertEqual(
            draft["inheritance"],
            dict(ordinary=2, retained=2, score=1, immutable=1, missing_session=3),
        )
        self.assertTrue(draft["requires_guarded_format"])
        self.assertEqual(self.invoke("dry-run", code=2)["status"], "RECHECK")
        with self.assertRaises(Rejected):
            self.plan_self(confirm_inheritance=True, holder_key=None)
        params = ["--confirm-inheritance", "--batch-size", "2"]
        preview = self.invoke("dry-run", *params)
        self.assertEqual(preview["inheritance"], draft["inheritance"])
        self.assertTrue(preview["requires_guarded_format"])
        args = [*params, "--ticket", preview["ticket"]]
        self.assertEqual(
            self.invoke("apply", *args, "--stop-after", "1")["status"], "STAGED"
        )
        self.assertFalse(self.foreign.search("北塔")["hits"])
        self.assertEqual(
            self.invoke("resume", *args, "--verify-stored")["stored"], "MATCHED"
        )
        self.assertEqual(self.invoke("apply", *args)["written"], 0)
        self.assertEqual(self.invoke("verify", *args)["status"], "MATCHED")
        got = {h["old_id"]: h for h in self.foreign.search()["hits"]}
        self.assertEqual(set(got), set(inputs))
        for ref, hit in got.items():
            self.assertEqual(hit["verification"], "unverified")
            self.assertEqual(hit["use"], "reference_only")
            self.assertEqual(hit["attribution"], "unknown")
            self.assertEqual(self.foreign.original(hit["id"])["raw"], inputs[ref])
            self.assertEqual(
                bool(hit.get("legacy_session_incomplete")),
                ref in ("absent", "audit", "both"),
            )
            self.denied(self.peer, hit["id"])
        self.assertEqual(got["high"]["retention"], "score")
        self.assertEqual(got["marked"]["retention"], "retained")
        self.assertEqual(got["both"]["retention"], "immutable")
        self.assertEqual(self.foreign.search("北塔")["hits"][0]["old_id"], "both")
        with self.assertRaises(Rejected):
            self.foreign.submit(
                "edit",
                scope="self:owner",
                id=got["marked"]["id"],
                expected=got["marked"]["version"],
                token="unauthorized",
                title="新标题",
                content="新文",
            )
        for ref in ("marked", "both"):
            h = got[ref]
            target = dict(id=h["id"], scope=h["scope"], expected=h["version"])
            edit = dict(**target, token="update-" + ref, title="新标题", content="新文")
            if ref == "both":
                with self.assertRaisesRegex(Rejected, "immutable"):
                    self.account.submit("edit", **edit)
                self.account.submit("withdraw", token="stop", **target)
                self.denied_one(self.foreign, h["id"])
                self.assertFalse(self.foreign.search("北塔")["hits"])
            else:
                self.account.submit("edit", **edit)
                self.assertEqual(self.foreign.original(h["id"])["raw"], inputs[ref])
                self.assertEqual(len(self.foreign.history(h["id"])), 2)
        stale = self.foreign
        self.config["withdrawn"] = {
            "project:P": ["high"],
            "session:a": [got["audit"]["id"]],
        }
        self.issue()
        with self.assertRaises(Rejected):
            stale.search()
        for ref in ("high", "audit"):
            self.denied_one(self.foreign, got[ref]["id"])

    def test_safeguards_are_bound(self):
        """功能名：按真实原件复算承接类型。适用条件：持有人可编辑草稿，但不得降低原有保护。
        子功能：改变分组、移除依赖、旧规则、密级、历史归属或审计占位，整批拒绝或暂缓。
        不适用条件：加载真实用户清单。
        """
        self.legacy("p", immutable=True)
        self.legacy("child", depends_on=["p"])
        self.legacy("no", "unattributed")
        self.legacy("cross", None)
        self.legacy("clash", None, protected=True)
        self.legacy("inactive", protected=True, lifecycle_state="archived")
        self.legacy("bad", protected=True, immutable=1)
        self.legacy("wild", "*", protected=True)
        self.legacy("untrusted", protected=True, untrusted=True)
        self.legacy("secret", sensitivity="secret", protected=True)
        self.legacy("identity", self_state=True, protected=True)
        self.legacy("claimed", None, owner="other")
        self.legacy("grant", None, protected=True, grantor="other")
        self.legacy("mismatch", protected=True)
        self.legacy(
            "placeholder",
            importance=0.8,
            importance_source="hint",
            importance_confirmed_by="*",
        )
        self.legacy("ambiguous", "unknown", protected=True)
        self.put(
            "_audit.jsonl",
            b'{"op":"add","t":51,"id":"cross","session":"actual"}\n'
            b'{"op":"add","t":52,"id":"clash","session":"unattributed","actor":"other"}\n'
            b'{"op":"add","t":53,"id":"mismatch","immutable":true}\n',
        )
        args = ("--inherit-protection", "preserve", "--missing-session", "current")
        self.invoke("draft-self", *args, "--protection-source", "0" * 64, code=2)
        self.invoke("draft-self", "--missing-session", "*", code=2)
        draft = self.invoke("draft-self", *args)
        self.assertEqual(draft["proposed"], 3)
        original = json.loads(self.approval.read_bytes())
        members = {i["members"][0]["id"]: i for i in original["items"]}
        self.assertEqual(members.keys(), {"p", "child", "no"})
        self.assertEqual(
            self.plan_self(confirm_inheritance=True)[1]["status"], "PLANNED"
        )
        for change in (
            dict(retention="retained"),
            dict(retention="ordinary", protection_ref=None),
            dict(audit_placeholder=True, missing_session_ref="other"),
        ):
            revised = dict(members["p"], safeguards=members["p"]["safeguards"] | change)
            form = dict(original, items=[revised])
            self.approval.write_text(json.dumps(form), encoding="utf8")
            self.assertIsNone(self.plan_self(confirm_inheritance=True)[0])
        for ref in (
            "secret",
            "grant",
            "identity",
            "wild",
            "untrusted",
            "clash",
            "cross",
            "bad",
            "mismatch",
            "placeholder",
            "ambiguous",
            "inactive",
            "claimed",
        ):
            row = next(
                row for row in self.rows if row["path"] == "knowledge/" + ref + ".md"
            )
            injected = dict(members["p"], members=[dict(id=ref, sha256=row["sha256"])])
            self.approval.write_text(
                json.dumps(dict(original, items=[members["no"], injected])),
                encoding="utf8",
            )
            self.assertIsNone(self.plan_self(confirm_inheritance=True)[0], ref)
        self.approval.write_text(
            json.dumps(dict(original, items=[members["child"]])), encoding="utf8"
        )
        self.assertEqual(
            self.plan_self(confirm_inheritance=True)[1]["holds"], {"dependent_hold": 1}
        )
        self.assertFalse(self.account.search()["hits"])

    def test_missing_catalog(self):
        """功能名：第四版在缺目录时暂停。适用条件：持有人已逐组确认的旧库副本。
        子功能：先检查索引与原件能否同行，拒绝无提示导入和格式升级。不适用条件：自动取得整户维护权。
        """
        self.legacy("old", immutable=True)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP INDEX by_legacy_term")
        self.invoke("draft-self", "--inherit-protection", "keep")
        result = self.invoke("dry-run", "--confirm-inheritance", code=2)
        self.assertEqual(result["status"], "DEFER")
        self.assertEqual(result["legacy_index"], "rebuild_required")
        self.assertNotIn("ticket", result)
        self.assertFalse(self.account.search()["hits"])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            self.assertEqual(
                db.execute("SELECT format FROM vault").fetchone()[0],
                record_store.FORMAT,
            )

    def test_draft_skips_irregular_and_audit_authors(self):
        """功能名：区分署名与可作身份的字段。适用条件：持有人草稿。
        子功能：格式异常和单方署名均不能自动提名。空值和占位不冒充身份。不适用条件：自动确认归属。
        """
        for ident, author in (("padded", " someone "), ("array", ["someone"]),
                              ("long", "x" * 300), ("empty", " "), ("missing", "unknown")):
            self.legacy(ident, author=author)
        self.legacy("claimed")
        self.put("_audit.jsonl", b'{"op":"add","id":"claimed","t":115,"author":"someone"}\n')
        draft = self.invoke("draft-self")
        form = json.loads(self.approval.read_bytes())
        ids = {m["id"] for g in form["items"] for m in g["members"]}
        self.assertEqual(ids, {"empty", "missing"})
        self.assertEqual(draft["skipped"], {"other_attribution": 4})

    def test_draft_skips_author_and_audit_claim(self):
        """功能名：草稿不静默提名署名或审计单方声明的旧件。
        适用条件：同会话混有 author 声明件与审计补 owner 件。
        子功能：两类都不进草稿，只有额外署名但无身份冲突的旧件可另行核实后列入。
        不适用条件：从 author 推断归属或据审计声明授予读取权。
        """
        self.legacy("mine", session="s1")
        self.legacy("theirs", session="s1", author="someone-else")
        self.legacy("claimed", session="s1")
        self.put(
            "_audit.jsonl",
            b'{"op":"add","id":"claimed","t":115,"session":"s1",'
            b'"owner":"someone-else"}\n',
        )
        draft = self.invoke("draft-self")
        self.assertEqual(draft["proposed"], 1)
        self.assertEqual(draft["skipped"], {"other_attribution": 1})
        self.assertEqual(draft["candidates"].get("audit_identity"), 1)
        form = json.loads(self.approval.read_bytes())
        ids = [m["id"] for g in form["items"] for m in g["members"]]
        self.assertEqual(ids, ["mine"])
        plan, report = self.plan_self()
        self.assertTrue(plan)
        self.assertEqual(report["status"], "PLANNED")

    def test_audit_defaults_are_not_subject_consent(self):
        """功能名：检查仅审计有通用租户和程序名时的提示与拒绝。
        适用条件：同一旧会话中有无身份声明的对照件、作者署名件和审计单方声明件。
        子功能：查草稿、手工批准、整单暂缓及只剩署名时可预演，不回显审计原值。
        不适用条件：用审计补齐原件、从程序名推定主体或更改受限保管范围。
        """
        self.legacy("control", session="prior")
        authored = self.legacy("authored", session="prior", author="writer")
        claimed = self.legacy("claimed", session="prior")
        self.put(
            "_audit.jsonl",
            b'{"op":"add","id":"claimed","t":118,"session":"prior",'
            b'"tenant":"default","actor":"dsh-memory"}\n',
        )
        draft = self.invoke("draft-self")
        self.assertEqual(draft["proposed"], 1)
        self.assertEqual(draft["candidates"]["audit_identity"], 1)
        self.assertEqual(draft["skipped"], {"other_attribution": 1})
        self.assertIn("审计", draft["audit_identity_help"])
        form = json.loads(self.approval.read_bytes())
        group, = form["items"]
        self.assertEqual([m["id"] for m in group["members"]], ["control"])
        group["members"].append(dict(id="authored", sha256=sha256(authored).hexdigest()))
        self.approval.write_text(json.dumps(form), encoding="utf8")
        ok = self.invoke("dry-run")
        self.assertEqual(ok["status"], "PLANNED")
        self.assertNotIn("audit_identity_help", ok)

        group["members"].append(dict(id="claimed", sha256=sha256(claimed).hexdigest()))
        self.approval.write_text(json.dumps(form), encoding="utf8")
        blocked = self.invoke("dry-run", code=2)
        self.assertEqual(blocked["holds"], {"audit_identity": 1})
        self.assertEqual((blocked["status"], blocked["written"]), ("DEFER", 0))
        self.assertNotIn("ticket", blocked)
        self.assertIn("受限保管", blocked["audit_identity_help"])
        for report in (draft, blocked):
            self.assertNotIn("dsh-memory", json.dumps(report))
        self.assertFalse(self.account.search()["hits"])

    def test_default_audit_custody_stays_local(self):
        """功能名：检验有审计单方声明的单会话保管。
        适用条件：头部只有旧会话，另行核实当前保管和阅读资格。
        子功能：核对没有候选时的诊断、原件、未核验状态、同主体隔离与回退。
        不适用条件：扩大到本人全部会话，或忽略两份冲突的审计。
        """
        raw = self.legacy("only", session="prior", protected=False)
        self.put(
            "_audit.jsonl",
            b'{"op":"add","id":"only","t":118,"session":"prior",'
            b'"tenant":"default","actor":"dsh-memory"}\n',
        )
        skip = self.invoke("draft-self", code=2)
        self.assertEqual((skip["status"], skip["proposed"]), ("NO_SELECTION", 0))
        self.assertIn("审计", skip["audit_identity_help"])
        self.assertFalse(self.approval.exists())
        self.items.append(
            dict(
                id="only",
                sha256=sha256(raw).hexdigest(),
                old=dict.fromkeys(self.old) | {"session": "prior"},
                custody="keeper-7",
                eligibility="read-8",
            )
        )
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        item, = self.account.search()["hits"]
        self.assertEqual(item["attribution"], "unknown")
        self.assertEqual(item["verification"], "unverified")
        self.assertEqual(item["use"], "reference_only")
        original = self.account.original(item["id"])
        self.assertEqual(original["raw"], raw)
        self.assertEqual(original["legacy"]["origin"]["audit_only"], ["actor", "tenant"])
        for other in (self.foreign, self.peer):
            self.assertFalse(other.search()["hits"])
            with self.assertRaises(Rejected):
                other.original(item["id"])
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.account.search()["hits"])

    def test_draft_respects_transitive_holds_after_selection(self):
        """功能名：最终名单只包含可一并预演的依赖分支。
        适用条件：已撤回的保护件，有直接、间接依赖和另一条无关分支。
        子功能：核对跳过原因、分组、保护计数和原样预演。
        不适用条件：自动批准或忽略手工改动后的依赖检查。
        """
        self.legacy("a", protected=True)
        self.legacy("b", depends_on=["a"], immutable=True)
        self.legacy("c", session="second", depends_on=["b"])
        self.legacy("ok")
        self.legacy("same", session="second", depends_on=["ok"])
        self.config["withdrawn"] = {"project:P": ["a"]}
        self.issue()
        report = self.invoke("draft-self", "--inherit-protection", "keep")
        self.assertEqual((report["proposed"], report["groups"]), (2, 2))
        self.assertEqual(report["skipped"], {"withdrawn": 1, "dependent_hold": 2})
        self.assertFalse(report["requires_guarded_format"])
        self.assertEqual(sum(report["inheritance"].values()), 2)
        groups = json.loads(self.approval.read_bytes())["items"]
        self.assertEqual(
            {m["id"] for g in groups for m in g["members"]}, {"ok", "same"}
        )
        plan, dry = self.plan_self(confirm_inheritance=True)
        self.assertIsNotNone(plan)
        self.assertEqual((dry["status"], dry["holds"]), ("PLANNED", {}))
        self.assertFalse(self.account.search()["hits"])

    def test_no_selection_after_author_filtered(self):
        """功能名：有署名的上游退出草稿时连同依赖一起暂缓。
        适用条件：同一批仅有署名件及其依赖。
        子功能：无可提名时不写空清单。
        不适用条件：替持有人决定历史归属。
        """
        self.legacy("mine", author="someone")
        self.legacy("depends", depends_on=["mine"])
        draft = self.invoke("draft-self", code=2)
        self.assertEqual(draft["status"], "NO_SELECTION")
        self.assertEqual(
            draft["skipped"], {"other_attribution": 1, "dependent_hold": 1}
        )
        self.assertFalse(self.approval.exists())
