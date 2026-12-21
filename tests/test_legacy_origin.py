"""旧端首次建库的结构核对。签名占位只测指针和来源，不证明旧签名。"""

import hashlib
from test_frozen_plan import markdown
from test_legacy_import import SourceCopy

from lingshu.kernel import Rejected
from lingshu.kernel.ledger import canonical
from lingshu.legacy_import import prepare
from lingshu.import_run import transfer
from lingshu.plugins.legacy_fields import PROTECTION_SOURCE
from lingshu.plugins.legacy_origin import SOURCES, OPTIONAL
from lingshu.plugins.legacy_intake import _at


def sha(value):
    """功能名：取得原始摘要。适用条件：测试字节。子功能：固定材料。不适用条件：签名认证。"""
    return hashlib.sha256(value).hexdigest()


class OriginCases(SourceCopy):
    def fixture(self, *, header=None, entry=None, tail=b""):
        """功能名：模拟两个旧版的缺省字段。适用条件：首次新增。子功能：独立见证。不适用条件：实际来源。"""
        fm = dict(
            id="prior",
            layer="knowledge",
            session="c",
            tags=["合成"],
            role="user",
            sensitivity="internal",
            lifecycle_state="active",
            importance=0.2,
            created_at=1000.0000001,
            access_count=0,
            last_access=0,
            modality="text",
            evidence_count=0,
            verification_state="unverified",
            confidence=0.6,
            edges=[],
            condition_space={
                "observation_position": "室内",
                "time_window": [0, 6500000000],
                "observation_tool": "图表",
                "existence_constraint": "有记录",
            },
            non_applicable_conditions=["室外"],
        )
        raw = markdown(**(fm | (header or {})))
        self.put("knowledge/topic/prior.md", raw)
        self.items = [dict(sha256=sha(raw), id="prior")]
        event = dict(
            t=1001.0000002,
            id="prior",
            op="add",
            layer="knowledge",
            actor="operator",
            session="c",
            role="user",
            prev="hmac1.genesis",
            sig="link1",
            payload_hash=hashlib.sha1(
                b"private-body-marker", usedforsecurity=False
            ).hexdigest()[:12],
        )
        line = canonical(event | (entry or {})).encode() + b"\r\n"
        self.put("_audit.jsonl", line + tail)
        self.seal()
        binding = dict(
            old=self.old,
            account="site",
            subject="u",
            session="s",
            scope=self.scope,
            readers=["s"],
            stamp=self.policy.stamp,
            protection_source=PROTECTION_SOURCE,
        )
        self.approved = dict(
            format="legacy-approval/1",
            binding=binding,
            manifest=self.inputs[-1],
            purpose="reference_only",
            time_unit="unix-seconds-utc",
            items=self.items,
        )
        self.approve()
        self.row = dict(
            sha256=sha(raw),
            add_line_sha256=sha(line),
            missing=["tenant", "owner", "actor", "workspace"],
        )
        self.witness = dict(
            format="legacy-origin/1",
            approval=self.args[-1],
            manifest=self.inputs[-1],
            source=min(SOURCES),
            items=[self.row],
            never_created=sorted(OPTIONAL),
            audit_check="holder_verified",
        )

    def check_plan(self, **changes):
        """功能名：另行固定归属记录。适用条件：临时账户。子功能：复算计划。不适用条件：放宽资格。"""
        path = self.lab / "receipt"
        raw = canonical(self.witness | changes).encode()
        path.write_bytes(raw)
        return prepare(*self.args, origin=path, origin_digest=sha(raw))

    def secured(self, *, header=None, entry=None, lock=b"", unit="record"):
        """功能名：生成带写入者的首次建库。适用条件：合成旧服务。
        子功能：把原始行与外部核对记录分开固定。不适用条件：产生可用密钥或登录凭据。
        """
        placeholder = b"unread-sidecar-marker"
        self.put("_keys.json", placeholder)
        if lock is not None:
            self.put("_keys.json.lock", lock)
        audit = dict(
            tenant=self.old["tenant"], harness="trial-host", clearance="internal"
        )
        if unit is not None:
            audit["unit"] = unit
        self.fixture(
            header=dict(writer=self.old["actor"], harness="trial-host")
            | (header or {}),
            entry=audit | (entry or {}),
        )
        self.writer = dict(
            harness="trial-host",
            unit=unit,
            clearance="internal",
            key_file_sha256=sha(placeholder),
        )
        self.witness.update(format="legacy-origin/2", writer=self.writer)

    def test_secure_writer_readback_without_provenance_disclosure(self):
        """功能名：交付带身份的旧转述。适用条件：独立审批及首笔。
        子功能：复验、重放，检查转述和回执不含凭据或旧写入者。不适用条件：身份迁入。
        """
        self.secured()
        batch, report = self.check_plan()
        self.assertEqual(report["status"], "PLANNED")
        self.assertEqual(transfer(batch, "apply", batch.ticket)["written"], 1)
        fresh, _ = self.check_plan()
        self.assertEqual(transfer(fresh, "verify", batch.ticket)["written"], 0)
        self.assertEqual(transfer(fresh, "resume", batch.ticket)["written"], 0)
        hits = self.lookup("private-body-marker")
        self.assertEqual([h["origin"] for h in hits], ["retold"])
        observed = canonical([report, hits])
        for term in (
            "operator",
            "trial-host",
            "unread-sidecar-marker",
            self.writer["key_file_sha256"],
        ):
            self.assertNotIn(term, observed)
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"unread-sidecar-marker", path.read_bytes())

    def test_base_witness_still_holds_secured_nodes(self):
        """功能名：隔开两类见证。适用条件：原始写入者在场。子功能：拒绝旧格式套用。不适用条件：外推授权。"""
        self.secured()
        with self.assertRaises(Rejected):
            self.check_plan(format="legacy-origin/1")
        del self.witness["writer"]
        with self.assertRaises(Rejected):
            self.check_plan()
        batch, report = self.check_plan(format="legacy-origin/1")
        self.assertIsNone(batch)
        self.assertIn("unmapped", report["issues"])
        self.assertIn("absence_unconfirmed", report["issues"])

    def test_writer_declaration_changes(self):
        """功能名：拒绝单项不符。适用条件：固定清单。子功能：逐一更换来源声明。不适用条件：判断本人。"""
        self.secured()
        for change in (
            dict(unit=None),
            dict(unit="other"),
            dict(clearance="private"),
            dict(harness="other"),
            dict(key_file_sha256="1" * 64),
        ):
            with self.subTest(change=change):
                self.assertIsNone(self.check_plan(writer=self.writer | change)[0])
        for change in (
            dict(harness=None),
            dict(unit=False),
            dict(key_file_sha256="invalid"),
            dict(clearance="secret"),
            dict(extra=True),
        ):
            with self.subTest(change=change), self.assertRaises(Rejected):
                self.check_plan(writer=self.writer | change)
        with self.assertRaises(Rejected):
            self.check_plan(never_created=[])
        self.assertFalse(self.folder.exists())

    def test_wrong_header_writer(self):
        """功能名：检查最后写入人。适用条件：同号。子功能：拒绝与旧操作者矛盾的头部。不适用条件：代写人推断。"""
        self.secured(header=dict(writer="other"))
        self.assertIn("writer_mismatch", self.check_plan()[1]["issues"])

    def test_wrong_header_harness(self):
        """功能名：核对承载端。适用条件：空值。子功能：拒绝填补。不适用条件：改写历史。"""
        self.secured(header=dict(harness=None))
        self.assertIn("writer_mismatch", self.check_plan()[1]["issues"])

    def test_wrong_event_harness(self):
        """功能名：核对增写行。适用条件：头部见证相符。子功能：拒绝审计不符。不适用条件：信任调用者转述。"""
        self.secured(entry=dict(harness="elsewhere"))
        self.assertIn("writer_mismatch", self.check_plan()[1]["issues"])

    def test_undeclared_session(self):
        """功能名：拦截未归属会话。适用条件：三方同写占位。子功能：拒绝替代旧会话。不适用条件：身份恢复。"""
        self.old["session"] = "unattributed"
        self.secured(
            header=dict(session="unattributed"), entry=dict(session="unattributed")
        )
        self.assertIn("old_identity_defer", self.check_plan()[1]["issues"])

    def test_base_does_not_bind_a_placeholder(self):
        """功能名：核对旧见证。适用条件：审计、审批与表头都用占位。
        子功能：复现并阻断假匹配。不适用条件：代签身份。
        """
        self.old["session"] = "unattributed"
        self.fixture(
            header=dict(session="unattributed"), entry=dict(session="unattributed")
        )
        batch, report = self.check_plan()
        self.assertIsNone(batch)
        self.assertIn("old_identity_defer", report["issues"])
        self.assertFalse(self.folder.exists())

    def test_plugin_fallback_is_not_a_session(self):
        """功能名：核对宿主缺省归属。适用条件：旧写入者与外部见证都保留同一占位。
        子功能：审批和原件一致仍须暂缓。不适用条件：通过占位恢复旧会话。
        """
        self.old["session"] = "unassigned"
        self.secured(
            header=dict(session="unassigned"), entry=dict(session="unassigned")
        )
        batch, report = self.check_plan()
        self.assertIsNone(batch)
        self.assertEqual(report["issues"], {"old_identity_defer": 1})
        self.assertFalse(self.folder.exists())

    def test_aggregate_selector_is_not_a_session(self):
        """功能名：识别跨会话选择符。适用条件：来源审计和审批都用了星号。
        子功能：禁止将查询范围认成会话归属。不适用条件：修改旧工具的查询规则。
        """
        self.old["session"] = "*"
        self.fixture(header=dict(session="*"), entry=dict(session="*"))
        batch, report = self.check_plan()
        self.assertIsNone(batch)
        self.assertEqual(report["issues"], {"old_identity_defer": 1})
        self.assertFalse(self.folder.exists())

    def test_distinct_session_containing_label(self):
        """功能名：只拒绝完整保留字。适用条件：有独立证据的其他会话。
        子功能：验证以占位词开头的不同名称仍需按普通路径审查。不适用条件：单凭字面授予权限。
        """
        self.old["session"] = "unassigned-x"
        self.fixture(
            header=dict(session="unassigned-x"), entry=dict(session="unassigned-x")
        )
        batch, report = self.check_plan()
        self.assertIsNotNone(batch)
        self.assertEqual(report["status"], "PLANNED")
        self.assertFalse(self.folder.exists())

    def test_no_unit_in_audit(self):
        """功能名：核对无分工写入。适用条件：原始行无该键。子功能：与外部空声明对照。不适用条件：借用其他分工。"""
        self.secured(unit=None)
        self.assertIsNotNone(self.check_plan()[0])
        self.assertIsNone(self.check_plan(writer=self.writer | dict(unit="record"))[0])

    def test_missing_unit_and_null_are_different(self):
        """功能名：区分审计空值和缺键。适用条件：无分工声明。子功能：拒绝显式空值。不适用条件：猜测分工。"""
        self.secured(unit=None, entry=dict(unit=None))
        self.assertIn("writer_mismatch", self.check_plan()[1]["issues"])

    def test_keystore_needs_both_entries(self):
        """功能名：检查伴随文件完整性。适用条件：首次建库。子功能：锁缺失时停下。不适用条件：证明无人写入。"""
        self.secured(lock=None)
        self.assertIn("absence_unconfirmed", self.check_plan()[1]["issues"])

    def test_lock_with_bytes(self):
        """功能名：检查伴随锁。适用条件：非空。子功能：禁止按空锁略过。不适用条件：恢复旧锁。"""
        self.secured(lock=b"unfinished")
        self.assertIn("absence_unconfirmed", self.check_plan()[1]["issues"])

    def test_no_writer_lift_for_extra_field(self):
        """功能名：拒绝额外字段。适用条件：带身份原件。子功能：来源不豁免条件复核。不适用条件：解释新字段。"""
        self.secured(header=dict(received_at=998))
        self.assertIn("unmapped", self.check_plan()[1]["issues"])

    def test_absence_is_not_zero(self):
        """功能名：核准首批。适用条件：逐行见证。子功能：保留未创建记录和原件。不适用条件：历史补写。"""
        self.fixture()
        self.assertIsNone(prepare(*self.args)[0])
        self.assertIsNone(self.check_plan(never_created=[])[0])
        b, r = self.check_plan()
        self.assertEqual(r["witnessed_absences"], 4)
        self.assertEqual(len(r["history_gaps"]), 4)
        self.assertEqual(transfer(b, "apply", b.ticket)["written"], 1)
        self.assertEqual(len(self.lookup("private-body-marker")), 1)
        self.assertFalse((self.root / "_deletions.jsonl").exists())
        self.assertIsNone(self.check_plan(source=max(SOURCES))[0])

    def test_controls_cannot_override(self):
        """功能名：不覆盖原值。适用条件：表头和归属矛盾。子功能：空值和缺键分离。不适用条件：猜测归属。"""
        self.fixture(header=dict(owner=None))
        self.assertIsNone(self.check_plan()[0])
        self.row["missing"].remove("owner")
        self.assertIn("old_identity_defer", self.check_plan()[1]["issues"])

    def test_wrong_binding(self):
        """功能名：审批不可移用。适用条件：同原文。子功能：源行、执行者、版本和头核对。不适用条件：无凭据开通。"""
        self.fixture(entry=dict(actor="other"))
        self.assertIn("audit_origin", self.check_plan()[1]["issues"])
        for update in (
            dict(manifest="0" * 64),
            dict(approval="0" * 64),
            dict(source="bad"),
            dict(audit_check="unknown"),
            dict(never_created=["audit"]),
            dict(items=[self.row | dict(missing=["session"])]),
        ):
            with self.assertRaises(Rejected):
                self.check_plan(**update)
        self.row["add_line_sha256"] = "0" * 64
        self.assertIn("origin_line", self.check_plan()[1]["issues"])

    def test_wrong_pointer(self):
        """功能名：不能跨过断链。适用条件：见证首条。子功能：与旧起点对照。不适用条件：代替验签。"""
        self.fixture(entry=dict(prev="another"))
        self.assertIn("absence_unconfirmed", self.check_plan()[1]["issues"])

    def test_other_event(self):
        """功能名：已有撤回不能声明首次空表。适用条件：批外日志。子功能：全域复查。不适用条件：补日志。"""
        self.fixture(tail=b'{"t":1010,"id":"else","op":"forget"}\n')
        self.assertIn("history_gaps", self.check_plan()[1]["issues"])

    def test_inbound_objection(self):
        """功能名：识别入向反对。适用条件：批次外有人质疑。子功能：从反向索引回查。不适用条件：自动判断正误。"""
        self.item()
        self.item(1, selected=False, edges=[dict(target="old-0", type="tension")])
        self.finish()
        self.assertIn("incoming_challenge", prepare(*self.args)[1]["issues"])

    def test_round_in(self):
        """功能名：微秒边界向内取整。适用条件：旧浮点秒。子功能：两端分别比较。不适用条件：推断时区。"""
        for v in (0, 0.0000001, 1000.9999999, 1797839826.1978483, 6500000010.000001):
            self.assertGreaterEqual(_at(v).timestamp(), v)
            self.assertLessEqual(_at(v, end=True).timestamp(), v)
        with self.assertRaises(Rejected):
            _at(1797839826000)
