//! 只读对照和单会话预览。差异报告仅含类别及数量，原话只在显式查词时返回。
use super::*;
use frozen::{Listing, apart, entry, local};

fn body(data: &V) -> Option<String> {
    if let Some(s) = data.as_str() {
        return Some(s.into());
    }
    data.as_array()?
        .iter()
        .map(|block| {
            block.as_str().or_else(|| {
                matches!(val(&block["type"]), "text" | "input-text")
                    .then(|| block["text"].as_str())
                    .flatten()
            })
        })
        .collect::<Option<Vec<_>>>()
        .map(|s| s.join("\n"))
}
pub fn preview(path: &Path, query: Option<&str>) -> Result<V> {
    check(query.is_none_or(|q| !q.trim().is_empty()), "query")?;
    let raw = store::bounded(path, 32 * CHUNK, false)?;
    let (mut counts, mut hits) = (json!({"user":0,"assistant":0,"omitted":0}), vec![]);
    let mut session = None;
    let mut last = None;
    for (i, line) in utf8_sig(&raw)?.split('\n').enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let row = strict_json(line.as_bytes())?;
        check(row.is_object(), "row")?;
        let kind = val(&row["type"]);
        let Some(id) = &session else {
            check(kind == "session" && nonblank(&row["id"]), "session")?;
            session = Some(row["id"].clone());
            continue;
        };
        check(
            kind != "session"
                && ["session", "session_id", "sessionId"]
                    .iter()
                    .all(|k| row.get(k).is_none_or(|s| s == id)),
            "session",
        )?;
        let seq = &row["seq"];
        if !seq.is_null() {
            let n = seq.as_u64().ok_or("seq")?;
            check(last.is_none_or(|x| n > x), "seq")?;
            last = Some(n);
        }
        if !matches!(kind, "user/message" | "assistant/message") || seq.is_null() {
            inc(&mut counts, "omitted");
            continue;
        }
        let role = kind.split_once('/').unwrap().0;
        let msg = if role == "assistant" {
            &row["data"]["message"]
        } else {
            &row["data"]
        };
        let Some(text) = body(&msg["content"]).filter(|s| !s.is_empty()) else {
            inc(&mut counts, "omitted");
            continue;
        };
        inc(&mut counts, role);
        if query.is_some_and(|q| text.contains(q)) {
            hits.push(json!({"line":i+1,"seq":seq,"role":role,"text":text}));
        }
    }
    check(session.is_some(), "session")?;
    Ok(json!({"counts":counts,"hits":hits}))
}
fn side(rows: &Listing, other: &Listing, mark: &str) -> V {
    let mut groups = json!({});
    for (name, record) in rows {
        let label = classify(category(name), name, record.0).0;
        let state = match other.get(name) {
            None => "only_here",
            Some(t) if t == record => "unchanged",
            _ => "modified",
        };
        inc(&mut groups[label], state);
    }
    json!({"manifest_sha256":mark,"files":rows.len(),"bytes":rows.values().map(|r|r.0).sum::<usize>(),"groups":groups})
}
pub fn compare(before: CopySpec, after: CopySpec, known: Option<(&Path, &str)>) -> Result<V> {
    reread(before, after, known, || ())
}
pub(crate) fn reread(
    before: CopySpec,
    after: CopySpec,
    known: Option<(&Path, &str)>,
    between: impl FnOnce(),
) -> Result<V> {
    for p in [before, after] {
        local(p.root, true)?;
        local(p.manifest, false)?;
    }
    apart(before.root, after.root)?;
    for p in [before, after] {
        for root in [before.root, after.root] {
            apart(p.manifest, root)?;
        }
    }
    let additions = || -> Result<Listing> {
        let Some((path, mark)) = known else {
            return Ok(BTreeMap::new());
        };
        local(path, false)?;
        for copy in [before, after] {
            apart(path, copy.root)?;
            apart(path, copy.manifest)?;
        }
        let raw = store::bounded(path, CHUNK, false)?;
        check(sha(&raw) == mark, "annotations")?;
        let obj = strict_json(&raw)?;
        check(
            exact(&obj, &["format", "before", "after", "entries"])
                && obj["format"] == "frozen-additions/1"
                && obj["before"] == before.digest
                && obj["after"] == after.digest,
            "annotations",
        )?;
        let items = array(&obj["entries"])?;
        check((1..=4096).contains(&items.len()), "annotations")?;
        let mut entries = Listing::new();
        for row in items {
            let (name, values) = entry(row)?;
            check(entries.insert(name.into(), values).is_none(), "annotations")?;
        }
        Ok(entries)
    };
    let entries = additions()?;
    let (old, new) = (before.read()?, after.read()?);
    between();
    check(
        before.read()? == old && after.read()? == new && additions()? == entries,
        "changed",
    )?;
    check(
        entries
            .iter()
            .all(|(k, v)| !old.contains_key(k) && new.get(k) == Some(v)),
        "annotations",
    )?;
    let (mut unchanged, mut modified, mut removed, mut same_size) =
        (0usize, 0usize, 0usize, 0usize);
    for (k, v) in &old {
        match new.get(k) {
            None => removed += 1,
            Some(t) if t == v => unchanged += 1,
            Some(t) => {
                modified += 1;
                same_size += usize::from(t.0 == v.0)
            }
        }
    }
    let added = new.len() - unchanged - modified;
    let status = if added + removed + modified > 0 {
        "DATA_CHANGED"
    } else if before.digest != after.digest {
        "MANIFEST_CHANGED"
    } else {
        "MATCH"
    };
    let mut report = json!({"format":"frozen-compare/1","status":status,"before":side(&old,&new,before.digest),"after":side(&new,&old,after.digest),
        "paths":{"unchanged":unchanged,"modified":modified,"removed":removed,"added":added},"modified_same_size":same_size,"activation":"BLOCK","written":0});
    if let Some((_, mark)) = known {
        report["annotations"] = json!({"list_sha256":mark,"known_additions":entries.len(),"other_additions":added-entries.len()});
    }
    Ok(report)
}
