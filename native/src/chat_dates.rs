//! 从发言原话提取日期。相对日期使用说话者当时的本地日，不用查阅机器的日历。
use crate::{
    clues::{any, cue, hit, relative, weekday},
    signals::{first, last},
};
use chrono::{Datelike, Duration, Months, NaiveDate as Date};
use fancy_regex::Captures;
use serde::Serialize;
use std::ops::Range;

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Mention {
    pub on: Date,
    pub phrase: String,
    pub score: f64,
    pub start: usize,
}

type Capture<'a> = Captures<'a, str>;
fn field<'a>(c: &Capture<'a>, name: &str) -> &'a str {
    c.name(name).map_or("", |m| m.as_str())
}
fn num(s: &str) -> Option<u32> {
    if let Ok(x) = s.parse() {
        return Some(x);
    }
    let s = s
        .replace('两', "二")
        .replace('〇', "零")
        .replace('廿', "二十")
        .replace('卅', "三十");
    let digit = |ch: char| {
        "零一二三四五六七八九"
            .chars()
            .position(|c| c == ch)
            .map(|n| n as u32)
    };
    if let Some((a, b)) = s.split_once('十') {
        if a.chars().count() > 1 || b.chars().count() > 1 {
            return None;
        }
        Some(
            digit(a.chars().next().unwrap_or('一'))? * 10
                + digit(b.chars().next().unwrap_or('零'))?,
        )
    } else if s.is_empty() {
        None
    } else {
        s.chars().try_fold(0, |n, c| Some(10 * n + digit(c)?))
    }
}
fn month(day: Date, s: &str) -> Option<Date> {
    day.with_day(1)?
        .checked_add_months(Months::new(s.matches('下').count() as u32))
}
fn resolve(c: &Capture, origin: Date) -> Option<(Date, f64)> {
    let s = &c[0];
    let has = |k: &str| c.name(k).is_some();
    if (has("week") || has("end") && !s.starts_with("下下") || has("days") || has("tom"))
        && let Some((d, _)) = relative(s, origin)
        && d > origin
        && (d - origin).num_days() <= 366
    {
        let base = if has("week") {
            1.6
        } else if has("end") {
            1.9
        } else if has("days") {
            1.4
        } else if s.starts_with('明') {
            0.25
        } else {
            1.3
        };
        return Some((d, base));
    }
    if has("iso") {
        let mut parts = s.split(['-', '/', '.']);
        return Some((
            Date::from_ymd_opt(
                parts.next()?.parse().ok()?,
                num(parts.next()?)?,
                num(parts.next()?)?,
            )?,
            3.,
        ));
    }
    if has("md") {
        let m = field(c, "mo");
        let year = field(c, "year");
        let (y, m) = if matches!(m, "这个" | "这" | "本" | "下个" | "下" | "下下" | "下下个")
        {
            if !year.is_empty() {
                return None;
            }
            let date = month(origin, m)?;
            (date.year(), date.month())
        } else {
            let x = num(m)?;
            let y = match year {
                "明" => origin.year() + 1,
                "后" => origin.year() + 2,
                "" => origin.year() + i32::from(origin.month() > x + 6),
                s => s.parse().ok()?,
            };
            (y, x)
        };
        return Some((Date::from_ymd_opt(y, m, num(field(c, "dd"))?)?, 3.));
    }
    if has("dom") {
        return Some((
            origin.with_day(num(s.trim_end_matches(['号', '日']))?)?,
            2.3,
        ));
    }
    if has("end") {
        return Some((
            month(origin, s)?
                .checked_add_months(Months::new(1))?
                .pred_opt()?,
            1.9,
        ));
    }
    if has("week") {
        let n = if field(c, "weekday") == "末" {
            5
        } else {
            weekday(field(c, "weekday"))?
        };
        let delta = field(c, "delta");
        let shift = delta.matches('下').count() as i64 * 7 + n as i64
            - origin.weekday().num_days_from_monday() as i64;
        return Some((
            origin + Duration::days(shift),
            if delta.is_empty() { 0.7 } else { 1.6 },
        ));
    }
    if has("days") {
        return Some((origin + Duration::days(num(field(c, "n"))? as i64), 1.4));
    }
    if has("tom") && s != "明后天" {
        let delta = match s {
            "大后天" => 3,
            "后天" => 2,
            _ => 1,
        };
        return Some((
            origin + Duration::days(delta),
            if s.starts_with('明') { 0.25 } else { 1.3 },
        ));
    }
    None
}
fn start_match(k: &str, text: &str, pos: usize) -> Option<usize> {
    cue(k)
        .find_from_pos(text, pos)
        .ok()
        .flatten()
        .filter(|m| m.start() == pos)
        .map(|m| m.end())
}
fn target(s: &str, c: &Capture, offset: usize) -> bool {
    if c.name("unconfirmed").is_some() {
        return false;
    }
    let end = offset + c.get(0).unwrap().end();
    for key in ["dates.when", "dates.times", "dates.period"] {
        if let Some(pos) = start_match(key, s, end) {
            return start_match("dates.question", s, pos).is_none();
        }
    }
    c.name("undated").is_some() && start_match("dates.question", s, end).is_none()
}
pub(crate) fn cancelled(s: &str, start: usize) -> bool {
    let before = first(s, start);
    let moved = cue("dates.moved").captures(before).ok().flatten();
    if let Some(c) = moved {
        !target(s, &c, 0) || hit("dates.void", &s[c.get(0).unwrap().start()..])
    } else {
        hit("dates.void", s)
    }
}
pub(crate) fn changes(s: &str) -> impl Iterator<Item = Range<usize>> + '_ {
    cue("dates.move")
        .captures_iter(s)
        .flatten()
        .filter(|c| target(s, c, 0))
        .map(|c| c.get(0).unwrap().range())
}
fn replaced(s: &str, end: usize) -> bool {
    let Some(c) = cue("dates.move")
        .captures(first(&s[end..], 12))
        .ok()
        .flatten()
    else {
        return false;
    };
    if !target(s, &c, end) {
        return false;
    }
    let gap = &s[end..end + c.get(0).unwrap().start()];
    !rx!(r"[。！？!?；;\n]|另(?:外)? *$").is_match(gap) && !any(&["dates.when", "dates.times"], gap)
}
fn corrected(s: &str) -> bool {
    if !hit("dates.correction", s) {
        return false;
    }
    let mut buffer = String::new();
    let mut end = 0;
    for c in cue("dates.move").captures_iter(s).flatten() {
        let m = c.get(0).unwrap();
        buffer.push_str(&s[end..m.start()]);
        if target(s, &c, 0) {
            buffer.push_str(m.as_str())
        }
        end = m.end()
    }
    buffer.push_str(&s[end..]);
    hit("dates.correction", &buffer)
}
fn round(n: f64) -> f64 {
    format!("{n:.2}").parse().unwrap()
}
fn bonus(name: &str, s: &str, amount: f64) -> f64 {
    if hit(name, s) { amount } else { 0. }
}
fn keep(items: &mut Vec<Mention>, item: Mention) {
    if let Some(old) = items.iter_mut().find(|m| m.on == item.on) {
        if item.score > old.score {
            *old = item
        }
    } else {
        items.push(item)
    }
}
fn mentions(s: &str, origin: Date, answer: &str) -> Vec<Mention> {
    let mut result = vec![];
    let corrected = corrected(s);
    for c in cue("dates.when").captures_iter(s).flatten() {
        let m = c.get(0).unwrap();
        let (a, b) = (m.start(), m.end());
        if s[..a].ends_with('下') && m.as_str().starts_with('下') {
            continue;
        }
        let Some((on, base)) = resolve(&c, origin) else {
            continue;
        };
        let gap = (on - origin).num_days();
        let max = if matches!(field(&c, "year"), "明" | "后") {
            1096
        } else {
            367
        };
        if !(1..=max).contains(&gap) {
            continue;
        }
        let before = last(&s[..a], 14);
        let after = first(&s[b..], 12);
        if rx!(
            "农历|阴历|腊月|正月|去年|前年|上个?月(?:份)?$|上个?$|上上个?$|每个?$|周前$|上星期|第$"
        )
        .is_match(before)
            || rx!("^(?:前[一二两三四五六七八九十0-9]|(之后|以后)才|[到至])").is_match(after)
        {
            continue;
        }
        if corrected
            && !hit("dates.moved", before)
            && rx!("原本|本来|以为|原定|原先|记错|原来|从$").is_match(before)
        {
            continue;
        }
        let start = s[..a].chars().count();
        if cancelled(s, start) || replaced(s, b) {
            continue;
        }
        let chunk = &s[a - last(&s[..a], 39).len()..b + first(&s[b..], 47).len()];
        let mut score = base + (gap as f64 / 4.).min(1.5);
        score += bonus("dates.notify", chunk, 2.3)
            + bonus("dates.bind", chunk, 1.5)
            + bonus("dates.important", chunk, 2.5);
        score += bonus("dates.ack", answer, 0.6)
            + if rx!("上午|下午|晚上|[一二两三四五六七八九十0-9]点|[0-9]:[0-9]").is_match(chunk)
            {
                0.5
            } else {
                0.
            };
        score -= bonus("dates.doubt", chunk, 1.4);
        if gap == 1 && c.name("tom").is_some() {
            score -= 1.2
        }
        if score > 0. {
            keep(
                &mut result,
                Mention {
                    on,
                    phrase: m.as_str().into(),
                    start,
                    score: round(score),
                },
            )
        }
    }
    result
}

pub type Lunar<'a> = dyn Fn(i32, u32, u32) -> Option<Date> + 'a;
fn future(c: &Capture, origin: Date, calendar: Option<&Lunar>) -> Option<Date> {
    let mut delta = 0;
    let (solar, month, day) = if c.name("lunar").is_some() {
        let value = c.name("m").or_else(|| c.name("special"))?.as_str();
        let month = match value {
            "正" => 1,
            "腊" => 12,
            "冬" => 11,
            _ => num(value)?,
        };
        (false, month, num(field(c, "d").trim_start_matches('初'))?)
    } else {
        let name = field(c, "holiday");
        let name = if name == "春节" {
            name
        } else {
            name.strip_suffix('节').unwrap_or(name)
        };
        if matches!(name, "除夕" | "大年三十" | "年三十") {
            delta -= 1
        }
        if c.name("sign").is_some() {
            delta += if field(c, "sign") == "前" { -1 } else { 1 } * num(field(c, "n"))? as i64
        }
        match name {
            "元旦" => (true, 1, 1),
            "国庆" => (true, 10, 1),
            "圣诞" => (true, 12, 25),
            "五一" | "劳动" => (true, 5, 1),
            "情人" => (true, 2, 14),
            "儿童" => (true, 6, 1),
            "春节" | "除夕" | "年三十" | "大年三十" => (false, 1, 1),
            "元宵" => (false, 1, 15),
            "端午" => (false, 5, 5),
            "中秋" => (false, 8, 15),
            "七夕" => (false, 7, 7),
            _ => (false, 1, num(name.rsplit('初').next()?)?),
        }
    };
    for y in origin.year() - 1..=origin.year() + 1 {
        let date = if solar {
            Date::from_ymd_opt(y, month, day)
        } else {
            calendar?(y, month, day).filter(|x| (y..=y + 1).contains(&x.year()))
        };
        if let Some(d) = date.and_then(|d| d.checked_add_signed(Duration::days(delta)))
            && (1..=160).contains(&(d - origin).num_days())
        {
            return Some(d);
        }
    }
    None
}
/// 功能名：筛选可核对日期。适用条件：已通过长度、来源和发言日期检查。
/// 子功能：保留原字符位置、明确改期和节日偏移，农历只用传入的换算器。不适用条件：不能假设计划落实。
pub(crate) fn cues(s: &str, origin: Date, answer: &str, calendar: Option<&Lunar>) -> Vec<Mention> {
    let mut result = vec![];
    for mut m in mentions(s, origin, answer) {
        let gap = (m.on - origin).num_days();
        let a = first(s, m.start).len();
        let local = &s[a - last(&s[..a], 35).len()..a + first(&s[a..], 45).len()];
        if m.phrase.starts_with('明') && gap == 1 && !hit("dates.notify", local) {
            m.score -= 1.7
        }
        if gap >= 2 {
            m.score += 1.1
        }
        if gap > 1 && rx!("^[这本下]?(?:个)?(?:月|周|星期)").is_match(&m.phrase) {
            m.score += 0.7
        }
        m.score += bonus("dates.other", local, 1.35);
        if rx!("^([0-9一二两三四五六七八九十]+)(号|日)$").is_match(&m.phrase)
            && rx!("^[线楼口门车桌房床院机站子期常志前照台店架]|^窗口")
                .is_match(&s[a + m.phrase.len()..])
        {
            continue;
        }
        if m.score > 0. {
            m.score = round(m.score);
            result.push(m)
        }
    }
    for c in cue("dates.times").captures_iter(s).flatten() {
        let m = c.get(0).unwrap();
        let (a, b) = (m.start(), m.end());
        let before = &s[..a];
        let after = &s[b..];
        if field(&c, "holiday") == "五一"
            && (rx!("周$|星期$|礼拜$|[一二三四五六七八九十0-9]$").is_match(last(before, 2))
                || rx!("^[一二三四五六七八九十0-9]").is_match(after))
        {
            continue;
        }
        if hit("dates.skip", last(before, 10))
            || rx!("^(?:前后|那年|一般|那会|以后|假期)").is_match(after)
        {
            continue;
        }
        let local = &s[a - last(before, 48).len()..b + first(after, 48).len()];
        let start = before.chars().count();
        if cancelled(s, start) || replaced(s, b) || hit("dates.doubt", local) {
            continue;
        }
        if m.as_str().starts_with('初')
            && !(origin.month() <= 2 && rx!("年|假|过节|正月|开门|营业|订|约|拜").is_match(s))
        {
            continue;
        }
        let Some(on) = future(&c, origin, calendar) else {
            continue;
        };
        let explicit = c.name("lunar").is_some() || c.name("sign").is_some();
        if !explicit
            && !any(
                &[
                    "dates.important",
                    "dates.notify",
                    "dates.bind",
                    "dates.other",
                ],
                local,
            )
        {
            continue;
        }
        let score = 2.3
            + bonus("dates.important", local, 2.)
            + bonus("dates.bind", local, 1.5)
            + bonus("dates.notify", local, 2.)
            + if explicit { 1.5 } else { 0. }
            + bonus("dates.ack", answer, 0.5);
        keep(
            &mut result,
            Mention {
                on,
                phrase: m.as_str().into(),
                score,
                start,
            },
        )
    }
    result
}
