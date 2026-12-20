"""DSH 私有会话与工作台交接。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.dsh_mcp import Channel, directory
from lingshu.desktop import session_for
from lingshu.kernel import Change, Rejected


class PrivateDiary(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        for name in ("a", "A"):
            folder = directory(self.home, name)
            folder.mkdir(mode=0o700)
            session_for("create", folder)
        self.a = Channel(self.home, "A", writable=True)
        self.args = {"token": "t1", "content": "青桥续接"}
        self.first = self.a.call("memory_write", self.args)
        self.ref = {"id": self.first["id"]}

    def test_studio_and_retry(self):
        studio = session_for("open", directory(self.home, "A"))
        detail = studio.request(
            {
                "op": "detail",
                "head": studio.store.read().head,
                "config": studio.config,
                **self.ref,
            }
        )
        self.assertEqual(detail["body"], self.args["content"])
        self.assertEqual(detail["card"]["origin"], "stated")
        reopened = Channel(self.home, "A", writable=True)
        self.assertEqual(
            reopened.call("memory_write", self.args), dict(self.first, duplicate=True)
        )
        with self.assertRaises(Rejected):
            reopened.call("memory_write", dict(self.args, content="改写"))

    def test_bound(self):
        other = Channel(self.home, "a")
        for op, params in [
            ("memory_get", self.ref),
            ("memory_read", {"query": "青桥"}),
        ]:
            self.assertEqual(other.call(op, params)["hits"], [])
            self.assertEqual(len(self.a.call(op, params)["hits"]), 1)
            with self.assertRaises(Rejected):
                other.call(op, dict(params, session="A"))
        with self.assertRaises(Rejected):
            other.call("memory_write", self.args)

    def test_no_fallback(self):
        for bad in ("", "../A", "unknown"):
            with self.assertRaises((Rejected, OSError)):
                Channel(self.home, bad)

    def test_archive(self):
        studio = session_for("open", directory(self.home, "A"))
        studio.engine().submit(
            (Change("archive", target=self.first["id"]),),
            expected=studio.store.read().head,
            token="archive",
            known=datetime.now(timezone.utc),
        )
        self.assertEqual(self.a.call("memory_get", self.ref)["hits"], [])
        self.assertEqual(self.a.call("memory_read", {"query": "青桥"})["hits"], [])

    def test_limit(self):
        for i in range(5):
            self.a.call("memory_write", dict(self.args, token=f"extra{i}"))
        result = self.a.call("memory_read", {"query": "青桥"})
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["hits"]), 5)
