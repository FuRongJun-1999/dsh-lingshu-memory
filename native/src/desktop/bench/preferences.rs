//! 部件配置和只读对话预览共用会话配置。
use super::*;
impl Board {
    fn preview(&mut self, ui: &mut Ui, app: &Studio, question: &str, event: &str) -> Result<()> {
        let t = app.t;
        if main_btn(ui, t, tr("previewChat")).clicked() && !question.trim().is_empty() {
            self.output = app
                .desk
                .request(json!({"op":"chat_preview","event":event,"question":question.trim()}))?
        }
        if self.output.is_null() {
            return Ok(());
        }
        let packet = &self.output;
        caption(
            ui,
            t,
            &format!(
                "{} {} / {} {}   ·   {} {}",
                tr("chatUsed"),
                packet["used"],
                packet["limit"],
                tr("chars"),
                items(&packet["sources"]).len(),
                tr("spokenCount")
            ),
        );
        if packet["omitted_format"].as_u64().unwrap_or_default() > 0 {
            caption(
                ui,
                t,
                &format!("{}  {}", tr("chatOmitted"), packet["omitted_format"]),
            );
        }
        let body = s(&packet["prompt"]);
        if body.is_empty() {
            caption(
                ui,
                t,
                tr(if packet["status"] == "budget" {
                    "chatBudget"
                } else {
                    "chatEmpty"
                }),
            )
        } else {
            panel(ui, t, |ui| record_text(ui, t, body, 17.))
        }
        let ids = packet["sources"].clone();
        self.refs(ui, app, &ids);
        Ok(())
    }
    pub(super) fn settings(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let d = &app.desk;
        let mut parts = items(&d.state["plugins"])
            .iter()
            .filter(|p| p["enabled"] == true)
            .map(|p| s(&p["id"]).to_owned())
            .collect::<Vec<_>>();
        let mut modified = false;
        let mut paused = false;
        if self.page == "plugin" {
            heading(ui, t, tr("settingsHeading"));
            caption(ui, t, tr("partsHelp"));
            for p in items(&d.state["plugins"]) {
                let k = s(&p["id"]);
                let kinds = items(&p["kinds"])
                    .iter()
                    .map(|v| {
                        p["labels"][s(v)]
                            .as_str()
                            .unwrap_or_else(|| label_or("labels", s(v)))
                    })
                    .collect::<Vec<_>>()
                    .join("、");
                ui.horizontal_wrapped(|ui| {
                    let (r, _) = ui.allocate_exact_size(vec2(42., 42.), Sense::hover());
                    app.a.tile(ui.painter(), k, r.center(), 36., t);
                    let mut on = p["enabled"] == true;
                    if ui
                        .checkbox(&mut on, RichText::new(s(&p["label"])).font(bold(15.)))
                        .changed()
                    {
                        toggle(&mut parts, k);
                        modified = true
                    }
                    caption(ui, t, &kinds);
                });
            }
            ui.add_space(7.);
            ui.separator();
        }
        heading(ui, t, tr("chatTitle"));
        caption(ui, t, tr("chatHelp"));
        let mut level = s(&d.state["chat_level"]).to_owned();
        ui.horizontal_wrapped(|ui| {
            for (k, name) in [
                ("low", "chatLow"),
                ("medium", "chatMedium"),
                ("high", "chatHigh"),
            ] {
                modified |= ui
                    .selectable_value(
                        &mut level,
                        k.to_owned(),
                        format!(
                            "{}    {} {}",
                            tr(name),
                            d.state["chat_limits"][k],
                            tr("chars")
                        ),
                    )
                    .changed();
            }
        });
        let mut events = vec![];
        for c in d.cards().iter().filter(|c| {
            active(c)
                && c["part"] == "diary"
                && c["kind"] == "message"
                && c["origin"] == "stated"
                && c["role"] == "normal"
                && c["readable"] == true
        }) {
            let k = s(&c["event"]);
            if !events.contains(&(k, k)) {
                events.push((k, k))
            }
        }
        if d.historical() || events.is_empty() {
            caption(ui, t, tr("chatAvailable"));
        } else {
            if self.form.get("event").is_empty() {
                let start = d
                    .card(&self.target)
                    .map(|c| s(&c["event"]))
                    .filter(|k| events.contains(&(*k, *k)))
                    .unwrap_or(events[0].0);
                self.form.set("event", start)
            }
            ui.add_space(10.);
            ui.horizontal_wrapped(|ui| {
                ui.label(tr("event"));
                if choose(
                    ui,
                    "event",
                    self.form.val("event"),
                    &events,
                    tr("eventPick"),
                ) {
                    self.output = V::Null
                }
            });
            if self
                .form
                .memo(ui, "question", tr("chatPrompt"), 2)
                .changed()
            {
                self.output = V::Null
            }
            let question = self.form.get("question").to_owned();
            let event = self.form.get("event").to_owned();
            self.preview(ui, app, &question, &event)?;
        }
        if self.page == "plugin" {
            ui.add_space(15.);
            panel(ui, t, |ui| {
                ui.label(RichText::new(tr("workspaceStatus")).font(bold(16.)));
                caption(ui, t, tr("studioPrivacy"));
                if ui.button(tr("pauseNow")).clicked() {
                    modified = true;
                    paused = true
                }
            });
        } else if ui.button(tr("plugin")).clicked() {
            self.jump("plugin", "")
        }
        if modified {
            app.desk.request(
                json!({"op":"configure","enabled":parts,"paused":paused,"chat_level":level}),
            )?;
            app.desk.reload()?;
            app.return_to = None;
            let text = self.form.get("question").to_owned();
            let event = self.form.get("event").to_owned();
            *self = Self::open(self.page, &app.desk);
            if paused {
                self.go = Some(Navigate::Close)
            } else if app
                .desk
                .cards()
                .iter()
                .any(|r| r["event"] == event && r["part"] == "diary")
            {
                self.form.set("question", text);
                self.form.set("event", event)
            }
        }
        Ok(())
    }
}
