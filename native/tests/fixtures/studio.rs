//! 仅供离线浏览器验收。练习固定到参考套件时点，授权账户仅在本进程的临时目录存在。
use lingshu_native::{
    Session,
    access::{Authority, Console},
    server::Server,
};
use std::{
    io::{self, BufRead, Write},
    sync::{Arc, Mutex},
};

/// 功能名：启动合成会话服务。适用条件：测试脚本持有独立标准流。
/// 子功能：输出一次本机地址并在输入结束时退出。不适用条件：不接受外部目录、身份、时间配置或授权材料。
fn main() {
    let root = tempfile::tempdir().unwrap();
    let mut console = None;
    let server = match std::env::args().nth(1).as_deref() {
        Some("practice") => {
            let session = Session::practice_at("2026-12-15T22:30:00+08:00").unwrap();
            Server::start(Arc::new(Mutex::new(session)), 0).unwrap()
        }
        Some("access") => {
            let home = root.path().join("vault");
            std::fs::create_dir(&home).unwrap();
            let key = root.path().join("holder.key");
            let auth = Authority::open(&home, "demo", "lin", &key, "new").unwrap();
            let session = Arc::new(Mutex::new(Console::new(auth, |_| {})));
            console = Some(session.clone());
            Server::access(session).unwrap()
        }
        _ => panic!("仅支持临时练习或合成授权台"),
    };
    println!("{}", server.url());
    io::stdout().flush().unwrap();
    for line in io::stdin().lock().lines() {
        let command = line.unwrap();
        if command == "quit" {
            break;
        }
        let result = console.as_ref().unwrap().lock().unwrap().decide(&command);
        println!("{}", result.unwrap()["status"]);
        io::stdout().flush().unwrap();
    }
}
