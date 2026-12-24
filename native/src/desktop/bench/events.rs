//! 事件关系只展示本次问题返回的分支。日历与关系写入各自独立确认。
use super::*;

/// 功能名：定位事件用语。适用条件：工作台登记的状态或关系。
/// 子功能：读取浏览器同源词条。不适用条件：不把未识别状态列为事实。
fn term(group: &str, key: &V) -> &'static str {
    words("eventTree", group, s(key))
}

/// 功能名：筛选可用起点。适用条件：工作台当前可读且完整的记录。
/// 子功能：核对部件、种类及消息来源。不适用条件：不展示转述或已归档的消息。
fn eligible(c: &V) -> bool {
    active(c)
        && c["readable"] == true
        && c["complete"] == true
        && match (s(&c["part"]), s(&c["kind"])) {
            ("diary", "message") => c["role"] == "normal" && c["origin"] == "stated",
            ("diary", "event")
            | ("contacts", "promise" | "agreement")
            | ("library", "goal" | "claim") => true,
            _ => false,
        }
}

impl Board {
    /// 功能名：按原件回读时间线。适用条件：本次事件查询已经返回的引用。
    /// 子功能：区分当前及旧依据，跳回对应原件。不适用条件：不重新查询被过滤的分支。
    fn event_evidence(&mut self, app: &Studio, ui: &mut Ui, rows: &V, sources: &V) {
        for row in items(rows) {
            let k = s(&row["id"]);
            let current = member(sources, k)
                || sources
                    .as_object()
                    .is_some_and(|m| m.values().any(|v| member(v, k)));
            let date = row.get("at").unwrap_or(&row["occurred"]);
            let method = term("method", &row["method"]);
            caption(
                ui,
                app.t,
                &format!(
                    "{}  {}  {}",
                    datetime(date),
                    method,
                    if current { "" } else { tr("evOld") }
                ),
            );
            record_text(ui, app.t, s(row.get("quote").unwrap_or(&row["body"])), 15.);
            self.note(ui, app, k);
        }
    }

    /// 功能名：登记、换版或解除事件关系。适用条件：当前完整树且持有人明确选择。
    /// 子功能：区分方向、复用目标旧编号，提交前确认完整参数。不适用条件：问答投影和历史时点不写入。
    fn event_links(&mut self, app: &Studio, ui: &mut Ui, tree: &V, rows: &[&V]) -> Option<V> {
        let mut pending = None;
        let t = app.t;
        let event = self.form.get("event").to_owned();
        let links = items(&tree["links"]);
        let edit = app.can_write();
        let full = self.form.get("question").is_empty();
        for batch in items(&tree["pending"]) {
            let first = &batch[0];
            panel(ui, t, |ui| {
                heading(ui, t, tr("evPending"));
                caption(ui, t, tr("evBefore"));
                self.note(ui, app, s(&first["via"]));
                for line in items(batch) {
                    ui.label(s(&line["quote"]));
                }
                self.note(ui, app, s(&first["id"]));
                if full && edit {
                    ui.horizontal_wrapped(|ui|{
                        for (kind,label) in [("contains","evInclude"),("exclude","evExclude")]{
                            if ui.button(tr(label)).clicked(){
                                pending=Some(json!({"action":"save_event_link","event":event,"source":self.target,"target":first["id"],"relation":kind,"previous":null}));
                            }
                        }
                    });
                }
            });
        }
        if !full {
            return None;
        }
        heading(ui, t, tr("evLinks"));
        for link in links {
            let k = s(&link["target"]);
            let incoming = link["incoming"] == true;
            let relation = term(
                if incoming { "incoming" } else { "relations" },
                &link["relation"],
            );
            ui.push_id(s(&link["id"]), |ui| {
                ui.horizontal_wrapped(|ui| {
                    let from = app.desk.card(s(&link["source"])).map_or("", title);
                    caption(ui, t, &format!("{}  {from}  ·  {relation}", link["depth"]));
                    if k.is_empty() {
                        ui.label(tr("evLost"));
                    } else {
                        if let Some(c) = app.desk.card(k)
                            && ui.link(title(c)).clicked()
                        {
                            self.read(k)
                        }
                        if ui.small_button(tr("evExpand")).clicked() {
                            self.target = k.into();
                            self.form = Fields::default();
                            self.output = V::Null;
                        }
                    }
                    if edit && ui.small_button(tr("evRemove")).clicked() {
                        pending = Some(
                            json!({"action":"remove_event_link","event":event,"id":link["id"]}),
                        );
                    }
                });
            });
        }
        if !edit {
            return None;
        }
        let options = rows
            .iter()
            .copied()
            .filter(|r| r["id"] != self.target)
            .collect::<Vec<_>>();
        let changed = choose_record(ui, "peer", self.form.val("peer"), &options, true);
        let peer = self.form.get("peer").to_owned();
        let prior = links
            .iter()
            .find(|r| r["source"] == self.target && r["target"] == peer && r["incoming"] != true);
        if changed || self.form.get("relation").is_empty() {
            self.form
                .set("relation", prior.map_or("contains", |r| s(&r["relation"])));
        }
        let kinds = ["contains", "requires", "related", "exclude"]
            .map(|k| (k, words("eventTree", "relations", k)));
        self.form.options(ui, "relation", &kinds, "");
        let rel = self.form.get("relation");
        if !peer.is_empty()
            && prior.is_none_or(|r| r["relation"] != rel)
            && ui
                .button(tr(if prior.is_some() { "evUpdate" } else { "evAdd" }))
                .clicked()
        {
            pending = Some(
                json!({"action":"save_event_link","event":event,"source":self.target,"target":peer,"relation":rel,"previous":prior.map(|r|&r["id"])}),
            );
        }
        if let Some(q) = pending
            && self.confirm_input(&q, tr("evVerify"))
        {
            return Some(q);
        }
        self.confirm_hint(ui, t);
        None
    }

    /// 功能名：绘制事件树并按问题查证。适用条件：当前会话开启事件关系。
    /// 子功能：选择起点、查阅分支及来源，按返回指纹确认或替换日历。不适用条件：问题结果不允许确认日历。
    pub(super) fn events(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let phase = term("phases", &app.desk.state["event_example"]);
        if app.can_write() && !phase.is_empty() && main_btn(ui, t, phase).clicked() {
            self.example(app, "event_example")?;
            self.target = "outing-meet".into();
            self.filter.clear();
        }
        let cards = app
            .desk
            .cards()
            .iter()
            .filter(|r| eligible(r))
            .collect::<Vec<_>>();
        if let Some(c) = cards.iter().find(|r| r["id"] == self.target) {
            self.form.set("event", s(&c["event"]));
        }
        if self.form.unique(
            ui,
            "event",
            cards.iter().map(|r| s(&r["event"])),
            tr("evMatter"),
        ) {
            self.target.clear();
        }
        let event = self.form.get("event").to_owned();
        let rows = cards
            .into_iter()
            .filter(|r| r["event"] == event)
            .collect::<Vec<_>>();
        if choose_record(ui, "anchor", &mut self.target, &rows, true) || self.target.is_empty() {
            self.form = Fields::default();
            self.form.set("event", &event);
            self.output = V::Null;
            self.filter.clear();
        }
        if !rows.iter().any(|r| r["id"] == self.target) {
            heading(ui, t, tr("evStart"));
            caption(ui, t, tr("evHelp"));
            return Ok(());
        }
        let anchor = self.target.clone();
        self.note(ui, app, &anchor);
        let edit = field(ui, "ask", &mut self.filter, tr("evHint"));
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("evAsk")).clicked()
                || edit.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter))
            {
                self.form.set("question", self.filter.trim());
                self.form.toggle("large", false);
                self.output = V::Null;
            }
            if !self.form.get("question").is_empty() && ui.button(tr("evAll")).clicked() {
                self.filter.clear();
                self.form.set("question", "");
                self.form.toggle("large", false);
            }
        });
        let mut query = json!({"action":"event_tree","event":event,"message_id":anchor});
        if self.form.checked("large") {
            query["max_bytes"] = 262144.into();
        }
        if !self.form.get("question").is_empty() {
            query["question"] = self.form.get("question").into();
        }
        let tree = self.work(&app.desk, query)?;
        if tree["status"] != "ok" {
            ui.label(term("gaps", &tree["status"]));
            if tree["status"] == "budget"
                && !self.form.checked("large")
                && ui.button(tr("evMore")).clicked()
            {
                self.form.toggle("large", true);
            }
            return Ok(());
        }
        let a = &tree["appointment"];
        let mut save = None;
        panel(ui, t, |ui| {
            heading(
                ui,
                t,
                &format!(
                    "{}  {}",
                    a["activity"].as_str().unwrap_or(&event),
                    term("stages", &a["state"])
                ),
            );
            if a["due"].is_string() {
                ui.label(format!(
                    "{}  {}  {}",
                    datetime(&a["due"]),
                    s(&a["place"]),
                    s(&a["person"])
                ));
            }
            if !items(&a["timeline"]).is_empty() {
                ui.collapsing(tr("evHistory"), |ui| {
                    self.event_evidence(app, ui, &a["timeline"], &a["sources"])
                });
            }
            caption(ui, t, term("registration", &a["registration"]));
            let verb = term("verbs", &a["operation"]);
            if app.can_write()
                && !verb.is_empty()
                && a["fingerprint"].is_string()
                && self.form.get("question").is_empty()
                && main_btn(ui, t, verb).clicked()
            {
                save = Some(
                    json!({"action":"confirm_event","event":event,"message_id":anchor,"replace_id":a["replace_id"],"max_bytes":262144,"fingerprint":a["fingerprint"]}),
                );
            }
        });
        if let Some(q) = save {
            self.commit(app, q)?;
            return Ok(());
        }
        for group in items(&tree["branches"]) {
            heading(
                ui,
                t,
                s(&DATA["eventTree"]["groups"][s(&group["group"])][0]),
            );
            for f in items(&group["items"]) {
                let value = match s(&f["status"]) {
                    "unknown" => tr("evAbsent").into(),
                    "conflict" => tr("evDispute").into(),
                    state if f["field"] == "bring" => format!(
                        "{} {}",
                        tr(if state == "leave" {
                            "evLeave"
                        } else {
                            "evTake"
                        }),
                        s(&f["value"])
                    ),
                    _ => s(&f["value"]).to_owned(),
                };
                let effect = if f["field"] == "price" && f["impact"] == "paused" {
                    tr("evKeep")
                } else {
                    term("effects", &f["impact"])
                };
                let title = format!("{}   {value}   {effect}", term("labels", &f["field"]));
                if items(&f["history"]).is_empty() {
                    caption(ui, t, &title);
                } else {
                    CollapsingHeader::new(title)
                        .id_salt(s(&f["field"]))
                        .default_open(!self.form.get("question").is_empty())
                        .show(ui, |ui| {
                            self.event_evidence(app, ui, &f["history"], &f["sources"])
                        });
                }
            }
        }
        if let Some(q) = self.event_links(app, ui, &tree, &rows) {
            self.commit(app, q)?;
            self.form.set("peer", "");
        }
        Ok(())
    }
}
