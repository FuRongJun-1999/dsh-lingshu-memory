//! 独立复核技能与个人关注设置。所有步骤均为文本，只有确认操作能登记。
use super::*;
use crate::filing::encode;

/// 功能名：读取技能复核状态。适用条件：练习工作流返回状态码。
/// 子功能：共用浏览器词表，未知值保留原码。不适用条件：不由显示文案推断是否通过。
fn state(v: &V) -> &str {
    let text = words("practices", "names", s(v));
    if text.is_empty() { s(v) } else { text }
}
impl Board {
    /// 功能名：呈现两套技能复核读数。适用条件：已返回本地与迁移报告。
    /// 子功能：逐项标出反例、缺口和依据。不适用条件：不把本地通过外推到其他任务。
    fn audit_report(&mut self, app: &Studio, ui: &mut Ui, audit: &V) {
        for (k, title) in [("local", "evoLocal"), ("transfer", "evoTransfer")] {
            let report = &audit[k];
            if !report.is_object() {
                continue;
            }
            caption(
                ui,
                app.t,
                &format!(
                    "{}  ·  {}  ·  {}   {}",
                    tr(title),
                    state(&report["status"]),
                    report["passed"],
                    encode(&report["missing"])
                ),
            );
            self.refs(ui, app, &report["failures"]);
        }
    }

    /// 功能名：核对清单内容并选择版本。适用条件：当前预览和输入完全一致。
    /// 子功能：仅对可新增、替换或刷新依据的版本提交包、前版与指纹。不适用条件：不执行清单或自动覆盖。
    fn asset_preview(&mut self, app: &mut Studio, ui: &mut Ui, q: V) -> Result<()> {
        if self.output["query"] != q {
            self.output = V::Null;
            self.form.toggle("reviewed", false);
        }
        if main_btn(ui, app.t, tr("evoRecheck")).clicked() {
            self.output = V::Null;
            self.form.toggle("reviewed", false);
            let preview = self.work(&app.desk, q.clone())?;
            self.output = json!({"query":q,"result":*preview});
            self.error = None;
        }
        let result = self.output["result"].clone();
        if result.is_null() {
            return Ok(());
        }
        let report = &result["audit"];
        heading(ui, app.t, state(&report["status"]));
        self.audit_report(app, ui, report);
        record_text(ui, app.t, s(&result["package"]), 14.);
        let plan = &result["placement"];
        let action = s(&plan["action"]);
        let label = words("desktop", "evoPlan", action);
        if app.can_write()
            && report["status"] == "review"
            && matches!(action, "create" | "replace" | "renew")
        {
            self.form.check(ui, "reviewed", tr("evoReady"));
            if ui
                .add_enabled(self.form.checked("reviewed"), Button::new(label))
                .clicked()
            {
                self.commit(app,json!({"action":"pin_skill","package":result["package"],"mode":result["mode"],"fingerprint":report["fingerprint"],"previous":plan["previous"]}))?;
                self.form = Fields::default();
            }
        } else {
            caption(ui, app.t, label);
        }
        Ok(())
    }

    /// 功能名：使用已核对的技能清单。适用条件：选择确切的清单版本。
    /// 子功能：显示适用范围、按输入核对并允许复制，失去依据的条目先复核。不适用条件：不在本机执行步骤。
    fn asset_use(&mut self, app: &mut Studio, ui: &mut Ui, asset: &V) -> Result<()> {
        let recipe = &asset["recipe"];
        heading(ui, app.t, state(&asset["status"]));
        ui.label(s(&recipe["boundary"]));
        self.audit_report(app, ui, &asset["audit"]);
        if asset["status"] == "recheck" {
            return self.asset_preview(
                app,
                ui,
                json!({"action":"reevaluate_skill","id":asset["id"]}),
            );
        }
        if asset["status"] != "ready" {
            return Ok(());
        }
        let (values, changed) = skills::conditions(ui, &mut self.form, &recipe["fields"]);
        if changed {
            self.output = V::Null;
        }
        if ui.button(tr("evoExport")).clicked() {
            let r = self.work(&app.desk, json!({"action":"export_skill","id":asset["id"]}))?;
            ui.ctx().copy_text(s(&r["package"]).to_owned());
            app.say(tr("clipboard"));
        }
        if main_btn(ui, app.t, tr("evoUse")).clicked() {
            self.output=self.work(&app.desk,json!({"action":"use_skill","id":asset["id"],"version":asset["version"],"values":values}))?.as_ref().clone();
        }
        if self.output.is_object() {
            ui.label(state(&self.output["status"]));
            for k in ["missing", "unknown"] {
                if !items(&self.output[k]).is_empty() {
                    ui.label(encode(&self.output[k]));
                }
            }
            for (n, line) in items(&self.output["steps"]).iter().enumerate() {
                ui.label(format!("{}. {}", n + 1, s(line)));
            }
            caption(ui, app.t, tr("evoOnly"));
        }
        Ok(())
    }

    /// 功能名：浏览、提炼及迁入技能。适用条件：当前时点，候选按名称版本选取。
    /// 子功能：独立区分清单使用、原试验提炼和外来文本核验。不适用条件：不接受未知版本自动确认。
    pub(super) fn assets(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        if self.incoming["name"].is_string() {
            self.form.set("panel", "extract");
            if let Some(i) = items(&app.desk.state["skills"]).iter().position(|m| {
                m["name"] == self.incoming["name"] && m["version"] == self.incoming["version"]
            }) {
                self.form.set("method", i.to_string());
            }
            self.incoming = V::Null;
        }
        if tags(
            ui,
            self.form.val("panel"),
            &[
                ("", tr("evoAssets")),
                ("extract", tr("evoExtract")),
                ("import", tr("evoImport")),
            ],
        ) {
            let panel = self.form.get("panel").to_owned();
            self.form = Fields::default();
            self.form.set("panel", panel);
            self.output = V::Null;
        }
        match self.form.get("panel") {
            "import" => {
                self.form.memo(ui, "package", tr("evoPackage"), 7);
                self.asset_preview(
                    app,
                    ui,
                    json!({"action":"review_transfer","package":self.form.get("package")}),
                )
            }
            "extract" => {
                let methods = items(&app.desk.state["skills"]);
                for (i, m) in methods
                    .iter()
                    .enumerate()
                    .filter(|(_, m)| m["status"] == "candidate")
                {
                    if ui
                        .selectable_label(
                            self.form.get("method") == i.to_string(),
                            format!("{}  ·  {}", s(&m["name"]), s(&m["version"])),
                        )
                        .clicked()
                    {
                        self.form.set("method", i.to_string());
                    }
                }
                let Some(m) = self
                    .form
                    .get("method")
                    .parse::<usize>()
                    .ok()
                    .and_then(|i| methods.get(i))
                else {
                    if ui.button(tr("skills")).clicked() {
                        self.jump("skills", "");
                    }
                    return Ok(());
                };
                self.form.memo(ui, "stepsText", tr("evoChecklist"), 5);
                self.form.memo(ui, "boundary", tr("evoBoundary"), 2);
                let steps = self
                    .form
                    .get("stepsText")
                    .lines()
                    .map(str::trim)
                    .filter(|x| !x.is_empty())
                    .collect::<Vec<_>>();
                self.asset_preview(app,ui,json!({"action":"extract_skill","name":m["name"],"version":m["version"],"steps":steps,"boundary":self.form.get("boundary")}))
            }
            _ => {
                let data = self.work(&app.desk, json!({"action":"catalog"}))?;
                let assets = &data["assets"];
                if items(assets).is_empty() {
                    ui.label(tr("evoEmpty"));
                }
                for item in items(assets) {
                    let id = s(&item["id"]);
                    if ui
                        .selectable_label(
                            self.form.get("asset") == id,
                            format!(
                                "{}  ·  {}  ·  {}",
                                s(&item["name"]),
                                s(&item["version"]),
                                state(&item["status"])
                            ),
                        )
                        .clicked()
                    {
                        self.form = Fields::default();
                        self.form.set("asset", id);
                        self.output = V::Null;
                    }
                }
                if let Some(item) = by_id(assets, self.form.get("asset")) {
                    self.asset_use(app, ui, item)?;
                }
                Ok(())
            }
        }
    }

    /// 功能名：试算或登记个人关注。适用条件：当前可读原件与联系人部件。
    /// 子功能：按版本调整偏好、偏差、天数及取消，检索时分别展示前后次序。不适用条件：不修改受保护事项或依据内容。
    pub(super) fn attention(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let list = self.work(&app.desk, json!({"action":"attention"}))?;
        let current = items(&list["signals"])
            .iter()
            .find(|v| v["target"] == self.target);
        if let Some(setting) = current {
            caption(
                ui,
                app.t,
                &format!(
                    "{} {}  ·  {} {}",
                    tr("evoFactor"),
                    setting["factor"],
                    tr("evoValid"),
                    datetime(&setting["expires"])
                ),
            );
        }
        if let Some(r) = app.desk.card(&self.target)
            && r["role"] != "duty"
            && app.can_write()
        {
            if self.form.get("feedback") != self.target {
                self.form.set("feedback", &self.target);
                self.form.set(
                    "preference",
                    current.map_or("0".into(), |v| v["preference"].to_string()),
                );
                self.form.set(
                    "feel",
                    current
                        .and_then(|v| v["deviation"].as_f64())
                        .map_or(String::new(), |n| n.to_string()),
                );
            }
            tags(
                ui,
                self.form.val("preference"),
                &[
                    ("1", tr("evoFocus")),
                    ("0", tr("evoNormal")),
                    ("-1", tr("evoLess")),
                ],
            );
            self.form.input(ui, "feel", tr("evoFeel"), "0 – 1");
            ui.horizontal_wrapped(|ui| {
                self.form.integer(ui, "days", tr("evoDays"), 14, 365);
            });
            let mut q = None;
            if ui.button(tr("evoSet")).clicked() {
                let dev = match self.form.get("feel").trim() {
                    "" => V::Null,
                    x => json!(
                        x.parse::<f64>()
                            .ok()
                            .filter(|v| v.is_finite())
                            .ok_or("feeling")?
                    ),
                };
                q = Some(
                    json!({"action":"set_attention","target":self.target,"previous":current.map(|v|&v["id"]),"preference":self.form.get("preference").parse::<i64>().map_err(|_|"feedback")?,"days":self.form.count("days"),"deviation":dev}),
                );
            }
            if let Some(setting) = current
                && ui.button(tr("evoClear")).clicked()
            {
                q = Some(json!({"action":"clear_attention","id":setting["id"]}));
            }
            if let Some(q) = q
                && self.confirm_input(&q, tr("evoSaveCheck"))
            {
                self.commit(app, q)?;
                self.form.set("feedback", "");
                return Ok(());
            }
            self.confirm_hint(ui, app.t);
        }
        if field(ui, "phrase", self.form.val("phrase"), tr("evoPhrase")).changed() {
            self.output = V::Null;
        }
        if ui.button(tr("evoCompare")).clicked() {
            self.output = self
                .work(
                    &app.desk,
                    json!({"action":"compare_attention","phrase":self.form.get("phrase")}),
                )?
                .as_ref()
                .clone();
        }
        let data = self.output.clone();
        for row in items(&data["ranking"]) {
            caption(
                ui,
                app.t,
                &format!(
                    "{} {}   →   {} {}  ·  {} {}",
                    tr("evoBefore"),
                    row["before"],
                    tr("evoAfter"),
                    row["after"],
                    tr("evoFactor"),
                    row["factor"]
                ),
            );
            self.note(ui, app, s(&row["id"]));
        }
        Ok(())
    }
}
