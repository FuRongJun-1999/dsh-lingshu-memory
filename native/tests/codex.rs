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
            "--value-route",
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
            assert_eq!(
                args.contains(&json!("--value-route")),
                name == "lingshu_studio"
            );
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
    for flag in ["--checklist", "--work-pin", "--work-job", "--episode"] {
        assert!(
            !run(&["--print-config", "--value-route", flag, "x"])
                .status
                .success()
        );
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
/// 功能名：核对连接内的调阅热度。适用条件：固定时钟、同一合成库和两个独立宿主。
/// 子功能：同窗去重，标题不计热度，九十天后冷却，默认顺序保持不变。不适用条件：不读写工作台活动库。
#[test]
fn value_route_is_scoped_to_verified_batches() {
    let temp = tempfile::tempdir().unwrap();
    let db = Journal::create(temp.path()).unwrap();
    let mut changes = vec![];
    for (id, title) in [("key", "关键步骤"), ("first", "起点"), ("last", "终点")] {
        changes.push(
            json!({"op":"add","note":{"id":id,"title":title,"source":"doc",
            "body":"演习","part":"library","kind":"claim","event":"核对","occurred":AT,
            "tags":if id=="key"{vec!["生存关键"]}else{vec![]}}}),
        );
    }
    db.write(changes, &db.read().unwrap().head, "initial", AT)
        .unwrap();
    let head = db.read().unwrap().head;
    let open = |route| {
        Reader::new(
            db.clone(),
            parts(),
            json!({"event":"核对","show_titles":true,"value_route":route}),
            Some(&head),
        )
        .unwrap()
    };
    let mut reader = open(true);
    let now = instant(AT).unwrap();
    let titles = json!({"queries":[]});
    let default = open(false).batch(&titles, now).unwrap();
    assert_eq!(default["title_hints"], json!(["终点", "起点", "关键步骤"]));
    assert!(default.get("routing").is_none());
    assert!(
        reader.tool()["description"]
            .as_str()
            .unwrap()
            .contains("不能推断已独立核实")
    );
    let cold = reader.batch(&titles, now).unwrap();
    assert_eq!(cold["title_hints"], json!(["关键步骤", "终点", "起点"]));
    assert_eq!(cold["routing"][0]["grade"], "critical");
    assert_eq!(cold, reader.batch(&titles, now).unwrap());
    for _ in 0..5 {
        let packet = reader
            .batch(&json!({"queries":["起点","不存在"]}), now)
            .unwrap();
        assert_eq!(packet["routing"][0]["eligibility"], "readable");
        assert!(packet["routing"][1].is_null());
    }
    let hot = reader.batch(&titles, now).unwrap();
    assert_eq!(hot["title_hints"], json!(["关键步骤", "起点", "终点"]));
    assert_eq!(hot["routing"][1]["heat"], 0.2);
    assert_eq!(hot["routing"][1]["eligibility"], "hint");
    assert!(hot["routing"][1].get("belief").is_none());
    assert_eq!(open(true).batch(&titles, now).unwrap(), cold);
    assert_eq!(
        reader
            .batch(&titles, now - chrono::Duration::seconds(1))
            .unwrap()["title_hints"],
        V::Null
    );
    assert_eq!(
        reader
            .batch(&titles, now + chrono::Duration::days(90))
            .unwrap()["title_hints"],
        cold["title_hints"]
    );
    assert_eq!(db.read().unwrap().head, head);
}

/// 功能名：验证关键前提和复用计数。适用条件：同一事项含多条可达路径和重复来源。
/// 子功能：关键等级只沿共有前提传递，重建与取得分档，跨事项引用不计入复用。不适用条件：不把引用当成独立核验。
#[test]
fn value_route_tracks_only_required_dependencies() {
    let temp = tempfile::tempdir().unwrap();
    let db = Journal::create(temp.path()).unwrap();
    let mut changes = vec![];
    for id in [
        "root", "x", "y", "z", "p", "w", "single", "a", "b", "c", "other",
    ] {
        let mut note = json!({"id":id,"title":id,"source":"doc","body":"同文",
            "part":"library","kind":"claim","event":"核对","occurred":AT});
        match id {
            "x" => note["paths"] = json!([["root"]]),
            "y" => note["cost"] = json!({"acquisition":900}),
            "z" => note["cost"] = json!({"rebuild":60}),
            "p" => {
                note["tags"] = json!(["生存关键"]);
                note["paths"] = json!([["x", "y"], ["x", "z"]]);
            }
            "a" | "b" | "c" | "other" => {
                note["source"] = if id == "c" { "b" } else { id }.into();
                note["paths"] = if id == "a" {
                    json!([["w"]])
                } else {
                    json!([["w", "single"]])
                };
                if id == "other" {
                    note["event"] = "外部".into();
                }
            }
            _ => {}
        }
        changes.push(json!({"op":"add","note":note}));
    }
    db.write(changes, &db.read().unwrap().head, "initial", AT)
        .unwrap();
    let mut reader = Reader::new(
        db,
        parts(),
        json!({"event":"核对","value_route":true}),
        None,
    )
    .unwrap();
    let packet = reader
        .batch(
            &json!({"queries":["root","x","y","z","p","w"]}),
            instant(AT).unwrap(),
        )
        .unwrap();
    let desc = &packet["routing"];
    for i in [0, 1] {
        assert_eq!(desc[i]["reason"], "critical_dependency");
    }
    assert_eq!(desc[2]["grade"], "useful");
    assert_eq!(desc[2]["reason"], "acquisition");
    assert_eq!(desc[3]["grade"], "high");
    assert_eq!(desc[3]["reason"], "rebuild");
    assert_eq!(desc[4]["reason"], "critical");
    assert_eq!(desc[5]["reason"], "reuse");
    assert_eq!(desc[5]["grade"], "high");
    let single = reader
        .batch(&json!({"queries":["single"]}), instant(AT).unwrap())
        .unwrap();
    assert_eq!(single["routing"][0]["grade"], "useful");
    assert_eq!(single["routing"][0]["reason"], "reuse");
}

/// 功能名：核对组合交付的字节边界。适用条件：两个查询共享依据，另有更大的独立目标。
/// 子功能：按完整序列化包计算上限，少一字节时保留完整证据，说明不得挤占原件。不适用条件：不估算令牌数。
#[test]
fn value_route_respects_shared_proof_budget() {
    let temp = tempfile::tempdir().unwrap();
    let db = Journal::create(temp.path()).unwrap();
    let entries = [
        ("x", "长资料", "甲".repeat(100)),
        ("p", "共同依据", "转义\"\n".to_owned()),
        ("a", "短资料甲", "一".to_owned()),
        ("b", "短资料乙", "二".to_owned()),
    ];
    let changes = entries
        .into_iter()
        .map(|(id, title, body)| {
            let paths = if matches!(id, "a" | "b") {
                json!([["p"]])
            } else {
                json!([])
            };
            json!({"op":"add","note":{"id":id,"title":title,"source":"doc","body":body,
            "part":"library","kind":"claim","event":"核对","occurred":AT,"paths":paths}})
        })
        .collect();
    db.write(changes, &db.read().unwrap().head, "initial", AT)
        .unwrap();
    let read = |route: bool, limit: usize| {
        let args = json!({"event":"核对","value_route":route,"max_bytes":limit});
        Reader::new(db.clone(), parts(), args, None)
            .unwrap()
            .batch(
                &json!({"queries":["长资料","短资料甲","短资料乙"]}),
                instant(AT).unwrap(),
            )
            .unwrap()
    };
    let mut expected = read(false, 8192);
    expected["results"][0] = json!({"query":"长资料","status":"budget"});
    expected["sources"]
        .as_array_mut()
        .unwrap()
        .retain(|row| row["id"] != "x");
    assert_eq!(expected["sources"].as_array().unwrap().len(), 3);
    let limit = canonical(&expected).len();
    assert_eq!(read(false, limit)["sources"][0]["id"], "x");
    assert_eq!(read(true, limit), expected);
    let cut = read(true, limit - 1);
    assert!(canonical(&cut).len() < limit);
    assert_eq!(
        cut["results"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|row| row["status"] == "found")
            .count(),
        1
    );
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
