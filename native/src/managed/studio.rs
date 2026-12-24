//! 浏览器和桌面的单账户受管操作。身份由宿主绑定，页面不能指定操作者。
use super::*;
use crate::legacy;

pub struct Studio {
    pub store: Records,
    review_scope: Option<String>,
}
impl Studio {
    pub fn new(store: Records, review_scope: Option<&str>) -> Result<Self> {
        if let Some(scope) = review_scope {
            check(
                store.scopes()?[scope]
                    .as_array()
                    .is_some_and(|x| x.iter().any(|r| r == "review")),
                "access",
            )?;
        }
        store.snapshot()?;
        Ok(Self {
            store,
            review_scope: review_scope.map(str::to_owned),
        })
    }
    pub fn request(&mut self, mut msg: V) -> Result<V> {
        check(
            exact(&msg, &["op", "action", "params"])
                && msg["op"] == "managed"
                && msg["action"].is_string()
                && msg["params"].is_object(),
            "invalid",
        )?;
        let params = msg["params"].take();
        self.invoke(val(&msg["action"]), params)
            .map_err(|e| match e {
                "stale_access"
                | "unavailable"
                | "store_unavailable"
                | "access"
                | "integrity"
                | "original_unavailable"
                | "original_permissions"
                | "markdown_upgrade_required"
                | "account"
                | "busy" => "unavailable",
                "stale_snapshot" | "token_conflict" | "state" | "basis" | "evidence"
                | "content" | "version" | "clock" | "date" | "purpose" => e,
                _ => "invalid",
            })
    }
    fn invoke(&self, action: &str, mut p: V) -> Result<V> {
        let store = &self.store;
        let scope = self.review_scope.as_deref();
        if action == "watch" && exact(&p, &[]) {
            return Ok(json!({"snapshot":store.snapshot()?}));
        }
        if action == "list"
            && fields(
                &p,
                &[
                    "query",
                    "part",
                    "scope",
                    "verification",
                    "purpose",
                    "date_by",
                    "since",
                    "through",
                    "offset",
                    "snapshot",
                ],
            )
        {
            if let Some(s) = scope {
                check(p["scope"].is_null() || p["scope"] == s, "access")?;
                p["scope"] = s.into();
            }
            p["limit"] = 12.into();
            let mut result = store.search(&p)?;
            for hit in result["hits"].as_array_mut().ok_or("integrity")? {
                let body = hit
                    .as_object_mut()
                    .ok_or("integrity")?
                    .remove("content")
                    .ok_or("integrity")?;
                let mut chars = string(&body)?.chars();
                let mut excerpt = chars.by_ref().take(92).collect::<String>();
                if chars.next().is_some() {
                    excerpt.push('…')
                }
                hit["excerpt"] = excerpt.into();
            }
            let allowed = store.capabilities()?;
            let a = &store.actor;
            result = merge(
                result,
                json!({"markdown":allowed["markdown"],"subject":a.subject,"session":a.session,"account":a.account,"scopes":allowed["scopes"]}),
            );
            if let Some(s) = scope {
                result["review_scope"] = s.into();
                result["scopes"] = json!({(s):["review"]});
            }
            return Ok(result);
        }
        if matches!(action, "add" | "edit" | "withdraw" | "verify" | "reopen") {
            let data = &p["data"];
            check(
                exact(&p, &["confirmed", "data"])
                    && p["confirmed"] == true
                    && data.is_object()
                    && data.get("action").is_none(),
                "confirmation",
            )?;
            if let Some(s) = scope {
                check(
                    matches!(action, "verify" | "reopen") && data["scope"] == s,
                    "access",
                )?;
            }
            return Ok(json!({"receipt":store.submit(action,data)?}));
        }
        let rid = val(&p["id"]);
        check(
            matches!(action, "get" | "history" | "original")
                && p.get("snapshot").is_some()
                && key(rid),
            "invalid",
        )?;
        check(p["snapshot"] == store.snapshot()?, "stale_snapshot")?;
        let opt = |name: &str| -> Result<Option<&str>> {
            if p[name].is_null() {
                Ok(None)
            } else {
                p[name].as_str().map(Some).ok_or("invalid")
            }
        };
        let result = match action {
            "get" if fields(&p, &["id", "snapshot", "version"]) => {
                json!({"item":store.get(rid,opt("version")?,scope)?})
            }
            "history" if fields(&p, &["id", "snapshot", "before"]) => {
                let list = store.history(rid, 13, opt("before")?, scope)?;
                let items = array(&list)?;
                json!({"versions":&items[..items.len().min(12)],"truncated":items.len()>12})
            }
            "original" if exact(&p, &["id", "snapshot"]) => {
                let (item, raw) = store.original(rid, scope)?;
                json!({"item":item,"header":legacy::parse_header(&raw)?,"original":legacy::utf8_sig(&raw)?})
            }
            _ => return Err("invalid"),
        };
        check(p["snapshot"] == store.snapshot()?, "stale_snapshot")?;
        Ok(result)
    }
}
impl crate::server::Service for Studio {
    fn request(&mut self, msg: V) -> Result<V> {
        Self::request(self, msg)
    }
}
