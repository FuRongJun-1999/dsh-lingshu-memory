"""持有人移交人格。箭头只表示资料来源，不做自动合并或双向同步。"""
from __future__ import annotations

from pathlib import Path
from contextlib import closing
from time import monotonic
from uuid import uuid4

from ..kernel.ledger import digest
from ..kernel.model import check, Rejected
from . import backup_places as places, persona_registry as registry, persona_backups, renewal_data, transition
from . import persona_share, persona_materials, backup_access
from .backup_jobs import checkpoint
from .durability import ExclusiveFileLock, fsync_dir
from .instance import open_instance
from .instance_data import open_clean
from .persona_catalog import active_profile, connections, moment, safe_id
from .persona_status import directories


def detached(root):
    """功能名：确认原工作库已断开。适用条件：取代主要工作库或完成正式迁移。
    子功能：检查两端登记与实际配置，遇到无法核对的入口保留原状。不适用条件：不远程删除其他机器上的连接。
    """
    check(not connections(root), "disconnect_first")


def difference(left, right):
    """功能名：对照两份经过核验的历史。适用条件：同一人格及同一工作范围。
    子功能：只计算连续共同前缀，独有批次和改动分别计数。不适用条件：共同姓名、近似正文不作共同历史。
    """
    check(left.scope == right.scope, "scope")
    shared = 0
    for a, b in zip(left.commits, right.commits):
        if a.digest != b.digest:
            break
        shared += 1
    ends = [log.commits[shared:] for log in (left, right)]
    if all(ends):
        kind = "fork" if shared else "unknown"
    else:
        kind = "current_newer" if ends[0] else "copy_newer" if ends[1] else "same"
    result = dict(kind=kind, shared=shared)
    if kind != "unknown":
        for name, tail in zip(("current", "incoming"), ends):
            result[name] = dict(count=len(tail), changes=sum(len(item.changes) for item in tail))
    return result


def current(preview, root):
    """功能名：复用已开工作库。适用条件：预览有同库持有者或另一个已登记的本机位置。
    子功能：按真实路径找回被核对的入口。不适用条件：不把登记不全的目录当作现行库。
    """
    if preview.store and preview.store.path.parent.samefile(root):
        return preview.store
    return open_instance(root)


def comparison(preview):
    """功能名：比较已登记主库与候选。适用条件：持有人选择的本机或外部来件。
    子功能：核对工作库指纹、分叉、版本数和审批差异。不适用条件：故障只允许查看，不推断任一方较新。
    """
    owner = preview.info["owner"]
    try:
        row = registry.load(owner)
        if not row or row["hold"] or registry.state(row["main"], owner) != "present":
            return None
        root = Path(row["main"]["path"])
        store = current(preview, root)
        before = renewal_data.stamp(root)
        stats = renewal_data.describe(root, legacy=False)
        with store.lock:
            check(before == renewal_data.stamp(root), "history_changed")
            report = difference(store.read(), open_clean(preview.copy).read())
            return dict(report, root=str(root), generation=row["generation"], stamp=renewal_data.stamp(root),
                        version=active_profile(store)["version"], pending=stats["pending"],
                        editions=stats["editions"], owner=owner)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, Rejected):
        return None


def recheck(preview):
    """功能名：复查持有人所见。适用条件：启用前、回退或继承前。
    子功能：输入、隔离副本、预览与有效期须全部一致。不适用条件：不可重放过期选择。
    """
    check(preview.ready and not preview.used and monotonic() <= preview.until
          and preview.binding == preview.bound(), "stale_snapshot")
    backup_access.require(preview.store, preview.access)
    backup_access.known(preview.info["owner"], preview.store, preview.known_access)
    preview.intact()
    check(preview.inputs() == preview.origin and renewal_data.stamp(preview.copy) == preview.stamp, "history_changed")


def rollback(preview, confirmed=False):
    """功能名：经人确认将这份历史作为主库。适用条件：已知同人格、已断开且两边均未变化。
    子功能：先留出并核验永久历史，再在中断保护下替换和撤销旧授权。不适用条件：不自动归并两支或恢复旧权限。
    """
    from .backup_restore import reset_access
    check(confirmed is True and preview.shared and preview.comparison, "confirmation")
    recheck(preview)
    reviewed = preview.comparison
    check(reviewed["kind"] != "unknown" and not preview.info["paused"], "history_unknown")
    root = Path(reviewed["root"])
    store = current(preview, root)
    ident = store.scope.owner
    check(ident == preview.info["owner"], "scope")
    vault = (preview.directory.folder if preview.directory and preview.store is store
             else root.with_name(root.name + ".personas") / safe_id(ident)) / "archives" / ident
    with store.lock:
        detached(root)
        check(registry.load(ident)["generation"] == reviewed["generation"]
              and renewal_data.stamp(root) == reviewed["stamp"], "history_changed")
        check(not preview.owner_for(store).settings()[0], "paused")
        preview.used = True
        candidate = open_clean(preview.copy)
        reset_access(candidate, preview.info, preview.owner_for)
        preview.tmp.checkpoint()
        check(candidate.scope == store.scope, "scope")
        preview.intact()
        stamp = renewal_data.stamp(preview.copy)
        check(preview.inputs() == preview.origin and monotonic() <= preview.until, "history_changed")
        detached(root)
        checkpoint("activate")
        proof = persona_backups.restore(store, vault, preview.holder, dict(stamp=stamp),
                                        source=preview.copy, before=reviewed["stamp"], register=registry.change)
        return dict(path=root, retained=proof["id"], archive=vault / proof["id"], kind=reviewed["kind"])


def migrate(store, path, recovery, created=None, *, batch=None, owner_for):
    """功能名：正式迁移。适用条件：人选择换机迁移并确认停止在当前设备写入。
    子功能：分开交付、独立试恢复、复核工作库无新增后才冻结。不适用条件：日常备份不调用，不推定远端已接收。
    """
    from . import backup_package, backup_restore
    check(recovery is not None, "backup_separate")
    root = store.path.parent
    with store.lock:
        detached(root)
        check(not owner_for(store).settings()[0], "paused")
    result = backup_package.export(store, path, recovery, created, batch=batch, migration=True)
    result["frozen"] = False
    try:
        with closing(backup_restore.Preview(path, recovery, store=store, owner_for=owner_for)) as view:
            view.review()
            check(view.info["owner"] == store.scope.owner and view.info["migration"], "backup_invalid")
            recheck(view)
            files = view.inputs()[:2]
        with store.lock:
            detached(root)
            check(not owner_for(store).settings()[0], "paused")
            check(result["snapshot"] == renewal_data.stamp(root) and view.inputs()[:2] == files, "history_changed")
            registry.change(store, hold=dict(at=moment(), batch=result["id"], stamp=result["snapshot"]))
            result["frozen"] = True
    except (Rejected, OSError, RuntimeError, ValueError) as error:
        result["freeze_error"] = str(error) if isinstance(error, Rejected) else "backup_invalid"
    return result


def cancel(owner, expected, *, confirmed=False):
    """功能名：取消已核验的移交。适用条件：人核对原库且确认另一端未启用或已停写。
    子功能：绑定批次与原库摘要，原位重新开放。不适用条件：不尝试查询离线新机或自动解冻。
    """
    check(confirmed is True and bool(expected), "confirmation")
    row = registry.load(owner)
    check(row and row["hold"] == expected, "stale_snapshot")
    root = Path(row["main"]["path"])
    store = open_clean(root)
    with store.lock:
        backup_access.require(store)
        check(store.scope.owner == owner and renewal_data.stamp(root) == expected["stamp"], "history_changed")
        registry.change(store, resume=expected)
    return root


def choices(preview):
    """功能名：列出可独立继承的资料。适用条件：已确认人格的隔离副本。
    子功能：只列已允许分享的普通日记和知识，默认不勾选。不适用条件：不携带私有、计划、承诺、任务及凭据。
    """
    if not preview.info["profile"]["confirmed"] or preview.info["paused"]:
        return []
    store = open_clean(preview.copy)
    with store.lock:
        source = preview.owner_for(store)
        records = {r["id"]: r for r in source.dashboard()["records"]}
        return [item for item in persona_share.candidates(source)
                if item["area"] == "common" and item["destination"] in ("diary", "library")
                and records.get(item["id"], {}).get("part") in ("library", "diary")
                and records[item["id"]].get("purpose") != "约定"
                and not records[item["id"]].get("review_only")
                and item["part"] not in ("plan", "derived")
                and not any(tag in item["share_label"] for tag in ("承诺", "任务", "约定"))]


def inheritance(preview, selected):
    """功能名：核对独立人格及明确选中的范围。适用条件：持有人已查看原件及来源。
    子功能：按顺序返回原文、来源和确认摘要。不适用条件：禁止按关联自动追加。
    """
    recheck(preview)
    check(type(selected) is list and len(selected) <= persona_share.LIMIT
          and all(type(key) is str for key in selected) and len(set(selected)) == len(selected), "selection")
    check(preview.info["profile"]["confirmed"] and not preview.info["paused"], "profile_unconfirmed")
    by_id = {entry["id"]: entry for entry in choices(preview)}
    check(all(key in by_id for key in selected), "selection")
    rows = [by_id[key] for key in selected]
    profile = preview.info["profile"]
    return dict(stamp=digest([preview.binding, profile, rows]), rows=rows, source=preview.info["owner"],
                name=preview.info["name"], prompt=profile["prompt"])


def inherit(preview, selected, stamp, *, confirmed=False):
    """功能名：创建独立人格工作库。适用条件：持有人核对了人格全文、原件、来源及独立范围。
    子功能：按换机的保留目录整体发布。新编号、默认人类批准、材料显式转述。不适用条件：不复用登录、工作身份或主动同步。
    """
    from .backup_scratch import Staging
    plan = inheritance(preview, selected)
    check(confirmed is True and plan["stamp"] == stamp, "stale_snapshot")
    preview.used = True
    with Staging("review", parent=preview.tmp) as stage:
        slot = uuid4().hex
        holder = stage.path / "verified"
        store = open_clean(holder / slot, create=True)
        owner = preview.owner_for(store)
        data = dict(source="import", prompt=plan["prompt"], expected=active_profile(store)["version"])
        offered = owner.local("profile_preview", data)
        owner.local("profile_confirm", dict(data, stamp=offered["stamp"], confirmed=True))
        label = "继承自人格" + plan["source"][-8:]
        with store.lock:
            rows = [(r["destination"], r["title"], r["content"]) for r in plan["rows"]]
            ids = persona_materials.notes(owner, rows, label, labels=[(label, "derived")] * len(rows))
        status = owner.dashboard()
        ident = safe_id(store.scope.owner)
        check(status["mode"] == "ask" and not status["pending"] and not status["conversations"]
              and ident != plan["source"] and active_profile(store)["prompt"] == plan["prompt"]
              and set(ids) == {row["id"] for row in status["records"]}, "integrity")
        dest, slot = places.plan(ident, slot)
        directories(dest.parent, create=True)
        transition._write(holder / "entry.json", dict(owner=ident, slot=slot, name=plan["name"], at=moment()))
        check(preview.inputs() == preview.origin and preview.stamp == renewal_data.stamp(preview.copy)
              and monotonic() <= preview.until, "history_changed")
        stage.checkpoint()
        with ExclusiveFileLock(dest.parent.parent / "activate.lock"):
            backup_access.require(preview.store, preview.access)
            backup_access.known(plan["source"], preview.store, preview.known_access)
            checkpoint("activate")
            places.register(holder, dest)
            registry.bind(open_clean(dest / slot))
            fsync_dir(dest.parent)
        return dest / slot
