//! 可到期的显式关注设置。只调整可读结果的局部顺序，不改变证据资格和承诺位置。
use crate::{
    Result, check,
    codec::*,
    reading::number,
    search::{Query, clean},
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use chrono::Duration;
use serde_json::{Value as V, json};
use std::collections::HashMap;
fn binding(v: &View, r: &Row) -> String {
    digest(&json!([v.scope, r.card["revision"], r.note]))
}
pub(crate) fn active(v: &View) -> Result<Vec<V>> {
    let mut out = vec![];
    let mut positions = HashMap::new();
    for row in &v.controls {
        let n = &row.note;
        if !row.active()
            || n["part"] != "contacts"
            || n["kind"] != "attention"
            || n["until"].is_null()
            || !matches!(val(&n["title"]), "-1" | "0" | "1")
        {
            continue;
        }
        let k = val(&n["body"]);
        let Ok(r) = v.row(k) else { continue };
        if !r.readable()
            || r.note["event"] != n["event"]
            || r.note["role"] == "duty"
            || n["source"] != binding(v, r)
        {
            continue;
        }
        let days = (v.at - instant(val(&n["occurred"]))?)
            .num_microseconds()
            .unwrap_or_default()
            .max(0) as f64
            / 86_400_000_000.;
        let pref = val(&n["title"]).parse::<i64>().map_err(|_| "feedback")?;
        let dev = &n["feeling"]["deviation"];
        let value = 1.0
            + 0.12 * pref as f64 * 2f64.powf(-days / 14.)
            + 0.06 * dev.as_f64().unwrap_or_default() * 2f64.powf(-days);
        let factor = (value * 1e8).round_ties_even() / 1e8;
        let signal = json!({"id":row.id(),"target":k,"preference":pref,"deviation":dev,"expires":n["until"],"factor":factor});
        if let Some(&pos) = positions.get(k) {
            out[pos] = signal
        } else {
            positions.insert(k, out.len());
            out.push(signal)
        }
    }
    Ok(out)
}
fn set(t: &Task) -> Result<V> {
    t.fields(
        &["target", "preference", "deviation", "days", "token"],
        &["previous"],
    )?;
    let a = t.args;
    let preference = a["preference"]
        .as_i64()
        .filter(|n| (-1..=1).contains(n))
        .ok_or("feedback")?;
    let days = a["days"]
        .as_i64()
        .filter(|n| (1..=365).contains(n))
        .ok_or("feedback")?;
    let dev = &a["deviation"];
    check(
        dev.is_null() || dev.as_f64().is_some_and(|n| (0.0..=1.0).contains(&n)),
        "feeling",
    )?;
    check(
        preference != 0 || dev.as_f64().unwrap_or_default() != 0.,
        "no_effect",
    )?;
    check(t.has("contacts"), "unavailable")?;
    let v = t.view;
    let target = val(&a["target"]);
    let r = v
        .row(target)
        .ok()
        .filter(|r| r.readable())
        .ok_or("missing_target")?;
    check(r.note["role"] != "duty", "protected")?;
    let old = active(v)?
        .into_iter()
        .find(|s| s["target"] == target)
        .map(|s| s["id"].clone())
        .unwrap_or_default();
    check(old == a["previous"], "stale_target")?;
    let id = format!(
        "attention-{}",
        &digest(&json!([v.head, target, t.token()?]))[..32]
    );
    Ok(
        json!({"op":if old.is_null(){"add"}else{"change"},"target":old,"note":{"id":id,"part":"contacts","kind":"attention","title":preference.to_string(),"body":target,"event":r.note["event"],"occurred":stamp(t.now),"source":binding(v,r),"role":"control","complete":false,"feeling":{"deviation":dev},"until":stamp(t.now+Duration::days(days))}}),
    )
}
fn adjusted(r: &V) -> f64 {
    r["score"].as_f64().unwrap() * r["factor"].as_f64().unwrap()
}
pub(crate) fn order(v: &View, phrase: &str, hits: &[V]) -> Result<Vec<V>> {
    let signals = active(v)?
        .into_iter()
        .map(|s| (val(&s["target"]).to_owned(), s["factor"].as_f64().unwrap()))
        .collect::<HashMap<_, _>>();
    let mut ordered = vec![];
    let mut seen = Keys::new();
    let phrase = clean(phrase);
    for (i, h) in hits.iter().enumerate() {
        let id = val(&h["document"]["id"]);
        let r = v
            .row(id)
            .ok()
            .filter(|r| r.readable() && seen.insert(id.into()))
            .ok_or("selection")?;
        let fixed = r.note["role"] == "duty" || clean(val(&r.note["title"])) == phrase;
        let factor = if fixed {
            1.
        } else {
            signals.get(id).copied().unwrap_or(1.)
        };
        ordered
            .push(json!({"id":id,"before":i+1,"score":h["score"],"factor":factor,"fixed":fixed}));
    }
    for group in ordered.split_mut(|r| r["fixed"] == true) {
        group.sort_by(|x, y| adjusted(y).total_cmp(&adjusted(x)))
    }
    for (i, x) in ordered.iter_mut().enumerate() {
        x["after"] = (i + 1).into()
    }
    Ok(ordered)
}
fn compare(t: &Task) -> Result<V> {
    t.fields(&["phrase"], &["limit", "max_bytes"])?;
    let a = t.args;
    check(text(&a["phrase"], 256), "query")?;
    let phrase = val(&a["phrase"]);
    let limit = a.get("limit").map(|x| number(x, 100)).unwrap_or(Ok(50))?;
    let bytes = a
        .get("max_bytes")
        .map(|x| number(x, 262144))
        .unwrap_or(Ok(262144))?;
    let mut subject = None;
    if limit > 0 && bytes > 0 {
        let names = t.view.subjects(phrase);
        if names.len() > 1 {
            return Ok(
                json!({"ranking":[],"omitted":0,"bytes_used":0,"subject":null,"ambiguous":true,"disputed":false,"weak":0}),
            );
        }
        subject = names.into_iter().next();
    }
    let focused;
    let v = if let Some(name) = subject {
        focused = View::build(t.log, t.now, t.now, Some(name), t.parts)?;
        &focused
    } else {
        t.view
    };
    let q = Query {
        phrase,
        limit,
        bytes,
        mode: "related",
        history: false,
        inspect: false,
        within: None,
    };
    let mut hits = vec![];
    let (mut weak, mut omitted, mut used, mut disputed) = (0, 0, 0, false);
    for p in t.parts {
        let data = q.part(v, p)?;
        check(data["status"] != "invalid", "invalid")?;
        weak += data["weak"].as_u64().unwrap_or_default();
        omitted += data["omitted"].as_u64().unwrap_or_default();
        used += data["bytes_used"].as_u64().unwrap_or_default();
        disputed |= data["disputes"] != 0;
        hits.extend(array(&data["hits"])?.clone());
    }
    hits.sort_by(|a, b| {
        b["score"]
            .as_f64()
            .unwrap()
            .total_cmp(&a["score"].as_f64().unwrap())
    });
    Ok(
        json!({"ranking":order(v,phrase,&hits)?,"omitted":omitted,"bytes_used":used,"subject":subject,"ambiguous":false,"disputed":disputed,"weak":weak}),
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    match t.action {
        "attention" => {
            t.fields(&[], &[])?;
            Ok(Outcome::Read(json!({"signals":active(t.view)?})))
        }
        "compare_attention" => Ok(Outcome::Read(compare(t)?)),
        "set_attention" => Ok(Outcome::Write(vec![set(t)?])),
        "clear_attention" => {
            t.fields(&["id", "token"], &[])?;
            let id = &t.args["id"];
            check(
                t.view.controls.iter().any(|r| {
                    r.id() == val(id)
                        && r.live()
                        && r.note["part"] == "contacts"
                        && r.note["kind"] == "attention"
                }),
                "missing_target",
            )?;
            Ok(Outcome::Write(vec![json!({"op":"withdraw","target":id})]))
        }
        _ => Err("action"),
    }
}
