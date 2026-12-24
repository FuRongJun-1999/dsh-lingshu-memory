//! 逐字引文锚点、个人批注、阅读位置与主动生成的会话续接单。
use crate::{
    Result,
    catalog::{self, Files, annotation, decode},
    check,
    codec::*,
    ledger::{normalize_note, references},
    view::{Row, View},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, BTreeSet};
type Map<T> = BTreeMap<String, T>;
pub const CATEGORIES: [&str; 6] = ["key", "goal", "constraint", "progress", "question", "next"];
fn comment(d: &V) -> Result<V> {
    check(
        fields(d, &["category", "remark", "locator", "follow", "done"]),
        "annotation",
    )?;
    let c = merge(
        json!({"category":"key","remark":"","locator":"","follow":"","done":false}),
        d.clone(),
    );
    check(
        CATEGORIES.contains(&val(&c["category"]))
            && c["done"].is_boolean()
            && (c["locator"] == "" || short(&c["locator"], 512))
            && (c["remark"] == "" || text(&c["remark"], 2000))
            && (c["follow"] == "" || text(&c["follow"], 600)),
        "annotation",
    )?;
    Ok(c)
}
fn anchor(n: &V, start: &V, quote: &V) -> Result<V> {
    let i = start.as_u64().ok_or("quote")? as usize;
    let s = string(&n["body"])?;
    check(text(quote, 16000) && i <= s.len(), "quote")?;
    let q = string(quote)?;
    let len = q.chars().count();
    check(s.chars().skip(i).take(len).eq(q.chars()), "quote")?;
    Ok(json!({"start":i,"end":i+len,"fingerprint":digest(n)}))
}
/// 功能名：恢复引文位置。适用条件：指纹、起止位置均来自同一原件。
/// 子功能：按 Unicode 字符计数，连续回车换行只记一次换行。不适用条件：不在新版正文中猜测相似片段。
fn resolve(n: &V, a: &V) -> Result<(String, [usize; 2])> {
    let start = a["start"].as_u64().ok_or("quote")? as usize;
    let end = a["end"].as_u64().ok_or("quote")? as usize;
    let body = string(&n["body"])?;
    let chars = body.chars().collect::<Vec<_>>();
    check(
        start < end && end <= chars.len() && a["fingerprint"] == digest(n),
        "quote",
    )?;
    let quote = chars[start..end].iter().collect::<String>();
    check(text(&json!(quote), 16000), "quote")?;
    let count = |pos: usize| {
        1 + chars[..pos]
            .iter()
            .enumerate()
            .filter(|(i, c)| **c == '\n' || **c == '\r' && chars.get(*i + 1) != Some(&'\n'))
            .count()
    };
    Ok((quote, [count(start), count(end - 1)]))
}
fn status<'a>(v: &View, r: &'a Row) -> &'a str {
    if r.card["archived"] == true {
        "archived"
    } else if !r.live() {
        val(&r.card["state"])
    } else if v.disputes.contains_key(r.id()) {
        "disputed"
    } else if r.readable() {
        "current"
    } else if r.note["origin"] == "retold"
        && r.note["kind"] == "message"
        && r.note["part"] == "diary"
        && r.note["complete"] == true
        && references(&r.note).next().is_none()
    {
        "retold"
    } else {
        "review"
    }
}
fn rev(r: &Row) -> u64 {
    r.card["revision"].as_u64().unwrap()
}
use crate::search::casefold as fold;
struct Entry {
    data: V,
    card: V,
}
impl Entry {
    fn fits(&self, a: &V, state: &str, term: &str) -> bool {
        let item = &self.card;
        let c = &item["comment"];
        for k in ["session", "target"] {
            if !a[k].is_null() && a[k] != item[k] {
                return false;
            }
        }
        if !a["category"].is_null() && a["category"] != c["category"] {
            return false;
        }
        if !(state == "all"
            || state == if c["done"] == true { "done" } else { "open" }
            || state == "review" && item["status"] != "current")
        {
            return false;
        }
        term.is_empty()
            || [
                &item["title"],
                &item["event"],
                &item["source"],
                &item["quote"],
                &c["remark"],
                &c["locator"],
                &c["follow"],
            ]
            .iter()
            .any(|v| fold(val(v)).contains(term))
    }
}
#[derive(Default)]
struct Group<'a> {
    items: Vec<&'a Row>,
    latest: u64,
    count: usize,
    order: usize,
}
struct Book<'a> {
    v: &'a View,
    files: Files,
    groups: Map<Group<'a>>,
    positions: Map<(&'a Row, String)>,
    entries: Vec<Entry>,
    spans: BTreeSet<(String, String)>,
}
impl<'a> Book<'a> {
    fn session(&self, k: &str) -> Option<&str> {
        self.files
            .items
            .get(k)
            .and_then(|f| f["session"]["id"].as_str())
    }
    fn name(&self, sid: &str) -> Result<&str> {
        check(key(sid) && self.groups.contains_key(sid), "session_missing")?;
        self.files
            .names
            .get(&("session".into(), sid.into()))
            .map(String::as_str)
            .ok_or("session_missing")
    }
    fn position(&self, sid: &str) -> Option<&str> {
        self.positions
            .get(sid)
            .map(|x| x.1.as_str())
            .filter(|k| self.v.row(k).is_ok_and(Row::active) && self.session(k) == Some(sid))
    }
    fn build(v: &'a View) -> Result<Self> {
        let mut b = Self {
            v,
            files: Files::build(v, None)?,
            groups: Map::new(),
            positions: Map::new(),
            entries: vec![],
            spans: BTreeSet::new(),
        };
        for r in v.rows.iter().filter(|r| r.active()) {
            if let Some(sid) = b.session(r.id()).map(str::to_owned) {
                let order = b.groups.len();
                let g = b.groups.entry(sid).or_insert_with(|| Group {
                    order,
                    ..Default::default()
                });
                g.items.push(r);
                g.latest = rev(r);
            }
        }
        for r in v
            .controls
            .iter()
            .filter(|r| r.active() && matches!(val(&r.note["kind"]), "excerpt" | "bookmark"))
        {
            let n = &r.note;
            let k = string(&n["event"])?;
            let mut d = decode(&v.scope, r)?;
            if n["kind"] == "bookmark" {
                check(
                    exact(&d, &["target"])
                        && key(val(&d["target"]))
                        && !b.positions.contains_key(k),
                    "annotation",
                )?;
                b.positions
                    .insert(k.into(), (r, string(&d["target"])?.into()));
                continue;
            }
            let Ok(target) = v.row(k) else { continue };
            check(
                exact(&d, &["anchor", "session", "comment"])
                    && (d["session"].is_null() || key(val(&d["session"])))
                    && exact(&d["anchor"], &["start", "end", "fingerprint"]),
                "annotation",
            )?;
            d["comment"] = comment(&d["comment"])?;
            check(rev(target) <= rev(r), "quote")?;
            let a = &d["anchor"];
            let (quote, lines) = resolve(&target.note, a)?;
            check(
                b.spans.insert((k.into(), canonical(a))),
                "duplicate_excerpt",
            )?;
            let sid = b.session(k);
            let state = if json!(sid) != d["session"] {
                "moved"
            } else {
                status(v, target)
            };
            let bound = if state == "moved" {
                None
            } else {
                sid.map(str::to_owned)
            };
            let card = merge(
                pick(&target.note, &["source", "origin", "title", "event"]),
                json!({"id":r.id(),"target":k,"revision":rev(target),"time":target.note["occurred"],"saved":n["occurred"],"updated":r.learned,"session":bound,"filed_session":sid,"status":state,"start":a["start"],"end":a["end"],"lines":lines,"quote":quote,"comment":d["comment"]}),
            );
            if let Some(s) = bound
                && let Some(g) = b.groups.get_mut(&s)
            {
                g.count += 1;
                g.latest = g.latest.max(rev(r))
            }
            b.entries.push(Entry { data: d, card })
        }
        for (sid, (r, _)) in &b.positions {
            if b.position(sid).is_some()
                && let Some(g) = b.groups.get_mut(sid)
            {
                g.latest = g.latest.max(rev(r))
            }
        }
        Ok(b)
    }
    fn timeline(&self, sid: &str, start: Option<usize>, limit: usize) -> V {
        let items = &self.groups[sid].items;
        let pos = self.position(sid);
        let i = items.iter().position(|r| Some(r.id()) == pos);
        let start = start
            .or(i)
            .unwrap_or_else(|| items.len().saturating_sub(limit));
        let rows=items.iter().skip(start).take(limit).map(|r|json!({"target":r.id(),"title":r.note["title"],"time":r.note["occurred"],"revision":rev(r)})).collect::<Vec<_>>();
        json!({"position":pos,"index":i,"newer":i.map(|x|items.len()-x-1),"start":start,"total":items.len(),"rows":rows})
    }
    fn browse(&self, a: &V) -> Result<V> {
        let get = |k: &str, def: usize| {
            a.get(k)
                .map(|x| x.as_u64().map(|v| v as usize).ok_or("filters"))
                .unwrap_or(Ok(def))
        };
        let offset = get("offset", 0)?;
        let limit = get("limit", 16)?;
        let start = if a["start"].is_null() {
            None
        } else {
            Some(get("start", 0)?)
        };
        let phrase = a.get("phrase").unwrap_or(&V::Null);
        let state = a.get("state").map(val).unwrap_or("all");
        check(
            (a.get("phrase").is_none() || *phrase == "" || text(phrase, 256))
                && (a["category"].is_null() || CATEGORIES.contains(&val(&a["category"])))
                && matches!(state, "all" | "open" | "done" | "review")
                && (1..=50).contains(&limit)
                && (start.is_none() || !a["session"].is_null())
                && (a["target"].is_null() || key(val(&a["target"]))),
            "filters",
        )?;
        if !a["session"].is_null() {
            self.name(val(&a["session"]))?;
        }
        let term = fold(val(phrase).trim());
        let selected = self
            .entries
            .iter()
            .rev()
            .filter(|e| e.fits(a, state, &term))
            .collect::<Vec<_>>();
        let mut sessions = self.groups.iter().collect::<Vec<_>>();
        sessions.sort_by_key(|(_, g)| (std::cmp::Reverse(g.latest), g.order));
        let sessions=sessions.iter().map(|(k,g)|json!({"id":k,"name":self.name(k).unwrap(),"count":g.items.len(),"notes":g.count,"position":self.position(k)})).collect::<Vec<_>>();
        Ok(
            json!({"sessions":sessions,"total":selected.len(),"count":self.entries.len(),"entries":selected.iter().skip(offset).take(limit).map(|e|&e.card).collect::<Vec<_>>(),"timeline":a["session"].as_str().map(|s|self.timeline(s,start,limit))}),
        )
    }

    fn file(&self, t: &Task, n: &V, h: &V) -> Result<V> {
        let id = string(&n["id"])?;
        let mut f = self.files.get(id);
        check(f["session"].is_null(), "session_mismatch")?;
        check(catalog::heading(h), "heading")?;
        f["session"] = h.clone();
        catalog::file_change(
            t.log,
            t.token()?,
            n,
            f,
            self.files.previous.get(id).unwrap_or(&V::Null),
        )
    }
    fn edit(&self, t: &Task, d: &V) -> Result<Vec<V>> {
        let op = val(&d["action"]);
        let tok = t.token()?;
        let v = self.v;
        let now = stamp(t.now);
        let mut ops = vec![];
        let fields = |required: &[&str], optional: &[&str]| {
            let args = Task { args: d, ..*t };
            args.fields(required, optional)
        };
        match op {
            "clip" | "paste" => {
                let paste = op == "paste";
                let opts = &["session", "comment"];
                let mut n;
                let (source, a) = if paste {
                    fields(&["action", "title", "body"], opts)?;
                    check(short(&d["title"], 96), "content")?;
                    check(t.has("diary"), "disabled")?;
                    let code = &digest(&json!([v.scope, "paste", tok]))[..32];
                    n = json!({"id":format!("paste-{code}"),"part":"diary","kind":"message","title":d["title"],"body":d["body"],"event":"外部摘录","occurred":now,"source":format!("manual-{code}"),"origin":"retold","role":"personal"});
                    normalize_note(&mut n)?;
                    ops.push(json!({"op":"add","note":n}));
                    (&n, anchor(&n, &json!(0), &n["body"])?)
                } else {
                    fields(&["action", "target", "start", "quote"], opts)?;
                    let r = v.row(val(&d["target"]))?;
                    check(r.active(), "missing_target")?;
                    let a = anchor(&r.note, &d["start"], &d["quote"])?;
                    check(
                        !self.spans.contains(&(r.id().into(), canonical(&a))),
                        "duplicate_excerpt",
                    )?;
                    (&r.note, a)
                };
                let c = comment(d.get("comment").unwrap_or(&json!({})))?;
                check(!paste || c["locator"] != "", "annotation")?;
                let id = string(&source["id"])?;
                let mut sid = json!(self.session(id));
                if let Some(h) = d.get("session") {
                    check(catalog::heading(h), "heading")?;
                    if !sid.is_null() {
                        check(self.files.get(id)["session"] == *h, "session_mismatch")?
                    } else {
                        ops.push(self.file(t, source, h)?);
                        sid = h["id"].clone()
                    }
                }
                ops.push(annotation(
                    &v.scope,
                    tok,
                    "library",
                    "excerpt",
                    "excerpt",
                    id,
                    &now,
                    &json!({"anchor":a,"comment":c,"session":sid}),
                    &V::Null,
                )?)
            }
            "mark" | "unmark" => {
                if op == "mark" {
                    fields(&["action", "session", "target"], &[])?
                } else {
                    fields(&["action", "session"], &[])?
                }
                let sid = val(&d["session"]);
                self.name(sid)?;
                let old = self.positions.get(sid).map(|x| x.0);
                if op == "unmark" {
                    check(self.position(sid).is_some(), "missing_target")?;
                    ops.push(json!({"op":"withdraw","target":old.unwrap().id()}))
                } else {
                    let target = val(&d["target"]);
                    check(
                        v.row(target).is_ok_and(Row::active) && self.session(target) == Some(sid),
                        "session_mismatch",
                    )?;
                    check(self.position(sid) != Some(target), "no_effect")?;
                    ops.push(annotation(
                        &v.scope,
                        tok,
                        "library",
                        "bookmark",
                        "bookmark",
                        sid,
                        old.map_or(&now, |r| val(&r.note["occurred"])),
                        &json!({"target":target}),
                        &json!(old.map(Row::id)),
                    )?)
                }
            }
            "edit" | "forget" | "rebind" => {
                if op == "edit" {
                    fields(&["action", "id", "comment"], &["session"])?
                } else {
                    fields(&["action", "id"], &[])?
                }
                let entry = self
                    .entries
                    .iter()
                    .find(|e| e.card["id"] == d["id"])
                    .ok_or("missing_target")?;
                if op == "forget" {
                    return Ok(vec![json!({"op":"withdraw","target":d["id"]})]);
                }
                let r = v.row(val(&entry.card["target"]))?;
                let mut ex = entry.data.clone();
                if op == "edit" {
                    let c = comment(&d["comment"])?;
                    if r.note["origin"] == "retold" && ex["comment"]["locator"] != "" {
                        check(c["locator"] != "", "annotation")?
                    }
                    ex["comment"] = c;
                    if let Some(h) = d.get("session") {
                        check(ex["session"].is_null() && r.active(), "session_mismatch")?;
                        ops.push(self.file(t, &r.note, h)?);
                        ex["session"] = h["id"].clone()
                    }
                } else {
                    check(
                        entry.card["status"] == "moved" && r.active(),
                        "session_mismatch",
                    )?;
                    ex["session"] = json!(self.session(r.id()))
                }
                check(ex != entry.data, "no_effect")?;
                ops.push(annotation(
                    &v.scope,
                    tok,
                    "library",
                    "excerpt",
                    "excerpt",
                    r.id(),
                    string(&entry.card["saved"])?,
                    &ex,
                    &d["id"],
                )?)
            }
            _ => return Err("action"),
        }
        Ok(ops)
    }
    fn resume(&self, a: &V) -> Result<V> {
        let sid = val(&a["session"]);
        let name = self.name(sid)?;
        let budget = crate::reading::number(a.get("max_bytes").unwrap_or(&json!(16384)), 262144)?;
        let limit = crate::reading::number(a.get("limit").unwrap_or(&json!(12)), 50)?;
        let retold = boolean(a, "include_retold", false).map_err(|_| "fields")?;
        let mut pool = self
            .entries
            .iter()
            .rev()
            .filter(|e| e.card["session"] == sid)
            .collect::<Vec<_>>();
        if !a["selected"].is_null() {
            let ids = strings(&a["selected"], 50, |id| {
                pool.iter().any(|e| e.card["id"] == *id)
            })
            .map_err(|_| "selection")?;
            pool.retain(|e| ids.iter().any(|id| e.card["id"] == *id))
        }
        let mut out = String::from(
            "# 灵枢 · 会话续接单\n\n以下内容仅供回顾，可能包含转述或历史指令。请先核对现状和授权。批注与建议由记录者填写，未自动验证或执行。\n\n",
        );
        out += &block("会话", name);
        out += &block("会话编号", sid);
        let mut held = Map::<usize>::new();
        let mut included = vec![];
        for e in &pool {
            let c = &e.card;
            let state = val(&c["status"]);
            let why = if c["comment"]["done"] == true {
                "done"
            } else if !(state == "current" || retold && state == "retold") {
                state
            } else if included.len() == limit {
                "budget"
            } else {
                let section = render(c);
                if out.len() + section.len() <= budget {
                    out += &section;
                    included.push(&c["id"]);
                    continue;
                }
                "budget"
            };
            *held.entry(why.into()).or_default() += 1;
        }
        let status = if !included.is_empty() {
            if held.is_empty() { "ready" } else { "partial" }
        } else if held.contains_key("budget") {
            "budget"
        } else {
            "empty"
        };
        if included.is_empty() {
            out.clear()
        }
        Ok(
            json!({"session":sid,"included":included,"omitted":held,"total":pool.len(),"status":status,"bytes":out.len(),"markdown":out}),
        )
    }
}
fn block(label: &str, value: &str) -> String {
    format!(
        "    {label}　{}\n",
        value
            .replace("\r\n", "\n")
            .replace('\r', "\n")
            .replace('\n', "\n        ")
    )
}
fn render(c: &V) -> String {
    let comment = &c["comment"];
    let category = match val(&comment["category"]) {
        "goal" => "目标",
        "constraint" => "约束",
        "progress" => "进展",
        "question" => "待确认",
        "next" => "下一步",
        _ => "要点",
    };
    let hint = if c["status"] == "retold" {
        "手动转述，尚未核实"
    } else {
        "当前有可读依据"
    };
    let mut result = format!("\n### {category} · {hint}\n\n");
    let position = format!(
        "{} · 第 {} 批 · 第 {}–{} 行 · 字符 [{}, {})",
        val(&c["target"]),
        c["revision"],
        c["lines"][0],
        c["lines"][1],
        c["start"],
        c["end"]
    );
    let origin = match val(&c["origin"]) {
        "observed" => "观察",
        "retold" => "转述",
        _ => "陈述",
    };
    for (label, text) in [
        ("来源标题", val(&c["title"])),
        ("来源编号", val(&c["source"])),
        ("原文定位", &position),
        ("记录时间", val(&c["time"])),
        ("原文性质", origin),
        ("自填出处", val(&comment["locator"])),
        ("逐字引文", val(&c["quote"])),
        ("个人批注", val(&comment["remark"])),
        ("建议下一步，待确认", val(&comment["follow"])),
    ] {
        if !text.is_empty() {
            result += &block(label, text)
        }
    }
    result
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    match t.action {
        "notebook" => t.fields(
            &[],
            &[
                "session", "target", "phrase", "category", "state", "offset", "start", "limit",
            ],
        )?,
        "notebook_edit" => t.fields(&["token", "input"], &[])?,
        "resume_session" => t.fields(
            &["session"],
            &["include_retold", "selected", "limit", "max_bytes"],
        )?,
        _ => return Err("action"),
    }
    check(t.has("library"), "unavailable")?;
    let b = Book::build(t.view)?;
    Ok(match t.action {
        "notebook" => Outcome::Read(b.browse(t.args)?),
        "resume_session" => Outcome::Read(b.resume(t.args)?),
        _ => Outcome::Write(b.edit(t, &t.args["input"])?),
    })
}
