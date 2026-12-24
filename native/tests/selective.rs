//! 检索列允许定位候选，但结果必须来自清单内的实际原件。
use lingshu_native::{
    Journal, Session, instant,
    search::{Lookup, Query},
};
use serde_json::{Value as V, json};
use std::{fs, path::Path};
use tempfile::{TempDir, tempdir};
const T: &str = "2026-01-24T11:00:00+08:00";
fn setup() -> (TempDir, Journal) {
    let d = tempdir().unwrap();
    let store = Journal::create(d.path()).unwrap();
    let docs=(1..=3).map(|i|json!({"op":"add","note":{"id":format!("m{i}"),"part":"diary","kind":"message","title":"核对","body":format!("核对原件第{i}行"),"event":"读书","occurred":T,"source":format!("test{i}")},"utterance":(i==1).then_some("同日原话")})).collect();
    store
        .write(docs, &store.read().unwrap().head, "first", T)
        .unwrap();
    let derived = json!({"op":"add","note":{"id":"review","part":"library","kind":"claim","title":"归纳","body":"山中见闻","event":"读书","occurred":T,"source":"personal","paths":[["m1"]]}});
    store
        .write(vec![derived], &store.read().unwrap().head, "more", T)
        .unwrap();
    (d, store)
}
fn leaf(path: &Path) -> std::path::PathBuf {
    let mut p = path.join("originals/utterance");
    for _ in 0..2 {
        p = fs::read_dir(p).unwrap().next().unwrap().unwrap().path()
    }
    p
}
fn search(store: &Journal, part: &str, phrase: &str) -> Result<V, &'static str> {
    let at = instant(T)?;
    Lookup {
        part,
        parts: &["diary".into(), "library".into()],
        at,
        known: at,
        subject: None,
        query: Query {
            phrase,
            mode: "exact",
            limit: 5,
            bytes: 4096,
            history: false,
            inspect: false,
            within: None,
        },
        filters: None,
        checkpoint: None,
    }
    .search(store)
}
#[test]
fn damage_only_blocks_dependent_lookups() {
    let (d, store) = setup();
    let mut s = Session::from_store(store).unwrap();
    let state = s.request(json!({"op":"state"})).unwrap();
    fs::write(leaf(d.path()), "损坏").unwrap();
    let j = Journal::open(d.path()).unwrap();
    assert!(j.read().is_err());
    assert_eq!(
        search(&j, "diary", "第2行").unwrap()["hits"][0]["document"]["id"],
        "m2"
    );
    assert!(search(&j, "diary", "第1行").is_err());
    assert!(search(&j, "library", "山中见闻").is_err());
    let query = |phrase: &str| json!({"op":"find","head":state["head"],"config":state["config"],"mode":"exact","order":"verified","preview":true,"history":false,"limit":4,"bytes":4000,"phrase":phrase});
    assert_eq!(
        s.request(query("第3行")).unwrap()["previews"][0]["id"],
        "m3"
    );
    assert!(s.request(query("第1行")).is_err());
    assert!(s.request(json!({"op":"state"})).is_err());
}
#[test]
fn index_is_only_a_hint() {
    let (d, _) = setup();
    let conn = rusqlite::Connection::open(d.path().join("journal.sqlite3")).unwrap();
    conn.execute("UPDATE search_frames SET packed=zeroblob(8)", [])
        .unwrap();
    let store = Journal::open(d.path()).unwrap();
    assert_eq!(
        search(&store, "diary", "第3行").unwrap()["hits"][0]["document"]["id"],
        "m3"
    );
    assert_eq!(
        search(&store, "diary", "伪造").unwrap()["status"],
        "unknown"
    );
    conn.execute("UPDATE batches SET entry=zeroblob(length(entry))", [])
        .unwrap();
    assert!(Journal::open(d.path()).is_err());
    assert!(search(&store, "diary", "第3行").is_err());
}
