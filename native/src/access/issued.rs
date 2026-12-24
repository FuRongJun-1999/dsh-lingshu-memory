//! 发布权限时先准备不可变版本，再切换指针，最后签收。读取前后均核对指针。
use super::*;

fn read(path: &Path, limit: usize) -> Result<Option<Vec<u8>>> {
    if !store::exists(path)? {
        return Ok(None);
    }
    let raw = store::bounded(path, limit, true)
        .map_err(|e| if e == "journal_limit" { "access" } else { e })?;
    check(!raw.is_empty(), "access")?;
    Ok(Some(raw))
}
fn head(home: &Path) -> Result<Option<Vec<u8>>> {
    read(&home.join(HEAD), LIMIT)
}
fn receipt(home: &Path) -> Result<Option<Vec<u8>>> {
    read(&home.join(TABLE), RESERVE)
}
fn side(home: &Path, revision: u64) -> PathBuf {
    home.join(format!("read-access.state.{}.json", revision % 2))
}
fn pointer(p: &Policy, size: usize) -> String {
    canonical(&json!({"format":SIDE,"revision":p.revision,"stamp":p.stamp,"bytes":size}))
}
fn seal(e: &V) -> Result<(Policy, String)> {
    check(
        exact(e, &["format", "previous", "retired", "table", "ceilings"]) && e["format"] == VERSION,
        "access",
    )?;
    let retired = policy::keys(&e["retired"])?;
    let mut p = Policy::parse(&e["table"], &digest(e), true)?;
    for (scope, readers) in e["ceilings"].as_object().ok_or("access")? {
        check(named(scope, &["project", "shared"]), "scope")?;
        let ids = policy::keys(readers)?;
        check(
            p.audiences.get(scope).is_none_or(|a| a.is_subset(&ids)),
            "audience",
        )?;
        p.ceilings.insert(scope.clone(), ids);
    }
    check(
        p.audiences
            .keys()
            .all(|s| !named(s, &["project", "shared"]) || p.ceilings.contains_key(s)),
        "audience",
    )?;
    let prev = &e["previous"];
    check(
        (if p.revision == 1 {
            prev.is_null()
        } else {
            key(val(prev))
        }) && p.sessions.keys().all(|s| !retired.contains(s)),
        "access",
    )?;
    let proof = canonical(&json!({"format":VERSION,"stamp":p.stamp,"revision":p.revision}));
    Ok((p, proof))
}

fn unpack(home: &Path, raw_head: &[u8]) -> Result<(V, Policy, String)> {
    let mut source = strict_json(raw_head)?;
    check(source.is_object(), "access")?;
    let buf;
    let raw = if source["format"] == SIDE {
        let revision = source["revision"]
            .as_u64()
            .filter(|x| (1..(1 << 53)).contains(x))
            .ok_or("access")?;
        buf = read(&side(home, revision), TOTAL)?
            .filter(|d| d.len() > LIMIT)
            .ok_or("stale_access")?;
        source = strict_json(&buf)?;
        &buf[..]
    } else {
        raw_head
    };
    let (mut p, proof) = seal(&source)?;
    check(
        sha(raw) == p.stamp
            && (raw.len() <= LIMIT || pointer(&p, raw.len()).as_bytes() == raw_head),
        "stale_access",
    )?;
    p.issued_bytes = raw.len();
    Ok((source, p, proof))
}
fn publish(home: &Path, content: &str, p: &Policy, proof: &str, preview: bool) -> Result<()> {
    let closed = p.sessions.is_empty() && p.audiences.is_empty();
    check(
        content.len() <= if closed { TOTAL } else { TOTAL - RESERVE },
        "access_capacity",
    )?;
    let ptr;
    let data = if content.len() > LIMIT {
        let dest = side(home, p.revision);
        if let Some(prior) = read(&dest, TOTAL)? {
            let (stored, _) = seal(&strict_json(&prior)?)?;
            check(
                stored.account == p.account
                    && stored.revision <= p.revision
                    && side(home, stored.revision) == dest
                    && sha(&prior) == stored.stamp,
                "occupied",
            )?;
        }
        if !preview {
            store::publish(&dest, content.as_bytes(), true)?
        }
        ptr = pointer(p, content.len());
        ptr.as_bytes()
    } else {
        content.as_bytes()
    };
    if !preview {
        store::publish(&home.join(HEAD), data, true)?;
        store::publish(&home.join(TABLE), proof.as_bytes(), true)?;
    }
    Ok(())
}
pub fn load_policy(home: &Path, require_issued: bool) -> Result<Policy> {
    store::verify(home, true, false)?;
    let prior = head(home)?;
    let raw = receipt(home)?.ok_or("access")?;
    let Some(before) = prior else {
        check(!require_issued, "issued_access_required")?;
        check(head(home)?.is_none(), "stale_access")?;
        return Policy::parse(&strict_json(&raw)?, &sha(&raw), false);
    };
    let (_, p, seal) = unpack(home, &before)?;
    check(
        raw == seal.as_bytes() && head(home)?.as_ref() == Some(&before),
        "stale_access",
    )?;
    Ok(p)
}
pub fn authority(home: &Path) -> Result<(V, Policy)> {
    store::verify(home, true, false)?;
    let before = head(home)?.ok_or("issued_access_required")?;
    let (mut source, p, seal) = unpack(home, &before)?;
    check(
        receipt(home)?.as_deref() == Some(seal.as_bytes()) && head(home)?.as_ref() == Some(&before),
        "stale_access",
    )?;
    Ok((source["table"].take(), p))
}
pub fn prove_holder(info: &V, secret: Option<&[u8; 32]>) -> Result<()> {
    if !info.is_null() {
        let dig = sha(secret.ok_or("holder_key")?);
        check(
            crate::server::equal(dig.as_bytes(), val(&info["fingerprint"]).as_bytes()),
            "holder_key",
        )?;
    }
    Ok(())
}
fn complete(
    home: &Path,
    raw: Option<&[u8]>,
    revision: u64,
    seal: &str,
    expected: &V,
) -> Result<()> {
    let prior = (revision > 1)
        .then(|| canonical(&json!({"format":VERSION,"stamp":expected,"revision":revision-1})));
    check(raw == prior.as_ref().map(|s| s.as_bytes()), "stale_access")?;
    store::publish(&home.join(TABLE), seal.as_bytes(), true)
}
pub(super) fn finish_receipt(
    home: &Path,
    account: &str,
    holder: &str,
    stamp: &str,
    secret: &[u8; 32],
    guard: impl FnOnce() -> Result<()>,
) -> Result<Policy> {
    store::verify(home, true, false)?;
    let _lock = store::timed_lock(&home.join(LOCK))?;
    let before = head(home)?.ok_or("issued_access_required")?;
    let (source, p, seal) = unpack(home, &before)?;
    check(
        p.stamp == stamp
            && p.account == account
            && !p.governance.is_null()
            && p.governance["holder"] == holder,
        "confirmation",
    )?;
    prove_holder(&p.governance, Some(secret))?;
    guard()?;
    complete(
        home,
        receipt(home)?.as_deref(),
        p.revision,
        &seal,
        &source["previous"],
    )?;
    load_policy(home, true)
}
/// 功能名：校验并按版本发布权限。适用条件：受管账户本地维护或导入事务。
/// 子功能：检测过期、重放、退休会话、撤回倒退和受众扩张，保留交接余量。不适用条件：不接受浏览器直接裁决。
pub fn issue(
    home: &Path,
    table: &V,
    expected: &V,
    secret: Option<&[u8; 32]>,
    preview: bool,
    allow_replay: bool,
    guard: impl FnOnce() -> Result<()>,
) -> Result<Policy> {
    store::verify(home, true, false)?;
    check(table.is_object(), "access")?;
    let encoded = canonical(table);
    check(encoded.len() <= TOTAL, "access_capacity")?;
    check(
        canonical(&merge(table.clone(), json!({"withdrawn":{}}))).len() <= RESERVE,
        "access",
    )?;
    let p = Policy::parse(table, "", true)?;
    prove_holder(&p.governance, secret)?;
    let mut counts = BTreeMap::new();
    for sid in p.audiences.values().flatten() {
        let n = counts.entry(sid).or_insert(0);
        *n += 1;
        check(*n <= 8, "access")?;
    }
    let _lock = store::timed_lock(&home.join(LOCK))?;
    let raw = receipt(home)?;
    let mut retired = Keys::new();
    let mut ceilings = json!({});
    if let Some(prior) = head(home)? {
        let (mut old, active, proof) = unpack(home, &prior)?;
        check(p.account == active.account, "account")?;
        if !active.governance.is_null() {
            policy::continuity(&active.governance, &p.governance)?;
            prove_holder(&active.governance, secret)?;
        }
        if allow_replay && p.revision == active.revision {
            check(
                !preview && old["previous"] == *expected && canonical(&old["table"]) == encoded,
                "replay",
            )?;
            if raw.as_deref() != Some(proof.as_bytes()) {
                complete(home, raw.as_deref(), active.revision, &proof, expected)?
            }
            return load_policy(home, true);
        }
        check(
            raw.as_deref() == Some(proof.as_bytes())
                && *expected == active.stamp
                && p.revision == active.revision + 1,
            "stale_access",
        )?;
        retired = policy::keys(&old["retired"])?;
        ceilings = old["ceilings"].take();
        retired.extend(
            active
                .sessions
                .keys()
                .filter(|s| !p.sessions.contains_key(*s))
                .cloned(),
        );
        check(
            p.sessions.iter().all(|(s, subject)| {
                !retired.contains(s) && active.sessions.get(s).is_none_or(|v| v == subject)
            }),
            "session_reuse",
        )?;
        for (scope, ids) in &active.withdrawn {
            check(
                ids.is_empty() || p.withdrawn.get(scope).is_some_and(|v| ids.is_subset(v)),
                "withdrawal",
            )?;
        }
    } else {
        check(
            raw.is_none() && expected.is_null() && p.revision == 1,
            "initialize",
        )?;
    }
    for (scope, members) in &p.audiences {
        if named(scope, &["project", "shared"]) && ceilings.get(scope).is_none() {
            ceilings[scope] = json!(members)
        }
    }
    let new = json!({"format":VERSION,"ceilings":ceilings,"previous":expected,"retired":retired,"table":table});
    let (mut result, proof) = seal(&new)?;
    guard()?;
    let content = canonical(&new);
    publish(home, &content, &result, &proof, preview)?;
    if preview {
        result.issued_bytes = content.len();
        Ok(result)
    } else {
        load_policy(home, true)
    }
}
