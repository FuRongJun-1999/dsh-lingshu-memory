//! 清单和数据分开存放。只从目录中枚举真实文件，读取过程中复核身份和摘要。
use super::*;
use std::{
    fs::{self, File},
    io::{BufRead, BufReader, Read},
};

pub const CHUNK: usize = 1024 * 1024;
const LINE: usize = 16 * 1024;
const MAX_FILES: usize = 500_000;
const MANIFEST_LIMIT: usize = 256 * CHUNK;

#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize)]
pub struct Member {
    pub path: PathBuf,
    pub name: String,
    pub size: usize,
    pub sha256: String,
}
#[derive(Clone, Copy, Debug)]
pub struct CopySpec<'a> {
    pub root: &'a Path,
    pub manifest: &'a Path,
    pub digest: &'a str,
}
pub fn local(p: &Path, dir: bool) -> Result<()> {
    let s = p.to_str().ok_or("path")?;
    check(
        p.is_absolute()
            && !p.components().any(|x| x == std::path::Component::ParentDir)
            && !s.starts_with("//")
            && !s.starts_with(r"\\"),
        "path",
    )?;
    for d in p.ancestors().skip(1) {
        store::verify(d, true, false)?;
    }
    regular(p, dir)
}
fn regular(p: &Path, dir: bool) -> Result<()> {
    store::verify(p, dir, cfg!(windows) && !dir)?;
    #[cfg(unix)]
    if !dir {
        use std::os::unix::fs::MetadataExt;
        check(
            p.symlink_metadata().map_err(|_| "file")?.nlink() == 1,
            "file",
        )?;
    }
    Ok(())
}
pub fn normalized_path(p: &Path) -> Result<PathBuf> {
    let s = store::resolved(p)?;
    Ok(PathBuf::from(if cfg!(windows) {
        s.to_lowercase()
    } else {
        s
    }))
}
pub fn apart(a: &Path, b: &Path) -> Result<()> {
    let (x, y) = (normalized_path(a)?, normalized_path(b)?);
    check(!x.starts_with(&y) && !y.starts_with(&x), "overlap")
}
fn opened(path: &Path) -> Result<(File, (u64, u64))> {
    regular(path, false)?;
    let id = store::directory_id(path)?;
    let file = File::open(path).map_err(|_| "file")?;
    #[cfg(windows)]
    {
        use std::os::windows::io::AsRawHandle;
        use windows_sys::Win32::Storage::FileSystem::{
            BY_HANDLE_FILE_INFORMATION, GetFileInformationByHandle,
        };
        let mut info = BY_HANDLE_FILE_INFORMATION::default();
        // 在读取之前核对仍然打开的句柄与文件名是否指向同一原件。
        let ok = unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) };
        check(
            ok != 0
                && info.nNumberOfLinks == 1
                && id
                    == (
                        info.dwVolumeSerialNumber as u64,
                        ((info.nFileIndexHigh as u64) << 32) | info.nFileIndexLow as u64,
                    ),
            "changed",
        )?;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let m = file.metadata().map_err(|_| "file")?;
        check(m.nlink() == 1 && id == (m.dev(), m.ino()), "changed")?;
    }
    Ok((file, id))
}
pub(super) type Listing = BTreeMap<String, (usize, String)>;
pub(super) fn entry(row: &V) -> Result<(&str, (usize, String))> {
    check(
        exact(row, &["path", "size", "sha256"]) && fingerprint(&row["sha256"]),
        "entry",
    )?;
    let size = usize::try_from(row["size"].as_u64().ok_or("entry")?).map_err(|_| "entry")?;
    Ok((
        string(&row["path"])?,
        (size, string(&row["sha256"])?.into()),
    ))
}
fn listed(path: &Path, digest: &str) -> Result<Listing> {
    check(fingerprint(&json!(digest)), "digest")?;
    let (file, id) = opened(path)?;
    let mut reader = BufReader::new(file);
    let (mut result, mut seen) = (BTreeMap::new(), Keys::new());
    let mut sha = Sha256::new();
    let mut total = 0;
    let mut line = vec![];
    loop {
        line.clear();
        let n = reader
            .by_ref()
            .take((LINE + 1) as u64)
            .read_until(b'\n', &mut line)
            .map_err(|_| "file")?;
        if n == 0 {
            break;
        }
        total += n;
        check(
            n <= LINE && total <= MANIFEST_LIMIT && result.len() < MAX_FILES,
            "limit",
        )?;
        sha.update(&line);
        let raw = if result.is_empty() {
            utf8_sig(&line)?.as_bytes()
        } else {
            &line
        };
        let row = strict_json(raw)?;
        let (name, record) = entry(&row)?;
        check(
            !name.bytes().any(|c| c < 32 || br#"\:*?"<>|"#.contains(&c))
                && name
                    .split('/')
                    .all(|s| !s.is_empty() && !s.ends_with([' ', '.'])),
            "path",
        )?;
        check(seen.insert(crate::search::casefold(name)), "duplicate")?;
        result.insert(name.into(), record);
    }
    check(
        !result.is_empty()
            && format!("{:x}", sha.finalize()) == digest
            && store::directory_id(path)? == id,
        "manifest",
    )?;
    Ok(result)
}
impl CopySpec<'_> {
    pub fn inventory(&self) -> Result<Vec<Member>> {
        local(self.root, true)?;
        local(self.manifest, false)?;
        apart(self.root, self.manifest)?;
        let mut remaining = listed(self.manifest, self.digest)?;
        let mut pending = vec![self.root.to_owned()];
        let mut out = Vec::with_capacity(remaining.len());
        while let Some(dir) = pending.pop() {
            regular(&dir, true)?;
            for item in fs::read_dir(dir).map_err(|_| "enumeration")? {
                let item = item.map_err(|_| "enumeration")?;
                let path = item.path();
                let is_dir = item.file_type().map_err(|_| "enumeration")?.is_dir();
                regular(&path, is_dir)?;
                if is_dir {
                    pending.push(path);
                    continue;
                }
                let name = path
                    .strip_prefix(self.root)
                    .map_err(|_| "path")?
                    .to_str()
                    .ok_or("path")?
                    .replace(std::path::MAIN_SEPARATOR, "/");
                let (size, sha256) = remaining.remove(&name).ok_or("unexpected")?;
                check(
                    item.metadata().map_err(|_| "file")?.len() == size as u64,
                    "size",
                )?;
                out.push(Member {
                    path,
                    name,
                    size,
                    sha256,
                });
            }
        }
        check(remaining.is_empty(), "missing")?;
        out.sort_by(|a, b| a.name.cmp(&b.name));
        Ok(out)
    }
    pub(super) fn read(&self) -> Result<Listing> {
        self.inventory()?
            .into_iter()
            .map(|m| {
                m.checked(0)?;
                Ok((m.name, (m.size, m.sha256)))
            })
            .collect()
    }
}
impl Member {
    fn walk(&self, mut consume: impl FnMut(&[u8]) -> Result<()>) -> Result<()> {
        let (mut file, id) = opened(&self.path)?;
        let mut sha = Sha256::new();
        let mut total = 0usize;
        let mut buf = vec![0u8; self.size.clamp(4096, CHUNK)];
        loop {
            let n = file.read(&mut buf).map_err(|_| "file")?;
            if n == 0 {
                break;
            }
            total = total.checked_add(n).ok_or("changed")?;
            check(total <= self.size, "changed")?;
            sha.update(&buf[..n]);
            consume(&buf[..n])?;
        }
        regular(&self.path, false)?;
        check(
            total == self.size
                && id == store::directory_id(&self.path)?
                && format!("{:x}", sha.finalize()) == self.sha256,
            "changed",
        )
    }
    pub fn checked(&self, keep: usize) -> Result<Vec<u8>> {
        check(keep <= 32 * CHUNK, "limit")?;
        let mut bytes = Vec::with_capacity(keep.min(self.size));
        self.walk(|block| {
            bytes.extend_from_slice(&block[..block.len().min(keep - bytes.len())]);
            Ok(())
        })?;
        Ok(bytes)
    }
    /// 功能名：分块核对日志。适用条件：冻结清单已验证。
    /// 子功能：超长行只报告位置，保留后续记录和实际换行。不适用条件：不放行被截断内容。
    pub fn lines(
        &self,
        limit: usize,
        mut on_line: impl FnMut(usize, Option<&[u8]>) -> Result<()>,
    ) -> Result<usize> {
        check((1..=8 * CHUNK).contains(&limit), "limit")?;
        let (mut tail, mut index, mut large) = (Vec::new(), 0, false);
        self.walk(|block| {
            for part in block.split_inclusive(|&b| b == b'\n') {
                if tail.len() + part.len() > limit {
                    large = true;
                }
                if !large {
                    tail.extend_from_slice(part)
                }
                if part.ends_with(b"\n") {
                    index += 1;
                    on_line(index, (!large).then_some(&tail))?;
                    tail.clear();
                    large = false;
                }
            }
            Ok(())
        })?;
        if large || !tail.is_empty() {
            index += 1;
            on_line(index, (!large).then_some(&tail))?;
        }
        Ok(index)
    }
}
pub(crate) fn batches<T>(
    files: &[T],
    count: usize,
    budget: usize,
    size: impl Fn(&T) -> usize,
) -> Result<Vec<&[T]>> {
    check(
        (1..=4096).contains(&count) && (1..=32 * CHUNK).contains(&budget),
        "limits",
    )?;
    let (mut groups, mut start, mut bytes) = (Vec::new(), 0, 0usize);
    for (i, item) in files.iter().enumerate() {
        let n = size(item);
        if i > start && (i - start >= count || bytes.saturating_add(n) > budget) {
            groups.push(&files[start..i]);
            start = i;
            bytes = 0;
        }
        bytes = bytes.checked_add(n).ok_or("limits")?;
    }
    if start < files.len() {
        groups.push(&files[start..])
    }
    Ok(groups)
}
