//! 主动查证。保留原轮和相邻更正，预算不够时不截断原件。
use super::*;
use crate::clues::{any, cue};
use std::collections::HashSet;
static CUES: LazyLock<Vec<(regex::Regex, Vec<String>)>> = LazyLock::new(|| {
    array(&DATA["cues"])
        .unwrap()
        .iter()
        .map(|pair| {
            (
                regex::Regex::new(val(&pair[0])).unwrap(),
                serde_json::from_value(pair[1].clone()).unwrap(),
            )
        })
        .collect()
});
fn pairs(s: &str) -> Keys {
    atoms(s)
        .into_iter()
        .filter(|w| w.is_ascii() || count(w) > 1)
        .collect()
}
pub fn rank(ix: &Index, q: &Query) -> Vec<usize> {
    if ix.total_terms == 0 {
        return vec![];
    }
    let avg = ix.total_terms as f64 / ix.len() as f64;
    let mut scores = HashMap::<usize, (f64, f64)>::new();
    let mut seen = Keys::new();
    for term in atoms(q.text).into_iter().filter(|k| seen.insert(k.clone())) {
        let Some(postings) = ix.posts.get(&term) else {
            continue;
        };
        let weight = ((ix.len() as f64 + 1.) / (postings.len() as f64 + 0.5)).ln();
        for &(pos, u, a) in postings {
            let freq = (u + a) as f64;
            let norm = 0.25 + 0.75 * ix[pos].length as f64 / avg;
            let part = weight * (2.5 * freq / (freq + 1.5 * norm));
            let s = scores.entry(pos).or_default();
            s.0 += part;
            s.1 += part * weight;
        }
    }
    let mut cues = HashMap::<usize, f64>::new();
    for (_, keys) in CUES.iter().filter(|(p, _)| p.is_match(q.text)) {
        for k in keys {
            if let Some(hits) = ix.posts.get(k) {
                let boost = ((ix.len() as f64 + 1.) / (hits.len() as f64 + 0.5)).ln();
                for &(pos, user, _) in hits {
                    if user > 0 {
                        let v = cues.entry(pos).or_default();
                        *v = v.max(boost)
                    }
                }
            }
        }
    }
    for (pos, boost) in cues {
        let s = scores.entry(pos).or_default();
        s.0 += 2. * boost;
        s.1 += 2. * boost.powi(2)
    }
    let mut pool = scores.keys().copied().collect::<Vec<_>>();
    pool.sort_by(|a, b| scores[b].0.total_cmp(&scores[a].0).then(a.cmp(b)));
    pool.truncate(160);
    let priority =
        |i: usize| scores[&i].1 * (1. + 2. / (1. + seconds(q.at, ix[i].at).max(0.) / 86400.));
    pool.sort_by(|a, b| priority(*b).total_cmp(&priority(*a)));
    pool
}
pub fn events(ix: &Index, q: &Query, order: &[usize]) -> Vec<usize> {
    let mut local = HashMap::new();
    let needle = pairs(q.text);
    let mut df = HashMap::new();
    for &i in order.iter().take(64) {
        let words = pairs(&ix[i].user);
        for k in &words {
            *df.entry(k.clone()).or_insert(0) += 1
        }
        local.insert(i, words);
    }
    let mut out = order.to_vec();
    let mut scores = order
        .iter()
        .enumerate()
        .map(|(i, &p)| (p, 1. / (4 + i) as f64))
        .collect::<HashMap<_, _>>();
    for &i in order.iter().take(64) {
        let mut sum = 0.;
        let mut correction = 0.;
        for k in local[&i].intersection(&needle) {
            let value = (64. / df[k] as f64).ln_1p() - correction;
            let total = sum + value;
            correction = (total - sum) - value;
            sum = total;
        }
        *scores.get_mut(&i).unwrap() *= 1. + 0.9 * sum / (4. + sum);
    }
    let mut boost = |scores: &mut HashMap<usize, f64>, i: usize, j: usize, f: f64| {
        let new = scores[&i] * f;
        let old = scores.entry(j).or_insert_with(|| {
            out.push(j);
            0.
        });
        *old = old.max(new)
    };
    for (rank, &i) in order.iter().take(16).enumerate() {
        for j in [i + 1, i - 1, i + 2, i.saturating_sub(2)] {
            if j == 0
                || j > ix.len()
                || ix[j].turn as i64 - ix[i].turn as i64 != j as i64 - i as i64
                || seconds(ix[j].at, ix[i].at).abs() > 1500.
            {
                continue;
            }
            let text = ix[j].user.trim();
            if j == i + 1 && rank < 3 && !local[&i].is_disjoint(&needle) {
                boost(&mut scores, i, j, 0.48)
            }
            if count(text) < 5 {
                continue;
            }
            local.entry(j).or_insert_with(|| pairs(&ix[j].user));
            let shared = local[&i]
                .intersection(&local[&j])
                .filter(|t| df.get(*t).copied().unwrap_or(0) <= 4)
                .count();
            if shared >= 2
                || shared > 0
                    && (cue("lookup.follow")
                        .find(text)
                        .ok()
                        .flatten()
                        .is_some_and(|m| m.start() == 0)
                        || !local[&j].is_disjoint(&needle))
            {
                boost(&mut scores, i, j, 0.62)
            }
        }
    }
    if rx!("后来|进展|哪一步|对不上|矛盾|更正|改过|到底|办成|讲到").is_match(q.text)
    {
        for &i in order.iter().take(3) {
            for j in ix.related(i, &ix[i].keys, 4) {
                if ix[i]
                    .keys
                    .intersection(&ix[j].keys)
                    .filter(|k| ix.freq(k) <= 12)
                    .count()
                    >= 2
                {
                    boost(&mut scores, i, j, 0.55)
                }
            }
        }
    }
    out.sort_by(|a, b| scores[b].total_cmp(&scores[a]));
    out
}
fn guide(q: &str, refs: &[&Turn]) -> String {
    let wanted = pairs(q);
    let mut options = vec![];
    for (rank, r) in refs.iter().enumerate().take(8) {
        let overlap = wanted.intersection(&pairs(&r.user)).count();
        if overlap == 0 {
            continue;
        }
        for part in rx!(r"[。！；？\n]+")
            .split(&r.user)
            .map(str::trim)
            .filter(|s| (4..=32).contains(&count(s)))
        {
            let mut strength = 2 * pairs(part).intersection(&wanted).count() + overlap.min(2);
            if rx!("取消|改成|更正|后来|不再|不能|只有|必须|除非|限制|否则|不要|别再|才|如果|[0-9一二三四五六七八九十两百]").is_match(part){strength+=2}
            options.push((strength as f64 / (rank + 4) as f64, r.turn, part))
        }
    }
    options.sort_by(|a, b| b.partial_cmp(a).unwrap());
    let mut lines = vec![];
    let mut seen = HashSet::new();
    let mut used = 0;
    for (_, n, part) in options {
        let line = format!("〔{n}〕{part}");
        if used + count(&line) > 80 || !seen.insert(n) {
            continue;
        }
        used += count(&line) + 1;
        lines.push(line);
        if lines.len() >= 3 {
            break;
        }
    }
    let mut out = String::from("【核对】");
    if !lines.is_empty() {
        out.push_str(&format!(
            "先核对这些用户原话是否同一件事：{}。",
            lines.join("；")
        ))
    }
    let checks = [
        (
            rx!("几号|哪天|日期|多久|星期|日历|礼拜|周几|时间|什么时候"),
            "分开发言日与事件日，按实际参照日换算",
        ),
        (
            rx!("多少|几|花|钱|买|价格|清单|预算|账|报销|列|填"),
            "核对物品、数量和金额",
        ),
        (
            rx!("建议|怎么办|怎么|合适|想|带|要不要|可以|准备|咋"),
            "先说相关旧事和限制，再给具体建议",
        ),
    ];
    for (_, tip) in checks.into_iter().filter(|(re, _)| re.is_match(q)).take(2) {
        out.push_str(tip);
        out.push('。')
    }
    out.push_str("答全相关细节、起因、数字、对象、前后更正与例外。错误前提要纠正。勿串用其他事件。助手推测和计划不算结果，未知处别补写。不输出轮号。");
    out
}
#[derive(Serialize, Default, Debug)]
pub struct Review {
    pub status: &'static str,
    pub evidence: String,
    pub guidance: String,
}
/// 功能名：核对原轮交付。适用条件：提供已授权的排序结果和最近对话。
/// 子功能：验证唯一性、先后、字符预算和角色，按发言顺序输出。不适用条件：不截断原文或猜测缺轮。
pub fn prepare(
    question: &str,
    ranked: &[Turn],
    recent: &[Turn],
    now: Time,
    limit: usize,
    focused: bool,
) -> Result<Review> {
    check(
        !question.trim().is_empty()
            && count(question) <= 3200
            && ranked.len() <= 20
            && recent.len() <= 6
            && limit <= 3200,
        "request",
    )?;
    if ranked.is_empty() && recent.is_empty() {
        return Ok(Review {
            status: "empty",
            ..Default::default()
        });
    }
    let mut times = HashMap::new();
    for row in ranked.iter().chain(recent) {
        let time = row.checked(false)?;
        check(
            time <= now && times.insert(row.turn, time).is_none(),
            "duplicate or future",
        )?
    }
    let mut ordered = ranked.iter().collect::<Vec<_>>();
    ordered.sort_by_key(|r| r.turn);
    let mut prior = None;
    for row in ordered.iter().copied().chain(recent) {
        if let Some(n) = prior {
            check(n < row.turn && times[&n] <= times[&row.turn], "order")?
        }
        prior = Some(row.turn)
    }
    let evidence = format!(
        "【原话】\n{}\n【最近对话】\n{}",
        ordered
            .into_iter()
            .map(Turn::render)
            .collect::<Vec<_>>()
            .join("\n"),
        recent
            .iter()
            .map(Turn::render)
            .collect::<Vec<_>>()
            .join("\n")
    );
    let guide = if focused {
        caption("focused").to_string()
    } else {
        guide(
            question,
            &ranked.iter().chain(recent.iter().rev()).collect::<Vec<_>>(),
        )
    };
    let guidance = format!("\n{guide}");
    if count(&evidence) + count(&guidance) > limit {
        Ok(Review {
            status: "budget",
            ..Default::default()
        })
    } else {
        Ok(Review {
            status: "ready",
            evidence,
            guidance,
        })
    }
}

pub fn evidence(
    ix: &Index,
    q: &Query,
    limit: usize,
    only: Option<&BTreeSet<u64>>,
) -> Result<Recall> {
    let explicit = !due::calendar_pause(q);
    let intro = caption("intro");
    let deliver = |picked: &[Turn], recent: &[Turn], used_turns: Vec<u64>| -> Result<Recall> {
        let result = prepare(q.text, picked, recent, q.at, limit - count(intro), true)?;
        if result.status != "ready" {
            return Ok(Recall::status(result.status));
        }
        Ok(Recall {
            status: "ready",
            prompt: format!("{intro}{}{}", result.evidence, result.guidance),
            used_turns,
            ..Default::default()
        })
    };
    if let Some(only) = only {
        let positions = (1..=ix.len())
            .filter(|i| only.contains(&ix[*i].turn) && (explicit || !restricted(ix, *i)))
            .collect::<Vec<_>>();
        if positions.is_empty() {
            return Ok(Recall::status("empty"));
        }
        if positions.len() > 20 || limit <= count(intro) {
            return Ok(Recall::status("budget"));
        }
        for &i in &positions {
            if i == ix.len() {
                continue;
            }
            let next = &ix[i + 1];
            if next.turn == ix[i].turn + 1
                && !only.contains(&next.turn)
                && seconds(next.at, ix[i].at) <= 1500.
                && any(&["assoc.correct", "assoc.withdraw"], &next.user)
            {
                return Ok(Recall::status("incomplete"));
            }
        }
        let rows = positions
            .iter()
            .map(|i| ix[*i].row.clone())
            .collect::<Vec<_>>();
        return deliver(&rows, &[], rows.iter().map(|r| r.turn).collect());
    }
    let order = rank(ix, q)
        .into_iter()
        .filter(|i| explicit || !restricted(ix, *i))
        .collect::<Vec<_>>();
    if order.is_empty() {
        return Ok(Recall::status("empty"));
    }
    let mut room = limit.saturating_sub(count(intro) + count("【原话】\n\n【最近对话】\n") + 265);
    if room == 0 {
        return Ok(Recall::status("budget"));
    }
    let ranked = events(ix, q, &order);
    let short = (1..=ix.len())
        .rev()
        .take(40)
        .map(|i| ix[i].chars + count(&ix[i].assistant))
        .sum::<usize>()
        <= 100 * ix.len().min(40);
    let mut recent = vec![];
    let mut used = BTreeSet::new();
    let mut allowance = 1150.min(room / 2);
    for i in (1..=ix.len()).rev().take(if short { 6 } else { 1 }) {
        if !explicit && restricted(ix, i) {
            continue;
        }
        let row = &ix[i].row;
        let size = count(&row.render()) + 1;
        if size > allowance {
            break;
        }
        allowance -= size;
        room -= size;
        recent.push(row.clone());
        used.insert(row.turn);
    }
    recent.reverse();
    let both = hit("lookup.assistant", q.text);
    let wanted = atoms(q.text).into_iter().collect::<Keys>();
    let mut picked = vec![];
    for i in ranked {
        if used.contains(&ix[i].turn) || !explicit && restricted(ix, i) {
            continue;
        }
        let mut row = ix[i].row.clone();
        if !both && ix[i].chars > 35 && atoms(&row.user).iter().any(|k| wanted.contains(k)) {
            row.assistant.clear()
        }
        let size = count(&row.render()) + 1;
        if size > room {
            continue;
        }
        room -= size;
        used.insert(row.turn);
        picked.push(row);
        if picked.len() == 20 {
            break;
        }
    }
    if !order.iter().any(|i| used.contains(&ix[*i].turn)) {
        return Ok(Recall::status("budget"));
    }
    deliver(&picked, &recent, used.into_iter().collect())
}
