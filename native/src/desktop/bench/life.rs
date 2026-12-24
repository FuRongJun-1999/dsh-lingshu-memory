//! 人物经历只在所选人物、时点与过滤范围内展开。显式标注和新原件分别提交。
use super::people::{person_label, picker};
use super::*;
const PARTICIPANTS: [&str; 2] = ["person", "role"];

impl Board {
    /// 功能名：在经历查询间分页。适用条件：内核返回了当前偏移与总数。
    /// 子功能：按查询自己的页长前后翻页。不适用条件：不将页内数量误作总数。
    fn life_pager(&mut self, app: &Studio, ui: &mut Ui, key: &str, data: &V) {
        let mut offset = data["offset"].as_u64().unwrap_or(0) as usize;
        let limit = data["limit"].as_u64().unwrap_or(40) as usize;
        let total = data["total"].as_u64().unwrap_or(0) as usize;
        if pager(ui, app.t, &mut offset, limit, total) {
            self.form.set(key, offset.to_string());
            self.form.set("locate", "");
        }
    }

    /// 功能名：写入新经历或关联可读来源。适用条件：当前可写，已选择人物。
    /// 子功能：支持多人角色与发生时间，修订只选同一事项原件。不适用条件：推断不作为既有经历来源。
    fn life_editor(&mut self, app: &mut Studio, ui: &mut Ui, people: &V) -> Result<()> {
        if self.cancel_person_edit(ui) {
            return Ok(());
        }
        let new = self.mode == "record";
        let t = app.t;
        heading(ui, t, tr(if new { "lifeNew" } else { "lifeAttach" }));
        let person = self.form.get("person").to_owned();
        let who = by_id(people, &person).ok_or("missing_target")?;
        ui.label(person_label(who));
        self.form.input(ui, "topic", tr("lifeTopic"), "");
        if new {
            self.form.input(ui, "matter", tr("netMatter"), "");
            self.form.input(ui, "title", tr("lifeTitle"), "");
            self.form.memo(ui, "body", tr("lifeBody"), 5);
            self.form
                .input(ui, "occurred", tr("lifeDate"), tr("netDate"));
            tags(
                ui,
                self.form.val("origin"),
                &[("observed", tr("lifeFact")), ("stated", tr("lifeSaid"))],
            );
            let count = self.form.count("participants") as usize;
            for i in 0..count {
                let remove = ui
                    .push_id(i, |ui| {
                        if i > 0 {
                            picker(
                                ui,
                                "also",
                                self.form.val(&format!("participants-{i}-person")),
                                people,
                                &person,
                                tr("lifeOther"),
                            );
                        }
                        self.form
                            .input(ui, &format!("participants-{i}-role"), tr("lifeRole"), "");
                        i > 0 && ui.small_button(cat("remove")).clicked()
                    })
                    .inner;
                if remove {
                    self.form.line_remove("participants", &PARTICIPANTS, i);
                    return Ok(());
                }
            }
            if count < 16 && ui.button(tr("lifeAdd")).clicked() {
                self.form.line_add("participants", &PARTICIPANTS, "");
            }
            let occurred = crate::draft::time_value(&self.form.optional("occurred"))?;
            let q = json!({"action":"record_experience","topic":self.form.get("topic"),"matter":self.form.get("matter"),"title":self.form.get("title"),"body":self.form.get("body"),
                "occurred":occurred,"origin":self.form.get("origin"),"participants":self.form.list_values("participants",&PARTICIPANTS)});
            return self.person_save(app, ui, q);
        }
        self.form.input(ui, "role", tr("lifeRole"), "");
        if field(ui, "find", self.form.val("query"), tr("lifeFind")).changed() {
            self.form.set("sources", "0");
        }
        let previous = self.form.optional("previous");
        let data=self.contact(&app.desk,json!({"action":"life_sources","matter":if previous.is_null(){V::Null}else{self.form.optional("matter")},"query":self.form.get("query"),"offset":self.form.count("sources"),"limit":24}))?;
        let rows = items(&data["rows"])
            .iter()
            .filter_map(|r| app.desk.card(s(&r["source"])))
            .collect::<Vec<_>>();
        choose_record(ui, "source", self.form.val("source"), &rows, true);
        self.life_pager(app, ui, "sources", &data);
        let k = self.form.get("source").to_string();
        if !k.is_empty() {
            self.note(ui, app, &k);
        }
        self.person_save(app,ui,json!({"action":"save_experience","person":person,"previous":previous,"topic":self.form.get("topic"),"role":self.form.get("role"),"source":k}))
    }

    /// 功能名：显示经历关联人物及依据。适用条件：同一视图内的可见原件。
    /// 子功能：还原全部参与人、角色及跳转入口，切换后定位该原件。不适用条件：不将推断改写成亲历。
    fn life_peers(&mut self, app: &Studio, ui: &mut Ui, row: &V) -> Result<()> {
        let key = s(&row["source"]);
        let data=self.contact(&app.desk,json!({"action":"life_people","source":key,"offset":self.form.count("peers"),"limit":16}))?;
        for p in items(&data["people"]) {
            let id = s(&p["person"]["id"]);
            if ui
                .selectable_label(id == self.target, person_label(&p["person"]))
                .clicked()
                && id != self.target
            {
                self.target = id.into();
                self.form = Fields::default();
                self.form.set("locate", key);
                self.form
                    .toggle("inferences", row["category"] == "inference");
            }
            caption(ui, app.t, &crate::filing::encode(&p["roles"]));
        }
        self.life_pager(app, ui, "peers", &data);
        Ok(())
    }

    /// 功能名：处理一条经历的标注。适用条件：当前原件可见或旧登记待复核。
    /// 子功能：打开修订或确认移除指定版本，保留原件。不适用条件：历史时点或推断条目不新增标注。
    fn life_controls(&mut self, app: &mut Studio, ui: &mut Ui, row: &V) -> Result<bool> {
        if !app.can_write() || row["category"] == "inference" && row["edition"].is_null() {
            return Ok(false);
        }
        let old = row["edition"].is_string();
        if ui
            .small_button(tr(if old { "netRevise" } else { "lifeAttach" }))
            .clicked()
        {
            self.begin_person_edit("experience", &self.target.clone(), row);
            return Ok(true);
        }
        if old && ui.small_button(tr("netRemove")).clicked() {
            let q = json!({"action":"remove_contact","edition":row["edition"]});
            if self.confirm_input(&q, tr("netWarn")) {
                self.commit(app, q)?;
                return Ok(true);
            }
        }
        if old && self.output["confirm"]["edition"] == row["edition"] {
            self.confirm_hint(ui, app.t)
        }
        Ok(false)
    }

    /// 功能名：按日期或主题查看人物经历。适用条件：当前或历史联系人视图。
    /// 子功能：分页筛选、分支展开、人物切换、原件回跳及待复核登记。不适用条件：不在历史视图或暂停期间写入。
    pub(super) fn life(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let directory = self.directory(app, ui)?;
        let t = app.t;
        let p = self.target.clone();
        if !self.mode.is_empty() {
            return self.life_editor(app, ui, &directory["people"]);
        }
        if ui.button(tr("network")).clicked() {
            self.jump("network", &p)
        }
        if p.is_empty() {
            return Ok(());
        }
        if app.can_write() {
            ui.horizontal_wrapped(|ui| {
                if main_btn(ui, t, tr("lifeNew")).clicked() {
                    self.begin_person_edit("record", &p, &V::Null);
                    self.form.set("occurred", s(&app.desk.state["now"]));
                    self.form.set("origin", "observed");
                    self.form.line_add("participants", &PARTICIPANTS, &p);
                }
                if ui.button(tr("lifeAttach")).clicked() {
                    self.begin_person_edit("experience", &p, &V::Null);
                }
            });
            if !self.mode.is_empty() {
                return Ok(());
            }
        }
        if self.form.get("group").is_empty() {
            self.form.set("group", "day");
            self.form.set("order", "desc");
        }
        let mut changed = tags(
            ui,
            self.form.val("group"),
            &[("day", tr("lifeDay")), ("topic", tr("lifeByTopic"))],
        );
        changed |= tags(
            ui,
            self.form.val("order"),
            &[("desc", tr("lifeNewer")), ("asc", tr("lifeOlder"))],
        );
        changed |= self.form.check(ui, "inferences", tr("lifeInference"));
        ui.collapsing(tr("lifeFilter"), |ui| {
            self.form.input(ui, "from", tr("lifeBegin"), "YYYY-MM-DD");
            self.form.input(ui, "to", tr("lifeEnd"), "YYYY-MM-DD");
            if ui.button(tr("lifeApply")).clicked() {
                self.form.set("since", self.form.get("from").to_string());
                self.form.set("through", self.form.get("to").to_string());
                changed = true;
            }
            if ui.button(tr("lifeClear")).clicked() {
                self.form = Fields::default();
                self.form.set("group", "day");
                self.form.set("order", "desc");
                changed = true;
            }
        });
        if changed {
            self.form.set("offset", "0");
            self.form.set("locate", "");
        }
        let data=self.contact(&app.desk,json!({"action":"person_life","person":p,"topic":self.form.optional("topic"),"matter":self.form.optional("matter"),"group":self.form.get("group"),
            "order":self.form.get("order"),"include_inferences":self.form.checked("inferences"),"since":self.form.optional("since"),"through":self.form.optional("through"),
            "offset":self.form.count("offset"),"limit":32,"locate":self.form.optional("locate")}))?;
        if self.form.unique(
            ui,
            "topic",
            items(&data["topics"]).iter().map(s),
            tr("lifeAll"),
        ) || self.form.unique(
            ui,
            "matter",
            items(&data["matters"]).iter().map(s),
            tr("netAll"),
        ) {
            self.form.set("offset", "0");
            self.form.set("locate", "");
            return Ok(());
        }
        heading(
            ui,
            t,
            &format!(
                "{} · {} {} · {} {}",
                person_label(&data["person"]),
                data["total"],
                tr("lifeTotal"),
                data["days"],
                tr("lifeDays")
            ),
        );
        if items(&data["rows"]).is_empty() {
            caption(ui, t, tr("lifeNoRows"));
        }
        self.life_pager(app, ui, "offset", &data);
        let group = self.form.get("group").to_owned();
        let mut rows = items(&data["rows"]);
        while let Some(first) = rows.first() {
            let n = rows
                .iter()
                .take_while(|r| r[&group] == first[&group])
                .count();
            let (branch, rest) = rows.split_at(n);
            rows = rest;
            let done = CollapsingHeader::new(format!("{}  ·  {n}", s(&first[&group])))
                .id_salt((&p, &group, s(&first[&group])))
                .default_open(true)
                .show(ui, |ui| -> Result<bool> {
                    for row in branch {
                        let source = s(&row["source"]);
                        let label = if group == "day" { "topic" } else { "day" };
                        caption(
                            ui,
                            t,
                            &format!(
                                "{}  ·  {}  ·  {}   {}",
                                s(&row[label]),
                                s(&row["time"]),
                                s(&row["matter"]),
                                crate::filing::encode(&row["roles"])
                            ),
                        );
                        self.note(ui, app, source);
                        if self.life_controls(app, ui, row)? {
                            return Ok(true);
                        }
                        if ui.small_button(tr("lifePeers")).clicked() {
                            self.form.set(
                                "expanded",
                                if self.form.get("expanded") == source {
                                    ""
                                } else {
                                    source
                                },
                            );
                            self.form.set("peers", "0");
                        }
                        if self.form.get("expanded") == source {
                            self.life_peers(app, ui, row)?;
                        }
                        for link in items(&row["links"]) {
                            if ui.link(s(&link["label"])).clicked() {
                                self.send(
                                    "network",
                                    json!({"person":p,"edge":link["id"],"matter":row["matter"]}),
                                );
                            }
                        }
                        ui.separator();
                    }
                    Ok(false)
                })
                .body_returned
                .transpose()?
                .unwrap_or(false);
            if done {
                return Ok(());
            }
        }
        if data["pending"].as_u64().unwrap_or(0) > 0 {
            heading(ui, t, tr("lifeReview"));
            let review=self.contact(&app.desk,json!({"action":"life_review","person":p,"offset":self.form.count("review"),"limit":20}))?;
            self.life_pager(app, ui, "review", &review);
            for row in items(&review["rows"]) {
                ui.label(format!(
                    "{} · {} · {}",
                    s(&row["matter"]),
                    s(&row["topic"]),
                    s(&row["role"])
                ));
                self.note(ui, app, s(&row["source"]));
                if self.life_controls(app, ui, row)? {
                    break;
                }
            }
        }
        Ok(())
    }
}
