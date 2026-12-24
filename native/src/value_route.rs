//! 事项内的价值分级与完整依据组合选择。只处理已经通过读取检查的原件。
use crate::{
    codec::{Time, canonical, val},
    heat::{self, Recent},
    view::{Deviation, View},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};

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

/// 功能名：按事项评估当前原件。适用条件：部件、时刻与读取范围已经固定。
/// 子功能：用不同来源统计复用，只有全部可读路径共有的前提继承关键等级。不适用条件：不衡量事实可信度。
pub(crate) fn assess<'a>(v: &'a View, event: &str) -> HashMap<&'a str, Grade> {
    let ready = v.event_ids(event);
    let mut streams = HashMap::<_, Deviation>::new();
    let mut measurements = vec![];
    let mut users = HashMap::<&str, HashSet<&str>>::new();
    let mut required = HashMap::new();
    let mut critical = HashSet::new();
    for r in v.rows.iter().filter(|r| ready.contains(r.id())) {
        let n = &r.note;
        let group = (val(&n["part"]), val(&n["kind"]), val(&n["origin"]));
        let d = streams.entry(group).or_default().measure(val(&n["body"]));
        measurements.push((r, (!d.cold).then_some(d.novelty)));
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
    measurements
        .into_iter()
        .map(|(r, novelty)| {
            let count = users.get(r.id()).map_or(0, HashSet::len);
            (
                r.id(),
                grade(&r.note, novelty, count, critical.contains(r.id())),
            )
        })
        .collect()
}

pub(crate) type Candidate = (usize, String, Vec<V>);

pub(crate) struct Route<'a> {
    view: &'a View,
    grades: HashMap<&'a str, Grade>,
    levels: BTreeMap<String, f64>,
}

impl<'a> Route<'a> {
    pub(crate) fn new(view: &'a View, event: &str, recent: &Recent, now: Time) -> Self {
        Self {
            view,
            grades: assess(view, event),
            levels: recent.levels(now),
        }
    }

    pub(crate) fn order(&self, id: &str) -> (u8, f64) {
        self.grades.get(id).map_or((0, 0.), |g| {
            (
                g.priority.max(1),
                self.levels.get(id).copied().unwrap_or_default(),
            )
        })
    }

    fn describe(&self, id: &str, hint: bool) -> V {
        let Some(g) = self.grades.get(id) else {
            return json!({"eligibility":"recheck"});
        };
        let heat = self
            .levels
            .get(id)
            .map_or_else(|| json!(0), |n| json!(heat::round(*n)));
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
