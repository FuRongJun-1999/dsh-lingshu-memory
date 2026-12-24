//! 逐目录核对按会话与按日形成的分区。只比较原始行和预览摘要，不把重复预览当作事实。
use super::*;
use readiness::Screening;

pub(super) const DEFAULT: [usize; 3] = [1_250_000, 500_000, 500_000];
const SIDES: [&str; 2] = ["sessions", "days"];
type Mark = [u8; 32];
type Refs = BTreeMap<Mark, u64>;
fn hash(data: impl AsRef<[u8]>) -> Mark {
    Sha256::digest(data).into()
}
struct Side {
    stats: V,
    refs: Refs,
    pairs: BTreeMap<(Mark, Mark), u64>,
}
impl Side {
    fn new() -> Self {
        Self {
            stats: json!({}),
            refs: Refs::new(),
            pairs: BTreeMap::new(),
        }
    }
    fn record(&mut self, raw: &[u8], limits: [usize; 3]) {
        let c = &mut self.stats;
        let Ok(row) = strict_json(raw) else {
            inc(c, "invalid");
            return;
        };
        if !exact(
            &row,
            &[
                "aliases", "day", "id", "layer", "preview", "session", "t", "tags",
            ],
        ) || !["day", "layer", "preview", "session"]
            .iter()
            .all(|k| row[k].is_string())
            || !row["aliases"].is_array()
            || !row["tags"].is_array()
            || !row["t"].is_number()
        {
            inc(c, "other_shape");
            return;
        }
        inc(c, "preview_rows");
        let blank = !nonblank(&row["preview"]);
        if blank {
            inc(c, "blank_preview");
        }
        if !short(&row["id"], 256) {
            inc(c, "missing_id");
            return;
        }
        let k = hash(val(&row["id"]));
        if self.refs.len() >= limits[1] && !self.refs.contains_key(&k) {
            inc(c, "reference_limit");
            return;
        }
        *self.refs.entry(k).or_default() += 1;
        if blank || count(c, "pair_limit") > 0 {
            return;
        }
        let pair = (k, hash(val(&row["preview"])));
        if self.pairs.len() >= limits[2] && !self.pairs.contains_key(&pair) {
            inc(c, "pair_limit");
            self.pairs.clear();
        } else {
            *self.pairs.entry(pair).or_default() += 1;
        }
    }
}
fn compare(
    group: &[Vec<&Member>; 2],
    sides: &mut [Side; 2],
    limits: [usize; 3],
) -> Result<&'static str> {
    let mut delta = BTreeMap::<Mark, i64>::new();
    let (mut complete, mut lines) = (true, 0usize);
    for (i, side) in sides.iter_mut().enumerate() {
        for m in &group[i] {
            inc(&mut side.stats, "files");
            add(&mut side.stats, "bytes", m.size as u64);
            m.lines(CHUNK, |n, raw| {
                inc(&mut side.stats, "lines");
                lines += 1;
                let Some(raw) = raw else {
                    inc(&mut side.stats, "oversize");
                    complete = false;
                    return Ok(());
                };
                side.record(
                    if n == 1 {
                        raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw)
                    } else {
                        raw
                    },
                    limits,
                );
                if complete {
                    let mark = hash(raw);
                    let value =
                        delta.get(&mark).copied().unwrap_or(0) + if i == 0 { 1 } else { -1 };
                    if value == 0 {
                        delta.remove(&mark);
                    } else if delta.len() >= limits[0] && !delta.contains_key(&mark) {
                        inc(&mut side.stats, "difference_limit");
                        complete = false;
                        delta.clear();
                    } else {
                        delta.insert(mark, value);
                    }
                }
                Ok(())
            })?;
        }
    }
    if !complete {
        return Ok("indeterminate");
    }
    for &n in delta.values() {
        add(
            &mut sides[usize::from(n < 0)].stats,
            "unmatched_lines",
            n.unsigned_abs(),
        );
    }
    Ok(if group.iter().any(Vec::is_empty) {
        "one_sided"
    } else if lines == 0 {
        "empty"
    } else if delta.is_empty() {
        "same_line_multiset"
    } else {
        "different"
    })
}
fn overlap(graph: &Network, s: &Screening, refs: [&Refs; 2]) -> V {
    let mut pools = BTreeMap::from([
        (
            "candidate",
            graph.nodes.keys().map(hash).collect::<BTreeSet<_>>(),
        ),
        ("identity", s.identity_ids.iter().map(hash).collect()),
        ("trash", BTreeSet::new()),
        ("other_history", BTreeSet::new()),
    ]);
    for (layer, items) in &s.retained.by_layer {
        pools
            .get_mut(if layer == "trash" {
                "trash"
            } else {
                "other_history"
            })
            .unwrap()
            .extend(items.keys().map(hash));
    }
    let mut hits = json!({});
    for (side, keys) in SIDES.into_iter().zip(refs) {
        for (&kind, pool) in &pools {
            hits[side][kind] = keys.keys().filter(|k| pool.contains(*k)).count().into();
        }
        hits[side]["also_in_trash"] = keys
            .keys()
            .filter(|k| pools["candidate"].contains(*k) && pools["trash"].contains(*k))
            .count()
            .into();
        hits[side]["unresolved"] = keys
            .keys()
            .filter(|k| !pools.values().any(|p| p.contains(*k)))
            .count()
            .into();
    }
    json!({"archive_header_defer":s.retained.deferred(),"matched_ids":hits})
}
fn variants(sides: &[Side; 2], graph: &Network, inspection: &Screening) -> V {
    if sides
        .iter()
        .any(|s| count(&s.stats, "reference_limit") + count(&s.stats, "pair_limit") > 0)
    {
        return "INDETERMINATE".into();
    }
    let mut counts = json!({});
    let mut vars = [Refs::new(), Refs::new()];
    for (i, s) in sides.iter().enumerate() {
        let keys = &mut vars[i];
        for (id, _) in s.pairs.keys() {
            *keys.entry(*id).or_default() += 1;
        }
        let n = keys.len();
        keys.retain(|_, n| *n > 1);
        let rows = s.pairs.values().sum::<u64>();
        counts[SIDES[i]] = json!({"counted_rows":rows,"excluded_rows":count(&s.stats,"lines")-rows,"distinct_ids":n,
            "distinct_pairs":s.pairs.len(),"variant_ids":keys.len(),"extra_texts":s.pairs.len()-n});
    }
    json!({"format":"preview-variants/1","sides":counts,"variant_references":overlap(graph,inspection,[&vars[0],&vars[1]])})
}
pub(super) fn report(
    files: &[Member],
    graph: &Network,
    inspection: &Screening,
    limits: [usize; 3],
) -> Result<V> {
    let mut groups = BTreeMap::<&str, [Vec<&Member>; 2]>::new();
    for m in files {
        if category(&m.name) != "other_log" {
            continue;
        }
        let Some((folder, _)) = m.name.rsplit_once('/') else {
            continue;
        };
        let (root, k) = folder.rsplit_once('/').unwrap_or(("", folder));
        if let Some(i) = SIDES.iter().position(|s| *s == k) {
            groups.entry(root).or_default()[i].push(m);
        }
    }
    let mut sides = [Side::new(), Side::new()];
    let mut states = json!({});
    for g in groups.values() {
        inc(&mut states, compare(g, &mut sides, limits)?);
    }
    let mut result = json!({"groups":groups.len(),"line_comparison":states,"disposition":"DEFER"});
    if !groups.is_empty() {
        result["preview_variants"] = variants(&sides, graph, inspection);
        if sides
            .iter()
            .any(|s| count(&s.stats, "reference_limit") != 0)
        {
            result["references"] = "INDETERMINATE".into();
        } else {
            for s in &mut sides {
                s.stats["distinct_ids"] = s.refs.len().into();
                s.stats["repeated_ids"] = s.refs.values().filter(|n| **n > 1).count().into();
            }
            result["references"] = overlap(graph, inspection, [&sides[0].refs, &sides[1].refs]);
        }
    }
    for (k, s) in SIDES.into_iter().zip(sides) {
        result["sides"][k] = s.stats;
    }
    Ok(result)
}
