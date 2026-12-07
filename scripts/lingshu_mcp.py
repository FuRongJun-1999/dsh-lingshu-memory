"""Stdio MCP server for the isolated shadow runtime.

Protocol: newline-delimited JSON-RPC 2.0 on stdin/stdout, stdlib only.
Methods: initialize, notifications/initialized, ping, tools/list, tools/call.

Boundaries stated up front: this adapter adds no authentication and no
concurrency control beyond the store's own cross-process write lock. The
principal, tenant and clearance come from the server arguments, so one server
process serves exactly one caller identity.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shadow_runtime import surface  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "lingshu-shadow-runtime"
SERVER_VERSION = "0.1.0"

TOOLS = [
    {
        "name": "memory_write",
        "description": "Write one record. The caller principal must be inside reader_ceiling, "
                       "otherwise the runtime refuses with NOT_FOUND_OR_DENIED.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "record body"},
                "token": {"type": "string", "description": "idempotency token; reuse returns the original receipt"},
                "at": {"type": "string", "description": "instant, e.g. 2026-12-07T10:00:00Z"},
                "readers": {"type": "array", "items": {"type": "string"},
                            "description": "reader ceiling; defaults to the server principal"},
                "sensitivity": {"type": "integer", "minimum": 0, "description": "defaults to 1"},
            },
            "required": ["content", "token"],
        },
    },
    {
        "name": "memory_read",
        "description": "Lexical search over visible records. Never reports absence: an empty "
                       "result means nothing matched, not that the record does not exist.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "description": "defaults to 5"},
                "at": {"type": "string", "description": "instant the query is resolved at"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "memory_status",
        "description": "Report store size and audit length for the configured root.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class Server:
    def __init__(self, root, tenant, principal, clearance, session):
        self.root = root
        self.tenant = tenant
        self.principal = principal
        self.clearance = clearance
        self.session = session

    def call(self, name, arguments):
        if name == "memory_write":
            at, now_int = surface.parse_instant(arguments.get("at", ""))
            readers = arguments.get("readers") or [self.principal]
            store = surface.open_store(self.root)
            result = store.execute(
                surface.write_request(arguments["token"], arguments["content"], at, readers,
                                      int(arguments.get("sensitivity", 1)), source_id="mcp"),
                surface.context(self.principal, self.tenant, self.clearance), now_int,
                trusted_session_id=self.session)
            if result.get("outcome") != "ok":
                return True, dict(surface.refusal(result))
            receipt = result.get("historical_receipt") or {}
            return False, {"commit_status": receipt.get("commit_status"),
                           "node_id": receipt.get("node_id"), "revision": receipt.get("revision"),
                           "audit": receipt.get("audit_state")}
        if name == "memory_read":
            at, now_int = surface.parse_instant(arguments.get("at", ""))
            store = surface.open_store(self.root)
            result = store.execute(
                surface.read_request(arguments["query"], at, int(arguments.get("limit", 5))),
                surface.context(self.principal, self.tenant, self.clearance), now_int,
                trusted_session_id=self.session)
            if result.get("outcome") != "ok":
                return True, dict(surface.refusal(result))
            records = result.get("records") or []
            return False, {"records": len(records), "absence_basis": result.get("target"),
                           "hits": [{"locator": record.get("locator"),
                                     "body": (record.get("body") or "")[:400]} for record in records]}
        if name == "memory_status":
            return False, surface.store_status(self.root, self.tenant)
        raise KeyError(name)


def response(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def handle(server, message):
    method = message.get("method")
    rid = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        return response(rid, {"protocolVersion": PROTOCOL_VERSION,
                              "capabilities": {"tools": {"listChanged": False}},
                              "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return response(rid, {})
    if method == "tools/list":
        return response(rid, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if name not in {tool["name"] for tool in TOOLS}:
            return error(rid, -32602, "unknown tool: " + str(name))
        strict = name
        try:
            refused, payload = server.call(strict, params.get("arguments") or {})
        except KeyError as missing:
            return error(rid, -32602, "missing argument: " + str(missing))
        except ValueError as exc:
            text = str(exc)
            code = text.split(":", 1)[0] if text else "INTEGRITY_FAILURE"
            return error(rid, -32603, code)
        body = surface.json_line(payload)
        return response(rid, {"content": [{"type": "text", "text": body}], "isError": refused})
    return error(rid, -32601, "method not found: " + str(method))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lingshu_mcp", description="Stdio MCP server for the shadow runtime")
    parser.add_argument("--root", required=True, help="store directory")
    parser.add_argument("--tenant", default="local")
    parser.add_argument("--principal", default="local-user")
    parser.add_argument("--clearance", type=int, default=2)
    parser.add_argument("--session", default="mcp")
    args = parser.parse_args(argv)
    server = Server(args.root, args.tenant, args.principal, args.clearance, args.session)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            print(surface.json_line(error(None, -32700, "parse error: " + str(exc))), flush=True)
            continue
        try:
            reply = handle(server, message)
        except Exception as exc:  # keep the stream alive; report, do not die
            reply = error(message.get("id"), -32603, "internal error: " + type(exc).__name__)
        if reply is not None:
            print(surface.json_line(reply), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
