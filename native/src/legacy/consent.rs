//! 受管资料的来源声明，只认可持有人逐项确认的身份、保管关系和可用条件。
use super::*;
use crate::{access::Policy, managed::Reader, search::casefold};
use authority::OLD;
fn placeholder(s: &str) -> bool {
    matches!(
        casefold(s).as_str(),
        "*" | "unattributed" | "unassigned" | "unknown" | "null"
    )
}
pub(super) fn declared(v: &V) -> bool {
    short(v, 256) && val(v) == val(v).trim() && !placeholder(val(v))
}
pub(super) fn content(raw: &[u8]) -> Result<&str> {
    static SEP: LazyLock<regex::bytes::Regex> =
        LazyLock::new(|| regex::bytes::Regex::new(r"\r?\n---\r?\n").unwrap());
    let end = SEP.find(raw).ok_or("header")?.end();
    std::str::from_utf8(&raw[end..]).map_err(|_| "encoding")
}
pub(super) fn title(fm: &V, body: &str) -> (String, &'static str) {
    for k in ["title", "function_name"] {
        if short(&fm[k], 96) {
            return (val(&fm[k]).into(), k);
        }
    }
    let head = body.chars().take(2048).collect::<String>();
    let first = head
        .trim_start()
        .split([
            '\n', '\r', '\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\u{85}', '\u{2028}', '\u{2029}',
        ])
        .next()
        .unwrap_or_default();
    let label = rx!(r"^#{1,6}[ \t]+").replace(first, "");
    let line = label.trim();
    let text = if line.chars().count() > 96 {
        format!("{}…", line.chars().take(95).collect::<String>().trim_end())
    } else {
        line.into()
    };
    for (source, s) in [
        ("first_line", text.as_str()),
        ("doc_ref", val(&fm["doc_ref"])),
    ] {
        if short(&json!(s), 96)
            && s.chars().any(char::is_alphanumeric)
            && !rx!(r"[/\\<>]|^[A-Za-z]+:|~~~").is_match(s)
            && !s.starts_with('\u{60}')
        {
            return (s.into(), source);
        }
    }
    ("旧库记录".into(), "fallback")
}
pub(super) fn barrier(layer: &str, fm: &V, body: &str) -> &'static str {
    if !active(layer) || fm["layer"] != layer {
        return "layer";
    }
    let reason = restriction(fm, false);
    if !reason.is_empty() {
        return reason;
    }
    if body.trim().is_empty() || body.contains('\0') || casefold(body).contains("<!-- mdcg-enc:") {
        "sealed_or_empty"
    } else {
        ""
    }
}
const CLOSED: &[&str] = &[
    "deleted",
    "deleted_at",
    "withdrawn",
    "withdrawn_at",
    "revoked",
    "revoked_at",
    "forgotten",
    "forgotten_at",
    "tombstone",
    "retired",
    "retracted",
    "retracted_at",
    "archived",
    "archived_at",
    "trashed",
    "superseded_by",
    "consolidated_into",
];
pub(super) fn restriction(fm: &V, audit: bool) -> &'static str {
    if audit && fm.get("layer").is_some() && !active(val(&fm["layer"])) {
        return "layer";
    }
    if (!audit || fm.get("sensitivity").is_some())
        && !matches!(val(&fm["sensitivity"]), "public" | "internal")
    {
        return "sensitivity";
    }
    if !matches!(protection(fm), "clear" | "undeclared")
        || truth(&fm["grantor"])
        || truth(&fm["grantee"])
    {
        return "protection";
    }
    if fm.get("untrusted").is_some_and(|v| v != false) || truth(&fm["untrusted_markers"]) {
        return "untrusted";
    }
    if fm.get("lifecycle_state").is_some_and(|v| v != "active")
        || CLOSED.iter().any(|k| !fm[k].is_null() && fm[k] != false)
        || fm.get("status").is_some_and(|v| v != "active")
    {
        return "inactive";
    }
    let forbidden = rx!(
        r"(?i)private|protected|sensitivity|secret|security|access|acl|sealed|encrypt|permission|visibility|owner|identity|audience|tenant|reader|restrict|revok|withdraw|forget|delet|tombstone|redact|lifecycle|privacy|clearance|grant|session|workspace|(?:^|_)scope|classified|confidential"
    );
    if fm.as_object().into_iter().flatten().any(|(k, _)| {
        !recognized().contains_key(k.as_str())
            && !CLOSED.contains(&k.as_str())
            && !(audit && k == "clearance")
            && forbidden.is_match(k)
    }) {
        return "access_unknown";
    }
    ""
}
#[derive(Default)]
pub(super) struct Consent {
    pub scope: String,
    owner_ref: String,
    pub items: BTreeMap<String, V>,
    source: V,
    pub grouped: bool,
    groups: BTreeMap<String, V>,
    marks: Keys,
}
impl Consent {
    pub fn read(data: &V, manifest: &str, actor: &Reader, policy: &Policy) -> Result<Self> {
        let mut keys = vec![
            "format",
            "manifest",
            "account",
            "subject",
            "session",
            "stamp",
            "scope",
            "readers",
            "owner_ref",
            "items",
        ];
        if data.get("protection_source").is_some() {
            keys.push("protection_source")
        }
        check(
            exact(data, &keys)
                && matches!(
                    val(&data["format"]),
                    "managed-consent/1" | "managed-consent/2"
                )
                && data["manifest"] == manifest,
            "consent",
        )?;
        check(
            data["stamp"] == actor.stamp
                && data["account"] == actor.account
                && data["subject"] == actor.subject
                && data["session"] == actor.session,
            "binding",
        )?;
        let source = &data["protection_source"];
        check(
            (source.is_null() || source == &spec()["protection_source"])
                && declared(&data["owner_ref"]),
            "consent",
        )?;
        let scope = string(&data["scope"])?;
        check(actor.allowed(policy, scope, "import")?, "access")?;
        let members = if scope.starts_with("session:") {
            Keys::from([actor.session.clone()])
        } else {
            policy.audiences.get(scope).ok_or("readers")?.clone()
        };
        let readers = strings(&data["readers"], usize::MAX, |v| key(val(v)))?
            .into_iter()
            .collect::<Keys>();
        check(readers == members, "readers")?;
        let items = array(&data["items"])?;
        check((1..=100000).contains(&items.len()), "selection")?;
        let mut out = Self {
            scope: scope.into(),
            owner_ref: val(&data["owner_ref"]).into(),
            source: source.clone(),
            grouped: data["format"] == "managed-consent/2",
            ..Default::default()
        };
        for item in items {
            if out.grouped
                && let Some(members) = item.get("members")
            {
                let members = array(members)?;
                check(
                    exact(item, &["old", "custody", "eligibility", "members"])
                        && (1..=100000).contains(&members.len()),
                    "group",
                )?;
                let mark = digest(item);
                for (i, m) in members.iter().enumerate() {
                    check(exact(m, &["id", "sha256"]) && m["id"] != "*", "member")?;
                    let id = string(&m["id"])?;
                    out.groups
                        .insert(id.into(), json!({"digest":mark,"number":i+1}));
                    out.add(
                        merge(m.clone(), pick(item, &["old", "custody", "eligibility"])),
                        actor,
                    )?;
                }
            } else {
                out.add(item.clone(), actor)?
            }
        }
        Ok(out)
    }
    fn add(&mut self, item: V, actor: &Reader) -> Result<()> {
        check(self.items.len() < 100000, "selection")?;
        let custody = item.get("custody").is_some();
        let mut keys = vec!["id", "sha256", "old"];
        for k in ["custody", "attestation", "eligibility"] {
            if item.get(k).is_some() {
                keys.push(k)
            }
        }
        check(
            exact(&item, &keys)
                && short(&item["id"], 256)
                && fingerprint(&item["sha256"])
                && exact(&item["old"], &OLD)
                && OLD
                    .iter()
                    .all(|k| declared(&item["old"][k]) || custody && item["old"][k].is_null()),
            "item",
        )?;
        check(item.get("eligibility").is_none_or(declared), "eligibility")?;
        if custody {
            check(
                self.scope == format!("session:{}", actor.session)
                    && item.get("attestation").is_none()
                    && OLD.iter().any(|k| item["old"][k].is_null())
                    && declared(&item["custody"])
                    && item.get("eligibility").is_some(),
                "custody",
            )?;
        }
        check(
            item.get("attestation")
                .is_none_or(|v| self.scope.starts_with("session:") && declared(v)),
            "attestation",
        )?;
        check(
            self.marks.insert(val(&item["sha256"]).into())
                && self.items.insert(val(&item["id"]).into(), item).is_none(),
            "duplicate",
        )
    }
    pub fn origin(&self, fm: &V) -> Result<V> {
        let id = string(&fm["id"])?;
        let item = self.items.get(id).ok_or("selection")?;
        if protection(fm) == "undeclared" {
            check(
                self.source == spec()["protection_source"],
                "undeclared_protection",
            )?
        }
        let old = &item["old"];
        let mut missing = Vec::new();
        for &k in OLD.iter() {
            let value = &fm[k];
            if value.is_null()
                || value
                    .as_str()
                    .is_some_and(|s| s.trim().is_empty() || placeholder(s.trim()))
            {
                missing.push(k);
                check(
                    item.get("custody").is_none() || old[k].is_null(),
                    "identity_conflict",
                )?;
            } else {
                check(declared(value) && value == &old[k], "identity_conflict")?
            }
        }
        check(
            missing.is_empty()
                || item.get("attestation").is_some()
                || item.get("custody").is_some(),
            "unresolved_owner",
        )?;
        for (k, v) in [("dsh_session_uuid", "session"), ("project", "workspace")] {
            check(fm[k].is_null() || fm[k] == old[v], "identity_conflict")?;
        }
        let mut result = json!({"owner_ref":self.owner_ref,"decision":digest(item),"missing":missing,"attestation":item["attestation"],"eligibility":item["eligibility"],"protection_source":self.source});
        if let Some(g) = self.groups.get(id) {
            result["group"] = g.clone()
        }
        if let Some(c) = item.get("custody") {
            result["custody"] = c.clone()
        }
        Ok(result)
    }
}
