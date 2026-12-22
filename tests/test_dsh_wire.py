"""DSH 传输层只能派发本连接已声明的工具。"""

import json
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from lingshu.adapters import dsh_wire as wire
from lingshu.adapters.journal import local_store
from lingshu.dsh_mcp import Channel, directory
from lingshu.kernel import Rejected
from scripts import layer_guard


class ToolBoundary(unittest.TestCase):
    def test_catalog(self):
        """功能名：逐组核对可用工具。
        适用条件：枚举检索、读写、授权、复核四项宿主开关。
        子功能：独立列出合法组合的工具名与必填项，其余配置应在装配时被拒绝。
        不适用条件：只检查声明和工具表结构，不代替通道的逐次查权。
        """
        for indexed, write, managed, review in product((False, True), repeat=4):
            options = dict(
                indexed=indexed, writable=write, managed=managed, review=review
            )
            with self.subTest(**options):
                if (write, managed, review) not in (
                    (False, False, False),
                    (True, False, False),
                    (False, True, False),
                    (False, True, True),
                ):
                    with self.assertRaises(ValueError):
                        wire.specifications(**options)
                    continue
                expected = {"memory_read": ["query"], "memory_get": ["id"]}
                if write:
                    expected["memory_write"] = ["token", "content"]
                if managed:
                    expected["memory_history"] = ["query", "valid_at", "known_by"]
                    expected["memory_next"] = ["cursor"]
                if review:
                    expected["memory_review"] = ["matter", "query"]
                specs = wire.specifications(**options)
                self.assertEqual({k: v[1] for k, v in specs.items()}, expected)

    def test_delivery(self):
        """功能名：分别验证正常空结果、未公布工具和通道拒绝。
        适用条件：绑定只提供读取的合成回调。
        子功能：未公布的工具和缺少参数对象的调用不能进入回调，拒绝信息不能混入原文。
        不适用条件：不使用在线模型、个人授权或真实会话。
        """
        allowed = frozenset({"memory_read"})
        invoke = Mock(return_value={"hits": []})
        args = {"query": "天气"}
        denied = ('{"status": "unavailable"}', True)
        for name, params in (("memory_write", {}), ("memory_read", None)):
            self.assertEqual(wire.respond(invoke, allowed, name, params), denied)
        invoke.assert_not_called()
        reply, error = wire.respond(invoke, allowed, "memory_read", args)
        invoke.assert_called_once_with("memory_read", args)
        self.assertFalse(error)
        self.assertEqual(json.loads(reply), {"hits": []})
        for exc in (
            Rejected("stale_access"),
            OSError("本地原因"),
            TypeError("字段"),
            RuntimeError("通道停止"),
        ):
            invoke.side_effect = exc
            self.assertEqual(wire.respond(invoke, allowed, "memory_read", args), denied)
        invoke.side_effect = None
        for result in (
            {"x": float("nan")},
            {"x": float("inf")},
            {"x": [{"value": -float("inf")}]},
            {"x": "\ud800"},
            [1, 2],
            None,
        ):
            invoke.return_value = result
            self.assertEqual(wire.respond(invoke, allowed, "memory_read", args), denied)

    def test_flags(self):
        """功能名：确认宿主显式传入布尔写入开关。
        适用条件：在临时目录中创建空会话库，对照合法开关与常见误填值。
        子功能：通道和工具声明都拒绝字符串、数字和空值，默认仍只读。
        不适用条件：不认证宿主身份，不尝试真实写入。
        """
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            folder = directory(home, "test")
            folder.mkdir()
            local_store(folder, create=True)
            self.assertIs(Channel(home, "test").writable, False)
            for value in (0, 1, "false", None):
                with self.subTest(value=value):
                    with self.assertRaisesRegex(Rejected, "binding"):
                        Channel(home, "test", writable=value)
                    with self.assertRaises(ValueError):
                        wire.specifications(
                            indexed=False, writable=value, managed=False, review=False
                        )

    def test_wire_stays_independent(self):
        """功能名：阻止传输层反向依赖业务部件。
        适用条件：只把虚拟源码交给分层检查器。
        子功能：逐一确认直接引用内核、存储、查询或启动器都会导致检查失败。
        不适用条件：静态检查不判断运行时传入的回调是否正确。
        """
        for target in ("kernel", "adapters.journal", "plugins.search", "dsh_mcp"):
            name = "lingshu." + target
            files = {
                "lingshu/adapters/dsh_wire.py": "import " + name,
                name.replace(".", "/") + ".py": "",
            }
            _, _, errors = layer_guard.scan(files, exceptions=())
            self.assertTrue(any("forbidden dsh_wire" in e for e in errors), errors)
