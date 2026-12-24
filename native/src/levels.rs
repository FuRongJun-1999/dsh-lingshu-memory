//! 按地址、原文或证据逐级读取，核验整包、共享字段或列式编码能否还原原文。
use crate::{
    Result, check,
    codec::*,
    reading::{self, number},
    session::bindings,
    view::{Keys, View, prove},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap};

const LINE: [&str; 15] = [
    "scope", "id", "revision", "event", "origin", "part", "kind", "source", "occurred", "learned",
    "due", "until", "title", "body", "basis",
];
fn lines(rows: &[V]) -> String {
    let mut out = String::new();
    for row in rows {
        out.push_str(&canonical(row));
        out.push('\n')
    }
    out
}
fn share(rows: &[V], columns: bool) -> String {
    let mut common = rows[0].clone();
    common
        .as_object_mut()
        .unwrap()
        .retain(|k, v| k != "body" && rows[1..].iter().all(|r| r[k] == *v));
    let mut fields = rows[0]
        .as_object()
        .unwrap()
        .keys()
        .filter(|k| common.get(*k).is_none())
        .cloned()
        .collect::<Vec<_>>();
    fields.sort();
    let mut data = json!({"common":common});
    if columns {
        if fields.iter().any(|k| k == "learned")
            && fields.iter().any(|k| k == "occurred")
            && rows.iter().all(|r| r["learned"] == r["occurred"])
        {
            fields.retain(|k| k != "learned");
            data["same_as"] = json!({"learned":"occurred"});
        }
        data["columns"] = json!(fields);
        data["rows"] = json!(
            rows.iter()
                .map(|r| fields.iter().map(|k| &r[k]).collect::<Vec<_>>())
                .collect::<Vec<_>>()
        );
    } else {
        data["rows"] = rows
            .iter()
            .map(|r| V::Object(fields.iter().map(|k| (k.clone(), r[k].clone())).collect()))
            .collect();
    }
    canonical(&data) + "\n"
}
/// 功能名：解开公开的原文交付格式。适用条件：载荷在 256 KiB 内。
/// 子功能：检查列唯一性、相同时钟标记与公共字段重叠。不适用条件：解码不等于授权。
pub fn expand(encoding: &str, payload: &str) -> Result<String> {
    check(payload.len() <= 262144, "packet")?;
    if encoding == "lines" {
        return Ok(payload.to_owned());
    }
    check(matches!(encoding, "shared" | "columns"), "encoding")?;
    let d = strict_json(payload.as_bytes())?;
    let rows = d["rows"].as_array().ok_or("packet")?;
    let common = d["common"].as_object().ok_or("packet")?;
    check((1..=64).contains(&rows.len()), "packet")?;
    let mut decoded = vec![];
    if encoding == "shared" {
        check(exact(&d, &["rows", "common"]), "packet")?;
        for row in rows {
            check(
                row.as_object()
                    .is_some_and(|o| o.keys().all(|k| !common.contains_key(k))),
                "packet",
            )?;
            decoded.push(merge(d["common"].clone(), row.clone()))
        }
    } else {
        check(
            fields(&d, &["common", "columns", "rows", "same_as"]) && rows.len() >= 2,
            "packet",
        )?;
        let names = strings(&d["columns"], LINE.len(), V::is_string).map_err(|_| "packet")?;
        check(
            names.windows(2).all(|w| w[0] < w[1])
                && ["id", "body"].iter().all(|k| names.iter().any(|s| s == k))
                && names.iter().all(|k| !common.contains_key(k)),
            "packet",
        )?;
        let mut all = names
            .iter()
            .cloned()
            .chain(common.keys().cloned())
            .collect::<Keys>();
        let alias = d.get("same_as").is_some();
        if alias {
            check(
                d["same_as"] == json!({"learned":"occurred"})
                    && names.iter().any(|k| k == "occurred")
                    && all.insert("learned".into()),
                "packet",
            )?;
        }
        check(
            all.len() == LINE.len() && LINE.iter().all(|k| all.contains(*k)),
            "packet",
        )?;
        for line in rows {
            let values = line
                .as_array()
                .filter(|a| a.len() == names.len())
                .ok_or("packet")?;
            let mut row = d["common"].clone();
            for (name, v) in names.iter().zip(values) {
                row[name] = v.clone()
            }
            if alias {
                row["learned"] = row["occurred"].clone()
            }
            decoded.push(row)
        }
    }
    Ok(lines(&decoded))
}
pub type Meter<'a> = dyn Fn(&str) -> Result<usize> + 'a;
struct Limits<'a> {
    bytes: usize,
    tokens: Option<usize>,
    meter: Option<&'a Meter<'a>>,
}
struct Choice {
    count: Option<usize>,
    encoding: &'static str,
    payload: String,
    plain: String,
}
impl Choice {
    fn usage(&self) -> (Option<usize>, usize) {
        (self.count, self.payload.len())
    }
}
fn best(rows: &[V], budget: &Limits, encodings: &[&'static str]) -> Result<Option<Choice>> {
    let plain = lines(rows);
    let mut choice = None;
    for &encoding in encodings {
        let payload = if encoding == "lines" {
            plain.clone()
        } else if rows.len() < 2 {
            continue;
        } else {
            share(rows, encoding == "columns")
        };
        if payload.len() > budget.bytes {
            continue;
        }
        let count = budget.meter.map(|f| f(&payload)).transpose()?;
        if budget
            .tokens
            .is_some_and(|limit| count.is_some_and(|n| n > limit))
        {
            continue;
        }
        if choice
            .as_ref()
            .is_none_or(|c: &Choice| (count, payload.len()) < c.usage())
        {
            choice = Some(Choice {
                count,
                encoding,
                payload,
                plain: plain.clone(),
            })
        }
    }
    Ok(choice)
}
fn normalized_request(a: &V) -> Result<V> {
    check(
        a["targets"].is_array() && a.get("optional").is_none_or(V::is_array),
        "sequence",
    )?;
    let q = merge(
        json!({"max_bytes":8192,"max_items":16,"max_states":2048,"max_tokens":null,"optional":[],"packing":"standard"}),
        a.clone(),
    );
    check(
        text(&q["event"], 96) && matches!(val(&q["level"]), "address" | "original" | "evidence"),
        "level",
    )?;
    reading::preflight(&plan(&q))?;
    let optional = strings(&q["optional"], 32, |k| key(val(k))).map_err(|_| "selection")?;
    let target = array(&q["targets"])?;
    check(
        optional.is_empty()
            || q["level"] == "original"
                && optional
                    .iter()
                    .all(|k| !target.iter().any(|x| x == k.as_str())),
        "selection",
    )?;
    check(
        q["packing"] == "standard"
            || q["level"] == "original" && matches!(val(&q["packing"]), "compact" | "conserve"),
        "encoding",
    )?;
    if !q["max_tokens"].is_null() {
        number(&q["max_tokens"], 262144)?;
    }
    Ok(q)
}
fn plan(q: &V) -> V {
    json!({"event":q["event"],"targets":q["targets"],"items":q["max_items"],"capacity":q["max_bytes"],"states":q["max_states"]})
}
pub(crate) fn collect(v: &View, a: &V) -> Result<V> {
    collect_with(v, a, None)
}
/// 功能名：封装分层证据。适用条件：限定事项、必读清单和可选原件。
/// 子功能：先保障必读项，再按原顺序尝试可选项与压缩格式；有词元上限时必须提供计量器。
/// 不适用条件：不允许以截断原文或虚构词元计数满足预算。
pub fn collect_with(v: &View, a: &V, meter: Option<&Meter>) -> Result<V> {
    check(
        fields(
            a,
            &[
                "event",
                "targets",
                "level",
                "max_bytes",
                "max_items",
                "max_states",
                "max_tokens",
                "optional",
                "packing",
            ],
        ),
        "fields",
    )?;
    let q = normalized_request(a)?;
    let signature = digest(&json!([v.scope, bindings(&v.parts), q]));
    let level = val(&q["level"]);
    let event = val(&q["event"]);
    let mut ids = strings(&q["targets"], 16, |k| key(val(k)))?;
    let optional = strings(&q["optional"], 32, |k| key(val(k)))?;
    let items = number(&q["max_items"], 64)?;
    let mut budget = Limits {
        bytes: number(&q["max_bytes"], 262144)?,
        tokens: q["max_tokens"].as_u64().map(|x| x as usize),
        meter,
    };
    let mut checked = 0usize;
    let mut examined = 0usize;
    let mut excluded = vec![];
    let mut oversized = vec![];
    let mut baseline = V::Null;
    let mut packet = json!({"status":"budget","head":v.head,"request_digest":signature,"reached":"none","ids":[],"encoding":"","payload":"","bytes_used":0,"tokens_used":null,"excluded":[],"oversized":[],"examined":0,"packages_checked":0,"plain_bytes":0,"baseline":null});
    if budget.bytes == 0 || budget.tokens == Some(0) || ids.len() > items {
        return Ok(packet);
    }
    if budget.tokens.is_some() && meter.is_none() {
        packet["status"] = "meter_unavailable".into();
        return Ok(packet);
    }
    let mut chosen = None;
    match level {
        "address" => {
            let mut rows = vec![];
            for k in &ids {
                let Some(r) = v
                    .row(k)
                    .ok()
                    .filter(|r| r.active() && r.note["event"] == event)
                else {
                    packet["status"] = "blocked".into();
                    return Ok(packet);
                };
                rows.push(json!({"scope":v.scope,"id":k,"revision":r.card["revision"],"event":event,"part":r.note["part"]}));
            }
            chosen = best(&rows, &budget, &["lines"])?;
        }
        "evidence" => {
            let mut reached_limit = false;
            let route = reading::routes(v, &plan(&q), |route| {
                if checked == 64 {
                    reached_limit = true;
                    return Ok(true);
                }
                checked += 1;
                let mut order = vec![];
                let mut witnesses = BTreeMap::new();
                let mut rows = vec![];
                for step in array(&route["steps"])? {
                    let k = val(&step["id"]);
                    let r = v.row(k)?;
                    let via = array(&step["via"])?;
                    check(
                        r.note["event"] == event
                            && r.readable()
                            && (via.is_empty() && r.root()
                                || array(&r.note["paths"])?.contains(&step["via"])
                                    && via
                                        .iter()
                                        .all(|x| order.iter().any(|y: &String| x == y.as_str()))),
                        "witness",
                    )?;
                    order.push(k.to_owned());
                    witnesses.insert(k.into(), step["via"].clone());
                    rows.push(reading::line(v, k, &witnesses)?)
                }
                check(ids.iter().all(|k| order.contains(k)), "witness")?;
                chosen = best(&rows, &budget, &["lines", "shared"])?;
                if chosen.is_some() {
                    ids = order;
                    Ok(true)
                } else {
                    Ok(false)
                }
            })?;
            examined = number(&route["examined"], 8192)?;
            if reached_limit || route["status"] != "ready" {
                packet["status"] = if reached_limit {
                    json!("limit")
                } else {
                    route["status"].clone()
                };
                packet["examined"] = examined.into();
                packet["packages_checked"] = checked.into();
                return Ok(packet);
            }
        }
        _ => {
            let mut proof = vec![];
            let eligible = prove(
                v.rows
                    .iter()
                    .filter(|r| r.readable() && r.note["event"] == event),
                Some(&mut proof),
            );
            if !ids.iter().all(|k| eligible.contains(k)) {
                packet["status"] = "blocked".into();
                return Ok(packet);
            }
            let witnesses = proof.into_iter().collect::<BTreeMap<_, _>>();
            let order = ids.iter().chain(&optional).cloned().collect::<Vec<_>>();
            excluded = optional
                .iter()
                .filter(|k| !eligible.contains(*k))
                .cloned()
                .collect();
            let mut cache = HashMap::new();
            for k in order.iter().filter(|k| eligible.contains(*k)) {
                cache.insert(k.clone(), reading::line(v, k, &witnesses)?);
            }
            let price =
                |ls: &[String], formats: &[&'static str], cap: &Limits| -> Result<Option<Choice>> {
                    if ls
                        .iter()
                        .map(|k| val(&cache[k]["body"]).len())
                        .sum::<usize>()
                        > cap.bytes
                    {
                        return Ok(None);
                    }
                    best(
                        &ls.iter().map(|k| cache[k].clone()).collect::<Vec<_>>(),
                        cap,
                        formats,
                    )
                };
            let mut stages = vec![&["lines"][..], &["lines", "shared"][..]];
            if q["packing"] != "standard" {
                stages.push(&["columns"])
            }
            for (i, formats) in stages.into_iter().enumerate() {
                if let Some(fit) = price(&ids, formats, &budget)?
                    && chosen.as_ref().is_none_or(|x| fit.usage() < x.usage())
                {
                    chosen = Some(fit)
                }
                if chosen.is_none() {
                    if i == 0 && q["packing"] == "conserve" {
                        return Ok(packet);
                    }
                    continue;
                }
                for k in &optional {
                    if ids.len() == items {
                        break;
                    }
                    if !eligible.contains(k) || ids.contains(k) {
                        continue;
                    }
                    let trial = order
                        .iter()
                        .filter(|j| *j == k || ids.contains(j))
                        .cloned()
                        .collect::<Vec<_>>();
                    if let Some(fit) = price(&trial, formats, &budget)? {
                        ids = trial;
                        chosen = Some(fit)
                    }
                }
                if i == 0 {
                    let fit = chosen.as_ref().unwrap();
                    baseline = json!({"items":ids.len(),"bytes_used":fit.payload.len(),"tokens_used":fit.count});
                    if cache.len() == 1 {
                        break;
                    }
                    if q["packing"] == "conserve" {
                        if meter.is_some() {
                            budget.tokens = fit.count
                        } else {
                            budget.bytes = fit.payload.len()
                        }
                    }
                }
            }
            oversized = optional
                .iter()
                .filter(|k| eligible.contains(*k) && !ids.contains(k))
                .cloned()
                .collect();
        }
    }
    let Some(c) = chosen else { return Ok(packet) };
    check(expand(c.encoding, &c.payload)? == c.plain, "encoding")?;
    let status = if excluded.is_empty() && oversized.is_empty() {
        "ready"
    } else {
        "partial"
    };
    Ok(
        json!({"status":status,"head":v.head,"request_digest":signature,"reached":level,"ids":ids,"encoding":c.encoding,"payload":c.payload,"bytes_used":c.payload.len(),"tokens_used":c.count,"excluded":excluded,"oversized":oversized,"examined":examined,"packages_checked":checked,"plain_bytes":c.plain.len(),"baseline":baseline}),
    )
}
pub fn verify(v: &View, a: &V, draft: &V, present: &str, meter: Option<&Meter>) -> Result<bool> {
    if !matches!(val(&draft["status"]), "ready" | "partial")
        || draft["payload"] != present
        || draft["head"] != v.head
    {
        return Ok(false);
    }
    Ok(*draft == collect_with(v, a, meter)?)
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    t.fields(
        &["event", "targets", "level"],
        &[
            "max_bytes",
            "max_items",
            "max_states",
            "max_tokens",
            "optional",
            "packing",
        ],
    )?;
    Ok(Outcome::Read(collect(t.view, t.args)?))
}
