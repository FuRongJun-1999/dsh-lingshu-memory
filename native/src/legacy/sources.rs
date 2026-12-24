//! 用路径与行区间摘要比对引用，绝不访问表头指向的外部项目。
use super::*;
#[derive(Clone)]
pub(super) struct Reference {
    status: &'static str,
    precision: &'static str,
    src: bool,
    location: Option<(String, i64, i64)>,
    mark: Option<String>,
}
fn binding(v: &V, label: &str) -> Reference {
    let mut r = Reference {
        status: "not_object",
        precision: "unknown",
        src: false,
        location: None,
        mark: None,
    };
    if !v.is_object() {
        return r;
    }
    r.precision = match v["precise"].as_bool() {
        Some(true) => "exact",
        Some(false) => "approximate",
        _ => "unknown",
    };
    r.src = v.get("src").is_some();
    if !["root", "path", label].iter().all(|k| short(&v[k], 4096)) {
        r.status = "labels";
        return r;
    }
    let path = val(&v["path"]);
    if path.contains(':')
        || path
            .split(['\\', '/'])
            .any(|p| matches!(p, "" | "." | ".."))
    {
        r.status = "relative_path";
        return r;
    }
    let (lo, hi) = (
        v["lineno"].as_i64().unwrap_or(0),
        v["end"].as_i64().unwrap_or(0),
    );
    if lo < 1 || lo > hi {
        r.status = "line_range";
        return r;
    }
    r.location = Some((
        sha(format!("{}\0{path}", val(&v["root"])).as_bytes()),
        lo,
        hi,
    ));
    if !rx!(r"^[0-9a-f]{12}$").is_match(val(&v["hash"])) {
        r.status = "short_mark";
        return r;
    }
    r.mark = Some(val(&v["hash"]).into());
    r.status = "located";
    r
}
pub(super) type Sources = Option<[Option<Reference>; 2]>;
pub(super) fn collect(header: Option<&V>) -> Sources {
    header.map(|h| {
        [
            h.get("doc_ref").map(|v| binding(v, "anchor")),
            h.get("code_ref").map(|v| binding(v, "name")),
        ]
    })
}
fn summary<'a>(rows: impl Iterator<Item = &'a Reference>) -> (V, Keys) {
    let (mut totals, mut precision, mut shape) = (json!({}), json!({}), json!({}));
    let mut locations = BTreeMap::new();
    let mut spans = BTreeMap::new();
    for r in rows {
        inc(&mut shape, r.status);
        inc(&mut precision, r.precision);
        if r.src {
            inc(&mut totals, "src_key");
        }
        let Some(key) = &r.location else {
            continue;
        };
        *locations.entry(key.0.clone()).or_insert(0u64) += 1;
        let (first, n, different) = spans.entry(key).or_insert((None, 0u64, false));
        if let Some(mark) = r.mark.as_deref() {
            if first.is_some_and(|m| m != mark) {
                *different = true;
            }
            first.get_or_insert(mark);
        }
        *n += 1;
    }
    totals = merge(
        totals,
        json!({"references":total(&shape),"locations":locations.len(),"most_at_one_location":locations.values().max().copied().unwrap_or(0),"spans":spans.len(),
        "repeated_spans":spans.values().filter(|s|s.1>1).count(),"different_marks":spans.values().filter(|s|s.2).count(),
        "references_at_different_marks":spans.values().filter(|s|s.2).map(|s|s.1).sum::<u64>()}),
    );
    (
        json!({"totals":totals,"shape":shape,"precision":precision}),
        locations.into_keys().collect(),
    )
}
pub(super) fn report(rows: &[Sources]) -> V {
    let mut files = json!({});
    for r in rows {
        inc(
            &mut files,
            match r {
                None => "bad_header",
                Some([Some(_), Some(_)]) => "both",
                Some([Some(_), None]) => "document",
                Some([None, Some(_)]) => "code",
                _ => "neither",
            },
        );
    }
    let [(docs, a), (code, b)] =
        [0usize, 1].map(|i| summary(rows.iter().flatten().filter_map(|s| s[i].as_ref())));
    let common = a.intersection(&b).count();
    json!({"files":files,"locations":a.len()+b.len()-common,"shared_locations":common,"doc_ref":docs,"code_ref":code})
}
