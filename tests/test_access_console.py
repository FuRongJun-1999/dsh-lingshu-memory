"""本机授权台只在临时合成账户上验收。"""

import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from lingshu.__main__ import parser, run
from lingshu.adapters import dsh_binding, issued_access, record_store
from lingshu.adapters.local_authority import LocalAuthority, finish
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import canonical, loads
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel
from lingshu.studio.access import AccessConsole
from lingshu.studio.server import access_server


def draft():
    """功能名：生成两人一机合成场景。适用条件：独立账户。
    子功能：人类持有人、AI 记忆主体及受托设计者分别登记。不适用条件：生产身份样例。
    """
    return dict(
        rows=[
            dict(
                session="work",
                subject="atlas",
                subject_kind="ai",
                operator="mira",
                operator_kind="designer",
                maintain=False,
                grants={"session:work": [], "self:atlas": [], "project:P": ["write"]},
            ),
            dict(
                session="audit",
                subject="lin",
                subject_kind="human",
                operator="lin",
                operator_kind="human",
                maintain=True,
                grants={"session:audit": ["write"], "project:P": ["review", "import"]},
            ),
            dict(
                session="read",
                subject="atlas",
                subject_kind="ai",
                operator="atlas",
                operator_kind="ai",
                maintain=False,
                grants={"session:read": [], "self:atlas": []},
            ),
        ],
        retire=[],
    )


class ConsoleTests(TestCase):
    def setUp(self):
        """功能名：启动隔离账户。适用条件：每个测试各用空目录。
        子功能：独立文件、可推进时钟及捕获终端。不适用条件：修改真实配置。
        """
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name).resolve() / "account"
        self.home.mkdir()
        self.key = self.home.parent / "owner.key"
        self.now, self.notes = 0, []
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key, mode="new")
        self.console = AccessConsole(
            self.auth, self.notes.append, clock=lambda: self.now
        )

    def ask(self, op, error=None, **fields):
        """功能名：以网页协议调用。适用条件：当前合成终端。
        子功能：核对固定拒绝码和成功内容。不适用条件：不模拟本机裁决。
        """
        reason, payload = self.console.request_json(
            canonical(dict(op=op, **fields)).encode()
        )
        self.assertEqual(reason, error)
        if reason is None:
            return loads(payload)
        self.assertFalse(payload)

    def plan(self, data=None):
        """功能名：送审一份草案。适用条件：权限版本未过期。
        子功能：提交服务器提案编号，不带额外数据。不适用条件：替终端自动批准。
        """
        preview = self.ask(
            "preview", draft=data or draft(), stamp=self.ask("state")["stamp"]
        )
        self.ask("submit", ticket=preview["ticket"])
        return preview

    def approve(self, data=None):
        """功能名：模拟持有人核对后批准。适用条件：测试专用终端。
        子功能：核对签发摘要与预览及回执一致。不适用条件：证明人类认证。
        """
        plan = self.plan(data)
        result = self.console.decide("approve " + plan["ticket"])
        self.assertEqual(result["stamp"], plan["stamp"])
        self.assertEqual(result, self.ask("result", ticket=plan["ticket"]))
        return plan

    def test_only_terminal_approval_once(self):
        """功能名：核对唯一裁决权。适用条件：准备首次登记。
        子功能：浏览器、错误编号、改表、取消、拒绝和重放均不签发。不适用条件：系统账户隔离。
        """
        first = self.ask("preview", stamp=None, draft=draft())
        ticket = first["ticket"]
        with self.assertRaisesRegex(Rejected, "no_request"):
            self.console.decide("approve " + ticket)
        self.ask("submit", "invalid", ticket=ticket, account="other")
        self.ask("cancel", ticket=ticket)
        ticket = self.plan()["ticket"]
        for op in ("issue", "approve", "decide", "publish", "bind", "managed"):
            self.ask(op, "invalid", ticket=ticket)
        self.ask("submit", "pending", ticket=ticket)
        self.ask("submit", "invalid", ticket=ticket, draft=draft())
        with self.assertRaisesRegex(Rejected, "confirmation"):
            self.console.decide("approve different")
        for text in (
            "lin",
            "mira",
            "atlas",
            "project:P",
            "写入",
            "核准",
            "迁入",
            "维护索引",
        ):
            self.assertIn(text, self.notes[-1])
        self.assertEqual("denied", self.console.decide("deny " + ticket)["status"])
        self.assertFalse(self.key.exists())
        self.assertFalse((self.home / issued_access.HEAD).exists())
        self.assertFalse(record_store.path_for(self.home).exists())
        approved = self.approve()
        with self.assertRaises(Rejected):
            self.console.decide("approve " + approved["ticket"])
        self.ask("preview", "unchanged", draft=draft(), stamp=approved["stamp"])
        self.assertEqual(self.ask("state")["revision"], 1)

    def test_expiry_lock_and_no_replays(self):
        """功能名：限制确认时间。适用条件：同一台终端。
        子功能：提案超时、换案、旧号、手工锁定与到点自动锁定。不适用条件：系统锁屏。
        """
        first = self.plan()["ticket"]
        self.now = 120
        self.assertEqual(self.ask("result", ticket=first)["status"], "expired")
        self.plan()
        with self.assertRaises(Rejected):
            self.console.decide("approve " + first)
        self.now = 900
        self.ask("state", "locked")
        self.console = AccessConsole(self.auth, self.notes.append)
        self.ask("lock")
        self.ask("state", "locked")
        self.assertFalse(self.key.exists())

    def test_subject_delegate_and_review(self):
        """功能名：区分代写与复核。适用条件：独立的项目、主体和会话授权。
        子功能：核对实际操作者、可见性、审阅与主动读取，禁止冒用人类操作权。不适用条件：旧接口同名兼容。
        """
        self.approve()
        channel = RecordChannel(
            self.home, "work", "demo", "atlas", "project:P", writable=True
        )
        receipt = channel.call(
            "memory_write",
            dict(token="one", part="library", title="计划", content="明日检查"),
        )["receipt"]
        rid = receipt["id"]
        self.assertEqual(channel.call("memory_recall", {"query": "计划"})["hits"], [])
        record = Records(self.home, "demo", "lin", "audit")
        value = record.get(rid)
        self.assertEqual(
            (value["subject"], value["operator"], value["operator_kind"]),
            ("atlas", "mira", "designer"),
        )
        self.assertEqual("unverified", value["verification"])
        action = dict(
            scope="project:P",
            id=rid,
            token="two",
            expected=receipt["version"],
            basis="核对",
            evidence="e-1",
        )
        with self.assertRaises(Rejected):
            channel.store.submit("verify", **action)
        with self.assertRaises(Rejected):
            Records(self.home, "demo", "atlas", "read").get(rid)
        with self.assertRaises(Rejected):
            Records(self.home, "demo", "mira", "work")
        with self.assertRaises(Rejected):
            Records(self.home, "demo", "atlas", "other")
        with self.assertRaisesRegex(Rejected, "human_operator"):
            RecordChannel(
                self.home, "audit", "demo", "lin", "session:audit", writable=True
            )
        with self.assertRaisesRegex(Rejected, "human_operator"):
            dsh_binding.prepare(
                self.key.with_suffix(".bind"),
                home=self.home,
                account="demo",
                subject="lin",
                session="audit",
                scope="session:audit",
                write=True,
            )
        record.submit("verify", **action)
        self.assertEqual(
            channel.call("memory_recall", {"query": "计划"})["hits"][0]["verification"],
            "verified",
        )
        self.assertEqual([r["operator"] for r in record.history(rid)], ["lin", "mira"])
        self.assertEqual(record.get(rid)["review"]["reviewer"], "lin")
        reviewed = record.get(rid)
        self.assertEqual(
            (reviewed["subject"], reviewed["session_subject"]), ("atlas", "lin")
        )
        self.assertEqual({r["subject"] for r in record.history(rid)}, {"atlas"})
        self.assertEqual(record.history(rid)[0]["actor"], "lin")
        record.submit(
            "reopen",
            id=rid,
            scope="project:P",
            token="again",
            expected=reviewed["version"],
            basis="等待新证据",
        )
        self.assertEqual(record.get(rid)["subject"], "atlas")

    def test_enrollment_does_not_invent_old_subject(self):
        """功能名：不为历史补造归属。适用条件：登记持有人之前写入的项目记录。
        子功能：人工复核旧版不会把复核人误作记忆主体。不适用条件：推测旧作者的真实身份。
        """
        old = dict(
            account="demo",
            revision=1,
            status="current",
            sessions={"audit": "lin"},
            public=False,
            identities=[],
            projects={},
            shares={},
            withdrawn={},
            rights={"session:audit": {"write": ["audit"]}},
        )
        active = issued_access.issue(self.home, old, expected=None)
        record_store.initialize(self.home, expected=active.stamp)
        scope = "session:audit"
        receipt = Records(self.home, "demo", "lin", "audit").submit(
            "add",
            token="before",
            scope=scope,
            part="diary",
            title="旧稿",
            content="旧版材料",
        )
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key, mode="enroll")
        self.console = AccessConsole(self.auth, self.notes.append)
        row = self.ask("state")["rows"][0]
        row.update(subject_kind="human", operator="registrar", operator_kind="human")
        row["grants"][scope].append("review")
        self.approve(dict(rows=[row], retire=[]))
        account = Records(self.home, "demo", "lin", "audit")
        account.submit(
            "verify",
            token="review",
            scope=scope,
            id=receipt["id"],
            expected=receipt["version"],
            basis="现场比对",
            evidence="sheet-1",
        )
        checked = account.get(receipt["id"])
        self.assertIsNone(checked["subject"])
        self.assertEqual(
            (checked["session_subject"], checked["review"]["reviewer"]),
            ("lin", "registrar"),
        )
        self.assertNotIn("operator", account.history(receipt["id"])[1])

    def test_retired_rebind_and_first_audience(self):
        """功能名：撤权后复查。适用条件：持有人换版。
        子功能：旧连接、游标、绑定、越界扩员和编号复用均拒绝。不适用条件：真实 DSH 切换。
        """
        plan = self.approve()
        channel = RecordChannel(
            self.home, "work", "demo", "atlas", "project:P", writable=True
        )
        binding = self.home.parent / "granted.lsbind"
        dsh_binding.prepare(
            binding,
            home=self.home,
            account="demo",
            subject="atlas",
            session="work",
            scope="project:P",
            write=True,
        )
        for n in range(7):
            channel.call(
                "memory_write",
                dict(token=str(n), part="library", title="计划", content="测试"),
            )
        page = channel.call("memory_read", {"query": "计划"})
        data = draft()
        data["rows"][2]["grants"]["project:P"] = []
        self.ask("preview", "audience", stamp=plan["stamp"], draft=data)
        data = draft()
        data["rows"].pop(0)
        self.ask("preview", "retire_required", stamp=plan["stamp"], draft=data)
        data["retire"] = ["work"]
        current = self.approve(data)
        self.assertIn("永久停用", self.notes[-1])
        self.ask("preview", "session_reuse", stamp=current["stamp"], draft=draft())
        self.ask("preview", "stale_access", stamp=plan["stamp"], draft=draft())
        with self.assertRaises(Rejected):
            dsh_binding.descriptor(binding)
        with self.assertRaises(Rejected):
            channel.call("memory_next", {"cursor": page["cursor"]})
        with self.assertRaises(Rejected):
            channel.call("memory_get", {"id": page["hits"][0]["id"]})

    def test_operator_rights_and_self_consistency(self):
        """功能名：拒绝错误的角色和范围。适用条件：后端直接接收待编译草稿。
        子功能：核对人类保留权、同主体联动及只读会话。不适用条件：前端控件正确性。
        """
        for role in ("review", "import", "maintain"):
            item = draft()
            if role == "maintain":
                item["rows"][0][role] = True
            else:
                item["rows"][0]["grants"]["project:P"].append(role)
            self.ask("preview", "human_required", stamp=None, draft=item)
        item = draft()
        item["rows"][0].update(operator="lin")
        self.ask("preview", "kind_conflict", stamp=None, draft=item)
        item = draft()
        del item["rows"][0]["grants"]["self:atlas"]
        self.ask("preview", "self_scope", stamp=None, draft=item)
        del item["rows"][2]["grants"]["self:atlas"]
        self.approve(item)
        plan = self.approve()
        self.assertEqual([r["session"] for r in plan["changes"]], ["read", "work"])
        item = draft()
        item["rows"][0]["operator"] = "other"
        self.ask("preview", "operator_change", stamp=plan["stamp"], draft=item)
        self.assertEqual(
            Records(self.home, "demo", "atlas", "read").scopes()["self:atlas"], []
        )

    def test_no_role_downgrade_or_key_reassignment(self):
        """功能名：防止绕过登记。适用条件：持有人已登记，直接调用原 Python 接口。
        子功能：未交密钥、删掉治理字段、改持有人及换身份均拒绝。不适用条件：同机直接改文件。
        """
        self.approve()
        table, active = issued_access.authority(self.home)
        table["revision"] += 1
        protected = self.key.read_bytes()
        for bad_key in (None, b"x" * 32):
            with self.assertRaisesRegex(Rejected, "holder_key"):
                issued_access.issue(
                    self.home, table, expected=active.stamp, owner_key=bad_key
                )
        with self.assertRaisesRegex(Rejected, "holder"):
            changed = deepcopy(table)
            del changed["governance"]
            issued_access.issue(
                self.home, changed, expected=active.stamp, owner_key=protected
            )
        for replaced in ("holder", "kind"):
            changed = deepcopy(table)
            gov = changed["governance"]
            if replaced == "holder":
                gov["holder"] = "person"
                gov["principals"]["person"] = "human"
            else:
                gov["principals"]["mira"] = "human"
            with self.assertRaisesRegex(Rejected, "holder"):
                issued_access.issue(
                    self.home, changed, expected=active.stamp, owner_key=protected
                )
        self.assertEqual(self.auth.state()["stamp"], active.stamp)

    def test_enroll_existing_account_without_losing_withdrawals(self):
        """功能名：接管未分类旧账号。适用条件：已签发的合成旧账户。
        子功能：保持旁文件和撤回、公共设置、历史上限，明确分类后才允许接管。不适用条件：接管真实会话。
        """
        denied = [f"retired-item-{index:06}" for index in range(50000)]
        base = dict(
            account="demo",
            status="current",
            revision=1,
            identities=[],
            public=True,
            sessions={"audit": "lin"},
            projects={},
            shares={"journal": ["audit"]},
            withdrawn={"public": denied},
            rights={"shared:journal": {"review": ["audit"]}},
            maintainers=["audit"],
        )
        policy = issued_access.issue(self.home, base, expected=None)
        self.assertTrue(policy.capacity["side_file"])
        record_store.initialize(self.home, expected=policy.stamp)
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key, mode="enroll")
        self.console = AccessConsole(self.auth, self.notes.append)
        state = self.ask("state")
        self.assertEqual(state["withdrawals"], len(denied))
        self.assertNotIn(denied[0], canonical(state))
        self.assertEqual(state["rows"][0]["operator"], "")
        data = dict(rows=state["rows"], retire=[])
        self.ask("preview", "principal", draft=data, stamp=policy.stamp)
        data["rows"][0].update(
            subject_kind="human", operator="lin", operator_kind="human"
        )
        self.approve(data)
        current, active = issued_access.authority(self.home)
        for name in (
            "account",
            "public",
            "shares",
            "withdrawn",
            "maintainers",
            "rights",
        ):
            self.assertEqual(current[name], base[name])
        self.assertEqual(active.ceilings, policy.ceilings)
        self.assertNotIn(denied[0], self.notes[-1])
        self.assertNotIn(
            hashlib.sha256(self.key.read_bytes()).hexdigest(),
            canonical(self.ask("state")),
        )
        with self.assertRaisesRegex(Rejected, "already_enrolled"):
            LocalAuthority(
                self.home, "demo", "lin", self.key.with_suffix(".new"), mode="enroll"
            )

    def test_independent_account_files_and_recheck(self):
        """功能名：核对密钥位置和不可替换性。适用条件：临时账户与单独密钥文件。
        子功能：拒绝目录内、错误账户、错误持有人、覆盖及中途换钥。不适用条件：远程身份认证。
        """
        with self.assertRaisesRegex(Rejected, "key_path"):
            LocalAuthority(self.home, "demo", "lin", self.home / "key", mode="new")
        self.approve()
        with self.assertRaisesRegex(Rejected, "key_exists"):
            LocalAuthority(self.home, "demo", "lin", self.key, mode="enroll")
        with self.assertRaisesRegex(Rejected, "account"):
            LocalAuthority(self.home, "other", "lin", self.key)
        with self.assertRaisesRegex(Rejected, "holder"):
            LocalAuthority(self.home, "demo", "other", self.key)
        if os.name == "posix":
            self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
            self.key.chmod(0o644)
            with self.assertRaisesRegex(Rejected, "holder_key"):
                LocalAuthority(self.home, "demo", "lin", self.key)
            self.key.chmod(0o600)
        item = draft()
        item["rows"][0]["grants"]["project:P"] = []
        ticket = self.plan(item)["ticket"]
        self.key.write_bytes(b"x" * 32)
        with self.assertRaisesRegex(Rejected, "holder_key"):
            self.console.decide("approve " + ticket)
        self.assertEqual(issued_access.load_policy(self.home).revision, 1)
        self.ask("state", "holder_key")

    def test_concurrent_issuers_and_staging(self):
        """功能名：复验并发换版。适用条件：两个具备正确密钥的终端或有暂存批次。
        子功能：旧提案不得覆盖后来版本，迁入期间拒绝普通换版。不适用条件：替持有人解决迁入冲突。
        """
        first = self.approve()
        other = LocalAuthority(self.home, "demo", "lin", self.key)
        data = draft()
        data["rows"][0]["grants"]["project:P"] = []
        pending = self.plan(data)
        data["rows"][1]["maintain"] = False
        table, _ = other.preview(first["stamp"], data)
        other.confirm(table, first["stamp"])
        with self.assertRaisesRegex(Rejected, "stale_access"):
            self.console.decide("approve " + pending["ticket"])
        self.assertEqual(
            self.ask("result", ticket=pending["ticket"])["status"], "failed"
        )
        third = self.plan()
        with closing(sqlite3.connect(record_store.path_for(self.home))) as db:
            db.execute("INSERT INTO imports VALUES ('test','staging','{}',NULL)")
            db.commit()
        with self.assertRaisesRegex(Rejected, "import_pending"):
            self.console.decide("approve " + third["ticket"])
        self.assertEqual(self.ask("state")["revision"], 2)

    def test_two_approvals_racing_at_the_publication_lock(self):
        """功能名：核对进锁前被其他终端抢先签发的提案。适用条件：两案共用一个底稿。
        子功能：第一案生效，后一案收到换版提示，保留底层原请求重放。不适用条件：模拟多机写入。
        """
        first = self.approve()
        change = draft()
        change["rows"][0]["grants"]["project:P"] = []
        pending = self.plan(change)
        other = LocalAuthority(self.home, "demo", "lin", self.key)
        competing = draft()
        competing["rows"][1]["maintain"] = False
        table, winner = other.preview(first["stamp"], competing)
        publish = issued_access.issue

        def publish_first(*args, **kwargs):
            """功能名：控制签发顺序。适用条件：已完成锁外校验。
            子功能：先提交另一份真实底稿。不适用条件：跳过签发器或伪造返回码。
            """
            with patch.object(issued_access, "issue", publish):
                other.confirm(table, first["stamp"])
            return publish(*args, **kwargs)

        with patch.object(issued_access, "issue", publish_first):
            with self.assertRaisesRegex(Rejected, "stale_access"):
                self.console.decide("approve " + pending["ticket"])
        result = self.ask("result", ticket=pending["ticket"])
        self.assertEqual(
            (result["status"], result["reason"]), ("failed", "stale_access")
        )
        self.assertEqual(self.ask("state")["stamp"], winner["stamp"])
        self.assertNotEqual(winner["stamp"], pending["stamp"])
        replay = publish(
            self.home, table, expected=first["stamp"], owner_key=self.key.read_bytes()
        )
        self.assertEqual(replay.stamp, winner["stamp"])

    def test_key_created_before_first_header(self):
        """功能名：确认密钥已写但新头未发布时的处置。适用条件：新建和接管合成账户。
        子功能：原密钥不可覆盖，不能凭新钥补发，旧授权不变。另用新路径复验。
        不适用条件：丢失密钥、直接恢复损坏的历史或实际掉电。
        """
        for mode in ("new", "enroll"):
            with self.subTest(mode=mode):
                home = self.home / mode
                home.mkdir()
                key = self.home / (mode + ".key")
                head = home / issued_access.HEAD
                before = None
                if mode == "enroll":
                    table = dict(
                        account="demo",
                        status="current",
                        revision=1,
                        public=False,
                        identities=[],
                        projects={},
                        shares={},
                        sessions={},
                        withdrawn={},
                    )
                    policy = issued_access.issue(home, table, expected=None)
                    record_store.initialize(home, expected=policy.stamp)
                    before = policy.stamp
                auth = LocalAuthority(home, "demo", "lin", key, mode=mode)
                table, preview = auth.preview(before, draft())
                with (
                    patch.object(
                        issued_access, "atomic_write_text", side_effect=OSError
                    ),
                    self.assertRaises(OSError),
                ):
                    auth.confirm(table, before)
                self.assertTrue(key.is_file())
                self.assertEqual(head.exists(), mode == "enroll")
                with self.assertRaisesRegex(Rejected, "key_exists"):
                    LocalAuthority(home, "demo", "lin", key, mode=mode)
                with self.assertRaises(Rejected):
                    finish(home, "demo", "lin", key, preview["stamp"])
                if mode == "enroll":
                    self.assertEqual(issued_access.load_policy(home).stamp, before)
                else:
                    home = self.home / "fresh"
                    home.mkdir()
                retry = LocalAuthority(
                    home, "demo", "lin", key.with_suffix(".next"), mode=mode
                )
                request, approved = retry.preview(before, draft())
                self.assertEqual(
                    retry.confirm(request, before).stamp, approved["stamp"]
                )
                self.assertTrue(key.is_file())

    def test_recover_only_the_approved_receipt(self):
        """功能名：在回执写入前中断。适用条件：首版和换版均有批准时的摘要。
        子功能：错误摘要、错误密钥、重复恢复均拒绝，只补同一版的回执。不适用条件：磁盘掉电或文件修复。
        """
        save = issued_access.atomic_write_text

        def fail_receipt(path, *args, **kwargs):
            """功能名：模拟回执写入失败。适用条件：合成审批。
            子功能：允许完整头落盘。不适用条件：改写原审批内容。
            """
            if path.name == issued_access.TABLE:
                raise OSError
            save(path, *args, **kwargs)

        for revision in (1, 2):
            item = draft()
            if revision == 2:
                item["rows"][1]["maintain"] = False
            plan = self.plan(item)
            with (
                patch.object(
                    issued_access, "atomic_write_text", side_effect=fail_receipt
                ),
                self.assertRaises(OSError),
            ):
                self.console.decide("approve " + plan["ticket"])
            self.assertTrue(record_store.path_for(self.home).is_file())
            with self.assertRaises(Rejected):
                issued_access.load_policy(self.home)
            head = (self.home / issued_access.HEAD).read_bytes()
            wrong = self.home.parent / f"unrelated{revision}.key"
            wrong.touch(mode=0o600)
            wrong.write_bytes(b"w" * 32)
            with self.assertRaisesRegex(Rejected, "holder_key"):
                finish(self.home, "demo", "lin", wrong, plan["stamp"])
            with self.assertRaisesRegex(Rejected, "confirmation"):
                finish(self.home, "demo", "lin", self.key, "unconfirmed")
            current = finish(self.home, "demo", "lin", self.key, plan["stamp"])
            self.assertEqual(current.stamp, plan["stamp"])
            self.assertEqual((self.home / issued_access.HEAD).read_bytes(), head)
            with self.assertRaises(Rejected):
                finish(self.home, "demo", "lin", self.key, plan["stamp"])
            self.auth = LocalAuthority(self.home, "demo", "lin", self.key)
            self.console = AccessConsole(self.auth, self.notes.append)

    def test_strict_page_contract(self):
        """功能名：仅接收登记项。适用条件：持有人页面。
        子功能：拒绝伪造撤回、版次、持有人和额外字段，命令行拒绝管道输入。不适用条件：判断谁在操作键盘。
        """
        for bad in (
            "withdrawn",
            "governance",
            "holder",
            "account",
            "public",
            "revision",
        ):
            data = draft()
            data[bad] = {}
            self.ask("preview", "draft", draft=data, stamp=None)
        bad = draft()
        bad["rows"][0]["grants"]["session:audit"] = ["write"]
        self.ask("preview", "scope", draft=bad, stamp=None)
        self.assertEqual(
            self.console.request_json(b'{"op":"state","op":"state"}')[0], "json"
        )
        args = parser().parse_args(
            [
                "access",
                "--new",
                "--home",
                str(self.home),
                "--account",
                "demo",
                "--holder",
                "lin",
                "--key-file",
                str(self.key),
            ]
        )
        with (
            patch("sys.stdin.isatty", return_value=False),
            self.assertRaisesRegex(Rejected, "terminal_required"),
        ):
            run(args)

    def test_isolated_local_page(self):
        """功能名：隔离独立页面。适用条件：真实回环服务与合成授权。
        子功能：核对公开页面无令牌，工作台资源隔离，同源和会话标记缺一不可。不适用条件：跨机访问。
        """
        with access_server(self.console) as url:
            origin, secret = url.split("/#")

            def request(path, post=False, headers=None):
                """功能名：读取一次本地响应。适用条件：临时授权台。
                子功能：使用指定消息头并检查禁用缓存。不适用条件：向外部地址发送请求。
                """
                with closing(
                    HTTPConnection(origin.removeprefix("http://"), timeout=3)
                ) as conn:
                    conn.request(
                        "POST" if post else "GET",
                        path,
                        b'{"op":"state"}' if post else None,
                        headers or {},
                    )
                    reply = conn.getresponse()
                    self.assertEqual(reply.getheader("Cache-Control"), "no-store")
                    return reply.status, reply.read()

            for page in (
                "/",
                "/access.html",
                "/access.js",
                "/access-view.js",
                "/access.css",
                "/icons.js",
            ):
                status, body = request(page)
                self.assertEqual(status, 200)
                self.assertNotIn(secret.encode(), body)
            for path in (
                "/index.html",
                "/managed.html",
                "/app.js",
                "/read-access.head.json",
            ):
                self.assertEqual(request(path)[0], 404)
            headers = {
                "Content-Type": "application/json",
                "Origin": origin,
                "X-Lingshu": secret,
            }
            for missing in headers:
                self.assertEqual(
                    request(
                        "/api", True, {k: v for k, v in headers.items() if k != missing}
                    )[0],
                    403,
                )
            self.assertEqual(
                loads(request("/api", True, headers)[1])["account"], "demo"
            )
