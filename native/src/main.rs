//! 命令行与桌面共用原生内核。标准输出只承载本次结果。
use lingshu_native::turns::{self, Cost, Owner, TurnSession};
use lingshu_native::{Journal, Result, canonical, check, now, stamp, strict_json, view::supported};
use lingshu_native::{
    catalog::Catalog,
    instant, reading,
    search::{self, Query},
    view::View,
};
use serde_json::{Value as V, json};
use std::{
    collections::BTreeMap,
    io::{BufRead, Read, Write},
    path::Path,
};

#[path = "cli/access.rs"]
mod access_cli;
#[path = "cli/codex.rs"]
mod codex_cli;
#[path = "cli/dsh.rs"]
mod dsh_cli;
#[path = "cli/legacy.rs"]
mod legacy_cli;
#[derive(Default)]
struct Options {
    opts: BTreeMap<String, String>,
    pos: Vec<String>,
}
impl Options {
    /// 功能名：解析命令的显式选项。适用条件：已确定子命令。
    /// 子功能：拒绝重复选项、未知键与缺失值。不适用条件：不解析外部脚本。
    fn parse(args: &[String], names: &[&str], flags: &[&str]) -> Result<Self> {
        let mut result = Self::default();
        let mut it = args.iter().peekable();
        while let Some(a) = it.next() {
            if a == "--" {
                result.pos.extend(it.cloned());
                break;
            }
            if let Some(name) = a.strip_prefix("--") {
                if let Some((key, value)) = name.split_once('=') {
                    if matches!(key, "read-scope" | "receipt" | "join")
                        && names.contains(&key)
                        && let Some(existing) = result.opts.get_mut(key)
                    {
                        existing.push('\0');
                        existing.push_str(value);
                        continue;
                    }
                    check(
                        names.contains(&key)
                            && !matches!(key, "alias" | "known-additions")
                            && result.opts.insert(key.into(), value.into()).is_none(),
                        "argument",
                    )?;
                    continue;
                }
                let value = if flags.contains(&name) {
                    "true".into()
                } else {
                    check(names.contains(&name), "argument")?;
                    if name == "optional" && it.peek().is_none_or(|s| s.starts_with("--")) {
                        check(
                            result.opts.insert(name.into(), String::new()).is_none(),
                            "argument",
                        )?;
                        continue;
                    }
                    let mut next = it
                        .next()
                        .filter(|s| !s.starts_with("--"))
                        .ok_or("argument")?
                        .clone();
                    if matches!(name, "alias" | "known-additions") {
                        let second = it
                            .next()
                            .filter(|s| !s.starts_with("--"))
                            .ok_or("argument")?;
                        next.push('\0');
                        next.push_str(second)
                    }
                    if matches!(
                        name,
                        "topic" | "related" | "alias" | "read-scope" | "receipt" | "join"
                    ) && let Some(existing) = result.opts.get_mut(name)
                    {
                        existing.push('\0');
                        existing.push_str(&next);
                        continue;
                    }
                    if matches!(name, "parts" | "require" | "optional" | "channels") {
                        while let Some(p) = it.next_if(|p| !p.starts_with("--")) {
                            next.push('\0');
                            next.push_str(p)
                        }
                    }
                    next
                };
                check(result.opts.insert(name.into(), value).is_none(), "argument")?;
            } else {
                result.pos.push(a.clone())
            }
        }
        Ok(result)
    }
    fn get(&self, k: &str) -> Option<&str> {
        self.opts.get(k).map(String::as_str)
    }
    fn req(&self, k: &str) -> Result<&str> {
        self.get(k).ok_or("argument")
    }
    fn number(&self, k: &str, default: usize, max: usize) -> Result<usize> {
        let n = self
            .get(k)
            .map(|s| s.parse::<usize>().map_err(|_| "budget"))
            .transpose()?
            .unwrap_or(default);
        check(n <= max, "budget")?;
        Ok(n)
    }
    fn many(&self, k: &str) -> Vec<String> {
        self.get(k)
            .filter(|s| !s.is_empty())
            .map(|s| s.split('\0').map(String::from).collect())
            .unwrap_or_default()
    }
    fn parts(&self) -> Result<Vec<String>> {
        let names = ["diary", "contacts", "library"];
        if self.get("parts").is_none() {
            return Ok(names.map(String::from).to_vec());
        }
        let parts = self.many("parts");
        check(
            !parts.is_empty()
                && parts
                    .iter()
                    .enumerate()
                    .all(|(i, k)| names.contains(&k.as_str()) && !parts[..i].contains(k)),
            "disabled",
        )?;
        Ok(parts)
    }
    fn scope(&self) -> V {
        json!({"project":self.get("project").unwrap_or("local"),"owner":self.get("owner").unwrap_or("owner")})
    }
}
fn input(limit: u64) -> Result<V> {
    let mut b = vec![];
    std::io::stdin()
        .take(limit + 1)
        .read_to_end(&mut b)
        .map_err(|_| "input")?;
    check(b.len() as u64 <= limit, "size")?;
    strict_json(b.strip_prefix(&[239, 187, 191]).unwrap_or(&b))
}
/// 功能名：处理资料库命令。适用条件：用户明确选择命令及目录。
/// 子功能：校验参数、工作区、历史锚点并执行单一操作。不适用条件：不加载 Python 或外部适配器。
/// 功能名：打印工作区、技能和宿主命令帮助。适用条件：选项分隔符前有显式帮助请求。
/// 子功能：按命令复用相同的范围、版本和时间参数，展示读写边界。不适用条件：不调度业务、读取输入或创建目录。
fn help(op: &str, args: &[String]) -> Result<bool> {
    if !args
        .iter()
        .take_while(|x| *x != "--")
        .any(|x| matches!(x.as_str(), "-h" | "--help"))
    {
        return Ok(false);
    }
    let verb = args.first().map(String::as_str).unwrap_or("");
    let personal = "[--project <项目>] [--owner <持有人>]";
    let account = "--account <账户> --subject <主体> --session <会话>";
    let mode = "plan|apply|verify";
    let usage = match op {
        "skill" => match verb {
            "list" => "list\n列出随包提供的技能。".into(),
            "find" => "find <问题>\n检索内置方法页。".into(),
            "show" => "show <技能编号>\n查看知识原件、步骤、字段和样例。".into(),
            "check" => "check <技能编号>\n运行接收端自检。".into(),
            "run" => "run <技能编号> [--require-result]\n从标准输入读取 UTF-8 JSON。要求结果时，未得到可交付结果会输出回执并以 3 退出。".into(),
            "-h" | "--help" => "list|find|show|check|run\n内置方法无需工作区。按子命令查看参数。".into(),
            _ => return Err("argument"),
        },
        "originals" => match verb {
            "personal" => format!("personal {mode}|index --home <绝对目录> [--expect <票据>] {personal}"),
            "managed" => format!("managed {mode} --home <绝对目录> [--expect <票据>] {account}"),
            "-h" | "--help" => "personal|managed\n先备份、停写，再对副本运行 plan，其他操作须核对同一票据。".into(),
            _ => return Err("argument"),
        },
        "managed" => format!("--home <目录> {account} [--port <端口>] [--open]\n只打开已签发权限的受管工作台。"),
        "access" => "--home <绝对目录> --account <账户> --holder <持有人> --key-file <账户外密钥文件> [--new|--enroll|--finish <摘要>] [--open]\n审批由持有人在当前终端完成。".into(),
        "try-turns" => "[--example]\n在隔离示例中逐行处理消息。".into(),
        "dsh-bridge" => format!("check --dsh-root <宿主根目录> [--npm-root <可信插件包目录>]\n  lingshu dsh-bridge profile --dsh-root <宿主根目录> [--binding <绑定文件>]\n  lingshu dsh-bridge prepare --dsh-root <宿主根目录> --binding <绑定文件> --home <目录> {account} --scope <范围> [--write]\n  lingshu dsh-bridge review"),
        "dsh-mcp" => format!("--home <目录> [--init | --init-scope <范围> | --write]\n  受管通道 {account} [--record-scope <范围>] [--record-write] [--require-issued]\n  范围通道 --domain <域> --scope-home <目录> --read-scope <范围>\n  旧资料通道 --legacy-ticket <票据> --legacy-tenant <租户>\n  其他选项 [--writer-role <角色>] [--review-scope <范围>] [--indexed] [--auto-file]"),
        _ => {
            let (params, note) = match op {
                "init" => ("", "在专用目录创建空白资料库。"),
                "studio" => ("[--port <端口>] [--open]", "不指定工作区时打开内存练习库。"),
                "status" => ("", "复核本地账本和版本。"),
                "compare" => ("<候选目录>", "预检同范围资料库，不执行合并。"),
                "lookup" => ("--token <操作标记>", "按原标记查回执。"),
                "context" => ("--event <事项> --require <编号>… [--optional <编号>…] [--bytes <预算>] [--present-stdin]", "可从标准输入读取本次在场的完整记忆行。"),
                "work" => ("--expected <版本>", "从标准输入读取一份 JSON，变更须明确确认。"),
                "turns" => ("--event <事项> --channels <calendar|work|association>…\n  [--related <事项>] [--topic <话题>] [--alias <别称> <题名>] [--subject <对象>]\n  [--zone <时区>] [--plan-zone <时区>] [--max-input-bytes <字节>] [--max-changes <条数>] [--max-candidates <条数>] [--bytes <预算>]", "逐行读取 JSON 消息，只返回建议。"),
                "submit" => ("--expected <版本> --token <操作标记>", "从标准输入提交一批修改。重试时保留原标记。"),
                "catalog" => ("[--filters-stdin] [--subject <对象>] [--history] [--saved]", "列出分类、计数和版本编号。"),
                "find" => ("<检索词> --part <部件> [--bytes <预算>] [--filters-stdin] [--subject <对象>] [--match related|exact|broad] [--limit <条数>] [--inspect]", "检索有依据的材料，可由本人查阅待复核项。"),
                "omit" => ("<编号>…", "模拟省略记忆。"),
                "reading" => ("<编号>… [--items <条数>] [--bytes <预算>] [--states <状态数>]", "在预算内准备阅读顺序。"),
                "handover" => ("<检索词> [--bytes <预算>] [--reads <0至3>] [--signed]", "准备交接资料。"),
                "skills" => ("", "列出当前资料范围内学到的技能。"),
                _ => return Ok(false),
            };
            let mut options = if op == "studio" { "[--workspace <目录>]" } else { "--workspace <目录>" }.to_owned();
            options.push_str(&format!(" {personal}"));
            if op != "init" {
                options.push_str(" [--checkpoint <已核对版本>]");
            }
            let history = matches!(op, "catalog" | "find" | "omit" | "reading" | "handover" | "skills");
            if history {
                options.push_str("\n  [--valid-at <时点>] [--known-by <已知时点>]");
            }
            if history || matches!(op, "context" | "work" | "turns") {
                options.push_str(" [--parts <diary|contacts|library>…]");
            }
            format!("{params}\n  {options}\n{note}")
        }
    };
    println!("用法  lingshu {op} {usage}\n  -h, --help  查看本页帮助");
    Ok(true)
}

fn run(args: &[String]) -> Result<Option<V>> {
    let op = args.first().map(String::as_str).unwrap_or("--help");
    if matches!(op, "--help" | "-h") {
        println!(
            "灵枢 · 松笺 Rust 开发版\n资料库  init / status / compare / lookup / submit --workspace <目录>\n工作台  studio [--workspace <目录>] [--open]\n持有人  work --expected <版本> / turns --event <事项> --channels work calendar association\n查询    catalog / find / omit / skills / reading / handover / context\n核验    skill list|find|show|check|run\n旧件    legacy / legacy-history / legacy-network / legacy-plan / legacy-compare\n导入    legacy-import / managed-import / graph-review / graph-stage\n练习    try-turns [--example]\n宿主    dsh-mcp / dsh-bridge profile|prepare|check|review\n项目    codex-mcp / codex-inbox serve|review\n受管    managed --home <目录> --account <账户> --subject <主体> --session <会话> [--open]\n授权    access --home <目录> --account <账户> --holder <持有人> --key-file <密钥文件> [--new|--enroll|--finish <摘要>] [--open]\n原件    originals personal plan|apply|verify|index --home <目录> [--expect <票据>]\n        originals managed plan|apply|verify --home <目录> --account <账户> --subject <主体> --session <会话> [--expect <票据>]"
        );
        return Ok(None);
    }
    let name = op.replace('_', "-");
    if help(&name, &args[1..])? {
        return Ok(None);
    }
    if legacy_cli::NAMES.contains(&name.as_str()) {
        let code = legacy_cli::run(&name, &args[1..]);
        if code != 0 {
            std::process::exit(code)
        }
        return Ok(None);
    }
    if op == "--version" {
        println!("lingshu-native {}", env!("CARGO_PKG_VERSION"));
        return Ok(None);
    }
    if matches!(
        op,
        "codex-mcp" | "codex_mcp" | "codex-inbox" | "codex_inbox"
    ) {
        let code = codex_cli::run(op.ends_with("inbox"), &args[1..])?;
        if code != 0 {
            std::process::exit(code)
        }
        return Ok(None);
    }
    if matches!(op, "dsh-mcp" | "dsh_mcp" | "dsh-bridge" | "dsh_bridge") {
        return dsh_cli::run(op.ends_with("bridge"), &args[1..]);
    }
    if matches!(op, "try-turns" | "try_turns") {
        check(args.len() == 1 || args[1..] == ["--example"], "argument")?;
        practice_turns(args.len() == 2)?;
        return Ok(None);
    }
    if op == "access" {
        access_cli::run(&args[1..])?;
        return Ok(None);
    }
    if op == "skill" {
        use lingshu_native::evidence::{self, SKILL};
        let verb = args.get(1).ok_or("argument")?.as_str();
        if matches!(verb, "show" | "run" | "check") {
            check(args.get(2).is_some_and(|x| x == SKILL), "skill_version")?;
        }
        return Ok(Some(match verb {
            "list" if args.len() == 2 => evidence::handbook("", false)?,
            "find" if args.len() == 3 && !args[2].starts_with("--") => {
                evidence::handbook(&args[2], false)?
            }
            "find" if args.len() == 4 && args[2] == "--" => evidence::handbook(&args[3], false)?,
            "show" if args.len() == 3 => evidence::handbook("", true)?,
            "check" if args.len() == 3 => evidence::selfcheck()?,
            "run" if args.len() == 3 || args.len() == 4 && args[3] == "--require-result" => {
                evidence::run(SKILL, &input(1_048_576)?)?
            }
            _ => return Err("argument"),
        }));
    }
    let mut names = vec!["project", "owner"];
    if op == "managed" || op == "originals" && args.get(1).is_some_and(|s| s == "managed") {
        use lingshu_native::{
            managed::{Records, Studio},
            server::Server,
        };
        let mut allowed = vec!["home", "account", "subject", "session"];
        allowed.push(if op == "managed" { "port" } else { "expect" });
        let flags: &[&str] = if op == "managed" { &["open"] } else { &[] };
        let a = Options::parse(&args[1..], &allowed, flags)?;
        let root = Path::new(a.req("home")?);
        if op == "originals" {
            check(
                root.is_absolute()
                    && !["//", r"\\"]
                        .iter()
                        .any(|s| root.to_string_lossy().starts_with(*s)),
                "selection",
            )?;
        }
        let store = Records::open(
            root,
            a.req("account")?,
            a.req("subject")?,
            a.req("session")?,
        )?;
        if op == "originals" {
            check(a.pos.len() == 2 && a.pos[0] == "managed", "argument")?;
            return store.migrate(&a.pos[1], a.get("expect")).map(Some);
        }
        check(a.pos.is_empty(), "argument")?;
        let port = a
            .get("port")
            .unwrap_or("0")
            .parse::<u16>()
            .map_err(|_| "port")?;
        let service = Studio::new(store, None)?;
        let server = Server::managed(std::sync::Arc::new(std::sync::Mutex::new(service)), port)?;
        println!("{}", server.url());
        if a.get("open").is_some() {
            server.open()?
        }
        server.wait();
        return Ok(None);
    }
    if op == "studio" {
        names.extend(["workspace", "checkpoint", "port"]);
        let a = Options::parse(&args[1..], &names, &["open"])?;
        check(a.pos.is_empty(), "argument")?;
        let port = a
            .get("port")
            .unwrap_or("0")
            .parse::<u16>()
            .map_err(|_| "port")?;
        let session = if let Some(path) = a.get("workspace") {
            let db = Journal::select(Path::new(path), a.scope(), false)?;
            if let Some(h) = a.get("checkpoint") {
                check(db.read()?.includes(h), "history_changed")?
            }
            lingshu_native::Session::from_store(db)?
        } else {
            check(a.get("checkpoint").is_none(), "checkpoint")?;
            lingshu_native::Session::practice()?
        };
        let server = lingshu_native::server::Server::start(
            std::sync::Arc::new(std::sync::Mutex::new(session)),
            port,
        )?;
        println!("{}/", server.origin);
        if a.get("open").is_some() {
            server.open()?
        }
        server.wait();
        return Ok(None);
    }
    if op == "originals" {
        names.extend(["home", "expect"]);
        let a = Options::parse(&args[1..], &names, &[])?;
        check(a.pos.len() == 2 && a.pos[0] == "personal", "argument")?;
        let root = Path::new(a.req("home")?);
        check(root.is_absolute(), "selection")?;
        return Journal::select(root, a.scope(), false)?
            .migrate(&a.pos[1], a.get("expect"))
            .map(Some);
    }
    if op == "turns" {
        names.extend([
            "workspace",
            "checkpoint",
            "parts",
            "event",
            "channels",
            "related",
            "topic",
            "alias",
            "subject",
            "zone",
            "plan-zone",
            "max-input-bytes",
            "max-changes",
            "max-candidates",
            "bytes",
        ]);
        let a = Options::parse(&args[1..], &names, &[])?;
        check(a.pos.is_empty(), "argument")?;
        stream_turns(&a)?;
        return Ok(None);
    }
    if op == "work" {
        names.extend(["workspace", "checkpoint", "expected", "parts"]);
        let a = Options::parse(&args[1..], &names, &[])?;
        check(a.pos.is_empty(), "argument")?;
        let mut data = input(1048576)?;
        if data["action"] == "preview_turn" {
            data.as_object_mut().unwrap().remove("action");
            let parts = a.parts()?;
            let (db, _) = open_turns(&a, &data)?;
            let mut auth = Owner {
                scope: db.scope(),
                parts: &parts,
            };
            return turns::preview(
                &db,
                &parts,
                &data,
                chrono::Local::now().fixed_offset(),
                Some(a.req("expected")?),
                &mut auth,
                None,
            )
            .map(Some);
        }
        let db = Journal::select(Path::new(a.req("workspace")?), a.scope(), false)?;
        if let Some(h) = a.get("checkpoint") {
            check(db.read()?.includes(h), "history_changed")?
        }
        return lingshu_native::Session::from_store(db)?
            .owner(&data, a.req("expected")?, a.parts()?)
            .map(Some);
    }
    names.push("workspace");
    if op != "init" {
        names.push("checkpoint")
    }
    if matches!(
        op,
        "reading" | "omit" | "skills" | "find" | "catalog" | "handover" | "context"
    ) {
        return inspect(op, args, names).map(Some);
    }
    match op {
        "lookup" => names.push("token"),
        "submit" => names.extend(["expected", "token"]),
        "status" | "compare" | "init" => {}
        _ => return Err("command"),
    }
    let a = Options::parse(&args[1..], &names, &[])?;
    check(a.pos.len() == usize::from(op == "compare"), "argument")?;
    let path = Path::new(a.req("workspace")?);
    if op == "init" && !path.exists() {
        let mut builder = std::fs::DirBuilder::new();
        builder.recursive(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        builder.create(path).map_err(|_| "selection")?;
    }
    let db = Journal::select(path, a.scope(), op == "init")?;
    let (log, markdown) = db.snapshot()?;
    check(
        a.get("checkpoint").is_none_or(|h| log.includes(h)),
        "history_changed",
    )?;
    Ok(Some(match op {
        "init" | "status" => {
            json!({"head":log.head,"revision":log.commits.len(),"scope":log.scope,"status":"verified_local_chain","storage":if markdown{"markdown"}else{"inline_readonly"}})
        }
        "lookup" => log.lookup(a.req("token")?)?,
        "compare" => {
            log.compare(&Journal::select(Path::new(&a.pos[0]), a.scope(), false)?.read()?)?
        }
        "submit" => {
            let changes = input(1 << 23)?.as_array().ok_or("changes")?.clone();
            for c in &changes {
                let n = &c["note"];
                if !n.is_null() {
                    check(n["role"] != "control", "control")?;
                    check(
                        supported(
                            n["part"].as_str().ok_or("part")?,
                            n["kind"].as_str().ok_or("kind")?,
                        ),
                        "disabled",
                    )?;
                }
                if let Some(k) = c["target"].as_str() {
                    check(
                        log.note(k).is_none_or(|n| n["role"] != "control"),
                        "control",
                    )?
                }
            }
            db.write(changes, a.req("expected")?, a.req("token")?, &stamp(now()))?
        }
        _ => return Err("command"),
    }))
}
fn main() {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    match run(&args) {
        Ok(Some(out)) => {
            println!("{}", canonical(&out));
            if args.first().is_some_and(|s| s == "skill")
                && args.get(1).is_some_and(|s| s == "run")
                && args.iter().any(|s| s == "--require-result")
                && out["deliverable"] != true
            {
                std::process::exit(3)
            }
        }
        Ok(None) => {}
        Err(code) => {
            eprintln!("{}", json!({"error":code}));
            std::process::exit(2)
        }
    }
}

/// 功能名：处理可重复核对的个人查询。适用条件：显式选择本机工作区和查询范围。
/// 子功能：检查历史锚点、只读投影、整项预算及返回前的版本。不适用条件：不通过检索执行写入。
fn inspect(op: &str, args: &[String], mut names: Vec<&'static str>) -> Result<V> {
    names.push("parts");
    if op != "context" {
        names.extend(["valid-at", "known-by"])
    }
    let mut flags = vec![];
    if matches!(op, "find" | "catalog") {
        names.push("subject");
        flags.push("filters-stdin")
    }
    match op {
        "context" => {
            names.extend(["event", "require", "optional", "bytes"]);
            flags.push("present-stdin")
        }
        "reading" => names.extend(["items", "bytes", "states"]),
        "handover" => {
            names.extend(["reads", "bytes"]);
            flags.push("signed")
        }
        "catalog" => flags.extend(["history", "saved"]),
        "find" => {
            names.extend(["match", "part", "limit", "bytes"]);
            flags.push("inspect")
        }
        _ => {}
    }
    let a = Options::parse(&args[1..], &names, &flags)?;
    check(
        match op {
            "omit" | "reading" => !a.pos.is_empty(),
            "find" | "handover" => a.pos.len() == 1,
            _ => a.pos.is_empty(),
        },
        "argument",
    )?;
    let has = |k: &str| a.get(k).is_some();
    let bytes = a.number("bytes", 4096, 262144)?;
    let reading_req = json!({"targets":a.pos,"items":a.number("items",12,64)?,"capacity":bytes,"states":a.number("states",2048,8192)?});
    let workspace = Path::new(a.req("workspace")?);
    if op == "reading"
        && let Some(early) = reading::preflight(&reading_req)?
    {
        return Ok(early);
    }
    let parts = a.parts()?;
    let db = Journal::select(workspace, a.scope(), false)?;
    let t = now();
    let at = a.get("valid-at").map(instant).transpose()?.unwrap_or(t);
    let known = a.get("known-by").map(instant).transpose()?.unwrap_or(t);
    let subject = a.get("subject");
    check(
        subject.is_none_or(|s| {
            s == s.trim()
                && !s.is_empty()
                && s.chars().count() <= 48
                && !s.chars().any(char::is_control)
        }),
        "subject",
    )?;
    let filters = if has("filters-stdin") {
        lingshu_native::catalog::checked(&input(1048576)?)?
    } else {
        json!({})
    };
    if op == "find" {
        let mode = a.get("match").unwrap_or("related");
        check(matches!(mode, "related" | "exact" | "broad"), "match_mode")?;
        return search::Lookup {
            part: a.req("part")?,
            parts: &parts,
            at,
            known,
            subject,
            query: Query {
                phrase: &a.pos[0],
                mode,
                history: false,
                inspect: has("inspect"),
                limit: a.number("limit", 5, 100)?,
                bytes,
                within: None,
            },
            filters: has("filters-stdin").then_some(&filters),
            checkpoint: a.get("checkpoint"),
        }
        .search(&db);
    }
    let log = db.read()?;
    check(
        a.get("checkpoint").is_none_or(|h| log.includes(h)),
        "history_changed",
    )?;
    let v = View::build(&log, at, known, subject, &parts)?;
    let result = match op {
        "skills" => json!(lingshu_native::learning::learn(&v)),
        "omit" => v.segment(&a.pos)?,
        "reading" => reading::plan(&v, &reading_req)?,
        "handover" => reading::handover(
            &v,
            &parts,
            &json!({"op":op,"reads":a.number("reads",3,3)?,"signed":has("signed"),"phrase":a.pos[0],"bytes":bytes}),
        )?,
        "context" => {
            a.req("require")?;
            let mut body = vec![];
            if has("present-stdin") {
                std::io::stdin()
                    .take(262145)
                    .read_to_end(&mut body)
                    .map_err(|_| "input")?;
                check(body.len() <= 262144, "size")?
            }
            reading::context(
                &v,
                a.req("event")?,
                &json!(a.many("require")),
                &json!(a.many("optional")),
                bytes,
                std::str::from_utf8(&body).map_err(|_| "present")?,
            )?
        }
        "catalog" => {
            check(
                !has("saved") || at == t && known == t && subject.is_none(),
                "historical",
            )?;
            let c = Catalog::build(&v, has("history"))?;
            let (ids, mut desc) = c.describe(&filters, &parts, has("saved"))?;
            let obj = desc.as_object_mut().unwrap();
            obj.remove("can_save");
            if !has("saved") {
                obj.remove("saved");
            }
            let mut data = c.browse(&ids, desc);
            data["head"] = json!(v.head);
            data
        }
        _ => return Err("command"),
    };
    check(db.read()?.head == log.head, "stale_snapshot")?;
    Ok(result)
}

fn open_turns(a: &Options, data: &V) -> Result<(Journal, String)> {
    let cost = Cost::from_request(data)?;
    let (db, log) = Journal::open_bounded(
        Path::new(a.req("workspace")?),
        a.scope(),
        cost.max_input_bytes,
        cost.max_changes,
    )?;
    if let Some(h) = a.get("checkpoint") {
        check(h.len() == 64, "checkpoint")?;
        check(log.includes(h), "history_changed")?
    }
    Ok((db, log.head))
}
/// 功能名：逐行处理持有人消息。适用条件：启动时已选事项与通道，本机私有管道。
/// 子功能：逐轮检查消息、静默或反馈并刷新输出。不适用条件：不从消息中改写身份、时钟、授权或额度。
fn stream_turns(a: &Options) -> Result<()> {
    let parts = a.parts()?;
    let _ = a.req("channels")?;
    let aliases = a.many("alias");
    let mut opts = json!({"event":a.req("event")?,"channels":a.many("channels"),"related":a.many("related"),"topics":a.many("topic"),
        "aliases":aliases.chunks(2).collect::<Vec<_>>(),"subject":a.get("subject"),"plan_zone":a.get("plan-zone").unwrap_or("+08:00"),
        "max_input_bytes":a.number("max-input-bytes",8388608,67108864)?,"max_changes":a.number("max-changes",8192,1048576)?,
        "max_candidates":a.number("max-candidates",128,4096)?,"max_bytes":a.number("bytes",8192,262144)?});
    if let Some(z) = a.get("zone") {
        opts["zone"] = z.into()
    }
    let (db, head) = open_turns(a, &opts)?;
    let mut session = TurnSession::new(db.scope(), &parts, &opts, Default::default(), None)?;
    session.pin(&head)?;
    let mut auth = Owner {
        scope: db.scope(),
        parts: &parts,
    };
    let (mut stdin, mut stdout) = (std::io::stdin().lock(), std::io::stdout().lock());
    let mut line = vec![];
    loop {
        line.clear();
        let n = stdin
            .by_ref()
            .take(65537)
            .read_until(b'\n', &mut line)
            .map_err(|_| "input")?;
        if n == 0 {
            break;
        }
        check(n <= 65536, "size")?;
        let data = strict_json(line.strip_prefix(&[239, 187, 191]).unwrap_or(&line))?;
        let reply = session.request(&db, &data, chrono::Local::now().fixed_offset(), &mut auth)?;
        writeln!(stdout, "{}", canonical(&reply))
            .and_then(|_| stdout.flush())
            .map_err(|_| "output")?;
    }
    session.close();
    Ok(())
}

fn practice_turns(example: bool) -> Result<()> {
    use chrono::Duration;
    let (log, mut session, parts, mut at) = turns::practice()?;
    let mut owner = Owner {
        scope: &log.scope,
        parts: &parts,
    };
    let mut examples = [
        "今天要下雨，怎么办",
        "外面有降雨",
        "/采用",
        "换个话题",
        "继续",
        "早上好",
        "早安",
        "中午吃什么",
        "/明天",
        "出门遇到雨天怎么办",
    ]
    .into_iter();
    let mut latest = None::<String>;
    println!("灵枢 · 送样练习  11 月 3 日 08:00  仅用虚构资料，退出即清空");
    println!("试着说「今天要下雨，怎么办」「继续」「早安」「换个话题」");
    println!("对上次建议可用 /采用 /忽略 /恢复    时间可选 /十分钟后 /明天    /退出");
    loop {
        let mut input = String::new();
        let line = if example {
            let Some(q) = examples.next() else { break };
            println!("你说 › {q}");
            q
        } else {
            print!("你说 › ");
            std::io::stdout().flush().map_err(|_| "output")?;
            if std::io::stdin()
                .read_line(&mut input)
                .map_err(|_| "input")?
                == 0
            {
                break;
            }
            input.trim()
        };
        match line {
            "/退出" => break,
            "" => continue,
            "/十分钟后" | "/明天" => {
                at += if line == "/明天" {
                    Duration::days(1)
                } else {
                    Duration::minutes(10)
                };
                println!("练习时间 {}", at.format("%m-%d %H:%M"));
            }
            "/采用" | "/忽略" | "/恢复" => {
                let action = match line {
                    "/采用" => "adopted",
                    "/忽略" => "dismissed",
                    _ => "release",
                };
                let ok = latest
                    .as_deref()
                    .map(|k| session.feedback(k, action, at))
                    .transpose()?
                    .unwrap_or(false);
                println!(
                    "{}",
                    if ok {
                        "已调整本次提醒。"
                    } else {
                        "没有可调整的近期建议。"
                    }
                )
            }
            _ => {
                let result = match session.turn(&log, line, false, at, None, &mut owner) {
                    Err("cue") => {
                        println!("请用一条不超过四千字的简短消息重试。");
                        continue;
                    }
                    out => out?,
                };
                if let Some(m) = result["marker"].as_str() {
                    latest = Some(m.to_owned())
                }
                let description = match result["status"].as_str().unwrap_or_default() {
                    "suggest" => {
                        let body = strict_json(result["payload"].as_str().unwrap().as_bytes())?;
                        let source = body["evidence"]["sources"]
                            .as_array()
                            .and_then(|a| a.last())
                            .ok_or("scope")?;
                        let text = source["body"].as_str().unwrap();
                        let d = &body["detail"];
                        let brief = match result["channel"].as_str().unwrap() {
                            "calendar" => format!(
                                "日历 · {}，原话「{text}」",
                                instant(d["at"].as_str().ok_or("time")?)?.format("%H:%M")
                            ),
                            "work" => format!(
                                "工作 · {}",
                                d["wait"]
                                    .as_str()
                                    .filter(|t| !t.is_empty())
                                    .or_else(|| d["next"].as_str())
                                    .unwrap_or_default()
                            ),
                            _ => format!(
                                "联想 · 送样 → 包装 → {}，原文「{text}」",
                                d["topic"].as_str().unwrap()
                            ),
                        };
                        format!(
                            "{brief}  〔来源 {}〕",
                            d.get("pin").unwrap_or(&source["id"]).as_str().unwrap()
                        )
                    }
                    "no_match" => "没有找到适合这句话的提醒。".into(),
                    "duplicate" => "最近已经提过，先不重复。".into(),
                    "quiet" => "听到暂停或转题，本轮不打扰。".into(),
                    "ambiguous" => "线索指向多项记忆，暂不选择。".into(),
                    "blocked" => "依据不齐，先不建议。".into(),
                    _ => "暂不提供材料。".into(),
                };
                println!("{description} 〔账本读取 {} 次〕", session.last_cost.reads)
            }
        }
    }
    session.close();
    Ok(())
}
