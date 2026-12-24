//! 提醒只在合适的场合出现。取消、更正、疑问和停提各自判定。
use super::*;
use crate::{
    chat_dates::{cancelled, changes},
    clues::{any, cue},
    signals::{first, last},
};
use std::ops::Range;
fn closures(s: &str) -> impl Iterator<Item = Range<usize>> + '_ {
    cue("due.close")
        .find_iter(s)
        .flatten()
        .map(|m| m.range())
        .chain(changes(s))
}
fn changed(ix: &Index, q: &Query, d: &Due) -> bool {
    let i = d.pos;
    let keys = &ix[i].keys;
    if keys.is_empty()
        || cancelled(&ix[i].user, d.hint.start)
        || !q.keys.is_disjoint(keys) && closures(q.text).next().is_some()
    {
        return true;
    }
    for j in d
        .links
        .iter()
        .copied()
        .chain(i + 1..=ix.len().min(i + 3))
        .chain(q.cut + 1..=ix.len())
    {
        if j <= i {
            continue;
        }
        let u = &ix[j].user;
        let close = j <= i + 3 && seconds(ix[j].at, ix[i].at) <= 1200.;
        for m in closures(u) {
            let clause = last(&u[..m.start], 18);
            if rx!(r"(?:如果|假如|要是|除非|万一)[^。！？\n]{0,16}$").is_match(clause)
            {
                continue;
            }
            let lead = last(clause, 4)
                .rsplit(['，', ',', '。', '！', '？', '；', ';', '\n'])
                .next()
                .unwrap();
            if rx!("不(?:会|用|想|要)|没有|没打算|没说|没准|担心|万一|假如|如果").is_match(lead)
            {
                continue;
            }
            let local =
                &u[m.start - last(&u[..m.start], 26).len()..m.end + first(&u[m.end..], 24).len()];
            let nearby = terms(local);
            let mut shared = nearby.intersection(keys);
            if close && ix[j].chars < 35
                || shared.clone().count() > 1 && shared.clone().any(|t| ix.freq(t) < 50)
                || shared.any(|t| ix.freq(t) < 9)
            {
                return true;
            }
        }
        if j > q.cut {
            let tokens = terms(&ix[j].assistant);
            let mut mentioned = keys.intersection(&tokens);
            let n = mentioned.clone().count();
            if hit("terms.stop", u)
                || n >= 2 && mentioned.any(|g| ix.freq(g) < 24)
                || n >= 4 && ix[j].keys.is_disjoint(keys)
            {
                return true;
            }
        }
    }
    false
}
fn pause(ix: &Index, q: &Query) -> bool {
    if !q.calm || q.blocked || hit("due.personal", q.text) {
        return false;
    }
    if rx!("提醒|日程|安排|[有没]什么事|约定").is_match(q.text) {
        return true;
    }
    if ix.len() - q.cut >= 3 && !hit("due.hello", q.text) {
        return false;
    }
    hit("due.transit", q.text)
}
pub fn now(ix: &Index, q: &Query) -> Vec<Due> {
    let text = q.text;
    if !q.calm || q.blocked || hit("due.ignore", text) {
        return vec![];
    }
    let greeting = any(&["due.timeq", "due.hello"], text);
    if !greeting && hit("terms.ask", &cue("due.weak").replace_all(text, "")) {
        return vec![];
    }
    if (q.cut + 1..=ix.len())
        .rev()
        .take(3)
        .any(|i| hit("terms.stop", &ix[i].user))
    {
        return vec![];
    }
    let free = !hit("due.focus", text) && count(text) < 90;
    if !free && !greeting {
        return vec![];
    }
    let mut selected = vec![];
    for mut d in ix.due(q) {
        if d.pos > q.cut || restricted(ix, d.pos) {
            continue;
        }
        let m = &d.hint;
        let gap = (m.on - q.at.date_naive()).num_days();
        let row = &ix[d.pos];
        let snippet = first(&row.user, m.start + count(&m.phrase) + 46);
        let snippet = &snippet[first(snippet, m.start.saturating_sub(37)).len()..];
        let ack = hit("dates.ack", &row.assistant);
        let asked = hit("dates.notify", snippet);
        let important = hit("dates.important", snippet);
        let active = asked || important || ack || hit("dates.bind", snippet);
        if gap != 0 && !(gap == 1 && q.at.hour() >= 19 && (ack || asked))
            || hit("dates.doubt", snippet) && !ack && !important
            || !active && (!free || d.score < 3.9 || !hit("due.matter", snippet))
            || d.score < 3.3 && !(ack || asked)
            || changed(ix, q, &d)
        {
            continue;
        }
        d.score += if ack { 2. } else { 0. };
        d.score += if asked { 1.1 } else { 0. };
        d.score += if important { 0.5 } else { 0. };
        selected.push(d)
    }
    selected.sort_by(|a, b| b.score.total_cmp(&a.score).then(b.pos.cmp(&a.pos)));
    selected.truncate(4);
    selected
}
pub struct Plan {
    pub thread: String,
    pub asking: bool,
    pub simple: bool,
    pub quiet: bool,
    pub items: Vec<Due>,
    pub limit: usize,
    pub automatic: bool,
}
pub fn plan(ix: &Index, q: &Query, limit: usize) -> Plan {
    let n = ix.len();
    let mut thread = (n.saturating_sub(4).max(q.cut + 1)..=n)
        .map(|i| ix[i].user.as_str())
        .collect::<Vec<_>>()
        .join(" ");
    thread.push(' ');
    thread.push_str(q.text);
    let decision = rx!("我是不是(?:还|也|就)?(?:要|得|应该|该|需要)").is_match(q.text);
    let direct = q.asked || checking(q) || decision;
    let asking = direct || hit("due.request", &cue("terms.keep").replace_all(&thread, ""));
    let simple =
        !asking && (count(q.text) <= 35 || hit("due.hello", q.text)) && !hit("due.people", q.text);
    let quiet = q.blocked
        || hit("due.ignore", q.text)
        || !q.calm && !q.asked && !decision
        || !hit("due.explicit", q.text)
            && (q.cut + 1..=n)
                .rev()
                .take(2)
                .any(|i| hit("terms.stop", &ix[i].user));
    let items = if !quiet && pause(ix, q) {
        now(ix, q)
    } else {
        vec![]
    };
    let automatic = !direct && !hit("due.direct", q.text) && items.is_empty();
    let limit = limit.min(if quiet {
        960
    } else if simple && items.is_empty() {
        620
    } else if !asking && items.is_empty() {
        1350
    } else if !asking {
        1850
    } else if items.is_empty() {
        2700
    } else {
        limit
    });
    Plan {
        thread,
        asking,
        simple,
        quiet,
        items,
        limit,
        automatic,
    }
}
pub fn calendar_pause(q: &Query) -> bool {
    let text = q.text;
    if q.past || any(&["due.task", "due.personal"], text) {
        return false;
    }
    if !any(&["due.requested","due.transit"],text)&&!rx!("早[，。 ]|刚[醒到]|过得[怎咋]|起床|下班|天[还没亮]|干点[啥什]|空闲|透口气|刚回|打个招呼|忙完了|手头|清闲|无聊|歇口气|这[一]?[天晚]上|凌晨|洗完|风[好真]大|冷[死啊]|早$|[零一二两三四五六七八九十0-9]点").is_match(text){return false}
    if count(text) >= 64 || q.asked {
        let stripped=rx!("没[有]?(?:什么|啥)(?:事|干)?|不知道(?:干|做|说)点?(?:什么|啥)|最近怎么样|今天过得怎么样").replace_all(text.trim(),"");
        if count(text) > 98
            || any(&["due.q", "terms.ask"], &stripped)
            || count(text) > 10 && !any(&["due.hint", "due.hello"], text)
        {
            return false;
        }
    }
    true
}
pub fn calendar(ix: &Index, q: &Query) -> Vec<Due> {
    if calendar_pause(q) {
        now(ix, q)
    } else {
        vec![]
    }
}
