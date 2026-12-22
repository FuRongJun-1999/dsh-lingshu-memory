"""受管工作台与正式接口共用身份、原件和核验规则。"""

from test_managed_records import Account, table
from test_managed_import import Trial
from lingshu.adapters.issued_access import issue
from lingshu.kernel.ledger import canonical, loads
from lingshu.studio.managed import ManagedStudio


def send(account, action, /, **params):
    """功能名：模拟受管页面操作。适用条件：已绑定受管账户。
    子功能：真实编解码，出错不得返回材料。不适用条件：跨域认证。
    """
    body = canonical(dict(op="managed", action=action, params=params)).encode()
    reason, data = ManagedStudio(account).request_json(body)
    if reason is not None:
        assert data == b""
        return reason
    return loads(data)


class View(Account):
    def test_permissions_and_validation(self):
        """功能名：锁定身份和写入确认。适用条件：合成表单。
        子功能：核对作用域、角色、状态变更和伪造参数。不适用条件：替代宿主认证。
        """
        page = send(self.b, "list")
        self.assertEqual((page["subject"], page["session"]), ("peer", "b"))
        self.assertNotIn("write", page["scopes"]["project:P"])
        self.assertNotIn("content", page["hits"][0])
        self.assertEqual(page["hits"][0]["excerpt"], "明天开门")
        for op, params in (
            ("issue", {}),
            ("list", {"subject": "owner"}),
            ("watch", {"account": "home"}),
            ("list", {"limit": 40}),
            ("list", {"verification": "trusted"}),
            ("verify", dict(data=self.review)),
            ("verify", dict(confirmed=1, data=self.review)),
            ("add", dict(confirmed=True, data=dict(self.add, action="verify"))),
        ):
            self.assertEqual(send(self.d, op, **params), "invalid")
        for op, params in (
            ("add", dict(self.add, token="copy")),
            ("verify", self.review),
        ):
            self.assertEqual(
                send(self.b, op, data=params, confirmed=True), "unavailable"
            )
        self.assertEqual(send(self.d, "list", verification="verified")["hits"], [])
        rid = self.r["id"]
        receipt = send(self.d, "verify", confirmed=True, data=self.review)["receipt"]
        self.assertEqual(receipt["committed_state"], "verified")
        self.assertEqual(
            send(self.b, "get", id=rid, snapshot=page["snapshot"]), "stale_snapshot"
        )
        snap = send(self.b, "watch")["snapshot"]
        new = send(self.b, "get", id=rid, snapshot=snap)["item"]
        self.assertEqual(new["verification"], "verified")
        self.assertEqual(new["review"]["evidence"], "通知单-7")
        rows = send(self.b, "history", id=rid, snapshot=snap)["versions"]
        self.assertEqual([r["verification"] for r in rows], ["verified", "unverified"])
        past = send(self.b, "get", id=rid, snapshot=snap, version=self.r["version"])[
            "item"
        ]
        self.assertFalse(past["current"])
        self.assertEqual(past["use"], "reference_only")

    def test_stale_write_and_revocation(self):
        """功能名：验证改写、撤回和撤权。适用条件：有页面会话。
        子功能：原表单过期、无法从旧快照查阅、停用已打开会话。不适用条件：已交付内容回收。
        """
        old = ManagedStudio(self.b)
        args = dict(self.item, title="变化", content="改为周五", token="change")
        receipt = send(self.c, "edit", confirmed=True, data=args)["receipt"]
        self.assertEqual(
            send(self.a, "edit", confirmed=True, data=dict(args, token="late")),
            "stale_snapshot",
        )
        send(
            self.a,
            "withdraw",
            confirmed=True,
            data=dict(self.item, token="closed", expected=receipt["version"]),
        )
        snap = send(self.b, "watch")["snapshot"]
        self.assertEqual(
            send(self.b, "get", id=self.r["id"], snapshot=snap), "unavailable"
        )
        self.assertEqual(send(self.b, "list")["hits"], [])
        issue(self.home, table(revision=2), expected=self.policy.stamp)
        watch = b'{"op":"managed","action":"watch","params":{}}'
        self.assertEqual(old.request_json(watch), ("unavailable", b""))
        self.assertEqual(old.request_json(b"{}"), ("invalid", b""))


class Source(Trial):
    def test_history_and_original(self):
        """功能名：保留原始条件和核验边界。适用条件：含有旧核验字段的迁入件。
        子功能：确认权限与原件、核准新版本后旧件仍只供查证。不适用条件：独立核实原始声明。
        """
        self.node("one")
        plan, _ = self.plan()
        plan.execute("apply")
        record = send(self.peer, "list")["hits"][0]
        self.assertEqual(record["verification"], "unverified")
        rid = record["id"]
        self.judge.submit(
            "verify",
            scope=record["scope"],
            token="review",
            id=rid,
            expected=record["version"],
            evidence="手册-2",
            basis="检查范围",
        )
        data = send(self.peer, "original", id=rid, snapshot=self.peer.snapshot())
        self.assertEqual(data["item"]["verification"], "unverified")
        self.assertEqual(data["original"].encode(), self.originals[rid])
        self.assertEqual(data["header"]["custom"], {"v": 4})
        self.assertEqual(
            send(self.foreign, "original", id=rid, snapshot=self.foreign.snapshot()),
            "unavailable",
        )
