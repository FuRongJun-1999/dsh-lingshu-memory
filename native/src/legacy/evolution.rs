//! 演化账本的条目区间、回滚指向和字段指纹，缺少任一段时保留疑点。
use super::*;
use history::{History, MAX_NODES, MAX_REFS};
const NAMES: [&str; 8] = [
    "confidence",
    "importance",
    "layer",
    "verification_basis",
    "condition_space",
    "non_applicable_conditions",
    "edges",
    "valid_until",
];
pub(super) type Fingerprints = [Option<String>; 8];
pub(super) type Projections = BTreeMap<String, Option<Fingerprints>>;
fn marks(state: &V) -> Fingerprints {
    NAMES.map(|k| state.get(k).map(digest))
}
pub(super) fn projection(layer: &str, header: &V) -> Fingerprints {
    let mut state = json!({"layer":layer});
    for k in NAMES {
        if !header[k].is_null() {
            state[k] = header[k].clone();
        }
    }
    marks(&state)
}
fn compare(a: &Fingerprints, b: &Fingerprints, changed: &mut V) -> &'static str {
    if a == b {
        return "aligned";
    }
    for (i, k) in NAMES.iter().enumerate() {
        if a[i] != b[i] {
            inc(changed, k);
        }
    }
    "different"
}
#[derive(PartialEq, Eq, Default)]
enum Phase {
    #[default]
    Fields,
    Json,
    Fence,
    Done,
}
#[derive(Default)]
struct Entry {
    start: usize,
    id: String,
    node: String,
    block: Sha256,
    bad: bool,
    labels: Keys,
    when: Option<String>,
    target: Option<String>,
    state: V,
    phase: Phase,
}
impl Entry {
    fn field(&mut self, s: &str) -> Result<()> {
        match self.phase {
            Phase::Json => {
                let state = strict_json(s.as_bytes())?;
                check(
                    matches!(
                        val(&state["kind"]),
                        "condition_gap" | "general" | "layer_shift" | "rollback"
                    ),
                    "kind",
                )?;
                check(
                    exact(&state, &["kind"])
                        || exact(&state, &["kind", "before", "after"])
                            && ["before", "after"]
                                .iter()
                                .all(|k| fields(&state[k], &NAMES)),
                    "fields",
                )?;
                self.state = state;
                self.phase = Phase::Fence;
            }
            Phase::Fence => {
                check(s == "```", "fence")?;
                self.phase = Phase::Done;
            }
            _ if s.is_empty() => {}
            Phase::Done => return Err("suffix"),
            Phase::Fields => {
                if s == "```json state" {
                    self.phase = Phase::Json;
                    return Ok(());
                }
                let c = rx!(r"^- \*\*(规律|缺失条件|动作|状态|证据|来源|时间|回滚自)\*\*：(.+)$")
                    .captures(s)
                    .ok_or("bullet")?;
                let (k, v) = (&c[1], &c[2]);
                check(
                    !v.trim().is_empty() && self.labels.insert(k.into()),
                    "bullet",
                )?;
                if k == "时间" {
                    let t = chrono::NaiveDateTime::parse_from_str(v, "%Y-%m-%d %H:%M:%S")
                        .map_err(|_| "date")?;
                    check(
                        t.format("%Y-%m-%d %H:%M:%S").to_string() == v
                            && !v.starts_with("0000")
                            && !v.ends_with(":60"),
                        "date",
                    )?;
                    self.when = Some(v.into());
                } else if k == "回滚自" {
                    check(
                        rx!(r"^evo-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$").is_match(v),
                        "target",
                    )?;
                    self.target = Some(v.into());
                }
            }
        }
        Ok(())
    }
}
#[derive(Default)]
pub struct Evolution {
    pub refs: BTreeMap<String, Vec<V>>,
    kept: usize,
    pub latest: Projections,
    entries: BTreeMap<String, Option<String>>,
    uncertain: Keys,
    counts: V,
    gaps: V,
    kinds: V,
    changed: V,
}
impl Evolution {
    pub fn read(member: &Member, history: &History) -> Result<(Self, V)> {
        let mut result = Self {
            counts: json!({}),
            gaps: json!({}),
            kinds: json!({}),
            changed: json!({}),
            ..Default::default()
        };
        let mut active: Option<Entry> = None;
        let end = member.lines(CHUNK, |n, raw| {
            let Some((s, data)) = raw.and_then(|b| {
                std::str::from_utf8(b)
                    .ok()
                    .map(|s| (s.trim_end_matches(['\r', '\n']), b))
            }) else {
                inc(
                    &mut result.gaps,
                    if raw.is_none() {
                        "oversize_line"
                    } else {
                        "invalid_utf8"
                    },
                );
                if let Some(e) = active.as_mut() {
                    e.bad = true;
                }
                return Ok(());
            };
            if let Some(c) =
                rx!(r"^## (evo-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}) · `([^`]{1,256})`$").captures(s)
            {
                if let Some(e) = active.take() {
                    result.finish(e, n - 1, member, history)?;
                }
                check(
                    count(&result.counts, "entries") < MAX_NODES as u64,
                    "capacity",
                )?;
                let mut e = Entry {
                    start: n,
                    id: c[1].into(),
                    node: c[2].into(),
                    bad: !short(&json!(&c[2]), 256),
                    ..Default::default()
                };
                e.block.update(data);
                active = Some(e);
            } else if let Some(e) = active.as_mut() {
                e.block.update(data);
                if !e.bad && e.field(s).is_err() {
                    e.bad = true;
                }
            } else if !s.is_empty() && s != "# 演化账本 · md_cg" && !s.starts_with("> ") {
                inc(&mut result.gaps, "outside");
            }
            Ok(())
        })?;
        if let Some(e) = active {
            result.finish(e, end, member, history)?;
        }
        if count(&result.counts, "entries") == 0 {
            inc(&mut result.gaps, "no_entries");
        }
        let report = json!({"file_sha256":member.sha256,"lines":end,"counts":result.counts,"kinds":result.kinds,"different_fields":result.changed,
            "gaps":result.gaps,"ids":result.latest.len(),"without_event":result.latest.keys().filter(|k|!history.nodes.contains_key(*k)).count(),"status":"DEFER"});
        Ok((result, report))
    }
    fn finish(&mut self, e: Entry, end: usize, m: &Member, history: &History) -> Result<()> {
        inc(&mut self.counts, "entries");
        let node = (e.node != "—").then_some(e.node);
        if node.is_none() {
            inc(&mut self.counts, "unbound");
        }
        let mut valid =
            !e.bad && e.phase == Phase::Done && e.when.is_some() && e.labels.contains("规律");
        if let Some(prior) = self.entries.get(&e.id) {
            inc(&mut self.gaps, "duplicate_entry");
            self.uncertain.extend(prior.iter().cloned());
            valid = false;
        }
        let mut kind = if valid {
            val(&e.state["kind"])
        } else {
            "unknown"
        };
        if kind == "rollback" {
            let bad = if let Some(target) = &e.target {
                (node.is_none() || self.entries.get(target) != Some(&node))
                    .then_some("rollback_unmatched")
            } else {
                Some("rollback_without_target")
            };
            if let Some(gap) = bad {
                inc(&mut self.gaps, gap);
                self.uncertain.extend(node.iter().cloned());
            }
        } else if e.target.is_some() {
            valid = false;
            kind = "unknown";
        }
        self.entries.insert(
            e.id.clone(),
            if valid && kind != "rollback" {
                node.clone()
            } else {
                None
            },
        );
        inc(&mut self.kinds, kind);
        if !valid {
            inc(&mut self.gaps, "invalid_entry");
            self.uncertain.extend(node.iter().cloned());
            if let Some(k) = node {
                self.latest.insert(k, None);
            }
            return Ok(());
        }
        let (before, after) = (&e.state["before"], &e.state["after"]);
        if before.is_null() {
            inc(&mut self.counts, "no_pair");
        } else {
            inc(&mut self.counts, "pairs");
            add(&mut self.counts, "empty_before", u64::from(!truth(before)));
            add(&mut self.counts, "empty_after", u64::from(!truth(after)));
        }
        if let Some(k) = node {
            if let Some(prior) = self.latest.get(&k) {
                let status = if let Some(p) = prior
                    && truth(before)
                {
                    compare(p, &marks(before), &mut self.changed)
                } else {
                    "not_comparable"
                };
                inc(&mut self.counts, status);
            }
            self.latest
                .insert(k.clone(), truth(after).then(|| marks(after)));
            if history.selected.contains(&k) {
                check(self.kept < MAX_REFS, "capacity")?;
                self.kept += 1;
                self.refs.entry(k).or_default().push(json!({"path":fields::EVOLUTION,"file_sha256":m.sha256,"start":e.start,"end":end,"sha256":format!("{:x}",e.block.finalize()),"entry":e.id,"kind":kind,"local_time":e.when,"rollback_of":e.target}));
            }
        }
        Ok(())
    }
    pub fn reconcile(&self, current: &Projections) -> V {
        let (mut counts, mut changed) = (json!({}), json!({}));
        for (k, last) in &self.latest {
            let result = match current.get(k) {
                None => "not_in_candidates",
                Some(None) => "multiple_candidates",
                Some(Some(v)) => match last {
                    Some(l) if !self.uncertain.contains(k) => compare(l, v, &mut changed),
                    _ => "not_comparable",
                },
            };
            inc(&mut counts, result);
        }
        json!({"counts":counts,"different_fields":changed})
    }
}
