//! 交接复核。候选预览、锁定规则和保存核对单是三个明确分开的步骤。
use super::*;
const COLUMNS: &[&str] = &["kind", "title", "pin"];
fn stage_title(k: &str) -> &'static str {
    tr(match k {
        "run" => "handoffRun",
        "responsible" => "handoffResponsible",
        _ => "handoffMethod",
    })
}
fn guidance(k: &str, n: usize) -> &'static str {
    s(&DATA["checklist"]["guidance"][k][n])
}
fn original_line(ui: &mut Ui, t: Paint, v: &V) {
    record_text(ui, t, s(&v["body"]), 16.5);
    caption(
        ui,
        t,
        &format!(
            "{}   ·   {} {}   ·   {}",
            s(&v["source"]),
            tr("batch"),
            v["revision"],
            datetime(&v["occurred"])
        ),
    )
}
impl Fields {
    pub(super) fn bundle_query(&self) -> V {
        json!({"op":"bundle","phrase":self.get("topic").trim(),"reads":self.count("reads"),"bytes":self.count("bytes"),"signed":self.checked("signed")})
    }
    fn requirements(&self) -> V {
        let mut needs = self.list_values("sheet", COLUMNS);
        for v in &mut needs {
            if v["pin"] == "" {
                v.as_object_mut().unwrap().remove("pin");
            }
        }
        json!(needs)
    }
    pub(super) fn sheet_save(&self) -> V {
        json!({"action":"save_checklist","name":self.get("name").trim(),"event":self.get("topic"),"previous":self.optional("sheet_id"),"needs":self.requirements()})
    }
}
impl Board {
    pub(super) fn handoff_packet(&self, d: &Reader, q: &V, bundle: &V, capacity: u64) -> Result<V> {
        let mut query = q.clone();
        let picked = items(&bundle["nodes"])
            .iter()
            .flat_map(|n| items(&n["hits"]))
            .collect::<Vec<_>>();
        query["op"] = "packet".into();
        query["picked"] = json!(picked);
        query["capacity"] = json!(capacity);
        d.request(query)
    }
    pub(super) fn handover(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let records = app
            .desk
            .cards()
            .iter()
            .filter(|r| active(r))
            .collect::<Vec<_>>();
        if !self.form.checked("started") {
            let topic = self.incoming["event"]
                .as_str()
                .or_else(|| app.desk.card(&self.target).map(|r| s(&r["event"])))
                .or_else(|| {
                    app.desk
                        .card("delivery")
                        .filter(|_| app.desk.state["demo"] == true)
                        .map(|r| s(&r["event"]))
                })
                .or_else(|| records.first().map(|r| s(&r["event"])))
                .unwrap_or_default();
            self.form.set("topic", topic);
            self.form.set("sheet_topic", topic);
            self.form.set("reads", "3");
            self.form.set("bytes", "4096");
            self.form.toggle("started", true);
        }
        let allowed = app.desk.state["checklist"] == true && !app.desk.historical();
        if self.mode == "sheet" && allowed {
            return self.sheets(app, ui);
        }
        caption(ui, t, tr("handoffExplain"));
        let mut sheet = false;
        ui.horizontal_wrapped(|ui| {
            if app.desk.state["planner"] == true
                && !app.desk.historical()
                && ui.button(tr("handoffTable")).clicked()
            {
                self.send(
                    "planner",
                    json!({"event":self.form.get("topic").trim(),"handoff":true}),
                )
            }
            if allowed {
                sheet = ui.button(tr("handoffChecklist")).clicked()
            }
        });
        ui.add_space(8.);
        let mut go = false;
        let mut changed = false;
        panel(ui, t, |ui| {
            changed |= self
                .form
                .input(ui, "topic", tr("event"), tr("sheetTopic"))
                .changed();
            if self.form.unique(
                ui,
                "event-name",
                records.iter().map(|r| s(&r["event"])),
                tr("eventPick"),
            ) {
                self.form
                    .set("topic", self.form.get("event-name").to_string());
                changed = true
            }
            ui.horizontal_wrapped(|ui| {
                changed |= self.form.integer(ui, "reads", tr("handoffReads"), 3, 3);
                changed |= self
                    .form
                    .integer(ui, "bytes", tr("handoffBytes"), 4096, 262144);
                changed |= self.form.check(ui, "signed", tr("handoffSigned"));
                go = main_btn(ui, t, tr("reloadTools")).clicked();
            });
        });
        if sheet {
            self.switch_mode("sheet");
            self.output = V::Null;
            self.form
                .set("sheet_topic", self.form.get("topic").trim().to_owned());
            self.form.toggle("loaded", false);
            return Ok(());
        }
        if go || changed {
            self.output = V::Null;
            self.error = None
        }
        if go {
            self.cache.clear()
        }
        if self.form.get("topic").trim().is_empty() {
            return Ok(());
        }
        let q = self.form.bundle_query();
        let x = self.request(&app.desk, q.clone())?;
        let top = &x["nodes"][0];
        let total = items(&x["receipts"])
            .iter()
            .filter_map(|r| r["cost"].as_u64())
            .sum::<u64>();
        let state = match s(&top["state"]) {
            "found" => "handoffFull",
            "partial" => "handoffPartial",
            _ => "handoffBlocked",
        };
        heading(ui, t, tr(state));
        caption(
            ui,
            t,
            &format!(
                "{}  {}  ·  {}  {total}  ·  {}",
                tr("handoffReads"),
                top["reads"],
                tr("handoffCost"),
                tr("handoffCostHint")
            ),
        );
        ui.add_space(7.);
        let cols = if ui.available_width() >= 790. { 3 } else { 1 };
        for part in [
            ("method", "library"),
            ("run", "diary"),
            ("responsible", "contacts"),
        ]
        .chunks(cols)
        {
            ui.columns(cols, |cells| {
                for (ui, &(key, category)) in cells.iter_mut().zip(part) {
                    let Some(node) = by_id(&x["nodes"], key) else {
                        continue;
                    };
                    panel(ui, t, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.label(
                                RichText::new(stage_title(key))
                                    .font(bold(16.))
                                    .color(t.accent(category)),
                            );
                            caption(
                                ui,
                                t,
                                tr(if key == "responsible" && !self.form.checked("signed") {
                                    "handoffOptional"
                                } else {
                                    "handoffRequired"
                                }),
                            );
                        });
                        let r = items(&x["receipts"]).iter().find(|r| r["part"] == category);
                        let state = if node["state"] == "found" {
                            "found"
                        } else {
                            r.map_or(s(&node["state"]), |r| s(&r["status"]))
                        };
                        ui.label(label_or("statuses", state));
                        self.refs(ui, app, &node["hits"]);
                        if let Some(r) = r {
                            caption(
                                ui,
                                t,
                                &format!(
                                    "{}  {} {}   ·   {}  {} {}",
                                    tr("handoffRead"),
                                    r["cost"],
                                    tr("byteUnit"),
                                    tr("handoffOmitted"),
                                    r["omitted"],
                                    tr("counted")
                                ),
                            )
                        } else {
                            caption(ui, t, tr("handoffSkip"))
                        }
                    })
                }
            });
            ui.add_space(7.);
        }
        caption(ui, t, tr("handoffHint"));
        if top["state"] == "blocked" || app.desk.historical() {
            return Ok(());
        }
        heading(ui, t, tr("handoffReady"));
        let mut packet = false;
        ui.horizontal_wrapped(|ui| {
            if self
                .form
                .integer(ui, "capacity", tr("handoffMax"), 4096, 262144)
            {
                self.output = V::Null
            }
            packet = main_btn(ui, t, tr("handoffPacket")).clicked();
        });
        if packet {
            self.output = V::Null;
            self.output = self.handoff_packet(&app.desk, &q, &x, self.form.count("capacity"))?;
        }
        if !self.output.is_null() {
            let result = &self.output;
            if result["status"] != "ready" {
                ui.colored_label(
                    t.accent("contacts"),
                    tr(if result["status"] == "budget" {
                        "handoffBudget"
                    } else {
                        "handoffFail"
                    }),
                );
            } else {
                if result["source_state"] == "partial" {
                    let parts = items(&result["unfilled"])
                        .iter()
                        .map(|k| stage_title(s(k)))
                        .collect::<Vec<_>>()
                        .join("、");
                    ui.colored_label(
                        t.accent("contacts"),
                        format!("{}  ·  {parts}", tr("handoffMissing")),
                    );
                }
                caption(
                    ui,
                    t,
                    &format!(
                        "{} {}   ·   {} {}   ·   {}",
                        items(&result["added"]).len(),
                        tr("counted"),
                        result["bytes_used"],
                        tr("byteUnit"),
                        tr("handoffPreview")
                    ),
                );
                let raw = s(&result["append"]).to_owned();
                for text in raw.lines() {
                    let row: V = serde_json::from_str(text).map_err(|_| "request")?;
                    self.note(ui, app, s(&row["id"]));
                    original_line(ui, t, &row)
                }
                ui.collapsing(tr("handoffRaw"), |ui| {
                    ui.add(Label::new(&raw).wrap().selectable(true));
                });
            }
        }
        Ok(())
    }
    fn sheet_list(&mut self, d: &Reader) -> Result<Arc<V>> {
        self.work(
            d,
            json!({"action":"checklists","event":self.form.get("topic")}),
        )
    }
    pub(super) fn check_sheet(&mut self, d: &Reader) -> Result<Arc<V>> {
        let q = json!({"action":"preview_checklist","event":self.form.get("topic"),"needs":self.form.requirements(),"max_bytes":self.form.count("limit")});
        self.work(d, q)
    }
    pub(super) fn load_sheet(&mut self, d: &Reader, k: &str) -> Result<()> {
        let x = self.sheet_list(d)?;
        let sheet = if k.is_empty() {
            &V::Null
        } else {
            by_id(&x["sheets"], k).ok_or("checklist_unavailable")?
        };
        self.form.set("sheet_id", k);
        self.form.set("name", s(&sheet["name"]));
        self.form.list_load("sheet", &sheet["needs"], COLUMNS);
        if k.is_empty() {
            self.form.line_add("sheet", COLUMNS, "fact")
        }
        if self.form.get("limit").is_empty() {
            self.form.set("limit", "8192")
        }
        self.form.set("review", "");
        self.form.toggle("dirty", false);
        self.form.toggle("loaded", true);
        self.form.toggle("preview", !k.is_empty());
        self.output = V::Null;
        self.error = None;
        self.generation += 1;
        Ok(())
    }
    fn sheet_invalidate(&mut self, changed: bool) {
        self.form.set("review", "");
        self.form.toggle("preview", false);
        if changed {
            self.form.toggle("dirty", true)
        }
        self.output = V::Null;
        self.error = None
    }
    fn sheet_editor(&mut self, ui: &mut Ui, app: &Studio) {
        let t = app.t;
        let titles = app
            .desk
            .cards()
            .iter()
            .filter(|r| active(r) && r["event"] == self.form.get("topic"))
            .map(title)
            .collect::<Vec<_>>();
        heading(ui, t, tr("sheetNeeds"));
        caption(ui, t, tr("sheetHint"));
        let mut changed = self
            .form
            .input(ui, "name", tr("sheetName"), tr("sheetName"))
            .changed();
        let count = self.form.count("sheet") as usize;
        let mut remove = None;
        for i in 0..count {
            ui.push_id(("sheet", i), |ui| {
                panel(ui, t, |ui| {
                    let mut edited = false;
                    let title = format!("sheet-{i}-title");
                    let pin = format!("sheet-{i}-pin");
                    ui.horizontal_wrapped(|ui| {
                        ui.label((i + 1).to_string());
                        edited |= self.form.options(
                            ui,
                            &format!("sheet-{i}-kind"),
                            &[("fact", tr("sheetFact")), ("rule", tr("sheetRule"))],
                            tr("kind"),
                        );
                        if count > 1 && ui.small_button(tr("removeOne")).clicked() {
                            remove = Some(i)
                        }
                    });
                    edited |=
                        field(ui, &title, self.form.val(&title), tr("sheetSubject")).changed();
                    let chosen = format!("sheet-{i}-pick");
                    if self.form.unique(ui, &chosen, &titles, tr("sheetPick")) {
                        self.form.set(&title, self.form.get(&chosen).to_owned());
                        edited = true
                    }
                    if !self.form.get(&pin).is_empty() {
                        let invalid = self.form.checked(&format!("obsolete-{i}"));
                        edited |= ui
                            .button(tr(if invalid {
                                "sheetInvalid"
                            } else {
                                "sheetUnlock"
                            }))
                            .clicked();
                    }
                    if edited {
                        self.form.set(&pin, "");
                        changed = true
                    }
                });
            });
        }
        if let Some(i) = remove {
            self.form.line_remove("sheet", COLUMNS, i);
            changed = true
        }
        if count < 6 && ui.button(tr("workAddNeed")).clicked() {
            self.form.line_add("sheet", COLUMNS, "fact");
            changed = true
        }
        ui.horizontal_wrapped(|ui| {
            let mut n = self.form.count("limit").clamp(256, 65536);
            ui.label(tr("sheetLimit"));
            if ui.add(DragValue::new(&mut n).range(256..=65536)).changed() {
                self.sheet_invalidate(false);
                self.form.set("limit", n.to_string())
            }
        });
        if changed {
            self.sheet_invalidate(true)
        }
        caption(ui, t, tr("sheetHelp"));
        if main_btn(ui, t, tr("sheetGo")).clicked() {
            self.sheet_invalidate(false);
            self.form.toggle("preview", true)
        }
    }

    fn sheet_review(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let mut obsolete = false;
        let mut allowed = false;
        if self.form.checked("preview") {
            let preview = self.check_sheet(&app.desk)?;
            let packet = &preview["packet"];
            let results = items(&packet["results"]);
            if packet["status"] == "budget" {
                ui.colored_label(t.accent("contacts"), tr("sheetSmall"));
            } else {
                heading(
                    ui,
                    t,
                    tr(if packet["status"] == "complete" {
                        "sheetReady"
                    } else {
                        "sheetIncomplete"
                    }),
                );
                caption(
                    ui,
                    t,
                    &format!(
                        "{} / {}   ·   {} {}   ·   {} {}",
                        results.iter().filter(|r| r["status"] == "found").count(),
                        results.len(),
                        items(&packet["sources"]).len(),
                        tr("counted"),
                        preview["bytes"],
                        tr("byteUnit")
                    ),
                );
                for (i, r) in results.iter().enumerate() {
                    let state = s(&r["status"]);
                    let invalid = !self.form.line_value("sheet", i, "pin").is_empty()
                        && !matches!(state, "found" | "budget");
                    obsolete |= invalid;
                    self.form.toggle(&format!("obsolete-{i}"), invalid);
                    ui.separator();
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new(title(r)).font(bold(15.)));
                        ui.colored_label(
                            if state == "found" {
                                t.pine
                            } else {
                                t.accent("contacts")
                            },
                            guidance(state, 0),
                        );
                    });
                    if let Some(raw) = by_id(&packet["sources"], s(&r["id"])) {
                        original_line(ui, t, raw);
                        if ui.button(tr("confirmRead")).clicked() {
                            self.read(s(&r["id"]))
                        }
                    } else {
                        caption(ui, t, guidance(state, 1))
                    }
                    if let Some(k) = preview["candidates"][i].as_str() {
                        if ui.button(tr("sheetQuote")).clicked() {
                            self.form.set("review", i.to_string())
                        }
                        if self.form.get("review") == i.to_string() {
                            let detail = self.request(&app.desk, json!({"op":"detail","id":k}))?;
                            check(
                                detail["card"]["id"] == k && detail["body"].is_string(),
                                "checklist_pin",
                            )?;
                            panel(ui, t, |ui| {
                                let card = &detail["card"];
                                ui.label(format!(
                                    "{}   ·   {} {}   ·   {}",
                                    title(card),
                                    tr("batch"),
                                    card["revision"],
                                    s(&card["source"])
                                ));
                                record_text(ui, t, s(&detail["body"]), 17.);
                                caption(ui, t, tr("sheetDraft"));
                                if main_btn(ui, t, tr("sheetAccept")).clicked() {
                                    self.form.set(&format!("sheet-{i}-pin"), k);
                                    self.sheet_invalidate(true);
                                    self.form.toggle("preview", true)
                                }
                            });
                        }
                    }
                }
                allowed = !obsolete;
                ui.collapsing(tr("sheetRaw"), |ui| {
                    caption(ui, t, tr("sheetExplain"));
                    json_preview(ui, app, "workCopy", packet)
                });
            }
        } else {
            caption(ui, t, tr("sheetWait"))
        }
        ui.add_space(10.);
        let existing = !self.form.get("sheet_id").is_empty();
        let dirty = self.form.checked("dirty");
        let mut retire = false;
        let mut save = false;
        ui.horizontal_wrapped(|ui| {
            if existing {
                retire = ui.button(tr("sheetRetire")).clicked()
            }
            save = ui
                .add_enabled(
                    allowed && dirty,
                    Button::new(tr(if existing {
                        "sheetReplace"
                    } else {
                        "sheetSave"
                    })),
                )
                .clicked();
        });
        if save || retire {
            let q = if retire {
                json!({"action":"retire_checklist","event":self.form.get("topic"),"id":self.form.get("sheet_id")})
            } else {
                self.form.sheet_save()
            };
            check(
                retire || !self.form.get("name").trim().is_empty(),
                "sheetNeedName",
            )?;
            let msg = tr(if retire {
                "sheetEnd"
            } else if existing {
                "sheetBind"
            } else {
                "sheetFirst"
            });
            let backup = tr(if app.desk.state["demo"] == true {
                "sheetDemo"
            } else {
                "sheetBackup"
            });
            self.output = json!({"write":q,"info":format!("{msg}  {backup}")});
        }
        if let Some(text) = self.output["info"].as_str() {
            ui.colored_label(t.accent("contacts"), text);
            if main_btn(ui, t, tr("confirm")).clicked() {
                let input = self.output["write"].clone();
                let retire = input["action"] == "retire_checklist";
                self.sheet_invalidate(false);
                let receipt = self.commit(app, input)?;
                let key = if retire {
                    ""
                } else {
                    receipt["ids"][0].as_str().ok_or("checklist_unavailable")?
                };
                self.load_sheet(&app.desk, key)?
            } else if ui.button(tr("cancel")).clicked() {
                self.output = V::Null
            }
        }
        Ok(())
    }
    fn sheets(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let dirty = self.form.checked("dirty");
        let mut action = None;
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("back")).clicked() {
                action = Some(json!({"op":"back"}))
            }
            ui.label(RichText::new(tr("sheetTitle")).font(bold(18.)));
        });
        caption(ui, t, tr("sheetChange"));
        self.form
            .input(ui, "sheet_topic", tr("event"), tr("sheetTopic"));
        if self.form.unique(
            ui,
            "pick-topic",
            app.desk
                .cards()
                .iter()
                .filter(|r| active(r))
                .map(|r| s(&r["event"])),
            tr("eventPick"),
        ) {
            self.form
                .set("sheet_topic", self.form.get("pick-topic").to_owned());
        }
        let topic = self.form.get("sheet_topic").trim().to_string();
        let auto = !self.form.checked("loaded") && !topic.is_empty();
        if ui
            .add_enabled(!topic.is_empty(), Button::new(tr("sheetOpen")))
            .clicked()
            || auto
        {
            action = Some(json!({"op":"open","topic":topic}))
        }
        if self.form.checked("loaded") && self.form.get("topic") == topic {
            let list = self.sheet_list(&app.desk)?;
            let mut opts = vec![("", tr("sheetNew"))];
            opts.extend(
                items(&list["sheets"])
                    .iter()
                    .map(|r| (s(&r["id"]), s(&r["name"]))),
            );
            let mut id = self.form.get("sheet_id").to_string();
            if choose(ui, "pick-sheet", &mut id, &opts, tr("sheetNew"))
                && id != self.form.get("sheet_id")
            {
                action = Some(json!({"op":"select","id":id}))
            }
        }
        if let Some(q) = action {
            if dirty {
                self.output = json!({"discard":q})
            } else {
                self.output = json!({"go":q})
            }
        }
        if !self.output["discard"].is_null() {
            ui.colored_label(t.accent("contacts"), tr("sheetDiscard"));
            if ui.button(tr("confirm")).clicked() {
                self.output = json!({"go":self.output["discard"]})
            } else if ui.button(tr("cancel")).clicked() {
                self.output = V::Null;
                self.form
                    .set("sheet_topic", self.form.get("topic").to_string())
            }
            return Ok(());
        }
        if let Some(op) = self.output["go"]["op"].as_str() {
            let q = self.output["go"].clone();
            match op {
                "back" => {
                    self.form.toggle("dirty", false);
                    self.output = V::Null;
                    self.switch_mode("");
                    return Ok(());
                }
                "open" => {
                    self.form.set("topic", s(&q["topic"]));
                    self.form.toggle("loaded", false);
                    let x = self.sheet_list(&app.desk)?;
                    self.load_sheet(&app.desk, s(&x["sheets"][0]["id"]))?
                }
                _ => self.load_sheet(&app.desk, s(&q["id"]))?,
            }
        }
        if !self.form.checked("loaded") || self.form.get("topic") != topic {
            return Ok(());
        }
        if !self.form.checked("dirty") && !self.form.get("sheet_id").is_empty() {
            let arg = format!("--checklist {}", self.form.get("sheet_id"));
            ui.add(Label::new(&arg).wrap().selectable(true));
            if ui.button(tr("sheetBinding")).clicked() {
                ui.ctx().copy_text(arg);
                app.say(tr("clipboard"))
            }
        }
        if app.desk.state["demo"] == true {
            caption(ui, t, tr("sheetDemo"))
        }
        ui.add_space(7.);
        if ui.available_width() > 824. {
            let mut res = Ok(());
            ui.columns(2, |cols| {
                self.sheet_editor(&mut cols[0], app);
                res = self.sheet_review(app, &mut cols[1]);
            });
            res
        } else {
            self.sheet_editor(ui, app);
            self.sheet_review(app, ui)
        }
    }
}
