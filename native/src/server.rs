//! 只监听本机的工作台。每个连接接收一次有长度上限的请求。
use crate::access::Console;
use crate::{Result, Session, canonical, check, strict_json};
use serde_json::Value as V;
use serde_json::json;
use std::{
    io::{BufRead, BufReader, Read, Write},
    net::{Shutdown, TcpListener, TcpStream},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, AtomicUsize, Ordering},
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Page {
    Personal,
    Managed,
    Access,
}
pub(crate) trait Service: Send {
    fn request(&mut self, input: V) -> Result<V>;
}
impl Service for Session {
    fn request(&mut self, input: V) -> Result<V> {
        Session::request(self, input)
    }
}
impl Service for Console {
    fn request(&mut self, input: V) -> Result<V> {
        Console::request(self, input)
    }
}
include!(concat!(env!("OUT_DIR"), "/assets.rs"));

pub type Shared = Arc<Mutex<Session>>;
pub struct Server {
    pub origin: String,
    url: String,
    stop: Arc<AtomicBool>,
    worker: Option<JoinHandle<()>>,
}
struct Host {
    authority: String,
    secret: String,
    session: Arc<Mutex<dyn Service>>,
    page: Page,
}
type Response = std::result::Result<(&'static str, String), (u16, &'static str)>;
const MAX: usize = 262144;
impl Server {
    /// 功能名：启动浏览器入口。适用条件：已选定本机会话。
    /// 子功能：绑定回环、为本次运行生成独立令牌，限制并行连接。不适用条件：不在公网或局域网提供服务。
    pub fn start(session: Shared, port: u16) -> Result<Self> {
        Self::listen(session, port, Page::Personal)
    }
    pub fn managed(session: Arc<Mutex<crate::managed::Studio>>, port: u16) -> Result<Self> {
        Self::listen(session, port, Page::Managed)
    }
    pub fn access(console: Arc<Mutex<Console>>) -> Result<Self> {
        Self::listen(console, 0, Page::Access)
    }
    pub fn url(&self) -> &str {
        &self.url
    }
    fn listen(session: Arc<Mutex<dyn Service>>, port: u16, page: Page) -> Result<Self> {
        let listener = TcpListener::bind(("127.0.0.1", port)).map_err(|_| "port")?;
        let authority = listener.local_addr().map_err(|_| "port")?.to_string();
        let origin = format!("http://{authority}");
        let secret = crate::access::random::<32>()?
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>();
        let url = if page == Page::Access {
            format!("{origin}/#{secret}")
        } else {
            format!("{origin}/")
        };
        let host = Arc::new(Host {
            authority,
            session,
            secret,
            page,
        });
        let stop = Arc::new(AtomicBool::new(false));
        let stopped = stop.clone();
        let worker = thread::spawn(move || {
            let count = Arc::new(AtomicUsize::new(0));
            for s in listener.incoming() {
                if stopped.load(Ordering::Acquire) {
                    break;
                }
                let Ok(stream) = s else { break };
                if count.load(Ordering::Relaxed) >= 32 {
                    continue;
                }
                let active = count.clone();
                active.fetch_add(1, Ordering::Relaxed);
                let h = host.clone();
                let closed = stopped.clone();
                thread::spawn(move || {
                    let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
                    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
                    let mut input = BufReader::new(stream);
                    let result = h.handle(&mut input, &closed);
                    let (code, mime, data) = match result {
                        Ok((mime, data)) => (200, mime, data),
                        Err((code, err)) => {
                            (code, "application/json", json!({"error":err}).to_string())
                        }
                    };
                    let out = input.get_mut();
                    let _ = write!(
                        out,
                        "HTTP/1.1 {code} {}\r\nConnection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\nCross-Origin-Resource-Policy: same-origin\r\nContent-Security-Policy: default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'\r\nContent-Type: {mime}; charset=utf-8\r\nContent-Length: {}\r\n\r\n{data}",
                        if code == 200 { "OK" } else { "Error" },
                        data.len()
                    );
                    if code != 200 {
                        finish_rejection(out);
                    }
                    active.fetch_sub(1, Ordering::Relaxed);
                });
            }
        });
        Ok(Self {
            origin,
            url,
            stop,
            worker: Some(worker),
        })
    }
    pub fn wait(mut self) {
        if let Some(t) = self.worker.take() {
            let _ = t.join();
        }
    }
    pub fn open(&self) -> Result<()> {
        check(self.origin.starts_with("http://127.0.0.1:"), "host")?;
        let app = if cfg!(windows) {
            "explorer.exe"
        } else if cfg!(target_os = "macos") {
            "open"
        } else {
            "xdg-open"
        };
        std::process::Command::new(app)
            .arg(&self.url)
            .spawn()
            .map_err(|_| "browser")?;
        Ok(())
    }
}
impl Drop for Server {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(t) = self.worker.take() {
            let _ = TcpStream::connect(&self.origin[7..]);
            let _ = t.join();
        }
    }
}
pub(crate) fn equal(a: &[u8], b: &[u8]) -> bool {
    a.len() == b.len() && a.iter().zip(b).fold(0u8, |z, (x, y)| z | (x ^ y)) == 0
}
/// 功能名：完成拒绝响应。适用条件：本机客户端仍可能在发送未读正文。
/// 子功能：先送出响应和写端结束信号，再限时丢弃在途字节，避免 Windows 复位连接。不适用条件：不解析正文或再次调用会话。
fn finish_rejection(stream: &mut TcpStream) {
    let deadline = Instant::now() + Duration::from_millis(150);
    if stream.shutdown(Shutdown::Write).is_err() {
        return;
    }
    let mut buf = [0; 8192];
    while let Some(left) = deadline.checked_duration_since(Instant::now()) {
        if left.is_zero() || stream.set_read_timeout(Some(left)).is_err() {
            break;
        }
        if !matches!(stream.read(&mut buf), Ok(n) if n > 0) {
            break;
        }
    }
}

impl Host {
    /// 功能名：限定静态文件与工作台请求。适用条件：单一回环连接。
    /// 子功能：校验主机、同源、会话、长度和字段唯一性，失败仅返回原因码。不适用条件：不接受外部文件路径、分块传输和跨域提交。
    fn handle(&self, reader: &mut BufReader<TcpStream>, stopped: &AtomicBool) -> Response {
        let bad = (400, "invalid");
        let mut buf = Vec::new();
        while buf.len() < 16384 && !buf.ends_with(b"\r\n\r\n") {
            let n = reader
                .by_ref()
                .take((16384 - buf.len()) as u64)
                .read_until(b'\n', &mut buf)
                .map_err(|_| bad)?;
            if n == 0 || !buf.ends_with(b"\r\n") {
                return Err(bad);
            }
        }
        if !buf.ends_with(b"\r\n\r\n") {
            return Err(bad);
        }
        let mut lines = std::str::from_utf8(&buf[..buf.len() - 4])
            .map_err(|_| bad)?
            .split("\r\n");
        let mut req = lines.next().ok_or(bad)?.split(' ');
        let method = req.next().ok_or(bad)?;
        let path = req.next().ok_or(bad)?;
        if !matches!(req.next(), Some("HTTP/1.1" | "HTTP/1.0")) || req.next().is_some() {
            return Err(bad);
        }
        let mut headers = std::collections::HashMap::new();
        for line in lines {
            let (k, v) = line.split_once(':').ok_or(bad)?;
            if k.is_empty()
                || !k.bytes().all(|x| x.is_ascii_alphanumeric() || x == b'-')
                || v.contains(['\r', '\n', '\0'])
            {
                return Err(bad);
            }
            let name = k.to_ascii_lowercase();
            if headers.insert(name.clone(), v.trim()).is_some()
                && matches!(
                    name.as_str(),
                    "host" | "content-length" | "x-lingshu" | "origin" | "content-type"
                )
            {
                return Err((403, "session"));
            }
        }
        let header = |k: &str| headers.get(k).copied().unwrap_or_default();
        if header("host") != self.authority {
            return Err((403, "host"));
        }
        if headers.contains_key("transfer-encoding") {
            return Err((413, "size"));
        }
        if method == "GET" {
            let route = match (self.page, path) {
                (Page::Access, "/") => "/access.html",
                (
                    Page::Access,
                    "/access.html" | "/access.css" | "/access.js" | "/access-view.js" | "/icons.js"
                    | "/theme.css" | "/locale.js",
                ) => path,
                (Page::Access, _) => return Err((404, "unknown")),
                (_, s) if s.starts_with("/access") => return Err((404, "unknown")),
                (Page::Managed, "/" | "/index.html" | "/managed.html") => "/managed.html",
                (Page::Personal, "/" | "/index.html" | "/managed.html") => "/index.html",
                _ => path,
            };
            let (mime, raw) = asset(route).ok_or((404, "unknown"))?;
            return Ok((
                mime,
                match route {
                    "/index.html" => raw
                        .replace("__SESSION_KEY__", &self.secret)
                        .replace("<html lang=", "<html data-start=\"reader\" lang="),
                    "/managed.html" => raw.replace("__SESSION_KEY__", &self.secret),
                    _ => raw.to_owned(),
                },
            ));
        }
        if method != "POST"
            || path != "/api"
            || header("origin") != format!("http://{}", self.authority)
            || !header("content-type")
                .split(';')
                .next()
                .unwrap_or_default()
                .trim()
                .eq_ignore_ascii_case("application/json")
            || !equal(header("x-lingshu").as_bytes(), self.secret.as_bytes())
        {
            return Err((403, "session"));
        }
        let len = header("content-length");
        let max = if self.page == Page::Access {
            2_097_152
        } else {
            MAX
        };
        if !len.bytes().all(|v| v.is_ascii_digit()) {
            return Err((413, "size"));
        }
        let n = len
            .parse::<usize>()
            .ok()
            .filter(|n| (1..=max).contains(n))
            .ok_or((413, "size"))?;
        let mut raw = vec![0; n];
        reader.read_exact(&mut raw).map_err(|_| bad)?;
        let input = strict_json(&raw).map_err(|e| (400, e))?;
        let mut session = self.session.lock().map_err(|_| (503, "unavailable"))?;
        if stopped.load(Ordering::Acquire) {
            return Err((503, "unavailable"));
        }
        let data = session.request(input).map_err(|e| {
            (
                match e {
                    "stale_snapshot" | "stale_settings" | "token_conflict" => 409,
                    "unavailable" => 503,
                    _ => 400,
                },
                e,
            )
        })?;
        Ok(("application/json", canonical(&data)))
    }
}
