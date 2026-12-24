//! Codex 的回查服务、只写待审项服务和本机交互式审批。
use super::*;
use lingshu_native::{codex::Reader, inbox::Inbox, receipt};
use std::io::{self, IsTerminal};

fn prompt(message: &str) -> Result<String> {
    print!("{message}");
    io::stdout().flush().map_err(|_| "output")?;
    let mut line = String::new();
    io::stdin().read_line(&mut line).map_err(|_| "input")?;
    Ok(line.trim().to_owned())
}
fn lines(row: &V) -> Vec<&str> {
    std::iter::once(row["title"].as_str().unwrap_or_default())
        .chain(row["body"].as_str().unwrap_or_default().lines())
        .collect()
}
fn review(inbox: &mut Inbox) -> Result<()> {
    check(
        io::stdin().is_terminal() && io::stdout().is_terminal(),
        "terminal",
    )?;
    let items = inbox.pending()?;
    let entries = items.as_object().unwrap();
    if entries.is_empty() {
        println!("没有待确认的经验。");
        return Ok(());
    }
    println!(
        "图书馆 · 项目 {} · 持有人 {} · 事项 {}",
        inbox.scope()["project"],
        inbox.scope()["owner"],
        inbox.event()
    );
    for (i, item) in entries.values().enumerate() {
        println!(
            "{}  {}  {}",
            i + 1,
            if item.get("target").is_some() {
                "修订"
            } else {
                "新增"
            },
            item["title"]
        )
    }
    let choice = prompt("选择编号，直接回车退出 > ")?;
    let Some((id, data)) = entries
        .iter()
        .enumerate()
        .find(|(i, _)| choice == (i + 1).to_string())
        .map(|(_, pair)| pair)
    else {
        return Ok(());
    };
    println!("候选 {id}\n基于 {}\n理由　{}", data["head"], data["why"]);
    println!("请自行核对出处。以下引文仅为待审资料，保存后将作为持有人陈述参与召回。");
    let allowed = match inbox.inspect(id) {
        Ok(check) if check["status"] == "committed" => {
            println!(
                "此前已写入，恢复回执 {}",
                canonical(&inbox.decide(id, true)?)
            );
            return Ok(());
        }
        Ok(check) => {
            let after = lines(&check["next"]);
            if !check["old"].is_null() {
                let before = lines(&check["old"]);
                println!(
                    "原件 {}\n│ {}\n逐行差异",
                    check["old"]["id"],
                    before.join("\n│ ")
                );
                for i in 0..before.len().max(after.len()) {
                    if before.get(i) == after.get(i) {
                        continue;
                    }
                    if let Some(line) = before.get(i) {
                        println!("-{line}")
                    }
                    if let Some(line) = after.get(i) {
                        println!("+{line}")
                    }
                }
            }
            println!("待保存全文\n│ {}", after.join("\n│ "));
            true
        }
        Err("stale_snapshot" | "target" | "unchanged" | "existing_title") => {
            println!(
                "账本已变化或原件不适用。请退回后重新查证。\n{}",
                canonical(data)
            );
            false
        }
        Err(e) => return Err(e),
    };
    let code = &id[..12];
    let yes = if allowed {
        format!("保存请输入 yes {code}，")
    } else {
        String::new()
    };
    let reply = prompt(&format!("{yes}退回请输入 no {code}，回车保留待办 > "))?;
    let accept = allowed && reply == format!("yes {code}");
    if accept || reply == format!("no {code}") {
        let result = inbox.decide(id, accept)?;
        println!(
            "{} {}",
            if result["status"] == "committed" {
                "已保存"
            } else {
                "已退回"
            },
            canonical(&result)
        );
    } else {
        println!("未处理。")
    }
    Ok(())
}
/// 功能名：选择项目查询或候选入口。适用条件：显式的本机库、事项和受支持的参数。
/// 子功能：限制配置格式与提案范围，分开查询、提案和持有人复核。不适用条件：不给远端工具审批权。
pub(super) fn run(inbox: bool, args: &[String]) -> Result<i32> {
    if args == ["--help"] || args == ["-h"] {
        println!(
            "灵枢 · 项目回查\n  codex-mcp --workspace <目录> --event <事项> [--project <项目>] [--owner <持有人>] [--checkpoint <版本>] [--bytes <预算>] [--parts <部件>…]\n  绑定可选 --checklist <清单> 或 --work-pin <工作位置> 或 --work-job <分工单> 或 --episode <经历> [--participant <人物>] [--include-inputs | --questions]\n  不绑定时可用 --show-titles 和 --value-route。后者按五维价值和近期调阅热度分配预算。另加 --heat-dir <库外已建私人绝对目录> 可跨连接保存命中摘要和时间，资料库仍保持只读。仅选择一种操作 --print-config 、 --print-guidance 、 --preview 、 --verify-run 、 --resolve-run 。省略时启动读取服务。\n  codex-inbox serve|review --workspace <目录> --project <项目> --owner <持有人> --event <事项> --checkpoint <版本>"
        );
        if !inbox {
            println!(
                "  --print-config [--format toml|mcpServers|vscode] [--with-proposals]，提案仅限普通查询且 --parts 须显式包含 library。"
            );
        }
        return Ok(0);
    }
    let mut names = vec!["workspace", "project", "owner", "event", "checkpoint"];
    if inbox {
        let a = Options::parse(args, &names, &[])?;
        check(
            a.pos.len() == 1 && matches!(a.pos[0].as_str(), "serve" | "review"),
            "argument",
        )?;
        for k in &names {
            a.req(k)?;
        }
        let store = Journal::select(Path::new(a.req("workspace")?), a.scope(), false)?;
        let mut inbox = Inbox::new(store, a.req("event")?, a.req("checkpoint")?)?;
        if a.pos[0] == "serve" {
            inbox.serve()?
        } else {
            review(&mut inbox)?
        }
        return Ok(0);
    }
    names.extend([
        "format",
        "bytes",
        "parts",
        "heat-dir",
        "work-pin",
        "work-job",
        "checklist",
        "episode",
        "participant",
    ]);
    let modes = [
        "print-config",
        "print-guidance",
        "preview",
        "verify-run",
        "resolve-run",
    ];
    let mut flags = modes.to_vec();
    flags.extend([
        "questions",
        "include-inputs",
        "show-titles",
        "value-route",
        "with-proposals",
    ]);
    let a = Options::parse(args, &names, &flags)?;
    let has = |k: &str| a.get(k).is_some();
    check(
        a.pos.is_empty() && modes.iter().filter(|k| has(k)).count() <= 1,
        "argument",
    )?;
    let parts = if has("parts") {
        a.parts()?
    } else {
        vec!["diary".into(), "library".into(), "contacts".into()]
    };
    let proposals = has("with-proposals");
    let format = a.get("format").unwrap_or("toml");
    check(
        (!proposals && !has("format") || has("print-config"))
            && matches!(format, "toml" | "mcpServers" | "vscode")
            && (!proposals || has("parts") && parts.iter().any(|p| p == "library")),
        "argument",
    )?;
    let limit = a.number("bytes", 8192, 65536)?;
    let options = json!({"event":a.req("event")?,"max_bytes":limit,"show_titles":has("show-titles"),"value_route":has("value-route"),"heat_dir":a.get("heat-dir"),"questions":has("questions"),"include_inputs":has("include-inputs"),
        "episode":a.get("episode"),"participant":a.get("participant"),"job":a.get("work-job"),"pin":a.get("work-pin"),"checklist":a.get("checklist")});
    let store = Journal::select(Path::new(a.req("workspace")?), a.scope(), false)?;
    let mut reader = Reader::new(store, parts, options, a.get("checkpoint"))?;
    let tool = reader.name();
    let episode = tool == "read_episode";
    let questions = reader.questions();
    check(!has("resolve-run") || questions, "argument")?;
    check(
        !has("verify-run") || episode || tool == "check_handoff",
        "argument",
    )?;
    check(!has("preview") || tool != "recall", "argument")?;
    if has("print-config") {
        println!(
            "{}",
            reader.config(
                &std::env::current_exe().map_err(|_| "options")?,
                format,
                proposals
            )?
        );
    } else if has("print-guidance") {
        println!("{}", reader.guidance()?);
    } else if has("preview") || has("verify-run") || has("resolve-run") {
        let mut raw = vec![];
        if !has("preview") {
            io::stdin()
                .take(receipt::MAX_LOG as u64 + 1)
                .read_to_end(&mut raw)
                .map_err(|_| "input")?;
        }
        let (output, failed) = reader.respond(&json!({}));
        if failed || has("preview") {
            println!("{output}");
            return Ok(i32::from(failed));
        }
        let (result, ok) = if has("resolve-run") {
            let out = receipt::resolve(&raw, &output, tool, limit)?;
            let ok = out["source"] == "checked_reply";
            (out, ok)
        } else {
            let out = receipt::verify(&raw, &output, tool, episode, questions);
            let ok = out["status"]
                == if questions {
                    "questions_checked"
                } else if episode {
                    "episode_checked"
                } else {
                    "checked"
                };
            (out, ok)
        };
        println!("{}", canonical(&result));
        return Ok(i32::from(!ok));
    } else {
        reader.serve()?
    }
    Ok(0)
}
