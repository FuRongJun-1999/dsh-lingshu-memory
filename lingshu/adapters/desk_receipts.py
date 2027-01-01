"""持有人点按保存的回执。查结果只读当前实例，不靠名称或列表可见性猜测。"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from secrets import token_hex

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key
from .identities import contains_handle
from .revisions import Versions, local_pending, receipt

_PAGES = {"tasks": ("task",), "people": ("contact", "organize"), "matters": ("organize",)}
_CREATE = """CREATE TABLE IF NOT EXISTS desk_saves (
    seq INTEGER PRIMARY KEY, ref TEXT UNIQUE NOT NULL, page TEXT NOT NULL,
    channel TEXT NOT NULL, rid TEXT UNIQUE NOT NULL, signature TEXT NOT NULL,
    policy TEXT NOT NULL, targets TEXT NOT NULL, ticket TEXT NOT NULL,
    until_at TEXT NOT NULL, body TEXT, failure TEXT)"""
_FIELDS = "ref,page,channel,rid,signature,policy,targets,ticket,until_at,body,failure"


def _exists(db):
    """功能名：检查旧库是否已有工作台回执。适用条件：当前实例已打开。
    子功能：读取时不建表。不适用条件：不能用于检查别的实例。
    """
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_saves'").fetchone()


def _targets(db, body):
    """功能名：绑定本次操作涉及的已选目标。适用条件：持有人新建或修订任务、人物和事项。
    子功能：沿父级核对资料去向与版本，忽略无关变动。不适用条件：不代替原业务入口的预览和写入检查。
    """
    params = body.get("change", body)
    keys = {params.get(k) for k in ("matter","person","parent","into","target","left","right")
            if key(params.get(k))}
    anchor = body.get("_anchor", {})
    check(type(anchor) is dict and anchor.keys() <= {"person", "entry", "matter"}
          and all(key(value) for value in anchor.values()), "arguments")
    keys.update(anchor.values())
    for field in ("basis", "items", "related"):
        values = params.get(field)
        if type(values) is list:
            keys.update(v for v in values if key(v))
    if not keys:
        return digest([])
    book = Versions.read(db)
    seen, marks = set(), []
    while keys:
        item = keys.pop()
        if item in seen:
            continue
        seen.add(item)
        for series in ("matter","task","contact_detail","person","record"):
            latest=book.current(series,item)
            if latest:
                marks.append([series,item,latest["version"]])
                for name in ("parent","matter"):
                    other=latest["values"].get(name)
                    if key(other):
                        keys.add(other)
    return digest(sorted(marks))


def _find(db, page, ref=None):
    """功能名：确定一次单独的保存。适用条件：重开当前页面或明确指定回执。
    子功能：同一页按登记顺序取最近一次，指定回执不得回落到其他内容。不适用条件：不匹配同名资料。
    """
    check(type(page) is str and page in _PAGES and (ref is None or key(ref)), "arguments")
    if not _exists(db):
        return None
    row=db.execute(f"SELECT {_FIELDS} FROM desk_saves WHERE page=? AND (? IS NULL OR ref=?) "
                   "ORDER BY seq DESC LIMIT 1", (page,ref,ref)).fetchone()
    return dict(zip(_FIELDS.split(","),row,strict=True)) if row else None


def status(db, data, policy):
    """功能名：只读核对同一次保存。适用条件：页面恢复、超时或列表暂不可用。
    子功能：按原提交号取结果，过期且未落盘才允许人工重试，不返回已保存的表单副本。
    不适用条件：不重放写入，不按题名推断成功，不触发补交或批准。
    """
    if set(data) == {"page", "policy_only"}:
        check(data["policy_only"] is True and type(data["page"]) is str and data["page"] in _PAGES, "arguments")
        return dict(policy=policy)
    check(set(data) in ({"page"},{"page","ref"}), "arguments")
    page,ref=data["page"],data.get("ref")
    row=_find(db,page,ref)
    result=dict(policy=policy,status="absent" if ref else "idle")
    if not row:
        return result
    prior = loads(row["policy"])
    if prior["persona"] != policy["persona"] or prior.get("access", 0) != policy.get("access", 0):
        # 不交付其他人格或旧授权下的提交、凭据或输入。
        return dict(policy=policy, status="restricted")
    rid=row["rid"]
    result.update(ref=row["ref"],channel=row["channel"])
    if row["body"] is None:
        entry=receipt(db,rid)
        check(entry or db.execute("SELECT 1 FROM decisions WHERE action=?",("desktop."+rid,)).fetchone(),"integrity")
        return dict(result,status="saved",result=dict(status="saved",id=rid,**entry))
    body=loads(row["body"])
    check(digest([row["channel"],body])==row["signature"],"integrity")
    if rid in local_pending(db) or not row["failure"] and row["until_at"]>datetime.now(UTC).isoformat():
        return dict(result,status="checking")
    reason=row["failure"]
    if canonical(policy)!=row["policy"]:
        reason="save_settings"
    elif _targets(db,body)!=row["targets"]:
        reason="stale_snapshot"
    return dict(result,status="not_saved",reason=reason,body=body,ticket=row["ticket"])


def _location(db, ident, path):
    """功能名：检查任务表单显示的目标路径。适用条件：用户在创建任务时选择了已有事项。
    子功能：沿现行父级核对名称、归档和移动，必要时要求重选。不适用条件：不按名称寻找替代目标。
    """
    check(key(ident) and type(path) is str, "arguments")
    book=Versions.read(db)
    labels,seen=[],set()
    while ident:
        check(ident not in seen,"matter_tree")
        seen.add(ident)
        item=book.current("matter",ident)
        if not item and ident.startswith("legacy."):
            return
        check(item,"save_destination")
        current=item["values"]
        check(not current.get("archived") and not current.get("merged"),"save_destination")
        labels.append(current["name"])
        ident=current.get("parent")
    check(" / ".join(reversed(labels))==path,"save_destination")


def begin(db, data, policy, rid):
    """功能名：先登记本次点按与输入。适用条件：只在持有人实际提交时，持有实例锁。
    子功能：保留未完成表单，绑定页面、权限版次、目标与短期送达凭据。已过期的旧请求不能后来写入。
    不适用条件：登记不保存正式资料，不增加任何助手权限，不自动重试。
    """
    check({"ref","page","channel","body","policy"}<=data.keys()<=
          {"ref","page","channel","body","policy","retry","location"}, "arguments")
    ref,page,channel,body=(data[k] for k in ("ref","page","channel","body"))
    check(key(ref) and type(page) is str and channel in _PAGES.get(page,()) and key(rid),"arguments")
    check(policy==data["policy"],"save_settings")
    raw=canonical(body)
    check(len(raw)<=65536 and not contains_handle(db,raw),"private_value")
    signature=digest([channel,body])
    prior=_find(db,page,ref)
    if channel=="task" and body.get("matter") and not prior:
        _location(db,body["matter"],data.get("location"))
    ticket=token_hex(16)
    until=(datetime.now(UTC)+timedelta(seconds=5)).isoformat()
    if prior:
        check(prior["signature"]==signature and prior["rid"]==rid,"request_conflict")
        proof=status(db,dict(page=page,ref=ref),policy)
        if proof["status"]!="not_saved":
            return proof
        check(data.get("retry")==prior["ticket"],"stale_snapshot")
        check(canonical(policy)==prior["policy"],"save_settings")
        check(prior["targets"]==_targets(db,body),"stale_snapshot")
        db.execute("UPDATE desk_saves SET ticket=?,until_at=?,failure=NULL WHERE ref=?", (ticket,until,ref))
    else:
        check("retry" not in data and not receipt(db,rid) and not db.execute(
            "SELECT 1 FROM decisions WHERE action=?",("desktop."+rid,)).fetchone(),"request_conflict")
        db.execute(_CREATE)
        check(not db.execute("SELECT 1 FROM desk_saves WHERE ref=? OR rid=?",(ref,rid)).fetchone(),
              "request_conflict")
        db.execute(f"INSERT INTO desk_saves({_FIELDS}) VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
                   (ref,page,channel,rid,signature,canonical(policy),_targets(db,body),ticket,until,raw))
    return dict(status="ready",ticket=ticket,ref=ref)


def authorize(db, data, channel, body, policy, rid):
    """功能名：核对本机本次按键的送达凭据。适用条件：正式写入之前，和保存持有同一把锁。
    子功能：校验当前表单、去向、版次和时限。重放只取相同提交的既有结果。不适用条件：不接受不同内容复用令牌。
    """
    check(type(data) is dict and set(data)=={"ref","page","ticket"} and key(data["ref"]), "arguments")
    row=_find(db,data["page"],data["ref"])
    check(row and row["rid"]==rid and row["ticket"]==data["ticket"] and
          row["signature"]==digest([channel,body]),"request_conflict")
    if row["body"] is None:
        return dict(status="saved",id=rid,**receipt(db,rid))
    check(not row["failure"] and datetime.now(UTC).isoformat() < row["until_at"],"delivery_expired")
    check(row["policy"]==canonical(policy),"save_settings")
    check(row["targets"]==_targets(db,body),"stale_snapshot")
    return None


def failed(db, data, rid, reason):
    """功能名：保留明确拒绝的原因与输入。适用条件：通过送达核对但业务检查拒绝。
    子功能：仅标记相同申请，遇到发布中断先等原账本完成对账。不适用条件：不能覆盖成功回执。
    """
    if rid not in local_pending(db):
        db.execute("UPDATE desk_saves SET failure=? WHERE rid=? AND ticket=? AND body IS NOT NULL",
                   (reason,rid,data["ticket"]))


def discard(db, data, policy):
    """功能名：持有人放弃明确未保存的输入。适用条件：已核对操作编号并决定另行编辑。
    子功能：只清除未落盘的恢复表单，不触碰原件和修改历史。不适用条件：不删除尚在途的操作。
    """
    check(set(data)=={"page","ref","ticket"} and key(data["ref"]),"arguments")
    info=status(db,dict(page=data["page"],ref=data["ref"]),policy)
    check(info["status"]=="not_saved" and data["ticket"]==info["ticket"],"stale_snapshot")
    db.execute("DELETE FROM desk_saves WHERE ref=? AND body IS NOT NULL",(data["ref"],))
    return dict(status="discarded")


def untracked(db, rid):
    """功能名：兼容旧工作台的独立保存。适用条件：原入口没有本次送达凭据。
    子功能：已登记的保存不能绕过过期或失败拦截。不适用条件：不拦截同名的其他操作。
    """
    if _exists(db):
        check(not db.execute("SELECT 1 FROM desk_saves WHERE rid=? AND body IS NOT NULL",
                             (rid,)).fetchone(), "request_conflict")
