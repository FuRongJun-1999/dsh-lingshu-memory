"""工作现场的合成反例。所有期望按场景预写，独立于工作树的计算函数。"""

import ast
import re
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.codex_mcp import _read_batch, _work_support
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Query, Rejected, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.catalog_records import annotation
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session
from lingshu.workflow import run

NOW = datetime(2028, 2, 28, 16, tzinfo=UTC)
EVENT = "展板校样"
SCOPE = Scope("proof", "curator")
BASE = {"owner": "主持", "day": "2028-02-29"}
SPEC = {"value": 3, "unit": "件", "fact": "observed", "rule": "guide"}
RESULT = {"value": 3, "unit": "件", "source": "new-check", "reviewer": "复核乙"}
BRIEF = {
    "why": "防止把错版交给印厂",
    "next": "核对南场样件",
    "wait": None,
    "candidates": [
        {"kind": "agent", "name": "校验甲", "skill": "查字数和文件摘要"},
        {"kind": "program", "name": "校验 B", "skill": "核对交付清单"},
    ],
    "needs": [{"role": "fact", "id": "observed"}, {"role": "rule", "id": "guide"}],
}
SUBMIT = {"state": "submitted", "summary": "内部回报不对外", "source": "delivered"}


def note(ident, kind="goal", *, event=EVENT, title="同名任务", **kw):
    """功能名：准备不同角色的同题原件。
    适用条件：使用固定时间与虚构项目。
    子功能：指定事项、来源与种类，正文另留一条泄漏探针。
    不适用条件：不依赖产品的角色识别结果。
    """
    part = "diary" if kind in ("event", "message") else "library"
    return Note(ident, part, kind, title, "未委托的原文", event, NOW, ident, **kw)


class WorkTests(unittest.TestCase):
    def setUp(self):
        """功能名：为每题重建空白工作现场。
        适用条件：测试进程能使用内置内存存储。
        子功能：建立不同事项、同名目标、三层分工、事实与明示方法。
        不适用条件：不引入个人库或外部模型。
        """
        self.store = MemoryStore(SCOPE)
        self.e = Engine(self.store, SCOPE, builtins())
        self.serial = 0
        self.append(
            note("root", title="整个展览"),
            note("middle", title="南场"),
            note("proof"),
            note("other"),
            note("outsider", event="另一场"),
            note("guide", "method", title="逐份核对"),
            note("observed", "event", origin="observed", title="收到样件"),
            note("gossip", "event", origin="retold"),
            note("foreign", "method", event="另一场"),
        )
        self.plan("root", day="2028-03-07")
        self.plan("middle", parent="root", day="2028-03-06")
        self.plan("proof", parent="middle", check=SPEC)
        self.plan("other")

    def append(self, *changes):
        """功能名：按合成题目改动原件。
        适用条件：给出合法条目或显式账本动作。
        子功能：绑定前一版本，整批追加。
        不适用条件：不越过内核写入历史。
        """
        self.serial += 1
        return self.e.submit(
            tuple(Change("add", note=n) if type(n) is Note else n for n in changes),
            expected=self.store.read().head,
            token=f"data-{self.serial}",
            known=NOW,
        )

    def call(self, action="resume_work", *, now=NOW, engine=None, expected=None, **kw):
        """功能名：通过持有人统一入口请求一种操作。
        适用条件：题目已给出参数，可改变时钟、部件或账本摘要。
        子功能：隔离读取与带标记写入，保留重试时指定的标记。
        不适用条件：不调用被测插件的内部判据。
        """
        if action not in ("planner", "work_tree", "resume_work", "read_order"):
            self.serial += 1
            kw.setdefault("token", f"write-{self.serial}")
        if action not in ("planner", "save_plan", "assess_plan", "clear_plan"):
            kw.setdefault("event", EVENT)
        return run(
            engine or self.e,
            dict(action=action, **kw),
            expected=expected or self.store.read().head,
            now=now,
        )

    def task(self, target="proof"):
        """功能名：从日历旁证当前任务的进度。
        适用条件：任务在当前清单中。
        子功能：按编号取出实际排期。
        不适用条件：不把题名相同的其他任务合并。
        """
        return next(r for r in self.call("planner")["items"] if r["id"] == target)

    def plan(self, target, **patches):
        """功能名：调整日期、责任或标准。
        适用条件：目标已登记。
        子功能：保留已知的其他条件，提交完整排期。
        不适用条件：不通过工作说明替换计划。
        """
        row = self.task(target)
        return self.call(
            "save_plan",
            target=target,
            previous=row["version"],
            settings=(row["settings"] if row["version"] else BASE) | patches,
        )

    def pin(self, target="proof", *, info=BRIEF, event=EVENT, **kw):
        """功能名：按上一次明确的位置保存说明。
        适用条件：当前事项可见，可以另选任务。
        子功能：取当前编号，支持仅切换已有说明。
        不适用条件：不从同名标题选择版本。
        """
        old = self.call("work_tree", event=event)["pin"]
        if info is not None:
            kw["brief"] = info
        return self.call("pin_work", event=event, target=target, previous=old, **kw)[
            "ids"
        ][-1]

    def dispatch(self, pin, previous=None, person="校验甲", minutes=20):
        """功能名：建立一张可追溯的合成分工单。
        适用条件：已指定固定位置和前一单。
        子功能：提交候选与预算，取操作编号。
        不适用条件：不启动任何代理。
        """
        return self.call(
            "dispatch_work", pin=pin, previous=previous, person=person, minutes=minutes
        )["ids"][0]

    def receive(self, job, person="校验甲", report=SUBMIT):
        """功能名：模拟指定执行者交付。
        适用条件：保留交付时的确切单号。
        子功能：登记本次回报，取回回报编号。
        不适用条件：不在交回时登记实测。
        """
        return self.call("return_work", job=job, person=person, report=report)["ids"][0]

    def examine(self, job, reply, **values):
        """功能名：提交另一来源的实测。
        适用条件：已知分工和交回记录。
        子功能：读取日历上一份报告的编号，使用试题事先约定的读数。
        不适用条件：不以目标数值预填实测。
        """
        return self.call(
            "review_work",
            job=job,
            reply=reply,
            previous=self.task()["review_id"],
            result=RESULT | values,
        )

    def test_explicit_position_persists_and_browsing_is_inert(self):
        """功能名：验证固定位置、任务路径、七日分组与会话重启。
        适用条件：同名任务分属不同路径和事项。
        子功能：检查不猜测、只读预览、关掉会话、换回旧说明及解除位置。
        不适用条件：不从任务优先级推测持有人意图。
        """
        self.assertEqual(self.call()["status"], "unbound")
        self.assertIsNone(
            run(
                self.e,
                {"action": "work_tree"},
                expected=self.store.read().head,
                now=NOW,
            )["event"]
        )
        pin = self.pin()
        original = self.store.read().dump()
        view = self.call("work_tree", target="other")
        self.assertEqual(view["detail"]["status"], "draft")
        self.assertEqual(view["active"], "proof")
        self.assertEqual(self.store.read().dump(), original)
        self.assertEqual(
            {r["id"]: r["group"] for r in view["items"]},
            {"middle": "near", "root": "later", "proof": "near", "other": "near"},
        )
        store = MemoryStore(SCOPE)
        for commit in Ledger.load(original, SCOPE).commits:
            store.write(
                commit.changes,
                expected=store.read().head,
                token=commit.token,
                known=commit.known,
            )
        self.assertEqual(store.read().dump(), original)
        packet = self.call(engine=Engine(store, SCOPE, builtins()))
        self.assertEqual(packet["status"], "ready")
        self.assertEqual([r["id"] for r in packet["path"]], ["root", "middle"])
        self.assertEqual(packet["task"]["id"], "proof")
        self.assertEqual(packet["why"], BRIEF["why"])
        self.assertEqual(packet["next"], BRIEF["next"])
        self.assertFalse(packet["action_authorized"])
        self.pin("other", info=BRIEF | {"next": "先打包"})
        with self.assertRaisesRegex(Rejected, "work_unavailable"):
            self.call(pin=pin)
        again = self.pin(info=None)
        self.assertNotEqual(again, pin)
        self.assertEqual(self.call()["next"], BRIEF["next"])
        self.call("unpin_work", pin=again)
        self.assertEqual(self.call()["status"], "unbound")
        self.pin(info=None)
        self.assertEqual(self.call()["why"], BRIEF["why"])

    def test_no_cross_event_and_unavailable_target(self):
        """功能名：验证事项范围与失效目标。
        适用条件：两个事项都曾固定，随后撤回其中一项目标。
        子功能：检查另一事项不受影响，失效项不发布理由或编号，允许重新选择。
        不适用条件：不保证能从目标名称恢复旧说明。
        """
        first = self.pin()
        self.pin(
            "outsider", event="另一场", info=BRIEF | {"needs": [], "why": "外部秘密"}
        )
        both = run(
            self.e, {"action": "work_tree"}, expected=self.store.read().head, now=NOW
        )
        self.assertIsNone(both["event"])
        self.assertNotIn("外部秘密", canonical(self.call()))
        with self.assertRaisesRegex(Rejected, "work_target"):
            self.pin("outsider")
        self.append(Change("withdraw", "proof"))
        packet = self.call(pin=first)
        self.assertEqual(packet["status"], "unavailable")
        self.assertNotIn("why", packet)
        view = self.call("work_tree")
        self.assertIsNone(view["active"])
        self.assertIsNone(view["detail"])
        self.assertEqual(self.call(event="另一场")["task"]["id"], "outsider")
        self.pin("other")
        self.assertEqual(self.call()["task"]["id"], "other")

    def test_stale_token_retry_and_fields(self):
        """功能名：验证确定性重试和字段封闭。
        适用条件：原操作、旧版本与后来的其他提交都可查。
        子功能：原请求幂等，异文冲突，拒绝旧版本和擅填字段。
        不适用条件：不能凭保存成功推断任务执行过。
        """
        before = self.store.read().head
        args = {"target": "proof", "previous": None, "brief": BRIEF, "token": "repeat"}
        first = self.call("pin_work", **args)
        self.pin("other")
        old = self.store.read().head
        duplicate = self.call(
            "pin_work", expected=before, now=NOW + timedelta(days=1), **args
        )
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["ids"], first["ids"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.call("pin_work", expected=before, **(args | {"target": "middle"}))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.call(expected=before)
        with self.assertRaisesRegex(Rejected, "work_version"):
            self.call("unpin_work", pin=first["ids"][-1])
        for bad in ({"target": "proof"}, {"authorized": True}, {"token": "write"}):
            with self.assertRaisesRegex(Rejected, "fields"):
                self.call(**bad)
        self.assertEqual(old, self.store.read().head)

    def test_roles_scope_and_input_limits(self):
        """功能名：挑出形状相似但语义不同的输入。
        适用条件：使用同名原件、相近写法的候选名与跨事项编号。
        子功能：检查长度、名单、角色、引用和预算的上下界。
        不适用条件：无法区分现实世界的同名主体。
        """
        base = self.store.read().head
        for invalid in (
            {"why": "\t"},
            {"next": "甲" * 241},
            {"wait": "多\n行"},
            {"picked": "甲"},
            {"needs": {}},
            {"needs": BRIEF["needs"] * 2},
            {"candidates": [{"kind": "agent", "name": "甲", "skill": "查"}] * 9},
            {"candidates": [{"kind": "shell", "name": "甲", "skill": "查"}]},
            {
                "candidates": [
                    BRIEF["candidates"][1],
                    {"kind": "person", "name": "校验ｂ", "skill": "查"},
                ]
            },
        ):
            with self.subTest(case=invalid), self.assertRaises(Rejected):
                self.pin(info=BRIEF | invalid)
        for k, role in (
            ("foreign", "rule"),
            ("observed", "rule"),
            ("guide", "fact"),
            ("gossip", "fact"),
            ("other", "measure"),
            ("proof", "sample"),
            ("guide", "unknown"),
            (False, "fact"),
            ("absent", "rule"),
        ):
            with (
                self.subTest(k=k, role=role),
                self.assertRaisesRegex(Rejected, "work_need"),
            ):
                self.pin(info=BRIEF | {"needs": [{"id": k, "role": role}]})
        self.assertEqual(self.store.read().head, base)
        pin = self.pin()
        for value in (True, 0, 1441, 0.5, "10", None):
            with self.assertRaisesRegex(Rejected, "work_minutes"):
                self.dispatch(pin, minutes=value)
        with self.assertRaisesRegex(Rejected, "work_candidate"):
            self.dispatch(pin, person="未登记")
        ident = self.dispatch(pin, minutes=1440)
        with self.assertRaisesRegex(Rejected, "work_version"):
            self.dispatch(pin)
        self.dispatch(pin, previous=ident, minutes=1)

    def test_wait_and_missing_fields_are_separate(self):
        """功能名：区分暂停、未安排和本人已处理。
        适用条件：持有人明确等待，且任务由本人标记进度。
        子功能：检查没有下一步泄漏、未来时间不自动放行、办理不等于验收。
        不适用条件：不在后台监听或发通知。
        """
        pin = self.pin(info=BRIEF | {"wait": "等场地方回执"})
        self.assertEqual(self.call(now=NOW + timedelta(days=100))["status"], "waiting")
        self.assertIsNone(self.call()["next"])
        with self.assertRaisesRegex(Rejected, "work_blocked"):
            self.dispatch(pin)
        self.plan("other", day=None, owner=None)
        other = self.pin("other")
        self.assertEqual(self.call()["gaps"], ["day", "owner"])
        with self.assertRaisesRegex(Rejected, "work_blocked"):
            self.dispatch(other)
        self.plan("other", handled=True)
        self.assertEqual(self.call()["status"], "handled")
        self.assertEqual(self.call()["task"]["assessment"], "unset")

    def test_loss_and_conflict_do_not_follow_names(self):
        """功能名：验证材料改版、撤回、归档和争议。
        适用条件：任务说明和数量标准都引用直接原件。
        子功能：逐一改变事实可读性，检查原编号、新同名编号都不作可用依据。
        不适用条件：不测试外部存储遭整体伪造。
        """
        for mode in ("correct", "withdraw", "archive", "challenge"):
            with self.subTest(mode=mode):
                self.setUp()
                pin = self.pin()
                job = self.dispatch(pin)
                if mode == "challenge":
                    self.append(
                        note(
                            "contra", "event", origin="observed", against=("observed",)
                        )
                    )
                elif mode == "correct":
                    self.append(
                        Change(
                            "correct",
                            "observed",
                            note("new", "event", title="收到样件", origin="observed"),
                        )
                    )
                else:
                    self.append(Change(mode, "observed"))
                result = self.call()
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["needs"][0]["state"], "missing")
                self.assertIsNone(result["needs"][0]["id"])
                self.assertNotIn("收到样件", canonical(result))
                self.assertEqual(self.call("read_order", job=job)["status"], "inactive")
                with self.assertRaisesRegex(Rejected, "work_blocked"):
                    self.dispatch(pin, job)

    def test_parts_pause_history_and_controls(self):
        """功能名：检查部件边界、只读历史和普通检索隔离。
        适用条件：已固定依赖日记事实的任务。
        子功能：停用日记、停用图书馆、暂停和历史请求分别处理，管理文本不进入普通搜索。
        不适用条件：不宣称底层本机文件具有访问控制。
        """
        self.pin()
        e = Engine(self.store, SCOPE, builtins().subset(("library",)))
        result = self.call(engine=e)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("收到样件", canonical(result))
        with self.assertRaisesRegex(Rejected, "unavailable"):
            self.call(engine=Engine(self.store, SCOPE, builtins().subset(("diary",))))
        with self.assertRaisesRegex(Rejected, "paused"):
            self.call(engine=Engine(self.store, SCOPE, builtins(), paused=True))
        self.assertNotIn(
            "防止把错版",
            repr(
                self.e.search(
                    "library",
                    Query("防止把错版", history=True, inspect=True),
                    Horizon(NOW, NOW),
                )
            ),
        )
        session = Session(self.store, clock=lambda: NOW)
        with self.assertRaisesRegex(Rejected, "historical"):
            session.request(
                {
                    "op": "work",
                    "config": session.config,
                    "head": self.store.read().head,
                    "at": "2028-02-27",
                    "input": {"action": "work_tree"},
                }
            )
        self.assertTrue(
            all("workpoint" not in p["kinds"] for p in session.summary()["plugins"])
        )

    def test_plan_lineage_and_parent_break(self):
        """功能名：区分无关改动、实质变更与撤回上级。
        适用条件：三层分工，已有一单正在处理。
        子功能：调整优先级、父项改派再改回，检查旧单不会自动复活。
        不适用条件：同一任务的浏览切换不算撤单。
        """
        pin = self.pin()
        job = self.dispatch(pin)
        self.plan("proof", important=False)
        self.plan("other", owner="无关组")
        self.assertEqual(self.call("read_order", job=job)["status"], "assigned")
        self.plan("middle", owner="别组")
        self.plan("middle", owner="主持")
        self.assertEqual(self.call()["status"], "recheck")
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")
        refreshed = self.pin()
        self.assertNotEqual(refreshed, pin)
        self.assertEqual(self.call()["status"], "ready")
        self.append(Change("withdraw", "middle"))
        self.assertEqual(self.call()["status"], "recheck")
        self.assertNotIn("middle", canonical(self.call()))
        with self.assertRaisesRegex(Rejected, "plan_parent"):
            self.pin()

    def test_dependencies_and_independent_results(self):
        """功能名：检查前项验收和任务层级没有混用。
        适用条件：子任务需按件比对，另一个目标要求这份实测。
        子功能：勾选不放行，读数变化重算，父项不随子项验收，重测使派单失效。
        不适用条件：不把数字等于目标称为样件通过。
        """
        depends = BRIEF | {"needs": [{"id": "proof", "role": "measure"}]}
        pin = self.pin("other", info=depends)
        self.plan("proof", handled=True)
        self.assertEqual(self.call()["status"], "blocked")
        self.assertEqual(self.call()["needs"][0]["state"], "pending")
        self.call(
            "assess_plan",
            target="proof",
            version=self.task()["version"],
            previous=None,
            result=RESULT,
        )
        self.assertEqual(self.call()["status"], "ready")
        self.assertEqual(self.task("middle")["assessment"], "unset")
        job = self.dispatch(pin)
        self.call(
            "assess_plan",
            target="proof",
            version=self.task()["version"],
            previous=self.task()["review_id"],
            result=RESULT | {"value": 0},
        )
        self.assertEqual(self.call()["status"], "blocked")
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")
        self.call(
            "assess_plan",
            target="proof",
            version=self.task()["version"],
            previous=self.task()["review_id"],
            result=RESULT,
        )
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")

    def test_reject_explicit_cycles_but_not_branching(self):
        """功能名：验证明确等待关系不允许成环。
        适用条件：两个独立任务都已事前设有实测标准。
        子功能：允许单向依赖，分别拒绝自环、互相等待。
        不适用条件：不从文字中识别隐含环。
        """
        self.plan("other", check=SPEC)
        self.pin("other", info=BRIEF | {"needs": [{"role": "measure", "id": "proof"}]})
        for k in ("proof", "other"):
            with self.assertRaisesRegex(Rejected, "work_cycle"):
                self.pin(info=BRIEF | {"needs": [{"role": "measure", "id": k}]})

    def test_late_delivery_and_independent_review(self):
        """功能名：验证改派、迟报、独立登记和重新分工。
        适用条件：原单交甲，下一单交乙，甲后来才交付。
        子功能：迟报保留但不能验收，拒绝同人同源和错回报，验收关联确切分工单。
        不适用条件：人名比较不能认证真实身份。
        """
        pin = self.pin()
        one = self.dispatch(pin)
        two = self.dispatch(pin, one, "校验 B")
        self.assertEqual(self.call("read_order", job=one)["status"], "inactive")
        with self.assertRaisesRegex(Rejected, "work_return"):
            self.receive(two)
        old = self.receive(one)
        with self.assertRaisesRegex(Rejected, "work_late"):
            self.examine(one, old)
        self.assertEqual(self.call()["job"]["number"], 2)
        reply = self.receive(two, "校验 B")
        self.assertEqual(self.call("read_order", job=two)["status"], "inactive")
        with self.assertRaisesRegex(Rejected, "work_return"):
            self.receive(two, "校验 B")
        with self.assertRaisesRegex(Rejected, "work_late"):
            self.examine(two, old)
        for bad in (
            {"reviewer": "校验ｂ"},
            {"reviewer": "主持"},
            {"source": "DELIVERED"},
            {"source": "observed"},
            {"source": "guide"},
        ):
            with self.assertRaisesRegex(Rejected, "plan_independent"):
                self.examine(two, reply, **bad)
        self.assertEqual(self.task()["assessment"], "awaiting")
        self.examine(two, reply, unit="千克")
        self.assertEqual(self.call()["job"]["assessment"], "unit")
        self.examine(two, reply, value=2)
        self.assertEqual(self.call()["job"]["assessment"], "mismatch")
        measured = self.examine(two, reply)
        status = self.call()
        self.assertEqual(status["job"]["assessment"], "matched")
        self.assertEqual(status["task"]["status"], "pending")
        self.assertNotIn("内部回报", canonical(status))
        jobs = self.call("work_tree")["detail"]["jobs"]
        self.assertEqual([j["status"] for j in jobs], ["reviewed", "late"])
        self.assertEqual(jobs[0]["review"], measured["ids"][0])
        self.assertEqual(jobs[0]["review"], self.task()["review_id"])
        self.assertIsNone(jobs[1]["assessment"])
        self.assertEqual(jobs[1]["report"], SUBMIT)
        self.dispatch(pin, two, "校验 B")
        self.assertIsNone(self.call()["job"]["assessment"])
        self.assertEqual(self.call()["job"]["number"], 3)
        self.assertEqual(self.task()["assessment"], "matched")

    def test_wrong_delivery_cannot_be_substituted(self):
        """功能名：核验完整交付物的来源。
        适用条件：事前要求三件并比对标准样件。
        子功能：交付物不符时拒绝换用标准摘要验收，复核错件后另派正确版本。
        不适用条件：没有真实文件解析或语义评价。
        """
        good, bad = "e" * 64, "f" * 64
        self.plan("proof", check=SPEC | {"sha256": good})
        pin = self.pin()
        first = self.dispatch(pin)
        with self.assertRaisesRegex(Rejected, "work_sample"):
            self.receive(first)
        reply = self.receive(first, report=SUBMIT | {"sha256": bad})
        with self.assertRaisesRegex(Rejected, "work_sample"):
            self.examine(first, reply, sha256=good)
        self.examine(first, reply, sha256=bad)
        self.assertEqual(self.call()["job"]["assessment"], "content")
        second = self.dispatch(pin, first)
        reply = self.receive(second, report=SUBMIT | {"sha256": good})
        self.examine(second, reply, sha256=good)
        self.plan("proof", handled=True)
        self.assertEqual(self.call()["job"]["assessment"], "passed")
        self.assertEqual(self.call()["status"], "handled")
        self.pin("other", info=BRIEF | {"needs": [{"role": "sample", "id": "proof"}]})
        self.assertEqual(self.call()["status"], "ready")

    def test_blocked_report_and_expired_order(self):
        """功能名：检查受阻、解释改版、迟报与未设标准。
        适用条件：任务改说明或没有量化验收标准。
        子功能：受阻不能验收，改回旧文不得复用旧单，无标准时也不得用回报自行验收。
        不适用条件：不允许凭口头变更追认任务完成。
        """
        pin = self.pin()
        first = self.dispatch(pin)
        blocked = self.receive(first, report=SUBMIT | {"state": "blocked"})
        with self.assertRaisesRegex(Rejected, "work_late"):
            self.examine(first, blocked)
        self.assertEqual(self.call()["job"]["status"], "blocked")
        second = self.dispatch(pin, first)
        self.pin(info=BRIEF | {"next": "改核北场"})
        self.pin()
        reply = self.receive(second)
        with self.assertRaisesRegex(Rejected, "work_late"):
            self.examine(second, reply)
        other = self.pin("other")
        job = self.dispatch(other)
        reply = self.receive(job)
        with self.assertRaisesRegex(Rejected, "work_check"):
            self.examine(job, reply)

    def test_active_orders_survive_a_different_foreground(self):
        """功能名：区分切换任务、改派任务和改动负责人。
        适用条件：同事项同时有两个分工。
        子功能：切换后可以按旧单正常交付，改派负责人再改回后禁止复用。
        不适用条件：不把切换页面当成撤单。
        """
        first = self.dispatch(self.pin())
        second = self.dispatch(self.pin("other"))
        self.assertEqual(self.call("read_order", job=first)["status"], "assigned")
        self.assertEqual(self.call("read_order", job=second)["status"], "assigned")
        pending = [
            r["assignment"]
            for r in self.call("work_tree")["items"]
            if r.get("assignment")
        ]
        self.assertEqual(
            pending,
            [
                {
                    "number": 1,
                    "person": "校验甲",
                    "status": "assigned",
                    "assessment": None,
                }
            ]
            * 2,
        )
        self.examine(first, self.receive(first))
        self.assertEqual(
            {
                r["id"]: r["assignment"]["assessment"]
                for r in self.call("work_tree")["items"]
                if r.get("assignment")
            },
            {"proof": "matched", "other": None},
        )
        self.pin("middle")
        only_parent = self.call()
        self.assertNotIn("assignment", canonical(only_parent["children"]))
        self.assertNotIn(first, canonical(only_parent))
        self.pin("other", info=None)
        self.assertEqual(self.call()["task"]["id"], "other")
        self.assertIsNone(self.call()["job"]["assessment"])
        self.plan("other", owner="新主持")
        self.plan("other", owner="主持")
        self.assertEqual(self.call()["status"], "recheck")
        self.assertEqual(self.call("read_order", job=second)["status"], "inactive")

    def test_atomic_budget_and_visibility_of_sender_and_worker(self):
        """功能名：核对按字节交付与不同读者的最少材料。
        适用条件：同一目标有多个候选、上级和单独的实测标准。
        子功能：用规范编码复算边界，检查少一字节不截断，接手方看不到其他候选和标准答案。
        不适用条件：字节数不折算模型词数。
        """
        self.plan("proof", check=SPEC | {"sha256": "f" * 64})
        pin = self.pin()
        first = self.call()
        self.assertNotIn("未委托的原文", canonical(first))
        size = len(canonical(first).encode())
        self.assertEqual(self.call(max_bytes=size), first)
        self.assertEqual(self.call(max_bytes=size - 1)["status"], "budget")
        self.assertEqual(self.call(max_bytes=256)["required_bytes"], size)
        for bad in (True, 255, 65537, "4096"):
            with self.assertRaisesRegex(Rejected, "budget"):
                self.call(max_bytes=bad)
        job = self.dispatch(pin)
        order = self.call("read_order", job=job)
        self.assertEqual(order["minutes"], 20)
        self.assertFalse(order["action_authorized"])
        for secret in ("校验 B", "整个展览", "f" * 64, "未委托的原文", '"value"'):
            self.assertNotIn(secret, canonical(order))
        limit = len(canonical(order).encode())
        self.assertEqual(self.call("read_order", job=job, max_bytes=limit), order)
        self.assertEqual(
            self.call("read_order", job=job, max_bytes=limit - 1)["status"], "budget"
        )
        with self.assertRaisesRegex(Rejected, "work_unavailable"):
            self.call("read_order", job=job, event="另一场")

    def test_child_budget_never_hides_omissions(self):
        """功能名：以逐字编码确认子项在预算内的省略数。
        适用条件：多条同层任务含引号和中文，按本地顺序装入。
        子功能：覆盖省略数跨十位、只差一字节和超长标题，完整结果不得超支或影响必要条件。
        不适用条件：不评价子任务排序是否符合个人偏好。
        """
        self.append(
            *(note(f"child{i}", title='检查"标签"' + str(i)) for i in range(11))
        )
        for i in range(11):
            self.plan(f"child{i}", parent="middle")
        self.pin("middle")
        full = self.call(max_bytes=65536)
        self.assertEqual(len(full["children"]), 12)
        minimum = full | {"children": [], "omitted": 12}
        needed = len(canonical(minimum).encode())
        for limit in range(needed - 1, len(canonical(full).encode()) + 30, 39):
            packet = self.call(max_bytes=limit)
            self.assertLessEqual(len(canonical(packet).encode()), limit)
            if limit < needed:
                self.assertEqual(packet["status"], "budget")
                continue
            self.assertEqual(packet["needs"], full["needs"])
            self.assertEqual(packet["omitted"] + len(packet["children"]), 12)
            self.assertTrue(
                all(item["parent"] == "middle" for item in packet["children"])
            )

    def test_fixed_tool_and_concurrent_change(self):
        """功能名：验证只读宿主绑定和交付前二次核对。
        适用条件：模拟收到续接请求后、交付前更换位置。
        子功能：拒绝组合同一查询与其他权限，交付期间更换版本不发旧结果。
        不适用条件：无法收回已经送出的消息。
        """
        pin = self.pin()
        args = {
            "store": self.store,
            "registry": self.e.registry,
            "queries": None,
            "event": EVENT,
            "now": NOW,
            "pin": pin,
        }
        before = self.store.read()
        self.assertEqual(loads(_read_batch(**args)), self.call())
        for more in (
            {"queries": []},
            {"job": pin},
            {"sheet": "x"},
            {"show_titles": True},
        ):
            with self.assertRaisesRegex(Rejected, "queries"):
                _read_batch(**(args | more))
        self.pin("other")
        with (
            patch.object(self.store, "read", side_effect=[before, self.store.read()]),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            _read_batch(**args)
        with self.assertRaisesRegex(Rejected, "work_unavailable"):
            _read_batch(**args)

    def test_unknown_control_format_fails_closed(self):
        """功能名：检查结构不完整的控制记录。
        适用条件：合成内核测试直接构造有登记印记但缺字段的管理条目。
        子功能：验证无法当作有效说明或空结果放行。
        不适用条件：不模拟恶意本机程序重写整库。
        """
        self.append(
            annotation(
                SCOPE,
                "broken",
                "library",
                "workpoint",
                "任务说明",
                EVENT,
                NOW,
                {"op": "brief", "target": "proof"},
            )
        )
        with self.assertRaisesRegex(Rejected, "work_record"):
            self.call()

    def test_revoked_still_reports_late(self):
        """功能名：检查收回一张分工与取消工作位置的差异。
        适用条件：本人不再需要执行者交付，尚未收到回报。
        子功能：单独解除固定不撤单，显式收回后拒发资料，迟到的回报仍可登记。
        不适用条件：不能中止外部进程，不撤回对方已经读过的内容。
        """
        pin = self.pin()
        job = self.dispatch(pin)
        self.call("unpin_work", pin=pin)
        self.assertEqual(self.call("read_order", job=job)["status"], "assigned")
        self.call("cancel_work", job=job, reason="不再需要外协")
        self.assertEqual(self.call("read_order", job=job)["status"], "inactive")
        with self.assertRaisesRegex(Rejected, "work_job"):
            self.call("cancel_work", job=job, reason="不应重复收回")
        self.pin(info=None)
        self.assertEqual(
            self.call("work_tree")["detail"]["jobs"][0]["status"], "cancelled"
        )
        late = self.receive(job)
        with self.assertRaisesRegex(Rejected, "work_late"):
            self.examine(job, late)
        self.assertEqual(self.call("work_tree")["detail"]["jobs"][0]["status"], "late")
        self.assertNotIn("不再需要外协", canonical(self.call()))

    def test_transitive_prerequisite_and_unrelated_schedule_report(self):
        """功能名：防止前项的旧读数替新分工或上游缺口担保。
        适用条件：三个目标明确逐级等待数量验收，第一项有独立分工。
        子功能：改派后旧日历读数仍存在，直接与间接后项同时暂停，单改日历不解除。
        不适用条件：不推断未声明关系，不把所有父子项自动设为前提。
        """
        first = self.pin()
        job = self.dispatch(first)
        self.examine(job, self.receive(job))
        self.plan("other", check=SPEC)
        self.pin("other", info=BRIEF | {"needs": [{"role": "measure", "id": "proof"}]})
        self.call(
            "assess_plan",
            target="other",
            version=self.task("other")["version"],
            previous=None,
            result=RESULT,
        )
        self.pin("root", info=BRIEF | {"needs": [{"role": "measure", "id": "other"}]})
        self.assertEqual(self.call()["status"], "ready")
        again = self.pin(info=None)
        self.dispatch(again, job)
        self.assertEqual(self.task()["assessment"], "matched")
        self.pin("root", info=None)
        self.assertEqual(self.call()["status"], "blocked")
        self.call(
            "assess_plan",
            target="proof",
            version=self.task()["version"],
            previous=self.task()["review_id"],
            result=RESULT,
        )
        self.assertEqual(self.call()["status"], "blocked")

    def test_deep_path_and_hidden_intermediate_change(self):
        """功能名：检验千层树只交付根目标与直接上级，仍复查中间层。
        适用条件：一千零五十项合成目标，必要条件可在默认预算内完整交付。
        子功能：核对实际省略数、完整本机路径，并对不在短包里的中间层改派。
        不适用条件：不把压缩传输解释成按常数时间读取账本。
        """
        additions = []
        for i in range(1050):
            k = f"chain-{i}"
            settings = BASE | {"parent": f"chain-{i - 1}" if i else None}
            additions.extend(
                (
                    note(k, title=f"第{i + 1}层"),
                    annotation(
                        SCOPE,
                        k,
                        "library",
                        "schedule",
                        "日期规划",
                        EVENT,
                        NOW,
                        {"target": k, "settings": settings},
                    ),
                )
            )
        self.append(*additions)
        self.pin("chain-1049")
        packet = self.call()
        self.assertEqual(packet["status"], "ready")
        self.assertEqual([x["id"] for x in packet["path"]], ["chain-0", "chain-1048"])
        self.assertEqual(packet["omitted_ancestors"], 1047)
        self.assertLess(len(canonical(packet).encode()), 2048)
        self.assertEqual(len(self.call("work_tree")["detail"]["path"]), 1049)
        self.plan("chain-500", owner="更换中间负责人")
        self.assertEqual(self.call()["status"], "recheck")
        self.assertIsNone(self.call()["next"])

    def test_shared_requirement_is_not_a_cycle(self):
        """功能名：并行分支共用同一前提。
        适用条件：两个分支均须查看校样实测，根任务要求两项都符合。
        子功能：反转登记次序，再单独改变共享前项的读数，检查两边均需重查。
        不适用条件：不能从共同的前项推断两项独立，也不自动寻找漏掉的边。
        """
        for task in ("proof", "middle", "other"):
            if task != "proof":
                self.plan(task, check=SPEC)
                self.pin(
                    task, info=BRIEF | {"needs": [{"role": "measure", "id": "proof"}]}
                )
            self.call(
                "assess_plan",
                target=task,
                version=self.task(task)["version"],
                previous=None,
                result=RESULT,
            )
        for pair in (("middle", "other"), ("other", "middle")):
            self.pin(
                "root",
                info=BRIEF | {"needs": [{"role": "measure", "id": k} for k in pair]},
            )
            self.assertEqual(self.call()["status"], "ready")
        self.call(
            "assess_plan",
            target="proof",
            version=self.task()["version"],
            previous=self.task()["review_id"],
            result=RESULT | {"value": 2},
        )
        packet = self.call()
        self.assertEqual(packet["status"], "blocked")
        self.assertEqual(
            [n["reason"] for n in packet["needs"]], ["upstream", "upstream"]
        )

    def test_config_uses_isolated_interpreter(self):
        """功能名：检查源码能用但宿主实际启动了旧安装包的情况。
        适用条件：从非隔离开发终端生成只读宿主配置。
        子功能：分别模拟新旧帮助、启动错误和超时，核对试启动不携带资料库或用户输入。
        不适用条件：这一题不接模型或真实终端，实际连接由安装包复验。
        """
        with patch("lingshu.codex_mcp.subprocess.run") as spawn:
            spawn.return_value = subprocess.CompletedProcess(
                [], 0, "--event --checklist --work-pin-other"
            )
            self.assertFalse(_work_support("--work-pin"))
            self.assertEqual(
                spawn.call_args.args[0][1:],
                ["-I", "-X", "utf8", "-B", "-m", "lingshu.codex_mcp", "--help"],
            )
            self.assertFalse(spawn.call_args.kwargs["shell"])
            spawn.return_value = subprocess.CompletedProcess(
                [], 0, "--work-pin PIN --work-job JOB"
            )
            self.assertTrue(_work_support("--work-pin"))
            self.assertTrue(_work_support("--work-job"))
            spawn.return_value = subprocess.CompletedProcess([], 1, "--work-pin")
            self.assertFalse(_work_support("--work-pin"))
            for err in (OSError(), subprocess.TimeoutExpired("test", 10)):
                spawn.side_effect = err
                self.assertFalse(_work_support("--work-pin"))

    def test_working_function_evidence(self):
        """功能名：逐项核对工作记忆的函数说明与实测证据。
        适用条件：所列新模块、修改的入口和新增浏览器题目。
        子功能：分别提取具名函数和实测表，检查四行说明、验证方式与运行表现。
        不适用条件：不核验匿名回调，不把文字存在等同于测试正确。
        """
        root = Path(__file__).resolve().parents[1]
        evidence = set()
        for line in (
            (root / "docs/WORKING_TESTS.md").read_text(encoding="utf8").splitlines()
        ):
            if not line.startswith("| `") or line.count("|") != 5:
                continue
            path, funcs, method, result = (
                part.strip() for part in line.strip("|").split("|")
            )
            for name in funcs.split("、"):
                identity = (path.strip("`"), name.strip("` "))
                self.assertNotIn(identity, evidence)
                self.assertTrue(method and result, identity)
                evidence.add(identity)
        definitions = {}
        for path, names in {
            "lingshu/kernel/model.py": {"control_kind"},
            "lingshu/__main__.py": {"run", "annotation"},
            "lingshu/workflow.py": {"run"},
            "lingshu/plugins/checklist.py": {"_bindings"},
            "lingshu/plugins/work_records.py": None,
            "lingshu/plugins/work_view.py": None,
            "lingshu/plugins/working.py": None,
            "lingshu/codex_mcp.py": {
                "_read_batch",
                "_work_support",
                "config",
                "guidance",
                "main",
                "respond",
            },
            "lingshu/studio/mcp.py": {"serve", "list_tools", "call_tool"},
            "lingshu/studio/session.py": {"summary", "_inspect"},
            "scripts/verify_working.py": None,
            "scripts/studio_browser.py": None,
            "tests/test_working.py": None,
        }.items():
            for fn in ast.walk(ast.parse((root / path).read_text(encoding="utf8"))):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if names is not None and fn.name not in names:
                    continue
                if path.endswith("studio_browser.py") and not fn.name.startswith(
                    ("test_working_", "_work_")
                ):
                    continue
                definitions[path, fn.name] = (ast.get_docstring(fn) or "").splitlines()
        for script, names in {
            "working.js": None,
            "work-editor.js": None,
            "app.js": {
                "pageName",
                "renderRail",
                "load",
                "detail",
                "render",
                "configure",
                "action",
            },
            "plan-editor.js": {"editPlan", "sample"},
        }.items():
            path = "lingshu/studio/" + script
            lines = (root / path).read_text(encoding="utf8").splitlines()
            for index, line in enumerate(lines):
                match = re.match(
                    r"^(?:export )?(?:async )?function (\w+)\(|^const (pageName) = |^  c\.(commit|problem) = ",
                    line,
                )
                if not match:
                    continue
                name = match[1] or match[2] or match[3]
                if names is None or name in names:
                    definitions[path, name] = [
                        s.strip().removeprefix("// ") for s in lines[index - 4 : index]
                    ]
        self.assertEqual(set(definitions), evidence)
        for ident, lines in definitions.items():
            with self.subTest(function=ident):
                self.assertEqual(
                    [s.partition("：")[0] for s in lines],
                    ["功能名", "适用条件", "子功能", "不适用条件"],
                )
                self.assertTrue(all(s.partition("：")[2].strip() for s in lines))
