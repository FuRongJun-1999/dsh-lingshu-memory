"""旧的本机备份仍可预览、断开、回退和再恢复。在新建合成环境中逐端验收。"""

from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import assistant, persona_backups, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.persona_directory import add, workspace
from scripts.v4_feedback import tools


def request(group, store, item):
    """功能名：由此测试的持有人预览本机快照。适用条件：已在列表内的同人格快照。
    子功能：核对摘要并生成单次确认。不适用条件：不操作真实待办和外来文件。
    """
    view = group.request(store, dict(action="restore_preview", id=item["id"]))
    assert view["summary"] == item
    return dict(action="restore", id=item["id"], stamp=view["stamp"], confirmed=True)


def interrupted(*args):
    """功能名：在本机替换完成后模拟进程中断。适用条件：仅在复制后的合成目录。
    子功能：留下原有回退屏障，下一次正常开库必须恢复原件。不适用条件：不代替真实断电实验。
    """
    from lingshu.adapters.persona_recovery import replace_files
    replace_files(*args)
    raise SystemExit(83)


def exercise(args):
    """功能名：逐端找回本机列表中的两个时间点。适用条件：没有用户配置的临时应用。
    子功能：确认已连接拒绝恢复、断开、旧预览、自动留档、中断回退和另一人格隔离。不适用条件：不运行旧版助手工具。
    """
    test = TestCase()
    host = "dsh" if args.dsh else "codex"
    with workspace() as (home, group, store):
        root = store.path.parent
        other = add(group, store)
        before_other = renewal_data.stamp(other.path.parent)
        who = Persona(store)
        who.switch("full", who.dashboard()["revision"])
        with tools(args, root) as ask:
            assert ask("remember", title="温室原件", content="SEED-133", area="common")["status"] == "saved"
        saved = group.request(store, dict(action="backup"))
        old = request(group, store, saved)
        with tools(args, root) as ask:
            assert ask("remember", title="温室补记", content="PLANT-151", area="common")["status"] == "saved"
        with test.assertRaises(Rejected):
            group.request(store, old)
        assert assistant._location(host, root).is_relative_to(home)
        ready = assistant.setup(root, dict(action="connect", host=host))
        assert ready["state"] == "ready"
        with test.assertRaisesRegex(Rejected, "disconnect_first"):
            group.request(store, request(group, store, saved))
        assert assistant.setup(root, dict(action="disconnect", host=host, stamp=ready["stamp"]))["state"] == "available"
        before_restore = renewal_data.stamp(root)
        with patch.object(persona_backups, "replace_files", interrupted), test.assertRaises(SystemExit) as exit_result:
            group.request(store, request(group, store, saved))
        assert exit_result.exception.code == 83 and (root / persona_backups.BARRIER).is_dir()
        store = open_instance(root)
        assert not (root / persona_backups.BARRIER).exists() and renewal_data.stamp(root) == before_restore
        assert group.request(store, request(group, store, saved))["restored"]
        assert renewal_data.stamp(root) == saved["stamp"]
        history = group.request(store, dict(action="history"))["items"]
        checkpoints = [item for item in history if item["stamp"] == before_restore]
        assert len(checkpoints) == 2 and len(history) == 3
        with tools(args, root) as ask:
            assert "SEED-133" in str(ask("recall", query="温室原件", cross=True))
            assert "PLANT-151" not in str(ask("recall", query="温室补记", cross=True))
        assert group.request(store, request(group, store, checkpoints[0]))["restored"]
        assert renewal_data.stamp(root) == before_restore
        with tools(args, root) as ask:
            assert ask("memory_status")["mode"] == "full"
            assert "PLANT-151" in str(ask("recall", query="温室补记", cross=True))
        assert renewal_data.stamp(other.path.parent) == before_other
        assert group.request(other, dict(action="history"))["items"] == []
        print("PASS B6.1 original local backup, stale blocked, connected blocked, detach, interrupted rollback, "
              "two prior copies, original and second point, unchanged other persona")
