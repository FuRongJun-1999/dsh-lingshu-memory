//! 连接内的二字索引。预算不足或原文过长时仍逐一复核。
use super::*;
use crate::{
    recall::{CueQuery, cue_fields},
    search::clean,
    signals::{DEFAULT, TECH, first, last},
};
pub(super) struct Index {
    ids: Vec<String>,
    posts: HashMap<String, Vec<usize>>,
    scan: Vec<usize>,
}
impl Index {
    pub fn build<'a>(items: impl Iterator<Item = (&'a str, &'a str, &'a V)>) -> Self {
        let mut ids = vec![];
        let mut posts = HashMap::<String, Vec<usize>>::new();
        let mut scan = vec![];
        let mut budget = 524288usize;
        for (pos, (id, body, filing)) in items.enumerate() {
            ids.push(id.into());
            if budget == 0 || body.chars().count() > 16384 || pos >= u32::MAX as usize {
                scan.push(pos);
                continue;
            }
            let mut pairs = HashSet::new();
            for field in std::iter::once(clean(body)).chain(cue_fields(filing)) {
                for s in [DEFAULT.fold(&field), TECH.fold(&field), field] {
                    if s.is_empty() {
                        continue;
                    }
                    for ((start, _), (end, _)) in s
                        .char_indices()
                        .zip(s.char_indices().skip(2).chain([(s.len(), ' ')]))
                    {
                        if s[start..end].chars().nth(1).is_some() {
                            pairs.insert(s[start..end].to_owned());
                        }
                    }
                }
            }
            let charge =
                pairs.len() + 32 * pairs.iter().filter(|p| !posts.contains_key(*p)).count();
            if charge > budget {
                scan.push(pos);
                budget = 0;
                continue;
            }
            budget -= charge;
            for pair in pairs {
                posts.entry(pair).or_default().push(pos)
            }
        }
        Self { ids, posts, scan }
    }
    pub fn candidates(&self, q: &CueQuery) -> Vec<String> {
        if q.raw.is_empty() {
            return vec![];
        }
        if q.core.chars().nth(1).is_none() || q.folded.chars().nth(1).is_none() {
            return self.ids.clone();
        }
        let mut positions = self
            .scan
            .iter()
            .copied()
            .collect::<std::collections::BTreeSet<_>>();
        let get = |s: &str| self.posts.get(s).map(Vec::as_slice).unwrap_or_default();
        if let Some(c) = &q.compound
            && let Some(group) = c.anchors().iter().map(|s| get(s)).min_by_key(|x| x.len())
        {
            positions.extend(group);
        }
        for text in [&q.core, &q.folded] {
            let a = get(first(text, 2));
            let b = get(last(text, 2));
            if a.is_empty() || b.is_empty() {
                continue;
            }
            if std::ptr::eq(a, b) {
                positions.extend(a)
            } else {
                positions.extend(a.iter().filter(|pos| b.binary_search(pos).is_ok()).copied());
            }
        }
        positions.into_iter().map(|i| self.ids[i].clone()).collect()
    }
}
