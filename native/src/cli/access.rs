//! 授权台仅在当前交互终端接收裁决，浏览器只负责草案及回执。
use super::*;
use lingshu_native::{
    access::{self, Authority, Console},
    server::Server,
};
use std::{
    io::IsTerminal,
    sync::{Arc, Mutex},
};

pub fn run(args: &[String]) -> Result<()> {
    let a = Options::parse(
        args,
        &["home", "account", "holder", "key-file", "finish"],
        &["new", "enroll", "open"],
    )?;
    check(
        a.pos.is_empty()
            && ["new", "enroll", "finish"]
                .iter()
                .filter(|s| a.get(s).is_some())
                .count()
                <= 1,
        "argument",
    )?;
    let home = Path::new(a.req("home")?);
    let path = Path::new(a.req("key-file")?);
    let (account, holder) = (a.req("account")?, a.req("holder")?);
    check(
        std::io::stdin().is_terminal() && std::io::stdout().is_terminal(),
        "terminal_required",
    )?;
    if let Some(stamp) = a.get("finish") {
        check(a.get("open").is_none(), "invalid")?;
        let p = access::finish(home, account, holder, path, stamp)?;
        println!("已补齐第 {} 版回执。", p.revision);
        return Ok(());
    }
    let mode = if a.get("new").is_some() {
        "new"
    } else if a.get("enroll").is_some() {
        "enroll"
    } else {
        "manage"
    };
    let host = Authority::open(home, account, holder, path, mode)?;
    let console = Arc::new(Mutex::new(Console::new(host, |note| println!("{note}"))));
    let server = Server::access(console.clone())?;
    println!("灵枢 · 持有人 {holder} · 账户 {account} · 授权台有效 15 分钟");
    println!("只在本机打开下方私有链接，请勿转发。确认前请核对全部变更。输入 quit 退出。");
    println!("{}", server.url());
    if a.get("open").is_some() {
        server.open()?;
    }
    for command in std::io::stdin().lock().lines() {
        let cmd = command.map_err(|_| "input")?;
        if cmd.trim() == "quit" {
            break;
        }
        match console
            .lock()
            .map_err(|_| "unavailable")?
            .decide(cmd.trim())
        {
            Ok(v) if v["status"] == "issued" => {
                println!("已签发第 {} 版，原连接需重新绑定。", v["revision"])
            }
            Ok(_) => println!("已拒绝本次提案，原权限不变。"),
            Err("locked") => break,
            Err("stale_access") => {
                println!("授权已换版，本案未签发。请重新打开本机链接，核对新版本。")
            }
            Err("unavailable" | "store_unavailable" | "integrity" | "original_unavailable") => {
                println!("未能确认签发结果。请退出后重新核对账本和密钥，勿直接重试。");
                break;
            }
            Err(e) => println!("未签发，请核对提案和账户状态（{e}）。"),
        }
    }
    Ok(())
}
