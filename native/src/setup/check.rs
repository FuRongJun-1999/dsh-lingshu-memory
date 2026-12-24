//! 安装前只识别已登记的程序文件。资料、设置和未识别目录都不参与升级。
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, OpenOptions},
    io,
    path::{Component, Path, PathBuf},
};

pub const FOREIGN: i32 = 11;
pub const NEWER: i32 = 12;
pub const BUSY: i32 = 13;
pub const BUNDLE: i32 = 14;
pub const BAD_ARGUMENT: i32 = 2;
pub type Result<T> = std::result::Result<T, i32>;
const META: &str = "install.ini";
const PROGRAMS: [&str; 3] = ["lingshu.exe", "lingshu1.exe", "lingshu-desktop.exe"];

/// 功能名：确定本次程序目录。适用条件：当前用户或显式隔离测试。
/// 子功能：限制到本机绝对路径和固定子目录，排除路径穿越与超长目录。不适用条件：不接管资料库或网络目录。
pub fn destination(base: &Path) -> Result<PathBuf> {
    let target = base.join("Programs").join("灵枢");
    if !base.is_absolute()
        || base.parent().is_none()
        || base.components().any(|p| matches!(p, Component::ParentDir))
        || target.as_os_str().len() > 200
    {
        return Err(BAD_ARGUMENT);
    }
    #[cfg(windows)]
    if !matches!(base.components().next(), Some(Component::Prefix(p)) if matches!(p.kind(), std::path::Prefix::Disk(_)))
    {
        return Err(BAD_ARGUMENT);
    }
    Ok(target)
}

/// 功能名：识别目录重定向。适用条件：安装位置或其下的程序文件。
/// 子功能：Windows 同时拒绝重解析点。不适用条件：不解析链接后继续写入。
pub fn redirected(meta: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if meta.file_attributes() & 0x400 != 0 {
            return true;
        }
    }
    meta.is_symlink()
}

/// 功能名：验证目录边界。适用条件：创建暂存目录前。
/// 子功能：逐级拒绝已有的文件、目录联接与符号链接。不适用条件：不改变现有路径。
pub fn check_directory(path: &Path) -> Result<()> {
    for dir in path.ancestors() {
        match fs::symlink_metadata(dir) {
            Ok(m) if m.is_dir() && !redirected(&m) => (),
            Err(e) if e.kind() == io::ErrorKind::NotFound => (),
            _ => return Err(FOREIGN),
        }
    }
    Ok(())
}

/// 功能名：解析 Windows 文件版本。适用条件：安装清单中的四段数字。
/// 子功能：逐段以数值比较，拒绝溢出及多余字段。不适用条件：不按字符串推测新旧。
fn version(text: &str) -> Result<[u16; 4]> {
    let mut fields = text.split('.');
    let mut result = [0; 4];
    for field in &mut result {
        *field = fields.next().ok_or(FOREIGN)?.parse().map_err(|_| FOREIGN)?;
    }
    if fields.next().is_some() {
        return Err(FOREIGN);
    }
    Ok(result)
}

/// 功能名：打开待替换的登记文件。适用条件：核对旧版。
/// 子功能：检查普通文件和占用状态，避免替换正在运行的程序。不适用条件：不结束用户进程。
fn registered(path: &Path) -> Result<File> {
    let meta = fs::symlink_metadata(path).map_err(|_| FOREIGN)?;
    if !meta.is_file() || redirected(&meta) {
        return Err(FOREIGN);
    }
    let mut opts = OpenOptions::new();
    opts.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        // Windows 的已映射程序映像允许独占读。只请求写权限而不写入，先发现运行中的进程。
        if path.extension().is_some_and(|s| s == "exe") {
            opts.write(true);
        }
        opts.share_mode(0);
    }
    opts.open(path).map_err(|_| BUSY)
}

/// 功能名：列出程序所有文件。适用条件：旧版升级。
/// 子功能：只允许固定适配器子目录，不遍历其他路径。不适用条件：不搬迁用户添加的文件。
fn inventory(root: &Path) -> Result<BTreeSet<String>> {
    let mut names = BTreeSet::new();
    for folder in ["", "adapters"] {
        let dir = root.join(folder);
        check_directory(&dir)?;
        for entry in fs::read_dir(dir).map_err(|_| FOREIGN)? {
            let path = entry.map_err(|_| FOREIGN)?.path();
            if path == root.join("adapters") {
                continue;
            }
            let name = path
                .strip_prefix(root)
                .map_err(|_| FOREIGN)?
                .to_str()
                .ok_or(FOREIGN)?;
            names.insert(name.replace('\\', "/"));
        }
    }
    Ok(names)
}

/// 功能名：在解包前检查覆盖范围。适用条件：固定目标及当前安装版本。
/// 子功能：校验身份、作用域、旧清单、锁定状态及 SHA-256，禁止降级。不适用条件：不覆盖无标记文件或无法核对的旧版本。
pub fn preflight(root: &Path, isolated: bool, current: &str) -> Result<()> {
    check_directory(root)?;
    for name in ["灵枢.installing", "灵枢.previous"] {
        if !matches!(fs::symlink_metadata(root.with_file_name(name)), Err(e) if e.kind()==io::ErrorKind::NotFound)
        {
            return Err(BUSY);
        }
    }
    if !root.try_exists().map_err(|_| BUSY)? {
        return Ok(());
    }
    let mut metadata = registered(&root.join(META))?;
    let mut raw = String::new();
    use std::io::Read;
    metadata
        .by_ref()
        .take(16385)
        .read_to_string(&mut raw)
        .map_err(|_| FOREIGN)?;
    if raw.len() > 16384 || !raw.is_ascii() {
        return Err(FOREIGN);
    }
    let mut section = "";
    let mut fields = BTreeMap::new();
    let mut files = BTreeMap::new();
    for line in raw.lines().map(str::trim).filter(|s| !s.is_empty()) {
        if line.starts_with('[') && line.ends_with(']') {
            section = line;
            continue;
        }
        let (key, value) = line.split_once('=').ok_or(FOREIGN)?;
        let table = match section {
            "[Songjian]" => &mut fields,
            "[Files]" => &mut files,
            "[Links]" => continue,
            _ => return Err(FOREIGN),
        };
        if table.insert(key, value).is_some() {
            return Err(FOREIGN);
        }
    }
    if fields.get("Owner") != Some(&"Lingshu.Songjian.1")
        || fields.get("Isolated") != Some(&if isolated { "1" } else { "0" })
    {
        return Err(FOREIGN);
    }
    if version(fields.get("Version").ok_or(FOREIGN)?)? > version(current)? {
        return Err(NEWER);
    }
    let mut expected: BTreeSet<_> = PROGRAMS.into_iter().map(str::to_owned).collect();
    expected.insert("LICENSE".into());
    for name in lingshu_native::dsh::binding::ASSETS {
        expected.insert(format!("adapters/{name}"));
    }
    if files
        .keys()
        .copied()
        .ne(expected.iter().map(String::as_str))
    {
        return Err(FOREIGN);
    }
    expected.extend([META.into(), "uninstall.exe".into()]);
    if inventory(root)? != expected {
        return Err(FOREIGN);
    }
    registered(&root.join("uninstall.exe"))?;
    for (name, digest) in files {
        let mut input = registered(&root.join(name))?;
        let mut hash = Sha256::new();
        io::copy(&mut input, &mut hash).map_err(|_| BUSY)?;
        if format!("{:X}", hash.finalize()) != digest {
            return Err(FOREIGN);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 功能名：核对版本排序与安装目录保护。适用条件：临时隔离根目录。
    /// 子功能：拒绝路径穿越、未知内容和未完成的交接。不适用条件：不在系统目录试装。
    #[test]
    fn installation_boundary() {
        assert!(version("0.1.0.10").unwrap() > version("0.1.0.2").unwrap());
        assert_eq!(version("0.1.1.1.1"), Err(FOREIGN));
        assert_eq!(version("0.1.-1.1"), Err(FOREIGN));
        let tmp = tempfile::tempdir().unwrap();
        assert_eq!(destination(&tmp.path().join("../外部")), Err(BAD_ARGUMENT));
        let dir = destination(tmp.path()).unwrap();
        assert_eq!(preflight(&dir, true, "0.1.0.2"), Ok(()));
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("私有文件"), "保留").unwrap();
        assert_eq!(preflight(&dir, true, "0.1.0.2"), Err(FOREIGN));
        fs::create_dir(dir.with_file_name("灵枢.previous")).unwrap();
        assert_eq!(preflight(&dir, true, "0.1.0.2"), Err(BUSY));
    }
}
