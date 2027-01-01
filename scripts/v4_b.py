"""对独立合成资料串行测试备份与恢复。只连接显式给定的单个真实宿主。"""

from argparse import ArgumentParser
import os
from pathlib import Path

from lingshu.adapters import renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.persona_directory import add, workspace
from scripts.v4_feedback import tools
from scripts.v4_s_protection import mark


def mode(owner, name):
    """功能名：切换临时人格的测试权限。适用条件：临时实例。
    子功能：读取最新版本并复查。不适用条件：不访问日常配置。
    """
    view = owner.dashboard()
    if view["mode"] != name:
        owner.switch(name, view["revision"])
    assert owner.dashboard()["mode"] == name


def baseline(args):
    """功能名：核对现有快照边界。适用条件：新建合成双人格。
    子功能：保护、已忘、暂停、待批和原件对照。不适用条件：不作加密证明。
    """
    with workspace() as (_, group, first):
        second = add(group, first)
        owner = Persona(first)
        other = second.path.parent
        root = first.path.parent
        with tools(args, other) as ask:
            assert ask("memory_status")["mode"] == "ask"
            mode(Persona(second), "full")
            assert ask("remember", title="乙库", content="ETH-556-OTHER", area="common")["status"] == "saved"
        with tools(args, root) as ask:
            status = ask("memory_status")
            assert status["mode"] == "ask" and status["persona"] == first.scope.owner
            assert "ETH-556-OTHER" not in str(ask("recall", query="ETH-556-OTHER", cross=True))
            empty = group.request(first, dict(action="backup"))
            assert empty["pending"] == 0
            mode(owner, "full")
            kept = ask("remember", title="枫叶约定", content="我的大学同学周扬喜欢摄影。MAPLE-123", area="common")
            assert kept["status"] == "saved"
            mark(owner, kept["id"], "protected")
            assert "cannot_forget" in str(ask("forget", target=kept["id"]))
            forgotten = ask("remember", title="撤回一项", content="LOST-ABC", area="common")
            assert ask("forget", target=forgotten["id"])["status"] == "saved"
            assert "LOST-ABC" not in str(ask("recall", query="LOST-ABC"))
            assert ask("remember", title="个人样本", content="ME-735-private", area="session")["status"] == "saved"
            assert "ME-735-private" not in str(ask("recall", chat="b", query="ME-735-private", cross=True))
            assert "周扬" in str(ask("recall", kind="people"))
            mode(owner, "ask")
            assert ask("remember", title="等待确认", content="PENDING-987", area="common")["status"] == "pending"
            _, enabled, rev = owner.settings()
            owner.configure(True, enabled, rev)
            assert ask("memory_status")["paused"]
            assert "MAPLE-123" not in str(ask("recall", query="MAPLE-123"))
        keep = renewal_data.stamp(other)
        saved = group.request(first, dict(action="backup"))
        copy = group.folder / "archives" / first.scope.owner / saved["id"] / "data"
        assert saved["stamp"] == renewal_data.stamp(copy) == renewal_data.stamp(root)
        assert saved["pending"] == 1 and group.request(second, dict(action="history"))["items"] == []
        files = [x for x in copy.rglob("*") if x.is_file()]
        assert all(b"ETH-556-OTHER" not in f.read_bytes() for f in files)
        assert not any(x.name in {"config.toml", "cordis.patch.yml"} for x in files)
        assert b"PENDING-987" in (copy / "journal.sqlite3").read_bytes()
        assert any(b"MAPLE-123" in x.read_bytes() for x in files if x.suffix == ".md")
        assert renewal_data.describe(copy, legacy=False) == renewal_data.describe(root, legacy=False)
        clone = Persona(open_instance(copy))
        assert clone.settings()[0]
        assert clone.store.read().head == first.read().head
        assert keep == renewal_data.stamp(other)
        print("PASS B0 empty, two personas, two chats, protection, withdrawal, pause, pending, people and plaintext copy")


def migrated(args):
    """功能名：复查获准的旧版资料与备份。适用条件：仅使用经校验的 0.12.1 合成资料。
    子功能：独立核实旧原件不变，快照只含获准内容。不适用条件：不启用旧工具。
    """
    from scripts.v4_t_legacy import transfer
    from lingshu.adapters.persona_materials import notes
    with workspace() as (home, group, store):
        raw = transfer(home, args.legacy)
        notes(Persona(store), [("library", "展览", raw)], "独立合成样本")
        saved = group.request(store, dict(action="backup"))
        copy = group.folder / "archives" / store.scope.owner / saved["id"] / "data"
        assert copy != store.path.parent and renewal_data.stamp(copy) == saved["stamp"]
        with tools(args, store.path.parent) as ask:
            people = ask("recall", kind="people")["items"]
            assert [p["name"] for p in people] == ["周扬"]
        originals = [p.read_text(encoding="utf-8") for p in (copy / "originals").rglob("*.md")]
        assert any(raw in text for text in originals)
        assert all("沈青" not in text and "李明" not in text for text in originals)
        print("PASS B0.4 source and selected copy only, 2 held records absent from independent snapshot")


def main():
    """功能名：启动一端备份验收。适用条件：离线测试环境和真实宿主程序。
    子功能：检查设备屏蔽和单端参数。不适用条件：不启动模型或访问用户实例。
    """
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--legacy", type=Path)
    parser.add_argument("--stage", choices=["B0"], required=True)
    args = parser.parse_args()
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        parser.error("需要启用断言和继承的 GPU 屏蔽")
    if args.dsh and not args.node:
        parser.error("缺少 Node")
    baseline(args)
    if args.legacy:
        migrated(args)


if __name__ == "__main__":
    main()
