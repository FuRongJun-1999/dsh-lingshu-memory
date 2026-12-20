"""在内存里核对工作台的传输与会话交接，不访问实际用户目录。"""

import io
import json
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lingshu.kernel import Rejected
from lingshu.studio.server import MAX_BODY, StudioHandler
from lingshu.studio.session import Session


def local_request(body: bytes = b"{}") -> StudioHandler:
    """功能名：构造一次本机消息交接。
    适用条件：给出要交给模拟会话的字节，使用内存流和测试标记。
    子功能：提供完整的标准请求信息，记录调用次数和返回结果。
    不适用条件：不建立网络连接，不打开工作台或真实账本。
    """
    handler = StudioHandler.__new__(StudioHandler)
    handler.server = SimpleNamespace(
        session=Mock(), authority="studio", origin="http://studio", secret="example"
    )
    handler.server.session.request_json.return_value = (None, b"{}")
    handler.path = "/api"
    handler.headers = Message()
    handler.headers["Host"] = handler.server.authority
    handler.headers["Origin"] = handler.server.origin
    handler.headers["X-Lingshu"] = handler.server.secret
    handler.headers["Content-Type"] = "application/json; charset=utf-8"
    handler.headers["Content-Length"] = str(len(body))
    handler.connection = Mock()
    handler.rfile = io.BytesIO(body)
    handler.send_bytes = Mock()
    return handler


class StudioBoundaryTests(unittest.TestCase):
    def test_single_complete_message(self):
        """功能名：确认完整字节只交付一次。
        适用条件：中文 JSON 或恰好达到上限的输入。
        子功能：核对按字节读取及原样传递，成功只发送一份响应。
        不适用条件：模拟会话不检查业务字段。
        """
        for body in ('{"事项":"日记"}'.encode(), b"{}".ljust(MAX_BODY)):
            handler = local_request(body)
            handler.do_POST()
            handler.server.session.request_json.assert_called_once_with(body)
            handler.send_bytes.assert_called_once_with(200, "application/json", b"{}")

    def test_key_headers_are_singletons(self):
        """功能名：核对请求关键字段的唯一性。
        适用条件：模拟请求的一个必要字段缺失或多次出现。
        子功能：逐个检查地址、来源、类型、会话标记及长度，拒绝时不调用会话。
        不适用条件：不模拟实际网络或第三方代理。
        """
        for key in local_request().headers:
            for missing in (True, False):
                with self.subTest(key=key, missing=missing):
                    handler = local_request()
                    if missing:
                        del handler.headers[key]
                    else:
                        handler.headers[key] = handler.headers[key]
                    handler.do_POST()
                    handler.server.session.request_json.assert_not_called()
                    self.assertTrue(handler.close_connection)
                    self.assertEqual(handler.send_bytes.call_count, 1)
                    status, _, payload = handler.send_bytes.call_args.args
                    self.assertEqual(status, 413 if key == "Content-Length" else 403)
                    self.assertEqual(list(json.loads(payload)), ["error"])

    def test_size_and_completeness_before_dispatch(self):
        """功能名：拒绝长度不明、超额或未收完的正文。
        适用条件：内存流只有一份短消息，传输声明与约定不符。
        子功能：核对不支持的传输编码、非法数值、过大及短读都停在传输层。
        不适用条件：不测系统缓冲区或真实网络时延。
        """
        for value in ("0", "+2", "２", "2.0", str(MAX_BODY + 1), "3", None):
            with self.subTest(size=value):
                handler = local_request()
                if value is None:
                    handler.headers["Transfer-Encoding"] = "chunked"
                else:
                    handler.headers.replace_header("Content-Length", value)
                handler.do_POST()
                handler.server.session.request_json.assert_not_called()
                self.assertTrue(handler.close_connection)
                self.assertEqual(
                    handler.send_bytes.call_args.args[0], 400 if value == "3" else 413
                )

    def test_interrupted_read_does_not_call_session(self):
        """功能名：确认读取中断只产生一次不可用提示。
        适用条件：来源和长度合规，输入流返回系统错误。
        子功能：结束本次连接，不调用会话，结果不包含异常内容。
        不适用条件：不模拟系统套接字或真实中断。
        """
        handler = local_request()
        handler.rfile = Mock()
        handler.rfile.read.side_effect = OSError("内部读错误")
        handler.do_POST()
        handler.server.session.request_json.assert_not_called()
        self.assertTrue(handler.close_connection)
        handler.send_bytes.assert_called_once_with(
            503, "application/json", b'{"error":"unavailable"}'
        )

    def test_only_stable_errors_cross_the_boundary(self):
        """功能名：核对业务拒绝、格式问题与暂时不可用的公开结果。
        适用条件：用练习会话和模拟的处理失败，不读本机资料。
        子功能：只保留原因码，区分配置冲突、输入错误和暂时不可用，不回传异常文本或重试。
        不适用条件：不认证客户端身份，也不测试任意第三方代码。
        """
        session = Session.practice()
        for error, status, code in (
            (Rejected("stale_settings"), 409, "stale_settings"),
            (Rejected("token_conflict"), 409, "token_conflict"),
            (ValueError("内部材料"), 400, "invalid"),
            (OSError("内部路径"), 503, "unavailable"),
            (RuntimeError("内部状态"), 503, "unavailable"),
        ):
            with self.subTest(error=type(error), code=code):
                handler = local_request()
                handler.server.session = session
                with patch.object(session, "request", side_effect=error) as request:
                    handler.do_POST()
                request.assert_called_once_with({})
                actual, mime, payload = handler.send_bytes.call_args.args
                self.assertEqual((actual, mime), (status, "application/json"))
                self.assertEqual(json.loads(payload), {"error": code})

    def test_strict_decode_and_encode(self):
        """功能名：核对会话编解码失败时不输出部分结果。
        适用条件：练习会话接收不符合约定的数据或结果无法编码。
        子功能：无效输入不分派，输出异常不重复执行，错误正文留空。
        不适用条件：不判断失败前已经提交的业务能否回滚。
        """
        session = Session.practice()
        with patch.object(session, "request") as request:
            for body in (b"\xff", b'{"a":1,"a":2}', b"[NaN]"):
                code, data = session.request_json(body)
                self.assertIn(code, ("invalid", "json"))
                self.assertEqual(data, b"")
            request.assert_not_called()
            request.return_value = {"value": float("nan")}
            self.assertEqual(session.request_json(b"{}"), ("invalid", b""))
            request.assert_called_once_with({})
