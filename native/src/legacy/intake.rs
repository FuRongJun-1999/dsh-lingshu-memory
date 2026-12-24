//! 正式导入只接收经过逐项审批和历史核对的转述。预演不创建任何工作台目录。
use super::*;
use crate::{
    access::{self, Policy},
    ledger::normalize_note,
    transfer::{self, Record},
};
use authority::{Approval, identifier, sidecar};
use origin::Origin;

pub struct Import<'a> {
    pub source: CopySpec<'a>,
    pub home: &'a Path,
    pub approval: &'a Path,
    pub approval_digest: &'a str,
    pub origin: Option<(&'a Path, &'a str)>,
}
pub(super) fn document(path: &Path, mark: &str, code: &'static str) -> Result<V> {
    let raw = store::bounded(path, 4 * CHUNK, false)?;
    check(sha(&raw) == mark, code)?;
    strict_json(&raw)
}
pub(super) fn check_copy<'a>(
    files: &'a [Member],
    selected: &BTreeMap<String, String>,
    issues: &mut V,
) -> Result<BTreeMap<&'a str, &'a Member>> {
    let mut chosen = BTreeMap::new();
    let hashes = selected.values().collect::<BTreeSet<_>>();
    for m in files {
        let layer = category(&m.name);
        if identity(layer) || fields::retained(layer) {
            let fm = parse_header(&m.checked(CHUNK)?).ok();
            let id = identifier(fm.as_ref());
            if identity(layer) {
                if id.is_none_or(|i| selected.contains_key(i)) {
                    inc(issues, "identity_collision_or_unknown")
                }
            } else if let Some(i) = id {
                if selected.contains_key(i) {
                    inc(issues, "archive_collision")
                }
            } else {
                inc(issues, "archive_key_unknown")
            }
        } else if active(layer) {
            m.checked(0)?;
        } else {
            let (id, ambiguous) = sidecar(&m.name, &m.checked(CHUNK)?);
            if id.is_some_and(|i| selected.contains_key(&i)) && !hashes.contains(&m.sha256) {
                inc(
                    issues,
                    if identity(m.name.split('/').next().unwrap_or_default()) {
                        "identity_collision_or_unknown"
                    } else {
                        "archive_collision"
                    },
                )
            } else if ambiguous {
                inc(issues, "archive_key_unknown")
            }
        }
        if layer == "other_markdown" {
            inc(issues, "unclassified_node")
        }
        if hashes.contains(&m.sha256) && chosen.insert(m.sha256.as_str(), m).is_some() {
            inc(issues, "duplicate_source")
        }
    }
    Ok(chosen)
}
pub(super) fn at(v: &V, end: bool) -> Result<Time> {
    let n = v
        .as_f64()
        .filter(|n| (0.0..7258118400.0).contains(n))
        .ok_or("time")?;
    let mut us = (n.trunc() as i64) * 1_000_000 + (n.fract() * 1e6).round_ties_even() as i64;
    let point = us as f64 / 1e6;
    if end && point > n {
        us -= 1
    }
    if !end && point < n {
        us += 1
    }
    chrono::DateTime::from_timestamp_micros(us)
        .map(|t| t.fixed_offset())
        .ok_or("time")
}
struct Review<'a> {
    auth: &'a Approval,
    policy: &'a Policy,
    h: &'a History,
    now: Time,
    origin: Option<&'a Origin>,
}
impl Review<'_> {
    fn original(&self, m: &Member, raw: &[u8], old: &str) -> Result<V> {
        let layer = category(&m.name);
        check(active(layer) && raw.len() == m.size, "source")?;
        let source = parse_header(raw)?;
        let auth = self.auth;
        let h = self.h;
        let over = self
            .origin
            .map(|o| o.overlay(m, &source, old, auth, h))
            .transpose()?;
        let fm = over.as_ref().unwrap_or(&source);
        check(fm["id"] == old && fm["layer"] == layer, "source")?;
        auth.review(layer, fm, self.policy)?;
        check(
            matches!(val(&fm["sensitivity"]), "public" | "internal"),
            "private_hold",
        )?;
        let item = shape(layer, &source)?;
        check(item.flags.is_empty() && item.edges.is_empty(), "conditions")?;
        let tags = authority::metadata(fm, self.origin.is_some_and(Origin::secured))?;
        let trace = h.nodes.get(old).ok_or("history")?;
        check(
            trace.disposition() == "check_payload"
                && trace.flags.len() == 1
                && trace.flags.contains("addition"),
            "history",
        )?;
        let evidence = h.refs.get(old).ok_or("history")?;
        check(
            evidence.len() == 1 && evidence[0]["action"] == "add",
            "history",
        )?;
        let (keys, mark) = h.attribution.get(old).ok_or("audit_origin")?;
        check(
            (fm["role"].is_null() || keys.iter().any(|s| s == "role"))
                && *mark == digest(&json!(keys.iter().map(|k| &fm[k]).collect::<Vec<_>>())),
            "audit_origin",
        )?;
        let body = body_text(raw).map_err(|_| "unrepresentable")?;
        check(!body.contains("<!-- mdcg-enc:"), "sealed_hold")?;
        check(
            !body.trim().is_empty() && trace.payload.as_ref() == Some(&old_mark(&body)?),
            "payload",
        )?;
        let window = &fm["condition_space"]["time_window"];
        let start = at(&window[0], false)?;
        let end = at(&window[1], true)?;
        let created = at(&fm["created_at"], false)?;
        let time = at(&evidence[0]["time"], false)?;
        check(
            start <= self.now
                && self.now < end
                && fm["created_at"].as_f64() <= evidence[0]["time"].as_f64()
                && created <= time
                && time <= self.now
                && at(fm.get("last_access").unwrap_or(&json!(0)), false)? <= self.now,
            "time",
        )?;
        let locator = digest(&json!([
            auth.manifest,
            m.name,
            m.sha256,
            item.digest,
            evidence[0]
        ]));
        let id = record_id(val(&auth.binding["old"]["tenant"]), old)?;
        let bounds = canonical(
            &json!({"适用条件":fm["condition_space"],"排除项":fm["non_applicable_conditions"],"旧角色":fm["role"],"原层":layer}),
        );
        let content =
            format!("旧库转述，仅供查证。原有判断未经新库核实。\n{bounds}\n原文如下\n{body}");
        let (part, kind) = if layer == "contextual" {
            ("diary", "message")
        } else {
            ("library", "claim")
        };
        let mut note = json!({"id":id,"part":part,"kind":kind,"title":"旧库转述","body":content,"event":"旧库转述","occurred":stamp(created.max(start)),"source":format!("import-{locator}"),"origin":"retold","role":"review","tags":tags,"until":stamp(end),"complete":false});
        normalize_note(&mut note)?;
        Ok(json!({"op":"add","note":note,"target":null,"subject":null,"utterance":null}))
    }
}
type Prepared = Result<(Option<Batch>, V)>;
impl Import<'_> {
    pub fn prepare(&self) -> Prepared {
        self.prepare_at(4096, store::MAX, &store::resolved(self.home)?)
    }
    /// 功能名：核对入库选择。适用条件：源副本、独立清单、签收单和本机已签发权限齐备。
    /// 子功能：全量扫描冲突，校验见证、历史、关系、回执与容量。不适用条件：不补写缺失的审计证据。
    pub(crate) fn prepare_at(&self, limit: usize, capacity: usize, binding_path: &str) -> Prepared {
        let (root, home) = (self.source.root, self.home);
        frozen::local(root, true)?;
        frozen::local(home, true)?;
        frozen::apart(root, home)?;
        for p in [self.source.manifest, self.approval]
            .into_iter()
            .chain(self.origin.map(|(p, _)| p))
        {
            frozen::local(p, false)?;
            frozen::apart(p, root)?;
            frozen::apart(p, home)?;
        }
        let auth = match Approval::read(
            &document(self.approval, self.approval_digest, "approval")?,
            self.source.digest,
            limit,
        ) {
            Err("approval_capacity") => {
                return Ok((
                    None,
                    json!({"status":"DEFER","checked":0,"issues":{"approval_capacity":1},"written":0,"activation":"BLOCK"}),
                ));
            }
            other => other?,
        };
        let witness = self
            .origin
            .map(|(path, mark)| {
                Origin::read(
                    &document(path, mark, "origin")?,
                    &auth,
                    self.approval_digest,
                )
            })
            .transpose()?;
        let policy = access::load_policy(home, true)?;
        let binding = &auth.binding;
        let folder =
            access::scope_directory(home, val(&binding["account"]), val(&binding["scope"]))?;
        let scope = folder
            .file_name()
            .and_then(|s| s.to_str())
            .and_then(|s| s.strip_prefix("scope-"))
            .ok_or("scope")?;
        let files = self.source.inventory()?;
        let selected = auth.items.keys().cloned().collect::<Keys>();
        let mut issues = json!({});
        let chosen = check_copy(&files, &auth.items, &mut issues)?;
        let (history, audit) = scan(&files, &selected, None)?;
        let covered = witness
            .as_ref()
            .is_some_and(|o| o.covered(&files, &history, &audit, &selected));
        let absent = witness.as_ref().map_or(0, |o| o.absent.len());
        if absent > 0 && !covered {
            inc(&mut issues, "absence_unconfirmed")
        }
        if truth(&audit["gaps"]) && !covered {
            inc(&mut issues, "history_gaps")
        }
        let (graph, info) = network(&files, &history, None)?;
        if count(&info["counts"], "missing_id") > 0 || count(&info["counts"], "header_defer") > 0 {
            inc(&mut issues, "unidentified_sources")
        }
        let context = Review {
            auth: &auth,
            policy: &policy,
            h: &history,
            now: utc(),
            origin: witness.as_ref(),
        };
        let (mut size, mut changes) = (0, vec![]);
        for (old, sha) in &auth.items {
            let Some(m) = chosen
                .get(sha.as_str())
                .filter(|m| active(category(&m.name)))
            else {
                inc(&mut issues, "not_candidate");
                continue;
            };
            if graph.duplicates.contains(old) {
                inc(&mut issues, "duplicate_id");
                continue;
            }
            if graph
                .incoming
                .get(old)
                .into_iter()
                .flatten()
                .any(|(_, e)| e.challenge())
            {
                inc(&mut issues, "incoming_challenge");
                continue;
            }
            size += m.size;
            if m.size > CHUNK || size > 32 * CHUNK {
                inc(&mut issues, "capacity");
                continue;
            }
            match context.original(m, &m.checked(CHUNK)?, old) {
                Ok(c) => changes.push(c),
                Err(e) => inc(&mut issues, e),
            }
        }
        let mut report = json!({"status":"DEFER","selected":selected.len(),"checked":changes.len(),"issues":issues,"history_gaps":audit["gaps"],"witnessed_absences":if covered{absent}else{0},"activation":"BLOCK","written":0});
        if truth(&issues) {
            return Ok((None, report));
        }
        check(
            changes.len() == selected.len() && binding["stamp"] == policy.stamp,
            "selection",
        )?;
        let mut material = vec![
            json!(transfer::VERSION),
            json!(binding_path),
            json!(self.source.digest),
            json!(self.approval_digest),
        ];
        if let Some((_, mark)) = self.origin {
            material.push(mark.into());
        }
        material.push(audit["sha256"].clone());
        material.push(json!(changes.iter().map(digest).collect::<Vec<_>>()));
        let batch = Batch {
            home: home.into(),
            scope: scope.into(),
            plan: digest(&V::Array(material)),
            stamp: policy.stamp.clone(),
            changes,
        };
        let prior = Record::read(home, scope)?;
        if prior.as_ref().is_some_and(|r| {
            r.ticket() != batch.ticket() || !matches!(r.state.as_str(), "pending" | "ready")
        }) || prior.is_none() && store::exists(&folder)?
        {
            inc(&mut report["issues"], "occupied");
            return Ok((None, report));
        }
        let known = prior
            .as_ref()
            .map(|r| r.known.clone())
            .unwrap_or_else(|| stamp(context.now));
        let (row, size) = match batch.predict(&known, capacity) {
            Err(e @ ("journal_capacity" | "rollback_capacity")) => {
                inc(&mut report["issues"], e);
                return Ok((None, report));
            }
            other => other?,
        };
        if let Some(prior) = prior {
            check(
                row == Record {
                    state: "pending".into(),
                    ..prior
                },
                "receipt",
            )?;
            let summary = status(home, scope, &batch.ticket())?;
            let phase = string(&summary["phase"])?;
            if !matches!(phase, "ready" | "pending_write" | "pending_import_receipt") {
                inc(&mut report["issues"], phase);
                return Ok((None, report));
            }
        }
        check(
            access::load_policy(home, true)?.stamp == batch.stamp,
            "access",
        )?;
        Ok((
            Some(batch),
            merge(
                report,
                json!({"status":"PLANNED","ticket":row.ticket(),"scope":scope,"bytes_estimate":size}),
            ),
        ))
    }
}
