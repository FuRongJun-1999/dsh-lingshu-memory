//! 旧图导出只按授权副本核对。输出保留行号、风险标记和数量，不回显节点正文及旧编号。
use super::*;
use crate::{Ledger, view::View};
pub(super) fn read(path: &Path, allow_empty: bool) -> Result<Vec<u8>> {
    let path = std::path::absolute(path).map_err(|_| "path")?;
    frozen::local(&path, false)?;
    let raw = store::bounded(&path, 32 * CHUNK, false)?;
    check(allow_empty || !raw.is_empty(), "size")?;
    Ok(raw)
}
#[derive(Default)]
pub(super) struct Rows {
    pub rows: Vec<(usize, V)>,
    pub positions: BTreeMap<String, usize>,
}
fn review_row(s: &str) -> Result<V> {
    if let Ok(v) = strict_json(s.as_bytes()) {
        return Ok(v);
    }
    // 兼容旧图中的超大整数。先按 JSON 语法校验整行，限定为只读判断，不转换为可写的浮点值。
    serde_json::from_str::<&serde_json::value::RawValue>(s).map_err(|_| "row")?;
    let raw = rx!(r#""(?:\\.|[^"\\])*"|-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"#).replace_all(
        s,
        |c: &regex::Captures| {
            let value = &c[0];
            if !value.starts_with('"')
                && !value.contains(['.', 'e', 'E'])
                && value.len() >= 309
                && value.parse::<f64>().is_ok_and(|v| !v.is_finite())
            {
                json!({"\u{0}integer":value}).to_string()
            } else {
                value.to_owned()
            }
        },
    );
    strict_json(raw.as_bytes())
}
impl Rows {
    pub fn parse(data: &[u8], review: bool) -> Result<Self> {
        let mut rows = Self::default();
        for (i, line) in utf8_sig(data)?.split('\n').enumerate() {
            if line.trim().is_empty() {
                continue;
            }
            let row = if review {
                review_row(line)?
            } else {
                strict_json(line.as_bytes())?
            };
            check(
                row.is_object()
                    && nonblank(&row["id"])
                    && rows
                        .positions
                        .insert(val(&row["id"]).into(), rows.rows.len())
                        .is_none(),
                "row",
            )?;
            rows.rows.push((i + 1, row));
        }
        check(!rows.rows.is_empty(), "empty")?;
        Ok(rows)
    }
    pub fn get(&self, key: &str) -> Option<&(usize, V)> {
        self.positions.get(key).map(|&i| &self.rows[i])
    }
    pub fn structure(&self, row: &V, catalog: &Rows) -> Result<(Vec<String>, V)> {
        let mut flags = Keys::new();
        if row
            .as_object()
            .unwrap()
            .keys()
            .any(|k| !listed("fields", k))
        {
            flags.insert("extra_fields".into());
        }
        for k in ["path", "layer", "content", "verification_basis"] {
            if !nonblank(&row[k]) {
                flags.insert(format!("missing_{k}"));
            }
        }
        for k in ["tags", "non_applicable_conditions"] {
            if !row[k].as_array().is_some_and(|a| a.iter().all(nonblank)) {
                flags.insert(format!("invalid_{k}"));
            } else if !truth(&row[k]) && k != "tags" {
                flags.insert("empty_exclusions".into());
            }
        }
        if !row["created_at"].is_number() {
            flags.insert("missing_created_at".into());
        }
        if row["protected"] != false {
            flags.insert("protected_or_unknown".into());
        }
        match val(&row["sensitivity"]) {
            "public" => {}
            "internal" | "restricted" | "private" | "secret" => {
                flags.insert("review_access".into());
            }
            _ => {
                flags.insert("unknown_sensitivity".into());
            }
        }
        let cs = &row["condition_space"];
        if cs
            .as_object()
            .is_some_and(|m| m.keys().any(|k| !listed("slots", k)))
        {
            flags.insert("extra_conditions".into());
        }
        for slot in array(&spec()["slots"])? {
            let k = val(slot);
            if !relations::slot(k, &cs[k]) {
                flags.insert(format!("review_{k}"));
            }
        }
        let mut edges = vec![];
        if let Some(entries) = row["edges"].as_array() {
            for e in entries {
                check(e.is_object() && nonblank(&e["target"]), "edge")?;
                let id = val(&e["target"]);
                let target = self.get(id);
                let external = if target.is_none() {
                    catalog.get(id)
                } else {
                    None
                };
                let rel = &e["relation_type"];
                check(rel.is_null() || rel.is_string(), "relation")?;
                if target.is_none() {
                    flags.insert(
                        if external.is_some() {
                            "external_target"
                        } else {
                            "unresolved_target"
                        }
                        .into(),
                    );
                }
                let known = listed("relations", val(rel));
                if !known {
                    flags.insert(
                        if truth(rel) {
                            "unknown_relation"
                        } else {
                            "unlabeled_relation"
                        }
                        .into(),
                    );
                }
                edges.push(json!({"to_line":target.map(|x|x.0),"external_line":external.map(|x|x.0),"relation":if known{val(rel)}else{"unclassified"}}));
            }
        } else {
            flags.insert("invalid_edges".into());
        }
        Ok((flags.into_iter().collect(), V::Array(edges)))
    }
}
fn lineage(
    receipt: &V,
    edition: Option<&(&V, Time)>,
    withdrawal: Option<Time>,
    mapping: &V,
) -> Result<V> {
    let Some(old) = receipt.get("lineage") else {
        return Ok(json!(["unknown"]));
    };
    let prev = &old["previous"];
    check(
        exact(
            old,
            &["source", "previous", "occurred", "known", "withdrawn_at"],
        ) && nonblank(&old["source"])
            && (prev.is_null() || nonblank(prev)),
        "lineage",
    )?;
    let occurred = instant(string(&old["occurred"])?)?;
    let known = instant(string(&old["known"])?)?;
    let withdrawn = if old["withdrawn_at"].is_null() {
        None
    } else {
        Some(instant(string(&old["withdrawn_at"])?)?)
    };
    let Some(&(c, t)) = edition else {
        return Ok(json!(["missing_target"]));
    };
    let mut differences = vec![];
    if old["source"] != c["note"]["source"] {
        differences.push("source");
    }
    if !prev.is_null() && mapping.get(val(prev)).is_none() || mapping[val(prev)] != c["target"] {
        differences.push("previous");
    }
    if occurred != instant(val(&c["note"]["occurred"]))? {
        differences.push("occurred");
    }
    if known != t {
        differences.push("known");
    }
    if withdrawn != withdrawal {
        differences.push("withdrawn_at");
    }
    Ok(json!(differences))
}

fn compare(case: &V, blob: &[u8], rows: &Rows, report: &mut V) -> Result<()> {
    check(
        exact(
            case,
            &[
                "export_sha256",
                "skipped_unreadable",
                "written",
                "legacy",
                "target",
            ],
        ),
        "case",
    )?;
    check(
        case["export_sha256"] == report["export_sha256"]
            && case["written"].as_u64() == Some(rows.rows.len() as u64)
            && case["skipped_unreadable"].is_u64(),
        "export",
    )?;
    let (old, new) = (&case["legacy"], &case["target"]);
    const CONTEXT: [&str; 6] = [
        "domain", "reader", "session", "scope", "valid_at", "known_by",
    ];
    check(
        exact(old, &[&CONTEXT[..], &["results"]].concat())
            && exact(
                new,
                &[&CONTEXT[..], &["mapping", "granted", "journal_sha256"]].concat(),
            ),
        "case",
    )?;
    check(
        CONTEXT
            .iter()
            .all(|k| nonblank(&old[k]) && old[k] == new[k]),
        "context",
    )?;
    let (at, known) = (
        instant(val(&old["valid_at"]))?,
        instant(val(&old["known_by"]))?,
    );
    check(
        new["journal_sha256"] == sha(blob) && new["granted"].is_boolean(),
        "target",
    )?;
    let mut log = Ledger::local();
    store::replay_inline(&strict_json(blob)?, &mut log, |_| Ok(()))?;
    check(log.dump().as_bytes() == blob, "integrity")?;
    let (mut editions, mut withdrawals) = (BTreeMap::new(), BTreeMap::new());
    for batch in &log.commits {
        let t = instant(val(&batch["known"]))?;
        for c in array(&batch["changes"])? {
            if c["note"].is_object() {
                editions.insert(val(&c["note"]["id"]), (c, t));
            }
            if c["op"] == "withdraw" {
                withdrawals.insert(val(&c["target"]), t);
            }
        }
    }
    let v = View::build(
        &log,
        at,
        known,
        None,
        &crate::managed::model::PARTS.map(String::from),
    )?;
    let visible = v
        .rows
        .iter()
        .filter(|r| r.readable() && new["granted"] == true)
        .map(|r| r.id())
        .collect::<BTreeSet<_>>();
    let (mapping, results) = (&new["mapping"], &old["results"]);
    check(
        [mapping, results].iter().all(|obj| {
            obj.as_object()
                .is_some_and(|m| m.keys().all(|id| rows.positions.contains_key(id)))
        }),
        "ids",
    )?;
    let mut targets = BTreeSet::new();
    check(
        mapping
            .as_object()
            .unwrap()
            .values()
            .all(|v| key(val(v)) && targets.insert(val(v))),
        "mapping",
    )?;
    let mut counts = json!({});
    for ((_, row), item) in rows
        .rows
        .iter()
        .zip(report["nodes"].as_array_mut().ok_or("nodes")?)
    {
        let id = val(&row["id"]);
        let unknown = json!({"state":"unknown"});
        let r = results.get(id).unwrap_or(&unknown);
        let state = val(&r["state"]);
        check(
            matches!(
                state,
                "readable" | "denied" | "withdrawn" | "absent" | "unknown"
            ),
            "decision",
        )?;
        check(
            fields(r, &["state", "body_sha256", "lineage"])
                && (state == "readable") == r.get("body_sha256").is_some(),
            "result",
        )?;
        if state == "readable" {
            check(
                nonblank(&row["content"])
                    && r["body_sha256"] == sha(val(&row["content"]).as_bytes()),
                "body",
            )?;
        }
        let t = val(&mapping[id]);
        let observed = visible.contains(t);
        let edition = editions.get(t);
        let outcome = match (edition, state, observed) {
            (None, _, _) => "unmapped",
            (_, "unknown", true) => "unverified_exposure",
            (_, "unknown", false) => "unknown",
            (_, "readable", false) => "lost",
            (Some((c, _)), "readable", true) => {
                if c["note"]["body"] == row["content"] {
                    "same_text"
                } else {
                    "changed"
                }
            }
            (_, _, true) => "widened",
            (_, _, false) => "both_hidden",
        };
        item["legacy"] = state.into();
        item["lineage_review"] = lineage(r, edition, withdrawals.get(t).copied(), mapping)?;
        item["target_readable"] = if t.is_empty() {
            V::Null
        } else {
            observed.into()
        };
        item["comparison"] = outcome.into();
        inc(&mut counts, outcome);
    }
    report["comparison"] = counts;
    report["skipped_unreadable"] = case["skipped_unreadable"].clone();
    report["unmapped_visible"] = visible.difference(&targets).count().into();
    Ok(())
}
pub fn inspect(
    path: &Path,
    retained: Option<&Path>,
    case: Option<&Path>,
    journal: Option<&Path>,
    catalog: Option<&Path>,
) -> Result<V> {
    check(case.is_some() == journal.is_some(), "pair")?;
    let data = read(path, false)?;
    let rows = Rows::parse(&data, true)?;
    let full = catalog.map(|p| read(p, false)).transpose()?;
    let graph = full
        .as_ref()
        .map(|raw| Rows::parse(raw, true))
        .transpose()?
        .unwrap_or_default();
    let copy = retained
        .map(|p| Rows::parse(&read(p, false)?, true))
        .transpose()?;
    let mut report = json!({"migration":"blocked","export_sha256":sha(&data),"not_in_export":["authority","source_history","version_history","withdrawal_history","valid_at","known_by"]});
    if let Some(raw) = full {
        report["catalog_sha256"] = sha(&raw).into();
    }
    let mut nodes = vec![];
    for (line, row) in &rows.rows {
        let id = val(&row["id"]);
        if catalog.is_some() {
            check(
                graph
                    .get(id)
                    .is_some_and(|x| canonical(&x.1) == canonical(row)),
                "catalog",
            )?;
        }
        let (flags, edges) = rows.structure(row, &graph)?;
        let mut item = json!({"line":line,"review":flags,"edges":edges});
        if let Some(kept) = &copy {
            item["differences"] = if let Some((_, other)) = kept.get(id) {
                let mut diff = row
                    .as_object()
                    .unwrap()
                    .keys()
                    .chain(other.as_object().unwrap().keys())
                    .filter(|s| row.get(*s).map(canonical) != other.get(*s).map(canonical))
                    .collect::<BTreeSet<_>>();
                let extra = diff.iter().any(|s| !listed("fields", s));
                diff.retain(|s| listed("fields", s));
                let mut names = diff.into_iter().map(String::as_str).collect::<Vec<_>>();
                if extra {
                    names.push("extra_fields");
                }
                json!(names)
            } else {
                json!(["missing_node"])
            };
        }
        nodes.push(item);
    }
    report["nodes"] = V::Array(nodes);
    if let Some(kept) = copy {
        report["added_nodes"] = kept
            .positions
            .keys()
            .filter(|k| !rows.positions.contains_key(*k))
            .count()
            .into();
    }
    if let (Some(c), Some(j)) = (case, journal) {
        compare(
            &strict_json(utf8_sig(&read(c, false)?)?.as_bytes())?,
            &read(j, false)?,
            &rows,
            &mut report,
        )?;
    }
    Ok(report)
}
