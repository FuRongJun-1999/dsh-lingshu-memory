//! 旧资料核对、候选审批及试迁。拒绝时仅披露状态和是否有写入可能。
use super::*;
use lingshu_native::{
    legacy::{
        self,
        frozen::{CHUNK, CopySpec},
    },
    managed,
};
use std::path::PathBuf;
pub const NAMES: &[&str] = &[
    "legacy",
    "legacy-history",
    "legacy-network",
    "legacy-compare",
    "legacy-plan",
    "graph-review",
    "graph-stage",
    "legacy-import",
    "managed-import",
];

fn file(a: &Options) -> Result<&Path> {
    check(a.pos.len() == 1, "argument")?;
    Ok(Path::new(&a.pos[0]))
}
fn source<'a>(a: &'a Options, mark: &str) -> Result<CopySpec<'a>> {
    Ok(CopySpec {
        root: Path::new(a.req("root")?),
        manifest: Path::new(a.req("manifest")?),
        digest: a.req(mark)?,
    })
}
fn optional(a: &Options, k: &str) -> Result<Option<usize>> {
    a.get(k).map(|_| a.number(k, 0, usize::MAX)).transpose()
}
fn list(a: &Options, k: &str) -> Vec<PathBuf> {
    a.many(k).into_iter().map(PathBuf::from).collect()
}
fn managed_import(args: &[String]) -> Result<V> {
    let cmd = args.first().ok_or("argument")?.as_str();
    check(
        matches!(
            cmd,
            "inspect" | "dry-run" | "apply" | "resume" | "verify" | "rollback"
        ),
        "argument",
    )?;
    let mut names = vec![];
    let mut flags = vec![];
    if cmd != "rollback" {
        names.extend(["root", "manifest", "sha256"])
    }
    if cmd != "inspect" {
        names.extend(["home", "account", "subject", "session"]);
        if cmd != "rollback" {
            names.extend(["approval", "approval-sha256", "batch-size"])
        }
        if cmd != "dry-run" {
            names.push("ticket")
        }
        if matches!(cmd, "apply" | "resume") {
            names.push("stop-after");
            flags.push("verify-stored")
        }
    }
    let a = Options::parse(&args[1..], &names, &flags)?;
    check(a.pos.is_empty(), "argument")?;
    if cmd == "inspect" {
        return legacy::inspect_managed(source(&a, "sha256")?);
    }
    let account = managed::Records::open(
        Path::new(a.req("home")?),
        a.req("account")?,
        a.req("subject")?,
        a.req("session")?,
    )?;
    if cmd == "rollback" {
        return managed::rollback_import(&account, a.req("ticket")?);
    }
    if cmd != "dry-run" {
        a.req("ticket")?;
    }
    let (plan, report) = legacy::ManagedImport {
        source: source(&a, "sha256")?,
        account: &account,
        approval: Path::new(a.req("approval")?),
        approval_digest: a.req("approval-sha256")?,
        batch_size: a.number("batch-size", 256, usize::MAX)?,
    }
    .prepare()?;
    let Some(plan) = plan.filter(|_| cmd != "dry-run") else {
        return Ok(report);
    };
    check(a.req("ticket")? == plan.ticket(), "ticket")?;
    plan.execute_checked(
        cmd,
        optional(&a, "stop-after")?,
        a.get("verify-stored").is_some(),
    )
}
fn import(args: &[String]) -> Result<V> {
    let cmd = args.first().ok_or("argument")?.as_str();
    let mut names = vec!["home"];
    let dry = matches!(cmd, "plan" | "dry-run");
    if !dry {
        names.push("ticket")
    }
    match cmd {
        "plan" | "dry-run" | "apply" | "resume" | "verify" => names.extend([
            "root",
            "manifest",
            "digest",
            "approval",
            "approval-digest",
            "origin",
            "origin-digest",
        ]),
        "status" | "rollback" => names.push("scope"),
        "handoff" => names.extend(["scope", "head", "start", "limit"]),
        _ => return Err("argument"),
    }
    let a = Options::parse(&args[1..], &names, &[])?;
    check(a.pos.is_empty(), "argument")?;
    let home = Path::new(a.req("home")?);
    let ticket = if dry { "" } else { a.req("ticket")? };
    match cmd {
        "status" => legacy::status(home, a.req("scope")?, ticket),
        "rollback" => legacy::rollback(home, a.req("scope")?, ticket),
        "handoff" => legacy::handoff(
            home,
            a.req("scope")?,
            ticket,
            a.req("head")?,
            a.number("start", 1, usize::MAX)?,
            a.number("limit", 64, 128)?,
        ),
        _ => {
            let origin = a.get("origin").map(Path::new);
            check(
                origin.is_some() == a.get("origin-digest").is_some(),
                "argument",
            )?;
            let (batch, report) = legacy::Import {
                source: source(&a, "digest")?,
                home,
                approval: Path::new(a.req("approval")?),
                approval_digest: a.req("approval-digest")?,
                origin: origin.zip(a.get("origin-digest")),
            }
            .prepare()?;
            if let Some(batch) = batch.filter(|_| !dry) {
                batch.transfer(cmd, ticket)
            } else {
                Ok(report)
            }
        }
    }
}
fn dispatch(op: &str, args: &[String]) -> Result<V> {
    match op {
        "legacy" => {
            let a = Options::parse(args, &["find"], &[])?;
            legacy::preview(file(&a)?, a.get("find"))
        }
        "legacy-history" | "legacy-network" => {
            let a = Options::parse(args, &["root", "manifest", "digest"], &[])?;
            check(a.pos.is_empty(), "argument")?;
            let copy = source(&a, "digest")?;
            let files = copy.inventory()?;
            let mut report = if op == "legacy-network" {
                legacy::inspect_network(&files)?
            } else {
                legacy::scan(&files, &Default::default(), None)?.1
            };
            report["manifest_sha256"] = copy.digest.into();
            Ok(report)
        }
        "legacy-compare" => {
            let a = Options::parse(
                args,
                &[
                    "before-root",
                    "before-manifest",
                    "before-digest",
                    "after-root",
                    "after-manifest",
                    "after-digest",
                    "known-additions",
                ],
                &[],
            )?;
            check(a.pos.is_empty(), "argument")?;
            let get = |k: &str| -> Result<CopySpec<'_>> {
                Ok(CopySpec {
                    root: Path::new(a.req(&format!("{k}-root"))?),
                    manifest: Path::new(a.req(&format!("{k}-manifest"))?),
                    digest: a.req(&format!("{k}-digest"))?,
                })
            };
            let known = a
                .get("known-additions")
                .and_then(|s| s.split_once('\0'))
                .map(|(f, h)| (Path::new(f), h));
            legacy::compare(get("before")?, get("after")?, known)
        }
        "legacy-plan" => {
            let a = Options::parse(
                args,
                &[
                    "root", "manifest", "digest", "batch", "budget", "sample", "start", "stop",
                    "receipt",
                ],
                &["partitions", "references"],
            )?;
            check(a.pos.len() == 1, "argument")?;
            legacy::Plan {
                source: source(&a, "digest")?,
                batch: a.number("batch", 512, 4096)?,
                budget: a.number("budget", 32 * CHUNK, 32 * CHUNK)?,
                sample: a.number("sample", 0, 4096)?,
                start: a.number("start", 1, usize::MAX)?,
                stop: optional(&a, "stop")?,
                receipts: list(&a, "receipt"),
                partitions: a.get("partitions").is_some(),
                references: a.get("references").is_some(),
            }
            .run(&a.pos[0])
        }
        "legacy-import" => import(args),
        "managed-import" => managed_import(args),
        "graph-review" => {
            let a = Options::parse(args, &["retained", "case", "journal", "catalog"], &[])?;
            let p = |k: &str| a.get(k).map(Path::new);
            legacy::inspect_graph(
                file(&a)?,
                p("retained"),
                p("case"),
                p("journal"),
                p("catalog"),
            )
        }
        "graph-stage" => {
            let a = Options::parse(args, &["action", "vault", "join"], &[])?;
            legacy::graph_stage(
                file(&a)?,
                a.get("action").unwrap_or("plan"),
                a.get("vault").map(Path::new),
                &list(&a, "join"),
            )
        }
        _ => Err("argument"),
    }
}
fn rejected(op: &str, args: &[String], error: &str) -> (V, i32) {
    if op == "managed-import" {
        return (json!({"activation":"BLOCK","status":"RECHECK"}), 2);
    }
    if matches!(op, "legacy" | "graph-review" | "graph-stage") || error == "argument" {
        eprintln!(
            "{}",
            match error {
                "withdrawal_conflict" => "同一试迁仓已有撤回凭据，请暂停并复核。",
                "withdrawal_evidence_missing" => "撤回凭据缺失，请核对原件和历史批次。",
                "argument" => "参数不完整或不能同时使用，请查看命令帮助。",
                _ => "无法核对输入或批次状态，请保留原件和暂存目录。未切换工作台。",
            }
        );
        return (V::Null, 2);
    }
    let writing = op == "legacy-import"
        && args
            .first()
            .is_some_and(|s| matches!(s.as_str(), "apply" | "resume" | "rollback"));
    (
        json!({"status":"BLOCK","activation":"BLOCK","written":if writing{json!("UNKNOWN")}else{json!(0)}}),
        1,
    )
}
pub fn run(op: &str, args: &[String]) -> i32 {
    if args.iter().any(|s| matches!(s.as_str(), "-h" | "--help")) {
        let usage = match op {
            "legacy" => "<会话副本> [--find 原话]",
            "legacy-compare" => {
                "--before-root 目录 --before-manifest 清单 --before-digest 摘要 --after-root 目录 --after-manifest 清单 --after-digest 摘要 [--known-additions 列表 摘要]"
            }
            "legacy-plan" => {
                "dry-run|resume|verify|review --root 目录 --manifest 清单 --digest 摘要 [--batch 条数] [--budget 字节] [--sample 条数] [--start 批号] [--stop 批号] [--receipt 回执] [--partitions] [--references]"
            }
            "legacy-import" => {
                "plan|dry-run|apply|resume|verify --home 目标 --root 目录 --manifest 清单 --digest 摘要 --approval 批准单 --approval-digest 摘要 [--origin 证明 --origin-digest 摘要] [--ticket 票据]\n  status|rollback|handoff --home 目标 --scope 范围 --ticket 票据 [--head 版本 --start 起点 --limit 条数]"
            }
            "managed-import" => {
                "inspect|dry-run|apply|resume|verify|rollback [--root 目录 --manifest 清单 --sha256 摘要] [--home 目标 --account 账户 --subject 主体 --session 会话] [--approval 同意书 --approval-sha256 摘要 --batch-size 条数] [--ticket 票据] [--stop-after 批数] [--verify-stored]"
            }
            "graph-review" => {
                "<导出副本> [--retained 留存件] [--case 案例 --journal 账本] [--catalog 目录]"
            }
            "graph-stage" => {
                "<清单> [--action plan|stage|verify|rollback] [--vault 试迁仓] [--join 其他清单]"
            }
            _ => "--root 目录 --manifest 清单 --digest 摘要",
        };
        println!("lingshu {op} {usage}");
        return 0;
    }
    let (report, code) = match dispatch(op, args) {
        Ok(v) => {
            let code = match op {
                "legacy-compare" if v["status"] != "MATCH" => 3,
                "legacy-plan" if args.iter().any(|a| a == "review") => 3,
                "legacy-import" | "managed-import"
                    if v["status"] == "DEFER" || v["status"] == "RECHECK" =>
                {
                    2
                }
                _ => 0,
            };
            (v, code)
        }
        Err(e) => rejected(op, args, e),
    };
    if !report.is_null() {
        let out = if matches!(op, "legacy-plan" | "managed-import" | "graph-stage") {
            legacy::ascii(&report)
        } else {
            canonical(&report)
        };
        if op == "legacy-plan" && out.len() >= 32 * CHUNK {
            println!("{}", canonical(&rejected(op, args, "split").0));
            return 1;
        }
        println!("{out}")
    }
    code
}
