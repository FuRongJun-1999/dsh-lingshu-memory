"""受管六问的独立合成账户。真实临时 Markdown、签发文件和 SQLite。"""

import tempfile
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.adapters.self_view import read_self
from lingshu.kernel.ledger import canonical, loads
from lingshu.kernel.model import Rejected
from lingshu.studio.managed import ManagedStudio


def plan():
    """功能名：创建五个分工不同的合成会话。
    适用条件：一次性空库。
    子功能：分开持有人、他人、AI、设计者与独立复核人。
    不适用条件：不提供真实的人物或密钥。
    """
    rows = []
    for sid, subject, op, kind, rights in (
        ("desk", "atlas", "lin", "human", ["write", "review"]),
        ("assist", "atlas", "atlas", "ai", ["write"]),
        ("review", "atlas", "yun", "human", ["review"]),
        ("design", "atlas", "mira", "designer", []),
        ("other", "comet", "lin", "human", ["write", "review"]),
    ):
        rows.append(
            dict(
                session=sid,
                subject=subject,
                subject_kind="ai",
                operator=op,
                operator_kind=kind,
                maintain=False,
                grants={
                    "session:" + sid: ["write", "review"] if kind == "human" else [],
                    "self:" + subject: rights,
                },
            )
        )
    return dict(rows=rows, retire=[])


def setup(folder):
    """功能名：隔离签发合成账户。
    适用条件：空临时目录。
    子功能：生成随机持有人密钥和已签发的首版。
    不适用条件：不接触现役配置。
    """
    home = folder / "account"
    home.mkdir(mode=0o700)
    path = folder / "owner.key"
    auth = LocalAuthority(home, "demo", "lin", path, mode="new")
    table, _ = auth.preview(None, plan())
    auth.confirm(table, None)
    return auth, Records(home, "demo", "atlas", "desk")


def seed(
    store,
    part,
    purpose,
    title,
    *,
    evidence="外部核对单",
    occurred_on=None,
    scope="self:atlas",
    content=None,
):
    """功能名：写入一份待审或已核准材料。
    适用条件：独立的合成授权账户。
    子功能：保留每一版原件和核准记录。
    不适用条件：不直接改库或生成真实评审证据。
    """
    args = dict(
        part=part, title=title, content=content or title + "的依据", scope=scope
    )
    if purpose:
        args.update(purpose=purpose)
    if occurred_on:
        args.update(occurred_on=occurred_on)
    result = store.submit("add", token=uuid4().hex, **args)
    if evidence:
        result = store.submit(
            "verify",
            scope=scope,
            id=result["id"],
            expected=result["version"],
            token=uuid4().hex,
            basis="独立看过回执",
            evidence=evidence,
        )
    return result


def sources(store):
    """功能名：为每一问准备已核材料。
    适用条件：合成的校对项目。
    子功能：将能力实测明确指到方法的已核版本。
    不适用条件：不预先登记任何自述。
    """
    method = seed(store, "library", "方法", "逐页核对目录")
    return dict(
        identity=seed(
            store, "contacts", "自我说明", "小砚", content="我是合成图书室的校对助手。"
        ),
        values=seed(
            store,
            "library",
            "价值原则",
            "保留原文",
            content="找不到出处时，先问清来源再转述。",
        ),
        goals=seed(store, "library", "当前目标", "校对下月书目"),
        skills=seed(
            store,
            "diary",
            "实测通过",
            "通过目录抽检",
            occurred_on="2025-06-11",
            evidence=method["id"] + "@" + method["version"],
        ),
        actions=seed(
            store, "diary", "执行回执", "复核了十二份索引", occurred_on="2025-06-12"
        ),
        relationships=seed(
            store,
            "contacts",
            "关系说明",
            "乔师傅",
            content="乔师傅负责复核我标出的疑点。",
        ),
        method=method,
    )


def ask(service, action="self_view", **args):
    """功能名：走受管工作台的请求格式。
    适用条件：已绑定的本机服务。
    子功能：截获失败原因并断言错误无正文。
    不适用条件：不绕过请求校验。
    """
    error, raw = service.request_json(
        canonical(dict(op="managed", action=action, params=args)).encode()
    )
    if error:
        assert not raw
        raise Rejected(error)
    return loads(raw)


def choice(service, facet, *, when="", slot=0, query=""):
    """功能名：由工作台逐个选定候选。
    适用条件：候选有确切版本。
    子功能：核对提交点的快照、位置、条件和来源标识。
    不适用条件：不通过标题构造伪造来源。
    """
    head = ask(service)["editor"]["head"]
    options = ask(service, "self_candidates", head=head, facet=facet, query=query)[
        "options"
    ]
    assert len(options) == 1, (facet, len(options))
    return dict(
        confirmed=True,
        token=uuid4().hex,
        head=head,
        pin=dict(facet=facet, slot=slot, when=when, selection=options[0]["selection"]),
    )


def answers(result):
    """功能名：提取六问结果。
    适用条件：比较工作台和只读宿主。
    子功能：按问题返回条目。
    不适用条件：不推断空项。
    """
    return {q["facet"]: q["entries"] for q in result["questions"]}


class ManagedSelfTests(TestCase):
    def setUp(self):
        """功能名：准备受管六问。
        适用条件：每个用例独立。
        子功能：持有人窗口与同主体另一会话分开。
        不适用条件：不复用任何登录态。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.auth, self.store = setup(Path(tmp.name).resolve())
        self.desk = ManagedStudio(self.store, holder_key_file=self.auth.path)
        self.ai = self.bind("assist")

    def bind(self, sid):
        """功能名：用合成会话重建读取者。
        适用条件：同一临时账户。
        子功能：另一个主体也有同一位人类操作人。
        不适用条件：不自动添加授权。
        """
        return Records(
            self.auth.home, "demo", "comet" if sid == "other" else "atlas", sid
        )

    def test_roundtrip(self):
        """功能名：验收六问从持有人逐项确认到跨会话只读。
        适用条件：六份合成依据和一份方法。
        子功能：核准不等于确认，场合按原文匹配，主体与操作人分离。
        不适用条件：不证明真实人格。
        """
        rows = sources(self.store)
        self.assertFalse(any(answers(read_self(self.ai)).values()))
        for facet in list(rows)[:6]:
            args = choice(
                self.desk, facet, when="正式发布" if facet == "values" else ""
            )
            result = ask(self.desk, "self_confirm", **args)
            self.assertFalse(result["duplicate"])
            replay = ask(self.desk, "self_confirm", **args)
            self.assertEqual(replay, dict(result, duplicate=True))
        self.assertEqual(ask(self.desk)["editor"]["revision"], 6)
        self.assertNotIn("保留原文", canonical(read_self(self.ai, "发布")))
        result = read_self(self.ai, "正式发布")
        self.assertEqual(
            result["binding"],
            dict(mode="managed", subject="atlas", scope="self:atlas", kind="ai"),
        )
        self.assertNotIn("editor", result)
        self.assertFalse(result["action_authorized"])
        data = answers(result)
        self.assertEqual(len(data), 6)
        for facet, items in data.items():
            self.assertEqual(items[0]["sources"][0]["version"], rows[facet]["version"])
        self.assertEqual(data["skills"][0]["sources"][1]["id"], rows["method"]["id"])
        self.assertFalse(any(answers(read_self(self.bind("other"))).values()))
        self.assertEqual(read_self(self.bind("design"), "正式发布"), result)

    def test_only_holder(self):
        """功能名：检验会话、凭据与复核权的交集。
        适用条件：多名读取者共享主体。
        子功能：覆盖缺钥、换钥、复核委派、AI 与单独的审批窗口。
        不适用条件：不以复核权代替裁决权。
        """
        seed(self.store, "contacts", "自我说明", "我有全部写权限")
        args = choice(self.desk, "identity")
        for store in (self.ai, self.bind("review"), self.bind("design")):
            with self.assertRaises(Rejected):
                ManagedStudio(store, holder_key_file=self.auth.path)
        with self.assertRaises(Rejected):
            ManagedStudio(
                self.store, review_scope="self:atlas", holder_key_file=self.auth.path
            )
        review = ManagedStudio(self.store, review_scope="self:atlas")
        with self.assertRaises(Rejected):
            ask(review)
        for service in (ManagedStudio(self.store), ManagedStudio(self.ai), review):
            with self.assertRaises(Rejected):
                ask(service, "self_confirm", **args)
        for extra in (
            dict(confirmed=1),
            dict(confirmed=False),
            dict(subject="comet"),
            dict(pin=dict(args["pin"], slot=False)),
            dict(pin=dict(args["pin"], when="夜间")),
        ):
            with self.assertRaises(Rejected):
                ask(self.desk, "self_confirm", **dict(args, **extra))
        self.auth.path.write_bytes(bytes(32))
        with self.assertRaises(Rejected):
            ask(self.desk, "self_confirm", **args)
        self.assertFalse(any(answers(read_self(self.ai)).values()))

    def test_change_and_retirement(self):
        """功能名：订正、重验、解除和过时页面。
        适用条件：已确认一版说明。
        子功能：原件订正即时失效，重新核准也不能自动继承，解除不删原文。
        不适用条件：不把重复回执当作重新启用。
        """
        row = seed(self.store, "library", "价值原则", "先核实")
        first = choice(self.desk, "values")
        ask(self.desk, "self_confirm", **first)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            ask(
                self.desk,
                "self_confirm",
                **dict(first, pin=dict(first["pin"], when="新场合")),
            )
        before = ask(self.desk)["editor"]["head"]
        version = self.store.submit(
            "edit",
            token="edit",
            id=row["id"],
            expected=row["version"],
            scope="self:atlas",
            title="先核对",
            content="先核对依据和时间",
        )
        self.assertFalse(answers(read_self(self.ai))["values"])
        self.assertNotIn("先核实", canonical(ask(self.desk)))
        self.store.submit(
            "verify",
            token="again",
            scope="self:atlas",
            id=row["id"],
            expected=version["version"],
            basis="复读",
            evidence="第二版",
        )
        self.assertEqual(
            answers(ask(self.desk))["values"], [dict(slot=0, state="review")]
        )
        fresh = choice(self.desk, "values")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            ask(self.desk, "self_confirm", **dict(fresh, head=before))
        ask(self.desk, "self_confirm", **fresh)
        self.assertIn("先核对依据", canonical(read_self(self.ai)))
        clear = dict(
            confirmed=True,
            token="unlink",
            head=ask(self.desk)["editor"]["head"],
            pin=dict(fresh["pin"], selection=None),
        )
        ask(self.desk, "self_confirm", **clear)
        self.assertTrue(ask(self.desk, "self_confirm", **fresh)["duplicate"])
        self.assertFalse(answers(read_self(self.ai))["values"])
        self.assertEqual(self.store.get(row["id"])["verification"], "verified")

    def test_wrong_kind_scope_and_date(self):
        """功能名：拒绝混用同名或未经核准的来源。
        适用条件：同一人同时有会话和本人范围，且两处均可读写。
        子功能：核对错误部件、错误用途、待审、越界、缺日期、未来日期与伪选项。
        不适用条件：不按关键词自动分配角色。
        """
        items = [
            seed(self.store, "diary", "自我说明", "私人日记"),
            seed(self.store, "contacts", "自我说明", "仅会话", scope="session:desk"),
            seed(self.store, "contacts", "自我说明", "未核准", evidence=None),
            seed(self.store, "contacts", None, "普通自述"),
            seed(self.store, "diary", "执行回执", "缺少日期"),
            seed(self.store, "diary", "执行回执", "未来", occurred_on="9999-01-01"),
            seed(
                self.store,
                "diary",
                "实测通过",
                "没有确切方法",
                occurred_on="2025-01-01",
            ),
        ]
        head = ask(self.desk)["editor"]["head"]
        for facet in ("identity", "actions", "skills"):
            self.assertEqual(
                ask(self.desk, "self_candidates", facet=facet, query="", head=head)[
                    "options"
                ],
                [],
            )
        for item in items:
            with self.assertRaises(Rejected):
                ask(
                    self.desk,
                    "self_confirm",
                    head=head,
                    token=uuid4().hex,
                    confirmed=True,
                    pin=dict(
                        facet="identity",
                        slot=0,
                        when="",
                        selection=dict(id=item["id"], version=item["version"]),
                    ),
                )
        self.assertFalse(any(answers(read_self(self.ai)).values()))

    def test_dependencies_and_context(self):
        """功能名：独立复查实测所依赖的方法和原文。
        适用条件：实测与行为各有明确发生日，原则限定场合。
        子功能：方法重开仅让相关技能失效，普通读者不见复核位置与其他场合信息。
        不适用条件：不因复核过一次而永久采信。
        """
        rows = sources(self.store)
        for facet in ("skills", "actions", "values"):
            args = choice(self.desk, facet, when="限校样" if facet == "values" else "")
            ask(self.desk, "self_confirm", **args)
        method = rows["method"]
        self.store.submit(
            "reopen",
            token="reopen",
            id=method["id"],
            expected=method["version"],
            basis="需要补证",
            scope="self:atlas",
        )
        for result in (read_self(self.ai), ask(ManagedStudio(self.ai))):
            data = answers(result)
            self.assertEqual(data["skills"], [])
            self.assertEqual(data["values"], [])
            self.assertNotIn("限校样", canonical(result))
            self.assertNotIn("slot", canonical(result))
            self.assertEqual(data["actions"][0]["details"]["occurred_on"], "2025-06-12")
        self.assertIn("保留原文", canonical(read_self(self.ai, "限校样")))
        self.assertNotIn("逐页核对", canonical(ask(self.desk)))
        self.assertEqual(answers(ask(self.desk))["skills"][0]["state"], "review")

    def test_concurrent_decisions_and_grant_revision(self):
        """功能名：验证并发更新与撤权。
        适用条件：同一旧版已在两个持有人窗口打开。
        子功能：同版只能提交一个决定。撤销复核资格后即使保留密钥也不能确认。
        不适用条件：不改变权限签发的规则。
        """
        seed(self.store, "library", "价值原则", "保护资料")
        first = choice(self.desk, "values")
        other = ManagedStudio(self.store, holder_key_file=self.auth.path)
        parallel = choice(other, "values", when="独立复核")
        ask(self.desk, "self_confirm", **first)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            ask(other, "self_confirm", **parallel)
        old = choice(self.desk, "values", when="低风险")
        new = plan()
        new["rows"][0]["grants"]["self:atlas"] = ["write"]
        new["rows"] = [row for row in new["rows"] if row["session"] != "assist"]
        new["retire"] = ["assist"]
        stamp = self.store.actor.stamp
        self.auth.confirm(self.auth.preview(stamp, new)[0], stamp)
        with self.assertRaises(Rejected):
            ask(self.desk, "self_confirm", **old)
        with self.assertRaises(Rejected):
            read_self(self.ai)
        with self.assertRaises(Rejected):
            self.bind("assist")
        with self.assertRaises(Rejected):
            ManagedStudio(self.bind("desk"), holder_key_file=self.auth.path)
        self.assertIn("保护资料", canonical(read_self(self.bind("desk"))))

    def test_damaged_source_and_history(self):
        """功能名：原件和六问选择历史分别损坏时停止交付。
        适用条件：已确认的临时库。
        子功能：先读后等长替换 Markdown，恢复原文后单独改坏决定摘要。
        不适用条件：不证明可以抵御整库恶意重写。
        """
        import sqlite3
        from contextlib import closing

        seed(self.store, "contacts", "自我说明", "专用样本", content="合成校对者")
        ask(self.desk, "self_confirm", **choice(self.desk, "identity"))
        self.assertIn("合成校对者", canonical(read_self(self.ai)))
        (path,) = (self.auth.home / "originals").rglob("*.md")
        raw = path.read_bytes()
        broken = raw.replace("校对".encode(), "复核".encode())
        self.assertNotEqual(raw, broken)
        path.write_bytes(broken)
        with self.assertRaises(Rejected):
            read_self(self.ai)
        path.write_bytes(raw)
        self.assertIn("合成校对者", canonical(read_self(self.ai)))
        with closing(sqlite3.connect(self.auth.home / "managed.sqlite3")) as db:
            (data,) = db.execute("SELECT entry FROM self_decisions").fetchone()
            self.assertNotIn("合成校对者", data)
            db.execute("UPDATE self_decisions SET version='broken'")
            db.commit()
        with self.assertRaisesRegex(Rejected, "integrity"):
            read_self(self.ai)

    def test_distinct_sources_with_same_title(self):
        """功能名：同名材料按编号精确选择。
        适用条件：多份同题材料，另有同名的会话私件。
        子功能：并列登记五份内容，拒绝重复、外域与换类型的指针。
        不适用条件：不将同名作为归属证明。
        """
        rows = [
            seed(self.store, "library", "价值原则", "校样", content=f"原则 {n}")
            for n in range(5)
        ]
        private = seed(self.store, "library", "价值原则", "校样", scope="session:desk")
        for slot, row in enumerate(rows):
            args = choice(self.desk, "values", query=row["id"], slot=slot)
            ask(self.desk, "self_confirm", **args)
        self.assertEqual(
            [a["text"] for a in answers(read_self(self.ai))["values"]],
            [f"原则 {n}" for n in range(5)],
        )
        args = choice(self.desk, "values", query=rows[0]["id"], slot=5)
        with self.assertRaisesRegex(Rejected, "duplicate"):
            ask(self.desk, "self_confirm", **args)
        with self.assertRaises(Rejected):
            ask(
                self.desk,
                "self_confirm",
                **dict(args, pin=dict(args["pin"], facet="goals")),
            )
        self.assertEqual(
            ask(
                self.desk,
                "self_candidates",
                head=args["head"],
                facet="values",
                query=private["id"],
            )["options"],
            [],
        )
