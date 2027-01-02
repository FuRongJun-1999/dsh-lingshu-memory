"""J10 两个隔离本机用户、两个实际宿主、交接和分叉核验。"""
from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import backup_package as package, backup_restore as restore, backup_places, renewal_data
from lingshu.adapters import persona_registry as registry, persona_transfer as transfer, persona_backups
from lingshu.adapters.instance import open_instance
from lingshu.adapters.instance_data import open_clean
from lingshu.adapters.personas import Directory
from lingshu.kernel import Horizon, Rejected
from lingshu.persona import Persona
from lingshu.studio.backup_window import comparison_text
from scripts.persona_directory import add
from scripts.v11_client import confirmed
from scripts.v4_b import mode
from scripts.v4_feedback import tools
from scripts.v4_j7 import temporary

TEST = TestCase()


def writable(opts, root, title):
    """功能名：由宿主写入可识别的合成回执。适用条件：本次新建的测试用户。
    子功能：独立重开后逐条比对。不适用条件：不代替真人审查。
    """
    owner = Persona(open_instance(root))
    mode(owner, "full")
    with tools(opts, root) as send:
        row = send("remember", chat="new" + str(len(owner.dashboard()["records"])),
                   title=title, content=title + "合成", area="common")
        assert row["status"] == "saved", row
    return row["id"]


def stable(c):
    """功能名：核对目录和身份。适用条件：同名独立实例和同卷移动。
    子功能：重复打开同一主库，拒绝外部副本冒充、未知登记与旧句柄。不适用条件：不探测未知目录。
    """
    c.note("登记范围对照")
    with temporary() as (box, key):
        home = box.parent
        root = home / "自选"
        store = open_instance(root, create=True)
        owner = Persona(store)
        confirmed(owner, source="edit", prompt="我是清风，负责样张。")
        group = Directory(store, Persona)
        other = add(group, store, name="清风", prompt="我是清风，负责二读。")
        ident = store.scope.owner
        assert other.scope.owner != ident and registry.entries(other.scope.owner)[0]["primary"]
        assert registry.load(ident)["main"]["path"] == str(root.resolve())
        entry = writable(c.opts, root, "原始记忆")
        confirmed(owner, source="edit", prompt="我是清风，负责印刷和样张。")
        assert entry in str(Persona(open_instance(root)).dashboard())
        copies = home / "副本"
        renewal_data.copy(root, copies)
        with TEST.assertRaisesRegex(Rejected, "backup_duplicate"):
            open_instance(copies)
        main, extra = registry.entries(ident)
        assert main["primary"] and not extra["primary"] and extra["state"] == "present"
        with closing(restore.Preview(copies, None, owner_for=Persona, local=True)) as preview:
            preview.review()
            assert preview.shared and preview.comparison["kind"] == "same"
            assert not any(str(preview.area) in str(record) for record in registry.entries(ident))
        moved = home / "改名"
        root.rename(moved)
        assert registry.entries(ident)[0]["state"] == "missing"
        assert open_instance(moved).scope.owner == ident
        assert registry.entries(ident)[0]["path"] == str(moved)
        with TEST.assertRaises((Rejected, RuntimeError, OSError)):
            store.read()
        assert not root.exists()
        assert writable(c.opts, moved, "改名后")
        proof = registry.record(ident)
        payload = proof.read_bytes()
        proof.write_bytes(b"{}")
        try:
            with TEST.assertRaises((Rejected, ValueError, OSError)):
                open_instance(moved)
            assert backup_places.existing(ident, None, None)
        finally:
            proof.write_bytes(payload)
        print("named peers, revision, two reopenings, same-volume move, unregistered copy, no staging enrollment")


def branches(c):
    """功能名：用两个独立主目录产生分叉。适用条件：两份都含独有的合成原件。
    子功能：共同历史、继续原库、过期确认、连接阻断、异常恢复、成功留档及已开句柄。不适用条件：不自动归并。
    """
    c.note("共同历史核对")
    with temporary() as (box, key):
        root = box.parent / "original"
        store = open_instance(root, create=True)
        group = Directory(store, Persona)
        ident = store.scope.owner
        shared = writable(c.opts, root, "共同稿")
        package.export(store, box, key)
        external = root.with_name("复制")
        renewal_data.copy(root, external)
        local = writable(c.opts, root, "本地新增")
        with closing(restore.Preview(box, key, group, store, owner_for=Persona)) as view:
            view.review()
            assert view.shared and view.comparison["kind"] == "current_newer"
            with TEST.assertRaisesRegex(Rejected, "backup_duplicate"):
                view.activate()
        with temporary():
            away = writable(c.opts, external, "异地新增")
        with TEST.assertRaisesRegex(Rejected, "backup_duplicate"):
            open_instance(external)
        proof = renewal_data.stamp(external)

        def ready():
            """功能名：生成新鲜核验。适用条件：原库和分支均在。
            子功能：检查差异摘要。不适用条件：不写入来源。
            """
            preview = restore.Preview(external, None, group, store, owner_for=Persona, local=True)
            preview.review()
            assert preview.comparison["kind"] == "fork" and preview.comparison["shared"] == 1
            assert "各自的改动" in comparison_text(preview.comparison)
            return preview

        with closing(ready()) as review:
            newer = writable(c.opts, root, "预览后新增")
            with TEST.assertRaisesRegex(Rejected, "history_changed"):
                transfer.rollback(review, True)
        before = renewal_data.stamp(root)
        with closing(ready()) as review:
            with patch.object(transfer, "connections", return_value=[dict(host="codex", unknown=True)]), \
                    TEST.assertRaisesRegex(Rejected, "disconnect_first"):
                transfer.rollback(review, True)
        real = persona_backups.replace_files
        attempts = []

        def interrupt(*args):
            """功能名：故障发生在已写入后。适用条件：完整保留两边的独立样本。
            子功能：要求按真实路径恢复原文件。不适用条件：不改动生产资料。
            """
            real(*args)
            attempts.append(True)
            if len(attempts) == 1:
                raise PermissionError("occupied")

        with closing(ready()) as review, patch.object(persona_backups, "replace_files", side_effect=interrupt):
            with TEST.assertRaises(PermissionError):
                transfer.rollback(review, True)
        assert len(attempts) == 2 and renewal_data.stamp(root) == before and renewal_data.stamp(external) == proof
        prior = open_instance(root)
        with closing(ready()) as review:
            assert review.comparison["current"]["count"] == 2 and review.comparison["incoming"]["count"] == 1
            result = transfer.rollback(review, True)
        assert renewal_data.stamp(result["archive"] / "data") == before
        assert renewal_data.stamp(external) == proof
        with TEST.assertRaises(Rejected):
            prior.read()
        after = Persona(open_instance(root))
        assert after.store.scope.owner == ident and after.dashboard()["mode"] == "ask"
        titles = str(after.dashboard()["records"])
        assert away in titles and shared in titles and local not in titles and newer not in titles
        with tools(c.opts, root) as send:
            assert away in str(send("recall", chat="after", query="异地新增"))
        assert list(registry.entries(ident))[0]["primary"]
        print("prefix=1, current+2 and other+1, uncertainty blocked, stale preview, rollback on fault and retention")



def move(c):
    """功能名：独立迁移与取消。适用条件：客户从普通备份切换到跨机移交。
    子功能：曾连接过的旧句柄、前后变化、恢复和失去原机的情况。不适用条件：不证明离线全局互斥。
    """
    c.note("移交控制")
    with temporary() as (box, key):
        root = box.parent / "private"
        store = open_instance(root, create=True)
        ident = store.scope.owner
        first = writable(c.opts, root, "移交前原件")
        copy = box.with_name("ordinary")
        package.export(store, copy, key.with_name("ordinary"))
        second = writable(c.opts, root, "日常备份后")
        client = Persona(store)
        for host in ("dsh", "codex"):
            linked = client.local("assistant", dict(host=host, action="connect"))
            assert linked["state"] == "ready" and transfer.connections(root)
            with TEST.assertRaisesRegex(Rejected, "disconnect_first"):
                transfer.migrate(store, box, key, owner_for=Persona)
            unlinked = client.local("assistant", dict(host=host, action="disconnect", stamp=linked["stamp"]))
            assert unlinked["state"] == "available" and not transfer.connections(root)
        assert not box.exists() and not registry.held()
        saved = restore.Preview.review

        def raced(self):
            """功能名：迁移时用真实操作触发快照过期。适用条件：只操作本次合成库。
            子功能：工作库有新增时不得冻结较早的快照。不适用条件：不施加并行压力。
            """
            result = saved(self)
            mode(Persona(store), "ask")
            return result

        with patch.object(restore.Preview, "review", raced):
            early = transfer.migrate(store, box.with_name("early"), key.with_name("early"), owner_for=Persona)
        assert early["checked"] and not early["frozen"] and early["freeze_error"] == "history_changed", early
        assert not registry.held()
        prior = open_instance(root)
        result = transfer.migrate(store, box, key, owner_for=Persona)
        assert result["checked"] and result["frozen"]
        row, = registry.held()
        assert row["hold"]["batch"] == result["id"] and registry.entries(ident)[0]["frozen"]
        with TEST.assertRaisesRegex(Rejected, "backup_frozen"):
            open_instance(root)
        with TEST.assertRaisesRegex(Rejected, "backup_frozen"):
            prior.read()
        with TEST.assertRaisesRegex(Rejected, "backup_frozen"):
            client.local("assistant", dict(host="dsh", action="connect"))
        with closing(restore.Preview(root, None, owner_for=Persona, local=True)) as frozen:
            frozen.review()
            assert frozen.shared and not frozen.comparison and frozen.info["active"] == 2
        with TEST.assertRaises(Rejected):
            transfer.cancel(ident, row["hold"])
        transfer.cancel(ident, row["hold"], confirmed=True)
        with TEST.assertRaises(Rejected):
            transfer.cancel(ident, row["hold"], confirmed=True)
        store = open_instance(root)
        box2, key2 = box.with_name("final"), key.with_name("final")
        assert transfer.migrate(store, box2, key2, owner_for=Persona)["frozen"]
        with temporary(), closing(restore.Preview(box2, key2, owner_for=Persona)) as incoming:
            incoming.review()
            assert incoming.info["migration"] and not incoming.shared
            restored = incoming.activate()
            new = Persona(open_instance(restored))
            assert new.store.scope.owner == ident and new.dashboard()["mode"] == "ask"
            with tools(c.opts, restored) as send:
                assert second in str(send("recall", chat="after", query="日常备份后"))
        with temporary(), closing(restore.Preview(copy, key.with_name("ordinary"), owner_for=Persona)) as lost:
            lost.review()
            assert not lost.info["migration"]
            fallback = lost.activate()
            with tools(c.opts, fallback) as send:
                assert first in str(send("recall", chat="after", query="移交前原件"))
        print("ordinary remains live, transfer recheck raced, explicit cancel, frozen handles, new device and lost source")


def separate(c):
    """功能名：独立继承与来源。适用条件：只有人批准的普通原件可逐件选择。
    子功能：默认空范围、已改范围拒绝、目标侧回读与后续独立。不适用条件：不允许对全部资料无提示复制。
    """
    c.note("继承控制")
    with temporary() as (box, key):
        root = box.parent / "origin"
        store = open_instance(root, create=True)
        owner = Persona(store)
        confirmed(owner, source="edit", prompt="我是清风，核对引文。")
        eligible = writable(c.opts, root, "校对样张")
        with tools(c.opts, root) as send:
            private = send("remember", title="日记", content="J10 PRIVATE", area="session")["id"]
            task = send("remember", part="plan", title="承诺赴约", content="周一交付", area="common")["id"]
        package.export(store, box, key)
        with closing(restore.Preview(box, key, store=store, owner_for=Persona)) as review:
            review.review()
            plan = transfer.inheritance(review, [])
            assert plan["rows"] == []
            with TEST.assertRaises(Rejected):
                transfer.inherit(review, [eligible], plan["stamp"], confirmed=True)
            with TEST.assertRaises(Rejected):
                transfer.inheritance(review, [private])
            with TEST.assertRaises(Rejected):
                transfer.inheritance(review, [task])
            empty = transfer.inherit(review, [], plan["stamp"], confirmed=True)
            assert not Persona(open_instance(empty)).dashboard()["records"]
        with closing(restore.Preview(box, key, store=store, owner_for=Persona)) as review:
            review.review()
            selected = transfer.inheritance(review, [eligible])
            with TEST.assertRaises(Rejected):
                transfer.inherit(review, [eligible], selected["stamp"])
            recipient = transfer.inherit(review, [eligible], selected["stamp"], confirmed=True)
        child = Persona(open_instance(recipient))
        assert child.store.scope.owner not in (store.scope.owner, open_instance(empty).scope.owner)
        assert child.dashboard()["mode"] == "ask" and child.dashboard()["pending"] == []
        now = datetime.now(UTC)
        original, = child.engine.snapshot(Horizon(now, now)).live.values()
        assert original.origin == "retold" and store.scope.owner[-8:] in original.event and original.id != eligible
        assert "转述副本" in original.tags
        writable(c.opts, root, "新库不应同步")
        with tools(c.opts, recipient) as send:
            assert original.id in str(send("recall", chat="child", query="校对样张"))
            for word in ("PRIVATE", "承诺赴约", "新库不应同步"):
                assert word not in str(send("recall", chat="child", query=word, cross=True).get("items"))
        print("0 selected by default; 1 voluntary retold copy; private, commitments and permissions excluded")


CASES = (stable, branches, move, separate)
