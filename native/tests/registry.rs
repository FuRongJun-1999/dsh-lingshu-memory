//! 只向受信任的本地排序器交付经过范围和资格检查的文档。
use lingshu_native::{
    Journal, instant,
    reading::{Budget, Plan},
    search::{Horizon, Proposal, Query, Registry, Shelf, hybrid},
};
use serde_json::json;
use std::sync::Arc;
use tempfile::tempdir;
const TIME: &str = "2026-01-24T11:00:00+08:00";
fn query() -> Query<'static> {
    Query {
        phrase: "",
        mode: "related",
        history: false,
        inspect: false,
        limit: 6,
        bytes: 4096,
        within: None,
    }
}
fn horizon() -> Horizon<'static> {
    Horizon::at(instant(TIME).unwrap())
}
fn note(id: &str, part: &str, kind: &str) -> serde_json::Value {
    json!({"op":"add","note":{"id":id,"part":part,"kind":kind,"title":"试读","body":id,"event":"活动","occurred":TIME,"source":"local"}})
}
#[test]
fn replace_extend_then_check_budget() {
    let dir = tempdir().unwrap();
    let j = Journal::create(dir.path()).unwrap();
    let base = Registry::builtins();
    let mut diary = base.reader("diary").unwrap().clone();
    diary.ranker = Some(hybrid(|_, _| Ok(vec!["b".into(), "a".into()])));
    let mut lab = Shelf::new("lab", "实验室", &["run"]);
    lab.kind_labels = vec![("run".into(), "运行".into())];
    let reg = Registry::new(vec![diary.clone(), lab.clone()]).unwrap();
    reg.submit(
        &j,
        vec![
            note("a", "diary", "event"),
            note("b", "diary", "event"),
            note("x", "lab", "run"),
        ],
        &j.read().unwrap().head,
        "first",
        TIME,
    )
    .unwrap();
    assert_eq!(
        reg.search(&j, "diary", query(), horizon()).unwrap()["hits"][0]["document"]["id"],
        "b"
    );
    let plan:Plan=serde_json::from_value(json!({"nodes":[{"key":"root","unit":"group"},{"key":"sample","unit":"lab","parent":"root"},{"key":"review","unit":"diary","parent":"root","required":false}]})).unwrap();
    let out = reg
        .bundle(
            &j,
            &plan,
            Budget {
                reads: 2,
                work: 2,
                reserve_work: 1,
                depth: 1,
            },
            query(),
            horizon(),
            None,
        )
        .unwrap();
    assert_eq!(out["parts"][0]["state"], "partial");
    assert_eq!(out["parts"][1]["items"][0]["document"]["id"], "x");
    assert_eq!(out["parts"][2]["state"], "budget");
    assert!(Registry::new(vec![diary.clone(), diary]).is_err());
    lab.kind_labels.push(("run".into(), "重复".into()));
    assert!(Registry::new(vec![lab]).is_err());
    assert!(base.subset(&["unknown"]).is_err());
}
#[test]
fn reject_foreign_duplicates_and_stale_proposals() {
    let dir = tempdir().unwrap();
    let j = Journal::create(dir.path()).unwrap();
    let base = Registry::builtins();
    let mut diary = base.reader("diary").unwrap().clone();
    let mut hidden = note("b", "diary", "event");
    hidden["note"]["complete"] = false.into();
    base.submit(
        &j,
        vec![note("a", "diary", "event"), hidden],
        &j.read().unwrap().head,
        "first",
        TIME,
    )
    .unwrap();
    for entries in [
        vec![("b", 1.)],
        vec![("a", f64::NAN)],
        vec![("a", 1.), ("a", 1.)],
    ] {
        diary.ranker = Some(Arc::new(move |_, docs, _| {
            assert_eq!(docs.len(), 1);
            assert_eq!(docs[0]["id"], "a");
            assert!(docs[0].get("source").is_none());
            Ok(entries
                .iter()
                .map(|&(id, s)| Proposal::new(id, s))
                .collect())
        }));
        let reg = base.replace(diary.clone()).unwrap();
        assert_eq!(
            reg.search(&j, "diary", query(), horizon()).unwrap()["status"],
            "invalid"
        );
    }
    let other = j.clone();
    diary.ranker = Some(Arc::new(move |_, _, _| {
        other.write(
            vec![json!({"op":"withdraw","target":"a"})],
            &other.read()?.head,
            "remove",
            TIME,
        )?;
        Ok(vec![Proposal::new("a", 1.)])
    }));
    assert_eq!(
        base.replace(diary)
            .unwrap()
            .search(&j, "diary", query(), horizon())
            .unwrap_err(),
        "stale_snapshot"
    );
}
