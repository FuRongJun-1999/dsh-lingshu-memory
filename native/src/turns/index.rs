//! 只按事项内有依据的题名、标签与明确连接发现联想。
use super::*;
use crate::{
    inquiry,
    signals::{first, matches},
    view::Row,
};

pub(super) type Candidate = (String, Option<V>);

fn lead(r: &Row) -> bool {
    matches!(
        (val(&r.note["part"]), val(&r.note["kind"])),
        ("library", "claim" | "method") | ("contacts", "preference" | "profile")
    )
}

struct Entry {
    label: String,
    id: String,
    via: Vec<String>,
    name: String,
}

#[derive(Default)]
pub(crate) struct TopicIndex {
    buckets: HashMap<String, Vec<Entry>>,
    truncated: bool,
}
impl TopicIndex {
    /// 功能名：按题名和标签索引话题。适用条件：已有按对象和版本限定的视图。
    /// 子功能：沿显式关系进入允许的事项，最多两跳并保留依据。不适用条件：不能借助正文扩大授权。
    pub fn build(
        v: &View,
        event: &str,
        related: &[String],
        lex: &Lexicon,
        within: Option<&Keys>,
        filings: Option<&V>,
    ) -> Result<Self> {
        let mut result = Self::default();
        let mut queue = VecDeque::from([(event.to_owned(), Vec::<String>::new())]);
        let mut allowed = related.iter().cloned().collect::<Keys>();
        let mut steps = 0;
        let mut count = 0;
        while let Some((here, via)) = queue.pop_front() {
            steps += 1;
            if steps > 16 {
                result.truncated = true;
                return Ok(result);
            }
            let mut ids = v.event_ids(&here);
            if let Some(set) = within {
                ids.retain(|id| set.contains(id))
            }
            for id in &ids {
                let r = v.row(id)?;
                if !lead(r) {
                    continue;
                }
                let mut labels = Keys::new();
                let f = filings.map(|map| &map[id]).unwrap_or(&V::Null);
                let extra = std::iter::once(&f["function_name"]).chain(
                    ["purposes", "aliases"]
                        .into_iter()
                        .flat_map(|k| f[k].as_array().into_iter().flatten()),
                );
                for name in std::iter::once(&r.note["title"])
                    .chain(array(&r.note["tags"])?)
                    .chain(extra)
                    .filter_map(V::as_str)
                {
                    let label = lex.fold(name);
                    if label.chars().nth(1).is_none() || !labels.insert(label.clone()) {
                        continue;
                    }
                    count += 1;
                    if count > 16384 {
                        result.truncated = true;
                        return Ok(result);
                    }
                    result
                        .buckets
                        .entry(first(&label, 2).into())
                        .or_default()
                        .push(Entry {
                            label,
                            id: id.clone(),
                            via: via.clone(),
                            name: name.into(),
                        })
                }
            }
            if !allowed.is_empty() {
                for (next, bridge) in inquiry::links(v, &allowed, &ids)? {
                    if via.len() >= 2 {
                        result.truncated = true;
                        return Ok(result);
                    }
                    allowed.remove(&next);
                    let mut path = via.clone();
                    path.push(bridge);
                    queue.push_back((next, path))
                }
            }
        }
        Ok(result)
    }

    pub fn choose(
        &self,
        lex: &Lexicon,
        signals: &Signals,
        mut limit: usize,
        condition: impl Fn(&str) -> bool,
    ) -> Candidate {
        if self.truncated {
            return ("limit".into(), None);
        }
        let phrases = lex.phrases(signals);
        let mut seen = HashSet::new();
        let mut hit: Option<&Entry> = None;
        for p in &phrases {
            for (i, _) in p.char_indices().take(p.chars().count().saturating_sub(1)) {
                let head = first(&p[i..], 2);
                if !seen.insert(head) {
                    continue;
                }
                for entry in self.buckets.get(head).into_iter().flatten() {
                    if limit == 0 {
                        return ("limit".into(), None);
                    }
                    limit -= 1;
                    if !phrases.iter().any(|p| matches(&entry.label, p)) || !condition(&entry.id) {
                        continue;
                    }
                    if hit.is_some_and(|x| x.id != entry.id) {
                        return ("ambiguous".into(), None);
                    }
                    hit = Some(entry)
                }
            }
        }
        match hit {
            Some(entry) => (
                entry.id.clone(),
                Some(json!({"topic":entry.name,"via":entry.via,"lead_only":true})),
            ),
            None => ("no_match".into(), None),
        }
    }
}

pub(super) fn explicit(v: &View, p: &Policy, topic: &str) -> Result<Candidate> {
    let folded = p.lex.fold(topic);
    let mut terms = p
        .topics
        .iter()
        .filter(|t| p.lex.fold(t) == folded)
        .collect::<Vec<_>>();
    terms.sort();
    let conditions = terms
        .into_iter()
        .map(|t| json!({"term":t}))
        .collect::<Vec<_>>();
    let trail = inquiry::trace(
        v,
        &json!({"event":p.event,"conditions":conditions,"related":p.related,"max_depth":2,"max_steps":16,"max_hits":8.min(p.max_candidates)}),
        true,
    )?;
    if trail["truncated"] == true {
        return Ok(("limit".into(), None));
    }
    let mut found = HashMap::new();
    let mut any = false;
    for search in array(&trail["searches"])? {
        for k in array(&search["leads"])?.iter().map(val) {
            any = true;
            if lead(v.row(k)?) {
                found.entry(k).or_insert(search);
            }
        }
    }
    if found.len() > 1 {
        return Ok(("ambiguous".into(), None));
    }
    if let Some((id, s)) = found.into_iter().next() {
        Ok((
            id.to_owned(),
            Some(json!({"topic":s["condition"]["term"],"via":s["via"],"lead_only":true})),
        ))
    } else {
        Ok((if any { "blocked" } else { "no_match" }.into(), None))
    }
}
