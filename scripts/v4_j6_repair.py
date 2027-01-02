"""J6 Windows 实际长短名、缺件、换目录、撤回和跨端接回。"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import assistant, connection, persona_binding
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_i_setup import launch_codex
from scripts.v4_s_repair import client, command, options, prepare, sandbox, snapshot


def verify(paths, folder, args, home, root, owner):
    """功能名：双端读回。适用条件：独立目录内已经切换受管服务。
    子功能：检查实际程序、权限和人格一致。不适用条件：不使用提示词或模型推理。
    """
    node, dsh, codex = args
    for host, path in paths.items():
        entry = assistant.inspect(host, assistant._read(path)).entry
        assert Path(entry["command"]).samefile(folder / "lingshu-mcp.exe")
    config = assistant.inspect("dsh", assistant._read(paths["dsh"])).entry
    with client(options([node, dsh, folder]), root, entry=config) as call:
        result = call("memory_status")
        assert result["persona"] == owner and result["mode"] == "ask"
    assert launch_codex(home, codex) == owner


def exercise(new, args, home, mode):
    """功能名：核实程序损坏后的授权边界。适用条件：本次复制的官方候选目录。
    子功能：故障前后核对实例、绑定及其他助手，切换后实际调用。不适用条件：不在原副本中制造故障。
    """
    old = copytree(new, home / "Test original program")
    env = sandbox(home)
    root = home / "Lingshu/default"
    owner = Persona(open_instance(root, create=True))
    files = prepare(home, old, root)
    exe = old / "lingshu-mcp.exe"
    if "alias" in mode:
        short = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(exe), short, len(short))
        assert 0 < size < len(short)
        short_exe = exe.with_name(Path(short.value).name)
        assert "~" in short_exe.name and short_exe.samefile(exe)
        for host, path in files.items():
            doc = assistant.inspect(host, assistant._read(path))
            updated = assistant._verified(doc, dict(doc.entry, command=str(short_exe)), host)
            path.write_bytes(updated.encode())
    if mode != "alias":
        exe.rename(old / "unavailable-synthetic.bak")
    initial = snapshot(root)
    if mode in ("moved", "gone", "revoked"):
        with patch.dict(os.environ, env), patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", str(new / "灵枢.exe")):
            assert connection.default_home() == root
            for host, path in files.items():
                assert assistant._location(host, root) == path
                with persona_binding.changing(path, host, root):
                    pass
                if mode == "revoked":
                    with persona_binding.retiring(path, host):
                        pass
                if mode == "gone":
                    path.write_bytes(b"# removed\n")
                prior = path.read_bytes()
                result = owner.local("assistant", dict(host=host, action="check"))
                if mode == "moved":
                    assert result.get("repair_note") == "restored" and result["state"] == "ready", result
                    assert "repair_note" not in owner.local("assistant", dict(host=host, action="check"))
                else:
                    assert path.read_bytes() == prior and result["state"] != "ready"
    else:
        rc = command(new / "灵枢.exe", env, "--restore-links", str(old)).returncode
        report = json.loads((home / "Lingshu/last-recovery.json").read_bytes())["value"]
        assert rc == 0 and sorted((r["host"], r["state"]) for r in report["assistants"]) == [
            ("codex", "updated"), ("dsh", "updated")], (rc, report["result"])
    assert snapshot(root) == initial
    if mode not in ("revoked", "gone"):
        verify(files, new, args, home, root, owner.store.scope.owner)
    print("PASS J6", mode, "both assistants", flush=True)


def main():
    """功能名：顺序验证本机接回。适用条件：指定冻结目录、Node、DSH 与 Codex。
    子功能：每次新建空白用户目录。不适用条件：不触及任何真实人格。
    """
    assert __debug__ and os.name == "nt" and os.environ.get("CUDA_VISIBLE_DEVICES") == "-1"
    folder, *args = map(Path, sys.argv[1:])
    for mode in ("alias", "alias_missing", "long_missing", "moved", "revoked", "gone"):
        with TemporaryDirectory(prefix="ls-j6-") as tmp:
            exercise(folder, args, Path(tmp), mode)


if __name__ == "__main__":
    main()
