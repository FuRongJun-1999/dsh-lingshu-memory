//! 持有人联系人和经历操作。专用写入入口不接受外来控制记录。
use crate::{
    Result, check,
    codec::*,
    contact::{self, annotate, identifier},
    network::{Network, category, identity, source_ok},
    view::{Keys, View},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::sync::LazyLock;
static SPEC: LazyLock<V> = LazyLock::new(|| {
    serde_json::from_str(include_str!("../assets/contact_actions.json")).expect("联系人操作字段")
});
fn schema(action: &str, a: &V, write: bool) -> Result<()> {
    let spec = SPEC.get(action).ok_or("action")?;
    let required = array(&spec[0])?;
    let optional = array(&spec[1])?;
    check(required.iter().any(|x| x == "token") == write, "action")?;
    check(
        a.as_object().is_some_and(|obj| {
            required.iter().all(|k| obj.contains_key(val(k)))
                && obj
                    .keys()
                    .all(|k| required.iter().chain(optional).any(|x| x == k.as_str()))
        }),
        "fields",
    )
}
fn relation(net: &Network, a: &V, token: &str) -> Result<Vec<V>> {
    let v = net.v;
    net.who(&a["left"])?;
    net.who(&a["right"])?;
    let old = net.prior(a, "relation")?;
    if let Some(e) = old {
        check(
            ["left", "right", "matter"]
                .iter()
                .all(|k| e.data[*k] == a[*k]),
            "wrong_lineage",
        )?
    }
    let mut data = pick(
        a,
        &["left", "right", "matter", "label", "symmetric", "evidence"],
    );
    check(a["evidence"].is_array(), "sequence")?;
    let mut extra = None;
    if !a["observation"].is_null() {
        check(
            a["evidence"] == json!([]) && text(&a["observation"], 4000),
            "observation",
        )?;
        check(v.parts.iter().any(|s| s == "diary"), "unavailable")?;
        let id = identifier(v, token, "observation")?;
        data["evidence"] = json!([id]);
        extra = Some(
            json!({"op":"add","note":{"id":id,"part":"diary","kind":"event","title":a["label"],"body":a["observation"],"event":a["matter"],"occurred":stamp(v.at),"source":id,"origin":"observed"}}),
        )
    }
    contact::validate("relation", &data)?;
    check(
        extra.is_some()
            || array(&data["evidence"])?
                .iter()
                .all(|k| source_ok(v, val(k), val(&a["matter"]))),
        "missing_reference",
    )?;
    check(
        net.taken
            .get(&identity(&data))
            .is_none_or(|k| a["previous"] == k.as_str()),
        "duplicate_relation",
    )?;
    let end = if a["until"].is_null() {
        V::Null
    } else {
        json!(normalized(val(&a["until"]))?)
    };
    let mut out = vec![annotate(
        v,
        token,
        "relation",
        &data,
        old.map(|e| e.row),
        &end,
        false,
    )?];
    out.extend(extra);
    Ok(out)
}
fn pin(net: &Network, a: &V, token: &str) -> Result<Vec<V>> {
    let v = net.v;
    let (p, k) = (val(&a["person"]), val(&a["source"]));
    net.who(&a["person"])?;
    let r = v
        .row(k)
        .ok()
        .filter(|r| r.live())
        .ok_or("missing_reference")?;
    let matter = val(&r.note["event"]);
    check(category(v, k, matter).is_some(), "missing_reference")?;
    check(!net.pins.contains(&(p.into(), k.into())), "duplicate_item")?;
    let old = net.prior(a, "contact_item")?;
    if let Some(e) = old {
        check(
            e.data["person"] == p && e.data["matter"] == matter,
            "wrong_lineage",
        )?
    }
    let d = json!({"person":p,"source":k,"matter":matter});
    Ok(vec![annotate(
        v,
        token,
        "contact_item",
        &d,
        old.map(|e| e.row),
        &V::Null,
        false,
    )?])
}
fn record(net: &Network, a: &V, tok: &str) -> Result<Vec<V>> {
    let v = net.v;
    check(v.parts.iter().any(|s| s == "diary"), "unavailable")?;
    check(matches!(val(&a["origin"]), "observed" | "stated"), "origin")?;
    check(
        short(&a["title"], 96) && text(&a["body"], 16000) && short(&a["matter"], 96),
        "content",
    )?;
    let when = instant(val(&a["occurred"]))?;
    check(when <= v.at, "future_observation")?;
    let group = array(&a["participants"]).map_err(|_| "sequence")?;
    check((1..=16).contains(&group.len()), "participants")?;
    let id = identifier(v, tok, "episode")?;
    let mut changes = vec![
        json!({"op":"add","note":{"id":id,"part":"diary","kind":"event","title":a["title"],"body":a["body"],"event":a["matter"],"occurred":stamp(when),"source":id,"origin":a["origin"]}}),
    ];
    let mut seen = Keys::new();
    for who in group {
        check(exact(who, &["person", "role"]), "participants")?;
        let p = &who["person"];
        net.who(p)?;
        check(seen.insert(val(p).into()), "participants")?;
        let d = merge(
            who.clone(),
            json!({"matter":a["matter"],"source":id,"topic":a["topic"]}),
        );
        changes.push(annotate(
            v,
            &digest(&json!([tok, p])),
            "experience",
            &d,
            None,
            &V::Null,
            false,
        )?)
    }
    Ok(changes)
}
fn experience(net: &Network, a: &V, tok: &str) -> Result<Vec<V>> {
    let v = net.v;
    net.who(&a["person"])?;
    let (p, k) = (val(&a["person"]), val(&a["source"]));
    check(
        crate::biography::kind(v, k).is_some_and(|kind| kind != "inference"),
        "missing_reference",
    )?;
    let matter = &v.row(k)?.note["event"];
    let d = merge(
        pick(a, &["person", "source", "role", "topic"]),
        json!({"matter":matter}),
    );
    contact::validate("experience", &d)?;
    let old = net.prior(a, "experience")?;
    if let Some(e) = old {
        check(
            e.data["person"] == p && e.data["matter"] == *matter,
            "wrong_lineage",
        )?
    }
    check(
        !net.experiences.iter().any(|key| {
            let item = &net.versions[key].data;
            item["person"] == p && item["source"] == k && key != val(&a["previous"])
        }),
        "duplicate_experience",
    )?;
    Ok(vec![annotate(
        v,
        tok,
        "experience",
        &d,
        old.map(|e| e.row),
        &V::Null,
        false,
    )?])
}
fn changes(t: &Task) -> Result<Vec<V>> {
    let (v, a) = (t.view, t.args);
    let tok = t.token()?;
    schema(t.action, a, true)?;
    let net = Network::build(v)?;
    match t.action {
        "save_person" => {
            let old = net.prior(a, "person")?;
            check(a.get("aliases").is_none_or(V::is_array), "sequence")?;
            let data = json!({"name":a["name"],"caption":a.get("caption").unwrap_or(&json!("")),"aliases":a.get("aliases").unwrap_or(&json!([]))});
            Ok(vec![annotate(
                v,
                tok,
                "person",
                &data,
                old.map(|e| e.row),
                &V::Null,
                false,
            )?])
        }
        "save_relation" => relation(&net, a, tok),
        "pin_contact" => pin(&net, a, tok),
        "end_relation" => {
            let old = net.current(&a["edition"], "relation")?;
            Ok(vec![annotate(
                v,
                tok,
                "relation",
                &old.data,
                Some(old.row),
                &json!(stamp(v.at)),
                true,
            )?])
        }
        "remove_contact" => Ok(net
            .removable
            .get(val(&a["edition"]))
            .ok_or("stale_target")?
            .iter()
            .map(|id| json!({"op":"withdraw","target":id}))
            .collect()),
        "save_experience" => experience(&net, a, tok),
        "record_experience" => record(&net, a, tok),
        _ => Err("action"),
    }
}
fn read(view: &View, action: &str, args: &V) -> Result<V> {
    schema(action, args, false)?;
    let net = Network::build(view)?;
    if action.starts_with("life_") || action == "person_life" {
        crate::biography::read(&net, action, args)
    } else {
        net.read(action, args)
    }
}
pub(crate) fn from_session(v: &View, request: &V) -> Result<V> {
    let mut a = request.clone();
    let action = a
        .as_object_mut()
        .ok_or("request")?
        .remove("action")
        .ok_or("action")?;
    read(v, val(&action), &a)
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    if SPEC[t.action][0]
        .as_array()
        .is_some_and(|s| s.iter().any(|k| k == "token"))
    {
        return Ok(Outcome::Write(changes(t)?));
    }
    let mut a = t.args.clone();
    let mut parse = |k: &str| -> Result<Time> {
        if let Some(s) = a.as_object_mut().unwrap().remove(k) {
            instant(val(&s))
        } else {
            Ok(t.now)
        }
    };
    let at = parse("valid_at")?;
    let known = parse("known_by")?;
    check(at <= t.now && known <= t.now, "time")?;
    let view;
    let v = if at == t.now && known == t.now {
        t.view
    } else {
        view = View::build(t.log, at, known, None, t.parts)?;
        &view
    };
    Ok(Outcome::Read(read(v, t.action, &a)?))
}
