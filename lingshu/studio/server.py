"""Small offline review host. Bound to IPv4 loopback, trusted single-user machine only."""

from __future__ import annotations

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from secrets import compare_digest, token_hex
from threading import Thread
from time import monotonic
from webbrowser import open as open_browser

MAX_BODY = 262_144
MAX_ACCESS_BODY = 2_097_152
READ_ASSETS = {"unified.html": "text/html", "unified.js": "text/javascript", "unified.css": "text/css"}
ACCESS_ASSETS = {
    "access.html": "text/html",
    "access.css": "text/css",
    "duty.js": "text/javascript",
    "access.js": "text/javascript",
    "access-view.js": "text/javascript",
    "icons.js": "text/javascript",
}

ASSETS = {
    "persona.js": "text/javascript",
    "persona.css": "text/css",
    "profile.js": "text/javascript",
    "directory.js": "text/javascript",
    "conflicts.js": "text/javascript",
    "inherit.js": "text/javascript",
    "share.js": "text/javascript",
    "directory.css": "text/css",
    "people.js": "text/javascript",
    "people-map.js": "text/javascript",
    "people.css": "text/css",
    "tasks.js": "text/javascript",
    "save.js": "text/javascript",
    "tasks.css": "text/css",
    "matters.js": "text/javascript",
    "matters.css": "text/css",
    "profile.css": "text/css",
    "duty.js": "text/javascript",
    "desk.js": "text/javascript",
    "desk.css": "text/css",
    "app.js": "text/javascript",
    "managed.js": "text/javascript",
    "experience.js": "text/javascript",
    "experience-skills.js": "text/javascript",
    "experience-report.js": "text/javascript",
    "experience-controls.js": "text/javascript",
    "experience-policy.js": "text/javascript",
    "experience.css": "text/css",
    "self-view.js": "text/javascript",
    "self-view.css": "text/css",
    "managed.html": "text/html",
    "transport.js": "text/javascript",
    "managed-view.js": "text/javascript",
    "managed.css": "text/css",
    "pages.js": "text/javascript",
    "panel-write.js": "text/javascript",
    "record-list.js": "text/javascript",
    "atlas.css": "text/css",
    "atlas.js": "text/javascript",
    "catalog.css": "text/css",
    "catalog.js": "text/javascript",
    "contact-list.css": "text/css",
    "contact-list.js": "text/javascript",
    "contact-map.css": "text/css",
    "contact-map.js": "text/javascript",
    "person-labels.js": "text/javascript",
    "contact-view.js": "text/javascript",
    "evolution.css": "text/css",
    "evolution.js": "text/javascript",
    "filing.js": "text/javascript",
    "quick-find.js": "text/javascript",
    "forms.js": "text/javascript",
    "icons.js": "text/javascript",
    "index.html": "text/html",
    "life-editor.js": "text/javascript",
    "life-tree.css": "text/css",
    "life-tree.js": "text/javascript",
    "life.css": "text/css",
    "life.js": "text/javascript",
    "locale.js": "text/javascript",
    "evidence-graph.js": "text/javascript",
    "map.js": "text/javascript",
    "network-editor.js": "text/javascript",
    "network.css": "text/css",
    "network.js": "text/javascript",
    "checklist.css": "text/css",
    "checklist.js": "text/javascript",
    "planner.js": "text/javascript",
    "episodes.js": "text/javascript",
    "episodes.css": "text/css",
    "event-tree.js": "text/javascript",
    "event-tree.css": "text/css",
    "heat.js": "text/javascript",
    "heat.css": "text/css",
    "working.js": "text/javascript",
    "work-editor.js": "text/javascript",
    "working.css": "text/css",
    "plan-editor.js": "text/javascript",
    "planner.css": "text/css",
    "notebook.css": "text/css",
    "notebook.js": "text/javascript",
    "notebook-editor.js": "text/javascript",
    "practices.js": "text/javascript",
    "reading.js": "text/javascript",
    "recall.js": "text/javascript",
    "rhythm.css": "text/css",
    "rhythm.js": "text/javascript",
    "theme.css": "text/css",
}


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        """功能名：关闭默认访问日志。适用条件：标准库尝试记录本机请求。
        子功能：丢弃日志参数。不适用条件：不控制宿主、浏览器或系统日志。
        """

    def handle(self):
        """功能名：处理一次浏览器连接。适用条件：本机服务已接收连接。
        子功能：委托标准处理，页面断开或超时就结束。不适用条件：不重发响应或重放写操作。
        """
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            return

    def setup(self):
        """功能名：准备连接。适用条件：套接字已建立。
        子功能：初始化输入输出并设置八秒超时。不适用条件：不限制整个业务操作的执行时间。
        """
        super().setup()
        self.connection.settimeout(8)

    def send_bytes(self, status, mime, payload):
        """功能名：发送工作台响应。适用条件：已知状态、媒体类型和完整结果字节。
        子功能：声明实际字节数，限制缓存、引用来源和页面可加载资源，再写入正文。
        不适用条件：不根据请求路径从任意位置读取文件。
        """
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def reject(self, status: int, reason: str) -> None:
        """功能名：返回单一错误码。适用条件：传输或会话已判定拒绝原因。
        子功能：只编码错误字段并复用响应头。不适用条件：不附加输入、异常详情或部分结果。
        """
        error = json.dumps({"error": reason}, separators=(",", ":"))
        self.send_bytes(status, "application/json", error.encode("utf8"))

    def allowed_host(self):
        """功能名：核对服务地址。适用条件：本机已绑定监听端口。
        子功能：要求唯一的主机头与绑定地址及端口相同。不适用条件：不能替代会话核验。
        """
        return self.headers.get_all("Host", []) == [self.server.authority]

    def do_GET(self):
        """功能名：提供安装包内的工作台页面。适用条件：当前主机和预置资源名匹配。
        子功能：仅为首页注入会话标记，对缺件和读取失败分别返回固定错误，不交付部分脚本。
        不适用条件：不提供目录列表、个人账本或任意磁盘文件。
        """
        if not self.allowed_host():
            return self.reject(403, "host")
        name = "index.html" if self.path == "/" else self.path[1:]
        dedicated = getattr(self.server, "dedicated", False) is True
        unified = getattr(self.server.session, "unified_read", False) is True
        if unified:
            if self.path == "/":
                name = "unified.html"
        elif dedicated:
            if self.path == "/":
                name = "access.html"
        elif name in ("index.html", "managed.html"):
            name = (
                "managed.html"
                if getattr(self.server.session, "managed_records", False) is True
                else "index.html"
            )
        assets = READ_ASSETS if unified else ACCESS_ASSETS if dedicated else ASSETS
        if name not in assets:
            return self.reject(404, "unknown")
        try:
            data = files("lingshu.studio").joinpath(name).read_bytes()
        except FileNotFoundError:
            return self.reject(404, "asset_unavailable")
        except OSError:
            return self.reject(503, "asset_unavailable")
        if name in ("index.html", "managed.html"):
            data = data.replace(b"__SESSION_KEY__", self.server.secret.encode("ascii"))
        self.send_bytes(200, assets[name], data)

    def declared_size(self) -> int | None:
        """功能名：取得唯一的正文长度。适用条件：工作台使用固定长度的消息。
        子功能：只认单个十进制字节数，拒绝混用传输编码或无法解析的声明。
        不适用条件：长度声明不能证明已收到完整内容。
        """
        values = self.headers.get_all("Content-Length", [])
        if len(values) != 1 or "Transfer-Encoding" in self.headers:
            return None
        size = values[0].strip(" \t")
        if not size.isascii() or not size.isdecimal():
            return None
        try:
            return int(size)
        except ValueError:
            return None

    def reject_post(self, status, reason):
        """功能名：拒绝请求并结束连接。适用条件：正文尚未交给会话。
        子功能：先回错误，再限时丢弃至多一兆字节，减少 Windows 提前断开造成的提示丢失。
        不适用条件：长度不明时不继续读，不解码或执行丢弃的内容。
        """
        self.close_connection = True
        self.reject(status, reason)
        remaining = min(self.declared_size() or 0, 1_048_576)
        deadline = monotonic() + 0.25
        while remaining > 0:
            left = deadline - monotonic()
            if left <= 0:
                break
            self.connection.settimeout(left)
            chunk = self.rfile.read1(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def do_POST(self):
        """功能名：向已绑定的工作台交付一条完整请求。
        适用条件：本机地址、同源、媒体类型和会话标记均唯一且匹配。
        子功能：验证正文长度及实收字节，调用会话一次，再将业务原因映射为响应状态。
        不适用条件：不解析账本、不接受分块传输、重复的关键头或不完整正文。
        """
        keys = self.headers.get_all("X-Lingshu", [])
        if (
            not self.allowed_host()
            or self.path != "/api"
            or self.headers.get_all("Origin", []) != [self.server.origin]
            or len(self.headers.get_all("Content-Type", [])) != 1
            or self.headers.get_content_type() != "application/json"
            or len(keys) != 1
            or not keys[0].isascii()
            or not compare_digest(keys[0], self.server.secret)
        ):
            return self.reject_post(403, "session")
        size = self.declared_size()
        dedicated = getattr(self.server, "dedicated", False) is True
        if size is None or not 1 <= size <= (MAX_ACCESS_BODY if dedicated else MAX_BODY):
            return self.reject_post(413, "size")
        try:
            body = self.rfile.read(size)
        except OSError:
            self.close_connection = True
            return self.reject(503, "unavailable")
        if len(body) != size:
            self.close_connection = True
            return self.reject(400, "invalid")
        reason, data = self.server.session.request_json(body)
        if reason is None:
            return self.send_bytes(200, "application/json", data)
        if reason == "unavailable":
            return self.reject(503, reason)
        if reason in ("stale_settings", "stale_snapshot", "token_conflict"):
            return self.reject(409, reason)
        return self.reject(400, reason)


class Studio(ThreadingHTTPServer):
    daemon_threads = True
    # A new browser can request several local modules at once, even on loopback.
    request_queue_size = 32

    def __init__(self, session, port=0):
        """功能名：绑定本机工作台。适用条件：宿主已提供处理完整消息的会话。
        子功能：仅监听 IPv4 回环，为本次服务生成随机标记并固定同源地址。
        不适用条件：不能充当多用户登录服务或公网入口。
        """
        super().__init__(("127.0.0.1", port), StudioHandler)
        self.session = session
        self.dedicated = getattr(session, "access_console", False) is True
        self.secret = token_hex(32)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.authority}"

    def server_close(self):
        """功能名：退出本机服务。适用条件：关闭工作台。
        子功能：仅回收由本服务启动的独立 DSH 网页进程。不适用条件：不停止日常助手。
        """
        super().server_close()
        session = getattr(self,"session",None)
        if getattr(session, "persona", None) is not None:
            from ..adapters import portrait_index

            with session._lock:
                portrait_index.stop(session.persona)
                if session._selected is not None:
                    portrait_index.stop(session._selected.persona)
                if session._personas is not None:
                    while session._personas.webs:
                        session._personas.webs.popitem()[1].close()


@contextmanager
def access_server(session):
    """功能名：独立运行本机授权台。适用条件：调用方负责可信交互终端。
    子功能：使用独立端口与资源白名单，入口凭据仅放在客户端片段，离开时停止服务。
    不适用条件：把授权凭据随匿名首页下发、转发隧道或远程共享。
    """
    with Studio(session) as server:
        if not server.dedicated:
            raise ValueError("access_console")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.origin + "/#" + server.secret
        finally:
            server.shutdown()
            thread.join()


def serve(session, port=0, launch=False):
    """功能名：在前台运行工作台。适用条件：启动者选择了会话和端口。
    子功能：报告首页地址，按需打开浏览器，响应中断后关闭服务。
    不适用条件：不选择资料库或变更目录权限。
    """
    with Studio(session, port) as server:
        url = server.origin + "/"
        if getattr(session, "unified_read", False) is True:
            url += "#" + server.secret
        print(url, flush=True)
        if launch:
            open_browser(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
