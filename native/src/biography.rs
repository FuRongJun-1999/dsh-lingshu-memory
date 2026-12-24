//! 人物经历按原件汇总角色、关联人和主题。待核推断单独计数，默认不混入经历。
use crate::{
    Result, check,
    codec::*,
    ledger::references,
    network::{Network, category, check_matter, expiry, pagination, term, unique},
    planner::zone,
    search::clean,
    view::{Keys, Row, View},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap};
const PREVIEW: usize = 16;
pub(crate) fn kind(v: &View, k: &str) -> Option<&'static str> {
    let r = v.row(k).ok()?;
    if !r.live() {
        return None;
    }
    if r.note["part"] == "diary" && r.root() && r.readable() {
        match val(&r.note["kind"]) {
            "trial" => return Some("trial"),
            "feeling" => return Some("feeling"),
            _ => {}
        }
    }
    category(v, k, val(&r.note["event"]))
}
fn topic(n: &V) -> &'static str {
    if n["origin"] == "inferred" {
        return "待核推断";
    }
    match val(&n["kind"]) {
        "message" => "对话",
        "event" => "事件",
        "feedback" => "反馈",
        "feeling" => "感受",
        "trial" => "试验",
        "promise" => "承诺",
        "preference" => "偏好",
        "profile" => "个人资料",
        "agreement" => "约定",
        "claim" => "知识",
        _ => "",
    }
}
pub(crate) type Topics = BTreeMap<(String, String), String>;
pub(crate) fn topics(net: &Network) -> Result<Topics> {
    let mut out = Topics::new();
    for k in &net.experiences {
        let e = &net.versions[k].data;
        let id = val(&e["source"]);
        if kind(net.v, id).is_some_and(|t| t != "inference") {
            out.entry((val(&e["person"]).into(), id.into()))
                .or_insert_with(|| val(&e["topic"]).into());
        }
    }
    for (p, k) in &net.pins {
        out.entry((p.clone(), k.clone()))
            .or_insert(topic(&net.v.row(k)?.note).into());
    }
    for (_, _, ls) in &net.relations.rows {
        for edge in ls {
            for k in array(&edge["evidence"])? {
                for p in ["left", "right"] {
                    out.entry((val(&edge[p]).into(), val(k).into()))
                        .or_insert(topic(&net.v.row(val(k))?.note).into());
                }
            }
        }
    }
    Ok(out)
}
fn source(r: &Row, kind: &str) -> Result<V> {
    let n = &r.note;
    let at = stamp(instant(val(&n["occurred"]))?.with_timezone(&zone()));
    Ok(merge(
        pick(n, &["title", "kind", "part", "origin"]),
        json!({"source":r.id(),"matter":n["event"],"category":kind,"topic":topic(n),"known":r.learned,"day":&at[..10],"time":&at[11..16],"occurred":at}),
    ))
}
fn listing(rows: Vec<V>, a: &V) -> Result<V> {
    let (offset, limit) = pagination(a, 40, 100)?;
    let total = rows.len();
    let selected = rows
        .into_iter()
        .skip(offset)
        .take(limit)
        .collect::<Vec<_>>();
    Ok(
        json!({"rows":selected,"offset":offset,"limit":limit,"total":total,"more":offset+limit<total}),
    )
}
fn sources(v: &View, a: &V) -> Result<V> {
    let q = term(a)?;
    check_matter(&a["matter"])?;
    let mut rows = vec![];
    for r in v.rows.iter().filter(|r| r.live()) {
        let n = &r.note;
        if !a["matter"].is_null() && a["matter"] != n["event"] {
            continue;
        }
        if !q.is_empty()
            && !["title", "event"]
                .iter()
                .any(|f| clean(val(&n[*f])).contains(&q))
        {
            continue;
        }
        if let Some(cat) = kind(v, r.id()).filter(|c| *c != "inference") {
            rows.push((instant(val(&n["occurred"]))?, r, cat))
        }
    }
    rows.sort_by_key(|(at, r, _)| std::cmp::Reverse((*at, r.id())));
    let (offset, limit) = pagination(a, 40, 100)?;
    let total = rows.len();
    let selected = rows
        .into_iter()
        .skip(offset)
        .take(limit)
        .map(|(_, r, c)| source(r, c))
        .collect::<Result<Vec<_>>>()?;
    Ok(
        json!({"rows":selected,"offset":offset,"limit":limit,"total":total,"more":offset+limit<total}),
    )
}
fn review(net: &Network, a: &V) -> Result<V> {
    net.who(&a["person"])?;
    let mut rows = vec![];
    for id in &net.experiences {
        let e = &net.versions[id].data;
        let k = val(&e["source"]);
        if e["person"] == a["person"] && kind(net.v, k).is_none_or(|c| c == "inference") {
            rows.push(merge(pick(e,&["source","matter","role","topic"]),json!({"edition":id,"reason":if net.v.row(k).is_ok_and(Row::challenged){"disputed"}else{"changed"}})))
        }
    }
    listing(rows, a)
}

#[derive(Default)]
struct Bindings<'a> {
    people: Vec<String>,
    manual: HashMap<String, (&'a str, &'a V)>,
    links: HashMap<String, Vec<&'a V>>,
}
fn bindings<'a>(net: &'a Network, ids: &Keys) -> Result<HashMap<String, Bindings<'a>>> {
    let mut map = ids
        .iter()
        .map(|k| (k.clone(), Bindings::default()))
        .collect::<HashMap<_, _>>();
    if ids.is_empty() {
        return Ok(map);
    }
    for id in &net.experiences {
        let item = &net.versions[id].data;
        let k = val(&item["source"]);
        let p = val(&item["person"]);
        if let Some(b) = map.get_mut(k)
            && net.v.row(k)?.note["origin"] != "inferred"
        {
            unique(&mut b.people, p);
            b.manual.entry(p.into()).or_insert((id, item));
        }
    }
    for (p, _, items) in &net.items.rows {
        for item in items {
            if let Some(b) = map.get_mut(val(&item["source"])) {
                unique(&mut b.people, p)
            }
        }
    }
    for (_, _, edges) in &net.relations.rows {
        for edge in edges {
            for k in array(&edge["evidence"])? {
                let Some(b) = map.get_mut(val(k)) else {
                    continue;
                };
                for end in ["left", "right"] {
                    let p = val(&edge[end]);
                    unique(&mut b.people, p);
                    b.links.entry(p.into()).or_default().push(edge);
                }
            }
        }
    }
    Ok(map)
}
fn credits(r: &V, links: &[&V], person: &str) -> V {
    let mut roles = vec![];
    if let Some(s) = r["role"].as_str() {
        unique(&mut roles, s)
    }
    if r["pinned"] == true {
        unique(
            &mut roles,
            match val(&r["category"]) {
                "profile" => "自述关联人",
                "promise" => "承诺关联人",
                "inference" => "推断涉及者",
                _ => "资料关联人",
            },
        )
    }
    for link in links {
        let side = if link["symmetric"] == true {
            "双方"
        } else if link["left"] == person {
            "发起方"
        } else {
            "指向方"
        };
        unique(&mut roles, &format!("{} · {side}", val(&link["label"])));
    }
    let count = roles.len();
    roles.truncate(PREVIEW);
    json!({"roles":roles,"role_count":count})
}
fn people(net: &Network, a: &V) -> Result<V> {
    let k = val(&a["source"]);
    let cat = kind(net.v, k).ok_or("missing_reference")?;
    let binding = bindings(net, &Keys::from([k.into()]))?;
    let b = &binding[k];
    let mut out = listing(b.people.iter().map(|s| json!(s)).collect(), a)?;
    let mut people = vec![];
    for p in array(&out["rows"])? {
        let id = val(p);
        let mut row = source(net.v.row(k)?, cat)?;
        let manual = b.manual.get(id);
        row["pinned"] = net.pins.contains(&(id.into(), k.into())).into();
        row["role"] = json!(manual.map(|(_, e)| &e["role"]));
        let links = b.links.get(id).map_or(&[][..], Vec::as_slice);
        people.push(merge(json!({"person":net.who(p)?,"topic":manual.map_or(&row["topic"],|(_,e)|&e["topic"]),"edition":manual.map(|(eid,_)|*eid),"role":row["role"]}),credits(&row,links,id)))
    }
    out.as_object_mut().unwrap().remove("rows");
    out["people"] = people.into();
    out["assignable"] = (cat != "inference").into();
    Ok(out)
}
fn next_expiry(net: &Network, ids: &Keys) -> Result<Option<String>> {
    let mut end = None;
    let mut collect = |r: &Row| {
        if let Some(t) = expiry(r) {
            end = Some(end.map_or(t, |x: Time| x.min(t)))
        }
    };
    for k in ids {
        let r = net.v.row(k)?;
        collect(r);
        if r.note["origin"] == "inferred" {
            for dep in references(&r.note) {
                collect(net.v.row(dep)?)
            }
        }
    }
    for (_, _, links) in &net.relations.rows {
        for e in links {
            let evidence = array(&e["evidence"])?;
            if evidence.iter().any(|s| ids.contains(val(s))) {
                collect(net.versions[val(&e["edition"])].row);
                for s in evidence {
                    collect(net.v.row(val(s))?)
                }
            }
        }
    }
    Ok(end.map(stamp))
}
fn ensure<'a>(
    rows: &'a mut BTreeMap<String, V>,
    v: &View,
    k: &str,
    cat: &str,
) -> Result<&'a mut V> {
    if let std::collections::btree_map::Entry::Vacant(slot) = rows.entry(k.into()) {
        slot.insert(merge(
            source(v.row(k)?, cat)?,
            json!({"edition":null,"role":null,"pinned":false}),
        ));
    }
    Ok(rows.get_mut(k).unwrap())
}
fn calendar(net: &Network, p: &str, include: bool) -> Result<(BTreeMap<String, V>, usize, usize)> {
    let mut rows = BTreeMap::new();
    let (mut pending, mut count) = (0, 0);
    for id in &net.experiences {
        let item = &net.versions[id].data;
        if item["person"] != p {
            continue;
        }
        let k = val(&item["source"]);
        let Some(cat) = kind(net.v, k).filter(|c| *c != "inference") else {
            pending += 1;
            continue;
        };
        let r = ensure(&mut rows, net.v, k, cat)?;
        if r["edition"].is_null() {
            r["edition"] = id.clone().into();
            r["topic"] = item["topic"].clone();
            r["role"] = item["role"].clone()
        }
    }
    for (who, _, items) in &net.items.rows {
        if who != p {
            continue;
        }
        for item in items {
            let cat = val(&item["category"]);
            if cat == "inference" {
                count += 1;
                if !include {
                    continue;
                }
            }
            ensure(&mut rows, net.v, val(&item["source"]), cat)?["pinned"] = true.into()
        }
    }
    for (who, _, links) in &net.adjacent.rows {
        if who != p {
            continue;
        }
        for e in links {
            for k in array(&e["evidence"])?.iter().map(val) {
                ensure(
                    &mut rows,
                    net.v,
                    k,
                    kind(net.v, k).ok_or("missing_reference")?,
                )?;
            }
        }
    }
    Ok((rows, pending, count))
}
/// 功能名：分页并标记组内截断。适用条件：已有北京时间字段和有效原件标识。
/// 子功能：日期和主题两种排序，定位时对齐整页。不适用条件：不将原始正文和原话带入列表。
fn page(rows: &BTreeMap<String, V>, a: &V) -> Result<V> {
    let group = a.get("group").map(val).unwrap_or("day");
    let order = a.get("order").map(val).unwrap_or("desc");
    check(matches!(group, "day" | "topic"), "group")?;
    check(matches!(order, "asc" | "desc"), "order")?;
    check(a["topic"].is_null() || text(&a["topic"], 96), "topic")?;
    check_matter(&a["matter"])?;
    check(a["locate"].is_null() || key(val(&a["locate"])), "selection")?;
    let (mut offset, limit) = pagination(a, 40, 100)?;
    for k in ["since", "through"] {
        if !a[k].is_null() {
            let s = val(&a[k]);
            check(
                s.len() == 10
                    && chrono::NaiveDate::parse_from_str(s, "%Y-%m-%d")
                        .is_ok_and(|d| d.to_string() == s && !s.starts_with("0000")),
                "date",
            )?;
        }
    }
    let since = val(&a["since"]);
    let through = a["through"].as_str().unwrap_or("9999-12-31");
    check(since <= through, "date")?;
    let mut matches = rows
        .values()
        .filter(|r| {
            (since..=through).contains(&val(&r["day"]))
                && ["topic", "matter"]
                    .iter()
                    .all(|k| a[*k].is_null() || a[*k] == r[*k])
        })
        .collect::<Vec<_>>();
    matches.sort_by(|x, y| {
        let compare = |k: &str| {
            let cmp = val(&x[k]).cmp(val(&y[k]));
            if order == "desc" { cmp.reverse() } else { cmp }
        };
        let date = if group == "day" {
            compare("day")
        } else {
            std::cmp::Ordering::Equal
        };
        date.then_with(|| val(&x["topic"]).cmp(val(&y["topic"])))
            .then_with(|| compare("occurred"))
            .then_with(|| val(&x["source"]).cmp(val(&y["source"])))
    });
    let total = matches.len();
    let mut counts = BTreeMap::<&str, usize>::new();
    let mut days = Keys::new();
    for r in &matches {
        days.insert(val(&r["day"]).into());
        *counts.entry(val(&r["topic"])).or_default() += 1
    }
    let located = a["locate"].as_str().map(|k| {
        if let Some(i) = matches.iter().position(|r| r["source"] == k) {
            offset = i - i % limit;
            true
        } else {
            false
        }
    });
    let stop = offset + limit;
    let split = |i: usize| {
        i > 0
            && i < total
            && ["day", "topic"]
                .iter()
                .all(|k| matches[i - 1][*k] == matches[i][*k])
    };
    let choices = |k: &str| {
        rows.values()
            .map(|r| val(&r[k]).to_owned())
            .collect::<Keys>()
    };
    let selected = matches.iter().skip(offset).take(limit).collect::<Vec<_>>();
    Ok(
        json!({"rows":selected,"total":total,"available":rows.len(),"days":days.len(),"first":days.first(),"last":days.last(),"topics":choices("topic"),"matters":choices("matter"),"topic_counts":counts,"offset":offset,"limit":limit,"located":located,"more":stop<total,"partial_start":split(offset),"partial_end":split(stop)}),
    )
}
fn life(net: &Network, a: &V) -> Result<V> {
    let person = net.who(&a["person"])?;
    let p = val(&a["person"]);
    let include = boolean(a, "include_inferences", false).map_err(|_| "fields")?;
    let (rows, pending, count) = calendar(net, p, include)?;
    let mut result = page(&rows, a)?;
    let ids = array(&result["rows"])?
        .iter()
        .map(|r| val(&r["source"]).into())
        .collect();
    let binding = bindings(net, &ids)?;
    for r in result["rows"].as_array_mut().unwrap() {
        let b = &binding[val(&r["source"])];
        let edges = b.links.get(p).map_or(&[][..], Vec::as_slice);
        let roles = credits(r, edges, p);
        *r = merge(r.take(), roles);
        r["link_count"] = edges.len().into();
        r["links"] = edges
            .iter()
            .take(PREVIEW)
            .map(|e| pick(e, &["id", "label", "left", "right", "symmetric"]))
            .collect::<Vec<_>>()
            .into();
        r["peer_count"] = b.people.len().saturating_sub(1).into();
        r["peers"] = b
            .people
            .iter()
            .filter(|k| k.as_str() != p)
            .take(PREVIEW)
            .map(|k| pick(&net.people[k], &["id", "name", "caption", "code"]))
            .collect::<Vec<_>>()
            .into();
    }
    Ok(merge(
        result,
        json!({"person":person,"inferences":count,"pending":pending,"as_of":stamp(net.v.at),"next_expiry":next_expiry(net,&rows.into_keys().collect())?}),
    ))
}
pub(crate) fn read(net: &Network, action: &str, a: &V) -> Result<V> {
    match action {
        "life_sources" => sources(net.v, a),
        "person_life" => life(net, a),
        "life_people" => people(net, a),
        "life_review" => review(net, a),
        _ => Err("action"),
    }
}
