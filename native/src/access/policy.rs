//! 从同一份授权表推导受众和权限，受托执行人和记忆主体分别绑定。
use super::*;
pub type Rights = BTreeMap<String, BTreeMap<String, Keys>>;
pub const ACTIONS: [&str; 3] = ["write", "review", "import"];
pub const KINDS: [&str; 4] = ["human", "ai", "designer", "service"];

#[derive(Clone)]
pub struct Policy {
    pub account: String,
    pub revision: u64,
    pub stamp: String,
    pub sessions: BTreeMap<String, String>,
    pub audiences: BTreeMap<String, Keys>,
    pub withdrawn: BTreeMap<String, Keys>,
    pub issued: bool,
    pub ceilings: BTreeMap<String, Keys>,
    pub issued_bytes: usize,
    pub rights: Rights,
    pub maintainers: Keys,
    pub governance: V,
}
pub(super) fn keys(v: &V) -> Result<Keys> {
    Ok(strings(v, usize::MAX, |x| key(val(x)))
        .map_err(|_| "access")?
        .into_iter()
        .collect())
}
pub fn named(scope: &str, kinds: &[&str]) -> bool {
    scope
        .split_once(':')
        .is_some_and(|(prefix, name)| kinds.contains(&prefix) && key(name))
}

pub fn scope_directory(home: &Path, domain: &str, scope: &str) -> Result<PathBuf> {
    check(
        home.is_absolute()
            && key(domain)
            && (scope == "public" || named(scope, &["shared", "project", "self"])),
        "binding",
    )?;
    Ok(home.join(format!(
        "scope-{}",
        sha(format!("{domain}:{scope}").as_bytes())
    )))
}

fn rights(
    raw: &V,
    sessions: &BTreeMap<String, String>,
    groups: &BTreeMap<String, Keys>,
) -> Result<Rights> {
    let mut out = Rights::new();
    for (scope, roles) in raw.as_object().ok_or("rights")? {
        check(scope != "public", "rights")?;
        let private;
        let readers = if let Some(sid) = scope.strip_prefix("session:") {
            check(sessions.contains_key(sid), "rights")?;
            private = Keys::from([sid.into()]);
            &private
        } else {
            groups.get(scope).ok_or("rights")?
        };
        check(fields(roles, &ACTIONS), "rights")?;
        let mut grants = BTreeMap::new();
        for (role, raw) in roles.as_object().unwrap() {
            let ids = keys(raw)?;
            check(ids.is_subset(readers), "rights")?;
            grants.insert(role.clone(), ids);
        }
        out.insert(scope.clone(), grants);
    }
    Ok(out)
}
fn mandate(table: &V, rights: &Rights, maintainers: &Keys) -> Result<V> {
    let Some(info) = table.get("governance") else {
        return Ok(V::Null);
    };
    check(
        exact(
            info,
            &["holder", "fingerprint", "principals", "operators", "at"],
        ) && key(val(&info["holder"]))
            && fingerprint(&info["fingerprint"]),
        "holder",
    )?;
    instant(val(&info["at"]))?;
    let people = info["principals"].as_object().ok_or("principal")?;
    let operators = info["operators"].as_object().ok_or("principal")?;
    let sessions = table["sessions"].as_object().ok_or("principal")?;
    check(
        people
            .iter()
            .all(|(id, k)| key(id) && KINDS.contains(&val(k)))
            && info["principals"][val(&info["holder"])] == "human"
            && operators.keys().eq(sessions.keys())
            && operators
                .values()
                .chain(sessions.values())
                .all(|s| people.contains_key(val(s))),
        "principal",
    )?;
    let manual = rights.values().flat_map(|roles| {
        ["review", "import"]
            .iter()
            .filter_map(|r| roles.get(*r))
            .flatten()
    });
    check(
        maintainers
            .iter()
            .chain(manual)
            .all(|sid| people[val(&operators[sid])] == "human"),
        "human_required",
    )?;
    Ok(info.clone())
}
pub(super) fn continuity(old: &V, current: &V) -> Result<()> {
    check(
        !current.is_null()
            && current["holder"] == old["holder"]
            && current["fingerprint"] == old["fingerprint"]
            && old["principals"]
                .as_object()
                .ok_or("holder")?
                .iter()
                .all(|(k, v)| current["principals"][k] == *v),
        "holder",
    )?;
    for (sid, actor) in old["operators"].as_object().ok_or("holder")? {
        check(
            current["operators"].get(sid).is_none_or(|s| actor == s),
            "operator_change",
        )?
    }
    Ok(())
}

impl Policy {
    /// 功能名：解析授权表。适用条件：本机未签发只读试用表或已确认发布的授权版本。
    /// 子功能：校验范围、上限、执行人及人类专属操作。不适用条件：不能通过条目正文或客户端自报获得权限。
    pub fn parse(t: &V, stamp: &str, issued: bool) -> Result<Self> {
        let required = [
            "account",
            "revision",
            "status",
            "sessions",
            "public",
            "identities",
            "projects",
            "shares",
            "withdrawn",
        ];
        check(
            t.as_object().is_some_and(|m| {
                m.keys().all(|k| {
                    required.contains(&k.as_str())
                        || issued && matches!(k.as_str(), "rights" | "maintainers" | "governance")
                }) && required.iter().all(|k| m.contains_key(*k))
            }),
            "access",
        )?;
        let revision = t["revision"]
            .as_u64()
            .filter(|n| (1..(1 << 53)).contains(n))
            .ok_or("access")?;
        check(
            key(val(&t["account"])) && t["status"] == "current" && t["public"].is_boolean(),
            "access",
        )?;
        let mut sessions = BTreeMap::<String, String>::new();
        let mut by_subject = BTreeMap::<String, Keys>::new();
        for (sid, subject) in t["sessions"].as_object().ok_or("access")? {
            check(key(sid) && key(val(subject)), "access")?;
            sessions.insert(sid.clone(), val(subject).into());
            by_subject
                .entry(val(subject).into())
                .or_default()
                .insert(sid.clone());
        }
        let active = sessions.keys().cloned().collect::<Keys>();
        let maintainers = keys(t.get("maintainers").unwrap_or(&json!([])))?;
        check(maintainers.is_subset(&active), "maintenance")?;
        let mut audiences = BTreeMap::new();
        if t["public"] == true {
            audiences.insert("public".into(), active.clone());
        }
        for name in keys(&t["identities"])? {
            audiences.insert(
                format!("self:{name}"),
                by_subject.remove(&name).unwrap_or_default(),
            );
        }
        for (field, prefix) in [("projects", "project"), ("shares", "shared")] {
            for (name, members) in t[field].as_object().ok_or("access")? {
                let ids = keys(members)?;
                check(key(name) && ids.is_subset(&active), "access")?;
                audiences.insert(format!("{prefix}:{name}"), ids);
            }
        }
        let mut withdrawn = BTreeMap::new();
        for (scope, ids) in t["withdrawn"].as_object().ok_or("access")? {
            check(
                scope == "public" || named(scope, &["session", "shared", "project", "self"]),
                "access",
            )?;
            withdrawn.insert(scope.clone(), keys(ids)?);
        }
        let rights = rights(t.get("rights").unwrap_or(&json!({})), &sessions, &audiences)?;
        let governance = mandate(t, &rights, &maintainers)?;
        Ok(Self {
            account: val(&t["account"]).into(),
            revision,
            stamp: stamp.into(),
            sessions,
            audiences,
            withdrawn,
            issued,
            ceilings: Default::default(),
            issued_bytes: 0,
            rights,
            maintainers,
            governance,
        })
    }
    pub fn capacity(&self) -> Result<V> {
        let n = self.issued_bytes;
        check(self.issued && n > 0, "issued_access_required")?;
        Ok(
            json!({"bytes":n,"maximum":TOTAL,"ordinary_remaining":(TOTAL-RESERVE).saturating_sub(n),"side_file":n>LIMIT,"notice":if n*4>=TOTAL*3{"handover"}else if (3*LIMIT..=4*LIMIT).contains(&(4*n)){"upgrade_readers"}else{"normal"}}),
        )
    }
    pub fn delegate(&self, sid: &str) -> Result<Option<(&str, &str)>> {
        if self.governance.is_null() {
            return Ok(None);
        }
        check(key(sid), "binding")?;
        let actor = self.governance["operators"][sid].as_str().ok_or("access")?;
        Ok(Some((actor, val(&self.governance["principals"][actor]))))
    }
    pub fn authorized(&self, account: &str, subject: &str, session: &str) -> Result<Vec<String>> {
        check([account, subject, session].into_iter().all(key), "binding")?;
        check(
            self.account == account && self.sessions.get(session).is_some_and(|s| s == subject),
            "access",
        )?;
        let mut scopes = vec![];
        for prefix in ["public", "self:", "project:", "shared:"] {
            scopes.extend(
                self.audiences
                    .iter()
                    .filter(|(k, ids)| k.starts_with(prefix) && ids.contains(session))
                    .map(|(k, _)| k.to_owned()),
            )
        }
        check(scopes.len() <= 8, "access")?;
        Ok(scopes)
    }
}
