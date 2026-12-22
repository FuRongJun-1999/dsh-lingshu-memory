"""批准名单、原件、授权和账本分别变化时的受管迁入验证。"""

import io
import json
import os
from contextlib import redirect_stdout
from hashlib import sha256
from unittest.mock import patch

from test_managed_import import Trial

from lingshu.adapters import frozen, managed_batches
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import canonical, digest
from lingshu.kernel.model import Rejected
from lingshu.managed_import import examine, main
from lingshu.plugins.managed_source import readable_title
from lingshu.record_channel import RecordChannel


class Transfer(Trial):
    def group(self, *refs, **changes):
        """功能名：列出保管成员。适用条件：合成旧件缺少旧域和所有者。
        子功能：绑定相同已知归属和独立现时依据。不适用条件：替持有人审批。
        """
        old = dict(self.old, tenant=None, owner=None)
        group = dict(old=old, custody="holder", eligibility="read-now", members=[])
        for ref in refs:
            self.node(ref, tenant=None, owner=None, title=None, **changes)
            item = self.items.pop()
            group["members"].append(dict(id=ref, sha256=item["sha256"]))
        self.items.append(group)
        return group

    def audit(self, *rows):
        """功能名：合成旧审计。适用条件：每行事件有明确旧号。
        子功能：区分增写、其他动作和归属覆盖。不适用条件：真实日志。
        """
        self.put(
            "_audit.jsonl",
            b"".join(
                (canonical(dict({"op": "add", "t": 115}, **row)) + "\n").encode()
                for row in rows
            ),
        )

    def test_custody_group(self):
        """功能名：核对受限保管与标题。适用条件：同组两个明确旧号和两类未声明会话。
        子功能：查原件、审计坐标、名单位置、当前会话、召回过滤与回退。不适用条件：身份认证。
        """
        group = self.group("first", "second", function_name="展馆预约")
        self.audit(
            dict(id="first", session="unattributed"),
            dict(id="second", session="unassigned"),
        )
        self.seal()
        before = examine(frozen.inventory(*self.inputs))[0]
        self.assertEqual(before["candidates"], {"audit_session_missing": 2})
        plan, report = self.plan(private=True, format="managed-consent/2", batch_size=1)
        self.assertEqual(report["conditions"]["audit_session_missing"], 2)
        self.assertEqual(report["selected"], 2)
        self.assertEqual(plan.execute("apply")["written"], 2)
        channel = RecordChannel(str(self.home), "a", "home", "owner", "session:a")
        query = {"query": "展馆预约"}
        hits = channel.call("memory_read", query)["hits"]
        self.assertEqual(len(hits), 2)
        for hit in hits:
            self.assertEqual(hit["verification"], "unverified")
            self.assertEqual(hit["attribution"], "unknown")
            self.assertIn("audit_session_missing", hit["issues"])
            source = self.account.original(hit["id"])
            detail = source["legacy"]
            index = detail["origin"]["group"]["number"]
            self.assertEqual(detail["origin"]["group"]["digest"], digest(group))
            self.assertEqual(detail["origin"]["title_source"], "function_name")
            self.assertEqual(detail["events"][0]["line"], index)
            member = group["members"][index - 1]
            self.assertEqual(member["sha256"], sha256(source["raw"]).hexdigest())
            self.assertEqual(member["id"], hit["old_id"])
            self.assertIn(b'session: "previous"', source["raw"])
            self.assertNotIn("session", detail["origin"].get("audit_only", ()))
        self.assertFalse(channel.call("memory_recall", query)["hits"])
        self.assertFalse(self.foreign.search()["hits"])
        self.assertFalse(self.peer.search()["hits"])
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.account.search()["hits"])

    def test_boundaries(self):
        """功能名：保留明确冲突。适用条件：批内保管和批外依赖交织。
        子功能：混入真实分歧、非增写占位、近似字面、通配及保护限制，阻断整单。
        不适用条件：据增写占位跳过其他字段。
        """
        self.group("conflict", "actor", "other", "alias", "star", "protected", "valid")
        self.node("outside", choose=False)
        self.group("child", depends_on=["outside"])
        self.audit(
            dict(id="conflict", session="unattributed"),
            dict(id="conflict", session="different"),
            dict(id="actor", session="unassigned", actor="unattributed"),
            dict(id="other", op="propose", session="unattributed"),
            dict(id="alias", session="Unattributed"),
            dict(id="star", session="*"),
            dict(id="protected", protected=True, session="unassigned"),
            dict(id="valid", session="previous"),
            dict(id="outside", session="unassigned"),
        )
        plan, report = self.plan(private=True, format="managed-consent/2")
        self.assertIsNone(plan)
        self.assertEqual(
            report["holds"],
            dict(audit_identity=5, audit_restriction=1, dependent_hold=1),
        )
        self.assertEqual(self.account.search()["hits"], [])

    def test_no_implied_grant(self):
        """功能名：阻止按占位授予权限。适用条件：单项或项目批准。
        子功能：普通审批和单独的现时依据不能替代会话保管。不适用条件：默认为旧主体。
        """
        self.node("test")
        self.items[0]["eligibility"] = "current"
        self.audit(dict(id="test", session="unattributed"))
        for private in (True, False):
            self.assertEqual(
                self.plan(private=private)[1]["holds"], {"audit_session_missing": 1}
            )

    def test_single_custody(self):
        """功能名：继续使用逐件决定。适用条件：旧件的归属缺项和增写占位同时存在。
        子功能：只解除会话占位一项暂缓，保留审计行，拒绝更换保管人声称的旧归属。
        不适用条件：补填当前会话为旧会话。
        """
        group = self.group("sample")
        self.audit(dict(id="sample", session="unattributed"))
        item = dict(
            group["members"][0],
            old=group["old"],
            custody="holder",
            eligibility="reader",
        )
        plan, report = self.plan(private=True, items=[item])
        self.assertEqual(report["holds"], {})
        self.assertEqual(plan.groups[0][0].identity["legacy"]["events"][0]["line"], 1)
        self.assertEqual(
            self.plan(
                private=True, items=[dict(item, old=dict(item["old"], session="a"))]
            )[1]["holds"],
            {"identity_conflict": 1},
        )
        self.assertFalse(self.account.search()["hits"])

    def test_exact_list_only(self):
        """功能名：核对保管组封闭名单。适用条件：两份原件和一条普通审批。
        子功能：拒绝扩大读者、缺证、重复、通配、跨版、改单及跨件覆盖。不适用条件：分批自动挑选合格项。
        """
        g = self.group("a", "b")
        first, second = g["members"]
        self.node("third")
        with self.assertRaises(Rejected):
            self.plan(private=True)
        with self.assertRaisesRegex(Rejected, "custody"):
            self.plan(format="managed-consent/2")
        for entries in (
            [dict(g, members=[])],
            [dict(g, eligibility="unknown")],
            [dict(g, attestation="extra")],
            [dict(g, members=[dict(first, id="*")])],
            [dict(g, members=[dict(first, old=g["old"])])],
            [g, g],
            [g, dict(self.items[1], id="a")],
            [dict(g, members=[first, dict(second, sha256=first["sha256"])])],
        ):
            with self.assertRaises(Rejected):
                self.plan(private=True, format="managed-consent/2", items=entries)
        g["members"][1]["sha256"] = "a" * 64
        self.assertEqual(
            self.plan(private=True, format="managed-consent/2")[1]["holds"],
            {"different_file": 1},
        )
        self.assertFalse(self.account.search()["hits"])

    def test_titles_and_old_ticket(self):
        """功能名：固定两版标题规则。适用条件：无标题原件。
        子功能：第一版可复算，第二版标示标题来源，长行和文献路径有界。不适用条件：外部取文。
        """
        self.node("item", title=None)
        old, _ = self.plan()
        new, _ = self.plan(format="managed-consent/2")
        self.assertNotEqual(old.ticket, new.ticket)
        self.assertEqual(old.ticket, self.plan()[0].ticket)
        self.assertEqual(old.groups[0][0].identity["legacy"]["title"], "旧库记录")
        new.execute("apply")
        (item,) = self.peer.search()["hits"]
        self.assertEqual(item["title"], "private-body-marker")
        self.assertEqual(
            self.peer.original(item["id"])["raw"], self.originals[item["id"]]
        )
        self.assertEqual(readable_title({"title": "名称"}, "正文"), ("名称", "title"))
        self.assertEqual(
            readable_title({}, "\n# 第一行\n第二行"), ("第一行", "first_line")
        )
        self.assertEqual(
            readable_title({}, "字" * 128), ("字" * 95 + "…", "first_line")
        )
        self.assertEqual(
            readable_title({"doc_ref": "参考甲"}, "---"), ("参考甲", "doc_ref")
        )
        self.assertEqual(
            readable_title({"doc_ref": "dir/name"}, "异常\u202e符"),
            ("旧库记录", "fallback"),
        )
        with self.assertRaises(TypeError):
            Records(None, "home", "owner", "a")
        with self.assertRaises(Rejected):
            Records("", "home", "owner", "a")

    def invoke(self, command, ticket, *extra, code=0):
        """功能名：调用真实的命令行参数解析器。适用条件：合成旧件、专用账户、批大小为一。
        子功能：检查状态码和脱敏输出。不适用条件：从回执中读取库内标识或原文。
        """
        args = [
            command,
            "--root",
            str(self.root),
            "--manifest",
            str(self.manifest),
            "--sha256",
            self.inputs[-1],
            "--home",
            str(self.home),
            "--account",
            "home",
            "--subject",
            "owner",
            "--session",
            "a",
            "--approval",
            str(self.approval),
            "--approval-sha256",
            self.args[-1],
            "--ticket",
            ticket,
            "--batch-size",
            "1",
            *extra,
        ]
        with redirect_stdout(io.StringIO()) as out:
            status = main(args)
        self.assertEqual(status, code, out.getvalue())
        self.assertNotIn("private-body-marker", out.getvalue())
        self.assertNotIn("holder", out.getvalue())
        return json.loads(out.getvalue())

    def test_stored_recheck(self):
        """功能名：分开复核落库与旧副本。适用条件：首批中断、继续和事后等长替换。
        子功能：检查未就绪、相同回执、零重写及外部副本修改后独立复验拒绝。
        不适用条件：以本次落库核对证明旧副本未变。
        """
        self.group("a", "b")
        side = self.put("assets/z.dat", b"one")
        plan, _ = self.plan(private=True, format="managed-consent/2", batch_size=1)
        stamps = side.stat()
        side.write_bytes(b"two")
        os.utime(side, ns=(stamps.st_atime_ns, stamps.st_mtime_ns))
        self.assertEqual(
            self.invoke("apply", plan.ticket, "--verify-stored", code=2)["status"],
            "RECHECK",
        )
        self.assertFalse(self.account.search()["hits"])
        side.write_bytes(b"one")
        first = self.invoke(
            "apply", plan.ticket, "--verify-stored", "--stop-after", "1"
        )
        self.assertEqual(
            (first["status"], first["stored"], first["written"]),
            ("STAGED", "PENDING", 1),
        )
        self.assertFalse(self.account.search()["hits"])
        with patch.object(frozen, "inventory", wraps=frozen.inventory) as calls:
            done = self.invoke("resume", plan.ticket, "--verify-stored")
            self.assertEqual(calls.call_count, 1)
        self.assertEqual(
            (done["status"], done["stored"], done["written"]), ("READY", "MATCHED", 1)
        )
        self.assertEqual(done["batches"], self.invoke("verify", plan.ticket)["batches"])
        self.assertEqual(
            self.invoke("apply", plan.ticket, "--verify-stored")["written"], 0
        )
        side.write_bytes(b"two")
        self.assertEqual(
            self.invoke("verify", plan.ticket, code=2)["status"], "RECHECK"
        )

    def test_post_commit_error(self):
        """功能名：明确报告已提交但复查失败。适用条件：提交后独立重开账本失败。
        子功能：非零退出、保留真实写入数，恢复后独立复验。不适用条件：假定自动回滚。
        """
        self.group("test")
        plan, _ = self.plan(private=True, format="managed-consent/2", batch_size=1)
        run = managed_batches.Plan.execute

        def interrupted(target, command, **kwargs):
            """功能名：模拟重开失败。适用条件：测试后置复核。
            子功能：写入仍走真实事务。不适用条件：中断生产读写。
            """
            if command == "verify":
                raise OSError("private-body-marker")
            return run(target, command, **kwargs)

        with patch.object(managed_batches.Plan, "execute", interrupted):
            result = self.invoke("apply", plan.ticket, "--verify-stored", code=2)
        self.assertEqual(
            (
                result["status"],
                result["committed"],
                result["stored"],
                result["written"],
            ),
            ("RECHECK", "READY", "RECHECK", 1),
        )
        self.assertEqual(self.invoke("verify", plan.ticket)["status"], "MATCHED")
