//! 松笺使用的中文线索。应用只编译随程序发布的规则，查询内容始终作为文本处理。
use crate::{Result, check, codec::*};
use chrono::{Datelike, Duration, NaiveDate};
use fancy_regex::Regex;
use serde_json::{Value as V, json};
use std::{
    collections::HashMap,
    sync::{LazyLock, OnceLock},
};

macro_rules! rx {
    ($pattern:literal) => {{
        static RE: std::sync::LazyLock<regex::Regex> =
            std::sync::LazyLock::new(|| regex::Regex::new($pattern).expect("内置表达式"));
        &*RE
    }};
}
struct Rule {
    source: String,
    compiled: OnceLock<Regex>,
}
static RULES: LazyLock<HashMap<String, Rule>> = LazyLock::new(|| {
    let items: HashMap<String, String> =
        serde_json::from_str(include_str!("../assets/clues.json")).expect("线索表");
    items
        .into_iter()
        .map(|(k, source)| {
            (
                k,
                Rule {
                    source,
                    compiled: OnceLock::new(),
                },
            )
        })
        .collect()
});
pub(crate) fn cue(name: &str) -> &'static Regex {
    let r = &RULES[name];
    r.compiled.get_or_init(|| {
        Regex::new(&r.source).unwrap_or_else(|e| panic!("线索 {name} 无法编译 {e}"))
    })
}
pub(crate) fn hit(name: &str, body: &str) -> bool {
    cue(name).is_match(body).unwrap_or(false)
}
pub(crate) fn any(names: &[&str], body: &str) -> bool {
    names.iter().any(|name| hit(name, body))
}
pub(crate) fn full<'a>(name: &str, s: &'a str) -> Option<fancy_regex::Captures<'a, str>> {
    let c = cue(name).captures(s).ok()??;
    (c.get(0)?.as_str().len() == s.len()).then_some(c)
}
pub(crate) fn weekday(s: &str) -> Option<u32> {
    "一二三四五六日天"
        .chars()
        .position(|x| s.starts_with(x))
        .map(|x| (x as u32).min(6))
}
fn digit(s: &str) -> i64 {
    "一二三四五六七八九"
        .chars()
        .position(|c| s.starts_with(c))
        .map_or(0, |x| 1 + x as i64)
}
pub(crate) fn number(s: &str) -> i64 {
    if let Ok(x) = s.parse() {
        return x;
    }
    if s == "两" {
        return 2;
    }
    if let Some((t, u)) = s.split_once('十') {
        10 * digit(t).max(1) + digit(u)
    } else {
        digit(s)
    }
}
pub(crate) fn relative(phrase: &str, origin: NaiveDate) -> Option<(NaiveDate, bool)> {
    let days = match phrase {
        "明天" | "明早" | "明晚" => 1,
        "后天" => 2,
        "大后天" => 3,
        _ => {
            if let Some(c) = full("date.after", phrase) {
                number(&c[1])
            } else if let Some(c) = full("date.week", phrase) {
                let extra = if c[1].starts_with('下') { 7 } else { 0 };
                weekday(&c[2])? as i64 - origin.weekday().num_days_from_monday() as i64 + extra
            } else if let Some(c) = full("date.end", phrase) {
                let delta = if c.get(1).is_some_and(|m| m.as_str().starts_with('下')) {
                    2
                } else {
                    1
                };
                return Some((
                    origin
                        .with_day(1)?
                        .checked_add_months(chrono::Months::new(delta))?
                        .pred_opt()?,
                    &c[2] != "最后一天",
                ));
            } else {
                return None;
            }
        }
    };
    Some((origin.checked_add_signed(Duration::days(days))?, false))
}
fn valid(d: NaiveDate) -> bool {
    (1900..=2199).contains(&d.year())
}
fn within(d: NaiveDate, origin: NaiveDate) -> bool {
    valid(d) && (1..=366).contains(&(d - origin).num_days())
}
pub(crate) fn calendar_day(label: &str, t: Time) -> Option<NaiveDate> {
    let d = t.date_naive();
    if label == "今天" {
        return Some(d);
    }
    if !valid(d) {
        return None;
    }
    let (target, approx) = relative(label, d)?;
    (within(target, d) && !approx).then_some(target)
}
/// 功能名：日期提示。适用条件：调用端提供有时区的发言日期和可用日历锚点。
/// 子功能：按原句保留多个可能日期和近似标志。不适用条件：不替持有人登记约定。
pub(crate) fn hint(phrase: &V, origin: NaiveDate, marks: &[V]) -> Result<V> {
    let s = val(phrase);
    check(
        valid(origin)
            && text(phrase, 64)
            && s.trim() == s
            && !s
                .chars()
                .any(|c| c.is_control() || c != ' ' && c.is_whitespace())
            && marks.len() <= 64,
        "INVALID_DATE_QUERY",
    )?;
    let mut all = Vec::new();
    if let Some((d, approx)) = relative(s, origin) {
        all.push((d, &V::Null, approx))
    }
    let offset = full("date.offset", s);
    for mark in marks {
        let d = day(val(&mark["on"]))?;
        if mark["label"] == s {
            all.push((d, mark, false))
        }
        if let Some(c) = &offset
            && mark["label"] == &c[1]
        {
            let delta = number(&c[4]) * if &c[2] == "后" { 1 } else { -1 };
            all.push((d + Duration::days(delta), mark, c[3].is_empty()))
        }
    }
    let empty = all.is_empty();
    all.retain(|(d, ..)| within(*d, origin));
    let status = if empty {
        "unresolved"
    } else if all.is_empty() {
        "outside"
    } else if all.iter().any(|t| t.0 != all[0].0) {
        "ambiguous"
    } else if all.iter().any(|t| t.2) {
        "approximate"
    } else {
        "candidate"
    };
    let options = all
        .iter()
        .map(|(d, m, a)| json!({"on":d,"basis":m,"approximate":a}))
        .collect::<Vec<_>>();
    Ok(json!({"phrase":s,"spoken_on":origin,"status":status,"options":options}))
}
pub(crate) fn simple(phrase: &V, origin: NaiveDate) -> Result<V> {
    let out = hint(phrase, origin, &[])?;
    Ok(
        json!({"status":out["status"],"options":array(&out["options"])?.iter().map(|m|&m["on"]).collect::<Vec<_>>()}),
    )
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn patterns_compile() {
        for name in RULES.keys() {
            cue(name);
        }
    }
    #[test]
    fn calendar_limits_and_ambiguity() {
        let now = day("2024-01-31").unwrap();
        assert_eq!(
            simple(&json!("下月底"), now).unwrap(),
            json!({"status":"approximate","options":["2024-02-29"]})
        );
        assert_eq!(simple(&json!("本周一"), now).unwrap()["status"], "outside");
        assert_eq!(
            simple(&json!("三十二天后"), now).unwrap()["options"][0],
            "2024-03-03"
        );
        let marks = [
            json!({"label":"到站","on":"2024-02-02","source":"a"}),
            json!({"label":"到站","on":"2024-02-03","source":"b"}),
        ];
        assert_eq!(
            hint(&json!("到站后第二天"), now, &marks).unwrap()["status"],
            "ambiguous"
        );
    }
}
