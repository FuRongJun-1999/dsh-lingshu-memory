//! 候选方法和试验按名称、版本及当前会话绑定。试用只核对条件。
use super::*;

/// 功能名：核对三态条件。适用条件：当前候选或清单指定的字段。
/// 子功能：明确保留未知、具备和缺少，返回本轮输入与变更标记。不适用条件：不推断未填写的条件。
pub(super) fn conditions(ui: &mut Ui, form: &mut Fields, keys: &V) -> (V, bool) {
    let mut values = json!({});
    let mut changed = false;
    for (i, k) in items(keys).iter().enumerate() {
        let name = s(k);
        let key = format!("condition-{i}");
        ui.push_id(&key, |ui| {
            ui.label(name);
            changed |= tags(
                ui,
                form.val(&key),
                &[
                    ("", tr("skUnknown")),
                    ("yes", tr("has")),
                    ("no", tr("lacks")),
                ],
            );
        });
        values[name] = match form.get(&key) {
            "yes" => true.into(),
            "no" => false.into(),
            _ => V::Null,
        };
    }
    (values, changed)
}

impl Board {
    /// 功能名：从方法或探针创建试验草稿。适用条件：当前可写且已选定版本。
    /// 子功能：从原训练项取全套输入字段，只带入已核条件，实际结果另填。不适用条件：不保存未确认草稿。
    fn trial_draft(
        &mut self,
        app: &mut Studio,
        method: &V,
        probe: bool,
        applied: bool,
    ) -> Result<()> {
        check(app.can_write(), "historical")?;
        let mut draft = Draft::new(&app.desk, "trial")?;
        let source = s(&method["training"][0]);
        let mut inputs = method["probe"]["conditions"].clone();
        let mut event = "";
        if !probe && !source.is_empty() {
            let sample = self.request(&app.desk, json!({"op":"detail","id":source}))?;
            let trial = &sample["trial"];
            check(
                trial["method"] == method["name"] && trial["version"] == method["version"],
                "stale_target",
            )?;
            inputs = trial["inputs"].clone();
            for pair in inputs.as_array_mut().ok_or("inputs")? {
                pair[1] = if applied {
                    self.output["values"][s(&pair[0])].clone()
                } else {
                    V::Null
                };
            }
            if applied {
                event = app.desk.card(source).map_or("", |c| s(&c["event"]));
            }
        }
        draft.set_trial(method, &inputs, event, applied);
        app.dialog = Dialog::Write(Box::new(draft));
        Ok(())
    }

    /// 功能名：核对可试用方法。适用条件：当前时点且有独立核验的候选。
    /// 子功能：修改输入即清除旧结果，按回执开启结果登记或清单整理。不适用条件：条件未知时不预填实际结果。
    fn try_method(&mut self, app: &mut Studio, ui: &mut Ui, method: &V) -> Result<()> {
        let (values, changed) = conditions(ui, &mut self.form, &method["conditions"]);
        if changed {
            self.output = V::Null;
        }
        if main_btn(ui, app.t, tr("skCheck")).clicked() {
            self.output = V::Null;
            let result=self.request(&app.desk,json!({"op":"skill","name":method["name"],"version":method["version"],"values":values}))?;
            self.output = json!({"result":*result,"values":values});
        }
        let result = &self.output["result"];
        if let Some(status) = result["status"].as_str() {
            ui.label(format!(
                "{}  {}",
                words("desktop", "skState", status),
                crate::filing::encode(&result["gaps"])
            ));
            if matches!(status, "missing" | "conditions_met") && ui.button(tr("skRecord")).clicked()
            {
                self.trial_draft(app, method, false, true)?;
            }
        }
        if ui.button(tr("skPackage")).clicked() {
            self.send(
                "evolution",
                json!({"tab":"assets","name":method["name"],"version":method["version"]}),
            );
        }
        Ok(())
    }

    /// 功能名：查看方法与技能。适用条件：工作台已返回可见试验分组。
    /// 子功能：展示候选缩减、反例和可回读证据，区分训练、核验和迁移。不适用条件：历史时点只读，不代替真实试验。
    pub(super) fn skills(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let group = items(&app.desk.state["skills"]);
        if group.is_empty() {
            caption(ui, t, tr("skNone"));
            if app.can_write() && ui.button(tr("trial")).clicked() {
                app.go("trial");
            }
            return Ok(());
        }
        if self.mode.is_empty() {
            self.mode = group
                .iter()
                .position(|m| {
                    ["training", "held", "transfer"]
                        .iter()
                        .any(|k| member(&m[*k], &self.target))
                })
                .unwrap_or(0)
                .to_string();
        }
        let list = group
            .iter()
            .enumerate()
            .map(|(i, m)| {
                (
                    i.to_string(),
                    format!(
                        "{}  ·  {}  ·  {}",
                        s(&m["name"]),
                        s(&m["version"]),
                        words("desktop", "skillStatus", s(&m["status"]))
                    ),
                )
            })
            .collect::<Vec<_>>();
        if choose(
            ui,
            "method",
            &mut self.mode,
            &list
                .iter()
                .map(|(i, n)| (i.as_str(), n.as_str()))
                .collect::<Vec<_>>(),
            tr("skills"),
        ) {
            self.form = Fields::default();
            self.output = V::Null;
        }
        let pos = self.mode.parse::<usize>().unwrap_or(0).min(group.len() - 1);
        let method = group[pos].clone();
        heading(ui, t, &list[pos].1);
        if app.can_write() && ui.button(tr("trial")).clicked() {
            self.trial_draft(app, &method, false, false)?;
        }
        let rules = items(&method["alternatives"]);
        if !rules.is_empty() {
            ui.horizontal_wrapped(|ui| {
                ui.label(tr("skRules"));
                for (i, n) in rules.iter().enumerate() {
                    if i == 0 {
                        ui.label(n.to_string());
                    } else {
                        ui.label("→");
                        if ui.link(n.to_string()).clicked() {
                            self.read(s(&method["training"][i - 1]))
                        }
                    }
                }
                if let Some(bits) = method["reduction_bits"].as_f64() {
                    caption(ui, t, &format!("  {bits:.2} {}", tr("skBits")));
                }
            });
        }
        if !items(&method["conditions"]).is_empty() {
            ui.label(format!(
                "{}  ·  {}",
                tr("skConditions"),
                crate::filing::encode(&method["conditions"])
            ));
        }
        if !items(&method["gaps"]).is_empty() {
            ui.label(format!(
                "{}  ·  {}",
                tr("skGaps"),
                crate::filing::encode(&method["gaps"])
            ));
        }
        let probe = &method["probe"];
        if probe.is_object() {
            heading(ui, t, tr("skNext"));
            for c in items(&probe["conditions"]) {
                ui.label(format!(
                    "{} · {}",
                    s(&c[0]),
                    tr(if c[1] == true { "has" } else { "lacks" })
                ));
            }
            caption(
                ui,
                t,
                &format!(
                    "{} {}   {} {}",
                    tr("skYes"),
                    probe["predict_success"],
                    tr("skNo"),
                    probe["predict_failure"]
                ),
            );
            if app.can_write() && ui.button(tr("skObserve")).clicked() {
                self.trial_draft(app, &method, true, false)?;
            }
        }
        if method["status"] == "candidate" {
            let n = items(&method["transfer"])
                .len()
                .saturating_sub(items(&method["transfer_unverified"]).len());
            if n > 0 {
                caption(
                    ui,
                    t,
                    &format!("{}  {} / {n}", tr("skResults"), method["transfer_hits"]),
                );
            }
            if app.can_write() {
                self.try_method(app, ui, &method)?;
            }
        }
        for key in [
            "failures",
            "split_results",
            "transfer_unverified",
            "training",
            "held",
            "transfer",
        ] {
            let ids = &method[key];
            if !items(ids).is_empty() {
                CollapsingHeader::new(format!(
                    "{} · {}",
                    words("desktop", "skProof", key),
                    items(ids).len()
                ))
                .id_salt((pos, key))
                .show(ui, |ui| self.refs(ui, app, ids));
            }
        }
        Ok(())
    }
}
