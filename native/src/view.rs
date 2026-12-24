//! 双时间投影、依赖闭包、争议与原文可读性。
use crate::{Ledger, Result, check, codec::*};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};
pub type Keys = BTreeSet<String>;
#[derive(Clone, Debug)]
pub struct Row {
    pub note: V,
    pub card: V,
    pub utterance: V,
    pub learned: V,
}
impl Row {
    pub fn id(&self) -> &str {
        self.note["id"].as_str().unwrap()
    }
    pub fn live(&self) -> bool {
        self.card["state"] == "live"
    }
    pub fn active(&self) -> bool {
        self.live() && self.card["archived"] == false
    }
    pub fn readable(&self) -> bool {
        self.card["readable"] == true
    }
    pub fn root(&self) -> bool {
        self.card["archive_only"] == false
            && self.note["paths"].as_array().is_some_and(Vec::is_empty)
            && self.confirmed()
    }
    pub(crate) fn challenged(&self) -> bool {
        self.card["objections"]
            .as_array()
            .is_some_and(|items| !items.is_empty())
    }
    pub(crate) fn confirmed(&self) -> bool {
        self.note["kind"] != "hypothesis"
            && matches!(self.note["origin"].as_str(), Some("stated" | "observed"))
    }
    pub(crate) fn origin_key(&self) -> String {
        let mut n = self.note.clone();
        n.as_object_mut().unwrap().remove("id");
        digest(&json!([
            self.card["override_of"],
            self.card["subject"],
            self.card["prior"],
            self.utterance,
            n
        ]))
    }
}
#[derive(Clone)]
pub struct View {
    pub scope: V,
    pub parts: Vec<String>,
    pub rows: Vec<Row>,
    pub controls: Vec<Row>,
    pub at: Time,
    pub known: Time,
    pub head: String,
    pub indices: HashMap<String, usize>,
    pub ready: Keys,
    pub disputes: BTreeMap<String, Keys>,
}
pub use crate::session::has_kind as supported;
fn archive(n: &V) -> bool {
    let source = n["source"].as_str().unwrap_or("");
    let name = n["id"].as_str().unwrap_or("");
    let hex = |s: &str| {
        s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    };
    source
        .strip_prefix("legacy-")
        .is_some_and(|s| s.len() == 64 && hex(s))
        || name
            .strip_prefix("legacy-")
            .and_then(|s| s.split_once("-node-"))
            .is_some_and(|(s, k)| {
                s.len() == 24
                    && hex(s)
                    && (1..=16).contains(&k.len())
                    && !k.starts_with('0')
                    && k.bytes().all(|b| b.is_ascii_digit())
            })
}
/// 功能名：按双时间重建历史。适用条件：已核验的个人账本和查询时点。
/// 子功能：撤回和归档贯穿历史，换版、到期与例外受时点约束。不适用条件：不把未来承诺当成已发生。
fn project(log: &Ledger, at: Time, known: Time, subject: Option<&str>) -> Result<Vec<Row>> {
    let (mut hidden, mut archived, mut replaced, mut closed) = (
        HashSet::new(),
        HashSet::new(),
        HashSet::new(),
        HashSet::new(),
    );
    let mut successors = HashMap::new();
    let mut rows = vec![];
    let mut defaults = HashMap::new();
    let mut active = HashMap::new();
    for (i, b) in log.commits.iter().enumerate() {
        let when = instant(string(&b["known"])?)?;
        for c in array(&b["changes"])? {
            let op = string(&c["op"])?;
            let k = c["target"].as_str().unwrap_or("");
            match op {
                "withdraw" => {
                    hidden.insert(k);
                }
                "archive" => {
                    archived.insert(k);
                }
                "restore" => {
                    archived.remove(k);
                }
                _ => {}
            }
            if when > known {
                continue;
            }
            if op == "close" && when <= at {
                let mut cur = k;
                loop {
                    closed.insert(cur);
                    if let Some(&next) = successors.get(cur) {
                        cur = next
                    } else {
                        break;
                    }
                }
            }
            let n = &c["note"];
            if n.is_null() {
                continue;
            }
            let id = string(&n["id"])?;
            let over = op == "override";
            if !over && !k.is_empty() {
                successors.insert(k, id);
            }
            let occurred = instant(string(&n["occurred"])?)?;
            if occurred > at {
                continue;
            }
            if !over && !k.is_empty() {
                replaced.insert(k);
            }
            let mut card = json!({"time":stamp(occurred.with_timezone(at.offset())),"known":stamp(when.with_timezone(at.offset())),"revision":i+1,"archive_only":archive(n),"score":null,"prior":if over{V::Null}else{c["target"].clone()},"override_of":if over{c["target"].clone()}else{V::Null},"subject":c["subject"]});
            for f in [
                "id", "part", "kind", "title", "event", "source", "role", "origin", "tags",
                "complete",
            ] {
                card[f] = n[f].clone()
            }
            for f in ["due", "until"] {
                card[f] = if let Some(t) = n[f].as_str() {
                    stamp(instant(t)?.with_timezone(at.offset())).into()
                } else {
                    V::Null
                }
            }
            let row = Row {
                note: n.clone(),
                card,
                utterance: c["utterance"].clone(),
                learned: b["known"].clone(),
            };
            if !over && n["part"] == "contacts" && n["kind"] == "preference" {
                defaults.insert(
                    id.to_owned(),
                    if k.is_empty() {
                        row.origin_key()
                    } else {
                        format!("id-{id}")
                    },
                );
            }
            rows.push(row)
        }
    }
    for r in &rows {
        if let Some(k) = r.card["override_of"].as_str() {
            let group = defaults.get(k).ok_or("override")?;
            let s = r.card["subject"].as_str();
            if !hidden.contains(r.id())
                && !hidden.contains(k)
                && !replaced.contains(k)
                && at < instant(string(&r.note["until"])?)?
                && (s.is_none() || s == subject)
                && (s.is_some() || !active.contains_key(group))
            {
                active.insert(group.clone(), r.id().to_string());
            }
        }
    }
    rows.retain(|r| {
        !hidden.contains(r.id())
            && !r.card["override_of"]
                .as_str()
                .is_some_and(|k| hidden.contains(k))
    });
    for r in &mut rows {
        let id = r.id();
        let over = r.card["override_of"].as_str();
        let state = if replaced.contains(id) {
            "superseded"
        } else if closed.contains(id) {
            "closed"
        } else if r.note["until"]
            .as_str()
            .is_some_and(|t| instant(t).is_ok_and(|end| end <= at))
        {
            "expired"
        } else if defaults.get(id).is_some_and(|x| active.contains_key(x)) {
            "overridden"
        } else if over.is_some_and(|k| replaced.contains(k)) {
            "superseded"
        } else if over.is_some_and(|k| {
            defaults
                .get(k)
                .and_then(|x| active.get(x))
                .is_none_or(|n| n != id)
        }) {
            "conditional"
        } else {
            "live"
        };
        let old = archived.contains(id);
        r.card["archived"] = old.into();
        r.card["state"] = state.into();
        if r.card["prior"].as_str().is_some_and(|k| hidden.contains(k)) {
            r.card["prior"] = V::Null;
            r.utterance = V::Null
        }
    }
    Ok(rows)
}
/// 功能名：从有根依据推导可达集合。适用条件：输入均为同一快照的候选。
/// 子功能：按每组剩余前提计数，任一完整路径可入队。不适用条件：无根循环不会产生依据。
pub fn closure<'a>(rows: impl Iterator<Item = &'a Row>) -> Keys {
    prove(rows, None)
}
pub fn prove<'a>(
    rows: impl Iterator<Item = &'a Row>,
    mut evidence: Option<&mut Vec<(String, V)>>,
) -> Keys {
    let mut queue = VecDeque::new();
    let mut links: HashMap<&str, Vec<usize>> = HashMap::new();
    let mut groups = vec![];
    for r in rows {
        if r.card["archive_only"] == true {
            continue;
        }
        if r.root() {
            queue.push_back(r.id())
        }
        for p in r.note["paths"].as_array().unwrap() {
            let a = p.as_array().unwrap();
            let pos = groups.len();
            groups.push((r.id(), a.len(), p));
            for key in a {
                links.entry(key.as_str().unwrap()).or_default().push(pos)
            }
        }
    }
    let mut result = Keys::new();
    let mut seen = HashSet::new();
    while let Some(k) = queue.pop_front() {
        if !result.insert(k.into()) {
            continue;
        }
        if let Some(entries) = links.get(k) {
            for &i in entries {
                groups[i].1 -= 1;
                if groups[i].1 == 0 {
                    if let Some(out) = &mut evidence
                        && seen.insert(groups[i].0)
                    {
                        out.push((groups[i].0.into(), groups[i].2.clone()));
                    }
                    queue.push_back(groups[i].0)
                }
            }
        }
    }
    result
}
fn disputes(rows: &[Row], votes: &BTreeMap<String, Keys>) -> BTreeMap<String, Keys> {
    let live: HashSet<_> = rows.iter().filter(|r| r.live()).map(Row::id).collect();
    let mut links: BTreeMap<String, Keys> = BTreeMap::new();
    for (k, v) in votes {
        if live.contains(k.as_str()) {
            for alt in v {
                links.entry(k.clone()).or_default().insert(alt.clone());
                links.entry(alt.clone()).or_default().insert(k.clone());
            }
        }
    }
    if links.is_empty() {
        return links;
    }
    let origins: HashMap<_, _> = rows
        .iter()
        .filter(|r| r.root() && links.contains_key(r.id()))
        .map(|r| (r.origin_key(), r.id()))
        .collect();
    for r in rows.iter().filter(|r| r.live() && r.root()) {
        if let Some(&k) = origins.get(&r.origin_key()) {
            links.entry(k.into()).or_default().insert(r.id().into());
            links.entry(r.id().into()).or_default().insert(k.into());
        }
    }
    let mut groups = BTreeMap::new();
    for k in links.keys() {
        if !groups.contains_key(k) {
            let mut set = Keys::new();
            let mut queue = vec![k];
            while let Some(x) = queue.pop() {
                if set.insert(x.clone()) {
                    queue.extend(&links[x])
                }
            }
            for x in &set {
                groups.insert(x.clone(), set.clone());
            }
        }
    }
    groups
}
impl View {
    /// 功能名：建立个人库可见视图。适用条件：当前部件、事实截止、获知截止和可选偏好对象均明确。
    /// 子功能：全范围检查反证，再按部件计算支持、可用与可读三组闭包。不适用条件：不授予受管账户读取权限。
    pub fn build(
        log: &Ledger,
        at: Time,
        known: Time,
        subject: Option<&str>,
        parts: &[String],
    ) -> Result<Self> {
        Self::build_for(log, at, known, subject, parts, supported)
    }
    pub(crate) fn build_for(
        log: &Ledger,
        at: Time,
        known: Time,
        subject: Option<&str>,
        parts: &[String],
        supported: impl Fn(&str, &str) -> bool,
    ) -> Result<Self> {
        let (mut controls, mut rows): (Vec<_>, Vec<_>) = project(log, at, known, subject)?
            .into_iter()
            .partition(|r| r.note["role"] == "control");
        let active = |r: &Row| {
            parts.iter().any(|s| r.note["part"] == *s)
                && supported(
                    r.note["part"].as_str().unwrap(),
                    r.note["kind"].as_str().unwrap(),
                )
        };
        let facts = closure(
            rows.iter()
                .filter(|r| r.live() && r.confirmed() && r.note["complete"] == true),
        );
        let mut votes: BTreeMap<String, Keys> = BTreeMap::new();
        for r in rows.iter().filter(|r| facts.contains(r.id())) {
            for target in array(&r.note["against"])? {
                votes
                    .entry(string(target)?.into())
                    .or_default()
                    .insert(r.id().into());
            }
        }
        let disputes = disputes(&rows, &votes);
        rows.retain(active);
        controls.retain(active);
        let indices = rows
            .iter()
            .enumerate()
            .map(|(i, r)| (r.id().to_owned(), i))
            .collect::<HashMap<_, _>>();
        let positive = closure(rows.iter().filter(|r| r.live()));
        let ready = closure(rows.iter().filter(|r| {
            r.live()
                && r.confirmed()
                && r.note["complete"] == true
                && !disputes.contains_key(r.id())
        }));
        let readable = closure(rows.iter().filter(|r| r.active() && ready.contains(r.id())));
        let public = |k: &V| {
            if k.as_str().is_some_and(|x| indices.contains_key(x)) {
                k.clone()
            } else {
                V::Null
            }
        };
        for r in &mut rows {
            let k = r.id().to_owned();
            let n = &r.note;
            let objections = votes.get(&k).filter(|_| r.live());
            let pos = positive.contains(&k);
            let belief = match (pos, objections.is_some()) {
                (true, true) => "conflict",
                (false, true) => "refuted",
                (true, false) => "supported",
                _ => "unknown",
            };
            let usage = if !r.live() {
                r.card["state"].clone()
            } else if n["complete"] == false {
                json!("incomplete")
            } else if ready.contains(&k) {
                json!("ready")
            } else if r.card["archive_only"] == true || objections.is_some() || pos {
                json!("review")
            } else {
                json!("missing")
            };
            let mut paths = Vec::new();
            if r.live() {
                for p in array(&n["paths"])? {
                    let a = array(p)?;
                    let all = |set: &Keys| a.iter().all(|v| set.contains(v.as_str().unwrap()));
                    let state = if !all(&positive) {
                        "missing"
                    } else if !all(&ready) {
                        "challenged"
                    } else {
                        "clear"
                    };
                    paths.push(json!({"refs":a.iter().map(public).collect::<Vec<_>>(),"state":state,"readable":state=="clear"&&all(&readable)}))
                }
            }
            let can = n["part"] == "contacts"
                && n["kind"] == "preference"
                && r.card["override_of"].is_null()
                && r.root()
                && n["complete"] == true
                && array(&n["against"])?.is_empty()
                && r.card["archived"] == false
                && matches!(r.card["state"].as_str(), Some("live" | "overridden"));
            for f in ["prior", "override_of"] {
                r.card[f] = public(&r.card[f]);
            }
            r.card["objections"] = json!(
                objections
                    .into_iter()
                    .flatten()
                    .map(|k| public(&json!(k)))
                    .collect::<Vec<_>>()
            );
            r.card["against"] = json!(
                array(&n["against"])?
                    .iter()
                    .map(public)
                    .filter(|k| !k.is_null())
                    .collect::<Vec<_>>()
            );
            r.card["paths"] = paths.into();
            r.card["can_override"] = can.into();
            r.card["use"] = usage;
            r.card["belief"] = belief.into();
            r.card["readable"] = readable.contains(&k).into();
        }
        score(&mut rows);
        Ok(Self {
            scope: log.scope.clone(),
            parts: parts.to_vec(),
            rows,
            controls,
            at,
            known,
            head: log.head.clone(),
            indices,
            ready,
            disputes,
        })
    }
    pub fn subjects(&self, phrase: &str) -> BTreeSet<&str> {
        self.rows
            .iter()
            .filter(|r| r.card["state"] == "conditional")
            .filter_map(|r| r.card["subject"].as_str())
            .filter(|s| phrase.contains(*s))
            .collect()
    }
    pub fn event_ids(&self, event: &str) -> Keys {
        closure(
            self.rows
                .iter()
                .filter(|r| r.readable() && r.note["event"] == event),
        )
    }
    pub fn row(&self, id: &str) -> Result<&Row> {
        self.indices
            .get(id)
            .map(|i| &self.rows[*i])
            .ok_or("missing_target")
    }
    pub fn cards(&self) -> Vec<&V> {
        self.rows.iter().rev().map(|r| &r.card).collect()
    }
    /// 功能名：试算遗忘影响。适用条件：仅指定当前生效记录。
    /// 子功能：重求剩余依据的可达集合并计算受影响角色、净分钟与印象区间。不适用条件：不改写任何原文。
    pub fn segment(&self, ids: &[String]) -> Result<V> {
        let mut set = Keys::new();
        let mut keys = Vec::new();
        let mut goals = Keys::new();
        let mut acq = Some(0.0);
        let mut minutes = 0.0;
        let mut scores = vec![];
        for k in ids {
            if !set.insert(k.clone()) {
                continue;
            }
            let r = self.row(k).map_err(|_| "outside_view")?;
            check(r.live(), "outside_view")?;
            keys.push(k);
            if r.note["kind"] == "goal" {
                goals.insert(k.clone());
            }
            minutes -= r.note["cost"]["maintenance"].as_f64().unwrap_or_default();
            acq = acq
                .zip(r.note["cost"]["acquisition"].as_f64())
                .map(|(a, b)| a + b);
            if let Some(low) = r.card["score"]["low"].as_f64() {
                scores.push((k, low, r.card["score"]["high"].as_f64().unwrap()))
            }
        }
        let kept = closure(self.rows.iter().filter(|r| {
            self.ready.contains(r.id()) && (!set.contains(r.id()) || goals.contains(r.id()))
        }));
        let lost: Keys = self.ready.difference(&kept).cloned().collect();
        let mut unpriced = vec![];
        for k in &lost {
            let n = &self.row(k)?.note;
            if n["kind"] == "goal" {
                let c = &n["cost"];
                match (
                    c["chance"].as_f64(),
                    c["rebuild"].as_f64(),
                    c["verify"].as_f64(),
                ) {
                    (Some(p), Some(a), Some(b)) => minutes += p * (a - b),
                    _ => unpriced.push(k),
                }
            }
        }
        let roles = |role: &str| {
            lost.union(&set)
                .filter(|k| self.row(k).is_ok_and(|r| r.note["role"] == role))
                .collect::<Vec<_>>()
        };
        let low = scores.iter().map(|x| x.1).fold(0., f64::max);
        let high = scores.iter().map(|x| x.2).fold(0., f64::max);
        let strongest = scores
            .iter()
            .filter(|x| x.2 >= low)
            .map(|x| x.0)
            .collect::<Vec<_>>();
        Ok(
            json!({"keys":keys,"strongest":strongest,"peak":(!scores.is_empty()).then_some([low,high]),"impact":{"lost":lost,"goal_cards":goals,"duties":roles("duty"),"keepsakes":roles("personal"),"checks":roles("review"),"minutes":round6(minutes),"acquisition":acq.filter(|_|!ids.is_empty()).map(round6),"unpriced":unpriced}}),
        )
    }
    pub fn group(&self, event: Option<&str>, day: Option<&str>) -> Result<V> {
        let ids = self
            .rows
            .iter()
            .filter(|r| {
                r.live()
                    && event.is_none_or(|e| r.note["event"] == e)
                    && day.is_none_or(|d| r.card["time"].as_str().unwrap().starts_with(d))
            })
            .map(|r| r.id().into())
            .collect::<Vec<_>>();
        self.segment(&ids)
    }
}
fn round6(n: f64) -> f64 {
    (n * 1e6).round_ties_even() / 1e6
}
#[derive(Default)]
pub(crate) struct Deviation {
    index: HashMap<String, Vec<usize>>,
    count: usize,
}

pub(crate) struct Impression {
    pub novelty: f64,
    pub cold: bool,
    previous: Option<usize>,
    shared: usize,
    total: usize,
}

impl Deviation {
    /// 功能名：逐条计算同类前文的新颖度。适用条件：一条按历史顺序输入的可见消息流。
    /// 子功能：相邻双字去重，重合并列时取最近一次。不适用条件：不跨流合并或推断语义。
    pub(crate) fn measure(&mut self, body: &str) -> Impression {
        let chars = body
            .chars()
            .filter(|c| !c.is_whitespace() && !matches!(c, '\u{1c}'..='\u{1f}'))
            .collect::<Vec<_>>();
        let mut grams = chars
            .windows(chars.len().clamp(1, 2))
            .map(|s| s.iter().collect::<String>())
            .collect::<HashSet<_>>();
        if grams.is_empty() {
            grams.insert(String::new());
        }
        let mut count = HashMap::<usize, usize>::new();
        for g in &grams {
            let entries = self.index.entry(g.clone()).or_default();
            for &pos in entries.iter() {
                *count.entry(pos).or_default() += 1
            }
            entries.push(self.count)
        }
        let (best, prev) = count
            .into_iter()
            .map(|(i, n)| (n, i))
            .max()
            .unwrap_or_default();
        self.count += 1;
        Impression {
            novelty: (grams.len() - best) as f64 / grams.len() as f64,
            cold: self.count == 1,
            previous: (best > 0).then_some(prev),
            shared: best,
            total: grams.len(),
        }
    }
}

/// 功能名：估算陈述类消息的新颖度。适用条件：历史顺序的日记卡片。
/// 子功能：复用同类前文的倒排统计，按原权重组合偏差。不适用条件：不从外在表达推断感受。
fn score(rows: &mut [Row]) {
    let mut stream = Deviation::default();
    let mut seq = Vec::<String>::new();
    for r in rows.iter_mut().filter(|r| {
        r.note["part"] == "diary" && r.note["kind"] == "message" && r.note["origin"] == "stated"
    }) {
        let impression = stream.measure(val(&r.note["body"]));
        let novelty = impression.novelty;
        let dev = &r.note["feeling"]["deviation"];
        let low = novelty * 0.7 + (1. - 0.7) * dev.as_f64().unwrap_or_default();
        let high = if dev.is_null() {
            novelty * 0.7 + (1. - 0.7)
        } else {
            low
        };
        if r.live() {
            r.card["score"] = json!({"novelty":novelty,"previous":impression.previous.and_then(|i|seq.get(i)),"cold":impression.cold,"shared":impression.shared,"total":impression.total,"low":round6(low*100.),"high":round6(high*100.),"deviation":dev})
        }
        seq.push(r.id().to_string())
    }
}

impl View {
    /// 功能名：查询证据链的本地门槛。适用条件：可见的原件和核对时刻。
    /// 子功能：核对本地候选、同一事件的可达来源与历史时点。不适用条件：未接核验服务不得返回已核验。
    pub fn trust(&self, r: &Row, now: Time) -> V {
        let n = &r.note;
        let why = if !r.live() {
            r.card["state"].as_str().unwrap()
        } else if !r.active() {
            "archived"
        } else if r.card["archive_only"] == true {
            "excerpt"
        } else if self.disputes.contains_key(r.id()) {
            "disputed"
        } else if n["complete"] != true {
            "incomplete"
        } else if !r.confirmed() {
            "indirect"
        } else if !r.readable() {
            "basis"
        } else if !closure(
            self.rows
                .iter()
                .filter(|x| x.readable() && x.note["event"] == n["event"]),
        )
        .contains(r.id())
        {
            "outside"
        } else {
            "eligible"
        };
        json!({"local":why,"status":if why!="eligible"{"blocked"}else if self.at!=now||self.known!=now{"historical"}else{"offline"}})
    }
}

impl View {
    /// 功能名：求交付前要核对的原件。适用条件：当前筛选后已经选定命中及复核组。
    /// 子功能：追溯编目卡、直接来源、反证、例外和前版并去重。不适用条件：不扩大到未获知或停用范围。
    pub fn required_originals(&self, ids: &Keys) -> Result<Keys> {
        check(
            ids.iter().all(|k| self.indices.contains_key(k)),
            "selection",
        )?;
        let mut remaining = ids.iter().map(String::as_str).collect::<Vec<_>>();
        let mut required = Keys::new();
        let mut groups = HashSet::new();
        while let Some(id) = remaining.pop() {
            if required.contains(id) {
                continue;
            }
            let Ok(row) = self.row(id) else { continue };
            required.insert(id.into());
            remaining.extend(crate::ledger::references(&row.note));
            if let Some(group) = self.disputes.get(id)
                && groups.insert(group)
            {
                remaining.extend(group.iter().map(String::as_str));
            }
            for k in ["prior", "override_of"] {
                if let Some(value) = row.card[k].as_str() {
                    remaining.push(value)
                }
            }
            remaining.extend(array(&row.card["objections"])?.iter().filter_map(V::as_str));
        }
        for r in &self.controls {
            if r.note["kind"] == "filing" && r.active() && required.contains(val(&r.note["event"]))
            {
                required.insert(r.id().into());
            }
        }
        Ok(required)
    }
}
