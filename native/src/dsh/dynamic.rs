//! 动态读取独立于受管写入通道。每次交付前重验有效权限与转述回执。
use super::*;
use crate::transfer::Record;
pub(super) const NAMES: [&str; 4] = ["cg", "mdcg_search", "mdcg_recall", "mdcg_get"];

pub struct Bridge {
    ticket: String,
    tenant: String,
}
impl Bridge {
    pub fn new(ticket: &str, tenant: &str) -> Result<Self> {
        check(fingerprint(&json!(ticket)) && key(tenant), "binding")?;
        Ok(Self {
            ticket: ticket.into(),
            tenant: tenant.into(),
        })
    }
    fn translate(&self, name: &str, args: &V) -> Result<(&'static str, V)> {
        check(args.is_object() && NAMES.contains(&name), "unsupported")?;
        let mut args = args.clone();
        if name == "cg" {
            check(args["op"] == "read", "unsupported")?;
            args.as_object_mut().unwrap().remove("op");
        }
        if matches!(name, "cg" | "mdcg_get") && exact(&args, &["node_id"]) {
            return Ok((
                "memory_get",
                json!({"id":crate::legacy::record_id(&self.tenant,val(&args["node_id"]))?}),
            ));
        }
        check(
            name != "mdcg_get" && exact(&args, &["query"]),
            "unsupported",
        )?;
        Ok(("memory_read", args))
    }
    fn narrow(&self, sources: &[read::Source], selection: Option<&Selection>) -> Result<Selection> {
        let mut matching = sources
            .iter()
            .filter(|s| s.ticket.as_deref() == Some(&self.ticket));
        let source = matching.next().ok_or("unavailable")?;
        check(matching.next().is_none(), "unavailable")?;
        let mut ids = source.transfers.clone();
        if let Some(sel) = selection {
            ids.retain(|id| sel.get(&source.scope).is_some_and(|v| v.contains(id)))
        }
        Ok(BTreeMap::from([(source.scope.clone(), ids)]))
    }
}

struct Publication {
    scope: String,
    namespace: String,
    engine: Journal,
    receipt: Option<Record>,
    head: Option<String>,
    ids: Keys,
    warning: Option<&'static str>,
}
impl Publication {
    fn bind(home: &Path, scope: &str, p: &Policy, retained: Option<&Self>) -> Result<Self> {
        let folder = access::scope_directory(home, &p.account, scope)?;
        let namespace = basename(&folder)?;
        let mut warning = None;
        let record = if p.issued {
            match Record::read(home, namespace.strip_prefix("scope-").ok_or("binding")?) {
                Ok(row) => row.filter(|r| r.state == "ready" && r.stamp == p.stamp),
                Err(_) => {
                    warning = Some("receipt_unreadable");
                    None
                }
            }
        } else {
            None
        };
        let previous = retained
            .filter(|old| record.is_some() && old.namespace == namespace && record == old.receipt);
        let engine = if let Some(prior) = previous {
            store::verify(&folder.join("journal.json"), false, true)?;
            prior.engine.clone()
        } else {
            Journal::open(&folder)?
        };
        let mut publication = Self {
            scope: scope.into(),
            namespace,
            engine,
            receipt: None,
            head: None,
            ids: Keys::new(),
            warning,
        };
        if let Some(row) = record {
            let log = publication.engine.read()?;
            match row.imported(&log) {
                Ok(ids) => {
                    publication.head = Some(log.head);
                    publication.ids = ids;
                    publication.receipt = Some(row);
                }
                Err(_) => publication.warning = Some("batch_mismatch"),
            }
        }
        Ok(publication)
    }
    fn source(&self) -> read::Source<'_> {
        read::Source {
            scope: self.scope.clone(),
            namespace: self.namespace.clone(),
            engine: &self.engine,
            transfer_head: self.head.clone(),
            transfers: self.ids.clone(),
            ticket: self.receipt.as_ref().map(Record::ticket),
        }
    }
}
struct Cursor {
    until: Instant,
    stamp: String,
    term: String,
    horizon: Option<(Time, Time)>,
    offset: usize,
    state: String,
}
#[derive(Default)]
pub struct ManagedOptions {
    pub selection: Option<BTreeMap<String, Keys>>,
    pub indexed: bool,
    pub review_scope: Option<String>,
    pub require_issued: bool,
    pub bridge: Option<Bridge>,
}
pub struct Managed {
    home: PathBuf,
    session: String,
    account: String,
    subject: String,
    engine: Journal,
    namespace: String,
    pub(super) review_scope: Option<String>,
    pub(super) bridge: Option<Bridge>,
    selection: Option<Selection>,
    reader: read::Reader,
    pages: VecDeque<(String, Cursor)>,
    pub notices: Keys,
    publication: Option<Publication>,
    access: Policy,
}
fn current(
    home: &Path,
    account: &str,
    subject: &str,
    session: &str,
    require: bool,
) -> Result<Policy> {
    check([account, subject, session].into_iter().all(key), "binding")?;
    let p = access::load_policy(home, require)?;
    p.authorized(account, subject, session)?;
    Ok(p)
}
impl Managed {
    pub fn open(
        home: &Path,
        session: &str,
        account: &str,
        subject: &str,
        opt: ManagedOptions,
    ) -> Result<Self> {
        check(
            opt.bridge.is_none() || opt.require_issued && opt.review_scope.is_none(),
            "binding",
        )?;
        let access = current(home, account, subject, session, opt.require_issued)?;
        if let Some(scope) = &opt.review_scope {
            check(
                opt.selection.is_none()
                    && (scope == "session"
                        || access
                            .authorized(account, subject, session)?
                            .contains(scope)),
                "binding",
            )?
        }
        let folder = directory(home, session)?;
        Ok(Self {
            home: home.into(),
            session: session.into(),
            account: account.into(),
            subject: subject.into(),
            namespace: format!("dsh-{}", basename(&folder)?),
            engine: Journal::open(&folder)?,
            access,
            review_scope: opt.review_scope,
            bridge: opt.bridge,
            selection: opt.selection,
            reader: read::Reader::new(opt.indexed),
            notices: Keys::new(),
            pages: VecDeque::new(),
            publication: None,
        })
    }
    pub fn indexed(&self) -> bool {
        self.reader.indexed
    }
    pub fn stamp(&self) -> &str {
        &self.access.stamp
    }
    fn clear(&mut self) {
        self.pages.clear();
        self.reader.clear();
        self.notices.clear();
        self.publication = None;
    }
    fn refresh(&mut self) -> Result<()> {
        let next = match current(
            &self.home,
            &self.account,
            &self.subject,
            &self.session,
            self.access.issued,
        ) {
            Ok(p) if p.revision > self.access.revision || p.stamp == self.access.stamp => p,
            Ok(_) => {
                self.clear();
                return Err("stale_access");
            }
            Err(e) => {
                self.clear();
                return Err(e);
            }
        };
        if self.access.stamp != next.stamp {
            self.clear()
        } else {
            let now = Instant::now();
            self.pages.retain(|(_, c)| now < c.until);
        }
        self.access = next;
        Ok(())
    }
    fn review(&mut self, now: Time, args: &V) -> Result<V> {
        let granted = self.access.stamp.clone();
        let scope = self.review_scope.as_deref().ok_or("review")?;
        let (scope, namespace, engine) = if scope == "session" {
            (
                format!("session:{}", self.session),
                self.namespace.clone(),
                self.engine.clone(),
            )
        } else {
            check(
                self.access
                    .authorized(&self.account, &self.subject, &self.session)?
                    .iter()
                    .any(|s| s == scope),
                "binding",
            )?;
            let folder = access::scope_directory(&self.home, &self.account, scope)?;
            (scope.into(), basename(&folder)?, Journal::open(&folder)?)
        };
        let empty = Keys::new();
        let ctx = review::Context {
            scope: &scope,
            namespace: &namespace,
            account: &self.account,
            stamp: &granted,
            denied: self.access.withdrawn.get(&scope).unwrap_or(&empty),
        };
        let v = view(&engine.read()?, now, now)?;
        let result = ctx.run(&v, args)?;
        check(engine.read()?.head == v.head, "stale_snapshot")?;
        self.refresh()?;
        check(self.access.stamp == granted, "stale_access")?;
        Ok(result)
    }
    fn remember(
        &mut self,
        term: &str,
        horizon: Option<(Time, Time)>,
        offset: usize,
        state: String,
    ) -> Result<String> {
        if self.pages.len() >= 16 {
            self.pages.pop_front();
        }
        let token = access::random::<24>()?
            .iter()
            .map(|v| format!("{v:02x}"))
            .collect::<String>();
        self.pages.push_back((
            token.clone(),
            Cursor {
                until: Instant::now() + Duration::from_secs(60),
                stamp: self.access.stamp.clone(),
                term: term.into(),
                horizon,
                offset,
                state,
            },
        ));
        Ok(token)
    }
    pub fn call(&mut self, name: &str, args: &V, inventory: bool) -> Result<V> {
        self.notices.clear();
        let legacy = NAMES.contains(&name);
        let (name, mut args) = if legacy {
            check(!inventory, "unsupported")?;
            self.bridge
                .as_ref()
                .ok_or("unsupported")?
                .translate(name, args)?
        } else {
            (name, args.clone())
        };
        check(
            !inventory
                || self.bridge.is_none() && self.selection.is_some() && name == "memory_read",
            "binding",
        )?;
        check(
            args.is_object()
                && matches!(
                    name,
                    "memory_read"
                        | "memory_get"
                        | "memory_history"
                        | "memory_next"
                        | "memory_review"
                ),
            "arguments",
        )?;
        self.refresh()?;
        let granted = self.access.stamp.clone();
        let now = chrono::Utc::now().fixed_offset();
        if name == "memory_review" {
            return self.review(now, &args);
        }
        let (mut horizon, mut previous, mut offset) = (None, None, 0);
        if name == "memory_next" {
            check(
                exact(&args, &["cursor"]) && key(val(&args["cursor"])),
                "cursor",
            )?;
            let pos = self
                .pages
                .iter()
                .position(|(k, _)| args["cursor"] == *k)
                .ok_or("cursor")?;
            let (_, cursor) = self.pages.remove(pos).ok_or("cursor")?;
            check(
                Instant::now() < cursor.until && cursor.stamp == granted,
                "stale_cursor",
            )?;
            args = json!({"query":cursor.term});
            horizon = cursor.horizon;
            offset = cursor.offset;
            previous = Some(cursor.state);
        } else if name == "memory_history" {
            check(
                exact(&args, &["query", "valid_at", "known_by"]),
                "arguments",
            )?;
            let (valid, known) = (
                instant(val(&args["valid_at"]))?,
                instant(val(&args["known_by"]))?,
            );
            check(valid.max(known) <= now, "future")?;
            horizon = Some((valid, known));
            args = pick(&args, &["query"]);
        }
        let retained = self.publication.take();
        let scopes = self
            .access
            .authorized(&self.account, &self.subject, &self.session)?;
        let bindings = scopes
            .iter()
            .map(|s| Publication::bind(&self.home, s, &self.access, retained.as_ref()))
            .collect::<Result<Vec<_>>>()?;
        self.notices = bindings
            .iter()
            .filter_map(|b| b.warning.map(str::to_string))
            .collect();
        let mut sources = vec![read::Source::new(
            &format!("session:{}", self.session),
            &self.namespace,
            &self.engine,
        )];
        sources.extend(bindings.iter().map(Publication::source));
        let narrowed = self
            .bridge
            .as_ref()
            .map(|b| b.narrow(&sources, self.selection.as_ref()))
            .transpose()?;
        let selection = narrowed.as_ref().or(self.selection.as_ref());
        let limits = read::Limits {
            account: &self.account,
            withdrawn: &self.access.withdrawn,
            selection,
        };
        let (mut result, state) = self.reader.page(
            &sources,
            now,
            name == "memory_get",
            &args,
            read::Page {
                limits: Some(limits),
                horizon,
                offset,
                previous: previous.as_deref(),
                inventory,
                translated: legacy && name == "memory_get",
            },
        )?;
        let mut partial = false;
        for b in &bindings {
            if selection.is_some_and(|s| s.get(&b.scope).is_none_or(Keys::is_empty)) {
                continue;
            }
            partial |= b.warning.is_some();
            if let Some(record) = &b.receipt
                && Record::read(&self.home, &record.scope)
                    .ok()
                    .flatten()
                    .as_ref()
                    != Some(record)
            {
                self.clear();
                self.notices.insert("receipt_changed".into());
                return Err("stale_transfer");
            }
        }
        self.refresh()?;
        check(self.access.stamp == granted, "stale_access")?;
        if self.reader.indexed {
            for b in bindings {
                let Some(receipt) = &b.receipt else { continue };
                if self
                    .selection
                    .as_ref()
                    .is_some_and(|s| s.get(&b.scope).is_none_or(Keys::is_empty))
                    || self
                        .bridge
                        .as_ref()
                        .is_some_and(|link| link.ticket != receipt.ticket())
                {
                    continue;
                }
                if b.engine
                    .path()
                    .join("journal.json")
                    .metadata()
                    .is_ok_and(|m| m.len() <= 8 * 1024 * 1024)
                {
                    self.publication = Some(b);
                    break;
                }
            }
        }
        if partial {
            result["partial"] = true.into();
        }
        if name != "memory_get" && result["truncated"] == true {
            result["cursor"] = self
                .remember(
                    val(&args["query"]),
                    horizon,
                    offset + 5,
                    state.ok_or("stale_cursor")?,
                )?
                .into();
        }
        result["access_stamp"] = granted.into();
        result["use"] = "reference_only".into();
        if self.bridge.is_some() {
            result["format"] = "lingshu-transfer-read/1".into()
        }
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded_pages_recheck_every_grant() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        initialize(&directory(root, "s").unwrap()).unwrap();
        let mut table = json!({"revision":1,"account":"demo","status":"current","public":false,"sessions":{"s":"u"},"identities":[],"projects":{},"shares":{},"withdrawn":{}});
        let p = access::issue(root, &table, &V::Null, None, false, true, || Ok(())).unwrap();
        let mut m = Managed::open(
            root,
            "s",
            "demo",
            "u",
            ManagedOptions {
                require_issued: true,
                ..Default::default()
            },
        )
        .unwrap();
        let mut oldest = String::new();
        for index in 0..17 {
            let token = m.remember("云雀", None, index, "page".into()).unwrap();
            if index == 0 {
                oldest = token;
            }
        }
        assert_eq!(m.pages.len(), 16);
        assert!(
            m.call("memory_next", &json!({"cursor":oldest}), false)
                .is_err()
        );
        m.pages.front_mut().unwrap().1.until = Instant::now();
        m.refresh().unwrap();
        assert_eq!(m.pages.len(), 15);
        table["revision"] = 2.into();
        access::issue(root, &table, &p.stamp.into(), None, false, true, || Ok(())).unwrap();
        m.refresh().unwrap();
        assert!(m.pages.is_empty());
    }
}
