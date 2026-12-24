//! 工作记忆。固定位置、分工和独立验收分开保存，预览只取精确绑定允许交付的字段。
use super::*;
fn work_text(k: &str) -> &'static str {
    words("working", "labels", k)
}
fn result(k: &str) -> &'static str {
    words("plan", "outcomes", k)
}
fn matched(v: &V) -> bool {
    member(&DATA["working"]["positive"], s(v))
}
fn bucket(r: &V) -> &str {
    let j = &r["assignment"];
    if j.is_null() {
        ""
    } else if j["status"] == "assigned" {
        "active"
    } else if matched(&j["assessment"]) {
        "checked"
    } else if matches!(s(&j["status"]), "submitted" | "reviewed" | "blocked") {
        "follow"
    } else {
        "past"
    }
}
fn line(k: &str, i: usize, name: &str) -> String {
    format!("{k}-{i}-{name}")
}
fn summary(task: &V) -> String {
    let job = &task["assignment"];
    [
        task["day"].as_str().unwrap_or(tr("planDate")),
        s(&task["time"]),
        s(&task["owner"]),
        work_text(s(&job["status"])),
        s(&job["person"]),
    ]
    .into_iter()
    .filter(|v| !v.is_empty())
    .collect::<Vec<_>>()
    .join("  ·  ")
}
fn work_row(ui: &mut Ui, app: &Studio, x: &V, r: &V) -> bool {
    let t = app.t;
    let chosen = x["detail"]["task"]["id"] == r["id"];
    let pinned = x["active"] == r["id"];
    let (rect, rx) = ui.allocate_exact_size(vec2(ui.available_width(), 57.), Sense::click());
    let p = ui.painter();
    if rx.hovered() || chosen {
        p.rect_filled(rect, 10, t.tint);
    }
    let origin = rect.left_center() + vec2(11., -11.);
    let icon = if pinned {
        "pin"
    } else if r["group"] == "done" {
        "check"
    } else if r["saved"] == true {
        "paper"
    } else {
        "target"
    };
    let color = if pinned || chosen { t.pine } else { t.muted };
    app.a.icon(p, icon, origin + vec2(6., 10.), 15., color);
    cut(
        p,
        origin + vec2(24., 0.),
        rect.width() - 42.,
        title(r),
        bold(15.),
        if chosen { t.pine } else { t.ink },
    );
    cut(
        p,
        origin + vec2(24., 22.),
        rect.width() - 42.,
        &summary(r),
        regular(12.4),
        t.muted,
    );
    rx.on_hover_text(format!("{}\n{}\n{}", title(r), summary(r), s(&r["id"])))
        .on_hover_cursor(CursorIcon::PointingHand)
        .clicked()
}
const NEED: &[&str] = &["role", "id"];
const WHO: &[&str] = &["kind", "name", "skill"];
impl Fields {
    pub(super) fn pin_brief(&self, x: &V) -> V {
        let brief = json!({"purpose":self.get("purpose").trim(),"next":self.get("next").trim(),"wait":self.optional("wait"),
        "needs":self.list_values("need",NEED),"candidates":self.list_values("who",WHO)});
        json!({"action":"pin_work","event":x["event"],"target":x["detail"]["task"]["id"],"previous":x["pin"],"brief":brief})
    }
    pub(super) fn job_return(&self, x: &V, job: &V) -> V {
        let mut report = json!({"state":self.get("delivery"),"summary":self.get("summary").trim(),"source":self.get("returned-source").trim()});
        if job["sample"] == true && report["state"] == "submitted" {
            report["sha256"] = json!(self.get("returned-file"))
        }
        json!({"action":"return_work","event":x["event"],"job":job["id"],"person":job["person"],"report":report})
    }
    pub(super) fn job_review(&self, x: &V, job: &V, row: &V) -> Result<V> {
        let result = self.report_plan(row["settings"]["check"]["sha256"].is_string())?;
        Ok(
            json!({"action":"review_work","event":x["event"],"job":job["id"],"reply":job["reply"],"previous":row["review_id"],"result":result}),
        )
    }
    fn work_lines(&mut self, ui: &mut Ui, t: Paint, x: &V, need: bool) {
        let (k, group, keys, add, label, init) = if need {
            ("need", "needs", NEED, "workAddNeed", "workNeed", "fact")
        } else {
            ("who", "roles", WHO, "workAddWho", "workPeople", "person")
        };
        let opts = DATA["job"][group]
            .as_object()
            .unwrap()
            .iter()
            .map(|(k, v)| (k.as_str(), s(v)))
            .collect::<Vec<_>>();
        ui.horizontal_wrapped(|ui| {
            heading(ui, t, tr(label));
            if self.count(k) < 8 && ui.button(tr(add)).clicked() {
                self.line_add(k, keys, init)
            }
        });
        if need {
            caption(ui, t, tr("workNeedHint"))
        }
        let mut drop = None;
        for i in 0..self.count(k) as usize {
            ui.push_id((k, i), |ui| {
                panel(ui, t, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        ui.label((i + 1).to_string());
                        if self.options(ui, &line(k, i, keys[0]), &opts, tr("kind")) && need {
                            self.set(&line(k, i, "id"), "")
                        }
                        if ui.small_button(tr("removeOne")).clicked() {
                            drop = Some(i)
                        }
                    });
                    if need {
                        let role = self.line_value(k, i, "role");
                        let sources: Vec<_> = match role {
                            "trial" | "repeat" => items(&x["episodes"]).iter().collect(),
                            "fact" | "rule" => items(&x["sources"])
                                .iter()
                                .filter(|r| r["role"] == role)
                                .collect(),
                            _ => items(&x["items"])
                                .iter()
                                .filter(|r| {
                                    r["kind"] == "goal"
                                        && r["id"] != x["detail"]["task"]["id"]
                                        && r["assessment"] != "unset"
                                        && (role != "sample" || r["sample"] == true)
                                })
                                .collect(),
                        };
                        let key = line(k, i, "id");
                        if !self.get(&key).is_empty()
                            && !sources.iter().any(|r| r["id"] == self.get(&key))
                        {
                            ui.colored_label(t.accent("contacts"), tr("workLost"));
                        }
                        choose_record(ui, &key, self.val(&key), &sources, true);
                        if sources.is_empty() {
                            caption(ui, t, tr("noItems"))
                        }
                    } else {
                        self.input(ui, &line(k, i, "name"), tr("workPerson"), tr("workPerson"));
                        if self.unique(
                            ui,
                            &line(k, i, "owner"),
                            items(&x["items"]).iter().map(|v| s(&v["owner"])),
                            tr("workOwner"),
                        ) {
                            self.set(
                                &line(k, i, "name"),
                                self.line_value(k, i, "owner").to_owned(),
                            )
                        }
                        self.input(ui, &line(k, i, "skill"), tr("workSkill"), tr("workSkill"));
                    }
                });
            });
        }
        if let Some(i) = drop {
            self.line_remove(k, keys, i)
        }
    }
}
impl Board {
    fn pick_work(&mut self, k: &str) {
        self.target = k.into();
        self.work_editor("", "");
        self.form.set("children", "0");
    }
    fn work_editor(&mut self, panel: &str, key: &str) {
        self.form.set("panel", panel);
        self.form.set("job", key);
        self.form.set("delivery", "submitted");
        for k in [
            "reason",
            "actual",
            "actual-unit",
            "actual-file",
            "reviewer",
            "source",
            "summary",
            "returned-source",
            "returned-file",
            "minutes",
        ] {
            self.form.set(k, "")
        }
        self.generation += 1;
        self.error = None;
        self.output = V::Null
    }
    pub(super) fn start_brief(&mut self, x: &V, demo: bool) {
        self.work_editor("brief", "");
        let w = &x["detail"];
        let brief = if w["brief"].is_null() && demo && w["task"]["id"] == "book-proof" {
            &DATA["job"]["bookExample"]
        } else {
            &w["brief"]
        };
        self.form.load(brief, &["purpose", "next", "wait"]);
        self.form.list_load("need", &brief["needs"], NEED);
        self.form.list_load("who", &brief["candidates"], WHO)
    }
    pub(super) fn work_data(&mut self, desk: &Reader) -> Result<Arc<V>> {
        let mut q = json!({"action":"work_tree"});
        if !self.form.checked("started") {
            let event = self.incoming["event"]
                .as_str()
                .or_else(|| desk.card(&self.target).and_then(|r| r["event"].as_str()))
                .unwrap_or_default();
            self.form.set("event", event);
            self.form.toggle("started", true)
        }
        let event = self.form.get("event");
        if !event.is_empty() {
            q["event"] = json!(event);
            if !self.target.is_empty() {
                q["target"] = json!(self.target)
            }
        }
        let x = match self.work(desk, q.clone()) {
            Err("work_target") if q.get("target").is_some() => {
                self.target.clear();
                q.as_object_mut().unwrap().remove("target");
                self.work(desk, q)?
            }
            result => result?,
        };
        if !self.form.checked("all") {
            self.form.set("event", s(&x["event"]))
        }
        Ok(x)
    }
    pub(super) fn working(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let x = self.work_data(&app.desk)?;
        if self.mode.is_empty() {
            self.mode = "tree".into()
        }
        if !self.form.get("panel").is_empty() {
            return self.work_form(app, ui, &x);
        }
        let mut example = false;
        let mut change = false;
        ui.horizontal_wrapped(|ui| {
            let mut opts = vec![("", tr("planAll"))];
            opts.extend(
                items(&x["events"])
                    .iter()
                    .map(|e| (s(&e["event"]), s(&e["event"]))),
            );
            change = self.form.options(ui, "event", &opts, tr("planAll"));
            if main_btn(ui, t, tr("workNew")).clicked() {
                self.send(
                    "planner",
                    json!({"event":self.form.get("event"),"new":true}),
                )
            }
            if ui.button(tr("planner")).clicked() {
                self.send(
                    "planner",
                    json!({"event":self.form.get("event"),"tree":true}),
                )
            }
            if app.desk.state["planner_example"] == true {
                example = ui.button(tr("examples")).clicked()
            }
        });
        if change {
            self.form.toggle("all", self.form.get("event").is_empty());
            self.filter.clear();
            self.pick_work("");
            return Ok(());
        }
        if example {
            self.example(app, "planner_example")?;
            self.pick_work("book-proof");
            return Ok(());
        }
        if self.form.get("event").is_empty() {
            ui.add_space(12.);
            panel(ui, t, |ui| {
                heading(ui, t, tr("workEmpty"));
                caption(ui, t, tr("workEmptyHint"));
                ui.add_space(13.);
                for e in items(&x["events"]) {
                    let event = s(&e["event"]);
                    let (r, rx) =
                        ui.allocate_exact_size(vec2(ui.available_width(), 57.), Sense::click());
                    let p = ui.painter();
                    if rx.hovered() {
                        p.rect_filled(r, 9, t.tint);
                    }
                    app.a.icon(
                        p,
                        if e["pin"].is_string() {
                            "pin"
                        } else {
                            "working"
                        },
                        r.left_center() + vec2(20., 0.),
                        18.,
                        t.pine,
                    );
                    cut(
                        p,
                        r.left_center() + vec2(40., -10.),
                        r.width() - 76.,
                        event,
                        bold(16.),
                        t.ink,
                    );
                    let hint = if e["pin"].is_null() {
                        format!("{} {}", e["count"], tr("pieces"))
                    } else {
                        e["title"].as_str().unwrap_or(tr("workLost")).to_string()
                    };
                    cut(
                        p,
                        r.left_center() + vec2(40., 12.),
                        r.width() - 76.,
                        &hint,
                        regular(13.),
                        t.muted,
                    );
                    app.a
                        .icon(p, "right", r.right_center() - vec2(18., 0.), 16., t.muted);
                    if rx.on_hover_cursor(CursorIcon::PointingHand).clicked() {
                        self.form.set("event", event);
                        self.form.toggle("all", false);
                        self.pick_work("")
                    }
                }
            });
            return Ok(());
        }
        let near = items(&x["items"])
            .iter()
            .filter(|r| r["group"] == "near")
            .count();
        let done = items(&x["items"])
            .iter()
            .filter(|r| r["group"] == "done")
            .count();
        caption(
            ui,
            t,
            &format!(
                "{}  ·  {}    {}  {}    {}  {}",
                s(&x["today"]),
                tr("workScope"),
                words("working", "groups", "near"),
                near,
                tr("planDone"),
                done
            ),
        );
        ui.add_space(10.);
        if ui.available_width() > 830. {
            let left = (ui.available_width() * 0.35).max(310.);
            let mut response = Ok(());
            ui.horizontal_top(|ui| {
                ui.allocate_ui(vec2(left, 0.), |ui| self.work_index(app, ui, &x));
                ui.add_space(5.);
                ui.vertical(|ui| response = self.work_detail(app, ui, &x));
            });
            response
        } else {
            if !x["detail"].is_null() {
                if ui.button(tr("workList")).clicked() {
                    self.form.toggle("index", !self.form.checked("index"))
                }
                if self.form.checked("index") {
                    self.work_index(app, ui, &x)
                }
                self.work_detail(app, ui, &x)
            } else {
                self.work_detail(app, ui, &x)?;
                self.work_index(app, ui, &x);
                Ok(())
            }
        }
    }
    fn work_index(&mut self, app: &Studio, ui: &mut Ui, x: &V) {
        let t = app.t;
        panel(ui, t, |ui| {
            ui.label(RichText::new(tr("workList")).font(bold(16.5)));
            if field(ui, "term", &mut self.filter, tr("workFind")).changed() {
                self.form.set("tree-start", "0")
            }
            tags(
                ui,
                &mut self.mode,
                &[
                    ("tree", tr("workTree")),
                    ("agenda", tr("workAgenda")),
                    ("jobs", tr("workJobs")),
                ],
            );
            let term = self.filter.trim().to_lowercase();
            let all = items(&x["items"]);
            let eligible = all
                .iter()
                .filter(|r| {
                    term.is_empty()
                        || [
                            title(r),
                            s(&r["owner"]),
                            s(&r["id"]),
                            s(&r["assignment"]["person"]),
                        ]
                        .iter()
                        .any(|k| k.to_lowercase().contains(&term))
                })
                .collect::<Vec<_>>();
            let mut select = None;
            if self.mode == "tree" {
                let parents = all
                    .iter()
                    .map(|r| (s(&r["id"]), s(&r["parent"])))
                    .collect::<BTreeMap<_, _>>();
                let mut visible = BTreeSet::new();
                for &r in &eligible {
                    let mut at = s(&r["id"]);
                    while !at.is_empty() && visible.insert(at) {
                        at = parents.get(at).copied().unwrap_or("")
                    }
                }
                let mut branches = BTreeMap::<_, Vec<_>>::new();
                for r in all.iter().filter(|r| visible.contains(s(&r["id"]))) {
                    let parent = s(&r["parent"]);
                    branches
                        .entry(if parents.contains_key(parent) {
                            parent
                        } else {
                            ""
                        })
                        .or_default()
                        .push(r)
                }
                let mut pending = branches
                    .remove("")
                    .unwrap_or_default()
                    .into_iter()
                    .rev()
                    .map(|r| (r, 0))
                    .collect::<Vec<_>>();
                let mut ordered = Vec::new();
                while let Some((r, depth)) = pending.pop() {
                    let k = s(&r["id"]);
                    let folded = term.is_empty() && self.form.checked(&format!("fold:{k}"));
                    let children = branches.get(k);
                    ordered.push((r, depth, children.is_some(), folded));
                    if let Some(children) = children
                        && !folded
                    {
                        pending.extend(children.iter().rev().map(|&r| (r, depth + 1)))
                    }
                }
                for &(r, depth, has, fold) in self.form.batch(ui, t, "tree-start", &ordered, 32) {
                    ui.horizontal(|ui| {
                        ui.add_space(depth.min(6) as f32 * 13.);
                        if has
                            && ui
                                .small_button(if fold { "＋" } else { "−" })
                                .on_hover_text(tr(if fold { "expand" } else { "collapse" }))
                                .clicked()
                        {
                            self.form.toggle(&format!("fold:{}", s(&r["id"])), !fold)
                        }
                        if work_row(ui, app, x, r) {
                            select = Some(s(&r["id"]))
                        }
                    });
                }
                if ordered.is_empty() {
                    caption(ui, t, tr("noMatches"))
                }
            } else {
                let tracking = self.mode == "jobs";
                let groups = if tracking {
                    [
                        ("follow", tr("workFollow")),
                        ("active", tr("workAwait")),
                        ("checked", tr("workChecked")),
                        ("past", tr("workPast")),
                    ]
                } else {
                    ["near", "later", "undated", "done"].map(|k| (k, words("working", "groups", k)))
                };
                let mut empty = true;
                for (group, name) in groups {
                    let entries = eligible
                        .iter()
                        .copied()
                        .filter(|r| {
                            if tracking {
                                bucket(r) == group
                            } else {
                                r["group"] == group
                            }
                        })
                        .collect::<Vec<_>>();
                    if entries.is_empty() {
                        continue;
                    }
                    empty = false;
                    CollapsingHeader::new(format!("{name}   {}", entries.len()))
                        .id_salt(group)
                        .default_open(true)
                        .show(ui, |ui| {
                            for &r in self.form.batch(ui, t, group, &entries, 24) {
                                if work_row(ui, app, x, r) {
                                    select = Some(s(&r["id"]))
                                }
                            }
                        });
                }
                if empty {
                    caption(ui, t, tr(if tracking { "workNone" } else { "noMatches" }))
                }
            }
            if let Some(k) = select {
                self.pick_work(k);
                self.form.toggle("index", false)
            }
        });
    }

    fn work_detail(&mut self, app: &mut Studio, ui: &mut Ui, x: &V) -> Result<()> {
        let t = app.t;
        let w = &x["detail"];
        let task = &w["task"];
        let k = s(&task["id"]);
        let active = task["id"] == x["active"] && !k.is_empty();
        let pin = x["pin"].is_string();
        let mut change = None;
        let brief = &w["brief"];
        panel(ui, t, |ui| {
            if w.is_null() {
                heading(ui, t, tr(if pin { "workUnknown" } else { "workPick" }));
                caption(ui, t, tr("workEmptyHint"))
            } else {
                ui.horizontal_wrapped(|ui| {
                    for r in items(&w["path"]) {
                        if ui.link(title(r)).clicked() {
                            self.pick_work(s(&r["id"]))
                        }
                        caption(ui, t, " / ")
                    }
                    ui.colored_label(t.pine, tr(if active { "workPinned" } else { "workPath" }));
                    if !active && x["active"].is_string() && ui.button(tr("workPinned")).clicked() {
                        self.pick_work(s(&x["active"]))
                    }
                });
                ui.label(RichText::new(title(task)).font(song(22.)).color(t.ink));
                caption(
                    ui,
                    t,
                    &format!("{}  ·  {}", summary(task), result(s(&task["assessment"]))),
                );
                if !brief.is_null() {
                    if w["purpose_state"] == "withheld" {
                        ui.colored_label(t.accent("contacts"), tr("workWithheld"));
                    } else if let Some(v) = brief.get("purpose").or_else(|| brief.get("why")) {
                        ui.label(format!(
                            "{}  ·  {}",
                            tr(if brief["purpose"].is_string() {
                                "workPurpose"
                            } else {
                                "workOld"
                            }),
                            s(v)
                        ));
                    }
                }
                let gaps = items(&w["gaps"]);
                let col = if gaps.is_empty() {
                    t.pine
                } else {
                    t.accent("contacts")
                };
                ui.label(
                    RichText::new(work_text(s(&w["status"])))
                        .font(bold(17.))
                        .color(col),
                );
                if !gaps.is_empty() {
                    ui.colored_label(
                        col,
                        gaps.iter()
                            .map(|g| words("working", "gaps", s(g)))
                            .collect::<Vec<_>>()
                            .join(" · "),
                    );
                }
                if !["need", "parent", "changed"]
                    .into_iter()
                    .any(|k| member(&w["gaps"], k))
                {
                    if let Some(next) = brief["next"].as_str() {
                        record_text(ui, t, &format!("{}  ·  {next}", tr("workNext")), 16.)
                    }
                    if let Some(wait) = brief["wait"].as_str() {
                        ui.label(format!("{}  ·  {wait}", tr("workWait")));
                    }
                }
                if w["status"] == "submitted" && task["assessment"] == "unset" {
                    caption(ui, t, tr("workNoCheck"))
                }
                if let Some(j) = items(&w["jobs"]).first() {
                    ui.label(format!(
                        "{}  {}  ·  {}  {}  {}",
                        tr("workJob"),
                        j["number"],
                        s(&j["person"]),
                        work_text(s(&j["status"])),
                        result(s(&j["assessment"]))
                    ));
                    caption(ui, t, tr("workNote"))
                }
                ui.horizontal_wrapped(|ui|{
                    if main_btn(ui,t,tr(if brief.is_null(){"workBrief"}else{"workRevise"})).clicked(){self.start_brief(x,app.desk.state["demo"]==true)}
                    if !active&&brief.is_object()&&ui.button(tr("workSwitch")).clicked(){change=Some(json!({"action":"pin_work","event":x["event"],"target":task["id"],"previous":x["pin"]}))}
                    if ui.button(tr("workEdit")).clicked(){self.jump("planner",k)}
                    if ui.button(tr("workChild")).clicked(){self.send("planner",json!({"event":x["event"],"new":true,"parent":task["id"]}))}
                    if ui.button(tr("confirmRead")).clicked(){self.read(k)}
                });
            }
            if pin && (active || w.is_null()) {
                ui.horizontal_wrapped(|ui| {
                    if active && ui.button(tr("workRead")).clicked() {
                        self.work_editor("resume", "")
                    }
                    if ui.button(tr("workUnpin")).clicked() {
                        let q = json!({"action":"unpin_work","event":x["event"],"pin":x["pin"]});
                        if self.confirm_input(&q, tr("workUnpinHint")) {
                            change = Some(q)
                        }
                    }
                });
                self.confirm_hint(ui, t)
            }
        });
        if let Some(q) = change {
            self.commit(app, q)?;
            self.pick_work("");
            return Ok(());
        }
        if w.is_null() {
            return Ok(());
        }
        if !brief.is_null() {
            let needs = items(&w["needs"]);
            heading(
                ui,
                t,
                &format!(
                    "{}   {} / {}",
                    tr("workNeed"),
                    needs.iter().filter(|r| r["state"] == "met").count(),
                    needs.len()
                ),
            );
            if needs.is_empty() {
                caption(ui, t, tr("workNoNeed"))
            }
            for n in needs {
                ui.horizontal_wrapped(|ui| {
                    let role = s(&n["role"]);
                    let id = s(&n["id"]);
                    ui.label(words("job", "needs", role));
                    let state = if let Some(reason) = n["reason"].as_str() {
                        words("working", "reasons", reason)
                    } else {
                        words("working", "statuses", s(&n["state"]))
                    };
                    ui.colored_label(
                        if n["state"] == "met" {
                            t.pine
                        } else {
                            t.accent("contacts")
                        },
                        state,
                    );
                    if id.is_empty() {
                        caption(ui, t, tr("workLost"))
                    } else if ui.link(title(n)).on_hover_text(id).clicked() {
                        match role {
                            "repeat" | "trial" => {
                                self.outgoing = json!({"event":x["event"]});
                                self.jump("episodes", id)
                            }
                            "measure" | "sample" => self.pick_work(id),
                            _ => self.read(id),
                        }
                    }
                });
            }
            if app.desk.state["episodes"] == true && ui.button(tr("episodes")).clicked() {
                self.send("episodes", json!({"event":x["event"]}))
            }
        }
        let children = items(&x["items"])
            .iter()
            .filter(|r| r["parent"] == k)
            .collect::<Vec<_>>();
        if !children.is_empty() {
            heading(
                ui,
                t,
                &format!("{}   {}", tr("workChildren"), children.len()),
            );
            caption(
                ui,
                t,
                &format!(
                    "{} {}  ·  {} {}",
                    tr("planDone"),
                    children.iter().filter(|r| r["group"] == "done").count(),
                    tr("workResult"),
                    children
                        .iter()
                        .filter(|r| matched(&r["assessment"]))
                        .count()
                ),
            );
            for &r in self.form.batch(ui, t, "children", &children, 12) {
                if work_row(ui, app, x, r) {
                    self.pick_work(s(&r["id"]))
                }
            }
        }
        if brief.is_object() {
            heading(ui, t, tr("workPeople"));
            caption(ui, t, tr("workLocal"));
            let jobs = items(&w["jobs"]);
            if let Some(j) = jobs.first() {
                self.job_line(ui, t, w, j, true)
            }
            for c in items(&brief["candidates"]) {
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(s(&c["name"])).font(bold(15.)));
                    caption(ui, t, words("job", "roles", s(&c["kind"])));
                    ui.label(s(&c["skill"]));
                    if active
                        && items(&w["gaps"]).is_empty()
                        && ui
                            .button(tr(if jobs.is_empty() {
                                "workAssign"
                            } else {
                                "workAgain"
                            }))
                            .clicked()
                    {
                        self.work_editor("dispatch", s(&c["name"]))
                    }
                });
            }
            if ui.button(tr("workAddWho")).clicked() {
                self.start_brief(x, app.desk.state["demo"] == true)
            }
            if jobs.len() > 1 {
                ui.collapsing(
                    format!("{}   {}", tr("workHistory"), jobs.len() - 1),
                    |ui| {
                        for j in self.form.batch(ui, t, "past-jobs", &jobs[1..], 12) {
                            self.job_line(ui, t, w, j, false)
                        }
                    },
                );
            }
        }
        Ok(())
    }
    fn job_line(&mut self, ui: &mut Ui, t: Paint, w: &V, j: &V, first: bool) {
        ui.add_space(5.);
        panel(ui, t, |ui| {
            let state = s(&j["status"]);
            let key = s(&j["id"]);
            ui.label(
                RichText::new(format!(
                    "{} {}   ·   {}   ·   {}  {}",
                    tr("workJob"),
                    j["number"],
                    s(&j["person"]),
                    work_text(state),
                    result(s(&j["assessment"]))
                ))
                .font(bold(15.)),
            );
            caption(
                ui,
                t,
                &format!(
                    "{}   ·   {} {}",
                    datetime(&j["issued"]),
                    j["minutes"],
                    tr("minutes")
                ),
            );
            if let Some(cancel) = j["cancelled"].as_str() {
                ui.label(format!("{}  ·  {cancel}", tr("workReason")));
            }
            if !j["report"].is_null() {
                let r = &j["report"];
                ui.label(format!(
                    "{}  ·  {}",
                    tr(if r["state"] == "blocked" {
                        "workBlock"
                    } else {
                        "workReturn"
                    }),
                    s(&r["summary"])
                ));
                caption(
                    ui,
                    t,
                    &format!("{}  ·  {}", s(&r["source"]), datetime(&j["returned"])),
                );
            }
            ui.horizontal_wrapped(|ui| {
                if state == "assigned" && ui.button(tr("workOrder")).clicked() {
                    self.work_editor("order", key)
                }
                if j["report"].is_null() {
                    if j["cancelled"].is_null() && first && ui.button(tr("workCancel")).clicked() {
                        self.work_editor("cancel", key)
                    }
                    if ui
                        .button(tr(if matches!(state, "replaced" | "cancelled") {
                            "workLate"
                        } else {
                            "workCollect"
                        }))
                        .clicked()
                    {
                        self.work_editor("return", key)
                    }
                }
                if w["task"]["assessment"] != "unset"
                    && items(&w["gaps"]).is_empty()
                    && matches!(state, "submitted" | "reviewed")
                    && ui
                        .button(tr(if state == "reviewed" {
                            "workRecheck"
                        } else {
                            "workCheck"
                        }))
                        .clicked()
                {
                    self.work_editor("review", key)
                }
            });
        });
    }
    fn work_form(&mut self, app: &mut Studio, ui: &mut Ui, x: &V) -> Result<()> {
        let t = app.t;
        let w = &x["detail"];
        let task = &w["task"];
        if ui.button(tr("back")).clicked() {
            self.work_editor("", "");
            return Ok(());
        }
        let op = self.form.get("panel").to_owned();
        let k = self.form.get("job").to_owned();
        let job = by_id(&w["jobs"], &k).unwrap_or(&V::Null);
        let section = match op.as_str() {
            "brief" => "workBrief",
            "dispatch" => "workAssign",
            "return" => "workCollect",
            "cancel" => "workCancel",
            "review" => "workCheck",
            "order" => "workOrderTitle",
            _ => "workReadTitle",
        };
        heading(ui, t, tr(section));
        ui.label(RichText::new(title(task)).font(song(22.)));
        caption(ui, t, &format!("{}  ·  {}", s(&x["event"]), summary(task)));
        if !job.is_null() {
            ui.label(format!(
                "{} {}  ·  {}",
                tr("workJob"),
                job["number"],
                s(&job["person"])
            ));
        }
        ui.add_space(7.);
        let mut submit = None;
        match op.as_str() {
            "brief" => {
                if let Some(old) = w["brief"]["why"].as_str() {
                    ui.label(format!("{}   ·   {old}", tr("workOld")));
                    caption(ui, t, tr("workWithheld"))
                }
                if member(&w["gaps"], "changed") {
                    ui.colored_label(t.accent("contacts"), words("working", "gaps", "changed"));
                }
                for (key, name) in [
                    ("purpose", "workPurpose"),
                    ("next", "workNext"),
                    ("wait", "workWait"),
                ] {
                    self.form
                        .input(ui, key, tr(name), tr(&format!("{name}Hint")));
                }
                self.form.work_lines(ui, t, x, true);
                self.form.work_lines(ui, t, x, false);
                ui.add_space(12.);
                caption(ui, t, tr("workBriefHint"));
                if main_btn(ui, t, tr("workBriefSave")).clicked() {
                    submit = Some(self.form.pin_brief(x))
                }
            }
            "dispatch" => {
                let prev = &w["jobs"][0];
                ui.label(format!("{}  ·  {k}", tr("workPerson")));
                record_text(ui, t, s(&w["brief"]["next"]), 17.);
                self.form.input(ui, "minutes", tr("workCost"), "1 – 1440");
                if !prev.is_null() {
                    ui.colored_label(t.accent("contacts"), tr("workReplace"));
                }
                if task["assessment"] == "unset" {
                    caption(ui, t, tr("workNoCheck"))
                }
                caption(ui, t, tr("workLocal"));
                if main_btn(ui, t, tr("workAssign")).clicked() {
                    let n = self
                        .form
                        .get("minutes")
                        .parse::<u64>()
                        .map_err(|_| "work_job")?;
                    submit = Some(
                        json!({"action":"dispatch_work","event":x["event"],"pin":x["pin"],"previous":prev["id"],"person":k,"minutes":n}),
                    )
                }
            }
            "cancel" => {
                self.form
                    .input(ui, "reason", tr("workReason"), tr("workReason"));
                caption(ui, t, tr("workCancelHint"));
                if main_btn(ui, t, tr("workCancel")).clicked() {
                    submit = Some(
                        json!({"action":"cancel_work","event":x["event"],"job":k,"reason":self.form.get("reason").trim()}),
                    )
                }
            }
            "return" => {
                self.form.options(
                    ui,
                    "delivery",
                    &[
                        ("submitted", tr("workReturn")),
                        ("blocked", tr("workBlock")),
                    ],
                    tr("workReturn"),
                );
                self.form
                    .input(ui, "summary", tr("workReport"), tr("workReport"));
                self.form
                    .input(ui, "returned-source", tr("source"), tr("planSourceHint"));
                if job["sample"] == true && self.form.get("delivery") == "submitted" {
                    self.form.sample(ui, t, "returned-file", "sampleResult")?
                }
                caption(ui, t, tr("workReportHint"));
                if main_btn(ui, t, tr("workSaveReport")).clicked() {
                    submit = Some(self.form.job_return(x, job))
                }
            }
            "review" => {
                let data = self.work(&app.desk, json!({"action":"planner"}))?;
                let r = by_id(&data["items"], s(&task["id"])).ok_or("work_target")?;
                let spec = &r["settings"]["check"];
                ui.label(format!(
                    "{}  {} {}  ·  {}",
                    tr("planGoal"),
                    spec["value"],
                    s(&spec["unit"]),
                    result(s(&r["assessment"]))
                ));
                self.note(ui, app, s(&spec["fact"]));
                self.note(ui, app, s(&spec["rule"]));
                caption(ui, t, tr("workReviewHint"));
                self.form
                    .measure_ui(ui, t, &data["units"], true, spec["sha256"].is_string())?;
                if main_btn(ui, t, tr("planReviewSave")).clicked() {
                    submit = Some(self.form.job_review(x, job, r)?)
                }
            }
            "order" | "resume" => {
                let order = op == "order";
                let q = if order {
                    json!({"action":"read_order","event":x["event"],"job":k})
                } else {
                    json!({"action":"resume_work","event":x["event"],"pin":x["pin"]})
                };
                let packet = self.work(&app.desk, q)?;
                if packet["status"] == "budget" {
                    ui.label(format!("{}  {}", tr("workBytes"), packet["required_bytes"]));
                    return Ok(());
                }
                check(
                    !matches!(s(&packet["status"]), "inactive" | "unbound" | "unavailable"),
                    "work_unavailable",
                )?;
                let args = if order {
                    format!("--work-job {k}")
                } else {
                    format!("--work-pin {}", s(&x["pin"]))
                };
                caption(ui, t, tr("workReadHint"));
                if !order {
                    ui.label(format!(
                        "{} {}  ·  {} {}",
                        tr("workOmitted"),
                        packet["omitted"],
                        tr("workAncestors"),
                        packet["omitted_ancestors"].as_u64().unwrap_or_default()
                    ));
                }
                ui.collapsing("Codex", |ui| caption(ui, t, tr("workCodex")));
                ui.add(Label::new(&args).wrap().selectable(true));
                if ui.button(tr("workBinding")).clicked() {
                    ui.ctx().copy_text(args);
                    app.say(tr("clipboard"))
                }
                json_preview(ui, app, "workCopy", &packet);
            }
            _ => return Err("work_unavailable"),
        }
        if let Some(input) = submit {
            self.commit(app, input)?;
            self.pick_work(s(&task["id"]))
        }
        Ok(())
    }
}
