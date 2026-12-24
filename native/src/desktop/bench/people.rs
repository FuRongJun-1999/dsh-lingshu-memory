//! 联系人名录与关系网。所有读取带当前时点，所有变更交给工作台版本检查。
use super::*;
use crate::filing::{encode, split};

/// 功能名：区分同名人物。适用条件：联系人名录的可见项目。
/// 子功能：显示姓名、备注和辨认编号。不适用条件：不以姓名代替人物标识。
pub(super) fn person_label(p: &V) -> String {
    let code = format!("#{}", s(&p["code"]));
    [s(&p["name"]), s(&p["caption"]), &code]
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join(" · ")
}

/// 功能名：选择稳定人物编号。适用条件：可读名录和可选的排除对象。
/// 子功能：按完整编号提交，允许清空路径终点。不适用条件：不合并同名项。
pub(super) fn picker(
    ui: &mut Ui,
    key: &str,
    value: &mut String,
    people: &V,
    exclude: &str,
    hint: &str,
) -> bool {
    let list = items(people)
        .iter()
        .filter(|p| p["id"] != exclude)
        .map(|p| (s(&p["id"]), person_label(p)))
        .collect::<Vec<_>>();
    let opts = std::iter::once(("", hint))
        .chain(list.iter().map(|(k, label)| (*k, label.as_str())))
        .collect::<Vec<_>>();
    choose(ui, key, value, &opts, hint)
}

impl Board {
    /// 功能名：按工作台时点查询联系人。适用条件：仅限联系人及经历读取。
    /// 子功能：复用版本和时点隔离缓存。不适用条件：变更不能从本入口提交。
    pub(super) fn contact(&mut self, d: &Reader, input: V) -> Result<Arc<V>> {
        self.request(d, json!({"op":"contact_read","input":input}))
    }

    /// 功能名：从同一名录选择关系或经历主体。适用条件：当前或历史联系人页面。
    /// 子功能：回读练习、查找别名、保留跨页人物选择。不适用条件：不自动写入示例或历史数据。
    pub(super) fn directory(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<Arc<V>> {
        let op = if self.page == "life" {
            "life_example"
        } else {
            "contact_example"
        };
        if self.mode.is_empty() {
            if app.desk.historical() {
                caption(ui, app.t, tr("netPast"));
            }
            if app.can_write()
                && member(&app.desk.state["examples"], op)
                && ui.button(tr("examples")).clicked()
            {
                self.example(app, op)?;
                self.target.clear();
                self.filter.clear();
            }
        }
        let data = self.contact(&app.desk, json!({"action":"contact_directory"}))?;
        let people = &data["people"];
        if let Some(person) = self.incoming["person"].as_str() {
            self.target = person.into();
            self.form.set("matter", s(&self.incoming["matter"]));
            if let Some(edge) = self.incoming["edge"].as_str() {
                self.form.set("focus", edge);
                self.form.set("kind", "relation");
            }
            self.incoming = V::Null;
        }
        if !self.mode.is_empty() {
            return Ok(data);
        }
        if !self.target.is_empty() && by_id(people, &self.target).is_none() {
            self.target.clear();
            self.form = Fields::default();
            self.output = V::Null;
        }
        if field(ui, "people-query", &mut self.filter, tr("netChoose")).changed() {
            self.error = None;
        }
        let found = if self.filter.trim().is_empty() {
            data.clone()
        } else {
            self.contact(
                &app.desk,
                json!({"action":"contact_directory","query":self.filter.trim()}),
            )?
        };
        if items(&found["people"]).is_empty() {
            caption(ui, app.t, tr("netEmpty"));
        }
        if picker(
            ui,
            "person",
            &mut self.target,
            &found["people"],
            "",
            tr("netPerson"),
        ) {
            self.form = Fields::default();
            self.camera = Camera::default();
            self.error = None;
            self.output = V::Null;
            self.filter.clear();
        }
        if !self.filter.is_empty() && ui.small_button(tr("netClear")).clicked() {
            self.filter.clear();
        }
        Ok(data)
    }

    /// 功能名：载入指定版本编辑表单。适用条件：用户点选人物、关系或经历。
    /// 子功能：固定旧版编号及端点，保留原件列表。不适用条件：不提交或补猜缺失依据。
    pub(super) fn begin_person_edit(&mut self, mode: &str, person: &str, old: &V) {
        let matter = self.form.get("matter").to_owned();
        self.form = Fields::default();
        self.form.load(
            old,
            &[
                "name", "caption", "label", "topic", "role", "source", "until", "left", "right",
            ],
        );
        self.form.set("previous", s(&old["edition"]));
        self.form.set("person", person);
        self.form
            .set("matter", old["matter"].as_str().unwrap_or(&matter));
        if self.form.get("left").is_empty() {
            self.form.set("left", person);
        }
        self.form.set("aliases", encode(&old["aliases"]));
        self.form.toggle("symmetric", old["symmetric"] == true);
        self.form.selected = items(&old["evidence"])
            .iter()
            .filter_map(|v| v.as_str().map(String::from))
            .collect();
        self.output = V::Null;
        self.switch_mode(mode);
    }

    /// 功能名：退出编辑或保留当前草稿。适用条件：人物和经历编辑器。
    /// 子功能：要求再次确认放弃，清除旧版输入。不适用条件：不在后台重试写入。
    pub(super) fn cancel_person_edit(&mut self, ui: &mut Ui) -> bool {
        if ui
            .button(tr(if self.form.checked("discard") {
                "netDiscard"
            } else {
                "back"
            }))
            .clicked()
        {
            if self.form.checked("discard") {
                self.end_person_edit();
                return true;
            }
            self.form.toggle("discard", true);
        }
        false
    }

    /// 功能名：重置编辑状态。适用条件：已收到回执或明确放弃。
    /// 子功能：保留事项与人物选择，释放确认信息。不适用条件：不清除待处理的错误。
    pub(super) fn end_person_edit(&mut self) {
        let matter = self.form.get("matter").to_owned();
        self.form = Fields::default();
        self.form.set("matter", matter);
        self.output = V::Null;
        self.switch_mode("");
    }

    /// 功能名：提交已核对的人物操作。适用条件：当前时点及同一组参数二次确认。
    /// 子功能：按回执更新选中人物，失败保留编辑。不适用条件：不静默重试或替换其他版本。
    pub(super) fn person_save(&mut self, app: &mut Studio, ui: &mut Ui, input: V) -> Result<()> {
        if app.can_write()
            && main_btn(ui, app.t, tr("netCommit")).clicked()
            && self.confirm_input(&input, tr("netWarn"))
        {
            let receipt = self.commit(app, input.clone())?;
            if input["action"] == "save_person" {
                if input["previous"].is_null() {
                    self.target = s(&receipt["ids"][0]).into();
                }
                self.filter.clear();
            }
            self.end_person_edit();
        }
        self.confirm_hint(ui, app.t);
        Ok(())
    }

    /// 功能名：编辑联系人、关系或原件标注。适用条件：当前持有人从可见名录进入。
    /// 子功能：区分新建与修订，限制同事项原件，亲历与证据互斥。不适用条件：不从推断直接建关系。
    fn person_editor(&mut self, app: &mut Studio, ui: &mut Ui, people: &V) -> Result<()> {
        if self.cancel_person_edit(ui) {
            return Ok(());
        }
        let previous = self.form.optional("previous");
        let person = self.form.get("person").to_string();
        let old = !previous.is_null();
        if self.mode == "person" {
            heading(ui, app.t, tr(if old { "netEdit" } else { "netNew" }));
            self.form.input(ui, "name", tr("netName"), "");
            self.form.input(ui, "caption", tr("netCaption"), "");
            self.form
                .input(ui, "aliases", tr("netAliases"), tr("netAliasHint"));
            return self.person_save(app,ui,json!({"action":"save_person","previous":previous,"name":self.form.get("name"),"caption":self.form.get("caption"),"aliases":split(self.form.get("aliases"))}));
        }
        let pin = self.mode == "pin";
        heading(ui, app.t, tr(if pin { "netPin" } else { "netRel" }));
        let mut q = json!({"action":"contact_sources"});
        if pin {
            q["person"] = person.clone().into();
        }
        let list = self.contact(&app.desk, q)?;
        if !pin {
            let left = self.form.get("left").to_owned();
            let who = by_id(people, &left).ok_or("missing_target")?;
            ui.label(person_label(who));
            if old {
                ui.label(person_label(
                    by_id(people, self.form.get("right")).ok_or("missing_target")?,
                ));
            } else {
                picker(
                    ui,
                    "right",
                    self.form.val("right"),
                    people,
                    &left,
                    tr("netTo"),
                );
            }
            self.form.input(ui, "label", tr("netLabel"), "");
            self.form.check(ui, "symmetric", tr("netBoth"));
            self.form.input(ui, "until", tr("netWhen"), tr("netDate"));
            self.form.check(ui, "observation", tr("netObserve"));
        }
        if old {
            ui.label(self.form.get("matter"));
        } else if self.form.input(ui, "matter", tr("netMatter"), "").changed() {
            self.form.selected.clear();
            self.form.set("source", "");
        }
        let matter = self.form.get("matter").to_owned();
        if !old
            && !self.form.checked("observation")
            && self.form.unique(
                ui,
                "choose-matter",
                items(&list["sources"]).iter().map(|r| s(&r["matter"])),
                tr("eventPick"),
            )
        {
            self.form
                .set("matter", self.form.get("choose-matter").to_owned());
            self.form.selected.clear();
            self.form.set("source", "");
            return Ok(());
        }
        let sources = items(&list["sources"])
            .iter()
            .filter(|r| r["matter"] == matter || pin && matter.is_empty())
            .filter_map(|r| app.desk.card(s(&r["id"])))
            .collect::<Vec<_>>();
        if pin {
            if sources.is_empty() {
                caption(ui, app.t, tr("netMissing"));
            }
            choose_record(ui, "pin", self.form.val("source"), &sources, true);
            return self.person_save(app,ui,json!({"action":"pin_contact","person":person,"source":self.form.get("source"),"previous":previous}));
        }
        let observe = self.form.checked("observation");
        if observe {
            self.form.memo(ui, "body", tr("netObsHelp"), 4);
        } else {
            caption(
                ui,
                app.t,
                tr(if sources.is_empty() {
                    "netMissing"
                } else {
                    "netEvidence"
                }),
            );
            many_records(
                ui,
                &app.desk,
                "evidence",
                &mut self.form.selected,
                &sources,
                0,
                8,
            );
        }
        let until = crate::draft::time_value(&self.form.optional("until"))?;
        self.person_save(app,ui,json!({"action":"save_relation","left":self.form.get("left"),"right":self.form.get("right"),"matter":matter,"label":self.form.get("label"),
            "symmetric":self.form.checked("symmetric"),"evidence":if observe{json!([])}else{json!(self.form.selected)},"previous":previous,"until":until,
            "observation":if observe{self.form.optional("body")}else{V::Null}}))
    }

    /// 功能名：绘制已核对的关系路径。适用条件：有范围与方向的关系场景。
    /// 子功能：按返回节点和边绘图，区分截断与断开，保留点选详情。不适用条件：不自行推导隐含关系。
    fn draw_people(&mut self, app: &Studio, ui: &mut Ui, g: &V, focused: &str) {
        let t = app.t;
        let msg = match s(&g["status"]) {
            "found" => "netMatch",
            "limit" => "netLimit",
            "disconnected" => "netNone",
            _ => "netLocal",
        };
        caption(
            ui,
            t,
            tr(if g["truncated"] == true {
                "netLimit"
            } else {
                msg
            }),
        );
        let mut graph = Graph::default();
        let mut pos = HashMap::new();
        for person in items(&g["nodes"]) {
            let k = s(&person["id"]);
            let mut tile = Tile::new(k, s(&person["name"]), t.accent("contacts"));
            tile.top = format!("#{}", s(&person["code"]));
            tile.bottom = s(&person["caption"]).into();
            tile.focused = k == self.target;
            tile.selected = k == focused;
            pos.insert(k, graph.push(tile));
        }
        for edge in items(&g["edges"]) {
            let (Some(&left), Some(&right)) =
                (pos.get(s(&edge["left"])), pos.get(s(&edge["right"])))
            else {
                continue;
            };
            let mut tile = Tile::new(s(&edge["id"]), s(&edge["label"]), t.pine);
            tile.small = true;
            tile.selected = focused == tile.key;
            tile.top = s(&edge["matter"]).to_owned();
            tile.bottom = if edge["symmetric"] == true {
                tr("netBoth").to_owned()
            } else {
                "→".into()
            };
            let i = graph.push(tile);
            graph.link(left, i, t.pine, false);
            graph.link(i, right, t.pine, false);
        }
        if let Some(index) = graph.show(ui, app, &mut self.camera) {
            self.form.set("focus", &graph.nodes[index].key);
            self.form.set(
                "kind",
                if graph.nodes[index].small {
                    "relation"
                } else {
                    "person"
                },
            );
        }
    }

    /// 功能名：检查登记、换版或结束。适用条件：所选人物或边的可读条目。
    /// 子功能：依据回读和明确二次确认；修订使用旧版编号。不适用条件：历史视图禁写。
    fn edge_controls(
        &mut self,
        ui: &mut Ui,
        app: &mut Studio,
        value: &V,
        person: &str,
    ) -> Result<bool> {
        let relation = value["left"].is_string();
        if relation {
            ui.label(format!(
                "{} · {}  {}",
                s(&value["matter"]),
                s(&value["label"]),
                datetime(&value["until"])
            ));
            self.refs(ui, app, &value["evidence"]);
        } else {
            caption(
                ui,
                app.t,
                words("desktop", "netGroup", s(&value["category"])),
            );
            self.note(ui, app, s(&value["source"]));
        }
        if !app.can_write() {
            return Ok(false);
        }
        let mut action = None;
        ui.horizontal_wrapped(|ui| {
            if ui.small_button(tr("netRevise")).clicked() {
                self.begin_person_edit(if relation { "relation" } else { "pin" }, person, value);
            }
            if relation && ui.small_button(tr("netEnd")).clicked() {
                action = Some("end_relation");
            }
            if ui.small_button(tr("netRemove")).clicked() {
                action = Some("remove_contact");
            }
        });
        if let Some(action) = action {
            let q = json!({"action":action,"edition":value["edition"]});
            if self.confirm_input(&q, tr("netWarn")) {
                self.commit(app, q)?;
                self.form.set("focus", "");
                return Ok(true);
            }
        }
        if self.output["confirm"]["edition"] == value["edition"] {
            self.confirm_hint(ui, app.t);
        }
        Ok(!self.mode.is_empty())
    }

    /// 功能名：查看关系网、路径与联系人详情。适用条件：当前时点有联系人部件。
    /// 子功能：名录选择、方向查询、画布与原件核对共用同一场景，独立登记变更。不适用条件：不越过历史时点修改。
    pub(super) fn people(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let data = self.directory(app, ui)?;
        let people = &data["people"];
        if !self.mode.is_empty() {
            return self.person_editor(app, ui, people);
        }
        let t = app.t;
        if app.can_write() && ui.button(tr("netNew")).clicked() {
            self.begin_person_edit("person", "", &V::Null);
            return Ok(());
        }
        if self.target.is_empty() {
            return Ok(());
        }
        let mut changed = self.form.unique(
            ui,
            "matter",
            items(&data["matters"])
                .iter()
                .chain(items(&data["review_matters"]))
                .map(s),
            tr("netAll"),
        );
        changed |= picker(
            ui,
            "destination",
            self.form.val("destination"),
            people,
            &self.target,
            tr("netTarget"),
        );
        if self.form.get("direction").is_empty() {
            self.form.set("direction", "both")
        }
        changed |= tags(
            ui,
            self.form.val("direction"),
            &[
                ("both", tr("netBoth")),
                ("out", tr("netOut")),
                ("in", tr("netIn")),
            ],
        );
        ui.horizontal_wrapped(|ui| {
            changed |= self.form.integer(ui, "depth", tr("netDepth"), 2, 6);
        });
        if changed {
            self.form.set("focus", "");
            self.camera = Camera::default();
        }
        let mut q = json!({"action":"contact_scene","start":self.target,"matter":self.form.optional("matter"),"direction":self.form.get("direction"),"target":self.form.optional("destination"),"max_depth":self.form.count("depth")});
        if !self.form.get("focus").is_empty() {
            q["selected"] = json!({"kind":self.form.get("kind"),"id":self.form.get("focus")});
        }
        let scene = self.contact(&app.desk, q)?;
        let selected = &scene["selected"];
        let g = &scene["graph"];
        let p = s(&selected["id"]);
        self.draw_people(app, ui, g, p);
        ui.horizontal_wrapped(|ui| {
            for e in items(&g["edges"]) {
                let who = |k: &str| by_id(people, s(&e[k])).map_or("", |v| s(&v["name"]));
                if ui
                    .selectable_label(
                        e["id"] == p,
                        format!(
                            "{} {} {} {}",
                            who("left"),
                            s(&e["label"]),
                            if e["symmetric"] == true { "↔" } else { "→" },
                            who("right")
                        ),
                    )
                    .clicked()
                {
                    self.form.set("focus", s(&e["id"]));
                    self.form.set("kind", "relation");
                }
            }
        });
        if selected["kind"] == "relation" {
            if let Some(e) = by_id(&g["edges"], p) {
                self.edge_controls(ui, app, e, s(&e["left"]))?;
            }
            return Ok(());
        }
        let detail = &scene["detail"];
        let who = &detail["person"];
        heading(ui, t, &person_label(who));
        if !items(&who["aliases"]).is_empty() {
            caption(ui, t, &encode(&who["aliases"]));
        }
        ui.horizontal_wrapped(|ui| {
            if p != self.target && ui.button(tr("netOrigin")).clicked() {
                self.target = p.into();
                self.form = Fields::default();
                self.camera = Camera::default();
            }
            if ui.button(tr("life")).clicked() {
                self.jump("life", p);
            }
            if app.can_write() {
                for (key, mode) in [
                    ("netEdit", "person"),
                    ("netRel", "relation"),
                    ("netPin", "pin"),
                ] {
                    if ui.button(tr(key)).clicked() {
                        self.begin_person_edit(
                            mode,
                            p,
                            if mode == "person" { who } else { &V::Null },
                        );
                    }
                }
            }
        });
        if !self.mode.is_empty() {
            return Ok(());
        }
        for item in items(&detail["items"]) {
            if self.edge_controls(ui, app, item, p)? {
                return Ok(());
            }
        }
        if !items(&detail["review"]).is_empty() {
            heading(ui, t, tr("netReview"));
        }
        for item in items(&detail["review"]) {
            let v=self.contact(&app.desk,json!({"action":"contact_review","person":p,"matter":item["matter"],"edition":item["edition"]}))?;
            if self.edge_controls(ui, app, &v, p)? {
                return Ok(());
            }
        }
        if !items(&detail["ended"]).is_empty() {
            heading(ui, t, tr("netEnded"));
        }
        for item in items(&detail["ended"]) {
            ui.label(format!(
                "{}  {}",
                s(&item["label"]),
                datetime(&item["until"])
            ));
            self.refs(ui, app, &item["evidence"]);
        }
        Ok(())
    }
}
