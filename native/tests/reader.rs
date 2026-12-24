use lingshu_native::{Session, reader::Reader};
use serde_json::json;

/// 功能名：走查松笺阅读。适用条件：两个窗口连接同一个练习会话。
/// 子功能：定位依据、筛选、固定记录、拒绝过期草稿和原文残留。不适用条件：不依赖屏幕坐标。
#[test]
fn reading() {
    let mut desk = Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap();
    assert_eq!(desk.id(), "delivery");
    assert_eq!(desk.related().len(), 4);
    desk.select("readback").unwrap();
    desk.pin();
    desk.page("pin").unwrap();
    assert_eq!(desk.list.len(), 1);
    desk.page("reader").unwrap();
    desk.phrase = "鲸鱼".into();
    desk.search().unwrap();
    assert_eq!(desk.id(), "sky");
    assert!(desk.detail["body"].as_str().unwrap().contains("云"));
    let prev = desk.state.clone();
    desk.shared.lock().unwrap().request(json!({"op":"write","config":prev["config"],"expected":prev["head"],"token":"peer","change":{"op":"withdraw","target":"sky"}})).unwrap();
    assert_eq!(
        desk.submit(json!({"op":"archive","target":"sky"}), false),
        Err("stale_snapshot")
    );
    desk.reload().unwrap();
    assert!(desk.detail.is_null());
    assert!(desk.list.is_empty());
    desk.page("reader").unwrap();
    desk.submit(json!({"op":"add","note":{"id":"sample","part":"diary","kind":"message","event":"练习","occurred":prev["now"],"title":"新标题","body":"新正文","source":"local"}}),true).unwrap();
    assert_eq!(desk.id(), "sample");
    desk.date = "2026-12-23".into();
    desk.reload().unwrap();
    assert!(desk.historical());
    assert_eq!(
        desk.submit(json!({"op":"archive","target":"sample"}), false),
        Err("historical")
    );
}

/// 功能名：核对阅读偏好隔离。适用条件：测试用临时目录。
/// 子功能：验证缺省值、双主题、更改字号以及异常配置回退。不适用条件：不访问真实用户偏好。
#[test]
fn preferences() {
    use lingshu_native::reader::Appearance;
    let temp = tempfile::tempdir().unwrap();
    let p = temp.path().join("灵枢").join("appearance.json");
    assert_eq!(Appearance::load(&p), None);
    let mut style = Appearance::new(true, false, 24.);
    style.save(&p).unwrap();
    assert_eq!(Appearance::load(&p), Some(style));
    style = Appearance::new(false, true, 18.);
    style.save(&p).unwrap();
    let data: serde_json::Value = serde_json::from_slice(&std::fs::read(&p).unwrap()).unwrap();
    assert_eq!(data, json!({"tone":"light","glass":"on","font":18.0}));
    assert_eq!(Appearance::load(&p), Some(style));
    assert!(Appearance::new(true, true, 144.).save(&p).is_err());
    std::fs::write(&p, br#"{"tone":"unknown","font":22,"glass":"off"}"#).unwrap();
    assert_eq!(Appearance::load(&p), None);
}
#[test]
fn two_dates() {
    let mut desk = Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap();
    desk.view_date("2026-12-23", false).unwrap();
    assert_eq!(desk.state["at"], "2026-12-23");
    assert_eq!(desk.state["known"], "2026-12-24");
    let count = desk.cards().len();
    desk.view_date("2026-12-23", true).unwrap();
    assert_eq!(desk.state["known"], "2026-12-23");
    assert!(desk.cards().len() <= count);
    assert_eq!(desk.view_date("2026-12-26", true), Err("date"));
    assert_eq!(desk.state["known"], "2026-12-23");
    desk.view_date("2026-12-24", true).unwrap();
    assert!(!desk.historical());
}

#[test]
fn explicit_feedback_and_shared_changes() {
    let mut d = Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap();
    let head = d.state["head"].clone();
    d.usage(json!({"action":"enable"})).unwrap();
    d.reload().unwrap();
    d.phrase = "周报".into();
    d.search().unwrap();
    assert_eq!(
        d.usage(json!({"action":"inspect"})).unwrap()["recent"],
        json!([])
    );
    let q = json!({"phrase":"周报","mode":"related","order":"all","limit":50,"bytes":262144,"filters":{}});
    let result = d
        .usage(json!({"action":"search","query":q,"warm":true,"token":"test_click"}))
        .unwrap();
    let id = result["ids"][0].as_str().unwrap();
    d.select_as(id, None, result["ticket"].as_str()).unwrap();
    d.signal("open").unwrap();
    d.signal("used").unwrap();
    assert_eq!(
        d.usage(json!({"action":"inspect"})).unwrap()["active"][0]["id"],
        id
    );
    assert_eq!(d.state["head"], head);
    assert!(!d.publication_changed());
    d.request(json!({"op":"heat","input":{"action":"pause","epoch":d.state["heat"]["epoch"]}}))
        .unwrap();
    assert!(d.publication_changed());
    assert_eq!(d.signal("wrong"), Err("heat_changed"));
    d.reload().unwrap();
    assert!(d.detail_ticket.is_none());
}
