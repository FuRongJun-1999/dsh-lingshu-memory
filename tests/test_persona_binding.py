"""助手换接保护只采用宿主元数据，过时聊天和无法证明的窗口一律拒绝。"""

import unittest
from unittest.mock import patch
from uuid import uuid4

from lingshu.adapters import persona_binding as binding
from lingshu.adapters.host_chat import session
from lingshu.adapters.persona_access import Link
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.persona_directory import workspace, add

AT = 1_790_000_000_000


class BindingTests(unittest.TestCase):
    def test_clock(self):
        """功能名：按原生会话创建时间分配。适用条件：单一 DSH 依次切换两次。
        子功能：覆盖缺失、边界、未来时钟、时间回拨和回执丢失。不适用条件：时间不能代替工作身份认证。
        """
        with (
            workspace() as (tmp, group, a),
            patch.object(binding, "millis", return_value=AT) as now,
        ):
            b = add(group, a)
            path = tmp / "dsh/cordis.patch.yml"
            path.parent.mkdir()
            link = Link(b.path.parent, "dsh", path)
            with binding.changing(path, "dsh", a.path.parent):
                pass
            with binding.changing(path, "dsh", b.path.parent, replaced=True):
                pass
            self.assertFalse(binding.allowed(link, b, None))
            for timestamp in (AT - 1, AT, None, True, "", AT + 10000):
                self.assertFalse(
                    binding.allowed(link, b, {"lingshu/created": timestamp})
                )
            self.assertTrue(binding.allowed(link, b, {"lingshu/created": AT + 1}))
            now.return_value = AT - 1
            with self.assertRaisesRegex(Rejected, "clock_changed"):
                with binding.changing(path, "dsh", a.path.parent, replaced=True):
                    self.fail("backwards clock")
            marker, _ = binding.read(path, "dsh")
            marker.unlink()
            self.assertFalse(binding.allowed(link, b, {"lingshu/created": AT + 1}))
            self.assertIsNone(binding.created("codex", {"threadId": str(uuid4())}))

    def test_recover(self):
        """功能名：首版候选没写过换接记录。适用条件：现有 DSH 已经产生原始会话。
        子功能：切回后只允许当前旧库真正有过的聊天。不适用条件：不从旧设置读取另一个人格的正文。
        """
        with (
            workspace() as (tmp, group, a),
            patch.object(binding, "millis", return_value=AT) as now,
        ):
            b = add(group, a)
            path = tmp / "dsh/cordis.patch.yml"
            path.parent.mkdir()
            meta = {
                "lingshu/session": {"key": "a" * 64, "anchor": "b" * 64},
                "lingshu/created": AT - 1,
            }
            Persona(a).agent("identity", {}, source=session(meta, "dsh"))
            with binding.changing(path, "dsh", b.path.parent, replaced=True):
                pass
            self.assertFalse(binding.allowed(Link(b.path.parent, "dsh", path), b, meta))
            now.return_value = AT + 5
            with binding.changing(path, "dsh", a.path.parent, replaced=True):
                pass
            link = Link(a.path.parent, "dsh", path)
            self.assertTrue(binding.allowed(link, a, meta))
            meta["lingshu/session"]["key"] = "c" * 64
            self.assertFalse(binding.allowed(link, a, meta))
            self.assertEqual(len(Persona(a).dashboard()["conversations"]), 1)
