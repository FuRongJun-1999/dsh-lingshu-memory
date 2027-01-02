"""只从持有人选择的停写副本升级。按原主体分开，受限历史不进入可公开检索的账本。"""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from ..kernel import Scope
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check
from . import originals, record_documents, record_store, shared_journal
from .durability import ExclusiveFileLock, atomic_write_text, check_directory, check_local_file
from .instance_data import catalog, open_clean
from .issued_access import LOCK, load_policy
from .journal import LOCAL_SCOPE, local_store
from .upgrade import _copy, _fingerprint, _replay, _require_offline, inventory


def _restricted(root, account):
    """功能名：核对受限版本链。适用条件：持有人提供完整停写副本，已核对账户。
    子功能：逐版从原件校验索引、正文、前序和末端；共库另验原个人账本。
    不适用条件：不能将归档资格当成正文读权或把退回中的共库作为来源。
    """
    path = record_store.path_for(root)
    _require_offline(path)
    rows, heads, personal = {}, {}, None
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True,
                                 factory=record_store.Connection)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.reads = originals.ReadTree(root)
        record_store._bind(db, account)
        check(db.markdown and not db.execute("PRAGMA foreign_key_check").fetchone(), "integrity")
        expected = dict(db.execute("SELECT id, latest FROM records"))
        for row in db.execute("SELECT r.id,r.scope,r.identity,r.original,r.run,e.entry,e.version,e.folded "
                              "FROM records r JOIN revisions e ON e.id=r.id ORDER BY e.seq"):
            ident, event = record_store.checked(db, row)
            rid, subject = ident["id"], ident.get("subject")
            check(subject and ident["account"] == account, "unknown_owner")
            check(event["previous"] == heads.get(rid), "history_changed")
            heads[rid] = row["version"]
            if ident["origin"] == "legacy":
                record_documents.source(db, ident, row["original"])
            rows.setdefault(subject, []).append((rid, row["version"], canonical(ident), canonical(event)))
        check(heads == expected, "integrity")
        if shared_journal._installed(db):
            state, marker, _ = shared_journal._root(db)
            shared_journal._require_active(state)
            scope = Scope(**loads(marker)["scope"])
            check(scope.project == LOCAL_SCOPE.project, "scope")
            personal = shared_journal._restore(db, scope)[1]
            rows.setdefault(scope.owner, [])
        db.reads.finish()
    _require_offline(path)
    return rows, personal


def plan(root: Path, *, codec=None):
    """功能名：列出可选归属。适用条件：持有人在本机逐份选择的离线资料。
    子功能：冻结文件摘要、原权限版、各主体版本数。遇未决、重复和不明归属暂停。
    不适用条件：不扫描默认路径，不按工作名推定读者。
    """
    report = inventory(root, codec=codec)
    check(not report["pending"] and report["kind"] != "unassigned", "review_required")
    if report["kind"] == "personal":
        check(report["eligible"], "review_required")
        return dict(report, owners={LOCAL_SCOPE.owner: report["versions"]})
    check(not (report["duplicates"] or report["unknown"] or report["unresolved_imports"]), "review_required")
    stamp = _fingerprint(root)
    policy = load_policy(root, require_issued=True)
    rows, personal = _restricted(root, policy.account)
    check(rows and sum(map(len, rows.values())) == report["versions"], "integrity")
    check(stamp == _fingerprint(root) and inventory(root, codec=codec) == report
          and load_policy(root, require_issued=True).stamp == policy.stamp, "history_changed")
    return dict(report, fingerprint=stamp, account=policy.account, policy=policy.stamp,
                owners={name: len(items) for name, items in rows.items()},
                personal_owner=personal.scope.owner if personal else None)


def _write(path, value):
    """功能名：保存升级回执。适用条件：持有本次升级目录的锁。
    子功能：同目录持久替换并附内容摘要。不适用条件：不提供签名。
    """
    atomic_write_text(path, canonical(dict(value=value, hash=digest(value))), durable=True)


def _read(path):
    """功能名：复查升级回执。适用条件：本机专用升级目录。
    子功能：拒绝链接、畸形与摘要变化。不适用条件：不授权访问外部目录。
    """
    check_local_file(path)
    envelope = loads(path.read_bytes())
    check(isinstance(envelope, dict) and isinstance(envelope.get("value"), dict)
          and envelope.get("hash") == digest(envelope["value"]), "integrity")
    return envelope["value"]


def _restore(root, target, report, owner, origin, codec):
    """功能名：按所选主体迁入新实例。适用条件：已独立核对的备份。
    子功能：个人资料逐笔回放，受限版本仅写入同库隔离表，保留原受众与状态。
    不适用条件：不继承旧密钥、签发记录、写权限或自动使用资格。
    """
    if report["kind"] == "personal":
        source = local_store(root).read()
        result = _replay(source, target.scope, codec)
        with target.lock:
            target._save(result)
        check(open_clean(target.path.parent).read().dump() == result.dump(), "integrity")
        return result.head
    rows, personal = _restricted(root, report["account"])
    versions = rows[owner]
    check(len(versions) == report["owners"][owner], "integrity")
    history = personal.dump() if personal and owner == personal.scope.owner else None
    with catalog(target, write=True) as db:
        db.execute("CREATE TABLE restricted_source (home TEXT, owner TEXT, policy TEXT, history TEXT)")
        db.execute("INSERT INTO restricted_source VALUES (?,?,?,?)", (origin, owner, report["policy"], history))
        db.execute("CREATE TABLE restricted_history (id TEXT, version TEXT PRIMARY KEY, identity TEXT, event TEXT)")
        db.executemany("INSERT INTO restricted_history VALUES (?,?,?,?)", versions)
    with catalog(target) as db:
        check(db.execute("SELECT * FROM restricted_history ORDER BY rowid").fetchall() == versions, "integrity")
        check(db.execute("SELECT history FROM restricted_source").fetchone()[0] == history, "integrity")
    return target.read().head


def protected_current(store, reader, rid):
    """功能名：复核一条受限原件。适用条件：持有人使用同一旧入口已授权的读者核验迁入结果。
    子功能：实时重查原账户、会话、受众、撤回、末版与原件，再与隔离表逐字对照。
    不适用条件：没有原授权时拒绝，不能由普通 MCP 或工作台绕过原受众读取。
    """
    with catalog(store) as db:
        check(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='restricted_source'").fetchone(),
              "unavailable")
        origin, owner, stamp = db.execute("SELECT home,owner,policy FROM restricted_source").fetchone()
        check(owner == reader.actor.subject and origin == _origin(reader.home), "unavailable")
        with record_store.transaction(reader.home, reader.actor) as (old, policy):
            check(stamp == policy.stamp, "stale_access")
            ident, event, version = record_store.current(old, reader.actor, policy, rid)
            row = db.execute("SELECT identity,event FROM restricted_history WHERE id=? AND version=?",
                             (rid, version)).fetchone()
            check(row == (canonical(ident), canonical(event)), "unavailable")
            return ident, event, version


def _origin(root):
    """功能名：绑定指定来源。适用条件：已由持有人选定的本机目录。
    子功能：存储规范路径摘要，不从回执自动打开外部路径。不适用条件：不代替内容核对。
    """
    return digest(os.path.normcase(str(root.resolve(strict=True))))


def _publish(temp, dest):
    """功能名：一次公布完整目录。适用条件：同一升级目录内已验证的暂存资料。
    子功能：限定本层新路径，目标存在时停止。不适用条件：不覆盖、不挪动原库。
    """
    check_directory(dest.parent)
    check(temp.resolve().parent.parent == dest.parent.resolve() and temp.name == "stage"
          and not os.path.lexists(dest) and dest.resolve().parent == dest.parent.resolve(), "selection")
    os.rename(temp, dest)


def _locked(root, report):
    """功能名：串行核对旧写入者。适用条件：显式停写副本。
    子功能：沿用源账本实际锁。不适用条件：不能使未遵守协议的程序停写。
    """
    check_directory(root)
    return ExclusiveFileLock(root / ("journal.lock" if report["kind"] == "personal" else LOCK))


def prepare(root: Path, dest: Path, *, reviewed: dict, owner: str, remember: bool = False, codec=None):
    """功能名：建立独立备份。适用条件：已明确选中一位旧主体和新的升级目录。
    子功能：核对停写状态，逐件备份，个人快捷流程另存所选位置以便接续。不适用条件：不写入源账本或切换任何配置。
    """
    check(root.is_absolute() and dest.is_absolute() and not dest.anchor.startswith(("//", "\\\\"))
          and not dest.resolve().is_relative_to(root.resolve()) and not os.path.lexists(dest), "selection")
    check_directory(dest.parent)
    with _locked(root, reviewed):
        check(reviewed == plan(root, codec=codec), "history_changed")
        check(owner in reviewed["owners"], "unknown_owner")
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp)/"stage"
            stage.mkdir(mode=0o700)
            check(_copy(root, stage/"original") == reviewed["fingerprint"], "history_changed")
            receipt = dict(origin=_origin(root), owner=owner, reviewed=reviewed)
            _write(stage/"upgrade.json", receipt)
            if remember:
                check(reviewed["kind"] == "personal", "selection")
                _write(stage/"selected.json", {"path": str(root), "targets": {}})
            _publish(stage, dest)
    return receipt


def _verify(root, dest, receipt, codec):
    """功能名：切换前复核。适用条件：已锁定两侧。
    子功能：逐件检查源、副本、归属和原权限是否延续。不适用条件：不自动调和分叉。
    """
    check(_origin(root) == receipt["origin"] and plan(root, codec=codec) == receipt["reviewed"], "history_changed")
    check(_fingerprint(dest/"original") == receipt["reviewed"]["fingerprint"], "backup_changed")


def activate(root: Path, dest: Path, *, codec=None):
    """功能名：切换至已核对的新实例。适用条件：明确选择了原副本和升级目录。
    子功能：再验旧写入、恢复副本和隔离表，完整生成后才公布。不适用条件：不改已运行宿主的配置。
    """
    check_directory(dest)
    receipt = _read(dest/"upgrade.json")
    with ExclusiveFileLock(dest/"upgrade.lock"), _locked(root, receipt["reviewed"]):
        _verify(root, dest, receipt, codec)
        check(not os.path.lexists(dest/"instance"), "already_active")
        with TemporaryDirectory(dir=dest) as tmp:
            stage = Path(tmp)/"stage"
            target = open_clean(stage, create=True)
            head = _restore(dest/"original", target, receipt["reviewed"], receipt["owner"], receipt["origin"], codec)
            _write(stage/"activated.json", dict(plan=digest(receipt), base=head, owner=target.scope.owner))
            _verify(root, dest, receipt, codec)
            _publish(stage, dest/"instance")
    return dict(persona=target.scope.owner, head=head, path=dest/"instance")


def _downgrade(backup, target, report, log, codec):
    """功能名：恢复旧程序能表达的增量。适用条件：完整单人格快照已另存。
    子功能：旧账本精确还原，只回放无新权限含义的连续公共提交，核对提交内容和时间。
    不适用条件：不把 AI 工作、会话、受限原件或审批记录降级为公共内容。
    """
    check(_copy(backup, target) == report["fingerprint"], "backup_changed")
    if report["kind"] != "personal":
        _restricted(target, report["account"])
        return 0, len(log.commits)
    store = local_store(target)
    before = store.read()
    base = len(before.commits)
    replay = _replay(before, log.scope, codec)
    check(log.includes(replay.head) and before.head == report["head"], "history_changed")
    previous = before
    for c in log.commits[base:]:
        if any(a.note and (a.note.role != "normal" or a.note.id.startswith("ai."))
               or a.target and a.target.startswith("ai.") for a in c.changes):
            break
        candidate, _ = previous.append(c.changes, expected=previous.head, token=c.token, known=c.known)
        if len(candidate.dump().encode("utf8")) > store._capacity:
            break
        previous = candidate
    if previous.head != before.head:
        with store.lock:
            store._save(previous)
    check(local_store(target).read().dump() == previous.dump(), "integrity")
    return len(previous.commits)-base, len(log.commits)-len(previous.commits)


def _return_items(log, result, pending, areas):
    """功能名：列出升级后各项的真实去向。适用条件：已在临时目录生成并复核两份候选副本。
    子功能：按实际可带回的连续批次标注每一笔，撤回沿用目标题名，待批按申请单列。
    不适用条件：不展示正文、旧受限归档或会话凭据，不把保存申请当作批准。
    """
    titles = {}
    first = len(log.commits) - result["replayed"] - result["preserved"]
    rows = []
    for index, commit in enumerate(log.commits):
        batch = index - first + 1
        destination = "replayed" if batch <= result["replayed"] else "preserved"
        for change in commit.changes:
            note = change.note
            if note:
                title = note.title
                if note.role == "control" and note.kind == "person":
                    title = "人物卡 · " + loads(note.body)["name"]
                titles[note.id] = title
            else:
                title = titles.get(change.target, "已有记录")
            if batch > 0:
                rows.append(dict(batch=batch, action=change.op, title=title,
                                 area=areas.get(commit.token, "local"), destination=destination))
    for rid, action, area, raw, stamp in pending:
        data = loads(raw)
        check(isinstance(data, dict) and digest([rid, data]) == stamp, "integrity")
        if data.get("part") == "person":
            title = "人物卡 · " + data["name"]
        else:
            title = data.get("title") or titles.get(data.get("target"), "已有记录")
        rows.append(dict(batch=None, action=action, title=title, area=area, destination="pending"))
    return rows


def rollback_preview(root: Path, dest: Path, *, codec=None) -> dict:
    """功能名：在临时副本上预演回退。适用条件：已停写并选定升级位置。
    子功能：与正式回退共用来源、账本和旧格式校验，返回标题、去向和本轮确认标记。
    不适用条件：不冻结资料、不公布副本、不持久化预览内容。
    """
    return _return_copy(root, dest, preview=True, expected=None, codec=codec)


def rollback(root: Path, dest: Path, *, expected: str | None = None, codec=None):
    """功能名：携增量回退。适用条件：持有人已确认本次升级并停止外部写入。
    子功能：桌面传入预览标记，确认前后账本或待批有变就停止，保留原有回退调用。
    不适用条件：不能凭预览跳过实际校验，不切换助手配置。
    """
    return _return_copy(root, dest, preview=False, expected=expected, codec=codec)


def _return_copy(root: Path, dest: Path, *, preview: bool, expected: str | None, codec):
    """功能名：验证并生成两份回退副本。适用条件：预览或明确提交同一回退。
    子功能：双侧核对，先在临时目录实际回放。仅确认时冻结新入口后原子公布，中断可续做。
    不适用条件：不覆盖原目录、分发配置或将受限增量交给不识别其范围的老程序。
    """
    check_directory(dest)
    receipt = _read(dest/"upgrade.json")
    active, restored = dest/"instance", dest/"return"
    check_directory(active)
    check(not os.path.lexists(restored), "already_returned")
    with (ExclusiveFileLock(dest/"upgrade.lock"), _locked(root, receipt["reviewed"]),
          ExclusiveFileLock(active/"journal.lock")):
        _verify(root, dest, receipt, codec)
        if os.path.lexists(active/"v4-frozen.json"):
            check(_read(active/"v4-frozen.json").get("kind") != "upgrade-110", "return_newer_first")
        marker = _read(active/"activated.json")
        check(marker["plan"] == digest(receipt), "history_changed")
        with TemporaryDirectory(dir=dest) as tmp:
            stage = Path(tmp)/"stage"
            stage.mkdir(mode=0o700)
            snapshot = _copy(active, stage/"complete")
            # 独立副本只用于核算完整历史，保留 1.0.10 原格式和原指纹。
            store = open_clean(stage/"complete", allow_legacy=True)
            log = store.read()
            check(store.scope.owner == marker["owner"] and log.includes(marker["base"]), "history_changed")
            with catalog(store) as db:
                check(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "integrity")
                waiting = db.execute("SELECT id,action,area,draft,stamp,state FROM requests "
                                     "WHERE state IN ('pending','publishing') ORDER BY created,rowid").fetchall()
                # 已入账但来不及补回执的一笔，重开时会对账为已保存，不再作为待批重复展示。
                raw_count = len(waiting)
                if waiting:
                    committed = {c.token for c in log.commits}
                    waiting = [row[:5] for row in waiting if row[5] == "pending" or row[0] not in committed]
                if preview:
                    areas = dict(db.execute("SELECT id,area FROM requests WHERE state IN ('saved','publishing')"))
                if receipt["reviewed"]["kind"] != "personal":
                    groups, history = _restricted(dest/"original", receipt["reviewed"]["account"])
                    owner = receipt["owner"]
                    prior_history = history.dump() if history and history.scope.owner == owner else None
                    check(db.execute("SELECT * FROM restricted_history ORDER BY rowid").fetchall() == groups[owner],
                          "integrity")
                    check(db.execute("SELECT * FROM restricted_source").fetchall()
                          == [(receipt["origin"], owner, receipt["reviewed"]["policy"], prior_history)], "integrity")
            replayed, kept = _downgrade(dest/"original", stage/"previous", receipt["reviewed"], log, codec)
            outcome = dict(snapshot=snapshot, head=log.head, replayed=replayed, preserved=kept, pending=len(waiting))
            _verify(root, dest, receipt, codec)
            check(snapshot == _fingerprint(active) == _fingerprint(stage/"complete"), "history_changed")
            stop = active/"v4-frozen.json"
            frozen = os.path.lexists(stop)
            if frozen:
                # 旧版中断回执曾把已写入、尚未补回执的请求也计为待处理。继续时沿用原回执。
                original = _read(stop)
                check(original == outcome or original == dict(outcome, pending=raw_count), "history_changed")
                outcome = original
            stamp = digest([receipt, marker, outcome, frozen])
            if preview:
                return dict(outcome, stamp=stamp, frozen=frozen, kind=receipt["reviewed"]["kind"],
                            items=_return_items(log, outcome, waiting, areas))
            check(expected is None or expected == stamp, "preview_changed")
            _write(stage/"result.json", outcome)
            if not frozen:
                _write(stop, outcome)
            _publish(stage, restored)
            from .instance_data import current_format
            from .persona_registry import handoff
            with catalog(open_clean(restored / "complete", allow_legacy=True)) as db:
                if current_format(db):
                    handoff(active, restored / "complete")
    return outcome
