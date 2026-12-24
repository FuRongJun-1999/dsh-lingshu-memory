//! 今日回顾与通用影响清单。使用快照中的评分区间、责任、净节省和复核状态。
use super::*;
use chrono::{Days, NaiveDate};
pub(super) fn number(v: &V) -> String {
    if let Some(n) = v.as_f64() {
        format!("{n:.2}")
            .trim_end_matches('0')
            .trim_end_matches('.')
            .to_owned()
    } else {
        label("statuses", "unknown").to_owned()
    }
}
pub(super) fn score(v: &V) -> String {
    let low = number(&v["low"]);
    let high = number(&v["high"]);
    if low == high {
        low
    } else {
        format!("{low}–{high}")
    }
}
impl Board {
    pub(super) fn date_strip(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<bool> {
        let current = s(&app.desk.state["at"]);
        let day = current.parse::<NaiveDate>().map_err(|_| "date")?;
        let historical = app.desk.historical();
        let mut as_known = app.desk.as_known;
        if self.form.get("at").is_empty() {
            self.form.set("at", current)
        }
        let mut target = None;
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("prevDay")).clicked() {
                target = day.checked_sub_days(Days::new(1)).map(|d| d.to_string())
            }
            let rx = ui.add(
                TextEdit::singleline(self.form.val("at"))
                    .desired_width(106.)
                    .margin(Margin::symmetric(10, 7)),
            );
            if ui.button(tr("apply")).clicked()
                || rx.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter))
            {
                target = Some(self.form.get("at").to_string())
            }
            if historical {
                if ui.button(tr("nextDay")).clicked() {
                    target = day.checked_add_days(Days::new(1)).map(|d| d.to_string())
                }
                if ui.button(tr("todayLabel")).clicked() {
                    target = Some(String::new())
                }
            }
            if ui.checkbox(&mut as_known, tr("dateChoice")).changed() {
                target = Some(current.to_owned())
            }
        });
        if let Some(next) = target {
            self.form.set("at", "");
            app.desk.view_date(&next, as_known)?;
            let mode = self.form.checked("byNote");
            *self = Self::open(self.page, &app.desk);
            self.form.toggle("byNote", mode);
            ui.ctx().request_repaint();
            return Ok(true);
        }
        Ok(false)
    }
    pub(super) fn effects(&mut self, ui: &mut Ui, app: &Studio, impact: &V) {
        ui.label(
            RichText::new(format!(
                "{}  {} {}",
                tr("netMinutes"),
                number(&impact["minutes"]),
                tr("minutes")
            ))
            .color(app.t.pine)
            .font(bold(16.)),
        );
        caption(ui, app.t, tr("impactHint"));
        let mut used = BTreeSet::new();
        for k in [
            "duties",
            "keepsakes",
            "checks",
            "lost",
            "goal_cards",
            "unpriced",
        ] {
            let ids = items(&impact[k])
                .iter()
                .filter_map(V::as_str)
                .filter(|id| k != "lost" || !used.contains(id))
                .collect::<Vec<_>>();
            if ids.is_empty() {
                continue;
            }
            used.extend(ids.iter().copied());
            caption(
                ui,
                app.t,
                &format!(
                    "{}   {}",
                    tr(if k == "lost" { "lostLabel" } else { k }),
                    ids.len()
                ),
            );
            ui.horizontal_wrapped(|ui| {
                for id in ids {
                    if let Some(c) = app.desk.card(id) {
                        if ui.button(title(c)).clicked() {
                            self.read(id)
                        }
                    } else {
                        caption(ui, app.t, tr("blockedRead"))
                    }
                }
            });
        }
    }
    pub(super) fn pending(&mut self, ui: &mut Ui, app: &Studio, always: bool) {
        let f = &app.desk.state["followups"];
        let entries = items(&f["entries"]);
        let skills = items(&f["skills"]);
        let n = entries.len() + skills.len();
        if n == 0 {
            if always {
                caption(ui, app.t, tr("noPending"))
            }
            return;
        }
        heading(ui, app.t, &format!("{}  ·  {n}", tr("reviewCount")));
        for item in entries
            .iter()
            .filter(|i| i["status"] == "review")
            .chain(skills)
            .chain(entries.iter().filter(|i| i["status"] == "alternative"))
        {
            let k = s(&item["id"]);
            let (name, why) = if let Some(name) = item["name"].as_str() {
                (name, tr("reviewSkill"))
            } else {
                (
                    app.desk.card(k).map_or(k, title),
                    tr(if item["status"] == "alternative" {
                        "alternative"
                    } else {
                        "reviewClaim"
                    }),
                )
            };
            if ui.button(name).clicked() {
                self.jump("evolution", k)
            }
            caption(ui, app.t, why)
        }
    }
    fn insights(&mut self, ui: &mut Ui, app: &Studio) {
        let d = &app.desk;
        let t = app.t;
        let day = &d.state["day"];
        self.pending(ui, app, false);
        let mut peaks = items(&day["strongest"])
            .iter()
            .filter_map(|v| d.card(s(v)))
            .filter(|x| active(x))
            .collect::<Vec<_>>();
        peaks.sort_by(|a, b| {
            b["score"]["low"]
                .as_f64()
                .partial_cmp(&a["score"]["low"].as_f64())
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        if let Some(peak) = peaks.first() {
            panel(ui, t, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(tr("strongest")).font(bold(16.)));
                    ui.label(
                        RichText::new(score(&peak["score"]))
                            .font(bold(17.))
                            .color(t.pine),
                    );
                });
                if ui.link(title(peak)).clicked() {
                    self.read(s(&peak["id"]))
                }
                let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 7.), Sense::hover());
                ui.painter().rect_filled(r, 4, t.edge);
                let mut x = r.left();
                for (key, factor, color) in [
                    ("novelty", 0.7, t.pine),
                    ("deviation", 0.3, t.accent("contacts")),
                ] {
                    let width = (peak["score"][key].as_f64().unwrap_or_default() as f32 * factor)
                        .clamp(0., 1.)
                        * r.width();
                    if width > 0. {
                        ui.painter().rect_filled(
                            Rect::from_min_size(pos2(x, r.top()), vec2(width, r.height())),
                            4,
                            color,
                        );
                    }
                    x += width;
                }
                caption(
                    ui,
                    t,
                    &format!(
                        "{} {}    {} {}",
                        tr("novelty"),
                        number(&peak["score"]["novelty"]),
                        tr("deviation"),
                        number(&peak["score"]["deviation"])
                    ),
                );
                if peaks.len() > 1 {
                    ui.collapsing(format!("{}  {}", tr("candidates"), peaks.len() - 1), |ui| {
                        for c in &peaks[1..] {
                            self.note(ui, app, s(&c["id"]))
                        }
                    });
                }
            });
        }
        ui.add_space(5.);
        panel(ui, t, |ui| {
            let impact = &day["impact"];
            ui.label(RichText::new(tr("forgetDay")).font(bold(16.)));
            caption(
                ui,
                t,
                &format!(
                    "{} {}   ·   {} {}",
                    tr("duties"),
                    items(&impact["duties"]).len(),
                    tr("keepsakes"),
                    items(&impact["keepsakes"]).len()
                ),
            );
            ui.collapsing(tr("impactDetails"), |ui| self.effects(ui, app, impact));
        });
        let mut promises = d
            .cards()
            .iter()
            .filter(|r| active(r) && r["kind"] == "promise" && r["due"].is_string())
            .collect::<Vec<_>>();
        promises.sort_by_key(|r| s(&r["due"]));
        if !promises.is_empty() {
            heading(ui, t, tr("pendingPromise"));
            for c in promises {
                if ui.link(title(c)).clicked() {
                    self.read(s(&c["id"]))
                }
                let overdue = s(&c["due"]) < s(&d.state["valid_at"]);
                caption(
                    ui,
                    t,
                    &format!(
                        "{}  {}",
                        datetime(&c["due"]),
                        if overdue { tr("reviewCount") } else { "" }
                    ),
                );
            }
        }
    }
    pub(super) fn daily(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        if self.date_strip(app, ui)? {
            return Ok(());
        }
        let d = &app.desk;
        let t = app.t;
        let keys = items(&d.state["day"]["keys"])
            .iter()
            .map(s)
            .collect::<BTreeSet<_>>();
        let mut rows = d
            .cards()
            .iter()
            .filter(|r| active(r) && keys.contains(s(&r["id"])))
            .collect::<Vec<_>>();
        rows.sort_by_key(|c| std::cmp::Reverse(s(&c["time"])));
        let mut grouped = Vec::<(&str, Vec<&V>)>::new();
        let mut positions = HashMap::new();
        for &c in &rows {
            let key = s(&c["event"]);
            let j = *positions.entry(key).or_insert_with(|| {
                grouped.push((key, Vec::new()));
                grouped.len() - 1
            });
            grouped[j].1.push(c);
        }
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 124.), Sense::hover());
        let p = ui.painter();
        app.a.banner(p, r, t, 14);
        let start = r.left_center() + vec2(26., 0.);
        let ink = if t.dark { Color32::WHITE } else { t.ink };
        cut(
            p,
            start - vec2(0., 33.),
            r.width() - 45.,
            &s(&d.state["at"]).replace('-', " . "),
            regular(13.),
            ink,
        );
        cut(
            p,
            start - vec2(0., 3.),
            r.width() - 45.,
            tr("dailyTitle"),
            song(26.),
            ink,
        );
        let summary = format!(
            "{} {}    ·    {} {}    ·    {} {}",
            grouped.len(),
            tr("eventsCount"),
            rows.len(),
            tr("counted"),
            rows.iter().filter(|r| r["score"].is_object()).count(),
            tr("spokenCount")
        );
        cut(
            p,
            start + vec2(0., 33.),
            r.width() - 45.,
            &summary,
            regular(14.),
            ink,
        );
        ui.add_space(10.);
        let timeline = |b: &mut Self, ui: &mut Ui| {
            let mut by_note = b.form.checked("byNote");
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new(tr("timeline")).font(bold(17.)));
                ui.selectable_value(&mut by_note, false, tr("byEvent"));
                ui.selectable_value(&mut by_note, true, tr("byNote"));
            });
            b.form.toggle("byNote", by_note);
            if rows.is_empty() {
                caption(ui, t, tr("noItems"))
            }
            let line = |b: &mut Self, ui: &mut Ui, c: &V| {
                if entry(ui, app, c, false).clicked() {
                    b.read(s(&c["id"]))
                }
            };
            if by_note {
                for c in &rows {
                    line(b, ui, c)
                }
            } else {
                for (k, list) in &grouped {
                    let head = list
                        .iter()
                        .find(|c| c["kind"] == "message")
                        .unwrap_or(&list[0]);
                    let state = if list.iter().any(|v| v["use"] != "ready") {
                        tr("reviewCount")
                    } else if list.iter().any(|v| v["role"] == "duty") {
                        label("marks", "duty")
                    } else {
                        ""
                    };
                    caption(
                        ui,
                        t,
                        &format!("{}   ·   {} {}   {}", k, list.len(), tr("counted"), state),
                    );
                    line(b, ui, head);
                    if list.len() > 1 {
                        ui.push_id(k, |ui| {
                            ui.collapsing(tr("moreItems"), |ui| {
                                for c in list.iter().filter(|c| c["id"] != head["id"]) {
                                    line(b, ui, c)
                                }
                            })
                        });
                    }
                }
            }
            ui.horizontal_wrapped(|ui| {
                if ui.button(tr("allRecords")).clicked() {
                    b.go = Some(Navigate::Section("reader"))
                }
                for k in ["map", "atlas"] {
                    if ui.button(tr(k)).clicked() {
                        b.jump(k, "")
                    }
                }
            });
        };
        if ui.available_width() >= 745. {
            ui.columns(2, |cols| {
                timeline(self, &mut cols[0]);
                self.insights(&mut cols[1], app)
            });
        } else {
            timeline(self, ui);
            ui.separator();
            self.insights(ui, app)
        }
        Ok(())
    }
}
