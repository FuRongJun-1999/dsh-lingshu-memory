//! 原话组装。只交付完整原轮，证据冲突时保留双方。
use super::*;
use crate::signals::first;
use std::collections::BTreeMap;
struct Packet<'a> {
    ix: &'a Index,
    role: &'static str,
    left: isize,
    tried: bool,
    lines: BTreeMap<usize, (&'static str, String)>,
}
impl<'a> Packet<'a> {
    fn new(ix: &'a Index, available: isize, role: &'static str) -> Self {
        Self {
            ix,
            role,
            left: available,
            tried: false,
            lines: BTreeMap::new(),
        }
    }
    fn has(&self, i: usize) -> bool {
        self.lines.contains_key(&i)
    }
    fn add(&mut self, i: usize, kind: &'static str, both: bool) {
        if self.has(i) {
            return;
        }
        self.tried = true;
        let row = &self.ix[i];
        let mut line = format!("{} 用户：{}", row.at.format("%Y-%m-%d %H:%M"), row.user);
        if both && !row.assistant.is_empty() {
            line.push_str(&format!("\n{}：{}", self.role, row.assistant))
        }
        let size = count(&line) as isize;
        if size <= self.left {
            self.lines.insert(i, (kind, line));
            self.left -= size + 1
        }
    }
    fn render<'b>(
        &self,
        header: &str,
        sections: impl IntoIterator<Item = (&'b str, &'b str)>,
    ) -> String {
        let mut text = header.to_owned();
        for (kind, title) in sections {
            let lines = self
                .lines
                .values()
                .filter(|(label, _)| *label == kind)
                .map(|(_, line)| line.as_str())
                .collect::<Vec<_>>();
            if !lines.is_empty() {
                text.push_str(&format!("\n【{title}】\n{}", lines.join("\n")))
            }
        }
        text
    }
    fn deliver(&self, text: String, items: &[Due]) -> Recall {
        let used = self.lines.keys().map(|i| self.ix[*i].turn).collect();
        let mut out = Recall {
            status: "ready",
            prompt: text,
            used_turns: used,
            ..Default::default()
        };
        for d in items {
            let turn = self.ix[d.pos].turn;
            if self.has(d.pos) {
                out.reminders.push(Reminder {
                    turn,
                    hint: d.hint.clone(),
                })
            } else {
                out.omitted_due.push(turn)
            }
        }
        out
    }
}
fn hints<'a>(ix: &Index, q: &Query, items: impl Iterator<Item = &'a Due>) -> String {
    let mut lines = vec![];
    for d in items.take(3) {
        let row = &ix[d.pos];
        let m = &d.hint;
        let s = first(&row.user, m.start + count(&m.phrase) + 37);
        let raw = s[first(s, m.start.saturating_sub(31)).len()..].replace('\n', " ");
        let choice = if m.on == q.at.date_naive() {
            "今天"
        } else {
            "明天"
        };
        let reply = if hit("dates.ack", &row.assistant) {
            format!(
                "；你当时答“{}”",
                first(&row.assistant, 47).replace('\n', " ")
            )
        } else {
            String::new()
        };
        lines.push(format!(
            "{}说“{raw}”{reply}。其中“{}”可能对应{choice}（{}）。",
            row.at.format("%m月%d日"),
            m.phrase,
            m.on
        ))
    }
    if lines.is_empty() {
        String::new()
    } else {
        format!(
            "\n【回应眼下这句话后，别忘了核对日期】\n{}{}",
            lines.join("\n"),
            caption("end")
        )
    }
}
pub fn calendar(ix: &Index, q: &Query, limit: usize) -> Recall {
    if q.blocked {
        return Recall::status("quiet");
    }
    let items = due::calendar(ix, q);
    if items.is_empty() {
        return Recall::status("empty");
    }
    let header = "以下是用户和你（助手）过去的对话，日期为发言日，用来核对实际约定。";
    let limit = limit.min(2570);
    let mut pack = Packet::new(
        ix,
        limit as isize - (count(header) + count(&hints(ix, q, items.iter())) + 90) as isize,
        "助手",
    );
    let mut ranked = HashMap::<usize, f64>::new();
    let mut reserve = |j: usize, denom: usize| {
        let s = ranked.entry(j).or_default();
        *s = s.max(1. / denom as f64)
    };
    for (i, d) in items.iter().enumerate() {
        let pos = d.pos;
        pack.add(pos, "due", false);
        for (k, &j) in d.links.iter().take(6).enumerate() {
            reserve(j, 1 + k + i * 2)
        }
        for j in [pos - 1, pos + 1] {
            if (1..=ix.len()).contains(&j) && seconds(ix[pos].at, ix[j].at).abs() <= 1200. {
                reserve(j, 3 + i * 2)
            }
        }
    }
    if pack.lines.is_empty() {
        return Recall::status("budget");
    }
    let recent = if ix.size <= 60 * ix.len() { 3 } else { 1 };
    for i in (1..=ix.len()).rev().take(recent) {
        if restricted(ix, i) {
            continue;
        }
        pack.add(i, "now", true);
        pack.add(i, "now", false)
    }
    for j in sort_scores(&ranked) {
        if !restricted(ix, j) {
            pack.add(j, "hint", ix[j].chars < 25)
        }
    }
    let text = pack.render(
        header,
        [
            ("hint", "相关背景"),
            ("due", "核对原话"),
            ("now", "最近对话"),
        ],
    ) + &hints(ix, q, items.iter().filter(|d| pack.has(d.pos)));
    if count(&text) > limit {
        return Recall::status("budget");
    }
    pack.deliver(text, &items)
}
pub fn assemble(ix: &Index, q: &Query, max: usize) -> Recall {
    let p = due::plan(ix, q, max);
    let (mut asking, mut simple, mut quiet, mut limit, mut automatic) =
        (p.asking, p.simple, p.quiet, p.limit, p.automatic);
    let items = &p.items;
    let thread = &p.thread;
    let expanded = max > 3200;
    let mut order = if quiet { vec![] } else { other(ix, q, items) };
    if expanded && budget::deep(ix, q, &p) {
        asking = true;
        simple = false;
        limit = max;
        automatic = false;
        order = budget::addresses(ix, q, items, &order)
    }
    if automatic {
        order.truncate(24)
    }
    let mut check = if quiet {
        association::Choice::default()
    } else {
        association::choose(ix, q, &order, automatic || !items.is_empty())
    };
    check
        .chosen
        .retain(|(i, _)| !items.iter().any(|d| d.pos == *i));
    let checked = !check.chosen.is_empty();
    if automatic && !checked {
        quiet = true;
        limit = max.min(960)
    }
    let mut guide = caption(if quiet {
        "quiet"
    } else if !check.disputes.is_empty() {
        "dispute"
    } else if checked {
        "check"
    } else {
        "nat"
    });
    let header = caption("header");
    let available = limit as isize
        - (count(&hints(ix, q, items.iter())) + count(header) + count(guide) + 70) as isize;
    let mut pack = Packet::new(ix, available, "我答");
    for d in items {
        pack.add(d.pos, "due", false)
    }
    for i in (q.cut + 1..=ix.len()).rev() {
        pack.add(i, "now", true);
        pack.add(i, "now", false)
    }
    for &i in &check.disputes {
        pack.add(i, "against", false);
        if !pack.has(i) {
            return Recall::status("budget");
        }
    }
    let mut links = vec![];
    if !quiet {
        let tell =
            rx!("你.{0,4}(?:建议|答应|说|定|给|写|帮|提过|叫)|怎么叫|设定|故事|那[次个]|接着")
                .is_match(thread);
        let keywords = terms(thread);
        for (i, link) in check.chosen {
            pack.add(
                i,
                "offer",
                link.kind == "story"
                    || link.kind == "promise" && hit("dates.ack", &ix[i].assistant),
            );
            pack.add(i, "offer", false);
            if pack.has(i) {
                links.push(link);
                if links.len() == 3 {
                    break;
                }
            }
        }
        let more = !automatic
            && (expanded || !items.is_empty() || !checked || q.asked || checking(q) || tell);
        if more {
            for i in order {
                if i > q.cut || pack.has(i) || check.held.contains(&i) || restricted(ix, i) {
                    continue;
                }
                if simple && items.is_empty() && keywords.intersection(&ix[i].keys).count() < 2 {
                    continue;
                }
                let both = tell
                    || ix[i].chars < 22 && pack.lines.len() <= 5
                    || hit("chat.owe", &ix[i].user);
                pack.add(
                    i,
                    "hit",
                    both && (!expanded || tell && pack.lines.len() < 8),
                );
                if both {
                    pack.add(i, "hit", false)
                }
                if pack.lines.len()
                    >= if !asking {
                        10
                    } else if expanded {
                        540
                    } else {
                        17
                    }
                {
                    break;
                }
            }
        }
    }
    if automatic && checked && links.is_empty() {
        if pack.lines.is_empty() {
            return Recall::status("budget");
        }
        quiet = true;
        guide = caption("quiet");
    }
    let sections = array(&DATA["sections"])
        .unwrap()
        .iter()
        .map(|pair| (val(&pair[0]), val(&pair[1])));
    let text = pack.render(header, sections)
        + "\n"
        + guide
        + &hints(ix, q, items.iter().filter(|d| pack.has(d.pos)));
    if count(&text) > limit || pack.tried && pack.lines.is_empty() {
        return Recall::status("budget");
    }
    let mut out = pack.deliver(text, items);
    out.status = if quiet {
        "quiet"
    } else if pack.lines.is_empty() {
        "empty"
    } else {
        "ready"
    };
    out.omitted_recent = (q.cut + 1..=ix.len())
        .filter(|i| !pack.has(*i))
        .map(|i| ix[i].turn)
        .collect();
    out.associations = links;
    out.disputed_turns = check.disputes.into_iter().map(|i| ix[i].turn).collect();
    out
}
