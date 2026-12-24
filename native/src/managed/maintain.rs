//! 整户核对只信任经原件和链摘要验证的版本。维护时仅重建可推导的列。
use super::*;
use rusqlite::{
    params_from_iter,
    types::{Value as Arg, ValueRef},
};
use sha2::{Digest, Sha256};

struct Doc {
    rid: String,
    scope: String,
    identity: String,
    run: Option<String>,
    latest: Option<String>,
    original: Option<Vec<u8>>,
    plan: Option<String>,
}
impl Doc {
    fn from(r: &Row) -> rusqlite::Result<Self> {
        Ok(Self {
            rid: r.get(0)?,
            scope: r.get(1)?,
            identity: r.get(2)?,
            run: r.get(3)?,
            latest: r.get(4)?,
            original: r.get(5)?,
            plan: r.get(6)?,
        })
    }
    /// 功能名：核对维护对象。适用条件：管理员读取受管行。
    /// 子功能：先核对身份与行坐标，再验证迁入计划和原件。不适用条件：不修复损坏身份。
    fn validate(&self, docs: &mut Documents, home: &Path, markdown: bool) -> Result<V> {
        let id = documents::identity(&self.identity, &self.rid, &self.scope, self.run.as_deref())?;
        if id["origin"] == "legacy" {
            let plan = self.plan.as_deref().ok_or("source")?;
            check(
                digest(&strict_json(plan.as_bytes())?) == *self.run.as_ref().ok_or("source")?,
                "source",
            )?;
            docs.source(home, markdown, &id, self.original.clone())?;
        } else {
            check(
                id["origin"] == "recorded" && self.original.is_none() && self.run.is_none(),
                "origin",
            )?;
        }
        Ok(id)
    }
}
/// 功能名：检查单条历史版本。适用条件：已确定记录身份和存储格式。
/// 子功能：只对有原件目录的版本解析指针并复核投影。不适用条件：不从缺失的文件猜测正文。
fn verify_revision(
    docs: &mut Documents,
    originals: Option<&Path>,
    id: &V,
    raw: String,
    version: &str,
    previous: &V,
    pointer: &mut V,
) -> Result<(V, String)> {
    let mut stored = documents::decode(&V::String(raw))?;
    let event = if let Some(home) = originals {
        let mut event = stored.clone();
        event.as_object_mut().unwrap().remove("projection");
        docs.resolve(home, id, &mut event)?;
        if matches!(val(&event["action"]), "verify" | "reopen") {
            check(stored["content"] == *pointer, "history")?;
        }
        *pointer = stored["content"].clone();
        event
    } else {
        stored.clone()
    };
    check(
        event["previous"] == *previous && digest(&json!([id, event])) == version,
        "integrity",
    )?;
    let first = if id["origin"] == "legacy" {
        "import"
    } else {
        "add"
    };
    let action = val(&event["action"]);
    check(
        if previous.is_null() {
            action == first
        } else {
            matches!(action, "edit" | "verify" | "reopen" | "withdraw")
        },
        "history",
    )?;
    let state = match action {
        "verify" => "verified",
        "withdraw" => "withdrawn",
        _ => "unverified",
    };
    check(
        event["status"] == state
            && event["review"].is_null() == (action != "verify")
            && (action != "verify" || event["review"]["reviewed_version"] == *previous),
        "review",
    )?;
    let text = folded(&event)?;
    if originals.is_some() {
        documents::projection(id, &mut stored, version, &text)?
    }
    Ok((event, text))
}
fn update_routes(db: &Connection, seq: i64, values: Vec<String>, columns: &str) -> Result<()> {
    db.execute(
        "UPDATE revisions SET route_scope=NULL WHERE seq=? AND route_scope IS NOT NULL",
        [seq],
    )
    .db()?;
    let update = format!(
        "UPDATE revisions SET ({columns})=({}) WHERE seq=?",
        marks(values.len())
    );
    db.execute(
        &update,
        params_from_iter(values.into_iter().map(Arg::Text).chain([Arg::Integer(seq)])),
    )
    .db()?;
    Ok(())
}

fn inspect(t: &mut Transaction, rebuild: bool, converting: bool) -> Result<V> {
    let db = &t.db;
    check(
        !found(db, "PRAGMA foreign_key_check", [])?
            && one(db, "PRAGMA quick_check", [], |r| r.get::<_, String>(0))?.as_deref()
                == Some("ok"),
        "integrity",
    )?;
    let terms = indexes::coverage(db)?;
    let routes = indexes::present(db)?;
    let ready = routes && indexes::ready(db)?;
    let columns = array(&SQL["columns"])?
        .iter()
        .map(val)
        .collect::<Vec<_>>()
        .join(",");
    let selected = if routes {
        format!(",{columns}")
    } else {
        String::new()
    };
    if rebuild {
        indexes::install(db)?
    }
    let had_column = indexes::has_state(db)?;
    let had_index = found(
        db,
        "SELECT 1 FROM pragma_index_list('revisions') WHERE name='by_state'",
        [],
    )?;
    if rebuild && !had_column {
        db.execute("ALTER TABLE revisions ADD COLUMN state TEXT", [])
            .db()?;
    }
    let state = if had_column { "state" } else { "NULL" };
    let (mut records, mut revisions, mut documents) = (0, 0, 0);
    let (mut stale_rows, mut stale_heads, mut stale_routes) = (0, 0, 0);
    let mut docs=db.prepare("SELECT r.id,r.scope,r.identity,r.run,r.latest,r.original,i.plan FROM records r LEFT JOIN imports i ON i.ticket=r.run ORDER BY r.id").db()?;
    let mut history=db.prepare(&format!("SELECT seq,version,entry,folded,{state} AS cached{selected} FROM revisions WHERE id=? ORDER BY seq")).db()?;
    for row in docs.query_map([], Doc::from).db()? {
        let doc = row.db()?;
        records += 1;
        let id = doc.validate(&mut t.docs, t.home, t.markdown)?;
        check(id["account"] == t.actor.account, "account")?;
        let (mut previous, mut pointer) = (V::Null, V::Null);
        let (mut known, mut closed) = (false, false);
        let mut rows = history.query([&doc.rid]).db()?;
        while let Some(row) = rows.next().db()? {
            check(!closed, "closed")?;
            let seq = row.get::<_, i64>(0).db()?;
            let version = row.get::<_, String>(1).db()?;
            let (event, text) = verify_revision(
                &mut t.docs,
                t.markdown.then_some(t.home),
                &id,
                row.get(2).db()?,
                &version,
                &previous,
                &mut pointer,
            )?;
            let status = string(&event["status"])?;
            closed = status == "withdrawn";
            revisions += 1;
            if matches!(val(&event["action"]), "add" | "edit" | "import") {
                documents += 1
            }
            previous = version.clone().into();
            known |= doc.latest.as_ref() == Some(&version);
            let stale = row.get::<_, String>(3).db()? != text
                || row.get::<_, Option<String>>(4).db()?.as_deref() != Some(status);
            stale_rows += i64::from(stale);
            if converting {
                let original = if event["action"] == "import" {
                    doc.original.as_deref()
                } else {
                    None
                };
                let (encoded, addr) = t
                    .docs
                    .encode(t.home, &id, &event, &version, &text, original, &pointer)?;
                pointer = addr;
                db.execute(
                    "UPDATE revisions SET entry=? WHERE seq=?",
                    params![encoded, seq],
                )
                .db()?;
            }
            let address = indexes::values(&id, &event)?;
            let mut aligned = routes;
            if routes {
                for (k, value) in address.iter().enumerate() {
                    aligned &= row.get::<_, Option<String>>(k + 5).db()?.as_ref() == Some(value);
                }
            }
            stale_routes += i64::from(!aligned);
            if rebuild && (!aligned || converting) {
                update_routes(db, seq, address, &columns)?
            }
            if rebuild && stale {
                db.execute(
                    "UPDATE revisions SET folded=?,state=? WHERE seq=?",
                    params![text, status, seq],
                )
                .db()?;
            }
        }
        check(!previous.is_null() && known, "missing_head")?;
        if converting && doc.original.is_some() {
            db.execute("UPDATE records SET original=NULL WHERE id=?", [&doc.rid])
                .db()?;
        }
        if doc.latest.as_deref() != previous.as_str() {
            stale_heads += 1;
            if rebuild {
                db.execute(
                    "UPDATE records SET latest=? WHERE id=?",
                    params![string(&previous)?, doc.rid],
                )
                .db()?;
            }
        }
    }
    drop(history);
    drop(docs);
    if converting {
        t.docs.flush(t.home)?;
        db.execute("UPDATE vault SET format=?", [FORMAT]).db()?;
        t.markdown = true;
    }
    if rebuild {
        db.execute_batch(
            "CREATE INDEX IF NOT EXISTS by_state ON revisions(state,seq DESC);REINDEX by_state;",
        )
        .db()?;
        indexes::rebuild(db)?;
        check(indexes::ready(db)?, "integrity")?;
    }
    let clean = had_column
        && had_index
        && stale_rows == 0
        && stale_heads == 0
        && (!routes || ready && stale_routes == 0)
        && matches!(terms, "ready" | "unavailable");
    Ok(
        json!({"status":if rebuild{"REBUILT"}else if clean{"OK"}else{"REBUILD_REQUIRED"},
        "records":records,"revisions":revisions,"documents":documents,"stale_rows":stale_rows,"stale_heads":stale_heads,
        "missing_column":!had_column,"missing_index":!had_index,"terms_before":terms,"buckets_before":if !routes{"missing"}else if ready&&stale_routes==0{"ready"}else{"stale"},"stale_buckets":stale_routes}),
    )
}

fn fingerprint(t: &Transaction) -> Result<(String, V)> {
    let mut hasher = Sha256::new();
    hasher.update(canonical(&json!(["markdown/1", t.actor.account, t.actor.stamp])).as_bytes());
    let mut counts = json!({});
    for (name, sql) in [
        ("heads", "SELECT id,latest FROM records ORDER BY id"),
        ("versions", "SELECT seq,version FROM revisions ORDER BY seq"),
        (
            "receipts",
            "SELECT request,fingerprint,version FROM receipts ORDER BY request",
        ),
        (
            "imports",
            "SELECT ticket,state,plan,finished FROM imports ORDER BY ticket",
        ),
        (
            "batches",
            "SELECT ticket,number,receipt FROM batches ORDER BY ticket,number",
        ),
    ] {
        let mut n = 0u64;
        let mut stmt = t.db.prepare(sql).db()?;
        let cols = stmt.column_count();
        let mut rows = stmt.query([]).db()?;
        while let Some(row) = rows.next().db()? {
            let mut values = vec![V::String(name.into())];
            for i in 0..cols {
                values.push(match row.get_ref(i).db()? {
                    ValueRef::Null => V::Null,
                    ValueRef::Integer(n) => n.into(),
                    ValueRef::Text(b) => std::str::from_utf8(b).map_err(|_| "integrity")?.into(),
                    _ => return Err("integrity"),
                });
            }
            hasher.update(canonical(&V::Array(values)).as_bytes());
            n += 1;
        }
        counts[name] = n.into();
    }
    Ok((format!("{:x}", hasher.finalize()), counts))
}

impl Records {
    pub fn maintain(&self, rebuild: bool) -> Result<V> {
        self.run(rebuild, |t| {
            check(
                t.policy.maintainers.contains(&self.actor.session),
                "maintenance",
            )?;
            inspect(t, rebuild, false)
        })
    }
    /// 功能名：预演、转换和复核受管 Markdown 原件。适用条件：持有整户维护权的本机工作副本。
    /// 子功能：逐版读回原件并复核提交链、回执、迁入单和批次。不适用条件：不跳过快照验证，不对源目录自动升级。
    pub fn migrate(&self, mode: &str, expected: Option<&str>) -> Result<V> {
        check(
            matches!(mode, "plan" | "apply" | "verify") && (mode == "plan") == expected.is_none(),
            "mode",
        )?;
        transaction(&self.home, &self.actor, mode == "apply", true, |t| {
            let mut before = inspect(t, false, false)?;
            check(before["stale_heads"] == 0, "missing_head")?;
            let (stamp, counts) = fingerprint(t)?;
            check(counts["versions"] == before["revisions"], "integrity")?;
            check(mode == "plan" || expected == Some(&stamp), "stale_snapshot")?;
            let mut written = 0;
            if mode == "apply" && !t.markdown {
                inspect(t, true, true)?;
                written = before["documents"].as_u64().ok_or("integrity")?;
                before = inspect(t, false, false)?;
                let after = fingerprint(t)?;
                check(after.0 == stamp && after.1 == counts, "mismatch")?;
            }
            if mode != "plan" {
                check(t.markdown && before["status"] == "OK", "incomplete")?
            }
            Ok(
                json!({"status":if mode=="plan"{"PLANNED"}else{"MATCHED"},"markdown":t.markdown,
                "ticket":stamp,"written":written,"records":before["records"],"revisions":before["revisions"],
                "documents":before["documents"],"receipts":counts["receipts"],"imports":counts["imports"],"batches":counts["batches"]}),
            )
        })
    }
}
