//! 复核原件、遗漏影响及按预算读取。选择路线和取回正文是两次独立操作。
use super::*;
use daily::{number, score};
impl Board {
    fn facts(&mut self, app: &Studio, ui: &mut Ui, d: &V) {
        let t = app.t;
        let c = &d["card"];
        ui.label(RichText::new(title(c)).font(song(24.)));
        caption(
            ui,
            t,
            &format!(
                "{}    ·    {}    ·    {}    ·    {}  {}",
                s(&c["event"]),
                kind(&app.desk, c),
                label("origins", s(&c["origin"])),
                tr("batch"),
                c["revision"]
            ),
        );
        ui.horizontal_wrapped(|ui| {
            for (key, name) in [
                ("time", "occurred"),
                ("known", "known"),
                ("due", "due"),
                ("until", "until"),
            ] {
                if c[key].is_string() {
                    caption(ui, t, &format!("{}  {}", tr(name), datetime(&c[key])))
                }
            }
            caption(ui, t, &format!("{}    {}", tr("source"), s(&c["source"])));
        });
        if self.incoming["candidate"] == true && self.incoming["id"] == c["id"] {
            ui.label(RichText::new(label("recall", "weak")).color(t.accent("contacts")));
        }
        ui.add_space(6.);
        record_text(ui, t, s(&d["body"]), app.font);
        if let Some(words) = d["utterance"].as_str() {
            ui.collapsing(tr("utterance"), |ui| record_text(ui, t, words, 16.));
        }
        filing::summary(ui, &d["filing"]);
        if let Some(k) = c["prior"].as_str() {
            heading(ui, t, tr("prior"));
            self.note(ui, app, k)
        }
        let trial = &d["trial"];
        if trial.is_object() {
            panel(ui, t, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(s(&trial["method"])).font(bold(16.)));
                    for name in [
                        s(&trial["version"]),
                        tr(if trial["split"] == "check" {
                            "checkSplit"
                        } else {
                            s(&trial["split"])
                        }),
                        tr(if trial["passed"] == true {
                            "pass"
                        } else {
                            "fail"
                        }),
                    ] {
                        ui.label(name);
                    }
                });
                for cond in items(&trial["inputs"]) {
                    caption(
                        ui,
                        t,
                        &format!(
                            "{}  ·  {}",
                            s(&cond[0]),
                            tr(if cond[1] == true { "has" } else { "lacks" })
                        ),
                    )
                }
                if ui.button(tr("skills")).clicked() {
                    self.send(
                        "skills",
                        json!({"method":trial["method"],"version":trial["version"]}),
                    )
                }
            });
        }
        if let Some(base) = c["override_of"].as_str() {
            heading(ui, t, label("recall", "base"));
            self.note(ui, app, base);
            caption(
                ui,
                t,
                &format!(
                    "{} · {}   {}",
                    label("recall", "label"),
                    c["subject"].as_str().unwrap_or(label("recall", "general")),
                    datetime(&c["until"])
                ),
            );
        } else if c["kind"] == "preference" {
            for x in app.desk.cards().iter().filter(|x| {
                x["override_of"] == c["id"]
                    && x["archived"] == false
                    && matches!(s(&x["state"]), "live" | "conditional")
            }) {
                caption(
                    ui,
                    t,
                    &format!(
                        "{} · {}   {}",
                        label("recall", "label"),
                        x["subject"].as_str().unwrap_or(label("recall", "general")),
                        datetime(&x["until"])
                    ),
                );
                self.note(ui, app, s(&x["id"]))
            }
        }
    }
    fn trust(&mut self, app: &Studio, ui: &mut Ui, d: &V) -> Result<()> {
        let t = app.t;
        let k = s(&d["card"]["id"]);
        let mut check_now = false;
        let trust = if self.output["id"] == k {
            &self.output["trust"]
        } else {
            &d["trust"]
        };
        let code = s(&trust["status"]);
        panel(ui, t, |ui| {
            ui.horizontal_wrapped(|ui| {
                let local = s(&trust["local"]);
                ui.label(RichText::new(tr("localUse")).font(bold(14.)));
                ui.label(
                    RichText::new(trust_text("local", local)).color(if local == "eligible" {
                        t.pine
                    } else {
                        t.accent("contacts")
                    }),
                );
            });
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new(tr("independent")).font(bold(14.)));
                caption(ui, t, trust_text("reason", code));
                if let Some(total) = trust["total"].as_u64() {
                    caption(
                        ui,
                        t,
                        &format!("{} / {total}", items(&trust["passed"]).len()),
                    )
                }
                if !matches!(code, "blocked" | "historical" | "offline" | "limit")
                    && ui.button(tr("reviewChain")).clicked()
                {
                    check_now = true
                }
            });
            if let Some(when) = trust["checked_at"].as_str() {
                caption(
                    ui,
                    t,
                    &format!("{}  {when}  ·  {}", tr("checkedAt"), tr("liveReview")),
                )
            }
            if let Some(stopped) = trust["stopped_at"].as_str() {
                ui.label(format!(
                    "{}   {}",
                    tr("stoppedAt"),
                    app.desk.card(stopped).map_or(stopped, title)
                ));
            }
            for proof in items(&trust["passed"]) {
                ui.label(format!(
                    "{}   ·   {}   ·   {}",
                    s(&proof["id"]),
                    s(&proof["verifier"]),
                    s(&proof["method"])
                ));
                caption(
                    ui,
                    t,
                    &format!("{} – {}", s(&proof["verified_at"]), s(&proof["expires_at"])),
                );
            }
        });
        if check_now {
            let mut query = json!({"op":"detail","id":k,"inspect_review":true});
            self.qualify(&mut query);
            let data = app.desk.request(query)?;
            self.output = json!({"id":k,"trust":data["trust"]})
        }
        Ok(())
    }
    fn evidence(&mut self, app: &Studio, ui: &mut Ui, d: &V) {
        let t = app.t;
        let c = &d["card"];
        let k = s(&c["id"]);
        heading(ui, t, tr("proofUse"));
        let use_label = if self.incoming["candidate"] == true && self.incoming["id"] == k {
            "candidate"
        } else {
            s(&c["use"])
        };
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new(label("statuses", s(&c["belief"]))).color(t.pine));
            ui.label(label("statuses", use_label));
            if c["readable"] != true {
                caption(ui, t, tr("blockedRead"))
            }
        });
        if use_label != "ready" {
            caption(ui, t, tr("cannotAct"))
        } else if items(&c["paths"]).is_empty() {
            caption(ui, t, tr("localEvidence"))
        } else {
            caption(ui, t, tr("mapIntro"))
        }
        for (i, path) in items(&c["paths"]).iter().enumerate() {
            panel(ui, t, |ui| {
                let state = if path["state"] == "clear" && path["readable"] == false {
                    tr("blockedRead")
                } else {
                    label("statuses", s(&path["state"]))
                };
                ui.label(format!("{} {}   ·   {state}", tr("refs"), i + 1));
                for reference in items(&path["refs"]) {
                    if let Some(id) = reference.as_str().filter(|x| !x.is_empty()) {
                        self.note(ui, app, id)
                    } else {
                        caption(ui, t, tr("hiddenRef"))
                    }
                }
            });
        }
        for (key, name) in [("objections", "against"), ("against", "refutes")] {
            if !items(&c[key]).is_empty() {
                heading(ui, t, tr(name));
                self.refs(ui, app, &c[key])
            }
        }
        for name in ["otherClaims", "otherNotes"] {
            let rows = app
                .desk
                .cards()
                .iter()
                .filter(|r| {
                    if name == "otherNotes" {
                        r["event"] == c["event"] && r["id"] != k
                    } else {
                        items(&r["paths"])
                            .iter()
                            .any(|p| items(&p["refs"]).iter().any(|id| id == k))
                    }
                })
                .collect::<Vec<_>>();
            if !rows.is_empty() {
                ui.collapsing(format!("{}   {}", tr(name), rows.len()), |ui| {
                    for row in rows {
                        self.note(ui, app, s(&row["id"]))
                    }
                });
            }
        }
        if d["impact"].is_object() {
            heading(ui, t, tr("heatImpact"));
            if self.mode.is_empty() {
                self.mode = "impact".into()
            }
            ui.horizontal_wrapped(|ui| {
                for (key, name) in [
                    ("impact", "selectedNote"),
                    ("day_episode", "selectedDay"),
                    ("episode", "selectedEvent"),
                ] {
                    ui.selectable_value(&mut self.mode, key.into(), tr(name));
                }
            });
            panel(ui, t, |ui| self.effects(ui, app, &d[&self.mode]["impact"]));
        }
        ui.collapsing(tr("measurement"), |ui| {
            let result = &c["score"];
            if result.is_object() {
                ui.label(format!(
                    "{}  {}  ·  {}  {}  ·  {}  {}",
                    tr("scoreLabel"),
                    score(result),
                    tr("novelty"),
                    number(&result["novelty"]),
                    tr("deviation"),
                    number(&result["deviation"])
                ));
                if result["cold"] == true {
                    caption(ui, t, tr("cold"))
                } else {
                    caption(
                        ui,
                        t,
                        &format!(
                            "{}  {}  ·  {}  {}",
                            tr("comparison"),
                            result["total"],
                            tr("repeated"),
                            result["shared"]
                        ),
                    );
                }
                if d["feeling"]["expression"].is_number() {
                    caption(
                        ui,
                        t,
                        &format!(
                            "{}  {}",
                            tr("expression"),
                            number(&d["feeling"]["expression"])
                        ),
                    )
                }
                caption(ui, t, tr("scoreHelp"));
                if let Some(id) = result["previous"].as_str() {
                    self.note(ui, app, id)
                }
            }
            for k in ["acquisition", "maintenance", "rebuild", "verify", "chance"] {
                ui.label(format!(
                    "{}    {}  {}",
                    tr(k),
                    number(&d["cost"][k]),
                    if k == "chance" { "" } else { tr("minutes") }
                ));
            }
            caption(ui, t, label("parameters", "costs"));
        });
    }
    fn qualify(&self, q: &mut V) {
        if self.incoming["subject"].is_string() {
            q["subject"] = self.incoming["subject"].clone()
        }
    }
    pub(super) fn inspect(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let d = &app.desk;
        let t = app.t;
        let rows = d.cards().iter().collect::<Vec<_>>();
        if rows.is_empty() {
            caption(ui, t, tr("noItems"));
            return Ok(());
        }
        if self.target.is_empty() {
            self.target = if d.id().is_empty() {
                s(&rows[0]["id"])
            } else {
                d.id()
            }
            .into()
        }
        ui.horizontal_wrapped(|ui| {
            if choose_record(ui, "inspect", &mut self.target, &rows, false) {
                self.output = V::Null;
                self.mode.clear();
                self.incoming = V::Null;
            }
            let k = self.target.clone();
            if ui.button(tr("confirmRead")).clicked() {
                self.read(&k)
            }
            if d.card(&k).is_some_and(active) {
                for name in ["map", "atlas", "reading", "evolution"] {
                    if ui.button(tr(name)).clicked() {
                        self.jump(name, &k)
                    }
                }
            }
        });
        let mut query = json!({"op":"detail","id":self.target});
        self.qualify(&mut query);
        let v = self.request(d, query)?;
        ui.add_space(10.);
        self.facts(app, ui, &v);
        ui.add_space(10.);
        self.trust(app, ui, &v)?;
        self.evidence(app, ui, &v);
        Ok(())
    }
    pub(super) fn reading(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let d = &app.desk;
        let rows = d.cards().iter().filter(|c| active(c)).collect::<Vec<_>>();
        let Some(first) = rows.first() else {
            caption(ui, t, tr("noItems"));
            return Ok(());
        };
        if self.form.selected.is_empty() {
            let k = [self.target.as_str(), d.id()]
                .into_iter()
                .find(|k| d.card(k).is_some_and(active))
                .unwrap_or(s(&first["id"]));
            self.form.selected.push(k.into())
        }
        caption(ui, t, tr("readingIntro"));
        heading(ui, t, tr("readingTargets"));
        let mut changed = many_records(ui, d, "add-target", &mut self.form.selected, &rows, 1, 16);
        ui.horizontal_wrapped(|ui| {
            changed |= self.form.integer(ui, "items", tr("maxItems"), 3, 64);
            changed |= self
                .form
                .integer(ui, "capacity", tr("maxBytes"), 4096, 262144);
            changed |= self.form.integer(ui, "states", tr("maxStates"), 2048, 8192);
        });
        caption(ui, t, label("parameters", "states"));
        if ui.button(tr("recompute")).clicked() {
            self.cache.clear();
            changed = true
        }
        if changed {
            self.output = V::Null
        }
        let mut req = json!({"op":"reading","targets":self.form.selected,"items":self.form.count("items"),"capacity":self.form.count("capacity"),"states":self.form.count("states")});
        self.qualify(&mut req);
        let plan = self.request(d, req.clone())?;
        if plan["status"] != "ready" {
            let msg = tr(match s(&plan["status"]) {
                "budget" => "routeBudget",
                "limit" => "routeLimit",
                _ => "routeBlocked",
            });
            ui.label(RichText::new(msg).color(t.accent("contacts")));
            return Ok(());
        }
        let steps = items(&plan["steps"]);
        heading(ui, t, tr("readingOrder"));
        caption(
            ui,
            t,
            &format!(
                "{} {}    ·    {} {}    ·    {} {}",
                steps.len(),
                tr("counted"),
                plan["body_bytes"],
                tr("bodyBytes"),
                tr("examined"),
                plan["examined"]
            ),
        );
        let nums = steps
            .iter()
            .enumerate()
            .map(|(i, v)| (s(&v["id"]), i + 1))
            .collect::<BTreeMap<_, _>>();
        for (i, step) in steps.iter().enumerate() {
            let k = s(&step["id"]);
            let row = d.card(k).ok_or("missing_target")?;
            let before = items(&step["via"])
                .iter()
                .filter_map(|v| nums.get(s(v)))
                .map(usize::to_string)
                .collect::<Vec<_>>();
            ui.horizontal_wrapped(|ui| {
                ui.label(
                    RichText::new(format!("{:02}", i + 1))
                        .font(bold(16.))
                        .color(t.pine),
                );
                ui.label(RichText::new(title(row)).font(bold(15.)));
                caption(
                    ui,
                    t,
                    &format!(
                        "{}   ·   {} {}",
                        if before.is_empty() {
                            tr("localEvidence").to_string()
                        } else {
                            format!("{}  {}", tr("via"), before.join("、"))
                        },
                        step["body_bytes"],
                        tr("bodyBytes")
                    ),
                );
                if self.form.selected.iter().any(|id| id == k) {
                    caption(ui, t, tr("attention"))
                }
            });
        }
        if self.output.is_null() && main_btn(ui, t, tr("readOriginals")).clicked() {
            req["picked"] = steps.iter().map(|v| v["id"].clone()).collect();
            self.output = d.request(req)?;
        }
        if !self.output.is_null() {
            caption(ui, t, tr("readNotice"));
            for (i, o) in items(&self.output["originals"]).iter().enumerate() {
                let c = d.card(s(&o["id"])).ok_or("missing_target")?;
                panel(ui, t, |ui| {
                    ui.label(RichText::new(format!("{}   {}", i + 1, title(c))).font(bold(16.)));
                    caption(
                        ui,
                        t,
                        &format!(
                            "{}   ·   {}   ·   {} {}",
                            datetime(&c["time"]),
                            s(&c["source"]),
                            tr("batch"),
                            c["revision"]
                        ),
                    );
                    record_text(ui, t, s(&o["body"]), app.font);
                });
            }
        }
        Ok(())
    }
}
