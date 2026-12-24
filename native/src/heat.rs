//! 自愿开启的搜索活动与反馈。完全独立于事实、证据和授权。
use crate::{
    Result, check,
    codec::*,
    search::clean,
    session::{Session, bindings},
    value_route::{Grade, assess},
    view::{Keys, View},
};
use chrono::Duration;
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap, VecDeque};
use uuid::Uuid;
mod history;

const KEEP: Duration = Duration::days(90);
const LIFETIME: Duration = Duration::minutes(30);
const CAPACITY: usize = 256;
const DAYS: [i64; 6] = [0, 1, 3, 7, 14, 30];

fn bucket(t: Time) -> i64 {
    t.timestamp().div_euclid(600)
}

pub(crate) fn initial() -> V {
    json!({"enabled":false,"epoch":"initial","rows":[]})
}
struct Ticket {
    token: String,
    head: String,
    config: String,
    epoch: String,
    eligible: Keys,
}
#[derive(Default)]
pub(crate) struct Activity {
    pub(crate) version: u64,
    state: Option<V>,
    tickets: VecDeque<Ticket>,
}
impl Activity {
    pub(crate) fn clear_tickets(&mut self) {
        self.tickets.clear()
    }
    fn ticket(&self, token: &V, v: &View, config: &str, state: &V) -> Option<&Keys> {
        self.tickets
            .iter()
            .find(|r| {
                r.token == *token
                    && r.head == v.head
                    && r.config == config
                    && r.epoch == state["epoch"]
            })
            .map(|r| &r.eligible)
    }
}
fn recipe(raw: &V) -> Result<V> {
    check(
        exact(
            raw,
            &["phrase", "filters", "limit", "bytes", "mode", "order"],
        ) && matches!(val(&raw["mode"]), "related" | "broad" | "exact")
            && matches!(val(&raw["order"]), "verified" | "all" | "attention"),
        "heat_query",
    )?;
    check(raw["phrase"] == "" || text(&raw["phrase"], 256), "query")?;
    check(
        raw["limit"].as_u64().is_some_and(|x| x <= 100)
            && raw["bytes"].as_u64().is_some_and(|x| x <= 262144),
        "budget",
    )?;
    check(!clean(val(&raw["phrase"])).is_empty(), "heat_query")?;
    let mut f = crate::catalog::checked(&raw["filters"])?;
    let sort = |arr: &mut V| {
        arr.as_array_mut()
            .unwrap()
            .sort_by(|x, y| val(x).cmp(val(y)))
    };
    for side in ["include", "exclude"] {
        for arr in f[side].as_object_mut().unwrap().values_mut() {
            sort(arr)
        }
    }
    sort(&mut f["all"]);
    let mut result = raw.clone();
    result["filters"] = f;
    check(canonical(&result).len() <= 12288, "heat_query")?;
    Ok(result)
}
fn context(q: &V) -> Option<String> {
    (!q.is_null()).then(|| digest(&json!([clean(val(&q["phrase"])), q["filters"]])))
}
fn audience(v: &View) -> String {
    digest(&json!(bindings(&v.parts)))
}
fn weight(kind: &str) -> Option<f64> {
    Some(match kind {
        "exact" => 0.5,
        "open" => 1.,
        "mention" => 1.5,
        "associate" => 0.1,
        "used" => 3.,
        "wrong" => -2.,
        _ => return None,
    })
}
fn at(r: &V) -> Result<Time> {
    instant(string(&r["at"])?)
}
fn validate(s: &V) -> Result<()> {
    check(
        exact(s, &["enabled", "epoch", "rows"])
            && s["enabled"].is_boolean()
            && key(val(&s["epoch"])),
        "heat_data",
    )?;
    let rows = array(&s["rows"])?;
    check(rows.len() <= CAPACITY, "heat_data")?;
    let mut seen = Keys::new();
    for r in rows {
        check(
            exact(
                r,
                &[
                    "id",
                    "at",
                    "parts",
                    "query",
                    "result",
                    "marks",
                    "unresolved",
                ],
            ) && key(val(&r["id"]))
                && seen.insert(val(&r["id"]).into())
                && key(val(&r["parts"]))
                && r["unresolved"].is_boolean(),
            "heat_data",
        )?;
        let time = at(r)?;
        let marks = r["marks"].as_object().ok_or("heat_data")?;
        check(
            matches!(
                val(&r["result"]),
                "miss" | "review" | "found" | "limited" | "ambiguous" | "direct"
            ) && marks.len() <= 16,
            "heat_data",
        )?;
        if r["result"] == "direct" {
            check(r["query"].is_null() && marks.len() == 1, "heat_data")?
        } else {
            check(recipe(&r["query"])? == r["query"], "heat_data")?
        }
        for (k, m) in marks {
            let imp = &m["importance"];
            check(
                key(k)
                    && exact(m, &["kind", "at", "importance"])
                    && weight(val(&m["kind"])).is_some()
                    && time <= at(m)?
                    && (imp.is_null() || imp.as_f64().is_some_and(|n| (0.0..=1.0).contains(&n))),
                "heat_data",
            )?
        }
    }
    Ok(())
}
fn visible<'a>(v: &View, rows: &'a [V], now: Time) -> Vec<&'a V> {
    let part = audience(v);
    rows.iter()
        .filter(|r| {
            r["parts"] == part
                && (Duration::zero()..KEEP).contains(&(now - at(r).unwrap()))
                && r["marks"]
                    .as_object()
                    .unwrap()
                    .iter()
                    .all(|(k, m)| v.row(k).is_ok_and(|row| row.readable()) && at(m).unwrap() <= now)
        })
        .collect()
}
fn classify(out: &V, q: &V, v: &View) -> &'static str {
    if out["ambiguous"] == true {
        return "ambiguous";
    }
    let values = |side: &str, field: &str| {
        q["filters"][side][field]
            .as_array()
            .into_iter()
            .flatten()
            .map(val)
            .collect::<Vec<_>>()
    };
    let (p, k) = (values("include", "part"), values("include", "kind"));
    let (xp, xk) = (values("exclude", "part"), values("exclude", "kind"));
    let scope = bindings(&v.parts)
        .into_iter()
        .filter(|(a, b)| {
            !crate::ledger::control(a, b)
                && (p.is_empty() || p.contains(a))
                && (k.is_empty() || k.contains(b))
                && !xp.contains(a)
                && !xk.contains(b)
        })
        .collect::<Vec<_>>();
    if scope.is_empty()
        || p.iter().any(|x| !scope.iter().any(|(a, _)| a == x))
        || k.iter().any(|x| !scope.iter().any(|(_, b)| b == x))
        || q["limit"] == 0
        || q["bytes"] == 0
        || out["failed"] != json!([])
        || out["omitted"] != 0
        || out["review_limited"] == true
        || out["review_outside"] == true
    {
        return "limited";
    }
    if out["flags"]
        .as_object()
        .unwrap()
        .values()
        .any(|x| x["readable"] == true)
    {
        "found"
    } else if out["matched"] != 0 || out["ids"] != json!([]) || out["disputed"] == true {
        "review"
    } else {
        "miss"
    }
}
pub(crate) fn round(n: f64) -> f64 {
    format!("{n:.5}").parse().unwrap()
}
fn signal(v: &View, k: &str, kind: &str, now: Time) -> Result<V> {
    check(
        key(k) && v.row(k).is_ok_and(|row| row.readable()) && weight(kind).is_some(),
        "heat_target",
    )?;
    let r = v.row(k)?;
    let mut importance = r.card["score"]["low"].as_f64().map(|x| x / 100.);
    let c = &r.note["cost"];
    if let (Some(rebuild), Some(verify), Some(chance)) = (
        c["rebuild"].as_f64(),
        c["verify"].as_f64(),
        c["chance"].as_f64(),
    ) {
        let mins =
            (chance * (rebuild - verify) - c["maintenance"].as_f64().unwrap_or_default()).max(0.);
        importance = Some(importance.unwrap_or_default().max(mins / (60. + mins)));
    }
    Ok(json!({"at":stamp(now),"kind":kind,"importance":importance.map(round)}))
}
fn request<'a>(state: &V, x: &'a V) -> Result<&'a str> {
    let action = val(&x["action"]);
    let extra: &[&str] = match action {
        "inspect" if exact(x, &["action"]) => return Ok("inspect"),
        "enable" | "pause" | "clear" => &[],
        "drop" => &["id"],
        "reset" => &["target"],
        "touch" => &["token", "target", "kind"],
        "feedback" => &["ticket", "target", "kind"],
        "unresolved" => &["ticket"],
        "search" => &["token", "query", "warm"],
        _ => return Err("heat_request"),
    };
    check(
        exact(x, &[&["action", "epoch"][..], extra].concat()),
        "heat_request",
    )?;
    check(x["epoch"] == state["epoch"], "heat_changed")?;
    check(
        matches!(action, "enable" | "clear" | "drop" | "reset") || state["enabled"] == true,
        "heat_off",
    )?;
    for k in ["ticket", "target", "id", "token"] {
        if let Some(value) = x.get(k)
            && !(k == "token" && action == "search" && value.is_null())
        {
            check(key(val(value)), "heat_request")?
        }
    }
    check(action != "search" || x["warm"].is_boolean(), "heat_request")?;
    Ok(action)
}
fn append(rows: &mut Vec<V>, v: &View, now: Time, token: &V, query: &V, result: &str, marks: V) {
    rows.push(json!({"id":token,"at":stamp(now),"parts":audience(v),"query":query,"result":result,"marks":marks,"unresolved":false}));
    if rows.len() > CAPACITY {
        rows.remove(0);
    }
}
fn feedback(v: &View, now: Time, x: &V, row: &mut V, eligible: &Keys) -> Result<V> {
    check(
        !row["query"].is_null() && now - at(row)? < LIFETIME,
        "heat_ticket",
    )?;
    if x["action"] == "unresolved" {
        check(
            !matches!(val(&row["result"]), "limited" | "ambiguous"),
            "heat_limited",
        )?;
        row["unresolved"] = true.into();
        return Ok(V::Null);
    }
    let (k, kind) = (val(&x["target"]), val(&x["kind"]));
    check(eligible.contains(k), "heat_target")?;
    check(
        matches!(kind, "open" | "mention" | "associate" | "used" | "wrong"),
        "heat_kind",
    )?;
    if kind == "used" {
        row["unresolved"] = false.into()
    }
    let marks = &mut row["marks"];
    check(
        marks.get(k).is_some() || marks.as_object().unwrap().len() < 16,
        "heat_limit",
    )?;
    let old = val(&marks[k]["kind"]);
    if !(kind == old
        || !matches!(kind, "used" | "wrong") && matches!(old, "used" | "wrong" | "mention")
        || kind == "open" && old == "associate")
    {
        marks[k] = signal(v, k, kind, now)?;
    }
    Ok(json!({"kept":marks[k]["kind"]}))
}

impl Session {
    fn persistent(&self) -> bool {
        self.store_ref().is_some() && self.writable()
    }
    fn activity(&self, v: &View) -> Result<(V, Option<String>)> {
        check(self.log.head == v.head, "stale_snapshot")?;
        let read = || -> Result<_> {
            let pair = if let Some(j) = self.store_ref().filter(|_| self.persistent()) {
                j.read_activity(&self.log)?
            } else {
                (self.activity.state.clone().unwrap_or_else(initial), None)
            };
            validate(&pair.0)?;
            Ok(pair)
        };
        read().map_err(|e| {
            if e == "stale_snapshot" {
                e
            } else {
                "heat_data"
            }
        })
    }
    fn status(&self, state: &V) -> V {
        json!({"available":true,"enabled":state["enabled"],"epoch":state["epoch"],"persistent":self.persistent()})
    }
    pub(crate) fn heat_status(&self, v: &View) -> Result<V> {
        match self.activity(v) {
            Ok((s, _)) => Ok(self.status(&s)),
            Err("heat_data") => {
                Ok(json!({"available":false,"enabled":false,"persistent":self.persistent()}))
            }
            Err(e) => Err(e),
        }
    }
    /// 功能名：处理自愿开启的活动。适用条件：已检查当前版本和时钟。
    /// 子功能：分离无记录预览、搜索、反馈与管理请求，提交后发放会话票据。不适用条件：不允许用旧票据读取失效原件。
    pub(crate) fn heat(&mut self, args: &V, v: &View, now: Time) -> Result<V> {
        check(
            fields(args, &["op", "config", "head", "at", "known", "input"]),
            "heat_request",
        )?;
        let x = &args["input"];
        let (mut s, version) = self.activity(v)?;
        let action = request(&s, x)?;
        let seen = visible(v, array(&s["rows"])?, now);
        if action == "inspect" {
            let required = seen
                .iter()
                .flat_map(|r| {
                    r["marks"]
                        .as_object()
                        .into_iter()
                        .flatten()
                        .map(|(k, _)| k.clone())
                })
                .collect::<Keys>();
            self.certify(v, &required)?;
            return Ok(merge(self.status(&s), report(v, &seen, now)));
        }
        let visible_ids = seen
            .iter()
            .map(|r| val(&r["id"]).to_owned())
            .collect::<Keys>();
        let visible = |r: &V| visible_ids.contains(val(&r["id"]));
        let mut rows = array(&s["rows"])?
            .iter()
            .filter(|r| now - at(r).unwrap() < KEEP)
            .cloned()
            .collect::<Vec<_>>();
        let mut pending = None;
        let mut response = V::Null;
        let token = &x["token"];
        let k = val(&x["target"]);
        let manage = matches!(action, "enable" | "pause" | "clear" | "drop" | "reset");
        match action {
            "drop" => {
                check(visible_ids.contains(val(&x["id"])), "heat_missing")?;
                rows.retain(|r| r["id"] != x["id"]);
            }
            "reset" => {
                let mut changed = false;
                for row in rows.iter_mut().filter(|r| visible(r)) {
                    changed |= row["marks"].as_object_mut().unwrap().remove(k).is_some();
                }
                check(changed, "heat_missing")?;
                rows.retain(|r| !r["query"].is_null() || r["marks"] != json!({}));
            }
            "clear" => {
                rows.clear();
                s["enabled"] = false.into()
            }
            "enable" | "pause" => {
                let turn_on = action == "enable";
                check(s["enabled"] != turn_on, "heat_changed")?;
                s["enabled"] = turn_on.into()
            }
            "touch" => {
                let kind = val(&x["kind"]);
                check(matches!(kind, "mention" | "associate"), "heat_kind")?;
                let mark = signal(v, k, kind, now)?;
                if let Some(r) = rows.iter().find(|r| r["id"] == *token) {
                    check(
                        r["parts"] == audience(v)
                            && r["result"] == "direct"
                            && r["marks"][k]["kind"] == kind,
                        "token_conflict",
                    )?;
                    return Ok(self.status(&s));
                }
                append(
                    &mut rows,
                    v,
                    now,
                    token,
                    &V::Null,
                    "direct",
                    json!({k:mark}),
                );
            }
            "search" => {
                let q = recipe(&x["query"])?;
                let raw = merge(q.clone(), json!({"history":false}));
                response =
                    self.find_in(v, &raw, true, (x["warm"] == true).then_some((&seen, &q)))?;
                let outcome = classify(&response, &q, v);
                response["outcome"] = outcome.into();
                response["ticket"] = token.clone();
                if token.is_null() {
                    return Ok(response);
                }
                if let Some(r) = rows.iter().find(|r| r["id"] == *token) {
                    check(
                        self.activity.ticket(token, v, &self.config, &s).is_some()
                            && r["query"] == q
                            && visible(r)
                            && now - at(r)? < LIFETIME,
                        "token_conflict",
                    )?;
                    return Ok(response);
                }
                let eligible = response["flags"]
                    .as_object()
                    .unwrap()
                    .iter()
                    .filter(|(id, f)| {
                        f["readable"] == true
                            && f["dispute"].is_null()
                            && v.row(id).is_ok_and(|r| r.readable())
                    })
                    .map(|(id, _)| id.clone())
                    .collect::<Keys>();
                let mut marks = json!({});
                if outcome == "found" && response["disputed"] == false {
                    let query = clean(val(&q["phrase"]));
                    let mut matches = v
                        .rows
                        .iter()
                        .filter(|r| r.readable() && clean(val(&r.note["title"])) == query);
                    if let Some(r) = matches.next()
                        && matches.next().is_none()
                        && eligible.contains(r.id())
                    {
                        marks[r.id()] = signal(v, r.id(), "exact", now)?;
                    }
                }
                append(&mut rows, v, now, token, &q, outcome, marks);
                pending = Some(Ticket {
                    token: val(token).into(),
                    head: v.head.clone(),
                    config: self.config.clone(),
                    epoch: val(&s["epoch"]).into(),
                    eligible,
                });
            }
            _ => {
                let eligible = self
                    .activity
                    .ticket(&x["ticket"], v, &self.config, &s)
                    .ok_or("heat_ticket")?;
                let row = rows
                    .iter_mut()
                    .find(|r| r["id"] == x["ticket"] && visible(r))
                    .ok_or("heat_ticket")?;
                response = feedback(v, now, x, row, eligible)?;
            }
        }
        if manage {
            s["epoch"] = Uuid::new_v4().simple().to_string().into()
        }
        s["rows"] = V::Array(rows);
        validate(&s)?;
        if let Some(store) = self.store_ref().filter(|_| self.persistent()) {
            store.write_activity(&self.log, &s, version)?
        } else {
            self.activity.state = Some(s.clone())
        }
        self.activity.version = self.activity.version.wrapping_add(1);
        if let Some(ticket) = pending {
            if self.activity.tickets.len() >= 32 {
                self.activity.tickets.pop_front();
            }
            self.activity.tickets.push_back(ticket)
        } else if manage {
            self.activity.clear_tickets()
        }
        Ok(if response.is_null() {
            self.status(&s)
        } else {
            response
        })
    }
}

#[derive(Clone, Copy)]
struct Mark<'a> {
    time: Time,
    start: Time,
    kind: &'a str,
    raw: &'a V,
}
fn buckets<'a>(rows: &[&'a V], query: &V) -> BTreeMap<&'a str, Vec<Mark<'a>>> {
    let demand = context(query);
    let same = |r: &V| demand.is_some() && context(&r["query"]) == demand;
    let mut choices = HashMap::<&str, (Time, bool)>::new();
    for r in rows.iter().filter(|r| same(r)) {
        for (k, m) in r["marks"].as_object().unwrap() {
            if matches!(val(&m["kind"]), "wrong" | "used") {
                let t = at(m).unwrap();
                if choices.get(k.as_str()).is_none_or(|old| old.0 <= t) {
                    choices.insert(k, (t, m["kind"] == "wrong"));
                }
            }
        }
    }
    let mut groups = BTreeMap::<&str, Vec<Mark>>::new();
    for r in rows {
        let related = same(r);
        for (k, m) in r["marks"].as_object().unwrap() {
            let kind = val(&m["kind"]);
            let blocked = choices.get(k.as_str()).is_some_and(|old| old.1);
            if (kind == "wrong" && (!related || !blocked)) || (kind != "wrong" && blocked) {
                continue;
            }
            let time = at(m).unwrap();
            let mark = Mark {
                time,
                start: at(r).unwrap(),
                kind,
                raw: m,
            };
            let group = groups.entry(k.as_str()).or_default();
            if let Some(old) = group.iter_mut().find(|x| {
                bucket(x.time) == bucket(time) && (x.kind == "wrong") == (kind == "wrong")
            }) {
                if (weight(kind).unwrap().abs(), time)
                    >= (weight(old.kind).unwrap().abs(), old.time)
                {
                    *old = mark
                }
            } else {
                group.push(mark)
            }
        }
    }
    groups
}
fn level(marks: &[Mark], now: Time) -> f64 {
    let (mut net, mut weak) = (0., 0.0_f64);
    for m in marks {
        let delta = now - m.time;
        if !(Duration::zero()..KEEP).contains(&delta) || now - m.start >= KEEP {
            continue;
        }
        let t = -(delta.num_microseconds().unwrap() as f64) / 1e6;
        let value = weight(m.kind).unwrap()
            * (0.5 * (t / 1800.).exp2()
                + 0.32 * (t / 259200.).exp2()
                + 0.18 * (t / 2592000.).exp2());
        if m.kind == "associate" {
            weak += value
        } else {
            net += value
        }
    }
    let x = net + weak.min(0.1);
    x / (x.abs() + 2.)
}

/// 单个读取宿主的调阅记录。默认随连接释放，独立于工作台活动库。
#[derive(Default)]
pub(crate) struct Recent {
    items: VecDeque<(String, Time)>,
    history: Option<history::History>,
}

impl Recent {
    pub(crate) fn bind(
        dir: &std::path::Path,
        db: &crate::Journal,
        event: &str,
        parts: &[String],
        titles: bool,
        checkpoint: Option<&str>,
    ) -> Result<Self> {
        Ok(Self {
            history: Some(history::History::new(
                dir, db, event, parts, titles, checkpoint,
            )?),
            ..Self::default()
        })
    }
    pub(crate) fn reload(&mut self, log: &crate::Ledger, now: Time) -> Result<()> {
        if let Some(history) = &self.history {
            self.items = history.sync(log, now, &[])?;
        }
        Ok(())
    }
    pub(crate) fn token(&self, id: &str) -> Option<String> {
        self.history.as_ref().map(|history| history.token(id))
    }
    pub(crate) fn push(&mut self, id: &str, at: Time) {
        if self.items.len() == CAPACITY {
            self.items.pop_front();
        }
        self.items.push_back((id.into(), at));
    }

    /// 功能名：记录已交付的目标。适用条件：宿主已重验账本版本。
    /// 子功能：同包去重，只记直接命中。不适用条件：标题、间接依据和预算落选不计入调阅。
    pub(crate) fn observe(&mut self, log: &crate::Ledger, packet: &V, now: Time) -> Result<()> {
        let mut seen = Keys::new();
        let mut hits = Vec::new();
        for r in packet["results"].as_array().into_iter().flatten() {
            if r["status"] == "found"
                && let Some(id) = r["id"].as_str()
                && seen.insert(id.into())
            {
                hits.push(id);
            }
        }
        if !hits.is_empty() {
            if let Some(history) = &self.history {
                self.items = history.sync(log, now, &hits)?;
            } else {
                for id in hits {
                    self.push(id, now);
                }
            }
        }
        Ok(())
    }

    /// 功能名：计算本连接的调阅热度。适用条件：宿主时刻固定。
    /// 子功能：忽略未来记录，复用工作台的十分钟去重与时间衰减。不适用条件：不更新工作台热度。
    pub(crate) fn levels(&self, now: Time) -> BTreeMap<String, f64> {
        let rows = self
            .items
            .iter()
            .filter(|(_, at)| *at <= now)
            .map(|(id, at)| {
                let at = stamp(*at);
                json!({"at":at, "marks":{(id):{"at":at,"kind":"exact"}}})
            })
            .collect::<Vec<_>>();
        buckets(&rows.iter().collect::<Vec<_>>(), &V::Null)
            .into_iter()
            .map(|(id, marks)| (id.into(), level(&marks, now)))
            .collect()
    }
}

fn flush<'a>(segment: &mut Vec<(&'a str, f64, bool)>, output: &mut Vec<&'a str>) {
    let mut priority = segment.clone();
    priority.sort_by(|a, b| b.1.total_cmp(&a.1));
    let mut priority = priority.into_iter();
    let mut seen = Keys::new();
    for i in 0..segment.len() {
        if i > 0 {
            let (key, _, negative) = segment[i - 1];
            if !negative && seen.insert(key.into()) {
                output.push(key);
                continue;
            }
        }
        if let Some((key, _, _)) = priority.find(|p| seen.insert(p.0.into())) {
            output.push(key)
        }
    }
    segment.clear()
}
/// 功能名：仅重排可移动区间。适用条件：显式请求使用热度排序。
/// 子功能：累计多时段衰减、弱关联上限和局部负反馈，保留重排前后序位。不适用条件：不插入检索以外的内容。
pub(crate) fn rank(v: &View, rows: &[&V], q: &V, out: &mut V, hits: &[V]) -> Result<()> {
    if q["order"] == "attention" {
        out["boost"] = json!({});
        return Ok(());
    }
    let heat = buckets(rows, q);
    let by_id = hits
        .iter()
        .map(|h| (val(&h["document"]["id"]), h))
        .collect::<HashMap<_, _>>();
    let mut info = json!({});
    let mut movable = vec![];
    let mut output = vec![];
    let phrase = clean(val(&q["phrase"]));
    for (i, item) in array(&out["ids"])?.iter().enumerate() {
        let id = string(item)?;
        let h = by_id[id];
        let r = v.row(id)?;
        if !r.readable()
            || !r.live()
            || h["use"] != "ready"
            || v.disputes.contains_key(id)
            || r.note["role"] == "duty"
            || clean(val(&r.note["title"])) == phrase
        {
            flush(&mut movable, &mut output);
            output.push(id);
            continue;
        }
        let mut l = heat.get(id).map_or(0., |a| level(a, v.at));
        if l.abs() < 0.025 {
            l = 0.
        }
        let factor = 1. + l * 0.3;
        movable.push((id, h["score"].as_f64().unwrap() * factor, l < 0.));
        if l != 0. {
            info[id] = json!({"level":round(l),"factor":round(factor),"before":i+1})
        }
    }
    flush(&mut movable, &mut output);
    for (i, k) in output.iter().enumerate() {
        if let Some(m) = info.get_mut(*k) {
            m["after"] = json!(i + 1)
        }
    }
    out["ids"] = json!(output);
    out["boost"] = info;
    Ok(())
}
fn report(v: &View, rows: &[&V], now: Time) -> V {
    let mut recent = vec![];
    let mut groups = Vec::<Vec<usize>>::new();
    let mut positions = HashMap::new();
    for r in rows.iter().rev() {
        let Some(key) = context(&r["query"]) else {
            continue;
        };
        let status = if r["unresolved"] == true {
            "unsolved"
        } else if r["marks"]
            .as_object()
            .unwrap()
            .values()
            .any(|m| m["kind"] == "used")
        {
            "solved"
        } else {
            val(&r["result"])
        };
        let i = *positions.entry(key).or_insert_with(|| {
            groups.push(vec![]);
            groups.len() - 1
        });
        groups[i].push(recent.len());
        recent.push(json!({"id":r["id"],"at":r["at"],"query":r["query"],"result":status}));
    }
    let (mut frequent, mut gaps) = (vec![], vec![]);
    for g in groups.into_iter().filter(|g| g.len() >= 2) {
        let item = |count: usize| merge(recent[g[0]].clone(), json!({"count":count}));
        frequent.push(item(g.len()));
        let missed = g
            .iter()
            .map(|i| val(&recent[*i]["result"]))
            .take_while(|r| *r != "solved")
            .filter(|r| matches!(*r, "miss" | "unsolved"))
            .count();
        if missed >= 2 {
            gaps.push(item(missed))
        }
    }
    for (list, max) in [(&mut frequent, 12), (&mut gaps, 24)] {
        list.sort_by_key(|r| std::cmp::Reverse(r["count"].as_u64().unwrap()));
        list.truncate(max);
    }
    let mut active = vec![];
    for (id, marks) in buckets(rows, &V::Null) {
        let l = level(&marks, now);
        let latest = marks.iter().rev().max_by_key(|m| m.time).unwrap().raw;
        let mut bins = [0; 7];
        for m in &marks {
            let day =
                (now.date_naive() - m.time.with_timezone(now.offset()).date_naive()).num_days();
            if (0..7).contains(&day) {
                bins[6 - day as usize] += 1
            }
        }
        active.push(json!({"id":id,"at":latest["at"],"kind":latest["kind"],"uses":marks.len(),"importance":latest["importance"],"level":round(l),"layer":if l>=0.5{"hot"}else if l>=0.06{"warm"}else{"cool"},"counts":bins,"forecast":DAYS.map(|d|round(level(&marks,now+Duration::days(d))))}));
    }
    active.sort_by(|a, b| {
        b["level"]
            .as_f64()
            .unwrap()
            .total_cmp(&a["level"].as_f64().unwrap())
    });
    active.truncate(60);
    let mut grades = HashMap::new();
    for item in &mut active {
        let id = val(&item["id"]);
        let grade = v.row(id).ok().and_then(|r| {
            let event = val(&r.note["event"]);
            grades
                .entry(event)
                .or_insert_with(|| assess(v, event))
                .get(id)
                .map(Grade::name)
        });
        item["grade"] = grade.unwrap_or("unknown").into();
    }
    json!({"recent":recent,"frequent":frequent,"gaps":gaps,"active":active,"days":DAYS})
}
