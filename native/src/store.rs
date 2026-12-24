//! 个人资料库。先准备原件和目录，最后只发布一份清单。
use crate::{Ledger, Result, check, codec::*, ledger::local_scope};
use flate2::{Compression, write::ZlibEncoder};
use rusqlite::{Connection, OpenFlags, limits::Limit, params};
use serde_json::{Value as V, json};
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
};
use uuid::Uuid;

pub(crate) const MAX: usize = 32 * 1024 * 1024;
mod projection;
pub(crate) use projection::Projection;
const FORMAT: &str = "lingshu/markdown/1";
const INLINE: &str = "lingshu/1";
const DB: &str = "journal.sqlite3";
const FILE: &str = "journal.json";
#[derive(Debug, Clone)]
pub struct Journal {
    root: PathBuf,
    scope: V,
}
struct Snapshot {
    log: Ledger,
    refs: Option<Vec<V>>,
    size: usize,
}
trait Readable<T> {
    fn valid(self) -> Result<T>;
}
impl<T, E> Readable<T> for std::result::Result<T, E> {
    fn valid(self) -> Result<T> {
        self.map_err(|_| "integrity")
    }
}
pub(crate) fn exists(p: &Path) -> Result<bool> {
    match p.symlink_metadata() {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
        _ => Err("original_unavailable"),
    }
}
/// 功能名：拒绝重定向与多链接。适用条件：本机专用目录和独立原件。
/// 子功能：按操作系统核对类型和权限。不适用条件：不代替用户核对云同步与共享范围。
pub(crate) fn verify(p: &Path, dir: bool, private: bool) -> Result<()> {
    let meta = p.symlink_metadata().map_err(|_| "original_unavailable")?;
    check(
        if dir { meta.is_dir() } else { meta.is_file() },
        "original_permissions",
    )?;
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        check(meta.file_attributes() & 0x400 == 0, "original_permissions")?;
        if private && !dir {
            use std::os::windows::io::AsRawHandle;
            use windows_sys::Win32::Storage::FileSystem::{
                BY_HANDLE_FILE_INFORMATION, GetFileInformationByHandle,
            };
            let file = File::open(p).valid()?;
            let mut info = BY_HANDLE_FILE_INFORMATION::default();
            // 句柄在调用期间有效，系统只向局部结构写入文件属性。
            let ok = unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) };
            check(ok != 0 && info.nNumberOfLinks == 1, "original_permissions")?;
        }
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if private {
            check(
                (dir || meta.nlink() == 1) && meta.mode() & 0o077 == 0,
                "original_permissions",
            )?;
        }
    }
    Ok(())
}
pub(crate) fn fresh(p: &Path) -> Result<File> {
    let mut opts = OpenOptions::new();
    opts.create_new(true).write(true).read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    opts.open(p).map_err(|_| "unavailable")
}
pub(crate) fn ensure_directory(p: &Path) -> Result<()> {
    if !exists(p)? {
        let b = &mut fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            b.mode(0o700);
        }
        b.create(p).valid()?;
    }
    verify(p, true, true)
}
pub(crate) fn sync_dir(p: &Path) -> Result<()> {
    #[cfg(unix)]
    File::open(p).valid()?.sync_all().valid()?;
    #[cfg(windows)]
    let _ = p;
    Ok(())
}
/// 功能名：原子发布单个文件。适用条件：目录已在独占锁中核对。
/// 子功能：同目录独占创建、写入、同步、替换并同步目录。不适用条件：不能替代跨文件事务。
pub(crate) fn publish(p: &Path, data: &[u8], replace: bool) -> Result<()> {
    let parent = p.parent().ok_or("selection")?;
    publish_via(
        p,
        data,
        replace,
        parent.join(format!(".ls-{}.tmp", Uuid::new_v4())),
    )
}
pub(crate) fn publish_via(p: &Path, data: &[u8], replace: bool, tmp: PathBuf) -> Result<()> {
    let parent = p.parent().ok_or("selection")?;
    check(tmp.parent() == Some(parent) && tmp != p, "selection")?;
    let mut f = fresh(&tmp)?;
    let res = (|| {
        f.write_all(data).valid()?;
        f.sync_all().valid()?;
        drop(f);
        if !replace {
            check(!exists(p)?, "already_initialized")?
        }
        fs::rename(&tmp, p).valid()?;
        sync_dir(parent)
    })();
    if res.is_err() {
        let _ = fs::remove_file(tmp);
    }
    res
}
pub(crate) fn bounded(p: &Path, limit: usize, private: bool) -> Result<Vec<u8>> {
    verify(p, false, private)?;
    let mut buf = Vec::new();
    File::open(p)
        .valid()?
        .take(limit as u64 + 1)
        .read_to_end(&mut buf)
        .valid()?;
    check(buf.len() <= limit, "journal_limit")?;
    Ok(buf)
}
fn hex(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
fn count(v: &V) -> Result<usize> {
    usize::try_from(v.as_u64().ok_or("integrity")?).valid()
}
fn marker(log: &Ledger, refs: &[V]) -> String {
    canonical(&json!({"format":FORMAT,"head":log.head,"scope":log.scope,"batches":refs})) + "\n"
}
fn base_size(scope: &V) -> usize {
    canonical(&json!({"format":INLINE,"head":genesis(scope),"scope":scope,"commits":[]})).len() + 1
}
pub(crate) fn replay_inline(
    info: &V,
    log: &mut Ledger,
    mut charge: impl FnMut(&V) -> Result<()>,
) -> Result<()> {
    check(
        info["format"] == INLINE
            && exact(info, &["format", "scope", "commits", "head"])
            && info["scope"] == log.scope,
        "integrity",
    )?;
    for row in array(&info["commits"])? {
        charge(row)?;
        log.replay(row)?;
    }
    check(log.head == info["head"], "integrity")
}
impl Journal {
    pub fn create(root: &Path) -> Result<Self> {
        Self::select(root, local_scope(), true)
    }
    /// 在持有导入回执的前提下续写。锁内重查临时文件，绝不覆盖已有清单。
    pub(crate) fn initialize_import(
        root: &Path,
        inspect: impl FnOnce(&Path) -> Result<()>,
    ) -> Result<Self> {
        let obj = Self {
            root: root.to_owned(),
            scope: local_scope(),
        };
        let _guard = obj.lock()?;
        inspect(root)?;
        publish(
            &root.join(FILE),
            marker(&Ledger::local(), &[]).as_bytes(),
            false,
        )?;
        obj.load()?;
        Ok(obj)
    }
    pub fn open(root: &Path) -> Result<Self> {
        Self::select(root, local_scope(), false)
    }
    pub fn path(&self) -> &Path {
        &self.root
    }
    pub(crate) fn resolved_file(&self) -> Result<String> {
        resolved(&self.root.join(FILE))
    }
    /// 功能名：选择或初始化个人资料库。适用条件：显式指定目录与范围。
    /// 子功能：新库先查空，既有库先查清单，持锁后重放。不适用条件：不接管混合目录或网络路径。
    pub fn select(root: &Path, scope: V, new: bool) -> Result<Self> {
        let log = Ledger::new(scope.clone())?;
        let root = std::path::absolute(root).valid()?;
        check(
            !root.to_string_lossy().starts_with(r"\\") && !root.to_string_lossy().starts_with("//"),
            "selection",
        )?;
        let obj = Self { root, scope };
        obj.layout()?;
        if new {
            check(
                fs::read_dir(&obj.root).valid()?.next().is_none(),
                "not_empty",
            )?;
        } else {
            let bytes = bounded(&obj.root.join(FILE), MAX, false)?;
            let info = strict_json(&bytes)?;
            check(info["scope"] == obj.scope, "scope")?;
            check(
                info["format"] == FORMAT || info["format"] == INLINE,
                "integrity",
            )?;
        }
        let _lock = obj.lock()?;
        if new {
            for entry in fs::read_dir(&obj.root).valid()? {
                check(entry.valid()?.file_name() == "journal.lock", "not_empty")?
            }
            publish(&obj.root.join(FILE), marker(&log, &[]).as_bytes(), false)?;
        }
        obj.preflight()?;
        Ok(obj)
    }
    pub(crate) fn layout(&self) -> Result<()> {
        for p in self.root.ancestors() {
            verify(p, true, false)?;
        }
        check(
            !exists(&self.root.join("managed.sqlite3"))?,
            "managed_workspace",
        )?;
        for name in ["manifest.json", "store.json", "nodes", "locks"] {
            check(!exists(&self.root.join(name))?, "shadow_workspace")?;
        }
        Ok(())
    }
    fn lock(&self) -> Result<File> {
        self.layout()?;
        lock_file(&self.root.join("journal.lock"))
    }
    /// 功能名：打开受限索引连接。适用条件：范围已绑定且资料库持锁。
    /// 子功能：限制数据库大小、关闭可信模式、校验范围，仅读写当前目录。不适用条件：不允许读操作新建库。
    fn database(&self, write: bool, initial: bool) -> Result<Connection> {
        let path = self.root.join(DB);
        for ext in ["", "-journal", "-shm", "-wal"] {
            let target = self.root.join(format!("{DB}{ext}"));
            if exists(&target)? {
                verify(&target, false, true)?
            }
        }
        if write && initial && !exists(&path)? {
            fresh(&path)?;
        }
        verify(&path, false, true)?;
        let flags = if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        };
        let db =
            Connection::open_with_flags(&path, flags | OpenFlags::SQLITE_OPEN_NO_MUTEX).valid()?;
        db.set_limit(Limit::SQLITE_LIMIT_LENGTH, (MAX * 3) as i32)
            .valid()?;
        db.execute_batch("PRAGMA trusted_schema=OFF; PRAGMA synchronous=FULL;")
            .valid()?;
        db.execute_batch(if write {
            "BEGIN IMMEDIATE"
        } else {
            "PRAGMA query_only=ON; BEGIN"
        })
        .valid()?;
        let binding = canonical(&json!([FORMAT, self.scope]));
        if initial
            && write
            && db
                .query_row("SELECT count(*) FROM sqlite_master", [], |r| {
                    r.get::<_, i64>(0)
                })
                .valid()?
                == 0
        {
            db.execute_batch("CREATE TABLE workspace(binding TEXT NOT NULL); CREATE TABLE batches(key TEXT PRIMARY KEY,entry BLOB NOT NULL) WITHOUT ROWID;").valid()?;
            db.execute("INSERT INTO workspace VALUES(?)", [&binding])
                .valid()?;
        }
        check(
            db.query_row("SELECT count(*),min(binding) FROM workspace", [], |r| {
                Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?))
            })
            .valid()?
                == (1, binding),
            "scope",
        )?;
        Ok(db)
    }
    /// 功能名：按地址读回原件。适用条件：地址来自已核对摘要的提交目录。
    /// 子功能：限定分桶、大小、字节偏移，再检查文件摘要和编码。不适用条件：不从检索列补正文。
    fn restore(&self, v: &mut V, left: &mut usize) -> Result<()> {
        check(fields(v, &["md", "size", "start", "bucket"]), "integrity")?;
        let hash = string(&v["md"])?;
        let len = count(&v["size"])?;
        let start = count(&v["start"])?;
        check(
            start < len && len <= *left && len <= 4 * 1024 * 1024,
            "integrity",
        )?;
        let raw = bounded(
            &location(&self.root, string(&v["bucket"])?, hash, false)?,
            len,
            true,
        )?;
        check(raw.len() == len && sha(&raw) == hash, "integrity")?;
        *left -= len;
        *v = std::str::from_utf8(&raw[start..]).valid()?.into();
        Ok(())
    }
    /// 功能名：重放清单内的历史。适用条件：持锁读取本机个人库。
    /// 子功能：逐项查表，读回原件后重算账本，旧格式只读。不适用条件：不扫描未发布记录。
    fn load(&self) -> Result<Snapshot> {
        let raw = bounded(&self.root.join(FILE), MAX, false)?;
        self.decode(raw)
    }
    fn decode(&self, raw: Vec<u8>) -> Result<Snapshot> {
        self.decode_limited(raw, None)
    }
    fn decode_limited(
        &self,
        raw: Vec<u8>,
        cost: Option<&mut crate::turns::Cost>,
    ) -> Result<Snapshot> {
        self.decode_using(&raw, cost, false)
    }
    fn decode_using(
        &self,
        raw: &[u8],
        mut cost: Option<&mut crate::turns::Cost>,
        indexed: bool,
    ) -> Result<Snapshot> {
        let mut remaining = cost.as_ref().map_or(usize::MAX, |c| c.max_changes);
        let mut charge = |batch: &V| -> Result<()> {
            remaining = remaining
                .checked_sub(array(&batch["changes"])?.len())
                .ok_or("input_budget")?;
            Ok(())
        };
        let info = strict_json(raw)?;
        check(info["scope"] == self.scope, "scope")?;
        let mut log = Ledger::new(self.scope.clone())?;
        let mut size = base_size(&self.scope);
        check(raw == (canonical(&info) + "\n").as_bytes(), "integrity")?;
        if info["format"] == INLINE {
            replay_inline(&info, &mut log, charge)?;
            return Ok(Snapshot {
                log,
                refs: None,
                size: raw.len(),
            });
        }
        check(
            info["format"] == FORMAT && fields(&info, &["format", "scope", "batches", "head"]),
            "integrity",
        )?;
        let refs = array(&info["batches"])?;
        if let Some(c) = &mut cost {
            let mut bytes = 0usize;
            for item in refs {
                check(
                    array(item)?.len() == 3 && hex(string(&item[0])?) && count(&item[1])? > 0,
                    "integrity",
                )?;
                bytes = bytes
                    .checked_add(count(&item[1])?)
                    .and_then(|n| n.checked_add(count(&item[2]).ok()?))
                    .ok_or("integrity")?;
                check(bytes <= MAX * 8, "journal_limit")?;
            }
            c.reserve(bytes)?;
            check(refs.len() <= c.max_changes, "input_budget")?;
        }
        if !refs.is_empty() {
            let db = self.database(false, false)?;
            let mut budget = MAX * 8;
            for entry in refs {
                check(array(entry)?.len() == 3, "integrity")?;
                let key = string(&entry[0])?;
                let len = count(&entry[1])?;
                let mut left = count(&entry[2])?;
                check(
                    hex(key) && len > 0 && len <= budget && left <= budget - len,
                    "integrity",
                )?;
                budget -= len + left;
                let blob = projection::primary(&db, entry)?;
                let frame = indexed
                    .then(|| projection::Frame::load(&db, entry, &log.head))
                    .transpose()?;
                let mut words = frame.as_ref().map(projection::Frame::unpack).transpose()?;
                let mut batch = strict_json(&blob)?;
                charge(&batch)?;
                check(blob == canonical(&batch).as_bytes(), "integrity")?;
                for c in batch["changes"].as_array_mut().ok_or("integrity")? {
                    if !c["note"].is_null() {
                        check(c["note"].is_object(), "integrity")?;
                        self.unpack_field(&mut c["note"]["body"], &mut left, &mut words)?
                    }
                    if let Some(u) = c.get_mut("utterance") {
                        self.unpack_field(u, &mut left, &mut words)?
                    }
                }
                let logical = canonical(&batch).len();
                if let Some(f) = frame {
                    check(
                        words.is_some_and(|w| w.len() == 0)
                            && f.info
                                == json!([
                                    batch["digest"],
                                    array(&batch["changes"])?.len(),
                                    logical
                                ]),
                        "missing_frame",
                    )?;
                }
                size += logical + usize::from(!log.commits.is_empty());
                check(size <= MAX, "journal_limit")?;
                check(left == 0, "integrity")?;
                log.replay(&batch)?;
            }
        }
        check(log.head == info["head"], "integrity")?;
        Ok(Snapshot {
            log,
            refs: Some(refs.clone()),
            size,
        })
    }
    pub fn read(&self) -> Result<Ledger> {
        let _lock = self.lock()?;
        Ok(self.load()?.log)
    }
    pub fn snapshot(&self) -> Result<(Ledger, bool)> {
        let _lock = self.lock()?;
        let s = self.load()?;
        Ok((s.log, s.refs.is_some()))
    }
    /// 功能名：保存带文件头的独立原件。适用条件：已核准提交的原始文字。
    /// 子功能：保留正文换行，按摘要分片，拒绝覆盖损坏原件。不适用条件：不代替发布清单。
    fn document(&self, bucket: &str, title: &str, header: &str, body: &str) -> Result<V> {
        let (raw, start) = markdown(title, header, body);
        let hash = sha(raw.as_bytes());
        let p = location(&self.root, bucket, &hash, true)?;
        if exists(&p)? {
            check(bounded(&p, raw.len(), true)? == raw.as_bytes(), "integrity")?
        } else {
            publish(&p, raw.as_bytes(), false)?;
        }
        Ok(json!({"bucket":bucket,"md":hash,"size":raw.len(),"start":start}))
    }
    /// 功能名：将一次提交拆成目录和原件。适用条件：持锁且原始提交已通过验证。
    /// 子功能：生成有序文件头，归档正文和原话，保存兼容的压缩检索列与回执。不适用条件：不对未发布的批次授予可读性。
    fn stage(&self, batch: &V, prev: &str, initial: bool) -> Result<V> {
        let db = self.database(true, initial)?;
        let mut data = batch.clone();
        let mut bodies = Vec::new();
        let mut total = 0;
        for (pos, c) in data["changes"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .enumerate()
        {
            let mut header = String::from("---\nlingshu: 1\n");
            for (key, v) in [
                ("project", &self.scope["project"]),
                ("owner", &self.scope["owner"]),
                ("known_at", &batch["known"]),
                ("commit", &batch["digest"]),
                ("position", &json!(pos)),
                ("action", &c["op"]),
                ("target", &c["target"]),
            ] {
                header.push_str(&format!("{key}: {}\n", canonical(v)));
            }
            if !c["note"].is_null() {
                let n = &mut c["note"];
                for k in [
                    "id", "part", "kind", "event", "occurred", "origin", "source",
                ] {
                    header.push_str(&format!("{k}: {}\n", canonical(&n[k])))
                }
                let bucket = match string(&n["part"])? {
                    p @ ("diary" | "library" | "contacts") => p,
                    _ => "other",
                };
                let body = string(&n["body"])?;
                let addr = self.document(bucket, string(&n["title"])?, &header, body)?;
                bodies.push(body.to_owned());
                total += count(&addr["size"])?;
                n["body"] = addr;
            }
            if let Some(u) = c.get_mut("utterance") {
                let s = string(u)?;
                let addr = self.document("utterance", "来源原话", &header, s)?;
                bodies.push(s.to_owned());
                total += count(&addr["size"])?;
                *u = addr;
            }
        }
        let blob = canonical(&data).into_bytes();
        let key = sha(&blob);
        let entry = json!([key, blob.len(), total]);
        db.execute(
            "INSERT OR IGNORE INTO batches VALUES(?,?)",
            params![key, blob],
        )
        .valid()?;
        let stored: Vec<u8> = db
            .query_row("SELECT entry FROM batches WHERE key=?", [&key], |r| {
                r.get(0)
            })
            .valid()?;
        check(stored == blob, "integrity")?;
        let mut enc = ZlibEncoder::new(Vec::new(), Compression::fast());
        enc.write_all(bodies.join("\0").as_bytes()).valid()?;
        let packed = enc.finish().valid()?;
        let info = json!([
            batch["digest"],
            array(&batch["changes"])?.len(),
            canonical(batch).len()
        ]);
        let seal = digest(&json!([prev, entry, info, sha(&packed)]));
        let receipt = canonical(&json!([info, seal])).into_bytes();
        db.execute_batch("CREATE TABLE IF NOT EXISTS search_frames(batch TEXT PRIMARY KEY, packed BLOB NOT NULL, receipt BLOB NOT NULL) WITHOUT ROWID").valid()?;
        db.execute("INSERT INTO search_frames VALUES(?,?,?) ON CONFLICT(batch) DO UPDATE SET packed=excluded.packed,receipt=excluded.receipt",params![key,packed,receipt]).valid()?;
        let restored = projection::Frame::load(&db, &entry, prev).map_err(|_| "integrity")?;
        check(
            restored.info == info && restored.unpack().is_ok_and(|fields| fields.eq(bodies)),
            "integrity",
        )?;
        db.execute_batch("COMMIT").valid()?;
        Ok(entry)
    }
    /// 功能名：持锁提交个人库。适用条件：新格式与显式预期版本。
    /// 子功能：重读、核对令牌、预估容量、准备目录并原子发布。不适用条件：不自动迁移旧版。
    pub fn write(&self, changes: Vec<V>, expected: &str, token: &str, known: &str) -> Result<V> {
        let _lock = self.lock()?;
        let Snapshot {
            mut log,
            refs,
            size,
        } = self.load()?;
        let mut refs = refs.ok_or("markdown_upgrade_required")?;
        let receipt = log.append(changes, expected, token, known)?;
        if receipt["duplicate"] == true {
            return Ok(receipt);
        }
        let batch = log.commits.last().unwrap();
        check(
            size + canonical(batch).len() + usize::from(!refs.is_empty()) <= MAX,
            "journal_limit",
        )?;
        refs.push(self.stage(batch, expected, refs.is_empty())?);
        let bytes = marker(&log, &refs);
        check(bytes.len() <= MAX, "journal_limit")?;
        publish(&self.root.join(FILE), bytes.as_bytes(), true)?;
        Ok(receipt)
    }
}

impl Journal {
    /// 功能名：维护显式指定的停写副本。适用条件：预演后使用完整票据确认。
    /// 子功能：逐批生成独立原件，发布前后回读，重建索引时保持原清单。不适用条件：不在启动时自动升级。
    pub fn migrate(&self, mode: &str, expect: Option<&str>) -> Result<V> {
        check(
            matches!(mode, "plan" | "apply" | "verify" | "index")
                && (mode == "plan") == expect.is_none(),
            "mode",
        )?;
        let _lock = self.lock()?;
        let original = bounded(&self.root.join(FILE), MAX, false)?;
        let snapshot = self.decode(original.clone())?;
        let log = snapshot.log;
        let data = log.dump();
        let ticket = sha(data.as_bytes());
        let mut markdown = snapshot.refs.is_some();
        check(expect.is_none_or(|e| e == ticket), "stale_snapshot")?;
        let docs = log
            .commits
            .iter()
            .flat_map(|c| c["changes"].as_array().unwrap())
            .map(|c| usize::from(!c["note"].is_null()) + usize::from(c.get("utterance").is_some()))
            .sum::<usize>();
        let mut written = 0;
        if mode == "index" || mode == "apply" && !markdown {
            check(markdown || mode == "apply", "incomplete")?;
            let mut refs = vec![];
            let mut prev = genesis(&self.scope);
            for b in &log.commits {
                let entry = self.stage(b, &prev, refs.is_empty())?;
                refs.push(entry);
                prev = string(&b["digest"])?.to_owned();
            }
            let bytes = marker(&log, &refs).into_bytes();
            check(bytes.len() <= MAX, "journal_limit")?;
            check(self.decode(bytes.clone())?.log.dump() == data, "mismatch")?;
            check(
                bounded(&self.root.join(FILE), MAX, false)? == original,
                "stale_snapshot",
            )?;
            if mode == "apply" {
                publish(&self.root.join(FILE), &bytes, true)?;
                markdown = true;
                written = docs
            } else {
                check(bytes == original, "mismatch")?
            }
            check(self.load()?.log.dump() == data, "mismatch")?;
        }
        check(mode == "plan" || markdown, "incomplete")?;
        Ok(
            json!({"status":match mode{"plan"=>"PLANNED","index"=>"INDEXED",_=>"MATCHED"},"ticket":ticket,"markdown":markdown,"head":log.head,"batches":log.commits.len(),"documents":docs,"written":written}),
        )
    }
}

const MAX_ACTIVITY: usize = 6 * 1024 * 1024;
impl Journal {
    fn activity_snapshot(&self, log: &Ledger) -> Result<(V, Option<String>)> {
        let marker = strict_json(&bounded(&self.root.join(FILE), MAX, false)?)?;
        check(
            marker["head"] == log.head && marker["scope"] == self.scope && log.scope == self.scope,
            "stale_snapshot",
        )?;
        let path = self.root.join("search-activity.json");
        if !exists(&path)? {
            return Ok((crate::heat::initial(), None));
        }
        let mut doc = strict_json(&bounded(&path, MAX_ACTIVITY, true)?)?;
        check(
            exact(&doc, &["format", "scope", "anchor", "state", "digest"]),
            "heat_data",
        )?;
        let version = doc.as_object_mut().unwrap().remove("digest").unwrap();
        check(
            doc["format"] == 1
                && doc["scope"] == digest(&self.scope)
                && version == digest(&doc)
                && log.includes(string(&doc["anchor"])?),
            "heat_data",
        )?;
        Ok((doc["state"].take(), Some(string(&version)?.into())))
    }
    pub(crate) fn read_activity(&self, log: &Ledger) -> Result<(V, Option<String>)> {
        let _lock = self.lock()?;
        self.activity_snapshot(log)
    }
    /// 功能名：独立发布本地搜索记录。适用条件：开启记录的原件库。
    /// 子功能：在同一账本锁下核对提交版本与上次活动摘要，原子换入新文件。不适用条件：不改事实账本。
    pub(crate) fn write_activity(
        &self,
        log: &Ledger,
        state: &V,
        expected: Option<String>,
    ) -> Result<()> {
        let _lock = self.lock()?;
        check(self.activity_snapshot(log)?.1 == expected, "heat_changed")?;
        let mut item =
            json!({"scope":digest(&self.scope),"format":1,"anchor":log.head,"state":state});
        item["digest"] = json!(digest(&item));
        let data = canonical(&item);
        check(data.len() <= MAX_ACTIVITY, "heat_limit")?;
        publish(
            &self.root.join("search-activity.json"),
            data.as_bytes(),
            true,
        )
    }
}

impl Journal {
    /// 功能名：有输入上限地打开既有个人库。适用条件：多轮会话和提示预览。
    /// 子功能：先核对清单，预留元数据及原件长度后再取原件。不适用条件：不创建资料库。
    pub fn open_bounded(
        root: &Path,
        scope: V,
        input: usize,
        changes: usize,
    ) -> Result<(Self, Ledger)> {
        let mut cost = crate::turns::Cost::new(input, changes)?;
        let _ = Ledger::new(scope.clone())?;
        let root = std::path::absolute(root).valid()?;
        check(
            !root.to_string_lossy().starts_with(r"\\") && !root.to_string_lossy().starts_with("//"),
            "selection",
        )?;
        let db = Self { root, scope };
        db.layout()?;
        verify(&db.root.join(FILE), false, false)?;
        let log = db.read_bounded(&mut cost)?;
        Ok((db, log))
    }
    fn read_marker(&self, cost: &mut crate::turns::Cost) -> Result<Vec<u8>> {
        let p = self.root.join(FILE);
        verify(&p, false, false)?;
        let mut f = File::open(p).valid()?;
        let len = usize::try_from(f.metadata().valid()?.len()).valid()?;
        check(len <= MAX, "journal_limit")?;
        cost.reserve(len)?;
        let mut raw = vec![0u8; len];
        f.read_exact(&mut raw).valid()?;
        check(f.metadata().valid()?.len() == len as u64, "integrity")?;
        Ok(raw)
    }
    pub(crate) fn read_bounded(&self, cost: &mut crate::turns::Cost) -> Result<Ledger> {
        let _lock = self.lock()?;
        let raw = self.read_marker(cost)?;
        Ok(self.decode_limited(raw, Some(cost))?.log)
    }
    pub(crate) fn hint(&self) -> Result<String> {
        let meta = fs::symlink_metadata(self.root.join(FILE)).valid()?;
        Ok(format!(
            "{:?}/{:?}/{}",
            meta.modified().valid()?,
            meta.created().ok(),
            meta.len()
        ))
    }
    pub fn scope(&self) -> &V {
        &self.scope
    }
}

pub(crate) fn lock_file(path: &Path) -> Result<File> {
    let file = if exists(path)? {
        verify(path, false, true)?;
        OpenOptions::new()
            .read(true)
            .write(true)
            .open(path)
            .valid()?
    } else {
        let mut f = fresh(path)?;
        f.write_all(&[0]).valid()?;
        f
    };
    file.try_lock().map_err(|_| "busy")?;
    Ok(file)
}
pub(crate) fn resolved(path: &Path) -> Result<String> {
    let absolute = path.canonicalize().valid()?;
    let name = absolute.to_str().ok_or("selection")?;
    Ok(name.strip_prefix(r"\\?\").unwrap_or(name).to_owned())
}

pub(crate) fn timed_lock(path: &Path) -> Result<File> {
    use std::time::{Duration, Instant};
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        match lock_file(path) {
            Err("busy") if Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(10))
            }
            res => return res,
        }
    }
}

pub(crate) fn location(root: &Path, bucket: &str, hash: &str, create: bool) -> Result<PathBuf> {
    check(
        matches!(
            bucket,
            "diary" | "library" | "contacts" | "other" | "utterance" | "legacy"
        ) && hex(hash),
        "integrity",
    )?;
    let mut p = root.to_path_buf();
    for part in ["originals", bucket, &hash[..2]] {
        p.push(part);
        if create {
            ensure_directory(&p)?
        } else {
            verify(&p, true, true)?
        }
    }
    Ok(p.join(format!("{hash}.md")))
}
pub(crate) fn markdown(title: &str, header: &str, body: &str) -> (String, usize) {
    let heading = title
        .replace("\r\n", "\n")
        .replace(['\n', '\r', '\u{85}', '\u{2028}', '\u{2029}'], " ");
    let mut raw = format!(
        "{header}title: {}\n---\n\n# {}\n\n",
        canonical(&json!(title)),
        if title.ends_with(['\r', '\n', '\u{85}', '\u{2028}', '\u{2029}']) {
            heading.strip_suffix(' ').unwrap_or(&heading)
        } else {
            &heading
        }
    );
    let start = raw.len();
    raw.push_str(body);
    (raw, start)
}

/// 功能名：标记本次读取的目录。适用条件：已检查权限和重定向。
/// 子功能：依据卷和目录编号发现事务期间的路径替换。不适用条件：不缓存原件正文。
pub(crate) fn directory_id(path: &Path) -> Result<(u64, u64)> {
    #[cfg(windows)]
    {
        use std::os::windows::{fs::OpenOptionsExt, io::AsRawHandle};
        use windows_sys::Win32::Storage::FileSystem::{
            BY_HANDLE_FILE_INFORMATION, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT,
            GetFileInformationByHandle,
        };
        let f = OpenOptions::new()
            .access_mode(0)
            .custom_flags(FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)
            .open(path)
            .map_err(|_| "original_unavailable")?;
        let mut info = BY_HANDLE_FILE_INFORMATION::default();
        // 只在句柄存活期间查询文件系统标识。
        let ok = unsafe { GetFileInformationByHandle(f.as_raw_handle(), &mut info) };
        check(
            ok != 0 && info.dwFileAttributes & 0x400 == 0,
            "original_permissions",
        )?;
        Ok((
            info.dwVolumeSerialNumber as u64,
            ((info.nFileIndexHigh as u64) << 32) | info.nFileIndexLow as u64,
        ))
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let m = path
            .symlink_metadata()
            .map_err(|_| "original_unavailable")?;
        Ok((m.dev(), m.ino()))
    }
}

impl Journal {
    pub(crate) fn published_head(&self) -> Option<String> {
        self.layout().ok()?;
        let data = strict_json(&bounded(&self.root.join(FILE), MAX, false).ok()?).ok()?;
        (data["scope"] == self.scope && fingerprint(&data["head"]))
            .then(|| val(&data["head"]).to_owned())
    }
}
