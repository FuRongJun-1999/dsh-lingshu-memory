"""在合成库中复核联系人命令的部件和动作边界。"""

import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Engine, Registry, Rejected, Scope
from lingshu.plugins import contact_actions
from lingshu.plugins.contacts import CONTACTS
from lingshu.plugins.diary import DIARY
from scripts.layer_guard import ROOT


class ContactBoundaryTests(unittest.TestCase):
    def test_independent_operations(self):
        """功能名：让每条读取和登记路径单独运行。
        适用条件：新解释器只加载联系人和日记，原件由合成用例提供。
        子功能：依次禁用经历投影、关系网或寻路，执行保留的操作并核对结果。
        不适用条件：不模拟真实读者，不替代完整界面验收。
        """
        setup = """
import sys
from datetime import UTC, datetime

sys.path.insert(0, ".")
for missing in sys.argv[1:]:
    sys.modules["lingshu.plugins." + missing] = None
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Note, Registry, Scope
from lingshu.plugins.contact_actions import run
from lingshu.plugins.contacts import CONTACTS
from lingshu.plugins.diary import DIARY
scope = Scope("demo", "owner")
e = Engine(MemoryStore(scope), scope, Registry((CONTACTS, DIARY)))
t = datetime(2026, 6, 7, tzinfo=UTC)
n = Note("src", "diary", "event", "合成原件", "原话", "活动", t, "src")
e.submit((Change("add", note=n),), expected=e.store.read().head, token="orig", known=t)
"""
        person = """
[p] = run(e, "save_person", dict(name="小谷", token="p"), expected=e.store.read().head, now=t)["ids"]
"""
        trials = (
            (
                ("life_events", "life_calendar", "biography"),
                person
                + """
head = e.store.read().head
assert run(e, "contact_directory", {}, expected=head, now=t)["people"][0]["id"] == p
graph = run(e, "contact_network", dict(start=p, matter="活动"), expected=head, now=t)
assert graph["nodes"][0]["id"] == p and graph["edges"] == []
""",
            ),
            (
                ("network", "network_paths"),
                """
page = run(e, "life_sources", {}, expected=e.store.read().head, now=t)
assert [r["source"] for r in page["rows"]] == ["src"] and "原话" not in str(page)
""",
            ),
            (
                ("network_paths",),
                person
                + """
data = dict(token="a", person=p, source="src", role="记录", topic="活动")
run(e, "save_experience", data, expected=e.store.read().head, now=t)
page = run(e, "person_life", dict(person=p), expected=e.store.read().head, now=t)
assert page["total"] == 1 and page["rows"][0]["role"] == "记录"
""",
            ),
        )
        for disabled, operation in trials:
            with self.subTest(disabled=disabled):
                task = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-S",
                        "-B",
                        "-X",
                        "utf8",
                        "-c",
                        setup + operation,
                        *disabled,
                    ],
                    cwd=ROOT,
                    text=True,
                    encoding="utf8",
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(task.returncode, 0, task.stderr)

    def test_registered_but_unimplemented_action_cannot_choose_a_default(self):
        """功能名：新增命令只登记字段时仍然拒绝执行。
        适用条件：临时在动作表中添加与现有动作同形的测试名称。
        子功能：检查未知读取不会退到人物详情，未知写入不会撤回人物，账本和调用方参数不变。
        不适用条件：不更改正式动作表或测试真实人物。
        """
        scope = Scope("trial", "owner")
        e = Engine(MemoryStore(scope), scope, Registry((CONTACTS,)))
        now = datetime(2026, 1, 1, tzinfo=UTC)
        args = dict(name="小谷", token="p")
        receipt = contact_actions.run(
            e, "save_person", args, expected=e.store.read().head, now=now
        )
        head = receipt["digest"]
        [p] = receipt["ids"]
        trials = (
            (contact_actions.READ, "contact_view", dict(person=p, matter=None)),
            (contact_actions.WRITE, "remove_contact", dict(edition=p, token="test")),
        )
        for table, alias, data in trials:
            with self.subTest(alias=alias), patch.dict(table, extra=table[alias]):
                before = data.copy()
                with self.assertRaisesRegex(Rejected, "^action$"):
                    contact_actions.run(e, "extra", data, expected=head, now=now)
                self.assertEqual(data, before)
                self.assertEqual(e.store.read().head, head)
        self.assertEqual(args, {"name": "小谷", "token": "p"})

    def test_contact_receipts_after_changes(self):
        """功能名：核对七种联系人操作的原回执。
        适用条件：多笔操作已提交，跨日重试早先的建卡、关联和解除。
        子功能：比对原回执，检查已结束的关系、已撤回的标注和已改动的请求。
        不适用条件：不凭旧回执读取正文，不允许暂停或停用后继续提交。
        """
        scope = Scope("trial", "owner")
        store = MemoryStore(scope)
        registry = Registry((CONTACTS, DIARY))
        engine = Engine(store, scope, registry)
        now = datetime(2026, 6, 7, tzinfo=UTC)
        saved = []

        def submit(action, **fields):
            """功能名：登记一笔合成编辑。适用条件：时间按次递增。
            子功能：留存原版本、请求及回执。不适用条件：不访问用户文件。
            """
            head = store.read().head
            args = dict(fields, token=f"step-{len(saved)}")
            result = contact_actions.run(
                engine,
                action,
                args,
                expected=head,
                now=now + timedelta(minutes=len(saved)),
            )
            self.assertFalse(result["duplicate"])
            saved.append((action, args, head, result))
            return result["ids"]

        (a,) = submit("save_person", name="小林")
        (b,) = submit("save_person", name="周岚")
        source, _ = submit(
            "record_experience",
            title="校样",
            body="一起核对。",
            matter="书稿",
            occurred=now.isoformat(),
            origin="observed",
            topic="校样",
            participants=[{"person": a, "role": "初校"}],
        )
        submit("save_experience", person=b, source=source, role="复校", topic="校样")
        (pin,) = submit("pin_contact", person=b, source=source)
        edge, _ = submit(
            "save_relation",
            left=a,
            right=b,
            matter="书稿",
            label="交付",
            evidence=[],
            observation="已交付。",
            symmetric=False,
        )
        submit("end_relation", edition=edge)
        submit("remove_contact", edition=pin)
        self.assertEqual({entry[0] for entry in saved}, set(contact_actions.WRITE))
        after = store.read().head
        later = now + timedelta(days=1)
        for action, args, head, result in saved:
            with self.subTest(action=action):
                replay = contact_actions.run(
                    engine, action, args, expected=head, now=later
                )
                self.assertEqual(replay, {**result, "duplicate": True})
        action, args, head, _ = saved[0]
        for current, data, expected, reason in (
            (engine, {**args, "name": "小李"}, head, "token_conflict"),
            (engine, {**args, "token": "new"}, head, "stale_snapshot"),
            (engine, args, after, "stale_snapshot"),
            (Engine(store, scope, registry, paused=True), args, head, "paused"),
            (Engine(store, scope, Registry((DIARY,))), args, head, "unavailable"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(Rejected, reason):
                contact_actions.run(current, action, data, expected=expected, now=later)
        self.assertEqual(store.read().head, after)

    def test_one_action_per_request(self):
        """功能名：核对直调入口只认一个明确动作。
        适用条件：调用方已经将动作与业务字段分开传递。
        子功能：拒绝未登记名称、非文字类型和重复给出的动作，确认没有写入。
        不适用条件：不定义命令行的协议转换。
        """
        scope = Scope("trial", "owner")
        engine = Engine(MemoryStore(scope), scope, Registry((CONTACTS,)))
        now = datetime(2026, 1, 1, tzinfo=UTC)
        head = engine.store.read().head
        for action, data, reason in (
            ("other", {}, "action"),
            ([], {}, "action"),
            ("contact_directory", {"action": "contact_sources"}, "request"),
            ("save_person", None, "request"),
        ):
            with (
                self.subTest(action=action),
                self.assertRaisesRegex(Rejected, f"^{reason}$"),
            ):
                contact_actions.run(engine, action, data, expected=head, now=now)
            self.assertEqual(engine.store.read().head, head)
