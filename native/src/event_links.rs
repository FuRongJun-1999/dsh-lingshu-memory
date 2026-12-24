//! 事件关系登记与可见分支。父子与前置边共用有向无环约束，缺失端点不暴露标识。
use crate::{
    Result,
    catalog::{annotation, decode},
    check,
    clues::hit,
    codec::*,
    search::clean,
    view::{Row, View},
    workflow::{Outcome, Task},
};
use chrono::Duration;
use serde_json::{Value as V, json};
use std::collections::{HashMap, HashSet, VecDeque};
#[derive(PartialEq, Eq)]
pub(crate) struct Edge {
    pub source: String,
    pub target: String,
    pub relation: String,
}
impl Edge {
    fn parse(a: &V) -> Result<Self> {
        let (s, t, rel) = (val(&a["source"]), val(&a["target"]), val(&a["relation"]));
        check(key(s) && key(t) && s != t, "event_endpoint")?;
        check(
            matches!(rel, "contains" | "requires" | "related" | "exclude"),
            "event_relation",
        )?;
        Ok(Self {
            source: s.into(),
            target: t.into(),
            relation: rel.into(),
        })
    }
    fn directed(&self) -> bool {
        matches!(self.relation.as_str(), "contains" | "requires")
    }
}
fn validate(edges: Vec<&Edge>) -> Result<()> {
    check(edges.len() <= 128, "event_capacity")?;
    let mut pairs = HashSet::new();
    let mut assigned = HashSet::new();
    let mut children: HashMap<&str, Vec<&str>> = HashMap::new();
    let mut indegree: HashMap<&str, usize> = HashMap::new();
    for e in edges {
        let (s, t) = (e.source.as_str(), e.target.as_str());
        check(pairs.insert((s.min(t), s.max(t))), "event_duplicate")?;
        if e.relation == "contains" {
            check(assigned.insert(t), "event_parent")?
        }
        if e.directed() {
            children.entry(s).or_default().push(t);
            indegree.entry(s).or_default();
            *indegree.entry(t).or_default() += 1;
        }
    }
    let mut q = indegree
        .iter()
        .filter_map(|(k, v)| (*v == 0).then_some(*k))
        .collect::<VecDeque<_>>();
    while let Some(k) = q.pop_front() {
        for &child in children.get(k).into_iter().flatten() {
            let n = indegree.get_mut(child).unwrap();
            *n -= 1;
            if *n == 0 {
                q.push_back(child)
            }
        }
    }
    check(indegree.values().all(|n| *n == 0), "event_cycle")
}
pub(crate) struct Register<'a> {
    pub items: HashMap<&'a str, &'a Row>,
    pub links: Vec<(&'a Row, Edge)>,
}
impl<'a> Register<'a> {
    pub fn new(view: &'a View, event: &V) -> Result<Self> {
        check(view.parts.iter().any(|p| p == "diary"), "unavailable")?;
        check(text(event, 96), "event")?;
        let ready = view.event_ids(val(event));
        let mut items = HashMap::new();
        for k in ready {
            let r = view.row(&k)?;
            let n = &r.note;
            if !matches!(
                (val(&n["part"]), val(&n["kind"])),
                ("diary", "event" | "message")
                    | ("contacts", "promise" | "agreement")
                    | ("library", "goal" | "claim")
            ) || n["against"] != json!([])
                || n["complete"] != true
            {
                continue;
            }
            if n["kind"] == "message"
                && (!crate::appointment::message(r)
                    || hit("change.opt_out", &clean(val(&n["body"]))))
            {
                continue;
            }
            items.insert(r.id(), r);
        }
        let mut links = vec![];
        for r in &view.controls {
            let n = &r.note;
            if !r.active()
                || n["part"] != "diary"
                || n["kind"] != "event_link"
                || n["event"] != *event
            {
                continue;
            }
            let d = decode(&view.scope, r)?;
            check(
                exact(&d, &["source", "target", "relation"]),
                "event_relation",
            )?;
            links.push((r, Edge::parse(&d)?));
        }
        validate(links.iter().map(|(_, e)| e).collect())?;
        Ok(Self { items, links })
    }
    pub fn branch(&self, root: &str) -> Vec<V> {
        let mut seen = HashSet::from([root]);
        let mut shown = HashSet::new();
        let mut q = VecDeque::from([(root, 0)]);
        let mut out = vec![];
        while let Some((here, depth)) = q.pop_front() {
            for (r, e) in &self.links {
                if shown.contains(r.id()) {
                    continue;
                }
                let incoming = e.target == here;
                let there = if incoming {
                    if e.relation == "exclude" || here != root && e.relation != "related" {
                        continue;
                    }
                    e.source.as_str()
                } else if e.source == here {
                    &e.target
                } else {
                    continue;
                };
                let item = self.items.get(there);
                shown.insert(r.id());
                out.push(json!({"id":r.id(),"source":here,"target":item.map(|x|x.id()),"relation":e.relation,"depth":depth+1,"incoming":incoming,"title":item.map(|x|&x.note["title"]),"kind":item.map(|x|&x.note["kind"]),"state":if item.is_some(){"readable"}else{"missing"}}));
                if item.is_some() && !incoming && e.directed() && seen.insert(there) {
                    q.push_back((there, depth + 1))
                }
            }
        }
        out
    }
}
fn link(scope: &V, token: &str, event: &str, when: &str, d: &V, prior: &V) -> Result<V> {
    annotation(
        scope,
        token,
        "diary",
        "event_link",
        "事件关系",
        event,
        when,
        d,
        prior,
    )
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let remove = t.action == "remove_event_link";
    if remove {
        t.fields(&["event", "token", "id"], &[])?
    } else {
        t.fields(
            &["event", "token", "source", "target", "relation", "previous"],
            &[],
        )?
    }
    let token = t.token().map_err(|_| "fields")?;
    let a = t.args;
    let book = Register::new(t.view, &a["event"])?;
    if remove {
        check(
            book.links.iter().any(|(r, _)| a["id"] == r.id()),
            "event_version",
        )?;
        return Ok(Outcome::Write(vec![
            json!({"op":"withdraw","target":a["id"]}),
        ]));
    }
    let prior = &a["previous"];
    let e = Edge::parse(a)?;
    check(
        book.items.contains_key(e.source.as_str()) && book.items.contains_key(e.target.as_str()),
        "event_endpoint",
    )?;
    let when = if prior.is_null() {
        stamp(t.now)
    } else {
        let (r, old) = book
            .links
            .iter()
            .find(|(r, _)| r.id() == val(prior))
            .ok_or("event_version")?;
        check(
            old.source == e.source && old.target == e.target,
            "event_version",
        )?;
        check(old != &e, "event_duplicate")?;
        val(&r.note["occurred"]).to_owned()
    };
    validate(
        book.links
            .iter()
            .filter_map(|(r, x)| (r.id() != val(prior)).then_some(x))
            .chain([&e])
            .collect(),
    )?;
    let d = pick(a, &["source", "target", "relation"]);
    Ok(Outcome::Write(vec![link(
        &t.view.scope,
        token,
        val(&a["event"]),
        &when,
        &d,
        prior,
    )?]))
}
/// 功能名：构造演练库的事件示例。适用条件：空闲的对应阶段。
/// 子功能：分三次演示约定、改期和取消。不适用条件：不向个人数据目录写入演练材料。
pub(crate) fn example(v: &View, tok: &str, phase: &str) -> Result<Vec<V>> {
    let event = "周末看展";
    let mut batch = vec![];
    let add = |id: &str, title: &str, body: &str, when: Time, goal: bool| json!({"op":"add","note":{"id":id,"part":if goal{"library"}else{"diary"},"kind":if goal{"goal"}else{"message"},"title":title,"body":body,"event":event,"occurred":stamp(when),"source":id}});
    if phase == "start" {
        let start = v.at - Duration::minutes(12);
        for (i, (id, title, body)) in [
            ("outing-meet", "明早在南门碰头", "明天上午九点在南门碰头"),
            (
                "outing-ride",
                "约好一起去植物展",
                "我跟林禾约好拼车去植物展，上午九点在南门碰头",
            ),
            (
                "outing-price",
                "聊到门票和团子",
                "门票三十元一张林禾说她请，团子就不带了",
            ),
            ("outing-fare", "怎么分车费", "植物展的车费对半分"),
            ("outing-ticket", "门票进展", "植物展门票已经买好了"),
            ("outing-other", "另一个展览", "摄影展门票六十元一张"),
            ("outing-print", "带上入场凭证", "出门前把入场凭证装进包里"),
            ("outing-code", "核对预约编号", "向主办方核对预约编号"),
        ]
        .into_iter()
        .enumerate()
        {
            batch.push(add(
                id,
                title,
                body,
                start + Duration::seconds(45 * i as i64),
                i >= 6,
            ))
        }
        for (source, target, relation) in [
            ("outing-meet", "outing-print", "contains"),
            ("outing-print", "outing-code", "requires"),
        ] {
            batch.push(link(
                &v.scope,
                &digest(&json!([tok, target])),
                event,
                &stamp(v.at),
                &json!({"source":source,"target":target,"relation":relation}),
                &V::Null,
            )?)
        }
    } else if phase == "change" {
        batch.push(add(
            "outing-change",
            "改期",
            "植物展改到后天上午十点集合",
            v.at - Duration::minutes(2),
            false,
        ))
    } else {
        batch.push(add(
            "outing-cancel",
            "取消",
            "植物展活动取消了",
            v.at - Duration::minutes(1),
            false,
        ))
    }
    Ok(batch)
}
