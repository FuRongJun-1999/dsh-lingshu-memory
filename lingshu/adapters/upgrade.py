"""离线副本盘点与隔离预演。没有切换在用目录、合并主体或代签的入口。"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from hashlib import file_digest
from shutil import copyfileobj
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from ..kernel import Rejected
from ..kernel.ledger import Ledger, digest, loads
from ..kernel.model import check
from . import originals, proposal_box, record_documents, record_store
from .durability import check_directory, check_local_file
from .instance_data import open_clean
from .journal import LOCAL_SCOPE, MAX_BYTES, local_store


def _require_offline(path):
    """功能名：排除活动事务。适用条件：已停写后提供的本机副本。
    子功能：核对文件、事务和日志伴随文件。不适用条件：检测将来的写入或替用户关闭进程。
    """
    check_local_file(path)
    check(path.is_file(), "missing_store")
    for suffix in ("-wal", "-shm", "-journal"):
        extra = path.with_name(path.name + suffix)
        check_local_file(extra)
        check(not extra.exists(), "stop_writers")


def _managed(root):
    """功能名：只读统计旧权限资料的约束。适用条件：明确提供整户离线副本。
    子功能：查总量、版本、归属、共库存放和旧来源重复，不对外返回身份或内容。
    不适用条件：不解释为可读授权，不能把多主体账本直接变成人格的共同记忆。
    """
    path = record_store.path_for(root)
    _require_offline(path)
    stamp = (path.stat().st_size, path.stat().st_mtime_ns)
    people, kinds, old = set(), set(), set()
    unknown = duplicates = records = 0
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            check(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "integrity")
            version, = db.execute("SELECT format FROM vault LIMIT 2").fetchall()
            check(version[0] in (record_store.FORMAT, record_store.GUARDED), "format")
            for row in db.execute("SELECT id,scope,identity,run FROM records"):
                info = record_store.identity_of(row)
                records += 1
                kinds.add(info["scope"].partition(":")[0])
                if info.get("subject"):
                    people.add(info["subject"])
                else:
                    unknown += 1
                if info.get("origin") == "legacy":
                    key = (info["source"], info["old_id"])
                    duplicates += int(key in old)
                    old.add(key)
            actors = set()
            revisions = 0
            for row in db.execute("SELECT entry FROM revisions"):
                actors.add(record_documents.decode_entry(row[0])["actor"])
                revisions += 1
            unfinished = db.execute("SELECT count(*) FROM imports WHERE state NOT IN ('visible','cancelled')").fetchone()[0]
            shared = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_root'").fetchone()
            state, count = None, 0
            if shared:
                row, = db.execute("SELECT state,marker FROM personal_root LIMIT 2").fetchall()
                state = row[0]
                marker = loads(row[1])
                check(type(marker) is dict and type(marker.get("batches")) is list, "integrity")
                count = len(marker["batches"])
    except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        raise Rejected("integrity") from exc
    _require_offline(path)
    check(stamp == (path.stat().st_size, path.stat().st_mtime_ns), "history_changed")
    return dict(kind="shared" if shared else "managed", records=records, versions=revisions,
                subjects=len(people), actors=len(actors), scopes=sorted(kinds), unknown=unknown,
                duplicates=duplicates, unresolved_imports=unfinished, personal_batches=count,
                personal_state=state, eligible=False, reason="restrictions_require_review")


def _pending(root):
    """功能名：核对旧待审箱。适用条件：显式选择的副本目录。
    子功能：复算每个提案标识并只计数。不适用条件：不批准、不导入、不从路径推断原主体。
    """
    count = 0
    for path in root.glob("pending-*.json"):
        check_local_file(path)
        check(path.stat().st_size <= 262144, "inbox")
        items = loads(path.read_bytes())
        check(type(items) is dict and len(items) <= proposal_box.CAPACITY, "inbox")
        for key, proposal in items.items():
            proposal_box.validate(proposal)
            check(digest([path.stem[8:], proposal]) == key, "inbox")
        count += len(items)
    return count


def _files(root):
    """功能名：只选旧账本文件。适用条件：已停写的离线备份。
    子功能：排除密钥、设置、锁和待审箱，原件只接受真实 Markdown 文件。不适用条件：不能复制任意目录。
    """
    marker = root / "journal.json"
    check_local_file(marker)
    if (root / record_store.FILE).exists():
        check(not marker.exists() and not (root / "journal.sqlite3").exists(), "mixed")
        database = record_store.path_for(root)
    else:
        check(marker.is_file() and marker.stat().st_size <= MAX_BYTES, "missing_journal")
        yield marker
        database = root / "journal.sqlite3"
    if database.exists():
        _require_offline(database)
        originals._private(database.lstat(), False)
        yield database
    folders = [root / "originals"] if (root / "originals").exists() else []
    while folders:
        current = folders.pop()
        check_directory(current)
        originals._private(current.lstat(), True)
        for path in current.iterdir():
            if path.is_dir():
                folders.append(path)
            else:
                check_local_file(path)
                originals._private(path.lstat(), False)
                check(path.suffix == ".md" and len(path.stem) == 64, "originals")
                yield path


def _fingerprint(root):
    """功能名：逐件指纹。适用条件：停写副本的可复制集合。
    子功能：固定相对路径和内容摘要。不适用条件：不提供脱离可信源的真实性证明。
    """
    rows = []
    for path in _files(root):
        with path.open("rb") as stream:
            rows.append((path.relative_to(root).as_posix(), file_digest(stream, "sha256").hexdigest()))
    return digest(sorted(rows))


def _copy(root, destination):
    """功能名：建立隔离验证副本。适用条件：源是显式指定的旧账本备份。
    子功能：只允许新目录，逐项核对前后摘要。不适用条件：不覆盖原件或接管活动目录。
    """
    check(destination.is_absolute() and not destination.exists()
          and not destination.resolve().is_relative_to(root.resolve()), "selection")
    stamp = _fingerprint(root)
    destination.mkdir(mode=0o700, parents=True)
    for path in _files(root):
        relative = path.relative_to(root)
        output = destination / relative
        parent = destination
        for component in relative.parts[:-1]:
            parent = parent / component
            parent.mkdir(exist_ok=True, mode=0o700)
            originals._private(parent.lstat(), True)
        with path.open("rb") as source, output.open("xb") as stream:
            copyfileobj(source, stream, 1024 * 1024)
        output.chmod(0o600)
    check(stamp == _fingerprint(destination) == _fingerprint(root), "history_changed")
    return stamp


def _replay(before, scope, codec=None):
    """功能名：逐批移交旧个人资料。适用条件：已按审阅过的范围筛过资料。
    子功能：保留时间和版本链，含注记时反向逐版复核。不适用条件：改写旧原件、带入私有控制资料。
    """
    bound = any(c.note and c.note.role == "control" for b in before.commits for c in b.changes)
    check(not bound or codec is not None, "review_required")
    result = Ledger(scope)
    for rev, batch in enumerate(before.commits, 1):
        changes = batch.changes
        if bound:
            changes = tuple(codec.rebind(before.scope, scope, c, batch.known, rev) for c in changes)
            check(tuple(codec.rebind(scope, before.scope, c, batch.known, rev)
                        for c in changes) == batch.changes, "integrity")
        result, _ = result.append(changes, expected=result.head, token=batch.token, known=batch.known)
    if bound:
        codec.audit(result)
    return result


def inventory(root: Path, *, codec=None) -> dict:
    """功能名：盘点单份旧资料副本。适用条件：本机所有者已停止写入并提供独立离线副本。
    子功能：只抽取计数、限制和对账摘要，未知归属、重复、旧提案一律停止自动路径。
    不适用条件：不读用户默认目录、不按标题合并、不扩大受管范围。
    """
    check(root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "selection")
    check_directory(root)
    pending = _pending(root)
    if (root / "managed.sqlite3").exists():
        check(not (root / "journal.json").exists(), "mixed")
        return dict(_managed(root), pending=pending)
    path = root / "journal.json"
    check_local_file(path)
    check(path.is_file() and path.stat().st_size <= MAX_BYTES, "missing_journal")
    marker = loads(path.read_bytes())
    check(type(marker) is dict and type(marker.get("scope")) is dict, "integrity")
    if marker["scope"] != dict(project=LOCAL_SCOPE.project, owner=LOCAL_SCOPE.owner):
        return dict(kind="unassigned", eligible=False, reason="unknown_owner", pending=pending)
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "audit"
        fingerprint = _copy(root, copy)
        log = local_store(copy).read()
    changes = [c for commit in log.commits for c in commit.changes]
    notes = [c.note for c in changes if c.note]
    controls = [n for n in notes if codec and codec.permitted(n)]
    counts = Counter((n.part, n.kind, n.event, n.title, n.body) for n in notes
                     if not (codec and codec.permitted(n)))
    duplicates = sum(n-1 for n in counts.values())
    protected = sum(n.role != "normal" or n.id.startswith("ai.") for n in notes) - len(controls)
    if controls and not protected:
        codec.audit(log)
    return dict(kind="personal", pending=pending, commits=len(log.commits), versions=len(notes),
                withdrawn=sum(c.op == "withdraw" for c in changes), duplicates=duplicates,
                protected=protected, fingerprint=fingerprint, head=log.head,
                eligible=not (pending or duplicates or protected),
                **(dict(annotations=len(controls)) if controls else {}))


def rehearse(root: Path, destination: Path, *, reviewed: dict, codec=None) -> dict:
    """功能名：对已确认同一人格的旧单人离线副本作隔离预演。适用条件：无未决、重复或受限内容。
    子功能：保留原字节备份，按原顺序回放单人共同记录，比对原件、撤回、引用、时间和版本。
    不适用条件：不自动切换日常入口，不能把受管资料、旧凭据或待审内容带入新实例。
    """
    report = inventory(root, codec=codec)
    check(reviewed == report, "history_changed")
    check(report.get("eligible") and report["kind"] == "personal", "review_required")
    check(destination.is_absolute() and not destination.exists()
          and not destination.resolve().is_relative_to(root.resolve()), "selection")
    backup = destination / "original"
    check(_copy(root, backup) == report["fingerprint"], "history_changed")
    before = local_store(backup).read()
    check(before.head == report["head"], "history_changed")
    target = open_clean(destination / "rehearsal", create=True)
    log = _replay(before, target.scope, codec)
    with target.lock:
        target._save(log)
    after = open_clean(destination / "rehearsal").read()
    check(after.dump() == log.dump() and before.scope != after.scope, "integrity")
    check(_replay(after, before.scope, codec).dump() == before.dump(), "integrity")
    check(inventory(root, codec=codec) == report and _fingerprint(backup) == report["fingerprint"], "history_changed")
    return dict(source=before.head, result=after.head, commits=len(after.commits),
                persona=target.scope.owner, switched=False)
