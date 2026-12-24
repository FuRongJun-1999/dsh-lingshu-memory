//! 原件按旧编号反查边。只有依赖关系传播撤回与待核标记，普通相似边保留原方向。
use super::*;
use std::collections::VecDeque;
#[derive(Clone, Debug, serde::Serialize)]
pub struct Edge {
    pub family: String,
    pub kind: String,
    pub target: String,
    pub position: usize,
}
impl Edge {
    fn dependency(&self) -> bool {
        self.kind == "depends_on" || listed("lineage", &self.kind)
    }
    pub(super) fn challenge(&self) -> bool {
        matches!(self.kind.as_str(), "unknown" | "opposite" | "tension")
    }
}
#[derive(Debug, serde::Serialize)]
pub struct Shape {
    pub layer: String,
    pub digest: String,
    pub fields: Vec<(String, String)>,
    pub edges: Vec<Edge>,
    pub flags: Keys,
}
fn one<'a>(item: &'a V, keys: &[&str]) -> Option<&'a str> {
    let mut values = keys.iter().filter_map(|k| item.get(k));
    let first = values.next()?;
    (short(first, 256) && values.all(|v| v == first)).then(|| val(first))
}
fn arcs(fm: &V, flags: &mut Keys) -> Vec<Edge> {
    let mut out = Vec::new();
    if let Some(edges) = fm["edges"].as_array() {
        for (i, row) in edges.iter().enumerate() {
            if !row.is_object() {
                flags.insert("edge_unknown".into());
                continue;
            }
            let Some(t) = one(row, &["target", "target_id"]) else {
                flags.insert("target_ambiguous".into());
                continue;
            };
            let mut kind = one(row, &["relation_type", "relation", "type"])
                .unwrap_or("")
                .to_lowercase();
            if !["lineage", "relations", "additional_relations"]
                .iter()
                .any(|list| listed(list, &kind))
            {
                flags.insert("relation_unknown".into());
                kind = "unknown".into();
            }
            out.push(Edge {
                family: "edges".into(),
                kind,
                target: t.into(),
                position: i,
            });
        }
    } else {
        flags.insert("edges_unavailable".into());
    }
    for k in ["depends_on", "derived_from"] {
        let Some(data) = fm.get(k) else {
            continue;
        };
        let mut kind = k.to_owned();
        if k == "derived_from"
            && let Some(v) = fm.get("derived_relation")
        {
            kind = val(v).to_lowercase();
            if !short(v, 256) || !listed("lineage", &kind) {
                flags.insert("lineage_unknown".into());
                kind = "unknown".into();
            }
        }
        let strings;
        let items = if let Some(s) = data.as_str() {
            strings = if k == "depends_on" {
                s.split([',', '，']).map(|t| V::from(t.trim())).collect()
            } else {
                vec![s.into()]
            };
            &strings
        } else if let Some(a) = data.as_array() {
            a
        } else {
            flags.insert("reference_invalid".into());
            continue;
        };
        for (i, v) in items.iter().enumerate() {
            if !short(v, 256) {
                flags.insert("reference_invalid".into());
                continue;
            }
            out.push(Edge {
                family: k.into(),
                kind: kind.clone(),
                target: val(v).into(),
                position: i,
            });
        }
    }
    out
}
pub(super) fn slot(key: &str, v: &V) -> bool {
    if key == "time_window" {
        v.as_array().is_some_and(|a| {
            a.len() == 2 && a.iter().all(V::is_number) && a[0].as_f64() <= a[1].as_f64()
        })
    } else {
        nonblank(v)
    }
}
pub fn shape(layer: &str, fm: &V) -> Result<Shape> {
    check(fm.is_object() && active(layer), "layer")?;
    let mut flags = Keys::new();
    if fm["layer"] != layer {
        flags.insert("layer_mismatch".into());
    }
    if !short(&fm["id"], 256) {
        flags.insert("missing_id".into());
    }
    let mut groups = json!({});
    for (k, v) in fm.as_object().unwrap() {
        let g = recognized().get(k.as_str()).copied().unwrap_or("unknown");
        groups[g][k] = v.clone();
        if g == "unknown" {
            flags.insert("unknown_fields".into());
        }
    }
    let cs = &fm["condition_space"];
    if cs
        .as_object()
        .is_some_and(|m| m.keys().any(|k| !listed("slots", k)))
    {
        flags.insert("unknown_conditions".into());
    }
    for s in array(&spec()["slots"])? {
        let k = val(s);
        if !slot(k, &cs[k]) {
            flags.insert(format!("{k}_unknown"));
        }
    }
    if !fm["non_applicable_conditions"]
        .as_array()
        .is_some_and(|a| !a.is_empty() && a.iter().all(nonblank))
    {
        flags.insert("exclusions_unknown".into());
    }
    for k in ["positive_evidence", "negative_evidence"] {
        if let Some(v) = fm.get(k) {
            if !v.is_u64() {
                flags.insert("evidence_shape".into());
            } else if k == "negative_evidence" && truth(v) {
                flags.insert("counterevidence_review".into());
            }
        }
    }
    if !fm["aliases"].is_null()
        && !fm["aliases"]
            .as_array()
            .is_some_and(|a| a.iter().all(|s| short(s, 48)))
    {
        flags.insert("alias_shape".into());
    }
    for k in ["code_ref", "doc_ref"] {
        if fm.get(k).is_some_and(|v| !v.is_object()) {
            flags.insert("source_shape".into());
        }
    }
    if fm
        .get("evidence_log")
        .is_some_and(|v| !v.as_array().is_some_and(|a| a.iter().all(V::is_object)))
    {
        flags.insert("evidence_shape".into());
    }
    let edges = arcs(fm, &mut flags);
    let fields = array(&spec()["groups"])?
        .iter()
        .map(|p| val(&p[0]))
        .chain(std::iter::once("unknown"))
        .filter_map(|k| groups.get(k).map(|g| (k.to_owned(), digest(g))))
        .collect();
    Ok(Shape {
        layer: layer.into(),
        digest: digest(fm),
        fields,
        edges,
        flags,
    })
}

#[derive(Default)]
pub struct Network {
    pub nodes: BTreeMap<String, Vec<Shape>>,
    pub duplicates: Keys,
    pub incoming: BTreeMap<String, Vec<(String, Edge)>>,
    arc_count: usize,
}
impl Network {
    pub fn add(&mut self, old: &str, record: Shape) -> Result<()> {
        check(short(&json!(old), 256), "shape")?;
        check(self.arc_count + record.edges.len() <= 1_000_000, "capacity")?;
        if self.nodes.contains_key(old) {
            self.duplicates.insert(old.into());
        }
        self.arc_count += record.edges.len();
        for edge in &record.edges {
            self.incoming
                .entry(edge.target.clone())
                .or_default()
                .push((old.into(), edge.clone()));
        }
        self.nodes.entry(old.into()).or_default().push(record);
        Ok(())
    }
    pub fn edges(&self, id: &str) -> impl Iterator<Item = &Edge> {
        self.nodes
            .get(id)
            .into_iter()
            .flatten()
            .flat_map(|s| &s.edges)
    }
    pub fn issues(&self, id: &str) -> Keys {
        let Some(records) = self.nodes.get(id) else {
            return Keys::from(["unavailable".into()]);
        };
        let mut flags = Keys::new();
        if self.duplicates.contains(id) {
            flags.insert("duplicate_id".into());
        }
        for s in records {
            flags.extend(s.flags.iter().cloned());
            for e in &s.edges {
                if e.target == id {
                    flags.insert("self_reference".into());
                }
                if !self.nodes.contains_key(&e.target) {
                    flags.insert("missing_target".into());
                }
                if self.duplicates.contains(&e.target) {
                    flags.insert("ambiguous_target".into());
                }
            }
        }
        flags
    }
    pub fn affected(&self, ids: &Keys) -> Keys {
        let mut seen = ids.clone();
        let mut queue = ids.iter().cloned().collect::<VecDeque<_>>();
        while let Some(next) = queue.pop_front() {
            for (src, edge) in self.incoming.get(&next).into_iter().flatten() {
                if edge.dependency() && seen.insert(src.clone()) {
                    queue.push_back(src.clone());
                }
            }
        }
        seen
    }
    pub fn cycles(&self) -> Keys {
        let mut counts = self
            .nodes
            .keys()
            .map(|k| {
                (
                    k,
                    self.edges(k)
                        .filter(|e| e.dependency() && self.nodes.contains_key(&e.target))
                        .count(),
                )
            })
            .collect::<BTreeMap<_, _>>();
        let mut ready = counts
            .iter()
            .filter(|(_, n)| **n == 0)
            .map(|(&k, _)| k)
            .collect::<VecDeque<_>>();
        while let Some(id) = ready.pop_front() {
            for (src, e) in self.incoming.get(id).into_iter().flatten() {
                if e.dependency() {
                    let n = counts.get_mut(src).unwrap();
                    *n -= 1;
                    if *n == 0 {
                        ready.push_back(src);
                    }
                }
            }
        }
        counts
            .into_iter()
            .filter(|(_, n)| *n > 0)
            .map(|(k, _)| k.clone())
            .collect()
    }
    pub fn report(&self) -> Result<V> {
        let (mut incomplete, mut issues, mut families, mut relations) =
            (Keys::new(), json!({}), json!({}), json!({}));
        for id in self.nodes.keys() {
            let reasons = self.issues(id);
            if !reasons.is_empty() {
                incomplete.insert(id.clone());
            }
            for k in reasons {
                inc(&mut issues, &k);
            }
            for edge in self.edges(id) {
                inc(&mut families, &edge.family);
                inc(&mut relations, &edge.kind);
            }
        }
        check(
            self.arc_count == self.incoming.values().map(Vec::len).sum::<usize>()
                && self.arc_count as u64 == total(&relations),
            "reverse",
        )?;
        Ok(
            json!({"nodes":self.nodes.len(),"duplicate_ids":self.duplicates.len(),"edges":self.arc_count,"families":families,"relations":relations,"issues":issues,"direct_review":incomplete.len(),"on_or_dependent_on_cycle":self.cycles().len(),"additional_review":self.affected(&incomplete).len()-incomplete.len(),"reverse_targets":self.incoming.len()}),
        )
    }
}

type Inspect<'a> = dyn FnMut(&str, Option<&V>, Option<&Shape>, usize) -> Result<()> + 'a;
pub fn network(
    files: &[Member],
    h: &History,
    mut observe: Option<&mut Inspect<'_>>,
) -> Result<(Network, V)> {
    let mut graph = Network::default();
    let (mut counts, mut groups, mut states) = (json!({}), json!({}), json!({}));
    let mut projections = evolution::Projections::new();
    for m in files {
        let layer = category(&m.name);
        if (identity(layer) || fields::retained(layer))
            && let Some(f) = observe.as_deref_mut()
        {
            f(
                layer,
                parse_header(&m.checked(CHUNK)?).ok().as_ref(),
                None,
                m.size,
            )?;
            continue;
        }
        if !active(layer) {
            continue;
        }
        inc(&mut counts, "files");
        let raw = m.checked(CHUNK)?;
        let Ok(header) = parse_header(&raw) else {
            inc(&mut counts, "header_defer");
            if let Some(f) = observe.as_deref_mut() {
                f(layer, None, None, m.size)?;
            }
            continue;
        };
        let item = shape(layer, &header)?;
        if let Some(f) = observe.as_deref_mut() {
            f(layer, Some(&header), Some(&item), m.size)?;
        }
        for (k, _) in &item.fields {
            inc(&mut groups, k);
        }
        if item.flags.contains("missing_id") {
            inc(&mut counts, "missing_id");
            continue;
        }
        let id = val(&header["id"]);
        graph.add(id, item)?;
        if h.evolution
            .as_ref()
            .is_some_and(|e| e.latest.contains_key(id))
        {
            projections
                .entry(id.into())
                .and_modify(|v| *v = None)
                .or_insert_with(|| Some(evolution::projection(layer, &header)));
        }
        inc(&mut counts, "indexed");
    }
    check(
        count(&counts, "files")
            == count(&counts, "indexed")
                + count(&counts, "missing_id")
                + count(&counts, "header_defer"),
        "balance",
    )?;
    let removed = h.removed();
    for k in graph.nodes.keys() {
        inc(
            &mut states,
            h.nodes.get(k).map_or("no_event", Trace::disposition),
        );
    }
    let mut report = json!({"counts":counts,"field_groups":groups,"states":states,"network":graph.report()?,
        "withdrawn_in_index":removed.iter().filter(|k|graph.nodes.contains_key(*k)).count(),
        "withdrawn_targets":removed.iter().filter(|k|graph.incoming.contains_key(*k)).count(),
        "additional_withdrawal_review":graph.affected(&removed).len()-removed.len()});
    if let Some(e) = &h.evolution {
        report["evolution_projection"] = e.reconcile(&projections);
    }
    Ok((graph, report))
}
pub fn inspect_network(files: &[Member]) -> Result<V> {
    let (h, audit) = scan(files, &Keys::new(), None)?;
    let (_, report) = network(files, &h, None)?;
    Ok(merge(
        report,
        json!({"format":"legacy-network/2","history_sha256":audit["sha256"],"gaps":audit["gaps"],"activation":"BLOCK","written":0}),
    ))
}
