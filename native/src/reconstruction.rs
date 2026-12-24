//! 限定同一事项、两周窗口和原句来源，重建约定的完整变更时间线。
use crate::{
    Result,
    appointment::{self, Clue},
    check,
    codec::*,
    ledger::references,
    search::clean,
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use chrono::{Datelike, Duration, NaiveDate, NaiveTime, TimeZone};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;

pub(crate) fn topics(a: &V) -> Result<Vec<String>> {
    let Some(ls) = a.get("topics") else {
        return Ok(vec![]);
    };
    check(ls.is_array(), "sequence")?;
    strings(ls, 16, |v| {
        text(v, 48) && clean(val(v)) == val(v) && val(v).chars().count() >= 2
    })
    .map_err(|_| "topics")
}
fn compatible(anchor: &Clue, c: &Clue) -> bool {
    anchor.meeting
        && c.meeting
        && anchor.place.is_some()
        && c.place == anchor.place
        && (c.clock == anchor.clock && anchor.clock.is_some() || c.day == anchor.day)
        && (c.clock.is_none() || c.clock == anchor.clock)
        && (c.day.is_none() || c.day == anchor.day)
        && (c.weekday.is_none()
            || c.weekday == anchor.day.map(|d| d.weekday().num_days_from_monday()))
        && (anchor.person.is_none() || c.person.is_none() || c.person == anchor.person)
        && c.change.is_none()
}
fn reason(status: &str, why: &str) -> V {
    json!({"status":status,"reason":why})
}
fn combine(view: &View, anchor: &Clue, clues: &[&Clue], name: &str) -> V {
    let mut sources: BTreeMap<_, Vec<&str>> =
        ["person", "place", "day", "clock", "activity", "state"]
            .into_iter()
            .map(|s| (s, vec![]))
            .collect();
    let mut state = "planned";
    let mut last = None;
    let mut timeline = Vec::new();
    let (mut person, mut place, mut on, mut at): (
        Option<&str>,
        Option<&str>,
        Option<NaiveDate>,
        Option<NaiveTime>,
    ) = (None, None, None, None);
    for r in clues {
        let k = r.row.id();
        if r.uncertain {
            return reason("ambiguous", "multiple_values");
        }
        if let Some(change) = r.change {
            if r.at <= anchor.at || last == Some(r.at) {
                return reason("ambiguous", "order");
            }
            if state == "cancelled" {
                return reason("ambiguous", "after_cancel");
            }
            if change == "cancel" {
                state = "cancelled"
            } else {
                if r.day.is_none() || r.clock.is_none() {
                    return reason("incomplete", "reschedule");
                }
                state = "rescheduled";
                on = None;
                at = None;
                sources.insert("day", vec![]);
                sources.insert("clock", vec![]);
            }
            last = Some(r.at);
            sources.insert("state", vec![k]);
        } else if last.is_some() && (state == "cancelled" || last == Some(r.at)) {
            return reason("ambiguous", "order");
        }
        if (r.meeting || r.commit) && r.change.is_none() && sources["state"].is_empty() {
            sources.insert("state", vec![k]);
        }
        if r.names.contains(name) {
            sources.get_mut("activity").unwrap().push(k);
        }
        macro_rules! absorb {
            ($field:literal,$saved:ident,$item:expr) => {
                if let Some(x) = $item {
                    if $saved.is_some_and(|old| old != x) {
                        return reason("ambiguous", $field);
                    }
                    $saved = Some(x);
                    sources.get_mut($field).unwrap().push(k);
                }
            };
        }
        absorb!("person", person, r.person.as_deref());
        absorb!("place", place, r.place.as_deref());
        absorb!("day", on, r.day);
        absorb!("clock", at, r.clock);
        if let Some(w) = r.weekday
            && on
                .or(anchor.day)
                .is_none_or(|d| d.weekday().num_days_from_monday() != w)
        {
            return reason("ambiguous", "weekday");
        }
        timeline.push(json!({"id":k,"revision":r.row.card["revision"],"occurred":r.row.note["occurred"],"learned":r.row.learned,"body":r.row.note["body"],"change":r.change}));
    }
    let (Some(day), Some(clock)) = (on, at) else {
        return reason("incomplete", "appointment");
    };
    if !clues
        .iter()
        .any(|r| (r.commit || r.meeting) && r.change.is_none())
    {
        return reason("incomplete", "appointment");
    }
    let mut offsets = clues
        .iter()
        .filter(|r| sources["day"].contains(&r.row.id()) || sources["clock"].contains(&r.row.id()))
        .map(|r| r.at.offset());
    let Some(offset) = offsets.next() else {
        return reason("ambiguous", "timezone");
    };
    if offsets.any(|x| x != offset) {
        return reason("ambiguous", "timezone");
    }
    let Some(due) = offset.from_local_datetime(&day.and_time(clock)).single() else {
        return reason("ambiguous", "timezone");
    };
    if state != "cancelled" && due <= view.at.max(view.known) {
        return reason("unknown", "past");
    }
    json!({"status":"candidate","activity":name,"person":person,"place":place,"due":(state!="cancelled").then(||stamp(due)),"state":state,"sources":sources,"timeline":timeline})
}
fn summary(r: &V) -> String {
    ["activity", "person", "place"]
        .iter()
        .filter_map(|k| r[*k].as_str())
        .collect::<Vec<_>>()
        .join(" · ")
}
pub(crate) fn closed(view: &View, event: &str, id: &str) -> bool {
    view.rows.iter().any(|r| {
        r.card["state"] == "closed"
            && r.note["event"] == event
            && r.note["kind"] == "promise"
            && references(&r.note).any(|k| k == id)
    })
}
pub(crate) fn generated(r: &Row, id: &str) -> bool {
    (r.id().starts_with("reconstructed-") || r.id().starts_with("appointment-"))
        && r.note["paths"].as_array().is_some_and(|p| p.len() == 1)
        && r.note["paths"][0][0] == id
}
fn binding(view: &View, event: &str, id: &str, replace: &V, r: &V, ready: &Keys) -> Result<V> {
    let prior = view
        .rows
        .iter()
        .filter(|p| {
            let n = &p.note;
            p.live()
                && n["event"] == event
                && n["part"] == "contacts"
                && n["kind"] == "promise"
                && n["paths"].as_array().is_some_and(|ls| {
                    ls.iter()
                        .any(|path| path.as_array().is_some_and(|ps| ps.iter().any(|m| m == id)))
                })
        })
        .collect::<Vec<_>>();
    if !replace.is_null() {
        check(
            prior.len() == 1
                && prior[0].id() == val(replace)
                && ready.contains(val(replace))
                && prior[0].note["against"] == json!([])
                && generated(prior[0], id),
            "event_target",
        )?;
        let n = &prior[0].note;
        if n["title"] == r["activity"]
            && n["body"] == summary(r)
            && !n["due"].is_null()
            && n["due"] == r["due"]
            && array(&n["paths"][0])?
                .iter()
                .map(val)
                .collect::<std::collections::BTreeSet<_>>()
                == array(&r["timeline"])?
                    .iter()
                    .map(|x| val(&x["id"]))
                    .collect()
        {
            return Ok(V::Null);
        }
        return Ok(json!(if r["state"] == "cancelled" {
            "close"
        } else {
            "change"
        }));
    }
    if !prior.is_empty() || r["state"] == "cancelled" || closed(view, event, id) {
        return Ok(V::Null);
    }
    Ok(json!("add"))
}
/// 功能名：从可读原句生成待复核的约定。适用条件：给定事项、锚点和可选的主题。
/// 子功能：重放改期与取消，检查归属、冲突、时区和规范字节数。不适用条件：不在还原阶段改写账本。
pub(crate) fn reconstruct(
    view: &View,
    event: &str,
    id: &str,
    topics: &[String],
    prior: &V,
    budget: usize,
) -> Result<V> {
    let ready = view.event_ids(event);
    let unknown = json!({"status":"unknown"});
    if !ready.contains(id) {
        return Ok(unknown);
    }
    let original = view.row(id)?;
    if !appointment::message(original) {
        return Ok(unknown);
    }
    let occurred = instant(val(&original.note["occurred"]))?;
    let limit = json!({"status":"limit"});
    if val(&original.note["body"]).chars().count() > 4000 || view.at - occurred > Duration::days(14)
    {
        return Ok(limit);
    }
    let Some(anchor) =
        appointment::read(original, topics).filter(|c| c.day.is_some() && c.change.is_none())
    else {
        return Ok(reason("incomplete", "anchor"));
    };
    if anchor.uncertain {
        return Ok(reason("ambiguous", "anchor"));
    }
    let mut clues = vec![];
    let mut size = 0;
    for k in &ready {
        let r = view.row(k)?;
        if !appointment::message(r)
            || instant(val(&r.note["occurred"]))? - occurred < Duration::days(-2)
        {
            continue;
        }
        size += 1;
        if val(&r.note["body"]).chars().count() > 4000 || size > 4096 {
            return Ok(limit);
        }
        if let Some(c) = appointment::read(r, topics) {
            clues.push(c)
        }
    }
    let mut names = anchor.names.clone();
    if names.is_empty() {
        for r in &clues {
            if compatible(&anchor, r) {
                names.extend(r.names.iter().cloned())
            }
        }
    }
    if names.len() != 1 {
        return Ok(reason(
            if names.is_empty() {
                "incomplete"
            } else {
                "ambiguous"
            },
            "activity",
        ));
    }
    let name = names.first().unwrap();
    let mut used = clues
        .iter()
        .filter(|c| {
            c.row.id() == id
                || c.names.contains(name)
                    && (c.commit
                        || c.meeting
                        || c.person.is_some()
                        || c.place.is_some()
                        || c.day.is_some()
                        || c.clock.is_some()
                        || c.change.is_some())
        })
        .collect::<Vec<_>>();
    if used.len() > 32 {
        return Ok(limit);
    }
    used.sort_by_key(|r| (r.at, r.row.id()));
    let mut result = combine(view, &anchor, &used, name);
    if result["status"] != "candidate" {
        return Ok(result);
    }
    result["operation"] = binding(view, event, id, prior, &result, &ready)?;
    result["fingerprint"] = digest(&json!([
        view.scope,
        view.head,
        crate::session::bindings(&view.parts),
        event,
        id,
        topics,
        prior,
        result
    ]))
    .into();
    if canonical(&result).len() > budget {
        return Ok(json!({"status":"budget"}));
    }
    Ok(result)
}
pub(crate) fn current(view: &View, r: &Row) -> bool {
    if !r.id().starts_with("reconstructed-") {
        return true;
    }
    let n = &r.note;
    let title = val(&n["title"]);
    if !key(val(&n["paths"][0][0]))
        || !(2..=48).contains(&title.chars().count())
        || clean(title) != title
        || n["due"].is_null()
    {
        return false;
    }
    reconstruct(
        view,
        val(&n["event"]),
        val(&n["paths"][0][0]),
        &[title.into()],
        &V::Null,
        262144,
    )
    .is_ok_and(|x| {
        x["status"] == "candidate"
            && x["state"] != "cancelled"
            && x["activity"] == title
            && x["due"] == n["due"]
            && n["body"] == summary(&x)
    })
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let write = t.action == "confirm_event";
    let opt = ["topics", "replace_id", "max_bytes"];
    if write {
        t.fields(&["event", "message_id", "fingerprint", "token"], &opt)?
    } else {
        t.fields(&["event", "message_id"], &opt)?
    }
    let a = t.args;
    let (event, id, prior) = (&a["event"], &a["message_id"], &a["replace_id"]);
    check(
        text(event, 96) && key(val(id)) && (prior.is_null() || key(val(prior))),
        "selection",
    )?;
    let topics = topics(a)?;
    let budget = a
        .get("max_bytes")
        .map(|n| crate::reading::number(n, 262144))
        .transpose()?
        .unwrap_or(8192);
    let r = reconstruct(t.view, val(event), val(id), &topics, prior, budget)?;
    if !write {
        return Ok(Outcome::Read(r));
    }
    check(
        !r["operation"].is_null() && r["fingerprint"] == a["fingerprint"],
        "proposal",
    )?;
    check(t.has("contacts"), "unavailable")?;
    let change = if r["operation"] == "close" {
        let row = t.view.row(val(&r["sources"]["state"][0]))?;
        json!({"op":"close","target":prior,"utterance":row.note["body"]})
    } else {
        let source = t.view.row(val(id))?;
        let mut path = vec![id];
        for item in array(&r["timeline"])? {
            if !path.contains(&&item["id"]) {
                path.push(&item["id"])
            }
        }
        let ident = format!(
            "reconstructed-{}",
            &digest(&json!([event, id, prior]))[..32]
        );
        json!({"op":r["operation"],"target":prior,"note":{"id":ident,"part":"contacts","kind":"promise","title":r["activity"],"body":summary(&r),"event":event,"occurred":stamp(t.now),"source":source.note["source"],"role":"duty","due":r["due"],"paths":[path]}})
    };
    Ok(Outcome::Write(vec![change]))
}
