"""分层核验只复用稳定原件，不能复用授权、证据或半次检查。"""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_project_recall import EVENT, NOW, entry
from lingshu.adapters import frozen, ntfs_version, originals
from lingshu.adapters.journal import FileStore
from lingshu.adapters.journal_search import SearchPort
from lingshu.adapters.layered_check import MAX_AGE, SWEEP
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Scope, Rejected
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.search import builtins
from lingshu.plugins.value_route import Recent


class Layers(unittest.TestCase):
    def setUp(self):
        """功能名：创建三个事项的文件库。
        适用条件：每个测试独占临时目录。
        子功能：设置跨事项依赖和无关原件。
        不适用条件：不用真实库。
        """
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "library"
        self.store = FileStore(self.root, Scope("shop", "owner"), create=True)
        self.reg = builtins("exact")
        self.recent = Recent()
        notes = (
            entry("p", "依据", "原纸", event="仓库"),
            entry("a", "成品", "册子", paths=(("p",),)),
            entry("b", "同案", "旁证"),
            entry("x", "外案", "无关", event="外地"),
        )
        self.store.write(
            tuple(Change("add", note=n) for n in notes),
            expected=self.store.read().head,
            known=NOW,
            token="seed",
        )
        self.cold = next(
            p for p in self.root.rglob("*.md") if "无关".encode() in p.read_bytes()
        )

    def query(self, *terms, **options):
        """功能名：调用真实交付端口。
        适用条件：固定账户及时间。
        子功能：可替换读取部件和开关。
        不适用条件：不发起外部调用。
        """
        opts = dict(
            store=self.store,
            registry=self.reg,
            queries=list(terms),
            now=NOW,
            event=EVENT,
            show_titles=True,
            recent=self.recent,
            layered_check=True,
        )
        return loads(_read_batch(**(opts | options)))

    def emulate(self):
        """功能名：提供跨平台可控制的日志探针。
        适用条件：在没有 NTFS 的测试机上验证选择逻辑。
        子功能：可控制日志代次和指定文件状态，记录每次实际读取。
        不适用条件：不能作为系统日志的实测。
        """
        self.log = (1, 2, 5, 20)
        self.changed = {}
        self.opened = []
        self.loaded = []

        def inspect(leaf, size, previous):
            """功能名：按预设版本返回原件。
            适用条件：只替换系统采集。
            子功能：未变时按调用参数判断是否复读。
            不适用条件：不代替真实摘要验证。
            """
            p = Path(leaf)
            self.opened.append(p)
            marker = self.changed.get(p, 10)
            if marker == previous:
                return marker, None
            self.loaded.append(p)
            return marker, p.read_bytes()

        for name, fn in (("journal", lambda root: self.log), ("Probe", None)):
            mock = patch.object(ntfs_version, name, side_effect=fn)
            obj = mock.start()
            self.addCleanup(mock.stop)
            if name == "Probe":
                obj.return_value.inspect.side_effect = inspect

    def test_coverage(self):
        """功能名：核对分层选择与覆盖。
        适用条件：前后两轮读取相同事项。
        子功能：首次全读，后续仍核对各对象，事项、原件依据、轮读和变更均不能漏。
        不适用条件：不从筛选结论推断授权。
        """
        self.emulate()
        self.query()
        self.assertEqual(len(self.loaded), 4)
        self.opened.clear()
        self.loaded.clear()
        self.query()
        self.assertEqual(len(self.opened), 4)
        self.assertEqual(set(self.loaded), set(self.opened) - {self.cold})
        self.loaded.clear()
        self.changed[self.cold] = 11
        self.query()
        self.assertIn(self.cold, self.loaded)
        self.loaded.clear()
        for _ in range(SWEEP):
            self.query()
        self.assertIn(self.cold, self.loaded)

    def test_expiry_and_gap(self):
        """功能名：验证时限和日志缺口。
        适用条件：相同发布点存在有效缓存。
        子功能：过期、更换日志和覆盖断档后全部重新读取。
        不适用条件：不依赖宿主传入的业务时钟。
        """
        self.emulate()
        with patch(
            "lingshu.adapters.layered_check.monotonic",
            side_effect=[0, MAX_AGE, MAX_AGE + 1, MAX_AGE + 2],
        ):
            for log in (self.log, self.log, (1, 2, 21, 30), (1, 3, 21, 30)):
                self.log = log
                self.loaded.clear()
                self.query()
                self.assertEqual(len(self.loaded), 4)

    def test_capability_loss(self):
        """功能名：验证不完整轮次不能写入缓存。
        适用条件：采样后日志失效或完全不可用。
        子功能：查验完整回退并强制下一轮重新建立基线。
        不适用条件：不允许用半次检查作证。
        """
        self.emulate()
        self.query()
        with (
            patch.object(ntfs_version, "journal", side_effect=[self.log, None, None]),
            patch.object(originals, "recheck", wraps=originals.recheck) as full,
        ):
            self.query()
            self.query()
            self.assertEqual(full.call_count, 2)
            self.assertEqual(len(full.call_args.args[1]), 4)
        self.loaded.clear()
        self.query()
        self.assertEqual(len(self.loaded), 4)

    def test_tamper_and_restore_mtime(self):
        """功能名：实测无关正文只改内容。
        适用条件：文件库已成功查询一次。
        子功能：等长覆盖并还原修改时间，查询失败且不能记录新热度。
        不适用条件：不模拟原始磁盘故障。
        """
        self.query()
        stat = self.cold.stat()
        raw = self.cold.read_bytes()
        self.cold.write_bytes(raw.replace("无关".encode(), "修改".encode()))
        os.utime(self.cold, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises(Rejected):
            self.query("同案")
        self.assertFalse(self.recent.items)
        self.cold.write_bytes(raw)
        self.assertEqual(self.query("同案")["results"][0]["status"], "found")

    def test_open_reader(self):
        """功能名：实测另一进程持续持有读取句柄时的回退。
        适用条件：首次核验后外部读者一直持有文件。
        子功能：多次修改并还原时间戳，不能依赖可能合并的序号。
        不适用条件：不要求平台支持日志。
        """
        self.query()
        stat = self.cold.stat()
        with self.cold.open("rb") as handle:
            raw = handle.read()
            self.cold.write_bytes(raw)
            os.utime(self.cold, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.query()
            self.cold.write_bytes(raw.replace("无关".encode(), "改写".encode()))
            os.utime(self.cold, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            with self.assertRaises(Rejected):
                self.query("同案")

    def test_cold_link_or_missing(self):
        """功能名：检测链接与缺件。
        适用条件：无关事项命中缓存。
        子功能：先移走原件，再建立额外硬链接，两次都拒绝交付。
        不适用条件：仅测试本机临时目录。
        """
        self.query()
        other = self.cold.with_suffix(".copy")
        self.cold.rename(other)
        with self.assertRaises(Rejected):
            self.query()
        os.link(other, self.cold)
        with self.assertRaises(Rejected):
            self.query()

    def test_revoke_at_delivery(self):
        """功能名：封包期间撤回。
        适用条件：已有完整基线。
        子功能：拦截旧快照，下一轮确认撤回。
        不适用条件：不是跨主机事务。
        """
        self.query()

        def revoke(packet):
            """功能名：模拟另一端撤回。
            适用条件：已组包未交付。
            子功能：新开同范围文件库提交撤回。
            不适用条件：不代表宿主已收到正文。
            """
            FileStore(self.root, self.store.scope).write(
                (Change("withdraw", "b"),),
                expected=packet["head"],
                known=NOW,
                token="cut",
            )
            return canonical(packet)

        with (
            patch("lingshu.codex_mcp.canonical", side_effect=revoke),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            self.query("同案")
        self.assertFalse(self.query("同案")["sources"])

    def test_partition(self):
        """功能名：缓存命中后仍检查范围。
        适用条件：切换事项、部件及持有人。
        子功能：对照正常模式，停用部件及未授权主体均不能交付。
        不适用条件：不验证用户登录。
        """
        before = self.query("同案", layered_check=False, recent=Recent())
        self.assertEqual(before, self.query("同案"))
        self.assertFalse(
            self.query("同案", registry=self.reg.subset(("library",)))["sources"]
        )
        self.assertFalse(self.query("同案", event="外地")["sources"])
        with self.assertRaises(Rejected):
            self.query(store=FileStore(self.root, Scope("shop", "other")))

    def test_metadata(self):
        """功能名：批次元数据不沿用旧核验。
        适用条件：磁盘发布清单未动，批次内容已变。
        子功能：热查询仍逐批复算摘要并拒绝损坏元数据。
        不适用条件：不宣称防止整库伪造。
        """
        self.query()
        with closing(sqlite3.connect(self.root / "journal.sqlite3")) as db:
            db.execute("UPDATE batches SET entry=zeroblob(length(entry))")
            db.commit()
        with self.assertRaises(Rejected):
            self.query("同案")

    def test_dispute_after_change(self):
        """功能名：版本更新时重置核验表。
        适用条件：第一次成功交付后另一事项出现反证。
        子功能：整轮重新校验，争议原文停止交付。
        不适用条件：不允许在新快照下引用旧结论。
        """
        self.emulate()
        old = self.query("同案")
        self.loaded.clear()
        self.store.write(
            (
                Change(
                    "add", note=entry("r", "更正", "禁止", against=("b",), event="外地")
                ),
            ),
            expected=old["head"],
            known=NOW,
            token="next",
        )
        result = self.query("同案")
        self.assertEqual(result["results"][0]["status"], "disputed")
        self.assertFalse(result["sources"])
        self.assertEqual(len(self.loaded), 5)

    def test_unpinned_certify_and_draft_write(self):
        """功能名：未固定快照与草稿短写都以 Rejected 关闭。
        适用条件：SearchPort 未 read 即 certify；草稿写入失败。
        子功能：不抛 AttributeError，失败不留残文件堵重试。
        不适用条件：不覆盖已有草稿。
        """
        port = SearchPort(self.store)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            port.certify_event(None, "同案", ())
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            port.certify(None, ())
        target = self.root / "draft.json"
        with self.assertRaises(TypeError):
            frozen.write_draft(target, "not-bytes")
        self.assertFalse(target.exists())
        frozen.write_draft(target, b"{}")
        self.assertEqual(target.read_bytes(), b"{}")
        with self.assertRaises(FileExistsError):
            frozen.write_draft(target, b"[]")
        self.assertEqual(target.read_bytes(), b"{}")

    def test_incomplete_and_unsynced_draft(self):
        """功能名：按写入进度切分草稿，失败后原路径仍可用。
        适用条件：仅使用本测试的新路径，模拟部分写入、停滞和同步失败。
        子功能：核对重试字节，确认旧文件不被清理。
        不适用条件：承诺掉电时的落盘顺序。
        """
        target = self.root / "retry.json"
        write = os.write
        data = b'{"draft":true}'

        def interrupted(fd, raw):
            """功能名：模拟驱动只接收一段。适用条件：此处首段以左花括号起头。
            子功能：真实写出第一字节后停滞。不适用条件：生产 I/O。
            """
            return write(fd, raw[:1]) if raw[0] == data[0] else 0

        with patch("os.write", interrupted), self.assertRaises(OSError):
            frozen.write_draft(target, data)
        self.assertFalse(target.exists())
        with patch("os.fsync", side_effect=OSError), self.assertRaises(OSError):
            frozen.write_draft(target, data)
        self.assertFalse(target.exists())
        with patch("os.write", side_effect=lambda fd, raw: write(fd, raw[:2])):
            frozen.write_draft(target, data)
        self.assertEqual(target.read_bytes(), data)
        with self.assertRaises(FileExistsError):
            frozen.write_draft(target, b"new")
        self.assertEqual(target.read_bytes(), data)

    def test_replaced_draft(self):
        """功能名：异常清理前核对文件身份。
        适用条件：在写盘关闭后，另一文件已移到该位置。
        子功能：保留后来者，向上报告原写入失败。
        不适用条件：允许多个主体共享草稿目录。
        """
        target = self.root / "replaced.json"
        other = self.root / "second.json"
        other.write_bytes(b"second")
        close = os.close

        def replaced(fd):
            """功能名：注入关闭后的同名替换。适用条件：测试私有目录。
            子功能：保留两份原件后触发异常。不适用条件：修改实际清单。
            """
            close(fd)
            target.rename(self.root / "first.json")
            other.rename(target)
            raise OSError("close")

        with patch("os.close", replaced), self.assertRaisesRegex(OSError, "close"):
            frozen.write_draft(target, b"first")
        self.assertEqual(target.read_bytes(), b"second")
