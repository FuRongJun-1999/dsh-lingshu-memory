//! 本机授权只在临时合成账户内签发。
use lingshu_native::{
    access::{self, Authority, Console},
    canonical, strict_json,
};
use serde_json::{Value as V, json};
use std::{
    fs,
    path::Path,
    sync::{Arc, Mutex},
};

fn draft() -> V {
    json!({"rows":[
        {"session":"work","subject":"atlas","subject_kind":"ai","operator":"mira","operator_kind":"designer","maintain":false,"grants":{"session:work":[],"self:atlas":[],"project:P":["write"]}},
        {"session":"audit","subject":"lin","subject_kind":"human","operator":"lin","operator_kind":"human","maintain":true,"grants":{"session:audit":["write"],"project:P":["review","import"]}},
        {"session":"read","subject":"atlas","subject_kind":"ai","operator":"atlas","operator_kind":"ai","maintain":false,"grants":{"session:read":[],"self:atlas":[]}}
    ],"retire":[]})
}
fn start(root: &Path) -> (Console, Arc<Mutex<String>>) {
    let home = root.join("account");
    fs::create_dir(&home).unwrap();
    let key = root.join("owner.key");
    assert_eq!(
        Authority::open(&home, "demo", "lin", &home.join("inside"), "new").err(),
        Some("key_path")
    );
    let host = Authority::open(&home, "demo", "lin", &key, "new").unwrap();
    let note = Arc::new(Mutex::new(String::new()));
    let copy = note.clone();
    let console = Console::new(host, move |s| *copy.lock().unwrap() = s.into());
    (console, note)
}
fn preview(c: &mut Console, draft: V) -> lingshu_native::Result<V> {
    let state = c.request(json!({"op":"state"}))?;
    c.request(json!({"op":"preview","draft":draft,"stamp":state["stamp"]}))
}
fn approve(c: &mut Console, draft: V) -> V {
    let view = preview(c, draft).unwrap();
    let id = view["ticket"].as_str().unwrap();
    c.request(json!({"op":"submit","ticket":id})).unwrap();
    let result = c.decide(&format!("approve {id}")).unwrap();
    assert_eq!(result["stamp"], view["stamp"]);
    assert_eq!(
        result,
        c.request(json!({"op":"result","ticket":id})).unwrap()
    );
    assert_eq!(c.decide(&format!("approve {id}")), Err("no_request"));
    result
}
#[test]
fn terminal_only_and_immutable_permissions() {
    let root = tempfile::tempdir().unwrap();
    let (mut c, note) = start(root.path());
    let view = preview(&mut c, draft()).unwrap();
    let id = view["ticket"].as_str().unwrap();
    assert_eq!(c.decide(&format!("approve {id}")), Err("no_request"));
    for op in ["approve", "issue", "decide", "publish", "bind", "managed"] {
        assert_eq!(c.request(json!({"op":op,"ticket":id})), Err("invalid"));
    }
    let submit = json!({"op":"submit","ticket":id});
    assert_eq!(c.request(submit.clone()).unwrap()["status"], "waiting");
    assert_eq!(c.request(submit), Err("pending"));
    assert_eq!(c.decide("approve other"), Err("confirmation"));
    for term in ["lin", "mira", "atlas", "核准", "写入", "迁入", "维护索引"] {
        assert!(note.lock().unwrap().contains(term));
    }
    assert_eq!(c.decide(&format!("deny {id}")).unwrap()["status"], "denied");
    assert!(!root.path().join("owner.key").exists());
    let first = approve(&mut c, draft());
    assert_eq!(first["revision"], 1);
    assert_eq!(preview(&mut c, draft()), Err("unchanged"));
    let mut more = draft();
    more["rows"][2]["grants"]["project:P"] = json!([]);
    assert_eq!(preview(&mut c, more), Err("audience"));
    let mut change = draft();
    change["rows"][0]["operator"] = "mia".into();
    assert_eq!(preview(&mut c, change), Err("operator_change"));
    let mut retire = draft();
    retire["rows"].as_array_mut().unwrap().pop();
    retire["retire"] = json!(["read"]);
    assert_eq!(approve(&mut c, retire)["revision"], 2);
    assert_eq!(preview(&mut c, draft()), Err("session_reuse"));
    assert_eq!(c.request(json!({"op":"lock"})).unwrap()["status"], "locked");
    assert_eq!(c.request(json!({"op":"state"})), Err("locked"));
}
#[test]
fn finish_requires_prior_seal_and_live_owner() {
    let root = tempfile::tempdir().unwrap();
    let (mut c, _) = start(root.path());
    let home = root.path().join("account");
    let key = root.path().join("owner.key");
    approve(&mut c, draft());
    let path = home.join(access::TABLE);
    let prior = fs::read(&path).unwrap();
    let mut changed = draft();
    changed["rows"][0]["grants"]["project:P"] = json!([]);
    let result = approve(&mut c, changed);
    let expected = result["stamp"].as_str().unwrap();
    let complete = fs::read(&path).unwrap();
    fs::write(&path, prior).unwrap();
    assert_eq!(access::load_policy(&home, true).err(), Some("stale_access"));
    assert_eq!(
        access::finish(&home, "demo", "lin", &key, "wrong").err(),
        Some("confirmation")
    );
    assert_eq!(
        access::finish(&home, "demo", "lin", &key, expected)
            .unwrap()
            .stamp,
        expected
    );
    assert_eq!(fs::read(&path).unwrap(), complete);
    assert_eq!(
        access::finish(&home, "demo", "lin", &key, expected).err(),
        Some("stale_access")
    );
    fs::write(&key, [0u8; 32]).unwrap();
    assert_eq!(c.request(json!({"op":"state"})), Err("holder_key"));
    let mut wrong = strict_json(&complete).unwrap();
    wrong["revision"] = json!(3);
    fs::write(&path, canonical(&wrong)).unwrap();
    assert_eq!(access::load_policy(&home, true).err(), Some("stale_access"));
}

#[test]
fn isolated_http_surface() {
    use std::{
        io::{Read, Write},
        net::TcpStream,
    };
    let root = tempfile::tempdir().unwrap();
    let (console, _) = start(root.path());
    let host = lingshu_native::server::Server::access(Arc::new(Mutex::new(console))).unwrap();
    let (_, token) = host.url().split_once('#').unwrap();
    assert_eq!(token.len(), 64);
    let origin = &host.origin;
    let addr = origin.strip_prefix("http://").unwrap();
    let ask = |path: &str, secret: &str, body: &str| {
        let mut s = TcpStream::connect(addr).unwrap();
        let verb = if body.is_empty() { "GET" } else { "POST" };
        write!(s,"{verb} {path} HTTP/1.1\r\nHost: {addr}\r\nOrigin: {origin}\r\nContent-Type: application/json\r\nX-Lingshu: {secret}\r\nContent-Length: {}\r\n\r\n{body}",body.len()).unwrap();
        let mut answer = String::new();
        s.read_to_string(&mut answer).unwrap();
        answer
    };
    let page = ask("/", "", "");
    assert!(page.contains("access.js") && !page.contains(token));
    assert!(ask("/index.html", "", "").starts_with("HTTP/1.1 404"));
    assert!(ask("/api", "wrong", r#"{"op":"state"}"#).starts_with("HTTP/1.1 403"));
    // 超过读缓冲区的正文可能晚于请求头到达，拒绝响应仍需完整送达。
    let rejected = ask("/api", "wrong", &"x".repeat(64 * 1024));
    assert!(rejected.starts_with("HTTP/1.1 403"));
    assert!(rejected.ends_with(r#"{"error":"session"}"#));
    assert!(ask("/api", token, r#"{"op":"state"}"#).contains(r#""account":"demo""#));
    assert!(ask("/api", token, r#"{"op":"approve"}"#).starts_with("HTTP/1.1 400"));
}

#[test]
fn large_withdrawal_file_keeps_the_prior_version() {
    let root = tempfile::tempdir().unwrap();
    let home = root.path();
    let mut table = access::plan::empty("archive");
    table["revision"] = 1.into();
    table["sessions"] = json!({"a":"owner"});
    table["withdrawn"]["session:a"] = json!(
        (0..16000)
            .map(|i| format!("id-{i:064}"))
            .collect::<Vec<_>>()
    );
    let first = access::issue(home, &table, &V::Null, None, false, true, || Ok(())).unwrap();
    assert_eq!(first.capacity().unwrap()["side_file"], true);
    let pointer = fs::read(home.join(access::HEAD)).unwrap();
    assert!(pointer.len() < 512);
    let side = home.join("read-access.state.1.json");
    let prior = fs::read(&side).unwrap();
    assert!(prior.len() > 1 << 20);
    table["revision"] = 2.into();
    let expected = json!(first.stamp);
    let preview = access::issue(home, &table, &expected, None, true, false, || Ok(())).unwrap();
    assert_eq!(fs::read(home.join(access::HEAD)).unwrap(), pointer);
    let second = access::issue(home, &table, &expected, None, false, true, || Ok(())).unwrap();
    assert_eq!(preview.stamp, second.stamp);
    assert_eq!(fs::read(side).unwrap(), prior);
    let active = home.join("read-access.state.0.json");
    fs::write(active, prior).unwrap();
    assert_eq!(access::load_policy(home, true).err(), Some("stale_access"));
}
