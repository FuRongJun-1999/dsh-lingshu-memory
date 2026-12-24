//! 经历核对。原件、参与人和每次试验分别选择。只展示服务端允许的自述内容。
use super::*;
use lingshu_native::{EPISODE_ACTORS, EPISODE_ROLES, EPISODE_UNIQUE};

fn role(k: &str, i: usize) -> &'static str {
    s(&DATA["episode"]["roles"][k][i])
}
fn outcome(v: &V) -> &'static str {
    tr(match v.as_bool() {
        Some(true) => "pass",
        Some(false) => "fail",
        None => "epNone",
    })
}
fn person(people: &V, k: &V) -> String {
    let Some(p) = by_id(people, s(k)) else {
        return tr("epUnknown").into();
    };
    let name = s(&p["name"]);
    let caption = s(&p["caption"]);
    if caption.is_empty() {
        name.into()
    } else {
        format!("{name} · {caption}")
    }
}
fn choose_person(ui: &mut Ui, k: &str, value: &mut String, people: &V, hint: &str) -> bool {
    let list = items(people)
        .iter()
        .map(|p| {
            (
                s(&p["id"]),
                format!("{}   ·   #{}", person(people, &p["id"]), s(&p["id"])),
            )
        })
        .collect::<Vec<_>>();
    let mut options = vec![("", hint)];
    options.extend(list.iter().map(|(id, label)| (*id, label.as_str())));
    choose(ui, k, value, &options, hint)
}
fn title_of<'a>(x: &'a V, r: &V) -> &'a str {
    if r["links"].is_null() {
        return tr("epWorn");
    }
    for k in ["result", "plan", "start", "read", "paper"] {
        if let Some(src) = by_id(&x["sources"], s(&r["links"][k]["id"])) {
            return src["trial"]["method"]
                .as_str()
                .unwrap_or_else(|| title(src));
        }
    }
    tr("episodes")
}
fn time(v: &V) -> String {
    lingshu_native::instant(s(v))
        .map(|at| {
            at.with_timezone(&chrono::FixedOffset::east_opt(28800).unwrap())
                .format("%Y-%m-%d %H:%M")
                .to_string()
        })
        .unwrap_or_default()
}
fn trial_name(v: &V) -> String {
    if v.is_null() {
        return String::new();
    }
    format!(
        "{} {} · {} · {}",
        s(&v["method"]),
        s(&v["version"]),
        words("episode", "split", s(&v["split"])),
        outcome(&v["passed"])
    )
}
impl Fields {
    pub(super) fn episode_save(&self) -> V {
        let mut links = json!({});
        for k in EPISODE_ROLES {
            if self.get(k).is_empty() {
                continue;
            }
            links[k] = json!({"id":self.get(k)});
            let p = self.optional(&format!("{k}-person"));
            if EPISODE_ACTORS.contains(&k) && !p.is_null() {
                links[k]["person"] = p
            }
        }
        json!({"action":"save_episode","event":self.get("event"),"links":links,"previous":self.optional("previous")})
    }
}
impl Board {
    pub(super) fn episode_edit(&mut self, k: &str, links: &V) {
        self.form.set("previous", k);
        for name in EPISODE_ROLES {
            self.form.set(name, s(&links[name]["id"]));
            self.form
                .set(&format!("{name}-person"), s(&links[name]["person"]));
        }
        self.switch_mode("edit");
        self.output = V::Null
    }
    pub(super) fn select_episode(&mut self, k: &str) {
        self.target = k.into();
        self.form.set("participant", "");
        for name in ["inputs", "questions", "preview"] {
            self.form.toggle(name, false)
        }
        self.switch_mode("view");
        self.output = V::Null
    }
    pub(super) fn episode_packet(&mut self, d: &Reader) -> Result<Arc<V>> {
        let mut q = json!({"action":"read_episode","mode":"review","event":self.form.get("event"),"id":self.target,"max_bytes":65536,"include_inputs":self.form.checked("inputs")&&!self.form.checked("questions")});
        if !self.form.get("participant").is_empty() {
            q["participant"] = self.form.optional("participant")
        }
        self.work(d, q)
    }
    fn episode_form(&mut self, app: &mut Studio, ui: &mut Ui, x: &V) -> Result<()> {
        let t = app.t;
        if ui.button(tr("back")).clicked() {
            self.switch_mode("view");
            return Ok(());
        }
        heading(ui, t, self.form.get("event"));
        caption(ui, t, tr("epEmptyHint"));
        let mut used = BTreeSet::new();
        for r in items(&x["cards"])
            .iter()
            .filter(|r| r["id"] != self.form.get("previous"))
        {
            for k in EPISODE_UNIQUE {
                if let Some(id) = r["links"][k]["id"].as_str() {
                    used.insert(id);
                }
            }
        }
        for (key, names) in [
            ("epBook", &EPISODE_ROLES[..3]),
            ("epRun", &EPISODE_ROLES[3..6]),
            ("epResult", &EPISODE_ROLES[6..]),
        ] {
            heading(ui, t, tr(key));
            if key == "epRun" {
                caption(ui, t, tr("epRunHint"))
            }
            if key == "epResult" {
                caption(ui, t, tr("epRepeatHint"))
            }
            for &k in names {
                ui.push_id(k, |ui| {
                    let choices = items(&x["sources"])
                        .iter()
                        .filter(|v| member(&v["roles"], k) && !used.contains(s(&v["id"])))
                        .map(|v| {
                            (
                                s(&v["id"]),
                                format!(
                                    "{} · {}  {}  #{}",
                                    time(&v["when"]),
                                    title(v),
                                    trial_name(&v["trial"]),
                                    s(&v["id"])
                                ),
                            )
                        })
                        .collect::<Vec<_>>();
                    let mut opts = vec![("", role(k, 1))];
                    opts.extend(choices.iter().map(|(i, n)| (*i, n.as_str())));
                    let who = format!("{k}-person");
                    ui.horizontal_wrapped(|ui| {
                        ui.label(role(k, 0));
                        if self.form.options(ui, k, &opts, role(k, 1)) {
                            self.form.set(&who, "")
                        }
                        if EPISODE_ACTORS.contains(&k) && !self.form.get(k).is_empty() {
                            ui.label(words("episode", "persons", k));
                            choose_person(
                                ui,
                                &who,
                                self.form.val(&who),
                                &x["people"],
                                tr("epUnknown"),
                            );
                        }
                    });
                    if let Some(v) = by_id(&x["sources"], self.form.get(k))
                        && ui.link(title(v)).clicked()
                    {
                        self.read(s(&v["id"]))
                    }
                });
            }
        }
        ui.add_space(10.);
        caption(ui, t, tr("epSaveHint"));
        if main_btn(ui, t, tr("epSave")).clicked() {
            let receipt = self.commit(app, self.form.episode_save())?;
            self.select_episode(s(&receipt["ids"][0]));
        }
        Ok(())
    }
    pub(super) fn episodes(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let init = !self.form.checked("started");
        if init {
            self.form.toggle("started", true);
            let name = self.incoming["event"]
                .as_str()
                .or_else(|| app.desk.card(&self.target).map(|r| s(&r["event"])))
                .unwrap_or_default();
            self.form.set("event", name)
        }
        let mut q = json!({"action":"episodes"});
        if !self.form.get("event").is_empty() {
            q["event"] = self.form.optional("event")
        }
        let mut x = self.work(&app.desk, q)?;
        if init && self.form.get("event").is_empty() && self.target.is_empty() {
            let options = if items(&x["saved_events"]).is_empty() {
                &x["events"]
            } else {
                &x["saved_events"]
            };
            if let [e] = items(options) {
                self.form.set("event", s(e));
                x = self.work(&app.desk, json!({"action":"episodes","event":e}))?
            }
        }
        let cards = &x["cards"];
        if init && app.desk.card(&self.target).is_some() {
            let src = std::mem::take(&mut self.target);
            if let Some(existing) = items(cards).iter().find(|c| {
                ["result", "repeat"]
                    .iter()
                    .any(|&k| c["links"][k]["id"] == src)
            }) {
                self.select_episode(s(&existing["id"]))
            } else if by_id(&x["sources"], &src).is_some_and(|r| r["trial"].is_object()) {
                if self.incoming["created"] == true && !items(cards).is_empty() {
                    app.say(tr("epMore"))
                } else {
                    self.episode_edit("", &json!({"result":{"id":src}}))
                }
            } else if self.incoming["created"] == true {
                app.say(tr("epSkip"))
            }
        }
        if self.mode == "edit" {
            return self.episode_form(app, ui, &x);
        }
        if self.target.is_empty() {
            self.target = s(&cards[0]["id"]).to_string()
        }
        let mut example = false;
        ui.horizontal_wrapped(|ui| {
            let events = items(&x["events"])
                .iter()
                .map(|v| {
                    (
                        s(v),
                        if member(&x["saved_events"], s(v)) {
                            format!("{} · {}", s(v), tr("epSaved"))
                        } else {
                            s(v).to_string()
                        },
                    )
                })
                .collect::<Vec<_>>();
            let mut opts = vec![("", tr("epEmpty"))];
            opts.extend(events.iter().map(|(k, label)| (*k, label.as_str())));
            if self.form.options(ui, "event", &opts, tr("epEmpty")) {
                self.select_episode("")
            }
            if !items(&x["sources"]).is_empty() && main_btn(ui, t, tr("epTitle")).clicked() {
                self.episode_edit("", &V::Null)
            }
            if ui.button(tr("trial")).clicked() {
                app.go("trial")
            }
            if app.desk.state["episode_example"] == true {
                example = ui.button(tr("examples")).clicked()
            }
            if app.desk.state["working"] == true
                && x["event"].is_string()
                && ui.button(tr("working")).clicked()
            {
                self.send("working", json!({"event":x["event"]}))
            }
        });
        if example {
            let receipt = self.post(app, json!({"op":"episode_example","token":id()}))?;
            self.form.set("event", s(&receipt["event"]));
            self.select_episode("");
            self.episode_edit("", &receipt["links"]);
            return Ok(());
        }
        if self.form.get("event") != s(&x["event"]) || self.mode == "edit" {
            return Ok(());
        }
        caption(ui, t, tr("epHint"));
        if items(cards).is_empty() && self.target.is_empty() {
            ui.add_space(12.);
            panel(ui, t, |ui| {
                heading(
                    ui,
                    t,
                    if x["event"].is_string() {
                        s(&x["event"])
                    } else {
                        tr("epEmpty")
                    },
                );
                caption(ui, t, tr("epEmptyHint"));
                for e in items(&x["events"]) {
                    if ui.link(s(e)).clicked() {
                        self.form.set("event", s(e));
                        self.select_episode("")
                    }
                }
            });
            return Ok(());
        }
        heading(ui, t, tr("epNew"));
        let entries = items(cards)
            .iter()
            .map(|r| {
                (
                    s(&r["id"]),
                    format!(
                        "{}   ·   {}   #{}",
                        title_of(&x, r),
                        time(&r["known"]),
                        s(&r["id"])
                    ),
                )
            })
            .collect::<Vec<_>>();
        let opts = entries
            .iter()
            .map(|(k, name)| (*k, name.as_str()))
            .collect::<Vec<_>>();
        let mut choice = self.target.clone();
        if choose(ui, "episode", &mut choice, &opts, tr("epChanged")) {
            self.select_episode(&choice)
        }
        let Some(row) = by_id(cards, &self.target) else {
            caption(ui, t, tr("epChanged"));
            return Ok(());
        };
        let links = &row["links"];
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new(title_of(&x, row)).font(song(22.)));
            if ui.button(tr("epEdit")).clicked() {
                self.episode_edit(s(&row["id"]), links)
            }
            if ui.button(tr("epRemove")).clicked() {
                self.output = json!({"remove":self.target})
            }
        });
        if self.output["remove"] == self.target {
            ui.colored_label(t.accent("contacts"), tr("epWithdraw"));
            if main_btn(ui, t, tr("confirm")).clicked() {
                self.commit(
                    app,
                    json!({"action":"retire_episode","event":x["event"],"id":self.target}),
                )?;
                self.select_episode("");
                return Ok(());
            }
            if ui.button(tr("cancel")).clicked() {
                self.output = V::Null
            }
        }
        if links.is_null() {
            caption(ui, t, tr("epUnusable"));
            return Ok(());
        }
        let people = &x["people"];
        ui.horizontal_wrapped(|ui| {
            ui.label(tr("epSpeaker"));
            if choose_person(
                ui,
                "voice",
                self.form.val("participant"),
                people,
                tr("epAnon"),
            ) {
                self.form.toggle("inputs", false)
            }
        });
        let packet = self.episode_packet(&app.desk)?;
        if packet["status"] != "recorded" {
            caption(ui, t, tr("epUnusable"));
            return Ok(());
        }
        let performer = person(people, &links["start"]["person"]);
        let reviewer = person(people, &links["repeat"]["person"]);
        let metrics = [
            (
                "epProgress",
                words("episode", "execution", s(&packet["execution"])),
                &performer,
            ),
            ("epFirst", outcome(&packet["trial"]["passed"]), &performer),
            ("epOther", outcome(&packet["repeat_passed"]), &reviewer),
        ];
        ui.columns(3, |cols| {
            for (ui, (k, value, actor)) in cols.iter_mut().zip(metrics) {
                caption(ui, t, tr(k));
                ui.colored_label(t.pine, RichText::new(value).font(bold(16.)));
                caption(ui, t, actor)
            }
        });
        if packet["comparison"] == "disagree" {
            ui.colored_label(t.accent("contacts"), tr("epDiff"));
        }
        let claims = items(&packet["self_claims"])
            .iter()
            .filter(|v| **v != "start" || packet["execution"] == "start")
            .map(|k| words("episode", "claims", s(k)))
            .collect::<Vec<_>>()
            .join("。");
        record_text(
            ui,
            t,
            if self.form.get("participant").is_empty() {
                tr("epPlain")
            } else if claims.is_empty() {
                tr("epNoStory")
            } else {
                &claims
            },
            17.,
        );
        let n = if ui.available_width() > 685. { 3 } else { 1 };
        for group in items(&DATA["episode"]["groups"]).chunks(n) {
            ui.columns(n, |cols| {
                for (ui, g) in cols.iter_mut().zip(group) {
                    panel(ui, t, |ui| {
                        ui.label(s(&g[0]));
                        for field in items(&g[1]) {
                            let answer = &packet["questions"]["answers"][s(field)];
                            let (color, name) = match answer.as_bool() {
                                None => (t.muted, label("statuses", "unknown")),
                                Some(true) => (t.pine, tr("epYes")),
                                Some(false) => (t.accent("contacts"), tr("epNo")),
                            };
                            ui.colored_label(color, format!("{}   ·   {name}", s(field)));
                        }
                    });
                }
            });
        }
        caption(ui, t, tr("epWho"));
        heading(ui, t, tr("epStage"));
        let mut rows = EPISODE_ROLES
            .iter()
            .filter_map(|&k| by_id(&x["sources"], s(&links[k]["id"])).map(|v| (k, v)))
            .collect::<Vec<_>>();
        rows.sort_by_key(|(_, r)| lingshu_native::instant(s(&r["when"])).ok());
        for (k, r) in rows {
            let actor = if matches!(k, "finish" | "abort" | "result") {
                "start"
            } else {
                k
            };
            let person = if k == "paper" {
                tr("epSource").to_string()
            } else {
                person(people, &links[actor]["person"])
            };
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new(role(k, 0)).color(t.pine).font(bold(15.)));
                caption(ui, t, &time(&r["when"]));
                if ui.link(title(r)).clicked() {
                    self.read(s(&r["id"]))
                }
                ui.label(person);
                if r["trial"].is_object() {
                    caption(ui, t, &trial_name(&r["trial"]))
                }
            });
            ui.separator();
        }
        if ui
            .selectable_label(self.form.checked("preview"), tr("epPreview"))
            .clicked()
        {
            self.form.toggle("preview", !self.form.checked("preview"))
        }
        if self.form.checked("preview") {
            if self.form.check(ui, "questions", tr("epQuestions")) {
                self.form.toggle("inputs", false);
                return Ok(());
            }
            let short = self.form.checked("questions");
            caption(
                ui,
                t,
                tr(if short {
                    "epShortHint"
                } else {
                    "epPreviewHint"
                }),
            );
            if !short
                && packet["trial"].is_object()
                && self.form.check(ui, "inputs", tr("epInputs"))
            {
                return Ok(());
            }
            let view = if short {
                packet["questions"].clone()
            } else {
                let mut v = (*packet).clone();
                v.as_object_mut().unwrap().remove("questions");
                v
            };
            ui.label(format!(
                "{}   ·   {} {}",
                tr(if short { "epQuestions" } else { "epFull" }),
                serde_json::to_vec(&view).unwrap().len(),
                tr("byteUnit")
            ));
            caption(ui, t, &format!("{}  {}", tr("epId"), self.target));
            if !self.form.get("participant").is_empty() {
                caption(
                    ui,
                    t,
                    &format!("{}  {}", tr("epPerson"), self.form.get("participant")),
                )
            }
            json_preview(ui, app, "workCopy", &view);
        }
        Ok(())
    }
}
