"""Command-line entry point for the isolated shadow runtime.

Four commands only: init, write, read, status. They exist so a fresh
directory can be initialised, written to, read back and inspected without
reaching into the library API.
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shadow_runtime.store import ShadowMarkdownStore  # noqa: E402

FAR = "2030-01-01T00:00:00Z"
PREFIX = {"nodes": "nodes", "tokens": "tokens", "audit": "audit"}


def cspace():
    return {"carrier": {"state": "declared", "text": "md"},
            "method": {"state": "declared", "text": "exact"},
            "existence": {"state": "declared", "text": "present"},
            "attributes": []}


def context(principal, tenant, clearance):
    return {"tenant": tenant, "principal": principal, "clearance": clearance,
            "auth_epoch": 1, "policy_generation": 1, "expires_at": 4000000000}


def instant(value):
    return {"start": {"state": "instant", "value": value}, "end": {"state": "instant", "value": value}}


def interval(start, end):
    return {"start": {"state": "instant", "value": start}, "end": {"state": "instant", "value": end}}


def write_request(token, content, at, readers, sensitivity):
    return {"kind": "Write.create", "caller_token": token, "content": content,
            "declared_sensitivity": sensitivity, "reader_ceiling": sorted(set(readers)),
            "source_edges": [], "condition_space": cspace(),
            "bitemporal": {"observed": interval(at, FAR), "effective": interval(at, FAR)},
            "source_attribution": {"source_kind": "human", "source_id": "cli"},
            "durability_request": "process"}


def parse_instant(text):
    value = text.strip()
    if not value:
        value = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    moment = datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    return value, int(moment.timestamp())


def command_init(args):
    root = Path(args.root)
    store = ShadowMarkdownStore(root, synthetic=True)
    return 0, {"root": str(root), "tenant": args.tenant, "state": "initialised",
               "storage": "markdown source + json index", "store": type(store).__name__}


def command_write(args):
    root = Path(args.root)
    at, now_int = parse_instant(args.at)
    store = ShadowMarkdownStore(root, synthetic=True)
    readers = sorted(set(args.readers or [args.as_principal]))
    result = store.execute(write_request(args.token, args.content, at, readers, args.sensitivity),
                           context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, {"root": str(root), "outcome": result.get("outcome"),
                   "error_code": result.get("error_code"), "next_action": result.get("next_action")}
    receipt = result.get("historical_receipt") or {}
    target = result.get("target") or {}
    return 0, {"root": str(root), "commit_status": receipt.get("commit_status", target.get("commit_status")),
               "node_id": receipt.get("node_id"), "audit": receipt.get("audit_state", target.get("audit")),
               "revision": receipt.get("revision")}


def command_read(args):
    root = Path(args.root)
    at, now_int = parse_instant(args.at)
    store = ShadowMarkdownStore(root, synthetic=True)
    request = {"kind": "Read.search", "query": args.query, "limit": args.limit,
               "include_provenance": False, "condition_query": cspace(),
               "time_axis": "effective", "time_point": at}
    result = store.execute(request, context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, {"root": str(root), "outcome": result.get("outcome"),
                   "error_code": result.get("error_code"), "next_action": result.get("next_action")}
    records = result.get("records") or []
    return 0, {"root": str(root), "records": len(records),
               "hits": [{ "locator": record.get("locator"), "body": (record.get("body") or "")[:120]} for record in records]}


def command_status(args):
    root = Path(args.root)
    nodes = sorted((root / "nodes").glob("*/rev_*.md")) if (root / "nodes").exists() else []
    audit = root / "audit" / "audit.jsonl"
    rows = 0
    if audit.exists():
        rows = sum(1 for line in audit.read_text(encoding="utf-8").splitlines() if line.strip())
    manifest = root / "manifest.json"
    return 0, {"root": str(root), "exists": root.exists(), "node_revisions": len(nodes),
               "audit_rows": rows, "manifest": manifest.exists(),
               "tenant": args.tenant}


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
        # 完整性失败在运行时是异常；CLI 统一成结构化错误，避免上层只拿到 traceback。
        message = str(error)
        error_code = message.split(":", 1)[0] if message else "INTEGRITY_FAILURE"
        code, payload = 1, {"root": args.root, "outcome": "error", "error_code": error_code,
                            "detail": message, "next_action": "inspect_store"}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
