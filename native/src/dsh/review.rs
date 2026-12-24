//! 事项复核。话题、明确关系、已提供的原轮和完整的原件证明分别验证。
use super::*;
use crate::{
    chat::{Conversation, Mode, Request, Turn},
    knowledge,
    network::Network,
    network_paths,
    recall::CueQuery,
    search::clean,
    signals::{self, DEFAULT, Signals},
    turns::index::TopicIndex,
};

fn relations(
    v: &View,
    matter: &str,
    allowed: &Keys,
    denied: &Keys,
    signals: &Signals,
) -> Result<Vec<String>> {
    let net = Network::filtered(v, |e| {
        e.row.live()
            && e.history.iter().all(|k| !denied.contains(k))
            && (e.row.note["kind"] == "person"
                || e.row.note["kind"] == "relation"
                    && e.data["matter"] == matter
                    && e.data["evidence"]
                        .as_array()
                        .is_some_and(|a| a.iter().all(|k| allowed.contains(val(k)))))
    })?;
    let mut names = Vec::<(String, Keys)>::new();
    let mut indices = HashMap::new();
    for id in &net.order {
        let person = &net.people[id];
        for name in std::iter::once(&person["name"]).chain(array(&person["aliases"])?) {
            let s = string(name)?;
            if s.chars().nth(1).is_none() {
                continue;
            }
            let label = clean(s);
            let i = *indices.entry(label.clone()).or_insert_with(|| {
                names.push((label, Keys::new()));
                names.len() - 1
            });
            names[i].1.insert(id.clone());
        }
    }
    let mut persons = vec![];
    for (name, ids) in names {
        if signals
            .phrases
            .iter()
            .any(|p| p.contains(&name) && signals::matches(&name, p))
        {
            check(ids.len() == 1, "ambiguous")?;
            crate::network::unique(&mut persons, ids.first().unwrap());
        }
    }
    check(persons.len() <= 2, "ambiguous")?;
    if persons.is_empty() {
        return Ok(vec![]);
    }
    let edges = if persons.len() == 2 {
        let graph = network_paths::walk(
            &net,
            &json!({"matter":matter,"start":persons[0],"target":persons[1],"max_depth":2}),
        )?;
        check(graph["truncated"] != true, "limit")?;
        let edges = array(&graph["edges"])?;
        let topics = ["关系", "关联", "认识", "联系"]
            .into_iter()
            .chain(edges.iter().map(|e| val(&e["label"])));
        if DEFAULT.explicit(topics, signals).is_empty() {
            return Ok(vec![]);
        }
        edges.clone()
    } else {
        let one = net
            .adjacent
            .get(&persons[0], matter)
            .iter()
            .filter(|edge| !DEFAULT.explicit([val(&edge["label"])], signals).is_empty())
            .cloned()
            .collect::<Vec<_>>();
        check(one.len() <= 1, "ambiguous")?;
        one
    };
    Ok(edges
        .iter()
        .flat_map(|e| e["evidence"].as_array().into_iter().flatten())
        .map(|id| val(id).into())
        .collect())
}

fn dialog(
    v: &View,
    ids: &[String],
    recent: usize,
    query: &str,
    lookup: bool,
    condition: Option<&dyn Fn(&str) -> bool>,
) -> Result<Vec<String>> {
    let mut window = Conversation::new(&v.head)?;
    let rows = ids
        .iter()
        .enumerate()
        .map(|(i, id)| {
            let note = &v.row(id)?.note;
            Ok(Turn {
                turn: (i + 1) as u64,
                time: string(&note["occurred"])?.to_owned(),
                user: string(&note["body"])?.to_owned(),
                assistant: String::new(),
            })
        })
        .collect::<Result<Vec<_>>>()?;
    let cut = rows.len() - recent;
    window
        .extend(&v.head, &rows[..cut], None)
        .map_err(|_| "invalid_history")?;
    let only = condition.map(|matches| {
        ids.iter()
            .enumerate()
            .filter_map(|(i, k)| matches(k).then_some((i + 1) as u64))
            .collect()
    });
    let result = window
        .read(
            &v.head,
            Request {
                question: query,
                now: v.at,
                max_chars: 3200,
                recent: &rows[cut..],
                mode: if lookup {
                    Mode::Lookup(only.as_ref())
                } else {
                    Mode::Review
                },
            },
            None,
        )
        .map_err(|_| "invalid_history")?;
    check(result.disputed_turns.is_empty(), "conflict")?;
    check(
        !matches!(result.status, "budget" | "stale" | "incomplete")
            && result.omitted_due.is_empty()
            && result.omitted_recent.is_empty(),
        "incomplete",
    )?;
    let selected = if lookup {
        result.used_turns
    } else {
        result
            .associations
            .iter()
            .map(|a| a.turn)
            .chain(result.reminders.iter().map(|r| r.turn))
            .collect()
    };
    Ok(selected
        .into_iter()
        .filter(|n| *n <= cut as u64)
        .map(|n| ids[n as usize - 1].clone())
        .collect())
}

fn remember(via: &mut Vec<(String, Keys)>, id: &str, label: &str) {
    if let Some((_, labels)) = via.iter_mut().find(|(k, _)| k == id) {
        labels.insert(label.into());
    } else {
        via.push((id.into(), Keys::from([label.into()])));
    }
}
pub(crate) struct Context<'a> {
    pub scope: &'a str,
    pub namespace: &'a str,
    pub account: &'a str,
    pub stamp: &'a str,
    pub denied: &'a Keys,
}
impl Context<'_> {
    pub fn run(&self, v: &View, args: &V) -> Result<V> {
        check(
            fields(args, &["matter", "query", "originals", "recent", "mode"]),
            "review",
        )?;
        let recent = args
            .get("recent")
            .map_or(Some(0), V::as_u64)
            .ok_or("review")? as usize;
        let mode = args.get("mode").map(val).unwrap_or("associate");
        let lookup = mode == "lookup";
        let refs = strings(args.get("originals").unwrap_or(&json!([])), 512, |x| {
            key(val(x))
        })
        .map_err(|_| "review")?;
        check(
            text(&args["matter"], 96)
                && text(&args["query"], 3200)
                && matches!(mode, "associate" | "lookup")
                && recent <= 8.min(refs.len())
                && (recent == 0 || !lookup),
            "review",
        )?;
        let matter = val(&args["matter"]);
        let query = val(&args["query"]);
        let label = read::label(self.scope);
        let mut pool = v.event_ids(matter);
        pool.retain(|k| {
            v.row(k)
                .is_ok_and(|r| read::eligible(&r.note, label, self.namespace))
        });
        let allowed = read::permitted(v, pool, self.denied)?;
        let payload = |k: &str| -> Result<V> {
            check(allowed.contains(k), "unavailable")?;
            Ok(read::payload(
                label,
                self.namespace,
                Some(self.account),
                v.row(k)?,
            ))
        };
        let mut originals = HashMap::new();
        if !refs.is_empty() {
            for k in &allowed {
                let r = v.row(k)?;
                let n = &r.note;
                if r.root()
                    && n["part"] == "diary"
                    && n["kind"] == "message"
                    && n["origin"] == "stated"
                    && n["role"] == "normal"
                {
                    originals.insert(string(&payload(k)?["id"])?.to_owned(), k.clone());
                }
            }
        }
        let ids = refs
            .iter()
            .map(|s| originals.get(s).cloned().ok_or("unavailable"))
            .collect::<Result<Vec<_>>>()?;
        let empty = |status: &str| {
            Ok(
                json!({"status":status,"hits":[],"checks":[],"use":"reference_only","access_stamp":self.stamp}),
            )
        };
        let files = read::filings_for(v, &allowed, None, self.denied)?;
        let signals = signals::interpret(query);
        if signals.quiet {
            return empty("quiet");
        }
        let links = match relations(v, matter, &allowed, self.denied, &signals) {
            Ok(x) => x,
            Err(s @ ("ambiguous" | "limit")) => return empty(s),
            Err(e) => return Err(e),
        };
        let cue = lookup.then(|| CueQuery::new(query));
        let matches = |k: &str| {
            let Some(q) = &cue else { return true };
            let Ok(row) = v.row(k) else { return false };
            let n = &row.note;
            let mut labels = vec![];
            if matches!(val(&n["part"]), "library" | "contacts") {
                labels.push(n["title"].clone());
                labels.extend(n["tags"].as_array().into_iter().flatten().cloned());
            }
            q.score(val(&n["body"]), &files[k], &labels) > 0
        };
        let condition: Option<&dyn Fn(&str) -> bool> =
            if cue.as_ref().is_some_and(|q| q.compound.is_some()) {
                Some(&matches)
            } else {
                None
            };
        let index = TopicIndex::build(v, matter, &[], &DEFAULT, Some(&allowed), Some(&files))?;
        let (topic, detail) =
            index.choose(&DEFAULT, &signals, 128, |s| condition.is_none_or(|f| f(s)));
        if detail.is_none() && topic != "no_match" {
            return empty(&topic);
        }
        let mut via = vec![];
        for k in links {
            remember(&mut via, &k, "relation")
        }
        if detail.is_some() {
            remember(&mut via, &topic, "topic")
        }
        if !ids.is_empty() {
            match dialog(v, &ids, recent, query, lookup, condition) {
                Ok(hits) => {
                    for k in hits {
                        remember(&mut via, &k, if lookup { "lookup" } else { "association" })
                    }
                }
                Err(e) => return empty(e),
            }
        }
        let mut checks = vec![];
        let matter_ids = v.event_ids(matter);
        for (id, _) in via.clone() {
            let r = v.row(&id)?;
            let paths = array(&r.note["paths"])?;
            if paths.is_empty() {
                continue;
            }
            let refs = ledger::references(&r.note).collect::<std::collections::BTreeSet<_>>();
            if !knowledge::entry(r)
                || knowledge::status(r, &matter_ids).0 != "grounded"
                || refs
                    .iter()
                    .any(|s| !allowed.contains(*s) || !v.row(s).is_ok_and(Row::root))
            {
                return empty("incomplete");
            }
            let mut routes = vec![];
            for path in paths {
                routes.push(
                    array(path)?
                        .iter()
                        .map(|s| Ok(payload(val(s))?["id"].take()))
                        .collect::<Result<Vec<_>>>()?,
                );
            }
            checks.push(json!({"claim":payload(&id)?["id"],"paths":routes}));
            for s in refs {
                remember(&mut via, s, "evidence")
            }
        }
        let mut hits = vec![];
        let mut size = 0;
        for (id, labels) in via {
            let mut item = payload(&id)?;
            size += string(&item["content"])?.chars().count();
            if size > 3200 {
                return empty("budget");
            }
            item["via"] = json!(labels);
            hits.push(item);
        }
        Ok(
            json!({"status":if !checks.is_empty(){"review"}else if !hits.is_empty(){"candidates"}else{"empty"},
            "hits":hits,"checks":checks,"use":"reference_only","access_stamp":self.stamp}),
        )
    }
}
