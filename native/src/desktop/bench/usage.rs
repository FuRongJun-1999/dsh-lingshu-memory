//! 使用记录。只在明确开启并提交后记录，所有统计和排序都取自会话。
use super::*;
pub(super) fn term(group: &str, k: &str) -> &'static str {
    DATA["desktop"]["usage"][group][k].as_str().unwrap_or("")
}
pub(super) fn warning_text(k: &str) -> &'static str {
    let msg = term("warnings", k);
    if msg.is_empty() { tr("heatBad") } else { msg }
}
fn percent(v: &V) -> String {
    v.as_f64().map_or_else(
        || label("statuses", "unknown").into(),
        |n| format!("{:.0}%", 100. * n),
    )
}
fn graphs(ui: &mut Ui, t: Paint, r: &V, days: &V) {
    ui.columns(2, |cols| {
        let counts = items(&r["counts"]);
        let max = counts
            .iter()
            .filter_map(V::as_u64)
            .max()
            .unwrap_or_default()
            .max(1) as f32;
        let usage = counts.iter().filter_map(V::as_u64).sum::<u64>();
        let ui = &mut cols[0];
        caption(
            ui,
            t,
            &format!("{}   {usage} {}", tr("days7"), tr("heatCount")),
        );
        let (rect, rx) = ui.allocate_exact_size(vec2(ui.available_width(), 55.), Sense::hover());
        let width = rect.width() / 7.;
        for (j, n) in counts.iter().enumerate() {
            let full = Rect::from_min_size(
                rect.min + vec2(width * (j as f32 + 0.17), 0.),
                vec2(width * 0.66, rect.height()),
            );
            ui.painter().rect_filled(full, 3, t.edge);
            if n.as_u64().is_some_and(|n| n > 0) {
                let h = full.height() * n.as_u64().unwrap() as f32 / max;
                ui.painter().rect_filled(
                    Rect::from_min_max(full.left_bottom() - vec2(0., h), full.max),
                    3,
                    t.pine,
                );
            }
        }
        rx.on_hover_text(
            counts
                .iter()
                .map(V::to_string)
                .collect::<Vec<_>>()
                .join("、"),
        );
        let ui = &mut cols[1];
        caption(ui, t, tr("heatEstimate"));
        let (r0, rx) = ui.allocate_exact_size(vec2(ui.available_width(), 55.), Sense::hover());
        let color = t.accent("contacts");
        let mut points = vec![];
        let mut tip = vec![];
        for (d, v) in items(days).iter().zip(items(&r["forecast"])) {
            let x = d.as_f64().unwrap_or_default() as f32 / 30.;
            let y = v.as_f64().unwrap_or_default() as f32;
            let pt =
                r0.left_bottom() + vec2(4. + (r0.width() - 8.) * x, -3. - (r0.height() - 6.) * y);
            points.push(pt);
            ui.painter().circle_filled(pt, 2.75, color);
            tip.push(format!("{d} {}   {}", tr("day"), percent(v)));
        }
        if points.len() > 1 {
            ui.painter()
                .add(Shape::line(points, Stroke::new(1.7_f32, color)));
        }
        rx.on_hover_text(tip.join("\n"));
    });
}
fn detail(q: &V) -> String {
    let mut info = vec![
        term("modes", s(&q["mode"])).to_string(),
        term("sorts", s(&q["order"])).to_string(),
    ];
    let filters = &q["filters"];
    for (side, key, raw) in catalog::terms(filters) {
        let value = match key {
            "kind" => label_or("labels", raw),
            "part" => label_or("views", raw),
            "role" => label_or("marks", raw),
            "origin" => label_or("origins", raw),
            "status" | "filed" => label_or("catalog", raw),
            _ => raw,
        };
        info.push(format!(
            "{}{} {}",
            if side == "exclude" {
                cat("exclude")
            } else if items(&filters["all"]).iter().any(|s| s == key) {
                cat("all")
            } else {
                ""
            },
            cat(key),
            value
        ))
    }
    for k in ["since", "through"] {
        if let Some(day) = filters[k].as_str() {
            info.push(format!("{} {day}", cat(k)))
        }
    }
    info.push(format!(
        "{} {} · {} B",
        q["limit"],
        tr("counted"),
        q["bytes"]
    ));
    info.join(" · ")
}
impl Board {
    fn history_queries(&mut self, ui: &mut Ui, app: &Studio, info: &V, change: &mut Option<V>) {
        let t = app.t;
        if self.mode.is_empty() {
            self.mode = "recent".into()
        }
        ui.horizontal_wrapped(|ui| {
            for k in ["recent", "frequent", "gaps"] {
                ui.selectable_value(
                    &mut self.mode,
                    k.into(),
                    format!("{}  {}", tr(k), items(&info[k]).len()),
                );
            }
        });
        caption(ui, t, tr(&format!("{}Hint", self.mode)));
        if info["enabled"] != true {
            caption(ui, t, tr("heatPlain"))
        }
        let rows = items(&info[&self.mode]);
        if rows.is_empty() {
            if self.mode == "recent" && app.desk.state["demo"] == true && info["enabled"] == true {
                if ui.button(tr("heatTrial")).clicked() {
                    self.send("catalog", json!({"phrase":tr("heatWord")}))
                }
            } else {
                caption(ui, t, tr("noItems"))
            }
        }
        for r in rows {
            let q = &r["query"];
            ui.horizontal_wrapped(|ui| {
                if ui
                    .link(RichText::new(s(&q["phrase"])).font(bold(15.)))
                    .clicked()
                {
                    self.send("catalog", q.clone())
                }
                let outcome = if self.mode == "recent" {
                    term("outcomes", s(&r["result"])).to_owned()
                } else {
                    format!("{} {}", r["count"], tr("heatCount"))
                };
                caption(ui, t, &outcome);
                if self.mode == "recent"
                    && ui
                        .small_button(cat("remove"))
                        .on_hover_text(tr("recentRemove"))
                        .clicked()
                {
                    self.form.set("drop", s(&r["id"]))
                }
            });
            caption(ui, t, &format!("{}  ·  {}", datetime(&r["at"]), detail(q)));
            if self.form.get("drop") == r["id"] {
                ui.horizontal_wrapped(|ui| {
                    ui.label(tr("recentRemove"));
                    if ui.button(cat("confirm")).clicked() {
                        *change = Some(json!({"action":"drop","id":r["id"]}))
                    }
                    if ui.button(tr("cancel")).clicked() {
                        self.form.set("drop", "")
                    }
                });
            }
            ui.separator();
        }
    }
    fn active_list(
        &mut self,
        ui: &mut Ui,
        app: &Studio,
        info: &V,
        change: &mut Option<V>,
    ) -> Result<()> {
        let t = app.t;
        ui.label(RichText::new(tr("activeMemories")).font(bold(17.)));
        caption(ui, t, tr("heatOrderHint"));
        if items(&info["active"]).is_empty() {
            caption(ui, t, tr("heatBlank"))
        }
        for (i, r) in items(&info["active"]).iter().enumerate() {
            let k = s(&r["id"]);
            let Some(c) = app.desk.card(k) else { continue };
            panel(ui, t, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(
                        RichText::new(term("layers", s(&r["layer"]))).color(t.accent("contacts")),
                    );
                    if ui.link(title(c)).clicked() {
                        self.read(k)
                    }
                    ui.label(percent(&r["level"]));
                });
                ui.add(
                    ProgressBar::new(r["level"].as_f64().unwrap_or_default() as f32)
                        .fill(t.pine)
                        .desired_height(6.),
                );
                caption(
                    ui,
                    t,
                    &format!(
                        "{}   ·   {}   ·   {} {}",
                        datetime(&r["at"]),
                        term("signals", s(&r["kind"])),
                        r["uses"],
                        tr("heatCount")
                    ),
                );
                CollapsingHeader::new(tr("heatChart"))
                    .id_salt(k)
                    .default_open(i == 0)
                    .show(ui, |ui| {
                        graphs(ui, t, r, &info["days"]);
                        caption(
                            ui,
                            t,
                            &format!(
                                "{}  {}",
                                tr("heatImportance"),
                                term("grades", s(&r["grade"]))
                            ),
                        );
                        ui.horizontal_wrapped(|ui| {
                            if ui.button(tr("heatImpact")).clicked() {
                                self.target = if self.target == k {
                                    String::new()
                                } else {
                                    k.into()
                                }
                            }
                            if ui.button(tr("heatReset")).clicked() {
                                self.form.set("reset", k)
                            }
                        });
                        if self.form.get("reset") == k {
                            caption(ui, t, tr("heatResetHint"));
                            ui.horizontal_wrapped(|ui| {
                                if ui.button(tr("confirmReset")).clicked() {
                                    *change = Some(json!({"action":"reset","target":k}))
                                }
                                if ui.button(tr("cancel")).clicked() {
                                    self.form.set("reset", "")
                                }
                            });
                        }
                    });
            });
            if self.target == k {
                let segment = self.request(&app.desk, json!({"op":"omit","ids":[k]}))?;
                let mut impact = segment["impact"].clone();
                if let Some(a) = impact["lost"].as_array_mut() {
                    a.retain(|x| x != k)
                }
                self.effects(ui, app, &impact);
            }
        }
        Ok(())
    }
    pub(super) fn heat(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        if app.desk.state["heat"]["available"] != true {
            caption(ui, t, tr("heatBad"));
            return Ok(());
        }
        let info = self.request(&app.desk, json!({"op":"heat","input":{"action":"inspect"}}))?;
        let enabled = info["enabled"] == true;
        let mut change = None;
        panel(ui, t, |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.label(
                    RichText::new(tr(if enabled {
                        "heatEnabled"
                    } else {
                        "heatDisabled"
                    }))
                    .font(bold(17.)),
                );
                if main_btn(ui, t, tr(if enabled { "heatOff" } else { "heatOn" })).clicked() {
                    change = Some(json!({"action":if enabled{"pause"}else{"enable"}}))
                }
                if ui.button(tr("heatClear")).clicked() {
                    self.form.toggle("clear", true)
                }
                if ui.button(tr("catalog")).clicked() {
                    self.jump("catalog", "")
                }
            });
            caption(
                ui,
                t,
                &format!(
                    "{}  {}",
                    tr("heatNotice"),
                    tr(if info["persistent"] == true {
                        "heatPersistent"
                    } else {
                        "heatTemporary"
                    })
                ),
            );
            if self.form.checked("clear") {
                ui.label(tr("heatClearHelp"));
                ui.horizontal_wrapped(|ui| {
                    if ui.button(tr("confirmClear")).clicked() {
                        change = Some(json!({"action":"clear"}))
                    }
                    if ui.button(tr("cancel")).clicked() {
                        self.form.toggle("clear", false)
                    }
                });
            }
        });
        ui.add_space(8.);
        if ui.available_width() > 810. {
            ui.columns(2, |cols| {
                self.history_queries(&mut cols[0], app, &info, &mut change);
                self.active_list(&mut cols[1], app, &info, &mut change)
            })?;
        } else {
            self.history_queries(ui, app, &info, &mut change);
            self.active_list(ui, app, &info, &mut change)?;
        }
        ui.collapsing(tr("heatHelp"), |ui| {
            caption(ui, t, tr("heatGuide"));
            caption(ui, t, tr("heatDecay"));
        });
        if let Some(mut next) = change {
            next["epoch"] = info["epoch"].clone();
            self.post(app, json!({"op":"heat","input":next}))?;
            self.target.clear();
            self.form = Fields::default();
            self.trail.clear();
        }
        Ok(())
    }
}
impl Studio {
    pub(crate) fn usage_controls(&self, ui: &mut Ui) -> Option<&'static str> {
        if self.desk.detail_candidate
            || self.desk.history
            || self.desk.state["heat"]["enabled"] != true
            || self.desk.historical()
            || self.desk.detail["card"]["readable"] != true
        {
            return None;
        }
        let mut action = None;
        let ticket = self.desk.detail_ticket.is_some();
        ui.add_space(10.);
        ui.horizontal_wrapped(|ui| {
            for k in ["used", "wrong", "mention", "associate"] {
                if (ticket || matches!(k, "mention" | "associate"))
                    && ui
                        .button(term("signals", k))
                        .on_hover_text(tr("heatOrderHint"))
                        .clicked()
                {
                    action = Some(k)
                }
            }
        });
        action
    }
    pub(crate) fn heat_mark(&mut self, kind: &str) {
        match self.desk.signal(kind) {
            Ok(value) => {
                if let Some(b) = self.return_to.as_mut() {
                    b.cache.clear()
                }
                self.say(format!(
                    "{}  ·  {}",
                    tr("saved"),
                    term("signals", value["kept"].as_str().unwrap_or(kind))
                ))
            }
            Err(e) => self.say(warning_text(e)),
        }
    }
}
