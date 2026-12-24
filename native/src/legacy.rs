//! 只读解析旧资料，保留来源编号和原始字节。
use crate::{Result, check, codec::*, store, view::Keys};
use serde_json::{Value as V, json};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::{Path, PathBuf},
    sync::LazyLock,
};

mod compare;
#[cfg(test)]
pub(crate) use compare::reread;
mod authority;
mod batch;
mod consent;
mod custody;
mod intake;
mod origin;
pub use batch::{Batch, handoff, rollback, status};
pub use custody::{ManagedImport, inspect_managed};
pub use intake::Import;
fn utc() -> Time {
    chrono::Utc::now().fixed_offset()
}
mod evolution;
mod graph;
mod stage;
mod trial;
pub use graph::inspect as inspect_graph;
pub use stage::run as graph_stage;
#[cfg(test)]
pub(crate) use stage::run_with as stage_with;
mod history;
mod sources;
#[cfg(test)]
pub(crate) use history::limited as limited_history;
pub use relations::{inspect_network, network};
mod relations;
pub use history::{History, Trace, scan};
pub use relations::{Network, Shape, shape};
mod partitions;
mod plan;
mod readiness;
pub use plan::Plan;
mod fields;
pub mod frozen;
pub use compare::{compare, preview};
use fields::{active, identity, listed, recognized, spec};
pub use fields::{category, classify, inspect_header, protection};
use frozen::{CHUNK, CopySpec, Member};

fn nonblank(v: &V) -> bool {
    v.as_str().is_some_and(|s| !s.trim().is_empty())
}
fn truth(v: &V) -> bool {
    match v {
        V::Bool(b) => *b,
        V::Number(n) => n.as_f64() != Some(0.0),
        V::String(s) => !s.is_empty(),
        V::Array(a) => !a.is_empty(),
        V::Object(m) => !m.is_empty(),
        V::Null => false,
    }
}
fn count(obj: &V, k: &str) -> u64 {
    obj[k].as_u64().unwrap_or(0)
}
fn add(obj: &mut V, k: &str, n: u64) {
    obj[k] = (count(obj, k) + n).into();
}
fn inc(obj: &mut V, k: &str) {
    add(obj, k, 1);
}
fn total(obj: &V) -> u64 {
    obj.as_object()
        .into_iter()
        .flatten()
        .filter_map(|(_, v)| v.as_u64())
        .sum()
}
fn accumulate(obj: &mut V, counts: &V) {
    if obj.is_null() {
        *obj = json!({})
    }
    for (k, v) in counts.as_object().into_iter().flatten() {
        add(obj, k, v.as_u64().unwrap_or(0))
    }
}
pub fn ascii(v: &V) -> String {
    use std::fmt::Write;
    let mut buf = String::new();
    for c in canonical(v).encode_utf16() {
        if c < 127 {
            buf.push(c as u8 as char)
        } else {
            write!(buf, "\\u{c:04x}").unwrap()
        }
    }
    buf
}

pub fn utf8_sig(raw: &[u8]) -> Result<&str> {
    std::str::from_utf8(raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw)).map_err(|_| "encoding")
}
fn lines(raw: &[u8]) -> Result<Vec<(String, String)>> {
    let normalized = raw
        .split(|&b| b == b'\n')
        .map(|s| s.strip_suffix(b"\r").unwrap_or(s))
        .collect::<Vec<_>>();
    let end = normalized
        .iter()
        .enumerate()
        .skip(1)
        .find(|(n, s)| **s == b"---" && *n + 1 < normalized.len())
        .map(|(n, _)| n)
        .ok_or("header")?;
    check(end > 1 && utf8_sig(normalized[0])? == "---", "header")?;
    let mut result = vec![];
    let mut seen = std::collections::HashSet::new();
    for bytes in &normalized[1..end] {
        let line = std::str::from_utf8(bytes).map_err(|_| "header")?;
        let (name, value) = line.split_once(':').ok_or("field")?;
        check(
            !name.is_empty() && name == name.trim() && seen.insert(name),
            "field",
        )?;
        result.push((name.into(), value.into()));
    }
    Ok(result)
}
pub fn parse_header(raw: &[u8]) -> Result<V> {
    let mut header = serde_json::Map::new();
    for (k, v) in lines(raw)? {
        header.insert(k, strict_json(v.as_bytes())?);
    }
    Ok(V::Object(header))
}

pub fn record_id(tenant: &str, old: &str) -> Result<String> {
    check(
        short(&V::String(tenant.into()), 256) && short(&V::String(old.into()), 256),
        "legacy_id",
    )?;
    Ok(format!("m-{}", digest(&serde_json::json!([tenant, old]))))
}

/// 功能名：核对原审计行的短内容标记。适用条件：旧件与图试迁的格式互操作。
/// 子功能：仅复算旧格式的六字节校验位，另行核对独立清单的完整 SHA-256。
/// 不适用条件：不用于认证、签发、去重、授权或生成新凭据。
fn old_mark(body: &str) -> Result<String> {
    let raw = body.trim().as_bytes();
    check(raw.len() <= 32 * CHUNK, "size")?;
    let mut out = [0u8; 20];
    #[cfg(windows)]
    {
        use windows_sys::Win32::Security::Cryptography::{BCRYPT_SHA1_ALG_HANDLE, BCryptHash};
        // 输入与输出在同步调用期间均存活，系统算法句柄不需要释放。
        let rc = unsafe {
            BCryptHash(
                BCRYPT_SHA1_ALG_HANDLE,
                std::ptr::null(),
                0,
                raw.as_ptr(),
                raw.len() as u32,
                out.as_mut_ptr(),
                out.len() as u32,
            )
        };
        check(rc == 0, "payload")?;
    }
    #[cfg(unix)]
    {
        #[cfg(not(target_os = "macos"))]
        #[link(name = "crypto")]
        unsafe extern "C" {
            fn SHA1(data: *const u8, len: usize, out: *mut u8) -> *mut u8;
        }
        #[cfg(target_os = "macos")]
        unsafe extern "C" {
            fn CC_SHA1(data: *const u8, len: u32, out: *mut u8) -> *mut u8;
        }
        // 使用平台提供的旧格式校验接口，缓冲区大小固定为二十字节。
        #[cfg(not(target_os = "macos"))]
        let p = unsafe { SHA1(raw.as_ptr(), raw.len(), out.as_mut_ptr()) };
        #[cfg(target_os = "macos")]
        let p = unsafe { CC_SHA1(raw.as_ptr(), raw.len() as u32, out.as_mut_ptr()) };
        check(p == out.as_mut_ptr(), "payload")?;
    }
    Ok(out[..6].iter().map(|b| format!("{b:02x}")).collect())
}
fn body_text(raw: &[u8]) -> Result<String> {
    let s = utf8_sig(raw)?.replace("\r\n", "\n");
    let (_, body) = s.split_once("\n---\n").ok_or("header")?;
    Ok(body.into())
}
