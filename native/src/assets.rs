//! 有证据的技能清单。提取、转入与重新核验使用相同的字段校验和版本判定。
use crate::{
    Result, check,
    codec::*,
    learning::{self, learn},
    session::bindings,
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
const FORMAT: &str = "lingshu/checklist-1";
fn set(list: &V) -> Keys {
    list.as_array()
        .into_iter()
        .flatten()
        .map(|x| val(x).into())
        .collect()
}
fn recipe(d: &V) -> Result<()> {
    check(
        exact(
            d,
            &["name", "version", "fields", "required", "steps", "boundary"],
        ),
        "recipe",
    )?;
    for k in ["fields", "required", "steps"] {
        check(d[k].is_array(), "sequence")?
    }
    check(
        text(&d["name"], 80) && key(val(&d["version"])) && text(&d["boundary"], 480),
        "recipe",
    )?;
    for (k, n, size) in [("fields", 8, 48), ("required", 8, 48), ("steps", 12, 240)] {
        check(
            strings(&d[k], n, |v| text(v, size)).is_ok_and(|ls| !ls.is_empty()),
            "recipe",
        )?;
    }
    check(set(&d["required"]).is_subset(&set(&d["fields"])), "schema")
}
pub(crate) fn identifier(d: &V) -> String {
    format!("asset-{}", &digest(&json!([d["name"], d["version"]]))[..32])
}
fn approval(d: &V, basis: &V, source: &V) -> String {
    format!(
        "{}.{}",
        identifier(d),
        &digest(&json!([basis, source]))[..24]
    )
}
pub(crate) fn pack(d: &V) -> String {
    canonical(&json!({"format":FORMAT,"recipe":d,"checksum":digest(&json!([FORMAT,d]))}))
}
pub(crate) fn unpack(blob: &V) -> Result<V> {
    check(text(blob, 16000), "recipe")?;
    let data = strict_json(val(blob).as_bytes())?;
    check(
        exact(&data, &["format", "recipe", "checksum"]) && data["format"] == FORMAT,
        "format",
    )?;
    let d = &data["recipe"];
    recipe(d)?;
    check(data["checksum"] == digest(&json!([FORMAT, d])), "checksum")?;
    Ok(d.clone())
}
fn sample_fields(v: &View, s: &V) -> Result<V> {
    let r = v.row(val(&s["training"][0]))?;
    Ok(array(&r.note["trial"]["inputs"])?
        .iter()
        .map(|item| item[0].clone())
        .collect::<Vec<_>>()
        .into())
}
fn replay(v: &View, d: &V, ids: &V) -> Result<V> {
    let required = array(&d["required"])?;
    let mut seen = Keys::new();
    let mut eliminated = Keys::new();
    let mut failures = vec![];
    let mut positive = false;
    for k in array(ids)? {
        let r = v.row(val(k))?;
        check(seen.insert(val(&r.note["source"]).into()), "same_source")?;
        let inputs = array(&r.note["trial"]["inputs"])?;
        check(
            inputs.len() == array(&d["fields"])?.len()
                && inputs
                    .iter()
                    .all(|x| d["fields"].as_array().unwrap().contains(&x[0])),
            "schema",
        )?;
        let off = required
            .iter()
            .filter(|name| learning::input(r, val(name)) == Some(false))
            .collect::<Vec<_>>();
        if r.note["trial"]["passed"] != off.is_empty() {
            failures.push(&r.note["source"])
        } else if off.is_empty() {
            positive = true
        } else if off.len() == 1 {
            eliminated.insert(val(off[0]).into());
        }
    }
    let mut gaps = required
        .iter()
        .map(val)
        .filter(|k| !eliminated.contains(*k))
        .collect::<Vec<_>>();
    if !positive {
        gaps.push("全部条件具备的成功例")
    }
    let status = if !failures.is_empty() {
        "counterexample"
    } else if !gaps.is_empty() {
        "need_cases"
    } else {
        "covered"
    };
    Ok(
        json!({"status":status,"passed":seen.len()-failures.len(),"failures":failures,"missing":gaps}),
    )
}
fn skill<'a>(trials: &'a [V], d: &V) -> Option<&'a V> {
    trials
        .iter()
        .find(|s| s["name"] == d["name"] && s["version"] == d["version"])
}
fn audit(v: &View, d: &V, mode: &str, trials: &[V]) -> Result<V> {
    check(matches!(mode, "local" | "transfer"), "recipe")?;
    let mut report = json!({"status":"need_examples","local":null,"transfer":null,"basis":null,"fingerprint":null});
    if !v.parts.iter().any(|s| s == "library") {
        report["status"] = "unavailable".into();
        return Ok(report);
    }
    let Some(s) = skill(trials, d) else {
        return Ok(report);
    };
    if s["status"] != "candidate" {
        report["status"] = s["status"].clone();
        return Ok(report);
    }
    if set(&d["required"]) != set(&s["conditions"])
        || set(&d["fields"]) != set(&sample_fields(v, s)?)
    {
        report["status"] = "rule_changed".into();
        return Ok(report);
    }
    report["local"] = replay(v, d, &s["held"])?;
    report["transfer"] = if array(&s["transfer_unverified"])?.is_empty() {
        replay(v, d, &s["transfer"])?
    } else {
        json!({"status":"unverified","passed":0,"failures":[],"missing":[]})
    };
    if report["local"]["status"] != "covered"
        || mode == "transfer" && report["transfer"]["status"] != "covered"
    {
        report["status"] = if report["local"]["status"] == "covered" {
            "need_transfer"
        } else {
            "need_check"
        }
        .into();
        return Ok(report);
    }
    let mut proof = vec![];
    for k in ["training", "held", "transfer"] {
        if k == "transfer" && mode != "transfer" {
            continue;
        }
        for id in array(&s[k])? {
            let r = v.row(val(id))?;
            proof.push(json!([id, r.card["revision"], r.note]));
        }
    }
    let basis = digest(&V::Array(proof));
    report["status"] = "review".into();
    report["fingerprint"] =
        digest(&json!([v.head, bindings(&v.parts), mode, pack(d), basis])).into();
    report["basis"] = basis.into();
    Ok(report)
}
fn stored(n: &V) -> Result<(V, V, V)> {
    let data = strict_json(val(&n["body"]).as_bytes())?;
    check(exact(&data, &["recipe", "basis", "mode"]), "format")?;
    let d = unpack(&data["recipe"])?;
    let basis = &data["basis"];
    check(
        key(val(basis))
            && (n["id"] == identifier(&d) || n["id"] == approval(&d, basis, &n["source"]))
            && d["name"] == n["event"]
            && matches!(val(&data["mode"]), "local" | "transfer"),
        "recipe",
    )?;
    Ok((d, data["mode"].clone(), basis.clone()))
}
fn open(v: &View, r: &Row, trials: &[V]) -> Result<V> {
    let mut out = json!({"id":r.id(),"previous":r.card["prior"],"name":r.note["event"],"version":"","mode":"","status":"invalid","recipe":null,"audit":null});
    let Ok((d, mode, basis)) = stored(&r.note) else {
        return Ok(out);
    };
    out["version"] = d["version"].clone();
    out["mode"] = mode.clone();
    out["status"] = if r.card["archived"] == true {
        json!("archived")
    } else {
        r.card["state"].clone()
    };
    if r.active() {
        let report = audit(v, &d, val(&mode), trials)?;
        out["status"] = if report["status"] == "review" && report["basis"] == basis {
            "ready"
        } else {
            "recheck"
        }
        .into();
        out["audit"] = report
    }
    out["recipe"] = d;
    Ok(out)
}
fn assets(v: &View) -> impl DoubleEndedIterator<Item = &Row> {
    v.controls
        .iter()
        .filter(|r| r.note["part"] == "library" && r.note["kind"] == "asset")
}
pub(crate) fn pending(v: &View, trials: &[V]) -> Result<Vec<V>> {
    let mut rows = vec![];
    for r in assets(v).rev().filter(|r| r.active()) {
        let s = open(v, r, trials)?;
        if s["status"] != "ready" {
            let mut item = pick(&s, &["id", "name", "version"]);
            item["reason"] = s["audit"].get("status").unwrap_or(&s["status"]).clone();
            rows.push(item)
        }
    }
    Ok(rows)
}
fn placement(v: &View, d: &V, report: &V, mode: &str) -> V {
    if report["status"] != "review" {
        return V::Null;
    }
    let mut out = json!({"action":"unavailable","previous":null,"current_version":null});
    let rows = assets(v)
        .filter(|r| r.note["event"] == d["name"])
        .collect::<Vec<_>>();
    let active = rows.iter().filter(|r| r.live()).collect::<Vec<_>>();
    if active.len() > 1 || active.first().is_some_and(|r| !r.active()) {
        return out;
    }
    let id = identifier(d);
    let used = rows
        .iter()
        .any(|r| r.id() == id || r.id().starts_with(&format!("{id}.")));
    let Some(cur) = active.first() else {
        out["action"] = if used { "past_version" } else { "create" }.into();
        return out;
    };
    let Ok((old, prior, basis)) = stored(&cur.note) else {
        return out;
    };
    out["action"] = if old["version"] != d["version"] {
        if used { "past_version" } else { "replace" }
    } else if old != *d || prior != mode {
        "new_version_required"
    } else if basis != report["basis"] {
        "renew"
    } else {
        "already_saved"
    }
    .into();
    out["previous"] = cur.id().into();
    out["current_version"] = old["version"].clone();
    out
}
fn pin(t: &Task, recipe: &V, trials: &[V]) -> Result<Outcome> {
    let (a, v) = (t.args, t.view);
    let mode = val(&a["mode"]);
    let report = audit(v, recipe, mode, trials)?;
    check(
        report["status"] == "review" && report["fingerprint"] == a["fingerprint"],
        "unreviewed",
    )?;
    let plan = placement(v, recipe, &report, mode);
    let prior = &a["previous"];
    check(
        plan["action"] != "unavailable" && plan["previous"] == *prior,
        "stale_target",
    )?;
    check(
        matches!(val(&plan["action"]), "create" | "replace" | "renew"),
        "new_version_required",
    )?;
    let data = canonical(&json!({"recipe":pack(recipe),"mode":mode,"basis":report["basis"]}));
    let (source, id) = if plan["action"] == "renew" {
        (
            v.head.clone(),
            approval(recipe, &report["basis"], &json!(v.head)),
        )
    } else {
        let id = identifier(recipe);
        (id.clone(), id)
    };
    Ok(Outcome::Write(vec![
        json!({"op":if prior.is_null(){"add"}else{"change"},"target":prior,
        "note":{"id":id,"part":"library","kind":"asset","title":recipe["name"],"body":data,"event":recipe["name"],"occurred":stamp(t.now),"source":source,"role":"control","complete":false}}),
    ]))
}
pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let (a, v) = (t.args, t.view);
    let trials = learn(v);
    let selected = || -> Result<V> {
        check(key(val(&a["id"])), "target")?;
        let r = assets(v)
            .find(|r| r.id() == val(&a["id"]))
            .ok_or("missing_target")?;
        open(v, r, &trials)
    };
    let (d, mode) = match t.action {
        "catalog" => {
            t.fields(&[], &[])?;
            let rows = assets(v)
                .rev()
                .map(|r| open(v, r, &trials))
                .collect::<Result<Vec<_>>>()?;
            return Ok(Outcome::Read(json!({"assets":rows})));
        }
        "extract_skill" => {
            t.fields(&["name", "version", "steps", "boundary"], &[])?;
            check(a["steps"].is_array(), "sequence")?;
            let s = skill(&trials, a)
                .filter(|s| s["status"] == "candidate")
                .ok_or("need_check")?;
            let d = merge(
                a.clone(),
                json!({"fields":sample_fields(v,s)?,"required":s["conditions"]}),
            );
            recipe(&d)?;
            (d, json!("local"))
        }
        "review_transfer" => {
            t.fields(&["package"], &[])?;
            (unpack(&a["package"])?, json!("transfer"))
        }
        "reevaluate_skill" => {
            t.fields(&["id"], &[])?;
            let s = selected()?;
            check(s["status"] == "recheck", "recheck")?;
            (s["recipe"].clone(), s["mode"].clone())
        }
        "pin_skill" => {
            t.fields(
                &["package", "mode", "fingerprint", "previous", "token"],
                &[],
            )?;
            return pin(t, &unpack(&a["package"])?, &trials);
        }
        "export_skill" | "use_skill" => {
            if t.action == "export_skill" {
                t.fields(&["id"], &[])?
            } else {
                t.fields(&["id", "version", "values"], &[])?
            }
            let s = selected()?;
            check(s["status"] == "ready", "recheck")?;
            let d = &s["recipe"];
            if t.action == "export_skill" {
                return Ok(Outcome::Read(json!({"package":pack(d)})));
            }
            check(a["version"] == d["version"], "version")?;
            let result = learning::evaluate(&d["fields"], &d["required"], &a["values"])?;
            let steps = if result["status"] == "conditions_met" {
                d["steps"].clone()
            } else {
                json!([])
            };
            return Ok(Outcome::Read(merge(
                result,
                json!({"steps":steps,"boundary":d["boundary"],"executed":false}),
            )));
        }
        _ => return Err("action"),
    };
    let report = audit(v, &d, val(&mode), &trials)?;
    let plan = placement(v, &d, &report, val(&mode));
    Ok(Outcome::Read(
        json!({"package":pack(&d),"mode":mode,"audit":report,"placement":plan}),
    ))
}
