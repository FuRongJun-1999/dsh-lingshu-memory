"""DSH 私有会话与工作台交接。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.dsh_mcp import Channel, directory, scope_directory
from lingshu.desktop import session_for
from lingshu.kernel import Change, Note, Rejected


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


class PublishedDiaries(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for session in "ABCDE":
            folder = directory(self.home, session)
            folder.mkdir(mode=0o700)
            session_for("create", folder)
        self.scopes = ("public", "project:p", "self:alice", "shared:pair")
        self.studios = {}
        for scope, part, kind in zip(
            self.scopes,
            ("library", "diary", "contacts", "diary"),
            ("claim", "message", "agreement", "message"),
        ):
            folder = scope_directory(self.home, "team", scope)
            folder.mkdir(mode=0o700)
            studio = session_for("create", folder)
            self.studios[scope] = studio
            now = datetime.now(timezone.utc)
            note = Note(
                "same", part, kind, "发布", "青桥" + scope, "试验", now, "owner"
            )
            studio.engine().submit(
                (Change("add", note=note),),
                expected=studio.store.read().head,
                token="seed",
                known=now,
            )
        self.a = self.open("A", *self.scopes)
        self.a.call("memory_write", {"token": "private", "content": "青桥session"})

    def open(self, session, *scopes):
        return Channel(
            self.home,
            session,
            writable=True,
            scope_home=self.home,
            domain="team",
            scopes=scopes,
        )

    def search(self, reader):
        return reader.call("memory_read", {"query": "青桥"})

    def test_read_get_matrix(self):
        rows = self.search(self.a)["hits"]
        self.assertEqual(
            [h["scope"] for h in rows],
            ["session", "shared", "project", "public", "self"],
        )
        self.assertEqual(len({r["id"] for r in rows}), 5)
        self.assertEqual({h["part"] for h in rows}, {"diary", "library", "contacts"})
        for reader, expected in [
            (self.a, {"session", "shared", "project", "public", "self"}),
            (self.open("B", "public", "project:p"), {"project", "public"}),
            (self.open("C", "public", "shared:pair"), {"shared", "public"}),
            (self.open("D", "public"), {"public"}),
            (Channel(self.home, "E"), set()),
            (self.open("B", "public"), {"public"}),
            (self.open("C", "self:alice"), {"self"}),
        ]:
            self.assertEqual(
                {r["scope"] for r in self.search(reader)["hits"]}, expected
            )
            for row in rows:
                actual = reader.call("memory_get", {"id": row["id"]})["hits"]
                self.assertEqual(actual, [row] if row["scope"] in expected else [])
        self.assertFalse(self.a.call("memory_get", {"id": "same"})["hits"])

    def test_scopes_do_not_expand_writes_or_query_parameters(self):
        for name, args in [
            ("memory_write", {"token": "bad", "content": "青桥"}),
            ("memory_read", {"query": "青桥"}),
            ("memory_get", {"id": "same"}),
        ]:
            with self.assertRaises(Rejected):
                self.a.call(name, dict(args, scope="public"))
        for i in range(7):
            self.a.call("memory_write", {"token": f"t{i}", "content": "青桥新增"})
        out = self.search(self.a)
        self.assertTrue(out["truncated"])
        self.assertEqual(len({h["scope"] for h in out["hits"]}), 5)
        self.assertEqual(len(self.search(self.open("D", "public"))["hits"]), 1)

    def test_cross_domain_and_invalid_bindings(self):
        p = scope_directory(self.home, "outside", "public")
        p.mkdir(mode=0o700)
        session_for("create", p)
        e = Channel(
            self.home, "E", scope_home=self.home, domain="outside", scopes=("public",)
        )
        self.assertFalse(self.search(e)["hits"])
        for scopes in [
            ("public", "public"),
            ("session:A",),
            ("shared:",),
            ("public:a",),
            ("self:../a",),
            ("public",) * 9,
        ]:
            with self.assertRaises(Rejected):
                self.open("A", *scopes)
        with self.assertRaises((Rejected, OSError)):
            self.open("A", "public", "project:missing")

    def test_publisher_archive_hides_prior_reference(self):
        d = self.open("D", "public")
        row = self.search(d)["hits"][0]
        studio = self.studios["public"]
        studio.engine().submit(
            (Change("archive", target="same"),),
            expected=studio.store.read().head,
            token="hide",
            known=datetime.now(timezone.utc),
        )
        self.assertFalse(self.search(d)["hits"])
        self.assertFalse(d.call("memory_get", {"id": row["id"]})["hits"])
