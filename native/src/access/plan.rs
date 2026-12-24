//! 将持有人草案编译成不可复用会话的权限表，并逐项列出差异。
use super::*;
pub fn empty(account: &str) -> V {
    json!({"account":account,"revision":0,"status":"current","sessions":{},"public":false,"identities":[],"projects":{},"shares":{},"withdrawn":{}})
}

pub fn rows(table: &V) -> Result<V> {
    let info = &table["governance"];
    let people = &info["principals"];
    let mut out = json!({});
    for (sid, subject) in table["sessions"].as_object().ok_or("access")? {
        let actor = val(&info["operators"][sid]);
        let private = format!("session:{sid}");
        let subject = val(subject);
        let mut grants = json!({});
        grants[private] = json!([]);
        if array(&table["identities"])?.iter().any(|s| s == subject) {
            grants[format!("self:{subject}")] = json!([])
        }
        let maintain = table["maintainers"]
            .as_array()
            .is_some_and(|s| s.iter().any(|v| v == sid));
        out[sid] = json!({"session":sid,"subject":subject,"subject_kind":val(&people[subject]),"operator":actor,"operator_kind":val(&people[actor]),"grants":grants,"maintain":maintain});
    }
    for (field, prefix) in [("projects", "project"), ("shares", "shared")] {
        for (name, ids) in table[field].as_object().ok_or("access")? {
            for id in array(ids)?.iter().map(val) {
                out[id]["grants"][format!("{prefix}:{name}")] = json!([])
            }
        }
    }
    for (scope, rights) in table["rights"].as_object().into_iter().flatten() {
        for role in ACTIONS {
            for sid in rights[role].as_array().into_iter().flatten().map(val) {
                out[sid]["grants"][scope]
                    .as_array_mut()
                    .ok_or("rights")?
                    .push(role.into())
            }
        }
    }
    Ok(out)
}

fn register(people: &mut V, person: &str, kind: &str) -> Result<()> {
    check(key(person) && KINDS.contains(&kind), "principal")?;
    check(
        people.get(person).is_none_or(|x| x == kind),
        "kind_conflict",
    )?;
    people[person] = kind.into();
    Ok(())
}
fn grants(table: &mut V, item: &V, identities: &mut Keys) -> Result<()> {
    let sid = val(&item["session"]);
    let subject = val(&item["subject"]);
    let private = format!("session:{sid}");
    let rights = item["grants"]
        .as_object()
        .filter(|g| g.contains_key(&private))
        .ok_or("session_scope")?;
    for (scope, raw) in rights {
        let actions = strings(raw, 3, |s| ACTIONS.contains(&val(s))).map_err(|_| "rights")?;
        let (kind, name) = scope.split_once(':').unwrap_or((scope, ""));
        match kind {
            "project" | "shared" => {
                check(key(name), "scope")?;
                let field = if kind == "project" {
                    "projects"
                } else {
                    "shares"
                };
                let group = &mut table[field][name];
                if group.is_null() {
                    *group = json!([])
                }
                group.as_array_mut().unwrap().push(sid.into());
            }
            "self" => {
                check(name == subject, "self_scope")?;
                identities.insert(subject.into());
            }
            _ => check(*scope == private, "scope")?,
        }
        for action in actions {
            let group = &mut table["rights"][scope][&action];
            if group.is_null() {
                *group = json!([])
            }
            group.as_array_mut().unwrap().push(sid.into())
        }
    }
    Ok(())
}
/// 功能名：编译持有人权限草案。适用条件：核对过发布版本及持有人身份。
/// 子功能：保留历史主体分类与停用范围，核对退休清单和同主体授权。不适用条件：不能跳过发布前的独立检查。
pub fn compile(base: &V, draft: &V, holder: &str, fingerprint: &str, at: &str) -> Result<V> {
    check(exact(draft, &["rows", "retire"]), "draft")?;
    let rows = draft["rows"].as_array().ok_or("draft")?;
    let mut retire = draft["retire"]
        .as_array()
        .ok_or("draft")?
        .iter()
        .map(val)
        .collect::<Vec<_>>();
    check(retire.iter().all(|s| key(s)), "draft")?;
    retire.sort();
    let mut people = base["governance"]
        .get("principals")
        .cloned()
        .unwrap_or(json!({}));
    register(&mut people, holder, "human")?;
    let rev = base["revision"].as_u64().ok_or("access")?;
    let mut table = merge(
        base.clone(),
        json!({"revision":rev+1,"sessions":{},"rights":{},"maintainers":[],
        "governance":{"holder":holder,"fingerprint":fingerprint,"principals":people,"operators":{},"at":at}}),
    );
    let mut identities = Keys::new();
    for name in ["projects", "shares"] {
        for members in table[name].as_object_mut().ok_or("access")?.values_mut() {
            *members = json!([])
        }
    }
    for item in rows {
        let sid = val(&item["session"]);
        check(
            exact(
                item,
                &[
                    "session",
                    "subject",
                    "subject_kind",
                    "operator",
                    "operator_kind",
                    "grants",
                    "maintain",
                ],
            ) && key(sid)
                && item["maintain"].is_boolean(),
            "draft",
        )?;
        check(table["sessions"].get(sid).is_none(), "duplicate_session")?;
        for role in ["subject", "operator"] {
            register(
                &mut table["governance"]["principals"],
                val(&item[role]),
                val(&item[format!("{role}_kind")]),
            )?;
        }
        table["sessions"][sid] = item["subject"].clone();
        table["governance"]["operators"][sid] = item["operator"].clone();
        if item["maintain"] == true {
            table["maintainers"]
                .as_array_mut()
                .unwrap()
                .push(sid.into())
        }
        grants(&mut table, item, &mut identities)?
    }
    let sessions = table["sessions"].as_object().unwrap();
    let removed = base["sessions"]
        .as_object()
        .ok_or("access")?
        .keys()
        .filter(|s| !sessions.contains_key(*s))
        .map(String::as_str)
        .collect::<Vec<_>>();
    check(removed == retire, "retire_required")?;
    check(rev != 0 || !sessions.is_empty(), "no_session")?;
    for item in rows {
        let s = val(&item["subject"]);
        check(
            !identities.contains(s) || item["grants"].get(format!("self:{s}")).is_some(),
            "self_scope",
        )?;
    }
    let used = sessions
        .values()
        .map(val)
        .collect::<std::collections::HashSet<_>>();
    identities.extend(
        array(&base["identities"])?
            .iter()
            .map(val)
            .filter(|s| !used.contains(*s))
            .map(str::to_owned),
    );
    table["identities"] = json!(identities);
    Ok(table)
}
pub fn changes(base: &V, table: &V) -> Result<V> {
    let (before, after) = (rows(base)?, rows(table)?);
    let keys = before
        .as_object()
        .unwrap()
        .keys()
        .chain(after.as_object().unwrap().keys())
        .collect::<std::collections::BTreeSet<_>>();
    let mut delta = vec![];
    for k in keys {
        if before[k] != after[k] {
            delta.push(json!({"session":k,"before":before[k],"after":after[k]}))
        }
    }
    check(
        !delta.is_empty() || base.get("governance").is_none(),
        "unchanged",
    )?;
    Ok(V::Array(delta))
}
