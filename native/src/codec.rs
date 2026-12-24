use crate::{Result, check};
use chrono::{DateTime, Datelike, FixedOffset, SecondsFormat};
use serde::{
    Deserialize, Deserializer,
    de::{Error, MapAccess, SeqAccess, Visitor},
};
use serde_json::{Value as V, json};
use sha2::{Digest, Sha256};
use std::fmt;

struct Strict(V);
struct Json;
impl<'de> Deserialize<'de> for Strict {
    /// 功能名：递归接收严格值。适用条件：来自 JSON 解码器。
    /// 子功能：在每一层检查字段。不适用条件：不用于宽松输入。
    fn deserialize<D: Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        d.deserialize_any(Json)
    }
}
impl<'de> Visitor<'de> for Json {
    type Value = Strict;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("无重复字段的 JSON")
    }
    fn visit_unit<E>(self) -> std::result::Result<Strict, E> {
        Ok(Strict(V::Null))
    }
    fn visit_bool<E>(self, b: bool) -> std::result::Result<Strict, E> {
        Ok(Strict(b.into()))
    }
    fn visit_i64<E>(self, n: i64) -> std::result::Result<Strict, E> {
        Ok(Strict(n.into()))
    }
    fn visit_u64<E>(self, n: u64) -> std::result::Result<Strict, E> {
        Ok(Strict(n.into()))
    }
    fn visit_f64<E: Error>(self, n: f64) -> std::result::Result<Strict, E> {
        if n.is_finite() {
            Ok(Strict(n.into()))
        } else {
            Err(E::custom("非有限数字"))
        }
    }
    fn visit_str<E>(self, s: &str) -> std::result::Result<Strict, E> {
        Ok(Strict(s.into()))
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut s: A) -> std::result::Result<Strict, A::Error> {
        let mut items = Vec::new();
        while let Some(Strict(v)) = s.next_element()? {
            items.push(v)
        }
        Ok(Strict(V::Array(items)))
    }
    fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> std::result::Result<Strict, A::Error> {
        let mut out = serde_json::Map::new();
        while let Some((k, Strict(v))) = m.next_entry::<String, Strict>()? {
            if out.insert(k, v).is_some() {
                return Err(A::Error::custom("重复字段"));
            }
        }
        Ok(Strict(V::Object(out)))
    }
}

/// 功能名：读入唯一键的 JSON。适用条件：完整的 UTF-8 字节。
/// 子功能：递归查重并拒绝尾随文本。不适用条件：不检查业务字段。
pub fn strict_json(raw: &[u8]) -> Result<V> {
    serde_json::from_slice::<Strict>(raw)
        .map(|x| x.0)
        .map_err(|_| "json")
}

/// 功能名：按原版字节规则编码。适用条件：已解析的合法值。
/// 子功能：键排序，中文不转义，浮点数保持指数符号与两位指数。不适用条件：不接受任意对象。
pub fn canonical(val: &V) -> String {
    let mut result = String::new();
    encode(val, &mut result);
    result
}
/// 功能名：将规范值追加至输出。适用条件：完整 JSON 值。
/// 子功能：递归组合数组与对象，标量使用标准转义。不适用条件：不格式化阅读文本。
fn encode(v: &V, out: &mut String) {
    match v {
        V::Array(a) => {
            out.push('[');
            for (i, item) in a.iter().enumerate() {
                if i > 0 {
                    out.push(',')
                }
                encode(item, out)
            }
            out.push(']')
        }
        V::Object(m) => {
            out.push('{');
            let mut keys = m.keys().collect::<Vec<_>>();
            keys.sort_unstable();
            for (i, k) in keys.into_iter().enumerate() {
                if i > 0 {
                    out.push(',')
                }
                out.push_str(&serde_json::to_string(k).unwrap());
                out.push(':');
                encode(&m[k], out)
            }
            out.push('}')
        }
        V::Number(n) if n.is_f64() => {
            let f = n.as_f64().unwrap();
            if f != 0.0 && !(1e-4..1e16).contains(&f.abs()) {
                let s = format!("{f:e}");
                let (mantissa, e) = s.split_once('e').unwrap();
                out.push_str(&format!("{mantissa}e{:+03}", e.parse::<i32>().unwrap()));
            } else {
                out.push_str(&format!("{f:?}"))
            }
        }
        _ => out.push_str(&v.to_string()),
    }
}
/// 功能名：计算内容校验值。适用条件：已经确定的字节。
/// 子功能：生成小写十六进制摘要。不适用条件：不验证作者。
pub fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
pub fn digest(v: &V) -> String {
    sha(canonical(v).as_bytes())
}
pub fn genesis(scope: &V) -> String {
    digest(&json!(["lingshu/1", scope]))
}
pub fn string(v: &V) -> Result<&str> {
    v.as_str().ok_or("integrity")
}
pub fn array(v: &V) -> Result<&Vec<V>> {
    v.as_array().ok_or("sequence")
}
pub fn key(k: &str) -> bool {
    (1..=96).contains(&k.len())
        && k.as_bytes()[0].is_ascii_alphanumeric()
        && k.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
}
pub fn text(v: &V, limit: usize) -> bool {
    v.as_str().is_some_and(|s| {
        !s.trim().is_empty()
            && s.chars().count() <= limit
            && !s.bytes().any(|c| c < 32 && !matches!(c, 9 | 10 | 13))
    })
}
pub fn fields(v: &V, names: &[&str]) -> bool {
    v.as_object()
        .is_some_and(|m| m.keys().all(|k| names.contains(&k.as_str())))
}
pub type Time = DateTime<FixedOffset>;
/// 功能名：校验带偏移的时刻。适用条件：规范时间文本。
/// 子功能：检查年份和秒范围。不适用条件：不补全缺失的时区。
pub fn instant(s: &str) -> Result<Time> {
    let t = Time::parse_from_rfc3339(s).map_err(|_| "time")?;
    check(
        (1900..=2199).contains(&t.year()) && t.timestamp_subsec_nanos() < 1_000_000_000,
        "time",
    )?;
    Ok(t)
}
pub fn stamp(t: Time) -> String {
    t.to_rfc3339_opts(
        if t.timestamp_subsec_micros() == 0 {
            SecondsFormat::Secs
        } else {
            SecondsFormat::Micros
        },
        false,
    )
}
pub fn normalized(s: &str) -> Result<String> {
    instant(s).map(stamp)
}

/// 功能名：验证短名称。适用条件：单行、可见并且不带双向排版控制的标识文本。
/// 子功能：按字符数限长，排除不可见占位。不适用条件：正文只应用基础文本规则。
pub fn short(v: &V, max: usize) -> bool {
    static GRAPH: std::sync::LazyLock<regex::Regex> =
        std::sync::LazyLock::new(|| regex::Regex::new(r"[\pL\pN\pP\pS]").unwrap());
    text(v, max)
        && v.as_str().is_some_and(|s| {
            s.trim() == s && GRAPH.is_match(s) && !s.chars().any(|c| {
            c.is_control()
                || matches!(c,'\u{200b}'|'\u{feff}'|'\u{2028}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
        })
        })
}
pub fn exact(v: &V, names: &[&str]) -> bool {
    fields(v, names) && v.as_object().unwrap().len() == names.len()
}
pub fn boolean(v: &V, k: &str, default: bool) -> Result<bool> {
    v.get(k)
        .map(|x| x.as_bool().ok_or("request"))
        .unwrap_or(Ok(default))
}
pub fn day(s: &str) -> Result<chrono::NaiveDate> {
    let d = chrono::NaiveDate::parse_from_str(s, "%Y-%m-%d").map_err(|_| "date")?;
    check(
        s == d.to_string() && (1900..=2199).contains(&d.year()),
        "date",
    )?;
    Ok(d)
}
pub fn id_str(v: &V) -> Result<&str> {
    v.as_str().filter(|x| key(x)).ok_or("identifier")
}
pub fn strings(v: &V, max: usize, valid: impl Fn(&V) -> bool) -> Result<Vec<String>> {
    let a = array(v)?;
    check(
        a.len() <= max
            && a.iter().all(valid)
            && a.iter().collect::<std::collections::HashSet<_>>().len() == a.len(),
        "sequence",
    )?;
    a.iter().map(|s| string(s).map(str::to_string)).collect()
}

pub fn fingerprint(v: &V) -> bool {
    v.as_str().is_some_and(|s| {
        s.len() == 64
            && s.bytes()
                .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
    })
}
pub fn pick(v: &V, keys: &[&str]) -> V {
    V::Object(keys.iter().map(|k| ((*k).into(), v[*k].clone())).collect())
}
pub fn merge(mut first: V, second: V) -> V {
    first
        .as_object_mut()
        .unwrap()
        .extend(second.as_object().unwrap().clone());
    first
}
pub fn val(v: &V) -> &str {
    v.as_str().unwrap_or_default()
}
