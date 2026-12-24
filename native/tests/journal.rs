use serde_json::json;

/// 功能名：核对空账本的规范摘要。适用条件：个人库默认范围。
/// 子功能：独立固定旧实现输出并逐字比较。不适用条件：不核准任何账户。
#[test]
fn genesis_matches_reference() {
    let scope = json!({"owner":"owner","project":"local"});
    assert_eq!(
        lingshu_native::genesis(&scope),
        "fe3b492c8d6079a91f3619da8dc6417859f0f3aa15aaecfa5fc4ab2e474cc38a"
    );
}

use lingshu_native::Journal;
use std::fs;
use tempfile::tempdir;

/// 功能名：核对分离式原件及目录提交摘要。适用条件：临时空目录。
/// 子功能：将旧实现的固定向量逐字复现，重开后损坏原件。不适用条件：不修改真实账本。
#[test]
fn cross_language_disk_format() {
    let dir = tempdir().unwrap();
    let store = Journal::create(dir.path()).unwrap();
    let t = "2026-12-24T09:00:00+08:00";
    let c = json!({"op":"add","note":{"id":"first","part":"diary","kind":"message","title":"冬日","body":"原文\r\n第二行","event":"读书会","occurred":t,"source":"self"},"utterance":"好"});
    let initial = store.read().unwrap().head;
    let receipt = store.write(vec![c.clone()], &initial, "once", t).unwrap();
    assert_eq!(
        receipt["digest"],
        "98a8de7ef902d8c5cbec22aa2223a48c09c5f539357c313225ff5846993a6870"
    );
    let data = fs::read(dir.path().join("journal.json")).unwrap();
    let index: serde_json::Value = serde_json::from_slice(&data).unwrap();
    assert_eq!(
        index["batches"],
        json!([[
            "bf41c2126a0dd14b6eb2eefb0a9b7b1a77de2721042fae5d78d0d090ea587d0c",
            819,
            754
        ]])
    );
    let again = Journal::open(dir.path()).unwrap();
    assert_eq!(
        again.read().unwrap().commits[0]["changes"][0]["note"]["body"],
        "原文\r\n第二行"
    );
    assert_eq!(
        again.write(vec![c], &initial, "once", t).unwrap()["duplicate"],
        true
    );
    let part = fs::read_dir(dir.path().join("originals/diary"))
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .path();
    let file = fs::read_dir(part).unwrap().next().unwrap().unwrap().path();
    fs::write(file, b"changed").unwrap();
    assert!(again.read().is_err());
    assert_eq!(fs::read(dir.path().join("journal.json")).unwrap(), data);
}

/// 功能名：检查个人库边界。适用条件：受管标记或无清单。
/// 子功能：拒绝误建和混用。不适用条件：不解析受管数据。
#[test]
fn never_mix_stores() {
    let dir = tempdir().unwrap();
    assert!(Journal::open(dir.path()).is_err());
    fs::write(dir.path().join("managed.sqlite3"), b"").unwrap();
    assert!(Journal::create(dir.path()).is_err());
    assert!(!dir.path().join("journal.json").exists());
    assert!(!dir.path().join("journal.lock").exists());
}
