//! 使用独占临时库验证受众、版本、索引、撤权和原件。
use lingshu_native::{
    access,
    managed::{self, Records},
};
use rusqlite::Connection;
use serde_json::{Value as V, json};
use std::path::Path;

fn table() -> V {
    json!({"account":"home","revision":1,"status":"current","public":false,
    "sessions":{"a":"owner","b":"peer","c":"editor","d":"judge","e":"owner"},
    "projects":{"P":["a","b","c","d"]},"shares":{"Q":["a","c"]},"identities":["owner"],"withdrawn":{},
    "rights":{"session:a":{"write":["a"]},"self:owner":{"write":["a"]},
    "project:P":{"write":["a","c"],"review":["d"],"import":["a"]},"shared:Q":{"write":["c"]}},
    "maintainers":["d"]})
}
fn start() -> tempfile::TempDir {
    let dir = tempfile::tempdir().unwrap();
    let p = access::issue(dir.path(), &table(), &V::Null, None, false, true, || Ok(())).unwrap();
    managed::initialize(dir.path(), &p.stamp).unwrap();
    dir
}
fn actor(home: &Path, session: &str) -> Records {
    Records::open(
        home,
        "home",
        table()["sessions"][session].as_str().unwrap(),
        session,
    )
    .unwrap()
}
fn draft() -> V {
    json!({"scope":"project:P","token":"first","part":"library","title":"云雀","content":"明天开门\n保留换行","purpose":"公告","occurred_on":"2026-01-02"})
}
#[test]
fn review_edit_reopen_withdraw() {
    let dir = start();
    let home = dir.path();
    let [a, b, c, d, e] = ["a", "b", "c", "d", "e"].map(|s| actor(home, s));
    let old = b.snapshot().unwrap();
    let first = a.submit("add", &draft()).unwrap();
    let id = first["id"].as_str().unwrap();
    assert_eq!(a.submit("add", &draft()).unwrap()["duplicate"], true);
    let mut other = draft();
    other["content"] = "改过了".into();
    assert_eq!(a.submit("add", &other), Err("token_conflict"));
    assert_eq!(e.get(id, None, None), Err("unavailable"));
    assert!(
        e.search(&json!({})).unwrap()["hits"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    assert_eq!(b.search(&json!({"snapshot":old})), Err("stale_snapshot"));
    assert_eq!(
        b.search(&json!({"query":"明天"})).unwrap()["hits"][0]["use"],
        "reference_only"
    );
    let review = json!({"id":id,"expected":first["version"],"token":"rev","scope":"project:P","basis":"已核对","evidence":"公告-7"});
    assert_eq!(a.submit("verify", &review), Err("access"));
    let accepted = d.submit("verify", &review).unwrap();
    assert_eq!(d.submit("verify", &review).unwrap()["duplicate"], true);
    assert_eq!(
        b.get(id, None, None).unwrap()["review"]["reviewer"],
        "judge"
    );
    let reopened=d.submit("reopen",&json!({"id":id,"expected":accepted["version"],"scope":"project:P","token":"reopen","basis":"等待更新"})).unwrap();
    let changes = json!({"id":id,"expected":reopened["version"],"scope":"project:P","token":"edit","title":"新云雀","content":"今天开门","purpose":null});
    let updated = c.submit("edit", &changes).unwrap();
    assert_eq!(updated["committed_state"], "unverified");
    let prior = b.get(id, accepted["version"].as_str(), None).unwrap();
    assert_eq!(prior["verification"], "verified");
    assert_eq!(prior["use"], "reference_only");
    let current = b.get(id, None, None).unwrap();
    assert!(current.get("purpose").is_none());
    assert_eq!(current["occurred_on"], "2026-01-02");
    let versions = b.history(id, 2, None, None).unwrap();
    assert_eq!(versions[0]["version"], updated["version"]);
    let rest = b
        .history(id, 2, versions[1]["version"].as_str(), None)
        .unwrap();
    assert_eq!(rest[1]["version"], first["version"]);
    assert_eq!(rest[0]["version"], accepted["version"]);
    a.submit(
        "withdraw",
        &json!({"id":id,"expected":updated["version"],"token":"retire","scope":"project:P"}),
    )
    .unwrap();
    assert_eq!(
        b.get(id, first["version"].as_str(), None),
        Err("unavailable")
    );
    assert_eq!(a.submit("add", &draft()).unwrap()["duplicate"], true);
    assert_eq!(b.history(id, 2, None, None), Err("unavailable"));
}
#[test]
fn search_coverage_and_revocation() {
    let dir = start();
    let home = dir.path();
    let a = actor(home, "a");
    let b = actor(home, "b");
    let mut data = draft();
    let mut ids = vec![];
    for i in 0..216 {
        data["token"] = format!("add-{i}").into();
        data["content"] = if i == 0 {
            "Straße 空格\n🪶边界「松笺」\"甲乙\"".to_owned()
        } else {
            format!("识别第 {i} 行")
        }
        .into();
        ids.push(a.submit("add", &data).unwrap()["id"].clone());
    }
    for text in [
        "STRASSE",
        "空",
        "\"甲乙\"",
        "🪶边界",
        "松笺",
        "边界「松笺」",
        "格\n🪶",
    ] {
        let page = b
            .search(&json!({"query":text,"verification":"unverified","part":"library"}))
            .unwrap();
        assert_eq!(page["hits"][0]["id"], ids[0], "{text}");
    }
    let page = b.search(&json!({"limit":2})).unwrap();
    assert_eq!(page["truncated"], true);
    let more = json!({"offset":2,"limit":2,"snapshot":page["snapshot"]});
    let second = b.search(&more).unwrap();
    assert_eq!(second["hits"][0]["id"], ids[213]);
    assert_eq!(b.search(&more).unwrap(), second);
    assert_eq!(actor(home, "b").search(&more).unwrap(), second);
    let calendar=b.search(&json!({"date_by":"occurred","since":"2026-01-02","through":"2026-01-02","purpose":"公告"})).unwrap();
    assert_eq!(calendar["hits"][0]["id"], ids[215]);
    let db = Connection::open(home.join("managed.sqlite3")).unwrap();
    assert_eq!(
        db.query_row("SELECT max(rowid) FROM record_terms_v1", [], |r| r
            .get::<_, i64>(0))
            .unwrap(),
        192
    );
    db.execute(
        "UPDATE revisions SET route_scope='project:Q' WHERE seq=1",
        [],
    )
    .unwrap();
    assert_eq!(
        b.search(&json!({"query":"格\n🪶"})).unwrap()["hits"][0]["id"],
        ids[0]
    );
    let mut next = table();
    next["revision"] = 2.into();
    next["projects"]["P"] = json!(["a", "c", "d"]);
    access::issue(
        home,
        &next,
        &json!(b.actor.stamp),
        None,
        false,
        true,
        || Ok(()),
    )
    .unwrap();
    assert_eq!(b.search(&more), Err("stale_access"));
    let fresh = actor(home, "b");
    assert_eq!(
        fresh.get(ids[0].as_str().unwrap(), None, None),
        Err("unavailable")
    );
}
/// 功能名：核对损坏身份拒绝。适用条件：隔离测试库里只有一条受管记录。
/// 子功能：破坏字段、类型或来源，读取与维护均应识别完整性错误。不适用条件：不操作真实账户。
#[test]
fn malformed_identity() {
    let root = start();
    let a = actor(root.path(), "a");
    let admin = actor(root.path(), "d");
    let item = a.submit("add", &draft()).unwrap();
    let db = Connection::open(root.path().join("managed.sqlite3")).unwrap();
    let raw: String = db
        .query_row("SELECT identity FROM records", [], |r| r.get(0))
        .unwrap();
    let mut bad = vec!["{".to_owned(), "[]".to_owned()];
    for (k, v) in [
        ("account", json!("")),
        ("audience", json!([false])),
        ("subject", json!(null)),
        ("part", json!("unknown")),
        ("old_id", json!("x")),
        ("origin", json!("legacy")),
    ] {
        let mut id: V = serde_json::from_str(&raw).unwrap();
        id[k] = v;
        bad.push(id.to_string());
    }
    for blob in bad {
        db.execute("UPDATE records SET identity=?", [blob]).unwrap();
        assert_eq!(
            a.get(item["id"].as_str().unwrap(), None, None),
            Err("integrity")
        );
        assert_eq!(admin.maintain(false), Err("integrity"));
    }
}

#[test]
fn original_and_projection_tamper() {
    let root = start();
    let home = root.path();
    let a = actor(home, "a");
    let item = a.submit("add", &draft()).unwrap();
    let rid = item["id"].as_str().unwrap();
    let db = Connection::open(home.join("managed.sqlite3")).unwrap();
    let raw = db
        .query_row("SELECT entry FROM revisions", [], |r| r.get::<_, String>(0))
        .unwrap();
    let mut meta: V = serde_json::from_str(&raw).unwrap();
    meta["title"] = "已修改".into();
    db.execute("UPDATE revisions SET entry=?", [meta.to_string()])
        .unwrap();
    assert_eq!(a.get(rid, None, None), Err("integrity"));
    db.execute("UPDATE revisions SET entry=?", [raw]).unwrap();
    let key = meta["content"]["md"].as_str().unwrap();
    let path = home
        .join("originals/library")
        .join(&key[..2])
        .join(format!("{key}.md"));
    let bytes = std::fs::read_to_string(&path).unwrap();
    assert!(bytes.contains("purpose: \"公告\"") && bytes.ends_with("明天开门\n保留换行"));
    std::fs::write(path, bytes.replace("明天", "今天")).unwrap();
    assert_eq!(a.get(rid, None, None), Err("integrity"));
}

#[test]
fn maintained_projections_and_immutable_ticket() {
    let root = start();
    let home = root.path();
    let a = actor(home, "a");
    let d = actor(home, "d");
    let item = a.submit("add", &draft()).unwrap();
    let rid = item["id"].as_str().unwrap();
    assert_eq!(a.maintain(false), Err("maintenance"));
    assert_eq!(d.maintain(false).unwrap()["status"], "OK");
    let plan = d.migrate("plan", None).unwrap();
    let ticket = plan["ticket"].as_str();
    assert_eq!(d.migrate("apply", Some("stale")), Err("stale_snapshot"));
    assert_eq!(d.migrate("verify", ticket).unwrap()["status"], "MATCHED");
    let db = Connection::open(home.join("managed.sqlite3")).unwrap();
    db.execute(
        "UPDATE revisions SET state='withdrawn',folded='坏索引',route_scope=NULL",
        [],
    )
    .unwrap();
    let before = d.maintain(false).unwrap();
    assert_eq!(before["status"], "REBUILD_REQUIRED");
    assert_eq!(before["stale_rows"], 1);
    assert_eq!(before["stale_buckets"], 1);
    assert_eq!(d.maintain(true).unwrap()["status"], "REBUILT");
    assert_eq!(d.maintain(false).unwrap()["status"], "OK");
    assert_eq!(
        a.get(rid, None, None).unwrap()["content"],
        draft()["content"]
    );
    assert_eq!(d.migrate("verify", ticket).unwrap()["status"], "MATCHED");
    let v = db
        .query_row("SELECT entry FROM revisions", [], |r| r.get::<_, String>(0))
        .unwrap();
    let mut event: V = serde_json::from_str(&v).unwrap();
    event.as_object_mut().unwrap().remove("projection");
    event["content"] = draft()["content"].clone();
    db.execute(
        "UPDATE revisions SET entry=?",
        [lingshu_native::canonical(&event)],
    )
    .unwrap();
    db.execute("UPDATE vault SET format='lingshu-managed/1'", [])
        .unwrap();
    assert_eq!(a.submit("add", &draft()), Err("markdown_upgrade_required"));
    assert_eq!(d.migrate("plan", None).unwrap()["ticket"], plan["ticket"]);
    let applied = d.migrate("apply", ticket).unwrap();
    assert_eq!(applied["written"], 1);
    assert_eq!(d.migrate("verify", ticket).unwrap()["status"], "MATCHED");
    assert_eq!(
        a.get(rid, None, None).unwrap()["content"],
        draft()["content"]
    );
    let restored = db
        .query_row("SELECT entry FROM revisions", [], |r| r.get::<_, String>(0))
        .unwrap();
    assert_eq!(v, restored);
}

#[test]
fn record_channel_review_and_cursors() {
    use lingshu_native::managed::{Channel, Studio};
    let root = start();
    let home = root.path();
    let mut reader = Channel::open(home, "b", "home", "peer", "project:P", false).unwrap();
    let mut writer = Channel::open(home, "a", "home", "owner", "project:P", true).unwrap();
    let mut review = Studio::new(actor(home, "d"), Some("project:P")).unwrap();
    assert_eq!(reader.call("memory_write", &json!({})), Err("operation"));
    let mut last = V::Null;
    let body = "小雪🪶".repeat(4201);
    for i in 0..7 {
        last=writer.call("memory_write",&json!({"token":format!("w{i}"),"part":"diary","title":"分段测试","content":if i==6{body.as_str()}else{"小雪"}})).unwrap()["receipt"].clone();
    }
    let args = json!({"query":"小雪"});
    assert_eq!(
        reader.call("memory_recall", &args).unwrap()["hits"],
        json!([])
    );
    let page = reader.call("memory_read", &args).unwrap();
    assert_eq!(page["hits"].as_array().unwrap().len(), 5);
    assert_eq!(
        page["hits"][0]["content"].as_str().unwrap().chars().count(),
        1200
    );
    let next = json!({"cursor":page["cursor"]});
    let result = reader.call("memory_next", &next).unwrap();
    assert_eq!(result["hits"].as_array().unwrap().len(), 2);
    assert_eq!(reader.call("memory_next", &next), Err("cursor"));
    let mut get = reader
        .call("memory_get", &json!({"id":last["id"]}))
        .unwrap();
    let mut full = String::new();
    loop {
        assert_eq!(get["item"]["start"], full.chars().count());
        full.push_str(get["item"]["content"].as_str().unwrap());
        if get["cursor"].is_null() {
            break;
        }
        get = reader
            .call("memory_next", &json!({"cursor":get["cursor"]}))
            .unwrap();
    }
    assert_eq!(full, body);
    let data = json!({"id":last["id"],"expected":last["version"],"scope":"project:P","basis":"对照原件","evidence":"回执-01","token":"verify"});
    assert_eq!(writer.call("memory_verify", &data), Err("operation"));
    assert_eq!(
        review.request(
            json!({"op":"managed","action":"verify","params":{"confirmed":false,"data":data}})
        ),
        Err("invalid")
    );
    review
        .request(json!({"op":"managed","action":"verify","params":{"confirmed":true,"data":data}}))
        .unwrap();
    let recall = reader.call("memory_recall", &args).unwrap();
    assert_eq!(recall["hits"].as_array().unwrap().len(), 1);
    assert_eq!(recall["hits"][0]["use"], "reviewed");
    assert_eq!(recall["use"], "reference_only");
    assert_eq!(
        review.request(json!({"op":"managed","action":"list","params":{"scope":"session:d"}})),
        Err("unavailable")
    );
    assert_eq!(
        review
            .request(json!({"op":"managed","action":"list","params":{}}))
            .unwrap()["scopes"],
        json!({"project:P":["review"]})
    );
}
