"""Stdio MCP server for the isolated shadow runtime.

Protocol: newline-delimited JSON-RPC 2.0 on stdin/stdout, stdlib only.
Methods: initialize, notifications/initialized, ping, tools/list, tools/call.

The standalone CLI is a trusted local lab with operator-supplied identity.
For a private host-owned connection use serve_hosted with a live resolver.
Neither entry point authenticates credentials.
"""
import argparse
from collections import OrderedDict
import hmac
import json
import math
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 功能名：旧脚本直达统一工作台。适用条件：明确指定 --workspace。
# 子功能：在载入旧运行时前转发完整参数。不适用条件：不转换旧凭据或猜测目录。
if __name__ == "__main__" and any(
    arg == "--workspace" or arg.startswith("--workspace=") for arg in sys.argv[1:]
):
    from lingshu.codex_mcp import main as workspace_main
    raise SystemExit(workspace_main())


from framework.spec import parse  # noqa: E402
from shadow_runtime import surface  # noqa: E402
from shadow_runtime.host_session import HostReader, SessionDenied  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "lingshu-shadow-runtime"
SERVER_VERSION = surface.product_version()

TOOLS = [
    {
        "name": "memory_write",
        "description": "Write one record. The caller principal must be inside reader_ceiling, "
                       "otherwise the runtime refuses with NOT_FOUND_OR_DENIED. Content is "
                       "limited to 65536 Unicode code points.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "minLength": 1, "description": "record body"},
                "token": {"type": "string", "minLength": 1, "maxLength": 128,
                          "description": "idempotency token; reuse returns the original receipt"},
                "at": {"type": "string", "description": surface.WRITE_TIME_SCOPE},
                "readers": {"type": "array", "items": {"type": "string"}, 
                            "description": "reader ceiling; omitted or empty is the server principal"},
                "sensitivity": {"type": "integer", "minimum": 0, "maximum": 3, "description": "defaults to 1"},
            },
            "required": ["content", "token"],
        },
    },
    {
        "name": "memory_read",
        "description": "Lexical search over visible records. Every hit carries its body "
                       "preview plus body_length, truncated and limit. " + surface.READ_TIME_SCOPE,
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 4096, "description": "lexical query; 1-4096 characters"},
                "match_mode": {"type": "string", "enum": ["legacy", "words"], "description": surface.MATCH_HELP},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "defaults to 5"},
                "at": {"type": "string", "description": surface.READ_TIME_SCOPE},
                "cursor": {"type": "string", "minLength": 1, "maxLength": 4096,
                           "description": "next_cursor from a truncated result; omit for the first page"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_get",
        "description": "Pass a memory_read hit's locator.id as node_id. Returns the "
                       "full body, so this is the way to read past the preview limit. " + surface.READ_TIME_SCOPE,
        "inputSchema": {
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "description": "node id from a memory_read locator"},
                "at": {"type": "string", "description": surface.READ_TIME_SCOPE},
            },
            "required": ["node_id"],
        },
    },
    {
        "name": "memory_status",
        "description": "Report this tenant's revision count, whether the root carries a "
                       "store marker or a valid manifest, and which of this tenant's "
                       "bodies no longer match their recorded digest.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]
READ_ONLY_TOOLS = frozenset({"memory_read", "memory_get"})
BODY_PREVIEW_LIMIT = 400
MAX_FRAME_BYTES = 262144
# A small request may return an entire body. Bound work before dispatch.
MAX_BATCH_ITEMS = 16


def response(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def error(rid, code, message, data=None):
    detail = {"code": code, "message": message}
    if data is not None:
        detail["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": detail}


def failure(rid, exc):
    if not isinstance(exc, ValueError):
        return error(rid, -32603, "internal error: " + type(exc).__name__)
    payload = surface.failure(exc)
    code = payload.pop("error_code")
    argument_codes = ("INVALID_INSTANT", "INVALID_ARGUMENT", "CONTENT_TOO_LONG",
                      "CONTENT_NOT_ENCODABLE", "STORE_NOT_INITIALISED")
    rpc_code = -32602 if code in argument_codes else -32603
    return error(rid, rpc_code, code, payload or None)


def require_store(root):
    """Refuse to invent a store: --root must carry the marker that init writes."""
    if not surface.store_ready(root):
        raise ValueError("STORE_NOT_INITIALISED: run scripts/lingshu_cli.py init on this root first")


def read_request(name, arguments, at):
    if name == "memory_read":
        return surface.read_request(arguments["query"], at, arguments.get("limit", 5),
                                    cursor=arguments.get("cursor"))
    if name == "memory_get":
        return surface.get_request(arguments["node_id"], at)
    raise KeyError(name)


def read_result(name, arguments, result):
    if result.get("outcome") != "ok":
        return True, dict(surface.refusal(result))
    records = result.get("records") or []
    if name == "memory_read":
        return False, {"records": len(records), "next_cursor": result.get("next_cursor"),
                       "hits": [{"locator": record.get("locator"),
                                 **surface.body_preview(record.get("body"), BODY_PREVIEW_LIMIT)}
                                for record in records]}
    if not records:
        return False, {"found": False, "node_id": arguments["node_id"]}
    record = records[0]
    body = record.get("body") or ""
    return False, {"found": True, "node_id": arguments["node_id"],
                   "locator": record.get("locator"), "body": body,
                   "body_length": len(body), "truncated": False}


class HostedServer:
    """No inherited operator methods. Only the host supplies the reader."""
    tools = {tool["name"]: dict(tool, description=tool["description"] +
                               " IDs and cursors are opaque and valid only on this connection.")
             for tool in TOOLS if tool["name"] in READ_ONLY_TOOLS}
    MAX_HANDLES = 4096

    def __init__(self, reader):
        self.reader = reader
        self._key = secrets.token_bytes(32)
        self._handles = OrderedDict()

    def _remember(self, kind, value):
        data = json.dumps(value, sort_keys=True).encode("ascii")
        token = kind + hmac.digest(self._key, data, "sha256").hex()
        self._handles[token] = value
        self._handles.move_to_end(token)
        if len(self._handles) > self.MAX_HANDLES:
            self._handles.popitem(last=False)
        return token

    def _lookup(self, kind, token):
        if token.startswith(kind) and token in self._handles:
            self._handles.move_to_end(token)
            return self._handles[token]
        self.reader.check_live()
        return None

    def call(self, name, arguments):
        # The requested instant is a historical filter, never an authentication clock.
        instant = arguments.get("at", "").strip()
        if name == "memory_get":
            at, _ = surface.parse_instant(instant)
            token = arguments["node_id"]
            locator = self._lookup("ref-", token)
            if locator is None:
                return False, {"found": False}
            result = self.reader.read(surface.get_request(locator["id"], at))
            if result.get("error_code") in ("NOT_FOUND_OR_DENIED", "CONDITION_DEFERRED"):
                return False, {"found": False}
            if result["outcome"] != "ok":
                return True, surface.refusal(result)
            records = result["records"]
            if not records or records[0]["locator"] != locator:
                return False, {"found": False}
            body = records[0]["body"]
            return False, {"found": True, "node_id": token, "locator": {"id": token},
                           "body": body, "body_length": len(body), "truncated": False}
        if name != "memory_read":
            raise KeyError(name)
        cursor = None
        if "cursor" in arguments:
            saved = self._lookup("page-", arguments["cursor"])
            if saved is None:
                return True, {"outcome": "error", "error_code": "POLICY_CHANGED",
                              "next_action": "refresh_snapshot"}
            previous_at, cursor = saved
            instant = instant or previous_at
        at, _ = surface.parse_instant(instant)
        request = surface.read_request(arguments["query"], at, arguments.get("limit", 5), cursor=cursor)
        result = self.reader.read(request, match_mode=arguments.get("match_mode", "legacy"))
        if result["outcome"] != "ok":
            return True, surface.refusal(result)
        hits = [{"locator": {"id": self._remember("ref-", row["locator"])},
                 **surface.body_preview(row["body"], BODY_PREVIEW_LIMIT)} for row in result["records"]]
        following = result["next_cursor"]
        return False, {"records": len(hits), "hits": hits,
                       "next_cursor": self._remember("page-", (at, following)) if following else None}


class Server:
    tools = {tool["name"]: tool for tool in TOOLS}

    def __init__(self, root, tenant, principal, clearance, session, *, read_only=False):
        self.root = root
        self.tenant = tenant
        self.principal = principal
        self.clearance = clearance
        self.session = session
        # Discovery and dispatch must agree, even for clients calling by name.
        # memory_status carries store-wide metadata, so a project reader does not get it.
        if read_only:
            self.tools = {name: tool for name, tool in self.tools.items() if name in READ_ONLY_TOOLS}

    def call(self, name, arguments):
        if name == "memory_write":
            require_store(self.root)
            try:
                arguments["content"].encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError("CONTENT_NOT_ENCODABLE: content is not valid UTF-8 text") from exc
            at, now_int = surface.parse_instant(arguments.get("at", ""))
            readers = arguments.get("readers") or [self.principal]
            request = surface.write_request(arguments["token"], arguments["content"], at, readers,
                                            arguments.get("sensitivity", 1), principal=self.principal)
            store = surface.open_store(self.root)
            result = store.execute(request, surface.context(self.principal, self.tenant, self.clearance),
                                   now_int, trusted_session_id=self.session,
                                   reuse_create_time=not surface.at_was_explicit(arguments.get("at")))
            if result.get("outcome") != "ok":
                return True, dict(surface.refusal(result))
            receipt = result.get("historical_receipt") or {}
            payload = {"commit_status": receipt.get("commit_status"), "node_id": receipt.get("node_id"),
                       "revision": receipt.get("revision"), "audit": receipt.get("audit_state"),
                       "writer_id": receipt.get("writer_id"), "durability": receipt.get("durability_actual")}
            return False, payload
        if name in READ_ONLY_TOOLS:
            require_store(self.root)
            at, now_int = surface.parse_instant(arguments.get("at", ""))
            request = read_request(name, arguments, at)
            store = surface.open_store(self.root, match_mode=arguments.get("match_mode", "legacy"))
            result = store.execute(request, surface.context(self.principal, self.tenant, self.clearance),
                                   now_int, trusted_session_id=self.session)
            return read_result(name, arguments, result)
        if name == "memory_status":
            return False, surface.store_status(self.root, self.tenant)
        raise KeyError(name)


def argument_problem(schema, arguments):
    """Validate the subset of JSON Schema that the advertised tools use."""
    if type(arguments) is not dict:
        return "arguments must be an object"
    for name in schema.get("required", ()):
        if name not in arguments:
            return "missing argument: " + repr(name)
    for name in arguments:
        if name not in schema["properties"]:
            return "unexpected argument: " + repr(name)
    for name, prop in schema["properties"].items():
        if name not in arguments:
            continue
        value = arguments[name]
        kind = prop["type"]
        if kind == "string" and type(value) is not str:
            return name + " must be a string"
        if "enum" in prop and value not in prop["enum"]:
            return name + " must be one of " + ", ".join(prop["enum"])
        if kind == "array" and (type(value) is not list or any(type(item) is not str for item in value)):
            return name + " must be an array of strings"
        if kind == "integer":
            if type(value) is not int:
                return name + " must be an integer"
            if "minimum" in prop and value < prop["minimum"]:
                return name + " must be >= " + str(prop["minimum"])
            if "maximum" in prop and value > prop["maximum"]:
                return name + " must be <= " + str(prop["maximum"]) + ", got " + str(value)
        if "minLength" in prop and len(value) < prop["minLength"]:
            return name + " must be at least " + str(prop["minLength"]) + " character(s)"
        if "maxLength" in prop and len(value) > prop["maxLength"]:
            return name + " must be at most " + str(prop["maxLength"]) + " character(s), got " + str(len(value))
        if "minItems" in prop and len(value) < prop["minItems"]:
            return name + " must have at least " + str(prop["minItems"]) + " item(s)"
    return None


def dispatch(server, message, rid, params):
    method = message["method"]
    if type(params) is not dict:
        return error(rid, -32602, "params must be an object")
    if method == "initialize":
        return response(rid, {"protocolVersion": PROTOCOL_VERSION,
                              "capabilities": {"tools": {"listChanged": False}},
                              "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if method == "ping":
        return response(rid, {})
    if method == "notifications/initialized":
        return response(rid, {})
    if method == "tools/list":
        return response(rid, {"tools": list(server.tools.values())})
    if method == "tools/call":
        name = params.get("name")
        if type(name) is not str or name not in server.tools:
            return error(rid, -32602, "unknown tool: " + str(name))
        arguments = params.get("arguments", {})
        problem = argument_problem(server.tools[name]["inputSchema"], arguments)
        if problem is not None:
            return error(rid, -32602, problem)
        refused, payload = server.call(name, arguments)
        return response(rid, {"content": [{"type": "text", "text": surface.json_line(payload)}],
                              "isError": refused})
    return error(rid, -32601, "method not found: " + method)


def handle_one(server, message):
    """One message in, one reply or None. Every failure stays inside this message."""
    if type(message) is not dict or message.get("jsonrpc") != "2.0" or type(message.get("method")) is not str:
        return error(None, -32600, "Invalid Request")
    rid = message.get("id")
    if "id" not in message:
        # This adapter is stateless. Notifications must never invoke a tool.
        return None
    if rid is None:
        return error(None, -32600, "Invalid Request: id must not be null")
    if type(rid) not in (str, int) and not (type(rid) is float and math.isfinite(rid)):
        return error(None, -32600, "Invalid Request")
    try:
        return dispatch(server, message, rid, message.get("params", {}))
    except SessionDenied:
        return error(rid, -32603, "AUTH_REQUIRED")
    except Exception as exc:
        return failure(rid, exc)


def handle(server, message):
    """Batch arrays are answered with an array; notifications are dropped."""
    if type(message) is not list:
        return handle_one(server, message)
    if not message:
        return error(None, -32600, "Invalid Request")
    if len(message) > MAX_BATCH_ITEMS:
        if all(type(item) is dict and "id" not in item and item.get("jsonrpc") == "2.0"
               and type(item.get("method")) is str for item in message):
            return None
        return error(None, -32600, "batch too large: limit " + str(MAX_BATCH_ITEMS))
    replies = []
    for item in message:
        if type(item) is list:
            # A nested array is not a Request object. Answering it with a nested
            # array put a batch inside a batch, so the caller could not line the
            # replies up with the requests it sent.
            replies.append(error(None, -32600, "Invalid Request"))
            continue
        reply = handle_one(server, item)
        if reply is not None:
            replies.append(reply)
    return replies or None


def emit(reply):
    # ASCII escaping also keeps a lone surrogate inside a request id from
    # raising UnicodeEncodeError while the response is written to stdout.
    print(json.dumps(reply, ensure_ascii=True, allow_nan=False, sort_keys=True), flush=True)


MAX_JSON_DEPTH = 64


def too_deep(text):
    """Cheap bracket scan before json.loads, so depth is refused with a clear reason."""
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == chr(92):
                escaped = True
            elif ch == chr(34):
                in_string = False
            continue
        if ch == chr(34):
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                return True
        elif ch in "]}":
            depth -= 1
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lingshu_mcp", description=(
        "Deprecated --root laboratory. For the shared journal use --workspace with the current Lingshu commands. "
        "Trusted local shadow lab only. Operator flags are unauthenticated. "
        "Use serve_hosted on a private host connection for restricted reads."))
    parser.add_argument("--root", required=True, help="store directory")
    parser.add_argument("--tenant", default="local")
    parser.add_argument("--principal", default="local-user")
    parser.add_argument("--clearance", type=int, default=2)
    parser.add_argument("--session", default="mcp")
    parser.add_argument("--read-only", action="store_true",
                        help="expose only memory_read and memory_get over MCP")
    args = parser.parse_args(argv)
    server = Server(args.root, args.tenant, args.principal, args.clearance, args.session,
                    read_only=args.read_only)
    stream = sys.stdin.buffer
    try:
        return _serve(server, stream)
    except BrokenPipeError:
        # The client closed the pipe, so the session is over rather than broken. Point
        # stdout at the void first: the interpreter flushes it again at exit.
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass
        return 0


def serve_hosted(root, *, resolve, stream):
    """Trusted bootstrap only. Never parse operator flags or environment identity."""
    reader = HostReader(root, resolve=resolve)
    return _serve(HostedServer(reader), stream)


def serve_shared(connection, *, stream):
    """One private input per handover. Never send a stale frame to global stdout."""
    from shadow_runtime.shared_host import Connection

    if type(connection) is not Connection:
        raise SessionDenied

    def send(reply):
        data = json.dumps(reply, ensure_ascii=True, allow_nan=False, sort_keys=True)
        connection.send((data + "\n").encode("ascii"))

    try:
        reader = connection.start()
        try:
            return _serve(HostedServer(reader), stream, send=send)
        finally:
            connection.close()
    except SessionDenied:
        return 1


def _serve(server, stream, *, send=None):
    if send is None:
        send = emit
    while True:
        raw = stream.readline(MAX_FRAME_BYTES + 1)
        if not raw:
            break
        frame = raw.rstrip(b"\n")
        if len(frame) > MAX_FRAME_BYTES:
            # Refuse the frame and drain the rest of that line, so the tail cannot be
            # mistaken for the next request.
            send(error(None, -32600, "request too large: limit " + str(MAX_FRAME_BYTES) + " bytes"))
            while raw and not raw.endswith(b"\n"):
                raw = stream.readline(MAX_FRAME_BYTES + 1)
            continue
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            send(error(None, -32700, "parse error: not UTF-8: " + str(exc)))
            continue
        if not line.strip():
            continue
        if too_deep(line):
            send(error(None, -32700, "parse error: nesting deeper than " + str(MAX_JSON_DEPTH)))
            continue
        try:
            message = parse(line)
        except (ValueError, RecursionError):
            # Parser exceptions may include user-controlled keys.
            send(error(None, -32700, "parse error: invalid or ambiguous JSON"))
            continue
        reply = handle(server, message)
        if reply is not None:
            if isinstance(server, HostedServer):
                try:
                    server.reader.check_live()
                except SessionDenied:
                    # Discard the entire frame, including earlier replies in a batch.
                    send(error(None, -32603, "AUTH_REQUIRED"))
                    return 1
            send(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
