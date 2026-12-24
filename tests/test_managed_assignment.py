"""仅合成旧件和一次性账户。旧身份缺失与当前归属分别断言。"""

import io
import json
import secrets
from contextlib import redirect_stdout
from hashlib import sha256

from test_managed_import import Trial, markdown
from test_managed_records import table

from lingshu.adapters import issued_access, managed_batches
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
