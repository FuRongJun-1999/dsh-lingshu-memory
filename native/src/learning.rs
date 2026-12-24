//! 用带来源的布尔试验复核方法，训练、独立验证和迁移验证严格分组。
use crate::{
    Result, check,
    codec::*,
    view::{Row, View},
};
use serde_json::{Value as V, json};
use std::collections::{BTreeMap, HashSet};

/// 功能名：归纳可验证的条件规则。适用条件：当前版本的日记试验。
/// 子功能：按方法与版本分组，先学习再复核。不适用条件：不把候选方法当成执行授权。
pub fn learn(view: &View) -> Vec<V> {
    let mut roots = BTreeMap::<&str, HashSet<(&str, &str, &str)>>::new();
    let mut groups = BTreeMap::<(&str, &str), Vec<&Row>>::new();
    for row in view.rows.iter().filter(|r| !r.note["trial"].is_null()) {
        let t = &row.note["trial"];
        roots.entry(val(&row.note["source"])).or_default().insert((
            val(&t["method"]),
            val(&t["version"]),
            val(&t["split"]),
        ));
        if !row.live() {
            continue;
        }
        groups
            .entry((
                t["method"].as_str().unwrap(),
                t["version"].as_str().unwrap(),
            ))
            .or_default()
            .push(row);
    }
    let independent = |r: &Row| roots[val(&r.note["source"])].len() == 1;
    groups
        .into_iter()
        .map(|((name, version), group)| assess(name, version, &group, independent))
        .collect()
}
pub(crate) fn input(r: &Row, k: &str) -> Option<bool> {
    r.note["trial"]["inputs"]
        .as_array()?
        .iter()
        .find(|item| item[0] == k)?[1]
        .as_bool()
}
fn keys<'a>(rows: &[&'a Row]) -> Vec<&'a str> {
    rows.iter().map(|r| r.id()).collect()
}
/// 功能名：复核一组试验。适用条件：同一方法、版本和固定的分组。
/// 子功能：穷举非空合取，检查反例、歧义、覆盖缺口与迁移失败。不适用条件：不利用迁移数据挑选规则。
fn assess(name: &str, version: &str, group: &[&Row], independent: impl Fn(&Row) -> bool) -> V {
    let split = |s: &str| {
        group
            .iter()
            .copied()
            .filter(|r| r.note["trial"]["split"] == s)
            .collect::<Vec<_>>()
    };
    let (train, held, extra) = (split("learn"), split("check"), split("transfer"));
    let mut out = json!({"name":name,"version":version,"status":"need_examples","training":keys(&train),"held":keys(&held),"transfer":keys(&extra),"failures":[],"gaps":[],"transfer_hits":0,"transfer_unverified":[],"alternatives":[],"reduction_bits":null,"probe":null,"conditions":[],"split_results":[]});
    let mut sources = HashSet::new();
    if train.iter().chain(&held).any(|r| !r.readable()) {
        out["status"] = "disputed".into();
        return out;
    }
    if train.iter().chain(&held).any(|r| {
        r.note["paths"] != json!([]) || !independent(r) || !sources.insert(&r.note["source"])
    }) {
        out["status"] = "same_source".into();
        return out;
    }
    if train.is_empty() {
        return out;
    }
    let names: Vec<_> = train[0].note["trial"]["inputs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v[0].as_str().unwrap())
        .collect();
    let valid = |r: &Row| {
        r.note["trial"]["inputs"].as_array().unwrap().len() == names.len()
            && names.iter().all(|k| input(r, k).is_some())
    };
    if train.iter().chain(&held).any(|r| !valid(r)) {
        out["status"] = "schema".into();
        return out;
    }
    let mask = |r: &Row| {
        names.iter().enumerate().fold(0usize, |acc, (i, k)| {
            acc | (usize::from(input(r, k) == Some(true)) << i)
        })
    };
    let result = |r: &Row| r.note["trial"]["passed"] == true;
    let ok = |r: &Row, rule: usize| ((mask(r) & rule) == rule) == result(r);
    let n = 1usize << names.len();
    let mut rules = (1..n).collect::<Vec<_>>();
    rules.sort_by_key(|m| m.count_ones());
    let mut counts = vec![rules.len()];
    for row in &train {
        rules.retain(|&m| ok(row, m));
        counts.push(rules.len())
    }
    out["alternatives"] = json!(counts);
    if rules.is_empty() {
        out["status"] = "counterexample".into();
        let mut first = BTreeMap::new();
        for &r in &train {
            let prev = *first.entry(mask(r)).or_insert(r);
            if result(prev) != result(r) {
                out["split_results"] = json!([prev.id(), r.id()]);
                break;
            }
        }
        return out;
    }
    out["reduction_bits"] =
        json!((((n - 1) as f64 / rules.len() as f64).log2() * 1e6).round_ties_even() / 1e6);
    if rules.len() > 1 {
        let hits = |m: usize| rules.iter().filter(|&&x| x & m == x).count();
        let probe = (0..n)
            .min_by_key(|&m| ((2 * hits(m)).abs_diff(rules.len()), m.count_ones(), m))
            .unwrap();
        out["probe"] = json!({"conditions":names.iter().enumerate().map(|(i,k)|(k,(1<<i)&probe!=0)).collect::<Vec<_>>(),"predict_success":hits(probe),"predict_failure":rules.len()-hits(probe)});
    }
    if train.iter().all(|r| result(r) == result(train[0])) {
        return out;
    }
    let rule = rules[0];
    if rules
        .get(1)
        .is_some_and(|r| r.count_ones() == rule.count_ones())
    {
        out["status"] = "ambiguous".into();
        return out;
    }
    let mut cond = vec![];
    let mut gaps = vec![];
    for (i, &k) in names.iter().enumerate() {
        if rule & (1 << i) != 0 {
            cond.push(k);
            if !held.iter().any(|r| !result(r) && rule & !mask(r) == 1 << i) {
                gaps.push(k)
            }
        }
    }
    if !held.iter().any(|r| result(r)) {
        gaps.push("全部条件具备的成功例")
    }
    let bad = held
        .iter()
        .filter(|r| !ok(r, rule))
        .map(|r| r.id())
        .collect::<Vec<_>>();
    out["conditions"] = json!(cond);
    out["gaps"] = json!(gaps);
    out["failures"] = json!(bad);
    if !bad.is_empty() {
        out["status"] = "failed_check".into();
        return out;
    }
    if !gaps.is_empty() {
        out["status"] = "need_check".into();
        return out;
    }
    let (usable, unverified): (Vec<_>, Vec<_>) = extra.iter().copied().partition(|r| {
        valid(r)
            && independent(r)
            && r.readable()
            && r.note["paths"] == json!([])
            && extra
                .iter()
                .filter(|x| x.note["source"] == r.note["source"])
                .count()
                == 1
    });
    let errors = usable
        .iter()
        .filter(|r| !ok(r, rule))
        .map(|r| r.id())
        .collect::<Vec<_>>();
    out["status"] = "candidate".into();
    out["transfer_unverified"] = json!(keys(&unverified));
    out["transfer_hits"] = json!(usable.len() - errors.len());
    out["failures"] = json!(errors);
    out
}

pub(crate) fn evaluate(fields: &V, required: &V, values: &V) -> Result<V> {
    let fields = array(fields)?;
    check(
        values.as_object().is_some_and(|m| {
            m.iter().all(|(k, v)| {
                fields.iter().any(|f| f == k.as_str()) && (v.is_boolean() || v.is_null())
            })
        }),
        "inputs",
    )?;
    let required = array(required)?;
    let missing = required
        .iter()
        .filter(|k| values[val(k)] == false)
        .collect::<Vec<_>>();
    let unclear = required
        .iter()
        .filter(|k| values[val(k)].is_null())
        .collect::<Vec<_>>();
    let status = if !missing.is_empty() {
        "missing"
    } else if !unclear.is_empty() {
        "unknown"
    } else {
        "conditions_met"
    };
    Ok(json!({"status":status,"missing":missing,"unknown":unclear}))
}
/// 功能名：核对候选方法的适用条件。适用条件：查询当下的原版本。
/// 子功能：保留明确缺失和未确定的区别。不适用条件：不运行清单中的文字。
pub(crate) fn inspect(v: &View, a: &V) -> Result<V> {
    let item = learn(v)
        .into_iter()
        .find(|s| s["name"] == a["name"] && s["version"] == a["version"])
        .ok_or("unknown_method")?;
    if item["status"] != "candidate" {
        return Ok(json!({"status":"review","gaps":[]}));
    }
    let r = evaluate(&item["conditions"], &item["conditions"], &a["values"])?;
    Ok(
        json!({"status":r["status"],"gaps":if r["status"]=="missing"{&r["missing"]}else{&r["unknown"]}}),
    )
}
