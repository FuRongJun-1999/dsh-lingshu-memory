//! 审批单的主体与现行授权逐项匹配，来源字段本身不授予目标权限。
use super::*;
use crate::access::{self, Policy};

pub(super) static OLD: LazyLock<Vec<&'static str>> = LazyLock::new(|| {
    spec()["routes"]["verified_binding_only"]
        .as_array()
        .unwrap()
        .iter()
        .map(val)
        .collect()
});
pub(super) fn routes() -> &'static BTreeMap<&'static str, &'static str> {
    static ROUTES: LazyLock<BTreeMap<&str, &str>> = LazyLock::new(|| {
        let mut map = BTreeMap::new();
        for (k, values) in spec()["routes"].as_object().unwrap() {
            for v in values.as_array().unwrap() {
                assert!(
                    recognized().contains_key(val(v)) && map.insert(val(v), k.as_str()).is_none()
                );
            }
        }
        map
    });
    &ROUTES
}
pub(super) fn session_status(fm: Option<&V>) -> &'static str {
    let Some(fm) = fm else {
        return "unreadable";
    };
    match fm.get("session") {
        None => "missing",
        Some(V::Null) => "null",
        Some(v) if v == "unattributed" => "unattributed",
        Some(v) if v == "unassigned" => "unassigned",
        Some(v) if v == "*" => "wildcard",
        Some(v) if short(v, 256) => "declared",
        _ => "invalid",
    }
}
pub(super) fn identifier(fm: Option<&V>) -> Option<&str> {
    fm.map(|f| &f["id"])
        .filter(|v| short(v, 256))
        .and_then(V::as_str)
}
pub(super) fn sidecar(name: &str, raw: &[u8]) -> (Option<String>, bool) {
    let first = raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw);
    if !first.starts_with(b"---\n") && !first.starts_with(b"---\r\n") {
        return (None, fields::temporary(name));
    }
    let id = identifier(parse_header(raw).ok().as_ref()).map(String::from);
    let missing = id.is_none();
    (id, missing)
}
pub(super) fn metadata(fm: &V, witnessed: bool) -> Result<Vec<String>> {
    let extra = fm
        .as_object()
        .ok_or("header")?
        .keys()
        .map(String::as_str)
        .filter(|k| !routes().contains_key(k))
        .collect::<BTreeSet<_>>();
    check(
        extra.is_empty() || witnessed && extra == BTreeSet::from(["writer", "harness"]),
        "unmapped",
    )?;
    let context = canonical(&json!([
        fm["condition_space"],
        fm["non_applicable_conditions"]
    ]));
    check(
        !["骨架锚点", "待填充", "骨架节点"]
            .iter()
            .any(|m| context.contains(m)),
        "conditions",
    )?;
    check(
        fm["role"].is_null() || matches!(val(&fm["role"]), "user" | "assistant"),
        "role",
    )?;
    check(fm["lifecycle_state"] == "active", "state")?;
    check(fm.get("modality").is_none_or(|v| v == "text"), "modality")?;
    check(fm.get("access_count").is_none_or(V::is_u64), "access_count")?;
    check(
        fm.get("evidence_count").is_none_or(|v| v == 0),
        "evidence_count",
    )?;
    check(fm.get("merge_count").is_none_or(|v| v == 0), "merge")?;
    check(
        !truth(&fm["untrusted_markers"]) && fm.get("untrusted").is_none_or(|v| v == false),
        "trust",
    )?;
    check(
        fm.get("confidence")
            .is_none_or(|v| v.as_f64().is_some_and(|n| (0.0..=1.).contains(&n))),
        "confidence",
    )?;
    for k in ["verification_state", "verification_basis"] {
        check(fm.get(k).is_none_or(|v| short(v, 256)), "verification")?;
    }
    check(
        fm.get("verification_state")
            .is_none_or(|v| matches!(val(v), "verified" | "unverified" | "unknown")),
        "verification",
    )?;
    let mut tags = Vec::new();
    for k in ["tags", "aliases"] {
        if let Some(v) = fm.get(k) {
            if k == "aliases" && !truth(v) {
                continue;
            }
            for tag in v.as_array().ok_or("tags")? {
                check(
                    short(tag, 48) && tags.len() < 20 && !tags.iter().any(|s| s == val(tag)),
                    "tags",
                )?;
                tags.push(val(tag).to_owned());
            }
        }
    }
    Ok(tags)
}
pub(super) struct Approval {
    pub manifest: String,
    pub binding: V,
    pub readers: Keys,
    pub items: BTreeMap<String, String>,
}
impl Approval {
    pub fn read(data: &V, manifest: &str, limit: usize) -> Result<Self> {
        check(
            exact(
                data,
                &[
                    "format",
                    "manifest",
                    "binding",
                    "purpose",
                    "time_unit",
                    "items",
                ],
            ) && data["format"] == "legacy-approval/1"
                && data["manifest"] == manifest
                && data["purpose"] == "reference_only"
                && data["time_unit"] == "unix-seconds-utc",
            "approval",
        )?;
        let b = &data["binding"];
        let required = [
            "old", "account", "subject", "session", "scope", "readers", "stamp",
        ];
        check(
            exact(b, &required)
                || exact(
                    b,
                    &[
                        "old",
                        "account",
                        "subject",
                        "session",
                        "scope",
                        "readers",
                        "stamp",
                        "protection_source",
                    ],
                ),
            "binding",
        )?;
        check(
            exact(&b["old"], &OLD) && OLD.iter().all(|k| short(&b["old"][k], 256)),
            "old_identity",
        )?;
        check(
            ["account", "subject", "session"]
                .iter()
                .all(|k| key(val(&b[k])))
                && fingerprint(&b["stamp"]),
            "identity",
        )?;
        let readers: Keys = strings(&b["readers"], usize::MAX, |s| key(val(s)))?
            .into_iter()
            .collect();
        check(readers.contains(val(&b["session"])), "readers")?;
        check(
            b["protection_source"].is_null()
                || b["protection_source"] == spec()["protection_source"],
            "protection_policy",
        )?;
        check(
            access::named(val(&b["scope"]), &["self", "shared", "project"]),
            "scope",
        )?;
        let rows = data["items"].as_array().ok_or("approval")?;
        check(!rows.is_empty(), "approval")?;
        check(rows.len() <= limit, "approval_capacity")?;
        let (mut items, mut marks) = (BTreeMap::new(), Keys::new());
        for v in rows {
            check(
                exact(v, &["id", "sha256"]) && short(&v["id"], 256) && fingerprint(&v["sha256"]),
                "approval",
            )?;
            check(
                marks.insert(val(&v["sha256"]).into())
                    && items
                        .insert(val(&v["id"]).into(), val(&v["sha256"]).into())
                        .is_none(),
                "duplicate",
            )?;
        }
        Ok(Self {
            manifest: manifest.into(),
            binding: b.clone(),
            readers,
            items,
        })
    }
    pub fn review(&self, layer: &str, fm: &V, p: &Policy) -> Result<()> {
        check(fm.is_object(), "header")?;
        let level = val(&fm["sensitivity"]);
        check(level != "secret", "secret_hold")?;
        check(
            !identity(layer) && !identity(val(&fm["layer"])),
            "manual_identity",
        )?;
        check(active(layer) && fm["layer"] == layer, "layer_defer")?;
        let b = &self.binding;
        let state = protection(fm);
        check(
            state == "clear"
                || state == "undeclared" && b["protection_source"] == spec()["protection_source"],
            "protection_defer",
        )?;
        check(
            fm.get("untrusted").is_none_or(|v| v == false) && !truth(&fm["untrusted_markers"]),
            "untrusted_defer",
        )?;
        check(
            matches!(level, "public" | "internal" | "private"),
            "classification_defer",
        )?;
        check(p.issued, "binding_defer")?;
        check(
            session_status(Some(fm)) == "declared" && OLD.iter().all(|k| fm[k] == b["old"][k]),
            "old_identity_defer",
        )?;
        check(
            b["stamp"] == p.stamp
                && b["account"] == p.account
                && p.sessions
                    .get(val(&b["session"]))
                    .is_some_and(|s| b["subject"] == *s),
            "access_defer",
        )?;
        let scope = val(&b["scope"]);
        let own = scope.starts_with("self:");
        check(
            (level != "private" || own)
                && (level != "internal" || scope != "public")
                && (!own || scope == format!("self:{}", val(&b["subject"]))),
            "scope_defer",
        )?;
        check(
            p.audiences.get(scope) == Some(&self.readers),
            "readers_defer",
        )?;
        if own {
            check(
                self.readers.iter().all(|s| {
                    p.sessions
                        .get(s)
                        .is_some_and(|owner| b["subject"] == *owner)
                }),
                "readers_defer",
            )?;
        } else {
            check(
                p.ceilings.get(scope) == Some(&self.readers),
                "readers_defer",
            )?;
        }
        let old = identifier(Some(fm)).ok_or("id_defer")?;
        let rid = record_id(val(&b["old"]["tenant"]), old)?;
        check(
            !p.withdrawn
                .get(scope)
                .is_some_and(|denied| denied.contains(old) || denied.contains(&rid)),
            "withdrawn",
        )
    }
}
