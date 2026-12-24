//! 旧图只进入独立试迁仓。按范围建隔离账本，用内容摘要固定原件、旧版本、关联边和撤回。
use super::*;
use crate::{Ledger, access};
use graph::Rows;
const LIMIT: usize = 32 * CHUNK;
fn reference(domain: &str, id: &str) -> String {
    format!("cg-{}", digest(&json!([domain, id])))
}
fn member(root: &Path, name: &str) -> Result<PathBuf> {
    check(
        !name.contains(['\\', ':'])
            && name
                .split('/')
                .all(|p| !p.is_empty() && !p.ends_with([' ', '.'])),
        "path",
    )?;
    let path = root.join(name);
    frozen::local(&path, false)?;
    Ok(path)
}
struct Input<'a> {
    root: &'a Path,
    used: usize,
}
impl Input<'_> {
    fn read(&mut self, r: &V) -> Result<Vec<u8>> {
        check(exact(r, &["file", "sha256"]), "file")?;
        let bytes = graph::read(&member(self.root, string(&r["file"])?)?, true)?;
        self.used += bytes.len();
        check(self.used <= LIMIT && r["sha256"] == sha(&bytes), "snapshot")?;
        Ok(bytes)
    }
    fn node(&mut self, r: &V, id: &str) -> Result<(V, String)> {
        let raw = self.read(r)?;
        let header = parse_header(&raw)?;
        check(
            header["id"] == id && header.as_object().unwrap().keys().all(|s| key(s)),
            "node",
        )?;
        Ok((header, body_text(&raw)?))
    }
}
struct Event {
    group: &'static str,
    op: String,
    details: V,
}
impl Event {
    fn withdrawal(&self) -> bool {
        matches!(
            self.op.as_str(),
            "forget" | "withdraw" | "delete" | "revoke" | "restore"
        )
    }
    fn add(&self) -> bool {
        self.group == "audits" && self.op == "add"
    }
}
type Events = BTreeMap<String, Vec<Event>>;
fn events(plan: &V, input: &mut Input) -> Result<Events> {
    let mut out = Events::new();
    for group in ["audits", "deletions", "snapshots"] {
        for r in array(&plan[group])? {
            for (i, s) in utf8_sig(&input.read(r)?)?.split('\n').enumerate() {
                if s.trim().is_empty() {
                    continue;
                }
                let mut e = strict_json(s.as_bytes())?;
                check(e.is_object() && e["t"].is_number(), "time")?;
                let id = string(
                    &e[if group == "snapshots" {
                        "node_id"
                    } else {
                        "id"
                    }],
                )?
                .to_owned();
                let op = match group {
                    "deletions" => "forget",
                    "snapshots" => string(&e["action"])?,
                    _ => string(&e["op"])?,
                }
                .to_owned();
                check(!id.trim().is_empty() && !op.trim().is_empty(), "event")?;
                if group == "snapshots" {
                    let path = &e["snapshot"];
                    check(
                        !truth(path) || val(path).starts_with(&format!("_protected_history/{id}/")),
                        "snapshot",
                    )?;
                    e = json!({"t":e["t"],"snapshot":path,"event_sha256":digest(&e),"source":merge(r.clone(),json!({"line":i+1}))});
                }
                out.entry(id).or_default().push(Event {
                    group,
                    op,
                    details: e,
                });
            }
        }
    }
    for items in out.values_mut() {
        items.sort_by(|a, b| {
            a.details["t"]
                .as_f64()
                .partial_cmp(&b.details["t"].as_f64())
                .unwrap()
        });
    }
    Ok(out)
}
fn eligible(row: &V, history: &[Event]) -> Option<&'static str> {
    if history.iter().any(Event::withdrawal) {
        Some("withdrawal")
    } else if !active(val(&row["layer"])) {
        Some("reserved_layer")
    } else if row["protected"] != false
        || !matches!(val(&row["sensitivity"]), "public" | "internal")
    {
        Some("restricted")
    } else if !text(&row["content"], 16_000) {
        Some("body")
    } else if !history.iter().any(Event::add) {
        Some("no_add")
    } else {
        None
    }
}
fn versions(id: &str, refs: &V, history: &[Event], input: &mut Input) -> Result<(Vec<V>, usize)> {
    let mut paths = BTreeMap::<&str, Vec<V>>::new();
    let mut claims = BTreeMap::new();
    for e in history {
        let v = &e.details;
        if e.group != "snapshots" || !truth(&v["snapshot"]) {
            continue;
        }
        let path = val(&v["snapshot"]);
        let mark = &v["event_sha256"];
        let found = paths.entry(path).or_default();
        let i = *claims.entry((path, val(mark))).or_insert_with(|| {
            let i = found.len();
            found.push(json!({"event_sha256":mark,"action":e.op,"at":v["t"],"sources":[]}));
            i
        });
        found[i]["sources"]
            .as_array_mut()
            .unwrap()
            .push(v["source"].clone());
    }
    let mut versions = vec![];
    let mut seen = Keys::new();
    let mut pending = paths.len();
    for r in array(refs)? {
        let (fm, old) = input.node(r, id)?;
        let parts = val(&r["file"]).split('/').collect::<Vec<_>>();
        let name = parts[parts.len().saturating_sub(3)..].join("/");
        let events = paths.get(name.as_str()).ok_or("snapshot")?;
        check(seen.insert(name.clone()), "duplicate_version")?;
        let status = if events.len() > 1 {
            "conflict"
        } else if events[0]["action"] == "preimage" {
            pending -= 1;
            "preimage"
        } else {
            "ineligible"
        };
        versions.push(json!({"path":name,"events":events,"status":status,"at":if status=="preimage"{&events[0]["at"]}else{&V::Null},
            "file_sha256":r["sha256"],"body_sha256":sha(old.as_bytes()),"sensitivity":fm["sensitivity"]}));
    }
    Ok((versions, pending))
}
fn evidence(row: &V, s: &V, history: &[Event], input: &mut Input) -> Result<V> {
    let id = val(&row["id"]);
    let (fm, body) = input.node(&s["node"], id)?;
    check(row["content"] == body, "content")?;
    for k in [
        "layer",
        "sensitivity",
        "condition_space",
        "created_at",
        "verification_basis",
        "importance",
        "confidence",
    ] {
        check(canonical(&fm[k]) == canonical(&row[k]), "metadata")?;
    }
    for k in ["edges", "tags", "non_applicable_conditions"] {
        check(
            fm.get(k).map(canonical).unwrap_or_else(|| "[]".into()) == canonical(&row[k]),
            "metadata",
        )?;
    }
    check(
        fm["lifecycle_state"] == "active" && !truth(&fm["protected"]),
        "inactive",
    )?;
    let adds=history.iter().filter(|e|e.add()).map(|e|{
        let v=&e.details;
        json!({"at":v["t"],"actor":v["actor"],"session":v["session"],"payload_hash":v["payload_hash"]})
    }).collect::<Vec<_>>();
    check(
        adds.last().ok_or("audit_body")?["payload_hash"] == old_mark(&body)?,
        "audit_body",
    )?;
    let (snapshots, pending) = versions(id, &s["versions"], history, input)?;
    let names = [
        "source",
        "source_id",
        "verification_state",
        "evidence_count",
        "positive_evidence",
        "negative_evidence",
    ];
    let old = pick(
        &fm,
        &names
            .into_iter()
            .filter(|k| fm.get(k).is_some())
            .collect::<Vec<_>>(),
    );
    Ok(
        json!({"original_sha256":s["node"]["sha256"],"legacy_evidence":old,"adds":adds,"snapshots":snapshots,"unexamined_snapshots":pending}),
    )
}

pub(super) struct Prepared {
    pub batch: String,
    pub files: Vec<(String, String)>,
    pub summary: V,
}
impl Prepared {
    pub fn content(&self, name: &str) -> Result<&str> {
        self.files
            .iter()
            .find(|(k, _)| k == name)
            .map(|(_, s)| s.as_str())
            .ok_or("file")
    }
}
fn build(plan: &V, rows: &Rows, events: &Events, input: &mut Input) -> Result<Prepared> {
    let approved = plan["approved"].as_object().ok_or("selection")?;
    check(
        approved.keys().all(|id| rows.positions.contains_key(id)),
        "selection",
    )?;
    let now = normalized(string(&plan["captured"])?)?;
    let domain = val(&plan["domain"]);
    let mut entries = json!({});
    let mut ordered = vec![];
    let mut groups = BTreeMap::<String, Vec<V>>::new();
    let (mut held, mut skipped) = (json!({}), json!({}));
    let mut pending = 0;
    for (line, row) in &rows.rows {
        let id = val(&row["id"]);
        let Some(s) = approved.get(id) else {
            inc(&mut held, "unapproved");
            skipped[line.to_string()] = "unapproved".into();
            continue;
        };
        check(
            exact(s, &["scope", "node", "versions"]) && s["versions"].is_array(),
            "approval",
        )?;
        let scope = string(&s["scope"])?;
        check(
            scope == "public" || access::named(scope, &["shared", "session", "project", "self"]),
            "scope",
        )?;
        let h = events.get(id).map_or(&[][..], Vec::as_slice);
        if let Some(reason) = eligible(row, h).or_else(|| {
            (scope.starts_with("self:") || scope == "public" && row["sensitivity"] != "public")
                .then_some("scope")
        }) {
            inc(&mut held, reason);
            skipped[line.to_string()] = reason.into();
            continue;
        }
        let evidence = evidence(row, s, h, input)?;
        let (mut flags, _) = rows.structure(row, &Rows::default())?;
        let unexamined = count(&evidence, "unexamined_snapshots");
        if unexamined > 0 {
            pending += unexamined;
            flags.push("snapshot_review".into());
        }
        let rid = reference(domain, id);
        let body = val(&row["content"]);
        let note = json!({"id":rid,"part":"library","kind":"claim","title":format!("旧图档案 · 第 {line} 行"),"body":body,"event":"旧图试迁",
            "occurred":now,"source":format!("legacy-{}",sha(body.as_bytes())),"origin":"retold","complete":false});
        groups
            .entry(scope.into())
            .or_default()
            .push(json!({"op":"add","note":note}));
        let mut metadata = row.clone();
        metadata
            .as_object_mut()
            .unwrap()
            .retain(|k, _| !matches!(k.as_str(), "content" | "edges" | "path"));
        entries[&rid] = json!({"scope":scope,"line":line,"metadata":metadata,"evidence":evidence,"review":flags});
        ordered.push((rid, row));
    }
    let (mut edges, mut incoming, mut kinds) = (vec![], json!({}), json!({}));
    for (rid, row) in &ordered {
        for edge in array(&row["edges"])? {
            let target = reference(domain, string(&edge["target"])?);
            let state = if entries.get(&target).is_none() {
                "unresolved"
            } else if entries[rid]["scope"] == entries[&target]["scope"] {
                "local"
            } else {
                "external"
            };
            inc(&mut kinds, state);
            if incoming.get(&target).is_none() {
                incoming[&target] = json!([]);
            }
            incoming[&target]
                .as_array_mut()
                .unwrap()
                .push(edges.len().into());
            let mut attrs = edge.clone();
            attrs.as_object_mut().ok_or("edge")?.remove("target");
            edges.push(json!({"from":rid,"to":target,"state":state,"attributes":attrs}));
        }
    }
    let mut files = vec![];
    let scopes = groups.len();
    for (scope, changes) in groups {
        let folder = format!("s-{}", sha(scope.as_bytes()));
        for c in &changes {
            entries[val(&c["note"]["id"])]["folder"] = folder.clone().into();
        }
        let mut log = Ledger::local();
        log.append(changes, &log.head.clone(), val(&plan["batch"]), &now)?;
        let blob = log.dump();
        let mut copy = Ledger::local();
        store::replay_inline(&strict_json(blob.as_bytes())?, &mut copy, |_| Ok(()))?;
        check(copy.head == log.head && copy.dump() == blob, "journal")?;
        files.push((format!("{folder}/journal.json"), blob));
    }
    files.push((
        "index.json".into(),
        canonical(&json!({"entries":entries,"edges":edges,"incoming":incoming,"skipped":skipped})),
    ));
    let mut summary = json!({"archived":ordered.len(),"held":held,"scopes":scopes,"edges":kinds});
    if pending > 0 {
        summary["snapshot_review"] = pending.into();
    }
    let batch = digest(&json!([domain, plan["batch"]]));
    Ok(Prepared {
        files,
        batch,
        summary,
    })
}
fn prepare(path: &Path) -> Result<Prepared> {
    let manifest = std::path::absolute(path).map_err(|_| "path")?;
    let data = graph::read(&manifest, true)?;
    let plan = strict_json(utf8_sig(&data)?.as_bytes())?;
    check(
        exact(
            &plan,
            &[
                "format",
                "batch",
                "domain",
                "captured",
                "reviewed",
                "catalog",
                "audits",
                "deletions",
                "snapshots",
                "approved",
            ],
        ),
        "manifest",
    )?;
    check(
        plan["format"] == "graph-trial/1"
            && plan["reviewed"] == true
            && key(val(&plan["batch"]))
            && key(val(&plan["domain"])),
        "approval",
    )?;
    let mut input = Input {
        root: manifest.parent().ok_or("path")?,
        used: data.len(),
    };
    let rows = if plan["catalog"].is_null() {
        Rows::default()
    } else {
        Rows::parse(&input.read(&plan["catalog"])?, false)?
    };
    check(rows.rows.len() <= 4096, "count")?;
    let events = events(&plan, &mut input)?;
    let mut result = build(&plan, &rows, &events, &mut input)?;
    let withdrawn = events
        .iter()
        .filter(|(_, h)| h.iter().any(Event::withdrawal))
        .map(|(k, _)| reference(val(&plan["domain"]), k))
        .collect::<Keys>();
    check(!rows.rows.is_empty() || !withdrawn.is_empty(), "empty")?;
    result.summary["withdrawal_ids"] = withdrawn.len().into();
    if !withdrawn.is_empty() {
        result
            .files
            .push(("withdrawals.json".into(), canonical(&json!(withdrawn))));
    }
    let mark = sha(&data);
    let files = result
        .files
        .iter()
        .map(|(k, v)| (k, sha(v.as_bytes())))
        .collect::<BTreeMap<_, _>>();
    let receipt = canonical(
        &json!({"batch":result.batch,"manifest_sha256":mark,"summary":result.summary,"files":files}),
    );
    result.files.insert(
        0,
        (
            "intent.json".into(),
            canonical(&json!({"manifest_sha256":mark})),
        ),
    );
    result.files.push(("receipt.json".into(), receipt));
    check(result.files.iter().all(|(_, v)| v.len() <= LIMIT), "size")?;
    Ok(result)
}
pub fn run(manifest: &Path, action: &str, vault: Option<&Path>, join: &[PathBuf]) -> Result<V> {
    run_with(manifest, action, vault, join, |_| Ok(()))
}
pub(crate) fn run_with(
    manifest: &Path,
    action: &str,
    vault: Option<&Path>,
    join: &[PathBuf],
    after_write: impl Fn(&str) -> Result<()>,
) -> Result<V> {
    check(
        join.is_empty() || action == "verify" && join.len() <= 15,
        "join",
    )?;
    let mut result = prepare(manifest)?;
    let mut state = "plan";
    if action != "plan" {
        let vault = std::path::absolute(vault.ok_or("destination")?).map_err(|_| "path")?;
        check(
            truth(&result.summary["archived"]) || truth(&result.summary["withdrawal_ids"]),
            "destination",
        )?;
        let manifest = std::path::absolute(manifest).map_err(|_| "path")?;
        frozen::apart(&vault, manifest.parent().ok_or("path")?)?;
        let lock = trial::Vault::open(&vault, action)?;
        state = lock.publish(&result, action, after_write)?;
        if !join.is_empty() {
            let idx = strict_json(result.content("index.json")?.as_bytes())?;
            let mut targets = idx["entries"]
                .as_object()
                .unwrap()
                .keys()
                .cloned()
                .collect::<Keys>();
            for other in join {
                let related = prepare(other)?;
                lock.publish(&related, "verify", |_| Ok(()))?;
                let found = strict_json(related.content("index.json")?.as_bytes())?;
                check(
                    found["entries"]
                        .as_object()
                        .unwrap()
                        .keys()
                        .all(|k| targets.insert(k.clone())),
                    "duplicate_node",
                )?;
            }
            result.summary["linked_elsewhere"] = array(&idx["edges"])?
                .iter()
                .filter(|e| e["state"] == "unresolved" && targets.contains(val(&e["to"])))
                .count()
                .into();
        }
    }
    Ok(merge(
        json!({"state":state,"batch":result.batch,"receipt_sha256":sha(result.content("receipt.json")?.as_bytes())}),
        result.summary,
    ))
}
