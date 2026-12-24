//! 不可变的变更批次、版本沿革与重放验收。
use crate::{Result, check, codec::*};
use serde_json::{Value as V, json};
use std::collections::{BTreeSet, HashMap, HashSet};

#[derive(Clone, Debug)]
pub struct Ledger {
    pub scope: V,
    pub head: String,
    pub commits: Vec<V>,
    index: Index,
}
#[derive(Clone, Debug, Default)]
struct Index {
    items: HashMap<String, V>,
    successor: HashMap<String, String>,
    closed: HashSet<String>,
    archived: HashSet<String>,
    withdrawn: HashSet<String>,
    overrides: Vec<V>,
    defaults: HashMap<String, String>,
    trials: HashMap<String, V>,
    tokens: HashMap<String, usize>,
}
pub fn local_scope() -> V {
    json!({"project":"local","owner":"owner"})
}
pub fn control(p: &str, k: &str) -> bool {
    matches!(
        (p, k),
        ("diary" | "library" | "contacts", "filing" | "schedule")
            | ("diary", "episode" | "event_link")
            | (
                "library",
                "saved_search" | "excerpt" | "bookmark" | "checklist" | "workpoint"
            )
            | (_, "asset" | "attention")
            | (
                "contacts",
                "person" | "relation" | "contact_item" | "experience"
            )
    )
}
fn distinct(list: &[V], limit: usize, valid: impl Fn(&V) -> bool) -> bool {
    list.len() <= limit
        && list.iter().all(valid)
        && list.iter().collect::<HashSet<_>>().len() == list.len()
}
fn id(v: &V) -> bool {
    v.as_str().is_some_and(key)
}
fn num(v: &V, max: f64) -> bool {
    v.as_f64().is_some_and(|x| (0.0..=max).contains(&x))
}
pub fn references(n: &V) -> impl Iterator<Item = &str> {
    n["paths"]
        .as_array()
        .into_iter()
        .flatten()
        .flat_map(|p| p.as_array().into_iter().flatten())
        .chain(n["against"].as_array().into_iter().flatten())
        .filter_map(V::as_str)
}
/// 功能名：补足旧版省略的默认字段。适用条件：记录或元数据对象。
/// 子功能：保留已有值，拒绝未登记字段。不适用条件：不修复类型错误。
fn defaults(v: &mut V, base: V, required: &[&str], code: &'static str) -> Result<()> {
    let m = v.as_object_mut().ok_or(code)?;
    check(
        m.keys()
            .all(|k| base.get(k).is_some() || required.contains(&k.as_str())),
        code,
    )?;
    for (k, val) in base.as_object().unwrap() {
        m.entry(k).or_insert_with(|| val.clone());
    }
    Ok(())
}
/// 功能名：核定单条原件的规范字段。适用条件：新建和重放共用。
/// 子功能：检查时间、出处、标签、路径、成本、试验、控制种类与承诺。不适用条件：不跨条目复核关系。
pub fn normalize_note(n: &mut V) -> Result<()> {
    defaults(
        n,
        json!({"origin":"stated","role":"normal","tags":[],"until":null,"due":null,"paths":[],"against":[],"complete":true,"feeling":{},"cost":{},"trial":null}),
        &[
            "id", "part", "kind", "title", "body", "event", "occurred", "source",
        ],
        "note",
    )?;
    check(
        ["id", "part", "kind", "source"].iter().all(|k| id(&n[*k])),
        "identifier",
    )?;
    check(
        text(&n["title"], 96) && text(&n["body"], 16000) && text(&n["event"], 96),
        "content",
    )?;
    check(
        matches!(
            n["origin"].as_str(),
            Some("observed" | "stated" | "inferred" | "retold" | "imagined")
        ),
        "origin",
    )?;
    check(
        matches!(
            n["role"].as_str(),
            Some("duty" | "personal" | "normal" | "review" | "control")
        ),
        "role",
    )?;
    for k in ["occurred", "until", "due"] {
        if k == "occurred" || !n[k].is_null() {
            n[k] = normalized(n[k].as_str().ok_or("time")?)?.into()
        }
    }
    let occurred = instant(string(&n["occurred"])?)?;
    if let Some(t) = n["until"].as_str() {
        check(instant(t)? > occurred, "time")?
    }
    if let Some(t) = n["due"].as_str() {
        check(n["kind"] == "promise" && instant(t)? >= occurred, "due")?
    }
    check(distinct(array(&n["tags"])?, 20, |v| text(v, 48)), "tags")?;
    let paths = array(&n["paths"])?;
    check(paths.len() <= 16, "paths")?;
    let mut sets = HashSet::new();
    for p in paths {
        let a = array(p)?;
        check(!a.is_empty() && distinct(a, 32, id), "paths")?;
        check(
            sets.insert(a.iter().filter_map(V::as_str).collect::<BTreeSet<_>>()),
            "duplicate_path",
        )?;
    }
    check(
        distinct(array(&n["against"])?, 32, id) && !references(n).any(|k| n["id"] == k),
        "reference",
    )?;
    check(n["complete"].is_boolean(), "metadata")?;
    defaults(
        &mut n["feeling"],
        json!({"deviation":null,"expression":null}),
        &[],
        "feeling",
    )?;
    defaults(
        &mut n["cost"],
        json!({"acquisition":null,"rebuild":null,"verify":null,"chance":null,"maintenance":0}),
        &[],
        "cost",
    )?;
    for name in ["cost", "feeling"] {
        for (k, v) in n[name].as_object().unwrap() {
            check(
                (v.is_null() && k != "maintenance")
                    || num(
                        v,
                        if name == "feeling" || k == "chance" {
                            1.0
                        } else {
                            1e7
                        },
                    ),
                name,
            )?
        }
    }
    let trial = &n["trial"];
    if n["kind"] == "trial" {
        check(
            n["part"] == "diary"
                && n["origin"] == "observed"
                && fields(trial, &["method", "version", "split", "inputs", "passed"])
                && text(&trial["method"], 80)
                && id(&trial["version"])
                && matches!(
                    trial["split"].as_str(),
                    Some("learn" | "check" | "transfer")
                )
                && trial["passed"].is_boolean(),
            "trial",
        )?;
        let inputs = array(&trial["inputs"])?;
        let mut names = HashSet::new();
        check(
            (1..=8).contains(&inputs.len())
                && inputs.iter().all(|a| {
                    a.as_array().is_some_and(|p| {
                        p.len() == 2 && text(&p[0], 48) && p[1].is_boolean() && names.insert(&p[0])
                    })
                }),
            "trial",
        )?;
    } else {
        check(trial.is_null(), "trial")?
    }
    let ctl = control(string(&n["part"])?, string(&n["kind"])?);
    check(
        ctl == (n["role"] == "control")
            && (!ctl
                || (n["origin"] == "stated"
                    && n["complete"] == false
                    && references(n).next().is_none()
                    && array(&n["tags"])?.is_empty()
                    && trial.is_null())),
        "control",
    )?;
    check(
        n["kind"] != "feeling" || !n["until"].is_null(),
        "feeling_end",
    )?;
    check(
        n["kind"] != "promise"
            || (n["role"] == "duty" && n["origin"] == "stated" && n["until"].is_null()),
        "promise",
    )
}
/// 功能名：核对单个动作。适用条件：统一提交入口。
/// 子功能：恢复目标和原话字段并限制临时例外。不适用条件：不推断持有人权限。
fn normalize(c: &mut V) -> Result<()> {
    check(
        fields(c, &["op", "note", "target", "utterance", "subject"]),
        "change_fields",
    )?;
    let op = string(&c["op"])?.to_owned();
    let has_note = matches!(op.as_str(), "add" | "change" | "correct" | "override");
    check(
        has_note || matches!(op.as_str(), "close" | "withdraw" | "archive" | "restore"),
        "action",
    )?;
    check(
        if op == "add" {
            c["target"].is_null()
        } else {
            id(&c["target"])
        },
        "target",
    )?;
    check(has_note != c["note"].is_null(), "note")?;
    if has_note {
        normalize_note(&mut c["note"])?
    }
    let m = c.as_object_mut().unwrap();
    for k in ["target", "note"] {
        m.entry(k).or_insert(V::Null);
    }
    for k in ["subject", "utterance"] {
        if m.get(k).is_some_and(V::is_null) {
            m.remove(k);
        }
    }
    if let Some(v) = c.get("utterance") {
        check(
            !matches!(op.as_str(), "archive" | "restore") && text(v, 4000),
            "utterance",
        )?
    }
    if let Some(v) = c.get("subject") {
        check(
            op == "override"
                && text(v, 48)
                && v.as_str()
                    .is_some_and(|s| s == s.trim() && !s.bytes().any(|b| b < 32)),
            "subject",
        )?
    }
    if op == "override" {
        let n = &c["note"];
        check(
            n["part"] == "contacts"
                && n["kind"] == "preference"
                && n["origin"] == "stated"
                && !n["until"].is_null()
                && n["complete"] == true
                && references(n).next().is_none(),
            "override",
        )?
    }
    Ok(())
}
fn trial_key(n: &V) -> V {
    let t = &n["trial"];
    json!([t["method"], t["version"], t["split"]])
}
fn lineage(a: &V, b: &V) -> bool {
    ["part", "kind", "event"].iter().all(|k| a[*k] == b[*k])
}
impl Index {
    fn ended(&self, k: &str, t: Time) -> Result<bool> {
        Ok(self.closed.contains(k)
            || if let Some(next) = self.successor.get(k) {
                instant(string(&self.items[next]["occurred"])?)? <= t
            } else {
                false
            })
    }
    /// 功能名：校验整批关系。适用条件：只访问先前已通过的版本与本批编号。
    /// 子功能：预检重复、引用、时间、换版、试验来源、例外窗口和归档保护。不适用条件：不部分应用失败批次。
    fn validate(&self, changes: &[V], known: Time) -> Result<()> {
        let mut additions = HashSet::new();
        let mut targets = HashSet::new();
        let mut removed = HashSet::new();
        for c in changes {
            if let Some(k) = c["note"]["id"].as_str() {
                check(
                    additions.insert(k) && !self.items.contains_key(k),
                    "duplicate_id",
                )?
            }
            if let Some(k) = c["target"].as_str() {
                check(targets.insert(k), "duplicate_target")?;
                if c["op"] == "withdraw" {
                    removed.insert(k);
                }
            }
        }
        let mut assignments = HashMap::new();
        let mut exceptions = Vec::<&V>::new();
        for c in changes {
            let n = &c["note"];
            let op = string(&c["op"])?;
            if !n.is_null() {
                check(
                    references(n).all(|k| {
                        (self.items.contains_key(k) || additions.contains(k))
                            && !self.withdrawn.contains(k)
                            && !removed.contains(k)
                    }),
                    "missing_reference",
                )?;
                check(
                    instant(string(&n["occurred"])?)? <= known
                        || (n["origin"] == "stated"
                            && matches!(
                                n["kind"].as_str(),
                                Some("promise" | "preference" | "agreement")
                            )),
                    "future_observation",
                )?;
                if !n["trial"].is_null() {
                    let key = trial_key(n);
                    let source = string(&n["source"])?;
                    check(
                        self.trials.get(source).is_none_or(|k| *k == key)
                            && *assignments.entry(source).or_insert_with(|| key.clone()) == key,
                        "trial_lineage",
                    )?;
                }
            }
            let Some(k) = c["target"].as_str() else {
                continue;
            };
            let old = self
                .items
                .get(k)
                .filter(|_| !self.withdrawn.contains(k))
                .ok_or("missing_target")?;
            let old_time = instant(string(&old["occurred"])?)?;
            match op {
                "correct" | "change" => {
                    check(
                        !self.overrides.iter().any(|a| a["note"]["id"] == k),
                        "override",
                    )?;
                    check(
                        !self.successor.contains_key(k) && !self.closed.contains(k),
                        "stale_target",
                    )?;
                    check(lineage(old, n), "wrong_lineage")?;
                    check(
                        matches!(n["origin"].as_str(), Some("observed" | "stated"))
                            && (array(&old["against"])?.is_empty()
                                || (n["complete"] == true
                                    && n["against"] == old["against"]
                                    && n["paths"] == old["paths"])),
                        "unconfirmed_revision",
                    )?;
                    check(
                        old["trial"].is_null() || old["source"] == n["source"],
                        "trial_lineage",
                    )?;
                    let when = instant(string(&n["occurred"])?)?;
                    check(
                        if op == "correct" {
                            when == old_time
                        } else {
                            when >= old_time
                        },
                        "effective_time",
                    )?;
                    check(!references(n).any(|x| x == k), "self_replacement")?;
                }
                "override" => {
                    let start = instant(string(&n["occurred"])?)?;
                    let end = instant(string(&n["until"])?)?;
                    check(
                        lineage(old, n)
                            && self.defaults.contains_key(k)
                            && old["complete"] == true
                            && references(old).next().is_none()
                            && matches!(old["origin"].as_str(), Some("stated" | "observed"))
                            && !self.archived.contains(k)
                            && !self.ended(k, start)?
                            && start >= old_time
                            && old["until"]
                                .as_str()
                                .is_none_or(|u| instant(u).is_ok_and(|t| end <= t)),
                        "override",
                    )?;
                    for e in self.overrides.iter().chain(exceptions.iter().copied()) {
                        let prev = string(&e["target"])?;
                        let other = &e["note"];
                        let name = string(&other["id"])?;
                        if self.defaults.get(prev) != self.defaults.get(k)
                            || e["subject"] != c["subject"]
                            || [prev, name]
                                .iter()
                                .any(|v| removed.contains(v) || self.withdrawn.contains(*v))
                            || self.ended(prev, start)?
                        {
                            continue;
                        }
                        check(
                            end <= instant(string(&other["occurred"])?)?
                                || start >= instant(string(&other["until"])?)?,
                            "override_overlap",
                        )?;
                    }
                    exceptions.push(c);
                }
                "archive" => check(
                    !self.archived.contains(k)
                        && (old["role"] != "duty" || self.ended(k, known)?),
                    "protected",
                )?,
                "restore" => check(self.archived.contains(k), "not_archived")?,
                "close" => {
                    check(old["kind"] == "promise", "not_promise")?;
                    check(old_time <= known && !self.ended(k, known)?, "not_active")?;
                    let mut cur = k;
                    while let Some(next) = self.successor.get(cur) {
                        check(!targets.contains(next.as_str()), "duplicate_target")?;
                        cur = next;
                    }
                }
                _ => {}
            }
        }
        Ok(())
    }
    /// 功能名：推进已验证的变更。适用条件：完整批次通过语义检查。
    /// 子功能：登记后继、状态与来源索引。不适用条件：不向磁盘发布。
    fn apply(&mut self, changes: &[V]) {
        for c in changes {
            let n = &c["note"];
            let k = c["target"].as_str().unwrap_or_default();
            if let Some(name) = n["id"].as_str() {
                self.items.insert(name.to_owned(), n.clone());
                if !n["trial"].is_null() {
                    self.trials
                        .insert(n["source"].as_str().unwrap().into(), trial_key(n));
                }
                if c["op"] == "override" {
                    self.overrides.push(c.clone());
                    continue;
                }
                if n["part"] == "contacts" && n["kind"] == "preference" {
                    let mut copy = n.clone();
                    copy.as_object_mut().unwrap().remove("id");
                    self.defaults.insert(
                        name.to_owned(),
                        if k.is_empty() {
                            digest(&json!([copy, c["utterance"]]))
                        } else {
                            format!("id-{name}")
                        },
                    );
                }
                if !k.is_empty() {
                    self.successor.insert(k.into(), name.into());
                }
            } else {
                match c["op"].as_str().unwrap() {
                    "archive" => {
                        self.archived.insert(k.into());
                    }
                    "restore" => {
                        self.archived.remove(k);
                    }
                    "withdraw" => {
                        self.withdrawn.insert(k.into());
                    }
                    "close" => {
                        let mut cur = k;
                        loop {
                            self.closed.insert(cur.to_owned());
                            let Some(next) = self.successor.get(cur) else {
                                break;
                            };
                            cur = next;
                        }
                    }
                    _ => {}
                }
            }
        }
    }
}
impl Ledger {
    pub fn new(scope: V) -> Result<Self> {
        check(
            fields(&scope, &["owner", "project"]) && id(&scope["owner"]) && id(&scope["project"]),
            "scope",
        )?;
        Ok(Self {
            head: genesis(&scope),
            scope,
            commits: vec![],
            index: Index::default(),
        })
    }
    pub fn local() -> Self {
        Self::new(local_scope()).unwrap()
    }
    pub fn lookup(&self, token: &str) -> Result<V> {
        check(key(token), "stamp")?;
        Ok(match self.index.tokens.get(token) {
            Some(i) => {
                json!({"status":"committed","revision":i+1,"head":self.commits[*i]["digest"]})
            }
            None => json!({"status":"unknown"}),
        })
    }
    /// 功能名：重建编辑时的原始视图。适用条件：允许重复提交的操作。
    /// 子功能：复用首次请求前的链和时刻。不适用条件：不跳过内容及预期版本检查。
    pub(crate) fn edit_base(
        &self,
        token: Option<&str>,
        at: Time,
    ) -> Result<(std::borrow::Cow<'_, Self>, Time)> {
        if let Some(k) = token
            && let Some(n) = self.lookup(k)?["revision"].as_u64()
        {
            let idx = n as usize - 1;
            let mut previous = Self::new(self.scope.clone())?;
            for b in &self.commits[..idx] {
                previous.replay(b)?
            }
            Ok((
                std::borrow::Cow::Owned(previous),
                instant(string(&self.commits[idx]["known"])?)?,
            ))
        } else {
            Ok((std::borrow::Cow::Borrowed(self), at))
        }
    }
    pub fn includes(&self, h: &str) -> bool {
        genesis(&self.scope) == h || self.commits.iter().any(|c| c["digest"] == h)
    }
    pub fn note(&self, id: &str) -> Option<&V> {
        self.index.items.get(id)
    }
    /// 功能名：提交一组变更。适用条件：可信宿主给定范围、时刻、版本与幂等令牌。
    /// 子功能：核对同令牌内容、版本和时间，验证整批，计算摘要后统一应用。不适用条件：不代替持久层加锁。
    pub fn append(
        &mut self,
        mut changes: Vec<V>,
        expected: &str,
        token: &str,
        known: &str,
    ) -> Result<V> {
        check(key(token), "stamp")?;
        let time = instant(known)?;
        let when = stamp(time);
        check((1..=4096).contains(&changes.len()), "changes")?;
        for c in &mut changes {
            normalize(c)?
        }
        let ids: Vec<_> = changes
            .iter()
            .filter_map(|c| c["note"]["id"].as_str())
            .collect();
        if let Some(i) = self.index.tokens.get(token) {
            let prior = &self.commits[*i];
            check(
                canonical(&prior["changes"]) == canonical(&V::Array(changes.clone())),
                "token_conflict",
            )?;
            return Ok(json!({"revision":i+1,"digest":prior["digest"],"duplicate":true,"ids":ids}));
        }
        check(self.head == expected, "stale_snapshot")?;
        if let Some(last) = self.commits.last() {
            check(
                instant(string(&last["known"])?)? <= time,
                "clock_regression",
            )?
        }
        self.index.validate(&changes, time)?;
        let h = digest(&json!([self.head, token, when, changes]));
        let receipt =
            json!({"digest":h,"revision":self.commits.len()+1,"ids":ids,"duplicate":false});
        self.index.apply(&changes);
        self.index.tokens.insert(token.into(), self.commits.len());
        self.commits
            .push(json!({"token":token,"known":when,"changes":changes,"digest":h}));
        self.head = h;
        Ok(receipt)
    }
    /// 功能名：逐批重放。适用条件：已从可信选定的目录读取完整变更。
    /// 子功能：重算所有规范字段和链式摘要，对比原始提交。不适用条件：不信任存储的预计算索引。
    pub(crate) fn replay(&mut self, batch: &V) -> Result<()> {
        let token = string(&batch["token"])?;
        check(!self.index.tokens.contains_key(token), "integrity")?;
        let old = self.head.clone();
        self.append(
            array(&batch["changes"])?.clone(),
            &old,
            token,
            string(&batch["known"])?,
        )?;
        check(
            canonical(self.commits.last().unwrap()) == canonical(batch),
            "integrity",
        )
    }
}

impl Ledger {
    /// 功能名：输出旧格式完整档案用于比对。适用条件：已验证的内存历史。
    /// 子功能：按规范顺序编码并补换行。不适用条件：不自动降级文件库。
    pub fn dump(&self) -> String {
        canonical(
            &json!({"format":"lingshu/1","head":self.head,"scope":self.scope,"commits":self.commits}),
        ) + "\n"
    }
    /// 功能名：比较两个范围相同的账本。适用条件：两个账本均已通过重放。
    /// 子功能：核对共同前缀、分支与撤回差集。不适用条件：不合并历史。
    pub fn compare(&self, other: &Self) -> Result<V> {
        check(self.scope == other.scope, "scope")?;
        let common = self
            .commits
            .iter()
            .zip(&other.commits)
            .take_while(|(a, b)| a["digest"] == b["digest"])
            .count();
        let a = &self.commits[common..];
        let b = &other.commits[common..];
        let relation = match (a.is_empty(), b.is_empty()) {
            (true, true) => "same",
            (true, false) => "extends",
            (false, true) => "older",
            _ => "diverged",
        };
        let tokens = |s: &[V]| s.iter().map(|v| v["token"].clone()).collect::<HashSet<_>>();
        let withdrawn = |s: &[V]| {
            s.iter()
                .flat_map(|v| v["changes"].as_array().unwrap())
                .filter(|c| c["op"] == "withdraw")
                .map(|c| c["target"].clone())
                .collect::<HashSet<_>>()
        };
        Ok(
            json!({"relation":relation,"common_revisions":common,"current_only":a.len(),"candidate_only":b.len(),"competing_tokens":tokens(a).intersection(&tokens(b)).count(),"unmatched_withdrawals":withdrawn(a).symmetric_difference(&withdrawn(b)).count()}),
        )
    }
}

impl Ledger {
    /// 功能名：列出已宣布但未发生的约定。适用条件：联系人排期可用。
    /// 子功能：按获知和撤回状态重建索引，核对提前终止。不适用条件：不返回未来正文。
    pub(crate) fn scheduled(&self, now: Time) -> Result<Vec<V>> {
        let mut index = Index::default();
        for b in &self.commits {
            let c = array(&b["changes"])?;
            if instant(string(&b["known"])?)? <= now {
                index.apply(c)
            } else {
                for change in c {
                    if matches!(
                        change["op"].as_str(),
                        Some("archive" | "restore" | "withdraw")
                    ) {
                        index.apply(std::slice::from_ref(change))
                    }
                }
            }
        }
        let mut out = vec![];
        for (k, n) in &index.items {
            if n["part"] != "contacts"
                || !matches!(n["kind"].as_str(), Some("promise" | "agreement"))
            {
                continue;
            }
            let occurred = instant(string(&n["occurred"])?)?;
            if occurred <= now
                || index.archived.contains(k)
                || index.withdrawn.contains(k)
                || index.ended(k, occurred)?
            {
                continue;
            }
            let mut item = json!({});
            for f in ["id", "kind", "title", "event", "occurred", "due", "until"] {
                item[f] = n[f].clone()
            }
            out.push(item);
        }
        Ok(out)
    }
}
