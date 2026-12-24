//! 联系人控制记录的稳定标识、来源校验和版本链。
use crate::{
    Result, check,
    codec::*,
    search::clean,
    view::{Keys, Row, View},
};
use serde_json::{Value as V, json};
use std::collections::HashMap;
pub(crate) const KINDS: [&str; 4] = ["person", "relation", "contact_item", "experience"];
#[derive(Clone)]
pub(crate) struct Record<'a> {
    pub key: String,
    pub row: &'a Row,
    pub data: V,
    pub history: Vec<String>,
}
pub(crate) fn validate(kind: &str, d: &V) -> Result<()> {
    match kind {
        "person" => {
            check(
                exact(d, &["name", "caption", "aliases"])
                    && short(&d["name"], 48)
                    && (d["caption"] == "" || short(&d["caption"], 64)),
                "person",
            )?;
            let alias = strings(&d["aliases"], 12, |v| short(v, 48)).map_err(|_| "aliases")?;
            let mut names = Keys::from([clean(string(&d["name"])?)]);
            check(alias.iter().all(|s| names.insert(clean(s))), "aliases")
        }
        "relation" => {
            check(
                exact(
                    d,
                    &["left", "right", "label", "matter", "symmetric", "evidence"],
                ) && id_str(&d["left"]).is_ok()
                    && id_str(&d["right"]).is_ok()
                    && d["left"] != d["right"]
                    && short(&d["label"], 32)
                    && d["symmetric"].is_boolean(),
                "link",
            )?;
            check(text(&d["matter"], 96), "matter")?;
            check(
                strings(&d["evidence"], 8, |v| id_str(v).is_ok()).is_ok_and(|s| !s.is_empty()),
                "missing_reference",
            )
        }
        "contact_item" | "experience" => {
            check(
                id_str(&d["person"]).is_ok()
                    && id_str(&d["source"]).is_ok()
                    && text(&d["matter"], 96),
                "item",
            )?;
            if kind == "experience" {
                check(
                    exact(d, &["person", "source", "matter", "role", "topic"])
                        && short(&d["role"], 24),
                    "role",
                )?;
                check(
                    short(&d["topic"], 32) && clean(string(&d["topic"])?) != "待核推断",
                    "topic",
                )
            } else {
                check(exact(d, &["person", "source", "matter"]), "item")
            }
        }
        _ => Err("control"),
    }
}
fn seal(scope: &V, n: &V, prev: &V) -> String {
    digest(&json!([
        "contact/1",
        scope,
        n["id"],
        n["event"],
        prev,
        n["kind"],
        n["title"],
        n["body"],
        n["occurred"],
        n["until"]
    ]))
}
pub(crate) fn identifier(v: &View, tok: &str, kind: &str) -> Result<String> {
    check(key(tok), "stamp")?;
    Ok(format!(
        "{kind}-{}",
        &digest(&json!([v.head, tok, kind]))[..32]
    ))
}
pub(crate) fn annotate(
    v: &View,
    tok: &str,
    kind: &str,
    d: &V,
    prior: Option<&Row>,
    until: &V,
    correct: bool,
) -> Result<V> {
    validate(kind, d)?;
    let id = identifier(v, tok, kind)?;
    let prev = json!(prior.map(Row::id));
    let mut n = json!({"id":id,"kind":kind,"part":"contacts","title":kind,"body":canonical(d),"event":prior.map_or(id.as_str(),|r|r.note["event"].as_str().unwrap()),"occurred":if correct{prior.ok_or("control")?.note["occurred"].clone()}else{json!(stamp(v.at))},"role":"control","complete":false,"until":until});
    n["source"] = seal(&v.scope, &n, &prev).into();
    Ok(
        json!({"op":if correct{"correct"}else if prior.is_some(){"change"}else{"add"},"target":prev,"note":n}),
    )
}
fn decode(v: &View, r: &Row) -> Result<V> {
    let n = &r.note;
    let kind = string(&n["kind"])?;
    check(
        r.id().starts_with(&format!("{kind}-"))
            && id_str(&n["event"]).is_ok()
            && n["title"] == kind
            && n["source"] == seal(&v.scope, n, &r.card["prior"])
            && (kind == "relation" || n["until"].is_null()),
        "control",
    )?;
    let d = strict_json(string(&n["body"])?.as_bytes())?;
    validate(kind, &d)?;
    Ok(d)
}
/// 功能名：重建联系人稳定版本。适用条件：已启用联系人部件。
/// 子功能：验证每条变更的格式、摘要与连续性，忽略断裂或非活动绑定。不适用条件：不按同名推断身份。
pub(crate) fn records(v: &View, expired: bool) -> Vec<Record<'_>> {
    let mut map = HashMap::<String, usize>::new();
    let mut list = Vec::<Record>::new();
    for r in v.controls.iter().filter(|r| {
        r.note["part"] == "contacts" && r.note["kind"].as_str().is_some_and(|k| KINDS.contains(&k))
    }) {
        let Ok(d) = decode(v, r) else { continue };
        let k = r.note["event"].as_str().unwrap();
        if let Some(&i) = map.get(k) {
            let old = &mut list[i];
            if old.row.id() != r.card["prior"] || old.row.note["kind"] != r.note["kind"] {
                continue;
            }
            if ["left", "right", "matter", "person"]
                .iter()
                .any(|f| d[*f] != old.data[*f])
            {
                continue;
            }
            old.row = r;
            old.data = d;
            old.history.push(r.id().into());
        } else if r.id() == k && r.card["prior"].is_null() {
            map.insert(k.into(), list.len());
            list.push(Record {
                key: k.into(),
                row: r,
                data: d,
                history: vec![k.into()],
            });
        }
    }
    list.retain(|x| {
        x.row.card["archived"] == false
            && (x.row.live() || expired && x.row.card["state"] == "expired")
    });
    list
}

/// 功能名：装入独立的星河展览或旧书修复演练材料。适用条件：持有人已选择练习库。
/// 子功能：以实际版本生成编号和归档标记，按北京时间放置跨日原件。不适用条件：不将固定身份写入真实资料库。
pub(crate) fn example(log: &crate::Ledger, v: &View, token: &str, life: bool) -> Result<Vec<V>> {
    use chrono::{Duration, NaiveTime, TimeZone};
    let zone = crate::planner::zone();
    let now = v.at.with_timezone(&zone);
    let today = now.date_naive()
        - Duration::days(i64::from(
            now.time() < NaiveTime::from_hms_opt(15, 30, 0).unwrap(),
        ));
    let raw = if life {
        include_bytes!("../assets/life_example.json").as_slice()
    } else {
        include_bytes!("../assets/contact_example.json").as_slice()
    };
    let entries = strict_json(raw)?;
    let mut people = HashMap::<String, V>::new();
    let mut changes = Vec::<V>::new();
    for e in array(&entries)? {
        let kind = val(&e["kind"]);
        if let Some(tag) = e["tag"].as_str() {
            let mut data = e["payload"].clone();
            for field in ["person", "left", "right"] {
                if let Some(id) = people.get(val(&data[field])) {
                    data[field] = id.clone()
                }
            }
            let change = annotate(v, tag, kind, &data, None, &V::Null, false)?;
            if kind == "person" {
                people.insert(tag.into(), change["note"]["id"].clone());
            }
            changes.push(change)
        } else if let Some(f) = e.get("filing") {
            let n = &changes
                .iter()
                .find(|c| c["note"]["id"] == e["source"])
                .ok_or("missing_reference")?["note"];
            changes.push(crate::catalog::file_change(
                log,
                token,
                n,
                crate::catalog::filing(f)?,
                &V::Null,
            )?)
        } else {
            let id = val(&e["id"]);
            check(!v.indices.contains_key(id), "example_loaded")?;
            let mut n = e.clone();
            n["source"] = id.into();
            let occurred = if let Some(days) = e["days"].as_i64() {
                n.as_object_mut().unwrap().remove("days");
                n.as_object_mut().unwrap().remove("hour");
                let t = (today - Duration::days(days))
                    .and_hms_opt(e["hour"].as_u64().ok_or("time")? as u32, 30, 0)
                    .ok_or("time")?;
                zone.from_local_datetime(&t).single().ok_or("time")?
            } else {
                v.at
            };
            n["occurred"] = stamp(occurred).into();
            changes.push(json!({"op":"add","note":n}));
        }
    }
    Ok(changes)
}
