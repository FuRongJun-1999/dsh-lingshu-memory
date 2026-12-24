//! 草案有效期两分钟。冻结内容、确认码和持有人裁决在同一临界区处理。
use super::*;
use std::time::{Duration, Instant};
const LIFETIME: Duration = Duration::from_secs(900);
const REVIEW: Duration = Duration::from_secs(120);
struct Pending {
    table: V,
    digest: String,
    view: V,
    ticket: String,
    base: V,
    due: Instant,
    sent: bool,
}
pub struct Console {
    host: Authority,
    notify: Box<dyn FnMut(&str) + Send>,
    end: Instant,
    pending: Option<Pending>,
    result: Option<V>,
}
fn line(row: &V) -> String {
    if row.is_null() {
        return "未登记".into();
    }
    let kind = |s: &str| match s {
        "human" => "人类",
        "ai" => "AI",
        "designer" => "AI 设计者",
        "service" => "程序",
        _ => "未分类",
    };
    let owner = format!(
        "{}（{}）",
        val(&row["subject"]),
        kind(val(&row["subject_kind"]))
    );
    let actor = val(&row["operator"]);
    let actor = format!(
        "{}（{}）",
        if actor.is_empty() { "未登记" } else { actor },
        kind(val(&row["operator_kind"]))
    );
    let mut scopes = vec![];
    for (scope, rights) in row["grants"].as_object().into_iter().flatten() {
        let mut names = vec!["读取"];
        names.extend(
            rights
                .as_array()
                .into_iter()
                .flatten()
                .map(|v| match val(v) {
                    "write" => "写入/订正/撤回",
                    "review" => "核准/重开",
                    "import" => "迁入",
                    _ => "未知",
                }),
        );
        scopes.push(format!("{scope} [{}]", names.join("、")));
    }
    format!(
        "主体 {owner} / 执行人 {actor} / {}{}",
        scopes.join("，"),
        if row["maintain"] == true {
            " / 维护索引"
        } else {
            ""
        }
    )
}
fn notice(view: &V, ticket: &str) -> String {
    let mut lines = vec![
        format!(
            "\n授权裁决 · 账户 {} · 持有人 {} · 第 {} 版",
            val(&view["account"]),
            val(&view["holder"]),
            view["revision"]
        ),
        format!(
            "提案 {ticket} · 摘要 {} · 生效后共 {} 个会话",
            val(&view["stamp"]),
            view["total"]
        ),
    ];
    if view["mode"] != "manage" {
        lines.push("首次登记持有人，将创建独立密钥。请确认你有权管理这个账户。".into())
    }
    if view["public"] == true {
        lines.push("账户已开放独立公共发布库，全部在册会话一并具有该范围的读取资格。".into())
    }
    for item in view["changes"].as_array().into_iter().flatten() {
        lines.push(format!("会话 {}", val(&item["session"])));
        lines.push(format!("  原  {}", line(&item["before"])));
        lines.push(format!(
            "  新  {}",
            if item["after"].is_null() {
                "永久停用，编号不可复用".into()
            } else {
                line(&item["after"])
            }
        ));
    }
    lines.push("原授权连接须重新绑定。若有一处与预期不符，请拒绝。".into());
    lines.push(format!(
        "在本终端确认请输入 approve {ticket}    拒绝请输入 deny {ticket}"
    ));
    lines.join("\n")
}
impl Console {
    pub fn new(host: Authority, notify: impl FnMut(&str) + Send + 'static) -> Self {
        Self {
            host,
            notify: Box::new(notify),
            end: Instant::now() + LIFETIME,
            pending: None,
            result: None,
        }
    }
    fn finish(&mut self, status: &str, extra: V) -> V {
        let id = self.pending.take().expect("裁决必须对应待审提案").ticket;
        let answer = merge(json!({"status":status,"ticket":id}), extra);
        self.result = Some(answer.clone());
        answer
    }
    fn live(&mut self) -> Result<u64> {
        let now = Instant::now();
        if now >= self.end {
            self.pending = None;
            self.result = None;
            return Err("locked");
        }
        if self.pending.as_ref().is_some_and(|p| now >= p.due) {
            self.finish("expired", json!({}));
        }
        Ok((self.end - now).as_secs())
    }
    pub fn decide(&mut self, command: &str) -> Result<V> {
        self.live()?;
        let p = self
            .pending
            .as_ref()
            .filter(|p| p.sent)
            .ok_or("no_request")?;
        if command == format!("deny {}", p.ticket) {
            return Ok(self.finish("denied", json!({})));
        }
        check(command == format!("approve {}", p.ticket), "confirmation")?;
        let result = (|| {
            check(digest(&p.table) == p.digest, "confirmation")?;
            let active = self.host.confirm(&p.table, &p.base)?;
            check(p.view["stamp"] == active.stamp, "stale_access")?;
            Ok(json!({"stamp":active.stamp,"revision":active.revision}))
        })();
        match result {
            Ok(data) => Ok(self.finish("issued", data)),
            Err(e) => {
                self.finish("failed", json!({"reason":e}));
                Err(e)
            }
        }
    }
    pub fn request(&mut self, msg: V) -> Result<V> {
        let ttl = self.live()?;
        let op = val(&msg["op"]);
        match op {
            "lock" if exact(&msg, &["op"]) => {
                self.end = Instant::now();
                self.pending = None;
                self.result = None;
                Ok(json!({"status":"locked"}))
            }
            "state" if exact(&msg, &["op"]) => Ok(merge(self.host.state()?, json!({"ttl":ttl}))),
            "preview" if exact(&msg, &["op", "draft", "stamp"]) => {
                check(self.pending.is_none(), "pending")?;
                let (table, view) = self.host.preview(&msg["stamp"], &msg["draft"])?;
                let ticket = random::<5>()?
                    .iter()
                    .map(|b| format!("{b:02x}"))
                    .collect::<String>();
                self.live()?;
                let due = self.end.min(Instant::now() + REVIEW);
                self.pending = Some(Pending {
                    digest: digest(&table),
                    table,
                    view: view.clone(),
                    ticket: ticket.clone(),
                    base: msg["stamp"].clone(),
                    due,
                    sent: false,
                });
                Ok(merge(
                    view,
                    json!({"ticket":ticket,"ttl":due.saturating_duration_since(Instant::now()).as_secs()}),
                ))
            }
            "submit" | "result" | "cancel" if exact(&msg, &["op", "ticket"]) => {
                let id = &msg["ticket"];
                if op == "result"
                    && let Some(result) = &self.result
                    && result["ticket"] == *id
                {
                    return Ok(result.clone());
                }
                let p = self
                    .pending
                    .as_mut()
                    .filter(|p| *id == p.ticket)
                    .ok_or("expired")?;
                if op == "cancel" {
                    return Ok(self.finish("cancelled", json!({})));
                }
                if op == "submit" {
                    check(!p.sent, "pending")?;
                    (self.notify)(&notice(&p.view, &p.ticket));
                    p.sent = true;
                }
                Ok(json!({"status":if p.sent{"waiting"}else{"preview"},"ticket":id}))
            }
            _ => Err("invalid"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn expiry_does_not_create_credentials() {
        let dir = tempfile::tempdir().unwrap();
        let home = dir.path().join("account");
        std::fs::create_dir(&home).unwrap();
        let key = dir.path().join("owner.key");
        let host = Authority::open(&home, "demo", "lin", &key, "new").unwrap();
        let mut console = Console::new(host, |_| {});
        let draft = json!({"rows":[{"session":"read","subject":"lin","subject_kind":"human","operator":"lin","operator_kind":"human","maintain":true,"grants":{"session:read":["write"]}}],"retire":[]});
        let state = console.request(json!({"op":"state"})).unwrap();
        let view = console
            .request(json!({"op":"preview","draft":draft,"stamp":state["stamp"]}))
            .unwrap();
        let id = val(&view["ticket"]);
        console.request(json!({"op":"submit","ticket":id})).unwrap();
        console.pending.as_mut().unwrap().due = Instant::now();
        assert_eq!(console.decide(&format!("approve {id}")), Err("no_request"));
        assert_eq!(
            console.request(json!({"op":"result","ticket":id})).unwrap()["status"],
            "expired"
        );
        console.end = Instant::now();
        assert_eq!(
            console.request(json!({"op":"result","ticket":id})),
            Err("locked")
        );
        assert!(console.result.is_none());
        assert!(!key.exists());
    }
}
