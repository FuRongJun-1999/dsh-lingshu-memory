"""交接核对单的独立预期。测试材料不含任何真实会话。"""

import ast
import re
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.plugins.search import builtins
from lingshu.plugins.turn_receipt import MAX_LOG_BYTES, verify
from lingshu.studio.session import Session
from lingshu.workflow import run

NOW = datetime(2026, 1, 1, tzinfo=UTC)
EVENT = "布展"


def record(code, title, body="原话", *, event=EVENT, part="diary", **extra):
    """功能名：给独立判断准备固定原件。
    适用条件：同一合成时钟及明确的来源编号。
    子功能：允许切换事项、部件和依据，构造不同来源的同题反例。
    不适用条件：不从实际检索结果生成预期。
    """
    kind = {"diary": "message", "library": "claim", "contacts": "agreement"}[part]
    return Note(code, part, kind, title, body, event, NOW, code, **extra)


class ChecklistTests(unittest.TestCase):
    def setUp(self):
        """功能名：建立一份需要事实与规则的空白任务。
        适用条件：每个用例使用新内存库和相同时间。
        子功能：显式声明两项要求，其中第二项须确认原件版本。
        不适用条件：不把声明写成事实。
        """
        scope = Scope("project", "owner")
        self.engine = Engine(MemoryStore(scope), scope, builtins("exact"))
        self.needs = [
            {"title": "数量", "kind": "fact"},
            {"title": "取整", "kind": "rule"},
        ]

    def submit(self, *changes):
        """功能名：在当前版本追加一批改变。
        适用条件：传入试验原件或明确操作。
        子功能：给不同批次分配不同标记并校对前序版本。
        不适用条件：不用来模拟重复操作。
        """
        log = self.engine.store.read()
        return self.engine.submit(
            tuple(
                c if isinstance(c, Change) else Change("add", note=c) for c in changes
            ),
            expected=log.head,
            token=f"trial-{len(log.commits)}",
            known=NOW,
        )

    def request(
        self,
        action="preview_checklist",
        *,
        engine=None,
        at=NOW,
        expected=None,
        **fields,
    ):
        """功能名：按实际工作流调用核对单。
        适用条件：一个账本和一项合成事项。
        子功能：允许更换读者、时间和快照，透传待验证参数。
        不适用条件：不跳过操作字段检查。
        """
        return run(
            engine or self.engine,
            {"action": action, "event": EVENT, **fields},
            expected=expected or self.engine.store.read().head,
            now=at,
        )

    def test_change_requires_explicit_approval(self):
        """功能名：分开测试事实更新与规则重核。
        适用条件：一项声明，两个版本和无关旁注。
        子功能：从缺规则到主动认可，换版后核对留白和来源。
        不适用条件：不根据正文猜测新约定和旧约定等价。
        """
        self.submit(record("count", "数量"), record("aside", "旁注", "取整请另行核对"))
        first = self.request(needs=self.needs)
        self.assertEqual(
            [r["status"] for r in first["packet"]["results"]], ["found", "missing_rule"]
        )
        self.submit(record("rule", "取整", "余数进一", part="library"))
        pending = self.request(needs=self.needs)
        self.assertEqual(pending["packet"]["results"][1]["status"], "confirm_rule")
        self.assertEqual(pending["candidates"], [None, "rule"])
        self.needs[1]["pin"] = "rule"
        saved = self.request(
            "save_checklist", token="approve", name="布展前", needs=self.needs
        )
        sheet = saved["ids"][0]
        current = self.request("read_checklist", id=sheet)
        self.assertEqual(current["status"], "complete")
        self.assertEqual([n["id"] for n in current["sources"]], ["count", "rule"])
        self.submit(
            Change("correct", "count", record("count2", "数量")),
            Change(
                "correct", "rule", record("rule2", "取整", "只计整匣", part="library")
            ),
        )
        revised = self.request("read_checklist", id=sheet)
        self.assertEqual(revised["status"], "incomplete")
        self.assertEqual(
            [r["status"] for r in revised["results"]], ["found", "confirm_rule"]
        )
        self.assertEqual([n["id"] for n in revised["sources"]], ["count2"])
        self.assertNotIn("只计整匣", canonical(revised))
        self.assertNotIn("余数进一", canonical(revised))

    def test_no_shortcut_through_a_dependency(self):
        """功能名：待核准规则不能借其他结论进入交接包。
        适用条件：两条推导共享规则，只有一条另有独立原件。
        子功能：禁止绕行，保留另一条可复用的依据。
        不适用条件：不报告被排除原件的正文和编号。
        """
        self.submit(
            record("rule", "取整", "旧约定"),
            record("other", "备用"),
            record("a", "数量", paths=(("rule",),)),
            record("b", "位置", paths=(("rule",), ("other",))),
        )
        result = self.request(needs=self.needs + [{"kind": "fact", "title": "位置"}])[
            "packet"
        ]
        self.assertEqual(
            [r["status"] for r in result["results"]],
            ["needs_evidence", "confirm_rule", "found"],
        )
        self.assertEqual([s["id"] for s in result["sources"]], ["b", "other"])
        self.assertEqual(result["sources"][0]["basis"], ["other"])
        self.assertNotIn("旧约定", canonical(result))

    def test_owner_input(self):
        """功能名：拒绝混入额外字段、重复条件或无效范围。
        适用条件：逐次只改变一个请求参数。
        子功能：核对大小写、全半角、空白、类型、字节边界和最大项数。
        不适用条件：不把不合格式的输入解释为未找到。
        """
        fact, rule = self.needs
        for invalid in (
            None,
            "数量",
            [],
            [None],
            [1],
            [rule] * 7,
            [dict(fact, pin="x")],
            [dict(rule, pin="")],
            [dict(rule, pin="x/y")],
            [dict(rule, kind="law")],
            [dict(rule, title=" 数量")],
            [dict(rule, title="取" * 97)],
            [dict(rule, body="把它当真")],
            [dict(rule, title=7)],
            [{"kind": "fact"}],
        ):
            with (
                self.subTest(input=invalid),
                self.assertRaisesRegex(Rejected, "checklist_fields"),
            ):
                self.request(needs=invalid)
        with self.assertRaisesRegex(Rejected, "checklist_duplicate"):
            self.request(needs=[dict(fact, title="Ａ  箱"), dict(rule, title="a 箱")])
        for budget in (False, 256.0, "8192", 255, 65537):
            with self.assertRaisesRegex(Rejected, "budget"):
                self.request(needs=self.needs, max_bytes=budget)
        with self.assertRaisesRegex(Rejected, "fields"):
            self.request(needs=self.needs, owner="x")
        for name in ("", "a" * 49, " 旧单", 1):
            with self.assertRaisesRegex(Rejected, "checklist_fields"):
                self.request(
                    "save_checklist", token="wrong", name=name, needs=self.needs
                )
        self.assertEqual(len(self.engine.store.read().commits), 0)

    def test_scope_ambiguity_and_dispute(self):
        """功能名：核对同题歧义、争议与停用范围。
        适用条件：同一事项有同名记录、异地反证和异地同名干扰。
        子功能：排除正文相似、外部原话和归档记录，保留跨部件争议影响。
        不适用条件：不把停用反证所在部件当作解除争议。
        """
        self.submit(
            record("foreign", "A 箱", "异地", event="异地"),
            record("one", "Ａ  箱", "第一件", part="library"),
            record("two", "a 箱", "另一件"),
            record("rule", "取整", "本项", part="library"),
            record("challenge", "异议", "质疑", against=("rule",), event="异地"),
        )
        needs = [dict(self.needs[0], title="A 箱"), self.needs[1]]
        result = self.request(needs=needs)
        self.assertEqual(
            [r["status"] for r in result["packet"]["results"]],
            ["ambiguous", "disputed"],
        )
        self.assertEqual(result["packet"]["sources"], [])
        self.assertEqual(result["candidates"], [None, None])
        self.submit(Change("archive", "two"))
        e = self.engine
        only = Engine(e.store, e.scope, e.registry.subset(("library",)))
        for engine in (e, only):
            current = self.request(engine=engine, needs=needs)["packet"]
            self.assertEqual(
                [r["status"] for r in current["results"]], ["found", "disputed"]
            )
            self.assertEqual([r["id"] for r in current["sources"]], ["one"])
            self.assertNotIn("异地", canonical(current))
            self.assertNotIn("质疑", canonical(current))

    def test_evidence_and_expiry(self):
        """功能名：检验依据来源、有效期与坏确认。
        适用条件：一个限时事实和一个不符合规则条件的观察。
        子功能：拒绝错指、转述替代和过期事实，恢复为明确陈述后要求重核。
        不适用条件：过期不等于反证，观察不等于决定。
        """
        end = NOW + timedelta(seconds=1)
        self.submit(
            record("x", "数量", until=end), record("y", "取整", origin="observed")
        )
        result = self.request(needs=self.needs)
        self.assertEqual(
            [r["status"] for r in result["packet"]["results"]],
            ["found", "needs_rule_source"],
        )
        self.assertEqual(result["candidates"], [None, None])
        later = self.request(needs=self.needs, at=end)["packet"]
        self.assertEqual(later["results"][0]["status"], "missing_fact")
        self.assertEqual(later["sources"], [])
        self.submit(Change("correct", "y", record("z", "取整", "甲")))
        for pin in ("y", "x", "nobody"):
            stale = [self.needs[0], dict(self.needs[1], pin=pin)]
            self.assertEqual(self.request(needs=stale)["candidates"], [None, "z"])
            with self.assertRaisesRegex(Rejected, "checklist_pin"):
                self.request("save_checklist", name="甲", needs=stale, token="bad")
        self.submit(Change("correct", "z", record("d", "取整", "甲", paths=(("x",),))))
        derived = self.request(needs=self.needs)
        self.assertEqual(derived["packet"]["results"][1]["status"], "needs_rule_source")
        self.assertEqual(derived["candidates"], [None, None])

    def test_version_replay_and_scope(self):
        """功能名：按旧快照重放明确请求，并隔离外部部件范围。
        适用条件：第一版缺规则，第二版改名并确认，第三次停用。
        子功能：同标记重放、异内容冲突、旧单失效、无权范围和控制记录隔离。
        不适用条件：确认不构成授权，停用不抹除历史。
        """
        e = self.engine
        self.submit(record("x", "数量"), record("y", "取整"))
        old = e.store.read().head
        params = {"needs": self.needs, "name": "甲", "token": "save", "expected": old}
        saved = self.request("save_checklist", **params)
        sheet = saved["ids"][0]
        self.assertEqual(
            self.request("checklists")["sheets"],
            [{"id": sheet, "name": "甲", "needs": self.needs}],
        )
        self.assertNotIn(sheet, e.snapshot(Horizon(NOW, NOW)).editions)
        self.assertEqual(
            self.request(needs=[{"title": "甲", "kind": "fact"}])["packet"]["sources"],
            [],
        )
        with self.assertRaisesRegex(Rejected, "checklist_name"):
            self.request("save_checklist", name="甲", needs=self.needs, token="copy")
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.request("save_checklist", **dict(params, name="乙"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.request("save_checklist", **dict(params, token="other"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.request(needs=self.needs, expected=old)
        with self.assertRaisesRegex(Rejected, "checklist_unavailable"):
            self.request("read_checklist", id=sheet, event="别处")
        only = Engine(e.store, e.scope, e.registry.subset(("library",)))
        self.assertFalse(self.request("checklists", engine=only)["sheets"])
        with self.assertRaisesRegex(Rejected, "checklist_unavailable"):
            self.request("read_checklist", id=sheet, engine=only)
        for other, reason in (
            (Engine(e.store, e.scope, e.registry.subset(("diary",))), "unavailable"),
            (Engine(e.store, e.scope, e.registry, paused=True), "paused"),
        ):
            with self.assertRaisesRegex(Rejected, reason):
                self.request("checklists", engine=other)
        bound = [self.needs[0], dict(self.needs[1], pin="y")]
        new = self.request(
            "save_checklist", needs=bound, name="乙", token="version", previous=sheet
        )["ids"][0]
        self.assertNotEqual(new, sheet)
        replay = self.request("save_checklist", **params)
        self.assertTrue(replay["duplicate"])
        self.assertEqual(replay["digest"], saved["digest"])
        with self.assertRaisesRegex(Rejected, "checklist_unavailable"):
            self.request("read_checklist", id=sheet)
        self.assertEqual(self.request("read_checklist", id=new)["status"], "complete")
        removal = {"id": new, "token": "retire", "expected": e.store.read().head}
        self.request("retire_checklist", **removal)
        self.assertTrue(self.request("retire_checklist", **removal)["duplicate"])
        self.assertFalse(self.request("checklists")["sheets"])
        with self.assertRaisesRegex(Rejected, "checklist_unavailable"):
            self.request("read_checklist", id=new)
        self.assertEqual(len(e.store.read().commits), 4)

    def test_full_packet_boundary(self):
        """功能名：用完整序列化枚举六条件下的最优可交付子集。
        适用条件：六个不同成本的题名，含同价项、共享依据及转义字符。
        子功能：逐个组合实际写出完整对象，在每个长度及少一字节处比较覆盖、顺序和原话去重。
        不适用条件：每项只有一条已知依据，不验证多路径最小化。
        """
        titles = ["甲", "乙", "丙", "丁", "戊", "己"]
        needs = [{"title": t, "kind": "fact"} for t in titles]
        self.submit(record("support", "依据", '确认 "A" ' + "🍐" * 80))
        self.submit(
            *[
                record(
                    f"n{i}",
                    t,
                    ('字\\\n"' * n),
                    paths=(("support",),) if i in (2, 3) else (),
                )
                for i, (t, n) in enumerate(
                    zip(titles, (9, 9, 1, 1, 81, 200), strict=True)
                )
            ]
        )
        saved = self.request("save_checklist", token="save", name="六项", needs=needs)
        sheet = saved["ids"][0]
        full = self.request("read_checklist", id=sheet, max_bytes=65536)
        self.assertEqual(full["status"], "complete")
        docs = {s["id"]: s for s in full["sources"]}
        self.assertEqual(len(docs), 7)
        variants = []
        for number in range(7):
            for chosen in combinations(range(6), number):
                expected = {
                    "head": saved["digest"],
                    "event": EVENT,
                    "checklist": sheet,
                    "status": "complete" if number == 6 else "incomplete",
                    "results": [],
                    "sources": [],
                }
                for i, need in enumerate(needs):
                    row = dict(need, status="budget")
                    if i in chosen:
                        key = f"n{i}"
                        row.update(status="found", id=key)
                        expected["sources"].append(docs[key])
                        if i in (2, 3) and docs["support"] not in expected["sources"]:
                            expected["sources"].append(docs["support"])
                    expected["results"].append(row)
                variants.append(
                    (-number, len(canonical(expected).encode()), chosen, expected)
                )
        self.assertEqual(len(variants), 64)
        budgets = sorted({n - diff for _, n, _, _ in variants for diff in (0, 1)})
        for maximum in budgets:
            with self.subTest(maximum=maximum):
                options = [v for v in variants if v[1] <= maximum]
                best = min(options)[-1] if options else {"status": "budget"}
                packet = self.request("read_checklist", id=sheet, max_bytes=maximum)
                self.assertEqual(packet, best)
                preview = self.request(needs=needs, max_bytes=maximum)
                self.assertEqual(preview["bytes"], len(canonical(best).encode()))
                if options:
                    self.assertEqual(preview["packet"]["results"], best["results"])
                    self.assertEqual(preview["packet"]["sources"], best["sources"])

    def test_race_and_restricted_host(self):
        """功能名：复查交付前撤回与工具绑定。
        适用条件：工具只接受固定的交接单号。
        子功能：禁止临时改题与公开标题，模拟最终序列化期间原件被撤回。
        不适用条件：不能在交付后撤回已经发出的字节。
        """
        e = self.engine
        self.submit(
            record("count", "数量", "十三"), record("unapproved", "取整", "进一")
        )
        sheet = self.request(
            "save_checklist", name="盘点", needs=self.needs, token="save"
        )["ids"][0]
        args = {
            "store": e.store,
            "registry": e.registry,
            "event": EVENT,
            "queries": None,
            "now": NOW,
            "sheet": sheet,
        }
        for extra in ({"queries": ["数量"]}, {"show_titles": True}):
            with self.assertRaisesRegex(Rejected, "queries"):
                _read_batch(**dict(args, **extra))
        wire = _read_batch(**args)
        for word in ("进一", "unapproved", "owner", "project", "candidates", "盘点"):
            self.assertNotIn(word, wire)
        self.assertIn("十三", wire)
        with (
            patch("lingshu.codex_mcp.canonical", side_effect=self._withdraw_on_send),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            _read_batch(**args)
        self.assertNotIn("十三", _read_batch(**args))

    def _withdraw_on_send(self, packet):
        """功能名：模拟持有人在封包时撤回一项数量。
        适用条件：当前包已包含数量。
        子功能：核对旧结果后改动真实内存库，保留旧文本供外层检测。
        不适用条件：不用于常规读请求。
        """
        self.assertEqual(packet["sources"][0]["id"], "count")
        self.submit(Change("withdraw", "count"))
        return canonical(packet)

    def test_conditional_subjects(self):
        """功能名：按同一适用对象核对默认项与临时例外。
        适用条件：经历同一时段的两个具名例外。
        子功能：验证唯一对象、不同对象和合并题名歧义，期满后恢复默认。
        不适用条件：不跨对象拼接依据。
        """
        end = NOW + timedelta(minutes=10)
        self.submit(
            Note(
                "normal", "contacts", "preference", "容量", "五", "布展", NOW, "owner"
            ),
            record("north", "北馆安排"),
            record("south", "南馆安排"),
        )
        for code, subject, amount in (
            ("north-override", "北馆", "三"),
            ("south-override", "南馆", "四"),
        ):
            self.submit(
                Change(
                    "override",
                    "normal",
                    Note(
                        code,
                        "contacts",
                        "preference",
                        "容量",
                        amount,
                        EVENT,
                        NOW,
                        "owner",
                        until=end,
                    ),
                    subject=subject,
                )
            )
        needs = [{"kind": "fact", "title": n} for n in ("容量", "北馆安排", "南馆安排")]
        packet = self.request(needs=needs[:2])["packet"]
        self.assertEqual(
            [s["id"] for s in packet["sources"]], ["north-override", "north"]
        )
        for combination in (needs, [{"kind": "fact", "title": "北馆与南馆"}]):
            result = self.request(needs=combination)["packet"]
            self.assertTrue(all(r["status"] == "ambiguous" for r in result["results"]))
            self.assertEqual(result["sources"], [])
        current = self.request(needs=needs, at=end)["packet"]
        self.assertEqual(
            [s["id"] for s in current["sources"]], ["normal", "north", "south"]
        )

    def test_registry_kinds_and_owner_controls(self):
        """功能名：核对同名部件更换种类与管理操作边界。
        适用条件：存在一张有效核对单，之后替换同名阅读器。
        子功能：缺核对种类时隐藏页面入口，其他种类变化后拒绝继续用旧单，并拦截普通界面撤回。
        不适用条件：不许诺识别阅读器内部算法的变化。
        """
        e = self.engine
        self.submit(record("count", "数量"))
        sheet = self.request(
            "save_checklist", name="盘点", needs=self.needs, token="save"
        )["ids"][0]
        session = Session(e.store, registry=e.registry, clock=lambda: NOW)
        self.assertTrue(session.summary()["checklist"])
        self.assertNotIn(
            "checklist",
            next(p for p in session.summary()["plugins"] if p["id"] == "library")[
                "kinds"
            ],
        )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            session.request(
                {
                    "op": "write",
                    "config": session.config,
                    "expected": e.store.read().head,
                    "token": "bypass",
                    "change": {"op": "withdraw", "target": sheet},
                }
            )
        lib = e.registry.readers["library"]
        for disabled in ("checklist", "hypothesis"):
            registry = e.registry.replace(
                replace(lib, kinds=tuple(k for k in lib.kinds if k != disabled))
            )
            summary = Session(e.store, registry=registry, clock=lambda: NOW).summary()
            self.assertEqual(summary["checklist"], disabled != "checklist")
            other = Engine(e.store, e.scope, registry)
            with self.assertRaisesRegex(Rejected, "unavailable"):
                self.request("read_checklist", engine=other, id=sheet)

    def test_subject_case_does_not_drop_exception(self):
        """功能名：防止大小写变动绕过特定对象的临时例外。
        适用条件：题名允许折叠大小写，但适用对象按原名区分。
        子功能：只有规范化后才识别的对象须保留歧义，其他事项的对象不能影响本单。
        不适用条件：不把规范化相似当成同一对象。
        """
        for code, event, subject in (("local", EVENT, "A馆"), ("other", "异地", "B馆")):
            self.submit(
                Note(code, "contacts", "preference", "容量", "五", event, NOW, "owner")
            )
            temp = Note(
                code + "-temp",
                "contacts",
                "preference",
                "容量",
                "三",
                event,
                NOW,
                "owner",
                until=NOW + timedelta(days=1),
            )
            self.submit(Change("override", code, temp, subject=subject))
        self.submit(record("a", "A馆安排"), record("b", "B馆安排"))
        needs = [{"kind": "fact", "title": n} for n in ("容量", "a馆安排")]
        folded = self.request(needs=needs)["packet"]
        self.assertEqual(
            [r["status"] for r in folded["results"]], ["ambiguous", "ambiguous"]
        )
        self.assertEqual(folded["sources"], [])
        both = needs[:1] + [
            {"kind": "fact", "title": n} for n in ("A馆安排", "B馆安排")
        ]
        self.assertEqual(
            [r["id"] for r in self.request(needs=both)["packet"]["sources"]],
            ["local-temp", "a", "b"],
        )


TOOL = "check_handoff"


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        """功能名：构造从启动到答复的最小单轮事件。
        适用条件：本地合成资料仅一项命中，另有一个间接依据。
        子功能：独立指定成功调用、原始文本、答复和直接引用。
        不适用条件：不把测试构造的日志当成真实 Codex 使用证据。
        """
        self.packet = {
            "head": "a" * 64,
            "status": "complete",
            "checklist": "checklist-1",
            "event": EVENT,
            "results": [
                {"kind": "fact", "title": "数量", "id": "n", "status": "found"}
            ],
            "sources": [
                {"id": "n", "body": "数量为十", "basis": ["source"]},
                {"id": "source", "body": "清单"},
            ],
        }
        self.start = {
            "type": "mcp_tool_call",
            "id": "i",
            "server": "lingshu_studio",
            "tool": TOOL,
            "arguments": {},
            "status": "in_progress",
        }
        self.finish = dict(
            self.start,
            status="completed",
            result={"content": [{"type": "text", "text": canonical(self.packet)}]},
        )
        self.message = {
            "type": "agent_message",
            "id": "reply",
            "text": canonical({"answer": "10", "sources": ["n"]}),
        }
        self.events = [
            {"type": "thread.started", "thread_id": "local"},
            {"type": "turn.started"},
            {"type": "item.started", "item": self.start},
            {"type": "item.completed", "item": self.finish},
            {"type": "item.completed", "item": self.message},
            {"type": "turn.completed"},
        ]

    def log(self, events=None):
        """功能名：以真实换行符编码给定事件列。
        适用条件：调用者给出有序的合成对象列表。
        子功能：逐行生成紧凑文本并编码为字节。
        不适用条件：不修复或拼接连续会话。
        """
        data = self.events if events is None else events
        return ("\r\n".join(canonical(x) for x in data) + "\r\n").encode()

    def status(self, wanted, events=None, *, raw=None):
        """功能名：对照指定的单轮预期判定。
        适用条件：传入事件或故意截断的原始字节。
        子功能：逐项比较状态并检查输出不含正文、回答和编号。
        不适用条件：不从被测结果生成正确预期。
        """
        outcome = verify(
            self.log(events) if raw is None else raw, canonical(self.packet), TOOL
        )
        self.assertEqual(outcome["status"], wanted)
        self.assertLessEqual(
            outcome.keys(),
            {"found", "required", "matched", "status", "cited", "transport_warnings"},
        )
        return outcome

    def test_transport_and_semantic_limit(self):
        """功能名：区分重连、原件一致、引用正确和数值正确。
        适用条件：事件含受支持的传输重试且调用确已完成。
        子功能：计数重连与回退，验证带字节序标记的输入，保留答案算错仍可通过引用检查的反例。
        不适用条件：不能从引用对齐推出计算正确或用户授权。
        """
        self.assertEqual(
            self.status("checked", raw=b"\xef\xbb\xbf" + self.log()),
            {
                "status": "checked",
                "found": 1,
                "required": 1,
                "cited": True,
                "matched": True,
                "transport_warnings": 0,
            },
        )
        events = (
            self.events[:2]
            + [
                {"type": "error", "message": "Reconnecting... 2/5"},
                {
                    "type": "item.completed",
                    "item": {
                        "type": "error",
                        "message": "Falling back from WebSockets to HTTPS transport.",
                    },
                },
            ]
            + self.events[2:]
        )
        self.assertEqual(self.status("checked", events)["transport_warnings"], 2)
        self.message["text"] = canonical({"answer": "999", "sources": ["n"]})
        self.assertTrue(self.status("checked")["cited"])
        self.status(
            "invalid_log",
            self.events[:-1]
            + [{"type": "error", "message": "服务不可用"}, self.events[-1]],
        )
        self.status(
            "bad_answer",
            self.events[:-1]
            + [{"type": "error", "message": "Reconnecting... 2/5"}, self.events[-1]],
        )

    def test_malformed_and_extra_events(self):
        """功能名：拒绝拼接、截断、多轮、非法编码与无关操作。
        适用条件：受限单工具回执。
        子功能：核对入口顺序、工具身份、起止事件和输入大小上限。
        不适用条件：不支持多工具或多轮回放。
        """
        for raw in (
            b"",
            b"\xff",
            b'{"type":"thread.started","type":"thread.started"}\n'
            + self.log()[self.log().index(b"\n") + 1 :],
            self.log() + self.log(),
            self.log()[:-6],
            b"\n" * 4097 + self.log(),
            b" " * MAX_LOG_BYTES + self.log(),
        ):
            self.status("invalid_log", raw=raw)
        events = self.events
        for invalid in (
            events[1:],
            events[:-1],
            events[:2] + events[3:],
            events[:3] + events[4:],
            events[:2] + events[:2] + events[2:],
            events[:3] + [events[2]] + events[3:],
        ):
            self.status("invalid_log", invalid)
        self.status("not_called", events[:2] + events[4:])
        self.status("multiple_calls", events[:4] + events[2:])
        self.status(
            "bad_answer", events[:2] + [events[-2]] + events[2:4] + [events[-1]]
        )
        self.status(
            "unexpected_tool",
            events[:2]
            + [{"type": "item.completed", "item": {"type": "command_execution"}}]
            + events[2:],
        )
        self.finish["id"] = "different"
        self.status("invalid_log")
        self.start["id"] = "different"
        for field, value in (
            ("server", "other"),
            ("tool", "recall"),
            ("arguments", {"queries": []}),
        ):
            prior = self.start[field]
            self.start[field] = self.finish[field] = value
            self.status("unexpected_tool")
            self.start[field] = self.finish[field] = prior

    def test_changed_return_and_bad_answer(self):
        """功能名：按完整文本检查当前快照及最终直接引用。
        适用条件：单次工具已结束且返回文本可比较。
        子功能：分别验证过期、同版变动、重复引用、伪造间接引用、缺项与预算不足。
        不适用条件：不按主题相似度宽松放行。
        """
        source = self.finish["result"]["content"][0]
        for edited, wanted in (
            (dict(self.packet, head="b" * 64), "stale"),
            (dict(self.packet, sources=[]), "mismatch"),
            (dict(self.packet, checklist="other"), "mismatch"),
        ):
            source["text"] = canonical(edited)
            self.assertFalse(self.status(wanted)["matched"])
        source["text"] = canonical(self.packet) + " "
        self.status("mismatch")
        source["text"] = canonical(self.packet)
        for refs in ([], ["source"], ["n", "n"], ["n", "source"], [[]], [123]):
            self.message["text"] = canonical({"answer": "10", "sources": refs})
            self.assertTrue(self.status("wrong_citations")["matched"])
        for reply in (
            "",
            "十",
            '{"answer":"10"}',
            "null",
            '{"answer":"10","answer":"11","sources":["n"]}',
            canonical({"answer": 10, "sources": ["n"]}),
            canonical({"answer": "10", "sources": ["n"], "ok": True}),
        ):
            self.message["text"] = reply
            self.status("bad_answer")
        self.message["text"] = canonical({"answer": "UNKNOWN", "sources": []})
        self.packet.update(
            status="incomplete", results=[{"status": "missing_rule"}], sources=[]
        )
        source["text"] = canonical(self.packet)
        self.assertTrue(self.status("incomplete")["cited"])
        self.packet = {"status": "budget"}
        source["text"] = canonical(self.packet)
        self.assertFalse(self.status("budget")["cited"])

    def test_failed_tool_or_partial_update(self):
        """功能名：拒绝以成功结尾掩盖调用过程中的失败。
        适用条件：工具开始、更新与结束报告各自带有状态。
        子功能：核对失败、缺结果、多个内容块和中间错误，正常进度允许通过。
        不适用条件：不把业务缺件解释成工具失败。
        """
        events = self.events
        for difference in (
            {"status": "failed"},
            {"error": {"message": "不可用"}},
            {"result": None},
            {"result": {"isError": True, **self.finish["result"]}},
            {"result": {"content": self.finish["result"]["content"] * 2}},
        ):
            self.status(
                "failed",
                events[:3]
                + [{"type": "item.completed", "item": dict(self.finish, **difference)}]
                + events[4:],
            )
        for status, wanted in (
            ("in_progress", "checked"),
            ("failed", "failed"),
            ("unknown", "failed"),
        ):
            update = {"type": "item.updated", "item": dict(self.start, status=status)}
            self.status(wanted, events[:3] + [update] + events[3:])
        self.start["error"] = {"message": "中止"}
        self.status("failed")


class ChecklistCards(unittest.TestCase):
    def test_function_evidence(self):
        """功能名：按定义逐项核对交接功能的六要素。
        适用条件：新增模块及本轮修改的旧入口，包含检验函数和页面内具名函数。
        子功能：核对四项中文说明及实测记录的文件名、函数名、验证方式和运行表现。
        不适用条件：不靠格式检查证明内容正确，不覆盖历史未触及的定义及匿名回调。
        """
        root = Path(__file__).resolve().parents[1]
        cards = {}
        for line in (
            (root / "docs/CODEX_CHECKLIST_TESTS.md")
            .read_text(encoding="utf8")
            .splitlines()
        ):
            if not line.startswith("| `") or line.count("|") != 5:
                continue
            path, names, method, result = (
                c.strip() for c in line.strip("|").split("|")
            )
            for name in names.split("、"):
                link = (path.strip("`"), name.strip().strip("`"))
                self.assertNotIn(link, cards)
                self.assertTrue(method and result, link)
                cards[link] = (method, result)
        definitions = {}
        targets = {
            "lingshu/__main__.py": {"run", "annotation"},
            "lingshu/kernel/model.py": {"control_kind"},
            "lingshu/workflow.py": {"run"},
            "lingshu/studio/session.py": {"summary"},
            "lingshu/codex_mcp.py": {"_read_batch", "config", "main", "respond"},
            "lingshu/studio/mcp.py": {"serve", "list_tools", "call_tool"},
            "lingshu/plugins/checklist.py": None,
            "lingshu/plugins/turn_receipt.py": None,
            "scripts/verify_codex_checklist.py": None,
            "scripts/studio_browser.py": {
                "_checklist_draft",
                "test_checklist_confirm_update_and_retire",
                "test_checklist_mobile_and_draft",
                "test_checklist_late_original_and_stale_save",
                "test_checklist_change_scope_or_cancel",
            },
            "tests/test_checklist.py": None,
        }
        for path, selected in targets.items():
            tree = ast.parse((root / path).read_text(encoding="utf8"))
            for f in ast.walk(tree):
                if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if selected is not None and f.name not in selected:
                    continue
                name = f.name
                if name == "setUp":
                    owner = next(
                        c
                        for c in tree.body
                        if isinstance(c, ast.ClassDef) and f in c.body
                    )
                    name = f"{owner.name}.{name}"
                definitions[path, name] = (ast.get_docstring(f) or "").splitlines()
        for path in ("lingshu/studio/app.js", "lingshu/studio/checklist.js"):
            lines = (root / path).read_text(encoding="utf8").splitlines()
            for index, line in enumerate(lines):
                match = re.match(
                    r"(?:export )?(?:async )?function (\w+)\(|const (\w+) = (?:\([^)]*\)|\w+) =>",
                    line.strip(),
                )
                if not match:
                    continue
                name = match[1] or match[2]
                if path.endswith("/app.js") and name not in {
                    "load",
                    "handover",
                    "render",
                }:
                    continue
                definitions[path, name] = [
                    v.strip().removeprefix("// ") for v in lines[index - 4 : index]
                ]
        self.assertEqual(set(definitions), set(cards))
        for entry, description in definitions.items():
            with self.subTest(definition=entry):
                self.assertEqual(
                    [s.partition("：")[0] for s in description],
                    ["功能名", "适用条件", "子功能", "不适用条件"],
                )
                self.assertTrue(all(s.partition("：")[2].strip() for s in description))
