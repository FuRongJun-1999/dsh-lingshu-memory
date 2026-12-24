//! DSH 受管通道固定到一个已批准范围。自动调阅只允许当前已核准版本。
use super::*;
use std::{
    collections::VecDeque,
    time::{Duration, Instant},
};
const PAGE: usize = 5;
const CHARS: usize = 6000;
enum Cursor {
    Search {
        args: V,
        auto: bool,
    },
    Get {
        rid: String,
        version: String,
        start: usize,
        head: String,
    },
    History {
        rid: String,
        before: String,
        head: String,
    },
}
pub struct Channel {
    pub store: Records,
    pub scope: String,
    pub writable: bool,
    pages: VecDeque<(String, Instant, Cursor)>,
}
impl Channel {
    pub fn open(
        home: &Path,
        session: &str,
        account: &str,
        subject: &str,
        scope: &str,
        writable: bool,
    ) -> Result<Self> {
        let store = Records::open(home, account, subject, session)?;
        check(
            !writable || store.actor.operator_kind.as_deref() != Some("human"),
            "human_operator",
        )?;
        let grants = store.scopes()?;
        check(
            grants.get(scope).is_some()
                && (!writable
                    || grants[scope]
                        .as_array()
                        .is_some_and(|v| v.iter().any(|s| s == "write"))),
            "access",
        )?;
        Ok(Self {
            store,
            scope: scope.into(),
            writable,
            pages: VecDeque::new(),
        })
    }
    fn page(&mut self, result: &mut V, state: Cursor) -> Result<()> {
        if self.pages.len() >= 32 {
            self.pages.pop_front();
        }
        let token = access::random::<24>()?
            .iter()
            .map(|v| format!("{v:02x}"))
            .collect::<String>();
        result["cursor"] = token.clone().into();
        self.pages
            .push_back((token, Instant::now() + Duration::from_secs(120), state));
        Ok(())
    }
    fn search(&mut self, mut args: V, auto: bool) -> Result<V> {
        check(text(&args["query"], 128), "query")?;
        args["scope"] = self.scope.clone().into();
        args["limit"] = PAGE.into();
        if auto {
            args["verification"] = "verified".into()
        }
        let mut page = self.store.search(&args)?;
        for hit in page["hits"].as_array_mut().ok_or("integrity")? {
            check(
                !auto || hit["verification"] == "verified" && hit["use"] == "reviewed",
                "verification",
            )?;
            let mut chars = string(&hit["content"])?.chars();
            let excerpt = chars.by_ref().take(1200).collect::<String>();
            hit["partial"] = chars.next().is_some().into();
            hit["content"] = excerpt.into();
        }
        let mut result = json!({"hits":page["hits"],"mode":if auto{"reviewed_only"}else{"lookup"},"truncated":page["truncated"]});
        if page["truncated"] == true {
            args["offset"] = (args["offset"].as_u64().unwrap_or_default() + PAGE as u64).into();
            args["snapshot"] = page["snapshot"].take();
            self.page(&mut result, Cursor::Search { args, auto })?;
        }
        Ok(result)
    }
    fn current(&self, rid: &str, head: Option<&str>) -> Result<V> {
        let current = self.store.get(rid, None, Some(&self.scope))?;
        check(
            current["scope"] == self.scope && head.is_none_or(|s| current["version"] == s),
            "unavailable",
        )?;
        Ok(current)
    }
    fn get(
        &mut self,
        rid: &str,
        version: Option<&str>,
        start: usize,
        head: Option<&str>,
    ) -> Result<V> {
        let current = self.current(rid, head)?;
        let mut item = if version.is_none() {
            current.clone()
        } else {
            self.store.get(rid, version, Some(&self.scope))?
        };
        let content = string(&item["content"])?;
        let size = content.chars().count();
        let stop = (start + CHARS).min(size);
        let part = content.chars().skip(start).take(CHARS).collect::<String>();
        item = merge(
            item,
            json!({"content":part,"start":start,"end":stop,"total":size,"partial":start>0||stop<size}),
        );
        if version.is_some() {
            check(
                self.store.get(rid, None, Some(&self.scope))?["version"] == current["version"],
                "stale_snapshot",
            )?
        }
        let mut result = json!({"item":item});
        if stop < size {
            self.page(
                &mut result,
                Cursor::Get {
                    rid: rid.into(),
                    version: string(&item["version"])?.into(),
                    start: stop,
                    head: string(&current["version"])?.into(),
                },
            )?;
        }
        Ok(result)
    }
    fn history(&mut self, rid: &str, before: Option<&str>, head: Option<&str>) -> Result<V> {
        let item = self.current(rid, head)?;
        let rows = self
            .store
            .history(rid, PAGE + 1, before, Some(&self.scope))?;
        let rows = array(&rows)?;
        check(
            self.store.get(rid, None, Some(&self.scope))?["version"] == item["version"],
            "stale_snapshot",
        )?;
        let mut result = json!({"id":rid,"versions":&rows[..rows.len().min(PAGE)]});
        if rows.len() > PAGE {
            self.page(
                &mut result,
                Cursor::History {
                    rid: rid.into(),
                    before: string(&rows[PAGE - 1]["version"])?.into(),
                    head: string(&item["version"])?.into(),
                },
            )?;
        }
        Ok(result)
    }
    fn dispatch(&mut self, name: &str, args: &V) -> Result<V> {
        check(args.is_object(), "arguments")?;
        match name {
            "memory_read" | "memory_recall" => {
                check(
                    args.get("query").is_some()
                        && fields(
                            args,
                            &["query", "part", "since", "through", "date_by", "purpose"],
                        )
                        && args.as_object().unwrap().values().all(V::is_string),
                    "arguments",
                )?;
                self.search(args.clone(), name == "memory_recall")
            }
            "memory_history" if exact(args, &["id"]) => self.history(val(&args["id"]), None, None),
            "memory_get" if exact(args, &["id"]) || exact(args, &["id", "version"]) => {
                check(args.get("version").is_none_or(|v| key(val(v))), "version")?;
                self.get(val(&args["id"]), args["version"].as_str(), 0, None)
            }
            "memory_next" if exact(args, &["cursor"]) => {
                let id = val(&args["cursor"]);
                let index = self.pages.iter().position(|p| p.0 == id).ok_or("cursor")?;
                let (_, until, state) = self.pages.remove(index).ok_or("cursor")?;
                check(Instant::now() < until, "cursor")?;
                match state {
                    Cursor::Search { args, auto } => self.search(args, auto),
                    Cursor::Get {
                        rid,
                        version,
                        start,
                        head,
                    } => self.get(&rid, Some(&version), start, Some(&head)),
                    Cursor::History { rid, before, head } => {
                        self.history(&rid, Some(&before), Some(&head))
                    }
                }
            }
            _ => {
                check(self.writable, "operation")?;
                let (action, mut required) = match name {
                    "memory_write" => ("add", vec!["token", "part", "title", "content"]),
                    "memory_edit" => ("edit", vec!["token", "id", "expected", "title", "content"]),
                    "memory_withdraw" => ("withdraw", vec!["token", "id", "expected"]),
                    _ => return Err("operation"),
                };
                check(required.iter().all(|s| args.get(*s).is_some()), "arguments")?;
                if action != "withdraw" {
                    required.extend(["purpose", "occurred_on"])
                }
                check(fields(args, &required), "arguments")?;
                let data = merge(args.clone(), json!({"scope":self.scope}));
                Ok(json!({"receipt":self.store.submit(action,&data)?}))
            }
        }
    }
    pub fn call(&mut self, name: &str, args: &V) -> Result<V> {
        let result = self.dispatch(name, args)?;
        check(self.store.scopes()?.get(&self.scope).is_some(), "access")?;
        Ok(merge(
            result,
            json!({"format":"lingshu-records/1","access_stamp":self.store.actor.stamp,"use":"reference_only"}),
        ))
    }
}
