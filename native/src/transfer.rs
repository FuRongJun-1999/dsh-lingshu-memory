//! 旧库转述的本机回执。只把核对过的首批转述加入当前可查集合。
use crate::{Ledger, Result, access, check, codec::*, ledger, store, view::Keys};
use serde_json::json;
use std::path::{Path, PathBuf};
pub const VERSION: &str = "legacy-transfer/1";
pub fn lock(home: &Path) -> Result<std::fs::File> {
    let path = home.join(access::LOCK);
    check(path.is_file(), "lock")?;
    store::timed_lock(&path)
}
pub fn ticket(plan: &str, scope: &str, stamp: &str, count: usize) -> String {
    digest(&json!([VERSION, plan, scope, stamp, count]))
}
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub plan: String,
    pub scope: String,
    pub stamp: String,
    pub count: usize,
    pub known: String,
    pub head: String,
    pub state: String,
}
fn path(home: &Path, scope: &str) -> Result<PathBuf> {
    check(fingerprint(&json!(scope)), "scope")?;
    Ok(home.join(format!("transfer-{scope}.json")))
}
impl Record {
    pub fn validate(&self) -> Result<()> {
        check(
            [&self.plan, &self.scope, &self.stamp, &self.head]
                .into_iter()
                .all(|v| fingerprint(&json!(v)))
                && (1..=4096).contains(&self.count)
                && instant(&self.known).is_ok()
                && matches!(
                    self.state.as_str(),
                    "pending" | "ready" | "rolled_back" | "cancelled"
                ),
            "receipt",
        )
    }
    pub fn ticket(&self) -> String {
        ticket(&self.plan, &self.scope, &self.stamp, self.count)
    }
    pub fn read(home: &Path, scope: &str) -> Result<Option<Self>> {
        let file = path(home, scope)?;
        store::verify(home, true, false)?;
        if !store::exists(&file)? {
            return Ok(None);
        }
        let raw = store::bounded(&file, 4096, true)
            .map_err(|e| if e == "journal_limit" { "receipt" } else { e })?;
        check(!raw.is_empty(), "receipt")?;
        let mut obj = strict_json(&raw)?;
        check(
            exact(&obj, &["format", "data", "digest"])
                && obj["format"] == VERSION
                && obj["digest"] == digest(&obj["data"])
                && obj["data"]["scope"] == scope,
            "receipt",
        )?;
        let mut record: Self = serde_json::from_value(obj["data"].take()).map_err(|_| "receipt")?;
        record.known = normalized(&record.known)?;
        record.validate()?;
        Ok(Some(record))
    }
    pub fn save(&self, home: &Path) -> Result<()> {
        self.validate()?;
        let target = path(home, &self.scope)?;
        if store::exists(&target)? {
            store::verify(&target, false, true)?;
        }
        let raw = canonical(&json!({"format":VERSION,"data":self,"digest":digest(&json!(self))}));
        store::publish(&target, raw.as_bytes(), true)?;
        check(
            Self::read(home, &self.scope)?.as_ref() == Some(self),
            "receipt",
        )
    }
    pub fn imported(&self, log: &Ledger) -> Result<Keys> {
        let first = log.commits.first().ok_or("missing_batch")?;
        let changes = array(&first["changes"])?;
        check(
            first["token"] == format!("load-{}", self.ticket())
                && instant(val(&first["known"]))? == instant(&self.known)?
                && first["digest"] == self.head
                && changes.len() == self.count,
            "batch",
        )?;
        let mut ids = Keys::new();
        for c in changes {
            let n = &c["note"];
            check(
                c["op"] == "add"
                    && n["origin"] == "retold"
                    && n["role"] == "review"
                    && n["complete"] == false
                    && ledger::references(n).next().is_none()
                    && rx!("^m-[0-9a-f]{64}$").is_match(val(&n["id"]))
                    && rx!("^import-[0-9a-f]{64}$").is_match(val(&n["source"])),
                "batch",
            )?;
            ids.insert(string(&n["id"])?.to_owned());
        }
        check(ids.len() == self.count, "batch")?;
        Ok(ids)
    }
}
