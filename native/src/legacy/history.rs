//! 按旧版来源顺序重建事件轨迹。残缺、歧义和撤回分别计数，不把恢复当作新授权。
use super::evolution::Evolution;
use super::*;
pub(super) const MAX_REFS: usize = 65_536;
pub(super) const MAX_NODES: usize = 500_000;
#[derive(Default)]
pub struct Trace {
    pub flags: Keys,
    pub additions: usize,
    pub payload: Option<String>,
    pub first: Option<f64>,
    pub last: Option<f64>,
}
pub(super) fn any(flags: &Keys, names: &[&str]) -> bool {
    names.iter().any(|k| flags.contains(*k))
}
impl Trace {
    fn observe(&mut self, effect: &str, row: &V, when: f64) {
        self.flags.insert(effect.into());
        self.first = Some(self.first.map_or(when, |v| v.min(when)));
        self.last = Some(self.last.map_or(when, |v| v.max(when)));
        if effect == "addition" {
            let mark = &row["payload_hash"];
            let value = if short(mark, 128) {
                Some(val(mark).to_owned())
            } else {
                self.flags.insert("missing_payload".into());
                None
            };
            if self.additions != 0 && value != self.payload {
                self.flags.insert("payload_conflict".into());
            }
            self.additions += 1;
            self.payload = value;
        }
    }
    pub fn disposition(&self) -> &'static str {
        let f = &self.flags;
        if f.contains("withdrawal") {
            return if f.contains("restore_review") {
                "withdrawn_with_restore"
            } else {
                "withdrawn"
            };
        }
        if any(f, &["restore_review", "withdrawal_review"]) {
            "withdrawal_review"
        } else if f.contains("unknown") {
            "unknown"
        } else if any(f, &["sealed", "locked", "open_review"]) {
            "sealed_review"
        } else if f.contains("payload_conflict") {
            "payload_conflict"
        } else if any(f, &["image", "change", "branch", "review", "denial"]) || self.additions > 1 {
            "version_review"
        } else if self.additions != 1 || f.contains("missing_payload") {
            "missing_add"
        } else {
            "check_payload"
        }
    }
}
#[derive(Default)]
pub struct History {
    pub nodes: BTreeMap<String, Trace>,
    pub refs: BTreeMap<String, Vec<V>>,
    pub(super) selected: Keys,
    pub(super) attribution: BTreeMap<String, (Vec<String>, String)>,
    pub(super) writers: BTreeMap<String, String>,
    pub(super) linked_adds: Keys,
    pub(super) initial_chain: bool,
    pub(super) evolution: Option<Evolution>,
    last_sig: String,
    kept: usize,
    max_refs: usize,
    images: BTreeMap<String, String>,
    image_claims: BTreeMap<String, BTreeSet<(String, u64)>>,
    actions: V,
    gaps: V,
    observations: V,
}
pub(super) fn groups() -> impl Iterator<Item = (&'static str, &'static V)> {
    spec()["events"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| (val(&v[0]), &v[1]))
}
fn label(group: &str, k: &str) -> String {
    format!("{group}_{k}")
}
impl History {
    fn new(selected: &Keys) -> Result<Self> {
        check(
            selected.len() <= 4096 && selected.iter().all(|s| short(&json!(s), 256)),
            "selection",
        )?;
        Ok(History {
            selected: selected.clone(),
            initial_chain: true,
            last_sig: "hmac1.genesis".into(),
            actions: json!({}),
            gaps: json!({}),
            observations: json!({}),
            ..Default::default()
        })
    }
    pub fn removed(&self) -> Keys {
        self.nodes
            .iter()
            .filter(|(_, t)| t.flags.contains("withdrawal"))
            .map(|(k, _)| k.clone())
            .collect()
    }
    fn record_attribution(&mut self, id: &str, row: &V) {
        const FIELDS: [&str; 8] = [
            "layer",
            "actor",
            "session",
            "role",
            "owner",
            "tenant",
            "workspace",
            "sensitivity",
        ];
        const WRITER: [&str; 6] = ["tenant", "actor", "session", "harness", "unit", "clearance"];
        if row.as_object().unwrap().keys().any(|k| {
            !FIELDS.contains(&k.as_str())
                && !matches!(
                    k.as_str(),
                    "t" | "op"
                        | "id"
                        | "payload_hash"
                        | "prev"
                        | "sig"
                        | "harness"
                        | "unit"
                        | "clearance"
                )
        }) || FIELDS[..3].iter().any(|k| row.get(k).is_none())
        {
            return;
        }
        let keys = FIELDS
            .iter()
            .filter(|k| row.get(**k).is_some())
            .map(|s| s.to_string())
            .collect::<Vec<_>>();
        let mark = digest(&json!(keys.iter().map(|k| &row[k]).collect::<Vec<_>>()));
        self.attribution.insert(id.into(), (keys, mark));
        if WRITER.iter().all(|k| *k == "unit" || row.get(k).is_some())
            && row.get("unit").is_none_or(|v| short(v, 256))
        {
            self.writers
                .insert(id.into(), digest(&json!(WRITER.map(|k| &row[k]))));
        }
        if short(&row["sig"], 512) && short(&row["prev"], 512) {
            self.linked_adds.insert(id.into());
            self.initial_chain &= row["prev"] == self.last_sig && row["sig"] != self.last_sig;
            self.last_sig = val(&row["sig"]).into();
        }
    }
    fn event(
        &mut self,
        group: &str,
        row: &V,
        member: &Member,
        line: usize,
        raw: &[u8],
    ) -> Result<()> {
        check(row.is_object(), "record")?;
        let (_, keys) = groups().find(|(k, _)| *k == group).ok_or("group")?;
        let op = if keys[0].is_null() {
            "deletion"
        } else {
            val(&row[val(&keys[0])])
        };
        let id = &row[val(&keys[1])];
        let when = &row[val(&keys[2])];
        let moment = when.as_f64().ok_or("event")?;
        check(
            short(&json!(op), 128) && (0.0..7258118400.).contains(&moment),
            "event",
        )?;
        let effect = keys[3][op].as_str().unwrap_or("unknown");
        inc(
            &mut self.actions[group],
            if effect == "unknown" { "unknown" } else { op },
        );
        if effect == "rotation" {
            if truth(&row["pruned"]) {
                inc(&mut self.observations, &label(group, "rotation_pruned"));
            }
            return Ok(());
        }
        check(short(id, 256), "event_id")?;
        let id = val(id);
        if effect == "unknown" {
            inc(&mut self.gaps, "unknown_action");
        }
        check(
            self.nodes.len() < MAX_NODES || self.nodes.contains_key(id),
            "capacity",
        )?;
        self.nodes
            .entry(id.into())
            .or_default()
            .observe(effect, row, moment);
        let image = if group == "preimage_log" {
            &row["snapshot"]
        } else {
            &V::Null
        };
        if !image.is_null() {
            let s = val(image);
            check(
                short(image, 1024)
                    && s.starts_with(&format!("_protected_history/{id}/"))
                    && s.split('/').count() == 3
                    && !s.contains('\\'),
                "image",
            )?;
            if !self.images.get(s).is_some_and(|v| v == id) {
                inc(&mut self.gaps, "unmatched_image");
            } else if effect == "image" {
                self.image_claims
                    .entry(s.into())
                    .or_default()
                    .insert((op.into(), if moment == 0.0 { 0 } else { moment.to_bits() }));
            }
        } else if effect == "image" {
            inc(&mut self.gaps, "missing_image");
        }
        if self.selected.contains(id) {
            check(self.kept < self.max_refs, "capacity")?;
            if effect == "addition" {
                self.record_attribution(id, row);
            }
            self.refs.entry(id.into()).or_default().push(json!({"path":member.name,"file_sha256":member.sha256,"line":line,"line_sha256":sha(raw),"action":op,"effect":effect,"time":when,"image":image}));
            self.kept += 1;
        }
        Ok(())
    }
    fn block(&mut self, group: &str, stats: &mut V, reason: &str) {
        inc(&mut self.gaps, &label(group, reason));
        inc(stats, reason);
    }
    fn finish(&self) -> V {
        let (mut gaps, mut states, mut effects) = (self.gaps.clone(), json!({}), json!({}));
        for path in self.images.keys() {
            let n = self.image_claims.get(path).map_or(0, BTreeSet::len);
            if n != 1 {
                inc(
                    &mut gaps,
                    if n == 0 {
                        "orphan_image"
                    } else {
                        "ambiguous_image"
                    },
                );
            }
        }
        for node in self.nodes.values() {
            inc(&mut states, node.disposition());
            for k in &node.flags {
                inc(&mut effects, k);
            }
        }
        json!({"actions":self.actions,"gaps":gaps,"observations":self.observations,"ids":self.nodes.len(),"images":self.images.len(),"states":states,"effects":effects})
    }
}
fn sequence(group: &str, name: &str) -> Option<usize> {
    let n = name
        .strip_prefix('_')?
        .strip_prefix(group)?
        .strip_prefix('.')?
        .strip_suffix(".jsonl")?;
    ((6..=9).contains(&n.len()) && n.bytes().all(|b| b.is_ascii_digit()))
        .then(|| n.parse().ok())
        .flatten()
        .filter(|n| *n > 0)
}
fn source(name: &str) -> Option<(&'static str, &'static str)> {
    if let Some(v) = spec()["logs"].get(name) {
        return Some((val(v), "live"));
    }
    if category(name) == "_protected_history" {
        return Some(("preimage_log", "image"));
    }
    for k in ["audit", "crypto"] {
        if let Some(base) = name.strip_prefix(&format!("_{k}_archive/")) {
            return Some((
                k,
                match base {
                    "_index.json" => "index",
                    "_prune_ledger.jsonl" => "prune",
                    _ if sequence(k, base).is_some() => "shard",
                    _ => "unrecognized",
                },
            ));
        }
    }
    None
}
fn prune(group: &str, row: &V, removed: &mut Keys, stats: &mut V) -> Result<()> {
    let names = array(&row["pruned"])?;
    let lines = row["lines"].as_object().ok_or("prune")?;
    let n = row["lines_total"].as_u64().ok_or("prune")?;
    let mut seen = Keys::new();
    check(
        !names.is_empty()
            && names.len() == lines.len()
            && names.iter().all(|v| {
                let s = val(v);
                sequence(group, s).is_some()
                    && lines.contains_key(s)
                    && !removed.contains(s)
                    && seen.insert(s.into())
            }),
        "prune",
    )?;
    check(
        lines.values().try_fold(0u64, |a, v| {
            a.checked_add(if v.is_null() { 0 } else { v.as_u64()? })
        }) == Some(n),
        "prune",
    )?;
    removed.extend(seen);
    add(stats, "pruned_shards", names.len() as u64);
    add(stats, "pruned_lines_declared", n);
    add(
        stats,
        "pruned_lines_unknown",
        lines.values().filter(|v| v.is_null()).count() as u64,
    );
    Ok(())
}

type Shards = BTreeMap<String, (usize, usize)>;
type Observer<'a> = dyn FnMut(&str, &V, &Member, usize, Option<String>) -> Result<()> + 'a;
fn reconcile(gaps: &mut V, k: &str, stats: &mut V, shards: &Shards, index: &V, pruned: &Keys) {
    let mut gap = |reason: &str, n: usize| {
        if n > 0 {
            add(gaps, &label(k, reason), n as u64);
        }
    };
    if !pruned.is_empty() {
        gap("pruned", pruned.len());
    } else if count(stats, "rotation_pruned") > 0 {
        gap("unaccounted_prune", 1);
    }
    if shards.is_empty() && !truth(index) && pruned.is_empty() {
        return;
    }
    let names = shards.keys().chain(pruned).collect::<BTreeSet<_>>();
    let seq = names
        .iter()
        .filter_map(|s| sequence(k, s))
        .collect::<BTreeSet<_>>();
    if seq.len() != names.len() {
        gap("duplicate_sequence", 1);
    }
    if let Some(&last) = seq.last() {
        gap("missing_sequences", last - seq.len());
    }
    gap(
        "prune_conflict",
        pruned.iter().filter(|s| shards.contains_key(*s)).count(),
    );
    gap(
        "unavailable_index_entries",
        index
            .as_object()
            .unwrap()
            .keys()
            .filter(|s| !names.contains(*s))
            .count(),
    );
    add(
        stats,
        "index_pruned_overlap",
        pruned.iter().filter(|s| index.get(*s).is_some()).count() as u64,
    );
    for (name, (size, n)) in shards {
        let item = &index[name];
        if !item.is_object() {
            gap("missing_index", 1);
            continue;
        }
        if item["bytes"].as_u64() != Some(*size as u64) {
            gap("size_mismatch", 1);
        }
        if item["exact"] == true {
            if item["events"].as_u64() != Some(*n as u64) {
                gap("event_mismatch", 1);
            }
        } else if item["exact"] == false && item["events"].is_u64() {
            inc(stats, "index_estimates");
        } else {
            gap("index_uncertain", 1);
        }
    }
}
fn scan_group(
    h: &mut History,
    group: &str,
    members: &[(&Member, &str)],
    summary: &mut Sha256,
    observer: &mut Option<&mut Observer<'_>>,
) -> Result<V> {
    let (mut stats, mut shards, mut index, mut pruned) =
        (json!({}), Shards::new(), json!({}), Keys::new());
    for &(m, kind) in members {
        let base = m.name.rsplit('/').next().unwrap();
        inc(&mut stats, "files");
        add(&mut stats, "bytes", m.size as u64);
        inc(&mut stats, &label(kind, "files"));
        summary.update(canonical(&json!([m.name, m.size, m.sha256])));
        summary.update(b"\n");
        match kind {
            "unrecognized" => {
                m.checked(0)?;
                h.block(group, &mut stats, "unrecognized");
                continue;
            }
            "image" => {
                if let Ok(fm) = parse_header(&m.checked(CHUNK)?)
                    && short(&fm["id"], 256)
                {
                    h.images.insert(m.name.clone(), val(&fm["id"]).into());
                } else {
                    h.block(group, &mut stats, "image_defer");
                }
                continue;
            }
            "index" => {
                let raw = m.checked(4 * CHUNK)?;
                if raw.len() == m.size
                    && let Ok(obj) = utf8_sig(&raw).and_then(|s| strict_json(s.as_bytes()))
                    && obj
                        .as_object()
                        .is_some_and(|map| map.keys().all(|k| sequence(group, k).is_some()))
                {
                    index = obj;
                } else {
                    h.block(group, &mut stats, "bad_index");
                }
                continue;
            }
            _ => {}
        }
        let mut n = 0;
        m.lines(CHUNK, |i, bytes| {
            inc(&mut stats, "physical_lines");
            let Some(raw) = bytes else {
                h.block(group, &mut stats, "oversize_line");
                return Ok(());
            };
            if raw.trim_ascii().is_empty() {
                inc(&mut stats, "blank_lines");
                return Ok(());
            }
            n += 1;
            let data = if i == 1 {
                raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw)
            } else {
                raw
            };
            let row = strict_json(data).unwrap_or(V::Null);
            let result = if kind == "prune" {
                prune(group, &row, &mut pruned, &mut stats)
            } else {
                if truth(&row["pruned"]) {
                    inc(&mut stats, "rotation_pruned");
                }
                h.event(group, &row, m, i, raw)
            };
            if let Err(e) = result {
                if e == "capacity" {
                    return Err(e);
                }
                h.block(group, &mut stats, "invalid_line");
            }
            if kind != "prune"
                && row.is_object()
                && let Some(f) = observer.as_deref_mut()
            {
                f(group, &row, m, i, result.is_ok().then(|| sha(raw)))?;
            }
            Ok(())
        })?;
        if kind == "shard" {
            shards.insert(base.into(), (m.size, n));
        }
    }
    if count(&stats, "live_files") == 0 {
        h.block(group, &mut stats, "missing_current");
    }
    if matches!(group, "audit" | "crypto") {
        reconcile(&mut h.gaps, group, &mut stats, &shards, &index, &pruned);
    }
    Ok(stats)
}
pub fn scan(
    files: &[Member],
    selected: &Keys,
    observer: Option<&mut Observer<'_>>,
) -> Result<(History, V)> {
    limited(files, selected, observer, MAX_REFS)
}
pub(crate) fn limited(
    files: &[Member],
    selected: &Keys,
    mut observer: Option<&mut Observer<'_>>,
    max_refs: usize,
) -> Result<(History, V)> {
    let mut inputs = BTreeMap::<&str, Vec<(&Member, &str)>>::new();
    let (mut ledger, mut extra) = (None, json!({}));
    for m in files {
        if let Some((group, kind)) = source(&m.name) {
            inputs.entry(group).or_default().push((m, kind));
        } else if m.name == fields::EVOLUTION {
            check(ledger.replace(m).is_none(), "duplicate")?;
        } else if m.name.ends_with(".jsonl") {
            inc(&mut extra, "files");
            add(&mut extra, "bytes", m.size as u64);
        }
    }
    let (mut h, mut summary, mut coverage) = (History::new(selected)?, Sha256::new(), json!({}));
    h.max_refs = max_refs.min(MAX_REFS);
    for (group, _) in groups() {
        let members = inputs.entry(group).or_default();
        members.sort_by_key(|(m, k)| (*k != "image", &m.name));
        coverage[group] = scan_group(&mut h, group, members, &mut summary, &mut observer)?;
    }
    let mut report = h.finish();
    if let Some(m) = ledger {
        let (evolution, result) = Evolution::read(m, &h)?;
        h.evolution = Some(evolution);
        report["evolution"] = result;
        inc(&mut report["gaps"], "evolution_review");
        summary.update(canonical(&json!([fields::EVOLUTION, m.size, m.sha256])));
    }
    if truth(&extra) {
        add(
            &mut report["gaps"],
            "unclassified_logs",
            count(&extra, "files"),
        );
    }
    report["history"] = if truth(&report["gaps"]) {
        "DEFER"
    } else {
        "NO_DETECTED_GAPS"
    }
    .into();
    Ok((
        h,
        merge(
            report,
            json!({"format":"legacy-history/2","files":coverage,"other_logs":extra,"sha256":format!("{:x}",summary.finalize()),"activation":"BLOCK","written":0}),
        ),
    ))
}
