"""Command-line entry point for the isolated shadow runtime.

Four commands only: init, write, read, status. Request shapes come from
shadow_runtime.surface so the command line and the MCP adapter cannot drift.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shadow_runtime import surface  # noqa: E402


def command_init(args):
    store = surface.open_store(args.root)
    return 0, {"root": str(args.root), "tenant": args.tenant, "state": "initialised",
               "storage": "markdown source + json index", "store": type(store).__name__}


def command_write(args):
    at, now_int = surface.parse_instant(args.at)
    readers = sorted(set(args.readers or [args.as_principal]))
    store = surface.open_store(args.root)
    result = store.execute(surface.write_request(args.token, args.content, at, readers, args.sensitivity),
                           surface.context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    receipt = result.get("historical_receipt") or {}
    target = result.get("target") or {}
    return 0, {"root": str(args.root), "commit_status": receipt.get("commit_status", target.get("commit_status")),
               "node_id": receipt.get("node_id"), "audit": receipt.get("audit_state", target.get("audit")),
               "revision": receipt.get("revision")}


def command_read(args):
    at, now_int = surface.parse_instant(args.at)
    store = surface.open_store(args.root)
    result = store.execute(surface.read_request(args.query, at, args.limit),
                           surface.context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    records = result.get("records") or []
    return 0, {"root": str(args.root), "records": len(records),
               "hits": [{"locator": record.get("locator"), "body": (record.get("body") or "")[:120]}
                        for record in records]}


def command_status(args):
    return 0, surface.store_status(args.root, args.tenant)


def build_parser():
    parser = argparse.ArgumentParser(prog="lingshu_cli", description="Isolated shadow runtime CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def common(target):
        target.add_argument("--root", required=True, help="store directory")
        target.add_argument("--tenant", default="local")
        target.add_argument("--as-principal", default="local-user")
        target.add_argument("--clearance", type=int, default=2)

    init = subparsers.add_parser("init", help="initialise a store directory")
    common(init)
    init.set_defaults(handler=command_init)

    write = subparsers.add_parser("write", help="write one record")
    common(write)
    write.add_argument("--content", required=True)
    write.add_argument("--token", required=True)
    write.add_argument("--at", default="")
    write.add_argument("--readers", nargs="*")
    write.add_argument("--sensitivity", type=int, default=1)
    write.add_argument("--session", default="lingshu-cli")
    write.set_defaults(handler=command_write)

    read = subparsers.add_parser("read", help="search the store")
    common(read)
    read.add_argument("--query", required=True)
    read.add_argument("--limit", type=int, default=5)
    read.add_argument("--at", default="")
    read.add_argument("--session", default="lingshu-cli")
    read.set_defaults(handler=command_read)

    status = subparsers.add_parser("status", help="report store state")
    common(status)
    status.set_defaults(handler=command_status)
    return parser


def main(argv):
    args = build_parser().parse_args(argv)
    try:
        code, payload = args.handler(args)
    except ValueError as error:
        message = str(error)
        error_code = message.split(":", 1)[0] if message else "INTEGRITY_FAILURE"
        code, payload = 1, {"root": args.root, "outcome": "error", "error_code": error_code,
                            "detail": message, "next_action": "inspect_store"}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
