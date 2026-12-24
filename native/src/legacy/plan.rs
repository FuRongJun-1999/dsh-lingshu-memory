//! 清单试读、断点续验与复核。每段回执均重放同一范围，严格比较规范字节，拒绝跳批。
use super::*;
const FORMAT: &str = "frozen-plan-v4";
pub struct Plan<'a> {
    pub source: CopySpec<'a>,
    pub batch: usize,
    pub budget: usize,
    pub sample: usize,
    pub start: usize,
    pub stop: Option<usize>,
    pub receipts: Vec<PathBuf>,
    pub partitions: bool,
    pub references: bool,
}
fn window(groups: &[&[&Member]], start: usize, stop: usize, config: &V) -> Result<V> {
    check(1 <= start && start <= stop && stop <= groups.len(), "range")?;
    let (mut layers, mut totals, mut reports) = (json!({}), json!({}), vec![]);
    for (i, group) in groups.iter().enumerate().take(stop).skip(start - 1) {
        let mut mark = Sha256::new();
        let mut subtotal = json!({});
        for item in *group {
            let layer = category(&item.name);
            let md = item.name.to_lowercase().ends_with(".md");
            let prefix = item.checked(if md { CHUNK } else { 0 })?;
            mark.update(ascii(&json!([item.name, item.size, item.sha256])));
            mark.update(b"\n");
            inc(&mut subtotal, "files");
            add(&mut subtotal, "bytes", item.size as u64);
            let (kind, rule) = classify(layer, &item.name, item.size);
            inc(&mut totals["disposition"], rule);
            let info = &mut layers[kind];
            if info.is_null() {
                *info = json!({"volume":{},"fields":{},"access":{},"headers":{}});
            }
            inc(&mut info["volume"], "files");
            add(&mut info["volume"], "bytes", item.size as u64);
            if item.size as u64 > count(config, "bytes_per_batch") {
                inc(&mut subtotal, "stream_only");
                inc(&mut info["volume"], "stream_only");
            }
            if md {
                inc(&mut subtotal, "markdown");
                if matches!(item.name.as_str(), fields::EVOLUTION | "SELF_INDEX.md") {
                    inc(&mut subtotal, "markdown_document");
                    inc(&mut info["headers"], "markdown_document");
                    continue;
                }
                let (stats, matched, access) = inspect_header(&prefix, layer);
                accumulate(&mut subtotal, &stats);
                accumulate(&mut info["headers"], &stats);
                for (k, row) in [("fields", &matched), ("access", &access)] {
                    accumulate(&mut info[k], row);
                    accumulate(&mut totals[k], row);
                }
            }
        }
        accumulate(&mut totals["volume"], &subtotal);
        reports.push(merge(
            json!({"batch":i+1,"sha256":format!("{:x}",mark.finalize())}),
            subtotal,
        ));
    }
    let counts = &totals["volume"];
    let sum = |k: &str| {
        layers
            .as_object()
            .unwrap()
            .values()
            .map(|m| count(&m["volume"], k))
            .sum::<u64>()
    };
    check(
        count(counts, "files") == total(&totals["disposition"])
            && count(counts, "files") == sum("files"),
        "count",
    )?;
    check(
        count(counts, "markdown")
            == ["header_ok", "header_defer", "markdown_document"]
                .iter()
                .map(|k| count(counts, k))
                .sum::<u64>(),
        "headers",
    )?;
    check(count(counts, "bytes") == sum("bytes"), "size")?;
    let coverage = if start != 1 || stop != groups.len() {
        "segment"
    } else if count(config, "sample") > 0 {
        "sample"
    } else {
        "all_files"
    };
    Ok(
        json!({"format":FORMAT,"config":config,"range":[start,stop],"batches":groups.len(),"coverage":coverage,"checksums":"PASS","activation":"BLOCK","written":0,"counts":totals,"layers":layers,"reports":reports}),
    )
}
fn receipt(path: &Path, root: &Path) -> Result<V> {
    frozen::local(path, false)?;
    frozen::apart(path, root)?;
    let raw = store::bounded(path, 32 * CHUNK, false)?;
    let data = strict_json(utf8_sig(&raw)?.as_bytes())?;
    check(data["format"] == FORMAT, "receipt")?;
    let span = array(&data["range"])?;
    check(span.len() == 2 && span.iter().all(V::is_u64), "range")?;
    Ok(data)
}
impl Plan<'_> {
    pub(crate) fn replay(&self, action: &str) -> Result<(Vec<Member>, V, V)> {
        check(
            matches!(action, "dry-run" | "resume" | "verify" | "review"),
            "action",
        )?;
        let full = action == "review";
        check(!full || self.sample == 0, "sample")?;
        check(full || !self.partitions && !self.references, "partitions")?;
        let replay = matches!(action, "verify" | "review");
        check(replay != self.receipts.is_empty(), "receipt")?;
        check(
            if action == "resume" {
                self.start > 1
            } else {
                self.start == 1
            },
            "start",
        )?;
        check(!replay || self.stop.is_none(), "verify")?;
        let files = self.source.inventory()?;
        check(self.sample <= 4096, "sample")?;
        let mut selected = files.iter().collect::<Vec<_>>();
        if self.sample != 0 {
            selected.retain(|f| active(category(&f.name)));
            selected.sort_by_key(|m| (&m.sha256, &m.name));
            check(selected.len() >= self.sample, "sample")?;
            selected.truncate(self.sample);
        }
        let groups = frozen::batches(&selected, self.batch, self.budget, |m| m.size)?;
        let config = json!({"manifest_sha256":self.source.digest,"files_per_batch":self.batch,"bytes_per_batch":self.budget,"sample":self.sample,"listed":files.len(),"selected":selected.len()});
        if !replay {
            let result = window(
                &groups,
                self.start,
                self.stop.unwrap_or(groups.len()),
                &config,
            )?;
            return Ok((files, result, json!({})));
        }
        let (mut cursor, mut summary, mut disposition, mut chain) =
            (1usize, json!({}), json!({}), Sha256::new());
        for path in &self.receipts {
            let prior = receipt(path, self.source.root)?;
            let (first, last) = (
                prior["range"][0].as_u64().unwrap() as usize,
                prior["range"][1].as_u64().unwrap() as usize,
            );
            check(cursor == first && prior["config"] == config, "coverage")?;
            let actual = window(&groups, first, last, &config)?;
            check(ascii(&prior) == ascii(&actual), "replay")?;
            accumulate(&mut summary, &actual["counts"]["volume"]);
            accumulate(&mut disposition, &actual["counts"]["disposition"]);
            for row in array(&actual["reports"])? {
                chain.update(ascii(row));
                chain.update(b"\n");
            }
            cursor = last + 1;
        }
        check(
            cursor == groups.len() + 1 && count(&summary, "files") == selected.len() as u64,
            "coverage",
        )?;
        let verified = json!({"format":"frozen-verify-v4","config":config,"verified":"PASS","coverage":if self.sample>0{"sample"}else{"all_files"},"counts":summary,"batches":groups.len(),"receipts":self.receipts.len(),"sha256":format!("{:x}",chain.finalize()),"activation":"BLOCK","written":0});
        Ok((files, verified, disposition))
    }
}
