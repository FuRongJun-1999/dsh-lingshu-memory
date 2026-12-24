//! 受管会话绑定文件只允许新建，每次装配重新核对身份、范围、文件字节和签发版本。
use super::*;
use crate::managed::{Records, Studio};
use std::io::{BufRead, Read, Write};

const FORMAT: &str = "lingshu-dsh-binding/1";
const LIMIT: usize = 16384;
pub const ASSETS: [&str; 4] = [
    "dsh_plugin.mjs",
    "dsh_host.mjs",
    "dsh_session.mjs",
    "dsh_check.mjs",
];
fn actor(
    home: &Path,
    account: &str,
    subject: &str,
    session: &str,
    scope: &str,
    write: bool,
) -> Result<String> {
    check(home.is_absolute(), "binding")?;
    let store = Records::open(home, account, subject, session)?;
    check(
        !write || store.actor.operator_kind.as_deref() != Some("human"),
        "human_operator",
    )?;
    let scopes = store.scopes()?;
    check(
        scopes.get(scope).is_some()
            && (!write || array(&scopes[scope])?.iter().any(|v| v == "write")),
        "binding",
    )?;
    Ok(store.actor.stamp)
}
fn independent(path: &Path, home: &Path) -> Result<()> {
    check(
        path.is_absolute()
            && path.file_name().is_some()
            && !path
                .components()
                .any(|v| matches!(v, std::path::Component::ParentDir)),
        "binding",
    )?;
    let parent = path.parent().ok_or("binding")?;
    store::verify(parent, true, false)?;
    let normalized = |p: &Path| -> Result<PathBuf> {
        let text = store::resolved(p)?;
        Ok(PathBuf::from(if cfg!(windows) {
            text.to_lowercase()
        } else {
            text
        }))
    };
    check(
        !normalized(parent)?.starts_with(normalized(home)?),
        "binding",
    )
}
pub fn prepare(
    path: &Path,
    home: &Path,
    account: &str,
    subject: &str,
    session: &str,
    scope: &str,
    write: bool,
) -> Result<String> {
    independent(path, home)?;
    let stamp = actor(home, account, subject, session, scope, write)?;
    let raw = canonical(
        &json!({"format":FORMAT,"home":home.to_str().ok_or("binding")?,"account":account,"subject":subject,"session":session,"recordScope":scope,"stamp":stamp,"write":write}),
    );
    check(raw.len() <= LIMIT, "binding")?;
    check(!store::exists(path)?, "binding_exists")?;
    let mut f = store::fresh(path)?;
    f.write_all(raw.as_bytes())
        .and_then(|_| f.sync_all())
        .map_err(|_| "binding")?;
    Ok(sha_text(&raw))
}
pub fn descriptor(path: &Path) -> Result<V> {
    check(path.is_absolute(), "binding")?;
    store::verify(path.parent().ok_or("binding")?, true, false)?;
    let raw = store::bounded(path, LIMIT, true).map_err(|_| "binding")?;
    let data = strict_json(&raw)?;
    check(
        exact(
            &data,
            &[
                "format",
                "home",
                "account",
                "subject",
                "session",
                "recordScope",
                "stamp",
                "write",
            ],
        ) && data["format"] == FORMAT
            && data["home"].is_string()
            && canonical(&data).as_bytes() == raw,
        "binding",
    )?;
    let home = Path::new(val(&data["home"]));
    let stamp = actor(
        home,
        val(&data["account"]),
        val(&data["subject"]),
        val(&data["session"]),
        val(&data["recordScope"]),
        data["write"].as_bool().ok_or("binding")?,
    )?;
    check(data["stamp"] == stamp, "stale_access")?;
    Ok(
        json!({"bindingFile":path.to_str().ok_or("binding")?,"bindingSha256":sha(&raw),"write":data["write"]}),
    )
}
fn uri(path: &Path) -> Result<String> {
    let path = path.to_str().ok_or("plugin")?.replace('\\', "/");
    let mut uri = if path.starts_with('/') {
        "file://"
    } else {
        "file:///"
    }
    .to_owned();
    for byte in path.bytes() {
        if byte.is_ascii_alphanumeric() || b"/:-_.~".contains(&byte) {
            uri.push(byte as char)
        } else {
            uri.push_str(&format!("%{byte:02X}"))
        }
    }
    Ok(uri)
}
fn asset_root(exe: &Path) -> Result<PathBuf> {
    let dir = exe.parent().ok_or("plugin")?.join("adapters");
    #[cfg(debug_assertions)]
    let dir = if dir.exists() {
        dir
    } else {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../lingshu/adapters")
    };
    check(ASSETS.iter().all(|name| dir.join(name).is_file()), "plugin")?;
    Ok(PathBuf::from(store::resolved(&dir)?))
}
/// 功能名：打印宿主配置。适用条件：已选择本机 DSH 程序目录和可选的独立绑定。
/// 子功能：指向当前 Rust 程序及本地适配文件。不适用条件：不安装到宿主、不启用旧账户、不替用户接收审批。
pub fn profile(root: &Path, binding: Option<&Path>) -> Result<V> {
    if binding.is_some() {
        host_version(root)?;
    }
    check(
        root.is_absolute() && root.join("package.json").is_file(),
        "host",
    )?;
    let exe = std::env::current_exe().map_err(|_| "plugin")?;
    let plugin = asset_root(&exe)?.join(if binding.is_some() {
        "dsh_host.mjs"
    } else {
        "dsh_plugin.mjs"
    });
    let options = binding
        .map(descriptor)
        .transpose()?
        .unwrap_or_else(|| json!({"write":false}));
    Ok(
        json!({"name":uri(&plugin)?,"config":merge(json!({"dshRoot":root,"binary":store::resolved(&exe)?}),options)}),
    )
}

pub fn review_page() -> Result<()> {
    let mut packet = vec![];
    let mut input = std::io::stdin().lock();
    input
        .by_ref()
        .take(LIMIT as u64 + 1)
        .read_until(b'\n', &mut packet)
        .map_err(|_| "binding")?;
    check(
        packet.len() <= LIMIT && packet.last() == Some(&b'\n'),
        "binding",
    )?;
    let data = strict_json(&packet)?;
    let path = Path::new(val(&data["home"]));
    check(
        exact(
            &data,
            &["home", "account", "subject", "session", "scope", "stamp"],
        ) && path.is_absolute()
            && data["scope"].is_string(),
        "binding",
    )?;
    let store = Records::open(
        path,
        val(&data["account"]),
        val(&data["subject"]),
        val(&data["session"]),
    )?;
    check(data["stamp"] == store.actor.stamp, "stale_access")?;
    let session = Studio::new(store, data["scope"].as_str())?;
    let server =
        crate::server::Server::managed(std::sync::Arc::new(std::sync::Mutex::new(session)), 0)?;
    println!("{}#review", server.url());
    std::io::stdout().flush().map_err(|_| "unavailable")?;
    let _ = input.read(&mut [0u8; 1]);
    Ok(())
}

struct Sandbox(PathBuf);
impl Sandbox {
    fn create() -> Result<Self> {
        let base = std::env::temp_dir();
        check(base.is_absolute(), "unavailable")?;
        let path = base.join(format!("lingshu-host-{}", uuid::Uuid::new_v4()));
        let create = &mut std::fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            create.mode(0o700);
        }
        create.create(&path).map_err(|_| "unavailable")?;
        Ok(Self(path))
    }
}
impl Drop for Sandbox {
    fn drop(&mut self) {
        if self.0.parent() == Some(std::env::temp_dir().as_path())
            && self
                .0
                .file_name()
                .and_then(|s| s.to_str())
                .is_some_and(|s| s.starts_with("lingshu-host-"))
            && store::verify(&self.0, true, false).is_ok()
        {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }
}
/// 功能名：核验 DSH 精确版本。适用条件：可信的宿主绝对安装目录。
/// 子功能：仅读取嵌套核心包声明并拒绝缺失和近似版本。不适用条件：不采信根目录清单或会话资料。
pub fn host_version(root: &Path) -> Result<()> {
    check(root.is_absolute(), "host")?;
    let path = root.join("node_modules/@deepseek-ai/dsh/package.json");
    let raw = store::bounded(&path, 1024 * 1024, false).map_err(|_| "version")?;
    let package = strict_json(&raw).map_err(|_| "version")?;
    check(
        matches!(val(&package["version"]), "0.2.2-rc.5" | "0.3.0-rc.5"),
        "version",
    )
}

/// 功能名：执行隔离装配。适用条件：已安装受支持的宿主。
/// 子功能：先验版本再创建临时账户，查验撤权及卸载。不适用条件：不载入现役配置。
pub fn exercise(root: &Path) -> Result<V> {
    exercise_package(root, None)
}

/// 功能名：演练本机安装包或 npm 入口。适用条件：持有人选择的受信任目录。
/// 子功能：限定包名、入口与安装位置，在合成账户中走同一轮审批。不适用条件：下载包或执行用户配置。
pub fn exercise_package(root: &Path, package: Option<&Path>) -> Result<V> {
    use std::process::{Command, Stdio};
    host_version(root)?;
    let entry = package
        .map(|dir| {
            check(dir.is_absolute(), "npm_package")?;
            let raw = store::bounded(&dir.join("package.json"), LIMIT, false)
                .map_err(|_| "npm_package")?;
            let manifest = strict_json(&raw).map_err(|_| "npm_package")?;
            let entry = dir.join("index.mjs");
            check(
                manifest["name"] == "@furongjun1999/dsh-memory"
                    && manifest["main"] == "./index.mjs"
                    && entry.is_file()
                    && !entry.is_symlink(),
                "npm_package",
            )?;
            uri(Path::new(&store::resolved(&entry)?))
        })
        .transpose()?;
    profile(root, None)?;
    let exe = std::env::current_exe().map_err(|_| "plugin")?;
    let script = asset_root(&exe)?.join("dsh_check.mjs");
    let sandbox = Sandbox::create()?;
    let work = PathBuf::from(store::resolved(&sandbox.0)?);
    let home = work.join("synthetic");
    store::ensure_directory(&home)?;
    let table = json!({"revision":1,"account":"example","status":"current","public":false,
        "sessions":{"writer":"author","reviewer":"judge","other":"author"},"identities":[],"projects":{"demo":["writer","reviewer"]},"shares":{},"withdrawn":{},
        "rights":{"project:demo":{"write":["writer"],"review":["reviewer"]}}});
    let policy = access::issue(&home, &table, &V::Null, None, false, true, || Ok(()))?;
    crate::managed::initialize(&home, &policy.stamp)?;
    let binding = work.join("demo.lsbind");
    prepare(
        &binding,
        &home,
        "example",
        "author",
        "writer",
        "project:demo",
        true,
    )?;
    let mut data = profile(root, Some(&binding))?;
    if let Some(entry) = entry {
        data["npmEntry"] = V::String(entry);
    }
    let mut cmd = Command::new("node");
    cmd.arg(script)
        .arg(root)
        .arg(&exe)
        .arg(&home)
        .arg(&policy.stamp)
        .current_dir(&work)
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for k in ["PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC"] {
        if let Some(value) = std::env::var_os(k) {
            cmd.env(k, value);
        }
    }
    for k in [
        "USERPROFILE",
        "HOME",
        "DSH_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "TMP",
        "TEMP",
        "TMPDIR",
    ] {
        cmd.env(k, &work);
    }
    for (name, suffix) in [("APPDATA", "Roaming"), ("LOCALAPPDATA", "Local")] {
        let local = work.join("AppData").join(suffix);
        std::fs::create_dir_all(&local).map_err(|_| "unavailable")?;
        cmd.env(name, local);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child = cmd.spawn().map_err(|_| "node")?;
    let writer = child
        .stdin
        .take()
        .ok_or("native_check")?
        .write_all(canonical(&data).as_bytes());
    let capture = |mut file: Box<dyn Read + Send>| {
        std::thread::spawn(move || {
            let mut bytes = Vec::new();
            let _ = file.by_ref().take(1048576).read_to_end(&mut bytes);
            let _ = std::io::copy(&mut file, &mut std::io::sink());
            String::from_utf8_lossy(&bytes).to_string()
        })
    };
    let out = capture(Box::new(child.stdout.take().ok_or("native_check")?));
    let err = capture(Box::new(child.stderr.take().ok_or("native_check")?));
    let until = Instant::now() + Duration::from_secs(120);
    let success = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status.success(),
            Ok(None) if Instant::now() < until && writer.is_ok() => {
                std::thread::sleep(Duration::from_millis(50))
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("native_check");
            }
        }
    };
    let stdout = out.join().map_err(|_| "native_check")?;
    let stderr = err.join().map_err(|_| "native_check")?;
    if cfg!(debug_assertions) && !success {
        eprintln!(
            "隔离宿主自检失败。{}",
            stderr.chars().take(2500).collect::<String>()
        );
    }
    check(
        success
            && ["LINGSHU_DSH_OK", "LINGSHU_HOST_OK"]
                .iter()
                .all(|s| stdout.lines().any(|line| line == *s)),
        "native_check",
    )?;
    let page = Records::open(&home, "example", "author", "writer")?.search(&json!({}))?;
    check(page["hits"] == json!([]), "withdraw")?;
    Ok(json!({"status":"PASS","synthetic":true,"host":"isolated","activation":"BLOCK"}))
}
