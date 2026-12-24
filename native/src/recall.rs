//! 原文检索与编目弱线索。复合条件必须在同一分句内成立。
use crate::{
    clues::{cue, full, hit},
    codec::*,
    search::clean,
    signals::{DEFAULT, Lexicon, TECH},
};
use regex::Regex;
use serde_json::Value as V;

fn word(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '_'
}
fn tight(mut chars: impl Iterator<Item = char>) -> bool {
    match chars.next() {
        Some('.' | '-') => chars.next().is_some_and(word),
        Some(c) => word(c),
        None => false,
    }
}
fn contains(q: &str, field: &str) -> bool {
    if q.is_empty() || !field.contains(q) {
        return false;
    }
    let (start, end) = (
        q.chars().next().is_some_and(word),
        q.chars().next_back().is_some_and(word),
    );
    if !start && !end {
        return true;
    }
    field.char_indices().any(|(i, _)| {
        field[i..].starts_with(q)
            && (!start || !tight(field[..i].chars().rev()))
            && (!end || !tight(field[i + q.len()..].chars()))
    })
}
fn covered(q: &str, fields: &[String]) -> bool {
    if full("recall.han", q).is_none() {
        return false;
    }
    let pos = q
        .char_indices()
        .map(|p| p.0)
        .chain([q.len()])
        .collect::<Vec<_>>();
    let mut reachable = vec![0];
    for j in 2..pos.len() {
        if reachable
            .iter()
            .any(|&i| i + 2 <= j && fields.iter().any(|f| f.contains(&q[pos[i]..pos[j]])))
        {
            reachable.push(j)
        }
    }
    *reachable.last().unwrap() == pos.len() - 1
}
fn many<'a>(f: &'a V, k: &str) -> impl Iterator<Item = &'a str> {
    f[k].as_array().into_iter().flatten().filter_map(V::as_str)
}
pub(crate) fn cue_fields(f: &V) -> Vec<String> {
    [val(&f["function_name"]), val(&f["identity"])]
        .into_iter()
        .chain(many(f, "purposes"))
        .chain(many(f, "aliases"))
        .filter(|s| !s.is_empty())
        .map(clean)
        .collect()
}
fn weekday(c: &fancy_regex::Captures<'_, str>) -> String {
    let week = c.get(1).map_or("", |m| m.as_str());
    format!(
        "{}{}",
        if week == "这" { "本" } else { week },
        if &c[2] == "天" { "日" } else { &c[2] }
    )
}
fn assigned(s: &str, actor: &str, verb: &str) -> bool {
    let Some((before, after)) = s.split_once(verb) else {
        return false;
    };
    if after.contains(verb) {
        return false;
    }
    let left = cue("recall.day").replace_all(before, " ");
    let mut left = left.trim_end();
    if !left.ends_with(actor)
        && let Some(x) = left.strip_suffix("本人")
    {
        left = x.trim_end()
    }
    let Some(lead) = left.strip_suffix(actor) else {
        return false;
    };
    (lead.is_empty() || lead.ends_with([' ', '由', '让', '是', ':']))
        && !hit("recall.denial", &lead.replace(' ', ""))
}
pub(crate) struct Compound {
    pub terms: Vec<String>,
    day: String,
    actor: String,
    action: String,
    purpose: String,
    code: String,
    marker: Option<Regex>,
}
impl Compound {
    fn parse(raw: &str, question: bool) -> Option<Self> {
        if !(4..=96).contains(&raw.chars().count()) || !rx!(r"^[一-鿿a-z0-9_. -]+$").is_match(raw)
        {
            return None;
        }
        let without = cue("recall.ask").replace(raw, "");
        let text = cue("recall.end").replace(&without, "");
        let text = text.trim();
        let wrapped = text != raw;
        if !wrapped && !question
            || rx!("不|没|除了|排除|或者|还是|以及|分别|取消|撤回|更正|改期|几号|哪天|几月|哪一年")
                .is_match(text)
        {
            return None;
        }
        let mut days = cue("recall.day").captures_iter(text).flatten();
        let mut codes = cue("recall.code").find_iter(text).flatten();
        let mut purposes = cue("recall.purpose").captures_iter(text).flatten();
        let day = days.next().map(|c| weekday(&c)).unwrap_or_default();
        let code = codes
            .next()
            .map(|m| m.as_str().to_owned())
            .unwrap_or_default();
        let purpose = purposes.next().map(|c| c[1].to_owned()).unwrap_or_default();
        if days.next().is_some() || codes.next().is_some() || purposes.next().is_some() {
            return None;
        }
        if !code.is_empty() && (code.len() < 2 || !code.chars().any(|c| c.is_ascii_alphabetic())) {
            return None;
        }
        let text = cue("recall.purpose").replace_all(text, " ");
        let text = cue("recall.day").replace_all(&text, " ");
        let mut text = cue("recall.code").replace_all(&text, " ").into_owned();
        let (actor, action) = if let Some(c) = cue("recall.task").captures(text.as_str()).ok()? {
            let a = c[1].to_string();
            let b = c[2].to_string();
            text.replace_range(c.get(0).unwrap().range(), " ");
            (a, b)
        } else {
            (String::new(), String::new())
        };
        if actor.is_empty() && purpose.is_empty() && code.is_empty() && (!wrapped || day.is_empty())
        {
            return None;
        }
        let terms = text
            .split([' ', '的'])
            .filter(|x| !x.is_empty())
            .map(|s| TECH.fold(s))
            .collect::<Vec<_>>();
        if terms.is_empty()
            || terms.len() > 6
            || terms.iter().any(|t| !rx!("^[一-鿿]{2,24}$").is_match(t))
        {
            return None;
        }
        let marker = if purpose.is_empty() {
            None
        } else {
            Some(Regex::new(&format!("(?:用于|用来) *(?:(?:日常|例行|定期|常规|临时|自动|手动|每日|每周|每月) *的? *)?{}",regex::escape(&purpose))).ok()?)
        };
        Some(Self {
            terms,
            day,
            actor,
            action,
            purpose,
            code,
            marker,
        })
    }
    pub fn anchors(&self) -> Vec<String> {
        self.terms
            .iter()
            .chain([&self.actor, &self.action, &self.code])
            .filter(|x| !x.is_empty())
            .map(|s| s.chars().take(2).collect())
            .collect()
    }
    fn matches(&self, body: &str, f: &V, cues: &[String]) -> bool {
        let mut clauses = cue("recall.break")
            .split(body)
            .flatten()
            .collect::<Vec<_>>();
        let mut denied = false;
        if let Some(marker) = &self.marker {
            let filed = many(f, "purposes").any(|p| clean(p) == self.purpose);
            let mut positive = vec![];
            for clause in &clauses {
                let mut start = 0;
                for m in marker.find_iter(clause) {
                    if hit("recall.denial", &clause[start..m.start()].replace(' ', "")) {
                        denied = true;
                        start = 0;
                        break;
                    }
                    start = m.end();
                }
                if start > 0 {
                    positive.push(*clause)
                }
            }
            if !filed || denied {
                clauses = positive
            }
        }
        let mut fields = vec![String::new()];
        if !denied {
            fields.extend(cues.iter().map(|s| TECH.fold(s)))
        }
        for clause in clauses.into_iter().filter(|x| !x.is_empty()) {
            if !self.day.is_empty() {
                let mut days = cue("recall.day")
                    .captures_iter(clause)
                    .flatten()
                    .map(|c| weekday(&c));
                if days.next().as_ref() != Some(&self.day) || days.any(|s| s != self.day) {
                    continue;
                }
            }
            if !self.code.is_empty() && !contains(&self.code, clause) {
                continue;
            }
            if !self.actor.is_empty() && !assigned(clause, &self.actor, &self.action) {
                continue;
            }
            fields[0] = TECH.fold(clause);
            if self
                .terms
                .iter()
                .all(|t| fields.iter().any(|s| s.contains(t)) || covered(t, &fields))
            {
                return true;
            }
        }
        false
    }
}
pub(crate) struct CueQuery {
    pub raw: String,
    pub core: String,
    pub folded: String,
    pub compound: Option<Compound>,
    pub lexicon: &'static Lexicon,
}
impl CueQuery {
    pub fn new(phrase: &str) -> Self {
        let normalized = clean(phrase);
        let raw = normalized
            .trim_end_matches(['？', '?', '。'])
            .trim()
            .to_string();
        let compound = Compound::parse(&raw, normalized.ends_with('?'));
        let x = cue("recall.prefix").replace(&raw, "");
        let core = cue("recall.suffix").replace(&x, "");
        let core = if core.trim().chars().count() >= 2 {
            core.trim().to_owned()
        } else {
            raw.clone()
        };
        let lexicon: &Lexicon = if full("recall.han", &core).is_some() {
            &TECH
        } else {
            &DEFAULT
        };
        let folded = lexicon.fold(&core);
        Self {
            raw,
            core,
            folded,
            compound,
            lexicon,
        }
    }
    /// 功能名：核对检索条件。适用条件：当前可读原文与编目。
    /// 子功能：区分原话、弱线索与分段同义表达，不跨分句借用执行人和用途。不适用条件：命中不能证明内容有效。
    pub fn score(&self, body: &str, f: &V, labels: &[V]) -> usize {
        if self.raw.is_empty() {
            return 0;
        }
        if let Some(compound) = &self.compound {
            if body.is_empty() {
                return 0;
            }
            let body = clean(&body.lines().collect::<Vec<_>>().join("。"));
            let mut extra = cue_fields(f);
            extra.extend(labels.iter().filter_map(V::as_str).map(str::to_owned));
            return if !compound.matches(&body, f, &extra) {
                0
            } else if contains(&self.raw, &body) {
                5
            } else {
                1
            };
        }
        let body = clean(body);
        if contains(&self.raw, &body) {
            return 5;
        }
        let mut fields = cue_fields(f);
        if fields.iter().any(|s| contains(&self.raw, s)) {
            return 4;
        }
        fields.push(body);
        if self.core != self.raw && fields.iter().any(|s| contains(&self.core, s)) {
            return 3;
        }
        if hit("recall.word", &self.core) || self.core.chars().count() < 2 {
            return 0;
        }
        let folded = fields
            .iter()
            .map(|s| self.lexicon.fold(s))
            .collect::<Vec<_>>();
        if !self.folded.is_empty() && folded.iter().any(|s| contains(&self.folded, s)) {
            2
        } else {
            usize::from(covered(&self.folded, &folded))
        }
    }
}
