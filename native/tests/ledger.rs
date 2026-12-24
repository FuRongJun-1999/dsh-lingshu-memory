use lingshu_native::{Ledger, canonical, strict_json};
use serde_json::{Value, json};

const TIME: &str = "2026-12-24T09:00:00+08:00";
const HEAD: &str = "98a8de7ef902d8c5cbec22aa2223a48c09c5f539357c313225ff5846993a6870";

/// 功能名：组装跨语言验收样本。适用条件：个人库首笔提交。
/// 子功能：保留混合换行和来源原话。不适用条件：不读取私人数据。
fn sample() -> Value {
    json!({"op":"add","note":{"id":"first","part":"diary","kind":"message","title":"冬日","body":"原文\r\n第二行","event":"读书会","occurred":TIME,"source":"self"},"utterance":"好"})
}

/// 功能名：核对规范数值和严格解码。适用条件：账本字节。
/// 子功能：检查指数格式、中文与内层重复键。不适用条件：不接收非有限数。
#[test]
fn normalized_json() {
    assert_eq!(
        canonical(&json!({"日":1e-6,"a":[1.0,1e20,0.00001]})),
        r#"{"a":[1.0,1e+20,1e-05],"日":1e-06}"#
    );
    assert!(strict_json(br#"{"a":[{"x":1,"x":2}]}"#).is_err());
    assert!(strict_json(b"NaN").is_err());
}

/// 功能名：检查旧版回执与冲突。适用条件：时间、令牌和内容固定。
/// 子功能：先新建，再模拟重试、改写和乱序。不适用条件：不涉及磁盘并发。
#[test]
fn commit_and_replay() {
    let mut log = Ledger::local();
    let old = log.head.clone();
    let receipt = log.append(vec![sample()], &old, "once", TIME).unwrap();
    assert_eq!(
        receipt,
        json!({"revision":1,"digest":HEAD,"duplicate":false,"ids":["first"]})
    );
    assert_eq!(log.head, HEAD);
    assert_eq!(
        log.append(vec![sample()], &old, "once", TIME).unwrap()["duplicate"],
        true
    );
    let mut other = sample();
    other["note"]["body"] = json!("修改后");
    assert_eq!(
        log.append(vec![other], &old, "once", TIME).unwrap_err(),
        "token_conflict"
    );
    assert_eq!(
        log.append(vec![sample()], &old, "new", TIME).unwrap_err(),
        "stale_snapshot"
    );
    assert_eq!(
        log.append(vec![sample()], HEAD, "new", TIME).unwrap_err(),
        "duplicate_id"
    );
    assert_eq!(
        log.append(
            vec![json!({"op":"close","target":"first"})],
            HEAD,
            "new",
            TIME
        )
        .unwrap_err(),
        "not_promise"
    );
    assert_eq!(log.commits.len(), 1);
}

/// 功能名：检查错误批次原子性。适用条件：初始空库。
/// 子功能：尝试自引、缺失引用、未来观察和非法动作。不适用条件：不判定自然语言真伪。
#[test]
fn refuses_invalid() {
    let mut log = Ledger::local();
    let old = log.head.clone();
    for (field, value, why) in [
        ("id", json!("../abc"), "identifier"),
        ("paths", json!([["first"]]), "reference"),
        ("against", json!(["other"]), "missing_reference"),
        (
            "occurred",
            json!("2026-12-24T10:00:00+08:00"),
            "future_observation",
        ),
        ("body", json!(" "), "content"),
        ("tags", json!(["x", "x"]), "tags"),
    ] {
        let mut c = sample();
        c["note"][field] = value;
        assert_eq!(log.append(vec![c], &old, "bad", TIME).unwrap_err(), why);
    }
    assert_eq!(log.head, old);
    assert!(log.commits.is_empty());
}
