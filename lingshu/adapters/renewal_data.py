"""核对单人格库的可恢复快照，原件、请求、身份与权限一起移交。"""

from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ..kernel.ledger import digest
from ..kernel.model import check
from . import upgrade
from .persona_read import routes
from .durability import check_directory, check_local_file
from .instance import catalog, current_format, mark_current, open_instance

SIDECARS = ("studio-navigation.json", "search-activity.json", "persona-original.json")


def _extras(root):
    """功能名：查找工作台附属记录。适用条件：正在核对一个本机单人格库。
    子功能：只读取导航、搜索活动和本库的继承原件。不适用条件：复制宿主配置、运行锁或外来文件。
    """
    for name in SIDECARS:
        path = root / name
        if os.path.lexists(path):
            check_local_file(path)
            check(path.stat().st_size <= 64 * 1024 * 1024, "integrity")
            yield path


def stamp(root):
    """功能名：核对整份工作区。适用条件：调用者持有写锁或副本为独占。
    子功能：合并账本、数据库、原件和附属记录的逐文件摘要。不适用条件：外部工作区的同步或转移。
    """
    check_directory(root)
    return digest(
        [
            upgrade._fingerprint(root),
            [(p.name, sha256(p.read_bytes()).hexdigest()) for p in _extras(root)],
        ]
    )


def copy(root, dest):
    """功能名：制作可独立打开的副本。适用条件：本机盘且目标尚不存在。
    子功能：逐文件复核并保留原件，不带入任何连接及切换回执。不适用条件：覆盖旧版工作区。
    """
    before = stamp(root)
    upgrade._copy(root, dest)
    for path in _extras(root):
        target = dest / path.name
        with target.open("xb") as stream:
            stream.write(path.read_bytes())
        target.chmod(0o600)
    check(stamp(root) == before == stamp(dest), "history_changed")
    return before


def describe(root, *, legacy):
    """功能名：核对版本与归属。适用条件：只在独立副本上开库。
    子功能：检查账本、资料目录、权限、旧身份、分区与待审计数。不适用条件：重配旧会话、推测用户意愿。
    """
    store = open_instance(root, allow_legacy=legacy)
    log = store.read()
    routes(store, log)
    with catalog(store) as db:
        check(current_format(db) is not legacy, "history_changed")
        check(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "integrity")
        mode, revision = db.execute("SELECT mode,revision FROM persona").fetchone()
        check(
            mode in ("ask", "full") and type(revision) is int and revision >= 0,
            "integrity",
        )
        for statement in (
            "SELECT 1 FROM requests r LEFT JOIN jobs j ON r.job=j.id WHERE j.id IS NULL OR r.area NOT IN ('session','work','common') LIMIT 1",
            "SELECT 1 FROM conversations c LEFT JOIN jobs j ON c.job=j.id WHERE j.id IS NULL LIMIT 1",
            "SELECT 1 FROM requests r WHERE NOT EXISTS (SELECT 1 FROM conversations c WHERE c.id=r.sid OR c.id='revoked.' || r.sid) LIMIT 1",
            "SELECT 1 FROM requests WHERE state NOT IN ('saved','pending','rejected','publishing','cancelled') LIMIT 1",
        ):
            check(not db.execute(statement).fetchone(), "integrity")
        jobs = db.execute("SELECT count(1) FROM jobs").fetchone()[0]
        conversations = db.execute("SELECT count(1) FROM conversations").fetchone()[0]
        pending = db.execute(
            "SELECT count(1) FROM requests WHERE state IN ('pending','publishing')"
        ).fetchone()[0]
        areas = dict(
            db.execute(
                "SELECT area,count(1) FROM requests WHERE state='saved' GROUP BY area"
            )
        )
        fields = {}
        for name in ("persona", "jobs", "conversations", "requests", "decisions"):
            rows = db.execute(f"SELECT * FROM {name} ORDER BY rowid")
            fields[name] = digest([digest(list(row)) for row in rows])
    return dict(
        owner=store.scope.owner,
        head=log.head,
        batches=len(log.commits),
        editions=sum(c.note is not None for b in log.commits for c in b.changes),
        jobs=jobs,
        conversations=conversations,
        mode=mode,
        revision=revision,
        pending=pending,
        areas=areas,
        binding=digest(fields),
    )


def snapshot(root, *, legacy):
    """功能名：预览旧库或完整副本。适用条件：已停写并持锁。
    子功能：在临时目录完整重开，原地址继续保持原样。不适用条件：把预览作为后续提交授权。
    """
    with TemporaryDirectory(prefix="lingshu-review-") as where:
        shadow = Path(where) / "copy"
        before = copy(root, shadow)
        info = describe(shadow, legacy=legacy)
        check(before == stamp(shadow) == stamp(root), "history_changed")
    return dict(info, stamp=before)


def prepare(source, dest, review, *, legacy):
    """功能名：核对后建立新版本。适用条件：转移的是已预览过的同一份资料。
    子功能：只有副本可增加格式标识，逐项比对身份、版次、请求和权限。不适用条件：清理或裁决既有待批。
    """
    check(copy(source, dest) == review["stamp"], "history_changed")
    if legacy:
        store = open_instance(dest, allow_legacy=True)
        with catalog(store, write=True) as db:
            check(not current_format(db), "history_changed")
            mark_current(db)
    result = describe(dest, legacy=False)
    check(dict(result, stamp=review["stamp"]) == review, "integrity")
    return stamp(dest)
