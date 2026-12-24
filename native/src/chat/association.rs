//! 关联提示必须同时通过人物、场景、时间、撤回和后续说法核对。
use super::*;
use crate::{
    clues::{any, cue, full},
    signals::{first, last, negated},
};
use std::collections::{BTreeMap, HashSet};

static NOISE: LazyLock<Keys> =
    LazyLock::new(|| serde_json::from_value(DATA["noise"].clone()).unwrap());
fn specific(k: &str) -> bool {
    !NOISE.contains(k)
        && !k.chars().all(|c| c.is_numeric())
        && full("assoc.count", k).is_none()
        && full("assoc.condition", k).is_none()
        && !k.chars().any(|c| caption("low").contains(c))
}
fn occasion(ix: &Index, q: &Query) -> String {
    let s = q.text;
    if !hit("assoc.meal", s)
        || hit("assoc.person", s)
        || rx!("我[爸妈]|别人|其他人|另一|换成|改给|给.{1,5}(?:做|买|点)").is_match(s)
    {
        return s.into();
    }
    for i in (q.cut + 1..=ix.len()).rev().take(3) {
        let u = &ix[i].user;
        if seconds(q.at, ix[i].at) > 1800.
            || restricted(ix, i)
            || any(&["assoc.withdraw", "dates.void"], u)
            || rx!("不来|不用|改天|换人|不吃了").is_match(u)
        {
            break;
        }
        if any(&["assoc.guest", "assoc.meal"], u) {
            return format!("{u} {s}");
        }
        if hit("assoc.person", u) {
            break;
        }
    }
    s.into()
}
type Relative = (String, &'static str);
fn parent(s: &str) -> Option<Relative> {
    let mut iter = cue("assoc.parent").find_iter(s).flatten();
    let m = iter.next()?;
    if iter.next().is_some() {
        return Some((String::new(), ""));
    }
    let prefix = cue("assoc.prefix")
        .split(&s[..m.start()])
        .flatten()
        .last()
        .unwrap_or("");
    if prefix == "的" {
        return Some((String::new(), ""));
    }
    let name = prefix.strip_suffix('的').unwrap_or(prefix);
    let owner = if name.is_empty() || name.ends_with('我') {
        "我"
    } else {
        name
    };
    Some((
        owner.into(),
        if m.as_str() == "父亲" || m.as_str().contains('爸') {
            "爸"
        } else {
            "妈"
        },
    ))
}
fn kin(role: &str) -> Vec<&'static str> {
    DATA["kin"][role]
        .as_array()
        .into_iter()
        .flatten()
        .map(val)
        .collect()
}
fn guests(ix: &Index, s: &str, cut: usize) -> BTreeMap<usize, &'static str> {
    let mut found = BTreeMap::new();
    if !any(&["assoc.guest", "assoc.meal"], s) {
        return found;
    }
    let Some(target) = parent(s) else {
        return found;
    };
    if target.0.is_empty() || negated(&s[..cue("assoc.parent").find(s).unwrap().unwrap().start()]) {
        return found;
    }
    for name in kin(target.1) {
        for &(pos, user, _) in ix.posts.get(name).into_iter().flatten().rev().take(32) {
            if user == 0 || pos > cut {
                continue;
            }
            let u = &ix[pos].user;
            if u.contains(name)
                && hit("assoc.meal", u)
                && any(&["assoc.condition", "terms.bound"], u)
                && parent(u).as_ref() == Some(&target)
            {
                found.entry(pos).or_insert(name);
            }
        }
    }
    found.into_iter().rev().take(6).collect()
}
fn who(s: &str) -> impl Iterator<Item = (&str, &str)> {
    cue("assoc.who")
        .captures_iter(s)
        .flatten()
        .map(|c| (c.get(1).unwrap().as_str(), c.get(2).unwrap().as_str()))
}
fn contains(s: &str, keys: &[&str]) -> bool {
    keys.iter().any(|k| s.contains(k))
}
fn object(s: &str, pos: usize) -> &str {
    s[pos..]
        .trim_start_matches(['吃', '喝', '用'])
        .trim_end_matches(['了', '的'])
}
fn opposed(a: &str, b: &str, keys: &[&str]) -> bool {
    if who(a).any(|(role, name)| who(b).any(|(r, n)| r != role && n == name)) {
        return false;
    }
    if !hit("assoc.polarity", a) && !hit("assoc.polarity", b) {
        return false;
    }
    for &key in keys {
        let equivalents = index::equivalent(key);
        if !contains(b, &equivalents) {
            continue;
        }
        for x in cue("assoc.clause")
            .split(a)
            .flatten()
            .filter(|v| v.contains(key))
            .take(3)
        {
            for y in cue("assoc.clause")
                .split(b)
                .flatten()
                .filter(|v| contains(v, &equivalents))
                .take(3)
            {
                let nx = hit("assoc.polarity", x);
                if nx == hit("assoc.polarity", y) {
                    continue;
                }
                let (neg, pos) = if nx { (x, y) } else { (y, x) };
                if let (Ok(Some(d)), Ok(Some(p))) = (
                    cue("assoc.polarity").find(neg),
                    cue("assoc.positive").find(pos),
                ) {
                    let a = object(neg, d.end());
                    let b = object(pos, p.end());
                    if (1..=6).contains(&count(a))
                        && (1..=6).contains(&count(b))
                        && !a.contains(b)
                        && !b.contains(a)
                    {
                        continue;
                    }
                    return true;
                }
            }
        }
    }
    false
}
fn separate(ix: &Index, pos: usize, j: usize, keys: &[&str], reply: bool) -> bool {
    let u = if reply { &ix[j].assistant } else { &ix[j].user };
    if rx!("都|一律|全部|一切|统统|所有|一起").is_match(u) {
        return false;
    }
    let local;
    let source = if reply {
        local = terms(u);
        &local
    } else {
        &ix[j].keys
    };
    let mut clues = source
        .difference(&ix[pos].keys)
        .filter_map(|t| {
            let f = ix.freq(t);
            ((2..=16).contains(&f) && specific(t) && !any(&["assoc.withdraw", "assoc.correct"], t))
                .then_some((f, t))
        })
        .collect::<Vec<_>>();
    clues.sort_unstable();
    clues.into_iter().take(6).any(|(_, term)| {
        ix.posts[term].iter().any(|&(i, user, _)| {
            i < j && user > 0 && contains(&ix[i].user, keys) && !restricted(ix, i)
        })
    })
}
struct History<'a> {
    checks: BTreeSet<usize>,
    aliases: Vec<&'a str>,
    objects: Vec<(usize, &'a str)>,
    context: bool,
}
fn history<'a>(ix: &'a Index, q: &Query, pos: usize, keys: &[&'a str]) -> History<'a> {
    let mut checks = (q.cut + 1..=ix.len()).collect::<BTreeSet<_>>();
    if pos < ix.len() {
        checks.insert(pos + 1);
    }
    let mut context = false;
    let mut aliases = vec![];
    for k in keys.iter().flat_map(|k| index::equivalent(k)) {
        if aliases.contains(&k) {
            continue;
        }
        aliases.push(k);
        let term = if k.is_ascii() { k } else { first(k, 2) };
        if let Some(bucket) = ix.posts.get(term) {
            if bucket.len() > 48 && pos < bucket[bucket.len() - 48].0 {
                context = true
            }
            for &(j, f, _) in bucket.iter().rev().take(48) {
                if f > 0 && ix[j].user.contains(k) {
                    checks.insert(j);
                }
            }
        }
    }
    let mut objects = ix[pos]
        .keys
        .iter()
        .filter_map(|t| {
            let f = ix.freq(t);
            ((2..=48).contains(&f) && !aliases.iter().any(|a| a.contains(t)) && specific(t))
                .then_some((f, t.as_str()))
        })
        .collect::<Vec<_>>();
    objects.sort_unstable();
    objects.truncate(6);
    for &(_, t) in &objects {
        for &(j, f, _) in &ix.posts[t] {
            if j > pos && f > 0 {
                checks.insert(j);
            }
        }
    }
    History {
        checks,
        aliases,
        objects,
        context,
    }
}
fn mentioned(ix: &Index, pos: usize, j: usize, keys: &[&str], aliases: &[&str]) -> bool {
    let s = &ix[j].assistant;
    let spoken = terms(s);
    let n = ix[pos]
        .keys
        .intersection(&spoken)
        .filter(|t| ix.freq(t) <= 8 && specific(t) && !keys.iter().any(|k| k.contains(*t)))
        .count();
    n >= 2
        || n == 1 && (count(s) <= 12 || rx!("带上|记得|别忘|还要|千万|拿上|备好").is_match(s))
        || contains(s, aliases) && !separate(ix, pos, j, aliases, true)
}
enum Review {
    Hold,
    Context,
    Opposed(BTreeSet<usize>),
}
fn review(ix: &Index, q: &Query, pos: usize, anchors: &[String]) -> Review {
    let u = &ix[pos].user;
    if q.text.trim() == u.trim() || any(&["assoc.withdraw", "assoc.correct"], q.text) {
        return Review::Hold;
    }
    let p = if hit("assoc.meal", u) {
        parent(u)
    } else {
        None
    };
    let family = p.as_ref().map(|p| kin(p.1)).unwrap_or_default();
    let keys = anchors.iter().map(String::as_str).collect::<Vec<_>>();
    let with_family = keys
        .iter()
        .chain(family.iter())
        .copied()
        .collect::<Vec<_>>();
    let History {
        checks,
        aliases,
        objects,
        mut context,
    } = history(ix, q, pos, &with_family);
    let mut against = BTreeSet::new();
    for j in checks {
        if j == pos {
            continue;
        }
        let row = &ix[j];
        let v = &row.user;
        let other = if family.is_empty() { None } else { parent(v) };
        let private = any(&["terms.stop", "assoc.private"], v);
        if other.as_ref().is_some_and(|x| !x.0.is_empty()) && other != p && !private {
            continue;
        }
        if j > q.cut && mentioned(ix, pos, j, &keys, &aliases) {
            context = true
        }
        let shared = contains(v, &aliases);
        let same = objects.iter().any(|(_, t)| v.contains(t));
        let adjacent = j == pos + 1
            && row.turn == ix[pos].turn + 1
            && seconds(row.at, ix[pos].at) <= 1200.
            && hit("assoc.previous", v.trim());
        if j > pos && (shared || same || adjacent && row.chars < 42) {
            if private {
                if !same
                    && !adjacent
                    && rx!("^(?:这条)?请?保密[，,:：]").is_match(v)
                    && hit("assoc.condition", v)
                    && !rx!("之前|上次|前面|全部|所有|都").is_match(v)
                {
                    continue;
                }
                if shared || adjacent {
                    return Review::Hold;
                }
                context = true
            }
            if any(&["assoc.withdraw", "assoc.correct"], v) {
                if shared && !same && !adjacent && separate(ix, pos, j, &aliases, false) {
                    continue;
                }
                if hit("assoc.closed", v) || adjacent {
                    return Review::Hold;
                }
                context = true
            }
        }
        if !shared || j < pos && hit("assoc.correct", u) {
            continue;
        }
        let conflicting = if !family.is_empty() && other == p {
            let role = family[1];
            opposed(
                &cue("assoc.parent").replace_all(u, role),
                &cue("assoc.parent").replace_all(v, role),
                &[role],
            )
        } else {
            opposed(u, v, &keys)
        };
        if conflicting {
            if j > q.cut || restricted(ix, j) {
                return Review::Hold;
            }
            against.insert(j);
        }
    }
    if context && against.is_empty() {
        Review::Context
    } else {
        Review::Opposed(against)
    }
}

#[derive(Default)]
struct Scene {
    pool: Vec<usize>,
    aliases: BTreeMap<usize, &'static str>,
    roles: BTreeMap<String, Keys>,
    requested: BTreeMap<String, Keys>,
    focus: Keys,
    people: Vec<String>,
    parent: Option<Relative>,
    meal: bool,
    fiction: bool,
    purpose: bool,
    confirm: bool,
}
fn scene(ix: &Index, q: &Query, order: &[usize]) -> Scene {
    let previous = if ix.len() > q.cut {
        ix[ix.len()].user.as_str()
    } else {
        ""
    };
    let fiction =
        hit("assoc.story", &format!("{} {previous}", q.text)) && hit("assoc.resume", q.text);
    let place = occasion(ix, q);
    let mut aliases = ix.aliases(q);
    let mut indices = aliases.keys().copied().rev().collect::<Vec<_>>();
    for (key, name) in guests(ix, &place, q.cut).into_iter().rev() {
        if aliases.insert(key, name).is_none() {
            indices.push(key)
        }
    }
    if aliases.is_empty()
        && ix.len() > q.cut
        && hit("assoc.follow_up", q.text.trim())
        && !restricted(ix, ix.len())
        && !rx!("不会|不去|不用|不再|没[有下]|不需要").is_match(q.text)
    {
        aliases = ix.aliases(&Query::parse(previous, q.at, q.cut));
        indices = aliases.keys().copied().rev().collect();
    }
    let mut seen = HashSet::new();
    let pool = order
        .iter()
        .copied()
        .chain(indices)
        .filter(|i| seen.insert(*i))
        .collect::<Vec<_>>();
    let mut roles = BTreeMap::<String, Keys>::new();
    let mut requested = BTreeMap::<String, Keys>::new();
    for (r, n) in who(&place) {
        requested.entry(n.into()).or_default().insert(r.into());
    }
    for &i in &pool {
        if i <= q.cut {
            for (r, n) in who(&ix[i].user) {
                if place.contains(n) {
                    roles.entry(n.into()).or_default().insert(r.into());
                }
            }
        }
    }
    let mut focus = if place == q.text {
        q.keys.clone()
    } else {
        terms(&place)
    };
    if fiction && !previous.is_empty() {
        focus.extend(terms(previous))
    }
    let people = cue("assoc.person")
        .find_iter(place.as_str())
        .flatten()
        .map(|m| m.as_str().to_string())
        .collect();
    Scene {
        pool,
        aliases,
        roles,
        requested,
        focus,
        people,
        parent: parent(&place),
        meal: any(&["assoc.meal", "assoc.guest"], &place),
        fiction,
        purpose: q.asked || hit("assoc.action", q.text),
        confirm: checking(q),
    }
}
fn kind(u: &str, alias: Option<&str>, fiction: bool, n: usize) -> Option<&'static str> {
    if hit("assoc.story", u) {
        fiction.then_some("story")
    } else if hit("assoc.commit", u) {
        Some("promise")
    } else if any(&["assoc.condition", "terms.bound"], u)
        || alias.is_some() && rx!("带|拿|备|放在|记在|装好|改用|换用").is_match(u)
    {
        Some("condition")
    } else if n >= 2 && hit("assoc.learned", u) {
        Some("experience")
    } else {
        None
    }
}
fn outside(ix: &Index, q: &Query, i: usize, alias: Option<&str>) -> bool {
    if let Some(name) = alias {
        for (topic, re) in [
            (
                "雨天",
                rx!("雨(?:已经|也|刚)?停了|(?:已经|现在|刚|又)?(?:放晴|天晴)了|不下雨了"),
            ),
            ("停电", rx!("来电了|恢复供电|供电(?:已经)?恢复")),
            ("断网", rx!("恢复联网|网络(?:已经)?恢复|网又通了|连上网了")),
        ] {
            if !index::equivalent(topic).contains(&name) {
                continue;
            }
            for m in re.find_iter(q.text) {
                let before = &q.text[..m.start()];
                if !negated(before) && !rx!("未$|如果|假如|万一|等到").is_match(last(before, 8))
                {
                    return true;
                }
            }
        }
    }
    let row = &ix[i];
    let u = &row.user;
    if hit("assoc.recurring", u) {
        return false;
    }
    if row.dates.is_empty() && hit("assoc.past_date", u) && !hit("assoc.commit", u) {
        return true;
    }
    if row.dates.is_empty() && !hit("assoc.today", u) {
        return false;
    }
    if row.at.offset() != q.at.offset() {
        return true;
    }
    if !row.dates.is_empty() {
        row.dates.iter().any(|m| m.on != q.at.date_naive())
    } else {
        row.at.date_naive() != q.at.date_naive()
    }
}
enum Candidate {
    Hold,
    None,
    Found(f64, Association),
}
fn candidate(
    ix: &Index,
    q: &Query,
    s: &Scene,
    i: usize,
    rank: usize,
    automatic: bool,
) -> Candidate {
    let row = &ix[i];
    let u = &row.user;
    if let Some(target) = &s.parent
        && !s.fiction
        && (!target.0.is_empty() || s.meal)
    {
        let person = parent(u);
        if (person.is_some() || s.meal) && (target.0.is_empty() || person.as_ref() != Some(target))
        {
            return Candidate::Hold;
        }
    }
    if s.roles.iter().any(|(name, options)| {
        u.contains(name)
            && (options.len() > 1 || s.requested.contains_key(name))
            && !s.requested.get(name).is_some_and(|r| {
                r.len() == 1 && r.iter().any(|role| u.contains(&format!("{role}{name}")))
            })
    }) {
        return Candidate::Hold;
    }
    if restricted(ix, i) {
        return Candidate::Hold;
    }
    let defer = || {
        if s.confirm {
            Candidate::None
        } else {
            Candidate::Hold
        }
    };
    if !s.fiction && hit("assoc.reported", u) || hit("assoc.withdraw", u) {
        return defer();
    }
    if hit("dates.void", u)
        || !(s.fiction && hit("assoc.story", u)) && any(&["assoc.unsure", "dates.doubt"], u)
    {
        return Candidate::None;
    }
    let shared = row
        .keys
        .intersection(&s.focus)
        .filter(|x| !NOISE.contains(*x))
        .map(String::as_str)
        .collect::<Vec<_>>();
    if shared.iter().any(|&x| {
        full("assoc.condition", x).is_none()
            && q.text.find(x).is_some_and(|pos| negated(&q.text[..pos]))
    }) {
        return defer();
    }
    let named = s
        .roles
        .keys()
        .filter(|t| u.contains(*t))
        .map(String::as_str)
        .collect::<HashSet<_>>();
    if (!named.is_empty() || s.people.iter().any(|p| u.contains(p)))
        && !s.fiction
        && hit("assoc.meal", u) != s.meal
    {
        return if automatic {
            Candidate::Hold
        } else {
            Candidate::None
        };
    }
    let mut hits = shared
        .iter()
        .copied()
        .filter(|&x| u.contains(x) && (specific(x) || named.contains(x)))
        .map(|x| (ix.freq(x), x))
        .collect::<Vec<_>>();
    hits.sort_unstable();
    let rare = hits
        .iter()
        .filter(|(f, _)| (*f as f64) <= (ix.len() as f64 * 0.02).clamp(8., 100.))
        .map(|(_, x)| *x)
        .collect::<Vec<_>>();
    let alias = s.aliases.get(&i).copied();
    if rare.is_empty() && alias.is_none() {
        return Candidate::None;
    }
    let Some(kind) = kind(u, alias, s.fiction, rare.len()) else {
        return Candidate::None;
    };
    if matches!(kind, "condition" | "promise") {
        if outside(ix, q, i, alias) {
            return defer();
        }
        if hit("assoc.past_date", q.text)
            && !rx!("今天|今晚|现在|明天|这次|下次|这回|接下来|准备|打算|又要").is_match(q.text)
        {
            return Candidate::None;
        }
    }
    if automatic
        && !(s.fiction
            || s.purpose
            || alias.is_some()
            || rare.len() >= 2 && (kind == "experience" || hit("assoc.condition", u)))
    {
        return Candidate::None;
    }
    if alias.is_none() && !s.fiction && rare.len() < 2 && !(s.purpose && hit("assoc.condition", u))
    {
        return Candidate::None;
    }
    if hit("assoc.done", q.text)
        && shared
            .iter()
            .any(|&x| specific(x) && alias.is_none_or(|a| !a.contains(x)))
    {
        return Candidate::Hold;
    }
    let mut seen = HashSet::new();
    let anchors = alias
        .into_iter()
        .chain(rare)
        .filter(|x| seen.insert(*x))
        .take(3)
        .map(str::to_owned)
        .collect();
    let score = hits
        .iter()
        .take(4)
        .map(|(f, _)| ((ix.len() as f64 + 1.) / (*f as f64 + 0.5)).ln())
        .sum::<f64>()
        + 2. * [
            alias.is_some(),
            hit("terms.revise", u),
            row.topics & q.topics != 0,
        ]
        .into_iter()
        .filter(|x| *x)
        .count() as f64
        + 8. / (rank + 2) as f64;
    Candidate::Found(
        score,
        Association {
            turn: row.turn,
            kind,
            anchors,
        },
    )
}

#[derive(Default)]
pub struct Choice {
    pub chosen: Vec<(usize, Association)>,
    pub held: BTreeSet<usize>,
    pub disputes: Vec<usize>,
}
/// 功能名：核准关联原话。适用条件：已选定单一话题和可见会话。
/// 子功能：逐条核对后文和异议，保留矛盾双方与引用的原轮。不适用条件：不自动挑选其中一方作结论。
pub fn choose(ix: &Index, q: &Query, order: &[usize], automatic: bool) -> Choice {
    let stop = || Choice {
        held: order.iter().copied().collect(),
        ..Default::default()
    };
    if q.blocked || any(&["assoc.private", "dates.void", "assoc.name"], q.text) {
        return stop();
    }
    let local;
    let next;
    let q = if hit("assoc.reported", q.text)
        && !(hit("assoc.story", q.text) && hit("assoc.resume", q.text))
    {
        let stripped = cue("assoc.quote").replace_all(q.text, "“…”");
        local = cue("assoc.sentence")
            .split(&stripped)
            .flatten()
            .filter(|p| !p.trim().is_empty() && !hit("assoc.reported", p))
            .collect::<Vec<_>>()
            .join("。");
        if local.is_empty() {
            return if checking(q) {
                Choice::default()
            } else {
                stop()
            };
        }
        next = Query::parse(&local, q.at, q.cut);
        &next
    } else {
        q
    };
    let scene = scene(ix, q, order);
    let mut options = vec![];
    let mut held = BTreeSet::new();
    let mut disputes = BTreeSet::new();
    for (rank, &i) in scene.pool.iter().enumerate() {
        if i > q.cut {
            continue;
        }
        let (score, item) = match candidate(ix, q, &scene, i, rank, automatic) {
            Candidate::Hold => {
                held.insert(i);
                continue;
            }
            Candidate::None => continue,
            Candidate::Found(score, item) => (score, item),
        };
        match review(ix, q, i, &item.anchors) {
            Review::Hold => {
                held.insert(i);
            }
            Review::Context => {
                if !(q.asked || scene.confirm) {
                    held.insert(i);
                }
            }
            Review::Opposed(others) if !others.is_empty() => {
                disputes.insert(i);
                disputes.extend(others);
            }
            _ => options.push((score, i, item)),
        }
    }
    options.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)));
    let mut seen = HashSet::new();
    let chosen = options
        .into_iter()
        .filter(|(_, i, _)| !disputes.contains(i) && seen.insert(ix[*i].user.trim()))
        .map(|(_, i, a)| (i, a))
        .collect();
    let pairs = if (scene.confirm || q.asked) && disputes.len() <= 6 && disputes.is_disjoint(&held)
    {
        disputes.iter().copied().collect()
    } else {
        vec![]
    };
    held.extend(disputes);
    Choice {
        chosen,
        held,
        disputes: pairs,
    }
}
