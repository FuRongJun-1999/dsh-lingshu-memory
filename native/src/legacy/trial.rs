//! 整仓只允许一名写入者。试迁、核验和退役都不修改原目录。
use super::*;
use graph::read;
use stage::Prepared;
use std::fs;
pub(super) struct Vault<'a> {
    root: &'a Path,
    _lock: fs::File,
    denied: Keys,
}
fn names(root: &Path) -> Result<Keys> {
    fs::read_dir(root)
        .map_err(|_| "vault")?
        .map(|v| {
            v.map_err(|_| "vault")?
                .file_name()
                .into_string()
                .map_err(|_| "path")
        })
        .collect()
}
fn withdrawals(root: &Path) -> Result<Keys> {
    let mut denied = Keys::new();
    for f in names(root)? {
        if !f.ends_with(".ready") && !f.ends_with(".retired") {
            continue;
        }
        let dir = root.join(&f);
        store::verify(&dir, true, false)?;
        let receipt = strict_json(&read(&dir.join("receipt.json"), false)?)?;
        check(
            receipt["batch"] == f.trim_start_matches("trial-").split('.').next().unwrap(),
            "batch",
        )?;
        let count = receipt["summary"]["withdrawal_ids"]
            .as_u64()
            .ok_or("withdrawals")?;
        let file = "withdrawals.json";
        let path = dir.join(file);
        let exists = store::exists(&path)?;
        check(receipt["files"].is_object(), "withdrawals")?;
        let mark = receipt["files"].get(file);
        if count == 0 {
            check(!exists && mark.is_none(), "withdrawals")?;
            continue;
        }
        check(exists && mark.is_some(), "withdrawal_evidence_missing")?;
        let raw = read(&path, false)?;
        check(mark.unwrap() == &sha(&raw), "withdrawals")?;
        let ids = strict_json(&raw)?;
        let a = array(&ids)?;
        check(
            a.len() as u64 == count
                && a.iter().all(|v| rx!(r"^cg-[a-f0-9]{64}$").is_match(val(v)))
                && a.windows(2).all(|p| val(&p[0]) < val(&p[1])),
            "withdrawals",
        )?;
        denied.extend(a.iter().map(|v| val(v).into()));
    }
    Ok(denied)
}
fn ensure(
    root: &Path,
    path: &Path,
    content: &str,
    create: bool,
    after_write: &impl Fn(&str) -> Result<()>,
) -> Result<()> {
    let raw = content.as_bytes();
    if create && !store::exists(path)? {
        let name = format!("transfer-{}", sha(raw));
        let scratch = root.join(&name);
        if !store::exists(&scratch)? {
            let tmp = root.join(format!("{name}.{}.tmp", uuid::Uuid::new_v4().simple()));
            store::publish_via(&scratch, raw, false, tmp)?;
            after_write(content)?;
        }
        check(read(&scratch, true)? == raw, "scratch")?;
        check(!store::exists(path)?, "changed")?;
        fs::rename(scratch, path).map_err(|_| "publish")?;
        store::sync_dir(path.parent().ok_or("path")?)?;
    }
    check(read(path, true)? == raw, "changed")
}
impl<'a> Vault<'a> {
    pub fn open(root: &'a Path, action: &str) -> Result<Self> {
        check(matches!(action, "stage" | "verify" | "rollback"), "action")?;
        frozen::local(root, true)?;
        let valid = rx!(
            r"^(?:graph-stage\.lock|trial-[a-f0-9]{64}\.(?:partial|ready|retired)|transfer-[a-f0-9]{64}(?:\.[a-z0-9_]+\.tmp)?)$"
        );
        check(names(root)?.iter().all(|s| valid.is_match(s)), "vault")?;
        let lock = store::timed_lock(&root.join("graph-stage.lock"))?;
        let denied = if action == "rollback" {
            Keys::new()
        } else {
            withdrawals(root)?
        };
        Ok(Self {
            root,
            _lock: lock,
            denied,
        })
    }
    pub fn publish(
        &self,
        result: &Prepared,
        action: &str,
        after_write: impl Fn(&str) -> Result<()>,
    ) -> Result<&'static str> {
        check(fingerprint(&json!(result.batch)), "batch")?;
        if !self.denied.is_empty() {
            let idx = strict_json(result.content("index.json")?.as_bytes())?;
            check(
                idx["entries"]
                    .as_object()
                    .is_some_and(|m| m.keys().all(|k| !self.denied.contains(k))),
                "withdrawal_conflict",
            )?;
        }
        let [pending, ready, retired] = ["partial", "ready", "retired"]
            .map(|s| self.root.join(format!("trial-{}.{s}", result.batch)));
        let mut n = 0;
        for p in [&pending, &ready, &retired] {
            if store::exists(p)? {
                store::verify(p, true, false)?;
                n += 1;
            }
        }
        check(n <= 1, "ambiguous")?;
        let folder = if retired.exists() {
            check(action == "rollback", "retired")?;
            &retired
        } else if ready.exists() {
            &ready
        } else {
            check(action == "stage", "not_ready")?;
            store::ensure_directory(&pending)?;
            &pending
        };
        let create = folder == &pending;
        let mut expected = Keys::new();
        for (name, content) in &result.files {
            let path = folder.join(name);
            check(
                path.starts_with(folder)
                    && !path
                        .components()
                        .any(|s| s == std::path::Component::ParentDir),
                "output",
            )?;
            let parent = path.parent().ok_or("output")?;
            if parent != folder {
                if create {
                    store::ensure_directory(parent)?;
                }
                store::verify(parent, true, false)?;
                expected.insert(
                    parent
                        .file_name()
                        .and_then(|s| s.to_str())
                        .ok_or("output")?
                        .into(),
                );
                check(
                    names(parent)?
                        .iter()
                        .all(|k| matches!(k.as_str(), "journal.json" | "journal.lock")),
                    "unexpected",
                )?;
            } else {
                expected.insert(name.clone());
            }
            ensure(self.root, &path, content, create, &after_write)?;
        }
        check(names(folder)? == expected, "unexpected")?;
        if create {
            fs::rename(folder, &ready).map_err(|_| "publish")?;
            store::sync_dir(self.root)?;
        } else if action == "rollback" && folder == &ready {
            fs::rename(folder, &retired).map_err(|_| "publish")?;
            store::sync_dir(self.root)?;
        }
        Ok(if action == "rollback" {
            "retired"
        } else {
            "ready"
        })
    }
}
