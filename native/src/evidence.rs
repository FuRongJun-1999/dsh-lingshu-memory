//! 内置证据核验。角色和计量约束不够明确时返回暂缓回执，禁止用猜测的数值填补。
use crate::{
    Result, check,
    codec::*,
    view::Keys,
    workflow::{Outcome, Task},
};
use chrono::NaiveDate;
use serde_json::{Value as V, json};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    sync::LazyLock,
};
pub const SKILL: &str = "evidence-v1";
pub(crate) static BOOK: LazyLock<V> =
    LazyLock::new(|| strict_json(include_bytes!("../assets/evidence.json")).expect("证据手册"));
enum Stop {
    Error(&'static str),
    Hold {
        status: &'static str,
        reason: &'static str,
        refs: Vec<String>,
    },
}
type Decision<T> = std::result::Result<T, Stop>;
impl From<&'static str> for Stop {
    fn from(e: &'static str) -> Self {
        Self::Error(e)
    }
}
fn hold(reason: &'static str) -> Stop {
    halt("incomplete", reason, vec![])
}
fn at(reason: &'static str, id: &str) -> Stop {
    halt("incomplete", reason, vec![id.into()])
}
fn halt(status: &'static str, reason: &'static str, refs: Vec<String>) -> Stop {
    Stop::Hold {
        status,
        reason,
        refs,
    }
}
fn contract(a: &V) -> Decision<()> {
    let op = val(&a["op"]);
    let Some(ret) = BOOK["returns"].get(op) else {
        return Err(halt("unsupported", "operation", vec![]));
    };
    if a["returns"] != *ret {
        return Err(halt("mismatch", "return_type", vec![]));
    }
    let mut required = vec!["object", "action"];
    let mut allowed = vec!["op", "returns"];
    if matches!(op, "first" | "last") {
        allowed.push("actors");
        if !strings(&a["actors"], 16, |x| short(x, 96)).is_ok_and(|ls| ls.len() >= 2) {
            return Err(hold("actors"));
        }
    } else {
        required.push("actor")
    }
    if matches!(op, "sum" | "balance") {
        required.push("unit")
    }
    if op == "elapsed" {
        required.push("end_action");
        if a["end_action"] == a["action"] {
            return Err(hold("endpoints"));
        }
    }
    if a.get("owner").is_some() {
        required.push("owner")
    }
    if !required
        .iter()
        .all(|k| short(&a[*k], if *k == "unit" { 12 } else { 96 }))
    {
        return Err(hold("required"));
    }
    allowed.extend(required);
    if !fields(a, &allowed) {
        return Err(halt("unsupported", "constraint", vec![]));
    }
    Ok(())
}
fn date(value: &V, id: &str) -> Decision<NaiveDate> {
    let s = val(value);
    NaiveDate::parse_from_str(s, "%Y-%m-%d")
        .ok()
        .filter(|d| s.len() == 10 && s == d.to_string() && !s.starts_with("0000"))
        .ok_or_else(|| at("date", id))
}
fn literal(r: &V, id: &str) -> Decision<V> {
    let body = val(&r["text"]);
    if !short(&r["text"], 512) {
        return Err(at("quote", id));
    }
    for k in ["actor", "action", "object", "owner"] {
        if let Some(s) = r[k].as_str()
            && (!rx!(r"^[\p{L}\p{N}_ .-]+$").is_match(s)
                || rx!("已|计划|待确认|未|不|没|否认|的").is_match(s))
        {
            return Err(at("role_boundary", id));
        }
    }
    let (on, tail) = body
        .split_once('，')
        .filter(|(s, _)| rx!(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$").is_match(s))
        .ok_or_else(|| at("quote", id))?;
    let tail = tail
        .strip_prefix(val(&r["actor"]))
        .ok_or_else(|| at("quote", id))?;
    let (state, tail) = [
        ("已", "done"),
        ("计划", "plan"),
        ("未", "denied"),
        ("待确认", "unknown"),
    ]
    .into_iter()
    .find_map(|(label, state)| tail.strip_prefix(label).map(|s| (state, s)))
    .ok_or_else(|| at("quote", id))?;
    let owner = r["owner"]
        .as_str()
        .map(|name| format!("{name}的"))
        .unwrap_or_default();
    let target = format!("{}{owner}{}", val(&r["action"]), val(&r["object"]));
    let tail = tail.strip_prefix(&target).ok_or_else(|| at("quote", id))?;
    let extra = tail.strip_suffix('。').unwrap_or(tail);
    let mut d = json!({"on":on,"state":state});
    if extra.is_empty() {
        return Ok(d);
    }
    let extra = extra
        .strip_prefix('，')
        .filter(|s| !s.is_empty() && !s.contains(['，', '。']))
        .ok_or_else(|| at("quote", id))?;
    if let Some(member) = extra.strip_prefix("编号").filter(|s| key(s)) {
        d["member"] = member.into();
        return Ok(d);
    }
    let cap = rx!(r"^(累计|新增|减少)(0|[1-9][0-9]{0,11})([a-zA-Z\u4e00-\u9fff]{1,12})$")
        .captures(extra)
        .ok_or_else(|| at("measure", id))?;
    d["kind"] = match &cap[1] {
        "累计" => "total",
        "新增" => "add",
        _ => "subtract",
    }
    .into();
    d["amount"] = cap[2].parse::<i64>().map_err(|_| at("measure", id))?.into();
    d["unit"] = (&cap[3]).into();
    Ok(d)
}
#[derive(PartialEq, Eq)]
struct Fact {
    actor: String,
    action: String,
    object: String,
    owner: Option<String>,
    on: NaiveDate,
    state: String,
    kind: String,
    amount: Option<i64>,
    unit: Option<String>,
    member: Option<String>,
}
struct Evidence {
    id: String,
    event: String,
    reported: NaiveDate,
    fact: Fact,
}
fn bind(r: &V) -> Decision<Evidence> {
    let id = val(&r["id"]);
    check(key(id), "source")?;
    if !["event", "speaker", "reported", "actor", "action", "object"]
        .iter()
        .all(|k| r.get(*k).is_some())
        || !key(val(&r["event"]))
    {
        return Err(at("binding", id));
    }
    check(
        fields(
            r,
            &[
                "id", "event", "speaker", "reported", "actor", "action", "object", "owner", "text",
                "fact",
            ],
        ) && r.get("text").is_some() != r.get("fact").is_some(),
        "record_fields",
    )?;
    if !["actor", "action", "object", "speaker", "owner"]
        .iter()
        .all(|k| r.get(*k).is_none_or(|x| short(x, 96)))
    {
        return Err(at("binding", id));
    }
    let d = if r.get("text").is_some() {
        literal(r, id)?
    } else {
        r["fact"].clone()
    };
    check(d.is_object(), "fact")?;
    let state = val(&d["state"]);
    if d.get("on").is_none() || !matches!(state, "done" | "plan" | "denied" | "unknown") {
        return Err(at("state_or_date", id));
    }
    let kind = if exact(&d, &["on", "state"]) {
        "event"
    } else if exact(&d, &["on", "state", "member"]) && key(val(&d["member"])) {
        "member"
    } else if exact(&d, &["on", "state", "unit", "kind", "amount"]) {
        if !matches!(val(&d["kind"]), "total" | "add" | "subtract")
            || !d["amount"].as_u64().is_some_and(|n| n < 1_000_000_000_000)
            || !short(&d["unit"], 12)
        {
            return Err(at("measure", id));
        }
        val(&d["kind"])
    } else {
        return Err(at("fact_fields", id));
    };
    let on = date(&d["on"], id)?;
    let reported = date(&r["reported"], id)?;
    if matches!(state, "done" | "denied") && on > reported {
        return Err(at("future", id));
    }
    let fact = Fact {
        actor: val(&r["actor"]).into(),
        action: val(&r["action"]).into(),
        object: val(&r["object"]).into(),
        owner: r["owner"].as_str().map(str::to_owned),
        on,
        state: state.into(),
        kind: kind.into(),
        amount: d["amount"].as_i64(),
        unit: d["unit"].as_str().map(str::to_owned),
        member: d["member"].as_str().map(str::to_owned),
    };
    Ok(Evidence {
        id: id.into(),
        event: val(&r["event"]).into(),
        reported,
        fact,
    })
}
fn refs(rows: &[&Evidence]) -> Vec<String> {
    rows.iter().map(|r| r.id.clone()).collect()
}
fn select<'a>(ask: &V, rows: &'a [Evidence], skipped: &mut V) -> Decision<Vec<&'a Evidence>> {
    let mut positions = HashMap::new();
    let mut groups = Vec::<Vec<&Evidence>>::new();
    for row in rows {
        let i = positions.entry(&row.event).or_insert_with(|| {
            groups.push(vec![]);
            groups.len() - 1
        });
        groups[*i].push(row)
    }
    let mut selected = vec![];
    for group in groups {
        let relevant = group
            .iter()
            .copied()
            .filter(|r| {
                let f = &r.fact;
                let who = if let Some(ls) = ask["actors"].as_array() {
                    ls.iter().any(|p| p == f.actor.as_str())
                } else {
                    ask["actor"] == f.actor
                };
                who && (ask["action"] == f.action || ask["end_action"] == f.action)
                    && ask["object"] == f.object
            })
            .collect::<Vec<_>>();
        if relevant
            .iter()
            .any(|r| r.fact.owner.is_some() != ask.get("owner").is_some())
        {
            return Err(halt("incomplete", "owner", refs(&relevant)));
        }
        let matches = relevant
            .iter()
            .filter(|r| r.fact.owner.as_deref() == ask["owner"].as_str())
            .count();
        if matches == 0 {
            for r in group {
                skipped[&r.id] = "scope".into()
            }
            continue;
        }
        let mut ids = refs(&group);
        ids.sort();
        let first = &group[0].fact;
        if matches != group.len()
            || group
                .iter()
                .any(|r| r.fact.actor != first.actor || r.fact.action != first.action)
        {
            return Err(halt("conflict", "event", ids));
        }
        let primary = group
            .iter()
            .filter(|r| r.fact.state == "done")
            .min_by_key(|r| (r.reported, &r.id));
        if let Some(primary) = primary
            && group.iter().any(|r| {
                r.fact.state == "denied" || r.fact.state == "done" && r.fact != primary.fact
            })
        {
            return Err(halt("conflict", "event", ids));
        }
        if group.iter().any(|r| r.fact.state == "unknown") {
            return Err(halt("incomplete", "unknown", ids));
        }
        let primary = primary.map(|r| r.id.as_str());
        for r in group {
            if r.fact.state != "done" {
                skipped[&r.id] = r.fact.state.clone().into()
            } else if Some(r.id.as_str()) != primary {
                skipped[&r.id] = "duplicate".into()
            } else {
                selected.push(r)
            }
        }
    }
    if selected.is_empty() {
        return Err(halt(
            "incomplete",
            "no_actual",
            rows.iter()
                .filter(|r| skipped[&r.id] != "scope")
                .map(|r| r.id.clone())
                .collect(),
        ));
    }
    selected.sort_by_key(|r| (r.fact.on, r.id.as_str()));
    Ok(selected)
}

fn quantity(op: &str, rows: &[&Evidence], unit: &str) -> Decision<i64> {
    for r in rows {
        let f = &r.fact;
        if f.amount.is_none() {
            return Err(at("amount", &r.id));
        }
        if f.unit.as_deref() != Some(unit) {
            return Err(at("unit", &r.id));
        }
        if op == "sum" && f.kind != "add" {
            return Err(at("not_increment", &r.id));
        }
    }
    if op == "sum" {
        return Ok(rows.iter().map(|r| r.fact.amount.unwrap()).sum());
    }
    let mut value = None;
    for group in rows.chunk_by(|a, b| a.fact.on == b.fact.on) {
        let totals = group
            .iter()
            .filter(|r| r.fact.kind == "total")
            .map(|r| r.fact.amount.unwrap())
            .collect::<HashSet<_>>();
        if !totals.is_empty() {
            if group.iter().any(|r| r.fact.kind != "total") {
                return Err(halt("incomplete", "day_order", refs(group)));
            }
            if totals.len() != 1 || value.is_some_and(|n| !totals.contains(&n)) {
                return Err(halt("conflict", "snapshot", refs(group)));
            }
            value = totals.into_iter().next();
        } else {
            let Some(n) = value else {
                return Err(halt("incomplete", "baseline", refs(group)));
            };
            let next = n + group
                .iter()
                .map(|r| {
                    let f = &r.fact;
                    if f.kind == "add" {
                        f.amount.unwrap()
                    } else {
                        -f.amount.unwrap()
                    }
                })
                .sum::<i64>();
            if next < 0 {
                return Err(halt("conflict", "negative", refs(group)));
            }
            value = Some(next)
        }
    }
    value.ok_or_else(|| hold("baseline"))
}
fn compute(a: &V, rows: &[&Evidence]) -> Decision<V> {
    let op = val(&a["op"]);
    let mut result = json!({"type":BOOK["returns"][op]});
    let value = match op {
        "sum" | "balance" => {
            result["unit"] = a["unit"].clone();
            json!(quantity(op, rows, val(&a["unit"]))?)
        }
        "count" => {
            let missing = rows
                .iter()
                .filter(|r| r.fact.member.is_none())
                .map(|r| r.id.clone())
                .collect::<Vec<_>>();
            if !missing.is_empty() {
                return Err(halt("incomplete", "member", missing));
            }
            json!(
                rows.iter()
                    .map(|r| &r.fact.member)
                    .collect::<HashSet<_>>()
                    .len()
            )
        }
        "first" | "last" => {
            let actors = rows.iter().map(|r| &r.fact.actor).collect::<HashSet<_>>();
            if actors.len() != array(&a["actors"])?.len() {
                return Err(hold("actors"));
            }
            let extreme = &rows[if op == "first" { 0 } else { rows.len() - 1 }].fact;
            if rows
                .iter()
                .any(|r| r.fact.on == extreme.on && r.fact.actor != extreme.actor)
            {
                return Err(halt(
                    "incomplete",
                    "tie",
                    rows.iter()
                        .filter(|r| r.fact.on == extreme.on)
                        .map(|r| r.id.clone())
                        .collect(),
                ));
            }
            json!(extreme.actor)
        }
        _ => {
            let dates = |k: &str| {
                rows.iter()
                    .filter(|r| a[k] == r.fact.action)
                    .map(|r| r.fact.on)
                    .collect::<HashSet<_>>()
            };
            let starts = dates("action");
            if starts.len() != 1 {
                return Err(hold("endpoints"));
            }
            let start = starts.into_iter().next().unwrap();
            if op == "when" {
                json!(start)
            } else {
                let ends = dates("end_action");
                if ends.len() != 1 || rows.len() != 2 {
                    return Err(hold("endpoints"));
                }
                let days = (ends.into_iter().next().unwrap() - start).num_days();
                if days < 0 {
                    return Err(halt("conflict", "order", vec![]));
                }
                json!(days)
            }
        }
    };
    result["value"] = value;
    Ok(result)
}
fn verify_answer(ask: &V, rows: &[&Evidence], result: &V, q: &V) -> Decision<()> {
    let op = val(&ask["op"]);
    let facts = rows.iter().map(|r| &r.fact).collect::<Vec<_>>();
    let mut expected = json!({"type":BOOK["returns"][op]});
    let value = match op {
        "sum" | "balance" => {
            expected["unit"] = ask["unit"].clone();
            let mut value = 0i64;
            for f in facts.iter().rev() {
                let n = f.amount.ok_or_else(|| hold("amount"))?;
                value += if f.kind == "subtract" { -n } else { n };
                if f.kind == "total" {
                    break;
                }
            }
            json!(value)
        }
        "count" => json!(
            facts
                .iter()
                .filter_map(|f| f.member.clone())
                .collect::<Keys>()
                .len()
        ),
        "first" | "last" => {
            let days = facts.iter().map(|f| f.on);
            let on = if op == "first" {
                days.min()
            } else {
                days.max()
            };
            json!(facts.iter().find(|f| Some(f.on) == on).map(|f| &f.actor))
        }
        "when" => json!(facts[0].on),
        _ => {
            let dates = facts
                .iter()
                .map(|f| (f.action.as_str(), f.on))
                .collect::<BTreeMap<_, _>>();
            json!((dates[val(&ask["end_action"])] - dates[val(&ask["action"])]).num_days())
        }
    };
    expected["value"] = value;
    for (name, answer) in [
        ("output", result),
        ("candidate", q.get("candidate").unwrap_or(result)),
    ] {
        if answer != &expected {
            return Err(halt("mismatch", name, vec![]));
        }
    }
    Ok(())
}
/// 功能名：建立待核验的初始回执。适用条件：已选定内置核验技能。
/// 子功能：保留输入摘要与未执行的检查项。不适用条件：不代表已通过核验。
fn initial_receipt(q: &V) -> V {
    json!({"skill":SKILL,"recipe":crate::assets::identifier(&BOOK["recipe"]),"checks":{"question":null,"coverage":null,"binding":null,"calculation":null,"answer":null},"input_sha256":digest(q),"candidate_checked":false,"deliverable":false})
}

/// 功能名：按五道检查生成核验回执。适用条件：请求给出了明确问题与来源列表。
/// 子功能：检查条件、覆盖、绑定、计算、发稿，失败保留已核对的出处与下一步。不适用条件：不推测缺失信息。
pub fn run(skill: &str, q: &V) -> Result<V> {
    check(skill == SKILL, "skill_version")?;
    check(
        fields(q, &["ask", "complete", "records", "candidate"])
            && q["ask"].is_object()
            && q["records"].as_array().is_some_and(|ls| ls.len() <= 64),
        "request",
    )?;
    let a = &q["ask"];
    let records = array(&q["records"])?;
    let mut receipt = initial_receipt(q);
    let mut stage = "question";
    let calculation = (|| -> Decision<V> {
        contract(a)?;
        receipt["checks"][stage] = true.into();
        stage = "coverage";
        if q["complete"] != true || records.is_empty() {
            return Err(hold("coverage"));
        }
        receipt["checks"][stage] = true.into();
        stage = "binding";
        let rows = records.iter().map(bind).collect::<Decision<Vec<_>>>()?;
        let mut seen = HashSet::new();
        let duplicates = rows
            .iter()
            .filter(|r| !seen.insert(&r.id))
            .map(|r| r.id.clone())
            .collect::<Keys>();
        if !duplicates.is_empty() {
            return Err(halt(
                "incomplete",
                "duplicate_source",
                duplicates.into_iter().collect(),
            ));
        }
        let mut skipped = json!({});
        receipt["basis"] = if records.iter().all(|r| r.get("text").is_some()) {
            "literal"
        } else {
            "host_mapped"
        }
        .into();
        let selected = select(a, &rows, &mut skipped)?;
        receipt["considered"] = json!(refs(&selected));
        receipt["excluded"] = skipped;
        receipt["checks"][stage] = true.into();
        stage = "calculation";
        let result = compute(a, &selected)?;
        receipt["checks"][stage] = true.into();
        stage = "answer";
        receipt["candidate_checked"] = q.get("candidate").is_some().into();
        verify_answer(a, &selected, &result, q)?;
        receipt["checks"][stage] = true.into();
        Ok(result)
    })();
    match calculation {
        Err(Stop::Error(reason)) => Err(reason),
        Err(Stop::Hold {
            status,
            reason,
            refs,
        }) => {
            receipt["checks"][stage] = false.into();
            let ids = if refs.is_empty() {
                receipt
                    .get("considered")
                    .cloned()
                    .unwrap_or_else(|| json!([]))
            } else {
                json!(refs)
            };
            Ok(merge(
                receipt,
                json!({"status":status,"reason":reason,"next":BOOK["next"][reason],"refs":ids}),
            ))
        }
        Ok(out) => {
            receipt["used"] = receipt
                .as_object_mut()
                .unwrap()
                .remove("considered")
                .ok_or("checklist")?;
            Ok(merge(
                receipt,
                json!({"status":"computed","deliverable":true,"result":out}),
            ))
        }
    }
}
/// 功能名：按日记原件核验。适用条件：技能版本匹配并提供合法映射。
/// 子功能：比对来源集合，成功及暂缓均附当前版本与日记依据。不适用条件：缺失原件不得交付推断。
pub(crate) fn from_diary(t: &Task) -> Result<Outcome> {
    t.fields(&["skill", "event", "request"], &[])?;
    let a = t.args;
    let v = t.view;
    check(a["skill"] == SKILL, "skill_version")?;
    let q = &a["request"];
    let mappings = q["records"].as_array().ok_or("request")?;
    check(
        mappings.iter().all(|r| {
            fields(r, &["id", "event", "actor", "action", "object", "owner"])
                && ["id", "event", "actor", "action", "object"]
                    .iter()
                    .all(|k| r.get(*k).is_some())
        }),
        "mapping",
    )?;
    if q["complete"] != true || mappings.is_empty() {
        return Ok(Outcome::Read(merge(
            run(SKILL, q)?,
            json!({"head":v.head,"basis":"diary"}),
        )));
    }
    let ids = mappings
        .iter()
        .map(|r| val(&r["id"]).to_owned())
        .collect::<Vec<_>>();
    let set = ids.iter().cloned().collect::<Keys>();
    check(
        ids.len() <= 16 && ids.len() == set.len() && ids.iter().all(|n| key(n)),
        "selection",
    )?;
    let event = &a["event"];
    check(text(event, 96), "level")?;
    let pool = v
        .rows
        .iter()
        .filter(|r| {
            r.active()
                && r.note["event"] == *event
                && r.note["part"] == "diary"
                && r.note["kind"] == "message"
        })
        .map(|r| r.id().into())
        .collect::<Keys>();
    let request = json!({"event":event,"targets":ids,"level":"evidence","max_bytes":65536});
    if set != pool
        || crate::levels::collect(v, &request)?["status"] != "ready"
        || ids.iter().any(|k| !v.row(k).is_ok_and(|r| r.root()))
    {
        return Ok(Outcome::Read(merge(
            initial_receipt(q),
            json!({"status":"incomplete","reason":"sources","refs":[],"next":BOOK["next"]["sources"],"head":v.head,"basis":"diary",
                "checks":{"question":null,"coverage":null,"binding":false,"calculation":null,"answer":null}}),
        )));
    }
    let mut records = vec![];
    for m in mappings {
        let n = &v.row(val(&m["id"]))?.note;
        records.push(merge(m.clone(),json!({"text":n["body"],"speaker":n["source"],"reported":instant(val(&n["occurred"]))?.date_naive()})))
    }
    Ok(Outcome::Read(merge(
        run(SKILL, &merge(q.clone(), json!({"records":records})))?,
        json!({"head":v.head,"basis":"diary"}),
    )))
}

/// 功能名：构建便携手册。适用条件：无需工作区的材料查询。
/// 子功能：用内存账本发布并查验原理页，复用正式检索路径。不适用条件：不接受外来工作区作为内置手册。
pub fn handbook(phrase: &str, detail: bool) -> Result<V> {
    use crate::{
        Ledger, Session,
        search::{Query, clean},
        view::View,
    };
    let edition = "2026-12-24T00:00:00+00:00";
    let now = instant(edition)?;
    let mut log = Ledger::new(json!({"project":"builtin","owner":"handbook"}))?;
    let mut changes = vec![];
    let mut ids = vec![];
    let mut sources = json!({});
    for rule in array(&BOOK["rules"])? {
        ids.push(&rule["id"]);
        sources[val(&rule["id"])] = pick(rule, &["title", "body"]);
        changes.push(json!({"op":"add","note":merge(rule.clone(),json!({"part":"library","kind":"method","event":SKILL,"occurred":edition,"source":"handbook"}))}))
    }
    log.append(changes, &log.head.clone(), "principles", edition)?;
    let mut s = Session::from_memory(log);
    let mut draft = json!({"action":"preview_entry","event":SKILL,"title":BOOK["recipe"]["name"],"body":BOOK["abstract"],"paths":[ids]});
    let preview = s.work(&draft, &s.log.head.clone(), now)?;
    check(preview["status"] == "review", "handbook")?;
    draft["action"] = "publish_entry".into();
    draft["token"] = SKILL.into();
    draft["fingerprint"] = preview["fingerprint"].clone();
    s.work(&draft, &s.log.head.clone(), now)?;
    let mut page = s.work(
        &json!({"action":"page","event":SKILL}),
        &s.log.head.clone(),
        now,
    )?;
    let entry = page["entries"][0].take();
    check(
        entry["status"] == "grounded" && entry["category"] == "entry",
        "handbook",
    )?;
    let v = View::build(&s.log, now, now, None, &s.parts)?;
    let hits = Query {
        phrase,
        mode: "related",
        inspect: false,
        history: false,
        limit: 8,
        bytes: 16384,
        within: None,
    }
    .part(&v, "library")?;
    let item = json!({"id":SKILL,"name":BOOK["recipe"]["name"],"summary":v.row(val(&entry["id"]))?.note["body"],"knowledge_id":entry["id"],
        "recipe_id":crate::assets::identifier(&BOOK["recipe"]),"show":format!("lingshu1 skill show {SKILL}"),"run":format!("lingshu1 skill run {SKILL}")});
    if detail {
        let checklist = strict_json(crate::assets::pack(&BOOK["recipe"]).as_bytes())?;
        return Ok(merge(
            item,
            json!({"knowledge":entry,"sources":sources,"checklist":checklist,"usage":BOOK["usage"],"example":BOOK["example"]}),
        ));
    }
    let normalized = clean(phrase);
    let words = rx!("[a-z0-9]+")
        .find_iter(&normalized)
        .map(|m| m.as_str())
        .collect::<HashSet<_>>();
    let mut matches = vec![];
    for h in array(&hits["hits"])? {
        if !phrase.is_empty() && normalized.is_ascii() {
            let text = clean(&format!("{} {SKILL}", val(&h["document"]["body"])));
            if !rx!("[a-z0-9]+")
                .find_iter(&text)
                .any(|m| words.contains(m.as_str()))
            {
                continue;
            }
        }
        matches.push(&h["document"]["id"])
    }
    Ok(json!({"skills":if matches.is_empty(){vec![]}else{vec![item]},"matches":matches}))
}
pub fn selfcheck() -> Result<V> {
    let r = &BOOK["recipe"];
    check(
        crate::assets::unpack(&json!(crate::assets::pack(r)))? == *r,
        "checklist",
    )?;
    let mut passed = vec![];
    for (name, status, reason) in [
        ("ready", "computed", ""),
        ("question", "mismatch", "return_type"),
        ("coverage", "incomplete", "coverage"),
        ("binding", "incomplete", "quote"),
        ("calculation", "incomplete", "unit"),
        ("answer", "mismatch", "candidate"),
    ] {
        let mut q = BOOK["example"].clone();
        match name {
            "question" => q["ask"]["returns"] = "date".into(),
            "coverage" => q["complete"] = false.into(),
            "binding" => q["records"][1]["actor"] = "小桥".into(),
            "calculation" => q["ask"]["unit"] = "箱".into(),
            "answer" => q["candidate"] = json!({"type":"quantity","unit":"件","value":9}),
            _ => {}
        }
        let result = run(SKILL, &q)?;
        check(
            result["status"] == status && val(&result["reason"]) == reason,
            "selfcheck",
        )?;
        check(
            if name == "ready" {
                result["result"] == json!({"type":"quantity","unit":"件","value":10})
            } else {
                result["checks"][name] == false && result.get("result").is_none()
            },
            "selfcheck",
        )?;
        passed.push(name)
    }
    Ok(json!({"skill":SKILL,"status":"passed","cases":passed}))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn independent_receipt() {
        assert_eq!(selfcheck().unwrap()["status"], "passed");
        let detail = handbook("", true).unwrap();
        assert_eq!(
            run(SKILL, &detail["example"]).unwrap()["result"]["value"],
            10
        );
        let q = merge(
            detail["example"].clone(),
            json!({"candidate":{"type":"quantity","value":10.0,"unit":"件"}}),
        );
        let out = run(SKILL, &q).unwrap();
        assert_eq!(out["reason"], "candidate");
        assert!(out.get("result").is_none());
    }
}
