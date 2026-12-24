//! 分类目录与检索。明确提交才生成使用记录，修改或移除条件只更新查询。
use super::*;
use lingshu_native::catalog::{FIELDS, MULTI, checked, recipe};
pub(super) fn cat(k: &str) -> &'static str {
    label("catalog", k)
}
fn info(k: &str) -> &'static str {
    label("recall", k)
}
fn text_for(group: &str, x: &V) -> String {
    let raw = s(&x["value"]);
    match group {
        "object" | "session" => format!(
            "{} · #{}",
            s(&x["name"]),
            &raw[raw.char_indices().rev().nth(5).map_or(0, |(i, _)| i)..]
        ),
        "person" => [s(&x["name"]), s(&x["caption"]), s(&x["code"])]
            .into_iter()
            .filter(|v| !v.is_empty())
            .collect::<Vec<_>>()
            .join(" · "),
        "part" => label_or("views", raw).into(),
        "kind" => label_or("labels", raw).into(),
        "origin" => label_or("origins", raw).into(),
        "role" => {
            if raw == "normal" {
                cat("normal").into()
            } else {
                label_or("marks", raw).into()
            }
        }
        "status" | "filed" => label_or("catalog", raw).into(),
        _ => raw.into(),
    }
}
pub(super) fn terms(f: &V) -> Vec<(&'static str, &str, &str)> {
    let mut result = vec![];
    for side in ["include", "exclude"] {
        for (key, values) in f[side].as_object().into_iter().flatten() {
            for v in items(values) {
                result.push((side, key.as_str(), s(v)))
            }
        }
    }
    result
}
fn toggle_term(f: &mut V, field: &str, value: &str, side: &str) {
    let old = items(&f[side][field]).iter().any(|x| x == value);
    for bucket in ["include", "exclude"] {
        let mut values = items(&f[bucket][field])
            .iter()
            .filter(|v| **v != value)
            .cloned()
            .collect::<Vec<_>>();
        if !old && side == bucket {
            values.push(value.into())
        }
        if values.is_empty() {
            if let Some(m) = f[bucket].as_object_mut() {
                m.remove(field);
            }
        } else {
            f[bucket][field] = values.into()
        }
    }
    if f["include"][field].is_null()
        && let Some(a) = f["all"].as_array_mut()
    {
        a.retain(|x| x != field)
    }
}
pub(super) struct Directory {
    pub result: Arc<V>,
    draft: String,
    phrase: String,
    filters: V,
    mode: String,
    order: String,
    history: bool,
    warm: bool,
    limit: u64,
    bytes: u64,
    log: bool,
    reuse: Option<String>,
    heat_error: Option<&'static str>,
    unresolved: bool,
    facet: String,
    query: String,
    field_limit: usize,
    since: String,
    through: String,
    save: String,
    saved_open: bool,
    save_open: bool,
    forget: String,
}
impl Directory {
    pub fn new(q: &V) -> Self {
        let filters = q.get("filters").cloned().unwrap_or_else(|| json!({}));
        let phrase = s(&q["phrase"]).trim().to_owned();
        let initial = if filters["include"]["person"].is_array() {
            "person"
        } else if filters["include"]["collection"].is_array() {
            "collection"
        } else {
            "part"
        };
        Self {
            result: Default::default(),
            draft: phrase.clone(),
            log: !phrase.is_empty(),
            phrase,
            mode: q["mode"].as_str().unwrap_or("related").to_owned(),
            order: q["order"].as_str().unwrap_or("all").to_owned(),
            history: q["history"] == true,
            warm: true,
            limit: q["limit"].as_u64().unwrap_or(50),
            bytes: q["bytes"].as_u64().unwrap_or(262144),
            reuse: None,
            heat_error: None,
            unresolved: false,
            facet: initial.into(),
            query: String::new(),
            field_limit: 50,
            since: s(&filters["since"]).into(),
            through: s(&filters["through"]).into(),
            filters,
            save: String::new(),
            saved_open: false,
            save_open: false,
            forget: String::new(),
        }
    }
    pub fn clear_result(&mut self) {
        self.result = Default::default();
        self.reuse = None;
        self.heat_error = None;
        self.log = false;
        self.unresolved = false;
    }
    fn saved_recipe(&self) -> V {
        json!({"filters":self.filters,"phrase":self.phrase,"mode":self.mode,"order":self.order,"history":self.history})
    }
    fn submit(&mut self) {
        self.clear_result();
        self.phrase = self.draft.trim().to_owned();
        self.log = !self.phrase.is_empty();
    }
    fn can_heat(&self, d: &Reader) -> bool {
        d.state["heat"]["enabled"] == true
            && !self.phrase.is_empty()
            && !self.history
            && !d.historical()
    }
    pub fn ticket_for(&self, k: &str) -> Option<&str> {
        let f = &self.result["flags"][k];
        if f["readable"] == true && f["dispute"].is_null() {
            self.result["ticket"].as_str()
        } else {
            None
        }
    }
    fn execute(&mut self, d: &mut Reader) -> Result<()> {
        if !self.result.is_null() {
            return Ok(());
        }
        if self.history || d.historical() || self.order == "attention" && d.state["network"] != true
        {
            self.order = "all".into()
        }
        let save = std::mem::take(&mut self.log);
        let reuse = self.reuse.take();
        if self.phrase.is_empty() && self.order == "all" {
            self.result = Arc::new(
                d.request(json!({"op":"catalog","history":self.history,"filters":self.filters}))?,
            );
            return Ok(());
        }
        let mut query = json!({"filters":self.filters,"phrase":self.phrase,"mode":self.mode,"order":self.order,"limit":self.limit,"bytes":self.bytes});
        if self.can_heat(d) {
            let token = if save { Some(id()) } else { reuse };
            match d.usage(json!({"action":"search","query":query,"token":token,"warm":self.warm})) {
                Ok(r) => {
                    self.result = Arc::new(r);
                    return Ok(());
                }
                Err(e @ ("paused" | "stale_settings" | "stale_snapshot")) => return Err(e),
                Err(e) => self.heat_error = Some(e),
            }
        }
        query["op"] = "find".into();
        query["history"] = self.history.into();
        self.result = Arc::new(d.request(query)?);
        Ok(())
    }
    fn controls(&mut self, ui: &mut Ui, app: &Studio, b: &mut Board) {
        let t = app.t;
        ui.horizontal_wrapped(|ui| {
            let w = (ui.available_width() - 224.).max(156.);
            let resp = ui.add(
                TextEdit::singleline(&mut self.draft)
                    .id_salt("catalog-term")
                    .hint_text(cat("narrow"))
                    .desired_width(w)
                    .char_limit(256)
                    .margin(Margin::symmetric(11, 8)),
            );
            if main_btn(ui, t, tr("submitSearch")).clicked()
                || resp.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter))
            {
                self.submit();
                b.limit = 60
            }
            if (!self.phrase.is_empty() || !self.draft.is_empty())
                && ui.button(cat("clearKeyword")).clicked()
            {
                self.draft.clear();
                self.submit()
            }
        });
        let mut changed = false;
        ui.horizontal_wrapped(|ui| {
            for k in ["related", "exact", "broad"] {
                changed |= ui
                    .selectable_value(&mut self.mode, k.into(), tr(k))
                    .changed();
            }
            ui.separator();
            if !self.history && !app.desk.historical() {
                for k in ["all", "verified", "attention"] {
                    if k != "attention" || app.desk.state["network"] == true {
                        changed |= ui
                            .selectable_value(&mut self.order, k.into(), term("sorts", k))
                            .changed();
                    }
                }
                ui.separator();
            }
            changed |= ui.checkbox(&mut self.history, tr("history")).changed();
        });
        if !self.phrase.is_empty() {
            caption(
                ui,
                t,
                match self.mode.as_str() {
                    "exact" => tr("searchExact"),
                    "broad" => tr("searchBroad"),
                    _ => info("stage"),
                },
            );
        }
        ui.collapsing(info("budget"), |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.label(info("items"));
                changed |= ui
                    .add(DragValue::new(&mut self.limit).range(1..=100))
                    .changed();
                ui.label(info("bytes"));
                changed |= ui
                    .add(DragValue::new(&mut self.bytes).range(1..=262144))
                    .changed();
                if ui.button(info("restore")).clicked() {
                    self.limit = 50;
                    self.bytes = 262144;
                    changed = true
                }
            });
        });
        if changed {
            self.clear_result()
        }
    }
    fn saves(&mut self, ui: &mut Ui, app: &mut Studio, b: &mut Board, desc: &V) -> Result<()> {
        let t = app.t;
        let saved = items(&desc["saved"]);
        let mut sample = false;
        ui.horizontal_wrapped(|ui| {
            if desc["can_save"] == true && app.can_write() {
                if ui
                    .add_enabled(
                        recipe(&self.saved_recipe()).is_ok(),
                        Button::new(cat("save")),
                    )
                    .clicked()
                {
                    self.save_open = !self.save_open;
                    self.saved_open = false
                }
                if ui
                    .selectable_label(
                        self.saved_open,
                        format!("{}  {}", cat("saved"), saved.len()),
                    )
                    .clicked()
                {
                    self.saved_open = !self.saved_open;
                    self.save_open = false;
                    self.forget.clear();
                }
            }
            if !app.desk.historical()
                && items(&app.desk.state["examples"])
                    .iter()
                    .any(|x| x == "life_example")
                && app.desk.state["life"] == true
                && ui.button(cat("example")).clicked()
            {
                sample = true
            }
            if app.desk.state["notebook"] == true
                && !app.desk.historical()
                && let [session] = items(&self.filters["include"]["session"])
                && ui.button(tr("notebook")).clicked()
            {
                b.send("notebook", json!({"session":session}))
            }
            if !app.desk.historical() && ui.button(tr("heat")).clicked() {
                b.jump("heat", "")
            }
        });
        if sample {
            b.example(app, "life_example")?;
            self.facet = "collection".into();
            self.clear_result();
            return Ok(());
        }
        let mut input = None;
        if self.save_open {
            panel(ui, t, |ui| {
                field(ui, "name", &mut self.save, cat("name"));
                caption(ui, t, cat("savedHint"));
                if app.desk.state["demo"] != true {
                    caption(ui, t, cat("upgrade"))
                }
                ui.horizontal(|ui|{
                    if ui.add_enabled(!self.save.trim().is_empty(),Button::new(cat("store"))).clicked(){
                        input=Some(json!({"action":"remember","name":self.save.trim(),"recipe":self.saved_recipe()}))
                    }
                    if ui.button(tr("cancel")).clicked(){self.save_open=false}
                });
            });
        }
        if self.saved_open {
            if saved.is_empty() {
                caption(ui, t, tr("noItems"))
            }
            for v in saved {
                ui.horizontal_wrapped(|ui| {
                    if ui.link(s(&v["name"])).clicked() {
                        *self = Self::new(v);
                        b.limit = 60;
                    }
                    caption(ui, t, s(&v["phrase"]));
                    if self.forget == v["id"] {
                        if ui.button(cat("confirm")).clicked() {
                            input = Some(json!({"action":"forget","id":v["id"]}))
                        }
                        if ui.button(tr("cancel")).clicked() {
                            self.forget.clear()
                        }
                    } else if ui.button(cat("forget")).clicked() {
                        self.forget = s(&v["id"]).into()
                    }
                });
            }
        }
        if let Some(input) = input {
            b.post(app, json!({"op":"catalog_edit","token":id(),"input":input}))?;
            self.save_open = false;
            self.save.clear();
            self.forget.clear();
            self.clear_result();
        }
        Ok(())
    }
    fn chips(&mut self, ui: &mut Ui, t: Paint, opts: &V) {
        let active = terms(&self.filters);
        let date = self
            .filters
            .get("since")
            .or(self.filters.get("through"))
            .is_some();
        if active.is_empty() && !date {
            return;
        }
        let mut remove = None;
        let mut reset = false;
        let mut date_off = false;
        ui.horizontal_wrapped(|ui| {
            for (side, k, value) in active {
                let text = items(&opts[k])
                    .iter()
                    .find(|x| x["value"] == value)
                    .map_or_else(|| cat("unlink").into(), |x| text_for(k, x));
                let sign = if side == "exclude" { "−" } else { "+" };
                let every =
                    if side == "include" && items(&self.filters["all"]).iter().any(|x| x == k) {
                        cat("all")
                    } else {
                        ""
                    };
                let msg = format!("{sign} {} · {text} {every}  ×", cat(k));
                let c = if side == "include" {
                    t.pine
                } else {
                    t.accent("contacts")
                };
                if ui.button(RichText::new(msg).color(c)).clicked() {
                    remove = Some((side, k.to_string(), value.to_string()))
                }
            }
            if date
                && ui
                    .button(format!(
                        "{} – {}  ×",
                        s(&self.filters["since"]),
                        s(&self.filters["through"])
                    ))
                    .clicked()
            {
                date_off = true
            }
            if ui.link(cat("clear")).clicked() {
                reset = true
            }
        });
        if let Some((side, k, v)) = remove {
            toggle_term(&mut self.filters, &k, &v, side);
            self.clear_result()
        }
        if date_off || reset {
            if reset {
                self.filters = json!({})
            }
            let obj = self.filters.as_object_mut().unwrap();
            obj.remove("since");
            obj.remove("through");
            self.since.clear();
            self.through.clear();
            self.clear_result()
        }
    }
    fn facets(&mut self, ui: &mut Ui, t: Paint, options: &V) -> Result<()> {
        let mut apply = false;
        ui.horizontal_wrapped(|ui| {
            ui.label(cat("date"));
            for (k, v) in [("since", &mut self.since), ("through", &mut self.through)] {
                ui.add(
                    TextEdit::singleline(v)
                        .id_salt(k)
                        .hint_text(cat(k))
                        .desired_width(101.)
                        .margin(Margin::symmetric(9, 7)),
                );
            }
            if ui
                .button(cat("apply"))
                .on_hover_text(cat("dateHint"))
                .clicked()
            {
                apply = true
            }
        });
        if apply {
            let mut f = self.filters.clone();
            for (k, v) in [("since", &self.since), ("through", &self.through)] {
                if v.trim().is_empty() {
                    f.as_object_mut().unwrap().remove(k);
                } else {
                    f[k] = v.trim().into()
                }
            }
            self.filters = checked(&f)?;
            self.clear_result();
        }
        ui.horizontal_wrapped(|ui| {
            for k in FIELDS {
                if ui.selectable_label(self.facet == k, cat(k)).clicked() {
                    self.facet = k.into();
                    self.query.clear();
                    self.field_limit = 50
                }
            }
        });
        let facet = self.facet.clone();
        let k = facet.as_str();
        let opts = items(&options[k]);
        if opts.is_empty() {
            caption(ui, t, cat("empty"));
            return Ok(());
        }
        if MULTI.contains(&k) && items(&self.filters["include"][k]).len() > 1 {
            let mut all = items(&self.filters["all"])
                .iter()
                .map(|v| s(v).to_owned())
                .collect::<Vec<_>>();
            let mut both = all.iter().any(|v| v == k);
            if ui.checkbox(&mut both, cat("all")).changed() {
                toggle(&mut all, k);
                self.filters["all"] = json!(all);
                self.clear_result()
            }
        }
        if opts.len() > 8
            && field(ui, "filter-values", &mut self.query, tr("filterField")).changed()
        {
            self.field_limit = 50
        }
        let query = self.query.trim().to_lowercase();
        let mut matches = 0;
        ScrollArea::vertical()
            .id_salt(("options", k))
            .max_height(186.)
            .auto_shrink([false, true])
            .show(ui, |ui| {
                ui.horizontal_wrapped(|ui| {
                    for opt in opts {
                        let text = text_for(k, opt);
                        if !text.to_lowercase().contains(&query)
                            && !s(&opt["value"]).to_lowercase().contains(&query)
                            && !items(&opt["aliases"])
                                .iter()
                                .any(|v| s(v).to_lowercase().contains(&query))
                        {
                            continue;
                        }
                        matches += 1;
                        if matches > self.field_limit {
                            continue;
                        }
                        let value = s(&opt["value"]);
                        let inc = items(&self.filters["include"][k])
                            .iter()
                            .any(|v| v == value);
                        let exc = items(&self.filters["exclude"][k])
                            .iter()
                            .any(|v| v == value);
                        let short = if text.chars().count() > 22 {
                            format!("{}…", text.chars().take(20).collect::<String>())
                        } else {
                            text.clone()
                        };
                        let width = (ui
                            .painter()
                            .layout_no_wrap(short.clone(), regular(14.), t.ink)
                            .size()
                            .x
                            + 93.)
                            .min(ui.available_size_before_wrap().x.max(180.))
                            .min(ui.max_rect().width());
                        let (r, rx) = ui.allocate_exact_size(vec2(width, 33.), Sense::click());
                        let neg =
                            Rect::from_min_size(r.right_top() - vec2(31., 0.), vec2(31., 33.));
                        let minus = rx.hover_pos().is_some_and(|p| neg.contains(p));
                        let color = if exc { t.accent("contacts") } else { t.pine };
                        let bg = if inc || exc {
                            color.gamma_multiply(0.17)
                        } else if rx.hovered() {
                            t.tint
                        } else {
                            t.base
                        };
                        let p = ui.painter();
                        p.rect_filled(r, 9, bg);
                        if inc || exc {
                            p.rect_stroke(r, 9, Stroke::new(1.0_f32, color), StrokeKind::Inside);
                        }
                        cut(
                            p,
                            r.left_center() + vec2(10., 0.),
                            r.width() - 80.,
                            &text,
                            regular(14.),
                            if inc || exc { color } else { t.ink },
                        );
                        txt(
                            p,
                            neg.left_center() - vec2(9., 0.),
                            Align2::RIGHT_CENTER,
                            &opt["count"].to_string(),
                            regular(12.),
                            t.muted,
                        );
                        p.vline(
                            neg.left(),
                            neg.shrink(8.).y_range(),
                            Stroke::new(1.0_f32, t.edge),
                        );
                        txt(
                            p,
                            neg.center(),
                            Align2::CENTER_CENTER,
                            "−",
                            regular(16.),
                            if minus || exc {
                                t.accent("contacts")
                            } else {
                                t.muted
                            },
                        );
                        let side = if minus { "exclude" } else { "include" };
                        if rx
                            .on_hover_cursor(CursorIcon::PointingHand)
                            .on_hover_text(format!("{} · {}", cat(side), text))
                            .clicked()
                        {
                            toggle_term(&mut self.filters, k, value, side);
                            self.clear_result()
                        }
                    }
                    if matches > self.field_limit && ui.button(tr("moreItems")).clicked() {
                        self.field_limit += 50
                    }
                });
            });
        caption(ui, t, cat("matchHint"));
        Ok(())
    }
}

impl Directory {
    fn report(&mut self, ui: &mut Ui, app: &mut Studio, result: &V) -> Result<()> {
        let t = app.t;
        let desc = &result["catalog"];
        ui.horizontal_wrapped(|ui| {
            for (label, v) in [
                (cat("pool"), &desc["total"]),
                (cat("selected"), &desc["selected"]),
                (cat("ranked"), &result["ranked"]),
                (info("matched"), &result["matched"]),
                (info("weakCount"), &result["weak"]),
                (info("sources"), &result["evidence_count"]),
            ] {
                if let Some(n) = v.as_u64() {
                    caption(ui, t, &format!("{label}  {n}"))
                }
            }
            ui.label(
                RichText::new(format!(
                    "{}  {}",
                    cat("results"),
                    items(&result["ids"]).len()
                ))
                .font(bold(14.))
                .color(t.pine),
            );
        });
        if let Some(subject) = result["subject"].as_str() {
            ui.label(format!("{} · {subject}", info("confirm")));
        }
        if result["matched"].is_number() {
            caption(ui, t, info("help"))
        }
        for (show, text) in [
            (result["ambiguous"] == true, info("ambiguity")),
            (
                result["disputed"] == true,
                info(if result["review_limited"] == true {
                    "held"
                } else {
                    "dispute"
                }),
            ),
            (result["review_outside"] == true, cat("outside")),
            (!items(&result["failed"]).is_empty(), tr("searchFailed")),
            (
                result["weak"].as_u64().unwrap_or_default() > 0,
                info("weak"),
            ),
        ] {
            if show {
                ui.label(RichText::new(text).color(t.accent("contacts")));
            }
        }
        for (k, display) in [("duplicates", "copies"), ("omitted", "omitted")] {
            if let Some(n) = result[k].as_u64().filter(|x| *x > 0) {
                caption(ui, t, &format!("{} · {n}", info(display)))
            }
        }
        if let Some(e) = self.heat_error {
            caption(ui, t, usage::warning_text(e))
        } else if self.can_heat(&app.desk) {
            let mut miss = false;
            ui.horizontal_wrapped(|ui| {
                if self.order != "attention" {
                    let old = self.warm;
                    ui.selectable_value(&mut self.warm, true, tr("searchUsage"));
                    ui.selectable_value(&mut self.warm, false, tr("searchPlain"));
                    if old != self.warm {
                        self.clear_result();
                        self.reuse = result["ticket"].as_str().map(str::to_owned)
                    }
                }
                if result["ticket"].is_string() {
                    caption(ui, t, tr("ticket"));
                    if !matches!(s(&result["outcome"]), "limited" | "ambiguous" | "miss")
                        && ui
                            .add_enabled(!self.unresolved, Button::new(tr("unresolved")))
                            .clicked()
                    {
                        miss = true
                    }
                } else {
                    caption(ui, t, tr("noTicket"));
                    if ui.button(tr("logSearch")).clicked() {
                        self.clear_result();
                        self.log = true
                    }
                }
            });
            if miss {
                app.desk
                    .usage(json!({"action":"unresolved","ticket":result["ticket"]}))?;
                self.unresolved = true;
                app.say(tr("saved"));
            }
        }
        Ok(())
    }
    fn render(&mut self, b: &mut Board, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        if b.date_strip(app, ui)? {
            self.clear_result();
            return Ok(());
        }
        self.controls(ui, app, b);
        if let Err(err) = self.execute(&mut app.desk) {
            if ui.button(cat("clear")).clicked() {
                *self = Self::new(&V::Null)
            }
            return Err(err);
        }
        let result = self.result.clone();
        let desc = &result["catalog"];
        self.saves(ui, app, b, desc)?;
        self.chips(ui, t, &desc["options"]);
        let draw = CollapsingHeader::new(cat("filters"))
            .default_open(self.phrase.is_empty() && ui.available_width() > 680.)
            .show(ui, |ui| {
                let mut result = Ok(());
                panel(ui, t, |ui| result = self.facets(ui, t, &desc["options"]));
                result
            });
        if let Some(body) = draw.body_returned {
            body?
        }
        if self.result.is_null() {
            ui.ctx().request_repaint();
            return Ok(());
        }
        ui.add_space(4.);
        self.report(ui, app, &result)?;
        if self.result.is_null() {
            ui.ctx().request_repaint();
            return Ok(());
        }
        ui.separator();
        if items(&result["ids"]).is_empty() {
            caption(ui, t, cat("none"))
        }
        for k in items(&result["ids"]).iter().take(b.limit).map(s) {
            if let Some(c) = app.desk.card(k) {
                let mut card = c.clone();
                if let Some(flags) = result["flags"][k].as_object() {
                    card.as_object_mut().unwrap().extend(flags.clone())
                }
                if let Some(group) = card["dispute"].as_str() {
                    caption(ui, t, &format!("{}  {group}", info("group")))
                }
                if entry(ui, app, &card, b.target == k).clicked() {
                    b.target = k.into();
                    b.read(k)
                }
                let weight = &result["boost"][k];
                if let Some(n) = weight["factor"].as_f64() {
                    caption(
                        ui,
                        t,
                        &format!(
                            "{} ×{n:.3}  ·  {} → {}    {}",
                            tr("useRank"),
                            weight["before"],
                            weight["after"],
                            tr("heatOrderHint")
                        ),
                    )
                }
            }
        }
        if items(&result["ids"]).len() > b.limit && ui.button(cat("moreRows")).clicked() {
            b.limit += 60
        }
        Ok(())
    }
}
impl Board {
    pub(super) fn catalog(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let mut search = self
            .directory
            .take()
            .unwrap_or_else(|| Box::new(Directory::new(&self.incoming)));
        let res = search.render(self, app, ui);
        self.directory = Some(search);
        res
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn changing_terms() {
        let mut f = json!({});
        toggle_term(&mut f, "tag", "菠萝", "include");
        toggle_term(&mut f, "tag", "袋装", "include");
        f["all"] = json!(["tag"]);
        toggle_term(&mut f, "tag", "菠萝", "exclude");
        assert_eq!(f["include"]["tag"], json!(["袋装"]));
        assert_eq!(f["exclude"]["tag"], json!(["菠萝"]));
        toggle_term(&mut f, "tag", "袋装", "include");
        assert_eq!(f["all"], json!([]));
        assert!(checked(&f).is_ok());
    }
    #[test]
    fn filter_and_replay() {
        let mut d =
            Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap();
        let mut panel = Directory::new(&json!({"filters":{"include":{"event":["周报交接"]}}}));
        panel.execute(&mut d).unwrap();
        assert_eq!(panel.result["catalog"]["selected"], 6);
        panel.draft = "周报".into();
        panel.submit();
        panel.execute(&mut d).unwrap();
        let expected = panel.result["ids"].clone();
        assert!(items(&expected).len() > 1);
        assert!(panel.result["ticket"].is_null());
        let edit = |d: &mut Reader, q: V| {
            d.request(json!({"op":"catalog_edit","token":id(),"input":q}))
                .unwrap();
            d.reload().unwrap();
        };
        edit(
            &mut d,
            json!({"action":"remember","name":"常查","recipe":panel.saved_recipe()}),
        );
        panel.clear_result();
        panel.execute(&mut d).unwrap();
        let saved = panel.result["catalog"]["saved"][0].clone();
        let mut other = Directory::new(&saved);
        other.execute(&mut d).unwrap();
        assert_eq!(other.result["ids"], expected);
        edit(&mut d, json!({"action":"forget","id":saved["id"]}));
        other.clear_result();
        other.execute(&mut d).unwrap();
        assert_eq!(other.result["catalog"]["saved"], json!([]));
        assert_eq!(other.result["ids"], expected);
    }
}
