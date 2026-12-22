"""独立确认当前保管资格，不补造未知的旧身份。"""

from test_managed_import import Trial
from test_managed_records import table

from lingshu.adapters import issued_access, managed_batches
from lingshu.adapters.records import Records
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel


class Custody(Trial):
    def sample(self, ref="sample", **changes):
        """功能名：生成旧域及所有者缺失的原件。适用条件：独立临时目录。
        子功能：逐件给出现时资格和保管来源，原件空值保留。不适用条件：真实授权。
        """
        self.node(ref, tenant=None, owner="unknown", **changes)
        self.items[-1].update(
            old=dict(self.old, tenant=None, owner=None),
            custody="holder-6",
            eligibility="current-8",
        )

    def test_private_evidence_does_not_fill_the_past(self):
        """功能名：限定保管对象。适用条件：仅许可当前会话。
        子功能：核对未知、查证、未核准、同人不同会话、按编号读取和回退。不适用条件：未经批准的原件。
        """
        self.sample()
        with self.assertRaisesRegex(Rejected, "custody"):
            self.plan()
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        host = RecordChannel(self.home, "a", "home", "owner", "session:a")
        query = {"query": "展览"}
        hit = host.call("memory_read", query)["hits"][0]
        rid = hit["id"]
        self.assertEqual(hit["attribution"], "unknown")
        self.assertTrue(hit["restricted_to_session"])
        self.assertIn("attribution_unknown", hit["issues"])
        self.assertEqual(hit["verification"], "unverified")
        self.assertEqual(host.call("memory_recall", query)["hits"], [])
        self.assertEqual(
            self.account.get(rid)["legacy"]["missing"], ["tenant", "owner"]
        )
        original = self.account.original(rid)
        self.assertIn(b"tenant: null", original["raw"])
        self.assertIn(b'owner: "unknown"', original["raw"])
        self.assertEqual(original["legacy"]["origin"]["custody"], "holder-6")
        for other in (self.foreign, self.peer):
            self.assertFalse(other.search()["hits"])
            for get in (other.original, other.get, other.history):
                with self.assertRaises(Rejected):
                    get(rid)
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.account.search()["hits"])

    def test_must_be_specific(self):
        """功能名：独立检查授权证据。适用条件：旧件含空值和明确值。
        子功能：两项授权必备、禁止替换已知字段或填造空值。不适用条件：自动判断材料真实性。
        """
        self.sample()
        row = self.items[0]
        for key in ("custody", "eligibility"):
            ref = row.pop(key)
            with self.assertRaises(Rejected):
                self.plan(private=True)
            row[key] = ref
        row["attestation"] = "other"
        with self.assertRaises(Rejected):
            self.plan(private=True)
        del row["attestation"]
        for key, value in (
            ("actor", None),
            ("owner", "counterclaim"),
            ("session", "wrong"),
        ):
            saved = row["old"][key]
            row["old"][key] = value
            self.assertEqual(
                self.plan(private=True)[1]["holds"], {"identity_conflict": 1}
            )
            row["old"][key] = saved

    def test_does_not_override_holds(self):
        """功能名：阻断已知有禁令的保管。适用条件：授权单中混入疑问项。
        子功能：密级、保护和旧事件不能由现时保管资格覆盖。不适用条件：生产解封。
        """
        self.sample("valid")
        self.sample("protected", protected=True)
        self.sample("private", sensitivity="private")
        self.sample("retired", withdrawn=True)
        plan, report = self.plan(private=True)
        self.assertIsNone(plan)
        self.assertEqual(sum(report["holds"].values()), 3)
        self.assertEqual(self.account.search()["hits"], [])

    def test_stale_claim_cannot_reimport(self):
        """功能名：跨声明核对占位。适用条件：同一旧件两种预演同时完成。
        子功能：一单迁入后另一单失效，撤回、回退都不能重投。不适用条件：替代账户间协调。
        """
        self.sample()
        first, _ = self.plan(private=True)
        row = self.items[0]
        row.pop("custody")
        row.update(old=self.old, attestation="independent")
        second, _ = self.plan(private=True)
        first.execute("apply")
        with self.assertRaisesRegex(Rejected, "occupied"):
            second.execute("apply")
        managed_batches.rollback(self.account, first.ticket)
        with self.assertRaisesRegex(Rejected, "occupied"):
            self.plan(private=True)
        self.assertFalse(self.account.search()["hits"])

    def test_ambiguous_withdrawal(self):
        """功能名：重查未确定归属的撤回。适用条件：已在指定会话暂存。
        子功能：其他范围的同号旧撤回无法排除时停止交付。不适用条件：推断其他人的旧资料内容。
        """
        self.sample()
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        rid = self.account.search()["hits"][0]["id"]
        config = table(revision=2, withdrawn={"project:P": ["sample"]})
        config["rights"]["session:a"]["import"] = ["a"]
        self.policy = issued_access.issue(self.home, config, expected=self.policy.stamp)
        self.account = Records(self.home, "home", "owner", "a")
        self.assertEqual(self.account.search()["hits"], [])
        with self.assertRaises(Rejected):
            self.account.get(rid)
        self.assertEqual(self.plan(private=True)[1]["holds"], {"withdrawn": 1})

    def test_audit_only_actor(self):
        """功能名：保留审计单方身份。适用条件：旧写入器只在增写日志登记行为人。
        子功能：与旧会话核对，另列原行坐标，不自动认领旧主体。不适用条件：从操作员推定原记录所有者。
        """
        self.sample(actor=None)
        self.items[0]["old"]["actor"] = None
        self.put(
            "_audit.jsonl",
            b'{"op":"add","t":101,"id":"sample","actor":"helper","session":"previous"}\n',
        )
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        record = self.account.search()["hits"][0]
        self.assertIn("history_attribution", record["issues"])
        self.assertEqual(record["attribution"], "unknown")
        legacy = self.account.original(record["id"])["legacy"]
        self.assertEqual(legacy["origin"]["audit_only"], ["actor"])
        self.assertEqual(legacy["events"][0]["line"], 1)

    def test_non_addition_custody(self):
        """功能名：核对非增写行的旧行为人。适用条件：旧头部缺声明，另有逐件保管资格。
        子功能：核对跨动作的冲突，阻止整批写入。
        不适用条件：不能从保管人或历史的单方说法认领旧身份。
        """
        self.sample(actor=None)
        self.items[0]["old"]["actor"] = None
        note = b'{"op":"session_note","id":"sample","t":101,"actor":"one"}\n'
        self.put(
            "_audit.jsonl",
            note + b'{"op":"propose","id":"sample","t":102,"actor":"two"}\n',
        )
        plan, report = self.plan(private=True)
        self.assertIsNone(plan)
        self.assertEqual(report["holds"], {"audit_identity": 1})
        self.assertFalse(self.account.search()["hits"])

    def test_consistent_history_only(self):
        """功能名：保留一致的审计单方声明。适用条件：旧头部缺行为人，保管人有现时授权。
        子功能：跨动作重复声明只记字段名和行号。不适用条件：不据此补填未知身份。
        """
        self.sample(actor=None)
        self.items[0]["old"]["actor"] = None
        self.put(
            "_audit.jsonl",
            b'{"op":"session_note","id":"sample","t":101,"actor":"one"}\n'
            b'{"op":"propose","id":"sample","t":102,"actor":"one"}\n',
        )
        plan, _ = self.plan(private=True)
        plan.execute("apply")
        (item,) = self.account.search()["hits"]
        self.assertIn("history_attribution", item["issues"])
        self.assertEqual(item["attribution"], "unknown")
        legacy = self.account.original(item["id"])["legacy"]
        self.assertEqual(legacy["origin"]["audit_only"], ["actor"])
        self.assertEqual([e["line"] for e in legacy["events"]], [1, 2])

    def test_conflicting_actors(self):
        """功能名：拒绝来源分歧。适用条件：旧头部缺行为人、审计两行有不同声明。
        子功能：保管许可不能挑选有利的一条。不适用条件：合并同名或别名。
        """
        self.sample(actor=None)
        self.items[0]["old"]["actor"] = None
        self.put(
            "_audit.jsonl",
            b'{"op":"add","t":101,"id":"sample","actor":"one"}\n'
            b'{"op":"add","t":102,"id":"sample","actor":"two"}\n',
        )
        self.assertEqual(self.plan(private=True)[1]["holds"], {"audit_identity": 1})

    def test_restricted_source_outside_batch(self):
        """功能名：核对未选上游增写时的保护。适用条件：旧审计与当前表头有分歧。
        子功能：已保护、原密级更高、旧身份层和不明访问字段均暂停其明确依赖。
        不适用条件：根据操作者的读取上限推断原文密级。
        """
        fields = [
            b'"protected":true',
            b'"sensitivity":"private"',
            b'"layer":"self"',
            b'"reader_acl":"owner"',
        ]
        rows = []
        for i, k in enumerate(fields):
            ref = "outside-" + str(i)
            self.node(ref, choose=False)
            self.sample("dependent-" + str(i), depends_on=[ref])
            rows.append(
                b'{"op":"add","id":"' + ref.encode() + b'","t":101,' + k + b"}\n"
            )
        self.put("_audit.jsonl", b"".join(rows))
        _, report = self.plan(private=True)
        self.assertEqual(report["holds"], {"dependent_hold": 4})
        self.assertEqual(report["candidates"]["audit_restriction"], 4)
