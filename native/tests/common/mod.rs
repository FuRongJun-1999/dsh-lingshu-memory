use serde_json::Value as V;
pub(crate) fn diff(a: &V, b: &V, path: &str) -> Option<String> {
    if a == b {
        return None;
    }
    if let (Some(x), Some(y)) = (a.as_f64(), b.as_f64())
        && x == y
    {
        return None;
    }
    if let (Some(x), Some(y)) = (a.as_object(), b.as_object()) {
        for k in x.keys().chain(y.keys()) {
            if !x.contains_key(k) || !y.contains_key(k) {
                return Some(format!(
                    "{path}.{k} 缺字段（原版 {}，Rust {}）",
                    x.contains_key(k),
                    y.contains_key(k)
                ));
            }
            if let Some(e) = diff(&x[k], &y[k], &format!("{path}.{k}")) {
                return Some(e);
            }
        }
        return None;
    }
    if let (Some(x), Some(y)) = (a.as_array(), b.as_array()) {
        for (i, (left, right)) in x.iter().zip(y).enumerate() {
            if let Some(e) = diff(left, right, &format!("{path}[{i}]")) {
                return Some(e);
            }
        }
        return (x.len() != y.len()).then(|| format!("{path} 长度 {}，Rust {}", x.len(), y.len()));
    }
    let short = |v: &V| v.to_string().chars().take(110).collect::<String>();
    Some(format!("{path} 原版 {}，Rust {}", short(a), short(b)))
}
