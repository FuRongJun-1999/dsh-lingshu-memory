use serde_json::Value;
use std::{
    io::{BufRead, BufReader, Read, Write},
    net::TcpStream,
    process::{Child, Command, Stdio},
    time::Duration,
};
struct Server(Child);
impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
/// 功能名：请求一次本机页面。适用条件：只向测试启动的随机端口发送。
/// 子功能：保留原始响应和长度。不适用条件：不使用外部网络。
fn call(addr: &str, request: &str) -> String {
    let mut s = TcpStream::connect(addr).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(4))).unwrap();
    s.write_all(request.as_bytes()).unwrap();
    let mut reply = String::new();
    s.read_to_string(&mut reply).unwrap();
    reply
}
/// 功能名：核对独立浏览器服务。适用条件：空白子进程与练习库。
/// 子功能：校验首页、静态文件、同源和会话标记，核对实际回传记录。不适用条件：不连接日常工作台。
#[test]
fn loopback() {
    let mut c = Server(
        Command::new(env!("CARGO_BIN_EXE_lingshu"))
            .arg("studio")
            .stdout(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    let mut origin = String::new();
    BufReader::new(c.0.stdout.take().unwrap())
        .read_line(&mut origin)
        .unwrap();
    let base = origin.trim().trim_end_matches('/');
    assert!(base.starts_with("http://127.0.0.1:"));
    let addr = &base[7..];
    let get = |p: &str| call(addr, &format!("GET /{p} HTTP/1.1\r\nHost: {addr}\r\n\r\n"));
    let page = get("");
    assert!(page.starts_with("HTTP/1.1 200"));
    assert!(page.contains("no-store"));
    let token = page
        .split("name=\"lingshu-session\" content=\"")
        .nth(1)
        .unwrap()
        .split('"')
        .next()
        .unwrap();
    assert_eq!(token.len(), 64);
    assert!(get("app.js").contains("sessionPost"));
    assert!(get("theme.css").contains("--pine"));
    assert!(get("journal.json").starts_with("HTTP/1.1 404"));
    let post = |origin: &str, token: &str| {
        let b = r#"{"op":"state"}"#;
        call(
            addr,
            &format!(
                "POST /api HTTP/1.1\r\nHost: {addr}\r\nOrigin: {origin}\r\nX-Lingshu: {token}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{b}",
                b.len()
            ),
        )
    };
    assert!(post("null", token).starts_with("HTTP/1.1 403"));
    assert!(post(base, "wrong").starts_with("HTTP/1.1 403"));
    let data = post(base, token);
    let body: Value = serde_json::from_str(data.split_once("\r\n\r\n").unwrap().1).unwrap();
    assert_eq!(body["records"].as_array().unwrap().len(), 25);
}
