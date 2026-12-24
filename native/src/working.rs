//! 工作现场。调度、回报和独立复核单独登记，输出不授权执行。
use crate::{
    Result,
    catalog::{annotation, decode},
    check,
    codec::*,
    episodes::Book,
    planner::{self, Board, label, norm, role, zone},
    view::{Keys, View},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;
type Map<T> = BTreeMap<String, T>;
pub(crate) fn title(op: &str) -> &'static str {
    match op {
        "brief" => "任务说明",
        "pin" => "当前任务",
        "job" => "分工单",
        "return" => "分工回报",
        "cancel" => "收回分工",
        "review" => "分工复核",
        _ => "",
    }
}
fn brief(d: &V) -> Result<()> {
    let why = if d.get("purpose").is_some() {
        "purpose"
    } else {
        "why"
    };
    check(
        exact(d, &[why, "next", "wait", "needs", "candidates"])
            && label(&d[why], 320)
            && label(&d["next"], 240)
            && (d["wait"].is_null() || label(&d["wait"], 160))
            && d["needs"].as_array().is_some_and(|a| a.len() <= 8)
            && d["candidates"].as_array().is_some_and(|a| a.len() <= 8),
        "work_brief",
    )?;
    let mut seen = Keys::new();
    for n in array(&d["needs"])? {
        check(
            exact(n, &["id", "role"])
                && matches!(
                    val(&n["role"]),
                    "fact" | "rule" | "measure" | "sample" | "trial" | "repeat"
                )
                && key(val(&n["id"]))
                && seen.insert(val(&n["id"]).into()),
            "work_need",
        )?
    }
    let mut names = Keys::new();
    for who in array(&d["candidates"])? {
        check(
            exact(who, &["kind", "name", "skill"])
                && matches!(
                    val(&who["kind"]),
                    "person" | "program" | "agent" | "workflow"
                )
                && label(&who["name"], 48)
                && label(&who["skill"], 96)
                && names.insert(norm(&who["name"])),
            "work_candidate",
        )?
    }
    Ok(())
}
fn returned(d: &V) -> Result<()> {
    check(
        fields(d, &["state", "summary", "source", "sha256"])
            && matches!(val(&d["state"]), "submitted" | "blocked")
            && key(val(&d["source"]))
            && label(&d["summary"], 320)
            && d.get("sha256")
                .is_none_or(|x| d["state"] == "submitted" && fingerprint(x)),
        "work_return",
    )
}
fn allocation(d: &V, choices: &V) -> Result<()> {
    check(
        d["minutes"]
            .as_u64()
            .is_some_and(|x| (1..=1440).contains(&x)),
        "work_minutes",
    )?;
    check(
        choices
            .as_array()
            .is_some_and(|a| a.iter().any(|p| p["name"] == d["person"])),
        "work_candidate",
    )
}
fn id(v: &V) -> &str {
    val(&v["id"])
}
fn target(v: &V) -> &str {
    val(&v["target"])
}
fn get<'a>(map: &'a Map<V>, k: &str) -> &'a V {
    map.get(k).unwrap_or(&V::Null)
}
fn rows(v: &V) -> &[V] {
    v.as_array().map_or(&[], Vec::as_slice)
}
fn has(v: &V, k: &str) -> bool {
    rows(v).iter().any(|x| x == k)
}
fn linked(needs: &V) -> impl Iterator<Item = &str> {
    rows(needs)
        .iter()
        .filter(|n| matches!(val(&n["role"]), "measure" | "sample"))
        .map(id)
}
#[derive(Default)]
struct Records {
    pin: V,
    briefs: Map<V>,
    jobs: Map<V>,
    history: Map<Vec<String>>,
    returns: Map<V>,
    cancelled: Map<V>,
    reviews: Map<V>,
}
impl Records {
    /// 功能名：重建任务说明与分工轨迹。适用条件：相同事项的控制记录。
    /// 子功能：逐版核对前序、分工次数、候选人、回报和结果。不适用条件：不接受任意正文作为工作记录。
    fn load(v: &View, event: &V) -> Result<Self> {
        let mut out = Self::default();
        let mut versions = Map::new();
        for r in v.controls.iter().filter(|r| {
            r.note["kind"] == "workpoint"
                && r.note["event"] == *event
                && (r.live() || r.card["state"] == "superseded")
                && r.card["archived"] == false
        }) {
            let d = decode(&v.scope, r)?;
            let op = val(&d["op"]);
            let k = target(&d);
            check(title(op) == r.note["title"] && key(k), "work_record")?;
            let entry = merge(
                d.clone(),
                json!({"id":r.id(),"revision":r.card["revision"],"when":r.note["occurred"],"known":stamp(instant(string(&r.learned)?)?.with_timezone(&zone()))}),
            );
            let shape = |keys: &[&str]| {
                let mut need = vec!["op", "target"];
                need.extend_from_slice(keys);
                exact(&d, &need)
            };
            match op {
                "brief" => {
                    check(
                        shape(&["brief", "basis"]) && fingerprint(&d["basis"]),
                        "work_record",
                    )?;
                    brief(&d["brief"])?;
                    versions.insert(r.id().into(), entry.clone());
                    if r.live() {
                        check(out.briefs.insert(k.into(), entry).is_none(), "work_record")?
                    }
                }
                "pin" | "job" => {
                    let old = get(&versions, val(&d["brief"]));
                    check(target(old) == k, "work_record")?;
                    if op == "pin" {
                        check(shape(&["brief"]), "work_record")?;
                        if r.live() {
                            check(out.pin.is_null(), "work_record")?;
                            out.pin = entry
                        }
                    } else {
                        check(
                            shape(&[
                                "brief",
                                "person",
                                "minutes",
                                "number",
                                "conditions",
                                "sample",
                            ]) && d["sample"].is_boolean()
                                && fingerprint(&d["conditions"]),
                            "work_record",
                        )?;
                        allocation(&d, &old["brief"]["candidates"])?;
                        let series = out.history.entry(k.into()).or_default();
                        check(
                            d["number"].as_u64() == Some(series.len() as u64 + 1),
                            "work_record",
                        )?;
                        series.push(r.id().into());
                        out.jobs.insert(r.id().into(), entry);
                    }
                }
                "cancel" | "return" | "review" => {
                    let job = val(&d["job"]);
                    let j = get(&out.jobs, job);
                    check(
                        target(j) == k && j["revision"].as_u64() < r.card["revision"].as_u64(),
                        "work_record",
                    )?;
                    if op == "cancel" {
                        check(
                            shape(&["job", "reason"])
                                && label(&d["reason"], 160)
                                && !out.returns.contains_key(job)
                                && out.cancelled.insert(job.into(), entry).is_none(),
                            "work_record",
                        )?;
                    } else if op == "return" {
                        check(
                            shape(&["job", "report", "current"])
                                && d["current"].is_boolean()
                                && out.returns.insert(job.into(), entry).is_none(),
                            "work_record",
                        )?;
                        returned(&d["report"])?;
                    } else {
                        check(
                            shape(&["job", "report"])
                                && key(val(&d["report"]))
                                && out.returns.get(job).is_some_and(|x| {
                                    x["revision"].as_u64() < r.card["revision"].as_u64()
                                }),
                            "work_record",
                        )?;
                        out.reviews.insert(job.into(), entry);
                    }
                }
                _ => return Err("work_record"),
            }
        }
        Ok(out)
    }
    fn latest(&self, k: &str) -> &V {
        self.history
            .get(k)
            .and_then(|s| s.last())
            .and_then(|id| self.jobs.get(id))
            .unwrap_or(&V::Null)
    }
    fn current_job(&self, j: &V, state: &V) -> bool {
        self.latest(target(j))["id"] == j["id"]
            && !self.cancelled.contains_key(id(j))
            && state["version"] == j["brief"]
            && state["conditions"] == j["conditions"]
            && rows(&state["gaps"]).is_empty()
    }
}
fn point(r: &V) -> V {
    let p = &r["settings"];
    let mut out = merge(
        pick(
            r,
            &[
                "id",
                "title",
                "kind",
                "status",
                "assessment",
                "quadrant",
                "gaps",
            ],
        ),
        pick(p, &["owner", "parent", "day", "time"]),
    );
    out["review"] = r["review_id"].clone();
    if has(&r["gaps"], "parent") {
        out["parent"] = V::Null
    }
    out
}
pub(crate) fn menu(v: &View, b: &Board) -> Result<Vec<V>> {
    let mut entries = Map::new();
    let item = |e: &str| json!({"event":e,"count":0});
    for r in b
        .notes
        .values()
        .filter(|r| r.note["kind"] == "goal" && b.ready.contains(r.id()))
    {
        let e = string(&r.note["event"])?;
        let row = entries.entry(e.into()).or_insert_with(|| item(e));
        row["count"] = json!(row["count"].as_u64().unwrap() + 1);
    }
    for r in v
        .controls
        .iter()
        .filter(|r| r.note["kind"] == "workpoint" && r.active())
    {
        let d = decode(&v.scope, r)?;
        check(d.is_object(), "work_record")?;
        if d["op"] != "pin" {
            continue;
        }
        let e = string(&r.note["event"])?;
        let row = entries.entry(e.into()).or_insert_with(|| item(e));
        let k = target(&d);
        check(row.get("pin").is_none() && key(k), "work_record")?;
        let task = b
            .notes
            .get(k)
            .filter(|x| x.note["kind"] == "goal" && b.ready.contains(k) && x.note["event"] == e);
        row["pin"] = r.id().into();
        row["target"] = json!(task.map(|r| r.id()));
        row["title"] = json!(task.map(|r| &r.note["title"]));
    }
    Ok(entries.into_values().collect())
}

struct Tree<'a> {
    b: Board<'a>,
    event: V,
    now: Time,
    v: &'a View,
    r: Records,
    goals: Keys,
    items: Map<V>,
    states: Map<V>,
    book: Book<'a>,
    current: V,
}
impl<'a> Tree<'a> {
    fn new(v: &'a View, b: Board<'a>, event: &V, now: Time) -> Result<Self> {
        check(text(event, 96), "work_event")?;
        let r = Records::load(v, event)?;
        let mut goals = Keys::new();
        let mut items = Map::new();
        for (k, n) in &b.notes {
            if n.note["event"] != *event || !b.ready.contains(k) {
                continue;
            }
            if n.note["kind"] == "goal" {
                goals.insert(k.clone());
            }
            items.insert(k.clone(), b.item(&n.note, now, false)?.0);
        }
        let mut current = V::Null;
        if !r.pin.is_null() {
            let k = target(&r.pin);
            check(
                r.briefs
                    .get(k)
                    .is_some_and(|entry| entry["id"] == r.pin["brief"]),
                "work_record",
            )?;
            if goals.contains(k) {
                current = k.into()
            }
        }
        let book = Book::new(v, event)?;
        Ok(Self {
            b,
            event: event.clone(),
            now,
            v,
            r,
            goals,
            items,
            states: Map::new(),
            book,
            current,
        })
    }
    fn path(&self, k: &str) -> Vec<String> {
        let mut ids = vec![];
        let mut next = Some(k);
        while let Some(x) = next.filter(|x| self.goals.contains(*x)) {
            ids.push(x.to_owned());
            next = self.b.parents.get(x).map(String::as_str)
        }
        ids.reverse();
        ids
    }
    fn requirement(&self, need: &V) -> V {
        let k = id(need);
        let kind = val(&need["role"]);
        if matches!(kind, "trial" | "repeat") {
            return self.book.requirement(k, kind);
        }
        let mut visible = false;
        let mut valid = false;
        let mut review = V::Null;
        if matches!(kind, "fact" | "rule") {
            visible = self.b.sources.get(k).is_some_and(|r| {
                r.note["event"] == self.event && self.b.ready.contains(k) && role(r) == Some(kind)
            });
            valid = visible
        } else if self.goals.contains(k) {
            let row = &self.items[k];
            let spec = &row["settings"]["check"];
            visible = !spec.is_null() && (kind == "measure" || spec.get("sha256").is_some());
            if visible {
                valid = row["assessment"] == "passed"
                    || kind == "measure" && row["assessment"] == "matched";
                review = row["review_id"].clone()
            }
        }
        let title = if visible {
            self.v.row(k).ok().map(|r| &r.note["title"])
        } else {
            None
        };
        json!({"role":kind,"id":visible.then_some(k),"title":title,"review":review,"state":if valid{"met"}else if visible{"pending"}else{"missing"}})
    }
    fn validate(&self, target: &str, needs: &V) -> Result<()> {
        for n in rows(needs) {
            check(self.requirement(n)["state"] != "missing", "work_need")?
        }
        let mut todo: Vec<_> = linked(needs).collect();
        let mut seen = Keys::new();
        while let Some(k) = todo.pop() {
            check(k != target, "work_cycle")?;
            if let Some(other) = self.r.briefs.get(k)
                && seen.insert(k.into())
            {
                todo.extend(linked(&other["brief"]["needs"]))
            }
        }
        Ok(())
    }
    fn basis(&self, k: &str, needs: &V) -> String {
        let path = self.path(k);
        digest(&json!(
            path.iter()
                .map(String::as_str)
                .chain(linked(needs))
                .map(|id| (id, self.b.anchor(id)))
                .collect::<Vec<_>>()
        ))
    }
    /// 功能名：沿任务依赖从叶到根复核。适用条件：当前可读目标。
    /// 子功能：显式栈检测循环，先求前提状态再核对分工版本。不适用条件：不执行被分派事项。
    fn inspect(&mut self, k: &str) -> Result<()> {
        check(self.goals.contains(k), "work_target")?;
        let mut pending = vec![(k.to_owned(), false)];
        let mut visiting = Keys::new();
        while let Some((id, end)) = pending.pop() {
            if self.states.contains_key(&id) {
                continue;
            }
            if end {
                visiting.remove(&id);
                let state = self.evaluate(&id)?;
                self.states.insert(id, state);
                continue;
            }
            check(visiting.insert(id.clone()), "work_cycle")?;
            pending.push((id.clone(), true));
            if let Some(card) = self.r.briefs.get(&id) {
                pending.extend(
                    linked(&card["brief"]["needs"])
                        .filter(|key| self.goals.contains(*key))
                        .map(|x| (x.to_owned(), false)),
                )
            }
        }
        Ok(())
    }
    fn evaluate(&self, k: &str) -> Result<V> {
        let task = &self.items[k];
        let card = get(&self.r.briefs, k);
        let data = &card["brief"];
        let mut gaps = rows(&task["gaps"]).to_vec();
        let mut refs = vec![];
        let mut upstream = vec![];
        let mut safe = data.clone();
        if !data.is_null() {
            for need in rows(&data["needs"]) {
                let mut item = self.requirement(need);
                let name = id(&item);
                if !name.is_empty() && matches!(val(&item["role"]), "measure" | "sample") {
                    let prior = self.states.get(name).ok_or("work_need")?;
                    let job = self.r.latest(name);
                    upstream.push(json!([prior["conditions"], job["id"]]));
                    if item["state"] == "met" {
                        let reason = if rows(&prior["gaps"])
                            .iter()
                            .any(|x| *x != "handled" && *x != "brief")
                        {
                            Some("upstream")
                        } else if !job.is_null() && self.job(job, prior)?["status"] != "reviewed" {
                            Some("unlinked")
                        } else {
                            None
                        };
                        if let Some(reason) = reason {
                            item["state"] = "pending".into();
                            item["reason"] = reason.into()
                        }
                    }
                }
                refs.push(item)
            }
            safe["needs"] = json!(
                refs.iter()
                    .map(|r| pick(r, &["role", "id"]))
                    .collect::<Vec<_>>()
            );
            if card["basis"] != self.basis(k, &data["needs"]) {
                gaps.push("changed".into())
            }
            if refs.iter().any(|r| r["state"] != "met") {
                gaps.push("need".into())
            }
            if !data["wait"].is_null() {
                gaps.push("wait".into())
            }
        } else {
            gaps.push("brief".into())
        }
        if task["status"] == "handled" {
            gaps.push("handled".into())
        }
        Ok(
            json!({"version":card["id"],"brief":safe,"needs":refs,"gaps":gaps,"conditions":digest(&json!([card["id"],refs,upstream]))}),
        )
    }
    fn job(&self, j: &V, state: &V) -> Result<V> {
        let k = target(j);
        let active = self.r.current_job(j, state);
        let reply = get(&self.r.returns, id(j));
        let review = get(&self.r.reviews, id(j));
        let cancel = get(&self.r.cancelled, id(j));
        let task = self.items.get(k).ok_or("work_target")?;
        let late = !reply.is_null() && reply["current"] == false;
        let is_linked = !review.is_null()
            && review["report"] == task["review_id"]
            && (active
                || state["gaps"] == json!(["handled"])
                    && self.r.latest(k)["id"] == j["id"]
                    && state["conditions"] == j["conditions"]);
        let status = if late {
            "late"
        } else if is_linked {
            "reviewed"
        } else if active && !reply.is_null() {
            val(&reply["report"]["state"])
        } else if active {
            "assigned"
        } else if !cancel.is_null() {
            "cancelled"
        } else {
            "replaced"
        };
        Ok(merge(
            pick(j, &["id", "number", "person", "minutes", "sample"]),
            json!({"status":status,"issued":j["known"],"cancelled":cancel["reason"],"reply":reply["id"],"report":reply["report"],"returned":reply["known"],"review":review["report"],"assessment":is_linked.then_some(&task["assessment"])}),
        ))
    }
    fn context(&mut self, k: &str, history: bool) -> Result<V> {
        self.inspect(k)?;
        let state = &self.states[k];
        let gaps = &state["gaps"];
        let latest = self.r.latest(k);
        let job = if latest.is_null() {
            V::Null
        } else {
            self.job(latest, state)?
        };
        let active =
            !job.is_null() && !matches!(val(&job["status"]), "late" | "replaced" | "cancelled");
        let status = if has(gaps, "changed") || has(gaps, "parent") {
            "recheck"
        } else if has(gaps, "brief") {
            "draft"
        } else if has(gaps, "handled") {
            "handled"
        } else if has(gaps, "need") {
            "blocked"
        } else if has(gaps, "wait") {
            "waiting"
        } else if !rows(gaps).is_empty() {
            "blocked"
        } else if active {
            val(&job["status"])
        } else {
            "ready"
        };
        let mut ancestors = self.path(k);
        ancestors.pop();
        let len = ancestors.len();
        if !history && len > 2 {
            ancestors.drain(1..len - 1);
        }
        let mut card = merge(
            pick(state, &["version", "needs", "gaps"]),
            json!({"status":status,"task":point(&self.items[k]),"path":ancestors.iter().map(|x|point(&self.items[x])).collect::<Vec<_>>()}),
        );
        if len > ancestors.len() {
            card["omitted_ancestors"] = json!(len - ancestors.len())
        }
        let brief = &state["brief"];
        let uncertain = ["need", "changed", "parent"].iter().any(|s| has(gaps, s));
        let declared = !rows(&state["needs"]).is_empty();
        let why = if brief.is_null() {
            "absent"
        } else if brief.get("purpose").is_some() {
            "declared"
        } else if uncertain || !declared {
            "withheld"
        } else {
            "legacy"
        };
        card["needs_declared"] = json!(declared);
        card["purpose_state"] = why.into();
        if history {
            card["brief"] = brief.clone();
            let jobs = self
                .r
                .history
                .get(k)
                .into_iter()
                .flatten()
                .rev()
                .map(|key| self.job(&self.r.jobs[key], state))
                .collect::<Result<Vec<_>>>()?;
            card["jobs"] = json!(jobs);
        } else {
            card["why"] = if why == "withheld" {
                V::Null
            } else {
                brief.get("purpose").unwrap_or(&brief["why"]).clone()
            };
            card["wait"] = if uncertain {
                V::Null
            } else {
                brief["wait"].clone()
            };
            card["next"] = if status == "ready" {
                brief["next"].clone()
            } else {
                V::Null
            };
            card["candidates"] = if status == "ready" {
                brief["candidates"].clone()
            } else {
                json!([])
            };
            card["job"] = if active {
                pick(
                    &job,
                    &["id", "number", "person", "minutes", "status", "assessment"],
                )
            } else {
                V::Null
            }
        }
        Ok(card)
    }
    fn milestones(&mut self, parent: Option<&str>) -> Result<Vec<V>> {
        let last =
            (self.now.with_timezone(&zone()).date_naive() + chrono::Duration::days(6)).to_string();
        let mut out = vec![];
        for k in self.items.keys().cloned().collect::<Vec<_>>() {
            if parent.is_some_and(|p| self.b.parents.get(&k).is_none_or(|s| s != p)) {
                continue;
            }
            let item = &self.items[&k];
            if item["status"] == "record" {
                continue;
            }
            let mut p = point(item);
            if !self.goals.contains(val(&p["parent"])) {
                p["parent"] = V::Null
            }
            let dates = rows(&item["slots"]);
            let earliest = dates
                .iter()
                .filter(|r| matches!(val(&r["kind"]), "plan" | "due"))
                .map(|r| val(&r["day"]))
                .min();
            p["group"] = json!(if item["status"] == "handled" {
                "done"
            } else if let Some(d) = earliest {
                if d <= last.as_str() { "near" } else { "later" }
            } else {
                "undated"
            });
            p["date"] = json!(earliest);
            p["saved"] = json!(self.r.briefs.contains_key(&k));
            p["sample"] = json!(item["settings"]["check"].get("sha256").is_some());
            p["due"] = json!(dates.iter().find(|r| r["kind"] == "due").map(|r| &r["day"]));
            if parent.is_none() && !self.r.latest(&k).is_null() {
                self.inspect(&k)?;
                let info = self.job(self.r.latest(&k), &self.states[&k])?;
                p["assignment"] = pick(&info, &["number", "person", "status", "assessment"])
            }
            out.push(p);
        }
        out.sort_by_cached_key(|x| {
            (
                x["quadrant"].as_u64(),
                x["date"].as_str().unwrap_or("9999").to_owned(),
                id(x).to_owned(),
            )
        });
        Ok(out)
    }

    fn packet(&mut self, a: &V, order: bool) -> Result<V> {
        let limit = crate::reading::number(a.get("max_bytes").unwrap_or(&json!(8192)), 65536)?;
        check(limit >= 256, "budget")?;
        let base = json!({"head":self.v.head,"action_authorized":false});
        let limited = |size: usize| {
            merge(
                base.clone(),
                json!({"status":"budget","required_bytes":size}),
            )
        };
        if order {
            let j = get(&self.r.jobs, val(&a["job"])).clone();
            let k = target(&j);
            check(self.goals.contains(k), "work_unavailable")?;
            self.inspect(k)?;
            let state = &self.states[k];
            if !self.r.current_job(&j, state) || self.r.returns.contains_key(id(&j)) {
                return Ok(merge(base, json!({"status":"inactive"})));
            }
            let task = &self.items[k];
            let p = &task["settings"];
            let card = &state["brief"];
            let spec = &p["check"];
            let person = rows(&card["candidates"])
                .iter()
                .find(|r| r["name"] == j["person"])
                .ok_or("work_candidate")?;
            let declared = !rows(&state["needs"]).is_empty();
            let check = if spec.is_null() {
                V::Null
            } else {
                merge(
                    pick(spec, &["unit", "fact", "rule"]),
                    json!({"sample":spec.get("sha256").is_some()}),
                )
            };
            let out = merge(
                base.clone(),
                json!({"status":"assigned","event":self.event,"job":a["job"],"number":j["number"],"executor":person,"minutes":j["minutes"],"task":merge(pick(task,&["id","title"]),pick(p,&["day","time","owner"])),"why":card.get("purpose").or_else(||declared.then_some(&card["why"])),"purpose_state":if card.get("purpose").is_some(){"declared"}else if declared{"legacy"}else{"withheld"},"needs_declared":declared,"step":card["next"],"needs":state["needs"],"check":check}),
            );
            let size = canonical(&out).len();
            return Ok(if size > limit { limited(size) } else { out });
        }
        if let Some(pin) = a.get("pin") {
            check(
                key(val(pin)) && self.r.pin["id"] == *pin,
                "work_unavailable",
            )?
        }
        let Some(k) = self.current.as_str().map(str::to_owned) else {
            return Ok(merge(
                base,
                json!({"status":if self.r.pin.is_null(){"unbound"}else{"unavailable"}}),
            ));
        };
        let mut out = merge(base.clone(), self.context(&k, false)?);
        let children = self.milestones(Some(&k))?;
        let mut omitted = children.len();
        out = merge(
            out,
            json!({"event":self.event,"pin":self.r.pin["id"],"children":[],"omitted":omitted}),
        );
        let mut used = canonical(&out).len();
        if used > limit {
            return Ok(limited(used));
        }
        for child in children {
            let size = canonical(&child).len()
                + usize::from(!rows(&out["children"]).is_empty())
                + (omitted - 1).to_string().len()
                - omitted.to_string().len();
            if used + size <= limit {
                out["children"].as_array_mut().unwrap().push(child);
                omitted -= 1;
                used += size
            }
        }
        out["omitted"] = json!(omitted);
        Ok(out)
    }
    fn change(&self, t: &Task, op: &str, k: &str, prev: &V, extra: V) -> Result<V> {
        let body = merge(json!({"op":op,"target":k}), extra);
        let when = prev["when"]
            .as_str()
            .map(str::to_owned)
            .unwrap_or_else(|| stamp(t.now));
        annotation(
            &self.v.scope,
            &digest(&json!(["workpoint/1", t.token()?, op])),
            "library",
            "workpoint",
            title(op),
            string(&self.event)?,
            &when,
            &body,
            &prev["id"],
        )
    }
    fn edit(&mut self, t: &Task) -> Result<Vec<V>> {
        let a = t.args;
        let action = t.action;
        if action == "pin_work" {
            let k = target(a);
            check(self.goals.contains(k), "work_target")?;
            check(a["previous"] == self.r.pin["id"], "work_version")?;
            let old = get(&self.r.briefs, k);
            let mut version = old["id"].clone();
            let mut c = vec![];
            if let Some(d) = a.get("brief") {
                brief(d)?;
                check(self.b.branches[k], "plan_parent")?;
                self.validate(k, &d["needs"])?;
                let basis = self.basis(k, &d["needs"]);
                if old["brief"] != *d || old["basis"] != basis {
                    let edit = self.change(t, "brief", k, old, json!({"brief":d,"basis":basis}))?;
                    version = edit["note"]["id"].clone();
                    c.push(edit)
                }
            }
            check(!version.is_null(), "work_brief")?;
            check(!c.is_empty() || self.current != k, "work_unchanged")?;
            c.push(self.change(t, "pin", k, &self.r.pin, json!({"brief":version}))?);
            return Ok(c);
        }
        if action == "unpin_work" {
            check(
                !self.r.pin.is_null() && self.r.pin["id"] == a["pin"],
                "work_version",
            )?;
            return Ok(vec![json!({"op":"withdraw","target":a["pin"]})]);
        }
        if action == "dispatch_work" {
            let k = self.current.as_str().ok_or("work_version")?.to_owned();
            check(a["pin"] == self.r.pin["id"], "work_version")?;
            self.inspect(&k)?;
            let state = &self.states[&k];
            check(rows(&state["gaps"]).is_empty(), "work_blocked")?;
            allocation(a, &state["brief"]["candidates"])?;
            let prior = self.r.latest(&k);
            check(a["previous"] == prior["id"], "work_version")?;
            let spec = &self.items[&k]["settings"]["check"];
            return Ok(vec![self.change(t,"job",&k,&V::Null,json!({"brief":state["version"],"person":a["person"],"minutes":a["minutes"],"number":prior["number"].as_u64().unwrap_or(0)+1,"conditions":state["conditions"],"sample":spec.get("sha256").is_some()}))?]);
        }
        let jid = val(&a["job"]);
        let j = self.r.jobs.get(jid).ok_or("work_job")?.clone();
        let k = target(&j);
        self.inspect(k)?;
        let state = &self.states[k];
        let reply = get(&self.r.returns, jid);
        if action == "cancel_work" {
            check(
                self.r.latest(k)["id"] == jid
                    && reply.is_null()
                    && !self.r.cancelled.contains_key(jid)
                    && label(&a["reason"], 160),
                "work_job",
            )?;
            return Ok(vec![self.change(
                t,
                "cancel",
                k,
                &V::Null,
                json!({"job":jid,"reason":a["reason"]}),
            )?]);
        }
        let current = self.r.current_job(&j, state);
        if action == "return_work" {
            check(j["person"] == a["person"] && reply.is_null(), "work_return")?;
            let report = &a["report"];
            returned(report)?;
            check(
                report.get("sha256").is_some()
                    == (j["sample"] == true && report["state"] == "submitted"),
                "work_sample",
            )?;
            return Ok(vec![self.change(
                t,
                "return",
                k,
                &V::Null,
                json!({"job":jid,"report":report,"current":current}),
            )?]);
        }
        check(
            !reply.is_null()
                && a["reply"] == reply["id"]
                && reply["current"] == true
                && current
                && reply["report"]["state"] == "submitted",
            "work_late",
        )?;
        let item = &self.items[k];
        check(!item["settings"]["check"].is_null(), "work_check")?;
        let actual = planner::report(&a["result"])?;
        let report = &reply["report"];
        check(
            norm(&actual["reviewer"]) != norm(&j["person"])
                && norm(&actual["source"]) != norm(&report["source"]),
            "plan_independent",
        )?;
        check(actual["sha256"] == report["sha256"], "work_sample")?;
        let args = json!({"target":k,"version":item["version"],"previous":a["previous"],"token":t.token()?,"result":actual});
        let Outcome::Write(mut ops) = planner::run(&Task {
            action: "assess_plan",
            args: &args,
            ..*t
        })?
        else {
            return Err("work_check");
        };
        let link = self.change(
            t,
            "review",
            k,
            &V::Null,
            json!({"job":jid,"report":ops[0]["note"]["id"]}),
        )?;
        ops.push(link);
        Ok(ops)
    }
}

pub(crate) fn run(t: &Task) -> Result<Outcome> {
    let a = t.args;
    match t.action {
        "work_tree" => t.fields(&[], &["event", "target"])?,
        "resume_work" => t.fields(&["event"], &["pin", "max_bytes"])?,
        "read_order" => t.fields(&["event", "job"], &["max_bytes"])?,
        "pin_work" => t.fields(&["event", "token", "target", "previous"], &["brief"])?,
        "unpin_work" => t.fields(&["event", "token", "pin"], &[])?,
        "dispatch_work" => t.fields(
            &["event", "token", "pin", "previous", "person", "minutes"],
            &[],
        )?,
        "cancel_work" => t.fields(&["event", "token", "job", "reason"], &[])?,
        "return_work" => t.fields(&["event", "token", "job", "person", "report"], &[])?,
        "review_work" => t.fields(
            &["event", "token", "job", "reply", "previous", "result"],
            &[],
        )?,
        _ => return Err("action"),
    }
    check(t.has("library"), "unavailable")?;
    let v = t.view;
    let b = Board::new(v, zone())?;
    if t.action != "work_tree" {
        let mut tree = Tree::new(v, b, &a["event"], t.now)?;
        return if matches!(t.action, "read_order" | "resume_work") {
            Ok(Outcome::Read(tree.packet(a, t.action == "read_order")?))
        } else {
            Ok(Outcome::Write(tree.edit(t)?))
        };
    }
    let events = menu(v, &b)?;
    let mut event = a["event"].clone();
    if a.get("event").is_none() {
        check(a.get("target").is_none(), "work_event")?;
        let pins = events
            .iter()
            .filter(|x| !x["pin"].is_null())
            .collect::<Vec<_>>();
        if pins.len() == 1 {
            event = pins[0]["event"].clone()
        } else if events.len() == 1 {
            event = events[0]["event"].clone()
        }
    } else {
        check(text(&event, 96), "work_event")?
    }
    let mut out = json!({"head":v.head,"today":t.now.with_timezone(&zone()).date_naive().to_string(),"events":events,"event":event,"pin":null,"active":null,"detail":null,"items":[],"sources":[],"episodes":[]});
    if !event.is_null() {
        let mut tree = Tree::new(v, b, &event, t.now)?;
        let key = a.get("target").unwrap_or(&tree.current).clone();
        if a.get("target").is_some() {
            check(tree.goals.contains(val(&key)), "work_target")?
        }
        out["pin"] = tree.r.pin["id"].clone();
        out["active"] = tree.current.clone();
        out["items"] = json!(tree.milestones(None)?);
        if let Some(k) = key.as_str() {
            out["detail"] = tree.context(k, true)?
        }
        let mut cards = vec![];
        for row in &tree.book.rows {
            if let Some(links) = tree.book.cards.get(row.id()) {
                let title = tree
                    .book
                    .sources
                    .get(id(&links["result"]))
                    .map_or("尚未登记初测", |r| val(&r.note["title"]));
                cards.push(json!({"id":row.id(),"title":title}))
            }
        }
        out["episodes"] = json!(cards);
        out["sources"] = json!(
            v.rows
                .iter()
                .filter(|r| r.note["event"] == event
                    && tree.b.ready.contains(r.id())
                    && tree.b.sources.contains_key(r.id()))
                .map(|r| json!({"id":r.id(),"title":r.note["title"],"role":role(r)}))
                .collect::<Vec<_>>()
        );
    }
    Ok(Outcome::Read(out))
}

/// 功能名：读取当前工作落点。适用条件：工作通道已启用。
/// 子功能：复用工作树的说明、缺口、下一步和等待条件。不适用条件：不自动认领或继续任务。
pub(crate) fn turn<'a>(
    v: &'a View,
    b: Board<'a>,
    event: &V,
    now: Time,
) -> Result<(String, Option<V>)> {
    let mut tree = Tree::new(v, b, event, now)?;
    if tree.current.is_null() {
        return Ok((
            if tree.r.pin.is_null() {
                "unbound"
            } else {
                "blocked"
            }
            .into(),
            None,
        ));
    }
    let target = string(&tree.current)?.to_owned();
    let mut info = pick(
        &tree.context(&target, false)?,
        &["status", "gaps", "next", "wait", "version"],
    );
    info["pin"] = tree.r.pin["id"].clone();
    Ok((target, Some(info)))
}
