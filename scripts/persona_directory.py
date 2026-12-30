"""用两个同名人格的真实 DSH 执行器核对创建、权限、备份和隔离。"""

from contextlib import contextmanager
from hashlib import sha256
import os
import subprocess
import sys
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import persona_backups as backups
from lingshu.adapters.instance import open_instance
from lingshu.adapters.personas import Directory, active_profile
from lingshu.adapters.renewal_data import stamp
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v11_profile import confirmed
from scripts.v4_qa import sandbox


@contextmanager
def workspace():
    """功能名：构建独立管理目录。适用条件：仅合成资料。
    子功能：隔离宿主目录与原人格，退出自动清理。不适用条件：不访问用户配置。
    """
    with TemporaryDirectory(prefix="m-persona-") as tmp:
        folder = Path(tmp)
        with patch.dict(
            os.environ,
            dict(
                DSH_HOME=str(folder / "dsh"),
                CODEX_HOME=str(folder / "codex"),
                LOCALAPPDATA=str(folder),
            ),
        ):
            store = open_instance(folder / "first", create=True)
            confirmed(Persona(store), "edit", prompt="我是清风，合成甲。")
            yield folder, Directory(store, Persona), store


def add(group, store, name="清风", prompt="我是清风，合成乙。"):
    """功能名：预览并确认合成新实例。适用条件：仅临时目录。
    子功能：核对重放不得重复建库。不适用条件：不用于真人确认。
    """
    payload = dict(name=name, prompt=prompt)
    offer = group.request(store, dict(action="create_preview", **payload))
    body = dict(action="create", stamp=offer["stamp"], confirmed=True, **payload)
    result = group.request(store, body)
    rejects(lambda: group.request(store, body))
    return group.get(result["open"])


def rejects(op):
    """功能名：确认预期的拒绝。适用条件：传入无效选择或过期动作。
    子功能：拒绝吞掉其他异常。不适用条件：不检查错误文案。
    """
    try:
        op()
    except Rejected:
        return
    raise AssertionError("动作未被拒绝")


def run(opts):
    """功能名：核对同名隔离与恢复。适用条件：已安装的独立 DSH。
    子功能：保存模拟笔记、备份、错误恢复、恢复甲库并重新查询两库。不适用条件：不连接用户助手。
    """
    with workspace() as (_, group, a):
        existing = stamp(a.path.parent)
        first = a.scope.owner
        with client(opts, a.path.parent) as call:
            original = call("memory_status")
            assert original["persona"] == first and original["mode"] == "ask"
        assert not group.folder.exists()
        b = add(group, a)
        second = b.scope.owner
        assert second != first
        rows = group.list(second)["items"]
        assert [r["name"] for r in rows] == ["清风", "清风"] and len(rows) == 2
        assert "合成乙" not in str(rows) and "合成甲" not in str(rows)
        assert "合成乙" not in (group.members / second / "entry.json").read_text(
            encoding="utf8"
        )
        assert (
            active_profile(group.get(first))["version"] == original["persona_version"]
        )
        rejects(lambda: group.get("../elsewhere"))
        Persona(a).switch("full", 0)
        with client(opts, a.path.parent) as call:
            assert call("memory_status")["mode"] == "full"
            assert (
                call("remember", title="临时标记", content="只在甲库青苹果")["status"]
                == "saved"
            )
        with client(opts, b.path.parent) as call:
            status = call("memory_status")
            assert status["mode"] == "ask" and status["persona"] == second
            assert not call("recall", query="青苹果", cross=True)["items"]
        print("M1.1-4 same name, two owners, separate modes, zero cross hits")
        snapshot = group.request(a, dict(action="backup"))
        assert group.request(a, dict(action="history"))["items"] == [snapshot]
        assert group.request(b, dict(action="history"))["items"] == []
        other = stamp(b.path.parent)
        cmd = dict(action="restore_preview", id=snapshot["id"])
        old = group.request(a, cmd)
        with client(opts, a.path.parent) as call:
            assert (
                call("remember", title="临时标记二", content="备份后蓝水杯")["status"]
                == "saved"
            )
        restore = dict(
            action="restore", id=snapshot["id"], confirmed=True, stamp=old["stamp"]
        )
        rejects(lambda: group.request(a, restore))
        restore["stamp"] = group.request(a, cmd)["stamp"]
        assert group.request(a, restore)["restored"]
        assert (
            stamp(b.path.parent) == other
            and stamp(a.path.parent) == snapshot["stamp"] != existing
        )
        assert len(group.request(a, dict(action="history"))["items"]) == 2
        reopened = open_instance(a.path.parent)
        with client(opts, reopened.path.parent) as call:
            assert call("recall", query="青苹果", cross=True)["items"]
            assert not call("recall", query="蓝水杯", cross=True)["items"]
        with client(opts, b.path.parent) as call:
            assert call("memory_status")["persona"] == second
        assert not (a.path.parent / backups.BARRIER).exists()
        print(
            "M1.5-6 stale refused; restore A 1/0, B unchanged; reopen original and secondary PASS"
        )


def prior_bundle(opts, target=None):
    """功能名：从旧的 1.1.0 解压包续接。适用条件：只在新建目录模拟历史资料。
    子功能：旧程序经 DSH 保存后用当前代码或另一份解压包重开，核对状态、记忆和身份。不适用条件：不中途操作已连接的真人实例。
    """
    if target is not None:
        first_binary = opts.bundle / "lingshu-mcp.exe"
        next_binary = target / "lingshu-mcp.exe"
        if sha256(first_binary.read_bytes()).digest() == sha256(next_binary.read_bytes()).digest():
            raise SystemExit("请提供两份不同的测试版本")
    with TemporaryDirectory(prefix="m-original-") as tmp:
        folder = Path(tmp)
        root = folder / "instance"
        subprocess.run(
            [opts.bundle / "lingshu-mcp.exe", "--init", "--instance", root],
            cwd=folder,
            env=sandbox(folder),
            check=True,
            timeout=35,
            capture_output=True,
        )
        store = open_instance(root)
        Persona(store).switch("full", 0)
        with client(opts, root) as call:
            first = call("memory_status")
            assert (
                call("remember", title="基线题", content="旧候选柠檬")["status"]
                == "saved"
            )
        after = SimpleNamespace(node=opts.node, client=opts.client, bundle=target)
        with client(after, root) as call:
            current = call("memory_status")
            for key in ("persona", "persona_version", "mode", "chat_code"):
                assert current[key] == first[key], key
            assert call("recall", query="柠檬")["items"][0]["content"] == "旧候选柠檬"
        group = Directory(open_instance(root), Persona)
        owner = group.get(first["persona"])
        assert owner.path.parent == root
        kind = "new ZIP" if target is not None else "source"
        print(f"PASS M1.6 old ZIP to {kind}, saved record and all four keys match")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        raise SystemExit("NODE DSH_DIR [OLD_BUNDLE [NEW_BUNDLE]]")
    params = options(sys.argv[1:4])
    if params.bundle:
        prior_bundle(params, Path(sys.argv[4]) if len(sys.argv) == 5 else None)
    else:
        run(params)
