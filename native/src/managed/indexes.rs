//! 已核对版本的检索加速。旧版库可在无分桶与无全文索引时顺序读取。
use super::*;
fn supported(db: &Connection) -> Result<bool> {
    found(db, "SELECT 1 FROM pragma_module_list WHERE name='fts5'", [])
}
pub(super) fn create_terms(db: &Connection) -> Result<()> {
    if supported(db)? {
        db.execute(val(&SQL["terms"]), []).db()?;
    }
    Ok(())
}
fn schema(db: &Connection) -> Result<BTreeMap<String, Option<String>>> {
    Ok(query(db,"SELECT name,sql FROM sqlite_master WHERE tbl_name='revisions' AND type IN ('trigger','index')",[],|r|Ok((r.get(0)?,r.get(1)?)))?.into_iter().collect())
}
fn columns(db: &Connection) -> Result<crate::view::Keys> {
    Ok(query(db, "PRAGMA table_info(revisions)", [], |r| r.get(1))?
        .into_iter()
        .collect())
}
pub(super) fn present(db: &Connection) -> Result<bool> {
    let fields = columns(db)?;
    Ok(array(&SQL["columns"])?
        .iter()
        .all(|v| fields.contains(val(v))))
}
pub(super) fn ready(db: &Connection) -> Result<bool> {
    let actual = schema(db)?;
    if SQL["indexes"]
        .as_object()
        .unwrap()
        .iter()
        .any(|(k, sql)| actual.get(k).and_then(|s| s.as_deref()) != sql.as_str())
    {
        return Ok(false);
    }
    Ok(!found(
        db,
        &format!(
            "SELECT 1 FROM revisions INDEXED BY route_incomplete WHERE {} LIMIT 1",
            val(&SQL["missing"])
        ),
        [],
    )?)
}
pub(super) fn install(db: &Connection) -> Result<()> {
    let fields = columns(db)?;
    for name in array(&SQL["columns"])?.iter().map(val) {
        if !fields.contains(name) {
            db.execute(&format!("ALTER TABLE revisions ADD COLUMN {name} TEXT"), [])
                .db()?;
        }
    }
    let actual = schema(db)?;
    for (name, sql) in SQL["indexes"].as_object().unwrap() {
        if actual.get(name).and_then(|s| s.as_deref()) == sql.as_str() {
            continue;
        }
        if actual.contains_key(name) {
            let kind = if val(sql).starts_with("CREATE INDEX") {
                "INDEX"
            } else {
                "TRIGGER"
            };
            db.execute(&format!("DROP {kind} {name}"), []).db()?;
        }
        db.execute_batch(val(sql)).db()?;
    }
    Ok(())
}

pub(super) fn has_state(db: &Connection) -> Result<bool> {
    Ok(columns(db)?.contains("state"))
}

pub(super) fn values(id: &V, event: &V) -> Result<Vec<String>> {
    let mut fields = vec![
        string(&id["scope"])?.into(),
        string(&id["part"])?.into(),
        model::known_day(event)?,
        val(&event["occurred_on"]).to_owned(),
        val(&event["purpose"]).to_owned(),
    ];
    let proof = fields
        .iter()
        .map(|s| format!("{}:{s}", s.chars().count()))
        .collect::<String>();
    fields.push(proof);
    Ok(fields)
}
const INSERT: &str = "INSERT INTO record_terms_v1(rowid,terms) VALUES(?,?)";
const DEPTH: i64 = 64;

fn head(db: &Connection) -> Result<Option<i64>> {
    let schema = one(
        db,
        "SELECT sql FROM sqlite_master WHERE name='record_terms_v1'",
        [],
        |r| r.get::<_, Option<String>>(0),
    )?
    .flatten();
    if schema.as_deref() != SQL["terms"].as_str() || !supported(db)? {
        return Ok(None);
    }
    Ok(Some(
        one(
            db,
            "SELECT rowid FROM record_terms_v1 ORDER BY rowid DESC LIMIT 1",
            [],
            |r| r.get::<_, i64>(0),
        )?
        .unwrap_or_default(),
    ))
}
fn area(scope: &str) -> String {
    format!(
        "{}\x02",
        scope
            .chars()
            .skip(scope.chars().count().saturating_sub(2))
            .collect::<String>()
    )
}
fn tag(v: &str, ch: char) -> String {
    format!("{ch}{}{ch}", v.chars().next().unwrap_or_default())
}
fn literal(term: &str) -> String {
    format!("\"{}\"", term.replace('"', "\"\""))
}
pub(super) fn expression(
    db: &Connection,
    text: &str,
    scopes: &[String],
    state: Option<&str>,
    part: Option<&str>,
    through: i64,
    high: i64,
) -> Result<Option<String>> {
    if !head(db)?.is_some_and(|v| (through..=high).contains(&v)) {
        return Ok(None);
    }
    let chars = text.chars().collect::<Vec<_>>();
    let mut pieces = match chars.as_slice() {
        [] => vec![],
        [c] => vec![format!("\x01{c}\x01")],
        [a, b] => vec![format!("{a}\x01{b}")],
        _ => {
            let end = chars.len() - 3;
            let mut parts = vec![];
            for i in 0..=(end.min(11)) {
                let begin = if end < 12 { i } else { i * end / 11 };
                let term = chars[begin..begin + 3].iter().collect::<String>();
                if !parts.contains(&term) {
                    parts.push(term)
                }
            }
            parts
        }
    };
    if let Some(s) = state {
        pieces.push(tag(s, '\x03'))
    }
    if let Some(s) = part {
        pieces.push(tag(s, '\x04'))
    }
    let mut allowed = vec![];
    for s in scopes {
        let term = literal(&area(s));
        if !allowed.contains(&term) {
            allowed.push(term)
        }
    }
    let mut clauses = pieces.iter().map(|t| literal(t)).collect::<Vec<_>>();
    clauses.push(format!("({})", allowed.join(" OR ")));
    Ok(Some(clauses.join(" AND ")))
}

struct Term {
    seq: i64,
    folded: String,
    scope: String,
    state: Option<String>,
    identity: String,
}
impl Term {
    fn from(r: &Row) -> rusqlite::Result<Self> {
        Ok(Self {
            seq: r.get(0)?,
            folded: r.get(1)?,
            scope: r.get(2)?,
            state: r.get(3)?,
            identity: r.get(4)?,
        })
    }
    /// 功能名：构建检索投影。适用条件：受管修订具有有效身份。
    /// 子功能：先验证身份再取部件及分词。不适用条件：损坏身份不得重建索引。
    fn document(&self) -> Result<String> {
        let id = documents::decode_identity(&self.identity)?;
        let mut out = area(&self.scope);
        out.push_str(&tag(self.state.as_deref().ok_or("integrity")?, '\x03'));
        out.push_str(&tag(string(&id["part"])?, '\x04'));
        out.push_str(&self.folded);
        out.push('\x01');
        for c in self.folded.chars() {
            out.push(c);
            out.push('\x01')
        }
        if self.folded.is_empty() {
            out.push('\x01')
        }
        Ok(out)
    }
}
const ENTRIES: &str = "SELECT e.seq,e.folded,r.scope,e.state,r.identity FROM revisions e JOIN records r ON r.id=e.id WHERE e.seq>? ORDER BY e.seq";
pub(super) fn extend(db: &Connection, seq: i64) -> Result<()> {
    if seq % DEPTH != 0 {
        return Ok(());
    }
    let Some(last) = head(db)?.filter(|&h| (1..=DEPTH).contains(&(seq - h))) else {
        return Ok(());
    };
    let rows = query(db, ENTRIES, [last], Term::from)?;
    if rows.len() as i64 == seq - last
        && rows.iter().all(|row| {
            matches!(
                row.state.as_deref(),
                Some("unverified" | "verified" | "withdrawn")
            )
        })
    {
        let mut insert = db.prepare(INSERT).db()?;
        for row in rows {
            insert.execute(params![row.seq, row.document()?]).db()?;
        }
    }
    Ok(())
}
pub(super) fn coverage(db: &Connection) -> Result<&'static str> {
    if !supported(db)? {
        return Ok("unavailable");
    }
    let Some(last) = head(db)? else {
        return Ok("missing");
    };
    let high = db
        .query_row("SELECT coalesce(max(seq),0) FROM revisions", [], |r| {
            r.get::<_, i64>(0)
        })
        .db()?;
    if !(0..DEPTH).contains(&(high - last)) {
        return Ok("stale");
    }
    let mut a = db
        .prepare("SELECT seq FROM revisions WHERE seq<=? ORDER BY seq")
        .db()?;
    let mut b = db
        .prepare("SELECT rowid FROM record_terms_v1 ORDER BY rowid")
        .db()?;
    let mut src = a.query_map([last], |r| r.get::<_, i64>(0)).db()?;
    let mut index = b.query_map([], |r| r.get::<_, i64>(0)).db()?;
    loop {
        match (src.next().transpose().db()?, index.next().transpose().db()?) {
            (None, None) => return Ok("ready"),
            (Some(x), Some(y)) if x == y => (),
            _ => return Ok("stale"),
        }
    }
}
pub(super) fn rebuild(db: &Connection) -> Result<()> {
    if !supported(db)? {
        return Ok(());
    }
    if head(db)?.is_none() {
        create_terms(db)?
    } else {
        db.execute(
            "INSERT INTO record_terms_v1(record_terms_v1) VALUES('delete-all')",
            [],
        )
        .db()?;
    }
    let mut read = db.prepare(ENTRIES).db()?;
    let mut insert = db.prepare(INSERT).db()?;
    for row in read.query_map([0], Term::from).db()? {
        let row = row.db()?;
        insert.execute(params![row.seq, row.document()?]).db()?;
    }
    db.execute_batch("INSERT INTO record_terms_v1(record_terms_v1) VALUES('optimize'); INSERT INTO record_terms_v1(record_terms_v1) VALUES('integrity-check');").db()?;
    check(coverage(db)? == "ready", "integrity")
}
