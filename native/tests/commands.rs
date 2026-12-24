use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    path::Path,
    process::{Command, Stdio},
};
use tempfile::tempdir;

/// 功能名：验收命令行帮助和参数分隔。适用条件：普通用户未选库或只想看帮助。
/// 子功能：覆盖全部原入口和两级子命令，拒绝未知命令，不读标准输入或新建资料。不适用条件：不启动外部宿主。
#[test]
fn usage_does_not_touch_storage() {
    let root = tempdir().unwrap();
    let run = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_lingshu"))
            .current_dir(root.path())
            .args(args)
            .output()
            .unwrap()
    };
    for key in [
        "skill",
        "access",
        "originals",
        "managed",
        "init",
        "studio",
        "status",
        "compare",
        "lookup",
        "context",
        "work",
        "turns",
        "submit",
        "catalog",
        "find",
        "omit",
        "reading",
        "handover",
        "skills",
        "try-turns",
        "dsh-mcp",
        "dsh-bridge",
    ] {
        for flag in ["-h", "--help"] {
            let result = run(&[key, flag]);
            assert!(
                result.status.success() && result.stderr.is_empty(),
                "{key} {flag}"
            );
            assert!(
                String::from_utf8(result.stdout)
                    .unwrap()
                    .contains(&format!("lingshu {key}"))
            );
        }
    }
    let nested = run(&["skill", "run", "-h"]);
    assert!(
        String::from_utf8(nested.stdout)
            .unwrap()
            .contains("--require-result")
    );
    assert!(
        run(&["init", "--workspace", "样本", "--help"])
            .status
            .success()
    );
    assert!(root.path().read_dir().unwrap().next().is_none());
    let bad = run(&["不存在", "--help"]);
    assert_eq!(bad.status.code(), Some(2));
    assert!(bad.stdout.is_empty() && !bad.stderr.is_empty());
    let phrase = run(&["skill", "find", "--", "--help"]);
    assert!(phrase.status.success() && serde_json::from_slice::<Value>(&phrase.stdout).is_ok());
}
/// 功能名：启动真实二进制。适用条件：显式输入与预期状态。
/// 子功能：检查退出码，解码对应输出。不适用条件：不调用旧程序。
fn run(dir: &Path, args: &[&str], data: &str, ok: bool) -> Value {
    let mut c = Command::new(env!("CARGO_BIN_EXE_lingshu"))
        .args(args)
        .arg(if args[0] == "originals" {
            "--home"
        } else {
            "--workspace"
        })
        .arg(dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    c.stdin.take().unwrap().write_all(data.as_bytes()).unwrap();
    let out = c.wait_with_output().unwrap();
    assert_eq!(
        out.status.success(),
        ok,
        "{:?} {}",
        args,
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(if ok { &out.stdout } else { &out.stderr }).unwrap()
}
/// 功能名：检验完整提交与维护路径。适用条件：两个隔离的合成库。
/// 子功能：初始化、登记、比较、查回执、校验升级票据和损坏保护。不适用条件：不访问生产文件。
#[test]
fn manage() {
    let a = tempdir().unwrap();
    let b = tempdir().unwrap();
    let p = a.path();
    let first = run(p, &["init"], "", true);
    assert_eq!(first["revision"], 0);
    run(b.path(), &["init"], "", true);
    let changes=json!([{"op":"add","note":{"part":"diary","id":"aa","kind":"event","body":"已检查","title":"开会","event":"会议","source":"self","occurred":"2020-03-01T05:00:00+08:00"}}]).to_string();
    let write = [
        "submit",
        "--expected",
        first["head"].as_str().unwrap(),
        "--token",
        "a1",
    ];
    let receipt = run(p, &write, &changes, true);
    assert_eq!(run(p, &write, &changes, true)["duplicate"], true);
    assert_eq!(run(p, &["status"], "", true)["head"], receipt["digest"]);
    assert_eq!(
        run(p, &["lookup", "--token", "a1"], "", true)["revision"],
        1
    );
    assert_eq!(
        run(p, &["compare", b.path().to_str().unwrap()], "", true)["relation"],
        "older"
    );
    assert_eq!(
        run(p, &["status", "--checkpoint", "forged"], "", false)["error"],
        "history_changed"
    );
    let plan = run(p, &["originals", "personal", "plan"], "", true);
    assert_eq!(plan["documents"], 1);
    let key = plan["ticket"].as_str().unwrap();
    assert_eq!(
        run(
            p,
            &["originals", "personal", "verify", "--expect", key],
            "",
            true
        )["status"],
        "MATCHED"
    );
    assert_eq!(
        run(
            p,
            &["originals", "personal", "index", "--expect", key],
            "",
            true
        )["status"],
        "INDEXED"
    );
    assert_eq!(
        run(
            p,
            &["originals", "personal", "apply", "--expect", "unknown"],
            "",
            false
        )["error"],
        "stale_snapshot"
    );
    fs::write(p.join("journal.json"), "{}").unwrap();
    run(p, &["status"], "", false);
}

/// 功能名：验证按时点检索的命令入口。适用条件：自动清理的独立工作区。
/// 子功能：登记、筛选、检索、遗忘试算、阅读及在场行去重。不适用条件：不读写已有资料。
#[test]
fn query_commands() {
    let temp = tempdir().unwrap();
    let p = temp.path();
    let d = run(p, &["init"], "", true);
    let c=json!([{"op":"add","note":{"id":"n","part":"diary","kind":"message","title":"远行","body":"行程","source":"self","event":"出发","occurred":"2023-06-01T00:00:00Z"}}]).to_string();
    run(
        p,
        &[
            "submit",
            "--expected",
            d["head"].as_str().unwrap(),
            "--token",
            "a",
        ],
        &c,
        true,
    );
    assert_eq!(
        run(
            p,
            &["catalog", "--filters-stdin"],
            r#"{"include":{"part":["diary"]}}"#,
            true
        )["ids"],
        json!(["n"])
    );
    assert_eq!(
        run(p, &["find", "--part", "diary", "远行"], "", true)["hits"][0]["document"]["body"],
        "行程"
    );
    assert_eq!(
        run(p, &["omit", "n"], "", true)["impact"]["lost"],
        json!(["n"])
    );
    assert_eq!(run(p, &["skills"], "", true), json!([]));
    assert_eq!(run(p, &["reading", "n"], "", true)["body_bytes"], 6);
    let q = run(
        p,
        &["context", "--event", "出发", "--require", "n"],
        "",
        true,
    );
    assert_eq!(
        run(
            p,
            &[
                "context",
                "--event",
                "出发",
                "--require",
                "n",
                "--present-stdin"
            ],
            q["append"].as_str().unwrap(),
            true
        )["added"],
        json!([])
    );
    assert_eq!(
        run(p, &["handover", "出发"], "", true)["parts"][0]["state"],
        "blocked"
    );
}
