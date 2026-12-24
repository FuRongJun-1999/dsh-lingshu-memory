//! 自然语言变更只生成可审阅建议。持有人确认时按原句和当前证据重新计算影响。
use crate::{
    Result, check,
    clues::{any, cue, hit},
    codec::*,
    search::{clean, tokens},
    session::bindings,
    view::{Keys, Row, View, closure},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;
const CONTACT: [&str; 3] = ["change.naming", "change.topic", "change.undertaking"];
const CUES: [&str; 6] = [
    "withdraw",
    "cancel",
    "challenge",
    "correct",
    "reschedule",
    "update",
];
const FIELDS: [&str; 4] = ["time", "place", "amount", "person"];
fn contact_target(n: &V, rule: &str, s: &str) -> bool {
    if n["part"] != "contacts" {
        return false;
    }
    let original = clean(&format!("{} {}", val(&n["title"]), val(&n["body"])));
    if rule == "change.undertaking" {
        if n["kind"] != "promise" {
            return false;
        }
        let Some(m) = cue(rule).captures(s).ok().flatten() else {
            return false;
        };
        let task =
            rx!("^(?:帮忙|给[我你]|帮[我你]|一起|去|要|会|今天|明天)+").replace(&m["task"], "");
        return tokens(&task).iter().any(|k| {
            k.chars().count() == 2 && k.chars().all(char::is_alphanumeric) && original.contains(k)
        });
    }
    matches!(val(&n["kind"]), "preference" | "agreement")
        && n["role"] != "duty"
        && hit(
            if rule == "change.naming" {
                "change.name_note"
            } else {
                "change.topic_note"
            },
            &original,
        )
}
fn has_time(s: &str) -> bool {
    hit("change.time", &cue("change.street").replace_all(s, ""))
}
fn replacement_time(before: &str, after: &str) -> bool {
    !hit("change.non_time", before.trim_end())
        && has_time(&after.chars().take(20).collect::<String>())
}
fn head(s: &str) -> &str {
    s.split(['，', '。', '；', ',', ';', '!'])
        .next()
        .unwrap_or("")
}
fn arrival(s: &str) -> bool {
    let Some(m) = cue("change.early").captures(s).ok().flatten() else {
        return false;
    };
    let tail = head(&s[m.get(0).unwrap().end()..]);
    !m[1].starts_with('到') || hit("change.duration", tail) || !replacement_time("", tail)
}
fn clause(s: &str) -> (&'static str, String) {
    let mut body = s.to_owned();
    if rx!("(?:记|说|写|抄|填)(?:岔|错)了").is_match(&body) {
        body = cue("change.past_hedge").replace_all(&body, "").into_owned()
    }
    if rx!("延期|推迟|往后挪|挪到|延到|改到|改期").is_match(&body) {
        body = cue("change.no_cancel").replace_all(&body, "").into_owned()
    }
    let s = body.as_str();
    let empty = |k| (k, String::new());
    if any(&["change.tentative", "change.negated", "change.mention"], s) {
        return empty("uncertain");
    }
    let mut hits = BTreeMap::new();
    for k in CUES {
        if let Some(m) = cue(&format!("change.cue.{k}")).find(s).ok().flatten() {
            hits.insert(k, m.as_str());
        }
    }
    let mut contact = CONTACT
        .iter()
        .filter_map(|k| cue(k).find(s).ok().flatten().map(|m| (*k, m.as_str())));
    if let Some((k, term)) = contact.next() {
        if contact.next().is_some() {
            return empty("mixed");
        }
        hits.insert(
            if k == "change.undertaking" {
                "cancel"
            } else {
                "update"
            },
            term,
        );
    }
    if hits.is_empty() {
        return empty("no_cue");
    }
    if hits.contains_key("correct") {
        hits.remove("update");
    }
    if let Some(&term) = hits.get("update") {
        let (before, tail) = s.split_once(term).unwrap();
        let after = head(tail);
        if term == "改到"
            && !hit("change.schedule", before)
            && (hit("change.night", after) || hit("change.editing", s))
        {
            return empty("uncertain");
        }
        if replacement_time(before, after) {
            if hits.contains_key("reschedule")
                && !rx!("申请(?:已经|已)?(?:获批|通过)").is_match(before)
            {
                return empty("mixed");
            }
            hits.remove("update");
            hits.insert("reschedule", term);
        } else if matches!(term, "挪到" | "挪至")
            && !rx!("地点|会场|会议|活动|集合|地址|场地|房间").is_match(s)
        {
            return empty("no_cue");
        }
    }
    if hits.len() != 1 {
        return empty("mixed");
    }
    let (kind, term) = hits.pop_first().unwrap();
    if kind == "cancel" && hit("change.unchanged", s)
        || kind == "reschedule" && term.starts_with("提前") && arrival(s)
    {
        return empty("uncertain");
    }
    (kind, term.into())
}
pub(crate) fn recognize(message: &str) -> (&'static str, String, &str) {
    let none = |k| (k, String::new(), "");
    if hit("change.opt_out", message) {
        return none("opt_out");
    }
    if rx!("开玩笑|只是举例|举个例|说着玩|仅作示例|假设如下|先别当真").is_match(message)
    {
        return none("uncertain");
    }
    let mut found = vec![];
    let mut uncertain = false;
    let mut end = None;
    for m in rx!(r"[^。！？!?；;\r\n]+[。！？!?；;]*").find_iter(message) {
        let part = m.as_str();
        let mut quoted = end.is_some();
        for c in part.chars() {
            if let Some(close) = end {
                if c == close {
                    end = None
                }
            } else if let Some(close) = match c {
                '“' => Some('”'),
                '‘' => Some('’'),
                '「' => Some('」'),
                '『' => Some('』'),
                '"' | '\'' => Some(c),
                _ => None,
            } {
                quoted = true;
                end = Some(close)
            }
        }
        if quoted {
            uncertain = true;
            continue;
        }
        let normalized = clean(part);
        if hit("change.disclaimer", &normalized) {
            return none("unconfirmed");
        }
        let (kind, term) = clause(&normalized);
        if kind == "mixed" {
            return none("mixed");
        }
        if !term.is_empty() {
            found.push((kind, term, part.trim()))
        } else if kind == "uncertain" {
            uncertain = true
        }
    }
    if found.len() > 1 {
        return none("mixed");
    }
    found
        .pop()
        .unwrap_or_else(|| none(if uncertain { "uncertain" } else { "no_cue" }))
}
fn field(k: &str, s: &str) -> bool {
    hit(&format!("change.field.{k}"), s)
}
type Rank<'a> = (bool, usize, usize, Time, &'a str);
fn priority<'a>(
    r: &'a Row,
    s: &str,
    q: &Keys,
    fields: &[&'static str],
) -> Result<(Rank<'a>, &'static str)> {
    let n = &r.note;
    let title = clean(val(&n["title"]));
    let event = clean(val(&n["event"]));
    let content = clean(&format!("{} {}", val(&n["title"]), val(&n["body"]))).replace(&event, "");
    let overlap = q.intersection(&tokens(&content)).count();
    let mut matched = fields
        .iter()
        .copied()
        .filter(|k| field(k, &content))
        .collect::<Vec<_>>();
    if fields.contains(&"time")
        && (!n["due"].is_null() || has_time(&content))
        && !matched.contains(&"time")
    {
        matched.push("time")
    }
    let named = title.chars().count() >= 2 && title != event && s.contains(&title);
    let reason = if named {
        "title"
    } else {
        matched
            .first()
            .copied()
            .unwrap_or(if overlap > 0 { "terms" } else { "recent" })
    };
    Ok((
        (
            named,
            matched.len(),
            overlap,
            instant(val(&n["occurred"]))?,
            r.id(),
        ),
        reason,
    ))
}
fn loss(v: &View, available: &Keys, id: &str) -> Keys {
    if !available.contains(id) {
        return Keys::new();
    }
    let kept = closure(
        v.rows
            .iter()
            .filter(|r| r.id() != id && available.contains(r.id())),
    );
    available
        .difference(&kept)
        .filter(|k| k.as_str() != id)
        .cloned()
        .collect()
}
/// 功能名：列出变更候选和连带影响。适用条件：持有人给出完整原话和事项范围。
/// 子功能：先排除引述和不确定用语，再按明确名称、字段、词面、发生时间排序。不适用条件：不从建议自动转为提交。
pub(crate) fn suggest(v: &View, a: &V) -> Result<V> {
    let (event, msg, focus) = (&a["event"], &a["message"], &a["focus"]);
    check(text(event, 96) && text(msg, 4000), "message")?;
    check(focus.is_null() || key(val(focus)), "target")?;
    let limit = a
        .get("limit")
        .map(|n| crate::reading::number(n, 32))
        .unwrap_or(Ok(8))?;
    check(limit > 0, "budget")?;
    let (kind, term, excerpt) = recognize(val(msg));
    let empty = |status: &str| Ok(json!({"status":status,"candidates":[],"omitted":0}));
    if term.is_empty() {
        return empty(kind);
    }
    let phrase = clean(excerpt);
    let contact = CONTACT.into_iter().find(|k| hit(k, &phrase));
    let focus_text = phrase.replace(&clean(val(event)), "");
    let q = tokens(&focus_text);
    let fields = if kind == "reschedule" {
        vec!["time"]
    } else {
        FIELDS
            .into_iter()
            .filter(|f| field(f, &focus_text))
            .collect()
    };
    let mut items = vec![];
    for r in v.rows.iter().filter(|r| r.active()) {
        let n = &r.note;
        if n["event"] != *event
            || !focus.is_null() && *focus != n["id"]
            || !matches!(
                val(&n["kind"]),
                "claim"
                    | "method"
                    | "goal"
                    | "message"
                    | "event"
                    | "promise"
                    | "profile"
                    | "preference"
                    | "agreement"
            )
            || !r.confirmed()
            || n["complete"] != true
            || !array(&n["against"])?.is_empty()
            || !matches!(kind, "withdraw" | "challenge") && !r.root()
            || contact.is_some_and(|k| !contact_target(n, k, &phrase))
        {
            continue;
        }
        let (rank, reason) = priority(r, &phrase, &q, &fields)?;
        items.push((rank, reason, r))
    }
    if items.is_empty() {
        return empty("no_target");
    }
    if kind == "challenge" && !v.parts.iter().any(|s| s == "diary" || s == "library") {
        return empty("unavailable");
    }
    items.sort_by_key(|(rank, _, _)| std::cmp::Reverse(*rank));
    let readable = v
        .rows
        .iter()
        .filter(|r| r.readable())
        .map(|r| r.id().into())
        .collect::<Keys>();
    let mut choices = vec![];
    for (_, reason, r) in items.iter().take(limit) {
        let relation = if kind == "cancel" && r.note["kind"] == "promise" {
            "close"
        } else {
            kind
        };
        let affected = loss(v, &v.ready, r.id());
        let unreadable = if readable.len() != v.ready.len() {
            loss(v, &readable, r.id())
                .difference(&affected)
                .cloned()
                .collect::<Keys>()
        } else {
            Keys::new()
        };
        let fingerprint = digest(&json!([
            v.scope,
            v.head,
            bindings(&v.parts),
            event,
            msg,
            r.id(),
            relation,
            affected,
            unreadable
        ]));
        choices.push(json!({"relation":relation,"target":r.id(),"cue":term,"excerpt":excerpt,"reason":reason,"affected":affected,"unreadable":unreadable,"fingerprint":fingerprint}))
    }
    Ok(
        json!({"status":if items.len()>1{"choose"}else{"proposed"},"candidates":choices,"omitted":items.len()-choices.len()}),
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let a = t.args;
    if t.action == "suggest" {
        t.fields(&["event", "message"], &["focus", "limit"])?;
        return Ok(Outcome::Read(suggest(t.view, a)?));
    }
    t.fields(
        &["event", "message", "target", "fingerprint", "token"],
        &["title", "body", "due"],
    )?;
    let due = if a["due"].is_null() {
        V::Null
    } else {
        json!(normalized(val(&a["due"]))?)
    };
    let target = &a["target"];
    check(key(val(target)) && key(val(&a["token"])), "target")?;
    let review = suggest(
        t.view,
        &json!({"event":a["event"],"message":a["message"],"focus":target}),
    )?;
    let choices = array(&review["candidates"])?;
    check(
        choices.len() == 1
            && choices[0]["target"] == *target
            && choices[0]["fingerprint"] == a["fingerprint"],
        "selection",
    )?;
    let relation = val(&choices[0]["relation"]);
    let old = &t.view.row(val(target))?.note;
    let change = if matches!(relation, "withdraw" | "close") {
        check(
            a["title"].is_null() && a["body"].is_null() && due.is_null(),
            "restatement",
        )?;
        json!({"op":relation,"target":target,"utterance":a["message"]})
    } else {
        check(
            text(&a["title"], 96) && text(&a["body"], 16000),
            "restatement",
        )?;
        let id = format!(
            "review-{}",
            &digest(&json!([a["token"], a["fingerprint"]]))[..32]
        );
        let mut n = merge(
            pick(a, &["event", "title", "body"]),
            json!({"id":id,"occurred":stamp(t.now),"source":"owner"}),
        );
        if relation == "challenge" {
            check(due.is_null(), "due")?;
            let (part, kind) = if t.has("diary") {
                ("diary", "event")
            } else {
                ("library", "claim")
            };
            n = merge(n, json!({"part":part,"kind":kind,"against":[target]}));
            json!({"op":"add","note":n,"utterance":a["message"]})
        } else {
            check(
                (due.is_null() || old["kind"] == "promise")
                    && (old["due"].is_null() || !due.is_null()),
                "due",
            )?;
            n = merge(n, pick(old, &["part", "kind", "role", "until"]));
            n["due"] = due;
            let op = if relation == "correct" {
                n["occurred"] = old["occurred"].clone();
                "correct"
            } else {
                "change"
            };
            json!({"op":op,"target":target,"note":n,"utterance":a["message"]})
        }
    };
    Ok(Outcome::Write(vec![change]))
}
