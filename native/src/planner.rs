//! 规划与验收。日程、承诺、阶段报告独立记录。
use crate::{
    Result,
    catalog::{annotation, decode},
    check,
    codec::*,
    view::{Keys, Row, View, closure},
    workflow::{Outcome, Task},
};
use chrono::{Duration, FixedOffset, NaiveTime, TimeZone};
use regex::Regex;
use serde_json::{Value as V, json};
use std::collections::BTreeMap;
type Map<T> = BTreeMap<String, T>;
const UNITS: [&str; 17] = [
    "件", "份", "人", "次", "项", "场", "条", "天", "页", "分钟", "秒", "千克", "克", "米", "元",
    "分", "字节",
];
fn defaults() -> V {
    json!({"day":null,"time":null,"important":null,"urgent":false,"owner":null,"parent":null,"handled":false,"check":null})
}
fn part(k: &str) -> &'static str {
    match k {
        "event" => "diary",
        "goal" => "library",
        "promise" | "agreement" => "contacts",
        _ => "",
    }
}
pub fn zone() -> FixedOffset {
    FixedOffset::east_opt(28800).unwrap()
}
pub fn label(v: &V, max: usize) -> bool {
    static BAD: std::sync::LazyLock<Regex> =
        std::sync::LazyLock::new(|| Regex::new(r"[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]").unwrap());
    text(v, max)
        && v.as_str()
            .is_some_and(|s| s.trim() == s && !BAD.is_match(s))
}
pub fn moment(d: &V, clock: &V, z: FixedOffset) -> Result<Option<Time>> {
    if d.is_null() {
        check(clock.is_null(), "plan_date")?;
        return Ok(None);
    }
    let date = day(d.as_str().ok_or("plan_date")?).map_err(|_| "plan_date")?;
    let tm = if clock.is_null() {
        NaiveTime::from_hms_micro_opt(23, 59, 59, 999999).unwrap()
    } else {
        let s = clock.as_str().ok_or("plan_date")?;
        check(
            s.len() == 5 && s.as_bytes()[2] == b':' && s.is_ascii(),
            "plan_date",
        )?;
        let t = NaiveTime::parse_from_str(s, "%H:%M").map_err(|_| "plan_date")?;
        check(t.format("%H:%M").to_string() == s, "plan_date")?;
        t
    };
    z.from_local_datetime(&date.and_time(tm))
        .single()
        .map(Some)
        .ok_or("plan_time_zone")
}
fn measurement(d: &V) -> bool {
    d["unit"].as_str().is_some_and(|s| UNITS.contains(&s))
        && d["value"].as_u64().is_some_and(|n| n <= 1_000_000_000)
        && d.get("sha256").is_none_or(|v| {
            v.as_str().is_some_and(|s| {
                s.len() == 64
                    && s.bytes()
                        .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            })
        })
}
pub fn settings(raw: &V) -> Result<V> {
    let mut p = defaults();
    for (k, v) in raw.as_object().ok_or("plan_fields")? {
        *p.get_mut(k).ok_or("plan_fields")? = v.clone();
    }
    moment(&p["day"], &p["time"], zone())?;
    check(
        (p["owner"].is_null() || label(&p["owner"], 48))
            && (p["important"].is_null() || p["important"].is_boolean())
            && p["urgent"].is_boolean()
            && p["handled"].is_boolean()
            && (p["parent"].is_null() || id_str(&p["parent"]).is_ok()),
        "plan_fields",
    )?;
    let c = &p["check"];
    if !c.is_null() {
        check(
            fields(c, &["fact", "rule", "value", "unit", "sha256"])
                && id_str(&c["fact"]).is_ok()
                && id_str(&c["rule"]).is_ok()
                && measurement(c)
                && !p["owner"].is_null()
                && !p["day"].is_null(),
            "plan_check",
        )?
    }
    Ok(p)
}
pub(crate) fn report(d: &V) -> Result<V> {
    check(
        fields(d, &["unit", "value", "reviewer", "source", "sha256"])
            && measurement(d)
            && label(&d["reviewer"], 48)
            && id_str(&d["source"]).is_ok(),
        "plan_result",
    )?;
    Ok(d.clone())
}
pub(crate) fn norm(v: &V) -> String {
    crate::search::clean(v.as_str().unwrap_or("")).replace(' ', "")
}
pub(crate) fn role(r: &Row) -> Option<&'static str> {
    let n = &r.note;
    if !r.root() || n["against"] != json!([]) {
        return None;
    }
    match (
        n["part"].as_str()?,
        n["kind"].as_str()?,
        n["origin"].as_str()?,
    ) {
        ("diary", "event", "observed") => Some("fact"),
        ("library", "method", "stated") => Some("rule"),
        _ => None,
    }
}
fn conditions(n: &V, spec: &V, sources: &Map<&Row>) -> Vec<&'static str> {
    if n["part"] != "library" || n["kind"] != "goal" {
        return vec!["check"];
    }
    let mut found = Keys::from([norm(&n["source"])]);
    let mut gaps = vec![];
    for k in ["fact", "rule"] {
        match spec[k].as_str().and_then(|s| sources.get(s)) {
            Some(r) if r.note["event"] == n["event"] && role(r) == Some(k) => {
                if !found.insert(norm(&r.note["source"])) {
                    gaps.push("lineage")
                }
            }
            _ => gaps.push(k),
        }
    }
    gaps
}
fn judge(n: &V, p: &V, sources: &Map<&Row>, report: &V) -> &'static str {
    let spec = &p["check"];
    if spec.is_null() {
        return "unset";
    }
    if report.is_null() {
        return "awaiting";
    }
    let source = norm(&report["source"]);
    if norm(&report["reviewer"]) == norm(&p["owner"])
        || source == norm(&n["source"])
        || ["fact", "rule"].iter().any(|k| {
            spec[*k]
                .as_str()
                .and_then(|id| sources.get(id))
                .is_some_and(|r| source == norm(&r.note["source"]))
        })
    {
        return "dependent";
    }
    if report["unit"] != spec["unit"] {
        "unit"
    } else if report["value"] != spec["value"] {
        "mismatch"
    } else if !spec["sha256"].is_string() {
        "matched"
    } else if report["sha256"] == spec["sha256"] {
        "passed"
    } else {
        "content"
    }
}
/// 功能名：计算四象限和刷新边界。适用条件：已核验的时区、日程与时刻。
/// 子功能：保留日历时间与承诺截止的区别，按处理状态更新紧急度。不适用条件：不为未排期的任务虚构日期。
fn priority(
    n: &V,
    p: &V,
    now: Time,
    announced: bool,
    z: &crate::zones::Zone,
) -> Result<(V, Vec<Time>)> {
    let mut slots = vec![];
    let mut times = vec![];
    let slot = |k: &str, t: Time| json!({"kind":k,"day":t.date_naive().to_string(),"time":t.format("%H:%M").to_string()});
    if n["kind"] == "event" || announced {
        let at = z.display(instant(string(&n["occurred"])?)?)?;
        slots.push(slot(if announced { "starts" } else { "occurred" }, at));
        if at > now {
            times.push(("starts", at))
        }
    }
    if let Some(at) = z.moment(&p["day"], &p["time"])? {
        slots.push(json!({"kind":"plan","day":p["day"],"time":p["time"]}));
        if p["handled"] != true {
            times.push(("plan", at))
        }
    }
    if let Some(d) = n["due"].as_str() {
        let t = z.display(instant(d)?)?;
        times.push(("due", t));
        slots.push(slot("due", t))
    }
    let late: Vec<_> = times
        .iter()
        .filter(|(k, t)| *t < now && *k != "starts")
        .map(|x| x.0)
        .collect();
    let near: Vec<_> = times
        .iter()
        .filter(|(_, t)| *t <= now + Duration::days(1))
        .map(|x| x.0)
        .collect();
    let important = p["important"].as_bool().unwrap_or_else(|| {
        matches!(n["kind"].as_str(), Some("promise" | "goal" | "agreement"))
            || n["role"] == "duty"
            || n["tags"]
                .as_array()
                .is_some_and(|a| a.iter().any(|s| s == "重要"))
    });
    let urgent =
        p["urgent"] == true && (p["handled"] != true || n["kind"] == "promise") || !near.is_empty();
    let quad = 1 + 2 * (!important as i32) + (!urgent as i32);
    Ok((
        json!({"slots":slots,"quadrant":quad,"important":important,"urgent":urgent,"near":near,"late":late}),
        times.into_iter().map(|t| t.1).collect(),
    ))
}

struct Entry<'a> {
    row: &'a Row,
    p: V,
    basis: &'a Row,
}
pub(crate) struct Board<'a> {
    view: &'a View,
    plans: Map<Entry<'a>>,
    reports: Map<(&'a Row, V)>,
    pub notes: Map<&'a Row>,
    pub(crate) sources: Map<&'a Row>,
    pub(crate) parents: Map<String>,
    pub ready: Keys,
    pub(crate) branches: Map<bool>,
    pub tz: FixedOffset,
    pub calendar: crate::zones::Zone,
}
fn ancestry(
    notes: &Map<&Row>,
    parents: &Map<String>,
    ready: &Keys,
    extra: Option<&V>,
) -> Result<Map<bool>> {
    let mut valid = Map::new();
    let get = |k: &str| {
        extra
            .filter(|n| n["id"] == k)
            .or_else(|| notes.get(k).map(|r| &r.note))
    };
    for start in notes
        .keys()
        .map(String::as_str)
        .chain(extra.and_then(|n| n["id"].as_str()))
    {
        let mut path = Keys::new();
        let mut k = start;
        let ok = loop {
            if let Some(status) = valid.get(k) {
                break *status;
            }
            check(path.insert(k.into()), "plan_cycle")?;
            let Some(parent) = parents.get(k) else {
                break true;
            };
            let Some(n) = get(parent) else { break false };
            if !ready.contains(parent)
                || n["kind"] != "goal"
                || n["event"] != get(k).ok_or("plan_target")?["event"]
            {
                break false;
            }
            k = parent;
        };
        for id in path {
            valid.insert(id, ok);
        }
    }
    Ok(valid)
}
impl<'a> Board<'a> {
    pub(crate) fn anchor(&self, k: &str) -> Option<&str> {
        self.plans.get(k).map(|x| x.basis.id())
    }
    /// 功能名：重建排期合同与实测记录。适用条件：指定时区的可见快照。
    /// 子功能：去除归档，按版本传递未发生变化的核对条件，检查父级循环。不适用条件：不把其他事项的依据当作本项来源。
    pub fn new(v: &'a View, z: FixedOffset) -> Result<Self> {
        let mut plans = Map::new();
        let mut reports = Map::new();
        let mut lineage = Map::<(V, &Row)>::new();
        for r in v.controls.iter().filter(|r| {
            r.note["kind"] == "schedule"
                && r.card["archived"] == false
                && (r.live() || r.card["state"] == "superseded")
        }) {
            let data = decode(&v.scope, r)?;
            check(data.is_object(), "plan_fields")?;
            if exact(&data, &["target", "settings"]) {
                let id = id_str(&data["target"]).map_err(|_| "plan_fields")?;
                let p = settings(&data["settings"])?;
                let contract =
                    json!([id, p["owner"], p["parent"], p["day"], p["time"], p["check"]]);
                let basis = r.card["prior"]
                    .as_str()
                    .and_then(|k| lineage.remove(k))
                    .filter(|(old, _)| *old == contract)
                    .map(|x| x.1)
                    .unwrap_or(r);
                lineage.insert(r.id().into(), (contract, basis));
                if r.live() {
                    check(
                        plans
                            .insert(id.into(), Entry { row: r, p, basis })
                            .is_none(),
                        "plan_fields",
                    )?
                }
            } else if r.live() {
                let id = id_str(&data["version"]).map_err(|_| "plan_result")?;
                check(
                    exact(&data, &["version", "result"])
                        && r.note["part"] == "library"
                        && reports
                            .insert(id.into(), (r, report(&data["result"])?))
                            .is_none(),
                    "plan_result",
                )?;
            }
        }
        let mut notes = Map::new();
        let mut sources = Map::new();
        let mut parents = Map::new();
        let mut events = Map::<Vec<&Row>>::new();
        let mut ready = Keys::new();
        for r in v.rows.iter().filter(|r| r.active()) {
            let n = &r.note;
            if n["part"] == part(string(&n["kind"])?) {
                notes.insert(r.id().into(), r);
                if let Some(plan) = plans.get(r.id()) {
                    check(
                        plan.row.note["part"] == n["part"] && plan.row.note["event"] == n["event"],
                        "plan_target",
                    )?;
                    if let Some(k) = plan.p["parent"].as_str() {
                        parents.insert(r.id().into(), k.into());
                    }
                }
            }
            if v.ready.contains(r.id()) {
                events
                    .entry(string(&n["event"])?.into())
                    .or_default()
                    .push(r);
                if role(r).is_some() {
                    sources.insert(r.id().into(), r);
                }
            }
        }
        for rs in events.into_values() {
            ready.extend(closure(rs.into_iter()))
        }
        let branches = ancestry(&notes, &parents, &ready, None)?;
        Ok(Self {
            view: v,
            plans,
            reports,
            notes,
            sources,
            parents,
            ready,
            branches,
            tz: z,
            calendar: crate::zones::Zone::Fixed(z),
        })
    }
    pub fn item(&self, n: &V, now: Time, future: bool) -> Result<(V, Vec<Time>)> {
        let k = string(&n["id"])?;
        let plan = self.plans.get(k).filter(|_| !future);
        let empty = defaults();
        let p = plan.map_or(&empty, |x| &x.p);
        let evidence = plan.and_then(|x| self.reports.get(x.basis.id()));
        let rep = evidence.map_or(&V::Null, |x| &x.1);
        if let Some((r, _)) = evidence {
            check(
                !p["check"].is_null()
                    && rep.get("sha256").is_some() == p["check"].get("sha256").is_some()
                    && r.note["event"] == n["event"]
                    && r.card["revision"].as_u64() > plan.unwrap().basis.card["revision"].as_u64(),
                "plan_result",
            )?;
        }
        let announced = future
            || instant(string(&self.view.row(k)?.card["known"])?)?
                < instant(string(&n["occurred"])?)?;
        let (mut item, times) = priority(n, p, now, announced, &self.calendar)?;
        let mut safe = p.clone();
        let mut gaps = vec![];
        let status = if future {
            "upcoming"
        } else if n["kind"] == "event"
            && ["day", "owner", "parent"].iter().all(|f| p[*f].is_null())
            && p["handled"] == false
        {
            "record"
        } else if p["handled"] == true && n["kind"] != "promise" {
            "handled"
        } else {
            "pending"
        };
        if !future && !self.ready.contains(k) {
            gaps.push("target")
        }
        if matches!(status, "pending" | "handled") {
            for f in ["day", "owner"] {
                if p[f].is_null() {
                    gaps.push(f)
                }
            }
        }
        if let Some(d) = n["due"].as_str()
            && p["day"].is_string()
            && p["handled"] == false
        {
            let due = self.calendar.display(instant(d)?)?;
            if p["day"] == due.date_naive().to_string() && p["time"].is_null() {
                gaps.push("clock")
            } else if self
                .calendar
                .moment(&p["day"], &p["time"])?
                .is_some_and(|t| t > due)
            {
                gaps.push("order")
            }
        }
        if self.branches.get(k) == Some(&false) {
            gaps.push("parent");
            if p["parent"]
                .as_str()
                .is_none_or(|id| !self.notes.contains_key(id))
            {
                safe["parent"] = V::Null
            }
        }
        let spec = &p["check"];
        if !spec.is_null() {
            gaps.extend(conditions(n, spec, &self.sources));
            for f in ["fact", "rule"] {
                if gaps.contains(&f) {
                    safe["check"][f] = V::Null
                }
            }
        }
        let outcome = if !spec.is_null() && !gaps.is_empty() {
            "blocked"
        } else {
            judge(n, p, &self.sources, rep)
        };
        let at = evidence
            .map(|(r, _)| {
                self.calendar
                    .display(instant(string(&r.card["known"])?)?)
                    .map(stamp)
            })
            .transpose()?;
        let extra = json!({"id":k,"kind":n["kind"],"title":n["title"],"event":n["event"],"settings":safe,"status":status,"version":plan.map(|x|x.row.id()),"gaps":gaps,"assessment":outcome,"result":rep,"review_id":evidence.map(|x|x.0.id()),"review_at":at});
        item.as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        Ok((item, times))
    }
    pub fn read(&self, task: &Task) -> Result<V> {
        let now = task.now.with_timezone(&self.tz);
        let today = now.date_naive();
        let mut refresh = self
            .tz
            .from_local_datetime(&today.succ_opt().unwrap().and_hms_opt(0, 0, 0).unwrap())
            .unwrap();
        let upcoming = if task.has("contacts") {
            task.log.scheduled(now)?
        } else {
            vec![]
        };
        let mut items = vec![];
        for n in self.notes.values().map(|r| &r.note).chain(&upcoming) {
            let (row, times) = self.item(n, now, !self.notes.contains_key(string(&n["id"])?))?;
            for at in times {
                if at - Duration::days(1) > now {
                    refresh = refresh.min(at - Duration::days(1))
                }
                if at >= now {
                    refresh = refresh.min(at + Duration::milliseconds(1))
                }
            }
            if let Some(d) = n["until"].as_str() {
                let t = instant(d)?;
                if t > now {
                    refresh = refresh.min(t.with_timezone(&self.tz))
                }
            }
            items.push(row)
        }
        items.sort_by_cached_key(|r| {
            let first = r["slots"]
                .as_array()
                .unwrap()
                .iter()
                .filter(|s| s["kind"] != "occurred" || r["status"] == "record")
                .map(|s| {
                    format!(
                        "{} {}",
                        s["day"].as_str().unwrap(),
                        s["time"].as_str().unwrap_or("")
                    )
                })
                .min()
                .unwrap_or_else(|| "9999".into());
            (
                r["status"] == "record" || r["status"] == "handled",
                first,
                r["quadrant"].as_u64(),
                r["id"].as_str().unwrap().to_owned(),
            )
        });
        let sources=self.view.rows.iter().filter(|r|self.sources.contains_key(r.id())).map(|r|json!({"id":r.id(),"title":r.note["title"],"event":r.note["event"],"role":role(r)})).collect::<Vec<_>>();
        Ok(
            json!({"head":self.view.head,"today":today.to_string(),"now":stamp(now),"refresh":stamp(refresh),"items":items,"create":(["goal","promise","agreement"].into_iter().filter(|k|task.has(part(k))).collect::<Vec<_>>()),"units":UNITS,"sources":sources}),
        )
    }
}

fn new_note(t: &Task) -> Result<V> {
    let a = t.args;
    let kind = string(&a["kind"])?;
    check(
        matches!(kind, "goal" | "promise" | "agreement")
            && label(&a["title"], 96)
            && label(&a["event"], 96),
        "plan_fields",
    )?;
    let due = if kind == "promise" {
        let d = a["due"]
            .as_str()
            .filter(|s| s.is_ascii() && s.len() == 16 && s.as_bytes()[10] == b'T')
            .ok_or("plan_due")?;
        let at = moment(&json!(&d[..10]), &json!(&d[11..]), zone())?.unwrap();
        check(at >= t.now, "plan_due")?;
        Some(stamp(at))
    } else {
        check(a.get("due").is_none(), "plan_due")?;
        None
    };
    let id = format!("task-{}", &digest(&json!([t.log.scope, t.token()?]))[..32]);
    check(t.has(part(kind)), "unavailable")?;
    Ok(
        json!({"id":id,"part":part(kind),"kind":kind,"title":a["title"],"body":a.get("body").unwrap_or(&a["title"]),"event":a["event"],"occurred":stamp(t.now),"source":id,"role":if due.is_some(){"duty"}else{"normal"},"due":due}),
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let a = t.args;
    let creating = t.action == "new_plan";
    match t.action {
        "planner" => t.fields(&[], &[])?,
        "new_plan" => t.fields(
            &["kind", "event", "title", "settings", "token"],
            &["body", "due"],
        )?,
        "save_plan" => t.fields(&["target", "previous", "settings", "token"], &[])?,
        "clear_plan" => t.fields(&["target", "previous", "token"], &[])?,
        "assess_plan" => t.fields(&["target", "version", "previous", "result", "token"], &[])?,
        _ => return Err("action"),
    }
    let board = Board::new(t.view, zone())?;
    if t.action == "planner" {
        return Ok(Outcome::Read(board.read(t)?));
    }
    let new;
    let n = if creating {
        new = new_note(t)?;
        &new
    } else {
        &board
            .notes
            .get(a["target"].as_str().ok_or("plan_target")?)
            .ok_or("plan_target")?
            .note
    };
    let k = string(&n["id"])?;
    let plan = board.plans.get(k);
    let prev = json!(plan.map(|x| x.row.id()));
    if t.action == "assess_plan" {
        let old = plan.ok_or("plan_version")?;
        check(
            prev == a["version"] && !old.p["check"].is_null(),
            "plan_version",
        )?;
        let r = board.reports.get(old.basis.id());
        check(a["previous"] == json!(r.map(|x| x.0.id())), "plan_version")?;
        check(
            board.item(n, t.now, false)?.0["gaps"] == json!([]),
            "plan_blocked",
        )?;
        let actual = report(&a["result"])?;
        check(
            actual.get("sha256").is_some() == old.p["check"].get("sha256").is_some(),
            "plan_sample",
        )?;
        check(
            judge(n, &old.p, &board.sources, &actual) != "dependent",
            "plan_independent",
        )?;
        let when = r
            .map(|e| string(&e.0.note["occurred"]))
            .transpose()?
            .map(str::to_owned)
            .unwrap_or_else(|| stamp(t.now));
        return Ok(Outcome::Write(vec![annotation(
            &t.log.scope,
            t.token()?,
            string(&n["part"])?,
            "schedule",
            "计划实测",
            string(&n["event"])?,
            &when,
            &json!({"version":old.basis.id(),"result":actual}),
            &a["previous"],
        )?]));
    }
    check(a["previous"] == prev, "plan_version")?;
    if t.action == "clear_plan" {
        check(plan.is_some(), "plan_version")?;
        return Ok(Outcome::Write(vec![json!({"op":"withdraw","target":prev})]));
    }
    let p = settings(&a["settings"])?;
    if let Some(parent) = p["parent"].as_str() {
        let mut parents = board.parents.clone();
        parents.insert(k.into(), parent.into());
        check(
            ancestry(&board.notes, &parents, &board.ready, Some(n))?[k],
            "plan_parent",
        )?
    }
    if !p["check"].is_null() {
        check(creating || board.ready.contains(k), "plan_blocked")?;
        if let Some(issue) = conditions(n, &p["check"], &board.sources).first() {
            return Err(match *issue {
                "check" => "plan_check",
                "fact" => "plan_fact",
                "rule" => "plan_rule",
                _ => "plan_lineage",
            });
        }
    }
    check(plan.is_none_or(|x| x.p != p), "plan_unchanged")?;
    let when = plan
        .map(|x| string(&x.row.note["occurred"]))
        .transpose()?
        .map(str::to_owned)
        .unwrap_or_else(|| stamp(t.now));
    let edit = annotation(
        &t.log.scope,
        t.token()?,
        string(&n["part"])?,
        "schedule",
        "日期规划",
        string(&n["event"])?,
        &when,
        &json!({"target":k,"settings":p}),
        &prev,
    )?;
    let mut ops = vec![];
    if creating {
        ops.push(json!({"op":"add","note":n}))
    }
    ops.push(edit);
    Ok(Outcome::Write(ops))
}

/// 功能名：装入书展练习。适用条件：用户在练习空间明确选择。
/// 子功能：按本地日期平移合成任务，使用标准编目封印。不适用条件：不写入个人目录。
pub fn example(scope: &V, tok: &str, now: Time) -> Result<Vec<V>> {
    let data = strict_json(include_bytes!("../assets/planner.json"))?;
    let day = now.with_timezone(&zone()).date_naive();
    let event = "山海书展";
    let mut out = vec![];
    for r in array(&data["references"])? {
        let observed = r[1] == "event";
        let date = day - Duration::days(i64::from(r[0] == "book-visit"));
        let at = zone()
            .from_local_datetime(&date.and_hms_opt(0, 0, 0).unwrap())
            .unwrap();
        out.push(json!({"op":"add","note":{"id":r[0],"part":if observed{"diary"}else{"library"},"kind":r[1],"title":r[2],"body":r[3],"source":r[0],"event":event,"occurred":stamp(at),"origin":if observed{"observed"}else{"stated"}}}))
    }
    for r in array(&data["tasks"])? {
        let code = string(&r[0])?;
        let id = format!("book-{code}");
        let kind = string(&r[1])?;
        let due = (kind == "promise").then(|| {
            stamp(
                zone()
                    .from_local_datetime(&(day + Duration::days(3)).and_hms_opt(16, 0, 0).unwrap())
                    .unwrap(),
            )
        });
        let p = settings(
            &json!({"day":r[3].as_i64().map(|o|(day+Duration::days(o)).to_string()),"time":r[4],"owner":r[5],"important":r[6],"parent":r[7].as_str().map(|s|format!("book-{s}")),"check":(code=="proof").then(||json!({"fact":"book-count","rule":"book-rule","unit":"件","value":12}))}),
        )?;
        out.push(json!({"op":"add","note":{"id":id,"part":part(kind),"kind":kind,"title":r[2],"body":r[2],"source":id,"event":event,"occurred":stamp(now),"role":if due.is_some(){"duty"}else{"normal"},"due":due}}));
        out.push(annotation(
            scope,
            &digest(&json!([tok, code])),
            part(kind),
            "schedule",
            "日期规划",
            event,
            &stamp(now),
            &json!({"target":id,"settings":p}),
            &V::Null,
        )?)
    }
    Ok(out)
}
