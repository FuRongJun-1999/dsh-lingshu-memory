//! 受管账本。授权和导入共用账户锁，每次操作都重新绑定账户。
use crate::{
    Result,
    access::{self, Policy},
    check,
    codec::*,
    store,
};
use rusqlite::{Connection, OpenFlags, OptionalExtension, Params, Row, params};
use serde_json::{Value as V, json};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
    sync::LazyLock,
};

const DB: &str = "managed.sqlite3";
const FORMAT: &str = "lingshu-managed/2";
const INLINE: &str = "lingshu-managed/1";
static SQL: LazyLock<V> =
    LazyLock::new(|| strict_json(include_bytes!("../assets/managed.json")).unwrap());

trait Database<T> {
    fn db(self) -> Result<T>;
}
impl<T> Database<T> for rusqlite::Result<T> {
    fn db(self) -> Result<T> {
        self.map_err(|_| "store_unavailable")
    }
}
fn query<T>(
    db: &Connection,
    sql: &str,
    values: impl Params,
    read: impl FnMut(&Row) -> rusqlite::Result<T>,
) -> Result<Vec<T>> {
    db.prepare(sql)
        .db()?
        .query_map(values, read)
        .db()?
        .collect::<rusqlite::Result<Vec<_>>>()
        .db()
}
fn one<T>(
    db: &Connection,
    sql: &str,
    values: impl Params,
    read: impl FnOnce(&Row) -> rusqlite::Result<T>,
) -> Result<Option<T>> {
    db.query_row(sql, values, read).optional().db()
}
fn found(db: &Connection, sql: &str, values: impl Params) -> Result<bool> {
    db.prepare(sql).db()?.exists(values).db()
}
fn path_for(home: &Path) -> Result<PathBuf> {
    check(home.is_absolute(), "home")?;
    store::verify(home, true, false)?;
    for ext in ["", "-journal", "-shm", "-wal"] {
        let path = home.join(format!("{DB}{ext}"));
        if store::exists(&path)? {
            store::verify(&path, false, true)?
        }
    }
    Ok(home.join(DB))
}
fn bind(db: &Connection, account: &str) -> Result<bool> {
    let rows = query(db, "SELECT format,account FROM vault LIMIT 2", [], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
    })?;
    check(
        rows.len() == 1 && rows[0].1 == account && matches!(rows[0].0.as_str(), FORMAT | INLINE),
        "account",
    )?;
    Ok(rows[0].0 == FORMAT)
}
fn open(home: &Path, create: bool) -> Result<Connection> {
    let path = path_for(home)?;
    if create {
        check(
            !path.exists() || path.metadata().is_ok_and(|m| m.len() == 0),
            "occupied",
        )?;
        for name in [
            "managed.sqlite3-journal",
            "managed.sqlite3-shm",
            "managed.sqlite3-wal",
            "journal.json",
            "journal.sqlite3",
            "originals",
            "store.json",
            "manifest.json",
        ] {
            check(!store::exists(&home.join(name))?, "occupied")?;
        }
        if !path.exists() {
            store::fresh(&path)?;
        }
    }
    check(path.is_file(), "missing_store")?;
    let db = Connection::open_with_flags(
        path,
        OpenFlags::SQLITE_OPEN_READ_WRITE
            | OpenFlags::SQLITE_OPEN_NO_MUTEX
            | OpenFlags::SQLITE_OPEN_NOFOLLOW,
    )
    .db()?;
    db.busy_timeout(std::time::Duration::from_secs(5)).db()?;
    db.execute_batch("PRAGMA trusted_schema=OFF;PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL;")
        .db()?;
    Ok(db)
}
pub(crate) fn check_handover(home: &Path, account: &str) -> Result<()> {
    let db = open(home, false)?;
    db.execute_batch("PRAGMA query_only=ON").db()?;
    bind(&db, account)?;
    check(
        !found(
            &db,
            "SELECT 1 FROM imports WHERE state NOT IN ('visible','cancelled') LIMIT 1",
            [],
        )?,
        "import_pending",
    )
}
pub(crate) fn create_vault(home: &Path, account: &str) -> Result<()> {
    let db = open(home, true)?;
    db.execute_batch("BEGIN IMMEDIATE").db()?;
    db.execute_batch(val(&SQL["schema"])).db()?;
    indexes::create_terms(&db)?;
    indexes::install(&db)?;
    db.execute("INSERT INTO vault VALUES(?,?)", params![FORMAT, account])
        .db()?;
    db.execute_batch("COMMIT").db()
}
pub fn initialize(home: &Path, expected: &str) -> Result<()> {
    path_for(home)?;
    let _lock = store::timed_lock(&home.join(access::LOCK))?;
    let p = access::load_policy(home, true)?;
    check(p.stamp == expected, "stale_access")?;
    create_vault(home, &p.account)
}
mod indexes;
pub(crate) mod model;
pub use model::Reader;
pub(crate) mod documents;

pub(crate) mod batches;
mod records;
use crate::search::casefold;
pub use batches::{ImportPlan, rollback_import};
use documents::Documents;
use records::RecordRow;
pub use records::Records;

pub(crate) struct Transaction<'a> {
    pub(crate) db: Connection,
    pub(crate) actor: &'a Reader,
    pub(crate) policy: Policy,
    home: &'a Path,
    markdown: bool,
    docs: Documents,
}
fn transaction<T>(
    home: &Path,
    actor: &Reader,
    writing: bool,
    upgrading: bool,
    body: impl FnOnce(&mut Transaction) -> Result<T>,
) -> Result<T> {
    path_for(home)?;
    let _lock = store::timed_lock(&home.join(access::LOCK))?;
    let policy = access::load_policy(home, true)?;
    actor.check(&policy)?;
    let db = open(home, false)?;
    db.execute_batch(if writing {
        "BEGIN IMMEDIATE"
    } else {
        "PRAGMA query_only=ON; BEGIN"
    })
    .db()?;
    let markdown = bind(&db, &actor.account)?;
    if upgrading {
        check(policy.maintainers.contains(&actor.session), "maintenance")?
    }
    if writing {
        check(markdown || upgrading, "markdown_upgrade_required")?
    }
    let mut t = Transaction {
        db,
        actor,
        policy,
        home,
        markdown,
        docs: Documents::default(),
    };
    let result = body(&mut t)?;
    t.docs.finish(home)?;
    actor.check(&access::load_policy(home, true)?)?;
    t.docs.flush(home)?;
    t.db.execute_batch("COMMIT").db()?;
    actor.check(&access::load_policy(home, true)?)?;
    Ok(result)
}
fn folded(e: &V) -> Result<String> {
    Ok(format!(
        "{}\n{}",
        casefold(string(&e["title"])?),
        casefold(string(&e["content"])?)
    ))
}
fn marks(count: usize) -> String {
    vec!["?"; count].join(",")
}

impl Transaction<'_> {
    fn materialize(&mut self, row: &RecordRow, id: &V, mut e: V) -> Result<V> {
        if self.markdown {
            self.docs.resolve(self.home, id, &mut e)?
        }
        check(
            e["content"].is_string()
                && digest(&json!([id, e])) == row.version
                && folded(&e)? == row.folded,
            "integrity",
        )?;
        Ok(e)
    }
    fn checked(&mut self, row: &RecordRow, id: &V, projection: bool) -> Result<V> {
        let mut e = documents::decode(&row.entry)?;
        if self.markdown {
            documents::projection(id, &mut e, &row.version, &row.folded)?;
            if projection {
                return Ok(e);
            }
        }
        self.materialize(row, id, e)
    }
    fn current(&mut self, rid: &str, closed: bool, scope: Option<&str>) -> Result<(V, V, String)> {
        let sql = format!(
            "SELECT {} FROM records r JOIN revisions e ON e.version=r.latest AND e.id=r.id WHERE r.id=? AND {}",
            records::SELECT,
            val(&SQL["visible"])
        );
        let row = one(&self.db, &sql, [rid], RecordRow::from)?.ok_or("unavailable")?;
        let id = row.identity()?;
        check(
            scope.is_none_or(|s| id["scope"] == s) && self.actor.available(&self.policy, &id)?,
            "unavailable",
        )?;
        let e = self.checked(&row, &id, false)?;
        check(closed || e["status"] != "withdrawn", "unavailable")?;
        Ok((id, e, row.version))
    }
    /// 功能名：追加一版受管记忆。适用条件：已锁定账户并由上层核对提交资格。
    /// 子功能：生成稳定原件、版本和检索位置，按旧版本更新当前指针。不适用条件：不能绕过迁入或审阅流程。
    pub(crate) fn append(
        &mut self,
        id: &V,
        action: &str,
        d: &V,
        now: Time,
        previous: &V,
        original: Option<&[u8]>,
    ) -> Result<(V, String)> {
        use rusqlite::params_from_iter;
        check(self.markdown, "markdown_upgrade_required")?;
        let rid = string(&id["id"])?;
        let db = &self.db;
        if previous.is_null() {
            check(
                (action == "import") == original.is_some()
                    && original.is_none_or(|v| id["source"] == sha(v)),
                "source",
            )?;
            check(
                !found(db, "SELECT 1 FROM records WHERE id=?", [rid])?,
                "occupied",
            )?;
            db.execute(
                "INSERT INTO records(id,scope,identity,original,run) VALUES(?,?,?,NULL,?)",
                params![
                    rid,
                    string(&id["scope"])?,
                    canonical(id),
                    id["run"].as_str()
                ],
            )
            .db()?;
        }
        let event = model::revision(self.actor, action, d, now, previous)?;
        let version = digest(&json!([id, event]));
        let reference = if matches!(action, "verify" | "reopen") {
            let raw = one(
                db,
                "SELECT entry FROM revisions WHERE id=? AND version=?",
                params![rid, string(&event["previous"])?],
                |r| r.get::<_, String>(0),
            )?
            .ok_or("missing_head")?;
            documents::decode(&V::String(raw))?["content"].take()
        } else {
            V::Null
        };
        let index = folded(&event)?;
        let (meta, _) = self.docs.encode(
            self.home, id, &event, &version, &index, original, &reference,
        )?;
        let mut values = vec![rid.into(), version.clone(), meta, index];
        let mut fields = vec!["id", "version", "entry", "folded"];
        let stateful = indexes::has_state(db)?;
        if stateful {
            fields.push("state");
            values.push(string(&event["status"])?.into())
        }
        if indexes::present(db)? {
            fields.extend(array(&SQL["columns"])?.iter().map(val));
            values.extend(indexes::values(id, &event)?)
        }
        let sql = format!(
            "INSERT INTO revisions({}) VALUES({})",
            fields.join(","),
            marks(fields.len())
        );
        db.execute(&sql, params_from_iter(&values)).db()?;
        if stateful {
            indexes::extend(db, db.last_insert_rowid())?;
        }
        let changed = db
            .execute(
                "UPDATE records SET latest=? WHERE id=? AND latest IS ?",
                params![version, rid, event["previous"].as_str()],
            )
            .db()?;
        check(changed == 1, "stale_snapshot")?;
        Ok((event, version))
    }
}
mod maintain;
mod search;
mod studio;
pub use studio::Studio;
mod channel;
pub use channel::Channel;
