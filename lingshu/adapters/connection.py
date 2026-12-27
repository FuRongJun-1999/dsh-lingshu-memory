"""生成同一 stdio 服务的不同配置语法，不改动任何宿主。"""
from __future__ import annotations

import json
import os
import sys
from hashlib import sha256
from pathlib import Path

from ..kernel.model import check


def default_home() -> Path:
    """功能名：定位默认实例。适用条件：单用户本机。
    子功能：使用本机应用数据目录或主目录私有子目录。不适用条件：不尝试定位旧库或宿主资料。
    """
    base = Path(os.environ["LOCALAPPDATA"]) if os.name == "nt" else Path.home() / ".local/share"
    return base / "Lingshu" / "default"


def configuration(root: Path, style: str = "mcpServers") -> str:
    """功能名：生成本实例 MCP 连接。适用条件：可信安装包和本机绝对路径。
    子功能：选定当前解释器或随包控制台，生成 JSON 或 TOML。不适用条件：不写宿主配置或携带会话凭据。
    """
    check(root.is_absolute() and style in ("mcpServers", "vscode", "toml"), "configuration")
    if getattr(sys, "frozen", False):
        program = Path(sys.executable).with_name("lingshu-mcp.exe")
        check(program.is_file(), "missing_runtime")
        manifest = program.parent / "_internal" / "lingshu-mcp.sha256"
        check(manifest.is_file() and manifest.read_text(encoding="ascii") == sha256(program.read_bytes()).hexdigest(),
              "missing_runtime")
        args = []
    else:
        program = Path(sys.executable)
        script = Path(__file__).resolve().parents[1] / "persona_mcp.py"
        args = ["-I", "-B", "-X", "utf8", str(script)]
    args += ["--instance", str(root)]
    if style == "toml":
        return ("[mcp_servers.lingshu]\ncommand = " + json.dumps(str(program), ensure_ascii=False)
                + "\nargs = " + json.dumps(args, ensure_ascii=False) + "\n")
    item = dict(command=str(program), args=args)
    return json.dumps({"servers" if style == "vscode" else style: {"lingshu": item}},
                      ensure_ascii=False, indent=2)
