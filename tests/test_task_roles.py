"""在隔离账户交叉验收受管岗位、密级和任务以及个人偏好。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.journal import local_store
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.adapters.self_view import read_self
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel
from lingshu.studio.session import Session

SCOPE = "project:books"
LEVELS = ("public", "internal", "restricted", "private", "secret")


def assignment(sid, role, *actions, level="internal", task="alpha", human=False):
    """功能名：生成合成岗位。适用条件：同一项目下的独立会话。
    子功能：分开主体、执行人、任务与动作。不适用条件：真实授权。
    """
    row = dict(
        session=sid,
        subject="atlas",
        subject_kind="ai",
        operator="lin" if human else "atlas",
        operator_kind="human" if human else "ai",
        maintain=False,
        grants={"session:" + sid: [], "self:atlas": [], SCOPE: list(actions)},
    )
    if role:
        row["duty"] = dict(role=role, level=level, task=task)
    return row


def note(token="one", part="library"):
    """功能名：生成合成原件。适用条件：已确定合成项目。
    子功能：同一关键词便于对照。不适用条件：迁移或真实数据。
    """
    return dict(
        scope=SCOPE, token=token, part=part, title="版本核对", content="查一查书目"
    )


class TaskTests(TestCase):
    def setUp(self):
        """功能名：建立空账户。适用条件：每项独立启动。
        子功能：分离密钥与工作目录。不适用条件：复用正式权限。
        """
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.home = root / "home"
        self.home.mkdir()
        self.key = root / "holder.key"
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key, mode="new")

    def issue(self, *rows):
        """功能名：在合成库发布清单。适用条件：新建或改版。
        子功能：重新打开持有人端。不适用条件：浏览器自行核准。
        """
        stamp = self.auth.state()["stamp"]
        table, _ = self.auth.preview(stamp, dict(rows=list(rows), retire=[]))
        self.auth.confirm(table, stamp)
        self.auth = LocalAuthority(self.home, "demo", "lin", self.key)

    def open(self, sid):
        """功能名：取得受管入口。适用条件：测试账户。
        子功能：固定同一主体。不适用条件：伪造会话。
        """
        return Records(self.home, "demo", "atlas", sid)

    def test_matrix(self):
        """功能名：五级交叉核对。适用条件：同项目、同主体、同一组可读范围。
        子功能：比对检索、直读、历史、改写、任务和普通会话。不适用条件：密级直接授予读权。
        """
        self.issue(
            *(assignment(k, "designer", "write", level=k) for k in LEVELS),
            assignment("other", "designer", "write", level="secret", task="beta"),
            assignment("normal", None, "write"),
        )
        ids = {
            k: self.open(k).submit("add", **note())
            for k in (*LEVELS, "other", "normal")
        }
        for i, sid in enumerate(ids):
            reader = self.open(sid)
            allowed = set(LEVELS[: i + 1]) if sid in LEVELS else {sid}
            if sid != "private":
                allowed.discard("private")
            self.assertEqual(
                {x["id"] for x in reader.search("书目")["hits"]},
                {ids[k]["id"] for k in allowed},
            )
            for key, receipt in ids.items():
                rid = receipt["id"]
                with self.subTest(reader=sid, source=key):
                    if key in allowed:
                        hit = reader.get(rid)
                        if key in LEVELS:
                            self.assertEqual(
                                hit["classification"],
                                dict(
                                    task="alpha",
                                    level=key,
                                    **({"session": sid} if key == "private" else {}),
                                ),
                            )
                            self.assertEqual(hit["position"], "designer")
                    else:
                        for fn in (reader.get, reader.history):
                            with self.assertRaises(Rejected):
                                fn(rid)
                    if key != sid:
                        with self.assertRaises(Rejected):
                            reader.submit(
                                "withdraw",
                                id=rid,
                                scope=SCOPE,
                                expected=receipt["version"],
                                token="cancel-" + key,
                            )
        with self.assertRaises(Rejected):
            read_self(self.open("secret"))

    def test_actions_and_review(self):
        """功能名：验证登记、追加、复核与撤回。适用条件：同任务同级。
        子功能：对照八岗中的读者、作者、复核人和只追加岗位。不适用条件：允许角色代替核准。
        """
        self.issue(
            assignment("author", "record", "write"),
            assignment("proof", "verify", "review", human=True),
            *(assignment(k, k, "write") for k in ("reflect", "sustain", "orchestr")),
            assignment("guest", "guest"),
            assignment("out", "output"),
            assignment("blank", "designer"),
        )
        author = self.open("author")
        first = author.submit("add", **note())
        self.assertEqual(author.submit("add", **note())["id"], first["id"])
        rid = first["id"]
        shared = dict(scope=SCOPE, id=rid, expected=first["version"], token="review")
        for sid in ("guest", "out", "blank", "proof"):
            reader = self.open(sid)
            self.assertEqual(reader.get(rid)["verification"], "unverified")
            with self.assertRaises(Rejected):
                reader.submit("add", **note())
        for sid in ("reflect", "sustain", "orchestr"):
            actor = self.open(sid)
            diary = actor.submit("add", **note(part="diary"))
            with self.assertRaises(Rejected):
                actor.submit("add", **note("two"))
            with self.assertRaises(Rejected):
                actor.submit(
                    "withdraw",
                    scope=SCOPE,
                    id=diary["id"],
                    expected=diary["version"],
                    token="cancel",
                )
        channel = RecordChannel(self.home, "out", "demo", "atlas", SCOPE)
        query = dict(query="书目")
        self.assertEqual(channel.call("memory_recall", query)["hits"], [])
        review = dict(**shared, basis="核对来源", evidence="check-1")
        with self.assertRaises(Rejected):
            author.submit("verify", **review)
        confirmed = self.open("proof").submit("verify", **review)
        self.assertEqual(
            [x["id"] for x in channel.call("memory_recall", query)["hits"]], [rid]
        )
        self.assertEqual(
            [x["position"] for x in author.history(rid)], ["verify", "record"]
        )
        author.submit(
            "withdraw",
            scope=SCOPE,
            id=rid,
            expected=confirmed["version"],
            token="cancel",
        )
        self.assertEqual(channel.call("memory_recall", query)["hits"], [])
        with self.assertRaises(Rejected):
            channel.call("memory_get", dict(id=rid))

    def test_reassignment(self):
        """功能名：核对换岗。适用条件：持有人修改同一会话。
        子功能：验证错误改派、旧游标、旧连接及低级会话直读。不适用条件：自动换岗。
        """
        self.issue(assignment("desk", "designer", "write", level="secret"))
        desk = self.open("desk")
        for i in range(7):
            rid = desk.submit("add", **note(str(i)))["id"]
        ch = RecordChannel(self.home, "desk", "demo", "atlas", SCOPE)
        cursor = ch.call("memory_read", dict(query="书目"))["cursor"]
        for row in (assignment("desk", None), assignment("desk", "guest", task="beta")):
            with self.assertRaisesRegex(Rejected, "duty_change"):
                self.issue(row)
        self.issue(assignment("desk", "guest"))
        with self.assertRaises(Rejected):
            ch.call("memory_next", dict(cursor=cursor))
        with self.assertRaises(Rejected):
            desk.get(rid)
        self.assertEqual(self.open("desk").search()["hits"], [])

    def test_incident_and_private(self):
        """功能名：重现错误处置与私人边界。适用条件：同主体、同任务。
        子功能：受限须明示，核准仍不自动交付，私人件不随岗位流转。不适用条件：提供静态加密。
        """
        self.issue(
            assignment("decide", "orchestr", level="restricted"),
            assignment("review", "verify", "review", human=True, level="restricted"),
            assignment("origin", "designer", "write", level="restricted"),
            assignment("other", "verify"),
            assignment("private1", "designer", "write", level="private"),
            assignment("private2", "designer", level="private"),
        )
        first = self.open("origin").submit("add", **note())
        rid = first["id"]
        self.assertEqual(self.open("other").search()["hits"], [])
        self.open("review").submit(
            "verify",
            scope=SCOPE,
            id=rid,
            expected=first["version"],
            token="check",
            basis="恢复演练",
            evidence="sample",
        )
        ch = RecordChannel(self.home, "decide", "demo", "atlas", SCOPE)
        self.assertEqual(
            ch.call("memory_read", dict(query="书目"))["hits"][0]["use"],
            "reference_only",
        )
        self.assertEqual(ch.call("memory_recall", dict(query="书目"))["hits"], [])
        private = self.open("private1").submit("add", **note())
        with self.assertRaises(Rejected):
            self.open("private2").get(private["id"])

    def test_denials(self):
        """功能名：拒绝越界清单。适用条件：持有人预览。
        子功能：错岗、超密、越权复核、维护、迁入和请求夹带标签。不适用条件：测试真实身份。
        """
        for row in (
            assignment("a", "guest", "write"),
            assignment("a", "record", level="private"),
            assignment("a", "record", level="restricted"),
            assignment("a", "verify", level="secret"),
            assignment("a", "designer", "review"),
            assignment("a", "verify", "review"),
            assignment("a", "designer", "import", human=True),
            dict(assignment("a", "designer", human=True), maintain=True),
            assignment("a", "root"),
            assignment("a", "designer", level="unknown"),
            assignment("a", "designer", task=""),
        ):
            with self.subTest(row=row), self.assertRaises(Rejected):
                self.issue(row)
        self.issue(assignment("author", "record", "write"))
        for key in ("task", "level", "position", "classification", "role"):
            with self.assertRaises(Rejected):
                self.open("author").submit("add", **note(), **{key: "secret"})


class NavigationTests(TestCase):
    def test_preference_is_not_a_grant(self):
        """功能名：持久化个人偏好。适用条件：两个实例打开新资料夹。
        子功能：旧偏好冲突、数据损坏和请求越界，保持原账不变。不适用条件：修改授权表。
        """
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        first = Session(local_store(root, create=True))
        original = (root / "journal.json").read_bytes()
        for mode in ("designer", None, ["team"]):
            with self.assertRaises(Rejected):
                first.request(
                    dict(op="navigation", config=first.config, mode=mode, expected=None)
                )
        selected = first.request(
            dict(op="navigation", config=first.config, mode="partner", expected=None)
        )
        second = Session(local_store(root))
        self.assertEqual(second.summary()["navigation"], selected)
        second.request(
            dict(
                op="navigation",
                config=second.config,
                mode="team",
                expected=selected["revision"],
            )
        )
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            first.request(
                dict(
                    op="navigation",
                    config=first.config,
                    mode="work",
                    expected=selected["revision"],
                )
            )
        self.assertEqual(first.summary()["navigation"]["mode"], "team")
        pref = root / "studio-navigation.json"
        pref.write_bytes(b"{")
        self.assertEqual(first.summary()["navigation"]["storage"], "fallback")
        first.request(
            dict(op="navigation", config=first.config, mode="personal", expected=None)
        )
        self.assertEqual(pref.read_bytes(), b"{")
        self.assertEqual((root / "journal.json").read_bytes(), original)
