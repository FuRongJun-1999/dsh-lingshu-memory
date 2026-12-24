//! 分类、编目与检索条件。只在该次投影可见的记录上构造目录。
use crate::{
    Ledger, Result, check,
    codec::*,
    view::{Keys, Row, View},
};
use regex::Regex;
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, BTreeSet};

pub const FIELDS: [&str; 15] = [
    "collection",
    "part",
    "session",
    "person",
    "event",
    "object",
    "purpose",
    "tag",
    "topic",
    "kind",
    "origin",
    "status",
    "role",
    "source",
    "filed",
];
pub const MULTI: [&str; 6] = ["person", "topic", "object", "collection", "tag", "purpose"];
fn path_ok(v: &V) -> bool {
    short(v, 144)
        && v.as_str().is_some_and(|s| {
            s.split('/').count() <= 6 && s.split('/').all(|s| short(&json!(s), 48))
        })
}
pub(crate) fn heading(h: &V) -> bool {
    exact(h, &["id", "name"]) && id_str(&h["id"]).is_ok() && short(&h["name"], 64)
}
pub fn empty() -> V {
    json!({"session":null,"objects":[],"purposes":[],"collections":[],"tags":[],"function_name":"","identity":"","aliases":[]})
}
/// 功能名：还原编目字段。适用条件：旧版或新版编目对象。
/// 子功能：补齐缺省字段并验证层级、名称和唯一性。不适用条件：不采信未知字段。
pub fn filing(raw: &V) -> Result<V> {
    let mut f = empty();
    let m = f.as_object_mut().unwrap();
    for (k, v) in raw.as_object().ok_or("filing")? {
        *m.get_mut(k).ok_or("filing")? = v.clone()
    }
    check(f["session"].is_null() || heading(&f["session"]), "heading")?;
    let o = array(&f["objects"])?;
    check(
        o.len() <= 16
            && o.iter().all(heading)
            && o.iter()
                .map(|v| v["id"].as_str())
                .collect::<BTreeSet<_>>()
                .len()
                == o.len(),
        "heading",
    )?;
    for (key, n) in [("function_name", 64), ("identity", 48)] {
        check(f[key] == "" || short(&f[key], n), "filing")?
    }
    for key in ["purposes", "aliases", "tags", "collections"] {
        strings(&f[key], 16, |v| {
            if key == "collections" {
                path_ok(v)
            } else {
                short(v, 48) && (key != "aliases" || v.as_str().unwrap().chars().count() >= 2)
            }
        })
        .map_err(|_| "filing")?;
    }
    Ok(f)
}
/// 功能名：手动开启时自动补全编目。适用条件：已验证的原件和手填内容。
/// 子功能：忽略引用、代码、身份和歧义主题，保留人工选择。不适用条件：不推断个人身份。
pub fn complete(n: &V, f: &mut V) -> Result<()> {
    let h = Regex::new(r"^#{0,6}\s*(功能名|用途|别名|同义词|身份)\s*[:：]\s*(.*)$").unwrap();
    let mut fields = BTreeMap::<&str, BTreeSet<&str>>::new();
    let mut lines = vec![];
    let mut fence = None;
    for line in string(&n["body"])?.lines().map(str::trim) {
        if line.starts_with("```") || line.starts_with("~~~") {
            if fence.is_none() {
                fence = Some(&line[..3])
            } else if fence == Some(&line[..3]) {
                fence = None
            }
            continue;
        }
        if line.is_empty() || fence.is_some() || line.starts_with('>') {
            continue;
        }
        if let Some(c) = h.captures(line) {
            let k = c.get(1).unwrap().as_str();
            if k != "身份" {
                fields
                    .entry(if k == "同义词" { "别名" } else { k })
                    .or_default()
                    .insert(c.get(2).unwrap().as_str().trim());
            }
        } else {
            lines.push(line)
        }
    }
    if f["function_name"] == ""
        && let Some(s) = fields
            .get("功能名")
            .filter(|s| s.len() == 1)
            .and_then(|s| s.first())
        && short(&json!(s), 64)
    {
        f["function_name"] = json!(s)
    }
    let title = if f["function_name"] == "" {
        string(&n["title"])?
    } else {
        string(&f["function_name"])?
    };
    let body = format!("{title}\n{}", lines.join("\n"));
    let neg = Regex::new(r"(?:不|不用|无需|不必|不再|取消|禁止|没有|并非|不是|不要|未|无须)\s*$")
        .unwrap();
    let topics = [
        ("报销|报账|费用报支", "费用核算", ["费用结算", "报销凭证"]),
        ("寄存柜|行李寄存|存包处", "物品寄存", ["存包", "寄存处"]),
        (
            "体检预约|预约体检|健康检查",
            "健康管理",
            ["体检", "健康检查"],
        ),
        ("闭馆|休馆|暂停开放", "开放时间", ["不开门", "闭馆时间"]),
        ("会议纪要|会议记录", "会议归档", ["会议摘要", "会后记录"]),
        ("网络中断|断网|连不上网", "网络排查", ["掉线", "网络故障"]),
        (
            "数据备份|备份数据|备份文件",
            "数据保护",
            ["备份副本", "备份管理"],
        ),
        (
            "版本回滚|回退版本|回滚版本",
            "版本管理",
            ["版本回退", "恢复旧版"],
        ),
        ("合同续签|续签合同|合同续约", "合同管理", ["续约", "续签"]),
        (
            "工单转派|任务改派|任务转派",
            "任务交接",
            ["更换负责人", "任务移交"],
        ),
    ];
    let hit = topics
        .iter()
        .filter(|(pat, _, _)| {
            Regex::new(pat).unwrap().find_iter(&body).any(|m| {
                let before = &body[..m.start()];
                !neg.is_match(&before[before.char_indices().rev().nth(7).map_or(0, |x| x.0)..])
            })
        })
        .collect::<Vec<_>>();
    for (field, k) in [("aliases", "别名"), ("purposes", "用途")] {
        if !array(&f[field])?.is_empty() {
            continue;
        }
        if let Some(vals) = fields.get(k) {
            if vals.len() != 1 {
                continue;
            }
            let mut a = vec![];
            for word in vals
                .first()
                .unwrap()
                .split([',', '，', '、'])
                .map(str::trim)
            {
                if !a.contains(&word) {
                    a.push(word)
                }
            }
            if a.len() <= 16
                && a.iter()
                    .all(|s| short(&json!(s), 48) && (field != "aliases" || s.chars().count() >= 2))
            {
                f[field] = json!(a)
            }
        } else if let [(_, p, a)] = hit.as_slice() {
            f[field] = if k == "用途" { json!([p]) } else { json!(a) }
        }
    }
    Ok(())
}
fn seal(scope: &V, n: &V, prior: &V) -> String {
    digest(&json!([
        "catalog/1",
        scope,
        n["id"],
        n["part"],
        n["kind"],
        n["title"],
        n["event"],
        n["occurred"],
        n["body"],
        prior
    ]))
}
#[allow(clippy::too_many_arguments)]
pub fn annotation(
    scope: &V,
    token: &str,
    part: &str,
    kind: &str,
    title: &str,
    event: &str,
    when: &str,
    body: &V,
    prior: &V,
) -> Result<V> {
    check(key(token), "stamp")?;
    let id = format!(
        "{}-{}",
        kind,
        &digest(&json!([scope, token, kind, event]))[..32]
    );
    let mut n = json!({"id":id,"part":part,"kind":kind,"title":title,"body":canonical(body),"event":event,"occurred":normalized(when)?,"role":"control","complete":false});
    n["source"] = seal(scope, &n, prior).into();
    Ok(json!({"op":if prior.is_null(){"add"}else{"correct"},"target":prior,"note":n}))
}
pub fn decode(scope: &V, r: &Row) -> Result<V> {
    let n = &r.note;
    check(
        r.id().starts_with(&format!("{}-", string(&n["kind"])?))
            && n["until"].is_null()
            && n["source"] == seal(scope, n, &r.card["prior"]),
        "filing",
    )?;
    strict_json(string(&n["body"])?.as_bytes())
}
type Names = BTreeMap<(String, String), String>;
fn check_heads(f: &V, names: &mut Names, add: bool) -> Result<()> {
    for (field, h) in std::iter::once(("session", &f["session"]))
        .filter(|(_, h)| !h.is_null())
        .chain(array(&f["objects"])?.iter().map(|h| ("object", h)))
    {
        let k = (field.into(), string(&h["id"])?.into());
        if let Some(name) = names.get(&k) {
            check(h["name"] == *name, "heading_conflict")?
        }
        if add {
            names.insert(k, string(&h["name"])?.into());
        }
    }
    Ok(())
}
pub fn file_change(log: &Ledger, tok: &str, n: &V, mut f: V, prior: &V) -> Result<V> {
    check(
        !n.is_null() && n["role"] != "control" && (!prior.is_null() || f != empty()),
        "filing",
    )?;
    let mut names = Names::new();
    check_heads(&f, &mut names, true)?;
    if !names.is_empty() {
        for b in &log.commits {
            for c in array(&b["changes"])? {
                let prev = &c["note"];
                if prev["role"] == "control" && prev["kind"] == "filing" {
                    check_heads(
                        &filing(&strict_json(string(&prev["body"])?.as_bytes())?)?,
                        &mut names,
                        false,
                    )?
                }
            }
        }
    }
    for k in ["identity", "function_name", "aliases"] {
        if f[k] == "" || f[k] == json!([]) {
            f.as_object_mut().unwrap().remove(k);
        }
    }
    annotation(
        &log.scope,
        tok,
        string(&n["part"])?,
        "filing",
        "filing",
        string(&n["id"])?,
        string(&n["occurred"])?,
        &f,
        prior,
    )
}
#[derive(Default)]
pub struct Files {
    pub items: BTreeMap<String, V>,
    pub(crate) previous: BTreeMap<String, V>,
    pub(crate) names: Names,
}
impl Files {
    /// 功能名：读取可见编目。适用条件：当前投影已完成。
    /// 子功能：确认目标时间、部件、先后次序与标题约束。不适用条件：不把分类作为读取权限。
    pub fn build(v: &View, only: Option<&str>) -> Result<Self> {
        Self::restricted(v, only, None)
    }
    pub(crate) fn restricted(
        v: &View,
        only: Option<&str>,
        allowed: Option<&crate::view::Keys>,
    ) -> Result<Self> {
        let mut out = Self::default();
        for r in v
            .controls
            .iter()
            .filter(|r| r.active() && r.note["kind"] == "filing")
        {
            let n = &r.note;
            let k = string(&n["event"])?;
            if only.is_some_and(|x| x != k) || allowed.is_some_and(|ids| !ids.contains(k)) {
                continue;
            }
            let Ok(t) = v.row(k) else { continue };
            check(
                n["part"] == t.note["part"]
                    && n["occurred"] == t.note["occurred"]
                    && t.card["revision"].as_u64() <= r.card["revision"].as_u64()
                    && !out.items.contains_key(k),
                "filing",
            )?;
            let f = filing(&decode(&v.scope, r)?)?;
            check_heads(&f, &mut out.names, true)?;
            out.items.insert(k.into(), f);
            out.previous.insert(k.into(), n["id"].clone());
        }
        Ok(out)
    }
    pub fn get(&self, k: &str) -> V {
        self.items.get(k).cloned().unwrap_or_else(empty)
    }
}

fn valid(k: &str, v: &V) -> bool {
    let Some(s) = v.as_str() else { return false };
    match k {
        "session" | "person" | "object" | "source" | "kind" | "part" => key(s),
        "collection" => path_ok(v),
        "filed" => matches!(s, "yes" | "no"),
        "status" => matches!(
            s,
            "ready" | "disputed" | "pending" | "archived" | "historical"
        ),
        "origin" => matches!(
            s,
            "stated" | "observed" | "inferred" | "retold" | "imagined"
        ),
        "role" => matches!(s, "normal" | "duty" | "personal" | "review"),
        _ => text(v, if k == "event" { 96 } else { 48 }),
    }
}
pub fn checked(raw: &V) -> Result<V> {
    check(
        fields(raw, &["include", "exclude", "all", "since", "through"]),
        "filters",
    )?;
    let mut f = json!({"include":{},"exclude":{},"all":[]});
    f.as_object_mut()
        .unwrap()
        .extend(raw.as_object().unwrap().clone());
    for k in ["include", "exclude"] {
        check(fields(&f[k], &FIELDS), "filters")?;
        for (name, a) in f[k].as_object().unwrap() {
            let items = strings(a, 32, |v| valid(name, v)).map_err(|_| "filters")?;
            check(
                !items.is_empty()
                    && (k != "exclude"
                        || f["include"][name]
                            .as_array()
                            .is_none_or(|r| r.iter().all(|x| !a.as_array().unwrap().contains(x)))),
                "filters",
            )?
        }
    }
    strings(&f["all"], MULTI.len(), |k| {
        k.as_str()
            .is_some_and(|k| MULTI.contains(&k) && !f["include"][k].is_null())
    })
    .map_err(|_| "filters")?;
    for key in ["since", "through"] {
        if let Some(v) = f.get(key) {
            day(v.as_str().ok_or("date")?)?;
        }
    }
    check(
        f["since"].as_str().unwrap_or("") <= f["through"].as_str().unwrap_or("9999"),
        "date",
    )?;
    Ok(f)
}
pub fn recipe(raw: &V) -> Result<V> {
    check(
        exact(raw, &["filters", "phrase", "mode", "order", "history"])
            && matches!(raw["mode"].as_str(), Some("related" | "broad" | "exact"))
            && matches!(
                raw["order"].as_str(),
                Some("verified" | "all" | "attention")
            ),
        "filters",
    )?;
    check(
        (raw["phrase"] == "" || text(&raw["phrase"], 256))
            && (raw["history"] == false || raw["history"] == true && raw["order"] == "all"),
        "query",
    )?;
    let f = checked(&raw["filters"])?;
    check(
        raw["phrase"] != ""
            || f["include"] != json!({})
            || f["exclude"] != json!({})
            || f.get("since").is_some()
            || f.get("through").is_some(),
        "empty_search",
    )?;
    let mut r = raw.clone();
    r["filters"] = f;
    check(canonical(&r).chars().count() <= 14000, "filters")?;
    Ok(r)
}
fn saved(v: &View, parts: &[String]) -> Result<Vec<V>> {
    let mut out = vec![];
    for r in v
        .controls
        .iter()
        .filter(|r| r.active() && r.note["kind"] == "saved_search")
    {
        let data = decode(&v.scope, r)?;
        check(
            exact(&data, &["parts", "recipe"]) && short(&r.note["title"], 48),
            "filters",
        )?;
        let p = strings(&data["parts"], 64, |x| id_str(x).is_ok())?;
        check(p.iter().any(|s| s == "library"), "filters")?;
        if p.len() == parts.len() && p.iter().all(|s| parts.contains(s)) {
            let mut entry = recipe(&data["recipe"])?;
            entry["id"] = r.id().into();
            entry["name"] = r.note["title"].clone();
            out.push(entry)
        }
    }
    Ok(out)
}
pub fn edit(log: &Ledger, v: &View, parts: &[String], tok: &str, data: &V) -> Result<V> {
    if data["action"] == "refile" {
        check(exact(data, &["action", "id", "filing"]), "request")?;
        let k = id_str(&data["id"])?;
        let r = v.row(k)?;
        check(r.active(), "missing_target")?;
        let files = Files::build(v, Some(k))?;
        let f = filing(&data["filing"])?;
        check(f != files.get(k), "filing_unchanged")?;
        return file_change(
            log,
            tok,
            &r.note,
            f,
            files.previous.get(k).unwrap_or(&V::Null),
        );
    }
    check(parts.iter().any(|s| s == "library"), "unavailable")?;
    let s = saved(v, parts)?;
    if data["action"] == "forget" {
        check(
            exact(data, &["action", "id"]) && s.iter().any(|r| r["id"] == data["id"]),
            "missing_target",
        )?;
        return Ok(json!({"op":"withdraw","target":data["id"]}));
    }
    check(
        data["action"] == "remember"
            && exact(data, &["action", "name", "recipe"])
            && short(&data["name"], 48),
        "request",
    )?;
    let name = string(&data["name"])?;
    let clean = crate::search::clean;
    check(
        s.iter()
            .all(|r| clean(r["name"].as_str().unwrap()) != clean(name)),
        "search_name",
    )?;
    let mut p = parts.to_vec();
    p.sort();
    annotation(
        &v.scope,
        tok,
        "library",
        "saved_search",
        name,
        "saved_search",
        &stamp(v.at),
        &json!({"parts":p,"recipe":recipe(&data["recipe"])?}),
        &V::Null,
    )
}
/// 功能名：构造倒排分类与交叉计数。适用条件：单一视图、固定历史选项。
/// 子功能：按日期、排除项、匹配模式与集合层级过滤。不适用条件：不对正文进行分词。
pub struct Catalog<'a> {
    v: &'a View,
    pub files: Files,
    posts: BTreeMap<String, BTreeMap<String, Keys>>,
    dates: BTreeMap<String, String>,
    people: BTreeMap<String, V>,
    pairs: BTreeMap<(String, String), Keys>,
}
impl<'a> Catalog<'a> {
    pub fn build(v: &'a View, history: bool) -> Result<Self> {
        let files = Files::build(v, None)?;
        let mut posts = BTreeMap::new();
        for k in FIELDS {
            posts.insert(k.to_string(), BTreeMap::<String, Keys>::new());
        }
        let mut dates = BTreeMap::new();
        let empty = empty();
        for r in v.rows.iter().filter(|r| history || r.active()) {
            let k = r.id();
            let n = &r.note;
            let f = files.items.get(k).unwrap_or(&empty);
            dates.insert(k.into(), string(&r.card["time"])?[..10].into());
            let mut add = |name: &str, s: &str| {
                posts
                    .get_mut(name)
                    .unwrap()
                    .entry(s.into())
                    .or_default()
                    .insert(k.into());
            };
            for field in ["part", "kind", "event", "role", "origin", "source"] {
                add(field, string(&n[field])?)
            }
            let status = if r.card["archived"] == true {
                "archived"
            } else if !r.live() {
                "historical"
            } else if v.disputes.contains_key(k) {
                "disputed"
            } else if r.readable() {
                "ready"
            } else {
                "pending"
            };
            add("status", status);
            if let Some(s) = f["session"]["id"].as_str() {
                add("session", s)
            }
            for h in array(&f["objects"])? {
                add("object", string(&h["id"])?)
            }
            for t in array(&f["tags"])?.iter().chain(array(&n["tags"])?) {
                add("tag", string(t)?)
            }
            for p in array(&f["purposes"])? {
                add("purpose", string(p)?)
            }
            for c in array(&f["collections"])? {
                let path = string(c)?;
                for (i, _) in path.match_indices('/') {
                    add("collection", &path[..i])
                }
                add("collection", path)
            }
            add(
                "filed",
                if array(&f["collections"])?.is_empty() {
                    "no"
                } else {
                    "yes"
                },
            );
        }
        let mut people = BTreeMap::new();
        let mut pairs: BTreeMap<(String, String), Keys> = BTreeMap::new();
        if v.parts.iter().any(|s| s == "contacts") {
            let net = crate::network::Network::build(v)?;
            for ((p, k), topic) in crate::biography::topics(&net)? {
                if dates.contains_key(&k) {
                    posts
                        .get_mut("person")
                        .unwrap()
                        .entry(p.clone())
                        .or_default()
                        .insert(k.clone());
                    posts
                        .get_mut("topic")
                        .unwrap()
                        .entry(topic.clone())
                        .or_default()
                        .insert(k.clone());
                    pairs.entry((p, topic)).or_default().insert(k);
                }
            }
            people = net.people;
        }
        Ok(Self {
            v,
            files,
            posts,
            dates,
            people,
            pairs,
        })
    }
    fn base(&self, f: &V) -> Keys {
        let a = f["since"].as_str().unwrap_or("");
        let b = f["through"].as_str().unwrap_or("9999");
        let mut ids: Keys = self
            .dates
            .iter()
            .filter(|(_, d)| a <= d.as_str() && d.as_str() <= b)
            .map(|(k, _)| k.clone())
            .collect();
        for (field, values) in f["exclude"].as_object().unwrap() {
            for value in values.as_array().unwrap() {
                if let Some(x) = self.posts[field].get(value.as_str().unwrap()) {
                    ids.retain(|k| !x.contains(k))
                }
            }
        }
        ids
    }
    fn filter(&self, mut ids: Keys, inc: &V, every: &V) -> Keys {
        let all = |s: &str| every.as_array().unwrap().iter().any(|x| x == s);
        let dual = inc["topic"].is_array() && inc["person"].is_array();
        for (key, items) in inc.as_object().unwrap() {
            if dual && matches!(key.as_str(), "topic" | "person") {
                continue;
            }
            let values = items.as_array().unwrap();
            let ps = &self.posts[key];
            let every = all(key);
            ids.retain(|k| {
                let hit = |x: &V| ps.get(x.as_str().unwrap()).is_some_and(|s| s.contains(k));
                if every {
                    values.iter().all(hit)
                } else {
                    values.iter().any(hit)
                }
            })
        }
        if dual {
            let people = inc["person"].as_array().unwrap();
            let topics = inc["topic"].as_array().unwrap();
            ids.retain(|k| {
                let m = |p: &V| {
                    let ok = |t: &V| {
                        self.pairs
                            .get(&(p.as_str().unwrap().into(), t.as_str().unwrap().into()))
                            .is_some_and(|x| x.contains(k))
                    };
                    if all("topic") {
                        topics.iter().all(ok)
                    } else {
                        topics.iter().any(ok)
                    }
                };
                if all("person") {
                    people.iter().all(m)
                } else {
                    people.iter().any(m)
                }
            })
        }
        ids
    }
    pub fn describe(&self, raw: &V, parts: &[String], current: bool) -> Result<(Keys, V)> {
        let f = checked(raw)?;
        let base = self.base(&f);
        let inc = &f["include"];
        let every = &f["all"];
        let ids = self.filter(base.clone(), inc, every);
        let mut options = json!({});
        for (field, post) in &self.posts {
            let mut other = inc.clone();
            if !array(every)?.iter().any(|x| x == field) {
                other.as_object_mut().unwrap().remove(field);
            }
            let candidates = if &other == inc {
                ids.clone()
            } else {
                self.filter(base.clone(), &other, every)
            };
            let mut list = vec![];
            for (value, set) in post {
                let count = if (field == "topic" && other["person"].is_array())
                    || (field == "person" && other["topic"].is_array())
                {
                    let mut pair = other.clone();
                    if pair[field].is_null() {
                        pair[field] = json!([])
                    }
                    pair[field].as_array_mut().unwrap().push(json!(value));
                    self.filter(
                        candidates.intersection(set).cloned().collect(),
                        &pair,
                        every,
                    )
                    .len()
                } else {
                    candidates.intersection(set).count()
                };
                let mut item = json!({"value":value,"count":count});
                if matches!(field.as_str(), "session" | "object") {
                    item["name"] = json!(self.files.names[&(field.clone(), value.clone())])
                }
                if field == "person" {
                    for k in ["name", "code", "caption", "aliases"] {
                        item[k] = self.people[value][k].clone()
                    }
                }
                list.push(item)
            }
            list.sort_by_key(|x| std::cmp::Reverse(x["count"].as_u64().unwrap()));
            options[field] = json!(list);
        }
        let can = current && parts.iter().any(|s| s == "library");
        let desc = json!({"total":self.dates.len(),"selected":ids.len(),"options":options,"can_save":can,"saved":if can{saved(self.v,parts)?}else{vec![]}});
        Ok((ids, desc))
    }
    pub fn browse(&self, ids: &Keys, desc: V) -> V {
        let mut rows: Vec<_> = self
            .v
            .rows
            .iter()
            .filter(|r| ids.contains(r.id()))
            .collect();
        rows.sort_by(|a, b| {
            b.card["time"]
                .as_str()
                .cmp(&a.card["time"].as_str())
                .then_with(|| b.id().cmp(a.id()))
        });
        let mut flags = json!({});
        let mut outside = false;
        for k in ids {
            if let Some(g) = self.v.disputes.get(k) {
                outside |= !g.is_subset(ids);
                flags[k] = json!({"use":"review","readable":false})
            }
        }
        json!({"ids":rows.iter().map(|r|r.id()).collect::<Vec<_>>(),"disputed":flags!=json!({}),"flags":flags,"review_limited":outside,"review_outside":outside,"catalog":desc})
    }
}
