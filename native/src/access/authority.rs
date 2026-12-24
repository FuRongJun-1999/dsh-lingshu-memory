//! 本机持有人身份，只允许使用账户目录以外的独立密钥文件。
use super::*;
use crate::{managed, server::equal};
use std::io::Write;

pub(crate) fn random<const N: usize>() -> Result<[u8; N]> {
    let mut bytes = [0; N];
    #[cfg(windows)]
    {
        use windows_sys::Win32::Security::Cryptography::{
            BCRYPT_USE_SYSTEM_PREFERRED_RNG, BCryptGenRandom,
        };
        // 系统随机源直接写入固定长度缓冲区，失败时禁止使用未填充数据。
        let status = unsafe {
            BCryptGenRandom(
                std::ptr::null_mut(),
                bytes.as_mut_ptr(),
                N.try_into().map_err(|_| "unavailable")?,
                BCRYPT_USE_SYSTEM_PREFERRED_RNG,
            )
        };
        check(status == 0, "unavailable")?;
    }
    #[cfg(not(windows))]
    {
        use std::io::Read;
        std::fs::File::open("/dev/urandom")
            .and_then(|mut f| f.read_exact(&mut bytes))
            .map_err(|_| "unavailable")?;
    }
    Ok(bytes)
}
fn location(home: &Path, path: &Path) -> Result<()> {
    use std::path::Component;
    let name = path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or("key_path")?;
    check(
        home.is_absolute()
            && path.is_absolute()
            && !home
                .components()
                .chain(path.components())
                .any(|c| matches!(c, Component::ParentDir))
            && !name.contains(':')
            && !["//", r"\\"]
                .iter()
                .any(|p| path.to_string_lossy().starts_with(*p)),
        "key_path",
    )?;
    let parent = path.parent().ok_or("key_path")?;
    store::verify(home, true, false)?;
    store::verify(parent, true, false)?;
    if store::exists(path)? {
        store::verify(path, false, true).map_err(|_| "holder_key")?;
    }
    let norm = |p: &Path| -> Result<PathBuf> {
        let s = store::resolved(p)?;
        Ok(PathBuf::from(if cfg!(windows) {
            s.to_lowercase()
        } else {
            s
        }))
    };
    check(!norm(parent)?.starts_with(norm(home)?), "key_path")
}
fn read_key(path: &Path) -> Result<[u8; 32]> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        unsafe extern "C" {
            fn geteuid() -> u32;
        }
        let meta = path.symlink_metadata().map_err(|_| "holder_key")?;
        // 只取当前进程有效用户编号，不写入任何外部内存。
        check(meta.uid() == unsafe { geteuid() }, "holder_key")?;
    }
    store::bounded(path, 32, true)
        .map_err(|_| "holder_key")?
        .try_into()
        .map_err(|_| "holder_key")
}
fn create_key(path: &Path, secret: &[u8; 32]) -> Result<()> {
    let mut f = store::fresh(path)?;
    f.write_all(secret)
        .and_then(|_| f.sync_all())
        .map_err(|_| "unavailable")?;
    drop(f);
    check(equal(&read_key(path)?, secret), "holder_key")
}
pub fn finish(
    home: &Path,
    account: &str,
    holder: &str,
    path: &Path,
    stamp: &str,
) -> Result<Policy> {
    location(home, path)?;
    issued::finish_receipt(home, account, holder, stamp, &read_key(path)?, || {
        managed::check_handover(home, account)
    })
}
pub struct Authority {
    home: PathBuf,
    account: String,
    holder: String,
    path: PathBuf,
    mode: String,
    secret: [u8; 32],
}
impl Authority {
    pub fn open(home: &Path, account: &str, holder: &str, path: &Path, mode: &str) -> Result<Self> {
        location(home, path)?;
        check(
            key(account) && key(holder) && matches!(mode, "new" | "enroll" | "manage"),
            "binding",
        )?;
        let secret = if mode == "manage" {
            read_key(path)?
        } else {
            check(!path.exists(), "key_exists")?;
            random()?
        };
        let host = Self {
            home: home.into(),
            account: account.into(),
            holder: holder.into(),
            mode: mode.into(),
            path: path.into(),
            secret,
        };
        host.current()?;
        Ok(host)
    }
    fn fresh(&self) -> Result<()> {
        check(
            self.home
                .read_dir()
                .map_err(|_| "unavailable")?
                .all(|p| p.is_ok_and(|f| f.file_name() == LOCK)),
            "occupied",
        )
    }
    fn current(&self) -> Result<(V, Option<Policy>)> {
        location(&self.home, &self.path)?;
        if self.mode != "manage" {
            check(!self.path.exists(), "key_exists")?
        }
        if self.mode == "new" {
            self.fresh()?;
            return Ok((plan::empty(&self.account), None));
        }
        let (table, p) = authority(&self.home)?;
        check(p.account == self.account, "account")?;
        let info = &p.governance;
        if self.mode == "enroll" {
            check(info.is_null(), "already_enrolled")?
        } else {
            check(!info.is_null(), "enroll_required")?;
            check(info["holder"] == self.holder, "holder")?;
            prove_holder(info, Some(&read_key(&self.path)?))?;
            prove_holder(info, Some(&self.secret))?;
        }
        Ok((table, Some(p)))
    }
    pub fn state(&self) -> Result<V> {
        let (table, policy) = self.current()?;
        let mut ceilings = json!({});
        if let Some(p) = &policy {
            for (scope, ids) in &p.ceilings {
                if p.audiences.contains_key(scope) {
                    ceilings[scope] = json!(
                        ids.iter()
                            .filter(|k| p.sessions.contains_key(*k))
                            .collect::<Vec<_>>()
                    )
                }
            }
        }
        let rows = plan::rows(&table)?
            .as_object()
            .unwrap()
            .values()
            .cloned()
            .collect::<Vec<_>>();
        let withdrawals = table["withdrawn"]
            .as_object()
            .unwrap()
            .values()
            .map(|x| x.as_array().unwrap().len())
            .sum::<usize>();
        Ok(
            json!({"mode":self.mode,"holder":self.holder,"account":self.account,"public":table["public"],"revision":table["revision"],"stamp":policy.map(|p|p.stamp),"rows":rows,"ceilings":ceilings,"withdrawals":withdrawals,"proposed":table["governance"]["at"]}),
        )
    }
    fn guard(&self) -> Result<()> {
        location(&self.home, &self.path)?;
        if self.mode == "new" {
            self.fresh()?
        } else {
            managed::check_handover(&self.home, &self.account)?
        }
        if self.mode == "manage" {
            check(equal(&read_key(&self.path)?, &self.secret), "holder_key")
        } else {
            check(!self.path.exists(), "key_exists")
        }
    }
    pub fn preview(&self, expected: &V, draft: &V) -> Result<(V, V)> {
        let (base, policy) = self.current()?;
        check(*expected == json!(policy.map(|p| p.stamp)), "stale_access")?;
        let table = plan::compile(
            &base,
            draft,
            &self.holder,
            &sha(&self.secret),
            &stamp(chrono::Utc::now().fixed_offset()),
        )?;
        let delta = plan::changes(&base, &table)?;
        let result = issue(
            &self.home,
            &table,
            expected,
            Some(&self.secret),
            true,
            false,
            || self.guard(),
        )?;
        let view = json!({"account":self.account,"holder":self.holder,"revision":result.revision,"stamp":result.stamp,"mode":self.mode,"public":table["public"],"changes":delta,"total":result.sessions.len(),"notice":result.capacity()?["notice"]});
        Ok((table, view))
    }
    pub(super) fn confirm(&mut self, table: &V, expected: &V) -> Result<Policy> {
        let (_, current) = self.current()?;
        check(*expected == json!(current.map(|p| p.stamp)), "stale_access")?;
        check(
            table["account"] == self.account && table["governance"]["holder"] == self.holder,
            "holder",
        )?;
        let p = issue(
            &self.home,
            table,
            expected,
            Some(&self.secret),
            false,
            false,
            || {
                self.guard()?;
                if self.mode != "manage" {
                    create_key(&self.path, &self.secret)?;
                }
                if self.mode == "new" {
                    managed::create_vault(&self.home, &self.account)?;
                }
                Ok(())
            },
        )?;
        self.mode = "manage".into();
        Ok(p)
    }
}
