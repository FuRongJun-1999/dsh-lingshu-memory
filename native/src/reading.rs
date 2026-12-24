//! 带正文预算的证据阅读、交接复核与上下文装配。
pub use crate::reading_bundle::{Budget, Node, Plan, Slot};
use crate::{
    Result, check,
    codec::*,
    search::{Query, blank},
    view::{Keys, View, prove},
};
use serde_json::{Value as V, json};
use std::{
    cmp::Reverse,
    collections::{BTreeMap, BTreeSet, BinaryHeap},
};
pub fn number(v: &V, max: usize) -> Result<usize> {
    v.as_u64()
        .filter(|x| *x <= max as u64)
        .map(|x| x as usize)
        .ok_or("budget")
}
fn keys(v: &V, max: usize) -> Result<Vec<String>> {
    strings(v, max, |k| id_str(k).is_ok()).map_err(|_| "selection")
}
fn result(status: &str, head: Option<&str>, examined: usize) -> V {
    json!({"status":status,"head":head,"examined":examined,"body_bytes":0,"steps":[]})
}
pub fn preflight(req: &V) -> Result<Option<V>> {
    check(!keys(&req["targets"], 16)?.is_empty(), "selection")?;
    if let Some(x) = req.get("event") {
        check(text(x, 96), "event")?
    }
    let items = number(&req["items"], 64)?;
    let bytes = number(&req["capacity"], 262144)?;
    let states = number(req.get("states").unwrap_or(&json!(2048)), 8192)?;
    Ok(if items == 0 || bytes == 0 {
        Some(result("budget", None, 0))
    } else if states == 0 {
        Some(result("limit", None, 0))
    } else {
        None
    })
}
struct Routes {
    allowed: BTreeMap<String, Vec<Keys>>,
    sizes: BTreeMap<String, usize>,
}
impl Routes {
    fn cost(&self, keys: &Keys) -> usize {
        keys.iter().map(|k| self.sizes[k]).sum()
    }
    fn extra(&self, sel: &Keys, k: &str) -> BTreeSet<Keys> {
        self.allowed[k]
            .iter()
            .map(|a| a.difference(sel).cloned().collect())
            .collect()
    }
    /// 功能名：估计后续读取费用。适用条件：候选依据来自同一快照。
    /// 子功能：仅累计互不重叠的缺口，避免共享前提重复计费。不适用条件：下界本身不是可交付方案。
    fn estimate(&self, sel: &Keys) -> (usize, usize) {
        let mut used = Keys::new();
        let mut bytes = 0;
        let mut count = 0;
        for k in sel {
            let routes = &self.allowed[k];
            if routes.is_empty() || routes.iter().any(|p| p.is_subset(sel)) {
                continue;
            }
            let missing = self.extra(sel, k);
            let possible: Keys = missing.iter().flatten().cloned().collect();
            if possible.is_disjoint(&used) {
                bytes += missing.iter().map(|p| self.cost(p)).min().unwrap();
                count += missing.iter().map(Keys::len).min().unwrap();
                used.extend(possible)
            }
        }
        (bytes, count)
    }
    fn extensions(&self, sel: &Keys, proved: &Keys) -> BTreeSet<Keys> {
        let mut exits = BTreeSet::new();
        let mut best: Option<BTreeSet<Keys>> = None;
        for k in sel.difference(proved) {
            let mut options = self.extra(sel, k);
            if options.remove(&Keys::new()) {
                exits.extend(options)
            } else if best.as_ref().is_none_or(|b| options.len() < b.len()) {
                best = Some(options)
            }
        }
        best.unwrap_or(exits)
    }
}
/// 功能名：按费用寻找可交付的证据路径。适用条件：记录已完成权限和争议过滤。
/// 子功能：搜索共享依据、处理循环出口，区分额度不足和搜索上限。不适用条件：只在选中编号完全相同时返回原文。
pub fn plan(v: &View, req: &V) -> Result<V> {
    routes(v, req, |_| Ok(true))
}
/// 功能名：按证据成本依序尝试路线。适用条件：上层还需检查编排后开销。
/// 子功能：一条完整路线装不下时继续试其他组合。不适用条件：不把失败路线的半截原文交付给调用者。
pub(crate) fn routes(v: &View, req: &V, mut accept: impl FnMut(&V) -> Result<bool>) -> Result<V> {
    if let Some(early) = preflight(req)? {
        check(req.get("picked").is_none(), "selection")?;
        return Ok(early);
    }
    let ids: Keys = keys(&req["targets"], 16)?.into_iter().collect();
    let items = number(&req["items"], 64)?;
    let bytes = number(&req["capacity"], 262144)?;
    let states = number(req.get("states").unwrap_or(&json!(2048)), 8192)?;
    let eligible = prove(
        v.rows
            .iter()
            .filter(|r| r.readable() && req.get("event").is_none_or(|e| *e == r.note["event"])),
        None,
    );
    let end = |s: &str, n: usize| {
        check(req.get("picked").is_none(), "selection")?;
        Ok(result(s, Some(&v.head), n))
    };
    if !ids.is_subset(&eligible) {
        return end("blocked", 0);
    }
    let mut routes = Routes {
        allowed: BTreeMap::new(),
        sizes: BTreeMap::new(),
    };
    for k in &eligible {
        let n = &v.row(k)?.note;
        routes.sizes.insert(k.clone(), string(&n["body"])?.len());
        let mut groups = vec![];
        for a in array(&n["paths"])? {
            let g: Keys = keys(a, 32)?.into_iter().collect();
            if g.is_subset(&eligible) {
                groups.push(g)
            }
        }
        routes.allowed.insert(k.clone(), groups);
    }
    let first = routes.cost(&ids);
    if ids.len() > items || first > bytes {
        return end("budget", 0);
    }
    let entry = |set: Keys, total: usize| {
        let (b, c) = routes.estimate(&set);
        Reverse((total + b, set.len() + c, Reverse(set.len()), set, total))
    };
    let mut seen = BTreeSet::from([ids.clone()]);
    let mut todo = BinaryHeap::from([entry(ids, first)]);
    let mut examined = 0;
    while let Some(Reverse((least, fewest, _, current, cost))) = todo.pop() {
        if examined >= states {
            return end("limit", examined);
        }
        examined += 1;
        if least > bytes || fewest > items {
            continue;
        }
        let mut witnesses = vec![];
        let proven = prove(
            current.iter().map(|k| v.row(k).unwrap()),
            Some(&mut witnesses),
        );
        if proven.len() == current.len() {
            let mut ordered = current
                .iter()
                .filter(|k| !witnesses.iter().any(|(id, _)| id == *k))
                .map(|k| (k.clone(), json!([])))
                .collect::<Vec<_>>();
            ordered.extend(witnesses);
            let steps = ordered
                .iter()
                .map(|(k, via)| json!({"id":k,"via":via,"body_bytes":routes.sizes[k]}))
                .collect::<Vec<_>>();
            let mut r = json!({"head":v.head,"status":"ready","steps":steps,"body_bytes":cost,"examined":examined});
            if let Some(picked) = req.get("picked") {
                check(
                    keys(picked, 64)?.iter().eq(ordered.iter().map(|(k, _)| k)),
                    "selection",
                )?;
                r["originals"] = json!(
                    ordered
                        .iter()
                        .map(|(k, _)| json!({"id":k,"body":v.row(k).unwrap().note["body"]}))
                        .collect::<Vec<_>>()
                );
            }
            if accept(&r)? {
                return Ok(r);
            }
            continue;
        }
        if current.len() == items {
            continue;
        }
        for extra in routes.extensions(&current, &proven) {
            if extra.len() + current.len() > items {
                continue;
            }
            let next: Keys = current.union(&extra).cloned().collect();
            let amount = cost + routes.cost(&extra);
            if seen.contains(&next) || amount > bytes {
                continue;
            }
            if seen.len() >= 8192 {
                return end("limit", examined);
            }
            seen.insert(next.clone());
            todo.push(entry(next, amount));
        }
    }
    end("budget", examined)
}
fn packet(status: &str, head: Option<&str>) -> V {
    json!({"status":status,"head":head,"present":[],"added":[],"excluded":[],"oversized":[],"bytes_used":0,"tokens_used":null,"append":"","used":null,"request_digest":null})
}
/// 功能名：组装本人上下文。适用条件：指定事项、必需项和可选项均明确。
/// 子功能：逐字核对在场行，必需项整组保留，可选项逐项计费。不适用条件：不按标题、摘要或旧回执推断原件已经在场。
pub fn context(
    v: &View,
    event: &str,
    required: &V,
    optional: &V,
    capacity: usize,
    present: &str,
) -> Result<V> {
    check(text(&json!(event), 96), "scope")?;
    let req = keys(required, 32)?;
    let opt = keys(optional, 32)?;
    check(
        !req.is_empty() && opt.iter().all(|k| !req.contains(k)),
        "selection",
    )?;
    check(capacity <= 262144, "budget")?;
    check(present.len() <= 262144, "present")?;
    if capacity == 0 {
        return Ok(packet("budget", None));
    }
    let mut w = vec![];
    let eligible = prove(
        v.rows
            .iter()
            .filter(|r| r.readable() && r.note["event"] == event),
        Some(&mut w),
    );
    let lookup: BTreeMap<_, _> = w.into_iter().collect();
    let mut lines = BTreeMap::new();
    let mut excluded = vec![];
    for k in req.iter().chain(&opt) {
        if !eligible.contains(k) {
            excluded.push(k);
            continue;
        }
        let line = line(v, k, &lookup)?;
        lines.insert(k.clone(), canonical(&line) + "\n");
    }
    let mut prior = vec![];
    for chunk in present.split_inclusive('\n') {
        let Some((k, _)) = lines.iter().find(|(_, val)| *val == chunk) else {
            return Ok(packet("rebuild", None));
        };
        if prior.contains(&k) {
            return Ok(packet("rebuild", None));
        }
        prior.push(k)
    }
    if excluded.iter().any(|k| req.contains(k)) {
        let mut obj = packet("blocked", Some(&v.head));
        obj["excluded"] = json!(excluded);
        return Ok(obj);
    }
    let mut added = vec![];
    let mut skipped = vec![];
    let mut payload = String::new();
    for k in &req {
        if !prior.contains(&k) {
            payload.push_str(&lines[k]);
            added.push(k)
        }
    }
    if payload.len() + present.len() > capacity {
        return Ok(packet("budget", Some(&v.head)));
    }
    for k in &opt {
        if prior.contains(&k) {
            continue;
        }
        if let Some(line) = lines.get(k) {
            if payload.len() + present.len() + line.len() > capacity {
                skipped.push(k)
            } else {
                payload.push_str(line);
                added.push(k)
            }
        }
    }
    let status = if excluded.is_empty() && skipped.is_empty() {
        "ready"
    } else {
        "partial"
    };
    let hash = digest(
        &json!({"scope":v.scope,"event":event,"required":req,"optional":opt,"max_bytes":capacity,"max_tokens":null}),
    );
    Ok(
        json!({"status":status,"head":v.head,"present":prior,"added":added,"excluded":excluded,"oversized":skipped,"bytes_used":payload.len()+present.len(),"tokens_used":null,"append":payload,"used":null,"request_digest":hash}),
    )
}

/// 功能名：复核方法、执行记录和责任人。适用条件：持有人选定同一事项与读取预算。
/// 子功能：区分可选签收与必须签收，返回各部件费用及交接状态。不适用条件：不签发、不发送、不代替用户交班。
pub fn handover(v: &View, parts: &[String], a: &V) -> Result<V> {
    let packet = a["op"] == "packet";
    let cli = a["op"] == "handover";
    let cap = if packet {
        number(&a["capacity"], 262144)?
    } else {
        0
    };
    if packet && cap == 0 {
        return Ok(json!({"status":"budget","source_state":"not_read","unfilled":[]}));
    }
    let reads = number(&a["reads"], 3)?;
    let mut left = number(&a["bytes"], 262144)?;
    let signed = a["signed"].as_bool().ok_or("signed")?;
    let phrase = string(&a["phrase"])?;
    check(phrase.is_empty() || text(&a["phrase"], 256), "query")?;
    let plan = Plan::handover(signed);
    let bundle = plan.read(
        parts,
        Budget {
            reads,
            work: reads,
            reserve_work: 0,
            depth: 2,
        },
        |slot| {
            if !parts.contains(&slot.part) {
                return Ok(blank("unavailable"));
            }
            let result = crate::search::search_slot(
                v,
                slot,
                None,
                Query {
                    phrase,
                    mode: "related",
                    history: false,
                    inspect: false,
                    limit: 1,
                    bytes: left,
                    within: None,
                },
            )?;
            left -= number(&result["bytes_used"], left)?;
            Ok(result)
        },
    )?;
    let nodes = array(&bundle["parts"])?;
    let state = string(&nodes[0]["state"])?;
    let (mut selected, mut unfilled, mut receipts, mut routes) = (vec![], vec![], vec![], vec![]);
    for child in &nodes[2..] {
        match array(&child["items"])?.first() {
            Some(h) => selected.push(h["document"]["id"].clone()),
            None => unfilled.push(child["node"].clone()),
        }
    }
    for item in array(&bundle["receipts"])? {
        let r = &item["result"];
        receipts.push(json!({"part":item["part"],"status":r["status"],"cost":r["bytes_used"],"omitted":r["omitted"]}));
        routes.push(json!({"part":item["part"],"status":r["status"],"bytes":r["bytes_used"]}));
    }
    if packet {
        let mut out = if state == "blocked" || selected.is_empty() {
            json!({"status":"blocked"})
        } else {
            check(a["picked"] == json!(selected), "selection")?;
            context(v, phrase, &a["picked"], &json!([]), cap, "")?
        };
        out["source_state"] = json!(state);
        out["unfilled"] = json!(unfilled);
        return Ok(out);
    }
    if cli {
        return Ok(json!({"parts":nodes,"routes":routes}));
    }
    let public=nodes.iter().map(|n|json!({"id":n["node"],"state":n["state"],"reads":n["reads"],"hits":n["items"].as_array().unwrap().iter().map(|h|&h["document"]["id"]).collect::<Vec<_>>()})).collect::<Vec<_>>();
    Ok(json!({"nodes":public,"receipts":receipts}))
}
pub(crate) fn line(v: &View, k: &str, w: &BTreeMap<String, V>) -> Result<V> {
    let row = v.row(k)?;
    let mut line = json!({"scope":v.scope,"id":k,"revision":row.card["revision"],"learned":row.learned,"basis":w.get(k).cloned().unwrap_or(json!([]))});
    for name in [
        "event", "origin", "part", "kind", "source", "occurred", "due", "until", "title", "body",
    ] {
        line[name] = row.note[name].clone()
    }
    Ok(line)
}
