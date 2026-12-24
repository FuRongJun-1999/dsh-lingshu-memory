//! 受管导入以整单为可见单位，每批有独立回执。中断后复验既有批次，再从下一批恢复。
use super::*;
use crate::legacy::frozen::{self, Member};
use std::{collections::BTreeSet, ops::Range};

pub(crate) struct Source {
    pub member: Member,
    pub identity: V,
}
impl Source {
    fn data(&self, raw: &[u8]) -> Result<V> {
        check(
            self.identity["source"] == self.member.sha256
                && raw.len() == self.member.size
                && sha(raw) == self.member.sha256,
            "source",
        )?;
        let old = &self.identity["legacy"];
        let start = old["start"].as_u64().ok_or("source")? as usize;
        let text = std::str::from_utf8(raw.get(start..).ok_or("source")?).map_err(|_| "source")?;
        Ok(json!({"title":old["title"],"content":text}))
    }
}
fn utc() -> Time {
    chrono::Utc::now().fixed_offset()
}
fn plan(t: &Transaction, ticket: &str, expected: Option<&V>) -> Result<String> {
    let (raw, state, finished) = one(
        &t.db,
        "SELECT plan,state,finished FROM imports WHERE ticket=?",
        [ticket],
        |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, Option<String>>(2)?,
            ))
        },
    )?
    .ok_or("missing_plan")?;
    let plan = strict_json(raw.as_bytes())?;
    let a = t.actor;
    check(
        digest(&plan) == ticket
            && plan["account"] == a.account
            && plan["subject"] == a.subject
            && plan["session"] == a.session
            && a.allowed(&t.policy, string(&plan["scope"])?, "import")?,
        "access",
    )?;
    if let Some(spec) = expected {
        check(plan == *spec && plan["stamp"] == a.stamp, "stale_access")?
    }
    check(
        matches!(state.as_str(), "visible" | "staging" | "cancelled")
            && (state == "staging") == finished.is_none(),
        "batch_state",
    )?;
    Ok(state)
}
fn later(db: &Connection, ticket: &str) -> Result<usize> {
    db.query_row("SELECT count(*) FROM records r WHERE r.run=? AND (SELECT count(*) FROM revisions e WHERE e.id=r.id)<>1",[ticket],|r|r.get(0)).db()
}
pub fn rollback_import(account: &Records, ticket: &str) -> Result<V> {
    check(key(ticket), "ticket")?;
    account.run(true,|t|{
        let state=plan(t,ticket,None)?;
        check(later(&t.db,ticket)?==0,"later_writes")?;
        if state!="cancelled" {t.db.execute("UPDATE imports SET state='cancelled',finished=? WHERE ticket=?",params![stamp(utc()),ticket]).db()?;}
        Ok(json!({"status":"CANCELLED","ticket":ticket,"duplicate":state=="cancelled","written":0,"activation":"BLOCK"}))
    })
}
fn group_mark(g: &[Source]) -> String {
    digest(&json!(g.iter().map(|r| &r.identity).collect::<Vec<_>>()))
}
pub struct ImportPlan<'a> {
    account: &'a Records,
    ticket: String,
    spec: V,
    items: Vec<Source>,
    groups: Vec<Range<usize>>,
}
impl<'a> ImportPlan<'a> {
    pub fn ticket(&self) -> &str {
        &self.ticket
    }
    pub fn batch_count(&self) -> usize {
        self.groups.len()
    }
    pub(crate) fn create(
        account: &'a Records,
        scope: &str,
        checksum: &str,
        authorization: &str,
        items: Vec<Source>,
        batch_size: usize,
        binding_path: &str,
    ) -> Result<Self> {
        let actor = &account.actor;
        let mut groups = vec![];
        let mut marks = vec![];
        let mut offset = 0;
        for g in frozen::batches(&items, batch_size, 16 * frozen::CHUNK, |s| s.member.size)? {
            groups.push(offset..offset + g.len());
            offset += g.len();
            marks.push(group_mark(g));
        }
        check(!groups.is_empty(), "selection")?;
        let spec = json!({"format":"managed-run/1","target":digest(&json!(binding_path)),"account":actor.account,"subject":actor.subject,"session":actor.session,"scope":scope,"stamp":actor.stamp,"manifest":checksum,"approval":authorization,"batch_size":batch_size,"groups":marks});
        let ticket = digest(&spec);
        let out = Self {
            account,
            ticket,
            spec,
            items,
            groups,
        };
        account.run(false, |t| {
            check(actor.allowed(&t.policy, scope, "import")?, "access")?;
            out.claims(&t.db)?;
            let prior = one(
                &t.db,
                "SELECT state FROM imports WHERE ticket=?",
                [out.ticket()],
                |r| r.get::<_, String>(0),
            )?;
            check(
                prior
                    .as_deref()
                    .is_none_or(|s| matches!(s, "staging" | "visible")),
                "cancelled",
            )
        })?;
        Ok(out)
    }
    /// 功能名：核对迁入记录是否重号。适用条件：当前批次与已登记的其他批次。
    /// 子功能：复查来源结构和行坐标再比对旧编号。不适用条件：不修复既有身份。
    fn claims(&self, db: &Connection) -> Result<()> {
        let mut ids = BTreeSet::new();
        let mut selected = BTreeMap::new();
        for x in &self.items {
            let id = &x.identity;
            check(
                ids.insert(string(&id["id"])?)
                    && selected.insert(string(&id["old_id"])?, id).is_none(),
                "duplicate",
            )?;
        }
        let mut stmt = db
            .prepare("SELECT id,run,identity,scope FROM records WHERE run IS NULL OR run<>?")
            .db()?;
        let mut rows = stmt.query([self.ticket()]).db()?;
        while let Some(r) = rows.next().db()? {
            check(
                !ids.contains(r.get::<_, String>(0).db()?.as_str()),
                "occupied",
            )?;
            let Some(run) = r.get::<_, Option<String>>(1).db()? else {
                continue;
            };
            let old = documents::identity(
                &r.get::<_, String>(2).db()?,
                &r.get::<_, String>(0).db()?,
                &r.get::<_, String>(3).db()?,
                Some(&run),
            )?;
            if let Some(new) = selected.get(string(&old["old_id"])?) {
                for entry in [&old, *new] {
                    check(
                        !array(&entry["legacy"]["origin"]["missing"])?
                            .iter()
                            .any(|v| v == "tenant"),
                        "occupied",
                    )?
                }
            }
        }
        Ok(())
    }
    fn receipt(&self, t: &mut Transaction, n: usize, insert: bool) -> Result<V> {
        let group = &self.items[self.groups[n].clone()];
        check(group_mark(group) == self.spec["groups"][n], "mismatch")?;
        let mut versions = vec![];
        for item in group {
            let mut ident = item.identity.clone();
            ident["run"] = self.ticket.clone().into();
            let rid = string(&ident["id"])?;
            let actor = t.actor;
            check(
                ident["scope"] == self.spec["scope"] && actor.available(&t.policy, &ident)?,
                "access",
            )?;
            let version = if insert {
                let raw = item.member.checked(item.member.size)?;
                t.append(
                    &ident,
                    "import",
                    &item.data(&raw)?,
                    utc(),
                    &V::Null,
                    Some(&raw),
                )?
                .1
            } else {
                let sql = format!(
                    "SELECT {},r.original FROM records r JOIN revisions e ON r.id=e.id WHERE r.id=? ORDER BY e.seq LIMIT 1",
                    records::SELECT
                );
                let (row, inline) =
                    one(&t.db, &sql, [rid], |r| Ok((RecordRow::from(r)?, r.get(8)?)))?
                        .ok_or("missing_record")?;
                let actual = row.identity()?;
                let entry = t.checked(&row, &actual, false)?;
                let raw = t.docs.source(t.home, t.markdown, &actual, inline)?;
                check(
                    actual == ident
                        && entry["action"] == "import"
                        && entry["previous"].is_null()
                        && entry["actor"] == actor.subject
                        && entry["session"] == actor.session
                        && entry["stamp"] == actor.stamp
                        && entry["status"] == "unverified"
                        && entry["review"].is_null()
                        && item.data(&raw)? == pick(&entry, &["title", "content"]),
                    "mismatch",
                )?;
                row.version
            };
            versions.push(version);
        }
        let receipt = json!({"number":n,"count":group.len(),"bytes":group.iter().map(|s|s.member.size).sum::<usize>(),"digest":digest(&json!(versions))});
        if insert {
            t.db.execute(
                "INSERT INTO batches VALUES(?,?,?)",
                params![self.ticket, n, canonical(&receipt)],
            )
            .db()?;
        } else {
            let stored = one(
                &t.db,
                "SELECT receipt FROM batches WHERE ticket=? AND number=?",
                params![self.ticket, n],
                |r| r.get::<_, String>(0),
            )?
            .ok_or("receipt")?;
            check(stored == canonical(&receipt), "receipt")?;
        }
        Ok(receipt)
    }
    fn progress(&self, t: &mut Transaction, create: bool) -> Result<(String, Vec<V>)> {
        if create {
            self.claims(&t.db)?;
            t.db.execute("INSERT INTO imports(ticket,state,plan) VALUES(?,'staging',?) ON CONFLICT(ticket) DO NOTHING",params![self.ticket,canonical(&self.spec)]).db()?;
        }
        let state = plan(t, self.ticket(), Some(&self.spec))?;
        check(state != "cancelled", "cancelled")?;
        let nums = query(
            &t.db,
            "SELECT number FROM batches WHERE ticket=? ORDER BY number",
            [self.ticket()],
            |r| r.get::<_, usize>(0),
        )?;
        let count = nums.len();
        check(
            nums.iter().copied().eq(0..count)
                && count <= self.groups.len()
                && (state == "staging" || count == self.groups.len()),
            "receipt",
        )?;
        let recorded =
            t.db.query_row(
                "SELECT count(*) FROM records WHERE run=?",
                [self.ticket()],
                |r| r.get::<_, usize>(0),
            )
            .db()?;
        check(
            recorded == self.groups[..count].iter().map(Range::len).sum::<usize>(),
            "count",
        )?;
        check(
            !found(
                &t.db,
                "SELECT 1 FROM records r WHERE run=? AND r.latest IS NOT (SELECT e.version FROM revisions e WHERE e.id=r.id ORDER BY seq DESC LIMIT 1)",
                [self.ticket()],
            )?,
            "latest",
        )?;
        let receipts = nums
            .into_iter()
            .map(|n| self.receipt(t, n, false))
            .collect::<Result<Vec<_>>>()?;
        Ok((state, receipts))
    }
    /// 功能名：逐批导入旧件并签收。适用条件：持有人核对过票据、来源和目标范围。
    /// 子功能：逐批加锁、复验原文与索引、整单发布、可选停点。不适用条件：不忽略冲突，不启用宿主绑定。
    pub fn execute(&self, command: &str, stop_after: Option<usize>) -> Result<V> {
        let apply = command != "verify";
        check(
            matches!(command, "apply" | "resume" | "verify")
                && stop_after.is_none_or(|n| apply && n >= 1),
            "command",
        )?;
        let total = self.groups.len();
        let (mut receipts, done) = self.account.run(command == "apply", |t| {
            let (state, receipts) = self.progress(t, command == "apply")?;
            let done = if !apply || state == "visible" {
                check(state == "visible" && receipts.len() == total, "incomplete")?;
                Some(later(&t.db, self.ticket())?)
            } else {
                None
            };
            Ok((receipts, done))
        })?;
        if let Some(later) = done {
            return Ok(
                json!({"status":if apply{"READY"}else{"MATCHED"},"ticket":self.ticket,"completed":receipts.len(),"total":total,"batches":receipts,"later_writes":later,"written":0,"activation":"BLOCK"}),
            );
        }
        let mut written = 0;
        let first = receipts.len();
        let end = total.min(first.saturating_add(stop_after.unwrap_or(total)));
        for n in first..end {
            let receipt = self.account.run(true, |t| {
                check(
                    plan(t, self.ticket(), Some(&self.spec))? == "staging",
                    "stale_snapshot",
                )?;
                let count =
                    t.db.query_row(
                        "SELECT count(*) FROM batches WHERE ticket=?",
                        [self.ticket()],
                        |r| r.get::<_, usize>(0),
                    )
                    .db()?;
                check(count == n, "stale_snapshot")?;
                self.receipt(t, n, true)
            })?;
            receipts.push(receipt);
            written += self.groups[n].len();
        }
        if end < total {
            return Ok(
                json!({"status":"STAGED","ticket":self.ticket,"completed":end,"total":total,"batches":receipts,"written":written,"activation":"BLOCK"}),
            );
        }
        self.account.run(true,|t|{
            let (state,receipts)=self.progress(t,false)?;
            check(receipts.len()==total,"incomplete")?;
            let later=later(&t.db,self.ticket())?;
            if state=="staging"{
                self.claims(&t.db)?;
                check(later==0,"incomplete")?;
                t.db.execute("UPDATE imports SET state='visible',finished=? WHERE ticket=?",params![stamp(utc()),self.ticket]).db()?;
            }
            Ok(json!({"status":"READY","ticket":self.ticket,"completed":total,"total":total,"batches":receipts,"later_writes":later,"written":written,"activation":"BLOCK"}))
        })
    }
    pub fn execute_checked(&self, cmd: &str, stop_after: Option<usize>, verify: bool) -> Result<V> {
        let result = self.execute(cmd, stop_after)?;
        if !verify || cmd == "verify" {
            return Ok(result);
        }
        if result["status"] != "READY" {
            return Ok(merge(result, json!({"stored":"PENDING"})));
        }
        match self.execute("verify", None) {
            Ok(v)
                if v["status"] == "MATCHED"
                    && v["ticket"] == result["ticket"]
                    && v["batches"] == result["batches"] =>
            {
                Ok(merge(
                    result,
                    json!({"stored":"MATCHED","later_writes":v["later_writes"]}),
                ))
            }
            _ => Ok(merge(
                result,
                json!({"status":"RECHECK","committed":"READY","stored":"RECHECK"}),
            )),
        }
    }
}
