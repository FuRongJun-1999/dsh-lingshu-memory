//! 本机标准流的工具传输。仅发布启动时已选的工具，不从请求参数选择账户或目录。
use crate::{Result, check, codec::*};
use serde_json::{Value as V, json};
use std::{
    io::{BufRead, Read, Write},
    sync::LazyLock,
};

const MODERN: &str = "2026-07-28";
const LEGACY: [&str; 4] = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const MAX_LINE: u64 = 4 * 1024 * 1024;
pub(crate) static DEFINITIONS: LazyLock<V> = LazyLock::new(|| {
    strict_json(include_bytes!("../assets/tools.json")).expect("内置工具声明无效")
});

#[derive(PartialEq, Eq)]
enum Phase {
    Start,
    Handshake,
    Ready,
    Modern,
}

pub struct Server {
    phase: Phase,
    info: V,
    tools: Vec<V>,
}
pub type Response = (String, bool);
pub fn status(code: &str) -> Response {
    (canonical(&json!({"status":code})), true)
}
fn fault(id: &V, code: i32, message: &str) -> V {
    json!({"jsonrpc":"2.0","id":id,"error":{"code":code,"message":message}})
}
fn success(id: &V, result: V) -> V {
    json!({"jsonrpc":"2.0","id":id,"result":result})
}
fn versions() -> V {
    json!([MODERN, LEGACY[0], LEGACY[1], LEGACY[2], LEGACY[3]])
}
impl Server {
    pub fn new(name: &str, version: &str, tools: Vec<V>) -> Self {
        Self {
            phase: Phase::Start,
            info: json!({"name":name,"version":version}),
            tools,
        }
    }
    /// 功能名：判断协议与派发单次请求。适用条件：工具集已按持有人绑定。
    /// 子功能：识别逐请求声明和初始化握手，通知不应答，未知工具不进入业务层。不适用条件：不是远程网络监听器。
    pub fn respond(
        &mut self,
        request: &V,
        invoke: &mut impl FnMut(&str, &V) -> Response,
    ) -> Option<V> {
        let id = &request["id"];
        let method = val(&request["method"]);
        if request["jsonrpc"] != "2.0"
            || method.is_empty()
            || request.get("id").is_some() && !(id.is_i64() || id.is_u64() || id.is_string())
        {
            return Some(fault(&V::Null, -32600, "请求格式错误"));
        }
        if request.get("id").is_none() {
            if method == "notifications/initialized" && self.phase == Phase::Handshake {
                self.phase = Phase::Ready
            }
            return None;
        }
        let empty = json!({});
        let p = request.get("params").unwrap_or(&empty);
        if !p.is_object() {
            return Some(fault(id, -32602, "参数无效"));
        }
        let version = &p["_meta"]["io.modelcontextprotocol/protocolVersion"];
        let modern = !version.is_null();
        if modern {
            if version != MODERN {
                let mut reply = fault(id, -32022, "不支持此协议版本");
                reply["error"]["data"] = json!({"supported":versions(),"requested":version});
                return Some(reply);
            }
            if !matches!(self.phase, Phase::Start | Phase::Modern) {
                return Some(fault(id, -32600, "连接已绑定旧版协议"));
            }
            self.phase = Phase::Modern;
        }
        let meta = json!({"io.modelcontextprotocol/serverInfo":self.info});
        let mut result = match method {
            "ping" if self.phase != Phase::Modern || modern => json!({}),
            "initialize" if self.phase == Phase::Start && p["protocolVersion"].is_string() => {
                let requested = val(&p["protocolVersion"]);
                let chosen = if LEGACY.contains(&requested) {
                    requested
                } else {
                    LEGACY[0]
                };
                self.phase = Phase::Handshake;
                json!({"protocolVersion":chosen,"capabilities":{"tools":{"listChanged":false}},"serverInfo":self.info})
            }
            "server/discover" if modern => {
                json!({"supportedVersions":versions(),"capabilities":{"tools":{"listChanged":false}}})
            }
            _ if !(modern || self.phase == Phase::Ready) => {
                return Some(fault(id, -32600, "请先初始化或声明协议版本"));
            }
            "tools/list" => json!({"tools":self.tools}),
            "tools/call" => {
                if !fields(p, &["name", "arguments", "_meta"]) || !p["name"].is_string() {
                    return Some(fault(id, -32602, "参数无效"));
                }
                let name = val(&p["name"]);
                let args = p.get("arguments").unwrap_or(&empty);
                let (text, error) =
                    if !args.is_object() || !self.tools.iter().any(|t| t["name"] == name) {
                        status("invalid_request")
                    } else {
                        invoke(name, args)
                    };
                json!({"content":[{"type":"text","text":text}],"isError":error})
            }
            _ => return Some(fault(id, -32601, "未知方法")),
        };
        if modern {
            if matches!(method, "server/discover" | "tools/list") {
                result["ttlMs"] = 0.into();
                result["cacheScope"] = "private".into();
            }
            result["_meta"] = meta;
            result["resultType"] = "complete".into()
        }
        Some(success(id, result))
    }

    pub fn serve(&mut self, mut invoke: impl FnMut(&str, &V) -> Response) -> Result<()> {
        let stdin = std::io::stdin();
        let stdout = std::io::stdout();
        let (mut input, mut output) = (stdin.lock(), stdout.lock());
        let mut buf = vec![];
        loop {
            buf.clear();
            let n = input
                .by_ref()
                .take(MAX_LINE + 1)
                .read_until(b'\n', &mut buf)
                .map_err(|_| "input")?;
            if n == 0 {
                break;
            }
            check(n as u64 <= MAX_LINE, "size")?;
            let reply = match strict_json(&buf) {
                Ok(request) => self.respond(&request, &mut invoke),
                Err(_) => Some(fault(&V::Null, -32700, "消息无法解析")),
            };
            if let Some(reply) = reply {
                writeln!(output, "{}", canonical(&reply))
                    .and_then(|_| output.flush())
                    .map_err(|_| "output")?
            }
        }
        Ok(())
    }
}
