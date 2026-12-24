//! 检索用的短语、停提和话题匹配。折叠后的文本只用于查询。
use crate::{
    Result, check,
    clues::{any, cue, hit},
    codec::*,
    search::clean,
};
use serde::Serialize;
use serde_json::json;
use std::{collections::HashSet, sync::LazyLock};

pub(crate) fn first(s: &str, n: usize) -> &str {
    &s[..s.char_indices().nth(n).map_or(s.len(), |p| p.0)]
}
pub(crate) fn last(s: &str, n: usize) -> &str {
    if n == 0 {
        return "";
    }
    &s[s.char_indices().rev().nth(n - 1).map_or(0, |p| p.0)..]
}
fn ascii(c: Option<char>) -> bool {
    c.is_some_and(|c| c.is_ascii_alphanumeric())
}
pub(crate) fn phrase(s: &str) -> String {
    let x = clean(s);
    if !x.contains(' ') {
        return x;
    }
    x.char_indices()
        .filter_map(|(i, c)| {
            (c != ' ' || ascii(x[..i].chars().next_back()) && ascii(x[i + 1..].chars().next()))
                .then_some(c)
        })
        .collect()
}
pub(crate) fn negated(before: &str) -> bool {
    let before = last(before, 10);
    hit("signals.negated", before) && !hit("signals.question", before)
}
#[derive(Serialize, Default, Debug)]
pub(crate) struct Signals {
    pub quiet: bool,
    pub work: bool,
    pub calendar: bool,
    pub phrases: Vec<String>,
}
/// 功能名：判断当轮意图。适用条件：单条消息。
/// 子功能：先排除停提，再逐句检查非否定的日程和进度线索。不适用条件：永不更改提醒或工作状态。
pub(crate) fn interpret(s: &str) -> Signals {
    let raw = phrase(s);
    let guarded = cue("signals.positive").replace_all(&raw, "");
    if any(
        &["signals.switch", "signals.change", "signals.opt_out"],
        &guarded,
    ) {
        return Signals {
            quiet: true,
            ..Default::default()
        };
    }
    let affirmative = |k: &str, s: &str| {
        cue(k)
            .find_iter(s)
            .flatten()
            .any(|m| !negated(&s[..m.start()]))
    };
    let phrases = cue("signals.split")
        .split(&raw)
        .flatten()
        .filter(|p| p.chars().count() >= 2)
        .map(str::to_owned)
        .collect::<Vec<_>>();
    let calendar = cue("signals.split")
        .split(&guarded)
        .flatten()
        .any(|p| affirmative("signals.calendar", p));
    let work = phrases
        .iter()
        .any(|p| hit("signals.resume", p) || affirmative("signals.progress", p));
    Signals {
        quiet: false,
        work,
        calendar,
        phrases,
    }
}
const GROUPS: &[(&str, &[&str])] = &[
    (
        "雨天",
        &[
            "下雨天",
            "大雨天",
            "暴雨天",
            "下雨",
            "下大雨",
            "下小雨",
            "下起雨",
            "下着雨",
            "降雨",
            "雨天",
            "大雨",
            "暴雨",
            "下着小雨",
            "下起了雨",
            "雨下得",
            "有降水",
            "有雨",
        ],
    ),
    ("停电", &["停电", "断电", "断了电", "供电中断"]),
    (
        "断网",
        &["断网", "断了网", "网络中断", "网络不通", "连不上网"],
    ),
    ("报销", &["报销", "报账", "费用报支"]),
    ("发票", &["发票", "开票凭证"]),
    ("防潮", &["防潮", "防止受潮", "避免受潮"]),
];
pub(crate) static DEFAULT: LazyLock<Lexicon> = LazyLock::new(|| Lexicon::new(&[]).unwrap());
pub(crate) static TECH: LazyLock<Lexicon> = LazyLock::new(|| {
    Lexicon::new(&[
        ("图片", "图像"),
        ("视觉", "图像"),
        ("画面", "图像"),
        ("检测", "识别"),
        ("转化", "转换"),
        ("变换", "转换"),
        ("试验", "实验"),
        ("评估", "评测"),
        ("声音", "语音"),
        ("音频", "语音"),
        ("聊天", "对话"),
        ("含义", "语义"),
        ("意思", "语义"),
    ])
    .unwrap()
});
pub(crate) static CHAT: LazyLock<Lexicon> = LazyLock::new(|| {
    Lexicon::new(&[
        ("有阵雨", "雨天"),
        ("飘雨", "雨天"),
        ("有雷雨", "雨天"),
        ("毛毛细雨", "雨天"),
        ("掉雨点", "雨天"),
        ("下起了小雨", "雨天"),
    ])
    .unwrap()
});
pub(crate) struct Lexicon {
    pub names: Vec<(String, String)>,
    by_initial: std::collections::HashMap<char, Vec<usize>>,
}
impl Lexicon {
    pub fn new(aliases: &[(&str, &str)]) -> Result<Self> {
        check(aliases.len() <= 64, "aliases")?;
        let mut names = GROUPS
            .iter()
            .flat_map(|(term, items)| {
                items
                    .iter()
                    .map(|word| (word.to_string(), term.to_string()))
            })
            .collect::<Vec<_>>();
        for &(word, term) in aliases {
            check(text(&json!(word), 96) && text(&json!(term), 96), "aliases")?;
            let (word, term) = (phrase(word), phrase(term));
            check(
                word.chars().count() >= 2 && term.chars().count() >= 2,
                "aliases",
            )?;
            if let Some((_, value)) = names.iter().find(|(k, _)| *k == word) {
                check(*value == term, "aliases")?
            } else {
                names.push((word, term))
            }
        }
        check(
            names
                .iter()
                .all(|(_, term)| names.iter().all(|(k, v)| k != term || v == term)),
            "aliases",
        )?;
        let mut by_initial = std::collections::HashMap::<char, Vec<usize>>::new();
        for (i, (name, _)) in names.iter().enumerate() {
            by_initial
                .entry(name.chars().next().unwrap())
                .or_default()
                .push(i)
        }
        for ids in by_initial.values_mut() {
            ids.sort_by_key(|i| std::cmp::Reverse(names[*i].0.chars().count()))
        }
        Ok(Self { names, by_initial })
    }
    pub fn fold(&self, input: &str) -> String {
        let x = phrase(input);
        let mut output = String::new();
        let mut end = 0;
        for (i, c) in x.char_indices() {
            if i < end {
                continue;
            }
            let Some(ids) = self.by_initial.get(&c) else {
                continue;
            };
            if c.is_ascii_alphanumeric() && ascii(x[..i].chars().next_back()) {
                continue;
            }
            for &j in ids {
                let (name, to) = &self.names[j];
                if let Some(after) = x[i..].strip_prefix(name)
                    && !(ascii(name.chars().next_back()) && ascii(after.chars().next()))
                {
                    output.push_str(&x[end..i]);
                    output.push_str(to);
                    end = i + name.len();
                    break;
                }
            }
        }
        if end == 0 {
            return x;
        }
        output.push_str(&x[end..]);
        output
    }
    pub fn phrases(&self, s: &Signals) -> Vec<String> {
        s.phrases
            .iter()
            .map(|p| {
                let mut value = String::new();
                let mut end = 0;
                for c in cue("signals.light_rain")
                    .captures_iter(p.as_str())
                    .flatten()
                {
                    let m = c.get(0).unwrap();
                    value.push_str(&p[end..m.start()]);
                    let personal = person(&p[..m.end() - "小雨".len()], &p[m.end()..]);
                    if !personal
                        && (c.get(1).is_some()
                            || hit("signals.rain_after", first(&p[m.end()..], 6)))
                    {
                        value.push_str("雨天")
                    } else {
                        value.push_str(m.as_str())
                    }
                    end = m.end();
                }
                value.push_str(&p[end..]);
                self.fold(&value)
            })
            .collect()
    }
    pub fn explicit<'a>(
        &self,
        topics: impl IntoIterator<Item = &'a str>,
        s: &Signals,
    ) -> Vec<&'a str> {
        let phrases = self.phrases(s);
        let mut seen = HashSet::new();
        topics
            .into_iter()
            .filter(|t| {
                let label = self.fold(t);
                phrases.iter().any(|p| matches(&label, p)) && seen.insert(label)
            })
            .collect()
    }
}
fn person(before: &str, after: &str) -> bool {
    hit("signals.person_before", last(before, 6)) || hit("signals.person_after", first(after, 14))
}
pub(crate) fn matches(label: &str, p: &str) -> bool {
    let n = label.chars().count();
    if n < 2 {
        return false;
    }
    let head = first(label, 2);
    for (i, _) in p.char_indices().filter(|(i, _)| p[*i..].starts_with(head)) {
        let before = &p[..i];
        let after = &p[i..];
        if label == "小雨" && !person(before, &after[label.len()..]) {
            continue;
        }
        if negated(before) || ascii(before.chars().next_back()) && ascii(label.chars().next()) {
            continue;
        }
        if let Some(rest) = after.strip_prefix(label)
            && !(ascii(label.chars().next_back()) && ascii(rest.chars().next()))
        {
            return true;
        }
        if n >= 4 && !label.chars().any(|c| c.is_ascii()) {
            for cut in 2..=n - 2 {
                let begin = first(label, cut);
                if !after.starts_with(begin) {
                    break;
                }
                let pos = i + begin.len();
                if let Some(j) = first(&p[pos..], n + 8 - cut).find(&label[begin.len()..])
                    && !negated(&p[..pos + j])
                {
                    return true;
                }
            }
        }
    }
    false
}
