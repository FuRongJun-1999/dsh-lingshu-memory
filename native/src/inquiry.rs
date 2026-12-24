//! 查证轨迹。按实际可读的事项与关系扩展，缺口只公开可见的编号。
use crate::{
    Result, check,
    codec::*,
    ledger::references,
    reading::number,
    search::clean,
    view::{Keys, Row, View, prove},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap, VecDeque};
fn condition(c: &V) -> Result<V> {
    check(
        c.get("term").is_some() && fields(c, &["term", "part", "kind", "origin"]),
        "fields",
    )?;
    check(
        text(&c["term"], 96)
            && ["part", "kind", "origin"]
                .iter()
                .all(|k| c[*k].is_null() || key(val(&c[*k]))),
        "condition",
    )?;
    Ok(pick(c, &["term", "part", "kind", "origin"]))
}
fn matches(c: &V, r: &Row) -> bool {
    let n = &r.note;
    if ["part", "kind", "origin"]
        .iter()
        .any(|k| !c[*k].is_null() && c[*k] != n[*k])
    {
        return false;
    }
    let q = clean(val(&c["term"]));
    [&n["title"], &n["body"]]
        .into_iter()
        .chain(n["tags"].as_array().into_iter().flatten())
        .any(|s| clean(val(s)).contains(&q))
}
pub(crate) fn links(
    v: &View,
    permitted: &Keys,
    readable: &Keys,
) -> Result<BTreeMap<String, String>> {
    let mut edges = BTreeMap::new();
    for k in readable {
        let n = &v.row(k)?.note;
        for event in array(&n["tags"])?.iter().map(val) {
            if permitted.contains(event) {
                edges.entry(event.into()).or_insert_with(|| k.clone());
            }
        }
        for dep in references(n).collect::<std::collections::BTreeSet<_>>() {
            if let Ok(r) = v.row(dep)
                && r.active()
                && permitted.contains(val(&r.note["event"]))
            {
                edges
                    .entry(val(&r.note["event"]).into())
                    .or_insert_with(|| k.clone());
            }
        }
    }
    Ok(edges)
}
struct Counter {
    all: bool,
    left: usize,
    seen: Keys,
    truncated: bool,
}
impl Counter {
    fn leads(&mut self, ids: Vec<String>) -> Vec<String> {
        let mut out = vec![];
        for id in ids {
            if !self.all || !self.seen.contains(&id) {
                if self.left == 0 {
                    self.truncated = true;
                    continue;
                }
                self.left -= 1;
                self.seen.insert(id.clone());
            }
            out.push(id)
        }
        out
    }
}
/// 功能名：从原件与条件出发逐层追查。适用条件：给出事项、线索和可进入的相关事项。
/// 子功能：按路径保留已核实的依据、变更候选和可见反证，限制步数与结果数量。不适用条件：不得借他处同名标题自动补证。
pub(crate) fn trace(v: &View, a: &V, all: bool) -> Result<V> {
    check(
        ["targets", "related", "conditions"]
            .iter()
            .all(|k| a.get(*k).is_none_or(V::is_array)),
        "sequence",
    )?;
    let args = merge(
        json!({"targets":[],"conditions":[],"related":[],"max_steps":32,"max_depth":2,"max_hits":16}),
        a.clone(),
    );
    let a = &args;
    let conds = array(&a["conditions"])?;
    check(
        conds.len() <= 16 && conds.iter().all(V::is_object),
        "condition",
    )?;
    let mut pending = conds.iter().map(condition).collect::<Result<Vec<_>>>()?;
    let event = val(&a["event"]);
    let targets = strings(&a["targets"], 16, |x| key(val(x))).map_err(|_| "selection")?;
    check(text(&a["event"], 96), "selection")?;
    check(
        (!targets.is_empty() || !pending.is_empty())
            && pending
                .iter()
                .enumerate()
                .all(|(i, c)| !pending[..i].contains(c)),
        "condition",
    )?;
    let permitted = strings(&a["related"], 16, |x| text(x, 96) && x != event)
        .map_err(|_| "events")?
        .into_iter()
        .collect::<Keys>();
    let max_steps = number(&a["max_steps"], 512)?;
    let depth = number(&a["max_depth"], 6)?;
    let mut cap = Counter {
        all,
        left: number(&a["max_hits"], 64)?,
        seen: Keys::new(),
        truncated: false,
    };
    let mut steps = 0;
    let mut addresses = vec![];
    let mut gaps = vec![];
    let mut searches = vec![];
    let mut proof = vec![];
    let local = prove(
        v.rows
            .iter()
            .filter(|r| r.readable() && r.note["event"] == event),
        Some(&mut proof),
    );
    let witnesses = proof.into_iter().collect::<HashMap<_, _>>();
    let headings = v
        .rows
        .iter()
        .filter(|r| r.note["event"] == event && r.card["archived"] == false)
        .map(|r| (r.id(), r))
        .collect::<HashMap<_, _>>();
    let mut replacements = HashMap::<&str, &str>::new();
    for r in v
        .rows
        .iter()
        .rev()
        .filter(|r| headings.contains_key(r.id()))
    {
        let prior = val(&r.card["prior"]);
        let k = r.id();
        if headings.contains_key(prior) && (local.contains(k) || replacements.contains_key(k)) {
            replacements.insert(prior, replacements.get(k).copied().unwrap_or(k));
        }
    }
    let mut todo = targets
        .into_iter()
        .map(|k| (None::<String>, None::<usize>, k))
        .collect::<VecDeque<_>>();
    let mut expanded = Keys::new();
    while !todo.is_empty() && steps < max_steps {
        let (parent, route, k) = todo.pop_front().unwrap();
        steps += 1;
        let gap = |reason: &str, reference: Option<&str>, leads: Vec<String>| json!({"parent":parent,"route":route,"reason":reason,"reference":reference,"leads":leads});
        let Some(&r) = headings.get(k.as_str()) else {
            gaps.push(gap("unavailable", None, vec![]));
            continue;
        };
        if !r.live() {
            let leads = cap.leads(
                replacements
                    .get(k.as_str())
                    .map(|s| s.to_string())
                    .into_iter()
                    .collect(),
            );
            gaps.push(gap(val(&r.card["state"]), Some(&k), leads));
            continue;
        }
        if !expanded.insert(k.clone()) {
            continue;
        }
        if local.contains(&k) {
            let via = witnesses.get(&k).cloned().unwrap_or_else(|| json!([]));
            addresses.push(json!({"id":k,"via":via}));
            todo.extend(
                array(&via)?
                    .iter()
                    .map(|x| (Some(k.clone()), None, val(x).into())),
            );
            continue;
        }
        if r.challenged() {
            let leads = array(&r.card["objections"])?
                .iter()
                .filter_map(|ref_id| {
                    let r = *headings.get(val(ref_id))?;
                    (r.live()
                        && (r.root()
                            || r.note["paths"].as_array()?.iter().any(|p| {
                                p.as_array()
                                    .is_some_and(|refs| refs.iter().all(|x| local.contains(val(x))))
                            })))
                    .then(|| r.id().into())
                })
                .collect();
            gaps.push(gap("challenged", Some(&k), cap.leads(leads)))
        } else if v.disputes.contains_key(&k)
            || !r.confirmed()
            || r.card["archive_only"] == true
            || r.note["complete"] == false
            || array(&r.note["paths"])?.is_empty()
        {
            gaps.push(gap("unverified", Some(&k), vec![]))
        } else {
            gaps.push(gap("no_route", Some(&k), vec![]));
            for (i, path) in array(&r.note["paths"])?.iter().enumerate() {
                todo.extend(
                    array(path)?
                        .iter()
                        .map(|x| (Some(k.clone()), Some(i + 1), val(x).into())),
                )
            }
        }
    }
    cap.truncated |= !todo.is_empty();
    if pending.is_empty() {
        for g in &gaps {
            if g["reason"] == "superseded"
                && array(&g["leads"])?.is_empty()
                && let Some(old) = headings.get(val(&g["reference"]))
            {
                let n = &old.note;
                let c = json!({"term":n["title"],"part":n["part"],"kind":n["kind"],"origin":null});
                if pending.len() < 16 && !pending.contains(&c) {
                    pending.push(c)
                }
            }
        }
    }
    let searched = !pending.is_empty();
    let mut seen = Keys::from([event.into()]);
    let mut queue = VecDeque::from([(event.to_owned(), Vec::<String>::new())]);
    while !pending.is_empty() && !queue.is_empty() && steps < max_steps {
        let (here, via) = queue.pop_front().unwrap();
        let mut eligible = if via.is_empty() {
            local.clone()
        } else {
            v.event_ids(&here)
        };
        for c in pending.clone() {
            if steps == max_steps {
                cap.truncated = true;
                break;
            }
            steps += 1;
            let mut hits = vec![];
            for k in &eligible {
                let r = v.row(k)?;
                if matches(&c, r) {
                    hits.push((r.root(), instant(val(&r.note["occurred"]))?, k.clone()))
                }
            }
            hits.sort_by_key(|(root, at, _)| std::cmp::Reverse((*root, *at)));
            let count = hits.len();
            let found = cap.leads(hits.into_iter().map(|(_, _, k)| k).collect());
            searches.push(json!({"condition":c,"event":here,"via":via,"leads":found,"omitted":count-found.len()}));
            if !all && !found.is_empty() {
                pending.retain(|x| x != &c)
            }
        }
        if !pending.is_empty() && !permitted.is_subset(&seen) {
            if via.is_empty() {
                eligible.extend(
                    expanded
                        .iter()
                        .filter(|k| v.row(k).is_ok_and(Row::readable))
                        .cloned(),
                )
            }
            let allowed = permitted.difference(&seen).cloned().collect();
            for (other, bridge) in links(v, &allowed, &eligible)? {
                if via.len() >= depth {
                    cap.truncated = true;
                    break;
                }
                seen.insert(other.clone());
                let mut path = via.clone();
                path.push(bridge);
                queue.push_back((other, path));
            }
        }
    }
    cap.truncated |= !pending.is_empty() && !queue.is_empty();
    let status = if cap.truncated {
        "limit"
    } else if !gaps.is_empty() || !pending.is_empty() {
        "gaps"
    } else if searched {
        "leads"
    } else {
        "located"
    };
    Ok(
        json!({"status":status,"addresses":addresses,"gaps":gaps,"searches":searches,"steps":steps,"truncated":cap.truncated}),
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    t.fields(
        &["event"],
        &[
            "targets",
            "conditions",
            "related",
            "max_steps",
            "max_depth",
            "max_hits",
        ],
    )?;
    Ok(Outcome::Read(trace(t.view, t.args, false)?))
}
