//! 显式登记、修订、权限开关和资料库选择。
use super::*;
use crate::filing::Filing;
#[derive(Default)]
pub enum Dialog {
    #[default]
    None,
    Library,
    Options,
    Details,
    Map,
    Write(Box<Draft>),
    Filing(Box<Filing>),
    Confirm(String),
    Discard(bench::Leave),
    Recovery(String),
}
impl Dialog {
    fn title(&self) -> &'static str {
        match self {
            Self::None => "",
            Self::Library => tr("location"),
            Self::Options => tr("options"),
            Self::Details => tr("details"),
            Self::Map => tr("map"),
            Self::Write(d) => tr(&d.op),
            Self::Filing(_) => label("catalog", "edit"),
            Self::Confirm(k) => label("buttons", k),
            Self::Discard(_) => tr("netDiscard"),
            Self::Recovery(_) => tr("modified"),
        }
    }
}
impl Studio {
    /// 功能名：绘制受控浮层。适用条件：用户已选择操作。
    /// 子功能：所有变更均须按按钮提交，拒绝后保留草稿。不适用条件：不自动同意撤回或归档。
    pub fn modal(&mut self, ctx: &Context) {
        if matches!(self.dialog, Dialog::None) {
            return;
        }
        let mut dlg = std::mem::take(&mut self.dialog);
        let mut close = false;
        let mut discard = false;
        let mut go = None;
        let mut pick = None;
        let t = self.t;
        let frame = Frame::window(&ctx.style())
            .inner_margin(23)
            .fill(if t.glass {
                t.paper.gamma_multiply(0.972)
            } else {
                t.paper
            });
        let resp = Modal::new(Id::new("modal")).frame(frame).show(ctx, |ui| {
            ui.set_width((ctx.content_rect().width() - 88.).min(
                if matches!(dlg, Dialog::Map | Dialog::Write(_) | Dialog::Filing(_)) {
                    680.
                } else {
                    510.
                },
            ));
            ui.horizontal(|ui| {
                ui.heading(dlg.title());
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui.button(tr("cancel")).clicked() {
                        close = true
                    }
                });
            });
            ui.separator();
            ScrollArea::vertical()
                .max_height(ctx.content_rect().height() - 160.)
                .show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    match &mut dlg {
                        Dialog::Library => {
                            if let Some(path) = self
                                .desk
                                .shared
                                .lock()
                                .ok()
                                .and_then(|s| s.path().map(|p| p.display().to_string()))
                            {
                                ui.label(path);
                            }
                            ui.label(tr("switchHelp"));
                            ui.add_space(6.);
                            for k in ["choose", "practice", "init"] {
                                if ui
                                    .add_sized([ui.available_width(), 38.], Button::new(tr(k)))
                                    .clicked()
                                {
                                    go = Some(k)
                                }
                            }
                            ui.label(RichText::new(tr("newHelp")).size(13.).color(t.muted));
                        }
                        Dialog::Options => {
                            ui.horizontal(|ui| {
                                if ui.selectable_label(!t.dark, tr("light")).clicked() && t.dark
                                    || ui.selectable_label(t.dark, tr("dark")).clicked() && !t.dark
                                {
                                    self.go("tone")
                                }
                                if ui.selectable_label(t.glass, tr("glass")).clicked() {
                                    self.go("glass")
                                }
                            });
                            if ui
                                .add(
                                    Slider::new(&mut self.font, 15.0..=27.)
                                        .step_by(1.)
                                        .text(tr("zoom")),
                                )
                                .changed()
                            {
                                self.save_style()
                            }
                            ui.separator();
                            ui.horizontal_wrapped(|ui| {
                                ui.label(tr("searchMode"));
                                for k in ["related", "exact", "broad"] {
                                    if ui
                                        .selectable_value(&mut self.desk.mode, k.into(), tr(k))
                                        .changed()
                                    {
                                        self.go("search")
                                    }
                                }
                            });
                            if ui.checkbox(&mut self.desk.history, tr("history")).changed() {
                                self.go("search")
                            }
                            ui.label(tr("historyInfo"));
                            ui.checkbox(&mut self.as_known, tr("dateChoice"));
                            ui.horizontal(|ui| {
                                ui.add(
                                    TextEdit::singleline(&mut self.date)
                                        .hint_text(tr("dateHint"))
                                        .desired_width(125.),
                                );
                                let apply = ui.button(tr("apply")).clicked();
                                let today = ui.button(tr("current")).clicked();
                                if apply || today {
                                    if today {
                                        self.date.clear()
                                    }
                                    let res = self.desk.view_date(&self.date, self.as_known);
                                    if res.is_ok() {
                                        close = true
                                    }
                                    self.done(res);
                                }
                            });
                            ui.separator();
                            if ui.button(tr("browser")).clicked() {
                                go = Some("web")
                            }
                            if let Some(server) = &self.web {
                                let url = server.url().to_owned();
                                ui.label(RichText::new(tr("addressHint")).size(13.).color(t.muted));
                                ui.horizontal_wrapped(|ui| {
                                    if ui.button(tr("copyUrl")).clicked() {
                                        ctx.copy_text(url);
                                        self.say(tr("copied"))
                                    }
                                    if ui.button(tr("stopWeb")).clicked() {
                                        self.web = None
                                    }
                                });
                            }
                            if ui.button(tr("stop")).clicked() {
                                go = Some("pause")
                            }
                        }
                        Dialog::Details => {
                            let d = &self.desk.detail;
                            let c = &d["card"];
                            ui.label(RichText::new(s(&c["title"])).font(song(23.)));
                            Grid::new("info")
                                .num_columns(2)
                                .min_col_width(92.)
                                .show(ui, |ui| {
                                    for (k, key) in [
                                        ("event", "event"),
                                        ("source", "source"),
                                        ("occurred", "time"),
                                        ("known", "known"),
                                        ("due", "due"),
                                        ("until", "until"),
                                    ] {
                                        if let Some(val) = c[key].as_str() {
                                            ui.label(tr(k));
                                            ui.label(val);
                                            ui.end_row();
                                        }
                                    }
                                    ui.label(tr("status"));
                                    ui.label(format!(
                                        "{} · {}",
                                        label("statuses", s(&c["use"])),
                                        bench::trust_text("reason", s(&d["trust"]["status"]))
                                    ));
                                    ui.end_row();
                                });
                            ui.separator();
                            ui.label(s(&d["body"]));
                            filing::summary(ui, &d["filing"]);
                            ui.separator();
                            ui.horizontal_wrapped(|ui| {
                                let live = c["state"] == "live";
                                let available = live && c["archived"] == false;
                                let writable = self.can_write() && available;
                                let kind = s(&c["kind"]);
                                for k in [
                                    "copy",
                                    "traceTool",
                                    "atlas",
                                    "map",
                                    "reading",
                                    "notebook",
                                    "events",
                                    "planner",
                                    "episodes",
                                    "working",
                                    "evolution",
                                    "life",
                                    "network",
                                ] {
                                    let allowed = match k {
                                        "copy" | "traceTool" => true,
                                        "map" => live,
                                        "atlas" | "reading" => available,
                                        "life" | "network" => {
                                            available && self.desk.state[k] == true
                                        }
                                        "notebook" => {
                                            self.can_write()
                                                && self.desk.state[k] == true
                                                && (available
                                                    || d["notes"].as_u64().is_some_and(|n| n > 0))
                                        }
                                        "events" => {
                                            writable
                                                && self.desk.state[k] == true
                                                && c["readable"] == true
                                                && matches!(
                                                    kind,
                                                    "event"
                                                        | "message"
                                                        | "goal"
                                                        | "promise"
                                                        | "agreement"
                                                        | "claim"
                                                )
                                        }
                                        "working" => {
                                            writable
                                                && self.desk.state[k] == true
                                                && kind == "goal"
                                                && c["readable"] == true
                                        }
                                        "episodes" => {
                                            writable
                                                && self.desk.state[k] == true
                                                && kind == "trial"
                                                && c["readable"] == true
                                        }
                                        "planner" => {
                                            writable
                                                && self.desk.state[k] == true
                                                && matches!(
                                                    kind,
                                                    "goal" | "promise" | "agreement" | "event"
                                                )
                                        }
                                        _ => writable,
                                    };
                                    if !allowed {
                                        continue;
                                    }
                                    if ui.button(tr(k)).clicked() {
                                        go = Some(k)
                                    }
                                }
                                if self.can_write() {
                                    if c["state"] == "live"
                                        && c["archived"] == false
                                        && ui.button(label("catalog", "edit")).clicked()
                                    {
                                        go = Some("file")
                                    }
                                    if c["can_override"] == true
                                        && ui.button(label("recall", "action")).clicked()
                                    {
                                        go = Some("override")
                                    }
                                    if available && ui.button(tr("challenge")).clicked() {
                                        go = Some("challenge")
                                    }
                                    if available
                                        && c["kind"] != "trial"
                                        && c["override_of"].is_null()
                                    {
                                        for k in ["edit", "change"] {
                                            if ui.button(tr(k)).clicked() {
                                                go = Some(k)
                                            }
                                        }
                                    }
                                    if c["kind"] == "promise"
                                        && available
                                        && ui.button(tr("close")).clicked()
                                    {
                                        go = Some("close")
                                    }
                                    let a = if c["archived"] == true {
                                        "restore"
                                    } else {
                                        "archive"
                                    };
                                    for k in [a, "withdraw"] {
                                        if k != "withdraw"
                                            && (!live || c["role"] == "duty" && k == "archive")
                                        {
                                            continue;
                                        }
                                        if ui.button(tr(k)).clicked() {
                                            go = Some(k)
                                        }
                                    }
                                }
                            });
                        }
                        Dialog::Map => {
                            for c in self.desk.cards().iter().filter(|c| {
                                c["paths"].as_array().is_some_and(|a| !a.is_empty())
                                    && c["state"] == "live"
                            }) {
                                let k = s(&c["id"]);
                                ui.horizontal_wrapped(|ui| {
                                    if ui
                                        .selectable_label(
                                            k == self.desk.id(),
                                            RichText::new(s(&c["title"])).font(bold(15.)),
                                        )
                                        .clicked()
                                    {
                                        pick = Some(k.to_owned())
                                    }
                                    ui.label(label("statuses", s(&c["belief"])));
                                });
                                for p in c["paths"].as_array().unwrap() {
                                    ui.horizontal_wrapped(|ui| {
                                        ui.label(
                                            RichText::new(format!(
                                                "↳  {}",
                                                label("statuses", s(&p["state"]))
                                            ))
                                            .color(t.muted),
                                        );
                                        for refid in p["refs"].as_array().into_iter().flatten() {
                                            let id = s(refid);
                                            if let Some(row) = self.desk.card(id)
                                                && ui.button(s(&row["title"])).clicked()
                                            {
                                                pick = Some(id.to_owned())
                                            }
                                        }
                                    });
                                }
                                ui.separator();
                            }
                        }
                        Dialog::Discard(_) => {
                            ui.label(tr("discardHint"));
                            discard = bench::main_btn(ui, t, tr("netDiscard")).clicked();
                        }
                        Dialog::Recovery(text) => {
                            ui.label(tr("recoverHint"));
                            ui.add(
                                TextEdit::multiline(&mut text.as_str())
                                    .desired_width(f32::INFINITY),
                            );
                            if ui.button(tr("copy")).clicked() {
                                ctx.copy_text(text.clone());
                                self.say(tr("copied"));
                            }
                        }
                        Dialog::Confirm(k) => {
                            ui.label(s(&self.desk.detail["card"]["title"]));
                            ui.label(label("operations", k));
                            ui.add_space(10.);
                            if ui.button(label("buttons", k)).clicked() {
                                let c = json!({"op":k,"target":self.desk.id()});
                                let res = self.desk.submit(c, false);
                                close = res.is_ok();
                                self.done(res)
                            }
                        }
                        Dialog::Filing(f) => {
                            ui.label(
                                RichText::new(s(&self.desk.detail["card"]["title"]))
                                    .font(song(20.)),
                            );
                            match f.show(ui, &self.desk) {
                                Ok(()) => {
                                    if bench::main_btn(ui, t, label("catalog", "store")).clicked() {
                                        let res = f.submit(&mut self.desk);
                                        close = res.is_ok();
                                        if close {
                                            self.say(label("catalog", "savedEdit"))
                                        }
                                        self.done(res)
                                    }
                                }
                                Err(e) => {
                                    ui.label(label("errors", e));
                                }
                            }
                        }
                        Dialog::Write(d) => {
                            if d.show(ui, &self.desk) {
                                let res = d.submit(&mut self.desk);
                                close = res.is_ok();
                                if close {
                                    if let Some(b) = &mut self.bench {
                                        b.after_draft(&self.desk)
                                    }
                                    self.say(tr("ok"))
                                }
                                self.done(res)
                            }
                        }
                        Dialog::None => {}
                    }
                });
        });
        if discard && let Dialog::Discard(next) = dlg {
            self.discard_edit(next)
        } else if let Some(k) = pick {
            self.read(&k)
        } else if let Some(id) = go {
            self.dialog = dlg;
            self.go(id)
        } else if !(close
            || resp.should_close()
                && !matches!(
                    dlg,
                    Dialog::Write(_) | Dialog::Filing(_) | Dialog::Recovery(_)
                ))
        {
            self.dialog = dlg
        }
    }
}
