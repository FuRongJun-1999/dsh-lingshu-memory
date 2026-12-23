"""用临时账户、孤立的合成副本和真实账本测试导入。"""

import hashlib
import unittest
import io
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from test_frozen_plan import Copy, markdown
from test_migration_access import authority
from lingshu.adapters import issued_access as access, import_receipt as receipts
from lingshu.adapters.journal import LOCAL_SCOPE, local_store
from lingshu.dsh_mcp import ManagedChannel, directory, scope_directory
from lingshu.import_run import transfer, rollback, status
from lingshu.kernel import Horizon, Change, Note, Engine, Rejected
from lingshu.kernel.ledger import Ledger, canonical, loads
from lingshu.legacy_import import main, prepare
from lingshu.plugins.legacy_fields import LOGS
from lingshu.plugins.legacy_authority import record_id
from lingshu.plugins.search import builtins


class SourceCopy(Copy):
    def setUp(self):
        """功能名：创建受管账户。适用条件：临时目录。子功能：分离会话和发布范围。不适用条件：真实宿主。"""
        super().setUp()
        self.home = self.lab / "home"
        self.home.mkdir(mode=0o700)
        for session in ("s", "t"):
            path = directory(self.home, session)
            path.mkdir(mode=0o700)
            local_store(path, create=True)
        self.policy = access.issue(self.home, authority(), expected=None)
        self.scope = "project:P"
        self.folder = scope_directory(self.home, "site", self.scope)
        self.old = dict(
            tenant="tenant",
            actor="operator",
            owner="source",
            session="c",
            workspace="W",
        )
        self.items = []
        self.events = []
        self.approval = self.lab / "approval"

    def item(self, i=0, *, body=None, selected=True, **extra):
        """功能名：现场合成原件和审计。适用条件：临时副本。子功能：允许独立改条件。不适用条件：真实规范生成。"""
        fm = dict(
            self.old,
            id="old-" + str(i),
            layer="knowledge",
            protected=False,
            importance=0.3,
            created_at=1000,
            lifecycle_state="active",
            sensitivity="internal",
            condition_space={
                "time_window": [900, 7000000000],
                "observation_position": "室内",
                "observation_tool": "温度计",
                "existence_constraint": "样品在场",
            },
            non_applicable_conditions=["室外"],
            edges=[],
            aliases=["云雀温度"],
            tags=["天气"],
            verification_state="verified",
            positive_evidence=3,
            negative_evidence=0,
        )
        fm.update(extra)
        body = body or f"第{i}组云雀合成读数。"
        raw = markdown(**fm).replace(b"private-body-marker", body.encode())
        self.put(f"{fm['layer']}/{i}.md", raw)
        if selected:
            self.items.append(dict(id=fm["id"], sha256=hashlib.sha256(raw).hexdigest()))
        self.events.append(
            dict(
                t=1005,
                id=fm["id"],
                op="add",
                layer=fm["layer"],
                actor=fm["actor"],
                session=fm["session"],
                role=fm.get("role"),
                payload_hash=hashlib.sha1(
                    body.encode(), usedforsecurity=False
                ).hexdigest()[:12],
            )
        )

    def finish(self, **logs):
        """功能名：冻结审批。适用条件：各表内容已知。子功能：单独固定授权摘要。不适用条件：从旧头授权。"""
        for path, group in LOGS.items():
            rows = logs.get(group, self.events if group == "audit" else [])
            self.put(path, b"".join((canonical(e) + "\n").encode() for e in rows))
        self.seal()
        binding = dict(
            old=self.old,
            account="site",
            subject="u",
            session="s",
            scope=self.scope,
            readers=["s"],
            stamp=self.policy.stamp,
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

    def approve(self):
        """功能名：写临时审批。适用条件：测试。子功能：取得审批文件摘要。不适用条件：实际签发。"""
        raw = canonical(self.approved).encode()
        self.approval.write_bytes(raw)
        self.args = (
            *self.inputs,
            self.home,
            self.approval,
            hashlib.sha256(raw).hexdigest(),
        )

    def batch(self, count=1):
        """功能名：准备一批。适用条件：合成文件。子功能：跨三层核对。不适用条件：多范围授权。"""
        for i in range(count):
            self.item(i, layer=("knowledge", "structural", "contextual")[i % 3])
        self.finish()
        batch, plan = prepare(*self.args)
        self.assertEqual(plan["status"], "PLANNED", plan)
        self.assertFalse(self.folder.exists())
        return batch

    def lookup(self, term="云雀", **options):
        """功能名：重开受管通道。适用条件：已签发合成身份。子功能：普通检索。不适用条件：静态读取。"""
        channel = ManagedChannel(
            self.home, "s", "site", "u", require_issued=True, **options
        )
        return channel.call("memory_read", dict(query=term))["hits"]


class Transfers(SourceCopy):
    def test_sidecar_identity_in_frozen_plan(self):
        """功能名：按完整冻结清单复核附件。适用条件：一项可迁原件与若干非当前文件。
        子功能：核对改名、身份、重复字段、空号和伴随件，排除无关附件，不写新库。
        不适用条件：不从附件恢复正文或授权。
        """
        self.item()
        self.put("trash/former.txt", markdown(id="old-0"))
        self.put("self/held.bak", markdown(id="old-0"))
        self.put("knowledge/file.MD.TMP", markdown(id="old-0"))
        self.put("trash/broken.txt", b'---\nid: "old-0"\nid: "other"\n---\n')
        self.put("structural/missing.txt", markdown(title="no id"))
        self.put("trash/img.bin", b"\x89PNG\r\n")
        self.finish()
        batch, report = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual(
            report["issues"],
            dict(
                archive_collision=2,
                identity_collision_or_unknown=1,
                archive_key_unknown=2,
            ),
        )
        self.assertEqual((report["status"], report["written"]), ("DEFER", 0))
        self.assertFalse(self.folder.exists())

    def test_unresolved_header_outside_node_directory(self):
        """功能名：冻结件目录外的编号缺口也要暂停旧导入。适用条件：旧头起始行明确。
        子功能：核对重复、未闭合、超出前缀和未分类 Markdown，独立保留同号判定。
        不适用条件：从正文分隔符认定副本、写入部分记录。
        """
        self.item()
        self.put("misc/conflict.txt", markdown(id="old-0"))
        self.put("misc/broken.txt", b'---\nid: "old-0"\nid: "other"\n---\n')
        self.put("misc/truncated.dat", b'\xef\xbb\xbf---\r\nid: "old-')
        self.put("misc/huge.bin", markdown(name="y" * 1024**2, id="old-0"))
        self.put("misc/unknown.md", b"---\n")
        self.put("misc/plain.txt", b'notes\n---\nid: "old-0"\n---\n')
        self.finish()
        batch, report = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual(report["written"], 0)
        self.assertEqual(
            report["issues"],
            dict(archive_collision=1, archive_key_unknown=4, unclassified_node=1),
        )
        self.assertFalse(self.folder.exists())

    def test_unrelated_attachments_allow_plan(self):
        """功能名：排除无关附件。适用条件：目录名含伴随件字样，附件内容无同号证据。
        子功能：目录片段不充当文件后缀，普通附件、其他编号不阻断预演。
        不适用条件：不允许把附件选为旧原件。
        """
        self.item()
        self.put("trash/docs.md.tmp.folder/notes.dat", b"plain")
        self.put("knowledge/readme.md.tmpl", b"plain template")
        self.put("self/photo.bin", b"\x89PNG\r\n")
        self.put("trash/sibling.txt", markdown(id="other"))
        self.finish()
        batch, report = prepare(*self.args)
        self.assertIsNotNone(batch)
        self.assertEqual(report["status"], "PLANNED")
        self.assertEqual(report["written"], 0)
        self.assertFalse(self.folder.exists())

    def test_round_trip(self):
        """功能名：小批全流程。适用条件：32 份合成件。子功能：查询、验收、续办、撤回。不适用条件：生产切换。"""
        b = self.batch(32)
        self.assertEqual(transfer(b, "apply", b.ticket)["written"], 32)
        for mode in ("apply", "resume", "verify"):
            rebased, info = prepare(*self.args)
            self.assertEqual(info["ticket"], b.ticket)
            self.assertEqual(transfer(rebased, mode, b.ticket)["written"], 0)
        log = local_store(self.folder).read()
        self.assertEqual(len(log.commits), 1)
        self.assertEqual(log.lookup("load-" + b.ticket)["status"], "committed")
        self.assertEqual(len(self.lookup()), 5)
        self.assertTrue(self.lookup(indexed=True))
        self.assertEqual(len(self.lookup("第8组")), 1)
        hit = self.lookup("第8组")[0]
        self.assertEqual(hit["part"], "diary")
        self.assertEqual(hit["origin"], "retold")
        self.assertIn("室外", hit["content"])
        self.assertNotIn("old-", canonical(hit))
        self.assertFalse(
            ManagedChannel(self.home, "t", "site", "v").call(
                "memory_read", dict(query="云雀")
            )["hits"]
        )
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["written"], 32)
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["written"], 0)
        self.assertFalse(self.lookup())
        self.assertEqual(len(local_store(self.folder).read().commits), 2)
        with self.assertRaises(Rejected):
            transfer(b, "resume", b.ticket)

    def test_grant_and_known_time(self):
        """功能名：分别核验当时和今天。适用条件：模拟撤权。子功能：原号、分页和换会话。不适用条件：真实认证。"""
        b = self.batch(7)
        transfer(b, "apply", b.ticket)
        reader = ManagedChannel(self.home, "s", "site", "u", require_issued=True)
        page = reader.call("memory_read", {"query": "云雀"})
        hit = page["hits"][0]
        self.assertEqual(reader.call("memory_get", dict(id=hit["id"]))["hits"], [hit])
        self.assertFalse(reader.call("memory_get", dict(id="old-1"))["hits"])
        self.assertEqual(
            len(reader.call("memory_next", {"cursor": page["cursor"]})["hits"]), 2
        )
        earlier = datetime.fromtimestamp(2000, timezone.utc).isoformat()
        now = datetime.now(timezone.utc).isoformat()

        def seen(at):
            """功能名：回到指定时点。适用条件：测试。子功能：固定生效日。不适用条件：补造历史。"""
            return reader.call(
                "memory_history", dict(query="云雀", valid_at=earlier, known_by=at)
            )["hits"]

        self.assertFalse(seen(earlier))
        self.assertTrue(seen(now))
        self.assertFalse(self.lookup(selection={}))
        only = record_id("tenant", "old-2")
        self.assertEqual(len(self.lookup(selection={self.scope: {only}})), 1)
        cursor = reader.call("memory_read", dict(query="云雀"))["cursor"]
        access.issue(
            self.home,
            authority(revision=2, withdrawn={self.scope: ["old-0"]}),
            expected=b.stamp,
        )
        with self.assertRaises(Rejected):
            reader.call("memory_next", {"cursor": cursor})
        self.assertFalse(reader.call("memory_get", dict(id=hit["id"]))["hits"])
        self.assertFalse(seen(now))
        self.assertFalse(self.lookup())
        with self.assertRaises(Rejected):
            transfer(b, "verify", b.ticket)
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["written"], 7)

    def test_unconfirmed_and_unrelated(self):
        """功能名：拒绝旧材料支撑新事实。适用条件：已有新写入。子功能：检查后写隔离和回退冲突。不适用条件：清除新库。"""
        b = self.batch()
        transfer(b, "apply", b.ticket)
        store = local_store(self.folder)
        engine = Engine(store, store.scope, builtins())
        old = store.read().commits[0].changes[0].note
        now = datetime.now(timezone.utc)
        claim = Note(
            "a",
            "library",
            "claim",
            "合成",
            "只有旧证明",
            "分类",
            now,
            "new",
            paths=((old.id,),),
        )
        extra = Note(
            "b",
            "library",
            "claim",
            "其他",
            "云雀复制材料",
            "分类",
            now,
            old.source,
            origin="retold",
            role="review",
            complete=False,
        )
        new = Note(
            "c", "library", "claim", "新件", "后续合法写入", "分类", now, "later"
        )
        engine.submit(
            tuple(Change("add", note=n) for n in (claim, extra, new)),
            expected=store.read().head,
            token="new",
            known=now,
        )
        view = engine.snapshot(Horizon(now, now))
        self.assertFalse(old.root)
        self.assertNotIn(old.id, view.readable())
        self.assertNotIn("a", view.positive)
        self.assertEqual(len(self.lookup()), 1)
        self.assertFalse(self.lookup("复制材料"))
        self.assertFalse(self.lookup("只有旧证明"))
        before = store.read().head
        observed = status(self.home, b.scope, b.ticket)
        self.assertEqual(observed["head"], before)
        self.assertEqual(observed["phase"], "later_writes")
        self.assertEqual(observed["later_actions"], {"add": 3})
        self.assertEqual(observed["later_commits"], 1)
        self.assertEqual(observed["imported"], 1)
        self.assertFalse(observed["undo_recorded"])
        with self.assertRaises(Rejected):
            rollback(self.home, b.scope, b.ticket)
        self.assertEqual(store.read().head, before)
        self.assertTrue(self.lookup("后续合法写入"))
        with self.assertRaises(Rejected):
            transfer(b, "verify", b.ticket)

    def test_interruption_after_commit(self):
        """功能名：提交后中断。适用条件：意图已持久化。子功能：关闭交付直到再次验证。不适用条件：掉电。"""
        b = self.batch()
        with (
            patch("lingshu.import_run._verify", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            transfer(b, "apply", b.ticket)
        self.assertEqual(len(local_store(self.folder).read().commits), 1)
        self.assertFalse(self.lookup())
        self.assertEqual(
            status(self.home, b.scope, b.ticket)["phase"], "pending_import_receipt"
        )
        with self.assertRaises(Rejected):
            transfer(b, "verify", b.ticket)
        self.assertEqual(transfer(b, "resume", b.ticket)["written"], 0)
        self.assertEqual(len(self.lookup()), 1)
        with (
            patch.object(receipts, "save", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            rollback(self.home, b.scope, b.ticket)
        self.assertFalse(self.lookup())
        self.assertEqual(
            status(self.home, b.scope, b.ticket)["phase"], "pending_rollback_receipt"
        )
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["written"], 0)

    def test_cancel_before_commit(self):
        """功能名：未提交先取消。适用条件：进程中断。子功能：空目标不可重启。不适用条件：用户自行清理。"""
        b = self.batch()
        with self.assertRaises(Rejected):
            transfer(b, "resume", b.ticket)
        with (
            patch("lingshu.import_run._write", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            transfer(b, "apply", b.ticket)
        with self.assertRaises(Rejected):
            rollback(self.home, b.scope, "0" * 64)
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["status"], "CANCELLED")
        self.assertEqual(rollback(self.home, b.scope, b.ticket)["status"], "CANCELLED")
        self.assertEqual(status(self.home, b.scope, b.ticket)["phase"], "cancelled")
        self.assertIsNone(prepare(*self.args)[0])
        with self.assertRaises(Rejected):
            transfer(b, "apply", b.ticket)
        self.assertFalse(self.folder.exists())

    def _interrupted_open(self):
        """功能名：还原空账初始化中断。适用条件：独立临时目录。
        子功能：真实意图和原子文件名，尚未提交。不适用条件：模拟存储掉电。
        """
        batch = self.batch(2)
        with (
            patch("lingshu.import_run._write", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            transfer(batch, "apply", batch.ticket)
        self.folder.mkdir(mode=0o700)
        (self.folder / "journal.lock").touch()
        return batch

    def test_empty_journal_before_replace(self):
        """功能名：接续空账替换前退出。适用条件：锁与完整空账本在场。
        子功能：只在原授权范围重建一次，保留临时文件。不适用条件：直接采纳临时数据。
        """
        b = self._interrupted_open()
        blank = Ledger(LOCAL_SCOPE).dump().encode()
        tmp = self.folder / "journal.json.b_0200cc.tmp"
        tmp.write_bytes(blank)
        self.assertEqual(status(self.home, b.scope, b.ticket)["phase"], "pending_write")
        self.assertFalse((self.folder / "journal.json").exists())
        self.assertEqual(transfer(b, "resume", b.ticket)["written"], 2)
        self.assertEqual(transfer(b, "resume", b.ticket)["written"], 0)
        self.assertEqual(status(self.home, b.scope, b.ticket)["phase"], "ready")
        self.assertEqual(tmp.read_bytes(), blank)
        self.assertEqual(len(local_store(self.folder).read().commits), 1)

    def test_partial_or_foreign_tmp(self):
        """功能名：拒绝陌生现场。适用条件：只有未决意图。
        子功能：截断、夹带额外字节和已有内容都不接管。不适用条件：清理现场。
        """
        b = self._interrupted_open()
        tmp = self.folder / "journal.json.b_0200cc.tmp"
        blank = Ledger(LOCAL_SCOPE).dump().encode()
        for raw in (blank[:-1], blank + b" ", b"another file"):
            tmp.write_bytes(raw)
            with self.assertRaises(Rejected):
                transfer(b, "resume", b.ticket)
            with self.assertRaises(Rejected):
                status(self.home, b.scope, b.ticket)
            self.assertEqual(tmp.read_bytes(), raw)
        tmp.write_bytes(blank)
        (self.folder / "foreign").write_bytes(blank)
        with self.assertRaises(Rejected):
            transfer(b, "resume", b.ticket)
        self.assertFalse((self.folder / "journal.json").exists())

    def test_old_receipt_without_undo(self):
        """功能名：拒绝把遗失账本报告为取消。适用条件：旧回执不能区分两种结案。
        子功能：查证和再次回退都保留阻断，不生成新文件。不适用条件：自动判定旧库已撤销。
        """
        b = self._interrupted_open()
        before = receipts.read(self.home, b.scope)
        old = replace(before, state="rolled_back")
        receipts.save(self.home, old)
        for action in (status, rollback):
            with self.assertRaises(Rejected):
                action(self.home, b.scope, b.ticket)
        self.assertEqual(receipts.read(self.home, b.scope), old)
        self.assertFalse((self.folder / "journal.json").exists())

    def test_status_command(self):
        """功能名：用预演令牌离线核对。适用条件：首批已撤回且有完整回执。
        子功能：不需访问旧库，不输出身份、令牌和旧号。不适用条件：出具可切换证明。
        """
        b = self.batch()
        transfer(b, "apply", b.ticket)
        rolled = rollback(self.home, b.scope, b.ticket)
        common = ["status", "--home", str(self.home), "--scope", b.scope, "--ticket"]
        for value, code in ((b.ticket, 0), ("a" * 64, 1)):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([*common, value]), code)
            reply = loads(out.getvalue())
            self.assertEqual(reply["activation"], "BLOCK")
            for material in ("old-0", "云雀", b.ticket, value, "site"):
                self.assertNotIn(material, out.getvalue())
            if code:
                self.assertEqual(reply["status"], "BLOCK")
            else:
                self.assertEqual(reply["phase"], "rolled_back")
                self.assertEqual(reply["head"], rolled["head"])
                self.assertEqual(reply["later_commits"], 0)
                self.assertTrue(reply["undo_recorded"])

    def test_capacity_diagnostics(self):
        """功能名：分别计量审批、导入和撤回空间。适用条件：尚未创建目标库。
        子功能：控制边界，确认每种不足均可定位且零写入。不适用条件：用分批绕过授权。
        """
        b = self.batch(2)
        _, size = b.predict(datetime.now(timezone.utc))
        for setting, limit, reason in (
            ("lingshu.plugins.legacy_intake.MAX_REQUEST", 1, "approval_capacity"),
            ("lingshu.import_run.MAX_BYTES", 1, "journal_capacity"),
            ("lingshu.import_run.MAX_BYTES", size + 10, "rollback_capacity"),
        ):
            with patch(setting, limit):
                batch, report = prepare(*self.args)
                self.assertIsNone(batch)
                self.assertEqual(report["status"], "DEFER")
                self.assertEqual(report["written"], 0)
                self.assertEqual(report["issues"], {reason: 1})
            self.assertIsNone(receipts.read(self.home, b.scope))
            self.assertFalse(self.folder.exists())

    def test_guard_inputs(self):
        """功能名：锁定范围和所有原件。适用条件：预演后换文件。子功能：拒绝暂缓与已有目录。不适用条件：目录接管。"""
        b = self.batch()
        with self.assertRaises(Rejected):
            transfer(b, "apply", "a" * 64)
        with self.assertRaises(Rejected):
            prepare(*self.inputs, self.root, *self.args[-2:])
        self.approved["binding"]["subject"] = "other"
        with self.assertRaises(Rejected):
            self.approval.write_bytes(canonical(self.approved).encode())
            prepare(*self.args)
        self.approve()
        self.assertIsNone(prepare(*self.args)[0])
        self.folder.mkdir()
        with self.assertRaises(Rejected):
            transfer(b, "apply", b.ticket)
        self.assertFalse(any(self.folder.iterdir()))
        path = self.root / "knowledge/0.md"
        path.write_bytes(path.read_bytes().replace("云雀".encode(), "棕熊".encode()))
        with self.assertRaises(Rejected):
            prepare(*self.args)

    def test_whole_batch_defer(self):
        """功能名：不挑好件偷跑。适用条件：同批有反证或未映射字段。子功能：保留各类理由。不适用条件：放宽身份。"""
        self.item()
        for i, props in enumerate(
            (
                dict(negative_evidence=2),
                dict(depends_on=["old-0"]),
                dict(protected=True),
                dict(sensitivity="secret"),
                dict(unexpected="none"),
                dict(doc_ref={}),
                dict(actor="other"),
                dict(merge_count=1),
                dict(lifecycle_state="merged"),
                dict(body="<!-- mdcg-enc:v1:synthetic -->"),
                dict(condition_space={}),
                dict(body="x" * 16001),
                dict(sensitivity="private"),
                dict(layer="self"),
            ),
            1,
        ):
            self.item(i, **props)
        self.finish()
        batch, out = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual((out["selected"], out["checked"], out["written"]), (15, 1, 0))
        self.assertFalse(self.folder.exists())
        for key in (
            "secret_hold",
            "conditions",
            "sealed_hold",
            "content",
            "unmapped",
            "old_identity_defer",
            "state",
            "merge",
        ):
            self.assertIn(key, out["issues"])
        self.assertNotIn("synthetic", canonical(out))

    def test_deleted_and_reused(self):
        """功能名：撤回和同号均不导入。适用条件：多层。子功能：识别原件冲突。不适用条件：跨域裁决。"""
        self.item()
        self.item(1)
        self.item(2, id="old-1", layer="structural", selected=False)
        self.item(3)
        self.events[-1]["payload_hash"] = "different"
        self.finish(deletion=[dict(t=1006, id="old-0")])
        batch, report = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual(
            report["issues"], {"history": 1, "duplicate_id": 1, "payload": 1}
        )

    def test_incomplete_history(self):
        """功能名：未知事件阻断整笔。适用条件：批外操作。子功能：检查退出状态和摘要。不适用条件：重建删失历史。"""
        self.item()
        self.events.append(dict(t=1006, id="other", op="unregistered"))
        self.finish()
        with redirect_stdout(io.StringIO()) as out:
            code = main(
                [
                    "dry-run",
                    "--home",
                    str(self.home),
                    "--root",
                    str(self.root),
                    "--manifest",
                    str(self.manifest),
                    "--digest",
                    self.inputs[-1],
                    "--approval",
                    str(self.approval),
                    "--approval-digest",
                    self.args[-1],
                ]
            )
        self.assertEqual(code, 2)
        self.assertEqual(loads(out.getvalue())["issues"]["history_gaps"], 1)
        self.assertNotIn("unregistered", out.getvalue())
        self.assertNotIn("云雀", out.getvalue())
        self.assertFalse(self.folder.exists())

    def test_wrong_audit_and_other_account(self):
        """功能名：拒绝不同来源的同文。适用条件：合成账户。子功能：旧角色、会话和新账户。不适用条件：手工裁决。"""
        for i in range(4):
            self.item(i, role="user")
        self.events[0]["actor"] = "somebody"
        self.events[1]["session"] = "different"
        self.events[2]["role"] = "assistant"
        self.events[3]["chain"] = "AUDIT_KNOWN_DEGRADED"
        self.finish()
        self.assertEqual(prepare(*self.args)[1]["issues"], {"audit_origin": 4})
        with self.assertRaises(Rejected):
            ManagedChannel(self.home, "s", "another", "u", require_issued=True)

    def test_origin_not_enough(self):
        """功能名：来源文字不授权。适用条件：合法账本缺回执。子功能：拒绝把人工复制内容当成迁移。不适用条件：新内容认证。"""
        b = self.batch()
        self.folder.mkdir(mode=0o700)
        store = local_store(self.folder, create=True)
        store.write(
            b.changes,
            expected=store.read().head,
            token="load-" + b.ticket,
            known=datetime.now(timezone.utc),
        )
        self.assertFalse(self.lookup())
        self.assertIsNone(prepare(*self.args)[0])


class CheckCopyExtension(unittest.TestCase):
    def test_renamed_copy_still_collides(self):
        """功能名：改扩展名不绕过同号暂缓。适用条件：留存/身份目录或伴随件。
        子功能：表头同号记碰撞，无关附件不阻断。不适用条件：按文件名授权。
        """
        import tempfile
        from collections import Counter
        from pathlib import Path

        from lingshu.adapters.frozen import Member
        from lingshu.legacy_import import _check_copy

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            members = []
            for name, body in (
                ("trash/x.txt", b'---\nid: "old-0"\n---\nbody\n'),
                ("knowledge/y.md.tmp", b'---\nid: "old-0"\n---\nbody\n'),
                ("trash/photo.bin", b"\x89PNG\r\n"),
            ):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                members.append(
                    Member(path, name, len(body), hashlib.sha256(body).hexdigest())
                )
            issues = Counter()
            _check_copy(members, {"old-0": "0" * 64}, issues)
            self.assertEqual(issues, {"archive_collision": 2})
