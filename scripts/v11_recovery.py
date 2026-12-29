"""DSH 串行复现升级中断、写入锁、过期预览、备份损坏、撤销接入和恢复。"""

from contextlib import ExitStack
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import assistant, quick_upgrade, renewal, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.v4_qa import sandbox
from scripts.v4_safety_dsh import connector
from scripts.v11_client import client, options, approve
from scripts.v11_personal import legacy, read_sample


def fails(error, code, action, *args, **kwargs):
    """功能名：核对预期拦截点。适用条件：单次可确定的合成异常。
    子功能：按异常类型和具体原因验收。不适用条件：忽略未知失败或吞掉断言。
    """
    try:
        action(*args, **kwargs)
    except error as exc:
        assert str(exc) == code, str(exc)
        return
    raise AssertionError(code)


def host_settings(opts, active, op, **data):
    """功能名：在独立宿主登记或断开。适用条件：临时主目录已设置。
    子功能：让已发布的连接片段始终指向受验程序。不适用条件：改动日常配置。
    """
    with ExitStack() as stack:
        if opts.bundle:
            stack.enter_context(patch.object(sys, "frozen", True, create=True))
            stack.enter_context(
                patch.object(sys, "executable", str(opts.bundle / "灵枢.exe"))
            )
        return assistant.setup(active, dict(host="dsh", action=op, **data))


def reopen(opts, active, base, old):
    """功能名：实测宿主在途请求和断开。适用条件：独立旧版资料迁移成功。
    子功能：锁冲突重试、过期审批失效、原配置撤回后拒绝在途写入。不适用条件：真实资料的人类审批。
    """
    service = host_settings(opts, active, "connect")
    assert service["state"] == "ready", service
    path = base / ".dsh" / "cordis.patch.yml"
    entry = assistant.inspect("dsh", path.read_bytes().decode()).entry
    owner = Persona(open_instance(active))
    with client(opts, active, entry=entry) as call:
        read_sample(call, old)
        ask = dict(title="交接核对", content="核对草稿", request_id="verified-retry")
        with owner.store.lock:
            blocked = call("remember", **ask)
            assert blocked.get("status") == "unavailable", blocked
        assert not owner.dashboard()["pending"]
        req = call("remember", **ask)
        assert req["status"] == "pending" and call("remember", **ask)["id"] == req["id"]
        (first,) = owner.dashboard()["pending"]
        version = call("memory_status", receipt=req["id"], include_draft=True)[
            "receipt"
        ]["version"]
        updated = call(
            "update_memory",
            operation="draft",
            target=req["id"],
            version=version,
            changes=dict(content="合成的新版本"),
        )
        assert updated["status"] == "pending", updated
        fails(Rejected, "stale_snapshot", owner.decide, req["id"], first["stamp"], True)
        approve(owner, req)
        assert call("remember", **ask)["id"] == req["id"]
        assert (
            len([r for r in owner.dashboard()["records"] if r["id"] == req["id"]]) == 1
        )
        print(
            "PASS locked write rejected, one replay and approval, stale draft never used",
            flush=True,
        )
        server = host_settings(opts, active, "status")
        assert server["state"] == "ready"
        assert (
            host_settings(opts, active, "disconnect", stamp=server["stamp"])["state"]
            == "available"
        )
        rejected = call("remember", title="已断开", content="不得写入")
        assert rejected.get("reason") == "disconnected", rejected
        assert not path.exists() and not owner.dashboard()["pending"]
    assert host_settings(opts, active, "connect")["state"] == "ready"
    with client(
        opts, active, entry=assistant.inspect("dsh", path.read_bytes().decode()).entry
    ) as call:
        assert "合成的新版本" in str(call("recall", query="交接核对"))
        print(
            "PASS disconnected live service refused, verified reconnect recovered the approved version",
            flush=True,
        )


def short_name(folder):
    """功能名：取得同一旧库的实际短名。适用条件：启用短文件名的 Windows 隔离测试卷。
    子功能：验证长短名称不同却指向同一实体。不适用条件：猜测别名或在不支持时把原名算成短名。
    """
    import ctypes

    assert os.name == "nt"
    get_name = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
    get_name.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    result = ctypes.create_unicode_buffer(32768)
    length = get_name(str(folder), result, len(result))
    assert 0 < length < len(result)
    alias = Path(result.value)
    assert alias != folder and alias.name != folder.name and alias.samefile(folder)
    return alias


def verify(opts, python, *, short=False):
    """功能名：模拟各次故障再继续。适用条件：临时旧库、独立 DSH 及已验证版本的 Python。
    子功能：验证旧入口、半完成切换、损坏备份和新版完整副本。不适用条件：断电或生产恢复演练。
    """
    with (
        TemporaryDirectory(prefix="retry110-") as tmp,
        patch.dict(os.environ, sandbox(Path(tmp))),
    ):
        base = Path(tmp)
        root = base / ("original legacy library" if short else "original")
        old = legacy(base, python, "1.0.10", root, "create")
        stamp = renewal_data.stamp(root)
        source = short_name(root) if short else root
        prior = renewal.preview(source)
        with patch.object(renewal.links, "move", side_effect=OSError("interrupted")):
            fails(OSError, "interrupted", renewal.activate, source, prior, source="old")
        phase, dest = renewal.status(root)
        assert phase == "activating" and stamp == renewal_data.stamp(root)
        for closed in (root, dest / "instance"):
            with connector(opts, closed, refusal=True) as no_service:
                assert no_service is None
        active, _ = renewal.resume(root)
        assert renewal.status(root) == ("active", dest)
        if short:
            assert renewal.status(source) == ("active", dest)
            assert renewal.origin(active).samefile(root)
            assert renewal.resume(source)[0] == active
            print("PASS real Windows short path, long path resumed, one folder and activation")
        print(
            "PASS neither copy served during interrupted activation, restart opened only the approved one",
            flush=True,
        )
        reopen(opts, active, base, old)
        check = renewal.rollback_preview(root)
        marker = dest / "original/journal.json"
        valid = marker.read_bytes()
        marker.write_bytes(b"{}")
        fails(Rejected, "backup_changed", renewal.rollback, root, check)
        assert renewal.status(root) == ("active", dest)
        marker.write_bytes(valid)
        with client(opts, active) as call:
            later = call("remember", title="回退前的末条申请", content="仅新版保留")
            assert later["status"] == "pending"
        fails(Rejected, "history_changed", renewal.rollback, root, check)
        with patch.object(quick_upgrade, "detach", side_effect=OSError("interrupted")):
            fails(
                OSError,
                "interrupted",
                renewal.rollback,
                root,
                renewal.rollback_preview(root),
            )
        assert renewal.status(root) == ("returning", dest)
        with connector(opts, active, refusal=True) as no_service:
            assert no_service is None
        full, _, checked = renewal.finish(root)
        assert checked and stamp == renewal_data.stamp(root)
        assert legacy(base, python, "1.0.10", root) == old
        with client(opts, full) as call:
            assert (
                call("memory_status", receipt=later["id"])["receipt"]["status"]
                == "pending"
            )
            assert "合成的新版本" in str(call("recall", query="交接核对"))
        assert not (base / ".dsh/cordis.patch.yml").exists()
        print(
            "PASS damaged backup and stale return rejected, partial return resumed once, verified both copies",
            flush=True,
        )


if __name__ == "__main__":
    use_short = sys.argv[2:3] == ["short"]
    verify(options(sys.argv[3:] if use_short else sys.argv[2:]), Path(sys.argv[1]).resolve(), short=use_short)
