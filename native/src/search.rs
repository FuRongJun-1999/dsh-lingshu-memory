//! 本地词面匹配。先按部件、时间与读取资格过滤，再选取完整原文。
use crate::{
    Result, check,
    codec::*,
    view::{Keys, Row, View},
};
use regex::Regex;
mod registry;
pub(crate) use registry::search_slot;
pub use registry::{Horizon, Proposal, Ranker, Registry, Shelf, hybrid, hybrid_with};
use serde_json::{Value as V, json};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    sync::LazyLock,
};
use unicode_normalization::UnicodeNormalization;

/// 功能名：按 Unicode 完整大小写折叠。适用条件：兼容既有检索列及标题比较。
/// 子功能：保留大小写折叠与普通小写的差异。不适用条件：不自行改变空白及全半角。
pub(crate) fn casefold(s: &str) -> String {
    if s.is_ascii() {
        return s.to_ascii_lowercase();
    }
    static SPECIAL: LazyLock<HashMap<char, String>> =
        LazyLock::new(|| serde_json::from_str(include_str!("../assets/casefold.json")).unwrap());
    let mut result = String::with_capacity(s.len());
    for c in s.chars() {
        if c.is_ascii() {
            result.push(c.to_ascii_lowercase())
        } else if let Some(piece) = SPECIAL.get(&c) {
            result.push_str(piece)
        } else {
            result.extend(c.to_lowercase())
        }
    }
    result
}
pub(crate) fn fold(s: &str) -> String {
    casefold(&s.nfkc().collect::<String>())
}
pub(crate) fn clean(s: &str) -> String {
    fold(s).split_whitespace().collect::<Vec<_>>().join(" ")
}
fn names(r: &Row) -> Vec<String> {
    let n = &r.note;
    [&n["title"], &n["event"]]
        .into_iter()
        .chain(n["tags"].as_array().unwrap())
        .chain([&r.card["subject"]])
        .filter_map(V::as_str)
        .map(clean)
        .collect()
}
fn terms(s: &str, weight: usize, counts: &mut BTreeMap<String, usize>) -> usize {
    let mut prev = None;
    let mut size = 0;
    for c in s.chars() {
        if !c.is_alphanumeric() {
            prev = None;
            continue;
        }
        *counts.entry(c.to_string()).or_default() += weight;
        size += weight;
        if let Some(a) = prev {
            *counts.entry(format!("{a}{c}")).or_default() += weight;
            size += weight;
        }
        prev = Some(c)
    }
    size
}
static DRINK: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?:美式|拿铁|卡布奇诺|摩卡)(?:咖啡)?|咖啡|可乐|奶茶|红茶|绿茶|乌龙茶|茶").unwrap()
});
static SUGAR: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?P<no>(?:不要|不想|别|不|免|不需要|无需)(?:再)?(?:加|放|用)?(?:方|白|白砂)?糖|[无零0]糖)|(?:加|放|要|有)(?:方|白|白砂)?糖").unwrap()
});
static FILLER: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"平时|今天|长期|默认|这次|一般|通常|每次|喜欢|习惯|偏好|一杯|选择|想喝|[我喝点请要的都里只来]").unwrap()
});
fn drinks(s: &str) -> Vec<String> {
    DRINK
        .find_iter(s)
        .map(|m| {
            let k = m.as_str().trim_end_matches("咖啡");
            if k.is_empty() {
                "咖啡".into()
            } else {
                k.into()
            }
        })
        .collect()
}
fn choice(s: &str, fallback: Option<&String>) -> Option<(String, bool)> {
    let objects = drinks(s);
    let mut caps = SUGAR.captures_iter(s);
    let yes = caps.next()?.name("no").is_none();
    if objects.len() > 1
        || caps.next().is_some()
        || s.contains("要不要")
        || !FILLER
            .replace_all(&SUGAR.replace_all(&DRINK.replace_all(s, ""), ""), "")
            .is_empty()
    {
        return None;
    }
    Some((objects.first().or(fallback)?.clone(), yes))
}
fn supports(r: &Row, wanted: &str, yes: bool) -> bool {
    let agrees = |s: &str| {
        s == wanted
            || s == match wanted {
                "美式" | "拿铁" | "卡布奇诺" | "摩卡" => "咖啡",
                "红茶" | "绿茶" | "乌龙茶" => "茶",
                _ => "",
            }
    };
    let body =
        clean(&r.note["body"].as_str().unwrap().replace(['\r', '\n'], "。")).replace(' ', "");
    if [
        "除外", "除了", "除非", "但是", "例外", "改成", "改为", "不过", "如果", "?",
    ]
    .iter()
    .any(|p| body.contains(p))
    {
        return false;
    }
    let mut fallback = None;
    if let Some(s) = r.card["subject"].as_str() {
        let d = drinks(&clean(s));
        if d.len() != 1 || !agrees(&d[0]) {
            return false;
        }
        fallback = d.first().cloned()
    } else if drinks(&body).is_empty() {
        let labels = names(r).iter().flat_map(|s| drinks(s)).collect::<Keys>();
        if labels.len() == 1 {
            fallback = labels.first().cloned()
        }
    }
    let mut hit = false;
    for s in body
        .split([',', ';', '。', '；', '!', '！', '\n'])
        .filter(|s| s.contains("糖"))
    {
        let Some((obj, val)) = choice(s, fallback.as_ref()) else {
            return false;
        };
        if agrees(&obj) {
            if val != yes {
                return false;
            }
            hit = true
        }
    }
    hit
}
fn age_bonus(n: &V, at: Time) -> Result<f64> {
    let age = (at - instant(string(&n["occurred"])?)?)
        .num_microseconds()
        .unwrap_or_default()
        .max(0) as f64
        / 86_400_000_000.;
    Ok(match val(&n["role"]) {
        "duty" => 0.25,
        "personal" => 0.,
        _ => 0.1 * 2f64.powf(-age / 14.),
    })
}
#[derive(Clone)]
struct Hit<'a> {
    r: &'a Row,
    score: f64,
    candidate: bool,
}
/// 功能名：计算普通、精确与宽松检索的分值。适用条件：同部件已过滤候选。
/// 子功能：统一字符，计算单字、二元词频和标题权重，复核饮品偏好方向。不适用条件：不据此裁决可信度。
fn rank<'a>(rows: &[&'a Row], phrase: &str, mode: &str, at: Time) -> Vec<Hit<'a>> {
    let q = clean(phrase);
    let mut wanted = BTreeMap::new();
    terms(&q, 1, &mut wanted);
    let pairs = wanted
        .keys()
        .filter(|k| k.chars().count() == 2)
        .collect::<Vec<_>>();
    let literal = mode == "exact" || mode == "related" && pairs.is_empty();
    let mut result = vec![];
    let mut stats = vec![];
    let mut frequencies = HashMap::<String, usize>::new();
    let mut total = 0;
    for &r in rows {
        let labels = names(r);
        let body = clean(r.note["body"].as_str().unwrap());
        let any = labels.iter().any(|s| s.contains(&q));
        let inside = body.contains(&q);
        if literal || wanted.is_empty() {
            if !any && !inside {
                continue;
            }
            let base = if q.is_empty() {
                1.
            } else if labels.contains(&q) {
                6.
            } else if any {
                5.
            } else {
                4.
            };
            let bonus = age_bonus(&r.note, at).unwrap_or_default();
            result.push(Hit {
                r,
                score: base + bonus,
                candidate: false,
            });
            continue;
        }
        if mode == "related"
            && !pairs
                .iter()
                .any(|p| body.contains(*p) || labels.iter().any(|s| s.contains(*p)))
        {
            continue;
        }
        let mut tf = BTreeMap::new();
        let mut size = terms(&body, 1, &mut tf);
        for field in &labels {
            size += terms(field, 2, &mut tf)
        }
        tf.retain(|k, _| wanted.contains_key(k));
        for k in tf.keys() {
            *frequencies.entry(k.clone()).or_default() += 1
        }
        let bonus = if labels[1..].contains(&q) {
            8.
        } else if any || inside {
            4.
        } else {
            0.
        };
        total += size;
        stats.push((r, tf, size, q == labels[0], bonus));
    }
    let num = stats.len() as f64;
    let mean = if total == 0 { 1.0 } else { total as f64 / num };
    for (r, tf, size, exact, bonus) in stats {
        if tf.is_empty() {
            continue;
        }
        let norm = 0.4 + 0.6 * size as f64 / mean;
        let score = if exact {
            1e6
        } else {
            bonus
                + tf.iter()
                    .map(|(k, &f)| {
                        let count = frequencies[k] as f64;
                        let w = if k.chars().count() == 2 { 1. } else { 0.2 };
                        w * ((num - count + 0.5) / (count + 0.5)).ln_1p() * 2.2 * f as f64
                            / (f as f64 + 1.2 * norm)
                    })
                    .sum::<f64>()
        };
        result.push(Hit {
            r,
            score,
            candidate: false,
        })
    }
    let compact = q.replace(' ', "");
    if compact.contains('糖') && DRINK.is_match(&compact) {
        let p = choice(&compact, None);
        let accepts = |r: &Row| p.as_ref().is_some_and(|(obj, yes)| supports(r, obj, *yes));
        let mut seen = HashSet::new();
        for h in &mut result {
            h.candidate = !accepts(h.r);
            seen.insert(h.r.id());
        }
        if mode != "exact" {
            for &r in rows {
                if !seen.contains(r.id()) && accepts(r) {
                    result.push(Hit {
                        r,
                        score: 1.,
                        candidate: false,
                    })
                }
            }
        }
    }
    result
}
fn ordered(a: &Hit, b: &Hit) -> std::cmp::Ordering {
    a.candidate
        .cmp(&b.candidate)
        .then(b.score.total_cmp(&a.score))
        .then_with(|| b.r.card["time"].as_str().cmp(&a.r.card["time"].as_str()))
        .then(a.r.id().cmp(b.r.id()))
}
pub fn blank(status: &str) -> V {
    json!({"status":status,"hits":[],"matched":0,"bytes_used":0,"omitted":0,"disputes":0,"reviews":[],"evidence_count":0,"duplicates":0,"weak":0,"review_limited":false,"ranked":0,"review_outside":false})
}
fn document(r: &Row) -> V {
    let mut doc = json!({"subject":r.card["subject"]});
    for k in [
        "id", "kind", "title", "body", "event", "tags", "occurred", "due", "role",
    ] {
        doc[k] = r.note[k].clone()
    }
    doc
}
fn hit(r: &Row, score: f64, candidate: bool, dispute: bool) -> V {
    json!({"document":document(r),"score":score,"belief":r.card["belief"],"use":if dispute{json!("review")}else if candidate{json!("candidate")}else{r.card["use"].clone()}})
}
#[derive(Clone, Copy)]
pub struct Query<'a> {
    pub phrase: &'a str,
    pub mode: &'a str,
    pub history: bool,
    pub inspect: bool,
    pub limit: usize,
    pub bytes: usize,
    pub within: Option<&'a Keys>,
}
impl Query<'_> {
    /// 功能名：按部件挑选整份命中。适用条件：版本、部件和筛选范围均已核定。
    /// 子功能：分别排序可读与争议内容，核对成组预算、重复和来源。不适用条件：不拆开争议组交付。
    pub fn part(&self, v: &View, p: &str) -> Result<V> {
        self.project(v, p, None, None, false)
    }
    fn project(
        &self,
        v: &View,
        p: &str,
        filings: Option<(&crate::catalog::Files, &crate::recall::CueQuery)>,
        shelf: Option<&Shelf>,
        slot: bool,
    ) -> Result<V> {
        self.validate()?;
        self.ranked(v, p, filings, shelf, slot)
    }
    fn validate(&self) -> Result<()> {
        check(
            self.phrase.is_empty() || text(&json!(self.phrase), 256),
            "query",
        )?;
        check(self.limit <= 100 && self.bytes <= 262144, "budget")?;
        check(!self.history || self.inspect, "query")?;
        check(
            matches!(self.mode, "related" | "broad" | "exact"),
            "match_mode",
        )?;
        Ok(())
    }
    fn ranked(
        &self,
        v: &View,
        p: &str,
        filings: Option<(&crate::catalog::Files, &crate::recall::CueQuery)>,
        shelf: Option<&Shelf>,
        slot: bool,
    ) -> Result<V> {
        if self.limit == 0 || self.bytes == 0 {
            return Ok(blank("budget"));
        }
        let mut normal = vec![];
        let mut pending = vec![];
        let mut docs = BTreeMap::new();
        for r in &v.rows {
            if r.note["part"] != p
                || !self.history && !r.active()
                || self.within.is_some_and(|s| !s.contains(r.id()))
            {
                continue;
            }
            if !self.inspect && !r.readable() {
                if slot || shelf.is_some_and(|s| s.review_ranker.is_none() && !s.builtin_review) {
                    continue;
                }
                if !v
                    .disputes
                    .get(r.id())
                    .is_some_and(|g| g.iter().all(|id| v.row(id).is_ok_and(Row::live)))
                {
                    continue;
                }
                pending.push(r);
            } else {
                normal.push(r)
            }
            docs.insert(r.id(), r);
        }
        let mut results = if let Some(reader) = shelf {
            let mut matches = if normal.is_empty() && self.within.is_some() && !slot {
                vec![]
            } else {
                let Ok(entries) = reader.propose(self, &normal, v.at, false) else {
                    return Ok(blank("invalid"));
                };
                entries
            };
            if !pending.is_empty() {
                let Ok(extra) = reader.propose(self, &pending, v.at, true) else {
                    return Ok(blank("invalid"));
                };
                matches.extend(extra);
            }
            matches
        } else {
            let mut matches = rank(&normal, self.phrase, self.mode, v.at);
            matches.extend(rank(&pending, self.phrase, self.mode, v.at));
            matches
        };
        if let Some((files, cue)) = filings {
            let seen = results.iter().map(|h| h.r.id()).collect::<HashSet<_>>();
            for &r in &normal {
                if r.readable()
                    && !seen.contains(r.id())
                    && let Some(f) = files.items.get(r.id())
                {
                    let score = cue.score("", f, &[]);
                    if score > 0 {
                        results.push(Hit {
                            r,
                            score: score as f64,
                            candidate: true,
                        })
                    }
                }
            }
        }
        results.sort_by(ordered);
        let scores: HashMap<_, _> = results.iter().map(|x| (x.r.id(), x)).collect();
        let (mut groups, mut copies, mut sources) =
            (HashSet::new(), HashSet::new(), HashSet::new());
        let (mut bytes, mut omitted, mut duplicates, mut charged) = (0, 0, 0, 0);
        let (mut hits, mut reviews) = (Vec::new(), Vec::new());
        let mut limited = false;
        let mut outside = false;
        let weak = results
            .iter()
            .filter(|x| x.candidate && !v.disputes.contains_key(x.r.id()))
            .count();
        for h in &results {
            let k = h.r.id();
            let mut unit = vec![h.r];
            let dispute = v.disputes.get(k);
            if let Some(group) = dispute {
                if !groups.insert(group) {
                    continue;
                }
                unit.extend(
                    group
                        .iter()
                        .filter(|id| *id != k)
                        .filter_map(|x| docs.get(x.as_str()).copied()),
                );
                limited |= unit.len() != group.len();
                outside |= self.within.is_some_and(|s| !group.is_subset(s));
                if !self.inspect && unit.len() != group.len() {
                    omitted += unit.len();
                    continue;
                }
            } else if !self.inspect {
                if h.candidate {
                    continue;
                }
                if h.r.root()
                    && h.r.note["against"] == json!([])
                    && !copies.insert(h.r.origin_key())
                {
                    duplicates += 1;
                    continue;
                }
            }
            let cost = unit
                .iter()
                .map(|r| r.note["body"].as_str().unwrap().len())
                .sum::<usize>();
            if charged + unit.len() > self.limit || bytes + cost > self.bytes {
                limited |= dispute.is_some();
                omitted += unit.len();
                continue;
            }
            charged += unit.len();
            bytes += cost;
            let group = unit
                .iter()
                .map(|r| {
                    let sc = scores.get(r.id());
                    let item = hit(
                        r,
                        sc.map_or(0., |x| x.score),
                        sc.is_some_and(|x| x.candidate),
                        dispute.is_some(),
                    );
                    if item["use"] == "ready" && r.readable() && r.root() {
                        sources.insert(&r.note["source"]);
                    }
                    item
                })
                .collect::<Vec<_>>();
            if dispute.is_some() && !self.inspect {
                reviews.push(group)
            } else {
                hits.extend(group)
            }
        }
        let status = if results.is_empty() {
            "unknown"
        } else if hits.is_empty() {
            if !groups.is_empty() || weak > 0 && omitted == 0 {
                "review"
            } else {
                "budget"
            }
        } else if omitted > 0 || !groups.is_empty() && !self.inspect {
            "partial"
        } else {
            "found"
        };
        Ok(
            json!({"status":status,"hits":hits,"matched":charged+omitted+duplicates+if self.inspect{0}else{weak},"bytes_used":bytes,"omitted":omitted,"disputes":groups.len(),"reviews":reviews,"evidence_count":sources.len(),"duplicates":duplicates,"weak":weak,"review_limited":limited,"ranked":docs.len(),"review_outside":outside}),
        )
    }
}
/// 功能名：合并本机多部件搜索。适用条件：已知命中所属视图和当前范围。
/// 子功能：跨部件稳定排序，争议成员相邻，正文留到原件读取。不适用条件：不借检索分数代替读权。
pub fn find(v: &View, parts: &[String], args: &V, within: Option<&Keys>) -> Result<V> {
    Ok(detailed(v, parts, args, within)?.0)
}
pub(crate) fn detailed(
    v: &View,
    parts: &[String],
    args: &V,
    within: Option<&Keys>,
) -> Result<(V, Vec<V>, Keys)> {
    let mut required = Keys::new();
    let order = args.get("order").map(string).transpose()?.unwrap_or("all");
    check(matches!(order, "all" | "verified" | "attention"), "query")?;
    let number = |k: &str, default: usize| {
        args.get(k)
            .map(|n| n.as_u64().ok_or("budget").map(|v| v as usize))
            .unwrap_or(Ok(default))
    };
    let query = Query {
        phrase: string(&args["phrase"])?,
        mode: args
            .get("mode")
            .map(string)
            .transpose()?
            .unwrap_or("related"),
        history: args["history"].as_bool().ok_or("query")?,
        inspect: order == "all",
        limit: number("limit", 50)?,
        bytes: number("bytes", 262144)?,
        within,
    };
    let mut output = json!({"subject":args["subject"],"ambiguous":false,"flags":{},"failed":[],"disputed":false,"review_limited":false,"review_outside":false,"ranked":0,"matched":0,"omitted":0,"duplicates":0,"weak":0});
    let mut hits = vec![];
    let filing = if query.mode == "related"
        && query.inspect
        && !query.history
        && !query.phrase.is_empty()
        && query.limit > 0
        && query.bytes > 0
        && v.controls.iter().any(|r| r.note["kind"] == "filing")
    {
        Some((
            crate::catalog::Files::build(v, None)?,
            crate::recall::CueQuery::new(query.phrase),
        ))
    } else {
        None
    };
    for p in parts {
        let res = query.project(v, p, filing.as_ref().map(|(f, q)| (f, q)), None, false)?;
        for k in ["ranked", "matched", "omitted", "duplicates", "weak"] {
            output[k] = json!(output[k].as_u64().unwrap() + res[k].as_u64().unwrap());
        }
        for k in ["review_limited", "review_outside"] {
            if res[k] == true {
                output[k] = true.into()
            }
        }
        if res["disputes"] != 0 {
            output["disputed"] = true.into()
        }
        delivered(&res, &mut required)?;
        hits.extend(array(&res["hits"])?.clone())
    }
    hits.sort_by(|a, b| {
        (a["use"] == "candidate")
            .cmp(&(b["use"] == "candidate"))
            .then_with(|| {
                b["score"]
                    .as_f64()
                    .unwrap()
                    .total_cmp(&a["score"].as_f64().unwrap())
            })
    });
    let mut groups = HashMap::<&Keys, usize>::new();
    let mut units = Vec::<Vec<String>>::new();
    let mut sources = HashSet::new();
    let mut n = 0;
    for h in &hits {
        let k = string(&h["document"]["id"])?;
        let r = v.row(k)?;
        let group = if let Some(g) = v.disputes.get(k) {
            let i = *groups.entry(g).or_insert_with(|| {
                units.push(vec![]);
                n += 1;
                units.len() - 1
            });
            let number = if let Some(first) = units[i].first() {
                output["flags"][first]["dispute"].clone()
            } else {
                json!(n)
            };
            units[i].push(k.into());
            number
        } else {
            units.push(vec![k.into()]);
            V::Null
        };
        let read = r.readable() && h["use"] == "ready";
        if read && r.root() {
            sources.insert(&r.note["source"]);
        }
        output["flags"][k] = json!({"use":h["use"],"dispute":group,"belief":r.card["belief"],"state":r.card["state"],"readable":read});
    }
    output["ids"] = if order == "attention" {
        crate::attention::order(v, query.phrase, &hits)?
            .into_iter()
            .map(|p| p["id"].clone())
            .collect()
    } else {
        json!(units.into_iter().flatten().collect::<Vec<_>>())
    };
    output["evidence_count"] = json!(sources.len());
    Ok((output, hits, required))
}

/// 功能名：原句相邻双字匹配。适用条件：变更线索、提及和证据筛选。
/// 子功能：按 Unicode 字符取相邻片段并去重。不适用条件：不替代检索器的分词权重。
pub(crate) fn tokens(s: &str) -> Keys {
    let s = clean(s);
    let letters = s.chars().collect::<Vec<_>>();
    if letters.len() < 2 {
        return if letters.is_empty() {
            Keys::new()
        } else {
            Keys::from([s])
        };
    }
    letters.windows(2).map(|w| w.iter().collect()).collect()
}

/// 功能名：在已授权的对话轮次上复用部件检索。适用条件：扩展对话阅读预算。
/// 子功能：仅以正文和原发言时刻计分，保留原位置。不适用条件：不把临时文档写入资料库。
pub(crate) fn rank_turns(phrase: &str, at: Time, rows: &[(usize, &str, Time)]) -> Vec<usize> {
    let docs=rows.iter().map(|(i,body,t)|Row{
        note:json!({"id":i.to_string(),"body":body,"title":"","event":"","tags":[],"occurred":stamp(*t),"role":"normal"}),
        card:V::Null,utterance:V::Null,learned:V::Null
    }).collect::<Vec<_>>();
    let mut hits = rank(&docs.iter().collect::<Vec<_>>(), phrase, "related", at)
        .into_iter()
        .map(|h| (h.score, h.r.id().parse::<usize>().unwrap()))
        .collect::<Vec<_>>();
    hits.sort_by(|a, b| b.partial_cmp(a).unwrap());
    hits.into_iter().take(30).map(|(_, i)| i).collect()
}

/// 在一个已打开的资料库内执行带范围的检索。直接提供目录条件，由本次时点的投影决定交集。
pub struct Lookup<'a> {
    pub part: &'a str,
    pub parts: &'a [String],
    pub at: Time,
    pub known: Time,
    pub subject: Option<&'a str>,
    pub query: Query<'a>,
    pub filters: Option<&'a V>,
    pub checkpoint: Option<&'a str>,
}
pub(crate) fn delivered(result: &V, ids: &mut Keys) -> Result<()> {
    for group in std::iter::once(&result["hits"]).chain(array(&result["reviews"])?.iter()) {
        for hit in array(group)? {
            ids.insert(string(&hit["document"]["id"])?.to_owned());
        }
    }
    Ok(())
}
impl Lookup<'_> {
    pub fn search(&self, store: &crate::Journal) -> Result<V> {
        check(key(self.part), "query")?;
        if self.query.bytes == 0 || self.query.limit == 0 {
            return Ok(blank("budget"));
        }
        if !self.parts.iter().any(|s| s == self.part) {
            return Ok(blank("unavailable"));
        }
        let (log, projection) = store.indexed()?;
        check(
            self.checkpoint.is_none_or(|k| log.includes(k)),
            "history_changed",
        )?;
        let mut v = View::build(&log, self.at, self.known, self.subject, self.parts)?;
        if self.subject.is_none() {
            let names = v.subjects(self.query.phrase);
            if names.len() > 1 {
                projection.certify(store, &log, &v, &Keys::new())?;
                return Ok(blank("review"));
            }
            if let Some(name) = names.first() {
                v = View::build(&log, self.at, self.known, Some(name), self.parts)?
            }
        }
        let selected = self
            .filters
            .map(|filters| {
                crate::catalog::Catalog::build(&v, self.query.history)?
                    .describe(filters, self.parts, false)
                    .map(|r| r.0)
            })
            .transpose()?;
        let intersection = self
            .query
            .within
            .zip(selected.as_ref())
            .map(|(x, y)| x.intersection(y).cloned().collect::<Keys>());
        let q = Query {
            within: intersection
                .as_ref()
                .or(selected.as_ref())
                .or(self.query.within),
            ..self.query
        };
        let result = q.part(&v, self.part)?;
        let mut ids = Keys::new();
        delivered(&result, &mut ids)?;
        projection.certify(store, &log, &v, &ids)?;
        Ok(result)
    }
}
