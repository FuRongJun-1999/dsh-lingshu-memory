"""1.0 旧格式迁移回归。只构造临时文件，不接受真实资料路径。"""

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_managed_import import Trial
from test_managed_records import table
from lingshu.adapters import (
    issued_access,
    journal,
    originals,
    record_index,
    record_store,
)
from lingshu.adapters.records import Records
from lingshu.kernel import Change, Ledger, Note, Rejected
from lingshu.kernel.ledger import canonical, digest
from lingshu.studio.managed import ManagedStudio
from lingshu.studio.session import Session

NOW = datetime(2025, 12, 1, tzinfo=timezone.utc)
BODY = "# 目录\r\n前一版  \n新行 🙂\r\n"
SAID = "原话记录\r\n  尾部空格  "


def cli(home, kind, mode, *args, ok=True):
    """功能名：按实际命令重开独立进程。
    适用条件：已建立合成目录。
    子功能：核对退出码和脱敏结果。
    不适用条件：使用日常安装或真实配置。
    """
    p = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "lingshu",
            "originals",
            kind,
            mode,
            "--home",
            str(home),
            *args,
        ],
        capture_output=True,
        encoding="utf8",
        timeout=30,
    )
    if p.returncode != (0 if ok else 2):
        raise AssertionError(p.stderr)
    for word in ("目录", "尾部空格", "展览", "原话记录", str(home)):
        if word in p.stdout + p.stderr:
            raise AssertionError("命令泄露内容或路径")
    return json.loads(p.stdout if ok else p.stderr)


class PersonalMigration(unittest.TestCase):
    def setUp(self):
        """功能名：按发布版格式制作合成个人库。
        适用条件：本机隔离目录。
        子功能：写入旧版完整提交、原话、修正、撤回和关联文件。
        不适用条件：通过新格式反推预期。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.scope = journal.LOCAL_SCOPE
        self.path = self.home / "journal.json"
        self.trail = self.home / "search-activity.json"
        self.trail.write_bytes(b'{"activity":1}')
        old = Ledger(self.scope)
        note = Note("x", "diary", "message", "摘录", BODY, "原件", NOW, "x")
        self.first = Change("add", note=note, utterance=SAID)
        self.origin = old.head
        old, self.receipt = old.append(
            (self.first,), expected=old.head, token="first", known=NOW
        )
        revised = replace(note, id="y", source="y", body="修正后的内容")
        old, _ = old.append(
            (Change("correct", "x", revised),),
            expected=old.head,
            token="revise",
            known=NOW,
        )
        old, _ = old.append(
            (Change("withdraw", "y", utterance="撤销决定"),),
            expected=old.head,
            token="retire",
            known=NOW,
        )
        self.old = old.dump().encode()
        self.path.write_bytes(self.old)
        self.path.chmod(0o600)
        self.trail.chmod(0o600)
        self.ticket = sha256(self.old).hexdigest()

    def test_processes_roundtrip(self):
        """功能名：逐字比对跨进程升级。
        适用条件：先计划后提交。
        子功能：旧版可查、禁止混写、票据防漂移、复验和重试、原有令牌及撤回语义保留。
        不适用条件：从空目录恢复丢失的元数据。
        """
        store = journal.local_store(self.home)
        self.assertFalse(store.markdown)
        page = Session(store).summary()
        self.assertIn("旧格式", page["privacy_notice"])
        self.assertEqual(store.read().dump().encode(), self.old)
        with self.assertRaisesRegex(Rejected, "markdown_upgrade_required"):
            store.write((self.first,), expected=self.origin, token="first", known=NOW)
        plan = cli(self.home, "personal", "plan")
        self.assertEqual((plan["ticket"], plan["documents"]), (self.ticket, 4))
        self.assertFalse((self.home / "originals").exists())
        self.assertFalse((self.home / "journal.sqlite3").exists())
        for mode, code, ticket in (
            ("apply", "stale_snapshot", "0" * 64),
            ("verify", "incomplete", self.ticket),
        ):
            self.assertEqual(
                cli(self.home, "personal", mode, "--expect", ticket, ok=False)["error"],
                code,
            )
            self.assertEqual(self.path.read_bytes(), self.old)
        for mode, written in (("apply", 4), ("verify", 0), ("apply", 0)):
            result = cli(self.home, "personal", mode, "--expect", self.ticket)
            self.assertEqual(
                (result["ticket"], result["written"], result["status"]),
                (self.ticket, written, "MATCHED"),
            )
        self.assertEqual(store.read().dump().encode(), self.old)
        self.assertTrue(store.markdown)
        again = store.write(
            (self.first,), expected=self.origin, token="first", known=NOW
        )
        self.assertEqual((again.digest, again.duplicate), (self.receipt.digest, True))
        docs = [x.read_bytes() for x in (self.home / "originals").rglob("*.md")]
        self.assertEqual(len(docs), 4)
        self.assertTrue(any(raw.endswith(BODY.encode()) for raw in docs))
        self.assertTrue(any(raw.endswith(SAID.encode()) for raw in docs))
        with closing(sqlite3.connect(self.home / "journal.sqlite3")) as db:
            raw = b"".join(
                entry for (entry,) in db.execute("SELECT entry FROM batches")
            )
        for tag in ("尾部空格", "前一版", "修正后的内容", "撤销决定"):
            self.assertNotIn(tag.encode(), raw + self.path.read_bytes())
        self.assertEqual(self.trail.read_bytes(), b'{"activity":1}')
        self.path.write_bytes(self.old)
        with self.assertRaisesRegex(Rejected, "history_changed"):
            store.read()

    def test_abort_and_recheck(self):
        """功能名：检查首次建表及清单发布失败。
        适用条件：升级持有专用目录。
        子功能：旧文本仍可读，重试只命中完整文件，升级后损坏目录不能从缓存读出。
        不适用条件：保证硬件写回或自动清除中断残留。
        """
        store = journal.local_store(self.home)
        for module, name in ((originals, "_publish"), (journal, "atomic_write_text")):
            with patch.object(module, name, side_effect=OSError):
                with self.assertRaises((Rejected, OSError)):
                    store.migrate("apply", self.ticket)
            self.assertEqual(self.path.read_bytes(), self.old)
            self.assertEqual(
                journal.local_store(self.home).read().dump().encode(), self.old
            )
        store.migrate("apply", self.ticket)
        with closing(sqlite3.connect(self.home / "journal.sqlite3")) as db:
            db.execute("UPDATE batches SET entry=zeroblob(length(entry))")
            db.commit()
        with self.assertRaisesRegex(Rejected, "integrity"):
            store.read()
        with self.assertRaises(Rejected):
            store.migrate("verify", self.ticket)

    def test_mixed_root_cannot_initialize(self):
        """功能名：避免两类资料共用原件根目录。
        适用条件：另一类库已经存在。
        子功能：两种初始化顺序都必须停止。
        不适用条件：拆分已发生的混合资料。
        """
        with self.assertRaisesRegex(Rejected, "occupied"):
            record_store._create_vault(self.home, "demo")
        self.assertFalse((self.home / "managed.sqlite3").exists())
        new = self.home / "managed"
        new.mkdir(mode=0o700)
        record_store._create_vault(new, "demo")
        with self.assertRaisesRegex(Rejected, "managed_workspace"):
            journal.FileStore(new, self.scope, create=True)
        self.assertFalse((new / "journal.json").exists())

    def test_bulk_recheck_and_incomplete_backup(self):
        """功能名：验证多组文件和缺少目录的备份。
        适用条件：同一批次超过一次读写分组。
        子功能：发现靠后文件中的单字节变化和缺失元数据。
        不适用条件：验证真实长时间负载。
        """
        store = journal.local_store(self.home)
        store.migrate("apply", self.ticket)
        changes = tuple(
            Change("add", note=replace(self.first.note, id=f"n-{i}", source=f"n-{i}"))
            for i in range(137)
        )
        store.write(changes, expected=store.read().head, known=NOW, token="bulk")
        self.assertEqual(len(store.read().commits), 4)
        path = next(
            p
            for p in (self.home / "originals").rglob("*.md")
            if b'"n-136"' in p.read_bytes()
        )
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + b"?")
        with self.assertRaisesRegex(Rejected, "integrity"):
            store.read()
        path.write_bytes(raw)
        self.assertEqual(store.read().head, journal.local_store(self.home).read().head)
        with closing(sqlite3.connect(self.home / "journal.sqlite3")) as db:
            db.execute("DROP TABLE workspace")
            db.commit()
        for call in (store.read, lambda: journal.local_store(self.home)):
            with self.assertRaisesRegex(Rejected, "integrity"):
                call()

    def test_bad_old_scope_empty_and_missing(self):
        """功能名：区分空库、损坏资料与错误范围。
        适用条件：未升级个人账本。
        子功能：不修复损坏、不根据文件自选范围，空库升级后可正常追加。
        不适用条件：强制转换其他格式。
        """
        missing = self.home / "absent"
        cli(missing, "personal", "plan", ok=False)
        self.assertFalse(missing.exists())
        self.assertEqual(
            cli(self.home, "personal", "plan", "--owner", "other", ok=False)["error"],
            "scope",
        )
        self.path.write_bytes(self.old[:-3])
        with self.assertRaises(Rejected):
            journal.local_store(self.home)
        self.path.write_bytes(Ledger(self.scope).dump().encode())
        store = journal.local_store(self.home)
        report = store.migrate("plan")
        store.migrate("apply", report["ticket"])
        store.write((self.first,), expected=self.origin, token="first", known=NOW)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            store.migrate("verify", report["ticket"])
        self.assertEqual(
            journal.local_store(self.home).read().head, self.receipt.digest
        )


def inline(home, base):
    """功能名：构造内联旧格式副本。
    适用条件：临时库已经历一组业务操作。
    子功能：独立按旧事件版号还原每份内联字节，移除后加的状态索引以模拟首次发布包。
    不适用条件：生产降级、复制外部用户文件、认证来源。
    """
    with closing(sqlite3.connect(home / record_store.FILE)) as db:
        rows = db.execute(
            "SELECT seq,entry,identity,version FROM revisions JOIN records USING(id)"
        ).fetchall()
        for seq, entry, identity, version in rows:
            obj = json.loads(entry)
            ident = json.loads(identity)
            del obj["projection"]
            pointer = obj["content"]
            if pointer is None:
                obj["content"] = ""
            else:
                key = pointer["md"]
                doc = next((home / "originals").rglob(key + ".md")).read_bytes()
                obj["content"] = doc[pointer["start"] :].decode("utf8")
                if obj["action"] == "import":
                    db.execute(
                        "UPDATE records SET original=? WHERE id=?", (doc, ident["id"])
                    )
            if digest([ident, obj]) != version:
                raise AssertionError("旧格式版号不一致")
            db.execute(
                "UPDATE revisions SET entry=? WHERE seq=?", (canonical(obj), seq)
            )
        db.execute("UPDATE vault SET format='lingshu-managed/1'")
        db.execute("DROP INDEX by_state")
        db.execute("ALTER TABLE revisions DROP COLUMN state")
        db.execute("DROP TABLE IF EXISTS record_terms_v1")
        db.commit()
    (home / "originals").rename(base / "control")


class ManagedMigration(Trial):
    def setUp(self):
        """功能名：组合迁入、核验、修订与撤回。
        适用条件：旧格式合成受管库。
        子功能：保留迁入来源、发布单、回执和多位读者的对照。
        不适用条件：真实人员或旧插件授权。
        """
        super().setUp()
        self.node("previous")
        plan, _ = self.plan()
        plan.execute("apply")
        self.rid = next(iter(self.originals))
        row = self.peer.get(self.rid)
        self.before = self.peer.original(self.rid)
        info = dict(id=self.rid, scope="project:P")
        checked = self.judge.submit(
            "verify",
            **info,
            expected=row["version"],
            token="v",
            basis="核对",
            evidence="notice",
        )
        self.edit = dict(
            **info, token="e", expected=checked["version"], title="修订", content=BODY
        )
        self.latest = self.account.submit("edit", **self.edit)
        added = self.account.submit(
            "add",
            token="new",
            part="diary",
            scope="project:P",
            title="风",
            content="散步",
        )
        self.closed = added["id"]
        self.account.submit(
            "withdraw",
            id=self.closed,
            scope="project:P",
            token="gone",
            expected=added["version"],
        )
        self.history = self.peer.history(self.rid)
        self.policy = issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        self.admin = Records(self.home, "home", "owner", "a")
        self.reader = Records(self.home, "home", "peer", "b")
        self.other = Records(self.home, "home", "owner", "e")
        self.args = ("--account", "home", "--subject", "owner", "--session", "a")
        inline(self.home, self.lab)

    def test_upgrade_keeps_identity_and_receipts(self):
        """功能名：验证内联库显式升级。
        适用条件：含有已核旧版、未核新版和已撤回记忆。
        子功能：检查原始字节、隔离、版号、迁入批次、修复旧索引、回执与错误重放。
        不适用条件：绕过维护授权、从索引恢复缺件。
        """
        self.assertEqual(self.reader.history(self.rid), self.history)
        page = ManagedStudio(self.admin)._invoke("list", {})
        self.assertFalse(page["markdown"])
        self.assertEqual(page["scopes"]["project:P"], [])
        with self.assertRaisesRegex(Rejected, "markdown_upgrade_required"):
            self.admin.submit("edit", **self.edit)
        with self.assertRaisesRegex(Rejected, "maintenance"):
            record_index.migrate(self.reader, "plan")
        plan = cli(self.home, "managed", "plan", *self.args)
        self.assertFalse(plan["markdown"])
        self.assertEqual(
            (
                plan["records"],
                plan["documents"],
                plan["revisions"],
                plan["imports"],
                plan["batches"],
            ),
            (2, 3, 5, 1, 1),
        )
        self.assertFalse((self.home / "originals").exists())
        with self.assertRaisesRegex(Rejected, "incomplete"):
            record_index.migrate(self.admin, "verify", plan["ticket"])
        for mode, n in (("apply", 3), ("verify", 0), ("apply", 0)):
            result = cli(
                self.home, "managed", mode, *self.args, "--expect", plan["ticket"]
            )
            self.assertEqual(
                (result["status"], result["written"], result["ticket"]),
                ("MATCHED", n, plan["ticket"]),
            )
        self.assertEqual(self.reader.history(self.rid), self.history)
        self.assertEqual(
            self.reader.original(self.rid),
            dict(self.before, version=self.latest["version"]),
        )
        page = ManagedStudio(self.admin)._invoke("list", {})
        self.assertTrue(page["markdown"])
        self.assertIn("write", page["scopes"]["project:P"])
        self.assertEqual(self.reader.get(self.rid)["content"], BODY)
        self.assertFalse(self.reader.search(verification="verified")["hits"])
        self.assertFalse(self.other.search()["hits"])
        with self.assertRaises(Rejected):
            self.other.get(self.rid)
        with self.assertRaises(Rejected):
            self.reader.get(self.closed)
        self.assertTrue(self.admin.submit("edit", **self.edit)["duplicate"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.admin.submit("edit", **dict(self.edit, content="替换"))
        self.assertEqual(record_index.maintain(self.admin)["status"], "OK")

    def test_abort_is_atomic_and_resume_is_checked(self):
        """功能名：在换版后、提交前模拟中断。
        适用条件：整户维护。
        子功能：旧库保持可读，残留文件被改动时拒绝覆盖，一致后才能重试。
        不适用条件：据此承诺真实断电恢复。
        """
        ticket = record_index.migrate(self.admin, "plan")["ticket"]
        with patch.object(record_index.record_terms, "rebuild", side_effect=OSError):
            with self.assertRaises(OSError):
                record_index.migrate(self.admin, "apply", ticket)
        self.assertEqual(self.reader.history(self.rid), self.history)
        self.assertEqual(record_index.migrate(self.admin, "plan")["markdown"], False)
        path = next((self.home / "originals").rglob("*.md"))
        raw = path.read_bytes()
        path.write_bytes(raw + b"!")
        with self.assertRaises(Rejected):
            record_index.migrate(self.admin, "apply", ticket)
        self.assertEqual(path.read_bytes(), raw + b"!")
        path.write_bytes(raw)
        record_index.migrate(self.admin, "apply", ticket)
        self.assertEqual(self.reader.history(self.rid), self.history)

    def test_revision_and_receipt_drift(self):
        """功能名：核对签发与回执是否仍是预演时的版本。
        适用条件：升级尚未开始。
        子功能：签发变化使原授权失效，独立回执漂移使预演失效，旧文件保持未升级。
        不适用条件：恢复未知版本或授权。
        """
        ticket = record_index.migrate(self.admin, "plan")["ticket"]
        issued_access.issue(
            self.home, table(revision=3, maintainers=["a"]), expected=self.policy.stamp
        )
        with self.assertRaises(Rejected):
            record_index.migrate(self.admin, "apply", ticket)
        admin = Records(self.home, "home", "owner", "a")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            record_index.migrate(admin, "apply", ticket)
        ticket = record_index.migrate(admin, "plan")["ticket"]
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("UPDATE receipts SET fingerprint=?", ("a" * 64,))
            db.commit()
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            record_index.migrate(admin, "apply", ticket)
        self.assertFalse((self.home / "originals").exists())
