//! 以回执为边界恢复中断的写入。撤回仅追加校正，保留所有已落盘的原件。
use super::*;
use crate::{
    Journal, Ledger,
    access::load_policy,
    transfer::{self, Record},
};

pub struct Batch {
    pub home: PathBuf,
    pub scope: String,
    pub plan: String,
    pub stamp: String,
    pub changes: Vec<V>,
}
fn undo(ids: &Keys) -> Vec<V> {
    ids.iter()
        .map(|id| json!({"op":"withdraw","target":id,"note":null}))
        .collect()
}
fn uncommitted(path: &Path) -> Result<()> {
    let blank = Ledger::local().dump();
    let mut count = 0;
    let mut locked = false;
    for item in path.read_dir().map_err(|_| "occupied")? {
        let p = item.map_err(|_| "occupied")?.path();
        frozen::local(&p, false)?;
        let name = p.file_name().and_then(|s| s.to_str()).ok_or("occupied")?;
        if name == "journal.lock" {
            locked = true;
            continue;
        }
        count += 1;
        check(
            count <= 16
                && rx!(r"^journal\.json\.[a-z0-9_]{8}\.tmp$").is_match(name)
                && store::bounded(&p, blank.len(), false).is_ok_and(|s| s == blank.as_bytes()),
            "occupied",
        )?;
    }
    check(count == 0 || locked, "occupied")
}
fn snapshot(path: &Path) -> Result<Option<Ledger>> {
    if !store::exists(path)? {
        return Ok(None);
    }
    frozen::local(path, true)?;
    if !store::exists(&path.join("journal.json"))? {
        uncommitted(path)?;
        return Ok(None);
    }
    frozen::local(&path.join("journal.lock"), false)?;
    Journal::open(path)?.read().map(Some)
}
fn check_ticket(home: &Path, scope: &str, ticket: &str) -> Result<Record> {
    let row = Record::read(home, scope)?.ok_or("ticket")?;
    check(row.ticket() == ticket, "ticket")?;
    Ok(row)
}
fn undone(log: &Ledger, ids: &Keys, ticket: &str) -> bool {
    log.commits
        .get(1)
        .is_some_and(|c| c["token"] == format!("undo-{ticket}") && c["changes"] == json!(undo(ids)))
}
impl Batch {
    pub fn ticket(&self) -> String {
        transfer::ticket(&self.plan, &self.scope, &self.stamp, self.changes.len())
    }
    pub(super) fn predict(&self, known: &str, limit: usize) -> Result<(Record, usize)> {
        let mut log = Ledger::local();
        let ticket = self.ticket();
        let receipt = log.append(
            self.changes.clone(),
            &log.head.clone(),
            &format!("load-{ticket}"),
            known,
        )?;
        let size = log.dump().len();
        let ids = self
            .changes
            .iter()
            .map(|c| val(&c["note"]["id"]).to_owned())
            .collect();
        log.append(
            undo(&ids),
            &log.head.clone(),
            &format!("undo-{ticket}"),
            known,
        )?;
        check(size <= limit, "journal_capacity")?;
        check(log.dump().len() + 128 <= limit, "rollback_capacity")?;
        Ok((
            Record {
                plan: self.plan.clone(),
                scope: self.scope.clone(),
                stamp: self.stamp.clone(),
                count: self.changes.len(),
                known: known.into(),
                head: string(&receipt["digest"])?.into(),
                state: "pending".into(),
            },
            size,
        ))
    }
    fn write(&self, row: &Record, path: &Path) -> Result<usize> {
        store::ensure_directory(path)?;
        frozen::local(path, true)?;
        let store = if store::exists(&path.join("journal.json"))? {
            Journal::open(path)?
        } else {
            uncommitted(path)?;
            Journal::initialize_import(path, uncommitted)?
        };
        let log = store.read()?;
        if !log.commits.is_empty() {
            row.imported(&log)?;
            check(log.head == row.head, "later_writes")?;
            return Ok(0);
        }
        let r = store.write(
            self.changes.clone(),
            &log.head,
            &format!("load-{}", self.ticket()),
            &row.known,
        )?;
        check(r["digest"] == row.head, "commit")?;
        Ok(if r["duplicate"] == true { 0 } else { row.count })
    }
    /// 功能名：交付旧库转述。适用条件：持有人按清单、批准单与目标目录签收。
    /// 子功能：先写待定回执，再提交并重放，最后确认权限版本。不适用条件：不自动启用宿主读取。
    pub fn transfer(&self, mode: &str, expected: &str) -> Result<V> {
        check(
            matches!(mode, "apply" | "resume" | "verify") && self.ticket() == expected,
            "ticket",
        )?;
        let home = &self.home;
        frozen::local(home, true)?;
        let _lock = transfer::lock(home)?;
        check(load_policy(home, true)?.stamp == self.stamp, "access")?;
        let path = home.join(format!("scope-{}", self.scope));
        let mut row = if let Some(row) = Record::read(home, &self.scope)? {
            row
        } else {
            check(mode == "apply" && !store::exists(&path)?, "occupied")?;
            let (row, _) = self.predict(&stamp(utc()), store::MAX)?;
            row.save(home)?;
            row
        };
        check(
            row.ticket() == expected && matches!(row.state.as_str(), "pending" | "ready"),
            "ticket",
        )?;
        let (predicted, _) = self.predict(&row.known, store::MAX)?;
        check(
            predicted
                == Record {
                    state: "pending".into(),
                    ..row.clone()
                },
            "receipt",
        )?;
        let mut written = 0;
        if row.state == "pending" {
            check(mode != "verify", "pending")?;
            written = self.write(&row, &path)?;
        }
        let log = snapshot(&path)?.ok_or("missing_batch")?;
        row.imported(&log)?;
        check(log.head == row.head, "later_writes")?;
        check(load_policy(home, true)?.stamp == self.stamp, "access")?;
        if row.state == "pending" {
            row.state = "ready".into();
            row.save(home)?;
        }
        Ok(
            json!({"status":"VERIFIED","written":written,"count":row.count,"head":row.head,"ticket":expected,"scope":row.scope,"activation":"BLOCK"}),
        )
    }
}
fn actions(commits: &[V]) -> V {
    let mut out = json!({});
    for commit in commits {
        for c in commit["changes"].as_array().into_iter().flatten() {
            inc(&mut out, val(&c["op"]))
        }
    }
    out
}
fn observe(home: &Path, scope: &str, expected: &str) -> Result<(V, Option<Ledger>)> {
    frozen::local(home, true)?;
    let _lock = transfer::lock(home)?;
    let row = check_ticket(home, scope, expected)?;
    let log = snapshot(&home.join(format!("scope-{scope}")))?;
    let (mut later, mut reverted, mut imported) = (&[][..], false, 0);
    let phase = if let Some(log) = log.as_ref().filter(|l| !l.commits.is_empty()) {
        let ids = row.imported(log)?;
        imported = row.count;
        check(row.state != "cancelled", "stale")?;
        reverted = undone(log, &ids, expected);
        check(row.state != "rolled_back" || reverted, "stale")?;
        later = &log.commits[if reverted { 2 } else { 1 }..];
        if !later.is_empty() {
            "later_writes"
        } else if reverted {
            if row.state == "rolled_back" {
                "rolled_back"
            } else {
                "pending_rollback_receipt"
            }
        } else if row.state == "pending" {
            "pending_import_receipt"
        } else {
            "ready"
        }
    } else {
        check(
            matches!(row.state.as_str(), "pending" | "cancelled"),
            "missing_batch",
        )?;
        if row.state == "cancelled" {
            "cancelled"
        } else {
            "pending_write"
        }
    };
    Ok((
        json!({"status":"OBSERVED","phase":phase,"receipt":row.state,"head":log.as_ref().map(|l|&l.head),"imported":imported,"undo_recorded":reverted,"later_commits":later.len(),"later_actions":actions(later),"written":0,"activation":"BLOCK"}),
        log,
    ))
}
pub fn status(home: &Path, scope: &str, expected: &str) -> Result<V> {
    observe(home, scope, expected).map(|r| r.0)
}
pub fn handoff(
    home: &Path,
    scope: &str,
    expected: &str,
    head: &str,
    start: usize,
    limit: usize,
) -> Result<V> {
    check(start > 0 && (1..=128).contains(&limit), "range")?;
    check(fingerprint(&json!(head)), "head")?;
    let (summary, log) = observe(home, scope, expected)?;
    check(
        summary["phase"] == "later_writes" && summary["head"] == head,
        "snapshot",
    )?;
    let log = log.ok_or("snapshot")?;
    let count = count(&summary, "later_commits") as usize;
    check(start <= count, "range")?;
    let offset = log.commits.len() - count;
    let stop = (start + limit - 1).min(count);
    let entries=(offset+start-1..offset+stop).map(|i|json!({"revision":i+1,"previous":log.commits[i-1]["digest"],"head":log.commits[i]["digest"],"actions":actions(&log.commits[i..=i])})).collect::<Vec<_>>();
    Ok(merge(
        summary,
        json!({"status":"HANDOFF","base":log.commits[offset-1]["digest"],"entries":entries,"start":start,"next_start":(stop<count).then_some(stop+1)}),
    ))
}
pub fn rollback(home: &Path, scope: &str, expected: &str) -> Result<V> {
    frozen::local(home, true)?;
    let _lock = transfer::lock(home)?;
    let mut row = check_ticket(home, scope, expected)?;
    let path = home.join(format!("scope-{scope}"));
    let mut result = json!({"written":0,"ticket":expected,"scope":scope,"activation":"BLOCK","status":"ROLLED_BACK"});
    let state = if let Some(log) = snapshot(&path)?.filter(|l| !l.commits.is_empty()) {
        let ids = row.imported(&log)?;
        check(row.state != "cancelled", "stale")?;
        if log.head == row.head {
            check(row.state != "rolled_back", "stale")?;
            let answer = Journal::open(&path)?.write(
                undo(&ids),
                &row.head,
                &format!("undo-{expected}"),
                &stamp(utc()),
            )?;
            if answer["duplicate"] != true {
                result["written"] = row.count.into()
            }
        }
        let fresh = snapshot(&path)?.ok_or("missing_batch")?;
        row.imported(&fresh)?;
        check(
            fresh.commits.len() == 2 && undone(&fresh, &ids, expected),
            "later_writes",
        )?;
        result["head"] = fresh.head.into();
        "rolled_back"
    } else {
        check(
            matches!(row.state.as_str(), "pending" | "cancelled"),
            "missing_batch",
        )?;
        result["status"] = "CANCELLED".into();
        "cancelled"
    };
    if row.state != state {
        row.state = state.into();
        row.save(home)?;
    }
    Ok(result)
}
