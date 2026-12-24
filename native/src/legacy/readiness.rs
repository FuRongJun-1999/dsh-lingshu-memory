//! 静态筛查保留每一项独立原因。任一报告均不能替代持有人签发。
use super::*;
use authority::{OLD, identifier, metadata, routes, session_status};
#[derive(Default)]
pub(super) struct Retained {
    pub by_layer: BTreeMap<String, BTreeMap<String, u64>>,
    issues: V,
    ids: Keys,
}
impl Retained {
    fn observe(&mut self, layer: &str, fm: Option<&V>) {
        if let Some(id) = identifier(fm) {
            self.ids.insert(id.into());
            *self
                .by_layer
                .entry(layer.into())
                .or_default()
                .entry(id.into())
                .or_default() += 1;
        } else {
            inc(
                &mut self.issues[layer],
                if fm.is_none() {
                    "header_defer"
                } else {
                    "missing_id"
                },
            );
        }
    }
    pub fn deferred(&self) -> u64 {
        self.issues
            .as_object()
            .into_iter()
            .flatten()
            .map(|(_, v)| total(v))
            .sum()
    }
    fn report(&self, graph: &Network, h: &History) -> V {
        let removed = h.removed();
        let active = graph.nodes.keys().cloned().collect::<Keys>();
        let mut groups = json!({});
        let empty = BTreeMap::new();
        let none = json!({});
        for layer in spec()["archives"]
            .as_array()
            .unwrap()
            .iter()
            .map(val)
            .chain(std::iter::once("self_backup"))
        {
            let keys = self.by_layer.get(layer).unwrap_or(&empty);
            let gaps = self.issues.get(layer).unwrap_or(&none);
            groups[layer] = json!({"files":keys.values().sum::<u64>()+total(gaps),"invalid":gaps,"ids":keys.len(),
                "repeated_ids":keys.values().filter(|n|**n>1).count(),"also_candidate":keys.keys().filter(|k|active.contains(*k)).count(),
                "also_withdrawn":keys.keys().filter(|k|removed.contains(*k)).count(),"candidate_without_withdrawal":keys.keys().filter(|k|active.contains(*k)&&!removed.contains(*k)).count()});
        }
        let trash = self.by_layer.get("trash").unwrap_or(&empty);
        json!({"layers":groups,"unresolved_files":self.deferred(),"overlapping_candidate_ids":self.ids.intersection(&active).count(),
            "withdrawal_without_trash":removed.iter().filter(|k|!trash.contains_key(*k)).count(),"trash_without_withdrawal":trash.keys().filter(|k|!removed.contains(*k)).count()})
    }
}
fn additions(graph: &Network, h: &History) -> V {
    let mut groups = json!({});
    let blank = Trace::default();
    for k in graph.nodes.keys() {
        let t = h.nodes.get(k).unwrap_or(&blank);
        let flags = &t.flags;
        let info = &mut groups[if t.additions == 0 {
            "none"
        } else if flags.contains("missing_payload") {
            "incomplete"
        } else if t.additions == 1 {
            "one"
        } else if flags.contains("payload_conflict") {
            "different_marks"
        } else {
            "repeated_mark"
        }];
        inc(info, "ids");
        add(info, "additions", t.additions as u64);
        add(
            info,
            "also_withdrawn",
            u64::from(flags.contains("withdrawal")),
        );
        add(
            info,
            "only_additions",
            u64::from(
                t.additions > 0
                    && flags.iter().all(|f| {
                        matches!(
                            f.as_str(),
                            "addition" | "payload_conflict" | "missing_payload"
                        )
                    }),
            ),
        );
    }
    groups
}
fn classify(fm: &V, s: &Shape, size: usize) -> (Keys, Keys) {
    let (mut issues, mut requests) = (Keys::new(), Keys::new());
    if history::any(&s.flags, &["missing_id", "layer_mismatch"]) {
        issues.insert("identity_key".into());
    }
    if !matches!(val(&fm["sensitivity"]), "public" | "internal") {
        issues.insert("level".into());
    }
    match protection(fm) {
        "undeclared" => {
            requests.insert("protection_basis".into());
        }
        "clear" => {}
        _ => {
            issues.insert("protection".into());
        }
    }
    if session_status(Some(fm)) != "declared"
        || OLD
            .iter()
            .any(|k| fm.get(k).is_some_and(|v| !short(v, 256)))
    {
        issues.insert("session_and_origin".into());
    } else if OLD.iter().any(|k| fm.get(k).is_none()) {
        requests.insert("external_origin".into());
    }
    let malformed = s.flags.iter().any(|f| {
        !matches!(
            f.as_str(),
            "missing_id" | "layer_mismatch" | "unknown_fields"
        )
    });
    if size > CHUNK || malformed {
        issues.insert("shape".into());
    }
    if !s.edges.is_empty() {
        issues.insert("standalone".into());
    }
    if fm
        .as_object()
        .unwrap()
        .keys()
        .any(|k| !routes().contains_key(k.as_str()))
    {
        issues.insert("fields".into());
    }
    if !malformed
        && metadata(
            &pick(
                fm,
                &routes()
                    .keys()
                    .copied()
                    .filter(|k| fm.get(*k).is_some())
                    .collect::<Vec<_>>(),
            ),
            false,
        )
        .is_err()
    {
        issues.insert("shape".into());
    }
    (issues, requests)
}
struct Candidate {
    layer: String,
    id: Option<String>,
    issues: Keys,
    requests: Keys,
}
#[derive(Default)]
pub(super) struct Screening {
    items: Vec<Candidate>,
    pub identity_ids: Keys,
    pub retained: Retained,
    identity: V,
    sessions: V,
    frequencies: V,
    unknown: V,
    references: Option<Vec<sources::Sources>>,
}
impl Screening {
    fn new(refs: bool) -> Self {
        Self {
            identity: json!({}),
            sessions: json!({}),
            frequencies: json!({}),
            unknown: json!({}),
            references: refs.then(Vec::new),
            ..Default::default()
        }
    }
    fn observe(
        &mut self,
        layer: &str,
        fm: Option<&V>,
        s: Option<&Shape>,
        size: usize,
    ) -> Result<()> {
        if fields::retained(layer) {
            self.retained.observe(layer, fm);
            return Ok(());
        }
        if identity(layer) {
            let counts = &mut self.identity[layer];
            inc(counts, "files");
            let Some(f) = fm else {
                inc(counts, "header_hold");
                return Ok(());
            };
            if let Some(id) = identifier(fm) {
                if !self.identity_ids.insert(id.into()) {
                    inc(counts, "repeated_id");
                }
            } else {
                inc(counts, "missing_id");
            }
            let level = val(&f["sensitivity"]);
            inc(
                counts,
                if level == "secret" || truth(&f["encrypted"]) {
                    "sealed_hold"
                } else if !matches!(level, "private" | "internal" | "public") {
                    "classification_hold"
                } else {
                    "manual_reaffirmation"
                },
            );
            return Ok(());
        }
        check(active(layer), "layer")?;
        if let Some(v) = &mut self.references {
            v.push(sources::collect(fm));
        }
        inc(&mut self.sessions[layer], session_status(fm));
        let (issues, requests) = if let (Some(f), Some(shape)) = (fm, s) {
            let mut unknown = false;
            for k in f.as_object().unwrap().keys() {
                if recognized().contains_key(k.as_str()) {
                    inc(&mut self.frequencies[layer], k);
                } else {
                    unknown = true;
                }
            }
            if unknown {
                inc(&mut self.unknown, layer);
            }
            classify(f, shape, size)
        } else {
            (Keys::from(["header".into()]), Keys::new())
        };
        self.items.push(Candidate {
            layer: layer.into(),
            id: identifier(fm).map(String::from),
            issues,
            requests,
        });
        Ok(())
    }
    fn finish(&self, graph: &Network, h: &History) -> Result<V> {
        let mut groups = json!({});
        let active = array(&spec()["active"])?
            .iter()
            .map(val)
            .collect::<Vec<_>>();
        let steps = array(&spec()["steps"])?.iter().map(val).collect::<Vec<_>>();
        for &layer in &active {
            let remaining = steps.iter().map(|&k| (k, 0)).collect::<BTreeMap<_, _>>();
            groups[layer] = json!({"files":0,"sessions":self.sessions.get(layer).cloned().unwrap_or_else(||json!({})),"blocked_by":{},"combinations":{},"would_require":{},"remaining":remaining});
        }
        let mut before = vec![];
        for (i, item) in self.items.iter().enumerate() {
            let mut issues = item.issues.clone();
            if let Some(id) = &item.id {
                if graph.duplicates.contains(id) || self.identity_ids.contains(id) {
                    issues.insert("identity_key".into());
                }
                if self.retained.ids.contains(id) {
                    issues.insert("archive_key".into());
                }
                if graph
                    .incoming
                    .get(id)
                    .into_iter()
                    .flatten()
                    .any(|(_, e)| e.challenge())
                {
                    issues.insert("standalone".into());
                }
                if !h.nodes.get(id).is_some_and(|t| {
                    t.flags.len() == 1
                        && t.flags.contains("addition")
                        && t.disposition() == "check_payload"
                }) {
                    issues.insert("one_add".into());
                }
            }
            let bucket = &mut groups[&item.layer];
            inc(bucket, "files");
            for k in &issues {
                inc(&mut bucket["blocked_by"], k);
            }
            let mask = steps
                .iter()
                .copied()
                .filter(|k| issues.contains(*k))
                .collect::<Vec<_>>()
                .join("+");
            inc(
                &mut bucket["combinations"],
                if mask.is_empty() {
                    "needs_review"
                } else {
                    &mask
                },
            );
            for k in &item.requests {
                inc(&mut bucket["would_require"], k);
            }
            for &k in &steps {
                if issues.contains(k) {
                    break;
                }
                inc(&mut bucket["remaining"], k);
                if k == "standalone"
                    && let Some(s) = &self.references
                {
                    before.push(s[i].clone());
                }
            }
        }
        let mut map = json!({});
        for (&name, &group) in recognized() {
            let values = active
                .iter()
                .map(|&k| (k, count(&self.frequencies[k], name)))
                .collect::<BTreeMap<_, _>>();
            map[name] = json!({"group":group,"route":routes().get(name).copied().unwrap_or("defer"),"files":values});
        }
        let unresolved = self.retained.deferred()
            + self
                .identity
                .as_object()
                .unwrap()
                .values()
                .map(|v| count(v, "header_hold") + count(v, "missing_id"))
                .sum::<u64>();
        let mut result = json!({"candidates":groups,"retained":self.retained.report(graph,h),"additions":additions(graph,h),
            "unresolved_noncurrent_keys":unresolved,"identity":self.identity,"identity_overlap_ids":self.identity_ids.iter().filter(|k|graph.nodes.contains_key(*k)).count(),
            "identity_signoffs":"NOT_CHECKED","field_map":map,"unknown_field_files":self.unknown,"step_order":steps,
            "source_screen_remaining":active.iter().map(|&k|count(&groups[k]["remaining"],"one_add")).sum::<u64>()});
        if let Some(rows) = &self.references {
            result["references"] = json!({"all":sources::report(rows),"before_fields":sources::report(&before),"disposition":"DEFER","external_sources":"NOT_OPENED"});
        }
        Ok(result)
    }
}
impl Plan<'_> {
    pub fn run(&self, action: &str) -> Result<V> {
        self.review_with_limits(action, partitions::DEFAULT)
    }
    pub(crate) fn review_with_limits(&self, action: &str, limits: [usize; 3]) -> Result<V> {
        let (files, verified, disposition) = self.replay(action)?;
        if action != "review" {
            return Ok(verified);
        }
        let (h, audit) = scan(&files, &Keys::new(), None)?;
        let mut inspection = Screening::new(self.references);
        let (graph, evidence) = network(
            &files,
            &h,
            Some(&mut |layer, fm, s, n| inspection.observe(layer, fm, s, n)),
        )?;
        let report = inspection.finish(&graph, &h)?;
        let sum = |v: &V, k: &str| {
            v.as_object()
                .into_iter()
                .flatten()
                .map(|(_, g)| count(g, k))
                .sum::<u64>()
        };
        check(
            total(&disposition) == count(&verified["counts"], "files")
                && sum(&report["identity"], "files") == count(&disposition, "identity_defer")
                && sum(&report["retained"]["layers"], "files")
                    == count(&disposition, "retain_history")
                && sum(&report["additions"], "ids") == graph.nodes.len() as u64
                && sum(&report["candidates"], "files") == count(&disposition, "candidate_defer")
                && count(&disposition, "candidate_defer") == count(&evidence["counts"], "files"),
            "balance",
        )?;
        let mut result = json!({"format":"frozen-readiness/4","verification":verified,"disposition":disposition,"screening":report,
            "events":audit,"relations":evidence,"approvals":"NOT_CHECKED","production_rollback":"NOT_RUN","activation":"BLOCK","written":0});
        if self.partitions {
            result["partitions"] = partitions::report(&files, &graph, &inspection, limits)?;
        }
        Ok(result)
    }
}
