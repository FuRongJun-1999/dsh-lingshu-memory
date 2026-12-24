use lingshu_native::{
    Journal, Session, canonical, codex::Reader, inbox::Inbox, instant, local_scope, review,
    view::View,
};
use serde_json::{Value as V, json};
use std::{
    fs,
    io::Write,
    process::{Command, Stdio},
};
const AT: &str = "2026-03-01T00:00:00+00:00";
fn proposal(head: &str) -> V {
    json!({"head":head,"title":"验收方法","body":"先读清单。","when":"仅限本次演习","why":"避免拿错材料","source":"合成手册第七节"})
}
fn parts() -> Vec<String> {
    vec!["diary".into(), "library".into(), "contacts".into()]
}
/// 功能名：核对多宿主配置。适用条件：独立合成库、显式准许经验部件。
/// 子功能：对照两个服务的固定绑定、可执行文件和白名单，拒绝越界配置。不适用条件：不写入宿主设置。
#[test]
fn host_configs() {
    let dir = tempfile::tempdir().unwrap();
    let db = Journal::create(dir.path()).unwrap();
    let head = db.read().unwrap().head;
    let exe = env!("CARGO_BIN_EXE_lingshu");
    let run = |args: &[&str]| {
        Command::new(exe)
            .args([
                "codex-mcp",
                "--event=演习",
                "--workspace",
                dir.path().to_str().unwrap(),
            ])
            .args(args)
            .output()
            .unwrap()
    };
    for (format, key) in [("mcpServers", "mcpServers"), ("vscode", "servers")] {
        let cfg = run(&[
            "--print-config",
            "--format",
            format,
            "--parts",
            "library",
            "--with-proposals",
        ]);
        assert!(
            cfg.status.success(),
            "{}",
            String::from_utf8_lossy(&cfg.stderr)
        );
        let data: V = serde_json::from_slice(&cfg.stdout).unwrap();
        let servers = &data[key];
        assert_eq!(servers.as_object().unwrap().len(), 2);
        for name in ["lingshu_studio", "lingshu_proposals"] {
            let item = &servers[name];
            assert_eq!(item["command"], exe);
            assert_eq!(item.get("type").is_some(), format == "vscode");
            if format == "vscode" {
                assert_eq!(item["type"], "stdio");
            }
            let args = item["args"].as_array().unwrap();
            assert!(args.contains(&json!(head)));
            assert!(args.contains(&json!("--event=演习")));
            if name == "lingshu_proposals" {
                assert_eq!(&args[..2], &[json!("codex-inbox"), json!("serve")]);
                assert!(!args.contains(&json!("--parts")));
            } else {
                assert_eq!(args[0], "codex-mcp");
            }
            assert!(!args.contains(&json!("review")));
        }
    }
    let cfg = run(&["--print-config", "--parts", "library", "--with-proposals"]);
    let text = String::from_utf8(cfg.stdout).unwrap();
    assert!(text.contains("enabled_tools = [\"recall\"]\nrequired = true"));
    assert!(text.contains("enabled_tools = [\"propose_memory\"]\nrequired = false"));
    for args in [
        vec!["--print-config", "--with-proposals"],
        vec!["--format", "vscode"],
        vec!["--print-config", "--format", "invalid"],
        vec!["--print-config", "--with-proposals", "--parts", "diary"],
        vec![
            "--print-config",
            "--with-proposals",
            "--parts",
            "library",
            "--episode",
            "e",
        ],
    ] {
        assert!(!run(&args).status.success(), "{args:?}");
    }
    assert_eq!(db.read().unwrap().head, head);
}
#[test]
fn separate_staging_and_recover() {
    let root = tempfile::tempdir().unwrap();
    let db = Journal::create(root.path()).unwrap();
    let head = db.read().unwrap().head;
    let data = proposal(&head);
    let mut first = Inbox::new(db.clone(), "演习", &head).unwrap();
    let mut next = Inbox::new(db.clone(), "演习", &head).unwrap();
    let other = Inbox::new(db.clone(), "手册", &head).unwrap();
    let pending = first.propose(&data).unwrap();
    let id = pending["proposal"].as_str().unwrap();
    assert_eq!(pending, next.propose(&data).unwrap());
    assert_eq!(other.pending().unwrap(), json!({}));
    let mut rival = data.clone();
    rival["title"] = "补充".into();
    let second = next.propose(&rival).unwrap();
    let key = second["proposal"].as_str().unwrap();
    let backup = next.pending().unwrap();
    assert_eq!(db.read().unwrap().head, head);
    let receipt = first.decide(id, true).unwrap();
    assert_eq!(next.decide(id, false).unwrap(), receipt);
    assert_eq!(next.decide(key, true).unwrap_err(), "stale_snapshot");
    let path = fs::read_dir(root.path())
        .unwrap()
        .flatten()
        .map(|e| e.path())
        .find(|p| {
            p.extension().is_some_and(|s| s == "json")
                && p.file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("pending-")
        })
        .unwrap();
    fs::write(&path, canonical(&backup)).unwrap();
    assert_eq!(first.propose(&data).unwrap()["status"], "committed");
    assert_eq!(first.decide(id, true).unwrap(), receipt);
    assert_eq!(db.read().unwrap().commits.len(), 1);
    assert_eq!(next.decide(key, false).unwrap()["status"], "dismissed");
    assert_eq!(next.pending().unwrap(), json!({}));
    let mut reader =
        Reader::new(db.clone(), parts(), json!({"event":"演习"}), Some(&head)).unwrap();
    let packet = reader
        .batch(
            &json!({"queries":["验收方法"]}),
            chrono::Utc::now().fixed_offset(),
        )
        .unwrap();
    let old = &packet["sources"][0];
    assert!(old["body"].as_str().unwrap().contains("合成手册第七节"));
    let mut change = proposal(receipt["head"].as_str().unwrap());
    change["target"] = old["id"].clone();
    assert_eq!(first.propose(&change).unwrap_err(), "unchanged");
    change["body"] = "先核对封面。".into();
    let edit = next.propose(&change).unwrap();
    let edit = edit["proposal"].as_str().unwrap();
    assert_eq!(first.inspect(edit).unwrap()["old"]["id"], old["id"]);
    next.decide(edit, true).unwrap();
    let log = db.read().unwrap();
    let c = &log.commits[1]["changes"][0];
    assert_eq!(c["target"], old["id"]);
    assert_eq!(c["note"]["occurred"], old["occurred"]);
    let mut altered = backup;
    altered[id]["body"] = "被改动的候选".into();
    fs::write(path, canonical(&altered)).unwrap();
    assert_eq!(first.pending().unwrap_err(), "inbox")
}
#[test]
fn review_only_when_requested() {
    let temp = tempfile::tempdir().unwrap();
    let db = Journal::create(temp.path()).unwrap();
    let scope = local_scope();
    let mut add = vec![];
    for id in ["a", "b"] {
        add.push(json!({"op":"add","note":{"id":id,"title":id,"source":"doc","body":"合成记录","part":"library","kind":"claim","event":"核对","occurred":AT,"paths":if id=="b"{json!([["a"]])}else{json!([])}}}));
    }
    db.write(add, &db.read().unwrap().head, "initial", AT)
        .unwrap();
    let log = db.read().unwrap();
    let v = View::build(
        &log,
        instant(AT).unwrap(),
        instant(AT).unwrap(),
        None,
        &parts(),
    )
    .unwrap();
    let target = review::subject(&v, v.row("b").unwrap());
    assert_eq!(target["scope"], scope);
    let provider = |bound: &V| {
        Ok(
            json!({"subject":bound,"author":"alice","verifier":"bob","purpose":"recall","method":"check","credential_at":"2026-02-28T23:59:59Z","verified_at":AT,"expires_at":"2099-02-01T00:00:00Z","method_allowed":true,"credential_active":true}),
        )
    };
    let mut app = Session::from_store(db)
        .unwrap()
        .with_reviewer(Box::new(provider))
        .unwrap();
    let state = app.request(json!({"op":"state"})).unwrap();
    let mut req = json!({"op":"detail","id":"b","config":state["config"],"head":state["head"]});
    assert_eq!(app.request(req.clone()).unwrap()["trust"]["status"], "idle");
    req["inspect_review"] = true.into();
    let trust = app.request(req).unwrap()["trust"].clone();
    assert_eq!(trust["status"], "verified");
    assert_eq!(trust["passed"][1]["id"], "a");
    assert!(!canonical(&trust).contains("alice"));
    let mut receipt = provider(&target).unwrap();
    receipt["verifier"] = "Doc".into();
    assert_eq!(
        review::verdict(&target, &receipt, v.at, "recall"),
        "self_review"
    );
}

fn stream(args: &[&str], rows: &[V]) -> Vec<V> {
    let mut command = Command::new(env!("CARGO_BIN_EXE_lingshu"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = command.stdin.take().unwrap();
    for row in rows {
        writeln!(&mut stdin, "{}", canonical(row)).unwrap()
    }
    drop(stdin);
    let out = command.wait_with_output().unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout)
        .unwrap()
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect()
}
#[test]
fn protocol_scope_and_denial() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().to_str().unwrap();
    let db = Journal::create(dir.path()).unwrap();
    let head = db.read().unwrap().head;
    let req = |id: u64, method: &str, params: V| json!({"jsonrpc":"2.0","id":id,"method":method,"params":params});
    let call =
        |id: u64, tool: &str, args: V| req(id, "tools/call", json!({"name":tool,"arguments":args}));
    let reader = [
        "codex-mcp",
        "--event=演习",
        "--workspace",
        path,
        "--show-titles",
    ];
    let packets = stream(
        &reader,
        &[
            req(
                1,
                "initialize",
                json!({"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"local","version":"1"}}),
            ),
            json!({"jsonrpc":"2.0","method":"notifications/initialized"}),
            req(2, "tools/list", json!({})),
            call(3, "recall", json!({"queries":["验收"]})),
            call(4, "propose_memory", proposal(&head)),
            call(5, "recall", json!({"queries":[],"event":"其他"})),
        ],
    );
    assert_eq!(packets.len(), 5);
    assert_eq!(packets[1]["result"]["tools"][0]["name"], "recall");
    assert_eq!(packets[2]["result"]["isError"], false);
    for packet in &packets[3..] {
        assert_eq!(packet["result"]["isError"], true);
        assert!(!canonical(packet).contains(path));
    }
    let modern = json!({"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}});
    let args = [
        "codex-inbox",
        "serve",
        "--workspace",
        path,
        "--event",
        "演习",
        "--project",
        "local",
        "--owner",
        "owner",
        "--checkpoint",
        &head,
    ];
    let replies = stream(
        &args,
        &[
            req(1, "server/discover", json!({"_meta":modern})),
            req(2, "tools/list", json!({"_meta":modern})),
            req(
                3,
                "tools/call",
                json!({"_meta":modern,"name":"propose_memory","arguments":proposal(&head)}),
            ),
            req(
                4,
                "tools/call",
                json!({"_meta":modern,"name":"approve","arguments":{}}),
            ),
            req(
                5,
                "tools/call",
                json!({"_meta":modern,"name":"propose_memory","arguments":{"approve":true}}),
            ),
        ],
    );
    assert_eq!(replies[0]["result"]["resultType"], "complete");
    for reply in &replies[..2] {
        assert_eq!(reply["result"]["ttlMs"], 0);
        assert_eq!(reply["result"]["cacheScope"], "private");
    }
    assert_eq!(replies[1]["result"]["tools"][0]["name"], "propose_memory");
    assert_eq!(replies[2]["result"]["isError"], false);
    assert!(
        replies[2]["result"]["content"][0]["text"]
            .as_str()
            .unwrap()
            .contains("pending")
    );
    assert_eq!(replies[3]["result"]["isError"], true);
    assert_eq!(replies[4]["result"]["isError"], true);
    assert_eq!(db.read().unwrap().head, head);
    assert_eq!(
        Inbox::new(db, "演习", &head)
            .unwrap()
            .pending()
            .unwrap()
            .as_object()
            .unwrap()
            .len(),
        1
    );
}
