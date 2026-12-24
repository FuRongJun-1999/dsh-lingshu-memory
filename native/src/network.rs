//! 联系人索引。先验证稳定身份和证据版本，再区分当前关系、历史关系与待复核条目。
use crate::{
    Result, check,
    codec::*,
    contact::{self, Record},
    ledger::references,
    search::clean,
    view::{Keys, Row, View},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap, HashSet};

pub(crate) fn source_ok(v: &View, id: &str, matter: &str) -> bool {
    v.row(id).is_ok_and(|r| {
        let n = &r.note;
        r.readable()
            && r.root()
            && n["event"] == matter
            && matches!(
                (val(&n["part"]), val(&n["kind"])),
                (
                    "contacts",
                    "profile" | "agreement" | "preference" | "promise"
                ) | ("diary", "message" | "event" | "feedback")
                    | ("library", "claim")
            )
    })
}
pub(crate) fn category(v: &View, id: &str, matter: &str) -> Option<&'static str> {
    let r = v.row(id).ok()?;
    let n = &r.note;
    if source_ok(v, id, matter) {
        return Some(match val(&n["kind"]) {
            "profile" if n["origin"] == "stated" => "profile",
            "promise" => "promise",
            _ => "interaction",
        });
    }
    (r.active()
        && n["event"] == matter
        && n["complete"] == true
        && !r.challenged()
        && n["origin"] == "inferred"
        && n["paths"].as_array().is_some_and(|a| !a.is_empty())
        && references(n).all(|k| source_ok(v, k, matter)))
    .then_some("inference")
}
pub(crate) fn identity(d: &V) -> String {
    let mut pair = [val(&d["left"]), val(&d["right"])];
    if d["symmetric"] == true {
        pair.sort()
    }
    let mut refs = d["evidence"]
        .as_array()
        .into_iter()
        .flatten()
        .map(val)
        .collect::<Vec<_>>();
    refs.sort();
    canonical(&json!([
        pair,
        d["symmetric"],
        d["matter"],
        clean(val(&d["label"])),
        refs
    ]))
}
fn card(e: &Record) -> V {
    let r = e.row;
    merge(
        json!({"id":e.key,"edition":r.id(),"since":r.note["occurred"],"known":r.learned,"until":r.note["until"]}),
        e.data.clone(),
    )
}
#[derive(Default)]
pub(crate) struct Groups {
    pub rows: Vec<(String, String, Vec<V>)>,
    indices: HashMap<(String, String), usize>,
}
impl Groups {
    fn add(&mut self, person: &str, matter: &str, row: V) {
        let index = self
            .indices
            .entry((person.into(), matter.into()))
            .or_insert_with(|| {
                let i = self.rows.len();
                self.rows.push((person.into(), matter.into(), vec![]));
                i
            });
        self.rows[*index].2.push(row)
    }
    pub fn get(&self, person: &str, matter: &str) -> &[V] {
        self.indices
            .get(&(person.into(), matter.into()))
            .map_or(&[], |i| &self.rows[*i].2)
    }
}
pub(crate) struct Network<'a> {
    pub v: &'a View,
    pub people: BTreeMap<String, V>,
    pub order: Vec<String>,
    pub versions: HashMap<String, Record<'a>>,
    pub removable: HashMap<String, Vec<String>>,
    pub experiences: Vec<String>,
    pub pins: HashSet<(String, String)>,
    pub taken: HashMap<String, String>,
    pub items: Groups,
    pub adjacent: Groups,
    pub relations: Groups,
    pub review: Groups,
    pub ended: Groups,
    matters: Vec<String>,
    reviews: Vec<String>,
}
pub(crate) fn unique(ls: &mut Vec<String>, s: &str) {
    if !ls.iter().any(|k| k == s) {
        ls.push(s.into())
    }
}
pub(crate) fn pagination(a: &V, default: usize, max: usize) -> Result<(usize, usize)> {
    let n = |k: &str, def: usize, high: usize| {
        a.get(k)
            .map(|x| crate::reading::number(x, high))
            .unwrap_or(Ok(def))
    };
    let p = n("offset", 0, 1_000_000)?;
    let size = n("limit", default, max)?;
    check(size > 0, "budget")?;
    Ok((p, size))
}
pub(crate) fn check_matter(matter: &V) -> Result<()> {
    check(matter.is_null() || text(matter, 96), "matter")
}
pub(crate) fn term(a: &V) -> Result<String> {
    check(
        a.get("query").is_none_or(|s| s == "" || text(s, 96)),
        "query",
    )?;
    Ok(clean(val(&a["query"])))
}
impl<'a> Network<'a> {
    pub fn build(v: &'a View) -> Result<Self> {
        Self::filtered(v, |_| true)
    }
    pub(crate) fn filtered(v: &'a View, accept: impl Fn(&Record<'a>) -> bool) -> Result<Self> {
        check(v.parts.iter().any(|s| s == "contacts"), "unavailable")?;
        let mut net = Self {
            v,
            people: BTreeMap::new(),
            order: vec![],
            versions: HashMap::new(),
            removable: HashMap::new(),
            experiences: vec![],
            pins: HashSet::new(),
            taken: HashMap::new(),
            items: Groups::default(),
            adjacent: Groups::default(),
            relations: Groups::default(),
            review: Groups::default(),
            ended: Groups::default(),
            matters: vec![],
            reviews: vec![],
        };
        let mut records = contact::records(v, true);
        records.retain(accept);
        let mut codes = HashMap::<&str, usize>::new();
        for e in &records {
            net.removable.insert(e.row.id().into(), e.history.clone());
            if e.row.note["kind"] == "person" {
                net.order.push(e.key.clone());
                net.people.insert(e.key.clone(), card(e));
                *codes.entry(&e.key[e.key.len() - 6..]).or_default() += 1;
            }
        }
        for (id, person) in &mut net.people {
            let short = &id[id.len() - 6..];
            person["code"] = if codes[short] == 1 {
                short
            } else {
                id.as_str()
            }
            .into();
        }
        for e in records {
            let r = e.row;
            let kind = val(&r.note["kind"]);
            if kind == "person" {
                net.versions.insert(r.id().into(), e);
                continue;
            }
            let d = &e.data;
            let link = kind == "relation";
            let parties = if link {
                vec![val(&d["left"]), val(&d["right"])]
            } else {
                vec![val(&d["person"])]
            };
            if parties.iter().any(|&p| !net.people.contains_key(p)) {
                continue;
            }
            let matter = val(&d["matter"]);
            let refs = if link {
                array(&d["evidence"])?.iter().map(val).collect::<Vec<_>>()
            } else {
                vec![val(&d["source"])]
            };
            if refs.iter().any(|k| {
                v.row(k).is_err()
                    || v.row(k).is_ok_and(|x| {
                        x.card["archived"] == true
                            || x.card["revision"].as_u64() > r.card["revision"].as_u64()
                            || x.note["event"] != matter
                    })
            }) {
                continue;
            }
            if kind == "experience" {
                net.experiences.push(r.id().into());
                net.versions.insert(r.id().into(), e);
                continue;
            }
            let valid = if link {
                refs.iter()
                    .all(|s| source_ok(v, s, matter))
                    .then_some("relation")
            } else {
                category(v, refs[0], matter)
            };
            if r.card["state"] == "expired" {
                unique(&mut net.reviews, matter);
                let mut ended = card(&e);
                ended["evidence_status"] = if valid.is_some() {
                    "available"
                } else {
                    "changed"
                }
                .into();
                for p in parties {
                    net.ended.add(p, matter, ended.clone())
                }
                continue;
            }
            if let Some(category) = valid {
                let mut data = card(&e);
                if link {
                    let key = identity(d);
                    if let std::collections::hash_map::Entry::Vacant(slot) = net.taken.entry(key) {
                        slot.insert(r.id().into());
                        net.relations.add("", matter, data.clone());
                        for p in parties {
                            net.adjacent.add(p, matter, data.clone())
                        }
                    }
                } else if net.pins.insert((parties[0].into(), refs[0].into())) {
                    data["category"] = category.into();
                    net.items.add(parties[0], matter, data);
                }
                unique(&mut net.matters, matter)
            } else {
                unique(&mut net.reviews, matter);
                let disputed = refs.iter().any(|k| v.row(k).is_ok_and(Row::challenged));
                for p in parties {
                    net.review.add(p,matter,json!({"edition":r.id(),"kind":kind,"reason":if disputed{"disputed"}else{"changed"}}))
                }
            }
            net.versions.insert(r.id().into(), e);
        }
        Ok(net)
    }
    pub fn who(&self, id: &V) -> Result<&V> {
        self.people.get(val(id)).ok_or("missing_target")
    }
    pub fn current(&self, edition: &V, kind: &str) -> Result<&Record<'a>> {
        self.versions
            .get(val(edition))
            .filter(|e| e.row.note["kind"] == kind)
            .ok_or("stale_target")
    }
    pub fn prior(&self, a: &V, kind: &str) -> Result<Option<&Record<'a>>> {
        if a["previous"].is_null() {
            Ok(None)
        } else {
            self.current(&a["previous"], kind).map(Some)
        }
    }
    fn directory(&self, a: &V) -> Result<V> {
        let q = term(a)?;
        let people = self
            .order
            .iter()
            .map(|k| &self.people[k])
            .filter(|p| {
                q.is_empty()
                    || ["name", "caption", "code"]
                        .iter()
                        .map(|k| &p[*k])
                        .chain(p["aliases"].as_array().into_iter().flatten())
                        .any(|s| clean(val(s)).contains(&q))
            })
            .collect::<Vec<_>>();
        Ok(
            json!({"people":people,"matters":self.matters,"review_matters":self.reviews.iter().filter(|m|!self.matters.contains(m)).collect::<Vec<_>>()}),
        )
    }
    pub fn detail(&self, person: &V, matter: &V, show: bool) -> Result<V> {
        check_matter(matter)?;
        let who = self.who(person)?;
        let (p, m) = (val(person), val(matter));
        let items = self.items.get(p, m);
        let relations = self.adjacent.get(p, m);
        let review = self.review.get(p, m);
        let status = if review.iter().any(|e| e["reason"] == "disputed") {
            "disputed"
        } else if !relations.is_empty() || items.iter().any(|e| e["category"] != "inference") {
            "known"
        } else {
            "unknown"
        };
        Ok(
            json!({"person":who,"matter":matter,"status":status,"items":items,"relations":if show{relations}else{&[]},"review":review,"ended":self.ended.get(p,m)}),
        )
    }
    fn inspect(&self, a: &V) -> Result<V> {
        let (p, m, k) = (val(&a["person"]), val(&a["matter"]), val(&a["edition"]));
        check(key(p) && text(&a["matter"], 96) && key(k), "selection")?;
        let entry = self
            .review
            .get(p, m)
            .iter()
            .find(|r| r["edition"] == k)
            .ok_or("missing_target")?;
        let e = &self.versions[k];
        Ok(merge(
            merge(entry.clone(), e.data.clone()),
            json!({"id":e.key,"until":e.row.note["until"]}),
        ))
    }
    fn references(&self, a: &V) -> Result<V> {
        let k = val(&a["source"]);
        let n = self
            .v
            .row(k)
            .ok()
            .filter(|r| r.card["archived"] == false)
            .ok_or("missing_reference")?;
        let (offset, limit) = pagination(a, 16, 64)?;
        let matter = val(&n.note["event"]);
        let mut links = vec![];
        for (p, m, items) in &self.items.rows {
            if m == matter && items.iter().any(|t| t["source"] == k) {
                links.push(json!({"kind":"person","person":self.people[p]}))
            }
        }
        for edge in self.relations.get("", matter) {
            if array(&edge["evidence"])?.iter().any(|e| e == k) {
                links.push(merge(pick(edge,&["id","label","symmetric"]),json!({"kind":"relation","left":self.who(&edge["left"])?,"right":self.who(&edge["right"])?})))
            }
        }
        Ok(
            json!({"matter":matter,"more":links.len()>offset+limit,"links":links.into_iter().skip(offset).take(limit).collect::<Vec<_>>()}),
        )
    }
    fn sources(&self, a: &V) -> Result<V> {
        let p = &a["person"];
        if !p.is_null() {
            self.who(p)?;
        }
        let mut out = vec![];
        for r in self.v.rows.iter().rev().filter(|r| r.live()) {
            let m = val(&r.note["event"]);
            if let Some(kind) = category(self.v, r.id(), m)
                && (!p.is_null() || kind != "inference")
                && !self.pins.contains(&(val(p).into(), r.id().into()))
            {
                out.push(json!({"id":r.id(),"matter":m,"category":kind}));
            }
        }
        Ok(json!({"sources":out}))
    }
    fn scene(&self, a: &V) -> Result<V> {
        let mut chosen = json!({"kind":"person","id":a["start"]});
        let graph = crate::network_paths::walk(self, a)?;
        let sel = &a["selected"];
        if !sel.is_null() {
            check(
                exact(sel, &["kind", "id"])
                    && matches!(val(&sel["kind"]), "person" | "relation")
                    && key(val(&sel["id"])),
                "selection",
            )?;
            let list = if sel["kind"] == "person" {
                "nodes"
            } else {
                "edges"
            };
            if array(&graph[list])?.iter().any(|r| r["id"] == sel["id"]) {
                chosen = sel.clone()
            }
        }
        let mut detail = V::Null;
        let mut ids = Keys::new();
        for e in array(&graph["edges"])? {
            ids.extend(array(&e["evidence"])?.iter().map(|x| val(x).into()))
        }
        if chosen["kind"] == "person" {
            detail = self.detail(&chosen["id"], &a["matter"], false)?;
            for item in array(&detail["items"])? {
                let k = val(&item["source"]);
                ids.insert(k.into());
                if item["category"] == "inference" {
                    ids.extend(references(&self.v.row(k)?.note).map(str::to_owned))
                }
            }
        }
        let end = ids
            .iter()
            .filter_map(|k| self.v.row(k).ok())
            .filter_map(expiry)
            .min()
            .map(stamp);
        Ok(
            json!({"graph":graph,"selected":chosen,"detail":detail,"as_of":stamp(self.v.at),"next_expiry":end}),
        )
    }
    pub fn read(&self, action: &str, a: &V) -> Result<V> {
        match action {
            "contact_directory" => self.directory(a),
            "contact_view" => self.detail(
                &a["person"],
                &a["matter"],
                boolean(a, "include_relations", true).map_err(|_| "fields")?,
            ),
            "contact_review" => self.inspect(a),
            "contact_references" => self.references(a),
            "contact_sources" => self.sources(a),
            "contact_network" => crate::network_paths::walk(self, a),
            "contact_scene" => self.scene(a),
            _ => Err("action"),
        }
    }
}
pub(crate) fn expiry(r: &Row) -> Option<Time> {
    instant(val(&r.note["until"])).ok()
}
