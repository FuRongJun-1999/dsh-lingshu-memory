//! 本机个人工作台的会话边界。桌面和浏览器共用一套操作。
use crate::{
    Journal, Ledger, Result,
    catalog::{self, Catalog, Files},
    check,
    codec::*,
    ledger::references,
    view::{View, supported},
};
use chrono::{Duration, FixedOffset, NaiveDate, TimeZone, Utc};
use serde_json::{Value as V, json};
use std::time::Instant;
use uuid::Uuid;

pub fn now() -> Time {
    Utc::now().with_timezone(&FixedOffset::east_opt(8 * 3600).unwrap())
}
pub(crate) const BUILTINS: [(&str, &str, &[&str]); 3] = [
    (
        "diary",
        "日记",
        &[
            "message",
            "event",
            "feeling",
            "trial",
            "feedback",
            "filing",
            "schedule",
            "episode",
            "event_link",
        ],
    ),
    (
        "library",
        "图书馆",
        &[
            "claim",
            "goal",
            "method",
            "hypothesis",
            "asset",
            "filing",
            "schedule",
            "workpoint",
            "saved_search",
            "checklist",
            "excerpt",
            "bookmark",
        ],
    ),
    (
        "contacts",
        "联系人",
        &[
            "promise",
            "profile",
            "preference",
            "agreement",
            "attention",
            "person",
            "relation",
            "contact_item",
            "experience",
            "filing",
            "schedule",
        ],
    ),
];
pub fn plugins(parts: &[String]) -> V {
    json!(BUILTINS.iter().map(|(id,label,kinds)|json!({"id":id,"label":label,"kinds":kinds.iter().filter(|k|!crate::ledger::control(id,k)).collect::<Vec<_>>(),"filing":kinds.contains(&"filing"),"enabled":parts.iter().any(|p|p==id),"labels":{}})).collect::<Vec<_>>())
}
pub fn all_parts() -> Vec<String> {
    BUILTINS.iter().map(|x| x.0.into()).collect()
}
pub fn bindings(parts: &[String]) -> Vec<(&'static str, &'static str)> {
    let mut v = BUILTINS
        .iter()
        .filter(|(id, ..)| parts.iter().any(|s| s == id))
        .flat_map(|(id, _, kinds)| kinds.iter().map(|k| (*id, *k)))
        .collect::<Vec<_>>();
    v.sort();
    v
}
pub fn has_kind(p: &str, k: &str) -> bool {
    BUILTINS
        .iter()
        .any(|(id, _, kinds)| p == *id && kinds.contains(&k))
}
fn cutoff(v: Option<&V>, today: Time) -> Result<Time> {
    let Some(value) = v else { return Ok(today) };
    let s = string(value)?;
    let d = NaiveDate::parse_from_str(s, "%Y-%m-%d").map_err(|_| "date")?;
    check(
        s == d.to_string()
            && d <= today.date_naive()
            && d >= NaiveDate::from_ymd_opt(1900, 1, 1).unwrap(),
        "date",
    )?;
    let end = d.and_hms_micro_opt(23, 59, 59, 999999).unwrap();
    Ok(today.min(
        today
            .offset()
            .from_local_datetime(&end)
            .single()
            .ok_or("date")?,
    ))
}
pub struct Session {
    pub(crate) log: Ledger,
    store: Option<Journal>,
    projection: Option<crate::store::Projection>,
    pub(crate) parts: Vec<String>,
    markdown: bool,
    demo: bool,
    pub(crate) activity: crate::heat::Activity,
    pub(crate) config: String,
    paused: bool,
    level: String,
    clock: Option<(Time, Option<Instant>)>,
    loaded: crate::view::Keys,
    reviewer: Option<Box<crate::review::Resolver<'static>>>,
}
impl Session {
    fn start(log: Ledger, store: Option<Journal>, markdown: bool) -> Self {
        Self {
            log,
            demo: store.is_none(),
            activity: Default::default(),
            store,
            projection: None,
            parts: all_parts(),
            markdown,
            config: Uuid::new_v4().simple().to_string(),
            paused: false,
            level: "low".into(),
            clock: None,
            loaded: Default::default(),
            reviewer: None,
        }
    }
    pub fn with_reviewer(
        mut self,
        reviewer: Box<crate::review::Resolver<'static>>,
    ) -> Result<Self> {
        check(!self.demo, "review_provider")?;
        self.reviewer = Some(reviewer);
        Ok(self)
    }
    pub fn from_store(store: Journal) -> Result<Self> {
        let (log, projection) = store.indexed()?;
        let mut result = Self::start(log, Some(store), projection.markdown());
        result.projection = Some(projection);
        Ok(result)
    }
    pub fn practice() -> Result<Self> {
        let mut s = Self::practice_at(&stamp(now()))?;
        s.clock = Some((s.time(), Some(Instant::now())));
        Ok(s)
    }
    /// 功能名：按指定日期装入合成练习。适用条件：明确选择内存模式。
    /// 子功能：整体平移样本时点并通过正式账本提交，保证晚间记录可见。不适用条件：不读写文件库。
    pub fn practice_at(time: &str) -> Result<Self> {
        let today = instant(time)?;
        let date = today.date_naive();
        let shift = date - NaiveDate::from_ymd_opt(2026, 12, 24).unwrap();
        let base = date
            .and_hms_opt(22, 5, 0)
            .unwrap()
            .and_local_timezone(*today.offset())
            .unwrap()
            .max(today);
        let mut log = Ledger::new(json!({"project":"example","owner":"local"}))?;
        let mut practice = strict_json(include_bytes!("../assets/practice.json"))?;
        for b in practice.as_array_mut().unwrap() {
            let known = stamp(instant(string(&b["known"])?)? + shift);
            for c in b["changes"].as_array_mut().unwrap() {
                for k in ["occurred", "until", "due"] {
                    if let Some(t) = c["note"][k].as_str() {
                        c["note"][k] = stamp(instant(t)? + shift).into()
                    }
                }
            }
            log.append(
                array(&b["changes"])?.clone(),
                &log.head.clone(),
                string(&b["token"])?,
                &known,
            )?;
        }
        let mut s = Self::start(log, None, true);
        s.clock = Some((base, None));
        Ok(s)
    }
    pub fn time(&self) -> Time {
        match self.clock {
            None => now(),
            Some((t, start)) => {
                t + start
                    .map(|x| Duration::from_std(x.elapsed()).unwrap_or_default())
                    .unwrap_or_default()
            }
        }
    }
    pub fn demo(&self) -> bool {
        self.demo
    }
    pub fn writable(&self) -> bool {
        self.markdown && !self.paused
    }
    pub fn path(&self) -> Option<&std::path::Path> {
        self.store.as_ref().map(Journal::path)
    }
    pub(crate) fn store_ref(&self) -> Option<&Journal> {
        self.store.as_ref()
    }
    pub(crate) fn paused_read(&self) -> bool {
        self.paused
    }
    pub(crate) fn reload(&mut self) -> Result<()> {
        if let Some(db) = &self.store {
            let (log, markdown) = db.snapshot()?;
            check(
                log.includes(&self.log.head) && (!self.markdown || markdown),
                "history_changed",
            )?;
            self.log = log;
            self.projection = None;
            self.markdown = markdown;
        }
        Ok(())
    }
    fn prepare_search(&mut self) -> Result<()> {
        if let Some(db) = &self.store {
            if let Some(p) = &self.projection
                && p.current(db)?
            {
                return Ok(());
            }
            let (log, p) = db.indexed()?;
            check(
                log.includes(&self.log.head) && (!self.markdown || p.markdown()),
                "history_changed",
            )?;
            self.log = log;
            self.markdown = p.markdown();
            self.projection = Some(p);
        }
        Ok(())
    }
    pub(crate) fn certify(&self, v: &View, ids: &crate::view::Keys) -> Result<()> {
        if let (Some(db), Some(p)) = (&self.store, &self.projection) {
            p.certify(db, &self.log, v, ids)?
        }
        Ok(())
    }
    fn summary(&self, t: Time) -> V {
        let events = !self.paused && self.parts.iter().any(|s| s == "diary");
        let phase = if events && self.demo() && self.parts.iter().any(|s| s == "library") {
            ["start", "change", "cancel"]
                .into_iter()
                .find(|p| !self.loaded.contains(&format!("event_{p}")))
        } else {
            None
        };
        json!({"config":self.config,"upgrade_required":!self.markdown,
  "privacy_notice":if self.store.is_none(){""}else if self.markdown{"明文资料库。请在文件夹属性的「安全」和「共享」中核对可访问账户，并检查云同步范围。"}else{"明文资料库。请在文件夹属性的「安全」和「共享」中核对可访问账户，并检查云同步范围。 旧格式仅可查阅，搜索历史仅在本次会话保留。请先整目录备份，再在副本上使用 lingshu1 originals personal plan。"},
  "events":events,"event_example":phase,"paused":self.paused,"chat_level":self.level,
  "chat_limits":crate::chat::limits(),"episodes":!self.paused&&self.parts.iter().any(|s|s=="diary"),"working":!self.paused&&self.parts.iter().any(|s|s=="library"),"planner":!self.paused&&!self.parts.is_empty(),
  "episode_example":self.demo()&&!self.paused&&self.parts.len()==3&&!self.loaded.contains("episode_example"),"planner_example":self.demo()&&!self.paused&&self.parts.len()==3&&!self.loaded.contains("planner_example"),"checklist":!self.paused&&self.parts.iter().any(|s|s=="library"),"notebook":!self.paused&&self.parts.iter().any(|s|s=="library"),"demo":self.demo(),
  "network":!self.paused&&self.parts.iter().any(|s|s=="contacts"),"life":!self.paused&&self.parts.iter().any(|s|s=="contacts"),"now":stamp(t),"scope":self.log.scope,"match_modes":["related","exact","broad"],"plugins":plugins(&self.parts)})
    }
    fn configure(&mut self, args: &V, t: Time) -> Result<V> {
        check(
            args["config"] == self.config
                && fields(args, &["op", "config", "enabled", "paused", "chat_level"]),
            "stale_settings",
        )?;
        let mut parts = vec![];
        let valid = all_parts();
        for p in array(&args["enabled"])? {
            let k = string(p)?.to_string();
            check(valid.contains(&k) && !parts.contains(&k), "disabled")?;
            parts.push(k)
        }
        let paused = args["paused"].as_bool().ok_or("paused")?;
        if let Some(level) = args.get("chat_level") {
            check(
                matches!(level.as_str(), Some("low" | "medium" | "high")),
                "budget",
            )?;
            self.level = string(level)?.into()
        }
        self.activity.clear_tickets();
        self.paused = paused;
        self.parts = parts;
        self.config = Uuid::new_v4().simple().to_string();
        Ok(self.summary(t))
    }
    /// 功能名：提交持有人操作。适用条件：已校验快照版本，目标和依据在当前视图。
    /// 子功能：限制控制类型和未来记录，持锁写入并重读回执。不适用条件：不自动重试或猜测新版本。
    fn write(&mut self, args: &V, t: Time) -> Result<V> {
        check(self.markdown, "markdown_upgrade_required")?;
        check(
            fields(
                args,
                &[
                    "op",
                    "expected",
                    "config",
                    "token",
                    "change",
                    "filing",
                    "auto_file",
                ],
            ),
            "request",
        )?;
        let c = &args["change"];
        let tok = string(&args["token"])?;
        let expect = string(&args["expected"])?;
        let n = &c["note"];
        if self.log.lookup(tok)?["status"] == "unknown" {
            check(expect == self.log.head, "stale_snapshot")?;
            let view = View::build(&self.log, t, t, None, &self.parts)?;
            if let Some(target) = c["target"].as_str() {
                view.row(target)?;
            }
            if !n.is_null() {
                check(n["role"] != "control", "control")?;
                let p = string(&n["part"])?;
                check(
                    self.parts.iter().any(|s| s == p) && supported(p, string(&n["kind"])?),
                    "disabled",
                )?;
                check(instant(string(&n["occurred"])?)? <= t, "future_observation")?;
                check(
                    references(n).all(|k| view.row(k).is_ok()),
                    "missing_reference",
                )?;
            }
        }
        let mut changes = vec![c.clone()];
        let auto = boolean(args, "auto_file", false)?;
        if auto || args.get("filing").is_some() {
            check(!n.is_null(), "filing")?;
            let mut f = catalog::filing(args.get("filing").unwrap_or(&json!({})))?;
            if auto {
                catalog::complete(n, &mut f)?
            }
            if f != catalog::empty() || args.get("filing").is_some() {
                changes.push(catalog::file_change(&self.log, tok, n, f, &V::Null)?)
            }
        }
        self.commit(changes, expect, tok, t)
    }
    pub(crate) fn commit(
        &mut self,
        changes: Vec<V>,
        expect: &str,
        tok: &str,
        t: Time,
    ) -> Result<V> {
        check(self.writable(), "markdown_upgrade_required")?;
        let known = stamp(t);
        if let Some(store) = &self.store {
            let out = store.write(changes, expect, tok, &known)?;
            self.reload()?;
            Ok(out)
        } else {
            self.log.append(changes, expect, tok, &known)
        }
    }
    /// 功能名：分派本机会话操作。适用条件：宿主已经核对传输与身份。
    /// 子功能：先校验配置与版本，再按当前或历史时点请求原文、试算或登记。不适用条件：未知操作一律拒绝。
    pub fn request(&mut self, args: V) -> Result<V> {
        let op = args["op"].as_str().ok_or("request")?;
        let t = self.time();
        if op == "configure" {
            return self.configure(&args, t);
        }
        if self.paused {
            return if op == "state" {
                Ok(self.summary(t))
            } else {
                Err("paused")
            };
        }
        if op != "state" {
            check(args["config"] == self.config, "stale_settings")?
        }
        if op == "hint" {
            return crate::clues::simple(&args["phrase"], t.date_naive());
        }
        if op == "clock" {
            return Ok(json!({"now":stamp(t)}));
        }
        if op == "find"
            || op == "heat" && matches!(val(&args["input"]["action"]), "inspect" | "search")
        {
            self.prepare_search()?
        } else {
            self.reload()?
        }
        if op == "write" {
            return self.write(&args, t);
        }
        if op == "chat_preview" {
            check(
                exact(&args, &["op", "head", "config", "event", "question"]),
                "request",
            )?;
            check(self.parts.iter().any(|k| k == "diary"), "disabled")?;
            check(
                (1..=96).contains(&val(&args["event"]).chars().count()),
                "request",
            )?;
            check(args["head"] == self.log.head, "stale")?;
        }
        if !matches!(
            op,
            "state" | "work" | "catalog_edit" | "planner_example" | "episode_example"
        ) {
            check(args["head"] == self.log.head, "stale_snapshot")?
        }
        let at = cutoff(args.get("at"), t)?;
        let known = cutoff(args.get("known"), t)?;
        let subject = if matches!(op, "detail" | "state" | "omit" | "find" | "reading") {
            args["subject"].as_str()
        } else {
            None
        };
        if let Some(x) = subject {
            check(short(&json!(x), 48), "subject")?
        }
        let v = View::build(&self.log, at, known, subject, &self.parts)?;
        let current = at == t && known == t;
        match op {
            "chat_preview" => crate::chat::preview(&v, &args, crate::chat::limit(&self.level)?),
            "work" => {
                check(current, "historical")?;
                self.work(&args["input"], string(&args["head"])?, t)
            }
            "contact_example" | "life_example" => {
                check(
                    self.demo() && current && exact(&args, &["op", "config", "head", "token"]),
                    "request",
                )?;
                check(self.parts.len() == 3, "unavailable")?;
                let token = id_str(&args["token"])?;
                let changes = crate::contact::example(&self.log, &v, token, op == "life_example")?;
                check(
                    self.log.lookup(token)?["status"] == "unknown",
                    "token_conflict",
                )?;
                let receipt = self.commit(changes, &v.head, token, t).map_err(|e| {
                    if e == "duplicate_id" {
                        "example_loaded"
                    } else {
                        e
                    }
                })?;
                self.loaded.insert(op.into());
                Ok(receipt)
            }
            "event_example" => {
                let phase = string(&args["phase"])?;
                check(
                    current
                        && self.demo()
                        && exact(&args, &["op", "config", "head", "token", "phase"])
                        && self.summary(t)["event_example"] == phase,
                    "request",
                )?;
                let token = id_str(&args["token"])?;
                let changes = crate::event_links::example(&v, token, phase)?;
                let receipt = self.commit(changes, &v.head, token, t)?;
                self.loaded.insert(format!("event_{phase}"));
                Ok(receipt)
            }
            "episode_example" => {
                check(
                    self.demo()
                        && current
                        && exact(&args, &["op", "config", "head", "token"])
                        && self.parts.len() == 3,
                    "request",
                )?;
                let tok = id_str(&args["token"])?;
                let (log, now) = self.log.edit_base(Some(tok), t)?;
                check(args["head"] == log.head, "stale_snapshot")?;
                let original = View::build(&log, now, now, None, &self.parts)?;
                let (batch, extra) = crate::episodes::example(&original, tok)?;
                let mut receipt = self.commit(batch, &original.head, tok, now)?;
                receipt
                    .as_object_mut()
                    .unwrap()
                    .extend(extra.as_object().unwrap().clone());
                self.loaded.insert(op.into());
                Ok(receipt)
            }
            "planner_example" => {
                check(
                    self.demo()
                        && current
                        && exact(&args, &["op", "config", "head", "token"])
                        && self.parts.len() == 3,
                    "request",
                )?;
                let token = id_str(&args["token"])?;
                let at = if let Some(n) = self.log.lookup(token)?["revision"].as_u64() {
                    instant(string(&self.log.commits[n as usize - 1]["known"])?)?
                } else {
                    t
                };
                let changes = crate::planner::example(&self.log.scope, token, at)?;
                let result = self.commit(changes, string(&args["head"])?, token, at)?;
                self.loaded.insert(op.into());
                Ok(result)
            }
            "reading" => crate::reading::plan(&v, &args),
            "bundle" | "packet" => {
                check(op != "packet" || current, "historical")?;
                crate::reading::handover(&v, &self.parts, &args)
            }
            "skill" => {
                check(
                    current && args.get("subject").is_none_or(V::is_null),
                    "historical",
                )?;
                crate::learning::inspect(&v, &args)
            }
            "contact_read" => crate::contact_actions::from_session(&v, &args["input"]),
            "catalog" => {
                check(
                    fields(
                        &args,
                        &["op", "config", "at", "known", "head", "history", "filters"],
                    ),
                    "request",
                )?;
                let c = Catalog::build(&v, boolean(&args, "history", false)?)?;
                let (ids, desc) = c.describe(
                    args.get("filters").unwrap_or(&json!({})),
                    &self.parts,
                    current,
                )?;
                Ok(c.browse(&ids, desc))
            }
            "catalog_edit" => {
                check(current, "historical")?;
                check(
                    fields(
                        &args,
                        &["op", "config", "head", "token", "input", "at", "known"],
                    ),
                    "request",
                )?;
                let tok = id_str(&args["token"])?;
                self.work(
                    &json!({"action":"catalog_edit","token":tok,"input":args["input"]}),
                    string(&args["head"])?,
                    t,
                )
            }
            "heat" => {
                check(current, "historical")?;
                self.heat(&args, &v, t)
            }
            "find" => {
                check(
                    fields(
                        &args,
                        &[
                            "op", "head", "config", "at", "known", "subject", "mode", "order",
                            "phrase", "history", "limit", "bytes", "filters", "preview",
                        ],
                    ),
                    "request",
                )?;
                if args.get("order").is_some_and(|x| x != "all") {
                    check(current && args["history"] == false, "historical")?;
                }
                self.find_in(&v, &args, current, None)
            }
            "state" => {
                let mut state = self.summary(t);
                let skills = crate::learning::learn(&v);
                let followups = if current && subject.is_none() {
                    crate::knowledge::followups(&v, &skills)?
                } else {
                    json!({"entries":[],"skills":[]})
                };
                let day = at.date_naive().to_string();
                let examples =
                    if self.demo() && current && subject.is_none() && self.parts.len() == 3 {
                        ["contact_example", "life_example"]
                            .into_iter()
                            .filter(|k| !self.loaded.contains(*k))
                            .collect::<Vec<_>>()
                    } else {
                        vec![]
                    };
                let details = json!({"head":v.head,"at":day,"known":known.date_naive().to_string(),"valid_at":stamp(at),"records":v.cards(),"day":v.group(None,Some(&day))?,"skills":skills,"followups":followups,"heat":if current&&subject.is_none(){self.heat_status(&v)?}else{V::Null},"examples":examples,"has_work":current&&subject.is_none()&&v.controls.iter().any(|r|r.active()&&r.note["kind"]=="workpoint"&&r.note["title"]==crate::working::title("pin"))});
                state
                    .as_object_mut()
                    .unwrap()
                    .extend(details.as_object().unwrap().clone());
                Ok(state)
            }
            "detail" => {
                let k = string(&args["id"])?;
                let r = v.row(k)?;
                let n = &r.note;
                let event = n["event"].as_str();
                let day = &string(&r.card["time"])?[..10];
                let trust = crate::review::inspect(
                    &v,
                    r,
                    t,
                    self.reviewer.as_deref_mut(),
                    args["inspect_review"] == true,
                )?;
                if let Some(db) = &self.store {
                    check(db.read()?.head == v.head, "stale_snapshot")?
                }
                Ok(
                    json!({"head":v.head,"card":r.card,"body":n["body"],"utterance":r.utterance,"cost":n["cost"],"feeling":n["feeling"],"trial":n["trial"],
     "notes":v.controls.iter().filter(|c|current&&c.active()&&c.note["kind"]=="excerpt"&&c.note["event"]==k).count(),
     "trust":trust,"filing":Files::build(&v,Some(k))?.get(k),"impact":if r.live(){v.segment(&[k.to_string()])?}else{V::Null},"episode":v.group(event,None)?,"day_episode":v.group(event,Some(day))?}),
                )
            }
            "omit" => {
                let ids: Vec<String> =
                    serde_json::from_value(args["ids"].clone()).map_err(|_| "selection")?;
                check(ids.len() <= 4096 && ids.iter().all(|k| key(k)), "selection")?;
                v.segment(&ids)
            }
            _ => Err("request"),
        }
    }
}
impl Session {
    /// 在指定内存账本上使用同一套持有人操作，不绑定生产目录。
    pub(crate) fn from_memory(log: Ledger) -> Self {
        Self::start(log, None, true)
    }
}

#[cfg(test)]
impl Session {
    pub(crate) fn prepare_replay(&mut self, row: &V) {
        self.parts = serde_json::from_value(row["parts"].clone()).unwrap();
        self.paused = row["paused"] == true;
        self.level = val(&row["level"]).into();
        self.config = val(&row["config"]).into();
        self.demo = row["demo"] == true;
        self.clock = Some((instant(val(&row["time"])).unwrap(), None));
    }
}

impl Session {
    /// 功能名：复用当前搜索范围。适用条件：普通查找、有限预览和显式热度搜索。
    /// 子功能：先辨识主体，再做目录筛选和整组排序，预览按最终编码字节扣费。不适用条件：历史视图不能请求即用预览。
    pub(crate) fn find_in(
        &self,
        v: &View,
        args: &V,
        current: bool,
        warm: Option<(&[&V], &V)>,
    ) -> Result<V> {
        let history = args["history"].as_bool().ok_or("query")?;
        if let Some(f) = args.get("filters") {
            catalog::checked(f)?;
        }
        let phrase = string(&args["phrase"])?;
        let max = args
            .get("limit")
            .map_or(Some(50), V::as_u64)
            .ok_or("budget")?;
        let bytes = args
            .get("bytes")
            .map_or(Some(262144), V::as_u64)
            .ok_or("budget")?;
        check(max <= 100 && bytes <= 262144, "budget")?;
        check(phrase.is_empty() || text(&args["phrase"], 256), "query")?;
        if args.get("preview").is_some() {
            check(
                args["preview"] == true
                    && args["order"] == "verified"
                    && !history
                    && args.get("filters").is_none()
                    && current
                    && args["subject"].is_null()
                    && (1..=6).contains(&max)
                    && (2..=8192).contains(&bytes),
                "request",
            )?;
        }
        let scoped;
        let mut request;
        let (view, raw) = if args["subject"].is_null() && max > 0 && bytes > 0 {
            let names = v.subjects(phrase);
            if names.len() > 1 {
                self.certify(v, &crate::view::Keys::new())?;
                let mut out = json!({"ranked":0,"ids":[],"omitted":0,"failed":[],"ambiguous":true,"review_outside":false,"review_limited":false,"matched":0,"weak":0,"duplicates":0,"disputed":false,"evidence_count":0,"subject":null,"flags":{}});
                if let Some(f) = args.get("filters") {
                    out["catalog"] = Catalog::build(v, history)?
                        .describe(f, &self.parts, current)?
                        .1;
                }
                return Ok(out);
            }
            if let Some(name) = names.first() {
                scoped = View::build(&self.log, v.at, v.known, Some(name), &self.parts)?;
                request = args.clone();
                request["subject"] = json!(name);
                (&scoped, &request)
            } else {
                (v, args)
            }
        } else {
            (v, args)
        };
        let catalog = raw
            .get("filters")
            .map(|f| Catalog::build(view, history)?.describe(f, &self.parts, current))
            .transpose()?;
        let (mut result, hits, required) =
            crate::search::detailed(view, &self.parts, raw, catalog.as_ref().map(|x| &x.0))?;
        self.certify(view, &required)?;
        if let Some((_, desc)) = catalog {
            result["catalog"] = desc
        }
        if let Some((rows, q)) = warm {
            crate::heat::rank(view, rows, q, &mut result, &hits)?;
        }
        if raw["preview"] == true {
            let mut left = bytes as usize - 2;
            let mut previews = vec![];
            for k in array(&result["ids"])? {
                let id = string(k)?;
                if result["flags"][id]["readable"] != true {
                    continue;
                }
                let note = &view.row(id)?.note;
                if val(&note["body"]).len() > left {
                    continue;
                }
                let mut item = pick(note, &["id", "part", "title", "body"]);
                item["at"] =
                    stamp(instant(string(&note["occurred"])?)?.with_timezone(v.at.offset())).into();
                let cost = canonical(&item).len() + usize::from(!previews.is_empty());
                if cost > left {
                    continue;
                }
                left -= cost;
                previews.push(item);
                if previews.len() == max as usize {
                    break;
                }
            }
            result["previews"] = json!(previews);
        }
        Ok(result)
    }
}
