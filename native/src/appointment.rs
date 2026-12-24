//! 从直接陈述提取约定。相对时间以原句发生日计算，确认时重新检查原件与指纹。
use crate::{
    Result, check,
    clues::{any, calendar_day, cue, full, hit, number, weekday},
    codec::*,
    search::clean,
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use chrono::{Duration, NaiveDate, NaiveTime, TimeZone};
use fancy_regex::Captures;
use serde_json::{Value as V, json};

fn clock(c: &Captures<'_, str>, label: &str) -> Option<NaiveTime> {
    let get = |name: &str| c.name(name).map_or("", |m| m.as_str());
    let s = get("hour");
    if !s.is_ascii()
        && !matches!(
            s,
            "一" | "二"
                | "两"
                | "三"
                | "四"
                | "五"
                | "六"
                | "七"
                | "八"
                | "九"
                | "十"
                | "十一"
                | "十二"
        )
    {
        return None;
    }
    let mut hour = number(s) as u32;
    let min = match get("minute") {
        "半" => 30,
        "" => get("digits").parse().unwrap_or(0),
        t => t.strip_suffix('分')?.parse().ok()?,
    };
    let period = match (label, get("period")) {
        ("明早", "") => "早上",
        ("明晚", "") => "晚上",
        ("明早" | "明晚", _) => return None,
        (_, p) => p,
    };
    match period {
        "下午" | "晚上" if (1..=11).contains(&hour) => hour += 12,
        "下午" | "晚上" => return None,
        "中午" if hour == 12 => {}
        "中午" => return None,
        "" if !get("digits").is_empty() || hour >= 12 => {}
        "" => return None,
        _ if hour <= 11 => {}
        _ => return None,
    }
    NaiveTime::from_hms_opt(hour, min, 0)
}
fn when(body: &str, occurred: Time) -> Option<(&str, Time)> {
    let mut days = cue("ap.day").find_iter(body);
    let mut times = cue("ap.time").captures_iter(body);
    let d = days.next()?.ok()?;
    let c = times.next()?.ok()?;
    let t = c.get(0)?;
    if days.next().is_some()
        || times.next().is_some()
        || !body
            .get(d.end()..t.start())?
            .trim_matches([' ', ',', '，'])
            .is_empty()
    {
        return None;
    }
    let date = calendar_day(d.as_str(), occurred)?;
    let at = clock(&c, d.as_str())?;
    let due = occurred
        .offset()
        .from_local_datetime(&date.and_time(at))
        .single()?;
    (due > occurred && due - occurred <= Duration::days(14))
        .then_some((&body[d.start()..t.end()], due))
}
fn eligible(r: &Row) -> bool {
    let n = &r.note;
    r.root()
        && n["part"] == "diary"
        && n["kind"] == "message"
        && n["origin"] == "stated"
        && n["against"].as_array().is_some_and(|x| x.is_empty())
}
pub(crate) fn message(r: &Row) -> bool {
    eligible(r) && r.note["role"] == "normal" && r.note["complete"] == true
}
fn proposal(view: &View, event: &str, id: &str) -> Option<V> {
    let r = view.row(id).ok()?;
    let n = &r.note;
    if !r.readable()
        || !eligible(r)
        || n["event"] != event
        || val(&n["body"]).chars().count() > 4000
    {
        return None;
    }
    let s = clean(val(&n["body"]));
    if !hit("ap.commit", &s) || any(&["change.tentative", "change.opt_out", "ap.stop"], &s) {
        return None;
    }
    let (phrase, due) = when(&s, instant(val(&n["occurred"])).ok()?)?;
    if due <= view.at.max(view.known) || !view.event_ids(event).contains(id) {
        return None;
    }
    Some(
        json!({"scope":view.scope,"head":view.head,"event":event,"message_id":id,"phrase":phrase,"due":stamp(due)}),
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let writing = t.action == "confirm_appointment";
    if writing {
        t.fields(
            &["event", "message_id", "title", "fingerprint", "token"],
            &["replace_id"],
        )?
    } else {
        t.fields(&["event", "message_id", "title"], &["replace_id"])?
    }
    let a = t.args;
    let (event, id, title, prior) = (&a["event"], &a["message_id"], &a["title"], &a["replace_id"]);
    check(text(event, 96) && key(val(id)), "selection")?;
    let Some(p) = proposal(t.view, val(event), val(id)) else {
        check(!writing, "proposal")?;
        return Ok(Outcome::Read(json!({"status":"unknown"})));
    };
    let fingerprint = digest(&json!([p, title, prior]));
    if !writing {
        return Ok(Outcome::Read(
            json!({"status":"candidate","title":title,"replace_id":prior,"phrase":p["phrase"],"due":p["due"],"message_id":id,"fingerprint":fingerprint}),
        ));
    }
    check(a["fingerprint"] == fingerprint, "proposal")?;
    check(short(title, 96) && key(val(&a["token"])), "appointment")?;
    check(t.has("contacts"), "unavailable")?;
    let source = &t.view.row(val(id))?.note;
    if !prior.is_null() {
        check(
            key(val(prior)) && t.view.event_ids(val(event)).contains(val(prior)),
            "appointment",
        )?;
        let old = &t.view.row(val(prior))?.note;
        check(
            old["part"] == "contacts" && old["kind"] == "promise" && old["against"] == json!([]),
            "appointment",
        )?;
    } else {
        check(
            !rx!("改到|改为|改期").is_match(val(&source["body"])),
            "appointment",
        )?;
    }
    let ident = format!("appointment-{}", &digest(&json!([event, id]))[..32]);
    Ok(Outcome::Write(vec![
        json!({"op":if prior.is_null(){"add"}else{"change"},"target":prior,"note":{
        "id":ident,"part":"contacts","kind":"promise","title":title,"body":title,"event":event,"occurred":stamp(t.now),"source":source["source"],"role":"duty","due":p["due"],"paths":[[id]]}}),
    ]))
}

pub(crate) struct Clue<'a> {
    pub row: &'a Row,
    pub at: Time,
    pub names: Keys,
    pub person: Option<String>,
    pub place: Option<String>,
    pub day: Option<NaiveDate>,
    pub clock: Option<NaiveTime>,
    pub weekday: Option<u32>,
    pub meeting: bool,
    pub commit: bool,
    pub change: Option<&'static str>,
    pub uncertain: bool,
}
fn words(pattern: &str, body: &str) -> Keys {
    cue(pattern)
        .captures_iter(body)
        .flatten()
        .filter_map(|c| c.get(1).map(|x| x.as_str().to_owned()))
        .collect()
}
pub(crate) fn names(body: &str, topics: &[String]) -> Keys {
    let mut found = words("event.activity", body);
    for term in topics {
        if body.match_indices(term).any(|(i,_)|i==0||rx!("(?:[ ,。!、]|参加|去|那个|这次|下次|还有|关于|周[一二三四五六日天]|今天|明天|后天|取消)$").is_match(&body[..i])){
            found.insert(term.clone());
        }
    }
    found
        .iter()
        .filter(|s| !found.iter().any(|o| s != &o && o.contains(s.as_str())))
        .cloned()
        .collect()
}
fn direct(body: &str, names: &Keys, cancel: bool) -> bool {
    for clause in body.split(['。', '!']) {
        if !hit(
            if cancel {
                "event.cancel"
            } else {
                "event.shift"
            },
            clause,
        ) || any(&["event.negative", "event.secondary"], clause)
        {
            continue;
        }
        for name in names {
            for (i, _) in clause.match_indices(name) {
                let tail = &clause[i + name.len()..];
                if cancel{
                    if rx!(r"^(?:的)?(?:活动|集合时间|时间|安排)?(?:[, ]|今天)?(?:已经|已|正式|临时|确定)?(?:取消|作废|不去了|不用去了|不参加了)(?:了|啦|了啊)?(?:[, ]|$)").is_match(tail)
                        ||(rx!("取消去?$").is_match(&clause[..i])&&rx!("^(?:的)?(?:活动|集合时间|时间|安排)?了?$").is_match(tail)){return true}
                }else if rx!("^(?:的)?(?:活动|集合时间|时间|安排)?(?:[, ]|今天)?(?:已经|已|正式|临时|确定)?(?:改到|改为|改成|改在|改期|延期|推迟|提前到)").is_match(tail){return true}
            }
        }
    }
    false
}
fn appointment_text(s: String) -> String {
    if !hit("event.trip", &s) {
        return s;
    }
    if hit("event.conditional", &s) {
        return String::new();
    }
    let body = rx!("但是|不过|然而|可是|但").replace_all(&s, ",");
    body.split([',', '。', '!', ';'])
        .filter(|p| {
            !hit("event.trip", p)
                || (hit("event.meet", &body)
                    && rx!("(?:拼车|顺风车)去").is_match(p)
                    && !any(&["event.shift", "event.cancel", "event.negative"], p))
                || (hit("event.meet", p) && !rx!("门票|车票|拼车.{0,8}改|取消|开售").is_match(p))
        })
        .collect::<Vec<_>>()
        .join(",")
}
fn single(items: Keys) -> Option<String> {
    if items.len() == 1 {
        items.into_iter().next()
    } else {
        None
    }
}
/// 功能名：提取一个直接陈述中的活动与变更。适用条件：已经审查来源和字数。
/// 子功能：分别识别人、地点、时间和明确改期；多个候选保留不确定状态。不适用条件：不把否定、转述或车票变动写入日程。
pub(crate) fn read<'a>(r: &'a Row, topics: &[String]) -> Option<Clue<'a>> {
    let at = instant(val(&r.note["occurred"])).ok()?;
    let s = clean(val(&r.note["body"]));
    if any(&["change.opt_out", "change.mention"], &s) {
        return None;
    }
    let body = appointment_text(s);
    if body.trim_matches([' ', ',']).is_empty() {
        return None;
    }
    let names = names(&body, topics);
    let cancel = direct(&body, &names, true);
    let shift = direct(&body, &names, false);
    let competing = !names.is_empty() && hit("event.cancel", &body) && hit("event.shift", &body);
    let mixed = competing || any(&["change.tentative", "event.unclear"], &body);
    if mixed && !(competing || (cancel || shift) && body.contains([',', '。', '!'])) {
        return None;
    }
    if !(cancel || shift || competing) && any(&["event.shift", "event.cancel"], &body) {
        return None;
    }
    if !cancel && rx!("不去|不约|不在|不见|没约|不碰头|不集合|不参加").is_match(&body)
    {
        return None;
    }
    let people = words("event.person", &body);
    let places = words("event.place", &body);
    let days = body
        .split([',', '。', '!'])
        .filter(|p| {
            any(&["ap.time", "event.meet", "event.shift"], p)
                || names.iter().any(|n| p.contains(n))
                || full("ap.day", p.trim()).is_some()
        })
        .flat_map(|p| cue("ap.day").find_iter(p).flatten())
        .collect::<Vec<_>>();
    let weekdays = cue("event.weekday")
        .captures_iter(body.as_str())
        .flatten()
        .collect::<Vec<_>>();
    let times = cue("ap.time")
        .captures_iter(body.as_str())
        .flatten()
        .collect::<Vec<_>>();
    let label = if days.len() == 1 {
        days[0].as_str()
    } else {
        ""
    };
    let day = calendar_day(label, at);
    let clock = if times.len() == 1 {
        clock(&times[0], label)
    } else {
        None
    };
    let wd = if weekdays.len() == 1 {
        weekday(&weekdays[0][1])
    } else {
        None
    };
    let uncertain = mixed
        || [
            people.len(),
            places.len(),
            names.len(),
            days.len(),
            times.len(),
            weekdays.len(),
        ]
        .iter()
        .any(|n| *n > 1)
        || cancel && shift
        || !days.is_empty() && day.is_none()
        || !times.is_empty() && clock.is_none()
        || day.is_some() && !weekdays.is_empty();
    Some(Clue {
        row: r,
        at,
        names,
        person: single(people),
        place: single(places),
        day,
        clock,
        weekday: wd,
        meeting: hit("event.meet", &body),
        commit: hit("ap.commit", &body),
        change: if competing {
            Some("mixed")
        } else if cancel {
            Some("cancel")
        } else if shift {
            Some("shift")
        } else {
            None
        },
        uncertain,
    })
}
