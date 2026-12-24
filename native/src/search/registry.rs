//! 仅由可信宿主显式登记静态读取器，资料内容不能指示程序加载插件。
use super::*;
use crate::{
    Journal, Ledger,
    reading::{Budget, Plan, Slot},
};
use std::sync::Arc;
#[derive(Clone, Copy)]
pub struct Horizon<'a> {
    pub at: Time,
    pub known: Time,
    pub subject: Option<&'a str>,
}
impl Horizon<'_> {
    pub fn at(t: Time) -> Self {
        Self {
            at: t,
            known: t,
            subject: None,
        }
    }
}
#[derive(Clone, Debug)]
pub struct Proposal {
    pub id: String,
    pub score: f64,
    pub candidate_only: bool,
}
impl Proposal {
    pub fn new(id: impl Into<String>, score: f64) -> Self {
        Self {
            id: id.into(),
            score,
            candidate_only: false,
        }
    }
}
pub type Ranker = Arc<dyn Fn(&str, &[V], Time) -> Result<Vec<Proposal>> + Send + Sync>;
fn lexical(phrase: &str, docs: &[V], at: Time) -> Result<Vec<Proposal>> {
    let q = clean(phrase);
    let grams = tokens(&q);
    let mut out = vec![];
    for d in docs {
        let labels = [&d["title"], &d["event"]]
            .into_iter()
            .chain(array(&d["tags"])?)
            .chain([&d["subject"]])
            .filter_map(V::as_str)
            .map(clean)
            .collect::<Vec<_>>();
        let body = clean(string(&d["body"])?);
        let score = if q.is_empty() {
            1.
        } else if labels.contains(&q) {
            6.
        } else if labels.iter().any(|l| l.contains(&q)) {
            5.
        } else if body.contains(&q) {
            4.
        } else {
            let words = tokens(&format!("{} {body}", labels.join(" ")));
            let common = grams.intersection(&words).count();
            if common == 0 || common * 5 < grams.len() * 2 {
                continue;
            }
            3. * common as f64 / grams.len() as f64
        };
        out.push(Proposal::new(string(&d["id"])?, score + age_bonus(d, at)?));
    }
    Ok(out)
}
pub fn hybrid(
    semantic: impl Fn(&str, &[V]) -> Result<Vec<String>> + Send + Sync + 'static,
) -> Ranker {
    hybrid_with(semantic, Arc::new(lexical))
}
pub fn hybrid_with(
    semantic: impl Fn(&str, &[V]) -> Result<Vec<String>> + Send + Sync + 'static,
    base: Ranker,
) -> Ranker {
    Arc::new(move |phrase, docs, at| {
        let mut native = base(phrase, docs, at)?;
        native.sort_by(|a, b| b.score.total_cmp(&a.score));
        let ids = docs.iter().map(|v| val(&v["id"])).collect::<HashSet<_>>();
        let mut weights = BTreeMap::new();
        for (i, mut m) in native.into_iter().enumerate() {
            m.score = 0.4 / (9 + i) as f64;
            check(
                ids.contains(m.id.as_str()) && weights.insert(m.id.clone(), m).is_none(),
                "proposal",
            )?;
        }
        let mut used = HashSet::new();
        for (i, k) in semantic(phrase, docs)?.into_iter().enumerate() {
            check(
                ids.contains(k.as_str()) && used.insert(k.clone()),
                "semantic_ids",
            )?;
            weights
                .entry(k.clone())
                .or_insert_with(|| Proposal::new(k, 0.))
                .score += 0.6 / (9 + i) as f64;
        }
        Ok(weights.into_values().collect())
    })
}
#[derive(Clone)]
pub struct Shelf {
    pub api: u32,
    pub part: String,
    pub label: String,
    pub kinds: Vec<String>,
    pub kind_labels: Vec<(String, String)>,
    pub ranker: Option<Ranker>,
    pub review_ranker: Option<Ranker>,
    pub builtin_review: bool,
}
impl Shelf {
    pub fn new(part: &str, label: &str, kinds: &[&str]) -> Self {
        Self {
            api: 1,
            part: part.into(),
            label: label.into(),
            kinds: kinds.iter().map(|k| (*k).into()).collect(),
            kind_labels: vec![],
            ranker: Some(Arc::new(lexical)),
            review_ranker: None,
            builtin_review: false,
        }
    }
    pub(super) fn propose<'a>(
        &self,
        q: &Query,
        rows: &[&'a Row],
        at: Time,
        review: bool,
    ) -> Result<Vec<Hit<'a>>> {
        let callback = if review {
            &self.review_ranker
        } else {
            &self.ranker
        };
        let Some(rank_fn) = callback else {
            return Ok(rank(rows, q.phrase, q.mode, at));
        };
        let docs = rows.iter().map(|r| document(r)).collect::<Vec<_>>();
        let ids = rows.iter().map(|&r| (r.id(), r)).collect::<HashMap<_, _>>();
        let results = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            rank_fn(q.phrase, &docs, at)
        }))
        .map_err(|_| "proposal")??;
        check(results.len() <= rows.len(), "proposal")?;
        let mut seen = HashSet::new();
        let mut out = vec![];
        for m in results {
            let row = ids.get(m.id.as_str()).ok_or("proposal")?;
            check(
                key(&m.id) && seen.insert(m.id) && (0.0..=1e7).contains(&m.score),
                "proposal",
            )?;
            out.push(Hit {
                r: row,
                score: m.score,
                candidate: m.candidate_only,
            })
        }
        Ok(out)
    }
}
#[derive(Clone)]
pub struct Registry {
    readers: Vec<Shelf>,
    enabled: Vec<String>,
    pub paused: bool,
}
impl Registry {
    pub fn builtins() -> Self {
        let readers = crate::session::BUILTINS
            .iter()
            .map(|(p, label, kinds)| {
                let mut shelf = Shelf::new(p, label, kinds);
                shelf.ranker = None;
                shelf.builtin_review = true;
                shelf
            })
            .collect();
        Self::new(readers).expect("内部读取器没有通过校验")
    }
    pub fn new(readers: Vec<Shelf>) -> Result<Self> {
        check(readers.len() <= 32, "plugin")?;
        let mut enabled = vec![];
        for r in &readers {
            check(
                r.api == 1
                    && key(&r.part)
                    && r.part != "group"
                    && text(&json!(r.label), 40)
                    && (1..=32).contains(&r.kinds.len())
                    && r.kinds.iter().all(|k| key(k))
                    && r.kinds.iter().collect::<HashSet<_>>().len() == r.kinds.len(),
                "plugin",
            )?;
            let mut kinds = HashSet::new();
            check(
                r.kind_labels
                    .iter()
                    .all(|(k, v)| r.kinds.contains(k) && text(&json!(v), 40) && kinds.insert(k)),
                "plugin_labels",
            )?;
            check(!enabled.contains(&r.part), "duplicate_part")?;
            enabled.push(r.part.clone());
        }
        Ok(Self {
            readers,
            enabled,
            paused: false,
        })
    }
    pub fn reader(&self, name: &str) -> Option<&Shelf> {
        self.readers.iter().find(|r| r.part == name)
    }
    pub fn parts(&self) -> &[String] {
        &self.enabled
    }
    pub fn replace(&self, reader: Shelf) -> Result<Self> {
        let pos = self
            .enabled
            .iter()
            .position(|p| *p == reader.part)
            .ok_or("unknown_part")?;
        let mut readers = self.readers.clone();
        readers[pos] = reader;
        let mut out = Self::new(readers)?;
        out.paused = self.paused;
        Ok(out)
    }
    pub fn subset(&self, names: &[&str]) -> Result<Self> {
        check(
            names.len() <= 32 && names.iter().collect::<HashSet<_>>().len() == names.len(),
            "unknown_part",
        )?;
        let mut out = Self::new(
            names
                .iter()
                .map(|k| self.reader(k).cloned().ok_or("unknown_part"))
                .collect::<Result<Vec<_>>>()?,
        )?;
        out.paused = self.paused;
        Ok(out)
    }
    fn supports(&self, part: &str, kind: &str) -> bool {
        self.reader(part)
            .is_some_and(|r| r.kinds.iter().any(|k| k == kind))
    }
    pub fn snapshot(&self, log: &Ledger, h: Horizon) -> Result<View> {
        check(!self.paused, "paused")?;
        check(h.subject.is_none_or(|s| short(&json!(s), 48)), "subject")?;
        View::build_for(log, h.at, h.known, h.subject, &self.enabled, |p, k| {
            self.supports(p, k)
        })
    }
    /// 功能名：受信任的宿主扩展提交。适用条件：登记部件与账本范围均已固定。
    /// 子功能：核对目标、引用与新增种类，使用同一提交和幂等入口。不适用条件：不按原文加载任意代码。
    pub fn submit(
        &self,
        store: &Journal,
        changes: Vec<V>,
        expected: &str,
        token: &str,
        known: &str,
    ) -> Result<V> {
        check(!self.paused, "paused")?;
        let supported = |n: &V| self.supports(val(&n["part"]), val(&n["kind"]));
        let mut refs = Keys::new();
        let mut targets = Keys::new();
        let mut added = Keys::new();
        for c in &changes {
            if let Some(id) = c["target"].as_str() {
                targets.insert(id.into());
            }
            let n = &c["note"];
            if !n.is_null() {
                check(supported(n), "unsupported_kind")?;
                added.insert(string(&n["id"])?.into());
                refs.extend(crate::ledger::references(n).map(str::to_owned));
            }
        }
        if !targets.is_empty() || !refs.is_subset(&added) {
            let log = store.read()?;
            let allowed = |id: &String| log.note(id).is_some_and(supported);
            check(targets.iter().all(allowed), "missing_target")?;
            check(refs.difference(&added).all(allowed), "missing_reference")?;
        }
        store.write(changes, expected, token, known)
    }
    pub fn search(&self, store: &Journal, part: &str, q: Query, h: Horizon) -> Result<V> {
        q.validate()?;
        check(key(part), "query")?;
        if self.paused {
            return Ok(blank("paused"));
        }
        if q.limit == 0 || q.bytes == 0 {
            return Ok(blank("budget"));
        }
        let Some(shelf) = self.reader(part) else {
            return Ok(blank("unavailable"));
        };
        let log = store.read()?;
        let mut v = self.snapshot(&log, h)?;
        if h.subject.is_none() {
            let names = v.subjects(q.phrase);
            if names.len() > 1 {
                return Ok(blank("review"));
            }
            if let Some(name) = names.first() {
                v = self.snapshot(
                    &log,
                    Horizon {
                        subject: Some(name),
                        ..h
                    },
                )?
            }
        }
        let result = q.project(&v, part, None, Some(shelf), false)?;
        check(store.read()?.head == log.head, "stale_snapshot")?;
        Ok(result)
    }
    pub fn bundle(
        &self,
        store: &Journal,
        plan: &Plan,
        budget: Budget,
        q: Query,
        h: Horizon,
        expected: Option<&str>,
    ) -> Result<V> {
        q.validate()?;
        check(!q.inspect, "owner_only")?;
        let mut view = None;
        let (mut left, mut limit) = (q.bytes, q.limit);
        let result = plan.read(&self.enabled, budget, |slot| {
            if self.paused {
                return Ok(blank("paused"));
            }
            let Some(shelf) = self.reader(&slot.part) else {
                return Ok(blank("unavailable"));
            };
            if left == 0 || limit == 0 {
                return Ok(blank("budget"));
            }
            if view.is_none() {
                let log = store.read()?;
                check(expected.is_none_or(|k| k == log.head), "stale_snapshot")?;
                view = Some(self.snapshot(&log, h)?);
            }
            let v = view.as_ref().ok_or("scope")?;
            check(store.read()?.head == v.head, "stale_snapshot")?;
            let result = search_slot(
                v,
                slot,
                Some(shelf),
                Query {
                    limit: 1,
                    bytes: left,
                    ..q
                },
            )?;
            check(store.read()?.head == v.head, "stale_snapshot")?;
            left -= result["bytes_used"].as_u64().ok_or("budget")? as usize;
            limit -= array(&result["hits"])?.len();
            Ok(result)
        })?;
        Ok(result)
    }
}
pub(crate) fn search_slot(v: &View, slot: &Slot, shelf: Option<&Shelf>, q: Query) -> Result<V> {
    let eligible = slot.same_event.then(|| v.event_ids(q.phrase));
    let within = v
        .rows
        .iter()
        .filter(|r| {
            r.readable()
                && eligible.as_ref().is_none_or(|g| g.contains(r.id()))
                && q.within.is_none_or(|g| g.contains(r.id()))
                && slot.accepts(&r.note, q.phrase)
        })
        .map(|r| r.id().to_owned())
        .collect::<Keys>();
    Query {
        within: Some(&within),
        ..q
    }
    .project(v, &slot.part, None, shelf, true)
}
