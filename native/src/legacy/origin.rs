//! 对照持有人的缺失字段证明，校验首次写入记录与来源目录的完整性。
use super::*;
use authority::{Approval, OLD};

pub(super) struct Origin {
    pub absent: Keys,
    rows: BTreeMap<String, (String, Keys)>,
    writer: Option<V>,
}
impl Origin {
    pub fn secured(&self) -> bool {
        self.writer.is_some()
    }
    pub fn read(data: &V, approval: &Approval, mark: &str) -> Result<Self> {
        let secured = data["format"] == "legacy-origin/2";
        let mut names = vec![
            "format",
            "source",
            "manifest",
            "approval",
            "items",
            "never_created",
            "audit_check",
        ];
        if secured {
            names.push("writer");
        }
        check(
            exact(data, &names)
                && (secured || data["format"] == "legacy-origin/1")
                && listed("sources", val(&data["source"]))
                && data["manifest"] == approval.manifest
                && data["approval"] == mark
                && data["audit_check"] == "holder_verified",
            "origin",
        )?;
        let absent: Keys = strings(&data["never_created"], usize::MAX, |s| {
            listed("optional", val(s))
        })
        .map_err(|_| "origin")?
        .into_iter()
        .collect();
        let items = data["items"].as_array().ok_or("origin")?;
        check(items.len() == approval.items.len(), "origin")?;
        let mut rows = BTreeMap::new();
        for row in items {
            check(
                exact(row, &["sha256", "add_line_sha256", "missing"])
                    && fingerprint(&row["sha256"])
                    && fingerprint(&row["add_line_sha256"]),
                "origin",
            )?;
            let missing = strings(&row["missing"], OLD.len(), |s| {
                s != "session" && OLD.contains(&val(s))
            })
            .map_err(|_| "origin")?;
            rows.insert(
                val(&row["sha256"]).to_owned(),
                (
                    val(&row["add_line_sha256"]).into(),
                    missing.into_iter().collect(),
                ),
            );
        }
        check(
            approval.items.values().all(|sha| rows.contains_key(sha)),
            "origin",
        )?;
        let writer = if secured {
            check(absent.len() == array(&spec()["optional"])?.len(), "origin")?;
            let w = &data["writer"];
            check(
                exact(w, &["harness", "unit", "clearance", "key_file_sha256"])
                    && short(&w["harness"], 256)
                    && (w["unit"].is_null() || short(&w["unit"], 256))
                    && matches!(val(&w["clearance"]), "public" | "internal" | "private")
                    && fingerprint(&w["key_file_sha256"]),
                "writer_witness",
            )?;
            Some(w.clone())
        } else {
            None
        };
        Ok(Self {
            rows,
            absent,
            writer,
        })
    }
    pub fn overlay(
        &self,
        m: &Member,
        fm: &V,
        old: &str,
        auth: &Approval,
        h: &History,
    ) -> Result<V> {
        let (line, missing) = self.rows.get(&m.sha256).ok_or("origin")?;
        let refs = h.refs.get(old).ok_or("origin_line")?;
        check(
            refs.len() == 1
                && refs[0]["action"] == "add"
                && refs[0]["line_sha256"] == *line
                && h.linked_adds.contains(old),
            "origin_line",
        )?;
        check(
            OLD.iter()
                .all(|k| (fm.get(*k).is_none()) == missing.contains(*k)),
            "origin_fields",
        )?;
        let b = &auth.binding["old"];
        if let Some(w) = &self.writer {
            let mark = digest(&json!([
                b["tenant"],
                b["actor"],
                b["session"],
                w["harness"],
                w["unit"],
                w["clearance"]
            ]));
            check(
                fm["writer"] == b["actor"]
                    && fm["harness"] == w["harness"]
                    && (w["clearance"] != "public" || fm["sensitivity"] == "public")
                    && h.writers.get(old) == Some(&mark),
                "writer_mismatch",
            )?;
        }
        let mut result = fm.clone();
        for key in missing {
            result[key] = b[key].clone();
        }
        Ok(result)
    }
    pub fn covered(&self, files: &[Member], h: &History, audit: &V, selected: &Keys) -> bool {
        let mut gaps = json!({});
        for k in &self.absent {
            gaps[format!("{k}_missing_current")] = 1.into();
        }
        if self.absent.is_empty()
            || audit["gaps"] != gaps
            || audit["effects"] != json!({"addition":selected.len()})
            || audit["actions"]["audit"] != json!({"add":selected.len()})
            || !h.nodes.keys().eq(selected.iter())
            || h.linked_adds != *selected
            || !h.initial_chain
        {
            return false;
        }
        let mut pending = if self.secured() {
            BTreeSet::from(["_keys.json", "_keys.json.lock"])
        } else {
            BTreeSet::new()
        };
        let mut live = 0;
        for m in files {
            let name = m.name.as_str();
            let label = category(name);
            if let Some(w) = &self.writer
                && pending.remove(name)
            {
                if name == "_keys.json" && (m.size == 0 || w["key_file_sha256"] != m.sha256)
                    || name != "_keys.json" && m.size != 0
                {
                    return false;
                }
            } else if active(label) {
                live += 1;
            } else if !(matches!(
                name,
                "_audit.jsonl" | "_index.json" | "_index.json.lock" | "_audit.jsonl.lock"
            ) || listed("optional", label) && m.size == 0
                || name.starts_with("_index_log/") && name.ends_with(".log")
                || name.starts_with("_node_locks/") && name.ends_with(".lock") && m.size == 0)
            {
                return false;
            }
        }
        pending.is_empty() && live == selected.len()
    }
}
