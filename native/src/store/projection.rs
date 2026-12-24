//! 检索列只保存用于定位与排序的副本。命中和复核组必须重新打开真实原件后才能交付。
use super::*;
use crate::view::{Keys, View};
use flate2::{Decompress, FlushDecompress, Status};
use std::collections::{BTreeSet, HashMap};
pub(crate) struct Projection {
    marker: Vec<u8>,
    refs: Option<Vec<V>>,
    addresses: HashMap<String, usize>,
    related: HashMap<String, BTreeSet<usize>>,
}
impl Projection {
    pub fn markdown(&self) -> bool {
        self.refs.is_some()
    }
    pub fn current(&self, db: &Journal) -> Result<bool> {
        let _lock = db.lock()?;
        self.unchanged(db)
    }
    fn unchanged(&self, db: &Journal) -> Result<bool> {
        Ok(bounded(&db.root.join(FILE), MAX, false)? == self.marker)
    }
    pub fn certify(&self, db: &Journal, log: &Ledger, view: &View, ids: &Keys) -> Result<()> {
        check(
            view.scope == db.scope && log.scope == db.scope && view.head == log.head,
            "scope",
        )?;
        let required = view.required_originals(ids)?;
        let mut batches = BTreeSet::new();
        for id in &required {
            batches.insert(*self.addresses.get(id).ok_or("selection")?);
            if let Some(related) = self.related.get(id) {
                batches.extend(related)
            }
        }
        let _lock = db.lock()?;
        check(self.unchanged(db)?, "stale_snapshot")?;
        if let Some(refs) = self.refs.as_ref().filter(|r| !r.is_empty()) {
            let conn = db.database(false, false)?;
            for i in batches {
                let entry = refs.get(i).ok_or("integrity")?;
                let mut batch = strict_json(&primary(&conn, entry)?)?;
                let mut left = count(&entry[2])?;
                let expected = log.commits.get(i).ok_or("integrity")?;
                for (j, c) in batch["changes"]
                    .as_array_mut()
                    .ok_or("integrity")?
                    .iter_mut()
                    .enumerate()
                {
                    let Some(id) = c["note"]["id"].as_str() else {
                        continue;
                    };
                    if !required.contains(id) {
                        continue;
                    }
                    let utterance = view.row(id).is_ok_and(|r| !r.utterance.is_null());
                    let original = &expected["changes"][j];
                    db.restore(&mut c["note"]["body"], &mut left)?;
                    check(c["note"]["body"] == original["note"]["body"], "integrity")?;
                    if utterance {
                        db.restore(&mut c["utterance"], &mut left)?;
                        check(c["utterance"] == original["utterance"], "integrity")?;
                    }
                }
            }
        }
        check(self.unchanged(db)?, "stale_snapshot")
    }
}
pub(super) fn primary(db: &Connection, entry: &V) -> Result<Vec<u8>> {
    check(
        array(entry)?.len() == 3 && fingerprint(&entry[0]),
        "integrity",
    )?;
    let key = string(&entry[0])?;
    let len = count(&entry[1])?;
    check(len > 0 && len <= MAX * 8, "integrity")?;
    let blob: Vec<u8> = db
        .query_row(
            "SELECT entry FROM batches WHERE key=? AND typeof(entry)='blob' AND length(entry)=?",
            params![key, len],
            |r| r.get(0),
        )
        .map_err(|_| "integrity")?;
    check(sha(&blob) == key, "integrity")?;
    Ok(blob)
}
pub(super) struct Frame {
    packed: Vec<u8>,
    pub info: V,
    capacity: usize,
}
impl Frame {
    pub fn load(db: &Connection, entry: &V, prev: &str) -> Result<Self> {
        let cap = count(&entry[2])?.min(MAX);
        let (packed,receipt)=db.query_row("SELECT packed,receipt FROM search_frames WHERE batch=? AND typeof(packed)='blob' AND length(packed)<=? AND typeof(receipt)='blob' AND length(receipt)<=256",
            params![string(&entry[0])?,cap+cap/100+64],|r|Ok((r.get::<_,Vec<u8>>(0)?,r.get::<_,Vec<u8>>(1)?))).map_err(|_|"missing_frame")?;
        let data = strict_json(&receipt)?;
        let info = &data[0];
        check(
            array(&data)?.len() == 2
                && array(info)?.len() == 3
                && fingerprint(&info[0])
                && (1..=4096).contains(&count(&info[1])?)
                && count(&info[2])? > 0
                && data[1] == digest(&json!([prev, entry, info, sha(&packed)])),
            "missing_frame",
        )?;
        Ok(Self {
            packed,
            info: info.clone(),
            capacity: cap,
        })
    }
    pub fn unpack(&self) -> Result<std::vec::IntoIter<String>> {
        let mut raw = vec![0; self.capacity + 1];
        let mut z = Decompress::new(true);
        let state = z
            .decompress(&self.packed, &mut raw, FlushDecompress::Finish)
            .map_err(|_| "missing_frame")?;
        check(state == Status::StreamEnd, "missing_frame")?;
        raw.truncate(z.total_out() as usize);
        check(
            raw.len() <= self.capacity
                && z.total_in() == self.packed.len() as u64
                && raw.iter().filter(|b| **b == 0).count() < 8192,
            "missing_frame",
        )?;
        let mut fields = Vec::new();
        if !raw.is_empty() {
            fields.extend(
                std::str::from_utf8(&raw)
                    .map_err(|_| "missing_frame")?
                    .split('\0')
                    .map(str::to_owned),
            );
        }
        Ok(fields.into_iter())
    }
}
impl Journal {
    /// 功能名：打开人员明确选择的清单。适用条件：原件已拆分且有独立目录。
    /// 子功能：先逐批检查主记录与检索回执的链。派生列不可用时回到原件重放。不适用条件：仅开库不能证明正文可读。
    pub(super) fn preflight(&self) -> Result<()> {
        let raw = bounded(&self.root.join(FILE), MAX, false)?;
        let data = strict_json(&raw)?;
        check(data["scope"] == self.scope, "scope")?;
        if data["format"] != FORMAT {
            return self.decode(raw).map(|_| ());
        }
        check(
            exact(&data, &["format", "batches", "head", "scope"])
                && raw == (canonical(&data) + "\n").as_bytes()
                && fingerprint(&data["head"]),
            "integrity",
        )?;
        let entries = array(&data["batches"])?;
        if entries.is_empty() {
            return check(data["head"] == genesis(&self.scope), "integrity");
        }
        let result = (|| {
            let db = self.database(false, false)?;
            let mut prev = genesis(&self.scope);
            let mut logical = base_size(&self.scope) + entries.len() - 1;
            let mut left = MAX * 8;
            for entry in entries {
                check(array(entry)?.len() == 3, "integrity")?;
                for idx in [1, 2] {
                    left = left.checked_sub(count(&entry[idx])?).ok_or("integrity")?;
                }
                primary(&db, entry)?;
                let frame = Frame::load(&db, entry, &prev).map_err(|_| "missing_frame")?;
                prev = string(&frame.info[0])?.into();
                logical = logical
                    .checked_add(count(&frame.info[2])?)
                    .ok_or("journal_limit")?;
            }
            check(data["head"] == prev, "missing_frame")?;
            check(logical <= MAX, "journal_limit")
        })();
        match result {
            Err("missing_frame") => self.decode(raw).map(|_| ()),
            other => other,
        }
    }
    pub(crate) fn indexed(&self) -> Result<(Ledger, Projection)> {
        let _lock = self.lock()?;
        let marker = bounded(&self.root.join(FILE), MAX, false)?;
        let snap = self
            .decode_using(&marker, None, true)
            .or_else(|_| self.decode_using(&marker, None, false))?;
        let mut addresses = HashMap::new();
        let mut related = HashMap::<String, BTreeSet<usize>>::new();
        for (i, c) in snap.log.commits.iter().enumerate() {
            for change in array(&c["changes"])? {
                if let Some(id) = change["note"]["id"].as_str() {
                    addresses.insert(id.into(), i);
                }
                if let Some(target) = change["target"].as_str() {
                    related.entry(target.into()).or_default().insert(i);
                }
            }
        }
        Ok((
            snap.log,
            Projection {
                marker,
                refs: snap.refs,
                addresses,
                related,
            },
        ))
    }
    pub(super) fn unpack_field(
        &self,
        v: &mut V,
        left: &mut usize,
        fields: &mut Option<std::vec::IntoIter<String>>,
    ) -> Result<()> {
        let Some(words) = fields else {
            return self.restore(v, left);
        };
        check(
            exact(v, &["md", "size", "start", "bucket"])
                && fingerprint(&v["md"])
                && matches!(
                    val(&v["bucket"]),
                    "diary" | "library" | "contacts" | "other" | "utterance"
                ),
            "integrity",
        )?;
        let len = count(&v["size"])?;
        let start = count(&v["start"])?;
        let body = words.next().ok_or("missing_frame")?;
        check(
            start < len && len <= *left && len <= 4 * 1024 * 1024 && body.len() == len - start,
            "missing_frame",
        )?;
        *left -= len;
        *v = body.into();
        Ok(())
    }
}
