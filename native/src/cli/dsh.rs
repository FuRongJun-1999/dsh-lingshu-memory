//! 校验宿主绑定参数，静态、动态和受管记录三种通道互斥。
use super::*;
use lingshu_native::{
    access,
    dsh::{self, Connection, binding},
    managed::Channel as Records,
};

/// 功能名：解析宿主入口。适用条件：本机自检、准备或人工复核。
/// 子功能：绑定落盘前先验版本与路径。不适用条件：不代替账户授权。
fn bridge(args: &[String]) -> Result<Option<V>> {
    let action = args.first().ok_or("argument")?.as_str();
    if action == "review" {
        check(args.len() == 1, "argument")?;
        binding::review_page()?;
        return Ok(None);
    }
    let mut names = vec!["dsh-root"];
    let mut flags = vec![];
    if action != "check" {
        names.push("binding")
    } else {
        names.push("npm-root")
    }
    if action == "prepare" {
        names.extend(["home", "account", "subject", "session", "scope"]);
        flags.push("write");
    }
    let a = Options::parse(&args[1..], &names, &flags)?;
    check(a.pos.is_empty(), "argument")?;
    let root = Path::new(a.req("dsh-root")?);
    let data = match action {
        "profile" => binding::profile(root, a.get("binding").map(Path::new))?,
        "check" => binding::exercise_package(root, a.get("npm-root").map(Path::new))?,
        "prepare" => {
            binding::host_version(root)?;
            binding::profile(root, None)?;
            let file = Path::new(a.req("binding")?);
            let expected = binding::prepare(
                file,
                Path::new(a.req("home")?),
                a.req("account")?,
                a.req("subject")?,
                a.req("session")?,
                a.req("scope")?,
                a.get("write").is_some(),
            )?;
            let result = binding::profile(root, Some(file))?;
            check(
                result["config"]["bindingSha256"] == expected,
                "binding_changed",
            )?;
            result
        }
        _ => return Err("argument"),
    };
    Ok(Some(data))
}
pub fn run(is_bridge: bool, args: &[String]) -> Result<Option<V>> {
    if is_bridge {
        return bridge(args);
    }
    let a = Options::parse(
        args,
        &[
            "home",
            "session",
            "writer-role",
            "review-scope",
            "record-scope",
            "account",
            "subject",
            "domain",
            "legacy-ticket",
            "legacy-tenant",
            "scope-home",
            "read-scope",
            "init-scope",
        ],
        &[
            "indexed",
            "auto-file",
            "record-write",
            "require-issued",
            "init",
            "write",
        ],
    )?;
    let has = |s: &str| a.get(s).is_some();
    let any = |names: &[&str]| names.iter().any(|s| has(s));
    check(
        a.pos.is_empty()
            && ["init", "init-scope", "write"]
                .iter()
                .filter(|s| has(s))
                .count()
                <= 1,
        "argument",
    )?;
    let home = Path::new(a.req("home")?);
    let issued = has("require-issued");
    let writable = has("write");
    let indexed = has("indexed");
    let auto_file = has("auto-file");
    let writer_role = a.get("writer-role").unwrap_or("");
    let scoped = any(&["domain", "scope-home", "read-scope"]);
    let legacy = any(&["legacy-ticket", "legacy-tenant"]);
    let init = any(&["init", "init-scope"]);
    let mut channel = if any(&["record-scope", "record-write"]) {
        check(
            issued
                && !indexed
                && !auto_file
                && writer_role.is_empty()
                && !has("review-scope")
                && !legacy
                && !init
                && !writable
                && !scoped,
            "binding",
        )?;
        Connection::Records(Box::new(Records::open(
            home,
            a.req("session")?,
            a.req("account")?,
            a.req("subject")?,
            a.req("record-scope")?,
            has("record-write"),
        )?))
    } else {
        let bridge = if legacy {
            check(issued && !has("review-scope"), "binding")?;
            Some(dsh::Bridge::new(
                a.req("legacy-ticket")?,
                a.req("legacy-tenant")?,
            )?)
        } else {
            None
        };
        check(writable || !auto_file && writer_role.is_empty(), "binding")?;
        if issued || has("review-scope") || any(&["account", "subject"]) {
            check(!writable && !init && !scoped, "binding")?;
            let opts = dsh::ManagedOptions {
                selection: None,
                indexed,
                require_issued: issued,
                review_scope: a.get("review-scope").map(str::to_owned),
                bridge,
            };
            Connection::Managed(Box::new(dsh::Managed::open(
                home,
                a.req("session")?,
                a.req("account")?,
                a.req("subject")?,
                opts,
            )?))
        } else if init {
            check(!any(&["read-scope", "scope-home"]), "binding")?;
            let folder = if has("init") {
                check(!has("domain"), "binding")?;
                dsh::directory(home, a.req("session")?)?
            } else {
                check(!has("session"), "binding")?;
                access::scope_directory(home, a.req("domain")?, a.req("init-scope")?)?
            };
            dsh::initialize(&folder)?;
            println!("{}", folder.display());
            return Ok(None);
        } else {
            let scopes = a.many("read-scope");
            let opts = dsh::StaticOptions {
                writable,
                indexed,
                auto_file,
                writer_role,
                domain: a.get("domain"),
                scope_home: a.get("scope-home").map(Path::new),
                scopes: &scopes,
            };
            Connection::Static(Box::new(dsh::Channel::open(home, a.req("session")?, opts)?))
        }
    };
    channel.serve()?;
    Ok(None)
}
