"""内置技能的跨题复用、原件边界和拒答回归，所有回执均为合成。"""

import json
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from itertools import permutations
from unittest.mock import patch

from lingshu import workflow
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins import evidence_book as book, evidence_skill as skill
from lingshu.plugins.search import builtins
from lingshu.plugins.skill_package import unpack

ROLE = dict(actor="陆一", action="保管", object="画布")


def record(i, on, **fields):
    """功能名：生成结构化单据。适用条件：为每张单给出编号和发生日。
    子功能：单列记录来源和执行者。不适用条件：不生成自由文本测试。
    """
    return dict(
        ROLE,
        id=i,
        event=i,
        speaker="严二",
        reported="2026-04-05",
        fact=dict(on=on, state="done", **fields),
    )


def request(*rows, op="balance", returns="quantity", **fields):
    """功能名：按问题组织请求。适用条件：测试指定运算与返回类型。
    子功能：补齐相同的主语、动作和对象。不适用条件：不推断缺失依据。
    """
    ask = dict(ROLE, op=op, returns=returns)
    if returns == "quantity":
        ask["unit"] = "张"
    if "actors" in fields:
        ask.pop("actor")
    return dict(ask=dict(ask, **fields), complete=True, records=list(rows))


def run(data):
    """功能名：调用接收方的公开程序。适用条件：构造好一个请求。
    子功能：明确版本。不适用条件：不借用测试答案指导算法。
    """
    return skill.run("evidence-v1", data)


class ConditionalEvidence(unittest.TestCase):
    def held(self, data, reason):
        """功能名：核对暂缓回执。适用条件：已独立给出预期失败原因。
        子功能：检查拒答、下一步及不返回结果。不适用条件：格式错误另行测试。
        """
        result = run(data)
        self.assertFalse(result["deliverable"])
        self.assertEqual(result["reason"], reason)
        self.assertTrue(result["next"])
        self.assertNotIn("result", result)
        return result

    def test_balance_survives_order_duplicates_and_plans(self):
        """功能名：检查逐日对账。适用条件：有期初、增减、复盘、计划和重复转述。
        子功能：穷举到达顺序，另查盘点不符及同日歧义。不适用条件：不推测分时顺序。
        """
        a = record("a", "2026-04-01", kind="total", amount=25, unit="张")
        b = record("b", "2026-04-02", kind="subtract", amount=4, unit="张")
        c = record("c", "2026-04-03", kind="add", amount=1, unit="张")
        d = record("d", "2026-04-04", kind="total", amount=22, unit="张")
        plan = dict(
            c, id="p", event="p", fact=dict(c["fact"], state="plan", on="2026-06-12")
        )
        for rows in permutations([a, b, c, d]):
            r = run(request(*rows, plan, dict(c, id="copy", speaker="莫三")))
            self.assertEqual(
                r["result"], {"type": "quantity", "unit": "张", "value": 22}
            )
            self.assertEqual(r["excluded"], {"copy": "duplicate", "p": "plan"})
        self.held(request(b, c), "baseline")
        self.held(request(a, c, d), "snapshot")
        self.held(
            request(a, dict(c, fact=dict(c["fact"], on="2026-04-01"))), "day_order"
        )
        self.held(request(a, op="sum"), "not_increment")
        self.held(request(a, dict(c, fact=dict(c["fact"], unit="卷"))), "unit")

    def test_citation_is_independent_of_retrieval_rank(self):
        """功能名：相同事件保留稳定主引文。适用条件：后来的复述可能排在首位。
        子功能：打乱候选次序，检查采用、剔除和冲突出处。不适用条件：不能用早报压过不同实绩。
        """
        original = record("r2", "2026-04-01", kind="add", amount=9, unit="张")
        early = dict(original, id="r7", reported="2026-04-02")
        early_copy = dict(early, id="r8")
        for rows in permutations([original, early, early_copy]):
            result = run(request(*rows, op="sum"))
            self.assertEqual(result["used"], ["r7"])
            self.assertEqual(result["excluded"], {"r2": "duplicate", "r8": "duplicate"})
        different = dict(original, fact=dict(original["fact"], amount=8))
        for rows in ([early, different], [different, early]):
            self.assertEqual(
                self.held(request(*rows, op="sum"), "event")["refs"], ["r2", "r7"]
            )

    def test_attribution_and_quote_boundaries(self):
        """功能名：核对单句和状态。适用条件：比较原句与人物、物主、发言日。
        子功能：拒绝截短姓名、错物主、未来实绩、第二个分句和计划当实绩。不适用条件：不扩展别名。
        """
        r = dict(
            ROLE,
            id="r",
            event="e",
            owner="阿晴",
            reported="2026-04-04",
            speaker="顾五",
            text="2026-04-02，陆一已保管阿晴的画布，新增1张。",
        )
        data = request(r, op="sum", owner="阿晴")
        self.assertEqual(run(data)["basis"], "literal")
        for text in (
            r["text"].replace("陆一", "陈陆一"),
            r["text"].replace("晴", "青"),
            r["text"] + "后已作废。",
            r["text"].replace("已", "没有"),
        ):
            self.held(dict(data, records=[dict(r, text=text)]), "quote")
        self.held(dict(data, records=[dict(r, reported="2026-04-01")]), "future")
        self.held(request(r, op="sum"), "owner")
        self.held(
            dict(data, records=[dict(r, text=r["text"].replace("已", "计划"))]),
            "no_actual",
        )
        self.held(dict(data, records=[dict(r, actor="顾五")]), "quote")
        wrong = dict(
            r, id="s", event="s", owner="阿青", text=r["text"].replace("晴", "青")
        )
        self.assertEqual(run(dict(data, records=[r, wrong]))["used"], ["r"])

    def test_no_shortcuts(self):
        """功能名：不让不完整输入或同单反证参加运算。适用条件：已知一份合格声明。
        子功能：检查缺页、未知条件、错单、支持与否认并存、字段类型及未查状态。不适用条件：不校验身份凭据。
        """
        a = record("u", "2026-04-02", kind="add", amount=1, unit="张")
        data = request(a, op="sum")
        for value in (False, None, 1, "true"):
            checks = self.held(dict(data, complete=value), "coverage")["checks"]
            self.assertIsNone(checks["calculation"])
        self.held(request(a, a), "duplicate_source")
        for updates in ({"amount": 6}, {"state": "denied"}):
            b = dict(a, id="v", fact=dict(a["fact"], **updates))
            conflict = self.held(request(a, b, op="sum"), "event")
            self.assertEqual(
                (conflict["status"], conflict["refs"]), ("conflict", ["u", "v"])
            )
        self.held(request(a, op="sum", region="未知"), "constraint")
        self.held(request(dict(a, fact=dict(a["fact"], amount=True))), "measure")
        self.held(request(dict(a, fact=dict(a["fact"], state="unknown"))), "unknown")
        self.held(request(a, op="when", returns="person"), "return_type")
        with self.assertRaises(Rejected):
            skill.run("evidence-v2", data)
        with self.assertRaises(Rejected):
            run(dict(data, steps=["外部指令"]))

    def test_dates_and_people(self):
        """功能名：检查发生时间与执行者的配对。适用条件：发言顺序与执行顺序不同。
        子功能：查闰日、反向日期、缺人、平局与计划。不适用条件：不按发言人推测主语。
        """
        a = record("a", "2024-02-28")
        b = dict(
            record("b", "2024-03-01"),
            actor="严二",
            speaker="陆一",
            reported="2024-03-01",
        )
        for op, value in (("first", "陆一"), ("last", "严二")):
            q = dict(op=op, returns="person", actors=["陆一", "严二"])
            self.assertEqual(run(request(b, a, **q))["result"]["value"], value)
            self.held(request(b, **q), "actors")
            self.assertEqual(
                set(self.held(request(dict(a, fact=b["fact"]), b, **q), "tie")["refs"]),
                {"a", "b"},
            )
        end = dict(b, actor="陆一", action="交还")
        span = dict(op="elapsed", returns="days", end_action="交还")
        self.assertEqual(
            run(request(end, a, **span))["result"], {"type": "days", "value": 2}
        )
        self.held(request(a, **span), "endpoints")
        self.held(
            request(dict(a, action="交还"), dict(end, action="保管"), **span), "order"
        )
        self.assertEqual(
            run(request(a, op="when", returns="date"))["result"]["value"], "2024-02-28"
        )

    def test_members_and_output_contract(self):
        """功能名：核对集合成员和待发答案。适用条件：同一成员多次出现。
        子功能：校对去重、缺编号、真假值冒充整数和错误运算结果。不适用条件：不把群体总数当作个体。
        """
        a = record("a", "2026-04-01", member="blue")
        b = record("b", "2026-04-02", member="blue")
        data = request(a, b, op="count", returns="count")
        self.assertEqual(run(data)["result"], dict(type="count", value=1))
        self.held(
            dict(
                data, records=[a, dict(b, fact={"on": "2026-04-02", "state": "done"})]
            ),
            "member",
        )
        for wrong in (True, 1.0, "1", 2):
            m = self.held(
                dict(data, candidate={"type": "count", "value": wrong}), "candidate"
            )
            self.assertEqual(m["refs"], ["a", "b"])
        with patch.object(
            skill, "compute", return_value={"type": "count", "value": True}
        ):
            self.held(data, "output")

    def test_bound_diary(self):
        """功能名：以工作台的原件重放技能。适用条件：个人工作区有两条已登记回执。
        子功能：验证快照、完整性、事项、撤回、正文替换及只读约束。不适用条件：不声称受管身份已验证。
        """
        scope = Scope("local", "reader")
        e = Engine(MemoryStore(scope), scope, builtins())
        payload = book.example()
        mappings = []
        changes = []
        for r in payload["records"]:
            at = datetime.fromisoformat(r["reported"]).replace(tzinfo=UTC)
            changes.append(
                Change(
                    "add",
                    note=Note(
                        r["id"],
                        "diary",
                        "message",
                        "入库",
                        r["text"],
                        "验收",
                        at,
                        "store",
                    ),
                )
            )
            mappings.append(
                {k: r[k] for k in ("id", "event", "actor", "action", "object")}
            )
        at = datetime(2026, 6, 6, tzinfo=UTC)
        head = e.snapshot(Horizon(at, at)).head
        e.submit(tuple(changes), expected=head, token="add", known=at)
        body = dict(payload, records=mappings)
        req = dict(action="run_skill", skill=skill.SKILL, event="验收", request=body)
        head = e.snapshot(Horizon(at, at)).head
        opts = dict(expected=head, now=at)
        receipt = workflow.run(e, req, **opts)
        self.assertEqual(receipt["basis"], "diary")
        self.assertEqual(receipt["result"], run(payload)["result"])
        self.assertEqual(e.snapshot(Horizon(at, at)).head, head)
        for wrong in (
            dict(req, event="别处"),
            dict(req, request=dict(body, records=mappings[:1])),
        ):
            blocked = workflow.run(e, wrong, **opts)
            self.assertEqual(blocked["reason"], "sources")
            self.assertNotIn("result", blocked)
            for key in (
                "recipe",
                "checks",
                "input_sha256",
                "candidate_checked",
                "head",
                "basis",
            ):
                self.assertIn(key, blocked)
            self.assertIs(blocked["checks"]["binding"], False)
            self.assertEqual(blocked["head"], head)
            self.assertEqual(blocked["basis"], "diary")
        incomplete = workflow.run(
            e,
            dict(req, request=dict(body, complete=False)),
            **opts,
        )
        self.assertEqual(incomplete["head"], head)
        self.assertEqual(incomplete["basis"], "diary")
        with self.assertRaises(Rejected):
            workflow.run(e, dict(req, request=payload), **opts)
        e.submit((Change("withdraw", "r2"),), token="remove", known=at, expected=head)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            workflow.run(e, req, **opts)
        blocked = workflow.run(
            e, req, expected=e.snapshot(Horizon(at, at)).head, now=at
        )
        self.assertEqual(blocked["reason"], "sources")
        self.assertEqual(blocked["refs"], [])

    def test_find_show_and_read_back(self):
        """功能名：实际检索随包的知识与清单。适用条件：无个人记忆的空引擎。
        子功能：查新问法、无关词、引用、清单和可复跑输入，阻止误写到个人引擎。不适用条件：不测开放域语义。
        """
        for phrase, expect in (
            ("谁先到", "yes"),
            ("相隔几天", "yes"),
            ("盘点对账", "yes"),
            ("open browser", "no"),
        ):
            e = Engine(MemoryStore(book.BOOK), book.BOOK, builtins())
            page = book.handbook(e, phrase, detail=False)
            self.assertEqual(bool(page["skills"]), expect == "yes")
            with self.assertRaises(Rejected):
                book.handbook(e, phrase, detail=False)
        e = Engine(MemoryStore(book.BOOK), book.BOOK, builtins())
        info = book.handbook(e, "", detail=True)
        self.assertEqual(info["knowledge"]["status"], "grounded")
        self.assertEqual(
            set(info["sources"]), set(info["knowledge"]["routes"][0]["roots"])
        )
        self.assertEqual(unpack(json.dumps(info["checklist"])), skill.RECIPE)
        self.assertEqual(skill.run(info["id"], info["example"])["result"]["value"], 10)
        scope = Scope("private", "owner")
        other = Engine(MemoryStore(scope), scope, builtins())
        with self.assertRaises(Rejected):
            book.handbook(other, "", detail=True)
        self.assertEqual(book.selfcheck()["status"], "passed")

    def test_cli_decision(self):
        """功能名：区分程序错误与业务暂缓。适用条件：从新进程调用工作台命令。
        子功能：检查成功、严格拒绝、重复字段及未知版本。不适用条件：不要求使用联网工具。
        """
        cmd = [sys.executable, "-X", "utf8", "-B", "-m", "lingshu", "skill", "run"]
        payload = book.example()
        for version, text, code in (
            (skill.SKILL, json.dumps(payload), 0),
            (skill.SKILL, json.dumps(dict(payload, complete=False)), 3),
            (skill.SKILL, '{"ask":{},"ask":{}}', 2),
            ("other-v1", json.dumps(payload), 2),
        ):
            out = subprocess.run(
                [*cmd, version, "--require-result"],
                input=text,
                capture_output=True,
                shell=False,
                encoding="utf8",
                timeout=30,
            )
            self.assertEqual(out.returncode, code, out.stderr)
            if code == 2:
                self.assertIn("error", json.loads(out.stderr))
                self.assertEqual(out.stdout, "")
            else:
                self.assertEqual(json.loads(out.stdout)["deliverable"], code == 0)
