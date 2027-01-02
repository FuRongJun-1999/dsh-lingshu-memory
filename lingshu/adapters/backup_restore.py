"""只由原生管理窗口持有的外部核验。预览对象不进入浏览器、助手或持久配置。"""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
from secrets import token_hex
import sqlite3
from tempfile import TemporaryFile
from time import monotonic

from . import backup_package as package, backup_places as places, backup_seal as seal
from . import backup_scratch as staging, persona_inherit, renewal_data, transition
from .backup_jobs import checkpoint
from . import backup_scope, backup_access
from .activity import ActivityStore
from .durability import ExclusiveFileLock, check_directory, fsync_dir
from .instance_data import catalog, open_clean
from .navigation import Navigation
from .persona_catalog import active_profile, moment, safe_id, suggested
from .persona_status import directories
from .revisions import Versions
from ..kernel import Horizon, Rejected
from ..kernel.ledger import digest
from ..kernel.model import check


def source(path: Path, limit=seal.MAX_ARCHIVE, *, full=True) -> tuple:
    """功能名：标记已选择的文件。适用条件：核验前和确认启用前后。
    子功能：绑定文件实体、长度和完整印记。不适用条件：结果仅在内存中复核，不是外部签名。
    """
    with seal.reader(path, limit) as stream:
        info = os.fstat(stream.fileno())
        return (str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                hashlib.file_digest(stream, "sha256").digest() if full else None)


def database(folder: Path, *, caches=False) -> tuple:
    """功能名：解析外部库前先核对 SQLite。适用条件：文件清单与 age 封装均通过。
    子功能：禁用可信架构和写操作，检查表、外键、凭据和页完整性。不适用条件：不执行外来脚本或修理原文件。
    """
    path = folder / "journal.sqlite3"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 64 * 1024**2)
        db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 128)
        entries = package.tables(db, exporting=caches)
        check(db.execute("PRAGMA integrity_check(1)").fetchall() == [("ok",)], "backup_invalid")
        check(db.execute("PRAGMA foreign_key_check").fetchone() is None, "backup_invalid")
        return entries, backup_scope.validate(db, entries)


def clean_derived(folder, entries):
    """功能名：重建前仅移除已识别的派生数据。适用条件：外部包的隔离副本已只读验完。
    子功能：清除缓存及通知痕迹，清理后再次严格核验。不适用条件：不修改来件，不清空历史和授权。
    """
    if entries.intersection({"search_frames", "notification_log"}):
        with closing(sqlite3.connect((folder / "journal.sqlite3").as_uri() + "?mode=rw", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                backup_scope.clear_caches(db)
            db.execute("VACUUM")
        database(folder)


def examine(folder: Path, data: dict, owner_for) -> dict:
    """功能名：核对可读内容和恢复前原权限。适用条件：已解密且逐文件核实的隔离库。
    子功能：独立重开、复核历史、人格、草稿、人物依据和当前可见记录的来源。不适用条件：不向任何模型提交资料。
    """
    entries, counts = database(folder, caches=True)
    check(data["overview"] == renewal_data.describe(folder, legacy=False), "backup_invalid")
    check(package.inventory(folder, data["kind"])["files"] == data["files"], "backup_invalid")
    clean_derived(folder, entries)
    signals = backup_scope.usage(folder, exporting=False, owner_for=owner_for)
    check(data["overview"] == renewal_data.describe(folder, legacy=False), "backup_invalid")
    store = open_clean(folder)
    identity = safe_id(store.scope.owner)
    check(identity == data["overview"]["owner"], "backup_invalid")
    owner = owner_for(store)
    now = datetime.now(UTC)
    view = owner.engine.snapshot(Horizon(now, now))
    nav = Navigation(store, False)
    nav.view()
    check(not nav.invalid, "backup_invalid")
    ActivityStore(store).read(view.head)
    persona_inherit.archive(store)
    profile = active_profile(store)
    paused, enabled, _ = owner.settings()
    actual = owner.dashboard()
    check(actual["mode"] == data["overview"]["mode"] and len(actual["pending"]) == data["overview"]["pending"],
          "backup_invalid")
    with catalog(store) as db:
        book = Versions.read(db)
        check(all(item == identity for series, item in book.history if series == "persona"), "backup_invalid")
    checked, sampled, people, relations = owner.restore_queries(view, book, enabled)
    current = [(r["title"], view.live[r["id"]].body, r["review_only"]) for r in actual["records"]]
    edition_count = len(view.history)
    submitted = {change.note.id for batch in store.read().commits for change in batch.changes if change.note}
    check(view.head == data["overview"]["head"] and len(submitted) == data["overview"]["editions"]
          and all(row.note.id in submitted for row in view.history), "backup_invalid")
    return dict(owner=identity, profile=profile, name=suggested(profile["prompt"]), mode=actual["mode"],
                paused=paused, enabled=enabled, active=len(current), versions=edition_count,
                revisions=sum(len(chain) for chain in book.history.values()), pending=len(actual["pending"]),
                people=people, relations=relations, checked=checked, sampled=sampled, records=current,
                rejected=counts["rejected"], approvals=counts["approvals"], signals=signals)


def reset_access(store, info: dict, owner_for) -> None:
    """功能名：仅对已确认的副本重设权限。适用条件：持有人已核对人格、恢复时间和全新位置。
    子功能：保留归属、撤权和待批，停用旧会话，生成本机重试票据，人类批准起步。不适用条件：不连接助手或改变暂停。
    """
    with catalog(store, write=True) as db:
        entries = package.tables(db, exporting=False)
        # 仅有备份时仍有效、且归属未变的申请可由持有人核准。人工撤权的申请仍只能拒绝。
        db.execute("INSERT INTO decisions(action,ref,at) SELECT 'restore_review',r.stamp,? FROM requests r "
                   "JOIN conversations c ON c.id=r.sid AND c.job=r.job WHERE r.state='pending'", (moment(),))
        db.execute("INSERT INTO decisions(action,ref,at) SELECT 'restore_disconnect',id,? "
                   "FROM conversations WHERE length(id)=64", (moment(),))
        db.execute("UPDATE conversations SET id='revoked.'||id WHERE length(id)=64")
        check(not db.execute("SELECT 1 FROM conversations WHERE id NOT GLOB 'revoked.*' LIMIT 1").fetchone(),
              "backup_invalid")
        if "desk_saves" in entries:
            for seq, in db.execute("SELECT seq FROM desk_saves").fetchall():
                db.execute("UPDATE desk_saves SET ticket=? WHERE seq=?", (token_hex(16), seq))
    owner = owner_for(store)
    state = owner.dashboard()
    if info["paused"]:
        # 仅在独立快照内去除旧授权，不恢复使用、不替持有人改变暂停状态。
        with catalog(store, write=True) as db:
            check(backup_access.settings(db)[0], "backup_invalid")
            db.execute("UPDATE persona SET mode='ask',revision=revision+1")
            db.execute("INSERT INTO decisions(action,ref,at) VALUES('switch','ask',?)", (moment(),))
    else:
        owner.switch("ask", state["revision"])
    state = owner.dashboard()
    check(state["mode"] == "ask" and not state["conversations"] and len(state["pending"]) == info["pending"]
          and len(state["records"]) == info["active"] and owner.settings()[:2] == (info["paused"], info["enabled"])
          and active_profile(store) == info["profile"], "backup_invalid")


class Preview:
    """一次性隔离核验。仅在原生窗口内持有，退出该窗口即移除未启用的副本。"""

    def __init__(self, path: Path, recovery: Path | None, directory=None, store=None, *, owner_for, local=False):
        """功能名：预留隔离位置。适用条件：已选文件但尚未得到本机明文核验同意。
        子功能：只创建空目录并标明未启用，不先解密。不适用条件：不创建任何正常工作库。
        """
        self.owner_for = owner_for
        self.access = backup_access.require(store)
        self.local = local
        if local:
            directories(path)
            backup_access.known(places.read_owner(path), store)
            check(recovery is None and path.is_absolute(), "backup_location")
        self.path, self.recovery = path, recovery
        self.directory, self.store = directory, store
        self.chosen = self.selection()
        self.tmp = staging.Staging("review")
        self.area = self.tmp.path
        self.holder = self.area / "verified"
        self.ready = False
        self.sync_warning = False
        self.info = {}
        self.used = False

    def selection(self):
        """功能名：绑定用户选中的文件。适用条件：点选后至确认解开之前。
        子功能：不解密也不阻塞界面读取正文，开始核验后再取得完整摘要。不适用条件：不代替完整性核对。
        """
        if self.local:
            return source(self.path / "journal.json", full=False)
        return (source(self.path, full=False),
                source(self.recovery, seal.MAX_KEY, full=False) if self.recovery else None)

    def inputs(self):
        """功能名：绑定文件选择与工作范围。适用条件：同一窗口的确认流程。
        子功能：记下所选原件和本机已开实例。不适用条件：不将解密材料保存到票据文件。
        """
        if self.local:
            return (source(self.path / "journal.json"), renewal_data.stamp(self.path),
                    places.context(self.directory, self.store))
        return (source(self.path), source(self.recovery, seal.MAX_KEY) if self.recovery else None,
                places.context(self.directory, self.store))

    def review(self):
        """功能名：完成外部文件试恢复。适用条件：持有人明确同意在此私有位置生成临时明文。
        子功能：完整解密、重开核查、判断是否可启用、绑定一次预览。不适用条件：不在原位置恢复或静默启用。
        """
        check(not self.used and not self.ready, "stale_snapshot")
        backup_access.require(self.store, self.access)
        self.tmp.verify()
        check(self.selection() == self.chosen, "history_changed")
        checkpoint("read")
        self.origin = self.inputs()
        staging.capacity(self.area, 2 * self.origin[0][3] + 1024**2)
        kind = "portable" if self.recovery else "account"
        self.holder.mkdir(mode=0o700)
        self.slot = token_hex(16)
        self.copy = self.holder / self.slot
        try:
            if self.local:
                files = [*package.upgrade._files(self.path), *renewal_data._extras(self.path)]
                size = sum(entry.stat().st_size for entry in files)
                check(len(files) <= package.MAX_FILES and size < seal.MAX_ARCHIVE, "backup_size")
                staging.capacity(self.area, 3 * size + 1024**2)
                check(renewal_data.copy(self.path, self.copy) == self.origin[1], "history_changed")
                package.scrub(self.copy, owner_for=self.owner_for)
                manifest = package.inventory(self.copy, kind)
                package.inspect(manifest, kind)
            else:
                with TemporaryFile(dir=self.area) as plain:
                    seal.unseal(self.path, plain, self.recovery)
                    manifest = package.unpack(plain, kind, self.copy)
            self.tmp.verify()
            backup_access.require(self.store, self.access)
            self.known_access = backup_access.known(safe_id(manifest["overview"]["owner"]), self.store)
            self.files = sorted(manifest["files"])
            self.info = examine(self.copy, manifest, self.owner_for)
            self.info["migration"] = manifest.get("migration", False)
            owner = self.info["owner"]
            self.when = manifest["at"]
            self.target, self.slot = places.plan(owner, self.slot)
            self.destination = self.target / self.slot
            self.shared = self.origin[2][1] is None or places.existing(owner, self.directory, self.store)
            from . import persona_difference
            if self.local:
                from . import persona_registry
                persona_registry.observe(owner, self.path)
            self.comparison = persona_difference.comparison(self) if self.shared else None
            self.stamp = renewal_data.stamp(self.copy)
            check(self.origin == self.inputs(), "history_changed")
        except (KeyError, IndexError, TypeError, RecursionError, sqlite3.Error, OverflowError, UnicodeError):
            raise Rejected("backup_invalid") from None
        self.intact()
        backup_access.require(self.store, self.access)
        backup_access.known(owner, self.store, self.known_access)
        self.until = monotonic() + 600
        self.binding = self.bound()
        self.tmp.checkpoint()
        from .backup_delivery import tried
        if not self.local:
            tried(owner, self.origin[0], self.when)
        checkpoint("confirm")
        self.ready = True
        return self

    def bound(self):
        """功能名：绑定持有人所见内容。适用条件：解密后到确认前。
        子功能：固定人格、时间、预览字段和两处位置。不适用条件：不通过名称断定同一个人。
        """
        return digest([self.info, self.when, self.shared, self.comparison, self.local, self.access, self.known_access, str(self.destination), str(self.copy), self.stamp,
                       str(self.target), str(self.area), str(self.holder), self.slot, self.files])

    def intact(self):
        """功能名：核对本次登记的全部文件。适用条件：完成试恢复和准备启用。
        子功能：排除额外文件、改变的目录、链接、意外临时项及附加导航。不适用条件：不更改隔离副本。
        """
        self.tmp.verify()
        check(self.holder == self.tmp.path / "verified" and self.copy == self.holder / self.slot
              and self.destination == self.target / self.slot, "backup_location")
        check_directory(self.holder)
        check(list(self.holder.iterdir()) == [self.copy], "backup_invalid")
        check_directory(self.copy)
        expected = set(self.files) | {"journal.lock"}
        folders = {p.as_posix() for f in expected for p in Path(f).parents if p.parts}
        for path, directory, _ in staging.entries(self.copy, lambda p, d: len(p.relative_to(self.copy).parts) <= 4):
            relative = path.relative_to(self.copy).as_posix()
            remaining = folders if directory else expected
            check(relative in remaining, "backup_invalid")
            remaining.remove(relative)
        check(not expected and not folders, "backup_invalid")

    def activate(self):
        """功能名：在独立位置启用。适用条件：持有人已核对人格全文与权限并点选确认。
        子功能：只消费一次预览，重验源、工作库和目标，先去除旧授权再整体登记。不适用条件：不替换同人格，不合并或自动接入。
        """
        check(self.ready and not self.used, "stale_snapshot")
        self.used = True
        backup_access.require(self.store, self.access)
        check(not self.shared, "backup_duplicate")
        check(monotonic() <= self.until and self.binding == self.bound(), "stale_snapshot")
        self.intact()
        check((self.target, self.slot) == places.plan(self.info["owner"], self.slot), "backup_location")
        parent = self.target.parent
        directories(parent, create=True)
        with ExclusiveFileLock(parent.parent / "activate.lock"):
            check_directory(self.holder)
            ident = self.info["owner"]
            check(not places.existing(ident, self.directory, self.store), "backup_duplicate")
            check(not os.path.lexists(self.target) and self.target == parent / ident, "backup_exists")
            check(self.origin == self.inputs() and self.stamp == renewal_data.stamp(self.copy), "history_changed")
            store = open_clean(self.copy)
            check(store.scope.owner == ident, "backup_invalid")
            reset_access(store, self.info, self.owner_for)
            self.tmp.checkpoint()
            self.intact()
            final = renewal_data.stamp(self.copy)
            transition._write(self.holder / "entry.json", dict(owner=ident, slot=self.slot,
                              name=self.info["name"], at=moment()))
            check(self.origin == self.inputs() and monotonic() <= self.until, "history_changed")
            self.tmp.verify()
            check(not places.existing(ident, self.directory, self.store), "backup_duplicate")
            check(final == renewal_data.stamp(self.copy), "history_changed")
            check(not os.path.lexists(self.target), "backup_exists")
            self.tmp.checkpoint()
            backup_access.require(self.store, self.access)
            checkpoint("activate")
            places.register(self.holder, self.target)
            from . import persona_registry
            persona_registry.bind(open_clean(self.destination))
            try:
                fsync_dir(parent)
            except OSError:
                # 移动已经完成，只能保留现状并提示复核，不能伪报未启用或自动重做。
                self.sync_warning = True
        return self.destination

    def close(self):
        """功能名：移除本次未启用的临时资料。适用条件：取消、失败或已完成登记。
        子功能：只使用自己预留的暂存目录。不适用条件：不删除已登记的工作库和外部文件。
        """
        self.used = True
        self.info.clear()
        self.tmp.close()
