"""同一受管账户内分批提交，在完成整单核验之前不对任何普通查询可见。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key
from ..kernel.records import available
from . import record_cues, record_documents
from .frozen import Member, checked as original
from .record_store import append, checked, identity_of, transaction


@dataclass(frozen=True, repr=False)
class Source:
    """只保留定位和声明。原件在实际写入前逐件复读。"""

    member: Member
    identity: dict

    @property
    def size(self):
        """功能名：计量输入。适用条件：冻结成员。子功能：按原始字节切批。不适用条件：估算磁盘总量。"""
        return self.member.size

    def data(self, raw):
        """功能名：保真提取展示文本。适用条件：已核摘要和正文偏移。
        子功能：只从原件正文位置开始解码，头部完整留存。不适用条件：将旧标题或验证判断当作新事实。
        """
        check(
            self.identity["source"] == self.member.sha256
            and len(raw) == self.size
            and sha256(raw).hexdigest() == self.member.sha256,
            "source",
        )
        old = self.identity["legacy"]
        return dict(title=old["title"], content=raw[old["start"] :].decode("utf8"))


def _plan(db, account, ticket, policy, expected=None):
    """功能名：按计划号重验导入操作权。适用条件：受管事务。
    子功能：限制账户、主体、会话、范围和计划摘要，回退可在新授权下由同一操作人执行。
    不适用条件：让失权会话仅凭票号操作。
    """
    actor = account.actor
    row = db.execute("SELECT * FROM imports WHERE ticket=?", (ticket,)).fetchone()
    check(row is not None, "missing_plan")
    plan = loads(row["plan"])
    check(
        digest(plan) == ticket
        and plan["account"] == actor.account
        and plan["subject"] == actor.subject
        and plan["session"] == actor.session
        and actor.allowed(policy, plan["scope"], "import"),
        "access",
    )
    if expected is not None:
        check(plan == expected and plan["stamp"] == actor.stamp, "stale_access")
    check(
        row["state"] in ("visible", "staging", "cancelled")
        and (row["state"] == "staging") == (row["finished"] is None),
        "batch_state",
    )
    return row


def _later(db, ticket):
    """功能名：检查导入后提交。适用条件：整单回退前。子功能：逐件确认只有初版。不适用条件：删除修订。"""
    return db.execute(
        "SELECT count(*) FROM records r WHERE r.run=? AND "
        "(SELECT count(*) FROM revisions e WHERE e.id=r.id)<>1",
        (ticket,),
    ).fetchone()[0]


def rollback(account, ticket):
    """功能名：撤销整单可见性。适用条件：原授权人仍有迁入权且目标未经后续修改。
    子功能：原子封闭全部批次，保留审计原件和撤销回执。无须重开旧库。
    不适用条件：物理擦除、覆盖后来提交或自动重新激活。
    """
    check(key(ticket), "ticket")
    with transaction(account.home, account.actor, writing=True) as (db, policy):
        state = _plan(db, account, ticket, policy)["state"]
        check(not _later(db, ticket), "later_writes")
        if state != "cancelled":
            db.execute(
                "UPDATE imports SET state='cancelled',finished=? WHERE ticket=?",
                (datetime.now(timezone.utc).isoformat(), ticket),
            )
        return dict(
            status="CANCELLED",
            ticket=ticket,
            duplicate=state == "cancelled",
            written=0,
            activation="BLOCK",
        )


def occupied_unknown(account, refs):
    """功能名：从本人待核范围扣除同号旧件。适用条件：已核对持有人，旧域未知。
    子功能：匹配候选编号，含未完成、撤回和回退占位，不取原文。写入仍需事务内查重。
    不适用条件：枚举其他会话的内容或重新分配已有记录。
    """
    actor = account.actor
    with transaction(account.home, actor) as (db, policy):
        check(
            policy.governance is not None
            and policy.governance["holder"] == actor.operator
            and actor.allowed(policy, "self:" + actor.subject, "import"),
            "holder",
        )
        return {
            ref
            for row in db.execute(
                "SELECT id,scope,run,identity FROM records WHERE run IS NOT NULL"
            )
            if (ref := identity_of(row)["old_id"]) in refs
        }


def _check_claims(db, ticket, groups):
    """功能名：阻止未知旧域的同号重投。适用条件：预演和最后开放读取的事务。
    子功能：任一方旧域缺失时同号占位跨批保留，撤回、回退或更换归属均不能另投。
    不适用条件：判定两个已知且不同旧域的同号资料属于同一人。
    """
    claims = {r.identity["old_id"]: r.identity for group in groups for r in group}
    ids = {item["id"] for item in claims.values()}
    check(len(ids) == sum(map(len, groups)), "duplicate")
    for row in db.execute(
        "SELECT id,scope,run,identity FROM records WHERE run IS NULL OR run<>?",
        (ticket,),
    ):
        check(row["id"] not in ids, "occupied")
        if row["run"] is None:
            continue
        old = identity_of(row)
        new = claims.get(old["old_id"])
        if new is not None:
            check(
                all(
                    "tenant" not in entry["legacy"]["origin"]["missing"]
                    for entry in (old, new)
                ),
                "occupied",
            )


@dataclass(frozen=True, repr=False)
class Plan:
    """全单以计划号固定，各批次以提交版本摘要固定。"""

    account: object
    ticket: str
    spec: dict
    groups: tuple
    indexed: bool

    @classmethod
    def create(cls, account, scope, checksum, authorization, groups, batch_size):
        """功能名：绑定复核计划。适用条件：授权单所有项目通过。
        子功能：固定目标、签发版、清单、审批摘要和每批顺序。不适用条件：跨账户复制票据。
        """
        actor = account.actor
        check(groups, "selection")
        spec = dict(
            format="managed-run/1",
            target=digest(str(account.home.resolve())),
            account=actor.account,
            subject=actor.subject,
            session=actor.session,
            scope=scope,
            stamp=actor.stamp,
            manifest=checksum,
            approval=authorization,
            batch_size=batch_size,
            groups=[digest([r.identity for r in g]) for g in groups],
        )
        ticket = digest(spec)
        with transaction(account.home, actor) as (db, policy):
            check(actor.allowed(policy, scope, "import"), "access")
            _check_claims(db, ticket, groups)
            prior = db.execute(
                "SELECT state FROM imports WHERE ticket=?", (ticket,)
            ).fetchone()
            check(
                prior is None or prior["state"] in ("staging", "visible"), "cancelled"
            )
            indexed = db.markdown and record_cues.ready(db)
        return cls(account, ticket, spec, groups, indexed)

    def _receipt(self, db, policy, number, *, insert):
        """功能名：写一批或复验原件。适用条件：当前账户仍有迁入权。
        子功能：逐件核对原件、旧号、正文、未验证初版和版本摘要，回执只保留计数及摘要。
        不适用条件：从旧标签推定验证结果、以当前修订替代原始迁入。
        """
        group = self.groups[number]
        indexed = db.markdown and record_cues.ready(db)
        if self.indexed or "safeguards" in group[0].identity["legacy"]["origin"]:
            check(indexed, "legacy_index")
        actor = self.account.actor
        check(
            digest([r.identity for r in group]) == self.spec["groups"][number],
            "mismatch",
        )
        marks = []
        for item in group:
            ident = dict(item.identity, run=self.ticket)
            rid = ident["id"]
            check(
                ident["scope"] == self.spec["scope"]
                and available(policy, actor, ident),
                "access",
            )
            if insert:
                raw = original(item.member, item.size)
                _, version = append(
                    db,
                    actor,
                    ident,
                    "import",
                    item.data(raw),
                    datetime.now(timezone.utc),
                    original=raw,
                )
            else:
                row = db.execute(
                    "SELECT r.id,r.scope,r.identity,r.run,r.original,e.entry,e.version,e.folded "
                    "FROM records r JOIN revisions e ON r.id=e.id WHERE r.id=? ORDER BY e.seq LIMIT 1",
                    (rid,),
                ).fetchone()
                check(row is not None, "missing_record")
                actual, entry = checked(db, row)
                raw = record_documents.source(db, actual, row["original"])
                if indexed:
                    check(record_cues.aligned(db, actual, raw), "legacy_index")
                check(
                    actual == ident
                    and entry["action"] == "import"
                    and entry["previous"] is None
                    and entry["actor"] == actor.subject
                    and entry["session"] == actor.session
                    and entry["stamp"] == actor.stamp
                    and entry["status"] == "unverified"
                    and entry["review"] is None
                    and item.data(raw).items() <= entry.items(),
                    "mismatch",
                )
                version = row["version"]
            marks.append(version)
        receipt = dict(
            number=number,
            count=len(group),
            bytes=sum(r.size for r in group),
            digest=digest(marks),
        )
        if insert:
            db.execute(
                "INSERT INTO batches VALUES(?,?,?)",
                (self.ticket, number, canonical(receipt)),
            )
        else:
            row = db.execute(
                "SELECT receipt FROM batches WHERE ticket=? AND number=?",
                (self.ticket, number),
            ).fetchone()
            check(row is not None and row[0] == canonical(receipt), "receipt")
        return receipt

    def _progress(self, db, policy, *, create):
        """功能名：确认断点。适用条件：请求开始、续跑或整单核验。
        子功能：只接纳从零开始的连续回执和相符的原件数，核验模式复算每个摘要。
        不适用条件：缺批时跳过、按目录存在推断成功。
        """
        if create:
            _check_claims(db, self.ticket, self.groups)
            db.execute(
                "INSERT INTO imports(ticket,state,plan) VALUES(?,'staging',?) ON CONFLICT(ticket) DO NOTHING",
                (self.ticket, canonical(self.spec)),
            )
        state = _plan(db, self.account, self.ticket, policy, self.spec)["state"]
        check(state != "cancelled", "cancelled")
        nums = [
            r[0]
            for r in db.execute(
                "SELECT number FROM batches WHERE ticket=? ORDER BY number",
                (self.ticket,),
            )
        ]
        count = len(nums)
        check(
            nums == list(range(count))
            and count <= len(self.groups)
            and (state == "staging" or count == len(self.groups)),
            "receipt",
        )
        check(
            db.execute(
                "SELECT count(*) FROM records WHERE run=?", (self.ticket,)
            ).fetchone()[0]
            == sum(len(g) for g in self.groups[:count]),
            "count",
        )
        check(
            db.execute(
                "SELECT count(*) FROM records r WHERE run=? AND r.latest IS NOT "
                "(SELECT e.version FROM revisions e WHERE e.id=r.id ORDER BY seq DESC LIMIT 1)",
                (self.ticket,),
            ).fetchone()[0]
            == 0,
            "latest",
        )
        receipts = [self._receipt(db, policy, n, insert=False) for n in nums]
        return state, count, receipts

    def execute(self, command, *, stop_after=None):
        """功能名：执行、续跑或独立复核。适用条件：完整复算并核对同一计划号。
        子功能：每批重新验证签发并单独提交，最后一次核对全单才开放读取，重试只补缺批。
        不适用条件：同时改动旧数据、自动开通真实宿主或自动授予验证状态。
        """
        check(
            command in ("apply", "resume", "verify")
            and (
                stop_after is None
                or (command != "verify" and type(stop_after) is int and stop_after >= 1)
            ),
            "command",
        )
        apply = command != "verify"
        actor = self.account.actor
        written = 0
        with transaction(self.account.home, actor, writing=command == "apply") as (
            db,
            policy,
        ):
            state, first, receipts = self._progress(
                db, policy, create=command == "apply"
            )
            if not apply or state == "visible":
                check(state == "visible" and first == len(self.groups), "incomplete")
                return dict(
                    status="READY" if apply else "MATCHED",
                    ticket=self.ticket,
                    completed=first,
                    total=len(self.groups),
                    batches=receipts,
                    later_writes=_later(db, self.ticket),
                    written=0,
                    activation="BLOCK",
                )
        total = len(self.groups)
        end = total if stop_after is None else min(total, first + stop_after)
        for n in range(first, end):
            with transaction(self.account.home, actor, writing=True) as (
                db,
                policy,
            ):
                current = _plan(db, self.account, self.ticket, policy, self.spec)
                check(current["state"] == "staging", "stale_snapshot")
                check(
                    db.execute(
                        "SELECT count(*) FROM batches WHERE ticket=?",
                        (self.ticket,),
                    ).fetchone()[0]
                    == n,
                    "stale_snapshot",
                )
                receipts.append(self._receipt(db, policy, n, insert=True))
                written += len(self.groups[n])
        if end < total:
            return dict(
                status="STAGED",
                ticket=self.ticket,
                completed=end,
                total=total,
                batches=receipts,
                written=written,
                activation="BLOCK",
            )
        with transaction(self.account.home, actor, writing=True) as (db, policy):
            state, count, receipts = self._progress(db, policy, create=False)
            check(count == total, "incomplete")
            later = _later(db, self.ticket)
            if state == "staging":
                _check_claims(db, self.ticket, self.groups)
                check(later == 0, "incomplete")
                db.execute(
                    "UPDATE imports SET state='visible',finished=? WHERE ticket=?",
                    (datetime.now(timezone.utc).isoformat(), self.ticket),
                )
        return dict(
            status="READY",
            ticket=self.ticket,
            completed=count,
            total=total,
            batches=receipts,
            later_writes=later,
            written=written,
            activation="BLOCK",
        )
