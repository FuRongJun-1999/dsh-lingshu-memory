//! 旧字段词表与保护状态只用于篡改检查、统计和拒绝，不赋予读取权限。
use super::*;
pub(super) fn spec() -> &'static V {
    static RULES: LazyLock<V> = LazyLock::new(|| {
        strict_json(include_bytes!("../../assets/legacy.json")).expect("旧件词表无效")
    });
    &RULES
}
pub(super) fn listed(key: &str, word: &str) -> bool {
    spec()[key]
        .as_array()
        .is_some_and(|a| a.iter().any(|s| s == word))
}
pub(super) fn active(layer: &str) -> bool {
    listed("active", layer)
}
pub(super) fn identity(layer: &str) -> bool {
    listed("identity", layer)
}
pub(super) fn retained(layer: &str) -> bool {
    listed("archives", layer) || layer == "self_backup"
}
pub(super) fn recognized() -> &'static BTreeMap<&'static str, &'static str> {
    static MAP: LazyLock<BTreeMap<&str, &str>> = LazyLock::new(|| {
        spec()["groups"]
            .as_array()
            .unwrap()
            .iter()
            .flat_map(|pair| {
                val(&pair[1])
                    .split_whitespace()
                    .map(move |s| (s, val(&pair[0])))
            })
            .collect()
    });
    &MAP
}
pub(super) const EVOLUTION: &str = "_evolution/ledger.md";
pub(super) fn node_layer(name: &str) -> Option<&str> {
    let (first, _) = name.split_once('/')?;
    if active(first) || identity(first) || listed("archives", first) {
        Some(first)
    } else if rx!(r"^self\.bak\.\d{8}-\d{6}$").is_match(first) {
        Some("self_backup")
    } else {
        None
    }
}
pub(super) fn temporary(name: &str) -> bool {
    rx!(r"(?i)\.md\.tmp(?:[._-]|$)").is_match(name.rsplit('/').next().unwrap_or_default())
}
pub fn category(name: &str) -> &str {
    if name.to_lowercase().ends_with(".md") {
        return node_layer(name).unwrap_or("other_markdown");
    }
    if let Some(v) = spec()["logs"].get(name) {
        return val(v);
    }
    match name.split_once('/').map(|x| x.0) {
        Some("_audit_archive") => "audit_archive",
        Some("_crypto_archive") => "crypto_archive",
        _ if name.ends_with(".jsonl") => "other_log",
        _ => "other_file",
    }
}
pub(super) fn disposition(layer: &str) -> &'static str {
    if active(layer) {
        "candidate_defer"
    } else if identity(layer) {
        "identity_defer"
    } else if retained(layer) {
        "retain_history"
    } else if matches!(layer, "audit_archive" | "crypto_archive")
        || spec()["logs"]
            .as_object()
            .unwrap()
            .values()
            .any(|s| s == layer)
    {
        "retain_evidence"
    } else {
        "unclassified_defer"
    }
}
pub fn classify<'a>(layer: &'a str, name: &str, size: usize) -> (&'a str, &'static str) {
    if !matches!(layer, "other_file" | "other_log" | "other_markdown") {
        return (layer, disposition(layer));
    }
    if name == EVOLUTION {
        return ("evolution", "retain_evidence");
    }
    let std = rx!(r"\.[0-9]{1,16}\.jsonl$").replace(name, ".jsonl");
    if listed("identity_files", &std) {
        ("identity_material", "identity_material_defer")
    } else if size == 0 && name.ends_with(".lock") {
        ("empty_lock", "runtime_hold")
    } else if ["_keys.json", "_tokens.json", "master.key"]
        .iter()
        .any(|k| name == *k || name.strip_prefix(k).is_some_and(|s| s.starts_with('.')))
    {
        ("key_material", "credential_hold")
    } else if listed("indexes", name) {
        ("lookup_index", "derived_hold")
    } else if listed("hot", name) {
        ("hot_index", "derived_hold")
    } else if listed("control", name) {
        ("control", "configuration_defer")
    } else if listed("auxiliary", &std)
        || matches!(
            std.as_ref(),
            "_access.log" | "hippocampus/inbox.jsonl" | "hippocampus/decisions.jsonl"
        )
    {
        ("auxiliary_log", "auxiliary_defer")
    } else if layer == "other_log"
        && name
            .rsplit_once('/')
            .is_some_and(|(parents, _)| parents.split('/').any(|s| s == "sessions"))
    {
        ("possible_session", "session_review")
    } else if layer == "other_file" && temporary(name) {
        ("possible_partial", "companion_defer")
    } else if name.starts_with("_index.json.") {
        ("index_companion", "companion_defer")
    } else {
        (layer, disposition(layer))
    }
}
pub fn protection(fm: &V) -> &'static str {
    if identity(val(&fm["layer"])) || fm["self_state"] == true {
        return "identity";
    }
    if fm["protected"] == true || fm["immutable"] == true {
        return "explicit";
    }
    if ["protected", "immutable", "self_state"]
        .iter()
        .any(|k| fm.get(k).is_some_and(|v| !v.is_boolean()))
    {
        return "uncertain";
    }
    let score = fm
        .get("importance")
        .map_or(0., |v| v.as_f64().unwrap_or(-1.));
    let src = &fm["importance_source"];
    if !(0.0..=1.).contains(&score)
        || !src.is_null()
            && !matches!(
                val(src),
                "heuristic" | "hint" | "recalc" | "recalc_rollback"
            )
        || src == "recalc" && score >= 0.7
    {
        return "uncertain";
    }
    if score >= 0.7 && (src.is_null() || src == "hint" && truth(&fm["importance_confirmed_by"])) {
        return "score";
    }
    if truth(&fm["protection_reason"]) {
        "uncertain"
    } else if fm.get("protected").is_some() {
        "clear"
    } else {
        "undeclared"
    }
}
fn flag(fm: &V, k: &str) -> String {
    let label = match fm.get(k) {
        None => "missing",
        Some(V::Null) => "null",
        Some(V::Bool(true)) if k == "protected" => "true",
        Some(V::Bool(false)) if k == "protected" => "false",
        Some(V::String(s))
            if k == "sensitivity"
                && matches!(s.as_str(), "public" | "internal" | "private" | "secret") =>
        {
            s
        }
        _ => "invalid",
    };
    format!("{k}_{label}")
}
fn partial(raw: &[u8]) -> (V, V, V) {
    let (mut stats, mut flags) = (json!({"header_defer":1}), json!({}));
    if let Ok(pairs) = lines(raw) {
        for (k, s) in pairs {
            match strict_json(s.as_bytes()) {
                Ok(v) if matches!(k.as_str(), "sensitivity" | "protected") => {
                    inc(&mut flags, &format!("partial_{}", flag(&json!({&k:v}), &k)))
                }
                Err(_)
                    if rx!(r#"(?:^|[\s:,\[])(?:NaN|-?Infinity)(?:[\s,\]}]|$)"#).is_match(&s)
                        || rx!(r"[-+]?\d+(?:\.\d+)?[eE]\+?[0-9]{3,}")
                            .find_iter(&s)
                            .any(|m| m.as_str().parse::<f64>().is_ok_and(|n| !n.is_finite())) =>
                {
                    stats["nonfinite_defer"] = 1.into()
                }
                _ => {}
            }
        }
    }
    (stats, json!({}), flags)
}
pub fn inspect_header(raw: &[u8], layer: &str) -> (V, V, V) {
    let Ok(fm) = parse_header(raw) else {
        return partial(raw);
    };
    let mut stats = json!({"header_ok":1});
    let mut known = json!({});
    let mut flags = json!({});
    let mut unknown = 0;
    for k in fm.as_object().unwrap().keys() {
        if recognized().contains_key(k.as_str()) {
            inc(&mut known, k)
        } else {
            unknown += 1
        }
    }
    if unknown > 0 {
        stats["unknown_field_defer"] = 1.into();
        stats["unknown_fields"] = unknown.into();
    }
    if !nonblank(&fm["id"]) {
        inc(&mut stats, "missing_id")
    }
    if (active(layer) || identity(layer)) && fm["layer"] != layer {
        inc(&mut stats, "layer_review");
    }
    inc(&mut flags, &format!("protection_{}", protection(&fm)));
    for k in ["sensitivity", "protected"] {
        inc(&mut flags, &flag(&fm, k))
    }
    for k in ["tenant", "actor", "owner", "session", "dsh_session_uuid"] {
        inc(
            &mut flags,
            &format!(
                "{k}_{}",
                if nonblank(&fm[k]) {
                    "present"
                } else {
                    "absent"
                }
            ),
        )
    }
    (stats, known, flags)
}
