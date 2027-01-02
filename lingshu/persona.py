"""单人格写入服务。MCP 只调 agent，工作台在本机调用 decide 与 switch。"""
from __future__ import annotations

from dataclasses import replace
import secrets
import sqlite3
from datetime import UTC, datetime

from .adapters.backup_access import settings as _settings
from .adapters import desk_receipts, drafts, profiles, task_drafts, notifications, work_scene
from .adapters.assistant import codex_key, refresh_codex, setup
from .adapters.connection import configuration
from .adapters.identities import Context, chat_code, contains_handle, correct_job, identity, job_choices, resolve, revoke
from .adapters.instance import catalog
from .adapters.host_chat import HostChat, bound, unbound
from .kernel import Change, Engine, Horizon, Note, Rejected
from .kernel.ledger import canonical, digest, loads
from .kernel.model import check, key, text
from .adapters.persona_read import checked_response, SOURCE_DATE, Route, recall, routes, usable, valid_source_date
from .adapters.revisions import Versions, finish, local_pending, receipt as work_receipt
from .plugins.work_catalog import Directory
from .kernel.protection import enforce
from .plugins import work_protection
from .adapters import portrait_index, submissions
from .plugins import portrait_names
from .plugins import portrait_changes, portrait_context
from .plugins import association, lookup_check, work_people, work_people_change, work_match, work_revision, work_review, work_search
from .plugins import planning_rules, work_organize, work_progress, work_tasks, work_clock, work_sharing
from .plugins.contact_records import Person, annotate
from .plugins.search import builtins
from .plugins import session_evidence, portrait_voices, heat_actions

_SUBMISSION_ERRORS = (OSError, sqlite3.Error, RuntimeError, ValueError, TypeError, LookupError, AttributeError, ArithmeticError)

# 仅供持有人的申请列表及审批使用。恢复前仍有效的草稿按最终版本绑定，不让旧会话重新登录。
_REVIEW_JOIN = (
    " c.job=r.job AND (c.id=r.sid OR (c.id='revoked.'||r.sid "
    "AND EXISTS(SELECT 1 FROM decisions WHERE action='restore_review' AND ref=r.stamp) "
    "AND EXISTS(SELECT 1 FROM decisions WHERE action='restore_disconnect' AND ref=r.sid) "
    "AND NOT EXISTS(SELECT 1 FROM decisions WHERE action='revoke' AND ref=r.sid))) "
)

KINDS = {"diary": "message", "library": "claim", "contacts": "profile", "self": "claim", "plan": "goal"}
WRITES = {
    "remember": ({"title", "content"}, {"part", "area", "source_date"}),
    "update_memory": ({"target", "title", "content"}, {"merge"}),
    "forget": ({"target"}, {"pending_only"}),
    "reflect": ({"title", "content", "basis", "condition"}, set()),
}


def _work_labels(db):
    """功能名：区分本机工作列表中的同名身份。适用条件：旧工作名与宿主显示名可能相同。
    子功能：按建档顺序加只读提示，仍用独立编号筛选。不适用条件：不改历史名称、不改绑聊天。
    """
    from collections import Counter

    ordered = list(db.execute("SELECT id,name FROM jobs ORDER BY rowid"))
    counts = Counter(name for _, name in ordered)
    used = set(counts)
    result = {}
    serial = Counter()
    for job, name in ordered:
        label = name
        if counts[name] > 1:
            while label in used:
                serial[name] += 1
                label = f"{name}（同名 {serial[name]}）"
            used.add(label)
        result[job] = label
    return result


def _audit(db, action: str, ref: str) -> None:
    """功能名：记下本机操作。适用条件：与裁决或切换同一事务。
    子功能：保存动作、引用与时间。不适用条件：不持久化第二份正文。
    """
    db.execute("INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
               (action, ref, datetime.now(UTC).isoformat()))


def _mode(db) -> tuple[str, int]:
    """功能名：取当前开关。适用条件：实例已核对。
    子功能：只接受两个合法值与版次。不适用条件：损坏时不能自动切为完全访问。
    """
    mode, rev = db.execute("SELECT mode,revision FROM persona").fetchone()
    check(mode in ("ask", "full") and type(rev) is int and rev >= 0, "integrity")
    return mode, rev


def _arguments(action: str, data: dict) -> Person | None:
    """功能名：约束模型可提交的变更。适用条件：工具请求或重验草稿。
    子功能：人物卡和计划沿用各自的校验，其他动作检查题文、原件编号、条件和依据。不适用条件：不接受归属身份或管理动作。
    """
    check(action in WRITES and type(data) is dict, "operation")
    if action == "remember" and data.get("part") == "person":
        check({"part", "name"} <= data.keys() <= {"part", "name", "caption", "aliases"}, "person_fields")
        aliases = data.get("aliases", [])
        check(type(aliases) is list, "aliases")
        return Person(data["name"], data.get("caption", ""), tuple(aliases))
    required, optional = WRITES[action]
    check(required <= data.keys() <= required | optional, "arguments")
    if action != "forget":
        check(text(data["title"], 96) and text(data["content"], 16000), "content")
    if "target" in data:
        check(key(data["target"]), "target")
    if "pending_only" in data:
        check(type(data["pending_only"]) is bool, "arguments")
    if "merge" in data:
        group = data["merge"]
        check(type(group) is list and 1 <= len(group) <= 12 and all(map(key, group))
              and len(set(group)) == len(group) and data["target"] not in group, "merge")
    if action == "remember":
        check(data.get("part", "diary") in KINDS and
              data.get("area", "work") in ("common", "work", "session"), "scope")
        check(data.get("part") != "self" or data.get("area", "common") == "common", "scope")
        if data.get("part") == "plan":
            check(planning_rules.label(data["title"], 96) and "source_date" not in data, "plan_fields")
        if "source_date" in data:
            check(valid_source_date(data["source_date"]), "source_date")
    if action == "reflect":
        basis = data["basis"]
        check(type(basis) is list and 1 <= len(basis) <= 12 and all(map(key, basis))
              and len(set(basis)) == len(basis) and text(data["condition"], 512), "basis")
    return None


def _bound_request(who: Context, area: str, rid: str) -> None:
    """功能名：核对申请编号与当前归属。适用条件：管理表已按原会话、原工作找到记录。
    子功能：重建申请号并比对绑定的范围与随机段。不适用条件：仅知道编号不授权读取或取消。
    """
    route = Route(who.sid, who.job, area, who.name)
    check(area in ("common", "work", "session")
          and route.identifier(rid.partition(".")[2].partition(".")[0]) == rid, "integrity")


def _cancel_pending(db, who: Context, rid: str) -> None:
    """功能名：取消自己的待批申请。适用条件：已验证当前会话，持有实例锁和写事务。
    子功能：只处理本会话当前工作的待批，清空草稿、保留回执并记录一次取消。
    不适用条件：不能批准、修改或撤回原件，也不返回其他人的申请状态。
    """
    row = db.execute("SELECT state,stamp,draft,area FROM requests WHERE id=? AND sid=? AND job=?",
                     (rid, who.sid, who.job)).fetchone()
    drafts.terminal(row, ("pending", "cancelled"))
    _bound_request(who, row[3], rid)
    if row[0] == "cancelled":
        return
    check(row[2] and digest([rid, loads(row[2])]) == row[1], "integrity")
    changed = db.execute("UPDATE requests SET state='cancelled',actor='requester',draft=NULL "
                         "WHERE id=? AND sid=? AND job=? AND state='pending'", (rid, who.sid, who.job))
    check(changed.rowcount == 1, "not_pending")
    _audit(db, "cancel_request", rid)


def _save_policy(db):
    """功能名：核对持有人当前所见的两档设置。适用条件：工作台保存及超时核对。
    子功能：绑定人格、模式与设置版次。不适用条件：不授予权限，也不对助手提供写入口。
    """
    mode,revision=_mode(db)
    owner,=db.execute("SELECT id FROM persona").fetchone()
    access, = db.execute("SELECT COALESCE(MAX(seq),0) FROM decisions WHERE action IN ('revoke','restore_disconnect')").fetchone()
    return dict(persona=owner, mode=mode, revision=revision, settings=_settings(db)[2], access=access)


def _save_id(channel,body):
    """功能名：取得现有工作台的正式提交号。适用条件：有本次按键编号或已确认预览。
    子功能：沿用原有事项、人物及任务去重规则。不适用条件：不接收预览或未指定的保存类型。
    """
    check(type(body) is dict and "_send" not in body, "arguments")
    if channel=="organize":
        review=body.get("review")
        check(type(body.get("change")) is dict and type(review) is str and len(review)==64 and
              all(c in "0123456789abcdef" for c in review) and body.get("confirmed") is True,"arguments")
        op=body["change"].get("operation")
        correcting=op in work_revision.OPERATIONS or op=="verify_local"
        return ("desk.review." if correcting else "organize.")+review[:32]
    check(channel in ("task","contact") and key(body.get("token")) and len(body["token"])<=60,"arguments")
    return "desk."+body["token"]


def _prepare(engine, who, action, data, now, rid=None, *, current: str | None = None, collaborate=False):
    """功能名：用当前视图准备提交。适用条件：初次提议或本机批准。
    子功能：复核归属和依据，计划按未排期目标保存。对照原申请和最终正文，初次提交时检查当前会话长片段。
    不适用条件：跨身份查阅不授权修改，不能将会话私有材料直接提升为共同知识。
    """
    person = _arguments(action, data)
    check(not data.get("pending_only"), "arguments")
    log = engine.store.read()
    view = engine.snapshot(Horizon(now, now))
    assigned = routes(engine.store, log)
    part = data.get("part", "diary")
    shelf = "library" if action == "reflect" or part == "self" else part
    if part == "plan":
        shelf = planning_rules.KINDS[KINDS[part]]
    enabled = engine.registry.readers
    if person is not None:
        check("contacts" in enabled, "disabled")
    elif action in ("remember", "reflect"):
        check(shelf in enabled, "disabled")
    area = "common" if action == "reflect" or part == "self" else data.get("area", "work")
    route = Route(who.sid, who.job, area, who.name)
    target = data.get("target")
    if target:
        check(target in view.live and assigned[target].allows(who, collaborate)
              and not view.editions[target].archived, "stale_target")
        old = view.live[target]
        check(old.part in enabled, "disabled")
        check(old.kind == KINDS.get(old.part) and old.role == "normal"
              and not old.archive_only and not old.against and target not in view.disputes, "protected")
        route = replace(route, area=assigned[target].area)
    rid = rid or route.identifier()
    check(route.identifier(rid.split(".")[1]) == rid, "stale_snapshot")
    if person is not None:
        # 工作归属只标记申请来源。人物页使用独立编号的控制记录，不能作为普通记忆交付。
        change = annotate(view, rid, person)
    elif action == "forget":
        change = Change("withdraw", target)
    elif action == "update_memory":
        check(usable(view, target), "stale_target")
        check(not old.paths or "工作提炼" in old.tags, "protected")
        body = data["content"]
        if "工作提炼" in old.tags:
            _, separator, condition = old.body.rpartition("\n\n适用条件　")
            check(separator and condition, "stale_basis")
            body = body.partition(separator)[0] + separator + condition
        # 本地修订只代表接收方这一次陈述。保留原转述类别，不升级为已核实的原始凭据。
        origin = "stated" if old.origin == "retold" and work_sharing.secondary(old) else old.origin
        note = replace(old, id=rid, title=data["title"], body=body, origin=origin, complete=False)
        change = Change("correct", target, note)
    else:
        event = who.name
        tags, paths = (), ()
        body = data["content"]
        if action == "reflect":
            for ref in data["basis"]:
                check(ref in view.live and assigned[ref].allows(who, collaborate)
                      and assigned[ref].area != "session" and usable(view, ref, enabled), "stale_basis")
            paths = (tuple(data["basis"]),)
            tags = ("工作提炼",)
            part, event = "library", "共同经验"
            body = f"{body}\n\n适用条件　{data['condition']}"
        if part == "self":
            tags, event = ("自我",), "自我"
        if "source_date" in data:
            tags += (SOURCE_DATE + data["source_date"],)
        note = Note(rid, shelf, KINDS[part],
                    data["title"], body, event, now, rid, tags=tags, paths=paths, complete=False)
        change = Change("add", note=note)
    if change.note:
        # 待批保留原申请，订正经验时最终正文会沿用旧条件。两份文字都不能夹带会话凭据。
        proposed = ((person.name, person.caption, *person.aliases) if person else
                    (data["title"], data["content"], data.get("condition", "")))
        fields = (who.name, *proposed, change.note.title, change.note.body, change.note.source)
        with catalog(engine.store) as db:
            check(not contains_handle(db, *fields, current=current), "private_value")
    changes = [change]
    for other in data.get("merge", []):
        check(other in view.live and assigned[other].allows(who, collaborate)
              and assigned[other].area == route.area and usable(view, other), "stale_target")
        item = view.live[other]
        check(not old.references and not item.references and item.role == old.role == "normal"
              and (item.part, item.kind, item.tags) == (old.part, old.kind, old.tags)
              and not item.complete and not old.complete and item.until == old.until is None
              and not any(other in n.references for n in view.live.values()), "protected")
        changes.append(Change("archive", other))
    return rid, route, tuple(changes), view.head


def _extension(engine, who, action, data, now, rid=None, *, current=None, approval=None):
    """功能名：准备一笔有稳定编号的业务修改。适用条件：实例锁内的提交或原草稿复核。
    子功能：沿用旧版原件校验，按真实来源核对现行版、归属和整个引用集合，业务版本与原件同批登记。
    不适用条件：不信任模型提供的作者、审批和内部版本字段，不提高原件可见性。
    """
    check(not any(k.startswith("_") for k in data), "arguments")
    with catalog(engine.store) as db:
        book = Versions.read(db)
        check(
            not contains_handle(db, canonical(data), current=current), "private_value"
        )
    if "reason" in data:
        check(text(data["reason"], 512), "reason")
    collaborate=data.get("cross",False)
    attaching = action == "remember" and (
        data.get("part") in (*work_people.PARTS, "matter", "plan")
        or "matter" in data or "related" in data
    )
    check(type(collaborate) is bool and (
        "cross" not in data or attaching or action in ("update_memory", "reflect", "forget")
    ), "arguments")
    if collaborate:
        check("reason" in data,"reason")
    if action=="reflect" and data.get("kind")=="contact":
        action="remember"
        data=portrait_changes.reflect(data)
    if "participants" in data:
        check(action=="remember" and data.get("part","diary") in ("diary","library","contacts","plan") and "contacts" in engine.registry.readers,"contact_hint")
    extra = {"matter", "related", "reason", "operation", "version", "cross","participants"}
    values = {k: v for k, v in data.items() if k not in extra}
    view = engine.snapshot(Horizon(now, now))
    assigned = routes(engine.store, engine.store.read())
    directory = Directory(view, assigned, who, book)
    if action == "remember" and data.get("part") != "matter":
        directory.selection = approval
    part = data.get("part")
    op=data.get("operation")
    if action=="update_memory" and op in work_revision.OPERATIONS:
        check({"diary","contacts","library"}<=set(engine.registry.readers),"dependency_unknown")
        i=work_revision.original(directory,data)
        route=Route(who.sid,who.job,assigned[i].area,who.name)
        rid=route.identifier(rid) if rid and len(rid)==32 else rid or route.identifier()
        _bound_request(who,route.area,rid)
        changes=work_revision.Revision(directory,rid,route,now).apply(data)
        return rid,route,changes,view.head,book
    if (action=="remember" and part in ("person",*work_people.PARTS)
        or action=="update_memory" and op in (*work_people.EDITS,*work_people.RESTORE)
        or action=="forget" and op in work_people.WITHDRAW):
        check("contacts" in engine.registry.readers,"disabled")
        check("operation" not in data or action!="remember","arguments")
        route=Route(who.sid,who.job,"work",who.name)
        rid=rid or route.identifier()
        _bound_request(who,route.area,rid)
        if op in work_people.RESTORE:
            check({"diary","contacts","library"}<=set(engine.registry.readers),"dependency_unknown")
        if portrait_changes.handles(book,data):
            changes=portrait_changes.Adjustment(directory,rid,route).apply(data)
        elif op in work_people.RESTORE:
            changes=work_match.Match(directory,rid,route).apply(data)
        else:
            contacts=work_people_change.Changes(directory,rid,route)
            if action!="remember":
                changes=contacts.edit(data)
            elif part=="person":
                check("version" not in data,"arguments")
                person=_arguments("remember",{k:v for k,v in values.items() if k not in ("occasion","basis")})
                changes=contacts.new_card(data,person)
            else:
                changes=contacts.attach(data)
        return rid,route,changes,view.head,book
    if (action=="update_memory" and data.get("operation")=="progress" or
            action=="forget" and data.get("operation")=="cancel"):
        check({"target","operation"}<=data.keys()<={"target","operation","reason","version","cross","plan"},"arguments")
        target=data["target"]
        check(key(target) and target in directory.live and assigned[target].allows(who,collaborate),"plan_target")
        directory.collaborate(data, records=[target])
        params=data
        if action=="forget":
            check("plan" not in data and data.get("reason"),"reason")
            params=dict(data,plan={"state":"cancelled"})
        route=Route(who.sid,who.job,assigned[target].area,who.name)
        rid=rid or route.identifier()
        _bound_request(who,route.area,rid)
        changes=work_progress.Update(directory,now,rid,target).apply(params)
        return rid,route,changes,view.head,book
    if "plan" in data:
        check(action=="remember" and part=="plan" and type(data["plan"]) is dict,"plan_fields")
        values.pop("plan")
    if action=="update_memory" and data.get("operation") in work_organize.OPERATIONS:
        check({"diary","contacts","library"}<=set(engine.registry.readers),"dependency_unknown")
        route=Route(who.sid,who.job,"work",who.name)
        rid=rid or route.identifier()
        _bound_request(who,route.area,rid)
        work_organize.Organizer(directory,rid).apply(data)
        return rid,route,(),view.head,book
    if (
        action == "remember"
        and part == "matter"
        or action == "update_memory"
        and data.get("operation") == "rename"
    ):
        route = Route(who.sid, who.job, "work", who.name)
        rid = rid or route.identifier()
        _bound_request(who, route.area, rid)
        target = data.get("target")
        if target is not None:
            check(key(target), "target")
        if target in directory.people or target in directory.live:
            check(
                {"target", "operation", "name"}
                <= data.keys()
                <= {"target", "operation", "name", "reason", "version", "cross"}
                and text(data["name"], 96),
                "arguments",
            )
            check(
                assigned[target].area != "session" or assigned[target].sid == who.sid,
                "stale_target",
            )
            directory.collaborate(data, records=[target])
            spot = directory.placement(target, watch=True)
            current_version = book.current("record", target)
            if "version" in data:
                check(
                    current_version and current_version["version"] == data["version"],
                    "stale_snapshot",
                )
            if target in directory.people:
                check(not (book.get("person_map",target,watch=True) or {}).get("into"),"person_target")
                check(assigned[target].allows(who,collaborate),"person_target")
                old = directory.entries[target][0].note
                updated = replace(directory.people[target], name=data["name"])
                change = annotate(view, rid, updated, previous=old)
                changes = (change,)
                spot["edition"] = change.note.id
                book.receipt.update(person_id=target)
            else:
                old = directory.live[target].note
                check(
                    old.kind == "goal" and planning_rules.label(data["name"], 96),
                    "protected",
                )
                changes = ()
                spot["display_title"] = data["name"]
            book.pin("edition", target, old.id)
            book.put("record", target, spot)
            book.receipt.update(record_id=target)
            return rid, route, changes, view.head, book
        directory.matter_change(action, data, rid, approval=approval)
        return rid, route, (), view.head, book
    check(not ({"version", "operation"} & data.keys()), "arguments")
    check(
        action == "remember" or not ({"matter", "related"} & data.keys()), "arguments"
    )
    rid, route, changes, head = _prepare(
        engine, who, action, values, now, rid, current=current, collaborate=collaborate
    )
    check(head == view.head, "stale_snapshot")
    if action=="reflect":
        refs=data["basis"]
        check(all(directory.valid(directory.roots[k]) and not directory.inactive(
            directory.placement(directory.roots[k])["matter"]) for k in refs),"stale_basis")
        origins = set()
        for k in refs:
            roots = directory.sources(k)
            check(roots and not origins.intersection(roots), "duplicate_source")
            origins.update(roots)
    if action in ("update_memory","forget"):
        directory.collaborate(data, records={directory.roots[c.target] for c in changes})
        for c in changes:
            original=directory.roots[c.target]
            check(original not in directory.disputed and not directory.placement(original).get("reference_for"),"disputed")
            if c.op=="archive":
                first = directory.roots[data["target"]]
                matter = directory.placement(first, watch=True)["matter"]
                check(directory.valid(first) and directory.valid(original)
                      and directory.placement(original, watch=True)["matter"] == matter
                      and not directory.inactive(matter), "duplicate_basis")
                for parent in directory.lineage(matter):
                    book.get("matter", parent, watch=True)
                check(not work_revision.incoming(directory,{original})
                      and not work_revision.self_pins(directory,{original}), "correction_dependency")
                book.pin("edition",original,c.target)
                book.put("record",original,dict(directory.placement(original),merged_with=directory.roots[data["target"]]))
    change = changes[0]
    if action in ("remember", "reflect"):
        note = change.note
        default = (
            "人物"
            if part == "person"
            else "共同经验"
            if action == "reflect"
            else "自我"
            if part == "self"
            else "待整理"
            if who.reason == "host"
            else who.name
        )
        if part=="plan" and data.get("plan",{}).get("parent") is not None:
            parent=data["plan"]["parent"]
            check(key(parent) and parent in directory.live,"plan_parent")
            default=directory.placement(parent)["matter"]
            directory.collaborate(data, records=[parent], matters=[default])
        name = directory.assign(note.id, data, route, default=default)
        if part == "person":
            book.receipt.update(person_id=note.id)
        if note.role != "control":
            if part=="plan" and data.get("plan",{}).get("parent"):
                name=directory.live[parent].note.event
            if "participants" in data:
                book.put("contact_hints",note.id,portrait_changes.hints(directory,data))
            note=replace(note,event=name)
            changes=(replace(change,note=note),*changes[1:])
            if part=="plan":
                changes+=work_progress.Update(directory,now,rid,note.id,note=note,route=route).apply(data)
    else:
        first = directory.roots[change.target]
        row = directory.placement(first, watch=True)
        book.pin("edition", first, change.target)
        book.put(
            "record", first, {**row, "edition": rid if action != "forget" else None}
        )
        book.receipt.update(record_id=first, matter_id=row["matter"])
    return rid, route, changes, head, book


def _package(engine, who, action, data, now, rid=None, *, current=None, approval=None):
    """功能名：按协议版本准备申请。适用条件：已解析的写工具。
    子功能：保留旧式显式会话原流程，自动身份或新字段启用可追溯的业务目录。不适用条件：不从外部参数选择审批通道。
    """
    guarded=False
    if who.reason!="host" and action in ("reflect","forget","update_memory"):
        with catalog(engine.store) as db:
            guarded=work_review.filtered(Versions.read(db))
    if (
        who.reason == "host" or guarded or action == "reflect"
        or data.get("part") in ("matter",*work_people.PARTS) or "plan" in data or "merge" in data
        or {"occasion","basis"} & data.keys() and data.get("part")=="person"
        or {"matter", "related", "reason", "operation", "version", "cross","participants"} & data.keys()
    ):
        result = _extension(engine, who, action, data, now, rid, current=current, approval=approval)
    else:
        bare = _prepare(engine, who, action, data, now, rid, current=current)
        with catalog(engine.store) as db:
            result = (*bare, Versions.read(db))
    if any(change.target for change in result[2]):
        enforce(result[-1], engine.store.read(), result[2])
    return result


def _approval_links(directory, data):
    """功能名：列出本申请所指的人物与事项。适用条件：原会话仍有效且已过滤所属范围。
    子功能：只投影被点名的资料，按现行版显示名称、路径及变更依据。不适用条件：不向助手列出其他人的待办或扩大查询范围。
    """
    result = []
    fields = ("person","left","right","target","into","matter","parent")
    for field in fields:
        item = data.get(field)
        if not isinstance(item, str):
            continue
        if item in directory.people:
            record = directory.summary(item)
            result.append(dict(kind="人物",title=record["name"],info=record.get("caption",""),
                               version=digest(record)))
        elif item in directory.matters:
            status = "已归档" if directory.inactive(item) else "当前事项"
            result.append(dict(kind="事项",title=directory.path(item),info=status,
                               version=digest(directory.matters[item])))
    return result


def _stage(db, rid, who, book, changes, data, actor, now):
    """功能名：保留原件与业务修改的发布意图。适用条件：同一批内容已经过权限与依赖校验。
    子功能：有原件时交给发布后对账，纯业务修订单次事务内完成。不适用条件：不在未批准时发布。
    """
    book.stage(
        db,
        rid,
        who.sid,
        actor,
        now,
        data.get("reason", data.get("operation", "记录或修订原件")),
    )
    if not changes:
        check(book.edits, "arguments")
        finish(db, rid, True)
        _audit(db, actor, rid)
        db.execute("UPDATE requests SET state='saved',draft=NULL WHERE id=?", (rid,))


def _directory(engine, handle, params):
    """功能名：按需查阅事项和原件目录。适用条件：当前聊天或持有人已进入工作台。
    子功能：只在读权过滤后按编号去重并交付可见版本。不适用条件：不会从草稿或未授权资料补全关系。
    """
    now = datetime.now(UTC)
    view = engine.snapshot(Horizon(now, now))
    assigned = routes(engine.store, engine.store.read())
    with catalog(engine.store) as db:
        who = resolve(db, handle) if handle is not None else None
        book = Versions.read(db)
        check(
            not contains_handle(db, canonical(params), current=handle), "private_value"
        )
    cross = params.get("cross", True)
    check(type(cross) is bool, "arguments")
    params = dict(params)
    budget = params.pop("budget", None)
    if budget is not None:
        check(params.get("kind") in ("records", "matters", "plans", "people"), "arguments")
    directory=Directory(view,assigned,who,book,cross=cross)
    if who is None and params=={"kind":"tree"}:
        rows=directory.query(dict(kind="matters",include_archived=True,limit="local"))["items"]
        records=directory.query(dict(kind="records",include_archived=True,limit="local"))["items"]
        work_search.mark_tasks(directory, records)
        saved=[dict(id=i,operation=change["operation"],at=book.current("arrangement",i)["at"])
               for i,change in book.items("arrangement") if not change.get("reversed")]
        changes=[dict(id=i,operation=change["operation"],at=book.current("corrections",i)["at"],
                      reason=book.current("corrections",i)["reason"])
                 for i,change in book.items("corrections") if not change.get("reversed")]
        return dict(matters=rows,records=records,arrangements=saved[::-1],corrections=changes[::-1])
    if params.get("kind")=="history":
        result=work_review.timeline(directory,engine,params)
    elif params.get("kind")=="review":
        result=work_review.review(directory,params)
    elif params.get("kind")=="people" or who is None and params=={"kind":"portrait_map"}:
        from .plugins.portraits import for_query
        people=work_people.People(directory,archived=params.get("include_archived") is True)
        scan=portrait_index.Scan(engine.store, portrait_names)
        portraits=for_query(people,scan,params)
        if params["kind"]=="portrait_map":
            from .plugins.portrait_graph import snapshot
            result=snapshot(portraits)
        else:
            result=portraits.query(params)
        if scan.total:
            result["organizing"]=scan.progress()
    elif who is not None and params.get("kind") == "records":
        with catalog(engine.store) as db:
            safe = {i for i in directory.all_items() if i not in directory.live
                    or not contains_handle(db, directory.live[i].note.body, current=handle)}
        result=directory.query(params,restrict=safe)
    else:
        result=work_tasks.Agenda(directory,now).query(params) if params.get("kind")=="plans" else directory.query(params)
    if params["kind"] == "records":
        work_search.mark_tasks(directory, result["items"])
    if who is not None:
        result["scope"]="cross" if cross else "current"
        if budget is not None:
            result=work_search.fit(result,budget)
        with catalog(engine.store) as db:
            check(not contains_handle(db,canonical(result),current=handle),"private_value")
    return result


class Persona:
    backup_signals = staticmethod(heat_actions.backup_signals)

    def __init__(self, store):
        """功能名：装配单人格读写入口。适用条件：已初始化的实例。
        子功能：复用工作台 Engine 和部件，先对账中断的提交。不适用条件：不暴露本机裁决给模型。
        """
        self.store = store
        self._scene_signals = {}
        self._contact_worker = None
        self._contact_priority = ""
        self._contact_failed = False
        self.context_delayed = False
        self._home_count = None
        self.engine = Engine(store, store.scope, builtins("related", _whole_words=True))
        with store.lock:
            self._reconcile()

    _contact_names = portrait_names

    def _contact_sources(self, view, assigned, book):
        """功能名：筛选人物整理来源。适用条件：在已同步的当前实例内。
        子功能：按联系人读取策略提供有效原件。不适用条件：不代替各会话的可见性核对。
        """
        from .plugins.portraits import readable

        d = Directory(view, assigned, None, book)
        return {
            row.note.id: row.note for root, row in d.live.items() if readable(d, root, row)
        }

    def _reconcile(self):
        """功能名：处理账本发布与回执之间的中断。适用条件：持有整个实例的锁。
        子功能：检查令牌是否已入账，已发布补回执，未发布退回待批。不适用条件：不代替人类重提。
        """
        with catalog(self.store) as db:
            rows = db.execute("SELECT id,actor FROM requests WHERE state='publishing'").fetchall()
            pending=local_pending(db)
        if rows or pending:
            log = self.store.read()
            with catalog(self.store, write=True) as db:
                for rid in pending:
                    finish(db,rid,log.lookup(rid)["status"]=="committed")
                for rid, actor in rows:
                    committed=log.lookup(rid)["status"] == "committed"
                    finish(db,rid,committed)
                    if committed:
                        _audit(db, actor, rid)
                        db.execute("UPDATE requests SET state='saved',draft=NULL WHERE id=?", (rid,))
                    else:
                        drafts.interrupted(db,rid)
                        db.execute("UPDATE requests SET state='pending',actor=NULL WHERE id=?", (rid,))

    def switch(self, mode: str, expected: int) -> dict:
        """功能名：本机人类切换权限。适用条件：页面核对过当前开关的版次。
        子功能：串行换版、保留旧待办、记下动作。不适用条件：不能沿用旧窗口的开关。
        """
        check(mode in ("ask", "full") and type(expected) is int, "mode")
        with catalog(self.store, write=True) as db:
            check(not _settings(db)[0], "paused")
            _, rev = _mode(db)
            check(rev == expected, "stale_settings")
            db.execute("UPDATE persona SET mode=?,revision=revision+1", (mode,))
            _audit(db, "switch", mode)
            return dict(mode=mode, revision=rev + 1)

    def settings(self):
        """功能名：同步本机工作台设置。适用条件：一次请求开始。
        子功能：获取暂停、可用部件及设置版次。不适用条件：不提供给 AI 修改。
        """
        with catalog(self.store) as db:
            return _settings(db)

    def configure(self, paused, enabled, version):
        """功能名：保存工作台开关。适用条件：持有人操作已核对的设置页。
        子功能：校验当前版次，单事务记录开关。不适用条件：不改变审批模式。
        """
        check(type(paused) is bool, "paused")
        builtins("related").subset(enabled)
        with catalog(self.store, write=True) as db:
            previous, names, prior = _settings(db)
            check(version == prior, "stale_settings")
            check(not previous or not paused and tuple(enabled) == names, "paused")
            _audit(db, "configure", canonical(dict(paused=paused, enabled=enabled, version=version+1)))
        self._notify_context()
        if not paused and "contacts" in enabled:
            portrait_index.schedule(self)
        return version+1

    def _notify_context(self):
        """功能名：独立通知受管助手。适用条件：人格或开关已提交。
        子功能：只重试发送一次，仍失败时留给用户明确提示。不适用条件：不重放设置、授权或审批。
        """
        self.context_delayed = True
        for _ in range(2):
            try:
                if self._update_context():
                    self.context_delayed = False
                    break
            except _SUBMISSION_ERRORS:
                continue
        return not self.context_delayed

    def _update_context(self):
        """功能名：通知受管助手刷新。适用条件：持有人改变人格或调整记忆开关。
        子功能：只对本实例已接入的 Codex 位置发出握手更新。不适用条件：不回写未接入或第三方配置。
        """
        with catalog(self.store) as db:
            target=db.execute("SELECT ref FROM decisions WHERE action='codex_link' ORDER BY seq DESC LIMIT 1").fetchone()
        return not target or refresh_codex(self.store.path.parent,target[0])

    def _sync(self):
        """功能名：在同一把锁下校验暂停和部件。适用条件：工具操作或本机批准。
        子功能：必要时重建启用范围。不适用条件：不沿用上一窗口的缓存授权。
        """
        paused, names, _ = self.settings()
        check(not paused, "paused")
        if tuple(self.engine.registry.readers) != names:
            readers = builtins("related", _whole_words=True).subset(names)
            self.engine = Engine(self.store, self.store.scope, readers)

    def _hidden(self,view,assigned,book=None):
        """功能名：排除归档事项及依赖。适用条件：普通检索或近期摘要正在确认可用资料。
        子功能：只按真实归属过滤原件和派生结果，恢复后自动沿用旧版。不适用条件：不将归档等同于删除原件。
        """
        if book is None:
            with catalog(self.store) as db:
                book=Versions.read(db)
        if not work_review.filtered(book):
            return frozenset()
        d=Directory(view,assigned,None,book)
        hidden={row.note.id for i,row in d.live.items() if i in d.disputed or d.inactive(d.placement(i)["matter"])}
        while True:
            other={i for i,n in view.live.items() if n.references & hidden}
            if other<=hidden:
                break
            hidden.update(other)
        hidden.update(row.note.id for i,row in d.live.items() if d.placement(i).get("reference_for") in d.live)
        return frozenset(hidden)

    def _references(self,who=None,*,book=None,now=None,assigned=None):
        """功能名：预先核对可用经历。适用条件：取得实例锁后查验人格成长的来源。
        子功能：排除私有、未生效、争议、失效和跨范围的引用。不适用条件：不返回未核实内容作为人格指令。
        """
        now=now or datetime.now(UTC)
        view=self.engine.snapshot(Horizon(now,now))
        if assigned is None:
            assigned=routes(self.store,self.store.read())
        hidden=self._hidden(view,assigned,book)
        allowed={i for i,n in view.live.items() if i not in hidden and assigned[i].area!="session"
                 and (who is None or assigned[i].allows(who,True))
                 and usable(view,i,self.engine.registry.readers)}
        with catalog(self.store) as db:
            allowed={i for i in allowed if not contains_handle(db,i,view.live[i].source,
                                    assigned[i].name,view.live[i].title,view.live[i].body)}
        while True:
            safe={i for i in allowed if all(k in allowed for k in view.live[i].references)}
            if safe==allowed:
                break
            allowed=safe
        return view,allowed

    def profile_version(self):
        """功能名：核对说明缓存。适用条件：本机服务完成一次工具处理。
        子功能：读取有效提示词版本提示客户端重连。不适用条件：不返回正文。
        """
        with catalog(self.store) as db:
            return profiles.current(Versions.read(db),self.store.scope.owner)["version"]

    def current_chat(self, version, since=None):
        """功能名：核对聊天是否早于本次人格。适用条件：本机助手收到工具回执。
        子功能：即使重开进程或另一聊天已经刷新，也要提醒可能仍在使用旧提示的窗口。不适用条件：不变更会话绑定。
        """
        with catalog(self.store) as db:
            active=profiles.current(Versions.read(db),self.store.scope.owner)
        if active["version"]!=version:
            return False
        return not (since and active["at"] and since < int(datetime.fromisoformat(active["at"]).timestamp()*1000))

    def context(self, *, contact_report=None):
        """功能名：生成当前实例给助手的说明及近期索引。适用条件：本机客户端握手或刷新。
        子功能：交付固定价值观、人类确认的人格和受限的资料计数，另备可查编号。暂停时只交付当前已确认人格，不读取记忆索引。
        不适用条件：系统提示词中不拼接原件、用户标题、任务描述、他人发言或未经确认的建议。
        """
        with self.store.lock:
            paused,enabled,revision=self.settings()
            if not paused:
                self._sync()
            with catalog(self.store) as db:
                book=Versions.read(db)
                active=profiles.current(book,self.store.scope.owner)
                busy=local_pending(db) or db.execute("SELECT 1 FROM requests WHERE state='publishing' LIMIT 1").fetchone()
            prompt=active["prompt"] if active["confirmed"] else "本实例尚未确认自定义人格，按宿主原有要求工作。"
            instructions=f"灵枢记忆 · 人格版本 {active['version'][:12]}\n{profiles.CORE}\n\n{prompt}"
            if paused:
                return dict(instructions=instructions + "\n灵枢记忆已暂停。人格继续生效。恢复前停止查阅、记录和自动联想。",
                            version=active["version"], recent=[], paused=True)
            recent=[]
            attention={}
            if not busy:
                now=datetime.now(UTC)
                assigned=routes(self.store,self.store.read())
                view,allowed=self._references(book=book,now=now,assigned=assigned)
                if contact_report is not None:
                    self._contact_result(*contact_report, snapshot=(view,assigned,book))
                directory=Directory(view,assigned,Context("","","","shared"),book)
                agenda=work_tasks.Agenda(directory,now)
                with catalog(self.store) as db:
                    attention=work_clock.index(agenda,allowed,lambda row:not contains_handle(db,canonical(row)))
                allowed=allowed-{agenda.notes[i].id for i,c in agenda.cards.items() if c["state"] in work_tasks.CONCLUDED}
                for row in sorted(view.history,key=lambda x:x.known,reverse=True):
                    n=row.note
                    if n.id not in allowed or n.kind not in ("promise","agreement","goal","message","event","experience"):
                        continue
                    kind=("计划" if n.kind=="goal" else "承诺" if n.kind in ("promise","agreement") else "经历")
                    stable=directory.roots.get(n.id)
                    title=directory.summary(stable)["title"] if stable in agenda.cards else n.title
                    if title!=n.title:
                        with catalog(self.store) as db:
                            if contains_handle(db,title):
                                continue
                    recent.append(dict(id=n.id,category=kind,day=n.occurred.date().isoformat(),
                                  title=title,reference_only=True))
                    if len(recent)==8:
                        break
            if recent:
                counts="、".join(f"{name} {sum(r['category']==name for r in recent)} 项" for name in ("计划","承诺","经历"))
                index="、".join(r["day"]+" "+r["category"] for r in recent)
                instructions+="\n\n近期可查资料（仅供参考）　"+counts+"。"+index+"。需要详情时请查 memory_status 和 recall。"
            if attention.get("items"):
                labels="、".join(work_clock.BUCKETS[k]+" "+str(v)+" 项" for k,v in attention["counts"].items() if v)
                instructions+="\n当前生效安排（仅供参考）　"+labels+"。需要续接时先查 memory_status 和 recall(kind=plans)，核对日期、原件和当前进度。"
            return dict(instructions=instructions,version=active["version"],recent=recent,attention=attention,paused=False)

    def _six(self,data):
        """功能名：打开本机人格六问。适用条件：持有人工作台中的当前实例。
        子功能：按共同范围取材，核对明确确认和时点版本，重复提交只保存一份。不适用条件：不向 MCP 开放持有人操作，不改提示词。
        """
        from .kernel import self_view as six
        from .plugins.work_self import Common
        check(set(data)=={"action","params"},"arguments")
        action,params=data["action"],data["params"]
        six.validate_request(action,params)
        with self.store.lock:
            self._sync()
            self._reconcile()
            now=datetime.now(UTC)
            view=self.engine.snapshot(Horizon(now,now))
            with catalog(self.store) as db:
                book=Versions.read(db)
                active=profiles.current(book,self.store.scope.owner)
                check(not contains_handle(db,canonical(params)),"private_value")
                if action==six.CONFIRM:
                    token="six."+digest(params["token"])
                    receipt=work_receipt(db,token)
                    if receipt:
                        check(receipt["digest"]==digest(params),"request_conflict")
                        return receipt
            d=Directory(view,routes(self.store,self.store.read()),None,book)
            board=Common(d,active,profiles.CORE,profiles.sections(active["prompt"]))
            if action==six.READ:
                return board.board(params.get("when",""))
            check(board.head==params["head"],"stale_snapshot")
            if action==six.OPTIONS:
                return board.options(params["facet"],params["query"])
            board.prepare(params["pin"])
            book.receipt.update(digest=digest(params),status="confirmed")
            with catalog(self.store,write=True) as db:
                book.stage(db,token,"","human",now,"持有人核对人格六问关联")
                finish(db,token,True)
            return book.receipt

    def _profile(self,command,data):
        """功能名：在人类控制的工作台核对人格。适用条件：命令和输入已通过工作台校验。
        子功能：复核同一实例内的成长依据，对请求仅提供所需信息。不适用条件：不从工具入口调用。
        """
        with self.store.lock:
            self._sync()
            view,allowed=self._references()
            result=profiles.local(self.store,command,data,lambda refs: set(refs)<=allowed)
            if command=="profile_confirm" and not self._notify_context():
                result["refresh"]="人格已确认。Codex 暂未刷新，请重新打开 Codex 后开始新聊天。"
            for row in result.get("proposals",[]):
                row["evidence"]=[dict(id=i,title=view.live[i].title,content=view.live[i].body)
                                 for i in row["basis"] if i in allowed]
            return result

    def _search(self, handle, data, *, common_only=False, automatic=False, cue=None, separate=None):
        """功能名：统一显式与自动检索。适用条件：持锁且已校验来源、暂停和发表状态。
        子功能：从同一版本排除争议、归档及失效材料，再按工作范围查证原件。
        不适用条件：调用者不能自带隐藏清单或切换为首轮范围。
        """
        check(data.keys() <= {"query", "cross", "limit", "budget", "channel"} | work_search.FILTERS
              and "query" in data, "arguments")
        filters = {k: v for k, v in data.items() if k in work_search.FILTERS}
        args = {k: v for k, v in data.items() if k not in filters}
        with catalog(self.store) as db:
            book = Versions.read(db)
            check(not contains_handle(db,canonical(data),current=handle),"private_value")

        lens={}
        mode=portrait_context.scene(cue) if data.get("channel")!="derived" else ""
        def project(search, view, assigned, who, cross, ids):
            """功能名：限定本次排名的现行候选。适用条件：已从同一读视图核对原件和权限。
            子功能：仅目录名称有变化时用临时排名器，仍由原搜索端口核对所用证据。不适用条件：不跨请求缓存业务修订。
            """
            display, labels = work_search.project(
                view, assigned, who or Context("", "", "", "shared"), cross, book, ids,
                filters, automatic=automatic,
            )
            if mode and "contacts" in self.engine.registry.readers:
                directory=Directory(view,assigned,who or Context("", "", "", "shared"),book,cross=cross)
                lens.update(portrait_context.context(directory,display,cue,mode,automatic,filters))
                if separate is not None and "ordinary" in lens:
                    separate["ordinary"] = lens["ordinary"]
            if labels:
                readers = builtins("related", _whole_words=True, _labels=labels)
                search = Engine(self.store, self.store.scope, readers.subset(tuple(search.registry.readers)))
            return search, display

        return recall(self.engine, handle, project=project, filtered=bool(filters),lens=lens,
                      common_only=common_only, automatic=automatic, session_evidence=session_evidence,
                      perspective=portrait_voices.perspective, **args)

    def _explicit_read(self, handle, data, prior):
        """功能名：对明确要求的多项资料核对缺口。适用条件：普通正文，不改变聊天、事项、作者和阅读范围。
        子功能：先执行原始查询，必要时仅对缺项追加一次同范围查询。不适用条件：不重排索引，不扩大用户指定的条数或预算。
        """
        details=data.pop("check_for",None)
        if details is not None:
            with catalog(self.store) as db:
                check(not contains_handle(db,canonical(details),current=handle),"private_value")
        request=lookup_check.asked(data.get("query"),details)
        first=self._search(handle,data) if request else self._search(handle,data,cue=data.get("query"))
        if not request or "limit" in data or data.get("channel")=="derived":
            return first

        original_ids={row["id"] for row in first["items"]}

        def supplement(phrase):
            """功能名：补读首轮缺的具体对象。适用条件：首轮明确查多项且未设条数限制。
            子功能：继承所有原过滤条件和正文预算。不适用条件：不递归触发额外查询或跨查。
            """
            other=self._search(handle,dict(data,query=phrase))
            check(first["scope"]==other["scope"],"scope")
            return [dict(row,match="related") for row in other["items"] if row["id"] not in original_ids]

        def fit(rows,info,dropped):
            """功能名：将对应原件与缺项放在一个响应里。适用条件：同一受限查询结束。
            子功能：遵守原条数、正文和字节上限。不适用条件：不能把猜测当作原件。
            """
            if len(rows)>8:
                return None
            if dropped and not any(row["id"] not in original_ids for row in rows):
                return first
            packet=checked_response(first,rows,dropped)
            hint=lookup_check.summary(info)
            packet["lookup"]=dict(info,hint=hint)
            if info["missing"]:
                packet["lookup"]["status"]="partial" if info["sources"] else "not_found"
            else:
                packet["lookup"]["status"]="matched"
            return lookup_check.fit_text(packet,data.get("budget",16384))

        return lookup_check.complete(request,first,supplement,fit,prior=prior)

    def _associate(self, data: dict, source: HostChat | None) -> dict:
        """功能名：按当前输入取少量只读参考。适用条件：已检查暂停、发表状态，宿主来源或持有原会话值。
        子功能：只读核对绑定，首次仅查共同原件，排除结案计划和需要核对的内容。
        不适用条件：不创建工作身份、不记原话、不跨查或泄露申请状态。
        """
        fields = {"kind", "cue"} if source else {"kind", "cue", "conversation"}
        check(set(data) == fields and isinstance(data["cue"], str), "arguments")
        if source:
            binding = bound(self.store, source, create=False)
            handle = binding[1] if binding else None
        else:
            handle = data["conversation"]
            unbound(self.store, handle)
            with catalog(self.store) as db:
                resolve(db, handle)
        if lookup_check.constrained(data["cue"]):
            return dict(status="silent",items=[])
        clues = association.query(data["cue"])
        contact=portrait_context.scene(data["cue"]) and association.permits_contacts(data["cue"])
        if not clues and not contact:
            return dict(status="silent", items=[])
        phrase=clues.phrase if clues else data["cue"][-256:].strip()
        with catalog(self.store) as db:
            if contains_handle(db, data["cue"], phrase, current=handle):
                return dict(status="silent", items=[])
        request=lookup_check.asked(data["cue"])
        separate = {}
        rows = self._search(handle, dict(query=phrase, channel="raw", limit=12, budget=24576),
                            common_only=handle is None, automatic=True,
                            **({"cue": data["cue"], "separate": separate} if contact and not request else {}))["items"]
        if clues and "ordinary" in separate:
            clues = association.query(separate["ordinary"])
        active = set()
        if any(row["part"] == "plan" for row in rows):
            agenda = self.schedule_at(datetime.now(UTC))
            active = {agenda.notes[i].id for i, card in agenda.cards.items()
                      if i in agenda.active and i not in agenda.held and card["state"] not in work_tasks.CONCLUDED}
        if any("contact" in row for row in rows):
            focused = association.contacts(rows, active)
            ordinary = [row for row in rows if "contact" not in row]
            if clues and ordinary:
                return association.combine(focused, association.select(clues, ordinary, active))
            return focused
        if not clues:
            return dict(status="silent", items=[])
        first=association.select(clues, rows, active)
        if not request:
            return first

        def supplement(phrase):
            """功能名：只对本轮明确要求查的缺项补查。适用条件：宿主送达原问句并已通过全部静默规则。
            子功能：同一聊天、同一范围、同样核对当前原件，只选缺项。不适用条件：不向其他工作和私有资料扩展。
            """
            extra=self._search(handle, dict(query=phrase,channel="raw",limit=12,budget=24576),
                               common_only=handle is None,automatic=True)
            direct=[r for r in extra["items"] if any(request.hit(r,who) for who in request.subjects)]
            return association.select(clues,direct,active)["items"]

        def fit(items,info,dropped):
            """功能名：只交付与明确问题对应的参考。适用条件：宿主的原件联想接入。
            子功能：过滤旁人记录并将说明计算在原三项和字节限额内。不适用条件：不自动声明已经查全。
            """
            direct=[r for r in items if r["id"] in info["sources"].values()]
            if len(direct)>association.MAX_ITEMS or len(association.render(direct,info).encode())>association.MAX_BYTES:
                return None
            return dict(status="found" if direct else "silent", items=direct, lookup=info)

        return lookup_check.complete(request,first,supplement,fit)

    def observe_scene(self, source, cue, next_anchor=None):
        """功能名：在宿主已授权的本轮事件识别工作条件。适用条件：人格已交付，记忆未暂停。
        子功能：首轮只读预判，不建聊天。仅在进程内暂存有限类别，等助手用 identity 核对或明确操作。
        不适用条件：不存输入正文，不从普通查阅、旧提示或记忆资料切换工作身份。
        """
        signal = work_scene.recognize(cue)
        if not source or not signal:
            return None
        with self.store.lock:
            self._sync()
            binding = bound(self.store, source, create=False)
            with catalog(self.store) as db:
                if contains_handle(db, cue, current=binding[1] if binding else None):
                    return None
                view = work_scene.resolve(db, binding[0].sid if binding else None, signal)
            if next_anchor and source.host == "dsh" and not binding:
                check(type(next_anchor) is str and len(next_anchor) == 64
                      and all(x in "0123456789abcdef" for x in next_anchor), "host_chat")
                source = replace(source, anchor=next_anchor)
            self._scene_signals.pop(source, None)
            if len(self._scene_signals) >= 256:
                self._scene_signals.pop(next(iter(self._scene_signals)))
            self._scene_signals[source] = (self.settings()[2], signal)
            return view

    def _work_scene(self, sid, source, text=None, *, save=False):
        """功能名：取本聊天的当前工作职责。适用条件：宿主归属已核实或显式会话已解析。
        子功能：优先使用本轮明确场景，持久化分类时再次核对界面纠正。不适用条件：不让身份决定许可。
        """
        signal = work_scene.recognize(text)
        if not text and source in self._scene_signals:
            revision, cached = self._scene_signals[source]
            if revision == self.settings()[2]:
                signal = cached
            else:
                self._scene_signals.pop(source, None)
        with catalog(self.store, write=bool(save and signal)) as db:
            result = work_scene.resolve(db, sid, signal, save=save)
        if save:
            self._scene_signals.pop(source, None)
        return result

    def agent(self, tool: str, args: dict, *, source: HostChat | None = None, prior=None, operation=None) -> dict:
        """功能名：分派 AI 工具。适用条件：标准 MCP 已解析参数。
        子功能：分离身份与检索，持锁读取实时开关，所有变更先固化草稿，再决定是否直接提交。
        不适用条件：禁止模型自批、读待办、切换模式或自行指定归属工作。
        """
        check(type(args) is dict and type(tool) is str, "arguments")
        with self.store.lock:
            if tool != "memory_status":
                self._sync()
            if tool == "recall":
                with catalog(self.store) as db:
                    check(not local_pending(db) and not db.execute("SELECT 1 FROM requests WHERE state='publishing' LIMIT 1").fetchone(),
                          "publishing")
                if args.get("kind") == "associate":
                    return self._associate(args, source)
            if tool == "identity" and "scene" in args:
                scene = args["scene"]
                check(type(scene) is str and 0 < len(scene.strip()) <= 320, "arguments")
            if source is None:
                unbound(self.store, args.get("conversation"))
                result=self._checked(tool, args, operation)
                if tool=="memory_status" and args.get("conversation") and not result.get("paused"):
                    with catalog(self.store) as db:
                        who=resolve(db,args["conversation"])
                    self._contact_result(result,args,who)
                return result
            if tool == "memory_status" and self.settings()[0]:
                return self._status({})
            check("conversation" not in args, "host_chat")
            check(tool in (*WRITES, "identity", "recall", "memory_status"), "operation")
            check(tool!="identity" or args.keys() <= {"scene"},"host_chat")
            who, handle, fresh = bound(self.store, source)
            if tool == "identity":
                return dict(task=who.name, chat_code=chat_code(who.sid), new_conversation=fresh,
                            reason="host", work_role=self._work_scene(who.sid, source, args.get("scene"), save=True),
                            hint=(("已连接新聊天。" if fresh else "已接回原聊天，可以继续工作。")
                                  + "职责按本轮场景调整，聊天归属、人格和权限不变。不要用身份称谓代替审批。"))
            if tool in WRITES and source in self._scene_signals:
                self._work_scene(who.sid, source, save=True)
            result=self._checked(tool, dict(args, conversation=handle), operation, prior=prior)
            if tool=="memory_status":
                ctx=self.context(contact_report=(result,args,who))
                result["persona_version"]=ctx["version"]
                if not args:
                    result["work_role"]=self._work_scene(who.sid, source)
                    result["recent"]=ctx["recent"]
                    result["attention"]=ctx.get("attention",{})
            return result

    def _contact_result(self, result, data, who, *, snapshot=None):
        """功能名：返回整理情况。适用条件：数据已提交或只读检查当前状态。
        子功能：限定当前可用原件，区分待批、暂留、成功、延后和已失效。不适用条件：整理失败不影响原件保存，不回显其他会话的个人资料。
        """
        if who is None or result.get("paused"):
            return result
        summary="mode" in result and "receipt" not in result
        target=result.get("receipt",result)
        if not summary and (target.get("status") not in ("saved","pending") or not target.get("id")):
            return result
        try:
            paused,names,_=self.settings()
            if paused or "contacts" not in names:
                return result
            if not summary and "participants" in data and "receipt" not in result:
                target["participant_review"] = portrait_changes.review_hints(data)
            if not summary and "receipt" not in result and not portrait_changes.direct_preview(data):
                return result
            if not summary and target["status"]=="pending":
                if "receipt" not in result:
                    target["organization"]=dict(status="pending",hint="尚未生效。只需批准最终原件一次。")
                return result
            from .plugins.portraits import Portraits
            if snapshot is None:
                self._sync()
                now=datetime.now(UTC)
                view=self.engine.snapshot(Horizon(now,now))
                with catalog(self.store) as db:
                    book=Versions.read(db)
                assigned=routes(self.store,self.store.read())
            else:
                view,assigned,book=snapshot
            scope=Directory(view,assigned,who,book,cross=False)
            scan=portrait_index.Scan(self.store, portrait_names)
            index=Portraits(work_people.People(scope),scanner=scan)
            if summary:
                if scan.total or index.cards:
                    result["contacts"]=dict(count=len(index.cards),clues=len(index.loose),**scan.progress())
                    if self._contact_failed and result["contacts"]["pending"]:
                        result["contacts"].update(retry=True,hint="原件仍可查看，部分联系人资料尚在整理。")
                return result
            rid=target["id"]
            links=[s.id for s in index.cards.values() if any(p.note.id==rid for p in s.papers)]
            clues=sum(1 for c in index.loose if c["id"]==rid)
            if links or clues:
                target["organization"]=dict(status="linked" if links else "clue",people=links,clues=clues,
                    hint="已整理可核对的联系人。" if links else "已保存原件，人物暂留线索，等更多依据。")
                if self._contact_failed:
                    target["organization"].update(retry=True,hint="原件已保存，联系人索引稍后重试。")
        except portrait_index.FAILURES:
            if summary:
                result["contacts"]=dict(retry=True,hint="暂时无法核对联系人进度。原件不受影响。")
            elif target["status"] == "pending":
                target["organization"]=dict(status="pending",retry=True,hint="仍待批准，暂时无法预览联系人。")
            else:
                target["organization"]=dict(status="retry",retry=True,hint="原件已保存。整理暂未完成，请稍后查联系人，无需重复保存。")
        return result

    def _browse(self, handle, data):
        """功能名：优先处理当前查人的原件。适用条件：已核对可读会话及启用范围。
        子功能：即时填补可见材料，检测未完成的整理并调度。不适用条件：不在其他会话显示本次查询。
        """
        result = _directory(self.engine,handle,data)
        progress = result.get("organizing")
        if progress and progress["pending"]:
            if self._contact_failed:
                progress["retry"]=True
            portrait_index.schedule(self,data.get("query",""))
        return result

    def _checked(self, tool, args, operation, *, prior=None):
        """功能名：交付提交回执。适用条件：当前请求已通过来源和暂停检查。
        子功能：未能交付时保留按原申请核对的标记。不适用条件：不能把确认标记当作审批或持久化正文。
        """
        attempt = submissions.Attempt(operation)
        result = self._dispatch(tool, args, attempt, prior=prior)
        attempt.describe(result)
        if (attempt.marker and result.get("id") and result.get("status") != "unknown"
                and not result.get("organization", {}).get("retry") and not result.get("verify")):
            try:
                with catalog(self.store, write=True) as db:
                    last = db.execute("SELECT ref FROM decisions WHERE action=? ORDER BY seq DESC LIMIT 1",
                                      (attempt.marker,)).fetchone()
                    if last and last[0] == attempt.number:
                        _audit(db, attempt.marker, "")
            except _SUBMISSION_ERRORS:
                result["hint"] = "请保留本次回执。核对记录暂未更新，无需重新提交。"
        return result

    def _dispatch(self, tool, args, attempt, *, prior=None):
        """功能名：执行一次请求。适用条件：已同步持久开关并持有文件锁。
        子功能：区分新开与恢复，按会话去重，单独取消待批。不适用条件：不允许同号替换载荷或用任务改绑。
        """
        data = dict(args)
        if tool == "identity":
            creating = "task" in data
            check(creating != ("conversation" in data), "conversation")
            scene = data.pop("scene", None)
            result = identity(self.store, **data)
            with catalog(self.store) as db:
                sid = resolve(db, result["conversation"]).sid
            result["work_role"] = self._work_scene(sid, None, scene, save=True)
            result["new_conversation"] = creating
            if creating:
                result["hint"] = ("已创建新会话，不会替换已有会话。若本聊天已有会话，请勿用这次的新值写入，"
                                  "沿用本聊天原来的 conversation。核对工作用 memory_status，只传原 conversation。"
                                  + result.get("hint", ""))
            else:
                result["hint"] = "已接回原聊天，可以继续工作。" + result.get("hint", "")
            return result
        if tool == "memory_status":
            return self._status(data)
        handle = data.pop("conversation", None)
        if tool=="reflect" and data.get("kind")=="persona":
            with catalog(self.store) as db:
                who=resolve(db,handle)
                check(not contains_handle(db,canonical(data),current=handle),"private_value")
            _,allowed=self._references(who)
            if attempt.supplied:
                data.setdefault("request_id", attempt.supplied)
                attempt.number = data["request_id"]
            return profiles.propose(self.store,who,data,lambda refs:set(refs)<=allowed)
        if tool == "recall":
            if "kind" in data:
                check(handle is not None,"conversation")
                return self._browse(handle,data)
            return self._explicit_read(handle, data, prior)
        check(tool in WRITES, "operation")
        if tool=="remember" and data.get("part")=="plan" and "title" in data:
            data.setdefault("content",data["title"])
        request = data.pop("request_id", None)
        if tool=="reflect" and not request and "basis" in data:
            request="lesson."+digest(data)
        organizing=tool=="update_memory" and data.get("operation") in work_revision.OPERATIONS
        planning=organizing or tool=="update_memory" and data.get("operation") in (*work_organize.OPERATIONS,*work_people.RESTORE)
        review=data.pop("review",None) if planning else None
        if review is not None:
            check(type(review) is str and len(review)==64 and all(c in "0123456789abcdef" for c in review),"stale_snapshot")
            request=request or "review."+digest(review)[:32]
        check(request is None or key(request), "request_id")
        with self.store.lock:
            self._reconcile()
            with catalog(self.store) as db:
                who = resolve(db, handle)
                mode, revision = _mode(db)
                signature = digest([tool, data, who.job])
                nonce = attempt.begin(db, who.sid, signature, request)
                request = attempt.number
                replay = db.execute("SELECT ref FROM decisions WHERE action=?", ("retry."+nonce,)).fetchone()
                if attempt.recovered:
                    check(replay, "integrity")
                if replay:
                    previous = loads(replay[0])
                    check(previous["signature"] == signature, "request_conflict")
                    previous["rid"] = drafts.current(db, previous["rid"], who)
                    row = db.execute("SELECT state,stamp FROM requests WHERE id=? AND sid=? AND job=?",
                                     (previous["rid"], who.sid,who.job)).fetchone()
                    check(row and row[0] in ("pending", "saved", "rejected", "cancelled"), "integrity")
                    if tool=="remember" and row[0] in ("saved","pending"):
                        versions=drafts.history(db,previous["rid"],row[1],include=True)
                        if versions:
                            data=versions[-1]["data"]
                    return self._contact_result(self._receipt(previous["rid"], row[0], data),data,who)
            if tool=="update_memory" and data.get("operation")=="progress":
                with catalog(self.store) as db:
                    folded=task_drafts.pending(db,who,data,mode)
                if folded:
                    return self._amend(who,handle,folded,(nonce,signature) if request else None,fold=True)
            if tool=="update_memory" and data.get("operation")=="draft":
                return self._amend(who,handle,data,(nonce,signature) if request else None)
            if tool == "forget" and data.get("pending_only") is True:
                _arguments(tool, data)
                rid = data["target"]
                with catalog(self.store, write=True) as db:
                    _cancel_pending(db, who, rid)
                    if request:
                        _audit(db, "retry."+nonce, canonical(dict(rid=rid, signature=signature)))
                return dict(status="cancelled", id=rid)
            now = datetime.now(UTC)
            data=work_progress.freeze_days(data,now)
            proposed=None
            if planning:
                # 两次工具调用共用稳定预览号，原件和业务状态一变就必须重新核对。
                nonce_for_review=review[:32] if review else secrets.token_hex(16)
                proposed=nonce_for_review if organizing else Route(who.sid,who.job,"work",who.name).identifier(nonce_for_review)
            rid,route,changes,head,book=_package(self.engine,who,tool,data,now,proposed,current=handle)
            if planning:
                signature_for_review=digest([rid,who.sid,data,head,book.guard(),book.preview])[:32]
                seen=nonce_for_review+signature_for_review
                if not review:
                    return dict(status="preview",review=seen,impact=book.preview,
                                hint="尚未写入。请核对归属和影响，符合原意时用相同参数加 review 提交。")
                check(seen==review,"stale_snapshot")
            draft=dict(data)
            if book.guard():
                draft["_guard"]=book.guard()
            if book.choices:
                draft["_choices"]=book.choices
            actor = "automatic" if mode == "full" and not book.choices else None
            state = "publishing" if actor else "pending"
            with catalog(self.store, write=True) as db:
                db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (rid, who.sid, who.job, route.area, tool, data.get("target"), canonical(draft),
                            state, actor, now.isoformat(), digest([rid, draft]), revision))
                if actor:
                    _stage(db,rid,who,book,changes,data,actor,now)
                _audit(db, "retry."+nonce, canonical(dict(rid=rid, signature=signature)))
                if attempt.marker:
                    _audit(db, attempt.marker, request)
            try:
                if actor and changes:
                    self._publish(rid, changes, head, now)
                result=self._contact_result(self._receipt(rid, "saved" if actor else "pending", data),data,who)
            except Rejected:
                raise
            except _SUBMISSION_ERRORS:
                receipt = self._interrupted_receipt(rid, digest([rid, draft]), single=True)
                if receipt is None:
                    raise
                if attempt.marker:
                    receipt["verify"] = True
                    receipt.setdefault("hint", "已核对本次申请。请保留回执，无需重新提交。")
                return receipt
            if book.choices:
                result.update(choices=book.choices,hint="有同名事项。这份申请尚未保存，持有人可在待我批准中点选。")
            return result

    def _amend(self,who,handle,data,retry,*,fold=False):
        """功能名：修订原聊天的普通待批项。适用条件：已绑定会话，当前请求已校验重试信息。
        子功能：复用完整申请校验并绑定原号、范围、依赖和可见版本，原位保存并记下审计事件。
        不适用条件：切换完全访问后仍不追批原申请，不改正式原件，不允许修改人格候选。
        """
        rid=data.get("target")
        with catalog(self.store) as db:
            action,area,old,updated,created=drafts.change(db,rid,who,data)
        _bound_request(who,area,rid)
        destination = None
        if "area" in data["changes"] and updated["area"] != area:
            check(action == "remember" and updated.get("part","diary") in ("diary","library","contacts","plan"),
                  "draft_fields")
            destination = Route(who.sid,who.job,updated["area"],who.name).identifier()
        if old.get("operation") in work_revision.OPERATIONS:
            check(old.get("items")==updated.get("items"),"draft_fields")
        if old.get("part") in work_people.PARTS or old.get("operation") in work_people.RESTORE:
            check(all(old.get(k)==updated.get(k) for k in ("part","person","left","right","into","items")),"draft_fields")
        now=datetime.now(UTC)
        if fold:
            _,_,_,_,before=_package(self.engine,who,action,drafts.public(old),now,rid,current=handle)
            check(before.guard()==old.get("_guard"),"stale_snapshot")
        if "pieces" in updated and "pieces" not in data["changes"]:
            updated=work_progress.freeze_days(updated,datetime.fromisoformat(created))
        updated=work_progress.freeze_days(updated,now)
        _,route,_,_,book=_package(self.engine,who,action,updated,now,destination or rid,current=handle)
        check(route.area == (updated["area"] if destination else area),"draft_fields")
        if book.guard():
            updated["_guard"]=book.guard()
        if book.choices:
            updated["_choices"]=book.choices
        if fold:
            with catalog(self.store) as db:
                task_drafts.append(old,updated,task_drafts.retained(db,rid,data["version"],created))
        elif old.get("_steps") and book.receipt.get("task_id"):
            updated["_steps"]=old["_steps"]
        with catalog(self.store,write=True) as db:
            version,seq=drafts.save(db,rid,old,data["version"],created,updated,now,destination=destination)
            rid = destination or rid
            _audit(db,"draft_edit",canonical(dict(request=rid,version=version,number=seq)))
            if retry:
                nonce,signature=retry
                _audit(db,"retry."+nonce,canonical(dict(rid=rid,signature=signature)))
        return self._receipt(rid,"pending",dict(operation="draft"))

    def _status(self, data: dict) -> dict:
        """功能名：查看开关、当前工作或单笔回执。适用条件：持有实例锁，核对工作须交回本聊天的会话值。
        子功能：有会话值只回工作名与标记，另给编号才查单笔，暂停均不查，未知或别人的编号同样返回未知。
        不适用条件：不能列举待办、查正文、代作裁决或通过查询触发写入。
        """
        data=dict(data)
        include=data.pop("include_draft",False)
        check(type(include) is bool and (not include or ("receipt" in data or "request_id" in data)),"arguments")
        with catalog(self.store) as db:
            paused, enabled, _ = _settings(db)
            result = dict(mode=_mode(db)[0], persona=self.store.scope.owner, paused=paused)
            if not data:
                return result
            if set(data) == {"conversation"}:
                if paused:
                    return result
                who = resolve(db, data["conversation"])
                role = work_scene.resolve(db, who.sid)
                if role["revision"]:
                    result["work_role"] = role
                return dict(result, task=who.name, chat_code=chat_code(who.sid))
            check(set(data) in ({"conversation", "receipt"}, {"conversation", "request_id"})
                  and key(data.get("receipt", data.get("request_id"))), "arguments")
            if paused:
                return dict(result, receipt={"status": "paused"})
            who = resolve(db, data["conversation"])
            unknown = dict(result, receipt={"status": "unknown"})
            rid = data.get("receipt")
            if rid is None:
                nonce = digest([who.sid, data["request_id"]])
                previous = db.execute("SELECT ref FROM decisions WHERE action=?", ("retry."+nonce,)).fetchone()
                if previous is None:
                    return unknown
                rid = loads(previous[0])["rid"]
                check(key(rid), "integrity")
            rid = drafts.current(db,rid,who)
            if rid.startswith("growth."):
                return dict(result, receipt=profiles.growth_receipt(db, who, rid))
            row = db.execute("SELECT state,action,area FROM requests WHERE id=? AND sid=? AND job=?",
                             (rid, who.sid, who.job)).fetchone()
            if not row:
                return unknown
            state, action, area = row
            _bound_request(who, area, rid)
            check(action in WRITES and state in ("pending", "publishing", "saved", "rejected", "cancelled"), "integrity")
        receipt = dict(id=rid, status=state, action=action, can_cancel=state == "pending")
        if include:
            with catalog(self.store) as db:
                detail=drafts.inspect(db,rid,include=True)
                check(not contains_handle(db,canonical(detail),current=data["conversation"]),"private_value")
                receipt.update(detail)
        if state=="saved":
            with catalog(self.store) as db:
                extra=work_receipt(db,rid)
            if "contacts" not in enabled:
                extra.pop("person_id",None)
            receipt.update(extra)
        if state == "saved" and action == "remember" and "contacts" in enabled and not (receipt.get("matter_id") or receipt.get("entry_id")):
            card = self._saved_card(rid)
            if card is not None:
                receipt["person_id"] = card
        return dict(result, receipt=receipt)

    def _saved_card(self, rid: str) -> str | None:
        """功能名：核对一笔新增申请是否建立人物卡。适用条件：已按归属查到保存成功的回执。
        子功能：在原提交中取独立人物编号，普通笔记与联系人记录无卡号。
        不适用条件：不按姓名猜测，不读取其他人的申请，不交付姓名、编辑字段或正文。
        """
        log = self.store.read()
        entry = log.lookup(rid)
        check(entry["status"] == "committed", "integrity")
        changes = log.commits[entry["revision"] - 1].changes
        check(len(changes) == 1 and changes[0].note is not None, "integrity")
        note = changes[0].note
        return note.id if note.kind == "person" and note.role == "control" else None

    def _receipt(self, rid, state, data):
        """功能名：标明提交类别并区分申请编号和人物卡编号。适用条件：申请或同载荷重试已验证。
        子功能：联系人功能开启时从已保存的提交取真实卡号，停用后重试只给原申请结果。不适用条件：不以题名猜测卡片或返回草稿。
        """
        result = dict(status=state, id=rid)
        if state=="pending" and data.get("operation")=="draft":
            with catalog(self.store) as db:
                detail=drafts.inspect(db,rid)
                stored = db.execute("SELECT draft FROM requests WHERE id=?", (rid,)).fetchone()
                choices = loads(stored[0]).get("_choices")
                linked = drafts.moved(db,rid)
            if choices:
                result.update(choices=choices,hint="有多个同名事项，请持有人在这张申请上点选。仍待批准。")
            elif linked:
                result.update(hint="已纠正存放位置，仍待批准。只有最终版本需要批准一次。")
            result.update(version=detail["version"],number=len(detail["history"]))
        if state=="saved":
            with catalog(self.store) as db:
                result.update(work_receipt(db,rid))
            if "contacts" not in self.engine.registry.readers:
                result.pop("person_id", None)
        if data.get("part") in ("contacts", "person", "plan", *work_people.PARTS):
            result["part"] = data["part"]
        if state == "saved" and data.get("part") == "person" and "contacts" in self.engine.registry.readers:
            card = self._saved_card(rid)
            check(card is not None, "integrity")
            result["person_id"] = card
        return result

    def _publish(self, rid, changes, head, now):
        """功能名：发布已核对的一笔变更。适用条件：外层锁等待账本和回执两步完成。
        子功能：由原引擎校验版本和令牌，成功后清除草稿副本。不适用条件：不捕获中断冒充成功。
        """
        try:
            self.engine.submit(changes, expected=head, token=rid, known=now)
        finally:
            self._reconcile()
        if "contacts" in self.engine.registry.readers:
            portrait_index.schedule(self, changes=changes)

    def decide(self, rid: str, stamp: str, accept: bool, edits: dict | None = None,choice=None,*,context=None) -> dict:
        """功能名：本机批准或拒绝一项确定的草稿。适用条件：人类看到完整变更及对应摘要。
        子功能：比对申请、归属、依据和版本，仅能改题文或卡片的姓名、备注、别名，重试返回已有状态。
        不适用条件：不可借审批替换目标、来源、权限或另一工作身份。
        """
        check(key(rid) and type(accept) is bool, "arguments")
        with self.store.lock:
            self._reconcile()
            with catalog(self.store, write=True) as db:
                check(not _settings(db)[0], "paused")
                row = db.execute("SELECT state,stamp,sid,job,action,draft,created FROM requests WHERE id=?", (rid,)).fetchone()
                check(row and row[1] == stamp, "stale_snapshot")
                state, _, sid, job, action, draft, created = row
                if state != "pending":
                    return dict(id=rid, status=state)
                if not accept:
                    db.execute("UPDATE requests SET state='rejected',actor='human',draft=NULL WHERE id=?", (rid,))
                    _audit(db, "reject", rid)
                    return dict(id=rid, status="rejected")
                current = db.execute("SELECT j.name,c.reason FROM requests r JOIN jobs j ON j.id=r.job "
                                     "JOIN conversations c ON" + _REVIEW_JOIN + "WHERE r.id=?", (rid,)).fetchone()
                check(current, "stale_snapshot")
                history = drafts.history(db,rid,stamp) if "_previous" in loads(draft) else []
                check("_previous" not in loads(draft) or history,"integrity")
            data = loads(draft)
            check(stamp == digest([rid, data]), "integrity")
            matter = action == "remember" and data.get("part") == "matter"
            if context is not None:
                check(isinstance(context,str),"arguments")
                cards = self._cards(only=rid)
                check(len(cards)==1 and cards[0]["context"]==context and
                      cards[0]["stamp"]==stamp and not cards[0]["inactive"] and not cards[0]["unavailable"],
                      "stale_snapshot")
                valid_choices = {row["id"] for row in cards[0].get("choices",())}
                check((choice is None and not valid_choices) or
                      isinstance(choice,str) and choice in valid_choices, "matter_ambiguous")
            guard=data.pop("_guard",None)
            proposed_at = history[-1]["at"] if history else created
            data=work_progress.freeze_days(drafts.public(data),datetime.fromisoformat(proposed_at))
            if edits is not None:
                allowed = {"name", "caption", "aliases"} if data.get("part") == "person" else {"title", "content"}
                check(type(edits) is dict and edits.keys() <= allowed and action != "forget", "arguments")
                data.update(edits)
            now = datetime.now(UTC)
            who = Context(sid, job, current[0], current[1])
            self._sync()
            if matter:
                check(edits is None and (context is not None or choice is None), "stale_snapshot")
            _, _, changes, head,book = _package(self.engine, who, action, data, now, rid,
                                                approval=choice if matter else None)
            if not matter or context is None:
                check(guard==book.guard(),"stale_snapshot")
            if matter:
                check(not book.receipt.get("reused") or context is not None and choice,"stale_snapshot")
            elif book.choices:
                check(choice and choice in [x["id"] for x in book.choices],"matter_ambiguous")
                _,_,changes,head,book=_package(self.engine,who,action,data,now,rid,approval=choice)
                check(not book.choices,"matter_ambiguous")
            else:
                check(choice is None,"stale_snapshot")
            task_drafts.confirm(book,loads(draft))
            with catalog(self.store, write=True) as db:
                db.execute("UPDATE requests SET state='publishing',actor=? WHERE id=?",
                           ("edited" if edits else "approved", rid))
                if edits:
                    drafts.approving(db,rid,stamp,draft,edits,now)
                _stage(db,rid,who,book,changes,data,"edited" if edits else "approved",now)
            if changes:
                self._publish(rid, changes, head, now)
            result=self._receipt(rid, "saved", data) if book.edits or data.get("part") in ("person", "plan") else dict(status="saved", id=rid)
            return self._contact_result(result,data,who)

    def _interrupted_receipt(self, rid: str, stamp: str, *, single=False) -> dict | None:
        """功能名：核实中断项是否生效。适用条件：原提交已登记或本机批量审批遇到存储或回执错误。
        子功能：同一锁下核对提交与原申请版本，返回已知终态或待核对。单笔尚未交给引擎时返回空，保留中断。
        不适用条件：不可重新批准或猜测未提交。
        """
        try:
            with self.store.lock:
                if single:
                    with catalog(self.store) as db:
                        prior = db.execute("SELECT state FROM requests WHERE id=? AND stamp=?", (rid, stamp)).fetchone()
                    # 尚无提交凭证，且发布程序未完成核对。保留处理中，不能借本次查询提前退回待批。
                    if prior and prior[0] == "publishing" and self.store.read().lookup(rid)["status"] != "committed":
                        return None
                self._reconcile()
                with catalog(self.store) as db:
                    row = db.execute("SELECT state FROM requests WHERE id=? AND stamp=?", (rid, stamp)).fetchone()
                if row and row[0] in ("saved", "rejected", "cancelled", "pending"):
                    return dict(id=rid, status=row[0])
        except _SUBMISSION_ERRORS:
            pass
        return dict(id=rid, status="unknown", hint="暂时无法核对这次保存，请用原申请查询，勿重复提交。")

    def batch(self, items: list, accept: bool) -> list:
        """功能名：集中处理勾选项。适用条件：非空的本机明确选择。
        子功能：逐项复核独立提交，保留失败原因及未处理项目。不适用条件：不宣称跨项原子提交。
        """
        check(type(items) is list and 0 < len(items) <= 100 and type(accept) is bool, "selection")
        check(all(type(item) is dict and key(item.get("id")) and type(item.get("stamp")) is str
                  for item in items), "selection")
        results = []
        stop = False
        for item in items:
            if stop:
                results.append(dict(id=item["id"], status="unprocessed"))
                continue
            try:
                results.append(self.decide(item["id"], item["stamp"], accept, item.get("edits"),item.get("choice"),
                                           context=item.get("context")))
            except Rejected as exc:
                stop = str(exc) in ("integrity", "paused", "unauthorized", "revoked", "authority")
                if str(exc) == "integrity":
                    results.append(self._interrupted_receipt(item["id"], item["stamp"]))
                else:
                    results.append(dict(id=item["id"], status="blocked", reason=str(exc)))
            except _SUBMISSION_ERRORS:
                results.append(self._interrupted_receipt(item["id"], item["stamp"]))
                stop = True
        return results

    def contact_index(self,index):
        """功能名：为关系网取得当前人物归属。适用条件：当前工作台打开关系、经历和图谱。
        子功能：读已生效的合并与逐项调整。不适用条件：不改写历史视图。
        """
        with catalog(self.store) as db:
            book=Versions.read(db)
        return work_people.ContactRows(index,book)

    def contact_count(self, view) -> int | None:
        """功能名：单独核对附加统计。适用条件：人类工作台已经核验当前范围。
        子功能：任一统计步骤异常显示暂不可用。不适用条件：不可用并不表示联系人为空。
        """
        try:
            return self._count_profiles(view)
        except portrait_index.FAILURES:
            return None

    def _count_profiles(self, view) -> int | None:
        """功能名：按本机当前范围统计档案。适用条件：工作台当前页且联系人已启用。
        子功能：从同一快照计算档案数，省去条目、关系与详情展开，整理失败留空。不适用条件：不供会话复用或据此判权。
        """
        from .plugins.portraits import Portraits

        with self.store.lock:
            log = self.store.read()
            if log.head != view.head:
                return None
            with catalog(self.store) as db:
                paused, enabled, _ = _settings(db)
                if paused or "contacts" not in enabled:
                    return None
                book = Versions.read(db)
            directory = Directory(view, routes(self.store, log), None, book)
            try:
                # 缓存只含本机统计，任何版本、归属或当前可用范围发生变化都重新计算。
                token = (view.head, enabled, tuple((k, v[-1]["version"]) for k, v in book.history.items()),
                         tuple((i, row.note.id, directory.valid(i), directory.assigned[i])
                               for i, row in directory.live.items()), tuple(directory.people))
                if self._home_count is None or token != self._home_count[0]:
                    scan = portrait_index.Scan(self.store, portrait_names)
                    count = len(Portraits(work_people.People(directory), scanner=scan).cards)
                    self._home_count = (token, count)
                return self._home_count[1]
            except portrait_index.FAILURES:
                return None

    def desk_search(self, view):
        """功能名：取得工作台当前检索范围。适用条件：持有人已选定实例和当前版本。
        子功能：同一把锁内核对原件与业务版本。不适用条件：不供助手跨聊天查询。
        """
        with self.store.lock:
            log = self.store.read()
            check(log.head == view.head, "stale_snapshot")
            assigned = routes(self.store, log)
            with catalog(self.store) as db:
                book = Versions.read(db)
            return work_search.studio(view, assigned, book)

    def share_labels(self, view, assigned, book, now):
        """功能名：在原库核对可分享记录的现行名称。适用条件：已锁定本次人类预览或提交。
        子功能：从同一目录及日历取得类别和状态。不适用条件：只返回显示字段，不能批准或跨人格调阅。
        """
        directory = Directory(view, assigned, None, book)
        agenda = work_tasks.Agenda(directory, now)
        return {
            row.note.id: dict(title=directory.summary(i)["title"],
                              **work_sharing.describe(row.note, agenda.cards.get(i)))
            for i, row in directory.live.items()
            if directory.valid(i) and row.note.part in ("library", "diary", "contacts", "self", "plan")
        }

    def schedule_at(self,now,*,shared=False):
        """功能名：读取当前可执行的安排投影。适用条件：已验证设置，持有实例锁。
        子功能：用原生排期、任务、承诺和资料可用性组成同一份清单。不适用条件：不读取或批准待审草稿。
        """
        view=self.engine.snapshot(Horizon(now,now))
        with catalog(self.store) as db:
            book=Versions.read(db)
        reader=Context("","","","shared") if shared else None
        return work_tasks.Agenda(Directory(view,routes(self.store,self.store.read()),reader,book),now)

    def _agenda_page(self,data):
        """功能名：读取工作台任务页最新状态。适用条件：本机工作台初次进入或到时复核。
        子功能：交付实际分组、当前时钟、变更摘要和通知状态。不适用条件：不启动后台或替用户改任务。
        """
        check(set(data)<={"since"},"arguments")
        with self.store.lock:
            self._sync()
            now=datetime.now(UTC)
            agenda=self.schedule_at(now)
            result=agenda.query(dict(kind="plans",limit="local"))
            for row in result["items"]:
                row["bucket"]=work_clock.bucket(row,now)
            result.update(notifications=notifications.status(self.store))
            stamp=digest(result)
            if data.get("since")==stamp:
                return dict(stamp=stamp)
            return dict(result,stamp=stamp)

    def _tracked_save(self, channel, data):
        """功能名：把本机按钮与正式保存绑定。适用条件：已经登记本次操作和所见版本。
        子功能：同锁核验，重放只交付已知结果，明确拒绝时保留上次输入。不适用条件：不把超时当成失败。
        """
        body=dict(data)
        transfer=body.pop("_send")
        rid=_save_id(channel,body)
        with self.store.lock:
            self._sync()
            self._reconcile()
            with catalog(self.store) as db:
                done=desk_receipts.authorize(db,transfer,channel,body,_save_policy(db),rid)
            if done:
                return done
            # 表单定位仅用于恢复，已随本次请求校验，不是业务参数。
            body.pop("_anchor", None)
            try:
                if channel=="organize":
                    saved=self._organize(body,tracked=True)
                    check(saved["status"]=="saved","stale_snapshot")
                else:
                    saved=self._desk_entry(body,person=channel=="contact",tracked=True)
                return saved
            except Rejected as exc:
                with catalog(self.store,write=True) as db:
                    desk_receipts.failed(db,transfer,rid,str(exc))
                raise

    def _desk_entry(self, data, *, person=False, tracked=False):
        """功能名：持有人保存任务或人物变动。适用条件：当前工作台、有效版本和主动操作。
        子功能：新建、调整或作废，原生条目和业务记录同批对账，重试按本次按钮标记返回原回执。不适用条件：不批准待批、不修改人格。
        """
        check(key(data.get("token")) and len(data["token"])<=60,"arguments")
        check(person or type(data.get("plan")) is dict,"plan_fields")
        stamp=digest([data, "contact"]) if person else digest(data)
        rid="desk."+data["token"]
        with self.store.lock:
            self._sync()
            self._reconcile()
            with catalog(self.store) as db:
                if not tracked:
                    desk_receipts.untracked(db,rid)
                saved=work_receipt(db,rid)
                if saved:
                    check(saved.get("submission")==stamp,"request_conflict")
                    return dict(status="saved",**saved)
                check(not contains_handle(db,canonical(data)),"private_value")
                book=Versions.read(db)
            now=datetime.now(UTC)
            view=self.engine.snapshot(Horizon(now,now))
            d=Directory(view,routes(self.store,self.store.read()),None,book)
            params={k:v for k,v in data.items() if k!="token"}
            if "reason" in params: check(text(params["reason"],512),"reason")
            route=Route("","","common","本机记录")
            if person:
                check("contacts" in self.engine.registry.readers,"disabled")
                people=work_people_change.Changes(d,rid,route)
                if portrait_changes.handles(book,params):
                    changes=portrait_changes.Adjustment(d,rid,route).apply(params)
                elif params.get("part")=="person":
                    values={k:v for k,v in params.items() if k not in ("reason","basis","occasion")}
                    changes=people.new_card(params,_arguments("remember",values))
                elif params.get("part") in work_people.PARTS:
                    changes=people.attach(params)
                else:
                    check(params.get("operation") in (*work_people.EDITS,*work_people.WITHDRAW),"arguments")
                    changes=people.edit(params)
            else:
                params=work_progress.dated(params,now)
                changes=work_progress.local(d,now,rid,params,route)
            book.receipt["submission"]=stamp
            with catalog(self.store,write=True) as db:
                book.stage(db,rid,"","human",now,params.get("reason","持有人维护人物" if person else "持有人管理任务"),
                           tracked=tracked)
                if not changes:
                    finish(db,rid,True)
            if changes: self._publish(rid,changes,view.head,now)
            return dict(status="saved",**book.receipt)

    def current_plans(self,action,result,now):
        """功能名：对齐当前原生工作台。适用条件：按快照读完日历或工作记忆。
        子功能：同锁取任务状态、改名和已取消项目。不适用条件：不重写过往日历。
        """
        self._sync()
        view=self.engine.snapshot(Horizon(now,now))
        with catalog(self.store) as db:
            book=Versions.read(db)
        d=Directory(view,routes(self.store,self.store.read()),None,book)
        return work_tasks.retain(work_tasks.Agenda(d,now),action,result)

    def _organize(self,data,*,tracked=False):
        """功能名：在本机预览与确认事项整理。适用条件：持有人从工作台点选事项或原件。
        子功能：与工具入口使用同一归属、影响与版本核对。按核对过的请求一次保存，可重复取得结果。
        不适用条件：不为本机创建助手身份，不授权客户端批准记忆或操作人格。
        """
        check({"change"}<=data.keys()<={"change","review","confirmed"} and type(data["change"]) is dict,"arguments")
        params=dict(data["change"])
        op=params.get("operation")
        correcting=op in work_revision.OPERATIONS or op=='verify_local'
        check(correcting or op in (*work_organize.OPERATIONS,*work_people.RESTORE,"rename","create","protect_local"),"arguments")
        review=data.get("review")
        check((review is None and set(data)=={"change"}) or
              (data.get("confirmed") is True and type(review) is str and len(review)==64 and
               all(c in "0123456789abcdef" for c in review)),"stale_snapshot")
        nonce=review[:32] if review else secrets.token_hex(16)
        rid=("desk.review." if correcting else "organize.")+nonce
        changes=()
        with self.store.lock:
            self._sync()
            self._reconcile()
            check({"diary","contacts","library"}<=set(self.engine.registry.readers),"dependency_unknown")
            now=datetime.now(UTC)
            view=self.engine.snapshot(Horizon(now,now))
            assigned=routes(self.store,self.store.read())
            with catalog(self.store) as db:
                check(not contains_handle(db,canonical(params)),"private_value")
                if review and not tracked:
                    desk_receipts.untracked(db,rid)
                token=digest([review,params,self.store.scope.owner])
                if correcting:
                    previous=work_receipt(db,rid)
                    if previous:
                        check(previous["submission"]==token,"stale_snapshot")
                        return dict(status="saved",id=rid,**previous)
                done=db.execute("SELECT ref FROM decisions WHERE action=?",("desktop."+rid,)).fetchone()
                if done:
                    check(done[0]==token,"stale_snapshot")
                    return dict(status="saved",id=rid,**work_receipt(db,rid))
                book=Versions.read(db)
            d=Directory(view,assigned,None,book)
            if correcting:
                check("plan" not in params and type(params.get("pieces",[])) is list and all(
                    type(p) is dict and "plan" not in p for p in params.get("pieces",[])),"correction_fields")
                route=assigned[work_revision.original(d,params)]
                revision=work_revision.Revision(d,rid,route,now)
                changes=revision.verify_local(params) if op=='verify_local' else revision.apply(params)
                book.receipt.update(submission=token)
            elif op == "protect_local":
                work_protection.mark(d, params)
            elif op in work_people.RESTORE:
                check(text(params.get("reason"),512),"reason")
                matching=portrait_changes.Adjustment if portrait_changes.handles(book,params) else work_match.Match
                matching(d,rid,Route("","","common","本机记录")).apply(params)
            elif op in ("create","rename"):
                if op=="create":
                    params.pop("operation")
                    params["part"]="matter"
                d.matter_change("remember" if op=="create" else "update_memory",params,rid)
            else:
                try:
                    work_organize.Organizer(d,rid).apply(params)
                except work_organize.Dependencies as exc:
                    return dict(status="dependencies",related=exc.related)
            if changes:
                enforce(book, self.store.read(), changes)
            stamp=nonce+digest([rid,self.store.scope.owner,view.head,book.guard(),book.preview,params])[:32]
            if not review:
                return dict(status="preview",review=stamp,impact=book.preview)
            check(review==stamp,"stale_snapshot")
            with catalog(self.store,write=True) as db:
                book.stage(db,rid,"","human",now,params.get("reason","持有人整理事项"),tracked=tracked)
                if not changes:
                    finish(db,rid,True)
                    _audit(db,"desktop."+rid,token)
            if changes:
                self._publish(rid,changes,view.head,now)
            return dict(status="saved",id=rid,**book.receipt)

    def paused_view(self, data):
        """功能名：只读浏览当前暂停的实例。适用条件：持有人工作台已校验来源和配置。
        子功能：在同一快照内按页取已确认人格、现有原件或待批文字，无确认值和编辑入口。
        不适用条件：不提供给助手，不提前审批、对账或生成联想。
        """
        check(type(data) is dict and data.keys() <= {"offset", "query", "tab"}, "arguments")
        tab, start, query = data.get("tab", "records"), data.get("offset", 0), data.get("query", "")
        check(tab in ("records", "people", "pending", "profile") and type(start) is int and start >= 0
              and type(query) is str and len(query) <= 128, "arguments")
        with self.store.lock:
            paused, names, _ = self.settings()
            check(paused, "stale_settings")
            rows = []
            with catalog(self.store) as db:
                if tab == "profile":
                    active = profiles.current(Versions.read(db), self.store.scope.owner)
                    rows.append(dict(title="当前人格", content=active["prompt"] if active["confirmed"]
                                     else "尚未确认自定义人格"))
                if tab == "pending":
                    for rid, stamp, raw, action in db.execute(
                        "SELECT id,stamp,draft,action FROM requests WHERE state='pending' ORDER BY created DESC"
                    ):
                        original = loads(raw)
                        check(digest([rid, original]) == stamp, "integrity")
                        row = drafts.public(original)
                        title = row.get("title") or row.get("name") or {
                            "remember":"新增", "update_memory":"修订", "forget":"撤回", "reflect":"提炼"
                        }.get(action, "申请")
                        fields = [row.get(k) for k in ("content", "caption", "statement", "topic", "reason")]
                        rows.append(dict(title=title, content="\n".join(v for v in fields if v) or "等待恢复后核对"))
            if tab == "people" and "contacts" in names:
                local=Engine(self.store,self.store.scope,builtins("related",_whole_words=True).subset(names))
                visible=_directory(local,None,dict(kind="people",limit="local"))
                rows=[dict(title=c["name"],content=" · ".join(filter(None,(c["caption"],"、".join(c["aliases"]),str(c["count"])+" 条关联")))) for c in visible["items"]]
            if tab == "records":
                now = datetime.now(UTC)
                view = self.engine.snapshot(Horizon(now, now))
                rows = [dict(title=n.title, content=n.body) for i, n in reversed(list(view.live.items()))
                        if n.part in names and not view.editions[i].archived and n.role == "normal"]
            phrase = query.strip().casefold()
            if phrase:
                rows = [r for r in rows if phrase in (r["title"] + "\n" + r["content"]).casefold()]
            return dict(items=rows[start:start+20], total=len(rows), offset=start)

    def local(self, command: str, data: dict):
        """功能名：处理本机工作台操作。适用条件：已核验来源和工作台会话标记。
        子功能：分派开关、待批查询、审批、会话停用、身份修正和本机助手接入。不适用条件：不接受任意方法、路径或启动命令。
        """
        check(type(data) is dict, "arguments")
        if (command not in ("profile", "dashboard", "pending", "draft_history")
                and not (command == "assistant" and data.get("action") in ("status", "disconnect"))):
            check(not self.settings()[0], "paused")
        if command in ("profile","profile_preview","profile_confirm","profile_decline"):
            return self._profile(command,data)
        if command=="draft_history" and set(data)=={"id"} and key(data["id"]):
            with catalog(self.store) as db:
                return drafts.inspect(db,drafts.current(db,data["id"]),holder=True)
        if command == "dashboard" and not data:
            return self.dashboard()
        if command == "pending" and data.keys() <= {"since","known"}:
            return self.pending(**data)
        if command=="six":
            return self._six(data)
        if command=="agenda":
            return self._agenda_page(data)
        if command=="notifications":
            with self.store.lock:
                self._sync()
                return notifications.change(self.store,data) if data else notifications.status(self.store)
        if command in ("save_status","save_begin","save_discard"):
            with self.store.lock:
                self._sync()
                with catalog(self.store,write=command!="save_status") as db:
                    policy=_save_policy(db)
                    if command=="save_status":
                        return desk_receipts.status(db,data,policy)
                    if command=="save_discard":
                        return desk_receipts.discard(db,data,policy)
                    rid=_save_id(data.get("channel"),data.get("body"))
                    return desk_receipts.begin(db,data,policy,rid)
        if command in ("task","contact","organize") and "_send" in data:
            return self._tracked_save(command,data)
        if command=="task":
            return self._desk_entry(data)
        if command=="contact":
            return self._desk_entry(data,person=True)
        if command=="organize":
            return self._organize(data)
        if command=="directory":
            with self.store.lock:
                self._sync()
                if data=={"kind":"portrait_stamp"}:
                    return dict(stamp=portrait_index.stamp(self.store))
                return self._browse(None,data)
        if command == "work_index" and set(data) == {"head"}:
            with self.store.lock:
                log = self.store.read()
                check(log.head == data["head"], "stale_snapshot")
                assigned=routes(self.store,log)
                with catalog(self.store) as db:
                    names=_work_labels(db)
                return {
                    rid: dict(job=route.job or "desktop",name=names.get(route.job,route.name),area=route.area,
                              marker=route.marker(),actor=route.actor,
                              origin=route.original_job or None,
                              author=names.get(route.original_job,route.creator or route.name)
                                  if route.original_job else names.get(route.job,route.name))
                    for rid,route in assigned.items()
                }
        if command == "switch":
            return self.switch(**data)
        if command == "batch":
            return self.batch(**data)
        if command == "correct_role" and set(data) == {"sid", "role", "expected"}:
            with self.store.lock:
                self._sync()
                return work_scene.correct(self.store, **data)
        if command == "revoke" and set(data) == {"sid", "expected"}:
            revoke(self.store, **data)
            return {"status": "revoked"}
        if command == "correct":
            correct_job(self.store, **data)
            return {"status": "corrected"}
        if command == "assistant":
            root=self.store.path.parent
            if data.get("action") in ("connect", "repair", "switch", "check", "associate"):
                # 旧窗口不能在迁移冻结、目录移交或回退后重新接入。
                with self.store.lock:
                    from .adapters.persona_registry import bind
                    bind(self.store, track=False)
            if data.get("action") in ("associate", "silence"):
                from .adapters import codex_approval
                return codex_approval.request(root, data)
            from .adapters.repair import feedback, check_current, ERRORS
            repair_note = None
            if data.get("action") == "check":
                check(set(data) == {"host", "action"} and data["host"] in ("dsh", "codex"), "arguments")
                check(not self.settings()[0], "paused")
                try:
                    if check_current(root, data["host"]):
                        repair_note = "restored"
                except ERRORS:
                    repair_note = "recheck"
                data = dict(data, action="status")
            result=setup(root, data, recheck=feedback)
            if repair_note:
                result["repair_note"] = repair_note
            for item in result.get("choices", [result]):
                seen = item.pop("seen_version", None)
                if item.get("phase") in ("answered", "listed") and seen != self.profile_version():
                    item["phase"] = "restart"
                    item.pop("responded", None)
            if data.get("host")=="codex" and data.get("action")!="status" and result["state"] in ("ready","available"):
                with catalog(self.store,write=True) as db:
                    _audit(db,"codex_link",codex_key(root) if result["state"]=="ready" else "")
            return result
        if command == "config" and set(data) == {"style"}:
            return {"text": configuration(self.store.path.parent, data["style"])}
        raise Rejected("operation")

    def pending(self, since: str | None = None, *, known=None) -> dict:
        """功能名：刷新本机待批列表。适用条件：工作台已检查会话、配置和暂停状态。
        子功能：侧栏只计数，列表核对编号、草稿、会话和所引用的现行原文与依据，内容变化才下发。
        不适用条件：不按时间或数量推测内容相同，不产生批准或修改权限。
        """
        check(since is None or (type(since) is str and len(since) in (0, 64)), "arguments")
        check(known is None or type(known) is list and len(known)<=500 and all(map(key,known)), "arguments")
        with self.store.lock:
            if since == "":
                self._reconcile()
            with catalog(self.store) as db:
                if since is None:
                    return dict(count=db.execute("SELECT COUNT(*) FROM requests WHERE state='pending'").fetchone()[0])
                entries = db.execute(
                    "SELECT r.id,r.stamp,NOT EXISTS(SELECT 1 FROM conversations c WHERE" + _REVIEW_JOIN + "),"
                    "CASE WHEN instr(r.draft,'\"_guard\"')>0 OR instr(r.draft,'\"operation\"')>0 "
                    "OR instr(r.draft,'\"part\":\"matter\"')>0 OR instr(r.draft,'\"matter\":')>0 "
                    "OR instr(r.draft,'\"basis\":')>0 OR instr(r.draft,'\"person\":')>0 "
                    "OR instr(r.draft,'\"left\":')>0 OR instr(r.draft,'\"right\":')>0 "
                    "THEN 'linked' ELSE r.action END "
                    "FROM requests r WHERE state='pending' ORDER BY r.created,r.rowid").fetchall()
            # 单纯新增没有关联原件。计数和此类未变的列表仍无需读取记忆正文。
            cards = self._cards() if any(action != "remember" for _, _, _, action in entries) else None
            context = [card["context"] for card in cards] if cards else []
            version = digest([entries, context])
            result = dict(count=len(entries), version=version)
            if version != since:
                result["pending"] = cards if cards is not None else self._cards() if entries else []
                check(len(result["pending"]) == len(entries), "integrity")
                if known:
                    missed = set(known) - {r["id"] for r in result["pending"]}
                    if missed:
                        with catalog(self.store) as db:
                            slots = ",".join("?" for _ in missed)
                            result["settled"] = dict(db.execute(
                                "SELECT id,state FROM requests WHERE state IN ('cancelled','saved','rejected') "
                                "AND id IN ("+slots+")", tuple(missed)))
            return result

    def _cards(self, view=None, *, only=None) -> list[dict]:
        """功能名：组装待批准的卡片。适用条件：持有同一实例锁，首页或列表读取变更。
        子功能：核验修订记录和实际依赖，单独计算原文、依据和可用状态的摘要。不适用条件：不能用卡片替代批准时的重验。
        """
        with catalog(self.store) as db:
            rows = db.execute("SELECT r.id,r.stamp,j.name,r.area,r.action,r.draft,r.sid,r.job,c.reason,r.created "
                              "FROM requests r JOIN jobs j ON j.id=r.job "
                              "LEFT JOIN conversations c ON" + _REVIEW_JOIN +
                              "WHERE state='pending' AND (? IS NULL OR r.id=?) ORDER BY r.created,r.rowid", (only,only)).fetchall()
            histories={rid:drafts.history(db,rid,stamp,include=True) for rid,stamp,*_ in rows}
        pending = []
        resources = None
        for rid, stamp, name, area, action, raw, sid, job, reason, created in rows:
            original=loads(raw)
            check(digest([rid,original])==stamp and (not original.get("_previous") or histories[rid]),"integrity")
            proposed_at=histories[rid][-1]["at"] if histories[rid] else created
            data=work_progress.freeze_days(drafts.public(original),datetime.fromisoformat(proposed_at))
            refs=data.get("basis",data.get("merge",[]))
            if view is None and ("target" in data or refs):
                now = datetime.now(UTC)
                view = self.engine.snapshot(Horizon(now, now))
            live = view.live if view is not None else {}
            target = data.get("target")
            old = live.get(target)
            before = dict(title=old.title, content=old.body) if old else None
            basis = [dict(id=k, title=live[k].title, content=live[k].body) for k in refs if k in live]
            unavailable = bool(target and (not old or target in view.disputes or view.editions[target].archived
                                          or (action == "update_memory" and not usable(view, target))))
            unavailable = unavailable or any(not usable(view, key) for key in refs)
            matter = action == "remember" and data.get("part") == "matter"
            preview, linked, choices = [], [], []
            valid, block = None, None
            if reason and (original.get("_guard") or data.get("operation") or matter or refs
                           or target or {"matter","person","left","right"} & data.keys()):
                now = datetime.now(UTC)
                who=Context(sid,job,name,reason)
                if {"person","left","right","target","into","matter","parent"} & data.keys():
                    if view is None:
                        view = self.engine.snapshot(Horizon(now, now))
                    if resources is None:
                        with catalog(self.store) as db:
                            snapshot = Versions.read(db)
                        resources = (routes(self.store,self.store.read()), snapshot)
                    assigned, versions = resources
                    directory = Directory(view,assigned,who,versions,cross=data.get("cross",False))
                    linked = _approval_links(directory, data)
                try:
                    _,_,_,_,book=_package(self.engine,who,action,data,now,rid,
                                          approval="options" if matter else None)
                    valid = book.guard()
                    # 人物、事项等目标不是笔记，按各自的实际写入规则复核。
                    unavailable = not matter and valid != original.get("_guard")
                    choices = book.choices
                    preview = list(book.preview)
                    if original.get("_steps"):
                        preview.append("一起保存的前期进展共 "+str(len(original["_steps"]))+" 条，最终状态以本次上报为准。")
                    if unavailable:
                        block = "stale_snapshot"
                except Rejected as error:
                    block = str(error)
                    unavailable=True
            if action!="forget" and "contacts" in self.engine.registry.readers:
                try:
                    preview.extend(portrait_changes.direct_preview(data))
                except portrait_index.FAILURES:
                    preview.append("暂时无法预览联系人。请核对原件，批准后再整理。")
            dependencies = [before,basis,unavailable,preview,choices,linked,valid,block,not reason]
            context=digest(dependencies) if any(dependencies) else ""
            card=dict(id=rid,stamp=stamp,task=name,area=area,action=action,data=data,
                      inactive=not reason,chat_code=chat_code(sid),before=before,sources=basis,
                      unavailable=unavailable,context=context)
            if linked:
                card["linked"] = linked
            if block:
                card["blocked"] = block
            if histories[rid]:
                card["history"]=histories[rid]
                if "request" in histories[rid][0]:
                    card["lineage"]=histories[rid][0]["request"]
            if original.get("_steps"):
                card["steps"]=original["_steps"]
            if choices:
                card["choices"]=choices
            if preview:
                card["preview"]=preview
            pending.append(card)
        return pending

    def restore_queries(self, view, book, enabled):
        """功能名：按持有人可见范围试查隔离副本。适用条件：当前版本、账本与归属已经核对。
        子功能：逐件核对原件与结构化人物依据，抽取至多六条用稳定编号和正文单独查回。
        不适用条件：不启用助手，不借核对绕过停用部件，不对聊天返回隐藏资料。
        """
        assigned = routes(self.store, self.store.read())
        directory = Directory(view, assigned, None, book, cross=True)
        control = {entry.note.id: entry.note for entry in view.controls}
        samples = []
        checked = relations = 0
        for item in directory.query(dict(kind="records", limit="local"))["items"]:
            key = item["edition"]
            if "source" in item:
                note = view.live.get(key)
                check(note and item["source"] == note.source, "backup_invalid")
                if note.part in enabled:
                    samples.append((item["id"], note))
            else:
                note = control.get(key)
                check(note and note.role == "control" and key in assigned, "backup_invalid")
                if item["part"] == "relation" and "contacts" in enabled:
                    relations += 1
            if note.part in enabled:
                checked += 1
        count = min(len(samples), 6)
        for index in range(count):
            ident, note = samples[index * (len(samples) - 1) // max(count - 1, 1)]
            rows = directory.query(dict(kind="records", target=ident, query=note.body[:64]))["items"]
            check(len(rows) == 1 and rows[0]["edition"] == note.id and rows[0]["source"] == note.source,
                  "backup_invalid")
        contacts = []
        if "contacts" in enabled:
            contacts = _directory(self.engine, None, dict(kind="people", limit="local"))["items"]
            for person in contacts:
                if person.get("automatic"):
                    check(person["edition"] in view.live, "backup_invalid")
        return checked, count, len(contacts), relations

    def dashboard(self) -> dict:
        """功能名：取得本机工作与待办。适用条件：仅在已核对来源的工作台。
        子功能：读取真实现行版、原文、依据、聊天标记、匹配原因和操作人。不适用条件：不向 MCP 枚举待办。
        """
        with self.store.lock:
            self._reconcile()
            now = datetime.now(UTC)
            view = self.engine.snapshot(Horizon(now, now))
            assigned = routes(self.store, self.store.read())
            with catalog(self.store) as db:
                mode, rev = _mode(db)
                labels = _work_labels(db)
                jobs = [dict(sid=sid, job=job, name=name, label=labels[job], reason=reason, created=at, chat_code=chat_code(sid),
                             work_role=work_scene.resolve(db, sid))
                        for sid, job, name, reason, at in db.execute(
                            "SELECT c.id,j.id,j.name,c.reason,c.created FROM conversations c "
                            "JOIN jobs j ON c.job=j.id WHERE length(c.id)=64 ORDER BY c.created DESC")]
                choices = [dict(job=job, name=name, created=created) for job, _, name, created in job_choices(db)]
                with_history = drafts.edited(db)
                actors = dict(db.execute("SELECT id,actor FROM requests WHERE state='saved'"))
            # 没有本实例申请回执的历史原件可能来自旧助手，不能据此声称人工操作。
            check(all(actor in ("automatic", "approved", "edited") for actor in actors.values()), "integrity")
            check(all(k in actors for k in view.live if k.startswith("ai.")), "integrity")
            pending = self._cards(view)
            display, _, excluded = self.desk_search(view)
            records = [dict(id=k, has_drafts=k in with_history, title=display.get(k, {}).get("title", n.title),
                            state=display.get(k, {}).get("state"), share_label=display.get(k, {}).get("share_label"),
                            purpose=display.get(k, {}).get("purpose"),
                            can_verify=bool(display.get(k, {}).get("can_verify")),
                            verification=display.get(k, {}).get("verification"),
                            protection=display.get(k, {}).get("protection"),
                            review_only=k in excluded, task=labels.get(assigned[k].job, assigned[k].name),
                            matter=display.get(k, {}).get("matter"), matter_name=display.get(k, {}).get("matter_name"),
                            job=assigned[k].job, origin=assigned[k].original_job,
                            chat_code=assigned[k].marker() if assigned[k].sid else None,
                            author=labels.get(assigned[k].original_job), area=assigned[k].area,
                            actor=(assigned[k].actor if assigned[k].actor!="local" else
                                   "human" if assigned[k].sid else "local"),
                            part=n.part, time=view.editions[k].known.isoformat())
                       for k, n in view.live.items() if not view.editions[k].archived]
            return dict(mode=mode, revision=rev, conversations=jobs, roles=list(work_scene.ROLES), choices=choices, pending=pending,
                        records=sorted(records, key=lambda r: r["time"], reverse=True))
