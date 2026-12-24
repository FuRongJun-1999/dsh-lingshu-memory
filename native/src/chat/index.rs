//! 对话位置从一开始。对外仅交付保留原文中的轮号。
use super::*;
use crate::{
    chat_dates::cues,
    clues::cue,
    signals::{CHAT, interpret},
};
use std::collections::BTreeMap;
use std::ops::Deref;

static WEAK: LazyLock<Keys> =
    LazyLock::new(|| serde_json::from_value(DATA["weak"].clone()).unwrap());
static TOPICS: LazyLock<Vec<Vec<String>>> =
    LazyLock::new(|| serde_json::from_value(DATA["topics"].clone()).unwrap());
fn themes(s: &str) -> u64 {
    TOPICS.iter().enumerate().fold(0, |mask, (i, row)| {
        if row.iter().any(|k| s.contains(k)) {
            mask | 1 << i
        } else {
            mask
        }
    })
}
pub fn low(t: &str) -> bool {
    count(t) == 1 && caption("low").contains(t)
}
pub fn atoms(s: &str) -> Vec<String> {
    let mut out = vec![];
    for m in cue("terms.cjk")
        .find_iter(s.to_lowercase().as_str())
        .flatten()
    {
        let word = m.as_str();
        if word.is_ascii() {
            out.push(word.into());
            continue;
        }
        let chars = word.chars().collect::<Vec<_>>();
        out.extend(chars.iter().map(char::to_string));
        out.extend(chars.windows(2).map(|pair| pair.iter().collect::<String>()));
    }
    out
}
pub fn terms(s: &str) -> Keys {
    atoms(s)
        .into_iter()
        .filter(|x| count(x) > 1 && !WEAK.contains(x))
        .collect()
}
fn salience(s: &str) -> f64 {
    [
        ("terms.bound", 0.26),
        ("terms.revise", 0.26),
        ("terms.rich", 0.36),
    ]
    .into_iter()
    .filter(|(rule, _)| hit(rule, s))
    .map(|(_, n)| n)
    .sum()
}
pub fn equivalent(k: &str) -> Vec<&str> {
    if let Some((_, group)) = CHAT.names.iter().find(|(name, _)| name == k) {
        CHAT.names
            .iter()
            .filter(|(_, term)| term == group)
            .map(|(name, _)| name.as_str())
            .collect()
    } else {
        vec![k]
    }
}
#[derive(Clone)]
pub struct Query<'a> {
    pub text: &'a str,
    pub at: Time,
    pub cut: usize,
    pub keys: Keys,
    pub topics: u64,
    pub asked: bool,
    pub past: bool,
    pub calm: bool,
    pub blocked: bool,
}
impl<'a> Query<'a> {
    pub fn parse(text: &'a str, at: Time, cut: usize) -> Self {
        Self {
            text,
            at,
            cut,
            keys: terms(text),
            topics: themes(text),
            asked: hit("terms.ask", text),
            past: hit("terms.retro", text),
            calm: !hit("terms.upset", text),
            blocked: hit("terms.stop", text),
        }
    }
}
#[derive(Clone, Debug, Serialize)]
pub struct Due {
    pub score: f64,
    pub pos: usize,
    pub hint: Mention,
    pub links: Vec<usize>,
}
pub struct Entry {
    pub row: Turn,
    pub at: Time,
    pub keys: Keys,
    pub topics: u64,
    pub weight: f64,
    pub dates: Vec<Mention>,
    pub length: usize,
    pub chars: usize,
}
impl Deref for Entry {
    type Target = Turn;
    fn deref(&self) -> &Self::Target {
        &self.row
    }
}
#[derive(Default)]
pub struct Index {
    rows: Vec<Entry>,
    pub posts: HashMap<String, Vec<(usize, usize, usize)>>,
    pub calendar: HashMap<NaiveDate, Vec<(usize, usize)>>,
    pub size: usize,
    pub total_terms: usize,
}
impl std::ops::Index<usize> for Index {
    type Output = Entry;
    fn index(&self, i: usize) -> &Entry {
        &self.rows[i - 1]
    }
}
impl Index {
    pub fn len(&self) -> usize {
        self.rows.len()
    }
    pub fn freq(&self, k: &str) -> usize {
        self.posts.get(k).map_or(0, Vec::len)
    }
    pub fn append(
        &mut self,
        rows: &[Turn],
        deadline: Option<Time>,
        calendar: Option<&Lunar>,
    ) -> Result<()> {
        let mut before = self.rows.last().map(|x| (x.turn, x.at));
        let mut times = Vec::with_capacity(rows.len());
        for row in rows {
            let at = row.checked(true)?;
            if let Some((n, t)) = before {
                check(n < row.turn && t <= at, "order")?
            }
            check(deadline.is_none_or(|now| at <= now), "future")?;
            before = Some((row.turn, at));
            times.push(at);
        }
        for (row, at) in rows.iter().zip(times) {
            let i = self.len() + 1;
            let dates = cues(&row.user, at.date_naive(), &row.assistant, calendar);
            let mut counts = HashMap::<String, (usize, usize)>::new();
            let user = atoms(&row.user);
            let assistant = atoms(&row.assistant);
            let length = user.len() + assistant.len();
            for t in user {
                counts.entry(t).or_default().0 += 1
            }
            for t in assistant {
                counts.entry(t).or_default().1 += 1
            }
            let keys = counts
                .iter()
                .filter(|(t, (f, _))| *f > 0 && count(t) > 1 && !WEAK.contains(*t))
                .map(|(t, _)| t.clone())
                .collect();
            for (t, (u, a)) in counts {
                self.posts.entry(t).or_default().push((i, u, a))
            }
            for (j, d) in dates.iter().enumerate() {
                self.calendar.entry(d.on).or_default().push((i, j))
            }
            let chars = count(&row.user);
            self.size += chars;
            self.total_terms += length;
            self.rows.push(Entry {
                row: row.clone(),
                at,
                keys,
                topics: themes(&row.user),
                weight: salience(&row.user),
                dates,
                length,
                chars,
            });
        }
        Ok(())
    }
    pub fn rewind(&mut self, cut: usize) {
        while self.rows.len() > cut {
            let row = self.rows.pop().unwrap();
            let tokens = atoms(&row.user)
                .into_iter()
                .chain(atoms(&row.assistant))
                .collect::<Keys>();
            for t in tokens {
                let bucket = self.posts.get_mut(&t).unwrap();
                bucket.pop();
                if bucket.is_empty() {
                    self.posts.remove(&t);
                }
            }
            for m in row.dates {
                let bucket = self.calendar.get_mut(&m.on).unwrap();
                bucket.pop();
                if bucket.is_empty() {
                    self.calendar.remove(&m.on);
                }
            }
            self.size -= row.chars;
            self.total_terms -= row.length;
        }
    }
    pub fn related(&self, pos: usize, keys: &Keys, limit: usize) -> Vec<usize> {
        let n = self.len() as f64;
        let max = (n * 0.18 + 1.).clamp(2., 380.);
        let mut seed = self[pos]
            .keys
            .iter()
            .map(|k| (self.freq(k), k))
            .filter(|(f, _)| *f > 1 && (*f as f64) <= max)
            .collect::<Vec<_>>();
        seed.sort_unstable();
        let mut scores = HashMap::<usize, f64>::new();
        let mut order = vec![];
        for (f, t) in seed.into_iter().take(15) {
            let w = ((n + 1.) / (f as f64 + 0.5)).ln().powf(1.7)
                * if keys.contains(t) { 1.65 } else { 1. };
            for &(i, u, _) in &self.posts[t] {
                if i != pos && u > 0 {
                    *scores.entry(i).or_insert_with(|| {
                        order.push(i);
                        0.
                    }) += w
                }
            }
        }
        let rate = |i: usize| {
            let gap = seconds(self[i].at, self[pos].at).abs();
            scores[&i] / (2. + (1. + self[i].keys.len() as f64 / 12.).sqrt())
                * (1.
                    + 0.25 * self[i].weight
                    + 0.45 / (1. + gap / 86400.)
                    + if gap < 1800. { 0.38 } else { 0. })
        };
        order.sort_by(|a, b| rate(*b).total_cmp(&rate(*a)));
        order.truncate(limit);
        order
    }
    pub fn due(&self, q: &Query) -> Vec<Due> {
        let day = q.at.date_naive();
        let mut days = vec![(day, 1.)];
        if q.at.hour() >= 17 {
            days.push((day.succ_opt().unwrap(), 0.55))
        }
        let mut candidates = BTreeMap::new();
        for (d, factor) in days {
            for &(i, j) in self.calendar.get(&d).into_iter().flatten() {
                let row = &self[i];
                if row.at.offset() != q.at.offset() {
                    continue;
                }
                let m = &row.dates[j];
                let mut score = m.score * factor;
                if score < 2.65 {
                    continue;
                }
                score += (row.keys.intersection(&q.keys).count() as f64 * 0.8).min(2.4);
                if row.keys.is_empty() {
                    score *= 0.75
                }
                if hit("terms.stopdate", &row.user)
                    && !row.user.contains("改到")
                    && !row.user.contains("改在")
                {
                    score -= 1.5
                }
                candidates.entry(i).or_insert((score, m));
            }
        }
        let mut order = candidates.keys().copied().collect::<Vec<_>>();
        order.sort_by(|a, b| candidates[b].0.total_cmp(&candidates[a].0).then(b.cmp(a)));
        let mut out = vec![];
        for i in order.into_iter().take(9) {
            let (mut score, m) = candidates[&i];
            let links = self.related(i, &q.keys, 7);
            if links.iter().any(|j| {
                candidates.get(j).is_some_and(|x| x.1.on == m.on)
                    && !self[i].keys.is_disjoint(&self[*j].keys)
            }) {
                score += 1.25
            }
            out.push(Due {
                score: format!("{score:.3}").parse().unwrap(),
                pos: i,
                hint: m.clone(),
                links,
            })
        }
        out.sort_by(|a, b| b.score.total_cmp(&a.score).then(b.pos.cmp(&a.pos)));
        out
    }

    pub fn matches(&self, q: &Query) -> Vec<usize> {
        let n = self.len();
        if n == 0 {
            return vec![];
        }
        let avg = self.size as f64 / n as f64;
        let mut extra = Keys::new();
        for i in n.saturating_sub(3).max(q.cut + 1)..=n {
            extra.extend(self[i].keys.difference(&q.keys).cloned())
        }
        let mut scores = HashMap::<usize, f64>::new();
        let mut strong = HashMap::<usize, f64>::new();
        let mut order = Vec::new();
        let mut seen = Keys::new();
        for term in atoms(q.text)
            .into_iter()
            .filter(|t| seen.insert(t.clone()))
            .chain(extra.iter().take(80).cloned())
        {
            let Some(entries) = self.posts.get(&term) else {
                continue;
            };
            let idf = ((n as f64 + 1.) / (entries.len() as f64 + 0.5)).ln();
            let single = count(&term) == 1;
            if low(&term) || idf < 0.75 && (single || entries.len() > 1) {
                continue;
            }
            let mut weight = idf.powf(1.85);
            if single {
                weight *= 0.55
            }
            if WEAK.contains(&term) {
                weight *= 0.55
            }
            if extra.contains(&term) {
                weight *= if q.keys.len() < 9 { 0.32 } else { 0.12 }
            }
            for &(i, u, a) in entries {
                if i > q.cut {
                    break;
                }
                let (u, a) = (u.min(4) as f64, a.min(3) as f64);
                let norm = 0.55 + 0.45 * self[i].chars as f64 / avg.max(10.);
                let value = weight
                    * if u > 0. {
                        1.85 * u / (u + 0.85 * norm)
                    } else {
                        0.33 * 1.7 * a / (a + 0.7 * norm)
                    };
                *scores.entry(i).or_insert_with(|| {
                    order.push(i);
                    0.
                }) += value;
                if u > 0. && !single && !extra.contains(&term) {
                    let best = strong.entry(i).or_default();
                    *best = best.max(value);
                }
            }
        }
        order.sort_by(|a, b| scores[b].total_cmp(&scores[a]));
        order.truncate(260);
        for i in (1..=q.cut).rev().take(70) {
            if seconds(q.at, self[i].at) > 90000. {
                break;
            }
            if scores.contains_key(&i) && !order.contains(&i) {
                order.push(i)
            }
        }
        let rank = |i: usize| {
            let age = seconds(q.at, self[i].at) / 86400.;
            let overlap = (self[i].topics & q.topics).count_ones();
            let x = (scores[&i] + 0.4 * strong.get(&i).copied().unwrap_or_default())
                * (1. + 0.24 * self[i].weight)
                * (1. + 0.25 * overlap.min(3) as f64);
            x * (1. + 2. / (1. + age) + if age <= 1. { 0.4 } else { 0. })
        };
        order.sort_by(|a, b| rank(*b).total_cmp(&rank(*a)).then(b.cmp(a)));
        order
    }
    pub fn aliases(&self, q: &Query) -> BTreeMap<usize, &'static str> {
        let signals = interpret(&cue("terms.keep").replace_all(q.text, ""));
        let topics = CHAT.explicit(CHAT.names.iter().map(|p| p.1.as_str()), &signals);
        let mut related = BTreeMap::new();
        for (alias, topic) in &CHAT.names {
            if !topics.contains(&topic.as_str()) {
                continue;
            }
            let head = crate::signals::first(alias, 2);
            for &(i, u, _) in self.posts.get(head).into_iter().flatten().rev().take(20) {
                if u > 0 && i <= q.cut && self[i].user.contains(alias) {
                    related.insert(i, alias.as_str());
                }
            }
        }
        related.into_iter().rev().take(6).collect()
    }
    pub fn rank(&self, q: &Query, dates: &[Due]) -> Vec<usize> {
        let mut base = self.matches(q);
        if base.is_empty() && q.asked {
            base.extend(self.aliases(q).into_keys().rev())
        }
        let mut scores = base
            .iter()
            .enumerate()
            .map(|(k, i)| (*i, 1. / (6. + k as f64)))
            .collect::<HashMap<_, _>>();
        let short = self.size <= 60 * self.len();
        let mut reserve = |i: usize, w: f64| {
            if i > 0 && i <= q.cut {
                let value = scores.entry(i).or_default();
                *value = value.max(w)
            }
        };
        for (k, &i) in base.iter().take(16).enumerate() {
            for j in [i - 1, i + 1, i.saturating_sub(2), i + 2] {
                if !(1..=q.cut).contains(&j)
                    || seconds(self[i].at, self[j].at).abs() > 1800.
                    || self[j].chars < 5
                {
                    continue;
                }
                let rare = self[i]
                    .keys
                    .intersection(&self[j].keys)
                    .filter(|t| (self.freq(t) as f64) < (0.02 * self.len() as f64).max(20.))
                    .count();
                let u = &self[j].user;
                if rare > 0
                    && (rare >= 2 || !self[j].keys.is_disjoint(&q.keys) || hit("terms.follow", u))
                    || short && i.abs_diff(j) == 1 && hit("terms.follow", u) && hit("terms.rich", u)
                {
                    reserve(
                        j,
                        if i.abs_diff(j) == 1 { 0.76 } else { 0.61 } / (7. + k as f64),
                    )
                }
            }
        }
        for (k, &i) in base
            .iter()
            .filter(|&&i| seconds(q.at, self[i].at) < 86400.)
            .take(6)
            .enumerate()
        {
            reserve(i, 1. / (8. + 4. * k as f64))
        }
        for j in (1..=q.cut).rev().take(16) {
            if seconds(q.at, self[j].at) < 90000.
                && (self[j].weight >= 0.35
                    || self[j].topics & q.topics != 0
                    || !self[j].keys.is_disjoint(&q.keys))
            {
                reserve(j, 1. / (13. + 2.5 * (q.cut - j) as f64))
            }
        }
        for (k, &i) in base.iter().take(5).enumerate() {
            for (r, j) in self.related(i, &q.keys, 4).into_iter().enumerate() {
                if !self[j].keys.is_disjoint(&q.keys) || self[j].weight > 0.2 {
                    reserve(j, 1. / (11 + 3 * k + 4 * r) as f64)
                }
            }
        }
        for (k, d) in dates.iter().enumerate() {
            if d.score < 3.6 {
                continue;
            }
            let i = d.pos;
            reserve(i, 1. / (2 + 2 * k) as f64);
            for (r, &j) in d.links.iter().take(4).enumerate() {
                reserve(j, 1. / (7 + 3 * k + 3 * r) as f64)
            }
            for j in [i - 1, i + 1] {
                if (1..=q.cut).contains(&j)
                    && seconds(self[j].at, self[i].at).abs() < 900.
                    && (hit("terms.rich", &self[j].user)
                        || !self[i].keys.is_disjoint(&self[j].keys))
                {
                    reserve(j, 1. / (12 + 4 * k) as f64)
                }
            }
        }
        let mut result = scores.keys().copied().collect::<Vec<_>>();
        result.sort_by(|a, b| scores[b].total_cmp(&scores[a]).then(b.cmp(a)));
        result
    }
}
#[cfg(test)]
pub(crate) fn compare(x: &V, action: &str) -> Result<V> {
    let rows = |k: &str| {
        serde_json::from_value::<Vec<Turn>>(x.get(k).cloned().unwrap_or_else(|| json!([])))
            .map_err(|_| "turn")
    };
    let t = instant(val(&x["now"]))?;
    let mut ix = Index::default();
    ix.append(&rows("history")?, None, None)?;
    let q = Query::parse(val(&x["question"]), t, ix.len());
    ix.append(&rows("recent")?, Some(t), None)?;
    if action == "lookup" {
        let order = lookup::rank(&ix, &q);
        return Ok(json!({"order":order,"events":lookup::events(&ix,&q,&order)}));
    }
    if action == "association" {
        let p = due::plan(&ix, &q, x["max_chars"].as_u64().unwrap() as usize);
        let mut order = other(&ix, &q, &p.items);
        if p.automatic {
            order.truncate(24)
        }
        let selected = association::choose(&ix, &q, &order, p.automatic || !p.items.is_empty());
        return Ok(
            json!({"order":order,"chosen":selected.chosen,"held":selected.held,"disputes":selected.disputes}),
        );
    }
    if action == "due" {
        let p = due::plan(&ix, &q, x["max_chars"].as_u64().unwrap() as usize);
        return Ok(
            json!({"plan":[p.thread,p.asking,p.simple,p.quiet,p.items,p.limit,p.automatic],"calendar":due::calendar(&ix,&q)}),
        );
    }
    let due = ix.due(&q);
    Ok(json!({"matches":ix.matches(&q),"aliases":ix.aliases(&q),"rank":ix.rank(&q,&due),"due":due}))
}
