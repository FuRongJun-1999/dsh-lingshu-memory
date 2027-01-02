"""对合成换机包的拒绝、历史、过期和暂存边界进行本地回归。"""

from contextlib import closing
from copy import deepcopy
import hashlib
from io import BytesIO
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import backup_format
from lingshu.adapters import backup_package as package, backup_restore as restore, backup_seal as seal
from lingshu.adapters import backup_scratch as scratch, backup_places as places, renewal_data, identities
from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.adapters.instance_data import catalog
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class Rejection(TestCase):
    def setUp(self):
        """功能名：创建独立的备份试样。适用条件：仅本进程使用的两个目录。
        子功能：保留同名人物、关系、原件、已撤和仍有效的旧身份。不适用条件：不装载日常助手。
        """
        self.home = home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.user(home)
        self.store = store = open_instance(home / "source", create=True)
        self.owner = owner = Persona(store)
        owner.switch("full", 0)
        who = session({"lingshu/thread": "old"})
        first, second = [owner.agent("remember", dict(part="person", name="叶青", caption=c), source=who)["person_id"]
                         for c in ("合成一", "合成二")]
        note = owner.agent("remember", dict(title="季节", content="TEST-FROST", area="common"), source=who)
        self.link = owner.agent("remember", dict(part="relation", left=first, right=second,
                                label="合作", origin="observed", basis=[note["id"]]), source=who)["relation_id"]
        self.credentials = [identities.identity(store, task=s)["conversation"] for s in ("一", "二")]
        with catalog(store) as db:
            subject = identities.resolve(db, self.credentials[0])
        identities.revoke(store, subject.sid, subject.job)
        away = home / "other"
        away.mkdir()
        self.box, self.key = home / "move", away / "pair"
        self.before = renewal_data.stamp(store.path.parent)
        package.export(store, self.box, self.key)
        self.user(away)
        self.copy = home / "sample"
        plain = BytesIO()
        seal.unseal(self.box, plain, self.key)
        self.data = package.unpack(plain, "portable", self.copy)

    def user(self, home):
        """功能名：设置临时根。适用条件：仅本测试目录。
        子功能：Windows 和 POSIX 统一替换。不适用条件：不表示不同系统账户。
        """
        self.enterContext(patch.dict(os.environ, dict(HOME=str(home), LOCALAPPDATA=str(home), USERPROFILE=str(home))))

    def tearDown(self):
        """功能名：复核失败后的原件。适用条件：每个临时测试单独退出时。
        子功能：查本次暂存和旧库印记。不适用条件：不清理用户文件。
        """
        self.assertEqual(renewal_data.stamp(self.store.path.parent), self.before)
        self.assertFalse(scratch.abandoned())

    def test_history(self):
        """功能名：验证人物、关系和旧会话。适用条件：确认新机试恢复。
        子功能：原件、关系和原作者可读，新旧凭据失效。不适用条件：不以同名归并。
        """
        view = restore.Preview(self.box, self.key, owner_for=Persona)
        try:
            view.review()
            self.assertEqual((view.info["people"], view.info["relations"], view.info["sampled"]), (2, 1, 1))
            active = open_instance(view.activate())
        finally:
            view.close()
        self.assertIn(self.link, str(Persona(active).dashboard()) + str(active.read().dump()))
        with catalog(active) as db:
            for handle in self.credentials:
                with self.assertRaisesRegex(Rejected, "conversation"):
                    identities.resolve(db, handle)
            self.assertEqual(db.execute("SELECT count(1) FROM conversations WHERE id LIKE 'revoked.%'").fetchone(), (3,))

    def test_invalid_lists(self):
        """功能名：拒绝越界、设备、重名和未声明文件。适用条件：模拟标准解密成功之后。
        子功能：错误应在落盘前停止。不适用条件：不猜测外部内容来源。
        """
        for name in ("../diary/x", "/journal.json", "NUL", "c:/root", "//share/path", "journal.json:meta",
                     "originals/diary/00/" + "f" * 64 + ".md", "run.py", "profiles/user.json", "journal.JSON"):
            with self.subTest(name=name), self.assertRaises(Rejected):
                data = deepcopy(self.data)
                data["files"][name] = [1, "1" * 64]
                package.inspect(data, "portable")
        raw = package.canonical(self.data)
        for head in (b'{"kind":"portable",' + raw[1:], raw + b" ", b'{"type":NaN}', b"not json"):
            with self.assertRaises(Rejected):
                package.unpack(BytesIO(len(head).to_bytes(4, "big") + head), "portable", self.home / "new")
        self.assertFalse((self.home / "new").exists())
        data = deepcopy(self.data)
        data["files"]["journal.json"][0] = seal.MAX_ARCHIVE + 1
        with self.assertRaises(Rejected):
            package.inspect(data, "portable")
        with self.assertRaises(Rejected), patch.object(backup_format, "MAX_FILES", 2):
            package.inspect(self.data, "portable")

    def test_schema(self):
        """功能名：拒绝无法识别的数据结构。适用条件：表名相同但额外存有未知数据。
        子功能：核对列与声明，不接受额外表。不适用条件：不对旧实现做猜测性兼容。
        """
        restore.database(self.copy)
        with closing(sqlite3.connect(self.copy / "journal.sqlite3")) as db:
            db.execute("ALTER TABLE jobs ADD COLUMN old_name TEXT")
        with self.assertRaisesRegex(Rejected, "backup_format"):
            restore.database(self.copy)

    def test_extra_in_preview(self):
        """功能名：在核验后放入额外文件。适用条件：仅测试的临时目录。
        子功能：未知内容阻断启用，也不能被顺手清除。不适用条件：不接触外部工作目录。
        """
        preview = restore.Preview(self.box, self.key, owner_for=Persona)
        extra = preview.review().copy / "do-not-delete"
        extra.write_bytes(b"keep")
        with self.assertRaises(Rejected):
            preview.activate()
        with self.assertRaises(scratch.Residue):
            preview.close()
        self.assertFalse(places.restored())
        self.assertEqual(extra.read_bytes(), b"keep")
        extra.unlink()
        scratch.retry(preview.area)

    def test_lease(self):
        """功能名：模拟中断后暂存目录被换名。适用条件：临时副本非空。
        子功能：不能清理同名新目录、外部目录或活动任务。不适用条件：非跨设备恢复。
        """
        stage = scratch.Staging("export")
        (stage.path / "sealed").write_bytes(b"internal")
        self.assertFalse(scratch.abandoned())
        with patch.object(scratch, "clean", side_effect=PermissionError()), self.assertRaises(scratch.Residue):
            stage.close()
        self.assertEqual(scratch.abandoned(), [stage.path])
        aside = stage.path.with_name("aside")
        stage.path.rename(aside)
        stage.path.mkdir()
        user = stage.path / "sealed"
        user.write_bytes(b"private")
        with self.assertRaises(scratch.Residue):
            scratch.retry(stage.path)
        self.assertEqual(user.read_bytes(), b"private")
        user.unlink()
        stage.path.rmdir()
        aside.rename(stage.path)
        scratch.retry(stage.path)
        with self.assertRaises(scratch.Residue):
            scratch.retry(self.home / "source")

    def test_target_binding(self):
        """功能名：确认范围固定。适用条件：用户查看之后目标发生变化。
        子功能：禁止由程序换位登记和覆盖新建同名路径。不适用条件：不替其他操作清理目录。
        """
        preview = restore.Preview(self.box, self.key, owner_for=Persona)
        try:
            preview.review()
            preview.target = self.home / "injected"
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                preview.activate()
            self.assertFalse(preview.target.exists())
        finally:
            preview.close()
        preview = restore.Preview(self.box, self.key, owner_for=Persona)
        try:
            expected = hashlib.sha256(self.box.read_bytes()).digest()
            target = preview.review().target
            target.mkdir(parents=True)
            with self.assertRaisesRegex(Rejected, "backup_duplicate|backup_exists"):
                preview.activate()
            self.assertFalse(list(target.iterdir()))
            self.assertEqual(hashlib.sha256(self.box.read_bytes()).digest(), expected)
        finally:
            preview.close()

    def test_late_sync(self):
        """功能名：登记后的系统写盘确认失败。适用条件：移动成功而刷新父目录失败。
        子功能：保留已确认资料并明确需要复核，清理后仍可打开。不适用条件：不宣称磁盘物理可靠。
        """
        preview = restore.Preview(self.box, self.key, owner_for=Persona)
        try:
            preview.review()
            with patch.object(restore, "fsync_dir", side_effect=OSError()):
                destination = preview.activate()
            self.assertTrue(preview.sync_warning)
        finally:
            preview.close()
        self.assertEqual(places.restored()[0]["root"], destination)
        self.assertEqual(open_instance(destination).read().head, self.store.read().head)

    def test_racing_destination(self):
        """功能名：确认到完成登记之间新建了同名目标。适用条件：即便首次存在性检查没看到。
        子功能：文件系统仍须拒绝已有空目录，双方保留。不适用条件：不测试其他盘的移动。
        """
        src = self.home / "ready"
        dst = self.home / "taken"
        src.mkdir()
        dst.mkdir()
        ident = dst.stat()
        with patch("os.path.lexists", return_value=False), self.assertRaises(OSError):
            places.register(src, dst)
        self.assertTrue(src.is_dir())
        self.assertTrue(os.path.samestat(ident, dst.stat()))

    def test_date_and_missing_mark(self):
        """功能名：校验时间与核验目录。适用条件：备份日期错误、内部标记暂时丢失。
        子功能：拒绝不可能的日期，未确认的库仍不能被业务入口打开。不适用条件：不改变系统时钟。
        """
        data = dict(self.data, at="2027-02-30T12:00:00+00:00")
        with self.assertRaisesRegex(Rejected, "backup_format"):
            package.inspect(data, "portable")
        preview = restore.Preview(self.box, self.key, owner_for=Persona)
        try:
            preview.review()
            mark = preview.area / scratch.MARK
            saved = mark.read_bytes()
            mark.unlink()
            try:
                with self.assertRaisesRegex(Rejected, "backup_preview"):
                    open_instance(preview.copy)
            finally:
                mark.write_bytes(saved)
        finally:
            preview.close()
