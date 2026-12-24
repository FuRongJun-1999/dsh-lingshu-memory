//! 事项内的价值分级与完整依据组合选择。只处理已经通过读取检查的原件。
use crate::{
    codec::{Time, canonical, val},
    heat::{self, Recent},
    view::{Deviation, View},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Grade {
    priority: u8,
    reason: &'static str,
}

impl Grade {
    pub(crate) fn name(&self) -> &'static str {
        ["unknown", "routine", "useful", "high", "critical"][self.priority as usize]
    }
}

fn tagged(note: &V, tag: &str) -> bool {
    note["tags"]
        .as_array()
        .is_some_and(|tags| tags.iter().any(|t| t == tag))
}

fn essential(note: &V) -> bool {
    note["role"] == "duty" || tagged(note, "生存关键")
}

fn grade(note: &V, novelty: Option<f64>, reuse: usize, critical: bool) -> Grade {
    let acquisition = note["cost"]["acquisition"].as_f64();
    let rebuild = note["cost"]["rebuild"].as_f64();
    let (priority, reason) = if critical {
        (
            4,
            if essential(note) {
                "critical"
            } else {
                "critical_dependency"
            },
        )
    } else if tagged(note, "重要") {
        (3, "marked")
    } else if rebuild.is_some_and(|x| x >= 60.) {
        (3, "rebuild")
    } else if reuse != 0 {
        (if reuse >= 2 { 3 } else { 2 }, "reuse")
    } else if rebuild.is_some_and(|x| x >= 15.) {
        (2, "rebuild")
    } else if acquisition.is_some_and(|x| x >= 60.) {
        (2, "acquisition")
    } else if novelty.is_some_and(|x| x >= 0.8) {
        (2, "novelty")
    } else if novelty.is_none() && rebuild.is_none() && acquisition.is_none() {
        (0, "unknown")
    } else {
        (1, "routine")
    };
    Grade { priority, reason }
}

/// 仅供同一个宿主串行使用。二字索引属于这个范围，不写入工作台或账本。
#[derive(Default)]
pub(crate) struct Routing {
    pub(crate) recent: Recent,
    pub(crate) window: crate::turns::Window,
    pub(crate) cache: ValueCache,
}

#[derive(Default)]
pub(crate) struct ValueCache {
    scope: V,
    event: String,
    parts: Vec<String>,
    prefix: Vec<(V, Option<f64>)>,
    streams: HashMap<(String, String, String), Deviation>,
    grades: HashMap<String, Grade>,
    current: bool,
}

impl ValueCache {
    pub(crate) fn invalidate(&mut self) {
        self.current = false;
    }

    /// 功能名：增量评分。适用条件：时间窗重新投影后先标记失效。
    /// 子功能：对比整个可读前缀，纯追加只计算新原件的双字，返回本轮计算条数。不适用条件：不以编号或长度代替原件核对。
    fn evaluate(&mut self, v: &View, event: &str) -> usize {
        let same = self.scope == v.scope && self.event == event && self.parts == v.parts;
        if same && self.current {
            return 0;
        }
        let ready = v.event_ids(event);
        let rows = v
            .rows
            .iter()
            .filter(|r| ready.contains(r.id()))
            .collect::<Vec<_>>();
        if !same
            || rows.len() < self.prefix.len()
            || self
                .prefix
                .iter()
                .zip(&rows)
                .any(|((note, _), r)| *note != r.note)
        {
            *self = Self {
                scope: v.scope.clone(),
                event: event.into(),
                parts: v.parts.clone(),
                ..Self::default()
            };
        }
        let start = self.prefix.len();
        for r in &rows[start..] {
            let n = &r.note;
            let group = (
                val(&n["part"]).to_owned(),
                val(&n["kind"]).to_owned(),
                val(&n["origin"]).to_owned(),
            );
            let d = self
                .streams
                .entry(group)
                .or_default()
                .measure(val(&n["body"]));
            self.prefix
                .push((n.clone(), (!d.cold).then_some(d.novelty)));
        }
        if start < rows.len() {
            if rows.iter().any(|r| !r.root()) {
                self.dependencies(v, &rows, &ready);
            } else {
                for (r, (_, novelty)) in rows.iter().zip(&self.prefix).skip(start) {
                    self.grades.insert(
                        r.id().to_owned(),
                        grade(&r.note, *novelty, 0, essential(&r.note)),
                    );
                }
            }
        }
        self.current = true;
        rows.len() - start
    }

    /// 功能名：重算依赖关系。适用条件：可读序列中出现派生项。
    /// 子功能：用不同来源统计复用，只有可读路径共有的前提继承关键等级。不适用条件：不衡量事实可信度。
    fn dependencies(&mut self, v: &View, rows: &[&crate::view::Row], ready: &crate::view::Keys) {
        let mut users = HashMap::<&str, HashSet<&str>>::new();
        let mut required = HashMap::new();
        let mut critical = HashSet::new();
        for r in rows {
            let n = &r.note;
            if essential(n) {
                critical.insert(r.id());
            }
            if r.root() {
                continue;
            }
            let mut common: Option<HashSet<&str>> = None;
            for path in n["paths"].as_array().unwrap() {
                let deps = path.as_array().unwrap();
                if !deps.iter().all(|dep| ready.contains(val(dep))) {
                    continue;
                }
                let keys = deps.iter().map(val).collect::<HashSet<_>>();
                for &dep in &keys {
                    if v.row(dep)
                        .is_ok_and(|row| row.note["source"] != n["source"])
                    {
                        users.entry(dep).or_default().insert(val(&n["source"]));
                    }
                }
                if let Some(set) = &mut common {
                    set.retain(|k| keys.contains(k));
                } else {
                    common = Some(keys);
                }
            }
            if let Some(set) = common {
                required.insert(r.id(), set);
            }
        }
        let mut pending = critical.iter().copied().collect::<VecDeque<_>>();
        while let Some(k) = pending.pop_front() {
            for &dep in required.get(k).into_iter().flatten() {
                if critical.insert(dep) {
                    pending.push_back(dep);
                }
            }
        }
        self.grades = rows
            .iter()
            .zip(&self.prefix)
            .map(|(r, (_, novelty))| {
                let count = users.get(r.id()).map_or(0, HashSet::len);
                (
                    r.id().to_owned(),
                    grade(&r.note, *novelty, count, critical.contains(r.id())),
                )
            })
            .collect();
    }
}

pub(crate) fn assess(v: &View, event: &str) -> HashMap<String, Grade> {
    let mut cache = ValueCache::default();
    cache.evaluate(v, event);
    cache.grades
}

pub(crate) type Candidate = (usize, String, Vec<V>);

pub(crate) struct Route<'a> {
    view: &'a View,
    recent: &'a Recent,
    grades: &'a HashMap<String, Grade>,
    levels: BTreeMap<String, f64>,
}

impl<'a> Route<'a> {
    pub(crate) fn new(
        view: &'a View,
        event: &str,
        recent: &'a Recent,
        cache: &'a mut ValueCache,
        now: Time,
    ) -> Self {
        cache.evaluate(view, event);
        Self {
            view,
            recent,
            grades: &cache.grades,
            levels: recent.levels(now),
        }
    }

    fn temperature(&self, id: &str) -> Option<f64> {
        if self.levels.is_empty() {
            return None;
        }
        let token = self.recent.token(id);
        self.levels.get(token.as_deref().unwrap_or(id)).copied()
    }

    pub(crate) fn order(&self, id: &str) -> (u8, f64) {
        self.grades.get(id).map_or((0, 0.), |g| {
            (g.priority.max(1), self.temperature(id).unwrap_or_default())
        })
    }

    fn describe(&self, id: &str, hint: bool) -> V {
        let Some(g) = self.grades.get(id) else {
            return json!({"eligibility":"recheck"});
        };
        let heat = self
            .temperature(id)
            .map_or_else(|| json!(0), |n| json!(heat::round(n)));
        let mut info = json!({"grade":g.name(),"reason":g.reason,"heat":heat,
            "eligibility":if hint { "hint" } else { "readable" }});
        if !hint {
            info["belief"] = self.view.row(id).unwrap().card["belief"].clone();
        }
        info
    }

    /// 功能名：补充调阅说明。适用条件：标题或完整证据已经选定。
    /// 子功能：按现有位置解释，超出剩余预算时整段省略。不适用条件：不展示落选对象。
    pub(crate) fn explain(&self, packet: &mut V, hints: &[&str], limit: usize) {
        let info = if !hints.is_empty() {
            hints.iter().map(|id| self.describe(id, true)).collect()
        } else {
            packet["results"]
                .as_array()
                .unwrap()
                .iter()
                .map(|result| {
                    result["id"]
                        .as_str()
                        .map_or(V::Null, |id| self.describe(id, false))
                })
                .collect()
        };
        packet["routing"] = V::Array(info);
        if canonical(packet).len() > limit {
            packet.as_object_mut().unwrap().remove("routing");
        }
    }

    /// 功能名：预算内选择完整证据组合。适用条件：至多六个查证目标，基础包已预留各项状态。
    /// 子功能：先保关键原件，再比答复项数、等级和热度，同分保留原序。不适用条件：不拆分依据，不处理多解。
    pub(crate) fn choose(&self, candidates: &mut Vec<Candidate>, packet: &V, limit: usize) {
        let n = candidates.len();
        if n < 2 {
            return;
        }
        let base = canonical(packet).len();
        let mut widths = HashMap::new();
        let mut extra = Vec::with_capacity(n);
        for (i, id, rows) in candidates.iter() {
            for row in rows {
                widths
                    .entry(val(&row["id"]))
                    .or_insert_with(|| canonical(row).len() + 1);
            }
            let item = &packet["results"][*i];
            let mut found = item.clone();
            found["status"] = "found".into();
            found["id"] = id.clone().into();
            extra.push(canonical(&found).len() - canonical(item).len());
        }
        // 首个查询占最高位，同样多的命中按原始查询次序优先。
        let bit = |i: usize| 1usize << (n - 1 - i);
        let mut best = None;
        let mut picked = 0;
        for mask in (1..1usize << n).rev() {
            let mut used = base;
            let mut sources = HashSet::new();
            let mut targets = HashSet::new();
            let mut counts = [0; 5];
            let mut heat = 0.;
            for (i, (_, id, rows)) in candidates.iter().enumerate() {
                if mask & bit(i) == 0 {
                    continue;
                }
                used += extra[i];
                for key in rows.iter().map(|row| val(&row["id"])) {
                    if sources.insert(key) {
                        used += widths[key];
                    }
                }
                if targets.insert(id) {
                    let (priority, level) = self.order(id);
                    counts[priority as usize] += 1;
                    heat += level;
                }
            }
            // 第一条依据无需前置逗号。
            if used - 1 > limit {
                continue;
            }
            if mask.count_ones() as usize == n {
                return;
            }
            let score = (counts[4], mask.count_ones(), counts[3], counts[2], heat);
            if best.is_none_or(|old| score > old) {
                best = Some(score);
                picked = mask;
            }
        }
        let mut i = 0;
        candidates.retain(|_| {
            let keep = picked & bit(i) != 0;
            i += 1;
            keep
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Ledger, instant, local_scope};

    const START: &str = "2026-05-01T12:00:00+00:00";
    fn add(id: &str, event: &str) -> V {
        json!({"op":"add","note":{"id":id,"title":id,"part":"library","kind":"claim",
            "body":format!("值班约定 {id}"),"event":event,"source":id,"occurred":START}})
    }

    /// 功能名：检查五维增量。适用条件：同一批可读原件的重复访问、纯追加及前提撤回。
    /// 子功能：按实际处理条数对照全量分级，核对新依赖对既有资料的传播。不适用条件：不把运行时间当作工作量。
    #[test]
    fn verified_prefix_and_dependency_refresh() {
        let mut log = Ledger::new(local_scope()).unwrap();
        let mut cache = ValueCache::default();
        let mut important = add("c", "画室");
        important["note"]["paths"] = json!([["a"]]);
        important["note"]["tags"] = json!(["生存关键"]);
        let now = instant(START).unwrap();
        for (index, (changes, count)) in [
            (vec![add("a", "画室"), add("b", "画室")], 2),
            (vec![], 0),
            (vec![add("u", "外部")], 0),
            (vec![important], 1),
            (vec![json!({"op":"withdraw","target":"a"})], 1),
        ]
        .into_iter()
        .enumerate()
        {
            if !changes.is_empty() {
                log.append(
                    changes,
                    &log.head.clone(),
                    &format!("change-{index}"),
                    START,
                )
                .unwrap();
                cache.invalidate();
            }
            let view = View::build(&log, now, now, None, &["library".into()]).unwrap();
            assert_eq!(cache.evaluate(&view, "画室"), count);
            assert_eq!(cache.grades, assess(&view, "画室"));
            if index == 3 {
                assert_eq!(cache.grades["a"].reason, "critical_dependency");
            }
        }
        assert_eq!(cache.grades.len(), 1);
        assert!(cache.grades.contains_key("b"));
    }

    /// 功能名：核对有效期及回拨。适用条件：版本不变的同一读取过程。
    /// 子功能：跨越截止点后过期，回查先前时刻时重新取得资格。不适用条件：不复用上一次读取的授权。
    #[test]
    fn projection_rechecks_time_and_rollback() {
        let mut log = Ledger::new(local_scope()).unwrap();
        let mut entry = add("a", "画室");
        let end = "2026-05-01T12:05:00+00:00";
        entry["note"]["until"] = end.into();
        log.append(vec![entry], &log.head.clone(), "t", START)
            .unwrap();
        let mut state = Routing::default();
        let args = json!({"event":"画室","queries":["a"]});
        for (at, status) in [
            (START, "found"),
            (START, "found"),
            (end, "unknown"),
            (START, "found"),
        ] {
            let result = crate::project::recall_with_recent(
                &log,
                &["library".into()],
                &args,
                instant(at).unwrap(),
                None,
                Some(&mut state),
            )
            .unwrap();
            assert_eq!(result["results"][0]["status"], status);
        }
    }
}
