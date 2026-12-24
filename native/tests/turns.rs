use chrono::Duration;
use lingshu_native::{
    Journal, instant, local_scope, strict_json,
    turns::{Owner, TurnSession},
};
use serde_json::{Value as V, json};
use std::{
    fs,
    io::Write,
    process::{Command, Stdio},
};

const AT: &str = "2020-01-01T00:00:00+00:00";
fn fixture() -> (tempfile::TempDir, Journal) {
    let dir = tempfile::tempdir().unwrap();
    let db = Journal::create(dir.path()).unwrap();
    let head = db.read().unwrap().head;
    let rain = json!({"op":"add","note":{"id":"rain","part":"library","kind":"claim","title":"雨天","body":"出门带伞","event":"校对","occurred":AT,"source":"weather"}});
    db.write(vec![rain], &head, "rain", AT).unwrap();
    (dir, db)
}

#[test]
fn boundary_and_feedback() {
    let (root, db) = fixture();
    let bytes = fs::read(root.path().join("journal.json")).unwrap();
    let marker = bytes.len();
    let info = strict_json(&bytes).unwrap();
    let size = marker
        + info["batches"][0]
            .as_array()
            .unwrap()
            .iter()
            .skip(1)
            .map(|n| n.as_u64().unwrap() as usize)
            .sum::<usize>();
    let parts = vec!["library".to_owned()];
    let mut owner = Owner {
        scope: db.scope(),
        parts: &parts,
    };
    let bind = |cap: usize| {
        TurnSession::new(
            db.scope(),
            &parts,
            &json!({"channels":["association"],"event":"校对","max_input_bytes":cap}),
            Default::default(),
            None,
        )
        .unwrap()
    };
    let now = instant(AT).unwrap();
    for (cap, status, charged) in [
        (marker - 1, "input_budget", 0),
        (size - 1, "input_budget", marker),
        (2 * size - 1, "input_budget", size + marker),
        (2 * size, "suggest", 2 * size),
    ] {
        let mut session = bind(cap);
        let reply = session
            .turn(&db, "下雨", false, now, None, &mut owner)
            .unwrap();
        assert_eq!(reply["status"], status);
        assert_eq!(session.last_cost.input_bytes, charged);
        assert_eq!(
            !reply["payload"].as_str().unwrap().is_empty(),
            status == "suggest"
        );
    }
    assert_eq!(
        Journal::open_bounded(root.path(), local_scope(), size - 1, 10).unwrap_err(),
        "input_budget"
    );
    assert_eq!(
        Journal::open_bounded(root.path(), local_scope(), size, 0).unwrap_err(),
        "input_budget"
    );
    let mut session = bind(2 * size);
    let reply = session
        .turn(&db, "下雨", false, now, None, &mut owner)
        .unwrap();
    let id = reply["marker"].as_str().unwrap();
    assert!(!bind(2 * size).feedback(id, "release", now).unwrap());
    assert!(session.feedback(id, "dismissed", now).unwrap());
    let late = now + Duration::hours(5);
    assert!(session.feedback(id, "dismissed", late).unwrap());
    assert_eq!(
        session
            .turn(&db, "下雨", false, late, None, &mut owner)
            .unwrap()["status"],
        "duplicate"
    );
    assert!(session.last_cost.reused);
    assert_eq!(
        session.feedback(id, "release", now).unwrap_err(),
        "clock_regression"
    );
    assert_eq!(
        session
            .turn(
                &db,
                "下雨",
                false,
                now + Duration::hours(6),
                None,
                &mut owner
            )
            .unwrap()["status"],
        "suggest"
    );
    assert_eq!(fs::read(root.path().join("journal.json")).unwrap(), bytes);
    session.close();
    assert_eq!(
        session.feedback(id, "release", late).unwrap_err(),
        "session"
    );
}

#[test]
fn command_scope_is_fixed() {
    let (_root, db) = fixture();
    let run = |input: &[u8]| {
        let mut p = Command::new(env!("CARGO_BIN_EXE_lingshu"))
            .args(["turns", "--workspace"])
            .arg(db.path())
            .args([
                "--event",
                "校对",
                "--channels",
                "calendar",
                "association",
                "--zone",
                "UTC",
                "--alias",
                "雨季",
                "雨天",
                "--alias",
                "阴雨",
                "雨天",
            ])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        p.stdin.take().unwrap().write_all(input).unwrap();
        p.wait_with_output().unwrap()
    };
    let line = "\u{feff}{\"message\":\"雨季怎么办\"}\n{\"message\":\"有降雨\"}\n{\"marker\":\"elsewhere\",\"feedback\":\"release\"}\n{\"message\":\"午饭吃什么\"}\n{\"message\":\"换个话题，聊雨天\"}\n";
    let out = run(line.as_bytes());
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let replies = String::from_utf8(out.stdout)
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str::<V>(line).unwrap())
        .collect::<Vec<_>>();
    assert_eq!(
        replies
            .iter()
            .map(|x| x["status"].as_str().unwrap())
            .collect::<Vec<_>>(),
        [
            "suggest",
            "duplicate",
            "unknown_marker",
            "no_match",
            "quiet"
        ]
    );
    assert_eq!(replies[3]["cost"]["reads"], 0);
    assert_eq!(replies[1]["cost"]["reused"], true);
    for line in [
        "{\"message\":\"下雨\",\"event\":\"另一个\"}\n",
        "{\"message\":\"雨季\",\"message\":\"雨天\"}\n",
    ] {
        let out = run(line.as_bytes());
        assert_eq!(out.status.code(), Some(2));
        assert!(out.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&out.stderr).contains("带伞"));
    }
}
