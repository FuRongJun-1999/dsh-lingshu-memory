//! 记忆演化沿用持有人工作流。读取与预览不签发写入，确认只提交当前预览的指纹。
use super::*;
use crate::filing::encode;
use lingshu_native::{levels, strict_json};

/// 功能名：翻译演化状态。适用条件：内核返回工作流结果。
/// 子功能：取自浏览器的同一状态表，未知状态保留原码。不适用条件：不推测可写性。
fn term(k: &V) -> &str {
    let name = words("evolution", "terms", s(k));
    if name.is_empty() { s(k) } else { name }
}

/// 功能名：把逐行条件整理为输入。适用条件：用户填写的步骤或检索词。
/// 子功能：忽略空行，保留次序。不适用条件：不解析命令或替用户执行。
fn lines(v: &str) -> Vec<&str> {
    v.lines().map(str::trim).filter(|v| !v.is_empty()).collect()
}

impl Board {
    /// 功能名：切换演化阶段。适用条件：当前时点。
    /// 子功能：继承原件和事项，按阶段隔离输入、依据与确认结果。不适用条件：不从历史投影申请变更。
    pub(super) fn evolution(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let tabs = ["change", "trace", "collect", "page", "assets", "attention"];
        if self.mode.is_empty() {
            self.mode = self.incoming["tab"].as_str().unwrap_or("change").into();
        }
        if self.form.checked("editing") {
            let event = self.form.get("event").to_owned();
            heading(ui, t, &event);
            return self.knowledge(app, ui, &event);
        }
        let choices = tabs
            .iter()
            .enumerate()
            .map(|(i, k)| (*k, s(&DATA["evolution"]["phases"][i][0])))
            .collect::<Vec<_>>();
        if tags(ui, &mut self.mode, &choices) {
            let event = self.form.get("event").to_owned();
            self.form = Fields::default();
            self.form.set("event", event);
            self.output = V::Null;
            self.error = None;
            self.generation += 1;
        }
        let i = tabs.iter().position(|k| *k == self.mode).ok_or("request")?;
        caption(ui, t, s(&DATA["evolution"]["phases"][i][2]));
        if self.mode == "assets" {
            return self.assets(app, ui);
        }
        let cards = app
            .desk
            .cards()
            .iter()
            .filter(|c| active(c) && c["readable"] == true)
            .collect::<Vec<_>>();
        if cards.is_empty() {
            caption(ui, t, tr("evoNoRows"));
            return Ok(());
        }
        if self.form.get("event").is_empty() {
            let row = cards
                .iter()
                .find(|r| r["id"] == self.target)
                .copied()
                .unwrap_or(cards[0]);
            self.form.set("event", s(&row["event"]));
        }
        if self.form.unique(
            ui,
            "event",
            cards.iter().map(|c| s(&c["event"])),
            tr("eventPick"),
        ) {
            let event = self.form.get("event").to_owned();
            self.form = Fields::default();
            self.form.set("event", event);
            self.target.clear();
            self.output = V::Null;
            self.error = None;
        }
        let event = self.form.get("event").to_owned();
        if event.is_empty() {
            return Ok(());
        }
        let rows = cards
            .into_iter()
            .filter(|c| c["event"] == event)
            .collect::<Vec<_>>();
        if self.mode != "page" && choose_record(ui, "target", &mut self.target, &rows, true) {
            self.output = V::Null;
            self.form.selected.clear();
            self.form.set("picked", "");
            self.error = None;
        }
        match self.mode.as_str() {
            "change" => self.changes(app, ui, &event),
            "trace" => self.trace_records(app, ui, &event),
            "collect" => self.collect_packet(app, ui, &event),
            "page" => self.knowledge(app, ui, &event),
            "attention" => self.attention(app, ui),
            _ => Err("request"),
        }
    }

    /// 功能名：按原话核对变化。适用条件：明确事项和原消息。
    /// 子功能：展示候选与受影响项，保存前重新比对指纹；撤回与结案不重写正文。不适用条件：不自动接受建议。
    fn changes(&mut self, app: &mut Studio, ui: &mut Ui, event: &str) -> Result<()> {
        if self.form.memo(ui, "message", tr("evoMessage"), 3).changed() {
            self.output = V::Null;
        }
        if main_btn(ui, app.t, tr("evoReview")).clicked() {
            self.output = V::Null;
            let q = json!({"action":"suggest","event":event,"focus":if self.target.is_empty(){V::Null}else{json!(self.target)},"message":self.form.get("message")});
            self.output = self.work(&app.desk, q)?.as_ref().clone();
            self.form.set("picked", "");
            self.error = None;
        }
        let result = self.output.clone();
        if items(&result["candidates"]).is_empty() {
            ui.label(term(&result["status"]));
            return Ok(());
        }
        for c in items(&result["candidates"]) {
            let k = s(&c["target"]);
            heading(ui, app.t, term(&c["relation"]));
            self.note(ui, app, k);
            caption(
                ui,
                app.t,
                &format!(
                    "{}   {}",
                    words("evolution", "targetReasons", s(&c["reason"])),
                    s(&c["excerpt"])
                ),
            );
            for (key, msg) in [("affected", "evoImpact"), ("unreadable", "evoUnusable")] {
                if !items(&c[key]).is_empty() {
                    caption(ui, app.t, tr(msg));
                    self.refs(ui, app, &c[key]);
                }
            }
            if ui
                .selectable_label(self.form.get("picked") == k, tr("evoPick"))
                .clicked()
            {
                self.form.set("picked", k);
                self.form.set("title", app.desk.card(k).map_or("", title));
                self.form.set("body", s(&c["excerpt"]));
                self.form.set("due", "");
                self.form.toggle("confirm", false);
            }
            if self.form.get("picked") != k {
                continue;
            }
            let mut q = json!({"action":"confirm_change","event":event,"target":k,"message":self.form.get("message"),"fingerprint":c["fingerprint"]});
            if !matches!(s(&c["relation"]), "withdraw" | "close") {
                self.form.input(ui, "title", tr("evoHeading"), "");
                self.form.memo(ui, "body", tr("evoNotes"), 4);
                q["title"] = self.form.optional("title");
                q["body"] = self.form.optional("body");
                if app.desk.card(k).is_some_and(|r| r["kind"] == "promise")
                    && c["relation"] != "challenge"
                {
                    self.form.input(ui, "due", tr("evoDue"), tr("netDate"));
                    q["due"] = crate::draft::time_value(&self.form.optional("due"))?;
                }
            }
            if app.can_write() && main_btn(ui, app.t, tr("evoSave")).clicked() {
                self.commit(app, q)?;
                self.form = Fields::default();
                self.target.clear();
                return Ok(());
            }
        }
        Ok(())
    }

    /// 功能名：沿条件、反证与后继版本查找依据。适用条件：当前事项和目标或条件。
    /// 子功能：按检索步数展示缺口与线索，标记截断。不适用条件：不把遗漏当作不存在。
    fn trace_records(&mut self, app: &Studio, ui: &mut Ui, event: &str) -> Result<()> {
        self.form.memo(ui, "terms", tr("evoTerms"), 3);
        self.form.options(
            ui,
            "origin",
            &[
                ("", tr("evoOrigin")),
                ("stated", tr("lifeSaid")),
                ("observed", tr("lifeFact")),
            ],
            tr("evoOrigin"),
        );
        self.form
            .input(ui, "related", tr("evoRelated"), tr("netAliasHint"));
        ui.horizontal_wrapped(|ui| {
            self.form.integer(ui, "steps", tr("evoSteps"), 32, 512);
        });
        let conditions = lines(self.form.get("terms"))
            .into_iter()
            .map(|term| {
                let mut v = json!({"term":term});
                if !self.form.get("origin").is_empty() {
                    v["origin"] = self.form.optional("origin");
                }
                v
            })
            .collect::<Vec<_>>();
        let q = json!({"action":"trace","event":event,"targets":if self.target.is_empty(){json!([])}else{json!([self.target])},
            "conditions":conditions,"related":crate::filing::split(self.form.get("related")),"max_steps":self.form.count("steps")});
        if main_btn(ui, app.t, tr("evoTrace")).clicked() {
            self.output = json!({"query":q,"result":*self.work(&app.desk,q.clone())?});
            self.error = None;
        }
        if self.output["query"] != q {
            return Ok(());
        }
        let v = self.output["result"].clone();
        heading(ui, app.t, term(&v["status"]));
        if v["truncated"] == true {
            ui.label(tr("evoTruncated"));
        }
        for row in items(&v["gaps"]) {
            ui.label(term(&row["reason"]));
            self.note(ui, app, s(&row["reference"]));
            self.refs(ui, app, &row["leads"]);
        }
        for row in items(&v["searches"]) {
            caption(
                ui,
                app.t,
                &format!("{}  ·  {}", s(&row["event"]), s(&row["condition"]["term"])),
            );
            self.refs(ui, app, &row["leads"]);
        }
        for r in items(&v["addresses"]) {
            self.note(ui, app, s(&r["id"]));
        }
        Ok(())
    }

    /// 功能名：展示真实交付内容。适用条件：由工作流返回的分层阅读包。
    /// 子功能：复用内核解包，区分地址、原文、来源和依据，标出未交付项。不适用条件：不补写未交付的正文。
    fn delivery(&mut self, app: &Studio, ui: &mut Ui, packet: &V) -> Result<()> {
        heading(ui, app.t, term(&packet["status"]));
        caption(
            ui,
            app.t,
            &format!(
                "{}  {}  ·  {}",
                tr("evoUsed"),
                packet["bytes_used"],
                term(&packet["reached"])
            ),
        );
        if let Some(payload) = packet["payload"].as_str().filter(|s| !s.is_empty()) {
            let text = levels::expand(s(&packet["encoding"]), payload)?;
            for line in text.lines() {
                let row = strict_json(line.as_bytes())?;
                self.note(ui, app, s(&row["id"]));
                if let Some(body) = row["body"].as_str() {
                    record_text(ui, app.t, body, 15.);
                    caption(
                        ui,
                        app.t,
                        &format!(
                            "{}  {}   {}  ·  {}",
                            tr("evoSource"),
                            s(&row["source"]),
                            datetime(&row["occurred"]),
                            datetime(&row["learned"])
                        ),
                    );
                    self.refs(ui, app, &row["basis"]);
                } else {
                    caption(ui, app.t, s(&row["id"]));
                }
            }
        }
        for (k, msg) in [("excluded", "evoSkip"), ("oversized", "evoLimit")] {
            if !items(&packet[k]).is_empty() {
                caption(ui, app.t, tr(msg));
                self.refs(ui, app, &packet[k]);
            }
        }
        Ok(())
    }

    /// 功能名：调阅所选版本与可选材料。适用条件：明确原件、层次与阅读预算。
    /// 子功能：按两个上限取包，输入有变化时撤下旧结果。不适用条件：不把地址标为已读正文。
    fn collect_packet(&mut self, app: &Studio, ui: &mut Ui, event: &str) -> Result<()> {
        if self.target.is_empty() {
            caption(ui, app.t, tr("evoTarget"));
            return Ok(());
        }
        if self.form.get("level").is_empty() {
            self.form.set("level", "address");
        }
        tags(
            ui,
            self.form.val("level"),
            &["address", "original", "evidence"].map(|k| (k, words("evolution", "terms", k))),
        );
        ui.horizontal_wrapped(|ui| {
            self.form.integer(ui, "bytes", tr("evoBytes"), 8192, 262144);
            self.form.integer(ui, "items", tr("evoItems"), 16, 64);
        });
        let mut q = json!({"action":"collect","event":event,"targets":[self.target],"level":self.form.get("level"),"max_bytes":self.form.count("bytes"),"max_items":self.form.count("items")});
        if self.form.get("level") == "original" {
            caption(ui, app.t, tr("evoExtra"));
            let rows = app
                .desk
                .cards()
                .iter()
                .filter(|c| {
                    c["id"] != self.target
                        && c["event"] == event
                        && active(c)
                        && c["readable"] == true
                })
                .collect::<Vec<_>>();
            many_records(
                ui,
                &app.desk,
                "extras",
                &mut self.form.selected,
                &rows,
                0,
                32,
            );
            self.form.check(ui, "conserve", tr("evoConserve"));
            q["optional"] = json!(self.form.selected);
            q["packing"] = if self.form.checked("conserve") {
                "conserve"
            } else {
                "compact"
            }
            .into();
        }
        if main_btn(ui, app.t, tr("evoCollect")).clicked() {
            self.output = json!({"query":q,"packet":*self.work(&app.desk,q.clone())?});
            self.error = None;
        }
        if self.output["query"] == q {
            self.delivery(app, ui, &self.output["packet"].clone())?;
        }
        Ok(())
    }

    /// 功能名：按多组直接原文整理知识条目。适用条件：当前事项与可用来源。
    /// 子功能：展示版本变更，预览实际依据后按指纹提交，修改任一字段撤下确认。不适用条件：不可复用旧预览。
    fn knowledge(&mut self, app: &mut Studio, ui: &mut Ui, event: &str) -> Result<()> {
        let entries = self.work(&app.desk, json!({"action":"page","event":event}))?;
        if !self.form.checked("editing") {
            for entry in items(&entries["entries"]) {
                let k = s(&entry["id"]);
                self.note(ui, app, k);
                caption(ui, app.t, term(&entry["status"]));
                if let Some(prev) = entry["previous"].as_str() {
                    ui.label(tr("evoPrevious"));
                    self.note(ui, app, prev);
                }
                for route in items(&entry["routes"]) {
                    caption(
                        ui,
                        app.t,
                        &format!("{}  ·  {}", tr("evoRoute"), term(&route["state"])),
                    );
                    self.refs(ui, app, &route["refs"]);
                }
                for (key, msg) in [("added", "evoAdded"), ("removed", "evoRemoved")] {
                    if !items(&entry[key]).is_empty() {
                        ui.label(tr(msg));
                        self.refs(ui, app, &entry[key]);
                    }
                }
                if app.can_write() && ui.button(tr("evoRevise")).clicked() {
                    let detail = self.request(&app.desk, json!({"op":"detail","id":k}))?;
                    self.form.set("previous", k);
                    self.form.set("title", title(&detail["card"]));
                    self.form.set("body", s(&detail["body"]));
                    self.form
                        .set("groups", items(&entry["routes"]).len().max(1).to_string());
                    for (i, r) in items(&entry["routes"]).iter().enumerate() {
                        self.form.set(&format!("path{i}"), encode(&r["refs"]));
                    }
                    self.form.toggle("editing", true);
                }
            }
            if app.can_write() && main_btn(ui, app.t, tr("evoNew")).clicked() {
                self.form.toggle("editing", true);
                self.form.set("groups", "1");
            }
            return Ok(());
        }
        if ui.button(tr("cancel")).clicked() {
            app.dialog = Dialog::Discard(Leave::Edit);
            return Ok(());
        }
        self.form.input(ui, "title", tr("evoHeading"), "");
        self.form.memo(ui, "body", tr("evoNotes"), 5);
        let sources = app
            .desk
            .cards()
            .iter()
            .filter(|c| c["event"] == event && c["use"] == "ready" && items(&c["paths"]).is_empty())
            .collect::<Vec<_>>();
        let count = self.form.count("groups");
        let mut paths = vec![];
        for i in 0..count {
            let key = format!("path{i}");
            let mut path = crate::filing::split(self.form.get(&key));
            ui.push_id(i, |ui| {
                ui.label(format!("{} {}", tr("evoPath"), i + 1));
                if many_records(ui, &app.desk, &key, &mut path, &sources, 0, 16) {
                    self.form.set(&key, encode(&json!(path)));
                }
            });
            paths.push(path);
        }
        if count < 8 && ui.button(tr("evoAddPath")).clicked() {
            self.form.set("groups", (count + 1).to_string());
        }
        if count > 1 && ui.button(cat("remove")).clicked() {
            self.form.set("groups", (count - 1).to_string());
        }
        self.form
            .integer(ui, "bytes", tr("evoBytes"), 32768, 262144);
        let mut q = json!({"action":"preview_entry","event":event,"previous":self.form.optional("previous"),"title":self.form.get("title"),"body":self.form.get("body"),"paths":paths,"max_bytes":self.form.count("bytes")});
        if ui.button(tr("evoPreview")).clicked() {
            self.output = json!({"query":q,"result":*self.work(&app.desk,q.clone())?});
            self.error = None;
        }
        if self.output["query"] != q {
            self.output = V::Null;
            return Ok(());
        }
        let result = self.output["result"].clone();
        if result["status"] == "review" {
            self.delivery(app, ui, &result["packet"])?;
            if main_btn(ui, app.t, tr("evoPublish")).clicked() {
                q["action"] = "publish_entry".into();
                q["fingerprint"] = result["fingerprint"].clone();
                self.commit(app, q)?;
                self.form = Fields::default();
                self.form.set("event", event);
            }
        } else {
            ui.label(term(&result["status"]));
        }
        Ok(())
    }
}
