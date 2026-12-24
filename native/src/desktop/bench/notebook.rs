//! 阅读笔记、会话时间线和续接单。引文只从当前原文的确切字符区间取得。
use super::*;
use crate::filing::Identity;
use lingshu_native::NOTE_CATEGORIES;
use std::{fs::OpenOptions, io::Write};
fn nb(k: &str) -> &'static str {
    label("notebook", k)
}
fn note_state(k: &str) -> &str {
    match k {
        "retold" => tr("noteRetold"),
        "moved" => tr("noteMoved"),
        "disputed" => cat("disputed"),
        "done" | "review" => nb(k),
        "current" => label("statuses", "live"),
        _ => label_or("statuses", k),
    }
}
fn category_options(all: bool) -> Vec<(&'static str, &'static str)> {
    let mut opts = vec![];
    if all {
        opts.push(("", tr("noteAll")))
    }
    opts.extend(NOTE_CATEGORIES.into_iter().map(|k| (k, nb(k))));
    opts
}
fn heading_value(v: &V) -> V {
    if v["id"].is_string() {
        json!({"name":v["name"],"id":v["id"]})
    } else {
        V::Null
    }
}
fn show_quote(ui: &mut Ui, t: Paint, msg: &str) {
    Frame::new()
        .inner_margin(Margin::symmetric(15, 9))
        .fill(t.paper.gamma_multiply(0.62))
        .corner_radius(9)
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            record_text(ui, t, msg, 16.)
        });
}
fn doc_time(v: &V) -> String {
    lingshu_native::instant(s(v))
        .map(|x| {
            x.with_timezone(&chrono::FixedOffset::east_opt(8 * 3600).unwrap())
                .format("%Y-%m-%d %H:%M")
                .to_string()
        })
        .unwrap_or_else(|_| datetime(v))
}
impl Fields {
    pub(super) fn note_input(&self, op: &str, heading: &V) -> Result<V> {
        let comment = json!({"category":self.get("class"),"remark":self.get("remark").trim(),"locator":self.get("locator").trim(),"follow":self.get("follow").trim(),"done":self.checked("processed")});
        let mut q = json!({"action":op,"comment":comment});
        match op {
            "paste" => {
                let body = self.get("text");
                let name = self.get("name").trim();
                let heading = if name.is_empty() {
                    body.trim()
                        .lines()
                        .next()
                        .unwrap_or("")
                        .split_whitespace()
                        .collect::<Vec<_>>()
                        .join(" ")
                        .chars()
                        .take(36)
                        .collect::<String>()
                        .trim()
                        .to_string()
                } else {
                    name.into()
                };
                q["body"] = json!(body);
                q["title"] = json!(heading)
            }
            "clip" => {
                q["target"] = json!(self.get("source-id"));
                q["start"] = json!(self.count("offset-in-text"));
                q["quote"] = json!(self.get("quote"))
            }
            "edit" => q["id"] = json!(self.get("entry")),
            _ => return Err("action"),
        }
        if !heading.is_null() {
            q["session"] = heading.clone()
        }
        Ok(q)
    }
    pub(super) fn resume_query(&self, x: &V) -> V {
        let selected = if self.selected.is_empty() {
            items(&x["entries"])
                .iter()
                .map(|v| s(&v["id"]).to_string())
                .collect()
        } else {
            self.selected.clone()
        };
        json!({"op":"work","input":{"action":"resume_session","session":self.get("session"),"limit":50,"selected":selected,"max_bytes":self.get("budget").parse::<u64>().unwrap_or(16384),"include_retold":self.checked("retold")}})
    }
}
impl Board {
    pub(super) fn set_book(&mut self, sid: &str) {
        self.form = Fields::default();
        self.form.set("session", sid);
        self.form.toggle("started", true);
        self.target.clear();
        self.filter.clear();
        self.identity = None;
        self.switch_mode("")
    }
    pub(super) fn note_data(&mut self, d: &Reader) -> Result<Arc<V>> {
        let mut q = json!({"action":"notebook","offset":self.form.count("offset"),"limit":12,"phrase":self.filter.trim()});
        if !self.target.is_empty() {
            q["target"] = json!(self.target)
        }
        for k in ["session", "state", "category"] {
            if !self.form.get(k).is_empty() {
                q[k] = json!(self.form.get(k))
            }
        }
        if !q["session"].is_null() && !self.form.get("start").is_empty() {
            q["start"] = json!(self.form.count("start"))
        }
        self.work(d, q)
    }
    pub(super) fn note_apply(&mut self, app: &mut Studio, input: V) -> Result<()> {
        self.commit(app, json!({"action":"notebook_edit","input":input}))?;
        self.form.selected.clear();
        if matches!(s(&input["action"]), "mark" | "unmark") {
            self.form.set("start", "")
        }
        self.identity = None;
        Ok(())
    }
    fn note_start(&mut self, desk: &Reader, op: &str, r: &V, session: &V) {
        let comment = &r["comment"];
        self.form.load(comment, &["remark", "locator", "follow"]);
        self.form.set("name", "");
        self.form.set("text", "");
        self.form
            .set("class", comment["category"].as_str().unwrap_or("key"));
        self.form.toggle("processed", comment["done"] == true);
        self.form.set("entry", s(&r["id"]));
        self.form.set("source-id", s(&r["target"]));
        self.form.set("quote", s(&r["quote"]));
        self.form.set(
            "offset-in-text",
            r["start"].as_u64().unwrap_or_default().to_string(),
        );
        let editable = match op {
            "edit" => {
                r["filed_session"].is_null()
                    && r["status"] != "moved"
                    && desk.card(s(&r["target"])).is_some_and(active)
            }
            "clip" => session.is_null(),
            _ => true,
        };
        self.identity = editable.then(|| Identity::from(&heading_value(session)));
        self.output = V::Null;
        self.switch_mode(op)
    }
    pub(super) fn notebook(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        if !self.form.checked("started") {
            self.form.toggle("started", true);
            if let Some(session) = self.incoming["session"].as_str() {
                self.form.set("session", session)
            }
            if self.incoming["clip"].is_object() {
                let input = self.incoming["clip"].take();
                self.note_start(
                    &app.desk,
                    "clip",
                    &input,
                    &app.desk.detail["filing"]["session"],
                );
            }
        }
        if matches!(self.mode.as_str(), "clip" | "paste" | "edit") {
            return self.note_editor(app, ui);
        }
        let x = match self.note_data(&app.desk) {
            Err("session_missing") => {
                caption(ui, t, tr("noteMissingSession"));
                if ui.button(nb("all")).clicked() {
                    self.set_book("")
                }
                return Ok(());
            }
            result => result?,
        };
        let session = self.form.get("session").to_owned();
        let current = by_id(&x["sessions"], &session).unwrap_or(&V::Null);
        let tl = &x["timeline"];
        if self.mode.is_empty() {
            self.mode = if !session.is_empty() && current["notes"] == 0 {
                "log"
            } else {
                "clips"
            }
            .into()
        }
        if self.mode == "preview" {
            return self.note_preview(app, ui, &x, current);
        }
        let log = self.mode == "log";
        let paste = items(&app.desk.state["plugins"]).iter().any(|p| {
            p["id"] == "diary"
                && p["enabled"] == true
                && p["filing"] == true
                && member(&p["kinds"], "message")
        });
        let mut native = false;
        let mut new_session = None;
        let mut next = "";
        ui.horizontal_wrapped(|ui| {
            if paste
                && main_btn(
                    ui,
                    t,
                    if session.is_empty() {
                        nb("paste")
                    } else {
                        nb("append")
                    },
                )
                .clicked()
            {
                next = "paste"
            }
            if !session.is_empty() {
                if paste && ui.button(tr("noteRecord")).clicked() {
                    native = true
                }
                if !log
                    && (!items(&x["entries"]).is_empty() || !self.form.selected.is_empty())
                    && ui.button(nb("make")).clicked()
                {
                    next = "preview"
                }
            }
            if !self.target.is_empty() {
                if let Some(c) = app.desk.card(&self.target)
                    && active(c)
                    && ui.button(nb("clip")).clicked()
                {
                    next = "clip"
                }
                if ui.button(nb("all")).clicked() {
                    new_session = Some(String::new())
                }
            }
        });
        if !next.is_empty() {
            if next == "paste" {
                self.note_start(&app.desk, "paste", &V::Null, current)
            } else if next == "clip" {
                let d = self.request(&app.desk, json!({"op":"detail","id":self.target}))?;
                self.note_start(
                    &app.desk,
                    "clip",
                    &json!({"target":self.target,"start":0,"quote":d["body"]}),
                    &d["filing"]["session"],
                )
            } else {
                self.form.set("budget", "16384");
                self.form.toggle("retold", false);
                self.switch_mode("preview")
            }
            return Ok(());
        }
        if native {
            let mut draft = Draft::new(&app.desk, "new")?;
            draft.continuation(&heading_value(current));
            app.dialog = Dialog::Write(Box::new(draft));
            return Ok(());
        }
        if !items(&x["sessions"]).is_empty() {
            ui.add_space(5.);
            ui.horizontal_wrapped(|ui| {
                ui.label(cat("session"));
                if items(&x["sessions"]).len() > 6 {
                    ui.add(
                        TextEdit::singleline(self.form.val("session-search"))
                            .hint_text(tr("noteLook"))
                            .desired_width(185.),
                    );
                }
                let term = self.form.get("session-search").trim().to_lowercase();
                let groups = items(&x["sessions"])
                    .iter()
                    .filter(|r| {
                        term.is_empty()
                            || r["id"] == session
                            || s(&r["name"]).to_lowercase().contains(&term)
                            || s(&r["id"]).to_lowercase().contains(&term)
                    })
                    .map(|r| {
                        (
                            s(&r["id"]),
                            format!("{}   ·   {}    #{}", s(&r["name"]), r["notes"], s(&r["id"])),
                        )
                    })
                    .collect::<Vec<_>>();
                let mut opts = vec![("", nb("all"))];
                opts.extend(groups.iter().map(|(k, name)| (*k, name.as_str())));
                let mut chosen = session.clone();
                if choose(ui, "group", &mut chosen, &opts, nb("all")) {
                    new_session = Some(chosen)
                }
            });
        }
        if let Some(sid) = new_session {
            self.set_book(&sid);
            return Ok(());
        }
        if !self.target.is_empty() {
            if let Some(c) = app.desk.card(&self.target)
                && ui.link(title(c)).clicked()
            {
                self.read(s(&c["id"]))
            }
        } else if !current.is_null() {
            panel(ui, t, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(s(&current["name"])).font(song(21.)));
                    caption(
                        ui,
                        t,
                        &format!("#{}  ·  {} {}", session, current["count"], tr("counted")),
                    );
                });
                if let Some(k) = tl["position"].as_str() {
                    ui.horizontal_wrapped(|ui| {
                        caption(
                            ui,
                            t,
                            &format!(
                                "{}  {}  ·  {}  {} {}",
                                tr("notePosition"),
                                tl["index"].as_u64().unwrap_or(0) + 1,
                                tr("noteMore"),
                                tl["newer"],
                                tr("counted")
                            ),
                        );
                        if ui
                            .link(app.desk.card(k).map_or(nb("original"), title))
                            .clicked()
                        {
                            self.read(k)
                        }
                        if ui.button(tr("noteContinue")).clicked() {
                            self.form.set("start", "");
                            self.switch_mode("log")
                        }
                    });
                }
                tags(
                    ui,
                    &mut self.mode,
                    &[("clips", tr("noteLabel")), ("log", nb("records"))],
                );
            });
        }
        if self.mode == "log" {
            self.timeline(app, ui, tl, &session)
        } else {
            self.note_list(app, ui, &x, &session)
        }
    }
    fn timeline(&mut self, app: &mut Studio, ui: &mut Ui, tl: &V, sid: &str) -> Result<()> {
        let t = app.t;
        caption(ui, t, tr("noteLog"));
        if app.desk.state["demo"] != true {
            caption(ui, t, tr("noteNew"))
        }
        let start = tl["start"].as_u64().unwrap_or_default();
        let total = tl["total"].as_u64().unwrap_or_default();
        if start > 0 && ui.button(tr("noteEarlier")).clicked() {
            self.form.set("start", start.saturating_sub(12).to_string())
        }
        for (i, r) in items(&tl["rows"]).iter().enumerate() {
            let marked = tl["position"] == r["target"];
            let k = s(&r["target"]);
            let mut save = false;
            ui.horizontal_wrapped(|ui| {
                ui.label(format!("{}.", start + 1 + i as u64));
                if ui.selectable_label(marked, title(r)).clicked() {
                    self.read(k)
                }
                caption(
                    ui,
                    t,
                    &format!(
                        "{}   ·   {} {}",
                        doc_time(&r["time"]),
                        tr("batch"),
                        r["revision"]
                    ),
                );
                save = ui
                    .button(if marked { tr("noteUnmark") } else { nb("mark") })
                    .clicked();
            });
            if save {
                self.note_apply(
                    app,
                    if marked {
                        json!({"action":"unmark","session":sid})
                    } else {
                        json!({"action":"mark","session":sid,"target":k})
                    },
                )?;
                return Ok(());
            }
            ui.separator();
        }
        if start + 12 < total && ui.button(tr("noteLater")).clicked() {
            self.form.set("start", (start + 12).to_string());
            self.generation += 1
        }
        Ok(())
    }

    fn note_list(&mut self, app: &mut Studio, ui: &mut Ui, x: &V, session: &str) -> Result<()> {
        let t = app.t;
        let mut changed = field(ui, "phrase", &mut self.filter, tr("noteSearch")).changed();
        ui.horizontal_wrapped(|ui| {
            changed |= self
                .form
                .options(ui, "category", &category_options(true), tr("noteAll"));
            changed |= self.form.options(
                ui,
                "state",
                &[
                    ("all", tr("noteStatus")),
                    ("open", tr("noteOpen")),
                    ("done", nb("done")),
                    ("review", nb("review")),
                ],
                tr("noteStatus"),
            );
            if ui.button(tr("clearFilters")).clicked() {
                self.filter.clear();
                self.form.set("category", "");
                self.form.set("state", "");
                self.target.clear();
                changed = true
            }
        });
        if changed {
            self.form.set("offset", "0");
            self.form.selected.clear();
            self.error = None;
            self.output = V::Null;
            return Ok(());
        }
        let total = x["total"].as_u64().unwrap_or_default() as usize;
        ui.horizontal_wrapped(|ui| {
            caption(
                ui,
                t,
                &format!("{}  ·  {total} {}", tr("noteLabel"), tr("counted")),
            );
            if !self.form.selected.is_empty() {
                ui.label(format!(
                    "{}  {} {}",
                    tr("noteSelected"),
                    self.form.selected.len(),
                    tr("counted")
                ));
                if ui.small_button(tr("noteUnselect")).clicked() {
                    self.form.selected.clear()
                }
            }
        });
        let mut offset = self.form.count("offset") as usize;
        if offset > 0 && offset >= total {
            self.form
                .set("offset", offset.saturating_sub(12).to_string());
            return Ok(());
        }
        if pager(ui, t, &mut offset, 12, total) {
            self.form.set("offset", offset.to_string());
            self.generation += 1;
            return Ok(());
        }
        if total == 0 {
            ui.add_space(12.);
            panel(ui, t, |ui| {
                if x["count"] == 0 {
                    heading(ui, t, tr("noteEmpty"));
                    caption(ui, t, tr("noteEmptyHint"));
                    if ui.button(tr("catalog")).clicked() {
                        self.jump("catalog", "")
                    }
                } else {
                    caption(ui, t, tr("noMatches"))
                }
            });
        }
        for r in items(&x["entries"]) {
            let target = s(&r["target"]);
            let state = s(&r["status"]);
            let k = s(&r["id"]);
            let comment = &r["comment"];
            let done = comment["done"] == true;
            let mutable = app.desk.card(target).is_some_and(active);
            let mut op = "";
            ui.add_space(7.);
            panel(ui, t, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(
                        RichText::new(nb(s(&comment["category"])))
                            .font(bold(14.))
                            .color(t.pine),
                    );
                    if state != "current" {
                        ui.colored_label(t.accent("contacts"), note_state(state));
                    }
                    if done {
                        caption(ui, t, nb("done"))
                    }
                    if !session.is_empty() && !done && matches!(state, "current" | "retold") {
                        let mut picked = self.form.selected.iter().any(|x| x == k);
                        if ui.checkbox(&mut picked, tr("notePick")).changed() {
                            if picked && self.form.selected.len() >= 50 {
                                app.say(tr("noteMax"))
                            } else {
                                toggle(&mut self.form.selected, k)
                            }
                        }
                    }
                });
                if ui.link(RichText::new(title(r)).font(bold(17.))).clicked() {
                    op = "read"
                }
                show_quote(ui, t, s(&r["quote"]));
                let (a, b) = (&r["lines"][0], &r["lines"][1]);
                let range = if a == b {
                    a.to_string()
                } else {
                    format!("{a}–{b}")
                };
                if ui
                    .link(format!(
                        "{}   ·   {} {}   ·   {range} {}",
                        nb("original"),
                        tr("batch"),
                        r["revision"],
                        tr("noteLine")
                    ))
                    .clicked()
                {
                    op = "read"
                }
                for (field, key) in [
                    ("locator", "locator"),
                    ("remark", "memo"),
                    ("follow", "next"),
                ] {
                    if !s(&comment[field]).is_empty() {
                        ui.label(format!("{}  ·  {}", nb(key), s(&comment[field])));
                    }
                }
                if state == "moved" {
                    ui.colored_label(t.accent("contacts"), tr("noteMoveInfo"));
                }
                caption(
                    ui,
                    t,
                    &format!(
                        "{}  ·  {}  ·  {}",
                        doc_time(&r["updated"]),
                        label_or("origins", s(&r["origin"])),
                        s(&r["source"])
                    ),
                );
                ui.horizontal_wrapped(|ui| {
                    if session.is_empty()
                        && let Some(group) = by_id(&x["sessions"], s(&r["session"]))
                        && ui
                            .button(s(&group["name"]))
                            .on_hover_text(s(&group["id"]))
                            .clicked()
                    {
                        op = "group"
                    }
                    if ui.button(tr("noteEdit")).clicked() {
                        op = "edit"
                    }
                    if r["filed_session"].is_null()
                        && state != "moved"
                        && mutable
                        && ui.button(tr("noteAssign")).clicked()
                    {
                        op = "edit"
                    }
                    if ui
                        .button(tr(if done { "noteRedo" } else { "noteDone" }))
                        .clicked()
                    {
                        op = "done"
                    }
                    if state == "moved" && mutable && ui.button(tr("noteRebind")).clicked() {
                        op = "rebind"
                    }
                    if ui.button(tr("noteRemove")).clicked() {
                        op = "forget"
                    }
                });
                if self.output["confirm"]["id"] == k {
                    self.confirm_hint(ui, t);
                    if ui.small_button(tr("cancel")).clicked() {
                        self.output = V::Null
                    }
                }
            });
            if !op.is_empty() {
                match op {
                    "read" => {
                        self.outgoing = json!({"start":r["start"],"end":r["end"]});
                        self.read(target)
                    }
                    "group" => self.set_book(s(&r["session"])),
                    "edit" => self.note_start(&app.desk, "edit", r, &V::Null),
                    "done" => {
                        let mut c = comment.clone();
                        c["done"] = json!(!done);
                        self.note_apply(app, json!({"action":"edit","id":k,"comment":c}))?
                    }
                    _ => {
                        let q = json!({"action":op,"id":k});
                        if self.confirm_input(
                            &q,
                            tr(if op == "forget" {
                                "noteRemoveAsk"
                            } else {
                                "noteRebindAsk"
                            }),
                        ) {
                            self.note_apply(app, q)?
                        }
                    }
                }
                break;
            }
        }
        Ok(())
    }
    fn note_editor(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let paste = self.mode == "paste";
        let clip = self.mode == "clip";
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("cancel")).clicked() {
                self.identity = None;
                self.switch_mode("clips")
            }
            ui.label(
                RichText::new(if paste {
                    nb("paste")
                } else if clip {
                    nb("clip")
                } else {
                    tr("noteEdit")
                })
                .font(bold(18.)),
            );
        });
        if self.mode == "clips" {
            return Ok(());
        }
        if paste {
            self.form
                .input(ui, "name", tr("noteTitle"), tr("noteFirst"));
            self.form.memo(ui, "text", tr("notePaste"), 5);
            caption(ui, t, tr("noteInfo"));
        } else {
            let k = self.form.get("source-id").to_string();
            if let Some(r) = app.desk.card(&k) {
                heading(ui, t, title(r));
                caption(
                    ui,
                    t,
                    &format!(
                        "{}   ·   {} {}   ·   {}",
                        tr("noteFixed"),
                        tr("batch"),
                        r["revision"],
                        s(&r["source"])
                    ),
                )
            }
            show_quote(ui, t, self.form.get("quote"));
            if clip && ui.button(tr("noteAgain")).clicked() {
                self.read(&k)
            }
        }
        self.form.input(
            ui,
            "locator",
            if paste {
                tr("noteWhere")
            } else {
                nb("locator")
            },
            tr("noteWhereHint"),
        );
        if self.identity.is_some() {
            let catalog = self.request(
                &app.desk,
                json!({"op":"catalog","filters":{},"history":false}),
            )?;
            ui.label(tr("noteGroup"));
            self.identity.as_mut().unwrap().draw(
                ui,
                &catalog["catalog"]["options"]["session"],
                "session",
            );
        } else if clip {
            caption(ui, t, s(&app.desk.detail["filing"]["session"]["name"]))
        }
        self.form
            .options(ui, "class", &category_options(false), nb("key"));
        ui.label(nb("why"));
        self.form.memo(ui, "remark", tr("noteMemo"), 3);
        ui.label(nb("next"));
        self.form.memo(ui, "follow", tr("noteLaterHint"), 2);
        if app.desk.state["demo"] != true {
            caption(ui, t, tr("noteNew"))
        }
        if main_btn(ui, t, nb("save")).clicked() {
            let h = self
                .identity
                .as_ref()
                .map(Identity::value)
                .unwrap_or_default();
            let input = self.form.note_input(&self.mode, &h)?;
            self.note_apply(app, input)?;
            if let Some(sid) = h["id"].as_str() {
                self.set_book(sid)
            } else if clip {
                let k = self.form.get("source-id").to_owned();
                self.set_book("");
                self.target = k
            }
            self.switch_mode("clips");
        }
        Ok(())
    }
    fn note_preview(&mut self, app: &mut Studio, ui: &mut Ui, x: &V, current: &V) -> Result<()> {
        let t = app.t;
        if ui.button(tr("back")).clicked() {
            self.switch_mode("clips");
            return Ok(());
        }
        heading(ui, t, tr("notePreview"));
        ui.label(format!(
            "{}   ·   #{}",
            s(&current["name"]),
            s(&current["id"])
        ));
        caption(
            ui,
            t,
            tr(if self.form.selected.is_empty() {
                "notePage"
            } else {
                "noteExplicit"
            }),
        );
        ui.horizontal_wrapped(|ui| {
            self.form.check(ui, "retold", tr("noteInclude"));
            ui.label(tr("noteLimits"));
            self.form.options(
                ui,
                "budget",
                &["1024", "4096", "16384", "65536", "262144"].map(|k| (k, k)),
                "16384",
            );
        });
        let q = self.form.resume_query(x);
        let v = self.request(&app.desk, q.clone())?;
        let why = v["omitted"]
            .as_object()
            .into_iter()
            .flatten()
            .map(|(k, n)| format!("{} {n}", note_state(k)))
            .collect::<Vec<_>>()
            .join("、");
        ui.label(format!(
            "{} / {} {}   ·   {} {}",
            items(&v["included"]).len(),
            v["total"],
            tr("counted"),
            v["bytes"],
            tr("byteUnit")
        ));
        if !why.is_empty() {
            ui.colored_label(
                t.accent("contacts"),
                format!("{}  ·  {why}", tr("noteOmit")),
            );
        }
        let doc = s(&v["markdown"]);
        if doc.is_empty() {
            caption(ui, t, tr("noteMissing"));
            return Ok(());
        }
        caption(ui, t, tr("noteExportHint"));
        let mut copy = false;
        let mut save = false;
        ui.horizontal_wrapped(|ui| {
            copy = main_btn(ui, t, tr("noteCopy")).clicked();
            save = ui.button(tr("noteDownload")).clicked();
        });
        if copy || save {
            let path = if save {
                rfd::FileDialog::new()
                    .set_file_name(tr("noteFile"))
                    .add_filter("Markdown", &["md"])
                    .save_file()
            } else {
                None
            };
            if copy || path.is_some() {
                let second = app.desk.request(q)?;
                if second["markdown"] != doc || second["included"] != v["included"] {
                    self.cache.clear();
                    return Err("noteEdited");
                }
                if let Some(file) = path {
                    let mut f = OpenOptions::new()
                        .create_new(true)
                        .write(true)
                        .open(file)
                        .map_err(|_| "noteFileFail")?;
                    f.write_all(doc.as_bytes())
                        .and_then(|_| f.sync_all())
                        .map_err(|_| "noteFileFail")?;
                    app.say(tr("saved"))
                } else {
                    ui.ctx().copy_text(doc.to_owned());
                    app.say(tr("clipboard"))
                }
            }
        }
        panel(ui, t, |ui| {
            ui.add(Label::new(doc).wrap().selectable(true));
        });
        Ok(())
    }
}
