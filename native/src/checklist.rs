//! 按事项查验事实和规则，按包的实际字节选择可同时交付的证据。
use crate::{
    Result,
    catalog::{annotation, decode},
    check,
    codec::*,
    reading::{line, number},
    search::clean,
    session::bindings,
    view::{Keys, Row, View, prove},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;
type Decisions = Vec<(&'static str, Option<String>)>;
type Witnesses = BTreeMap<String, V>;
fn needs(a: &V) -> Result<&Vec<V>> {
    let list = a.as_array().ok_or("checklist_fields")?;
    check((1..=6).contains(&list.len()), "checklist_fields")?;
    let mut seen = Keys::new();
    for n in list {
        check(
            fields(n, &["title", "kind", "pin"])
                && text(&n["title"], 96)
                && string(&n["title"])?.trim() == n["title"]
                && matches!(n["kind"].as_str(), Some("fact" | "rule"))
                && n.get("pin")
                    .is_none_or(|p| n["kind"] == "rule" && id_str(p).is_ok()),
            "checklist_fields",
        )?;
        check(
            seen.insert(clean(string(&n["title"])?)),
            "checklist_duplicate",
        )?
    }
    Ok(list)
}
fn bound(t: &Task) -> V {
    json!(
        bindings(t.parts)
            .into_iter()
            .filter(|(_, k)| !matches!(*k, "workpoint" | "episode" | "schedule"))
            .collect::<Vec<_>>()
    )
}
fn sheets<'a>(v: &'a View, event: &V, parts: &V) -> Result<Vec<(&'a Row, V)>> {
    let mut rows = vec![];
    for r in v
        .controls
        .iter()
        .filter(|r| r.active() && r.note["kind"] == "checklist" && r.note["event"] == *event)
    {
        let d = decode(&v.scope, r)?;
        check(exact(&d, &["parts", "needs"]), "checklist_fields")?;
        if d["parts"] == *parts {
            needs(&d["needs"])?;
            rows.push((r, d["needs"].clone()))
        }
    }
    Ok(rows)
}
fn resolve<'a>(
    task: &'a Task,
    needs: &[V],
    event: &V,
) -> Result<(std::borrow::Cow<'a, View>, Decisions, Witnesses)> {
    use std::borrow::Cow;
    let v = task.view;
    let mut names = Keys::new();
    let ambiguous = || {
        Ok((
            Cow::Borrowed(v),
            vec![("ambiguous", None); needs.len()],
            BTreeMap::new(),
        ))
    };
    for r in v
        .rows
        .iter()
        .filter(|r| r.card["state"] == "conditional" && r.note["event"] == *event)
    {
        if let Some(s) = r.card["subject"].as_str() {
            for n in needs {
                let title = string(&n["title"])?;
                if clean(title).contains(&clean(s)) {
                    if !title.contains(s) {
                        return ambiguous();
                    }
                    names.insert(s.into());
                }
            }
        }
    }
    if names.len() > 1 {
        return ambiguous();
    }
    let v = if let Some(subject) = names.first() {
        Cow::Owned(View::build(
            task.log,
            task.now,
            task.now,
            Some(subject),
            task.parts,
        )?)
    } else {
        Cow::Borrowed(v)
    };
    let event_rows = v
        .rows
        .iter()
        .filter(|r| r.active() && r.note["event"] == *event)
        .collect::<Vec<_>>();
    let mut decisions = vec![];
    let mut blocked = Keys::new();
    let ready = crate::view::closure(event_rows.iter().copied().filter(|r| r.readable()));
    for n in needs {
        let title = clean(string(&n["title"])?);
        let rule = n["kind"] == "rule";
        let hits = event_rows
            .iter()
            .copied()
            .filter(|r| clean(r.note["title"].as_str().unwrap()) == title)
            .collect::<Vec<_>>();
        let status = if hits.is_empty() {
            if rule { "missing_rule" } else { "missing_fact" }
        } else if hits.iter().any(|r| v.disputes.contains_key(r.id())) {
            "disputed"
        } else if hits.len() > 1 {
            "ambiguous"
        } else {
            let r = hits[0];
            if !ready.contains(r.id()) {
                "needs_evidence"
            } else if rule && (!r.root() || r.note["origin"] != "stated") {
                "needs_rule_source"
            } else if rule && n["pin"] != r.id() {
                "confirm_rule"
            } else {
                "found"
            }
        };
        if status != "found" {
            blocked.extend(hits.iter().map(|r| r.id().into()))
        }
        let id = matches!(status, "found" | "confirm_rule").then(|| hits[0].id().to_owned());
        decisions.push((status, id));
    }
    let mut w = vec![];
    let still = prove(
        event_rows
            .into_iter()
            .filter(|r| ready.contains(r.id()) && !blocked.contains(r.id())),
        Some(&mut w),
    );
    for c in &mut decisions {
        if c.0 == "found" && c.1.as_ref().is_some_and(|k| !still.contains(k)) {
            *c = ("needs_evidence", None)
        }
    }
    Ok((v, decisions, w.into_iter().collect()))
}
/// 功能名：取单个目标的原文依据。适用条件：已建立无争议的同事项证据路径。
/// 子功能：按原版栈次序收集共享证据，超过总额度立即停止。不适用条件：不跨事项补证。
pub fn evidence(v: &View, k: &str, w: &Witnesses, limit: usize) -> Result<Option<Vec<V>>> {
    let mut used = 0;
    let mut rows = vec![];
    let mut pending = vec![k.to_owned()];
    let mut seen = Keys::new();
    while let Some(id) = pending.pop() {
        if !seen.insert(id.clone()) {
            continue;
        }
        let mut data = line(v, &id, w)?;
        let obj = data.as_object_mut().unwrap();
        obj.remove("scope");
        obj.remove("event");
        used += canonical(&data).len();
        if used > limit {
            return Ok(None);
        }
        pending.extend(
            array(&data["basis"])?
                .iter()
                .filter_map(V::as_str)
                .map(str::to_string),
        );
        rows.push(data);
    }
    Ok(Some(rows))
}
fn pack(
    v: &View,
    event: &V,
    id: &V,
    needs: &[V],
    decisions: &Decisions,
    w: &Witnesses,
    budget: usize,
) -> Result<V> {
    check((256..=65536).contains(&budget), "budget")?;
    let mut results = vec![];
    let mut options = vec![];
    for (i, (status, target)) in decisions.iter().enumerate() {
        let n = &needs[i];
        let state = if *status == "found" {
            "budget"
        } else {
            *status
        };
        results.push(json!({"title":n["title"],"kind":n["kind"],"status":state}));
        if *status == "found"
            && let Some(k) = target
            && let Some(rows) = evidence(v, k, w, budget)?
        {
            options.push((i, k, rows))
        }
    }
    let mut best = None;
    let mut answer = json!({"status":"budget"});
    for mask in 0..(1 << options.len()) {
        let mut chosen = vec![];
        let mut slots = results.clone();
        let mut sources = vec![];
        let mut seen = Keys::new();
        for (j, (i, k, group)) in options.iter().enumerate() {
            if mask & (1 << j) == 0 {
                continue;
            }
            chosen.push(*i);
            slots[*i]["status"] = "found".into();
            slots[*i]["id"] = json!(k);
            for row in group {
                if seen.insert(string(&row["id"])?.into()) {
                    sources.push(row)
                }
            }
        }
        let out = json!({"head":v.head,"event":event,"checklist":id,"status":if chosen.len()==needs.len(){"complete"}else{"incomplete"},"results":slots,"sources":sources});
        let size = canonical(&out).len();
        let score = (std::cmp::Reverse(chosen.len()), size, chosen);
        if size <= budget && best.as_ref().is_none_or(|x| score < *x) {
            best = Some(score);
            answer = out
        }
    }
    Ok(answer)
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    match t.action {
        "checklists" => t.fields(&["event"], &[])?,
        "preview_checklist" => t.fields(&["event", "needs"], &["max_bytes"])?,
        "read_checklist" => t.fields(&["event", "id"], &["max_bytes"])?,
        "save_checklist" => t.fields(&["event", "name", "needs", "token"], &["previous"])?,
        "retire_checklist" => t.fields(&["event", "id", "token"], &[])?,
        _ => return Err("action"),
    }
    let a = t.args;
    let event = &a["event"];
    check(text(event, 96), "fields")?;
    check(t.has("library"), "unavailable")?;
    let parts = bound(t);
    let v = t.view;
    let entries = sheets(v, event, &parts)?;
    let sheet = |id: &V| {
        entries
            .iter()
            .find(|(r, _)| r.note["id"] == *id)
            .ok_or("checklist_unavailable")
    };
    if t.action == "checklists" {
        return Ok(Outcome::Read(
            json!({"sheets":entries.iter().map(|(r,n)|json!({"name":r.note["title"],"id":r.id(),"needs":n})).collect::<Vec<_>>()}),
        ));
    }
    if t.action == "retire_checklist" {
        sheet(&a["id"])?;
        return Ok(Outcome::Write(vec![
            json!({"op":"withdraw","target":a["id"]}),
        ]));
    }
    let read = t.action == "read_checklist";
    let rows = if read {
        array(&sheet(&a["id"])?.1)?
    } else {
        needs(&a["needs"])?
    };
    if t.action == "save_checklist" {
        let name = string(&a["name"]).map_err(|_| "checklist_fields")?;
        check(
            text(&a["name"], 48) && name == name.trim(),
            "checklist_fields",
        )?;
        let prev = &a["previous"];
        let when = if prev.is_null() {
            stamp(t.now)
        } else {
            string(&sheet(prev)?.0.note["occurred"])?.into()
        };
        check(
            entries.iter().all(|(r, _)| {
                r.note["id"] == *prev || clean(r.note["title"].as_str().unwrap()) != clean(name)
            }),
            "checklist_name",
        )?;
        if !t.replay {
            let (_, d, _) = resolve(t, rows, event)?;
            for (n, (status, id)) in rows.iter().zip(d) {
                if let Some(pin) = n.get("pin") {
                    check(status == "found" && json!(id) == *pin, "checklist_pin")?
                }
            }
        }
        let body = json!({"parts":parts,"needs":rows});
        return Ok(Outcome::Write(vec![annotation(
            &v.scope,
            t.token()?,
            "library",
            "checklist",
            name,
            string(event)?,
            &when,
            &body,
            prev,
        )?]));
    }
    let (focused, decisions, w) = resolve(t, rows, event)?;
    let budget = number(a.get("max_bytes").unwrap_or(&json!(8192)), 65536)?;
    let id = if read {
        a["id"].clone()
    } else {
        json!("*".repeat(42))
    };
    let packet = pack(&focused, event, &id, rows, &decisions, &w, budget)?;
    Ok(Outcome::Read(if read {
        packet
    } else {
        json!({"packet":packet,"bytes":canonical(&packet).len(),"candidates":decisions.iter().map(|(state,k)|if *state=="confirm_rule"{k.as_deref()}else{None}).collect::<Vec<_>>()})
    }))
}
