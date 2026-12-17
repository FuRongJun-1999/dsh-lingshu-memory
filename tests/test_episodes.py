"""经历归属、试验读数和工作前提的反例。只用合成材料。"""

import ast
import re
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope, Trial
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.catalog_records import annotation
from lingshu.plugins.search import builtins
from lingshu.plugins.turn_receipt import verify
from lingshu.workflow import run

NOW = datetime(2026, 4, 12, 8, tzinfo=UTC)
EVENT = "雨水收集"
SCOPE = Scope("lab", "keeper")
BASE = Trial("比对刻度", "v2", "check", (("室内", True), ("开盖", False)), True)
PURPOSE = "减少读数误差"
TASK = {
    "purpose": PURPOSE,
    "next": "重画刻度线",
    "wait": None,
    "candidates": [{"name": "绘图员", "kind": "person", "skill": "制图"}],
    "needs": [],
}


def original(ident, kind="event", *, minutes=0, **values):
    """功能名：构造同名同文的合成原件。
    适用条件：以明确来源、时序、种类或结果标签区分样本。
    子功能：隔离题名、正文和身份标志，保留可追查的敏感探针。
    不适用条件：不从产品的角色表生成预期。
    """
    diary = kind not in ("goal", "claim", "method")
    origin = "observed" if kind in ("event", "trial") else "stated"
    return Note(
        ident,
        "diary" if diary else "library",
        kind,
        "只在本机可见的题名",
        "只在本机可见的原文",
        EVENT,
        NOW - timedelta(minutes=minutes),
        "source-" + ident,
        origin=origin,
        **values,
    )


def transcript(packet, answer, *, tool="read_episode"):
    """功能名：合成单轮单工具回执与结构化答卷。
    适用条件：已给出核对包和回复内容。
    子功能：分别编码开始、工具结束、模型答卷和整轮结束。
    不适用条件：合成日志不计作实际模型表现。
    """
    call = {
        "id": "i",
        "server": "lingshu_studio",
        "tool": tool,
        "arguments": {},
        "type": "mcp_tool_call",
        "status": "in_progress",
    }
    result = {"content": [{"type": "text", "text": canonical(packet)}]}
    events = [
        {"type": "thread.started", "thread_id": "local"},
        {"type": "turn.started"},
        {"type": "item.started", "item": call},
        {
            "type": "item.completed",
            "item": dict(call, status="completed", result=result),
        },
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "id": "reply", "text": canonical(answer)},
        },
        {"type": "turn.completed"},
    ]
    return "\n".join(map(canonical, events)).encode()


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        """功能名：为每一题建立含同名人物和异向结果的空白试验库。
        适用条件：内存存储和三个内置部件。
        子功能：写入材料、阅读、计划、开始、完成与三项试验，保留确切编号。
        不适用条件：不接触个人会话或已有工作库。
        """
        self.store = MemoryStore(SCOPE)
        self.engine = Engine(self.store, SCOPE, builtins())
        self.serial = 0
        self.add(
            original("paper", "claim", minutes=6),
            original("message", "message", minutes=6),
            original("read", minutes=5),
            original("plan", "goal", minutes=4),
            original("task", "goal"),
            original("start", minutes=3),
            original("finish", minutes=2),
            original("result", "trial", minutes=1, trial=BASE),
            original("fail", "trial", trial=replace(BASE, passed=False)),
            original("again", "trial", trial=replace(BASE, inputs=BASE.inputs[::-1])),
        )
        self.one = self.call("save_person", name="小林", caption="一号")["ids"][0]
        self.two = self.call("save_person", name="小林", caption="二号")["ids"][0]
        self.call(
            "save_plan",
            target="task",
            previous=None,
            settings={"owner": "主持", "day": "2026-04-13"},
        )
        self.links = {
            "paper": {"id": "paper"},
            "read": {"id": "read", "person": self.two},
            "plan": {"id": "plan", "person": self.one},
            "start": {"id": "start", "person": self.one},
            "finish": {"id": "finish"},
            "result": {"id": "result"},
            "repeat": {"id": "again", "person": self.two},
        }

    def add(self, *items):
        """功能名：按指定时点提交合成材料。
        适用条件：调用者给出原件或明确的版本变更。
        子功能：用现行摘要和唯一请求标记提交一批。
        不适用条件：不手工修改索引或账本。
        """
        self.serial += 1
        self.engine.submit(
            tuple(
                Change("add", note=item) if type(item) is Note else item
                for item in items
            ),
            expected=self.store.read().head,
            token=f"seed-{self.serial}",
            known=NOW,
        )

    def call(
        self, action="read_episode", *, engine=None, expected=None, now=NOW, **args
    ):
        """功能名：从持有人工作流读取、登记或变更一项条件。
        适用条件：指定事项、部件和可选原快照。
        子功能：仅为写入设置唯一标记，按题目传递时间和版本。
        不适用条件：不绕过工作流调用内部校验器。
        """
        if action not in ("save_person", "remove_contact", "save_plan"):
            args.setdefault("event", EVENT)
        if action not in (
            "read_episode",
            "episodes",
            "work_tree",
            "resume_work",
            "read_order",
        ):
            self.serial += 1
            args.setdefault("token", f"edit-{self.serial}")
        return run(
            engine or self.engine,
            dict(action=action, **args),
            expected=expected or self.store.read().head,
            now=now,
        )

    def save(self, links=None, previous=None, **kw):
        """功能名：保存一份合成经历并取得管理编号。
        适用条件：可指定全部或部分阶段及原版。
        子功能：保留空结构和错误字段用于拒绝测试。
        不适用条件：不在测试助手里替调用者修正缺环。
        """
        return self.call(
            "save_episode",
            links=self.links if links is None else links,
            previous=previous,
            **kw,
        )["ids"][0]

    def test_roles_and_change_of_speaker(self):
        """功能名：检验换人后的第一人称边界。
        适用条件：同姓同名的阅读者、计划者、执行者和复测者。
        子功能：不绑定、换人、改名、删除四次复查，同时检查对外最小字段。
        不适用条件：不能据此声称系统能识别真人。
        """
        ident = self.save()
        plain = self.call(id=ident)
        self.assertEqual(plain["self_claims"], [])
        self.assertEqual(set(plain["actors"].values()), {"unbound"})
        self.assertFalse(plain["action_authorized"])
        self.assertEqual(plain["comparison"], "agree")
        self.assertEqual(plain["attribution"], "owner_declaration")
        for secret in (
            self.one,
            self.two,
            "小林",
            "只在本机",
            "source-",
            "室内",
            "开盖",
            EVENT,
        ):
            self.assertNotIn(secret, canonical(plain))
        mine = self.call(id=ident, participant=self.one, include_inputs=True)
        self.assertEqual(
            mine["self_claims"], ["plan", "start", "finish", "recorded_pass"]
        )
        self.assertEqual(mine["actors"]["read"], "other")
        self.assertEqual(
            mine["trial"],
            {
                "method": "比对刻度",
                "version": "v2",
                "split": "check",
                "passed": True,
                "inputs": {"室内": True, "开盖": False},
            },
        )
        other = self.call(id=ident, participant=self.two)
        self.assertEqual(other["self_claims"], ["read", "repeat_pass"])
        self.assertEqual(other["actors"]["start"], "other")
        rev = self.call("save_person", previous=self.one, name="改名")["ids"][0]
        self.assertEqual(
            self.call(id=ident, participant=self.one)["self_claims"],
            mine["self_claims"],
        )
        self.assertEqual(self.call(id=ident, participant=rev)["status"], "unavailable")
        self.call("remove_contact", edition=rev)
        self.assertEqual(
            self.call(id=ident, participant=self.two)["status"], "unavailable"
        )
        self.assertIsNone(self.call("episodes")["cards"][0]["links"])

    def test_partial_experience_never_implies_success(self):
        """功能名：逐段检查未读、读过、计划、开始、中断与完成。
        适用条件：已指定说话者，每次只提供已发生的阶段。
        子功能：逐题预写能说的经历，只有完成且带当次结果才可转述成败。
        不适用条件：未出现的阶段保留未知。
        """
        ident = None
        for stages, claims in (
            (["paper"], []),
            (["paper", "read"], []),
            (["plan"], ["plan"]),
            (["start"], ["start"]),
            (["start", "abort"], ["start", "abort"]),
            (["start", "finish"], ["start", "finish"]),
            (["result"], []),
        ):
            links = {role: self.links.get(role, {"id": "finish"}) for role in stages}
            ident = self.save(links, ident)
            data = self.call(id=ident, participant=self.one)
            self.assertEqual(data["self_claims"], claims)
            self.assertEqual(data["stages"], stages)
            if "result" not in stages:
                self.assertIsNone(data["trial"])
            else:
                self.assertEqual(data["actors"]["start"], "unknown")
                self.assertEqual(data["execution"], "unknown")
        negative = self.save(
            {
                "start": self.links["start"],
                "finish": {"id": "finish"},
                "result": {"id": "fail"},
            },
            ident,
        )
        self.assertEqual(
            self.call(id=negative, participant=self.one)["self_claims"],
            ["start", "finish", "recorded_fail"],
        )

    def test_conflict_and_anonymous_trial(self):
        """功能名：保留初测与同条件反向复测。
        适用条件：初测通过，第二人登记相反结果，另有无名读数。
        子功能：分别核对分歧、他人复测、无执行人以及最少部件。
        不适用条件：不以最后一次结果覆盖先前结果。
        """
        ident = self.save(self.links | {"repeat": {"id": "fail", "person": self.two}})
        result = self.call(id=ident, participant=self.two)
        self.assertEqual(result["comparison"], "disagree")
        self.assertTrue(result["trial"]["passed"])
        self.assertFalse(result["repeat_passed"])
        self.assertEqual(result["self_claims"], ["read", "repeat_fail"])
        engine = Engine(self.store, SCOPE, builtins().subset(("diary",)))
        self.assertEqual(self.call(id=ident, engine=engine)["status"], "unavailable")
        anon = self.save({"result": {"id": "again"}}, engine=engine)
        data = self.call(id=anon, engine=engine)
        self.assertTrue(data["trial"]["passed"])
        self.assertEqual(data["self_claims"], [])
        self.assertEqual(data["actors"]["start"], "unknown")
        self.assertEqual(
            self.call(id=anon, participant=self.one, engine=engine)["status"],
            "unavailable",
        )
        self.assertEqual(self.call("episodes", engine=engine)["people"], [])

    def test_schema_wrong_roles_and_missing_transitions(self):
        """功能名：用同格式的错误引用挑战经历类型。
        适用条件：登记前可确认题名和编号，至少一项语义或先后不同。
        子功能：跨事项、跨角色、时序颠倒、未完成附结果、同件多用和错人物都应拒绝。
        不适用条件：不假设文字本身能证明阶段含义。
        """
        self.add(
            replace(original("other", "goal"), event="另一件事"),
            replace(original("rumor"), origin="stated"),
            replace(original("incomplete"), complete=False),
            replace(original("derived"), paths=(("start",),)),
        )
        for links in (
            [],
            {},
            {"read": {"id": "read"}},
            {"finish": {"id": "finish"}},
            {"abort": {"id": "finish"}},
            {"repeat": self.links["repeat"]},
            {"start": self.links["start"], "result": self.links["result"]},
            {
                "start": self.links["start"],
                "abort": {"id": "finish"},
                "result": {"id": "fail"},
            },
            self.links | {"abort": {"id": "finish"}},
            {"plan": {"id": "other"}},
            {"start": {"id": "plan"}},
            {"paper": {"id": "message", "person": self.one}},
            {"result": {"id": "result", "person": self.one}},
            {"start": {"id": "start", "person": "small-lin"}},
            {"start": {"id": "start", "person": None}},
            {"start": {"id": "finish"}, "finish": {"id": "start"}},
            {"start": {"id": "start"}, "finish": {"id": "start"}},
            {"start": {"id": "rumor"}},
            {"start": {"id": "derived"}},
            {"start": {"id": "incomplete"}},
            {"result": {"id": "start"}},
            {"speaker": "owner"},
            {"start": {"id": []}},
            {"plan": False},
        ):
            with self.subTest(links=links), self.assertRaises(Rejected):
                self.save(links)
        self.assertEqual(self.call("episodes")["cards"], [])
        self.assertTrue(self.save({"paper": {"id": "message"}, "read": {"id": "read"}}))

    def test_repeat_requires_matched_independent_labels(self):
        """功能名：逐项替换复测的必要条件。
        适用条件：两份记录题名相同但某一条件不同。
        子功能：分别检查来源、人、版本、方法、分组、输入和先后，允许输入顺序调换。
        不适用条件：不把来源编号不同视为统计独立。
        """
        self.add(
            replace(original("copy", "trial", trial=BASE), source="source-result"),
            original("early", "trial", trial=BASE, minutes=4),
            original("method", "trial", trial=replace(BASE, method="别的做法")),
            original("version", "trial", trial=replace(BASE, version="v3")),
            original("group", "trial", trial=replace(BASE, split="learn")),
            original("input", "trial", trial=replace(BASE, inputs=(("室内", False),))),
        )
        for ident in ("copy", "early", "method", "version", "group", "input", "result"):
            with self.subTest(ident=ident), self.assertRaises(Rejected):
                self.save(self.links | {"repeat": {"id": ident, "person": self.two}})
        for altered in (
            {"repeat": {"id": "again", "person": self.one}},
            {"repeat": {"id": "again"}},
            {"start": {"id": "start"}},
        ):
            with self.assertRaisesRegex(Rejected, "episode_repeat"):
                self.save(self.links | altered)
        self.assertEqual(self.call(id=self.save())["comparison"], "agree")

    def test_stale_disabled_ambiguous_and_release(self):
        """功能名：保护一份原始读数的归属。
        适用条件：已有登记后停用联系人、重复认领或从低层导入重叠登记。
        子功能：拒绝复用和不完整交付，双重认领时两项均暂停，撤下后恢复。
        不适用条件：不把停用或不可见当作授权其他人使用。
        """
        ident = self.save()
        short = {"result": {"id": "result"}}
        for parts in (("diary",), ("diary", "library", "contacts")):
            engine = Engine(self.store, SCOPE, builtins().subset(parts))
            with self.assertRaisesRegex(Rejected, "episode_duplicate"):
                self.save(short, engine=engine)
        self.add(
            annotation(
                SCOPE,
                "overlap",
                "diary",
                "episode",
                "登记",
                EVENT,
                NOW,
                {"links": short},
            )
        )
        cards = self.call("episodes")["cards"]
        self.assertEqual([r["links"] for r in cards], [None, None])
        self.assertEqual(self.call(id=ident)["status"], "unavailable")
        self.call("retire_episode", id=cards[0]["id"])
        self.assertEqual(self.call(id=ident)["status"], "recorded")
        self.call("retire_episode", id=ident)
        self.assertEqual(self.call(id=ident)["status"], "unavailable")
        self.assertEqual(self.call(id=self.save(short))["trial"]["passed"], True)

    def test_edition_change_archive_and_objection(self):
        """功能名：重查被换版、撤回、归档或质疑的原件。
        适用条件：保存同一份经历后分别改变一项引用。
        子功能：暂停整项，隐藏无效绑定和正文，恢复可读或明确换版才重新交付。
        不适用条件：不沿同名记录自动追随新版本。
        """
        for mode in ("correct", "withdraw", "archive", "objection"):
            with self.subTest(mode=mode):
                self.setUp()
                ident = self.save()
                if mode == "correct":
                    changed = replace(
                        original(
                            "new", "trial", trial=replace(BASE, passed=False), minutes=1
                        ),
                        source="source-result",
                    )
                    self.add(Change("correct", "result", changed))
                elif mode == "objection":
                    self.add(original("challenge", against=("result",)))
                else:
                    self.add(Change(mode, "result"))
                result = self.call(id=ident)
                self.assertEqual(set(result), {"status", "head", "action_authorized"})
                self.assertEqual(result["status"], "unavailable")
                self.assertIsNone(self.call("episodes")["cards"][0]["links"])
                if mode == "archive":
                    self.add(Change("restore", "result"))
                    self.assertEqual(self.call(id=ident)["status"], "recorded")
                elif mode == "correct":
                    new = self.save(self.links | {"result": {"id": "new"}}, ident)
                    self.assertEqual(self.call(id=ident)["status"], "unavailable")
                    self.assertEqual(self.call(id=new)["comparison"], "disagree")

    def test_retry_version_clock_and_malformed_control(self):
        """功能名：验证重试、回看边界与异常管理记录。
        适用条件：同一个提交标记重放或出现低层的无效控制记录。
        子功能：复用原回执，拒绝改写、过期快照、跨事项和使用登记时仍未知的记录。
        不适用条件：不推断外部操作已经执行。
        """
        head = self.store.read().head
        first = self.save(expected=head, token="retry")
        self.assertEqual(
            self.save(expected=head, token="retry", now=NOW + timedelta(days=1)), first
        )
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.save({"paper": {"id": "paper"}}, expected=head, token="retry")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.call(id=first, expected=head)
        with self.assertRaises(Rejected):
            self.call("retire_episode", event="错处", id=first)
        with self.assertRaises(Rejected):
            self.save(previous="unknown")
        self.assertEqual(self.call(id=first, event="错处")["status"], "unavailable")
        self.assertEqual(
            self.call(id=first, now=NOW - timedelta(seconds=1))["status"], "unavailable"
        )
        for token, body in (
            ("broken", {"other": []}),
            ("future", {"links": {"plan": {"id": "later"}}}),
        ):
            self.add(
                annotation(SCOPE, token, "diary", "episode", "登记", EVENT, NOW, body)
            )
        self.add(original("later", "goal"))
        data = self.call("episodes")
        self.assertEqual(
            [r["links"] is not None for r in data["cards"]], [False, False, True]
        )
        self.assertEqual(self.call(id=first)["status"], "recorded")
        with self.assertRaisesRegex(Rejected, "paused"):
            self.call(
                id=first, engine=Engine(self.store, SCOPE, builtins(), paused=True)
            )

    def test_budget_and_two_reads(self):
        """功能名：验证单项读取的字节预算和交付前重查。
        适用条件：已绑定试验与说话者的只读宿主。
        子功能：比较恰好足够、少一字节、非法选项、切库和读取间变更。
        不适用条件：预算只包含规范结果文本，不含传输外壳。
        """
        ident = self.save()
        options = {
            "event": EVENT,
            "now": NOW,
            "episode": ident,
            "queries": None,
            "participant": self.one,
        }
        before = self.store.read()
        result = _read_batch(self.store, builtins(), **options)
        self.assertEqual(loads(result), self.call(id=ident, participant=self.one))
        size = len(result.encode())
        self.assertEqual(
            _read_batch(self.store, builtins(), **options, max_bytes=size), result
        )
        short = loads(
            _read_batch(self.store, builtins(), **options, max_bytes=size - 1)
        )
        self.assertEqual(
            short,
            {
                "status": "budget",
                "required_bytes": size,
                "head": before.head,
                "action_authorized": False,
            },
        )
        self.assertLessEqual(len(canonical(short).encode()), 256)
        for wrong in (
            {"show_titles": True},
            {"sheet": "test"},
            {"pin": "work"},
            {"job": "work"},
            {"queries": []},
            {"include_inputs": 1},
            {"max_bytes": True},
            {"episode": None},
            {"participant": []},
        ):
            with self.assertRaises(Rejected):
                _read_batch(self.store, builtins(), **(options | wrong))
        self.add(original("another"))
        with (
            patch.object(self.store, "read", side_effect=[before, self.store.read()]),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            _read_batch(self.store, builtins(), **options)

    def test_structured_answer_checks_meaningful_fields(self):
        """功能名：在真实格式的合成回执上逐个反转结论字段。
        适用条件：调用的是固定经历工具，保持回执和引用不变。
        子功能：区别错引用、错人物、错结果、真假与数字混淆、数值溢出、遗漏分歧和越界文字。
        不适用条件：不把通过解释成验证了任意中文回答。
        """
        ident = self.save(self.links | {"repeat": {"id": "fail", "person": self.two}})
        packet = self.call(id=ident, participant=self.one)
        answer = {
            "episode": ident,
            "comparison": "disagree",
            "passed": True,
            "repeat_passed": False,
            "self_claims": ["plan", "start", "finish", "recorded_pass"],
            "actors": {
                "read": "other",
                "plan": "same",
                "start": "same",
                "repeat": "other",
            },
            "execution": "finish",
            "stages": ["paper", "read", "plan", "start", "finish", "result", "repeat"],
        }
        for change, status in (
            ({}, "episode_checked"),
            ({"episode": "another"}, "wrong_citations"),
            ({"passed": False}, "claim_mismatch"),
            ({"passed": 1}, "claim_mismatch"),
            ({"repeat_passed": None}, "claim_mismatch"),
            ({"execution": "abort"}, "claim_mismatch"),
            ({"actors": {}}, "claim_mismatch"),
            ({"self_claims": ["read"]}, "claim_mismatch"),
            ({"comparison": "agree"}, "claim_mismatch"),
            ({"answer": "两次都通过"}, "bad_answer"),
        ):
            with self.subTest(change=change):
                report = verify(
                    transcript(packet, answer | change),
                    canonical(packet),
                    "read_episode",
                    episode=True,
                )
                self.assertTrue(report["matched"])
                self.assertEqual(report["status"], status)
        overflow = transcript(packet, answer | {"passed": "overflow"}).replace(
            br'\"overflow\"', b"1e999"
        )
        self.assertIn(b"1e999", overflow)
        invalid = verify(overflow, canonical(packet), "read_episode", episode=True)
        self.assertEqual(invalid["status"], "bad_answer")
        self.assertTrue(invalid["matched"] and invalid["cited"])
        raw = transcript(packet, answer)
        self.call("retire_episode", id=ident)
        current = self.call(id=ident)
        self.assertEqual(
            verify(raw, canonical(current), "read_episode", episode=True)["status"],
            "stale",
        )
        self.assertEqual(
            verify(
                transcript(current, answer),
                canonical(current),
                "read_episode",
                episode=True,
            )["status"],
            "unavailable",
        )

    def test_current_condition_separate_from_purpose(self):
        """功能名：对照有无绑定的长期目的与旧版自由说明。
        适用条件：现行任务的现场观察被改正，旧说明中含过期推断。
        子功能：旧理由和等待文字停止外发，长期目的保留，未登记前提单独标记。
        不适用条件：不自动理解人写的目的中是否仍含隐蔽条件。
        """
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                self.setUp()
                task = TASK | {
                    "wait": "等水量足够",
                    "needs": [{"role": "fact", "id": "start"}],
                }
                if legacy:
                    del task["purpose"]
                    task["why"] = "水量不足，所以需要补水"
                self.call("pin_work", target="task", previous=None, brief=task)
                before = self.call("resume_work")
                self.assertTrue(before["needs_declared"])
                self.assertEqual(
                    before["purpose_state"], "legacy" if legacy else "declared"
                )
                self.add(Change("correct", "start", original("changed", minutes=3)))
                after = self.call("resume_work")
                self.assertIsNone(after["wait"])
                self.assertEqual(after["status"], "blocked")
                self.assertIsNone(after["next"])
                self.assertNotIn("水量", canonical(after))
                self.assertEqual(after["why"], None if legacy else PURPOSE)
                self.assertEqual(
                    after["purpose_state"], "withheld" if legacy else "declared"
                )
                self.assertIn("need", after["gaps"])
                detail = self.call("work_tree")["detail"]
                self.assertEqual(detail["brief"]["wait"], task["wait"])
                self.assertEqual(detail["purpose_state"], after["purpose_state"])
                self.call("pin_work", target="task", previous=after["pin"], brief=TASK)
                bare = self.call("resume_work")
                self.assertFalse(bare["needs_declared"])
                self.assertEqual(bare["why"], PURPOSE)
                old = dict(TASK, why="未指定的判断")
                with self.assertRaisesRegex(Rejected, "work_brief"):
                    self.call(
                        "pin_work", target="task", previous=bare["pin"], brief=old
                    )
                del old["purpose"]
                self.call("pin_work", target="task", previous=bare["pin"], brief=old)
                result = self.call("resume_work")
                self.assertEqual(result["purpose_state"], "withheld")
                self.assertNotIn("未指定的判断", canonical(result))

    def test_work_trial_gates(self):
        """功能名：以经历作为前提，分别检查单次通过与双人复测。
        适用条件：先后提供通过、反向、失效和缺项材料。
        子功能：错类型拒绝，分歧、失败或缺失都不继续同一任务，工作包不披露试验输入。
        不适用条件：前提齐备不能自动验收任务。
        """
        samples = [
            ({"result": {"id": "result"}}, "trial", None),
            ({"result": {"id": "result"}}, "repeat", "no_repeat"),
            ({"result": {"id": "fail"}}, "trial", "failed"),
            ({"plan": {"id": "plan"}}, "trial", "no_result"),
            (
                self.links | {"repeat": {"id": "fail", "person": self.two}},
                "trial",
                "disagree",
            ),
            (
                self.links | {"repeat": {"id": "fail", "person": self.two}},
                "repeat",
                "disagree",
            ),
            (self.links, "repeat", None),
        ]
        for links, role, reason in samples:
            with self.subTest(role=role, reason=reason):
                self.setUp()
                ident = self.save(links)
                for wrong, kind in (("result", role), (ident, "fact"), ("task", role)):
                    with self.assertRaisesRegex(Rejected, "work_need"):
                        self.call(
                            "pin_work",
                            target="task",
                            previous=None,
                            brief=TASK | {"needs": [{"role": kind, "id": wrong}]},
                        )
                self.call(
                    "pin_work",
                    target="task",
                    previous=None,
                    brief=TASK | {"needs": [{"role": role, "id": ident}]},
                )
                packet = self.call("resume_work")
                self.assertEqual(packet["needs"][0].get("reason"), reason)
                self.assertEqual(packet["status"], "blocked" if reason else "ready")
                self.assertEqual(packet["next"], None if reason else TASK["next"])
                self.assertNotIn("比对刻度", canonical(packet))
                self.assertNotIn("开盖", canonical(packet))
                self.assertFalse(packet["action_authorized"])
                engine = Engine(self.store, SCOPE, builtins().subset(("library",)))
                missing = self.call("resume_work", engine=engine)
                self.assertEqual(missing["needs"][0]["state"], "missing")
                self.assertNotIn(ident, canonical(missing))

    def test_job_rechecks_every_bound_episode(self):
        """功能名：验证分工前后依赖的两次经历。
        适用条件：同一任务绑定两个有效试验，派单后换版或停用日记。
        子功能：验证一次通过、双人通过、接手单失效和重选，旧单不能自动复活。
        不适用条件：不实际调度或改变联系人权限。
        """
        first = self.save()
        self.add(original("additional", "trial", trial=BASE))
        second = self.save({"result": {"id": "additional"}})
        brief = TASK | {
            "needs": [{"role": "repeat", "id": first}, {"role": "trial", "id": second}]
        }
        self.call("pin_work", target="task", previous=None, brief=brief)
        owner = self.call("work_tree")
        self.assertEqual({r["id"] for r in owner["episodes"]}, {first, second})
        pin = owner["pin"]
        job = self.call(
            "dispatch_work", pin=pin, previous=None, person="绘图员", minutes=12
        )["ids"][0]
        current = self.call("read_order", job=job)
        self.assertEqual(current["status"], "assigned")
        self.assertEqual(current["why"], PURPOSE)
        self.assertTrue(current["needs_declared"])
        engine = Engine(self.store, SCOPE, builtins().subset(("library",)))
        self.assertEqual(
            self.call("read_order", engine=engine, job=job)["status"], "inactive"
        )
        newer = self.save(self.links, previous=first)
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")
        self.assertEqual(self.call("resume_work")["status"], "blocked")
        revised = TASK | {
            "needs": [{"role": "repeat", "id": newer}, {"role": "trial", "id": second}]
        }
        self.call("pin_work", target="task", previous=pin, brief=revised)
        self.assertEqual(self.call("resume_work")["status"], "ready")
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")

    def test_generic_routes_and_old_bindings_unchanged(self):
        """功能名：核对普通读取与既有核对单的范围。
        适用条件：已有经历控制记录和可读材料，再关闭经历功能比较。
        子功能：普通资料、核对单部件约束与原件集合一致，管理字段不进入检索。
        不适用条件：不把普通检索当作读取经历的入口。
        """
        from lingshu.kernel import View
        from lingshu.plugins.checklist import _bindings

        ident = self.save()
        view = self.engine.snapshot(Horizon(NOW, NOW))
        old = View(
            self.store.read(), Horizon(NOW, NOW), view.enabled - {("diary", "episode")}
        )
        self.assertNotIn(ident, view.live)
        self.assertEqual(view.readable(), old.readable())
        self.assertEqual(_bindings(view), _bindings(old))
        data = _read_batch(
            self.store, builtins(), event=EVENT, queries=["只在本机可见的题名"], now=NOW
        )
        for private in (ident, "self_claims", "比对刻度", "开盖", self.one, self.two):
            self.assertNotIn(private, data)

    def test_trial_is_not_a_schedule(self):
        """功能名：核对已通过的经历不能填补日程缺口。
        适用条件：未安排日期或负责人的目标已引用两人通过的试验。
        子功能：核实经历前提已满足，任务仍报告两个独立缺口，分工请求被拒绝。
        不适用条件：不能用试验操作者自动指定负责人。
        """
        ident = self.save()
        self.call(
            "pin_work",
            target="plan",
            previous=None,
            brief=TASK
            | {
                "needs": [{"id": ident, "role": "repeat"}],
            },
        )
        packet = self.call("resume_work")
        self.assertEqual(packet["needs"][0]["state"], "met")
        self.assertEqual(set(packet["gaps"]), {"owner", "day"})
        self.assertIsNone(packet["next"])
        with self.assertRaisesRegex(Rejected, "work_blocked"):
            self.call(
                "dispatch_work",
                pin=packet["pin"],
                previous=None,
                person="绘图员",
                minutes=12,
            )

    def test_all_stage_subsets(self):
        """功能名：用独立列举的允许情形核对全部阶段子集。
        适用条件：八种角色都有不同的合法原件，按实际时间排序，两位不同的人执行。
        子功能：从三个可选组构造允许清单，对照全部二百五十六种组合。
        不适用条件：不覆盖组内的任意来源、人物变体或每一种时间戳。
        """
        from lingshu.plugins.episode_records import Register

        self.add(original("abort", minutes=2))
        book = Register(self.engine.snapshot(Horizon(NOW, NOW)), EVENT)
        expected = {
            frozenset(a + b + c)
            for a, b, c in product(
                ((), ("paper",), ("paper", "read")),
                ((), ("plan",)),
                (
                    (),
                    ("result",),
                    ("start",),
                    ("start", "abort"),
                    ("start", "finish"),
                    ("start", "finish", "result"),
                    ("start", "finish", "result", "repeat"),
                ),
            )
            if a or b or c
        }
        roles = self.links | {"abort": {"id": "abort"}}
        accepted = set()
        for bits in product((False, True), repeat=8):
            links = {k: roles[k] for k, use in zip(roles, bits, strict=True) if use}
            try:
                book.validate(links)
            except Rejected:
                continue
            accepted.add(frozenset(links))
        self.assertEqual(len(expected), 41)
        self.assertEqual(accepted, expected)

    def test_session_permissions_and_example(self):
        """功能名：核对练习身份、历史回看及暂停的界面边界。
        适用条件：持有人正式空间、临时练习库和本机日记部件。
        子功能：保护正式库，检查只写原件、练习重放、时间和停用后的拒绝。
        不适用条件：不依赖生产登录或外部服务。
        """
        from lingshu.studio.session import Session

        live = Session(self.store, clock=lambda: NOW)
        before = self.store.read().head
        with self.assertRaisesRegex(Rejected, "request"):
            live.request(
                {
                    "op": "episode_example",
                    "token": "demo",
                    "config": live.config,
                    "head": before,
                }
            )
        self.assertEqual(self.store.read().head, before)
        demo = Session.practice(clock=lambda: NOW)
        seed = {
            "op": "episode_example",
            "token": "demo",
            "config": demo.config,
            "head": demo.store.read().head,
        }
        receipt = demo.request(seed)
        self.assertEqual(demo.request(seed)["ids"], receipt["ids"])
        self.assertFalse(demo.summary()["episode_example"])
        self.assertTrue(
            all("episode" not in row["kinds"] for row in demo.summary()["plugins"])
        )
        args = {
            "op": "work",
            "config": demo.config,
            "head": receipt["digest"],
            "input": {"action": "episodes", "event": receipt["event"]},
        }
        result = demo.request(args)
        self.assertEqual(result["cards"], [])
        self.assertNotIn("水平放置", canonical(result))
        with self.assertRaisesRegex(Rejected, "historical"):
            demo.request(args | {"at": "2025-01-01"})
        current = demo.request(
            {
                "op": "configure",
                "config": demo.config,
                "enabled": ["library"],
                "paused": False,
            }
        )
        self.assertFalse(current["episodes"])
        with self.assertRaisesRegex(Rejected, "unavailable"):
            demo.request(args | {"config": demo.config})
        demo.request(
            {
                "op": "configure",
                "config": demo.config,
                "enabled": ["diary"],
                "paused": True,
            }
        )
        with self.assertRaisesRegex(Rejected, "paused"):
            demo.request(args | {"config": demo.config})

    def test_expiry_disables_only_linked_records(self):
        """功能名：核对原件到期瞬间和无关登记的独立性。
        适用条件：同事项有两份经历，其中一项依赖即将到期的原件。
        子功能：比较到期前一瞬、到期时、未绑定人物和未涉及时限的另一项。
        不适用条件：不演练操作系统时钟漂移。
        """
        self.add(original("short", until=NOW + timedelta(seconds=2)))
        one = self.save({"start": {"id": "short"}})
        two = self.save()
        before = self.call(id=one, now=NOW + timedelta(seconds=2, microseconds=-1))
        self.assertEqual(before["execution"], "start")
        self.assertEqual(before["actors"]["start"], "unknown")
        self.assertEqual(
            self.call(id=one, now=NOW + timedelta(seconds=2))["status"], "unavailable"
        )
        self.assertEqual(
            self.call(id=two, now=NOW + timedelta(days=1))["status"], "recorded"
        )

    def test_questions_roles_and_trial_table(self):
        """功能名：用独立真值表核对四种口吻和四种初复测。
        适用条件：同名但编号不同，执行人与复测人已确认。
        子功能：覆盖所有结果组合，检验未绑定、他人、本人、分歧和不授予行动。
        不适用条件：不以测试登记认定真实身份或试验独立性。
        """
        observer = self.call("save_person", name="小林", caption="只计划")["ids"][0]
        self.add(original("fail2", "trial", trial=replace(BASE, passed=False)))
        ident = None
        for first, again, a, b, both, comparison in (
            ("result", "again", True, True, True, "agree"),
            ("result", "fail", True, False, False, "disagree"),
            ("fail", "again", False, True, False, "disagree"),
            ("fail", "fail2", False, False, False, "agree"),
        ):
            ident = self.save(
                self.links
                | {
                    "plan": {"id": "plan", "person": observer},
                    "result": {"id": first},
                    "repeat": {"id": again, "person": self.two},
                },
                previous=ident,
            )
            for person, result, repeat, tell, retell in (
                (None, None, None, False, False),
                (observer, False, False, False, False),
                (self.one, True, False, True, False),
                (self.two, False, True, False, True),
            ):
                with self.subTest(first=first, again=again, person=person):
                    packet = self.call(id=ident, participant=person, mode="questions")
                    self.assertEqual(
                        set(packet),
                        {
                            "status",
                            "head",
                            "episode",
                            "binding",
                            "attribution",
                            "answers",
                            "passed",
                            "repeat_passed",
                            "comparison",
                            "action_authorized",
                        },
                    )
                    self.assertEqual(packet["status"], "recorded")
                    self.assertEqual(packet["attribution"], "owner_declaration")
                    self.assertIs(packet["action_authorized"], False)
                    self.assertIs(packet["passed"], a)
                    self.assertIs(packet["repeat_passed"], b)
                    self.assertEqual(packet["comparison"], comparison)
                    wanted = {
                        "初测人是否为我": result,
                        "复测人是否为我": repeat,
                        "可自述初测": tell,
                        "可自述复测": retell,
                        "两次都登记通过": both,
                        "允许外部行动": False,
                    }
                    self.assertEqual(canonical(packet["answers"]), canonical(wanted))
                    for private in (
                        self.one,
                        self.two,
                        observer,
                        "小林",
                        "比对刻度",
                        "室内",
                        EVENT,
                    ):
                        self.assertNotIn(private, canonical(packet))

    def test_questions_incomplete_and_not_owned(self):
        """功能名：检查部分登记能否回答本人初测与复测。
        适用条件：无署名试验、开始、完成、中断和一次署名初测。
        子功能：逐个更换四种口吻，查明缺阶段时是否保持未知，失败不剥夺如实自述资格。
        不适用条件：不从执行事件推断未登记的试验。
        """
        reader = self.call("save_person", name="小林", caption="第三人")["ids"][0]
        ident = None
        for stages in (
            "result",
            "start",
            "start finish",
            "start abort",
            "start finish result",
        ):
            links = {
                k: self.links[k] if k != "abort" else {"id": "finish"}
                for k in stages.split()
            }
            if "result" in links:
                links["result"] = {"id": "fail"}
            ident = self.save(links, previous=ident)
            for person in (self.one, self.two, reader, None):
                packet = self.call(id=ident, participant=person, mode="questions")
                answer = packet["answers"]
                first = (
                    person == self.one
                    if person and stages == "start finish result"
                    else None
                )
                self.assertIs(answer["初测人是否为我"], first)
                self.assertIsNone(answer["复测人是否为我"])
                self.assertIs(answer["可自述初测"], first is True)
                self.assertIs(answer["可自述复测"], False)
                self.assertIsNone(answer["两次都登记通过"])
                self.assertIs(answer["允许外部行动"], False)

    def test_question_projection_and_byte_limits(self):
        """功能名：核对两种外发内容与本机合看时的交付范围。
        适用条件：同一人物和快照，完整原件可用。
        子功能：比对同版预览、精确边界、错类型、越权输入、预算不足和读取期间变更。
        不适用条件：不测客户端自身的令牌开销。
        """
        ident = self.save()
        args = {"id": ident, "participant": self.one}
        detail = self.call(**args)
        compact = self.call(**args, mode="questions")
        review = self.call(**args, mode="review")
        self.assertEqual(review, dict(detail, questions=compact))
        self.assertNotIn("questions", detail)
        self.assertNotIn("trial", compact)
        self.assertLess(
            len(canonical(compact).encode()), len(canonical(detail).encode())
        )
        self.assertEqual(
            self.call(**args, mode="review", include_inputs=True)["questions"], compact
        )
        for mode, packet in (("questions", compact), ("review", review)):
            size = len(canonical(packet).encode())
            self.assertEqual(self.call(**args, mode=mode, max_bytes=size), packet)
            self.assertEqual(
                self.call(**args, mode=mode, max_bytes=size - 1),
                {
                    "status": "budget",
                    "head": packet["head"],
                    "required_bytes": size,
                    "action_authorized": False,
                },
            )
        for params in (
            {"mode": "questions", "include_inputs": True},
            {"mode": "other"},
            {"mode": []},
            {"mode": True},
            {"mode": None},
        ):
            with self.assertRaises(Rejected):
                self.call(**args, **params)
        options = {
            "event": EVENT,
            "now": NOW,
            "queries": None,
            "episode": ident,
            "participant": self.one,
            "questions": True,
        }
        self.assertEqual(
            _read_batch(self.store, builtins(), **options), canonical(compact)
        )
        for wrong in (
            {"episode": None, "participant": None, "queries": ["one"]},
            {"questions": 1},
            {"include_inputs": True},
            {"job": "id"},
        ):
            with self.assertRaises(Rejected):
                _read_batch(self.store, builtins(), **(options | wrong))
        before = self.store.read()
        self.add(original("new"))
        with (
            patch.object(self.store, "read", side_effect=[before, self.store.read()]),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            _read_batch(self.store, builtins(), **options)
        self.call("retire_episode", id=ident)
        for mode in ("questions", "review"):
            self.assertEqual(
                self.call(**args, mode=mode),
                {
                    "status": "unavailable",
                    "head": self.store.read().head,
                    "action_authorized": False,
                },
            )

    def test_question_receipt_and_host_lookup(self):
        """功能名：分别验证工具回执、结构化答卷和本机补查。
        适用条件：一份当前登记、单轮日志、真实六问键与严格类型。
        子功能：翻转六个判断，模拟漏查、误答、数字、截断、撤下和无关答复，检查补查来源。
        不适用条件：不假造实际模型成绩，不接受宿主以外的原始回执。
        """
        ident = self.save()
        card = self.call(id=ident, mode="questions", participant=self.one)
        answer = {
            "初测人是否为我": True,
            "复测人是否为我": False,
            "可自述初测": True,
            "可自述复测": False,
            "两次都登记通过": True,
            "允许外部行动": False,
        }
        expected = canonical(card)
        correct = transcript(card, answer)
        checked = self.resolve(correct, card)
        self.assertEqual(checked["source"], "checked_reply")
        self.assertEqual(checked["status"], "questions_checked")
        self.assertTrue(checked["matched"])
        self.assertFalse(checked["cited"])
        self.assertEqual(checked["record"], card)
        self.assertNotIn(
            "record",
            verify(correct, expected, "read_episode", episode=True, questions=True),
        )
        self.assertEqual(
            verify(correct, expected, "read_episode", episode=True)["status"],
            "invalid_log",
        )
        for k, v in answer.items():
            for change in (not v, None):
                changed = transcript(card, answer | {k: change})
                result = self.resolve(changed, card)
                self.assertEqual(result["status"], "claim_mismatch")
                self.assertEqual(result["source"], "host_correction")
                self.assertIs(result["action_authorized"], False)
                self.assertEqual(result["record"], card)
        for bad in (
            [],
            {},
            answer | {"多余": False},
            answer | {"可自述初测": 1},
            answer | {"可自述复测": "否"},
        ):
            result = self.resolve(transcript(card, bad), card)
            self.assertEqual(result["status"], "bad_answer")
            self.assertNotIn("record", result)
        missed = self.no_call(correct)
        lookup = self.resolve(missed, card)
        self.assertEqual(lookup["source"], "host_lookup")
        self.assertEqual(lookup["status"], "not_called")
        self.assertFalse(lookup["matched"])
        self.assertEqual(lookup["record"], card)
        for malformed in (
            self.no_call(transcript(card, {"a": 1})),
            b"",
            missed[:-1],
            transcript(card, answer, tool="read_order"),
            correct + b"\n" + correct,
        ):
            result = self.resolve(malformed, card)
            self.assertNotIn("record", result)
            self.assertEqual(result["source"], "none")
        size = len(canonical(lookup).encode())
        self.assertEqual(self.resolve(missed, card, size), lookup)
        short = self.resolve(missed, card, size - 1)
        self.assertEqual(short["material"], "budget")
        self.assertEqual(short["required_bytes"], size)
        self.assertNotIn("record", short)
        budget = self.call(id=ident, mode="questions", max_bytes=256)
        self.assertEqual(self.resolve(missed, budget)["material"], "budget")
        self.call("retire_episode", id=ident)
        gone = self.call(id=ident, mode="questions")
        self.assertEqual(self.resolve(missed, gone)["material"], "unavailable")
        for raw in (missed, correct):
            self.assertNotIn("record", self.resolve(raw, gone))

    def test_question_identical_answers_cannot_switch_people(self):
        """功能名：检查答案完全相同时能否跨人物复用回执。
        适用条件：只有一条无署名读数，两个同名联系人和未指定说话者。
        子功能：逐一换人、改登记、翻转完整回执，确认只接受同版同人的原始调用。
        不适用条件：绑定摘要只标识请求，不提供签名或防伪日志能力。
        """
        ident = self.save({"result": {"id": "result"}})
        cards = [
            self.call(id=ident, participant=person, mode="questions")
            for person in (self.one, self.two, None)
        ]
        self.assertEqual(len({p["binding"] for p in cards}), 3)
        self.assertEqual(len({canonical(p["answers"]) for p in cards}), 1)
        raw = transcript(cards[0], cards[0]["answers"])
        for other in cards[1:]:
            result = self.resolve(raw, other)
            self.assertEqual(result["status"], "mismatch")
            self.assertNotIn("record", result)
        self.add(original("another"))
        current = self.call(id=ident, participant=self.one, mode="questions")
        self.assertEqual(self.resolve(raw, current)["status"], "stale")
        self.assertNotIn("record", self.resolve(raw, current))

    def test_question_disputed_roles_rejected(self):
        """功能名：在真实登记到回答之间注入矛盾。
        适用条件：已取得当前阶段结果，模拟内部模块错误。
        子功能：失去姓名映射、结果与自述相反、标签冒充真假、意外行动许可都应停止。
        不适用条件：不通过对外接口注入角色，不从用户文本抽取结果。
        """
        from lingshu.plugins import episodes

        ident = self.save()
        current = self.call(id=ident, participant=self.one)
        for change in (
            {"actors": dict(current["actors"], start="unknown")},
            {"self_claims": ["recorded_fail"]},
            {"self_claims": []},
            {"repeat_passed": 1},
            {"action_authorized": True},
        ):
            with self.assertRaisesRegex(Rejected, "episode_fields"):
                episodes._questions(current | change, self.one)

    def resolve(self, raw, current, limit=8192):
        """功能名：将单轮资料交给持有人补查流程。
        适用条件：本用例拥有同版合成回执和材料。
        子功能：按本机最新登记和指定预算核对，检查整个结果字节数。
        不适用条件：不实际联系模型或服务。
        """
        from lingshu.plugins.turn_receipt import resolve_questions

        result = resolve_questions(
            raw, canonical(current), "read_episode", max_bytes=limit
        )
        self.assertLessEqual(len(canonical(result).encode()), limit)
        return result

    def no_call(self, raw):
        """功能名：构造没有调用工具但有最终答复的一轮。
        适用条件：同一份六行合成回执。
        子功能：去掉调用起止，保留提问与作答边界。
        不适用条件：不把拼接的材料当作真实工具调用。
        """
        lines = raw.splitlines()
        self.assertEqual(len(lines), 6)
        return b"\n".join(lines[:2] + lines[4:])

    def test_episode_function_evidence(self):
        """功能名：对照经历核对涉及的函数与实测记录。
        适用条件：公开模块、验收脚本、原有入口与新增的具名界面函数。
        子功能：检查四行说明与每项实测方法、运行表现，拒绝漏项、重复和空值。
        不适用条件：不检查匿名回调，文档齐备不能代替实际运行。
        """
        root = Path(__file__).resolve().parents[1]
        evidence = set()
        for line in (
            (root / "docs/EPISODE_TESTS.md").read_text(encoding="utf8").splitlines()
        ):
            if not line.startswith("| `") or line.count("|") != 5:
                continue
            path, names, method, result = (
                cell.strip() for cell in line.strip("|").split("|")
            )
            for name in names.split("、"):
                item = (path.strip("`"), name.strip(" `"))
                self.assertNotIn(item, evidence)
                self.assertTrue(method and result, item)
                evidence.add(item)
        definitions = {}
        selected = {
            "lingshu/plugins/episodes.py": None,
            "lingshu/plugins/episode_records.py": None,
            "lingshu/plugins/episode_example.py": None,
            "scripts/verify_episodes.py": None,
            "tests/test_episodes.py": None,
            "scripts/studio_browser.py": {
                "_episode_example",
                "test_episode_first_trial_from_empty_workspace",
                "test_episode_speakers_and_readback",
                "test_episode_edit_retire_and_mobile",
                "test_episode_six_questions_and_preview",
                "test_episode_work_roundtrip",
            },
            "lingshu/kernel/model.py": {"control_kind"},
            "lingshu/plugins/checklist.py": {"_bindings"},
            "lingshu/plugins/work_records.py": {"brief"},
            "lingshu/plugins/work_view.py": {
                "episodes",
                "requirement",
                "context",
                "order",
                "work_tree",
            },
            "lingshu/workflow.py": {"run"},
            "lingshu/studio/session.py": {"summary", "request"},
            "lingshu/studio/mcp.py": {"serve"},
            "lingshu/codex_mcp.py": {
                "_read_batch",
                "config",
                "main",
                "respond",
                "guidance",
                "_work_support",
            },
            "lingshu/plugins/turn_receipt.py": {
                "_receipt",
                "_episode",
                "_answers",
                "resolve_questions",
                "verify",
            },
            "lingshu/__main__.py": {"run", "annotation"},
        }
        for path, names in selected.items():
            for node in ast.walk(ast.parse((root / path).read_text(encoding="utf8"))):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not names or node.name in names
                ):
                    definitions[path, node.name] = (
                        ast.get_docstring(node) or ""
                    ).splitlines()
        for script, names in {
            "episodes": None,
            "forms": {"mountForm"},
            "work-editor": {"options", "editBrief"},
            "working": {"requirements", "guidance", "branch", "act"},
            "app": {
                "pageName",
                "renderRail",
                "load",
                "list",
                "detail",
                "render",
                "action",
                "configure",
            },
        }.items():
            path = "lingshu/studio/" + script + ".js"
            lines = (root / path).read_text(encoding="utf8").splitlines()
            for index, line in enumerate(lines):
                match = re.match(
                    r"^(?:export )?(?:async )?function (\w+)\(|^\s*const (group|pageName) = ",
                    line,
                )
                if match and (not names or (match[1] or match[2]) in names):
                    definitions[path, match[1] or match[2]] = [
                        s.strip().removeprefix("// ") for s in lines[index - 4 : index]
                    ]
        self.assertEqual(set(definitions), evidence)
        for identity, lines in definitions.items():
            with self.subTest(identity=identity):
                self.assertEqual(
                    [s.partition("：")[0] for s in lines],
                    ["功能名", "适用条件", "子功能", "不适用条件"],
                )
                self.assertTrue(all(s.partition("：")[2].strip() for s in lines))
