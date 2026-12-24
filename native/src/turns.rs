//! 按明确授权的通道生成建议，不从消息推断授权。

use crate::{
    Journal, Ledger, Result, check,
    codec::*,
    planner::Board,
    reading::number,
    search::clean,
    signals::{self, Lexicon, Signals},
    verification,
    view::{Keys, View},
    zones::Zone,
};
use chrono::{Duration, NaiveDate};
use serde::Serialize;
use serde_json::{Value as V, json};
use std::{
    borrow::Cow,
    collections::{BTreeMap, HashMap, HashSet, VecDeque},
};
use uuid::Uuid;
pub(crate) mod index;
mod routes;
use index::TopicIndex;

#[derive(Clone, Debug, Serialize)]
pub struct Cost {
    pub max_input_bytes: usize,
    pub max_changes: usize,
    pub input_bytes: usize,
    pub reads: usize,
    pub projected: usize,
    pub reused: bool,
}
impl Cost {
    pub fn new(input: usize, changes: usize) -> Result<Self> {
        check(input <= 64 * 1024 * 1024 && changes <= 1048576, "budget")?;
        Ok(Self {
            max_input_bytes: input,
            max_changes: changes,
            input_bytes: 0,
            reads: 0,
            projected: 0,
            reused: false,
        })
    }
    pub fn from_request(a: &V) -> Result<Self> {
        Self::new(
            number(
                a.get("max_input_bytes").unwrap_or(&json!(8388608)),
                67108864,
            )?,
            number(a.get("max_changes").unwrap_or(&json!(8192)), 1048576)?,
        )
    }
    pub fn reserve(&mut self, n: usize) -> Result<()> {
        check(n <= self.max_input_bytes - self.input_bytes, "input_budget")?;
        self.input_bytes += n;
        Ok(())
    }
}

/// 数据源按轮读取并在交付前复验。修订提示只可用于跳过不相关消息。
pub trait Source {
    fn scope(&self) -> &V;
    fn active(&self) -> Result<()> {
        Ok(())
    }
    fn hint(&self) -> Result<Option<String>> {
        Ok(None)
    }
    fn available(&self) -> bool {
        true
    }
    fn load(&self, cost: &mut Cost) -> Result<Cow<'_, Ledger>>;
    fn full(&self) -> Result<Cow<'_, Ledger>> {
        self.load(&mut Cost::new(67108864, 1048576)?)
    }
}
impl Source for Ledger {
    fn scope(&self) -> &V {
        &self.scope
    }
    fn hint(&self) -> Result<Option<String>> {
        Ok(Some(self.head.clone()))
    }
    fn load(&self, _: &mut Cost) -> Result<Cow<'_, Ledger>> {
        Ok(Cow::Borrowed(self))
    }
}
impl Source for Journal {
    fn full(&self) -> Result<Cow<'_, Ledger>> {
        self.read().map(Cow::Owned)
    }
    fn scope(&self) -> &V {
        self.scope()
    }
    fn hint(&self) -> Result<Option<String>> {
        self.hint().map(Some)
    }
    fn load(&self, cost: &mut Cost) -> Result<Cow<'_, Ledger>> {
        self.read_bounded(cost).map(Cow::Owned)
    }
}

pub trait Permission {
    fn authorize(&mut self, scope: &V, request: &V, parts: &[String]) -> bool;
    fn permit(&mut self, request: &V, channel: &str, refs: &[String]) -> bool;
    fn metered(&self) -> bool {
        false
    }
    fn count_tokens(&mut self, _: &str) -> Result<usize> {
        Err("meter")
    }
}

/// 持有人的显式本地调用。宿主接入需另外实现授权策略。
pub struct Owner<'a> {
    pub scope: &'a V,
    pub parts: &'a [String],
}
impl Permission for Owner<'_> {
    fn authorize(&mut self, scope: &V, _: &V, parts: &[String]) -> bool {
        self.scope == scope && self.parts == parts
    }
    fn permit(&mut self, request: &V, channel: &str, refs: &[String]) -> bool {
        !refs.is_empty()
            && request["channels"]
                .as_array()
                .is_some_and(|a| a.iter().any(|s| s == channel))
    }
}

struct Policy {
    scope: V,
    parts: Vec<String>,
    request: V,
    event: String,
    channels: Keys,
    related: Vec<String>,
    topics: Vec<String>,
    subject: Option<String>,
    discover: bool,
    lex: Lexicon,
    zone: Option<Zone>,
    plan: Zone,
    max_bytes: usize,
    max_candidates: usize,
    max_tokens: Option<usize>,
    limits: Cost,
}
impl Policy {
    fn new(
        scope: &V,
        parts: &[String],
        a: &V,
        named: bool,
        max_tokens: Option<usize>,
    ) -> Result<Self> {
        check(a.is_object(), "fields")?;
        for k in ["channels", "related", "topics", "seen", "aliases"] {
            check(a.get(k).is_none_or(V::is_array), "sequence")?
        }
        let empty = json!([]);
        let aliases = array(a.get("aliases").unwrap_or(&empty))?
            .iter()
            .map(|pair| {
                check(pair.is_array(), "sequence")?;
                check(
                    array(pair)?.len() == 2 && pair[0].is_string() && pair[1].is_string(),
                    "aliases",
                )?;
                Ok((val(&pair[0]), val(&pair[1])))
            })
            .collect::<Result<Vec<_>>>()?;
        let zone = a
            .get("zone")
            .map(|z| Zone::parse(val(z), named))
            .transpose()?;
        let plan = Zone::parse(a.get("plan_zone").map_or("+08:00", val), named)?;
        check(text(&a["event"], 96), "scope")?;
        let event = val(&a["event"]).to_owned();
        let channels = strings(&a["channels"], 3, |s| {
            matches!(val(s), "work" | "calendar" | "association")
        })
        .map_err(|_| "channels")?
        .into_iter()
        .collect();
        let discover = boolean(a, "discover", false).map_err(|_| "selection")?;
        check(
            a["subject"].is_null()
                || text(&a["subject"], 48)
                    && a["subject"]
                        .as_str()
                        .is_some_and(|s| s == s.trim() && !s.bytes().any(|c| c < 32)),
            "subject",
        )?;
        let subject = a["subject"].as_str().map(str::to_owned);
        let topics = strings(a.get("topics").unwrap_or(&empty), 16, |s| {
            text(s, 96) && clean(val(s)).chars().count() >= 2
        })
        .map_err(|_| "selection")?;
        let related = strings(a.get("related").unwrap_or(&empty), 16, |s| {
            text(s, 96) && s != &event
        })
        .map_err(|_| "selection")?;
        let lex = Lexicon::new(&aliases)?;
        let max_bytes = number(a.get("max_bytes").unwrap_or(&json!(8192)), 262144)?;
        let max_candidates = number(a.get("max_candidates").unwrap_or(&json!(128)), 4096)?;
        check(max_tokens.is_none_or(|n| n <= 262144), "budget")?;
        Ok(Self {
            scope: scope.clone(),
            parts: parts.to_vec(),
            request: a.clone(),
            event,
            channels,
            subject,
            related,
            topics,
            discover,
            lex,
            zone,
            plan,
            max_bytes,
            max_candidates,
            max_tokens,
            limits: Cost::from_request(a)?,
        })
    }
    fn date(&self, at: Time) -> Result<Time> {
        self.zone.as_ref().map_or(Ok(at), |z| z.display(at))
    }
    fn board<'v>(&self, v: &'v View) -> Result<Board<'v>> {
        let mut b = Board::new(v, *self.plan.display(v.at)?.offset())?;
        b.calendar = self.plan.clone();
        Ok(b)
    }
    fn marker(&self, channel: &str, target: &str, details: &V) -> String {
        let identity = if channel == "calendar" {
            json!([details["kind"], details["plan"]])
        } else {
            details.clone()
        };
        digest(&json!([
            self.scope["project"],
            self.scope["owner"],
            self.event,
            channel,
            self.subject,
            target,
            identity
        ]))
    }
}
fn blank(status: &str, channel: Option<&str>) -> V {
    json!({"status":status,"channel":channel,"payload":"","marker":null,"bytes_used":0,"tokens_used":null})
}
fn recent(a: &V) -> Result<Keys> {
    let mut seen = Keys::new();
    if let Some(s) = a.get("seen") {
        for x in array(s)?.iter().rev().take(128) {
            check(key(val(x)), "seen")?;
            seen.insert(val(x).into());
        }
    }
    Ok(seen)
}

#[derive(Default)]
pub(crate) struct Window {
    view: Option<View>,
    subject: Option<String>,
    expires: Option<Time>,
    changes: usize,
    hint: Option<String>,
    index: Option<TopicIndex>,
    paths: HashMap<String, (Keys, verification::Witnesses)>,
    days: Option<routes::Calendar>,
    aliases: HashMap<String, index::Candidate>,
}
impl Window {
    fn covers(&self, at: Time) -> bool {
        self.view.as_ref().is_some_and(|v| v.at <= at) && self.expires.is_none_or(|t| t > at)
    }
    fn snapshot(&mut self, log: &Ledger, p: &Policy, at: Time, cost: &mut Cost) -> Result<()> {
        check(log.scope == p.scope, "scope")?;
        if self.refresh(log, &p.parts, p.subject.as_deref(), at, cost.max_changes)? {
            cost.reused = true;
        } else {
            cost.projected = self.changes;
        }
        Ok(())
    }

    /// 功能名：复用同一时间窗的个人投影。适用条件：调用者已绑定部件和文件账本。
    /// 子功能：标明是否复用，供增量评分判断是否重查可读前缀。不适用条件：不代替交付前核验。
    pub(crate) fn personal(
        &mut self,
        log: &Ledger,
        parts: &[String],
        at: Time,
    ) -> Result<(&View, bool)> {
        let reused = self.refresh(log, parts, None, at, usize::MAX)?;
        Ok((self.view.as_ref().ok_or("scope")?, reused))
    }

    fn refresh(
        &mut self,
        log: &Ledger,
        parts: &[String],
        subject: Option<&str>,
        at: Time,
        max_changes: usize,
    ) -> Result<bool> {
        if self.covers(at)
            && self.subject.as_deref() == subject
            && self
                .view
                .as_ref()
                .is_some_and(|v| v.head == log.head && v.scope == log.scope && v.parts == parts)
        {
            check(self.changes <= max_changes, "input_budget")?;
            let v = self.view.as_mut().unwrap();
            v.at = at;
            v.known = at;
            return Ok(true);
        }
        check(log.commits.len() <= max_changes, "input_budget")?;
        let mut count = 0;
        let mut end = None;
        let mut boundary = |t: Time| {
            if t > at && end.is_none_or(|a| t < a) {
                end = Some(t)
            }
        };
        for b in &log.commits {
            let rows = array(&b["changes"])?;
            count += rows.len();
            check(count <= max_changes, "input_budget")?;
            let t = instant(string(&b["known"])?)?;
            if t > at {
                boundary(t);
                continue;
            }
            for change in rows {
                for key in ["occurred", "until"] {
                    if let Some(s) = change["note"][key].as_str() {
                        boundary(instant(s)?)
                    }
                }
            }
        }
        *self = Self {
            view: Some(View::build(log, at, at, subject, parts)?),
            subject: subject.map(str::to_owned),
            expires: end,
            changes: count,
            ..Self::default()
        };
        Ok(false)
    }
}

#[derive(Default)]
pub(crate) struct Router {
    window: Window,
    pinned: Option<String>,
}
impl Router {
    fn read<'a>(
        &mut self,
        source: &'a dyn Source,
        p: &Policy,
        cost: &mut Cost,
    ) -> Result<Cow<'a, Ledger>> {
        source.active()?;
        check(source.available(), "input_unavailable")?;
        cost.reads += 1;
        let log = source.load(cost)?;
        check(log.scope == p.scope, "scope")?;
        // 文件端口同一会话不允许历史倒退。内存端口由调用方维护不可变版本。
        if let Cow::Owned(ref db) = log {
            check(
                self.pinned.as_ref().is_none_or(|h| db.includes(h)),
                "history_changed",
            )?;
            self.pinned = Some(db.head.clone());
        }
        Ok(log)
    }

    #[allow(clippy::too_many_arguments)]
    fn run(
        &mut self,
        source: &dyn Source,
        p: &Policy,
        cue: &V,
        at: Time,
        expected: Option<&str>,
        policy: &mut dyn Permission,
        cost: &mut Cost,
        session: bool,
    ) -> Result<V> {
        let out = self.once(source, p, cue, at, expected, policy, cost, session);
        if !out.as_ref().is_ok_and(|r| r["status"] != "denied") {
            self.window = Window::default();
        }
        match out {
            Err(e @ ("input_budget" | "input_unavailable" | "plan_time_zone")) => {
                Ok(blank(e, None))
            }
            other => other,
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn once(
        &mut self,
        source: &dyn Source,
        p: &Policy,
        cue: &V,
        at: Time,
        expected: Option<&str>,
        permission: &mut dyn Permission,
        cost: &mut Cost,
        session: bool,
    ) -> Result<V> {
        check(source.scope() == &p.scope, "scope")?;
        check(text(&cue["message"], 4000), "cue")?;
        let silent = boolean(cue, "silent", false).map_err(|_| "cue")?;
        let seen = recent(cue)?;
        if silent || p.channels.is_empty() {
            return Ok(blank("quiet", None));
        }
        let s = signals::interpret(val(&cue["message"]));
        if s.quiet {
            return Ok(blank("quiet", None));
        }
        if !permission.authorize(&p.scope, cue, &p.parts) {
            return Ok(blank("denied", None));
        }
        source.active()?;
        if p.max_tokens.is_some() && !permission.metered() {
            return Ok(blank("meter_unavailable", None));
        }
        if p.max_bytes == 0 {
            return Ok(blank("budget", None));
        }
        if p.max_candidates == 0 {
            return Ok(blank("limit", None));
        }
        let at = p.date(at)?;
        let assoc = p.channels.contains("association");
        let topics = if assoc {
            p.lex.explicit(p.topics.iter().map(String::as_str), &s)
        } else {
            vec![]
        };
        let auto = assoc && p.discover && p.topics.is_empty();
        let direct = s.work && p.channels.contains("work")
            || s.calendar && p.channels.contains("calendar")
            || !topics.is_empty();
        let hint = if auto { source.hint()? } else { None };
        let mut predicted = None;
        if expected.is_none() && !direct {
            if !auto || s.phrases.is_empty() {
                return Ok(blank("no_match", None));
            }
            if hint.is_some()
                && hint == self.window.hint
                && self.window.covers(at)
                && self
                    .window
                    .view
                    .as_ref()
                    .is_some_and(|v| v.parts == p.parts)
                && let Some(index) = &self.window.index
            {
                let choice = index.choose(&p.lex, &s, p.max_candidates, |_| true);
                if choice.0 == "no_match" && choice.1.is_none() {
                    return Ok(blank("no_match", None));
                }
                predicted = Some(choice)
            }
        }
        let log = self.read(source, p, cost)?;
        self.window.snapshot(&log, p, at, cost)?;
        check(expected.is_none_or(|h| h == log.head), "stale_snapshot")?;
        if !cost.reused {
            predicted = None
        }
        if auto {
            if self.window.index.is_none() {
                self.window.index = Some(TopicIndex::build(
                    self.window.view.as_ref().unwrap(),
                    &p.event,
                    &p.related,
                    &p.lex,
                    None,
                    None,
                )?)
            }
            self.window.hint = hint;
        }
        let choice = self.window.choose(p, &s, topics, &seen, predicted)?;
        let answer = self
            .window
            .preview(p, cue, choice, &seen, permission, session)?;
        if !permission.authorize(&p.scope, cue, &p.parts) || answer["status"] == "denied" {
            return Ok(blank("denied", None));
        }
        let again = self.read(source, p, cost)?;
        check(again.head == log.head, "stale_snapshot")?;
        Ok(answer)
    }
    #[cfg(test)]
    pub(crate) fn replay(
        &mut self,
        source: &dyn Source,
        row: &V,
        auth: &mut dyn Permission,
        cost: &mut Cost,
    ) -> Result<V> {
        let parts: Vec<String> = serde_json::from_value(row["parts"].clone()).unwrap();
        let cue = &row["query"];
        let p = Policy::new(
            source.scope(),
            &parts,
            cue,
            true,
            row["tokens"].as_u64().map(|n| n as usize),
        )?;
        self.run(
            source,
            &p,
            cue,
            instant(string(&row["time"])?)?,
            row["expected"].as_str(),
            auth,
            cost,
            row["session"] == true,
        )
    }
}

#[derive(Clone, Debug)]
pub struct Cooldown {
    pub shown: Duration,
    pub adopted: Duration,
    pub dismissed: Duration,
    pub capacity: usize,
}
impl Default for Cooldown {
    fn default() -> Self {
        Self {
            shown: Duration::minutes(10),
            adopted: Duration::days(1),
            dismissed: Duration::hours(6),
            capacity: 128,
        }
    }
}
struct Notice {
    id: String,
    marker: String,
    expires: Time,
    outcome: String,
}
pub struct TurnSession {
    policy: Policy,
    router: Router,
    recent: VecDeque<Notice>,
    cooldown: Cooldown,
    last: Option<Time>,
    closed: bool,
    pub last_cost: Cost,
}
impl TurnSession {
    /// 功能名：绑定当次可用范围与额度。适用条件：宿主已明确选择通道、部件和事项。
    /// 子功能：保留会话内短期去重和投影窗口。不适用条件：不允许后续消息改写范围。
    pub fn new(
        scope: &V,
        parts: &[String],
        options: &V,
        cooldown: Cooldown,
        max_tokens: Option<usize>,
    ) -> Result<Self> {
        check(
            (1..=128).contains(&cooldown.capacity)
                && [cooldown.shown, cooldown.adopted, cooldown.dismissed]
                    .iter()
                    .all(|d| (Duration::zero()..=Duration::days(30)).contains(d)),
            "cooldown",
        )?;
        check(options.is_object(), "fields")?;
        let policy = Policy::new(
            scope,
            parts,
            &merge(json!({"discover":true}), options.clone()),
            true,
            max_tokens,
        )?;
        Ok(Self {
            last_cost: policy.limits.clone(),
            policy,
            router: Router::default(),
            recent: VecDeque::new(),
            cooldown,
            last: None,
            closed: false,
        })
    }
    pub fn pin(&mut self, head: &str) -> Result<()> {
        check(
            self.last.is_none() && self.router.pinned.is_none() && !self.closed,
            "session",
        )?;
        self.router.pinned = Some(head.into());
        Ok(())
    }
    fn advance(&mut self, now: Time) -> Result<()> {
        check(!self.closed, "session")?;
        check(self.last.is_none_or(|last| last <= now), "clock_regression")?;
        self.last = Some(now);
        self.recent.retain(|n| n.expires > now);
        Ok(())
    }
    pub fn feedback(&mut self, marker: &str, outcome: &str, now: Time) -> Result<bool> {
        check(
            key(marker) && matches!(outcome, "adopted" | "dismissed" | "release"),
            "feedback",
        )?;
        self.advance(now)?;
        let Some(i) = self.recent.iter().position(|n| n.marker == marker) else {
            return Ok(false);
        };
        if self.recent[i].outcome == outcome {
            return Ok(true);
        }
        let mut notice = self.recent.remove(i).unwrap();
        let span = match outcome {
            "adopted" => self.cooldown.adopted,
            "dismissed" => self.cooldown.dismissed,
            _ => Duration::zero(),
        };
        if !span.is_zero() {
            notice.expires = now.checked_add_signed(span).ok_or("time")?;
            notice.outcome = outcome.into();
            self.recent.push_back(notice)
        }
        Ok(true)
    }
    pub fn turn(
        &mut self,
        source: &dyn Source,
        message: &str,
        silent: bool,
        now: Time,
        expected: Option<&str>,
        auth: &mut dyn Permission,
    ) -> Result<V> {
        self.advance(now)?;
        self.last_cost = self.policy.limits.clone();
        let cue = merge(
            self.policy.request.clone(),
            json!({"message":message,"silent":silent,"seen":self.recent.iter().map(|n|&n.id).collect::<Vec<_>>()}),
        );
        let mut out = self.router.run(
            source,
            &self.policy,
            &cue,
            now,
            expected,
            auth,
            &mut self.last_cost,
            true,
        )?;
        if out["status"] == "suggest" {
            let id = string(&out["marker"])?.to_owned();
            if self.cooldown.shown.is_zero() {
                out["marker"] = V::Null
            } else {
                let marker = Uuid::new_v4().simple().to_string();
                self.recent.push_back(Notice {
                    id,
                    marker: marker.clone(),
                    expires: now.checked_add_signed(self.cooldown.shown).ok_or("time")?,
                    outcome: "shown".into(),
                });
                while self.recent.len() > self.cooldown.capacity {
                    self.recent.pop_front();
                }
                out["marker"] = marker.into()
            }
        }
        Ok(out)
    }
    pub fn request(
        &mut self,
        source: &dyn Source,
        data: &V,
        now: Time,
        auth: &mut dyn Permission,
    ) -> Result<V> {
        check(data.is_object(), "request")?;
        if exact(data, &["marker", "feedback"]) {
            let accepted = self.feedback(val(&data["marker"]), val(&data["feedback"]), now)?;
            return Ok(json!({"status":if accepted{"recorded"}else{"unknown_marker"}}));
        }
        check(
            data.get("message").is_some() && fields(data, &["message", "silent"]),
            "fields",
        )?;
        let mut out = self.turn(
            source,
            val(&data["message"]),
            boolean(data, "silent", false).map_err(|_| "cue")?,
            now,
            None,
            auth,
        )?;
        out["cost"] = json!(self.last_cost);
        Ok(out)
    }
    pub fn close(&mut self) {
        self.router = Router::default();
        self.recent.clear();
        self.closed = true;
    }
}
pub fn preview(
    source: &dyn Source,
    parts: &[String],
    a: &V,
    now: Time,
    expected: Option<&str>,
    auth: &mut dyn Permission,
    max_tokens: Option<usize>,
) -> Result<V> {
    check(
        ["event", "message", "channels"]
            .iter()
            .all(|k| a.get(*k).is_some())
            && fields(
                a,
                &[
                    "event",
                    "message",
                    "channels",
                    "topics",
                    "related",
                    "seen",
                    "silent",
                    "subject",
                    "discover",
                    "aliases",
                    "zone",
                    "plan_zone",
                    "max_bytes",
                    "max_input_bytes",
                    "max_changes",
                    "max_candidates",
                ],
            ),
        "fields",
    )?;
    let p = Policy::new(source.scope(), parts, a, false, max_tokens)?;
    Router::default().run(
        source,
        &p,
        a,
        now,
        expected,
        auth,
        &mut p.limits.clone(),
        false,
    )
}
pub(crate) fn owner(
    source: &dyn Source,
    parts: &[String],
    a: &V,
    at: Time,
    expected: &str,
) -> Result<V> {
    let mut auth = Owner {
        scope: source.scope(),
        parts,
    };
    preview(source, parts, a, at, Some(expected), &mut auth, None)
}

/// 功能名：创建送样对话练习。适用条件：未绑定私人工作区。
/// 子功能：用合成原件和正式工作树建立固定示例。不适用条件：不能保存到个人库。
pub fn practice() -> Result<(Ledger, TurnSession, Vec<String>, Time)> {
    let mut log = Ledger::new(json!({"project":"example","owner":"owner"}))?;
    let start = instant("2026-11-03T08:00:00+08:00")?;
    let at = start - Duration::hours(17);
    let notes = [
        json!({"id":"line","part":"diary","kind":"message","title":"原话","body":"约好明天上午九点半在东门见面","source":"letter"}),
        json!({"id":"goal","part":"library","kind":"goal","title":"送样","body":"先等印厂清单","source":"brief","tags":["包装"]}),
        json!({"id":"bag","part":"library","kind":"claim","title":"雨天","body":"给样品套上防水袋。","event":"包装","source":"manual"}),
        json!({"id":"meet","part":"contacts","kind":"promise","title":"东门见面","body":"东门见面","source":"schedule","role":"duty","due":"2026-11-03T09:30:00+08:00","paths":[["line"]]}),
    ];
    let batch = notes
        .into_iter()
        .map(|n| json!({"op":"add","note":merge(json!({"occurred":stamp(at),"event":"送样"}),n)}))
        .collect();
    log.append(batch, &log.head.clone(), "load", &stamp(at))?;
    let mut session = crate::Session::from_memory(log);
    session.work(&json!({"action":"pin_work","event":"送样","target":"goal","previous":null,"brief":{"purpose":"防止漏发","next":"交给印厂","wait":"等印厂清单","needs":[],"candidates":[]},"token":"pin"}),&session.log.head.clone(),at)?;
    let turns = TurnSession::new(
        &session.log.scope,
        &session.parts,
        &json!({"event":"送样","related":["包装"],"channels":["work","calendar","association"]}),
        Default::default(),
        None,
    )?;
    Ok((session.log, turns, session.parts, start))
}
