//! 计划日历与实测。排位、超时、验收与版本全部来自同一份工作流快照。
use super::*;
use chrono::{Datelike, Days, Months, NaiveDate};

fn pl(group: &str, key: &str) -> &'static str {
    words("schedule", group, key)
}
fn detail(group: &str, key: &str) -> &'static str {
    words("plan", group, key)
}
fn zone_title(n: usize) -> &'static str {
    s(&DATA["schedule"]["names"][n])
}
fn zone_color(t: Paint, n: usize) -> Color32 {
    match n {
        1 => t.accent("contacts"),
        2 => t.pine,
        3 => t.accent("library"),
        _ => t.muted,
    }
}
fn quadrant(r: &V) -> usize {
    r["quadrant"].as_u64().unwrap_or(0).min(4) as usize
}
fn moment(r: &V, k: &str) -> String {
    let time = r["time"].as_str().unwrap_or(tr("allDay"));
    format!("{} {}  {time}", pl("kindsOfTime", k), s(&r["day"]))
}
fn dates(r: &V) -> String {
    if items(&r["slots"]).is_empty() {
        return tr("planDate").into();
    }
    items(&r["slots"])
        .iter()
        .map(|m| moment(m, s(&m["kind"])))
        .collect::<Vec<_>>()
        .join("  ·  ")
}
fn gap_names(r: &V) -> String {
    items(&r["gaps"])
        .iter()
        .map(|v| detail("gaps", s(v)))
        .collect::<Vec<_>>()
        .join("  ·  ")
}
fn measured(m: &V) -> String {
    format!("{} {}", m["value"], s(&m["unit"]))
}
fn day_range(d: NaiveDate) -> bool {
    (1900..=2199).contains(&d.year())
}
fn steps(d: NaiveDate, n: i32) -> NaiveDate {
    let delta = Days::new(n.unsigned_abs() as u64);
    (if n < 0 {
        d.checked_sub_days(delta)
    } else {
        d.checked_add_days(delta)
    })
    .filter(|d| day_range(*d))
    .unwrap_or(d)
}
fn month(d: NaiveDate, n: i32) -> NaiveDate {
    let delta = Months::new(n.unsigned_abs());
    (if n < 0 {
        d.checked_sub_months(delta)
    } else {
        d.checked_add_months(delta)
    })
    .filter(|d| day_range(*d))
    .unwrap_or(d)
}
fn plan_label(row: &V) -> String {
    let p = &row["settings"];
    let status = if row["status"] == "record" {
        tr("planReady")
    } else if row["status"] == "upcoming" {
        tr("planWaiting")
    } else {
        detail("kinds", s(&row["kind"]))
    };
    let result = if p["handled"] == true && row["kind"] == "promise" {
        tr("planPromise")
    } else if p["handled"] == true {
        tr("planDone")
    } else {
        ""
    };
    let outcome = if row["assessment"] != "unset" {
        detail("outcomes", s(&row["assessment"]))
    } else {
        ""
    };
    [s(&row["event"]), s(&p["owner"]), status, result, outcome]
        .into_iter()
        .filter(|v| !v.is_empty())
        .collect::<Vec<_>>()
        .join("  ·  ")
}
fn plan_entry(ui: &mut Ui, t: Paint, row: &V, slot: Option<&V>) -> bool {
    let h = if slot.is_some() { 62. } else { 81. };
    let (r, rx) = ui.allocate_exact_size(vec2(ui.available_width(), h), Sense::click());
    let p = ui.painter();
    let late = slot.map_or_else(
        || !items(&row["late"]).is_empty(),
        |slot| member(&row["late"], s(&slot["kind"])),
    );
    let col = zone_color(t, quadrant(row));
    let enabled = row["status"] != "upcoming";
    if (rx.hovered() || rx.has_focus()) && enabled {
        p.rect_filled(r, 10, t.tint);
    }
    p.rect_filled(
        Rect::from_min_size(r.min + vec2(2., 10.), vec2(3., h - 20.)),
        2,
        col,
    );
    let mut x = r.min + vec2(16., 19.);
    if let Some(slot) = slot {
        txt(
            p,
            x,
            Align2::LEFT_CENTER,
            slot["time"].as_str().unwrap_or(tr("allDay")),
            bold(14.),
            col,
        );
        txt(
            p,
            x + vec2(0., 23.),
            Align2::LEFT_CENTER,
            pl("kindsOfTime", s(&slot["kind"])),
            regular(13.),
            t.muted,
        );
        x.x += 60.;
    }
    let mut w = r.max.x - x.x - 12.;
    if late {
        txt(
            p,
            r.right_top() + vec2(-8., 19.),
            Align2::RIGHT_CENTER,
            pl("options", "late"),
            regular(13.),
            t.accent("contacts"),
        );
        w -= 48.;
    }
    cut(
        p,
        x,
        w,
        title(row),
        bold(15.),
        if enabled { t.ink } else { t.muted },
    );
    cut(
        p,
        x + vec2(0., 23.),
        r.max.x - x.x - 10.,
        &plan_label(row),
        regular(13.),
        t.muted,
    );
    if slot.is_none() {
        cut(
            p,
            x + vec2(0., 44.),
            r.max.x - x.x - 10.,
            &dates(row),
            regular(12.8),
            t.muted,
        )
    }
    let rx = rx.on_hover_text(format!(
        "{}\n{}\n{}\n{}",
        title(row),
        plan_label(row),
        dates(row),
        gap_names(row)
    ));
    enabled && rx.on_hover_cursor(CursorIcon::PointingHand).clicked()
}
fn visible(row: &V, filter: &str) -> bool {
    match filter {
        "important" | "urgent" => row[filter] == true,
        "late" | "gaps" => !items(&row[filter]).is_empty(),
        "pending" => row["status"] == "pending",
        "undated" => items(&row["slots"]).is_empty(),
        "check" => row["settings"]["check"].is_object(),
        "done" => row["settings"]["handled"] == true,
        "promise" => row["kind"] == "promise" || row["kind"] == "agreement",
        "event" => row["kind"] == "event",
        _ => true,
    }
}
fn option_list(group: &str, empty: Option<&'static str>) -> Vec<(&'static str, &'static str)> {
    let mut v = vec![];
    if let Some(text) = empty {
        v.push(("", text))
    }
    for (k, name) in DATA["schedule"][group].as_object().unwrap() {
        v.push((k.as_str(), s(name)))
    }
    v
}
impl Board {
    fn open_plan_editor(&mut self, k: &str, review: bool) {
        self.target = k.into();
        self.form.set("open", "");
        self.form.toggle("measure", review);
        self.output = V::Null;
        self.error = None;
        self.generation += 1;
    }
    fn pick_day(&mut self, d: NaiveDate) {
        self.form.set("selected", d.to_string());
        self.form.set("jump", d.to_string());
        for k in [
            "day-list", "tree", "agenda", "handoff", "zone1", "zone2", "zone3", "zone4",
        ] {
            self.form.set(k, "0")
        }
    }
    pub(super) fn planner(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let data = self.work(&app.desk, json!({"action":"planner"}))?;
        let all = items(&data["items"]);
        let today = s(&data["today"]).parse::<NaiveDate>().map_err(|_| "date")?;
        if self.mode.is_empty() {
            self.mode = "month".into()
        }
        if self.form.get("selected").is_empty() {
            let mut d = today;
            if let Some(row) = by_id(&data["items"], &self.target) {
                d = s(&row["slots"][0]["day"])
                    .parse()
                    .ok()
                    .filter(|d| day_range(*d))
                    .unwrap_or(today);
                if row["status"] == "upcoming" {
                    self.target.clear()
                }
            } else {
                self.target.clear()
            }
            self.pick_day(d);
            if let Some(event) = self.incoming["event"].as_str() {
                self.form.set("scope", event)
            }
            self.form.toggle("measure", self.incoming["assess"] == true);
            if self.incoming["new"] == true {
                self.target = "@new".into();
            }
            if self.incoming["handoff"] == true {
                self.mode = "handoff".into()
            }
            if self.incoming["tree"] == true {
                self.mode = "tree".into()
            }
        }
        if !self.target.is_empty() {
            let row = if self.target == "@new" {
                &V::Null
            } else {
                by_id(&data["items"], &self.target).ok_or("plan_target")?
            };
            return self.plan_edit(app, ui, &data, row);
        }
        let d = self
            .form
            .get("selected")
            .parse::<NaiveDate>()
            .unwrap_or(today);
        let mut create = false;
        let mut example = false;
        ui.horizontal_wrapped(|ui| {
            for k in ["month", "agenda", "matrix", "tree", "handoff"] {
                if ui
                    .selectable_label(self.mode == k, RichText::new(pl("tabs", k)).font(bold(15.)))
                    .clicked()
                {
                    self.switch_mode(k)
                }
            }
            if !items(&data["create"]).is_empty() {
                create = main_btn(ui, t, tr("planAdd")).clicked()
            }
            if app.desk.state["planner_example"] == true {
                example = ui.button(tr("examples")).clicked()
            }
        });
        if example {
            self.example(app, "planner_example")?;
            return Ok(());
        }
        ui.add_space(7.);
        let mut changed = false;
        let render = |ui: &mut Ui, sf: &mut Board| {
            field(ui, "plan-find", &mut sf.filter, tr("planHint")).changed()
        };
        if ui.available_width() > 670. {
            ui.columns(3, |cols| {
                changed |= render(&mut cols[0], self);
                changed |= self.form.unique(
                    &mut cols[1],
                    "scope",
                    all.iter().map(|r| s(&r["event"])),
                    tr("planAll"),
                );
                changed |= self.form.options(
                    &mut cols[2],
                    "subset",
                    &option_list("options", Some(tr("allRecords"))),
                    tr("allRecords"),
                )
            });
        } else {
            changed |= render(ui, self);
            ui.columns(2, |cols| {
                changed |= self.form.unique(
                    &mut cols[0],
                    "scope",
                    all.iter().map(|r| s(&r["event"])),
                    tr("planAll"),
                );
                changed |= self.form.options(
                    &mut cols[1],
                    "subset",
                    &option_list("options", Some(tr("allRecords"))),
                    tr("allRecords"),
                )
            });
        }
        let anchor = self.mode == "month";
        if !anchor {
            ui.horizontal_wrapped(|ui| {
                let rx = ui.add(
                    TextEdit::singleline(self.form.val("jump"))
                        .desired_width(100.)
                        .hint_text(tr("dateHint")),
                );
                if ui.button(tr("apply")).clicked() || rx.lost_focus() {
                    if let Some(date) = self
                        .form
                        .get("jump")
                        .parse::<NaiveDate>()
                        .ok()
                        .filter(|d| day_range(*d))
                    {
                        self.pick_day(date);
                        self.error = None
                    } else {
                        self.error = Some("plan_date")
                    }
                }
                if ui.button(tr("todayLabel")).clicked() {
                    self.pick_day(today);
                    self.error = None
                }
                changed |=
                    self.form
                        .options(ui, "period", &option_list("periods", None), tr("allDates"));
            });
        }
        if changed {
            self.pick_day(d)
        }
        let start = d.to_string();
        let end = (d + Days::new(7)).to_string();
        let period = if anchor { "" } else { self.form.get("period") };
        let term = self.filter.trim().to_lowercase();
        let event = self.form.get("scope");
        let fits = |slot: &V| {
            let day = s(&slot["day"]);
            match period {
                "day" => day == start,
                "week" => day >= start.as_str() && day < end.as_str(),
                "month" => day.get(..7) == start.get(..7),
                "from" => day >= start.as_str(),
                _ => true,
            }
        };
        let mut counts = [0usize; 5];
        let mut rows = Vec::new();
        let mut slots = Vec::new();
        for r in all {
            if (!event.is_empty() && r["event"] != event) || !visible(r, self.form.get("subset")) {
                continue;
            }
            if !term.is_empty()
                && ![title(r), s(&r["event"]), s(&r["settings"]["owner"])]
                    .iter()
                    .any(|v| v.to_lowercase().contains(&term))
            {
                continue;
            }
            let times = items(&r["slots"]);
            if !matches!(period, "" | "all") && !times.iter().any(fits) {
                continue;
            }
            let n = quadrant(r);
            counts[n] += 1;
            if self.form.count("zone") > 0 && self.form.count("zone") as usize != n {
                continue;
            }
            rows.push(r);
            if matches!(self.mode.as_str(), "month" | "agenda") {
                slots.extend(times.iter().filter(|v| fits(v)).map(|v| (r, Some(v))))
            }
        }
        ui.horizontal_wrapped(|ui| {
            for (n, count) in counts.iter().enumerate().skip(1) {
                let yes = self.form.count("zone") == n as u64;
                if ui
                    .selectable_label(
                        yes,
                        RichText::new(format!("●  {}  {count}", zone_title(n)))
                            .color(zone_color(t, n)),
                    )
                    .clicked()
                {
                    self.form
                        .set("zone", if yes { String::new() } else { n.to_string() });
                    self.pick_day(d)
                }
            }
            caption(
                ui,
                t,
                &format!("{} / {} {}", rows.len(), all.len(), tr("pieces")),
            );
            if ui.small_button(tr("clearFilters")).clicked() {
                self.form = Fields::default();
                self.filter.clear();
                self.pick_day(d)
            }
        });
        if create {
            self.open_plan_editor("@new", false);
            return Ok(());
        }
        ui.add_space(6.);
        slots.sort_by_key(|(r, v)| {
            let slot = v.unwrap();
            (s(&slot["day"]), s(&slot["time"]), quadrant(r))
        });
        if rows.is_empty() && !anchor {
            caption(ui, t, tr("noMatches"));
            return Ok(());
        }
        match self.mode.as_str() {
            "agenda" => {
                caption(ui, t, &format!("{} {}", slots.len(), tr("planCount")));
                slots.extend(
                    rows.iter()
                        .filter(|r| items(&r["slots"]).is_empty())
                        .map(|&r| (r, None)),
                );
                let mut prev = "@";
                for &(r, slot) in self.form.batch(ui, t, "agenda", &slots, 40) {
                    let day = slot.map_or("", |s0| s(&s0["day"]));
                    if day != prev {
                        heading(ui, t, if day.is_empty() { tr("planDate") } else { day });
                        prev = day
                    }
                    if plan_entry(ui, t, r, slot) {
                        self.open_plan_editor(s(&r["id"]), false)
                    }
                }
            }
            "matrix" => {
                caption(ui, t, tr("planPriority"));
                let n = if ui.available_width() > 695. { 2 } else { 1 };
                for pair in [1, 2, 3, 4].chunks(n) {
                    ui.columns(n, |cols| {
                        for (ui, &i) in cols.iter_mut().zip(pair) {
                            panel(ui, t, |ui| {
                                let group = rows
                                    .iter()
                                    .copied()
                                    .filter(|r| quadrant(r) == i)
                                    .collect::<Vec<_>>();
                                ui.colored_label(
                                    zone_color(t, i),
                                    RichText::new(format!(
                                        "{}   {}    ·    {}",
                                        zone_title(i),
                                        group.len(),
                                        s(&DATA["schedule"]["advice"][i])
                                    ))
                                    .font(bold(16.)),
                                );
                                if group.is_empty() {
                                    caption(ui, t, tr("noItems"))
                                }
                                for &r in self.form.batch(ui, t, &format!("zone{i}"), &group, 20) {
                                    if plan_entry(ui, t, r, None) {
                                        self.open_plan_editor(s(&r["id"]), false)
                                    }
                                }
                            });
                        }
                    });
                    ui.add_space(7.);
                }
            }
            "handoff" => self.handoff_table(ui, t, &rows),
            "tree" => self.plan_tree(ui, t, all, &rows),
            _ => {
                let wide = ui.available_width() >= 820.;
                let left = ui.available_width() * 0.59;
                if wide {
                    ui.horizontal_top(|ui| {
                        ui.allocate_ui(vec2(left, 0.), |ui| {
                            self.calendar(app, ui, d, today, &slots)
                        });
                        ui.add_space(6.);
                        ui.vertical(|ui| {
                            self.day_list(
                                ui,
                                t,
                                d,
                                &rows,
                                &slots,
                                !items(&data["create"]).is_empty(),
                            )
                        });
                    });
                } else {
                    self.calendar(app, ui, d, today, &slots);
                    self.day_list(ui, t, d, &rows, &slots, !items(&data["create"]).is_empty())
                }
            }
        }
        Ok(())
    }

    fn calendar(
        &mut self,
        app: &Studio,
        ui: &mut Ui,
        d: NaiveDate,
        today: NaiveDate,
        slots: &[(&V, Option<&V>)],
    ) {
        let t = app.t;
        panel(ui, t, |ui| {
            ui.horizontal_wrapped(|ui| {
                let mut y = d.year();
                let mut m = d.month();
                ui.add(
                    DragValue::new(&mut y)
                        .range(1900..=2199)
                        .suffix(format!(" {}", tr("year"))),
                );
                ui.add(
                    DragValue::new(&mut m)
                        .range(1..=12)
                        .suffix(format!(" {}", tr("month"))),
                );
                if y != d.year() || m != d.month() {
                    self.pick_day(month(d, 12 * (y - d.year()) + m as i32 - d.month() as i32))
                }
                for (key, delta) in [("prevMonth", -1), ("todayLabel", 0), ("nextMonth", 1)] {
                    if ui
                        .add_enabled(delta == 0 || month(d, delta) != d, Button::new(tr(key)))
                        .clicked()
                    {
                        self.pick_day(if delta == 0 { today } else { month(d, delta) })
                    }
                }
            });
            ui.add_space(8.);
            let first = d.with_day(1).unwrap();
            let n = first.weekday().num_days_from_monday();
            let begin = first - Days::new(n as u64);
            let end = first + Months::new(1);
            let days = (end - begin).num_days() as usize;
            let nrows = days.div_ceil(7);
            let w = ui.available_width() / 7.;
            let h = if w >= 81. { 81. } else { 50. };
            let (cal, _) =
                ui.allocate_exact_size(vec2(w * 7., h * nrows as f32 + 29.), Sense::hover());
            let p = ui.painter();
            let headers = s(&DATA["schedule"]["weekdays"]).chars().collect::<Vec<_>>();
            for j in 0..7 {
                txt(
                    p,
                    cal.min + vec2(w * (j as f32 + 0.5), 12.),
                    Align2::CENTER_CENTER,
                    &headers[(j + 1) % 7].to_string(),
                    regular(13.),
                    t.muted,
                )
            }
            let mut group = BTreeMap::<_, Vec<_>>::new();
            for &(r, slot) in slots {
                if let Some(slot) = slot {
                    group.entry(s(&slot["day"])).or_default().push((r, slot))
                }
            }
            for j in 0..nrows * 7 {
                let cur = begin + Days::new(j as u64);
                let key = cur.to_string();
                let rect = Rect::from_min_size(
                    cal.min + vec2(w * (j % 7) as f32, 29. + h * (j / 7) as f32),
                    vec2(w, h),
                )
                .shrink(2.);
                let mut list = group.remove(key.as_str()).unwrap_or_default();
                list.sort_by_key(|(v, _)| quadrant(v));
                let rx = ui.interact(
                    rect,
                    ui.id().with(("day", j)),
                    if day_range(cur) {
                        Sense::click()
                    } else {
                        Sense::hover()
                    },
                );
                let select = cur == d;
                if rx.clicked() {
                    self.pick_day(cur);
                    rx.request_focus()
                }
                if rx.has_focus() {
                    for (k, step) in [
                        (Key::ArrowLeft, -1),
                        (Key::ArrowRight, 1),
                        (Key::ArrowUp, -7),
                        (Key::ArrowDown, 7),
                    ] {
                        if ui.input(|i| i.key_pressed(k)) {
                            self.pick_day(steps(d, step));
                        }
                    }
                }
                let fg = if select {
                    t.paper
                } else if cur.month() != d.month() {
                    t.muted.gamma_multiply(0.62)
                } else if cur == today {
                    t.pine
                } else {
                    t.ink
                };
                if select || rx.hovered() {
                    p.rect_filled(rect, 9, if select { t.pine } else { t.tint });
                }
                if cur == today && !select {
                    p.rect_stroke(rect, 9, Stroke::new(1.0_f32, t.pine), StrokeKind::Inside);
                }
                let pos = if w >= 81. {
                    rect.min + vec2(8., 15.)
                } else {
                    rect.center() - vec2(0., 5.)
                };
                txt(
                    p,
                    pos,
                    if w >= 81. {
                        Align2::LEFT_CENTER
                    } else {
                        Align2::CENTER_CENTER
                    },
                    &cur.day().to_string(),
                    bold(15.),
                    fg,
                );
                if list.len() > 2 && w >= 81. {
                    txt(
                        p,
                        rect.right_top() + vec2(-6., 14.),
                        Align2::RIGHT_CENTER,
                        &format!("+{}", list.len() - 2),
                        regular(12.),
                        fg,
                    );
                }
                for (i, &(r, slot)) in list.iter().take(2).enumerate() {
                    let col = if select {
                        t.paper
                    } else {
                        zone_color(t, quadrant(r))
                    };
                    if w >= 81. {
                        let p0 = rect.min + vec2(8., 37. + 19. * i as f32);
                        p.circle_filled(p0, 2.6, col);
                        let msg = if slot["kind"] == "due" {
                            format!("{} {}", pl("kindsOfTime", "due"), title(r))
                        } else {
                            title(r).to_owned()
                        };
                        cut(
                            p,
                            p0 + vec2(6., 0.),
                            rect.width() - 17.,
                            &msg,
                            regular(12.),
                            col,
                        )
                    } else {
                        p.circle_filled(
                            rect.center_bottom()
                                + vec2(8. * (i as f32 - (list.len().min(2) - 1) as f32 * 0.5), -8.),
                            2.6,
                            col,
                        );
                    }
                }
                if !list.is_empty() {
                    rx.on_hover_ui(|ui| {
                        ui.label(format!("{key}  ·  {} {}", list.len(), tr("planCount")));
                        for (r, slot) in list.iter().take(8) {
                            ui.label(format!(
                                "{}  ·  {}",
                                moment(slot, s(&slot["kind"])),
                                title(r)
                            ));
                        }
                    });
                }
            }
            caption(ui, t, tr("planCalHelp"));
        });
    }
    fn day_list(
        &mut self,
        ui: &mut Ui,
        t: Paint,
        d: NaiveDate,
        rows: &[&V],
        slots: &[(&V, Option<&V>)],
        create: bool,
    ) {
        let day = d.to_string();
        let mut today = slots
            .iter()
            .copied()
            .filter(|(_, slot)| slot.is_some_and(|v| v["day"] == day))
            .collect::<Vec<_>>();
        today.sort_by_key(|(_, slot)| slot.unwrap()["kind"] == "occurred");
        ui.horizontal_wrapped(|ui| {
            ui.label(
                RichText::new(format!(
                    "{} {} {} {}",
                    d.month(),
                    tr("month"),
                    d.day(),
                    tr("day")
                ))
                .font(song(23.))
                .color(t.ink),
            );
            caption(ui, t, &format!("{} {}", today.len(), tr("planCount")));
            if create && ui.button(tr("planToday")).clicked() {
                self.open_plan_editor("@new", false)
            }
        });
        if today.is_empty() {
            ui.add_space(12.);
            caption(ui, t, tr("planNone"))
        }
        let mut records = false;
        for &(r, slot) in self.form.batch(ui, t, "day-list", &today, 20) {
            if slot.unwrap()["kind"] == "occurred" && !records {
                heading(ui, t, tr("planRecord"));
                records = true
            }
            if plan_entry(ui, t, r, slot) {
                self.open_plan_editor(s(&r["id"]), false)
            }
        }
        ui.add_space(12.);
        ui.separator();
        let unscheduled = rows
            .iter()
            .copied()
            .filter(|r| items(&r["slots"]).is_empty())
            .collect::<Vec<_>>();
        ui.horizontal_wrapped(|ui| {
            heading(ui, t, &format!("{}  {}", tr("planDate"), unscheduled.len()));
            if !unscheduled.is_empty() && ui.small_button(tr("planShow")).clicked() {
                self.form.set("subset", "undated");
                self.form.set("period", "all");
                self.switch_mode("agenda")
            }
        });
        for &r in unscheduled.iter().take(3) {
            if plan_entry(ui, t, r, None) {
                self.open_plan_editor(s(&r["id"]), false)
            }
        }
    }
    fn plan_tree(&mut self, ui: &mut Ui, t: Paint, all: &[V], rows: &[&V]) {
        let set = all
            .iter()
            .map(|r| (s(&r["id"]), r))
            .collect::<BTreeMap<_, _>>();
        let chosen = rows.iter().map(|r| s(&r["id"])).collect::<BTreeSet<_>>();
        let mut visible = BTreeSet::new();
        for &r in rows {
            let mut cur = r;
            while visible.insert(s(&cur["id"])) {
                let Some(parent) = set.get(s(&cur["settings"]["parent"])) else {
                    break;
                };
                cur = parent;
            }
        }
        let mut tree = BTreeMap::<&str, Vec<&V>>::new();
        let mut groups = BTreeMap::<&str, Vec<&V>>::new();
        for r in all.iter().filter(|r| visible.contains(s(&r["id"]))) {
            let k = s(&r["settings"]["parent"]);
            if visible.contains(k) {
                tree.entry(k).or_default().push(r)
            } else {
                groups.entry(s(&r["event"])).or_default().push(r)
            }
        }
        let mut ordered = vec![];
        for (name, roots) in groups {
            let mut stack = roots.into_iter().rev().map(|r| (0, r)).collect::<Vec<_>>();
            while let Some((depth, r)) = stack.pop() {
                let k = s(&r["id"]);
                let children = tree.get(k);
                let fold = self.form.checked(&format!("fold:{k}"));
                ordered.push((name, depth, r, children.map_or(0, Vec::len), fold));
                if !fold && let Some(children) = children {
                    stack.extend(children.iter().rev().map(|&r| (depth + 1, r)))
                }
            }
        }
        let mut heading_text = "";
        let show = self.form.batch(ui, t, "tree", &ordered, 40);
        let current = show
            .iter()
            .map(|(_, _, r, _, _)| s(&r["id"]))
            .collect::<BTreeSet<_>>();
        for &(name, depth, r, n, fold) in show {
            if name != heading_text {
                heading(ui, t, name);
                heading_text = name
            }
            let k = s(&r["id"]);
            let parent = s(&r["settings"]["parent"]);
            ui.indent(("level", k), |ui| {
                if !current.contains(parent)
                    && let Some(prev) = set.get(parent)
                {
                    caption(ui, t, &format!("{} · {}", tr("planParent"), title(prev)))
                }
                if !chosen.contains(k) {
                    caption(ui, t, tr("planParentHint"))
                }
                ui.horizontal(|ui| {
                    ui.add_space(depth.min(7) as f32 * 16.);
                    if depth > 7 {
                        ui.label(format!("{}.", depth + 1));
                    }
                    if n > 0
                        && ui
                            .button(format!(
                                "{} {n}",
                                tr(if fold { "expand" } else { "collapse" })
                            ))
                            .clicked()
                    {
                        self.form.toggle(&format!("fold:{k}"), !fold)
                    }
                    if plan_entry(ui, t, r, None) {
                        self.open_plan_editor(k, false)
                    }
                });
            });
        }
    }
    fn handoff_table(&mut self, ui: &mut Ui, t: Paint, rows: &[&V]) {
        caption(ui, t, tr("planAgendaRange"));
        for &r in self.form.batch(ui, t, "handoff", rows, 40) {
            panel(ui, t, |ui| {
                let n = if ui.available_width() > 775. { 3 } else { 1 };
                ui.columns(n, |cols| {
                    if plan_entry(&mut cols[0], t, r, None) {
                        self.open_plan_editor(s(&r["id"]), false)
                    }
                    let ui = &mut cols[1 % n];
                    ui.colored_label(zone_color(t, quadrant(r)), zone_title(quadrant(r)));
                    ui.label(format!(
                        "{}  ·  {}",
                        tr("planOwner"),
                        r["settings"]["owner"].as_str().unwrap_or("—")
                    ));
                    let gaps = gap_names(r);
                    if !gaps.is_empty() {
                        ui.colored_label(t.accent("contacts"), gaps);
                    } else if r["status"] != "record" && r["status"] != "upcoming" {
                        caption(ui, t, tr("planComplete"))
                    }
                    let ui = &mut cols[2 % n];
                    ui.label(detail("outcomes", s(&r["assessment"])));
                    if r["settings"]["check"].is_object() {
                        caption(
                            ui,
                            t,
                            &format!("{}  {}", tr("planGoal"), measured(&r["settings"]["check"])),
                        );
                        if r["result"].is_object() {
                            caption(
                                ui,
                                t,
                                &format!(
                                    "{} · {}",
                                    s(&r["result"]["reviewer"]),
                                    measured(&r["result"])
                                ),
                            )
                        }
                        if items(&r["gaps"]).is_empty() && ui.button(tr("planMeasure")).clicked() {
                            self.open_plan_editor(s(&r["id"]), true)
                        }
                    }
                });
            });
            ui.add_space(7.);
        }
    }
}

fn check_change<'a>(r: &V, settings: &V) -> &'a str {
    let p = &r["settings"];
    if !r["result"].is_null()
        && ["day", "time", "parent", "owner", "check"]
            .iter()
            .any(|&k| settings[k] != p[k])
    {
        tr("planChanged")
    } else if !p["check"].is_null() && settings["check"].is_null() {
        tr("planLost")
    } else if member(&r["gaps"], "parent") && settings["parent"].is_null() {
        tr("planDetached")
    } else {
        ""
    }
}
impl Fields {
    fn start_plan(&mut self, data: &V, row: &V) {
        let p = &row["settings"];
        let spec = &p["check"];
        self.load(p, &["day", "time", "owner", "parent"]);
        self.load(spec, &["fact", "rule", "unit", "sha256"]);
        self.load(row, &["event", "kind", "title"]);
        self.set(
            "important",
            match p["important"].as_bool() {
                Some(true) => "important",
                Some(false) => "normal",
                _ => "auto",
            },
        );
        self.toggle("urgent", p["urgent"] == true);
        self.toggle("handled", p["handled"] == true);
        self.toggle("verify", spec.is_object());
        self.toggle("compare", spec["sha256"].is_string());
        self.set(
            "amount",
            spec["value"]
                .as_u64()
                .map(|n| n.to_string())
                .unwrap_or_default(),
        );
        for k in [
            "body",
            "due",
            "reviewer",
            "source",
            "actual",
            "actual-unit",
            "actual-file",
        ] {
            self.set(k, "")
        }
        if row.is_null() {
            self.set("kind", s(&data["create"][0]));
            self.set("day", self.get("selected").to_owned());
            self.set("event", self.get("scope").to_owned());
        }
    }
    pub(super) fn plan_save(&self, row: &V) -> Result<V> {
        let mut p = json!({"day":self.optional("day"),"time":self.optional("time"),"owner":self.optional("owner"),
            "important":match self.get("important"){"important"=>json!(true),"normal"=>json!(false),_=>V::Null},
            "urgent":self.checked("urgent"),"handled":self.checked("handled"),"parent":self.optional("parent"),"check":null});
        if self.get("kind") == "goal" && self.checked("verify") {
            let n = self
                .get("amount")
                .trim()
                .parse::<u64>()
                .map_err(|_| "plan_check")?;
            p["check"] = json!({"fact":self.get("fact"),"rule":self.get("rule"),"unit":self.get("unit"),"value":n});
            if self.checked("compare") {
                check(!self.get("sha256").is_empty(), "plan_sample")?;
                p["check"]["sha256"] = json!(self.get("sha256"))
            }
        }
        if row.is_null() {
            let mut q = json!({"action":"new_plan","kind":self.get("kind"),"title":self.get("title").trim(),"event":self.get("event").trim(),"settings":p});
            if !self.get("body").trim().is_empty() {
                q["body"] = self.optional("body")
            }
            if self.get("kind") == "promise" {
                q["due"] = self.get("due").trim().replace(' ', "T").into()
            }
            Ok(q)
        } else {
            Ok(
                json!({"action":"save_plan","target":row["id"],"previous":row["version"],"settings":p}),
            )
        }
    }
    pub(super) fn report_plan(&self, file: bool) -> Result<V> {
        let n = self
            .get("actual")
            .trim()
            .parse::<u64>()
            .map_err(|_| "plan_result")?;
        let mut q = json!({"reviewer":self.get("reviewer").trim(),"source":self.get("source").trim(),"value":n,"unit":self.get("actual-unit")});
        if file {
            check(!self.get("actual-file").is_empty(), "plan_sample")?;
            q["sha256"] = json!(self.get("actual-file"))
        }
        Ok(q)
    }
    pub(super) fn assess_plan(&self, row: &V) -> Result<V> {
        let result = self.report_plan(row["settings"]["check"]["sha256"].is_string())?;
        Ok(
            json!({"action":"assess_plan","target":row["id"],"version":row["version"],"previous":row["review_id"],"result":result}),
        )
    }
    pub(super) fn measure_ui(
        &mut self,
        ui: &mut Ui,
        t: Paint,
        units: &V,
        actual: bool,
        file: bool,
    ) -> Result<()> {
        let (name, key, label) = if actual {
            ("actual", "actual-unit", "planValue")
        } else {
            ("amount", "unit", "planGoal")
        };
        if actual {
            self.input(ui, "reviewer", tr("planReviewer"), tr("planReviewerHint"));
            self.input(ui, "source", tr("source"), tr("planSourceHint"));
        }
        self.input(ui, name, tr(label), "0 – 1 000 000 000");
        let opts = items(units)
            .iter()
            .map(|v| (s(v), s(v)))
            .collect::<Vec<_>>();
        ui.horizontal_wrapped(|ui| {
            ui.label(tr("planUnit"));
            self.options(ui, key, &opts, tr("planUnitBlank"));
        });
        if actual {
            caption(ui, t, tr("planReviewHint"))
        }
        if !actual {
            self.check(ui, "compare", tr("planVerify"));
        }
        if actual && file {
            self.sample(ui, t, "actual-file", "sampleResult")?
        }
        if !actual && self.checked("compare") {
            self.sample(ui, t, "sha256", "sampleRef")?
        }
        Ok(())
    }
}
impl Board {
    fn plan_edit(&mut self, app: &mut Studio, ui: &mut Ui, data: &V, row: &V) -> Result<()> {
        let t = app.t;
        let p = &row["settings"];
        let spec = &p["check"];
        if self.form.get("open") != self.target {
            self.form.start_plan(data, row);
            if self.target == "@new" && self.incoming["new"] == true {
                self.form.set("parent", s(&self.incoming["parent"]));
                self.form.set("kind", "goal");
                self.incoming["new"] = false.into();
            }
            self.form.set("open", self.target.clone());
        }
        let review =
            self.form.checked("measure") && spec.is_object() && items(&row["gaps"]).is_empty();
        let new = row.is_null();
        let heading_key = if new {
            "planAdd"
        } else if review {
            "planMeasure"
        } else {
            "planEdit"
        };
        let mut leave = false;
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("back")).clicked() {
                if review {
                    self.form.toggle("measure", false);
                    self.error = None;
                    self.generation += 1
                } else {
                    self.open_plan_editor("", false)
                }
                leave = true
            }
            ui.label(RichText::new(tr(heading_key)).font(bold(19.)).color(t.pine));
        });
        if leave {
            return Ok(());
        }
        ui.add_space(8.);
        let due = items(&row["slots"])
            .iter()
            .find(|slot| slot["kind"] == "due");
        if new {
            self.form.input(ui, "title", tr("title"), tr("planAdd"));
            let kinds = items(&data["create"])
                .iter()
                .map(|k| (s(k), detail("kinds", s(k))))
                .collect::<Vec<_>>();
            ui.horizontal_wrapped(|ui| {
                ui.label(tr("kind"));
                self.form.options(ui, "kind", &kinds, tr("kind"));
            });
            self.form.input(ui, "event", tr("event"), tr("planInput"));
            if self.form.unique(
                ui,
                "pick-event",
                items(&data["items"])
                    .iter()
                    .chain(items(&data["sources"]))
                    .map(|v| s(&v["event"])),
                tr("eventPick"),
            ) {
                self.form
                    .set("event", self.form.get("pick-event").to_string());
            }
            self.form
                .input(ui, "body", tr("planExtra"), tr("planLater"));
            if self.form.get("kind") == "promise" {
                self.form.input(ui, "due", tr("due"), tr("dateTimeHint"));
            }
        } else {
            panel(ui, t, |ui| {
                caption(ui, t, &plan_label(row));
                ui.label(RichText::new(title(row)).font(song(21.)).color(t.ink));
                ui.horizontal_wrapped(|ui| {
                    if ui.button(tr("confirmRead")).clicked() {
                        self.read(s(&row["id"]))
                    }
                    if app.desk.state["working"] == true && ui.button(tr("working")).clicked() {
                        self.jump("working", s(&row["id"]))
                    }
                    if ui.button(tr("handover")).clicked() {
                        self.send("handover", json!({"event":row["event"]}))
                    }
                });
                if let Some(slot) = due {
                    caption(
                        ui,
                        t,
                        &format!("{}  ·  {}", moment(slot, "due"), tr("planDeadline")),
                    )
                }
                if !items(&row["gaps"]).is_empty() {
                    ui.colored_label(t.accent("contacts"), gap_names(row));
                }
                if spec.is_object() {
                    caption(
                        ui,
                        t,
                        &format!(
                            "{}  {}   ·   {}",
                            tr("planGoal"),
                            measured(spec),
                            detail("outcomes", s(&row["assessment"]))
                        ),
                    );
                    if row["result"].is_object() {
                        let m = &row["result"];
                        ui.label(format!(
                            "{}  ·  {}  ·  {}  ·  {}",
                            s(&m["reviewer"]),
                            measured(m),
                            s(&m["source"]),
                            datetime(&row["review_at"])
                        ));
                    }
                    if !review && items(&row["gaps"]).is_empty() {
                        let clean = self.form.plan_save(row).is_ok_and(|q| q["settings"] == *p);
                        if ui
                            .add_enabled(clean, Button::new(tr("planMeasure")))
                            .on_disabled_hover_text(tr("planDirty"))
                            .clicked()
                        {
                            self.form.toggle("measure", true);
                            self.error = None;
                            self.generation += 1
                        }
                    }
                }
            });
        }
        ui.add_space(8.);
        if review {
            self.note(ui, app, s(&spec["fact"]));
            self.note(ui, app, s(&spec["rule"]));
            self.form
                .measure_ui(ui, t, &data["units"], true, spec["sha256"].is_string())?;
            if main_btn(ui, t, tr("planReviewSave")).clicked() {
                self.commit(app, self.form.assess_plan(row)?)?;
                self.open_plan_editor(s(&row["id"]), false)
            }
            return Ok(());
        }
        let f = &mut self.form;
        f.input(ui, "day", tr("planDay"), tr("dateHint"));
        f.input(ui, "time", tr("planTime"), tr("planTimeHint"));
        f.input(ui, "owner", tr("planOwner"), tr("planLater"));
        let limit = due
            .map(|v| format!("{}T{}", s(&v["day"]), s(&v["time"])))
            .or_else(|| {
                if f.get("kind") == "promise" {
                    Some(f.get("due").replace(' ', "T"))
                } else {
                    None
                }
            });
        if let Some(limit) = limit
            && let Some((day, time)) = limit.split_once('T')
        {
            if f.get("day") > day || f.get("day") == day && f.get("time") > time {
                ui.colored_label(t.accent("contacts"), tr("planRisk"));
            } else if f.get("day") == day && f.get("time").is_empty() {
                caption(ui, t, tr("planSame"))
            }
        }
        let event = f.get("event").trim().to_owned();
        let parents = items(&data["items"])
            .iter()
            .filter(|r| {
                r["kind"] == "goal"
                    && r["id"] != row["id"]
                    && r["event"] == event
                    && !member(&r["gaps"], "target")
                    && !member(&r["gaps"], "parent")
            })
            .collect::<Vec<_>>();
        if !parents.iter().any(|r| r["id"] == f.get("parent")) {
            f.set("parent", "")
        }
        ui.horizontal_wrapped(|ui| {
            ui.label(tr("planParent"));
            choose_record(ui, "parent", f.val("parent"), &parents, true);
            if f.get("parent").is_empty() {
                caption(ui, t, tr("planStart"))
            }
        });
        ui.horizontal_wrapped(|ui| {
            ui.label(tr("planPrimary"));
            f.options(
                ui,
                "important",
                &[
                    ("auto", tr("planAuto")),
                    ("important", tr("planYes")),
                    ("normal", tr("planNo")),
                ],
                tr("planAuto"),
            );
            f.check(ui, "urgent", tr("planMark"));
            f.check(ui, "handled", tr("planDone"));
        });
        if !items(&row["near"]).is_empty() {
            let names = items(&row["near"])
                .iter()
                .map(|k| pl("kindsOfTime", s(k)))
                .collect::<Vec<_>>()
                .join("、");
            ui.colored_label(
                t.accent("contacts"),
                format!("{}  ·  {names}", tr("planFollow")),
            );
        }
        caption(ui, t, tr("planPriority"));
        if f.get("kind") == "goal" {
            f.check(ui, "verify", tr("planCheck"));
            if f.checked("verify") {
                caption(ui, t, tr("planCheckHint"));
                for key in ["fact", "rule"] {
                    let choices = items(&data["sources"])
                        .iter()
                        .filter(|r| r["event"] == event && r["role"] == key)
                        .collect::<Vec<_>>();
                    if !choices.iter().any(|r| r["id"] == f.get(key)) {
                        f.set(key, "")
                    }
                    ui.horizontal_wrapped(|ui| {
                        ui.label(words("job", "needs", key));
                        choose_record(ui, key, f.val(key), &choices, true);
                    });
                }
                f.measure_ui(ui, t, &data["units"], false, false)?;
            }
        }
        ui.add_space(9.);
        caption(ui, t, tr("planBackup"));
        self.confirm_hint(ui, t);
        let mut save = false;
        let mut clear = false;
        ui.horizontal_wrapped(|ui| {
            save = main_btn(ui, t, tr(if new { "planAdd" } else { "planSave" })).clicked();
            if row["version"].is_string() {
                clear = ui.button(tr("planClear")).clicked()
            }
        });
        if save || clear {
            let q = if clear {
                json!({"action":"clear_plan","target":row["id"],"previous":row["version"]})
            } else {
                self.form.plan_save(row)?
            };
            let warning = if clear {
                tr("planClearHint")
            } else {
                check_change(row, &q["settings"])
            };
            if self.confirm_input(&q, warning) {
                self.commit(app, q)?;
                if !clear
                    && let Some(d) = self
                        .form
                        .get("day")
                        .parse::<NaiveDate>()
                        .ok()
                        .filter(|d| day_range(*d))
                {
                    self.pick_day(d)
                }
                self.open_plan_editor("", false)
            }
        }
        Ok(())
    }
}
