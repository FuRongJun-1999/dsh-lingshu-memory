//! 在多个独立版本的读权交集上跨库检索。返回前再次从来源确认快照。
use super::*;
use crate::{recall::CueQuery, search::casefold, turns::Source as Engine};
pub(crate) struct Source<'a> {
    pub scope: String,
    pub namespace: String,
    pub engine: &'a dyn Engine,
    pub transfer_head: Option<String>,
    pub transfers: Keys,
    pub ticket: Option<String>,
}
impl<'a> Source<'a> {
    pub fn new(scope: &str, namespace: &str, engine: &'a dyn Engine) -> Self {
        Self {
            scope: scope.into(),
            namespace: namespace.into(),
            engine,
            transfer_head: None,
            transfers: Keys::new(),
            ticket: None,
        }
    }
    fn label(&self) -> &str {
        label(&self.scope)
    }
    fn consult(&self, v: &View) -> Result<Keys> {
        let mut ids = readable(v);
        if self.transfers.is_empty() {
            return Ok(ids);
        }
        check(
            self.transfer_head.as_deref() == Some(&v.head) && self.label() != "session",
            "stale_transfer",
        )?;
        for k in &self.transfers {
            if let Ok(r) = v.row(k)
                && r.active()
                && !v.disputes.contains_key(k)
                && r.card["revision"] == 1
                && r.note["origin"] == "retold"
                && r.card["archive_only"] == false
                && r.note["complete"] == false
                && r.note["role"] == "review"
            {
                ids.insert(k.clone());
            }
        }
        Ok(ids)
    }
}
pub(super) fn label(scope: &str) -> &str {
    scope.split(':').next().unwrap_or("")
}
pub(super) fn eligible(n: &V, label: &str, namespace: &str) -> bool {
    n["role"] != "control"
        && (label != "session"
            || n["source"] == namespace && n["part"] == "diary" && n["kind"] == "message")
}
fn readable(v: &View) -> Keys {
    v.rows
        .iter()
        .filter(|r| r.readable())
        .map(|r| r.id().to_owned())
        .collect()
}
pub(super) fn payload(label: &str, namespace: &str, account: Option<&str>, r: &Row) -> V {
    let id = r.id();
    let n = &r.note;
    let body = val(&n["body"]);
    let known = val(&r.learned);
    let (reference, source) = if label == "session" && account.is_none() {
        (id.to_owned(), namespace.to_owned())
    } else {
        let (prefix, binding) = if label == "session" {
            (
                "prv",
                format!("{}:{namespace}", account.unwrap_or_default()),
            )
        } else {
            ("pub", format!("{namespace}:{}", val(&n["source"])))
        };
        let source = format!("src-{}", sha_text(&binding));
        let reference = format!(
            "{prefix}-{}",
            sha_text(&format!("{source}:{id}:{known}:{body}"))
        );
        (reference, source)
    };
    json!({"id":reference,"content":body,"origin":n["origin"],"source":source,"scope":label,"part":n["part"],"kind":n["kind"]})
}
pub(super) fn filings_for(
    v: &View,
    allowed: &Keys,
    historical: Option<&View>,
    denied: &Keys,
) -> Result<V> {
    let files = catalog::Files::restricted(v, None, Some(allowed))?;
    let past = historical
        .map(|h| catalog::Files::restricted(h, None, Some(allowed)))
        .transpose()?;
    let mut result = json!({});
    for (id, info) in files.items {
        let previous = &files.previous[&id];
        if !denied.contains(val(previous))
            && past
                .as_ref()
                .is_none_or(|p| p.previous.get(&id) == Some(previous))
        {
            result[id] = info
        }
    }
    Ok(result)
}
pub(super) fn permitted(v: &View, mut allowed: Keys, denied: &Keys) -> Result<Keys> {
    if denied.is_empty() && allowed == readable(v) {
        return Ok(allowed);
    }
    allowed.retain(|id| !denied.contains(id));
    let mut reverse = HashMap::<String, Vec<String>>::new();
    let mut missing = vec![];
    for id in &allowed {
        for k in ledger::references(&v.row(id)?.note) {
            reverse.entry(k.into()).or_default().push(id.clone());
            if !allowed.contains(k) {
                missing.push(id.clone())
            }
        }
    }
    while let Some(key) = missing.pop() {
        if allowed.remove(&key)
            && let Some(users) = reverse.remove(&key)
        {
            missing.extend(users)
        }
    }
    Ok(allowed)
}
fn edition(r: &Row) -> V {
    json!({"note":r.note,"known":r.learned,"revision":r.card["revision"],"predecessor":r.card["prior"],"state":r.card["state"],"archived":r.card["archived"],"utterance":r.utterance,"override_of":r.card["override_of"],"subject":r.card["subject"]})
}
pub(crate) struct Limits<'a> {
    pub account: &'a str,
    pub withdrawn: &'a Selection,
    pub selection: Option<&'a Selection>,
}
#[derive(Default)]
pub(crate) struct Page<'a> {
    pub limits: Option<Limits<'a>>,
    pub horizon: Option<(Time, Time)>,
    pub offset: usize,
    pub previous: Option<&'a str>,
    pub inventory: bool,
    pub translated: bool,
}
type Hit = (usize, V);
fn interleave(streams: Vec<Vec<Hit>>) -> Vec<Hit> {
    let mut active = streams
        .into_iter()
        .map(|s| s.into_iter())
        .collect::<Vec<_>>();
    let mut out = vec![];
    while !active.is_empty() {
        active.retain_mut(|it| {
            if let Some(x) = it.next() {
                out.push(x);
                true
            } else {
                false
            }
        });
    }
    out
}
pub(crate) struct Reader {
    pub indexed: bool,
    indexes: HashMap<(String, String), (String, cues::Index)>,
}
impl Reader {
    pub fn new(indexed: bool) -> Self {
        Self {
            indexed,
            indexes: HashMap::new(),
        }
    }
    pub fn clear(&mut self) {
        self.indexes.clear()
    }
    fn candidates(
        &mut self,
        v: &View,
        s: &Source,
        allowed: &Keys,
        files: &V,
        q: &CueQuery,
    ) -> Vec<String> {
        let slot = (s.label().into(), s.namespace.clone());
        let state = digest(&json!([v.head, allowed, files]));
        if let Some((stamp, index)) = self.indexes.get(&slot)
            && stamp == &state
        {
            return index.candidates(q);
        }
        let records = v
            .rows
            .iter()
            .rev()
            .filter(|r| allowed.contains(r.id()) && eligible(&r.note, s.label(), &s.namespace))
            .map(|r| (r.id(), val(&r.note["body"]), &files[r.id()]));
        let index = cues::Index::build(records);
        let result = index.candidates(q);
        self.indexes.insert(slot, (state, index));
        result
    }
    /// 功能名：跨会话、共享、项目、公共与本人范围检索。适用条件：固定的本机来源和审阅限制。
    /// 子功能：交叉核对现时与历史许可、撤回依赖闭包、编目版本和游标。不适用条件：不以检索线索替代原件或扩大读取资格。
    pub fn page(
        &mut self,
        sources: &[Source],
        now: Time,
        exact_id: bool,
        args: &V,
        p: Page,
    ) -> Result<(V, Option<String>)> {
        check(
            sources
                .first()
                .is_some_and(|s| s.scope.starts_with("session:")),
            "binding",
        )?;
        let restricted = p.limits.as_ref().is_some_and(|l| l.selection.is_some());
        check(!p.translated || exact_id && restricted, "binding")?;
        check(
            !p.inventory || restricted && !exact_id && p.horizon.is_none() && p.offset == 0,
            "binding",
        )?;
        check(
            p.horizon.is_none() && p.offset == 0 && p.previous.is_none()
                || p.limits.is_some() && !exact_id,
            "binding",
        )?;
        let key_name = if exact_id { "id" } else { "query" };
        check(exact(args, &[key_name]), "arguments")?;
        let term = val(&args[key_name]);
        check(
            if exact_id {
                key(term)
            } else {
                !term.trim().is_empty() && term.chars().count() <= 128
            },
            "term",
        )?;
        let query = (self.indexed && !exact_id).then(|| CueQuery::new(term));
        let needle = casefold(term);
        let mut groups = BTreeMap::<String, Vec<Vec<Hit>>>::new();
        let mut inventory = BTreeMap::<(String, String), V>::new();
        let mut snapshots = vec![];
        let mut heads = vec![];
        let none = Keys::new();
        for s in sources {
            let log = s.engine.full()?;
            let v = view(&log, now, now)?;
            snapshots.push(v.head.clone());
            let label = s.label();
            let mut past = None;
            let mut denied = &none;
            let mut allowed = if let Some(l) = &p.limits {
                let mut ids = s.consult(&v)?;
                denied = l.withdrawn.get(&s.scope).unwrap_or(&none);
                if let Some(only) = l.selection {
                    ids.retain(|id| only.get(&s.scope).is_some_and(|pool| pool.contains(id)))
                }
                if let Some((valid, known)) = p.horizon {
                    let hist = view(&log, valid, known)?;
                    check(hist.head == v.head, "stale_snapshot")?;
                    let old = s.consult(&hist)?;
                    ids.retain(|k| old.contains(k));
                    past = Some(hist)
                }
                permitted(&v, ids, denied)?
            } else {
                readable(&v)
            };
            if p.translated {
                allowed.retain(|k| s.transfers.contains(k))
            }
            let account = p.limits.as_ref().map(|l| l.account);
            if p.inventory {
                for id in &allowed {
                    let r = v.row(id)?;
                    if eligible(&r.note, label, &s.namespace) {
                        let item = payload(label, &s.namespace, account, r);
                        inventory.insert(
                            (s.scope.clone(), id.clone()),
                            json!([
                                item["id"],
                                sha_text(val(&item["content"])),
                                digest(&edition(r))
                            ]),
                        );
                    }
                }
            }
            let files = if query.is_some() {
                filings_for(&v, &allowed, past.as_ref(), denied)?
            } else {
                json!({})
            };
            if p.limits.is_some() {
                heads.push(json!([
                    v.head,
                    allowed,
                    files.as_object().unwrap().keys().collect::<Vec<_>>()
                ]))
            }
            let candidates = if let Some(q) = &query {
                self.candidates(&v, s, &allowed, &files, q)
            } else {
                v.rows
                    .iter()
                    .rev()
                    .filter(|r| allowed.contains(r.id()))
                    .map(|r| r.id().to_string())
                    .collect()
            };
            let mut hits = vec![];
            for id in candidates {
                if !allowed.contains(&id) {
                    continue;
                }
                let row = v.row(&id)?;
                if !eligible(&row.note, label, &s.namespace) {
                    continue;
                }
                let body = val(&row.note["body"]);
                let score = query
                    .as_ref()
                    .map_or(0, |q| q.score(body, &files[&id], &[]));
                if !exact_id
                    && (if query.is_some() {
                        score == 0
                    } else {
                        !casefold(body).contains(&needle)
                    })
                {
                    continue;
                }
                let data = payload(label, &s.namespace, account, row);
                if !exact_id
                    || if p.translated {
                        id == term
                    } else {
                        data["id"] == term
                    }
                {
                    hits.push((score, data));
                }
                if query.is_none() && hits.len() >= p.offset + 6 {
                    break;
                }
            }
            groups.entry(label.into()).or_default().push(hits);
        }
        let streams = ["session", "shared", "project", "public", "self"]
            .into_iter()
            .filter_map(|k| groups.remove(k).map(interleave))
            .collect();
        let mut ordered = interleave(streams);
        if query.is_some() {
            ordered.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
        }
        let mut hits = ordered
            .into_iter()
            .skip(p.offset)
            .take(6)
            .map(|(_, x)| x)
            .collect::<Vec<_>>();
        let truncated = hits.len() > 5;
        hits.truncate(5);
        for (source, snapshot) in sources.iter().zip(snapshots) {
            check(source.engine.full()?.head == snapshot, "stale_snapshot")?
        }
        let mut data = json!({"hits":hits,"truncated":truncated});
        if p.inventory {
            data["inventory"] = json!(inventory.into_iter().collect::<Vec<_>>());
        }
        // 旧游标按含空格的 JSON 数组摘要绑定。所有编号和摘要均由 ASCII 标识组成。
        let state = p
            .limits
            .as_ref()
            .map(|_| sha_text(&canonical(&V::Array(heads)).replace(',', ", ")));
        check(
            p.previous.is_none() || p.previous == state.as_deref(),
            "stale_cursor",
        )?;
        Ok((data, state))
    }
}
