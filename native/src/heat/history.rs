//! 只在宿主指定的库外目录合并近期直接命中。文件与参考实现共用同一格式。

use super::{CAPACITY, KEEP, bucket};
use crate::{Journal, Ledger, Result, check, codec::*, store};
use serde_json::json;
use std::{
    collections::{HashMap, VecDeque},
    path::{Path, PathBuf},
};

pub(super) struct History {
    root: PathBuf,
    identity: (u64, u64),
    scope: String,
}

impl History {
    /// 功能名：绑定读取范围。适用条件：宿主指定了个人文件库和已建好的私人绝对目录。
    /// 子功能：分区包含库址、身份、事项、权限与启动锚点。不适用条件：不根据内容推断身份或扩大授权。
    pub(super) fn new(
        dir: &Path,
        db: &Journal,
        event: &str,
        parts: &[String],
        titles: bool,
        anchor: Option<&str>,
    ) -> Result<Self> {
        check(dir.is_absolute(), "heat_dir")?;
        store::verify(dir, true, false)?;
        let root = PathBuf::from(store::resolved(dir)?);
        let source = db.resolved_file()?;
        check(
            !root.starts_with(Path::new(&source).parent().ok_or("heat_dir")?),
            "heat_dir",
        )?;
        let identity = store::directory_id(&root)?;
        let mut enabled = parts.to_vec();
        enabled.sort();
        let scope = digest(&json!([
            "heat/1",
            source,
            db.scope(),
            event,
            enabled,
            titles,
            anchor
        ]));
        Ok(Self {
            root,
            identity,
            scope,
        })
    }

    pub(super) fn token(&self, id: &str) -> String {
        digest(&json!([self.scope, id]))
    }

    fn check_root(&self) -> Result<()> {
        store::verify(&self.root, true, false)?;
        check(
            store::directory_id(&self.root)? == self.identity,
            "heat_dir",
        )
    }

    /// 功能名：核对旧记录。适用条件：已持有分区锁。
    /// 子功能：限制体积、字段、条数、摘要和历史祖先。不适用条件：文件损坏时不重建或覆盖。
    fn read(&self, path: &Path, log: &Ledger) -> Result<VecDeque<(String, Time)>> {
        if !store::exists(path)? {
            return Ok(VecDeque::new());
        }
        let raw = store::bounded(path, 65536, true)
            .map_err(|e| if e == "journal_limit" { "heat_size" } else { e })?;
        let data = strict_json(&raw)?;
        let rows = data["marks"].as_array().ok_or("heat_data")?;
        check(
            exact(&data, &["scope", "head", "marks", "digest"])
                && data["scope"] == self.scope
                && data["digest"] == digest(&pick(&data, &["scope", "head", "marks"]))
                && rows.len() <= CAPACITY
                && data["head"]
                    .as_str()
                    .is_some_and(|head| head == log.head || log.includes(head)),
            "heat_data",
        )?;
        rows.iter()
            .map(|row| {
                check(
                    row.as_array().is_some_and(|r| r.len() == 2) && fingerprint(&row[0]),
                    "heat_data",
                )?;
                Ok((val(&row[0]).into(), instant(string(&row[1])?)?))
            })
            .collect()
    }

    /// 功能名：同步一个分区。适用条件：读取前加载，整库核验后才传入直接命中的编号。
    /// 子功能：锁内重读、按时间桶合并、限制保留期及总数，原子替换。不适用条件：不保存原件、标题、检索词或间接依据。
    pub(super) fn sync(
        &self,
        log: &Ledger,
        now: Time,
        targets: &[&str],
    ) -> Result<VecDeque<(String, Time)>> {
        self.check_root()?;
        let path = self.root.join(format!("heat-{}.json", self.scope));
        let _lock = store::timed_lock(&path.with_extension("lock"))?;
        self.check_root()?;
        let mut marks = self.read(&path, log)?;
        if targets.is_empty() {
            return Ok(marks);
        }
        marks.extend(targets.iter().map(|id| (self.token(id), now)));
        // 同一时刻保持首次出现的先后顺序，达到上限时与参考端淘汰相同的条目。
        let mut positions = HashMap::new();
        let mut merged = Vec::<(String, Time)>::new();
        for (key, at) in marks {
            if now - at >= KEEP {
                continue;
            }
            let pos = *positions
                .entry((key.clone(), bucket(at)))
                .or_insert(merged.len());
            if pos == merged.len() {
                merged.push((key, at));
            } else if at > merged[pos].1 {
                merged[pos].1 = at;
            }
        }
        merged.sort_by_key(|row| row.1);
        let mut kept = VecDeque::from(merged);
        kept.drain(..kept.len().saturating_sub(CAPACITY));
        let rows = kept
            .iter()
            .map(|(k, t)| json!([k, stamp(*t)]))
            .collect::<Vec<_>>();
        let mut data = json!({"scope":self.scope,"head":log.head,"marks":rows});
        data["digest"] = digest(&data).into();
        self.check_root()?;
        store::publish(&path, canonical(&data).as_bytes(), true)?;
        Ok(kept)
    }
}

/// 功能名：核对近期记录的保留边界。适用条件：两份隔离目录、同一分区的不同连接。
/// 子功能：限制条数、同桶保留较晚时刻、过期清除、历史回退与异常文件拒绝。不适用条件：不操作个人数据。
#[test]
fn retention_and_history_guard() {
    let root = tempfile::tempdir().unwrap();
    let external = tempfile::tempdir().unwrap();
    let db = Journal::create(root.path()).unwrap();
    let mut log = db.read().unwrap();
    let initial = db.read().unwrap();
    let at = "2026-05-01T20:00:00+08:00";
    let now = instant(at).unwrap();
    let note = json!({"op":"add","note":{"id":"sealed","part":"diary","kind":"event","title":"合成",
        "source":"independent","body":"合成内容","event":"练习","occurred":at}});
    log.append(vec![note], &initial.head, "seed", at).unwrap();
    let history =
        History::new(external.path(), &db, "练习", &["diary".into()], false, None).unwrap();
    let ids = (0..=CAPACITY)
        .map(|n| format!("item-{n}"))
        .collect::<Vec<_>>();
    let names = ids.iter().map(String::as_str).collect::<Vec<_>>();
    let saved = history.sync(&log, now, &names).unwrap();
    assert_eq!(saved.len(), CAPACITY);
    assert_eq!(saved[0].0, history.token("item-1"));
    assert_eq!(history.sync(&initial, now, &[]).unwrap_err(), "heat_data");
    let later = now + chrono::Duration::seconds(1);
    let latest = history.sync(&log, later, &["item-5"]).unwrap();
    assert_eq!(latest.len(), CAPACITY);
    assert_eq!(latest.back(), Some(&(history.token("item-5"), later)));
    let single = history.sync(&log, later + KEEP, &["sealed"]).unwrap();
    assert_eq!(single.len(), 1);
    let path = external.path().join(format!("heat-{}.json", history.scope));
    std::fs::write(&path, vec![b' '; 65537]).unwrap();
    assert_eq!(
        history.sync(&log, later, &["sealed"]).unwrap_err(),
        "heat_size"
    );
    assert_eq!(std::fs::metadata(&path).unwrap().len(), 65537);
}
