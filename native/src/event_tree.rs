//! 活动树把本人指定的关系与自动提取的分支分开。未核实的相邻原句只列为待确认。
use crate::{
    Result, appointment, check,
    clues::{calendar_day, cue, full, hit, weekday},
    codec::*,
    event_links::Register,
    ledger::references,
    planner::zone,
    reconstruction::{self, generated},
    search::clean,
    trip,
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use chrono::{Datelike, Duration, NaiveDate};
use serde_json::{Value as V, json};
use std::collections::HashMap;

fn root(v: &View, book: &Register, anchor: &Row, topics: &[String]) -> Result<V> {
    if anchor.note["kind"] != "message" {
        return Ok(json!({"status":"record"}));
    }
    let event = val(&anchor.note["event"]);
    let id = anchor.id();
    let prior = book
        .items
        .values()
        .filter(|r| r.note["kind"] == "promise" && generated(r, id))
        .collect::<Vec<_>>();
    let replace = if prior.len() == 1
        && v.rows
            .iter()
            .filter(|r| {
                r.live()
                    && r.note["kind"] == "promise"
                    && r.note["event"] == event
                    && references(&r.note).any(|s| s == id)
            })
            .count()
            == 1
    {
        json!(prior[0].id())
    } else {
        V::Null
    };
    let mut r = reconstruction::reconstruct(v, event, id, topics, &replace, 262144)?;
    if r["status"] != "candidate" {
        return Ok(r);
    }
    if !replace.is_null() {
        r["replace_id"] = replace
    }
    r["registration"] = if !r["operation"].is_null() {
        "pending"
    } else if !r["replace_id"].is_null() {
        "current"
    } else if reconstruction::closed(v, event, id) {
        "closed"
    } else {
        "unbound"
    }
    .into();
    if !v.parts.iter().any(|s| s == "contacts") {
        r.as_object_mut().unwrap().remove("operation");
        r.as_object_mut().unwrap().remove("fingerprint");
        r["registration"] = "unavailable".into();
    }
    Ok(r)
}
struct Outing<'a> {
    name: &'a str,
    topics: Vec<String>,
    first: NaiveDate,
    shifts: Vec<(Time, NaiveDate)>,
}
impl<'a> Outing<'a> {
    fn new(v: &View, r: &Row, ap: &'a V, topics: &[String]) -> Result<Self> {
        let first = appointment::read(r, topics)
            .and_then(|c| c.day)
            .ok_or("event")?;
        let mut shifts = vec![];
        for x in array(&ap["timeline"])? {
            if x["change"] == "shift" {
                let c = appointment::read(v.row(val(&x["id"]))?, topics).ok_or("event")?;
                shifts.push((c.at, c.day.ok_or("event")?));
            }
        }
        let name = val(&ap["activity"]);
        let mut all = topics.to_vec();
        all.push(name.into());
        Ok(Self {
            name,
            topics: all,
            first,
            shifts,
        })
    }
    fn scoped(&self, s: &str, at: Time) -> Option<bool> {
        let on = self
            .shifts
            .iter()
            .rev()
            .find_map(|(t, d)| (*t <= at).then_some(*d))
            .unwrap_or(self.first);
        let body = clean(s);
        let qualified = body
            .split([',', '。', ';', '!', '?'])
            .filter(|p| {
                p.contains(self.name)
                    || hit("trip.sign", p)
                    || rx!("那场|这场|另一场").is_match(p)
                    || full("tree.day_mark", p.trim()).is_some()
            })
            .map(|p| cue("tree.transaction_day").replace_all(p, ""))
            .collect::<Vec<_>>()
            .join(",");
        if hit("tree.other_session", &qualified) {
            return None;
        }
        for m in cue("tree.day_mark").find_iter(qualified.as_str()) {
            let label = m.ok()?.as_str();
            if let Some(c) = full("event.weekday", label) {
                if weekday(&c[1])? != on.weekday().num_days_from_monday() {
                    return None;
                }
            } else if calendar_day(label, at)? != on {
                return None;
            }
        }
        let mut normalized = String::new();
        let mut start = 0;
        for m in cue("tree.day_mark").find_iter(body.as_str()).flatten() {
            let tail = &body[m.end()..];
            if let Some(pre) = ["的", "这场", "那场", ""].iter().find(|p| {
                tail.strip_prefix(**p)
                    .is_some_and(|s| s.starts_with(self.name))
            }) {
                normalized.push_str(&body[start..m.start()]);
                normalized.push(' ');
                start = m.end() + pre.len();
            }
        }
        normalized.push_str(&body[start..]);
        let names = appointment::names(&normalized, &self.topics);
        if names.iter().any(|x| x != self.name) {
            return None;
        }
        Some(names.contains(self.name))
    }
}
fn impact(field: &str, r: &V, ap: &V) -> &'static str {
    let status = val(&r["status"]);
    if status == "conflict" {
        "conflict"
    } else if matches!(status, "cancelled" | "refunded" | "unbought") {
        "none"
    } else if ap["state"] == "cancelled" {
        if field == "order" && status == "purchased" {
            "check_refund"
        } else {
            "paused"
        }
    } else if ap["state"] == "rescheduled"
        && r["history"]
            .as_array()
            .is_some_and(|h| h.iter().all(|x| val(&x["at"]) <= val(&ap["changed_at"])))
    {
        "recheck"
    } else {
        "none"
    }
}
type Branches = (Vec<V>, Vec<Vec<V>>);
fn branches(
    book: &Register,
    anchor: &Row,
    ap: &V,
    groups: &[&str],
    outing: &Outing,
) -> Result<Option<Branches>> {
    let mut choices = book
        .links
        .iter()
        .filter(|(_, e)| e.source == anchor.id())
        .map(|(_, e)| (e.target.as_str(), e.relation.as_str()))
        .collect::<HashMap<_, _>>();
    for (_, e) in &book.links {
        if e.relation == "contains" && e.source != anchor.id() {
            choices.insert(&e.target, "exclude");
        }
        if e.relation == "related" && e.target == anchor.id() {
            choices.insert(&e.source, "related");
        }
    }
    let known = array(&ap["timeline"])?
        .iter()
        .map(|r| val(&r["id"]).to_owned())
        .collect::<Keys>();
    let start = instant(val(&anchor.note["occurred"]))? - Duration::days(2);
    let mut notes = vec![];
    for &r in book.items.values().filter(|r| r.note["kind"] == "message") {
        let at = instant(val(&r.note["occurred"]))?;
        if at >= start {
            notes.push((at, r))
        }
    }
    if notes.len() > 4096 {
        return Ok(None);
    }
    notes.sort_by_key(|(at, r)| (*at, r.id()));
    let mut actual: Vec<(String, String, Vec<V>)> = vec![];
    let mut pending = vec![];
    let mut count = 0;
    for (i, &(at, r)) in notes.iter().enumerate() {
        let body = val(&r.note["body"]);
        if body.chars().count() > 4000 {
            return Ok(None);
        }
        let facts = trip::extract(body, groups);
        if facts.is_empty() {
            continue;
        }
        let choice = choices.get(r.id()).copied();
        if choice.is_some_and(|m| m != "contains") {
            continue;
        }
        let Some(named) = outing.scoped(body, at) else {
            continue;
        };
        let person = val(&ap["person"]);
        let prior = i.checked_sub(1).map(|j| notes[j]).filter(|(t, prior)| {
            (i < 2 || notes[i - 2].0 != *t)
                && known.contains(prior.id())
                && !person.is_empty()
                && clean(body).contains(person)
                && at > *t
                && at - *t <= Duration::minutes(2)
        });
        let method = if choice.is_some() {
            "owner"
        } else if known.contains(r.id()) {
            "anchor"
        } else if named {
            "named"
        } else if prior.is_some() {
            "pending"
        } else {
            continue;
        };
        let mut uncertain = vec![];
        for fact in facts {
            count += 1;
            if count > 64 {
                return Ok(None);
            }
            let mut row = merge(
                fact,
                json!({"id":r.id(),"revision":r.card["revision"],"at":stamp(at.with_timezone(&zone())),"known":r.learned,"method":method}),
            );
            if method == "pending" {
                row["via"] = prior.unwrap().1.id().into();
                uncertain.push(row)
            } else {
                let k = val(&row["field"]);
                let subject = if k == "bring" { val(&row["value"]) } else { "" };
                if let Some((_, _, ls)) = actual.iter_mut().find(|(f, s, _)| f == k && s == subject)
                {
                    ls.push(row)
                } else {
                    actual.push((k.into(), subject.into(), vec![row]))
                }
            }
        }
        if !uncertain.is_empty() {
            pending.push(uncertain)
        }
    }
    let mut branches = vec![];
    for (group, fields) in trip::GROUPS {
        if !groups.contains(&group) {
            continue;
        }
        let mut rows = vec![];
        for &field in fields {
            let n = rows.len();
            for (_, _, history) in actual.iter_mut().filter(|(k, _, _)| k == field) {
                let mut value = trip::resolve(history);
                value["field"] = field.into();
                value["impact"] = impact(field, &value, ap).into();
                rows.push(value);
            }
            if n == rows.len() {
                rows.push(json!({"field":field,"status":"unknown","value":null,"history":[],"sources":[],"impact":"none"}))
            }
        }
        branches.push(json!({"group":group,"items":rows}))
    }
    Ok(Some((branches, pending)))
}
pub(crate) fn tree(view: &View, a: &V) -> Result<V> {
    let event = &a["event"];
    let id = val(&a["message_id"]);
    check(text(event, 96) && key(id), "selection")?;
    let budget = a
        .get("max_bytes")
        .map(|n| crate::reading::number(n, 262144))
        .transpose()?
        .unwrap_or(32768);
    check(
        a["question"].is_null() || text(&a["question"], 256),
        "question",
    )?;
    let topics = reconstruction::topics(a)?;
    let question = a["question"].as_str();
    let groups = trip::select(question);
    if groups.is_empty() {
        return Ok(json!({"status":"no_route"}));
    }
    let book = Register::new(view, event)?;
    let Some(&anchor) = book.items.get(id) else {
        return Ok(json!({"status":"unknown"}));
    };
    let mut ap = root(view, &book, anchor, &topics)?;
    let mut result = json!({"status":"ok","branches":[],"pending":[]});
    if ap["status"] == "candidate" {
        if ap["state"] == "rescheduled" {
            let changed = view.row(val(&ap["sources"]["state"][0]))?;
            ap["changed_at"] =
                stamp(instant(val(&changed.note["occurred"]))?.with_timezone(&zone())).into();
        }
        let outing = Outing::new(view, anchor, &ap, &topics)?;
        if question.is_some_and(|s| outing.scoped(s, view.at).is_none()) {
            return Ok(json!({"status":"no_route"}));
        }
        let Some((rows, pending)) = branches(&book, anchor, &ap, &groups, &outing)? else {
            return Ok(json!({"status":"limit"}));
        };
        result["branches"] = rows.into();
        result["pending"] = json!(pending);
    }
    if question.is_none() {
        result["root"] =
            json!({"id":id,"title":anchor.note["title"],"event":event,"kind":anchor.note["kind"]});
        result["links"] = book.branch(id).into();
        result["appointment"] = ap;
    } else {
        if ap["status"] != "candidate" {
            return Ok(pick(&ap, &["status"]));
        }
        result["appointment"] = pick(&ap, &["state", "activity"])
    }
    if canonical(&result).len() > budget {
        return Ok(json!({"status":"budget"}));
    }
    Ok(result)
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    t.fields(
        &["event", "message_id"],
        &["topics", "question", "max_bytes"],
    )?;
    Ok(Outcome::Read(tree(t.view, t.args)?))
}
