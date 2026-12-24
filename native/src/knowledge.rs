//! 知识条目必须先按事项检查原件，发布时核对同一版本的完整预览。
use crate::{
    Result, check,
    codec::*,
    ledger::references,
    levels,
    view::{Keys, Row, View, prove},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::{HashMap, HashSet};
pub(crate) fn entry(r: &Row) -> bool {
    let n = &r.note;
    n["part"] == "library"
        && n["kind"] == "claim"
        && n["role"] == "review"
        && n["paths"].as_array().is_some_and(|p| !p.is_empty())
}
fn draft(a: &V) -> Result<(V, Vec<String>)> {
    let mut data = pick(
        a,
        &["event", "title", "body", "paths", "previous", "max_bytes"],
    );
    if a.get("max_bytes").is_none() {
        data["max_bytes"] = 32768.into()
    }
    let paths = a["paths"].as_array().ok_or("sequence")?;
    check(paths.iter().all(V::is_array), "sequence")?;
    check(
        text(&a["event"], 96) && text(&a["title"], 96) && text(&a["body"], 16000),
        "content",
    )?;
    check(
        a["previous"].is_null() || key(val(&a["previous"])),
        "target",
    )?;
    check((1..=16).contains(&paths.len()), "paths")?;
    let mut groups = HashSet::new();
    let mut ids = vec![];
    for path in paths {
        let keys = strings(path, 16, |s| key(val(s))).map_err(|_| "paths")?;
        check(
            !keys.is_empty() && groups.insert(keys.iter().cloned().collect::<Keys>()),
            "paths",
        )?;
        for k in keys {
            crate::network::unique(&mut ids, &k)
        }
    }
    check(
        ids.len() <= 16 && !ids.iter().any(|k| a["previous"] == k.as_str()),
        "paths",
    )?;
    crate::reading::number(&data["max_bytes"], 262144)?;
    Ok((data, ids))
}
fn preview(v: &View, d: &V, ids: &[String]) -> Result<V> {
    let fail = |reason: &str| Ok(json!({"status":reason,"packet":null,"fingerprint":null}));
    if !v.parts.iter().any(|p| p == "library") {
        return fail("unavailable");
    }
    if let Some(k) = d["previous"].as_str()
        && !v
            .row(k)
            .is_ok_and(|r| r.active() && entry(r) && r.note["event"] == d["event"])
    {
        return fail("stale_target");
    }
    let eligible = v.event_ids(val(&d["event"]));
    if ids
        .iter()
        .any(|k| !eligible.contains(k) || !v.row(k).is_ok_and(Row::root))
    {
        return fail("original_required");
    }
    let packet = levels::collect(
        v,
        &json!({"event":d["event"],"targets":ids,"level":"evidence","max_bytes":d["max_bytes"]}),
    )?;
    if packet["status"] != "ready" {
        return fail(val(&packet["status"]));
    }
    Ok(json!({"status":"review","fingerprint":digest(&json!([d,packet])),"packet":packet}))
}
pub(crate) fn status(r: &Row, ids: &Keys) -> (&'static str, usize) {
    let paths = r.note["paths"].as_array().unwrap();
    let usable = paths
        .iter()
        .filter(|path| {
            path.as_array()
                .unwrap()
                .iter()
                .all(|k| ids.contains(val(k)))
        })
        .count();
    (
        if !ids.contains(r.id()) {
            "review"
        } else if usable == paths.len() {
            "grounded"
        } else {
            "alternative"
        },
        usable,
    )
}
pub(crate) fn followups(v: &View, skills: &[V]) -> Result<V> {
    let mut groups = HashMap::new();
    let mut items = vec![];
    for r in v.rows.iter().rev().filter(|r| r.active() && entry(r)) {
        let event = val(&r.note["event"]);
        let ids = groups.entry(event).or_insert_with(|| v.event_ids(event));
        let (s, n) = status(r, ids);
        if s != "grounded" {
            items.push(
                json!({"id":r.id(),"status":s,"usable":n,"total":array(&r.note["paths"])?.len()}),
            )
        }
    }
    items.sort_by_key(|item| item["status"] != "review");
    Ok(json!({"entries":items,"skills":crate::assets::pending(v,skills)?}))
}
fn route(v: &View, w: &HashMap<String, V>, readable: &Keys, visible: &Keys, path: &V) -> Result<V> {
    let mut todo = array(path)?.iter().map(val).collect::<Vec<_>>();
    let refs = todo
        .iter()
        .map(|k| visible.contains(*k).then_some(*k))
        .collect::<Vec<_>>();
    if todo.iter().any(|k| !readable.contains(*k)) {
        let challenged = todo
            .iter()
            .any(|k| visible.contains(*k) && v.row(k).is_ok_and(Row::challenged));
        return Ok(
            json!({"state":if challenged{"challenged"}else{"incomplete"},"refs":refs,"roots":[],"distinct_sources":0}),
        );
    }
    let mut seen = HashSet::new();
    let mut roots = Keys::new();
    let mut sources = HashSet::new();
    while let Some(k) = todo.pop() {
        if !seen.insert(k) {
            continue;
        }
        if let Some(p) = w.get(k) {
            todo.extend(array(p)?.iter().map(val))
        } else {
            roots.insert(k.into());
            sources.insert(val(&v.row(k)?.note["source"]));
        }
    }
    Ok(json!({"state":"clear","refs":refs,"roots":roots,"distinct_sources":sources.len()}))
}
fn page(v: &View, event: &V) -> Result<V> {
    check(text(event, 96), "event")?;
    let mut proof = vec![];
    let readable = prove(
        v.rows
            .iter()
            .filter(|r| r.readable() && r.note["event"] == *event),
        Some(&mut proof),
    );
    let w = proof.into_iter().collect();
    let visible = v
        .rows
        .iter()
        .filter(|r| r.note["event"] == *event && r.card["archived"] == false)
        .map(|r| r.id().into())
        .collect::<Keys>();
    let refs = |r: &Row| {
        references(&r.note)
            .filter(|k| visible.contains(*k))
            .map(str::to_owned)
            .collect::<Keys>()
    };
    let mut out = vec![];
    for r in v.rows.iter().rev().filter(|r| visible.contains(r.id())) {
        let n = &r.note;
        if n["part"] != "library"
            || array(&n["paths"])?.is_empty()
            || !matches!(val(&n["kind"]), "claim" | "method" | "goal")
        {
            continue;
        }
        let prev = r.card["prior"].as_str().filter(|k| visible.contains(*k));
        let before = prev
            .map(|k| v.row(k).map(refs))
            .transpose()?
            .unwrap_or_default();
        let now = refs(r);
        let mut routes = vec![];
        let state = if r.live() {
            for path in array(&n["paths"])? {
                routes.push(route(v, &w, &readable, &visible, path)?)
            }
            status(r, &readable).0
        } else {
            val(&r.card["state"])
        };
        out.push(json!({"id":r.id(),"revision":r.card["revision"],"previous":prev,"category":if entry(r){"entry"}else{"candidate"},"status":state,"routes":routes,
            "added":now.difference(&before).collect::<Vec<_>>(),"removed":before.difference(&now).collect::<Vec<_>>()}));
    }
    Ok(json!({"entries":out}))
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let (a, v) = (t.args, t.view);
    match t.action {
        "page" => {
            t.fields(&["event"], &[])?;
            Ok(Outcome::Read(page(v, &a["event"])?))
        }
        "followups" => {
            t.fields(&[], &[])?;
            Ok(Outcome::Read(followups(v, &crate::learning::learn(v))?))
        }
        "preview_entry" | "publish_entry" => {
            let writing = t.action == "publish_entry";
            let mut fields = vec!["event", "title", "body", "paths"];
            if writing {
                fields.extend(["fingerprint", "token"])
            }
            t.fields(&fields, &["previous", "max_bytes"])?;
            let (d, ids) = draft(a)?;
            let p = preview(v, &d, &ids)?;
            if !writing {
                return Ok(Outcome::Read(p));
            }
            let tok = t.token()?;
            check(
                p["status"] == "review" && p["fingerprint"] == a["fingerprint"],
                "unreviewed",
            )?;
            let id = format!(
                "knowledge-{}",
                &digest(&json!([tok, a["fingerprint"]]))[..32]
            );
            let note = merge(
                pick(&d, &["title", "body", "event", "paths"]),
                json!({"id":id,"part":"library","kind":"claim","occurred":stamp(t.now),"source":id,"role":"review"}),
            );
            Ok(Outcome::Write(vec![
                json!({"op":if d["previous"].is_null(){"add"}else{"change"},"target":d["previous"],"note":note}),
            ]))
        }
        _ => Err("action"),
    }
}
