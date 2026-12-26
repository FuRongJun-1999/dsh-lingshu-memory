"""双库只读工作台的合成对照。所有凭据在临时目录生成。"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.journal import FileStore
from lingshu.adapters.local_authority import LocalAuthority, check_joint_reader
from lingshu.adapters.records import Records
from lingshu.kernel import Change, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.kernel.material import Material, reconcile
from lingshu.studio.managed import ManagedStudio
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk


def plan():
    """功能名：构造授权。适用条件：合成独立库。
    子功能：登记本人、其他窗口、其他主体与 AI。不适用条件：不访问现役授权。
    """
    rows = []
    for sid, subject, operator in (
        ("desk", "lin", "lin"),
        ("second", "lin", "lin"),
        ("other", "yu", "yu"),
        ("agent", "lin", "bot"),
    ):
        grants = {"session:" + sid: ["write"], "self:" + subject: []}
        if sid == "desk":
            grants["self:lin"] = ["write", "review"]
        rows.append(
            dict(
                session=sid,
                subject=subject,
                operator=operator,
                subject_kind="human",
                operator_kind="ai" if operator == "bot" else "human",
                maintain=False,
                grants=grants,
            )
        )
    return dict(rows=rows, retire=[])


class Twins(TestCase):
    def setUp(self):
        """功能名：创建对照组。适用条件：临时本机目录。
        子功能：两个独立原库与新旧入口共用原件。不适用条件：不改日常资料。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.home, self.folder, self.key = (
            root / "account",
            root / "journal",
            root / "holder.key",
        )
        self.home.mkdir(mode=0o700)
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key, mode="new")
        self.auth.confirm(self.auth.preview(None, plan())[0], None)
        self.m = Records(self.home, "demo", "lin", "desk")
        self.p = FileStore(self.folder, Scope("local", "lin"), create=True)
        self.old = Session(self.p)
        self.old_m = ManagedStudio(self.m)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.note = Note(
            "A",
            "diary",
            "message",
            "排练",
            "鹭湾周三\r\n甲  \n🍃",
            "活动",
            self.now,
            "src",
        )
        self.put(Change("add", note=self.note, utterance="原来周三"))
        self.args = dict(
            scope="self:lin",
            token="a",
            title="排练",
            content=self.note.body,
            part="diary",
        )
        self.a = self.m.submit("add", **self.args)
        self.desk = UnifiedDesk(self.old, self.m, self.key)

    def put(self, change):
        """功能名：提交对照原件。适用条件：合成数据。子功能：按顺序提交。不适用条件：不走统一入口。"""
        log = self.p.read()
        self.p.write(
            (change,),
            expected=log.head,
            token="t" + str(len(log.commits)),
            known=self.now,
        )

    def request(self, op, **params):
        """功能名：生成查阅请求。适用条件：会话已开。子功能：绑定本页票据。不适用条件：不修改库。"""
        return dict(op=op, ticket=self.ticket, source=self.source, params=params)

    def ok(self, req):
        """功能名：核验成功。适用条件：严格协议。子功能：解码结果。不适用条件：不吞掉错误。"""
        error, payload = self.desk.request_json(canonical(req).encode())
        self.assertIsNone(error)
        return loads(payload)

    def deny(self, req):
        """功能名：核验拒绝。适用条件：不可交付。子功能：检查空响应。不适用条件：不能作为未命中。"""
        error, payload = self.desk.request_json(canonical(req).encode())
        self.assertTrue(error)
        self.assertEqual(payload, b"")

    def select(self, source):
        """功能名：打开来源。适用条件：已绑定。子功能：获取新票据。不适用条件：不选择身份。"""
        self.source = source
        self.ticket = self.ok(dict(op="open", source=source))["ticket"]

    def read(self, op, **params):
        """功能名：查阅。适用条件：当前来源。子功能：复用请求检查。不适用条件：不绕过传输协议。"""
        return self.ok(self.request(op, **params))

    def test_personal(self):
        self.put(Change("correct", "A", replace(self.note, id="B", body="鹭湾改周六")))
        self.select("personal")
        old = self.old.request(
            dict(
                op="find",
                head=self.p.read().head,
                config=self.old.config,
                phrase="鹭湾",
                history=False,
            )
        )
        hits = self.read("search", query="鹭湾")["hits"]
        self.assertEqual([i["id"] for i in hits], old["ids"])
        self.assertEqual(hits[0]["match"], old["flags"]["B"])
        versions = self.read("history", ref=hits[0]["ref"])["versions"]
        self.assertEqual([r["id"] for r in versions], ["B", "A"])
        item = self.read("get", ref=versions[1]["ref"])["item"]
        self.assertEqual(
            (item["content"], item["utterance"]), (self.note.body, "原来周三")
        )
        self.assertEqual(item["state"], "superseded")
        self.assertEqual(
            self.read("search", query="鹭湾", known="2025-12-01")["hits"], []
        )

    def test_managed(self):
        self.select("managed")
        err, old = self.old_m.request_json(
            canonical(
                dict(op="managed", action="list", params={"query": "鹭湾"})
            ).encode()
        )
        self.assertIsNone(err)
        found = self.read("search", query="鹭湾")["hits"][0]
        ref = found.pop("ref")
        self.assertEqual(found, loads(old)["hits"][0])
        self.assertEqual(self.read("get", ref=ref)["item"], self.m.get(self.a["id"]))
        self.assertEqual(found["verification"], "unverified")
        self.assertEqual(
            self.read("search", query="鹭湾", verification="verified")["hits"], []
        )
        check = self.m.submit(
            "verify",
            token="v",
            id=self.a["id"],
            scope="self:lin",
            expected=self.a["version"],
            basis="核对合成凭单",
            evidence="ticket-123",
        )
        current = self.read("search", query="鹭湾", verification="verified")["hits"][0]
        self.assertEqual(current["version"], check["version"])
        new = self.m.submit(
            "edit",
            id=self.a["id"],
            expected=check["version"],
            scope="self:lin",
            token="new",
            title="更正",
            content="鹭湾周六",
        )
        self.deny(self.request("get", ref=current["ref"]))
        self.select("managed")
        current = self.read("search", query="鹭湾")["hits"][0]
        self.assertEqual(current["verification"], "unverified")
        history = self.read("history", ref=current["ref"])["versions"]
        self.assertEqual(
            [h["version"] for h in history],
            [h["version"] for h in self.m.history(new["id"])],
        )
        self.assertEqual(
            self.read("get", ref=history[1]["ref"])["item"]["use"], "reference_only"
        )
        self.m.submit(
            "withdraw",
            token="w",
            scope="self:lin",
            id=new["id"],
            expected=new["version"],
        )
        self.deny(self.request("history", ref=current["ref"]))
        self.select("managed")
        self.assertEqual(self.read("search", query="鹭湾")["hits"], [])

    def test_isolation(self):
        for session, subject in (("other", "yu"), ("second", "lin")):
            rec = Records(self.home, "demo", subject, session)
            rec.submit(
                "add", **dict(self.args, scope="session:" + session, content="秘密鹭湾")
            )
        self.select("managed")
        self.assertEqual(self.read("search", query="秘密")["hits"], [])
        self.deny(self.request("search", query="秘密", scope="session:second"))
        self.select("personal")
        ref = self.read("search", query="鹭湾")["hits"][0]["ref"]
        self.select("managed")
        self.deny(self.request("get", ref=ref))
        for sid, subject in (("agent", "lin"), ("other", "yu")):
            with self.assertRaises(Rejected):
                check_joint_reader(
                    Records(self.home, "demo", subject, sid),
                    self.folder,
                    subject,
                    self.key,
                )

    def revoke(self):
        """功能名：撤销桌面会话。适用条件：首版合成表。子功能：保留其他会话。不适用条件：真实撤权。"""
        new = plan()
        new["rows"] = new["rows"][1:]
        new["retire"] = ["desk"]
        stamp = self.m.actor.stamp
        self.auth.confirm(self.auth.preview(stamp, new)[0], stamp)

    def test_revoke_before_delivery(self):
        self.select("personal")
        ref = self.read("search", query="鹭湾")["hits"][0]["ref"]
        original = self.old.request

        def during(req):
            """功能名：模拟并发撤权。适用条件：已取原件。子功能：中断末次交付。不适用条件：真实账户。"""
            result = original(req)
            self.revoke()
            return result

        with patch.object(self.old, "request", during):
            self.deny(self.request("get", ref=ref))
        for source in ("managed", "personal"):
            self.deny(dict(op="open", source=source))

    def test_revoke_and_unload(self):
        self.select("managed")
        ref = self.read("search", query="鹭湾")["hits"][0]["ref"]
        self.revoke()
        for req in (
            self.request("watch"),
            self.request("get", ref=ref),
            self.request("history", ref=ref),
            self.request("search", query="鹭湾"),
        ):
            self.deny(req)

    def test_holder_key_and_readonly(self):
        old = self.p.read().head, self.m.snapshot()
        for source, field in (
            ("managed", {"at": "2025-01-01"}),
            ("personal", {"verification": "verified"}),
            ("managed", {"subject": "yu"}),
            ("personal", {"path": "test"}),
        ):
            self.select(source)
            self.deny(self.request("search", query="鹭湾", **field))
        for op in (
            "write",
            "verify",
            "submit",
            "configure",
            "self_confirm",
            "managed",
            "withdraw",
        ):
            self.select("managed")
            self.deny(self.request(op))
        self.assertEqual(old, (self.p.read().head, self.m.snapshot()))
        self.select("personal")
        self.key.write_bytes(bytes(32))
        self.deny(self.request("search", query="鹭湾"))

    def test_personal_conflict_and_withdrawal(self):
        self.put(
            Change(
                "add",
                note=replace(self.note, id="B", body="鹭湾另有反证", against=("A",)),
            )
        )
        self.select("personal")
        result = self.read("search", query="鹭湾")
        self.assertTrue(result["disputed"])
        item = next(i for i in result["hits"] if i["id"] == "A")
        self.assertEqual(item["belief"], "conflict")
        self.assertFalse(item["readable"])
        self.assertEqual(self.read("get", ref=item["ref"])["item"]["objections"], ["B"])
        self.put(Change("withdraw", target="A"))
        self.deny(self.request("get", ref=item["ref"]))
        self.select("personal")
        self.assertNotIn(
            "A",
            [i["id"] for i in self.read("search", query="鹭湾", history=True)["hits"]],
        )

    def damage(self, source, folder):
        """功能名：核对损坏拒交。适用条件：仅临时副本。子功能：等长改一字。不适用条件：不修改正式库。"""
        self.select(source)
        ref = self.read("search", query="鹭湾")["hits"][0]["ref"]
        doc = next(p for p in folder.rglob("*.md") if "鹭湾".encode() in p.read_bytes())
        doc.write_bytes(doc.read_bytes().replace("鹭湾".encode(), "松湾".encode()))
        self.deny(self.request("get", ref=ref))

    def test_personal_integrity(self):
        self.damage("personal", self.folder)

    def test_managed_integrity(self):
        self.damage("managed", self.home)

    def test_personal_projection(self):
        variants = dict(
            kind="event",
            source="other",
            origin="retold",
            event="会议",
            tags=("临时",),
            complete=False,
            occurred=self.now - timedelta(hours=1),
            until=self.now + timedelta(hours=1),
        )
        for name in [*variants, "utterance"]:
            with self.subTest(name=name):
                personal = FileStore(
                    self.folder.parent / ("trial-" + name),
                    Scope("local", "lin"),
                    create=True,
                )
                note = (
                    replace(self.note, **{name: variants[name]})
                    if name in variants
                    else self.note
                )
                change = Change(
                    "add",
                    note=note,
                    utterance="新增原句" if name == "utterance" else "原来周三",
                )
                personal.write(
                    (change,), expected=personal.read().head, token="t0", known=self.now
                )
                old = Session(personal)
                self.desk = UnifiedDesk(old, self.m, self.key)
                self.select("personal")
                hits = self.read("search", query="鹭湾", history=True)["hits"]
                self.assertEqual(len(hits), 1)
                original = old.request(
                    dict(
                        op="detail",
                        head=personal.read().head,
                        config=old.config,
                        id="A",
                    )
                )
                detail = self.read("get", ref=hits[0]["ref"])
                item = detail["item"]
                view = old.engine().snapshot(old._horizon(dict(op="find"), old.now()))
                copy = Material.personal(item, view.editions["A"])
                self.assertEqual(detail["material"], copy.describe())
                self.assertEqual(copy.verify_copy("p1", copy.pack("p1")), (item, None))
                self.assertEqual(copy.version.occurred, note.occurred.isoformat())
                self.assertEqual(item["content"], original["body"])
                self.assertEqual(item["utterance"], original["utterance"])
                for k in (
                    "time",
                    "until",
                    "tags",
                    "event",
                    "origin",
                    "source",
                    "complete",
                    "kind",
                ):
                    self.assertEqual(item[k], loads(canonical(original["card"][k])))

    def test_no_role_or_name_inheritance(self):
        for scope in (Scope("local", "yu"), Scope("local", "owner")):
            other = FileStore(self.folder.parent / scope.owner, scope, create=True)
            with self.assertRaises(Rejected):
                UnifiedDesk(Session(other), self.m, self.key)
        stamp = self.m.actor.stamp
        new = plan()
        row = new["rows"][0]
        row["grants"] = {"session:desk": [], "self:lin": []}
        row["duty"] = dict(role="guest", level="public", task="preview")
        self.auth.confirm(self.auth.preview(stamp, new)[0], stamp)
        with self.assertRaises(Rejected):
            UnifiedDesk(self.old, Records(self.home, "demo", "lin", "desk"), self.key)

    def test_read_does_not_need_review_or_write(self):
        rec = Records(self.home, "demo", "lin", "second")
        self.assertEqual(rec.scopes()["self:lin"], [])
        self.desk = UnifiedDesk(self.old, rec, self.key)
        for source in ("personal", "managed"):
            self.select(source)
            self.assertTrue(self.read("search", query="鹭湾")["hits"])

    def test_old_reference_after_switch_back(self):
        self.select("personal")
        old = self.read("search", query="鹭湾")["hits"][0]
        self.select("managed")
        self.select("personal")
        self.deny(self.request("get", ref=old["ref"]))

    def test_exact_text_and_raw_bytes(self):
        """功能名：核对原文。适用条件：正文和旧件同文。子功能：保留编码、空格、换行。不适用条件：真实旧件。"""
        rid = self.a["id"]
        first = self.m.material(rid)
        text = self.note.body
        raw = b"\xef\xbb\xbf" + text.encode()
        with self.assertRaisesRegex(Rejected, "^integrity$"):
            Material.legacy(dict(raw=b"\xff\xfe header\nbody", verification="unverified",
                                 use="reference_only", id="bad", version=1))
        legacy = Material.legacy(
            dict(
                id=rid,
                version=first.version.version,
                raw=raw,
                verification="unverified",
                use="reference_only",
                legacy={"unknown": [None, False, 0, "e\u0301"]},
            )
        )
        self.assertEqual(first.original.sha256, sha256(text.encode()).hexdigest())
        self.assertEqual(legacy.original.sha256, sha256(raw).hexdigest())
        self.assertNotEqual(first.coordinate, legacy.coordinate)
        self.assertEqual(legacy.detail()["item"]["content"], text)
        decoded, data = legacy.verify_copy("s1", legacy.pack("s1"))
        self.assertEqual(data, raw)
        self.assertEqual(decoded["legacy"]["unknown"][-1], "e\u0301")
        self.assertNotIn("file", legacy.detail())
        self.assertNotIn("raw", legacy.detail()["item"])
        self.assertEqual(legacy.evidence.use, "reference_only")

    def test_readonly_batch(self):
        """功能名：核对清单。适用条件：两版受管记忆。子功能：乱序、漏重、串库、篡改。不适用条件：签发新授权。"""
        rid = self.a["id"]
        original = self.m.material(rid)
        self.m.submit(
            "verify",
            token="v",
            id=rid,
            scope="self:lin",
            expected=self.a["version"],
            basis="核对合成凭单",
            evidence="ticket-123",
        )
        current = self.m.material(rid)
        prior = self.m.material(rid, version=self.a["version"])
        live = [prior, current]
        a, b = [(m.coordinate, m.pack("s1")) for m in live]
        self.assertEqual(reconcile("s1", live, [b, a]), 2)
        for copies in (
            [a],
            [b, b],
            [a, b, a],
            [(a[0], b[1]), b],
            [a, (b[0], b[1].replace(b"ticket-123", b"ticket-124"))],
        ):
            with self.assertRaises(Rejected):
                reconcile("s1", live, copies)
        with self.assertRaises(Rejected):
            reconcile("s1", [current], [a, b])
        with self.assertRaises(Rejected):
            reconcile("s2", live, [a, b])
        with self.assertRaises(Rejected):
            prior.verify_copy("s1", original.pack("s1"))
        self.assertEqual(current.version.previous, prior.version.version)
        self.assertEqual(current.evidence.reviewed_version, prior.version.version)
        self.assertEqual(prior.evidence.use, "reference_only")
        with self.assertRaises(Rejected):
            Material.managed(current.detail()["item"], "other")

    def test_revised_review(self):
        """功能名：保留核验的适用版本。适用条件：订正后。子功能：核对旧版用途与当前状态。不适用条件：自动核准。"""
        rid = self.a["id"]
        args = dict(id=rid, scope="self:lin")
        v = self.m.submit(
            "verify",
            token="v",
            expected=self.a["version"],
            basis="合成凭单",
            evidence="ticket-123",
            **args,
        )
        self.m.submit(
            "edit",
            token="e",
            expected=v["version"],
            title="改期",
            content="鹭湾改期",
            **args,
        )
        old = self.m.material(rid, version=v["version"])
        latest = self.m.material(rid)
        self.assertEqual(old.evidence.verification, "verified")
        self.assertEqual(old.evidence.use, "reference_only")
        self.assertEqual(latest.version.previous, v["version"])
        self.assertEqual(latest.evidence.verification, "unverified")
        self.assertIsNone(latest.evidence.reviewed_version)
        self.m.submit("withdraw", token="w", expected=latest.version.version, **args)
        for version in (None, v["version"], self.a["version"]):
            with self.assertRaises(Rejected):
                self.m.material(rid, version=version)

    def test_revoke_during_managed_material(self):
        """功能名：交付复核。适用条件：合成持有人中途失权。子功能：详情和说明一起拦截。不适用条件：真实撤权。"""
        self.select("managed")
        ref = self.read("search", query="鹭湾")["hits"][0]["ref"]
        load = self.m.material

        def during(*args, **kwargs):
            """功能名：模拟并发撤权。适用条件：已核版本。子功能：换代。不适用条件：操作实际账户。"""
            material = load(*args, **kwargs)
            self.revoke()
            return material

        with patch.object(self.m, "material", during):
            self.deny(self.request("get", ref=ref))
        with self.assertRaises(Rejected):
            load(self.a["id"])

    def test_filtered_paths(self):
        """功能名：核对多路径。适用条件：合成证明。子功能：保留并列依据并过滤撤回。不适用条件：扩展原读权。"""
        for k in ("B", "C"):
            self.put(Change("add", note=replace(self.note, id=k, source="source" + k)))
        self.put(
            Change("add", note=replace(self.note, id="D", paths=(("A", "B"), ("C",))))
        )
        self.select("personal")
        for hidden in (False, True):
            hits = self.read("search", query="鹭湾", history=True)["hits"]
            ref = next(h["ref"] for h in hits if h["id"] == "D")
            detail = self.read("get", ref=ref)
            paths = [p["refs"] for p in detail["item"]["paths"]]
            self.assertIn(["C"], paths)
            if hidden:
                self.assertNotIn("B", sum(paths, []))
            else:
                self.assertIn(["A", "B"], paths)
                self.put(Change("withdraw", target="B"))
            self.assertIsNone(detail["material"]["evidence"]["verification"])

    def test_native_replay(self):
        """功能名：个人库空目录重放。适用条件：隔离合成库。子功能：保持提交、撤回和原文。不适用条件：复制授权。"""
        self.put(Change("correct", "A", replace(self.note, id="B", body="鹭湾改期")))
        self.put(Change("withdraw", target="A"))
        source = self.p.read()
        target = FileStore(self.folder.parent / "empty", source.scope, create=True)
        for commit in source.commits:
            target.write(
                commit.changes,
                expected=target.read().head,
                token=commit.token,
                known=commit.known,
            )
            self.assertEqual(target.read().head, commit.digest)
        self.assertEqual(source.dump(), target.read().dump())
        self.desk = UnifiedDesk(Session(target), self.m, self.key)
        self.select("personal")
        hits = self.read("search", query="鹭湾", history=True)["hits"]
        self.assertEqual([h["id"] for h in hits], ["B"])
        detail = self.read("get", ref=hits[0]["ref"])
        self.assertIsNone(detail["material"]["version"]["previous"])
