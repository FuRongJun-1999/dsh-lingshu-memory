"""Print a project-local Codex MCP snippet. Never edit a Codex profile."""
import argparse
import json
from pathlib import Path
import sys

if __name__ == "__main__" and any(
    arg == "--workspace" or arg.startswith("--workspace=") for arg in sys.argv[1:]
):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lingshu.codex_mcp import main as workspace_main

    sys.argv.append("--print-config")
    raise SystemExit(workspace_main())

from lingshu_mcp import READ_ONLY_TOOLS, surface  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="initialised local shadow store")
    parser.add_argument("--approve-reads", action="store_true",
                        help="preapprove both read tools for unattended synthetic tests")
    args = parser.parse_args()
    root = args.root.resolve()
    if not surface.store_ready(root):
        parser.error("STORE_NOT_INITIALISED: initialise a separate store with lingshu_cli.py init")
    # JSON strings and string arrays are also TOML basic strings and arrays.
    # Keep non-BMP characters intact (TOML rejects UTF-16 surrogate escapes).
    def encode(value):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")

    adapter = Path(__file__).resolve().with_name("lingshu_mcp.py")
    argv = ["-X", "utf8", "-B", str(adapter), "--root", str(root), "--read-only"]
    print("[mcp_servers.lingshu]")
    print("command =", encode(sys.executable))
    print("args =", encode(argv))
    print("enabled_tools =", encode(sorted(READ_ONLY_TOOLS)))
    print("required = true")
    if args.approve_reads:
        for name in sorted(READ_ONLY_TOOLS):
            print(f"\n[mcp_servers.lingshu.tools.{name}]")
            print('approval_mode = "approve"')


if __name__ == "__main__":
    main()
