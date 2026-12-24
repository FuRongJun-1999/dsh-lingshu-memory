//! 本地宿主适配器。会话、账户及发布范围由启动者绑定，工具只接收业务参数。
use crate::{
    Journal, Ledger, Result,
    access::{self, Policy},
    catalog, check,
    codec::*,
    ledger, store,
    view::{Keys, Row, View},
};
use serde_json::{Value as V, json};
use std::{
    collections::{BTreeMap, HashMap, HashSet, VecDeque},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};
mod cues;
pub(crate) mod read;
type Selection = BTreeMap<String, Keys>;
fn sha_text(s: &str) -> String {
    sha(s.as_bytes())
}
pub(crate) fn view(log: &Ledger, at: Time, known: Time) -> Result<View> {
    View::build(
        log,
        at,
        known,
        None,
        &crate::managed::model::PARTS.map(String::from),
    )
}
pub fn directory(home: &Path, session: &str) -> Result<PathBuf> {
    check(home.is_absolute() && key(session), "binding")?;
    Ok(home.join(sha_text(session)))
}
fn basename(p: &Path) -> Result<String> {
    p.file_name()
        .and_then(|v| v.to_str())
        .map(str::to_string)
        .ok_or("binding")
}
pub(crate) mod review;

pub mod binding;
mod dynamic;
use crate::managed::Channel as RecordChannel;
use crate::mcp::{self, DEFINITIONS};
pub use dynamic::{Bridge, Managed, ManagedOptions};

pub fn initialize(folder: &Path) -> Result<()> {
    check(
        folder.is_absolute()
            && !folder
                .components()
                .any(|p| matches!(p, std::path::Component::ParentDir))
            && !["//", r"\\"]
                .iter()
                .any(|p| folder.to_string_lossy().starts_with(*p)),
        "path",
    )?;
    let mut missing = vec![];
    let mut base = folder.parent().ok_or("path")?;
    while !store::exists(base)? {
        missing.push(base);
        base = base.parent().ok_or("path")?;
    }
    store::verify(base, true, false)?;
    for p in missing.into_iter().rev() {
        store::ensure_directory(p)?;
    }
    check(!store::exists(folder)?, "occupied")?;
    let builder = &mut std::fs::DirBuilder::new();
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        builder.mode(0o700);
    }
    builder.create(folder).map_err(|_| "occupied")?;
    Journal::create(folder)?;
    Ok(())
}

#[derive(Default)]
pub struct StaticOptions<'a> {
    pub writable: bool,
    pub indexed: bool,
    pub auto_file: bool,
    pub writer_role: &'a str,
    pub scope_home: Option<&'a Path>,
    pub domain: Option<&'a str>,
    pub scopes: &'a [String],
}
pub struct Channel {
    session: String,
    namespace: String,
    engine: Journal,
    roots: Vec<PathBuf>,
    publications: Vec<(String, String, Journal)>,
    reader: read::Reader,
    writable: bool,
    auto_file: bool,
    writer_role: String,
}
fn static_only(roots: &[PathBuf]) -> Result<()> {
    for root in roots {
        for name in [access::TABLE, access::HEAD] {
            check(!store::exists(&root.join(name))?, "managed_access_required")?
        }
    }
    Ok(())
}
impl Channel {
    pub fn open(home: &Path, session: &str, opt: StaticOptions) -> Result<Self> {
        check(
            opt.scopes.len() <= 8
                && (!opt.scopes.is_empty() || opt.scope_home.is_none() && opt.domain.is_none()),
            "binding",
        )?;
        let mut roots = vec![home.into()];
        let mut locations = vec![];
        if !opt.scopes.is_empty() {
            let base = opt.scope_home.ok_or("binding")?;
            let domain = opt.domain.ok_or("binding")?;
            roots.push(base.into());
            for scope in opt.scopes {
                let path = access::scope_directory(base, domain, scope)?;
                check(!locations.contains(&path), "binding")?;
                locations.push(path);
            }
        }
        let folder = directory(home, session)?;
        static_only(&roots)?;
        let engine = Journal::open(&folder)?;
        check(
            opt.writable || opt.writer_role.is_empty() && !opt.auto_file,
            "binding",
        )?;
        catalog::filing(&json!({"identity":opt.writer_role}))?;
        let mut publications = vec![];
        for (scope, p) in opt.scopes.iter().zip(locations) {
            publications.push((scope.clone(), basename(&p)?, Journal::open(&p)?));
        }
        Ok(Self {
            session: session.into(),
            namespace: format!("dsh-{}", basename(&folder)?),
            engine,
            roots,
            publications,
            reader: read::Reader::new(opt.indexed || opt.auto_file),
            writable: opt.writable,
            auto_file: opt.auto_file,
            writer_role: opt.writer_role.into(),
        })
    }
    pub fn call(&mut self, name: &str, args: &V) -> Result<V> {
        check(args.is_object(), "arguments")?;
        static_only(&self.roots)?;
        let now = chrono::Utc::now().fixed_offset();
        if name == "memory_write" {
            let log = self.engine.read()?;
            let v = view(&log, now, now)?;
            check(
                self.writable
                    && fields(args, &["token", "content", "recall"])
                    && args.get("content").is_some()
                    && key(val(&args["token"])),
                "write",
            )?;
            let token = format!(
                "dsh-{}",
                sha_text(&format!("{}:{}", self.namespace, val(&args["token"])))
            );
            let at = v
                .row(&token)
                .map(|r| r.note["occurred"].clone())
                .unwrap_or_else(|_| stamp(now).into());
            let mut note = json!({"id":token,"part":"diary","kind":"message","title":"DSH 工具陈述","body":args["content"],"event":"DSH 会话","occurred":at,"source":self.namespace});
            ledger::normalize_note(&mut note)?;
            let raw = args.get("recall").cloned().unwrap_or_else(|| json!({}));
            check(
                fields(&raw, &["function_name", "purposes", "aliases"]),
                "filing",
            )?;
            let mut filing = catalog::filing(&merge(raw, json!({"identity":self.writer_role})))?;
            if self.auto_file {
                catalog::complete(&note, &mut filing)?;
            }
            let mut changes = vec![json!({"op":"add","note":note})];
            if filing != catalog::empty() {
                changes.push(catalog::file_change(&log, &token, &note, filing, &V::Null)?)
            }
            static_only(&self.roots)?;
            let r = self.engine.write(changes, &log.head, &token, &stamp(now))?;
            return Ok(json!({"id":token,"duplicate":r["duplicate"],"revision":r["revision"]}));
        }
        check(matches!(name, "memory_get" | "memory_read"), "tool")?;
        let mut sources = vec![read::Source::new(
            &format!("session:{}", self.session),
            &self.namespace,
            &self.engine,
        )];
        sources.extend(
            self.publications
                .iter()
                .map(|(scope, ns, db)| read::Source::new(scope, ns, db)),
        );
        let (result, _) = self.reader.page(
            &sources,
            now,
            name == "memory_get",
            args,
            read::Page::default(),
        )?;
        static_only(&self.roots)?;
        Ok(result)
    }
}

pub enum Connection {
    Static(Box<Channel>),
    Managed(Box<Managed>),
    Records(Box<RecordChannel>),
}
impl Connection {
    pub fn tools(&self) -> Vec<V> {
        let mut names = vec!["memory_read", "memory_get"];
        let mut source = &DEFINITIONS["dsh"];
        let indexed = match self {
            Self::Records(c) => {
                source = &DEFINITIONS["records"];
                names.extend(["memory_next", "memory_history", "memory_recall"]);
                if c.writable {
                    names.extend(["memory_write", "memory_edit", "memory_withdraw"])
                }
                true
            }
            Self::Managed(c) => {
                if c.review_scope.is_some() {
                    names.push("memory_review")
                }
                names.extend(["memory_next", "memory_history"]);
                if c.bridge.is_some() {
                    names.extend(dynamic::NAMES)
                }
                c.indexed()
            }
            Self::Static(c) => {
                if c.writable {
                    names.push("memory_write")
                }
                c.reader.indexed
            }
        };
        let mut tools = names
            .into_iter()
            .map(|name| source[name].clone())
            .collect::<Vec<_>>();
        if !indexed {
            tools[0]["description"] = DEFINITIONS["plain"].clone()
        }
        tools
    }
    pub fn call(&mut self, name: &str, args: &V) -> Result<V> {
        match self {
            Self::Static(c) => c.call(name, args),
            Self::Managed(c) => c.call(name, args, false),
            Self::Records(c) => c.call(name, args),
        }
    }
    pub fn serve(&mut self) -> Result<()> {
        let mut server = mcp::Server::new("lingshu-dsh", env!("CARGO_PKG_VERSION"), self.tools());
        server.serve(|name, args| match self.call(name, args) {
            Ok(v) if v.is_object() => (canonical(&v), false),
            _ => mcp::status("unavailable"),
        })
    }
}
