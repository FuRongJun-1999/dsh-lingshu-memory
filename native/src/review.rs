//! 独立凭据与记录绑定。只向显式请求返回复核结果。
use crate::{
    Result, check,
    codec::*,
    verification,
    view::{Keys, Row, View},
};
use serde_json::{Value as V, json};

pub type Resolver<'a> = dyn FnMut(&V) -> Result<V> + Send + 'a;

pub fn subject(v: &View, r: &Row) -> V {
    let edition = json!({"note":r.note,"known":r.learned,"revision":r.card["revision"],"predecessor":r.card["prior"],"state":r.card["state"],"archived":r.card["archived"],"utterance":r.utterance,"override_of":r.card["override_of"],"subject":r.card["subject"]});
    json!({"scope":v.scope,"event":r.note["event"],"ident":r.id(),"revision":r.card["revision"],"source":r.note["source"],"content_sha":sha(val(&r.note["body"]).as_bytes()),"edition_sha":digest(&edition),"known":r.learned})
}

pub fn subjects(v: &View, ids: &[String], event: &str) -> Result<V> {
    check(text(&json!(event), 96), "scope")?;
    let ready = v.event_ids(event);
    let mut out = json!({});
    for id in ids {
        check(ready.contains(id), "not_readable")?;
        out[id] = subject(v, v.row(id)?)
    }
    Ok(out)
}

/// 功能名：核验指定版原件的凭据。适用条件：宿主提供独立复核人和凭据时钟。
/// 子功能：依次校验版本、授权用途、自证、时序、方法和凭据状态。不适用条件：不把通过复核当成执行许可。
pub fn verdict(target: &V, receipt: &V, now: Time, purpose: &str) -> &'static str {
    if receipt.is_null() {
        return "missing";
    }
    let bound = &receipt["subject"];
    if bound != target || !bound["revision"].is_u64() {
        return "mismatch";
    }
    if !["author", "verifier", "method"]
        .iter()
        .all(|k| key(val(&receipt[*k])))
    {
        return "invalid";
    }
    let id = val(&receipt["verifier"]);
    if [val(&receipt["author"]), val(&target["source"])]
        .iter()
        .any(|n| id.eq_ignore_ascii_case(n))
    {
        return "self_review";
    }
    if !matches!(purpose, "recall" | "restore")
        || !(receipt["purpose"] == purpose || receipt["purpose"] == "full")
    {
        return "purpose";
    }
    let [Ok(known), Ok(credential), Ok(verified), Ok(expires)] = [
        &target["known"],
        &receipt["credential_at"],
        &receipt["verified_at"],
        &receipt["expires_at"],
    ]
    .map(|s| instant(val(s))) else {
        return "invalid";
    };
    if !(credential < verified && known <= verified && verified <= now && verified < expires) {
        return "time";
    }
    if now >= expires {
        return "expired";
    }
    if receipt["credential_active"] != true {
        return "inactive";
    }
    if receipt["method_allowed"] != true {
        return "method";
    }
    if bound["revision"] == 0 || val(&bound["content_sha"]).is_empty() {
        return "invalid";
    }
    "verified"
}

pub fn inspect(
    v: &View,
    r: &Row,
    now: Time,
    resolver: Option<&mut Resolver<'_>>,
    requested: bool,
) -> Result<V> {
    let mut out = v.trust(r, now);
    if out["status"] != "offline" {
        return Ok(out);
    }
    let Some(lookup) = resolver else {
        return Ok(out);
    };
    if !requested {
        out["status"] = "idle".into();
        return Ok(out);
    }
    let (_, w) = verification::paths(v, val(&r.note["event"]));
    let mut chain = vec![];
    let mut seen = Keys::new();
    let mut todo = vec![r.id()];
    while let Some(k) = todo.pop() {
        if !seen.insert(k.into()) {
            continue;
        }
        if chain.len() >= 64 {
            out["status"] = "limit".into();
            return Ok(out);
        }
        chain.push(k);
        if let Some(basis) = w.get(k) {
            todo.extend(array(basis)?.iter().rev().map(val))
        }
    }
    out = merge(
        out,
        json!({"checked_at":stamp(now),"total":chain.len(),"passed":[]}),
    );
    for k in chain {
        let bound = subject(v, v.row(k)?);
        let receipt = lookup(&bound);
        let status = receipt
            .as_ref()
            .map_or("unavailable", |x| verdict(&bound, x, now, "recall"));
        if status != "verified" {
            return Ok(merge(out, json!({"status":status,"stopped_at":k})));
        }
        let item = merge(
            pick(
                &receipt?,
                &["verifier", "method", "verified_at", "expires_at"],
            ),
            json!({"id":k}),
        );
        out["passed"].as_array_mut().unwrap().push(item);
    }
    out["status"] = "verified".into();
    Ok(out)
}
