//! 受管原件与投影分开校验，核准、重开沿用先前原件。
use super::*;
const MAX: usize = 4 * 1024 * 1024;

pub(crate) fn decode(blob: &V) -> Result<V> {
    let e = strict_json(string(blob)?.as_bytes()).map_err(|_| "integrity")?;
    check(
        ["content", "previous", "review"]
            .iter()
            .all(|k| e.get(*k).is_some())
            && matches!(e["content"], V::Null | V::String(_) | V::Object(_))
            && ["title", "at", "action", "actor", "status"]
                .iter()
                .all(|k| e[*k].is_string())
            && (e["review"].is_null() || e["review"].get("reviewed_version").is_some()),
        "integrity",
    )?;
    Ok(e)
}
pub(super) fn projection(ident: &V, event: &mut V, version: &str, folded: &str) -> Result<()> {
    let proof = event
        .as_object_mut()
        .ok_or("integrity")?
        .remove("projection")
        .ok_or("integrity")?;
    check(
        proof == digest(&json!([ident, event, version, folded])),
        "integrity",
    )
}
#[derive(Default)]
pub(super) struct Documents {
    directories: BTreeMap<PathBuf, (u64, u64)>,
    pending: BTreeMap<(String, String), Vec<u8>>,
    size: usize,
}
impl Documents {
    pub(super) fn read(
        &mut self,
        home: &Path,
        bucket: &str,
        hash: &str,
        size: Option<usize>,
    ) -> Result<Vec<u8>> {
        let path = store::location(home, bucket, hash, false)?;
        for dir in path.ancestors().skip(1).take(3) {
            if !self.directories.contains_key(dir) {
                self.directories
                    .insert(dir.into(), store::directory_id(dir)?);
            }
        }
        let raw = store::bounded(&path, MAX, true)
            .map_err(|e| if e == "journal_limit" { "integrity" } else { e })?;
        check(
            !raw.is_empty() && size.is_none_or(|s| s == raw.len()) && sha(&raw) == hash,
            "integrity",
        )?;
        Ok(raw)
    }
    pub(super) fn finish(&self, home: &Path) -> Result<()> {
        if !self.directories.is_empty() {
            store::verify(home, true, false)?;
        }
        for (p, prior) in &self.directories {
            store::verify(p, true, true)?;
            check(store::directory_id(p)? == *prior, "integrity")?;
        }
        Ok(())
    }
    pub(super) fn source(
        &mut self,
        home: &Path,
        markdown: bool,
        ident: &V,
        inline: Option<Vec<u8>>,
    ) -> Result<Vec<u8>> {
        check(ident["origin"] == "legacy", "source")?;
        let hash = string(&ident["source"])?;
        if markdown {
            check(inline.is_none(), "source")?;
            return self.read(home, "legacy", hash, None);
        }
        inline.filter(|v| sha(v) == hash).ok_or("source")
    }
    fn add(&mut self, home: &Path, bucket: &str, raw: Vec<u8>) -> Result<String> {
        check(!raw.is_empty() && raw.len() <= MAX, "original_size")?;
        let hash = sha(&raw);
        if self.pending.len() >= 128 || self.size + raw.len() > 8 * 1024 * 1024 {
            self.flush(home)?
        }
        self.size += raw.len();
        let dest = (bucket.to_string(), hash.clone());
        if let Some(prior) = self.pending.get(&dest) {
            check(*prior == raw, "integrity")?
        } else {
            self.pending.insert(dest, raw);
        }
        Ok(hash)
    }
    pub(super) fn flush(&mut self, home: &Path) -> Result<()> {
        for ((bucket, hash), raw) in std::mem::take(&mut self.pending) {
            let path = store::location(home, &bucket, &hash, true)?;
            if !store::exists(&path)? {
                store::publish(&path, &raw, false)?
            }
            check(store::bounded(&path, raw.len(), true)? == raw, "integrity")?;
        }
        self.size = 0;
        Ok(())
    }
    fn new_pointer(
        &mut self,
        home: &Path,
        id: &V,
        event: &V,
        version: &str,
        original: Option<&[u8]>,
    ) -> Result<V> {
        let body = string(&event["content"])?;
        let (bucket, raw, start) = if event["action"] == "import" {
            let bytes = original.ok_or("source")?;
            let start = id["legacy"]["start"].as_u64().ok_or("source")? as usize;
            check(
                id["source"] == sha(bytes) && bytes.get(start..) == Some(body.as_bytes()),
                "source",
            )?;
            ("legacy", bytes.to_vec(), start)
        } else {
            check(original.is_none(), "source")?;
            let mut header = String::from("---\nlingshu: 1\n");
            let mut field =
                |name: &str, v: &V| header.push_str(&format!("{name}: {}\n", canonical(v)));
            for k in ["id", "part", "account", "scope"] {
                field(k, &id[k])
            }
            field("author", &event["actor"]);
            field("known_at", &event["at"]);
            field("origin", &id["origin"]);
            field("action", &event["action"]);
            field("version", &json!(version));
            field("previous", &event["previous"]);
            for k in ["purpose", "occurred_on"] {
                if let Some(value) = event.get(k) {
                    field(k, value)
                }
            }
            if id.get("old_id").is_some() {
                field("old_id", &id["old_id"]);
                field("source", &id["source"])
            }
            let (doc, start) = store::markdown(string(&event["title"])?, &header, body);
            (string(&id["part"])?, doc.into_bytes(), start)
        };
        let size = raw.len();
        Ok(json!({"md":self.add(home,bucket,raw)?,"size":size,"start":start}))
    }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn encode(
        &mut self,
        home: &Path,
        id: &V,
        event: &V,
        version: &str,
        folded: &str,
        original: Option<&[u8]>,
        previous: &V,
    ) -> Result<(String, V)> {
        let pointer = match val(&event["action"]) {
            "add" | "edit" | "import" => self.new_pointer(home, id, event, version, original)?,
            "withdraw" => V::Null,
            "verify" | "reopen" if previous.is_object() => previous.clone(),
            _ => return Err("history"),
        };
        let mut stored = event.clone();
        stored["content"] = pointer.clone();
        stored["projection"] = json!(digest(&json!([id, stored, version, folded])));
        Ok((canonical(&stored), pointer))
    }
    pub(super) fn resolve(&mut self, home: &Path, id: &V, event: &mut V) -> Result<()> {
        let addr = &event["content"];
        if event["action"] == "withdraw" {
            check(addr.is_null(), "integrity")?;
            event["content"] = "".into();
            return Ok(());
        }
        check(exact(addr, &["md", "size", "start"]), "integrity")?;
        let hash = string(&addr["md"])?;
        let size = addr["size"].as_u64().ok_or("integrity")? as usize;
        let start = addr["start"].as_u64().ok_or("integrity")? as usize;
        check(start <= size && size <= MAX, "integrity")?;
        let bucket = if id["origin"] == "legacy" && id["source"] == hash {
            check(id["legacy"]["start"] == addr["start"], "source")?;
            "legacy"
        } else {
            check(event["action"] != "import", "source")?;
            string(&id["part"])?
        };
        let bytes = self.read(home, bucket, hash, Some(size))?;
        event["content"] = std::str::from_utf8(&bytes[start..])
            .map_err(|_| "integrity")?
            .into();
        Ok(())
    }
}
