"""Command-line entry point for the isolated shadow runtime.

Five commands: init, write, read, get, status. Request shapes come from
shadow_runtime.surface so the command line and the MCP adapter cannot drift.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 功能名：旧脚本直达统一工作台。适用条件：明确指定 --workspace。
# 子功能：在载入旧运行时前转发完整参数。不适用条件：不转换旧凭据或猜测目录。
if __name__ == "__main__" and any(
    arg == "--workspace" or arg.startswith("--workspace=") for arg in sys.argv[1:]
):
    from lingshu.__main__ import main as workspace_main
    raise SystemExit(workspace_main())


from shadow_runtime import surface  # noqa: E402


def command_init(args):
    store = surface.open_store(args.root)
    marker = surface.refresh_marker(args.root, args.tenant)
    payload = {"root": str(args.root), "tenant": args.tenant, "state": "initialised",
               "storage": "markdown source + json index", "store": type(store).__name__,
               "marker": marker}
    if marker["tenant_conflict"]:
        payload["state"] = "tenant-changed"
        payload["previous_tenant"] = marker["previous_tenant"]
    return 0, payload


def require_store(args):
    """The CLI must answer "is this a store" the same way the MCP adapter does."""
    if not surface.store_ready(args.root):
        print(json.dumps({"root": str(args.root), "outcome": "error",
                          "error_code": "STORE_NOT_INITIALISED", "next_action": "fix_input",
                          "detail": "no usable store marker at this root"}, ensure_ascii=False, sort_keys=True))
        raise SystemExit(1)


def command_write(args):
    require_store(args)
    at, now_int = surface.parse_instant(args.at)
    readers = list(args.readers or [])
    if any("," in reader for reader in readers):
        print(json.dumps({"outcome": "error", "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                          "detail": "--readers takes space-separated names, not commas"}, sort_keys=True))
        raise SystemExit(2)
    readers = sorted(set(readers or [args.as_principal]))
    store = surface.open_store(args.root)
    result = store.execute(surface.write_request(args.token, args.content, at, readers, args.sensitivity,
                                               principal=args.as_principal),
                           surface.context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session, reuse_create_time=not surface.at_was_explicit(args.at))
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    receipt = result.get("historical_receipt") or {}
    target = result.get("target") or {}
    return 0, {"root": str(args.root), "commit_status": receipt.get("commit_status", target.get("commit_status")),
               "node_id": receipt.get("node_id"), "audit": receipt.get("audit_state", target.get("audit")),
               "revision": receipt.get("revision")}


def command_read(args):
    require_store(args)
    at, now_int = surface.parse_instant(args.at)
    store = surface.open_store(args.root, match_mode=getattr(args, "match_mode", "legacy"))
    # An empty string is a cursor the caller did not mean to omit; treat it as a
    # malformed one instead of silently returning the first page.
    cursor = getattr(args, "cursor", None)
    if cursor is not None and cursor == "":
        return 1, {"root": str(args.root), "outcome": "error",
                   "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                   "detail": "argument rejected by the request contract"}
    result = store.execute(surface.read_request(args.query, at, args.limit, cursor=cursor),
                           surface.context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    records = result.get("records") or []
    # A truncated result is only usable if the caller can ask for the next page.
    return 0, {"root": str(args.root), "records": len(records),
               "next_cursor": result.get("next_cursor"),
               "hits": [{"locator": record.get("locator"),
                         **surface.body_preview(record.get("body"), 120)}
                        for record in records]}


def command_get(args):
    require_store(args)
    at, now_int = surface.parse_instant(args.at)
    store = surface.open_store(args.root)
    result = store.execute(surface.get_request(args.node_id, at),
                           surface.context(args.as_principal, args.tenant, args.clearance), now_int,
                           trusted_session_id=args.session)
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    records = result.get("records") or []
    if not records:
        return 0, {"root": str(args.root), "found": False, "node_id": args.node_id}
    body = records[0].get("body") or ""
    return 0, {"root": str(args.root), "found": True, "node_id": args.node_id,
               "locator": records[0].get("locator"), "body": body, "body_length": len(body)}


def command_cancel(args):
    """Close out a token that a crash left in an unknown state."""
    require_store(args)
    at, now_int = surface.parse_instant(args.at)
    store = surface.open_store(args.root)
    request = {"kind": "Operation.cancel", "target_operation": args.target,
               "caller_token": args.token, "fencing_epoch": 1, "reason": "recover"}
    result = store.execute(request, surface.context(args.as_principal, args.tenant, args.clearance), now_int)
    if result.get("outcome") != "ok":
        return 1, dict(surface.refusal(result), root=str(args.root))
    target = result.get("target") or {}
    return 0, {"root": str(args.root), "commit_status": target.get("commit_status"),
               "negative_basis": target.get("negative_basis")}


def command_status(args):
    return 0, surface.store_status(args.root, args.tenant)


def build_parser():
    parser = JsonArgumentParser(prog="lingshu_cli", description=(
        "Deprecated --root laboratory. For the shared journal use --workspace with the current Lingshu commands. "
        "Isolated shadow runtime CLI for trusted operators only. Identity flags are "
        "unauthenticated. Do not expose this command to shared-host users."))
    subparsers = parser.add_subparsers(dest="command", required=True, parser_class=JsonArgumentParser)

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
    write.add_argument("--at", default="", help=surface.WRITE_TIME_SCOPE)
    write.add_argument("--readers", nargs="*")
    write.add_argument("--sensitivity", type=int, default=1)
    write.add_argument("--session", default="lingshu-cli")
    write.set_defaults(handler=command_write)

    read = subparsers.add_parser("read", help="search the store")
    common(read)
    read.add_argument("--query", required=True)
    read.add_argument("--match-mode", choices=("legacy", "words"), default="legacy", help=surface.MATCH_HELP)
    read.add_argument("--limit", type=int, default=5)
    read.add_argument("--at", default="", help=surface.READ_TIME_SCOPE)
    read.add_argument("--cursor", default=None)
    read.add_argument("--session", default="lingshu-cli")
    read.set_defaults(handler=command_read)

    get = subparsers.add_parser("get", help="fetch one record by node id")
    common(get)
    get.add_argument("--node-id", required=True)
    get.add_argument("--at", default="", help=surface.READ_TIME_SCOPE)
    get.add_argument("--session", default="lingshu-cli")
    get.set_defaults(handler=command_get)

    status = subparsers.add_parser("status", help="report store state")
    common(status)
    status.set_defaults(handler=command_status)

    cancel = subparsers.add_parser("cancel", help="close out a token left unknown by a crash")
    common(cancel)
    cancel.add_argument("--token", required=True)
    cancel.add_argument("--target", default="Write.create")
    cancel.add_argument("--at", default="")
    cancel.set_defaults(handler=command_cancel)

    refresh = subparsers.add_parser("refresh-index", help="rebuild the search index")
    common(refresh)
    refresh.set_defaults(handler=command_refresh_index)
    return parser


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument errors print the same one-line JSON the successful paths print."""

    def error(self, message):
        payload = {"outcome": "error", "error_code": "INVALID_ARGUMENT",
                   "next_action": "fix_input", "detail": "argument error: " + message}
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        raise SystemExit(2)


def _cli_hint(payload):
    """The CLI has a fixed caller, so "authenticate" is not an action a user can take."""
    if not isinstance(payload, dict):
        return payload
    action = payload.get("next_action")
    if action == "authenticate":
        # next_action is a contract field: the MCP adapter and the CLI must agree on
        # it, so the CLI adds the actionable hint instead of rewriting the value.
        payload = dict(payload)
        payload["hint"] = "pass --as-principal and --clearance to act as another principal"
    elif action == "refresh_snapshot":
        payload = dict(payload)
        payload["hint"] = "run lingshu_cli.py refresh-index --root <root> to rebuild the index"
    return payload


def command_refresh_index(args):
    require_store(args)
    store = surface.open_store(args.root)
    result = store.rebuild_index(durable=False)
    # The full inverted table is megabytes on a real store; report the seal, not the table.
    summary = {key: result.get(key) for key in ("index_sha", "content_generation", "policy_generation", "manifest_sha")}
    return 0, {"root": str(args.root), "index": "rebuilt", "detail": summary}


def main(argv):
    args = build_parser().parse_args(argv)
    try:
        code, payload = args.handler(args)
    except ValueError as error:
        failure = surface.failure(error)
        next_action = "fix_input" if failure.get("error_code") == "INVALID_ARGUMENT" else "inspect_store"
        code, payload = 1, {"root": args.root, "outcome": "error", **failure,
                            "next_action": next_action}
    print(json.dumps(_cli_hint(payload), ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
