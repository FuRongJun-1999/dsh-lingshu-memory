//! 额外阅读容量用于补齐助手回复和相关原话。只补经过同一套校验的轮次。
use super::*;
use crate::{clues::any, signals::first};
use std::collections::HashSet;

fn priority(question: &str, user: &str, reply: &str) -> usize {
    let overlap = terms(question)
        .intersection(&terms(&format!("{reply} {user}")))
        .count();
    let reason = rx!("提醒|答应|记着|说好|设定|下次|叫我|我会|改成|承诺|约定|记住|我来|记下|别忘")
        .is_match(reply);
    2 * overlap.min(5)
        + 3 * usize::from(reason)
        + usize::from(rx!("你|怎么|[?？]|帮我").is_match(user))
}
fn combine(paths: &[Vec<usize>]) -> Vec<usize> {
    let n = paths.iter().map(Vec::len).max().unwrap_or_default();
    (0..n)
        .flat_map(|i| paths.iter().filter_map(move |p| p.get(i).copied()))
        .collect()
}
fn unique(items: impl IntoIterator<Item = usize>) -> Vec<usize> {
    let mut seen = HashSet::new();
    items.into_iter().filter(|i| seen.insert(*i)).collect()
}
pub fn deep(ix: &Index, q: &Query, p: &due::Plan) -> bool {
    !p.quiet
        && (p.asking
            || any(&["due.people", "due.explicit"], &p.thread)
            || q.past
            || !p.items.is_empty()
            || ix.len() > q.cut)
}
fn shelves(ix: &Index, q: &Query, query: &Query) -> Vec<usize> {
    let mut anchors = query
        .keys
        .iter()
        .filter(|k| ix.freq(k) > 0)
        .map(|k| (ix.freq(k), k))
        .collect::<Vec<_>>();
    anchors.sort_unstable();
    let mut freq = HashMap::new();
    for (n, k) in anchors.into_iter().take(32) {
        for &(i, u, _) in ix.posts[k].iter().rev().take(160) {
            if i <= q.cut {
                let total = q.cut as f64 + 1.;
                *freq.entry(i).or_default() +=
                    if u > 0 { 1. } else { 0.55 } * (total / (n as f64 + 0.5).min(total)).ln();
            }
        }
    }
    let mut groups: Vec<(&str, Vec<_>)> = vec![];
    for i in sort_scores(&freq).into_iter().take(160) {
        if restricted(ix, i) {
            continue;
        }
        let s = &ix[i];
        let p = if hit("more.person", &s.user) {
            "contacts"
        } else if hit("more.method", &s.user) {
            "library"
        } else {
            "diary"
        };
        let group = groups.iter().position(|g| g.0 == p).unwrap_or_else(|| {
            groups.push((p, vec![]));
            groups.len() - 1
        });
        groups[group].1.push((i, s.user.as_str(), s.at))
    }
    let paths = groups
        .iter()
        .map(|(_, docs)| crate::search::rank_turns(first(query.text, 256), q.at, docs))
        .collect::<Vec<_>>();
    combine(&paths)
}
fn contiguous(ix: &Index, i: usize, j: usize) -> bool {
    ix[i].turn.abs_diff(ix[j].turn) == i.abs_diff(j) as u64
}
pub fn addresses(ix: &Index, q: &Query, items: &[Due], base: &[usize]) -> Vec<usize> {
    let thread = (ix.len().saturating_sub(3).max(q.cut + 1)..=ix.len())
        .map(|i| ix[i].user.as_str())
        .chain([q.text])
        .collect::<Vec<_>>()
        .join(" ");
    let query = Query::parse(&thread, q.at, q.cut);
    let mut events = lookup::events(ix, &query, &lookup::rank(ix, &query));
    events.truncate(160);
    let prior = (q.cut.saturating_sub(55).max(1)..=q.cut)
        .map(|i| (i, (1. + ix[i].weight) / (10 + q.cut - i) as f64))
        .collect();
    let mut rel = HashMap::new();
    let mut edges = HashMap::new();
    for (rank, i) in unique(base.iter().take(12).chain(events.iter().take(10)).copied())
        .into_iter()
        .enumerate()
    {
        if i > q.cut || restricted(ix, i) {
            continue;
        }
        for j in [
            i + 1,
            i - 1,
            i + 2,
            i.saturating_sub(2),
            i + 3,
            i.saturating_sub(3),
        ] {
            if (1..=q.cut).contains(&j)
                && contiguous(ix, i, j)
                && seconds(ix[i].at, ix[j].at).abs() <= 1800.
            {
                *edges.entry(j).or_default() +=
                    (1. + ix[j].weight) / (6 + rank) as f64 / (1 + i.abs_diff(j)) as f64
            }
        }
        for (k, j) in ix.related(i, &query.keys, 12).into_iter().enumerate() {
            if j <= q.cut {
                *rel.entry(j).or_default() += 1. / (rank + 5) as f64 / (k + 3) as f64
            }
        }
        let mut keys = ix[i]
            .keys
            .iter()
            .map(|t| (ix.freq(t), t))
            .filter(|(n, t)| (2..=60).contains(n) && ix[i].user.contains(*t))
            .collect::<Vec<_>>();
        keys.sort_unstable();
        for (n, t) in keys.into_iter().take(12) {
            for &(j, u, _) in &ix.posts[t] {
                if u > 0 && j <= q.cut && j != i {
                    *rel.entry(j).or_default() += (1. + ix[j].weight)
                        * ((ix.len() + 1) as f64 / n as f64).ln()
                        / (8 + rank) as f64
                        / (n + 5) as f64
                }
            }
        }
    }
    let branches = [
        ix.rank(q, items),
        events,
        sort_scores(&rel),
        sort_scores(&edges),
        sort_scores(&prior),
    ];
    let mut old = unique(
        base.iter()
            .take(7)
            .copied()
            .chain(combine(&branches).into_iter().filter(|i| *i <= q.cut)),
    );
    old.truncate(280);
    let mut episodes = HashMap::new();
    for (rank, &i) in old.iter().take(65).enumerate() {
        if restricted(ix, i) {
            continue;
        }
        for j in i.saturating_sub(5).max(1)..=q.cut.min(i + 5) {
            if i == j || !contiguous(ix, i, j) {
                continue;
            }
            let age = seconds(ix[i].at, ix[j].at).abs();
            if age <= 2400. {
                *episodes.entry(j).or_default() += (1. + ix[j].weight)
                    / (8 + rank) as f64
                    / (1 + i.abs_diff(j)) as f64
                    / (1. + age / 1800.)
            }
        }
    }
    let first = old.iter().copied().take(14).collect::<Vec<_>>();
    let mut out = unique(
        first
            .into_iter()
            .chain(combine(&[old, sort_scores(&episodes)])),
    );
    out.truncate(600);
    out
}
pub fn supplement(ix: &Index, q: &Query, mut found: Recall, max: usize) -> Recall {
    if found.status != "ready" || !found.disputed_turns.is_empty() {
        return found;
    }
    let header = caption("header");
    let mut lines = header.to_owned();
    let mut space = max.saturating_sub(count(&found.prompt));
    let mut used = found.used_turns.iter().copied().collect::<BTreeSet<_>>();
    let mut replies = HashSet::new();
    let mut pending = vec![];
    for i in 1..=q.cut {
        let row = &ix[i];
        if !used.contains(&row.turn) || row.assistant.is_empty() {
            continue;
        }
        if found
            .prompt
            .contains(&format!("{}\n我答：{}", row.user, row.assistant))
        {
            replies.insert(row.turn);
        } else if !restricted(ix, i) {
            pending.push((priority(q.text, &row.user, &row.assistant), i))
        }
    }
    pending.sort_unstable();
    let reply = |i: usize| format!("\n〔第{}轮，助手回复〕{}", ix[i].turn, ix[i].assistant);
    for (_, i) in pending.into_iter().rev() {
        let extra = reply(i);
        if count(&extra) > space {
            continue;
        }
        space -= count(&extra);
        lines.push_str(&extra);
        replies.insert(ix[i].turn);
    }
    if space > 90 {
        let p = due::plan(ix, q, max);
        if deep(ix, q, &p) {
            let query = Query::parse(&p.thread, q.at, q.cut);
            let plain = ix
                .matches(&query)
                .into_iter()
                .filter(|i| *i <= q.cut && !restricted(ix, *i))
                .take(90)
                .collect::<Vec<_>>();
            for phase in 0..=1 {
                if space < 32 {
                    break;
                }
                let mut order = if phase == 0 {
                    plain.clone()
                } else {
                    shelves(ix, q, &query)
                        .into_iter()
                        .filter(|i| !plain.contains(i))
                        .collect()
                };
                let mut others = vec![];
                for &i in order.iter().take(35) {
                    for j in ix.related(i, &query.keys, 6).into_iter().chain([
                        i - 1,
                        i + 1,
                        i.saturating_sub(2),
                        i + 2,
                    ]) {
                        if (1..=q.cut).contains(&j) && !restricted(ix, j) {
                            if i.abs_diff(j) <= 2
                                && (seconds(ix[i].at, ix[j].at).abs() > 1800.
                                    || !contiguous(ix, i, j))
                            {
                                continue;
                            }
                            others.push(j);
                        }
                    }
                }
                order.extend(others);
                let candidates = unique(order);
                let choices = association::choose(ix, q, &candidates, true);
                for i in candidates {
                    let row = &ix[i];
                    if choices.held.contains(&i)
                        || choices.disputes.contains(&i)
                        || restricted(ix, i)
                    {
                        continue;
                    }
                    let mut extra = String::new();
                    if !used.contains(&row.turn) {
                        extra = format!("\n〔第{}轮，{}，用户〕{}", row.turn, row.time, row.user)
                    }
                    if !row.assistant.is_empty() && !replies.contains(&row.turn) {
                        extra.push_str(&reply(i))
                    }
                    if extra.is_empty() || count(&extra) > space {
                        continue;
                    }
                    space -= count(&extra);
                    lines.push_str(&extra);
                    used.insert(row.turn);
                    if !row.assistant.is_empty() {
                        replies.insert(row.turn);
                    }
                }
            }
        }
    }
    lines.push_str(&found.prompt[header.len()..]);
    found.prompt = lines;
    found.used_turns = used.into_iter().collect();
    found
}
