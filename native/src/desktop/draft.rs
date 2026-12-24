//! 原生登记、换版、例外、反证及试验共用的草稿。只有确认时才构造写入请求。
use super::*;
use crate::{
    bench::{choose_record, field, items, main_btn},
    filing::{Filing, encode, split},
};
use lingshu_native::{catalog, check, instant};
use std::collections::{BTreeMap, BTreeSet};
use uuid::Uuid;

fn entry(ui: &mut Ui, key: &str, v: &mut V, hint: &str) {
    let mut text = s(v).to_owned();
    ui.horizontal(|ui| {
        ui.add_sized([106., 28.], Label::new(tr(key)));
        if field(ui, key, &mut text, hint).changed() {
            *v = text.into()
        }
    });
}
pub(crate) fn time_value(v: &V) -> Result<V> {
    let raw = s(v).trim();
    if raw.is_empty() {
        return Ok(V::Null);
    }
    let mut time = raw.replace(' ', "T");
    if time.len() == 16 {
        time.push_str(":00")
    }
    if !time.ends_with('Z') && !time.get(11..).is_some_and(|s| s.contains(['+', '-'])) {
        time.push_str("+08:00")
    }
    let parsed = instant(&time)?;
    Ok(lingshu_native::stamp(parsed).into())
}
pub(crate) fn date_help(ui: &mut Ui, d: &Reader, phrase: &mut String, hint: &mut V, due: &mut V) {
    let mut lookup = false;
    ui.horizontal_wrapped(|ui| {
        if ui
            .add(
                TextEdit::singleline(phrase)
                    .hint_text(tr("relativeDate"))
                    .char_limit(64)
                    .desired_width(266.),
            )
            .changed()
        {
            *hint = V::Null
        }
        if ui.button(tr("lookupDay")).clicked() {
            lookup = true
        }
    });
    if lookup {
        *hint = d
            .request(json!({"op":"hint","phrase":phrase.trim()}))
            .unwrap_or_else(|_| json!({}));
    }
    if !hint.is_null() {
        ui.horizontal_wrapped(|ui| {
            let dates = items(&hint["options"]);
            ui.label(tr(if dates.is_empty() {
                "unclearDay"
            } else {
                "candidateDate"
            }));
            for date in dates {
                if ui.button(s(date)).clicked() {
                    let time = s(due).get(11..16).unwrap_or("09:00");
                    *due = format!("{} {time}", s(date)).into()
                }
            }
        });
    }
}
fn choices(ui: &mut Ui, heading: &str, selected: &mut V, values: &[(&str, &str)]) {
    ui.horizontal_wrapped(|ui| {
        ui.add_sized([106., 28.], Label::new(heading));
        for &(k, name) in values {
            ui.selectable_value(selected, k.into(), name);
        }
    });
}
fn binary(ui: &mut Ui, v: &mut V, yes: &str, no: &str) {
    for (b, k) in [(true, yes), (false, no)] {
        ui.selectable_value(v, b.into(), tr(k));
    }
}
fn parse_num(text: &str, k: &'static str) -> Result<V> {
    if text.trim().is_empty() {
        return Ok(V::Null);
    }
    let num = text.trim().parse::<f64>().map_err(|_| k)?;
    check(num.is_finite() && num >= 0., k)?;
    Ok(json!(num))
}
pub struct Draft {
    pub(super) op: String,
    pub(super) note: V,
    target: V,
    tag: String,
    auto: bool,
    head: V,
    config: V,
    filing: Filing,
    errors: Option<&'static str>,
    date_query: String,
    date_suggestions: V,
    subject: String,
    specific: bool,
    paths: Vec<Vec<String>>,
    uncertain: bool,
    costs: BTreeMap<&'static str, String>,
    trial: V,
    application: bool,
    resume_name: String,
}
impl Draft {
    pub fn can_keep(&self, d: &Reader) -> bool {
        d.state["config"] == self.config
            && (self.target.is_null() || d.card(s(&self.target)).is_some())
    }
    pub(super) fn new(d: &Reader, op: &str) -> Result<Self> {
        check(!d.historical(), "historical")?;
        let old = &d.detail["card"];
        let revision = matches!(op, "edit" | "change");
        let target = if revision || op == "override" {
            old["id"].clone()
        } else {
            V::Null
        };
        let plugins = items(&d.state["plugins"])
            .iter()
            .filter(|p| p["enabled"] == true)
            .collect::<Vec<_>>();
        let part = if op == "trial" || op == "challenge" {
            "diary"
        } else {
            &d.tab
        };
        let default = plugins
            .iter()
            .find(|p| p["id"] == *part)
            .or_else(|| plugins.first())
            .ok_or("disabled")?;
        let mut kind = s(&default["kinds"][0]);
        let mut event = "";
        let mut title = String::new();
        let mut p = s(&default["id"]);
        match op {
            "override" => {
                check(old["can_override"] == true, "override")?;
                kind = "preference";
                p = "contacts";
                event = s(&old["event"]);
                title = format!("{} · {}", label("recall", "label"), s(&old["title"]));
            }
            "challenge" => {
                check(matches!(p, "diary" | "library"), "disabled")?;
                if p == "diary" {
                    kind = "event"
                }
                event = s(&old["event"]);
                title = format!("{} · {}", tr("challenge"), s(&old["title"]));
            }
            "trial" => {
                check(p == "diary", "disabled")?;
                kind = "trial";
            }
            _ => (),
        }
        let mut n = if revision {
            let old_note = d.edit_note()?;
            check(
                items(&old_note["paths"])
                    .iter()
                    .flat_map(items)
                    .chain(items(&old_note["against"]))
                    .all(|k| d.card(s(k)).is_some()),
                "missing_reference",
            )?;
            old_note
        } else {
            json!({"part":p,"kind":kind,"event":event,"title":title.chars().take(96).collect::<String>(),"body":"","tags":[],"source":"","role":"normal","origin":if op=="trial"{"observed"}else{"stated"},"complete":true,"paths":[],"against":if op=="challenge"{json!([old["id"]])}else{json!([])}})
        };
        n["id"] = Uuid::new_v4().simple().to_string().into();
        if op != "edit" {
            n["occurred"] = d.request(json!({"op":"clock"}))?["now"].clone()
        }
        let mut costs = BTreeMap::new();
        for k in [
            "acquisition",
            "maintenance",
            "rebuild",
            "verify",
            "chance",
            "deviation",
            "expression",
        ] {
            let value = &n[if k == "deviation" || k == "expression" {
                "feeling"
            } else {
                "cost"
            }][k];
            costs.insert(
                k,
                if value.is_number() {
                    value.to_string()
                } else {
                    String::new()
                },
            );
        }
        let paths = serde_json::from_value(n["paths"].clone()).map_err(|_| "paths")?;
        let tag = encode(&n["tags"]);
        let uncertain = n["complete"] == false;
        let trial = if n["trial"].is_object() {
            n["trial"].clone()
        } else {
            json!({"version":"v1","method":"","split":"learn","passed":null,"inputs":[["",null]]})
        };
        Ok(Self {
            op: op.into(),
            note: n,
            target,
            tag,
            auto: false,
            head: d.state["head"].clone(),
            config: d.state["config"].clone(),
            filing: Filing::empty(d),
            errors: None,
            date_query: String::new(),
            date_suggestions: V::Null,
            subject: String::new(),
            specific: false,
            paths,
            uncertain,
            costs,
            trial,
            application: false,
            resume_name: String::new(),
        })
    }
    pub(super) fn continuation(&mut self, session: &V) {
        self.resume_name = s(&session["name"]).into();
        self.note["event"] = session["name"].clone();
        self.filing.resume(session);
    }
    pub(super) fn set_trial(&mut self, method: &V, inputs: &V, event: &str, application: bool) {
        self.trial["method"] = method["name"].clone();
        self.trial["version"] = method["version"].clone();
        if !items(inputs).is_empty() {
            self.trial["inputs"] = inputs.clone()
        }
        self.note["event"] = event.into();
        self.application = application;
        if application {
            self.trial["split"] = V::Null
        }
    }
    fn condition_editor(&mut self, ui: &mut Ui) {
        let t = &mut self.trial;
        if self.application {
            ui.label(tr("trialPrefill"));
        }
        ui.add_enabled_ui(!self.application, |ui| {
            entry(ui, "method", &mut t["method"], "");
            entry(ui, "version", &mut t["version"], "");
        });
        let choices_all = [
            ("learn", tr("learn")),
            ("check", tr("checkSplit")),
            ("transfer", tr("transfer")),
        ];
        choices(
            ui,
            tr("split"),
            &mut t["split"],
            &choices_all[usize::from(self.application)..],
        );
        ui.horizontal_wrapped(|ui| {
            ui.add_sized([106., 28.], Label::new(tr("passed")));
            binary(ui, &mut t["passed"], "pass", "fail")
        });
        ui.small(tr("conditionTip"));
        let inputs = t["inputs"].as_array_mut().unwrap();
        let mut remove = None;
        for (i, pair) in inputs.iter_mut().enumerate() {
            ui.push_id(i, |ui| {
                ui.horizontal_wrapped(|ui| {
                    let mut name = s(&pair[0]).to_owned();
                    if ui
                        .add(
                            TextEdit::singleline(&mut name)
                                .hint_text(tr("conditionName"))
                                .char_limit(48)
                                .desired_width((ui.available_width() - 245.).max(142.)),
                        )
                        .changed()
                    {
                        pair[0] = name.into()
                    }
                    binary(ui, &mut pair[1], "has", "lacks");
                    if ui.button(label("catalog", "remove")).clicked() {
                        remove = Some(i)
                    }
                });
            });
        }
        if let Some(i) = remove {
            inputs.remove(i);
        }
        if inputs.len() < 8 && ui.button(tr("addCondition")).clicked() {
            inputs.push(json!(["", null]))
        }
    }
    fn dependencies(&mut self, ui: &mut Ui, d: &Reader) {
        let locked = !items(&self.note["against"]).is_empty() && self.op != "challenge";
        ui.small(label("parameters", "paths"));
        let all = d
            .cards()
            .iter()
            .filter(|v| v["state"] == "live" && v["id"] != self.target)
            .collect::<Vec<_>>();
        let mut remove = None;
        for (i, list) in self.paths.iter_mut().enumerate() {
            ui.push_id(i, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(format!("{}  {}", tr("refs"), i + 1)).font(bold(15.)));
                    if !locked && ui.button(label("catalog", "remove")).clicked() {
                        remove = Some(i)
                    }
                });
                let mut drop = None;
                for (j, k) in list.iter().enumerate() {
                    ui.horizontal_wrapped(|ui| {
                        let name = d.card(k).map_or(tr("blockedRead"), |v| s(&v["title"]));
                        ui.label(format!("{name}  ·  #{k}"));
                        if !locked && ui.small_button("×").clicked() {
                            drop = Some(j)
                        }
                    });
                }
                if let Some(j) = drop {
                    list.remove(j);
                }
                if !locked && list.len() < 32 {
                    let pool = all
                        .iter()
                        .copied()
                        .filter(|v| !list.iter().any(|x| v["id"] == *x))
                        .collect::<Vec<_>>();
                    let mut chosen = String::new();
                    if choose_record(ui, "paths", &mut chosen, &pool, false) {
                        list.push(chosen)
                    }
                }
            });
        }
        if let Some(i) = remove {
            self.paths.remove(i);
        }
        if !locked {
            if self.paths.len() < 16 && ui.button(tr("newPath")).clicked() {
                self.paths.push(Vec::new())
            }
            ui.checkbox(&mut self.uncertain, tr("incompleteDeps"));
        }
    }
    fn optional_number(&mut self, ui: &mut Ui, k: &'static str) {
        ui.horizontal_wrapped(|ui| {
            ui.add_sized([162., 28.], Label::new(tr(k)));
            ui.add(
                TextEdit::singleline(self.costs.get_mut(k).unwrap())
                    .char_limit(22)
                    .desired_width(104.)
                    .hint_text(if k == "maintenance" { "0" } else { "—" }),
            );
            if !matches!(k, "chance" | "deviation" | "expression") {
                ui.label(tr("minutes"));
            }
        });
    }

    pub(super) fn show(&mut self, ui: &mut Ui, d: &Reader) -> bool {
        let op = self.op.as_str();
        let revision = matches!(op, "change" | "edit");
        let trial = op == "trial";
        let exception = op == "override";
        let n = &mut self.note;
        ui.small(label(
            "operations",
            if op == "edit" { "correct" } else { op },
        ));
        if !self.resume_name.is_empty() {
            ui.label(format!("{}  ·  {}", tr("resumeSession"), self.resume_name));
        }
        if op == "challenge" || exception {
            ui.label(RichText::new(s(&d.detail["card"]["title"])).font(song(20.)));
            ui.label(s(&d.detail["body"]));
        }
        if op == "new" {
            ui.horizontal_wrapped(|ui| {
                for p in items(&d.state["plugins"])
                    .iter()
                    .filter(|p| p["enabled"] == true)
                {
                    if ui
                        .selectable_label(p["id"] == n["part"], s(&p["label"]))
                        .clicked()
                        && n["part"] != p["id"]
                    {
                        n["part"] = p["id"].clone();
                        n["kind"] = p["kinds"][0].clone()
                    }
                }
            });
            if let Some(p) = items(&d.state["plugins"])
                .iter()
                .find(|p| p["id"] == n["part"])
            {
                ui.horizontal_wrapped(|ui| {
                    for k in items(&p["kinds"]).iter().filter(|k| **k != "trial") {
                        let name = p["labels"][s(k)]
                            .as_str()
                            .unwrap_or_else(|| label("labels", s(k)));
                        ui.selectable_value(&mut n["kind"], k.clone(), name);
                    }
                });
            }
        } else {
            ui.label(
                RichText::new(format!(
                    "{}   ·   {}",
                    tr(s(&n["part"])),
                    label("labels", s(&n["kind"]))
                ))
                .font(bold(15.)),
            );
        }
        entry(ui, "title", &mut n["title"], "");
        let mut body = s(&n["body"]).to_owned();
        if ui
            .add(
                TextEdit::multiline(&mut body)
                    .hint_text(tr("body"))
                    .desired_rows(5)
                    .desired_width(f32::INFINITY)
                    .char_limit(16000),
            )
            .changed()
        {
            n["body"] = body.into()
        }
        let fixed_event = revision || exception;
        ui.add_enabled_ui(!fixed_event, |ui| entry(ui, "event", &mut n["event"], ""));
        if !fixed_event {
            ComboBox::from_id_salt("event-list")
                .selected_text(tr("eventPick"))
                .truncate()
                .show_ui(ui, |ui| {
                    let mut seen = BTreeSet::new();
                    for c in d.cards() {
                        let name = s(&c["event"]);
                        if seen.insert(name) {
                            ui.selectable_value(&mut n["event"], name.into(), name);
                        }
                    }
                });
        }
        ui.add_enabled_ui(op != "edit", |ui| {
            entry(ui, "occurred", &mut n["occurred"], tr("dateTimeHint"))
        });
        entry(
            ui,
            "source",
            &mut n["source"],
            tr(if trial {
                "trialSource"
            } else {
                "defaultSource"
            }),
        );
        let promise = n["kind"] == "promise";
        let message = n["kind"] == "message";
        let goal = n["kind"] == "goal";
        let can_file = items(&d.state["plugins"])
            .iter()
            .any(|p| p["id"] == n["part"] && p["filing"] == true);
        if !promise && !trial && !exception {
            let allowed = if revision {
                &["stated", "observed"][..]
            } else {
                &["stated", "observed", "inferred", "retold", "imagined"][..]
            };
            choices(
                ui,
                tr("origin"),
                &mut n["origin"],
                &allowed
                    .iter()
                    .map(|k| (*k, label("origins", k)))
                    .collect::<Vec<_>>(),
            );
            if revision && !allowed.contains(&s(&n["origin"])) {
                ui.small(tr("originNeedsReview"));
            }
        }
        if !promise {
            choices(
                ui,
                tr("role"),
                &mut n["role"],
                &[
                    ("normal", tr("normal")),
                    ("personal", tr("personal")),
                    ("review", tr("review")),
                    ("duty", tr("duty")),
                ],
            );
        } else {
            ui.small(format!(
                "{}  ·  {}",
                label("origins", "stated"),
                label("marks", "duty")
            ));
            entry(ui, "due", &mut n["due"], tr("dateTimeHint"));
            date_help(
                ui,
                d,
                &mut self.date_query,
                &mut self.date_suggestions,
                &mut n["due"],
            );
        }
        field(ui, "draft-tags", &mut self.tag, tr("tags"));
        if exception {
            ui.horizontal_wrapped(|ui| {
                ui.selectable_value(&mut self.specific, false, label("recall", "general"));
                ui.selectable_value(&mut self.specific, true, label("recall", "item"));
            });
            if self.specific {
                field(ui, "subject", &mut self.subject, label("recall", "example"));
                ui.small(label("parameters", "subject"));
            }
            entry(ui, "until", &mut n["until"], tr("dateTimeHint"));
        }
        if trial {
            self.condition_editor(ui)
        }
        if message {
            ui.collapsing(tr("deviation"), |ui| {
                ui.small(tr("feelingHelp"));
                self.optional_number(ui, "deviation");
                self.optional_number(ui, "expression");
            });
        }
        if !trial && !exception {
            ui.collapsing(tr("conditionsHeading"), |ui| self.dependencies(ui, d));
        }
        if can_file {
            ui.collapsing(label("catalog", "edit"), |ui| {
                ui.checkbox(&mut self.auto, label("catalog", "autoFile"));
                ui.small(label("catalog", "autoFileHint"));
                if let Err(e) = self.filing.show(ui, d) {
                    self.errors = Some(e)
                }
            });
        }
        ui.collapsing(tr("costs"), |ui| {
            if !promise && !exception {
                entry(ui, "until", &mut self.note["until"], tr("dateTimeHint"))
            }
            ui.small(label("parameters", "costs"));
            for k in ["acquisition", "maintenance"] {
                self.optional_number(ui, k)
            }
            if goal {
                ui.small(label("parameters", "uses"));
                for k in ["rebuild", "verify", "chance"] {
                    self.optional_number(ui, k)
                }
            }
        });
        let valid =
            d.state["head"] == self.head && d.state["config"] == self.config && !d.historical();
        if !valid {
            ui.label(tr("modified"));
        }
        if let Some(k) = self.errors {
            let msg = label("errors", k);
            ui.label(if msg.is_empty() {
                format!("{} · {k}", tr("error"))
            } else {
                msg.to_string()
            });
        }
        ui.add_space(5.);
        ui.add_enabled_ui(valid, |ui| {
            main_btn(ui, Paint::new(ui.visuals().dark_mode, false), tr("save")).clicked()
        })
        .inner
    }
    fn serialize(&self) -> Result<V> {
        let op = match self.op.as_str() {
            "edit" => "correct",
            "change" => "change",
            "override" => "override",
            _ => "add",
        };
        let mut n = self.note.clone();
        for k in ["event", "title", "source"] {
            n[k] = s(&n[k]).trim().into()
        }
        let trial = n["kind"] == "trial";
        if n["source"] == "" && !trial {
            n["source"] = "owner".into()
        }
        n["tags"] = json!(split(&self.tag));
        n["occurred"] = time_value(&n["occurred"])?;
        if n["kind"] == "promise" {
            n["role"] = "duty".into();
            n["origin"] = "stated".into();
            n["due"] = time_value(&n["due"])?;
            n["until"] = V::Null;
        } else {
            n["due"] = V::Null;
            n["until"] = time_value(&n["until"])?;
            if n["kind"] == "feeling" && n["until"].is_null() {
                let day = instant(s(&n["occurred"]))?
                    .date_naive()
                    .succ_opt()
                    .ok_or("time")?;
                n["until"] = format!("{day}T00:00:00+08:00").into()
            }
        }
        n["complete"] = (!self.uncertain).into();
        n["paths"] = json!(self.paths);
        check(!self.paths.iter().any(Vec::is_empty), "paths")?;
        for k in [
            "acquisition",
            "maintenance",
            "rebuild",
            "verify",
            "chance",
            "deviation",
            "expression",
        ] {
            let group = if k == "deviation" || k == "expression" {
                "feeling"
            } else {
                "cost"
            };
            let value = if matches!(k, "rebuild" | "verify" | "chance") && n["kind"] != "goal"
                || group == "feeling" && n["kind"] != "message"
            {
                V::Null
            } else {
                parse_num(&self.costs[k], group)?
            };
            n[group][k] = if k == "maintenance" && value.is_null() {
                json!(0)
            } else {
                value
            };
        }
        if trial {
            let mut t = self.trial.clone();
            for k in ["method", "version"] {
                t[k] = s(&t[k]).trim().into()
            }
            if let Some(inputs) = t["inputs"].as_array_mut() {
                for pair in inputs {
                    pair[0] = s(&pair[0]).trim().into();
                }
            }
            n["trial"] = t;
        }
        let mut change = json!({"op":op,"target":self.target,"note":n});
        if op == "override" && self.specific {
            change["subject"] = self.subject.trim().into()
        }
        Ok(change)
    }
    pub(super) fn submit(&mut self, d: &mut Reader) -> Result<()> {
        let res = (|| {
            check(
                d.state["head"] == self.head && d.state["config"] == self.config && !d.historical(),
                "stale_snapshot",
            )?;
            let c = self.serialize()?;
            let can_file = items(&d.state["plugins"])
                .iter()
                .any(|p| p["id"] == self.note["part"] && p["filing"] == true);
            let f = if can_file {
                Some(self.filing.value()?).filter(|v| *v != catalog::empty())
            } else {
                None
            };
            d.submit_filed(c, self.auto && can_file, f)
        })();
        self.errors = res.err();
        res
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn desk() -> Reader {
        Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap()
    }
    fn fill(d: &Reader) -> Draft {
        let mut draft = Draft::new(d, "new").unwrap();
        draft.note["title"] = "核对约定".into();
        draft.note["event"] = "回顾".into();
        draft.note["body"] = "今晚已经复核。".into();
        draft
    }
    #[test]
    fn references_and_challenge() {
        let mut d = desk();
        let mut draft = fill(&d);
        draft.paths = vec![vec!["rule".into(), "same".into()], vec!["signed".into()]];
        draft.tag = "复核，工作,工作".into();
        draft.costs.insert("deviation", "0.8".into());
        draft.submit(&mut d).unwrap();
        assert_eq!(d.detail["card"]["tags"], json!(["复核", "工作"]));
        assert_eq!(d.detail["feeling"]["deviation"], 0.8);
        let key = d.id().to_string();
        let mut challenge = Draft::new(&d, "challenge").unwrap();
        challenge.note["body"] = "重新比对时发现不一致。".into();
        challenge.submit(&mut d).unwrap();
        assert_eq!(d.detail["card"]["against"], json!([key]));
        assert_eq!(draft.submit(&mut d), Err("stale_snapshot"));
        d.select(&key).unwrap();
        assert_eq!(d.detail["card"]["paths"].as_array().unwrap().len(), 2);
    }
    #[test]
    fn preference_override() {
        let mut d = desk();
        let mut pref = fill(&d);
        pref.note["part"] = "contacts".into();
        pref.note["kind"] = "preference".into();
        pref.note["body"] = "平时喝咖啡不加糖".into();
        pref.submit(&mut d).unwrap();
        let key = d.id().to_string();
        let mut window = Draft::new(&d, "override").unwrap();
        window.specific = true;
        window.subject = "拿铁".into();
        window.note["body"] = "拿铁今天半糖".into();
        window.note["until"] = "2026-12-24 23:45".into();
        window.submit(&mut d).unwrap();
        let k = d.id().to_owned();
        assert_eq!(d.detail["card"]["override_of"], key);
        assert_eq!(d.detail["card"]["subject"], "拿铁");
        d.select_as(&k, Some("拿铁"), None).unwrap();
        assert_eq!(d.detail["card"]["state"], "live");
    }
    #[test]
    fn trial_and_conversation() {
        let mut d = desk();
        let mut trial = Draft::new(&d, "trial").unwrap();
        trial.note["title"] = "试一遍".into();
        trial.note["body"] = "逐条比对，符合要求。".into();
        trial.note["source"] = "check-20261224".into();
        trial.set_trial(
            &json!({"name":"松笺核对","version":"v2"}),
            &json!([["已检查", true]]),
            "整理",
            true,
        );
        assert!(trial.submit(&mut d).is_err());
        trial.trial["split"] = "check".into();
        trial.trial["passed"] = true.into();
        trial.submit(&mut d).unwrap();
        assert_eq!(d.detail["trial"]["passed"], true);
        let mut note = fill(&d);
        note.continuation(&json!({"id":"session-1","name":"回顾"}));
        note.submit(&mut d).unwrap();
        assert_eq!(d.detail["filing"]["session"]["id"], "session-1");
        let mut fix = Draft::new(&d, "edit").unwrap();
        fix.note["title"] = "更正约定".into();
        fix.submit(&mut d).unwrap();
        assert_eq!(d.detail["filing"]["session"], V::Null);
    }
}
