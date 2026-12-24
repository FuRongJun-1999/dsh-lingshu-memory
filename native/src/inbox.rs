//! 仅持有人可以在本地明确裁决候选。模型端只能暂存，重复请求按原标记核对。
use crate::{
    Journal, Ledger, Result, check,
    codec::*,
    mcp::{self, DEFINITIONS},
    store,
    view::{View, closure},
};
use chrono::Utc;
use serde_json::{Value as V, json};
use std::{fs::File, path::PathBuf};

pub struct Inbox {
    db: Journal,
    head: String,
    event: String,
    binding: String,
    path: PathBuf,
}

fn validate(data: &V) -> Result<()> {
    let schema = &DEFINITIONS["proposal"]["inputSchema"];
    let props = &schema["properties"];
    check(
        data.is_object()
            && array(&schema["required"])?
                .iter()
                .all(|k| data.get(val(k)).is_some()),
        "fields",
    )?;
    for (k, s) in data.as_object().unwrap() {
        let max = props[k]["maxLength"].as_u64().ok_or("fields")?;
        check(short(s, max as usize), "fields")?;
    }
    check(
        fingerprint(&data["head"]) && data.get("target").is_none_or(|t| key(val(t))),
        "fields",
    )
}
use crate::search::fold;
fn prepare(log: &Ledger, event: &str, data: &V, id: &str, at: Time) -> Result<(V, V)> {
    check(data["head"] == log.head, "stale_snapshot")?;
    let view = View::build(log, at, at, None, &["library".into()])?;
    let visible = closure(
        view.rows
            .iter()
            .filter(|r| r.note["kind"] == "method" && r.note["event"] == event && r.readable()),
    );
    let mut old = V::Null;
    let mut occurred = stamp(at);
    if let Some(target) = data["target"].as_str() {
        check(visible.contains(target), "target")?;
        let r = view.row(target)?;
        let b = &log.commits[r.card["revision"].as_u64().unwrap() as usize - 1];
        check(
            target.starts_with("cx-")
                && b["token"] == target
                && array(&b["changes"])?.len() == 1
                && val(&r.note["source"]).starts_with("cx-src-")
                && r.root()
                && r.note["against"] == json!([])
                && r.note["until"].is_null(),
            "target",
        )?;
        old = r.note.clone();
        occurred = string(&old["occurred"])?.into()
    }
    let title = fold(val(&data["title"]));
    for k in visible {
        check(
            data["target"] == k || fold(val(&view.row(&k)?.note["title"])) != title,
            "existing_title",
        )?
    }
    let body = format!(
        "{}\n适用条件　{}\n出处　{}",
        val(&data["body"]),
        val(&data["when"]),
        val(&data["source"])
    );
    let note = json!({"id":format!("cx-{id}"),"part":"library","kind":"method","title":data["title"],"body":body,
        "source":format!("cx-src-{}",digest(&data["source"])),"event":event,"occurred":occurred});
    check(
        old.is_null() || old["title"] != note["title"] || old["body"] != note["body"],
        "unchanged",
    )?;
    let change =
        json!({"op":if old.is_null(){"add"}else{"correct"},"target":data["target"],"note":note});
    Ok((old, change))
}

impl Inbox {
    pub fn new(db: Journal, event: &str, checkpoint: &str) -> Result<Self> {
        let (log, markdown) = db.snapshot()?;
        check(markdown && short(&json!(event), 96), "workspace")?;
        check(log.includes(checkpoint), "history_changed")?;
        let bound = store::resolved(&db.path().join("journal.json"))?;
        let binding = digest(&json!([
            "codex-proposal/1",
            bound,
            log.scope["project"],
            log.scope["owner"],
            event
        ]));
        let path = db.path().join(format!("pending-{binding}.json"));
        Ok(Self {
            db,
            event: event.into(),
            binding,
            path,
            head: log.head,
        })
    }
    fn lock(&self) -> Result<File> {
        self.db.layout()?;
        store::lock_file(&self.path.with_extension("lock"))
    }
    fn log(&mut self) -> Result<Ledger> {
        let (log, markdown) = self.db.snapshot()?;
        check(markdown && log.includes(&self.head), "history_changed")?;
        self.head = log.head.clone();
        Ok(log)
    }
    fn load(&self) -> Result<V> {
        if !store::exists(&self.path)? {
            return Ok(json!({}));
        }
        let raw = store::bounded(&self.path, 262144, true)
            .map_err(|e| if e == "journal_limit" { "inbox" } else { e })?;
        let items = strict_json(&raw)?;
        let map = items
            .as_object()
            .filter(|obj| obj.len() <= 16)
            .ok_or("inbox")?;
        for (id, data) in map {
            validate(data)?;
            check(id == &self.ident(data), "inbox")?
        }
        Ok(items)
    }
    fn save(&self, items: &V) -> Result<()> {
        let encoded = canonical(items);
        check(encoded.len() <= 262144, "inbox")?;
        store::publish(&self.path, encoded.as_bytes(), true)
    }
    fn ident(&self, data: &V) -> String {
        digest(&json!([self.binding, data]))
    }
    pub fn pending(&self) -> Result<V> {
        let _lock = self.lock()?;
        self.load()
    }
    pub fn scope(&self) -> &V {
        self.db.scope()
    }
    pub fn event(&self) -> &str {
        &self.event
    }
    pub fn propose(&mut self, data: &V) -> Result<V> {
        validate(data)?;
        let ident = self.ident(data);
        let _lock = self.lock()?;
        let log = self.log()?;
        let token = format!("cx-{ident}");
        let receipt = log.lookup(&token)?;
        if receipt["status"] == "committed" {
            return Ok(merge(receipt, json!({"proposal":ident,"id":token})));
        }
        prepare(&log, &self.event, data, &ident, Utc::now().fixed_offset())?;
        let mut items = self.load()?;
        if items.get(&ident).is_none() {
            check(items.as_object().unwrap().len() < 16, "full")?;
            items[&ident] = data.clone();
            self.save(&items)?;
        }
        Ok(json!({"status":"pending","proposal":ident}))
    }
    pub fn inspect(&mut self, ident: &str) -> Result<V> {
        let _lock = self.lock()?;
        let items = self.load()?;
        let log = self.log()?;
        let receipt = log.lookup(&format!("cx-{ident}"))?;
        if receipt["status"] == "committed" {
            return Ok(receipt);
        }
        let data = items.get(ident).ok_or("missing")?;
        let (old, change) = prepare(&log, &self.event, data, ident, Utc::now().fixed_offset())?;
        Ok(json!({"status":"pending","old":old,"next":change["note"]}))
    }
    /// 功能名：裁决一条候选。适用条件：持有人已经看到确定编号及全文，并明确选择保存或退回。
    /// 子功能：锁内重验版本和回执，支持在写入后中断时恢复。不适用条件：不可作为模型工具发布。
    pub fn decide(&mut self, ident: &str, approve: bool) -> Result<V> {
        let _lock = self.lock()?;
        let mut items = self.load()?;
        let token = format!("cx-{ident}");
        let log = self.log()?;
        let mut receipt = log.lookup(&token)?;
        if receipt["status"] != "committed" {
            let data = items.get(ident).ok_or("missing")?;
            if approve {
                let now = Utc::now().fixed_offset();
                let (_, change) = prepare(&log, &self.event, data, ident, now)?;
                self.db
                    .write(vec![change], &log.head, &token, &stamp(now))?;
                receipt = self.log()?.lookup(&token)?;
                check(receipt["status"] == "committed", "unconfirmed")?;
            } else {
                receipt = json!({"status":"dismissed"})
            }
        }
        if items.as_object_mut().unwrap().remove(ident).is_some() {
            self.save(&items)?
        }
        Ok(merge(receipt, json!({"proposal":ident})))
    }
    pub fn serve(&mut self) -> Result<()> {
        let mut server = mcp::Server::new(
            "lingshu-proposals",
            "1",
            vec![DEFINITIONS["proposal"].clone()],
        );
        server.serve(|_, data| match self.propose(data) {
            Ok(result) => (canonical(&result), false),
            Err(
                e @ ("fields" | "target" | "stale_snapshot" | "unchanged" | "existing_title"
                | "full"),
            ) => mcp::status(e),
            Err(_) => mcp::status("unavailable"),
        })
    }
}
