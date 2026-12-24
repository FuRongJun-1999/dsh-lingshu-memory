//! 受管导入先普查整个来源，未选中的记录同样参与身份冲突和依赖检查。
use super::*;
use crate::{
    access,
    managed::{ImportPlan, Records, batches::Source},
};
use authority::{OLD, identifier, sidecar};
use consent::{Consent, declared};

const LIMIT: usize = 4 * CHUNK;
fn hold(t: &Trace) -> bool {
    history::any(
        &t.flags,
        &[
            "withdrawal",
            "withdrawal_review",
            "restore_review",
            "sealed",
            "locked",
            "open_review",
            "unknown",
        ],
    )
}
#[derive(Default)]
struct Events {
    refs: BTreeMap<String, Vec<V>>,
    audit_only: BTreeMap<String, BTreeMap<String, String>>,
    conflicts: Keys,
    session_missing: Keys,
    incomplete: Keys,
    restricted: Keys,
    count: usize,
}
impl Events {
    fn attribution(&mut self, id: &str, row: &V, addition: bool, chosen: Option<&V>) {
        for &key in OLD.iter() {
            let value = &row[key];
            if value.is_null() {
                continue;
            }
            if addition && key == "session" && matches!(val(value), "unattributed" | "unassigned") {
                self.session_missing.insert(id.into());
                continue;
            }
            if let Some(item) = chosen {
                let old = &item["old"][key];
                if value == old {
                    continue;
                }
                if !old.is_null() || item.get("custody").is_none() {
                    self.conflicts.insert(id.into());
                    continue;
                }
            }
            if !declared(value) {
                self.conflicts.insert(id.into());
                continue;
            }
            let mark = digest(value);
            if *self
                .audit_only
                .entry(id.into())
                .or_default()
                .entry(key.into())
                .or_insert_with(|| mark.clone())
                != mark
            {
                self.conflicts.insert(id.into());
            }
        }
    }
    fn compare_unselected(&mut self, id: &str, fm: &V) {
        for (k, mark) in self.audit_only.remove(id).into_iter().flatten() {
            if declared(&fm[&k]) && digest(&fm[&k]) != mark {
                self.conflicts.insert(id.into());
            }
        }
    }
    fn record(
        &mut self,
        grant: &Consent,
        group: &str,
        row: &V,
        m: &Member,
        line: usize,
        mark: Option<String>,
    ) -> Result<()> {
        let keys = history::groups().find(|g| g.0 == group).ok_or("group")?.1;
        let id = &row[val(&keys[1])];
        let Some(mark) = mark else {
            if short(id, 256) {
                self.incomplete.insert(val(id).into());
            }
            return Ok(());
        };
        let action = if keys[0].is_null() {
            "deletion"
        } else {
            string(&row[val(&keys[0])])?
        };
        if keys[3][action] == "rotation" {
            return Ok(());
        }
        let id = string(id)?;
        if !consent::restriction(row, true).is_empty() {
            self.restricted.insert(id.into());
        }
        let chosen = grant.items.get(id);
        self.attribution(id, row, group == "audit" && action == "add", chosen);
        if chosen.is_none() {
            return Ok(());
        }
        self.count += 1;
        let refs = self.refs.entry(id.into()).or_default();
        check(self.count <= 500000 && refs.len() < 4096, "capacity")?;
        let image =
            (group == "preimage_log" && truth(&row["snapshot"])).then(|| digest(&row["snapshot"]));
        refs.push(json!({"file":m.sha256,"location":digest(&json!(m.name)),"line":line,"sha256":mark,"group":group,"action":action,"at":row[val(&keys[2])],"image":image}));
        Ok(())
    }
}
fn candidate(
    layer: &str,
    m: &Member,
    id: &str,
    fm: &V,
    raw: &[u8],
    graph: &mut Network,
) -> Result<&'static str> {
    let item = shape(layer, fm)?;
    if item.flags.contains("missing_id") {
        return Ok("unidentified");
    }
    graph.add(id, item)?;
    if m.size > LIMIT {
        return Ok("capacity");
    }
    Ok(consent::barrier(layer, fm, consent::content(raw)?))
}
struct Inspection<'a> {
    report: V,
    approved: BTreeMap<String, &'a Member>,
    events: Events,
    graph: Network,
    history: History,
}
fn examine<'a>(files: &'a [Member], grant: &Consent) -> Result<Inspection<'a>> {
    let selected = &grant.items;
    let mut events = Events::default();
    let (history, audit) = scan(
        files,
        &Keys::new(),
        Some(&mut |g, r, m, i, s| events.record(grant, g, r, m, i, s)),
    )?;
    let mut graph = Network::default();
    let mut blocked = history
        .nodes
        .iter()
        .filter(|(_, t)| hold(t))
        .map(|(k, _)| k.clone())
        .collect::<Keys>();
    let (mut retained, mut unknown, mut units) = (Keys::new(), 0u64, vec![]);
    let (mut statuses, mut layers) = (json!({}), json!({}));
    for m in files {
        let layer = category(&m.name);
        inc(&mut layers, layer);
        let relevant = active(layer) || identity(layer) || fields::retained(layer);
        let raw = m.checked(if relevant { LIMIT } else { CHUNK })?;
        if !relevant {
            let (id, ambiguous) = sidecar(&m.name, &raw);
            if let Some(id) = id {
                retained.insert(id);
            } else if ambiguous {
                unknown += 1
            }
            continue;
        }
        let header = parse_header(&raw).ok();
        let id = identifier(header.as_ref());
        if !active(layer) {
            if let Some(id) = id {
                retained.insert(id.into());
            } else {
                unknown += 1
            }
            continue;
        }
        let (Some(id), Some(fm)) = (id, header.as_ref()) else {
            inc(&mut statuses, "unidentified");
            continue;
        };
        let issue = match candidate(layer, m, id, fm, &raw, &mut graph) {
            Err("capacity") => return Err("capacity"),
            Err(_) => "unparsable",
            Ok(s) => s,
        };
        if !selected.contains_key(id) {
            events.compare_unselected(id, fm)
        }
        if !issue.is_empty() {
            blocked.insert(id.into());
        }
        let missing = OLD
            .iter()
            .copied()
            .filter(|k| !declared(&fm[k]))
            .collect::<Vec<_>>();
        units.push((
            id.to_owned(),
            m,
            issue,
            missing,
            protection(fm) == "undeclared",
        ));
    }
    events.audit_only.retain(|k, _| selected.contains_key(k));
    let awaiting = events
        .session_missing
        .iter()
        .filter(|id| selected.get(*id).is_none_or(|v| v.get("custody").is_none()))
        .cloned()
        .collect::<Keys>();
    for set in [
        &retained,
        &awaiting,
        &graph.duplicates,
        &events.conflicts,
        &events.incomplete,
        &events.restricted,
    ] {
        blocked.extend(set.iter().cloned())
    }
    let affected = graph.affected(&blocked);
    let unreadable = audit["gaps"]
        .as_object()
        .into_iter()
        .flatten()
        .any(|(k, _)| {
            ["_invalid_line", "_oversize_line", "_unrecognized"]
                .iter()
                .any(|s| k.ends_with(s))
        });
    let (mut approved, mut found) = (BTreeMap::new(), Keys::new());
    let (mut conditions, mut holds) = (json!({}), json!({}));
    if unknown > 0 {
        add(&mut conditions, "archive_key_unknown", unknown)
    }
    for (id, m, prior, missing, undeclared) in units {
        if events.session_missing.contains(&id) {
            inc(&mut conditions, "audit_session_missing")
        }
        let issue = if graph.duplicates.contains(&id) {
            "duplicate"
        } else if retained.contains(&id) {
            "retained"
        } else if events.restricted.contains(&id) {
            "audit_restriction"
        } else if events.conflicts.contains(&id) {
            "audit_identity"
        } else if events.incomplete.contains(&id) || history.nodes.get(&id).is_some_and(hold) {
            "history_hold"
        } else if awaiting.contains(&id) && prior.is_empty() {
            "audit_session_missing"
        } else if affected.contains(&id) && !blocked.contains(&id) {
            "dependent_hold"
        } else {
            prior
        };
        if issue.is_empty() && (unreadable || unknown > 0) {
            inc(&mut conditions, "current_eligibility_required")
        }
        inc(
            &mut statuses,
            if issue.is_empty() {
                "requires_consent"
            } else {
                issue
            },
        );
        if issue.is_empty() {
            inc(
                &mut conditions,
                if missing.is_empty() {
                    "declared_attribution"
                } else {
                    "missing_attribution"
                },
            );
            for k in missing {
                inc(&mut conditions, &format!("missing_{k}"))
            }
            if undeclared {
                inc(&mut conditions, "protection_policy_required")
            }
            if !history.nodes.contains_key(&id) {
                inc(&mut conditions, "no_event")
            }
            if !graph.issues(&id).is_empty() {
                inc(&mut conditions, "field_or_relation_review")
            }
        }
        let Some(choice) = selected.get(&id) else {
            continue;
        };
        if !found.insert(id.clone()) {
            continue;
        }
        if !issue.is_empty() {
            inc(&mut holds, issue)
        } else if unknown > 0 && choice.get("eligibility").is_none() {
            inc(&mut holds, "archive_key_unknown")
        } else if unreadable && choice.get("eligibility").is_none() {
            inc(&mut holds, "ambiguous_events")
        } else if choice["sha256"] != m.sha256 {
            inc(&mut holds, "different_file")
        } else {
            approved.insert(id, m);
        }
    }
    if found.len() < selected.len() {
        add(
            &mut holds,
            "not_current",
            (selected.len() - found.len()) as u64,
        )
    }
    check(
        total(&statuses) == files.iter().filter(|m| active(category(&m.name))).count() as u64
            && total(&holds) as usize + approved.len() == selected.len(),
        "balance",
    )?;
    let report = json!({"files":files.len(),"bytes":files.iter().map(|m|m.size).sum::<usize>(),"layers":layers,"candidates":statuses,"conditions":conditions,"selected":selected.len(),"holds":holds,"history_gaps":audit["gaps"],"history":audit["sha256"],"written":0,"activation":"BLOCK","status":"INSPECTED"});
    Ok(Inspection {
        report,
        approved,
        events,
        graph,
        history,
    })
}
pub fn inspect_managed(source: CopySpec<'_>) -> Result<V> {
    Ok(examine(&source.inventory()?, &Consent::default())?.report)
}
pub struct ManagedImport<'a> {
    pub source: CopySpec<'a>,
    pub account: &'a Records,
    pub approval: &'a Path,
    pub approval_digest: &'a str,
    pub batch_size: usize,
}
type Prepared<'a> = Result<(Option<ImportPlan<'a>>, V)>;
impl<'a> ManagedImport<'a> {
    pub fn prepare(&self) -> Prepared<'a> {
        self.prepare_at(&store::resolved(&self.account.home)?)
    }
    /// 功能名：准备受管导入。适用条件：独立副本和已获导入权的受管账户。
    /// 子功能：对照范围、已撤回编号和来源证据，按大小及条数分批。不适用条件：不改变原有归属。
    pub(crate) fn prepare_at(&self, binding_path: &str) -> Prepared<'a> {
        let home = &self.account.home;
        let actor = &self.account.actor;
        let root = self.source.root;
        frozen::local(home, true)?;
        frozen::local(root, true)?;
        frozen::apart(home, root)?;
        for path in [self.source.manifest, self.approval] {
            frozen::local(path, false)?;
            frozen::apart(path, root)?;
            frozen::apart(path, home)?;
        }
        let raw = store::bounded(self.approval, 64 * CHUNK, false)?;
        check(sha(&raw) == self.approval_digest, "approval")?;
        let policy = access::load_policy(home, true)?;
        let grant = Consent::read(&strict_json(&raw)?, self.source.digest, actor, &policy)?;
        let files = self.source.inventory()?;
        let Inspection {
            mut report,
            approved,
            mut events,
            graph,
            history,
        } = examine(&files, &grant)?;
        let mut choices = Vec::new();
        let scope = &grant.scope;
        for (old, m) in approved {
            let raw = m.checked(LIMIT)?;
            let fm = parse_header(&raw)?;
            check(fm["id"] == old, "header")?;
            let item = &grant.items[&old];
            let tenant = &item["old"]["tenant"];
            let rid = if tenant.is_null() {
                format!("u-{}", digest(&json!(["unknown-domain/1", old])))
            } else {
                record_id(val(tenant), &old)?
            };
            let denied = |set: &Keys| set.contains(&old) || set.contains(&rid);
            if policy.withdrawn.get(scope).is_some_and(denied)
                || item.get("custody").is_some() && policy.withdrawn.values().any(denied)
            {
                inc(&mut report["holds"], "withdrawn");
                continue;
            }
            let mut origin = match grant.origin(&fm) {
                Ok(o) => o,
                Err(e) => {
                    inc(&mut report["holds"], e);
                    continue;
                }
            };
            let layer = category(&m.name);
            let trace = history.nodes.get(&old);
            let mut flags = graph.issues(&old);
            let gaps = report["history_gaps"]
                .as_object()
                .ok_or("history")?
                .keys()
                .cloned()
                .collect::<Keys>();
            for (name, value) in [
                ("no_event", trace.is_none()),
                ("history_gaps", !gaps.is_empty()),
                (
                    "archive_key_unknown",
                    truth(&report["conditions"]["archive_key_unknown"]),
                ),
                (
                    "incoming_challenge",
                    graph
                        .incoming
                        .get(&old)
                        .into_iter()
                        .flatten()
                        .any(|(_, e)| e.challenge()),
                ),
                (
                    "audit_session_missing",
                    events.session_missing.contains(&old),
                ),
            ] {
                if value {
                    flags.insert(name.into());
                }
            }
            if let Some(audit) = events.audit_only.remove(&old).filter(|v| !v.is_empty()) {
                origin["audit_only"] = json!(audit.keys().collect::<Vec<_>>());
                flags.insert("history_attribution".into());
            }
            if truth(&origin["missing"]) {
                flags.insert(
                    if origin.get("custody").is_some() {
                        "attribution_unknown"
                    } else {
                        "attribution_attested"
                    }
                    .into(),
                );
            }
            let body = consent::content(&raw)?;
            let title = if grant.grouped {
                let (title, source) = consent::title(&fm, body);
                origin["title_source"] = source.into();
                title
            } else {
                let label = if truth(&fm["title"]) {
                    &fm["title"]
                } else {
                    &fm["function_name"]
                };
                if short(label, 96) {
                    val(label).into()
                } else {
                    "旧库记录".into()
                }
            };
            let evidence = json!({"title":title,"start":raw.len()-body.len(),"manifest":self.source.digest,"path":m.name,"bytes":m.size,"layer":layer,"origin":origin,"classification":fm["sensitivity"],"protection":protection(&fm),"events":events.refs.remove(&old).unwrap_or_default(),"history":trace.map_or("unknown",Trace::disposition),"history_gaps":gaps,"issues":flags});
            let identity = json!({"id":rid,"account":actor.account,"scope":scope,"part":if layer=="contextual"{"diary"}else{"library"},"origin":"legacy","old_id":old,"audience":actor.audience(&policy,scope)?,"source":m.sha256,"legacy":evidence});
            choices.push(Source {
                member: m.clone(),
                identity,
            });
        }
        check(
            choices.len() as u64 + total(&report["holds"]) == count(&report, "selected"),
            "balance",
        )?;
        actor.check(&access::load_policy(home, true)?)?;
        if truth(&report["holds"]) {
            report["status"] = "DEFER".into();
            return Ok((None, report));
        }
        choices.sort_by(|a, b| a.member.name.cmp(&b.member.name));
        let plan = ImportPlan::create(
            self.account,
            scope,
            self.source.digest,
            self.approval_digest,
            choices,
            self.batch_size,
            binding_path,
        )?;
        let report = merge(
            report,
            json!({"status":"PLANNED","ticket":plan.ticket(),"batches":plan.batch_count()}),
        );
        Ok((Some(plan), report))
    }
}
