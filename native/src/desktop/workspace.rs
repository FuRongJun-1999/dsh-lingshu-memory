//! 自适应三栏布局，窄窗将列表折入可切换的阅读区。
use super::*;
const LEFT: Align2 = Align2::LEFT_CENTER;
const RIGHT: Align2 = Align2::RIGHT_CENTER;
pub(super) fn area(ui: &mut Ui, id: &str, r: Rect, draw: impl FnOnce(&mut Ui)) {
    ui.scope_builder(
        UiBuilder::new()
            .id_salt(id)
            .max_rect(r)
            .layout(Layout::top_down(Align::Min)),
        |ui| {
            ui.set_clip_rect(ui.clip_rect().intersect(r));
            ui.set_width(r.width());
            draw(ui);
        },
    );
}
fn click(ui: &mut Ui, r: Rect, id: &str) -> Response {
    let rx = ui.interact(r, ui.id().with(id), Sense::click());
    rx.on_hover_cursor(CursorIcon::PointingHand)
}
fn clock(v: &V) -> &str {
    s(v).get(11..16).unwrap_or_default()
}
fn day(v: &V) -> String {
    s(v).get(..10).unwrap_or_default().replace('-', ".")
}
fn status(c: &V) -> &'static str {
    if c["archived"] == true {
        tr("archived")
    } else if c["state"] != "live" {
        label("statuses", s(&c["state"]))
    } else {
        label("statuses", s(&c["belief"]))
    }
}
impl Studio {
    pub(super) fn icon_btn(&self, ui: &mut Ui, k: &str, tip: &str, pos: Pos2, on: bool) -> bool {
        let r = Rect::from_center_size(pos, Vec2::splat(32.));
        let t = self.t;
        let rx = click(ui, r, tip).on_hover_text(tr(tip));
        if rx.hovered() || on {
            ui.painter().rect_filled(r, 10, t.tint);
        }
        self.a
            .icon(ui.painter(), k, pos, 17., if on { t.pine } else { t.muted });
        rx.clicked()
    }
    /// 功能名：绘制自适应阅读区。适用条件：单个应用窗口。
    /// 子功能：宽窗显示三栏，窄窗保留图标导航和可切换列表。不适用条件：暂停时不绘制原文。
    pub fn workspace(&mut self, ui: &mut Ui) {
        let r = ui.max_rect();
        let t = self.t;
        t.backdrop(ui.painter(), r);
        let small = r.width() < 980.;
        let w = if r.width() < 1140. {
            78.
        } else {
            (r.width() * 0.166).clamp(195., 245.)
        };
        let split = if small {
            r.right()
        } else {
            r.right() - (r.width() * 0.235).clamp(270., 360.)
        };
        let left = Rect::from_min_max(r.min, pos2(r.left() + w, r.bottom()));
        let right = if small {
            Rect::from_min_max(left.right_top(), r.max)
        } else {
            Rect::from_min_max(pos2(split, r.top()), r.max)
        };
        let page = Rect::from_min_max(
            left.right_top() + vec2(0., 14.),
            pos2(split - 2., r.bottom() - 14.),
        );
        if t.glass {
            for rect in [left.shrink2(vec2(9., 14.)), right.shrink2(vec2(10., 14.))] {
                if (small || self.bench.is_some()) && rect.width() > w {
                    continue;
                }
                let p = ui.painter();
                p.rect_filled(
                    rect,
                    20,
                    t.paper.gamma_multiply(if t.dark { 0.27 } else { 0.37 }),
                );
                p.rect_stroke(
                    rect,
                    20,
                    Stroke::new(
                        1.0_f32,
                        Color32::from_white_alpha(if t.dark { 33 } else { 155 }),
                    ),
                    StrokeKind::Inside,
                );
                p.hline(
                    rect.left() + 20.0..=rect.right() - 20.,
                    rect.top() + 1.,
                    Stroke::new(
                        0.65_f32,
                        Color32::from_white_alpha(if t.dark { 36 } else { 153 }),
                    ),
                );
            }
        }
        area(ui, "sidebar", left, |ui| self.nav(ui, left, small));
        if self.desk.state["paused"] != false {
            area(ui, "sleep", page, |ui| {
                ui.vertical_centered(|ui| {
                    ui.add_space(page.height() * 0.4);
                    let paused = self.desk.state["paused"] == true;
                    ui.heading(tr(if paused { "paused" } else { "error" }));
                    if ui
                        .button(tr(if paused { "resume" } else { "refresh" }))
                        .clicked()
                    {
                        self.go(if paused { "pause" } else { "refresh" })
                    }
                });
            });
            return;
        }
        if self.bench.is_some() {
            let region = Rect::from_min_max(page.min, pos2(r.right() - 14., page.bottom()));
            area(ui, "bench", region, |ui| self.bench_ui(ui, region));
            return;
        }
        if !small || !self.small_index {
            t.panel(ui.painter(), page, 14, true);
            area(ui, "paper", page, |ui| self.paper(ui, page, small))
        }
        if !small || self.small_index {
            area(ui, "index", right.shrink2(vec2(14., 18.)), |ui| {
                self.index(ui, small)
            })
        }
    }
    fn nav(&mut self, ui: &mut Ui, r: Rect, small: bool) {
        let t = self.t;
        let full = r.width() > 96.;
        let pad = if full { 22. } else { 12. };
        let x = r.left() + pad;
        let w = r.width() - pad * 2.;
        let brand = pos2(if full { x + 23. } else { r.center().x }, r.top() + 53.);
        self.a
            .icon(ui.painter(), "logo", brand, 39., Color32::WHITE);
        if full {
            txt(
                ui.painter(),
                brand + vec2(31., -7.),
                LEFT,
                tr("product"),
                bold(21.),
                t.ink,
            );
            txt(
                ui.painter(),
                brand + vec2(32., 13.),
                LEFT,
                tr("subtitle"),
                regular(11.5),
                t.muted,
            )
        }
        let mut y = r.top() + if r.height() > 670. { 99. } else { 82. };
        let h = if full {
            ((r.height() - 267.) / 9.).clamp(26., 48.)
        } else {
            ((r.height() - if r.height() < 660. { 264. } else { 338. })
                / if small { 10. } else { 9. })
            .clamp(25., 48.)
        };
        let mut nav = vec![
            ("reader", "paper"),
            ("workbench", "atlas"),
            ("home", "home"),
            ("map", "map"),
            ("pin", "pin"),
            ("parts", ""),
            ("diary", "diary"),
            ("library", "library"),
            ("contacts", "contacts"),
        ];
        if small {
            nav.insert(0, ("select", "menu"))
        }
        for (name, icon) in nav {
            if name == "parts" {
                if full {
                    txt(
                        ui.painter(),
                        pos2(x + 14., y + h * 0.58),
                        LEFT,
                        tr("parts"),
                        regular(12.),
                        t.muted,
                    )
                } else {
                    ui.painter().hline(
                        x + 8.0..=x + w - 8.,
                        y + h * 0.5,
                        Stroke::new(1.0_f32, t.edge),
                    );
                }
                y += h;
                continue;
            }
            let b = Rect::from_min_size(pos2(x, y), vec2(w, h - 3.));
            let center = b.center();
            let rx =
                click(ui, b, name).on_hover_text(tr(if name == "select" { "list" } else { name }));
            let active = self.bench.as_ref().map_or(self.desk.tab == name, |b| {
                if matches!(b.page, "map" | "home") {
                    name == b.page
                } else {
                    name == "workbench"
                }
            });
            if active {
                t.panel(ui.painter(), b, 12, false)
            } else if rx.hovered() {
                ui.painter().rect_filled(b, 12, t.tint);
            }
            let color = if active { t.pine } else { t.ink };
            self.a.icon(
                ui.painter(),
                icon,
                if full {
                    b.left_center() + vec2(22., 0.)
                } else {
                    center
                },
                18.,
                color,
            );
            if full {
                txt(
                    ui.painter(),
                    b.left_center() + vec2(44., 0.),
                    LEFT,
                    tr(name),
                    regular(14.5),
                    color,
                );
                if matches!(name, "diary" | "library" | "contacts" | "pin") {
                    let count = if name == "pin" {
                        self.desk.pins.len()
                    } else {
                        self.desk
                            .cards()
                            .iter()
                            .filter(|c| {
                                c["part"] == name && c["state"] == "live" && c["archived"] == false
                            })
                            .count()
                    };
                    if count > 0 {
                        txt(
                            ui.painter(),
                            b.right_center() - vec2(13., 0.),
                            RIGHT,
                            &count.to_string(),
                            regular(12.),
                            t.muted,
                        )
                    }
                }
            }
            if rx.clicked() {
                self.go(name)
            }
            y += h
        }
        let mut foot = r.bottom() - 119.;
        let actions = [
            (
                "spark",
                if t.dark { "lightMode" } else { "darkMode" },
                "tone",
            ),
            ("fit", "glass", "glass"),
            ("plugin", "options", "options"),
            ("link", "browser", "web"),
        ];
        if !full {
            foot = (foot - if r.height() < 660. { 37. } else { 105. }).max(y + 14.);
        }
        for (i, (k, tip, id)) in actions.iter().enumerate() {
            let pos = if full {
                pos2(x + 18. + i as f32 * (w - 36.) / 3., foot)
            } else {
                if r.height() < 660. {
                    pos2(
                        r.center().x - 17. + (i % 2) as f32 * 34.,
                        foot + (i / 2) as f32 * 34.,
                    )
                } else {
                    pos2(r.center().x, foot + i as f32 * 34.)
                }
            };
            if self.icon_btn(
                ui,
                k,
                tip,
                pos,
                *id == "glass" && t.glass || *id == "web" && self.web.is_some(),
            ) {
                self.go(id)
            }
        }
        let b = Rect::from_min_size(pos2(x, r.bottom() - 78.), vec2(w, 58.));
        let rx = click(ui, b, "location").on_hover_text(tr("location"));
        if rx.hovered() {
            ui.painter().rect_filled(b, 12, t.tint);
        }
        ui.painter()
            .hline(x..=x + w, b.top() - 6., Stroke::new(1.0_f32, t.edge));
        let demo = self.desk.state["demo"] == true;
        let pos = if full {
            b.left_center() + vec2(21., 0.)
        } else {
            b.center()
        };
        self.a.tile(
            ui.painter(),
            if demo { "box" } else { "folder" },
            pos,
            34.,
            t,
        );
        if full {
            txt(
                ui.painter(),
                pos + vec2(27., -10.),
                LEFT,
                tr(if demo { "practice" } else { "local" }),
                regular(14.),
                t.ink,
            );
            ui.painter()
                .circle_filled(pos + vec2(31., 11.), 3., t.accent("diary"));
            txt(
                ui.painter(),
                pos + vec2(41., 10.),
                LEFT,
                tr(if demo { "practiceHint" } else { "localHint" }),
                regular(11.5),
                t.muted,
            );
        }
        if rx.clicked() {
            self.go("locate")
        }
    }
    fn index(&mut self, ui: &mut Ui, small: bool) {
        let r = ui.max_rect();
        let t = self.t;
        if small && t.glass {
            t.panel(ui.painter(), r, 14, false)
        }
        let r = r.shrink2(vec2(5., 4.));
        let top = r.min + vec2(4., 22.);
        let title = if self.desk.tab == "reader" {
            "list"
        } else {
            self.desk.tab.as_str()
        };
        txt(ui.painter(), top, LEFT, tr(title), bold(21.), t.ink);
        let plus = r.right_top() + vec2(-24., 22.);
        if self.can_write() {
            let rx = click(ui, Rect::from_center_size(plus, Vec2::splat(38.)), "new")
                .on_hover_text(format!("{}  Ctrl N", tr("new")));
            ui.painter()
                .circle_filled(plus, if rx.hovered() { 19. } else { 17. }, t.pine);
            self.a.icon(ui.painter(), "plus", plus, 18., t.paper);
            if rx.clicked() {
                self.go("new")
            }
        }
        if self.icon_btn(ui, "refresh", "refresh", plus - vec2(44., 0.), false) {
            self.go("refresh")
        }
        if self.icon_btn(ui, "filter", "catalog", plus - vec2(82., 0.), false) {
            self.go("catalog")
        }
        let input = Rect::from_min_size(r.min + vec2(0., 58.), vec2(r.width(), 43.));
        ui.painter().rect(
            input,
            12,
            t.paper.gamma_multiply(if t.glass { 0.7 } else { 0.94 }),
            Stroke::new(1.0_f32, t.edge),
            StrokeKind::Inside,
        );
        self.a.icon(
            ui.painter(),
            "search",
            input.left_center() + vec2(19., 0.),
            16.,
            t.muted,
        );
        let inner = Rect::from_min_max(input.min + vec2(35., 7.), input.max - vec2(45., 6.));
        let resp = ui.place(
            inner,
            TextEdit::singleline(&mut self.desk.phrase)
                .frame(false)
                .hint_text(tr("search"))
                .char_limit(256)
                .desired_width(inner.width())
                .vertical_align(Align::Center),
        );
        if self.focus {
            resp.request_focus();
            self.focus = false
        }
        if self.desk.phrase.is_empty() {
            txt(
                ui.painter(),
                input.right_center() - vec2(11., 0.),
                RIGHT,
                "Ctrl K",
                regular(12.),
                t.muted,
            )
        } else if self.icon_btn(
            ui,
            "close",
            "reset",
            input.right_center() - vec2(20., 0.),
            false,
        ) {
            self.desk.phrase.clear();
            self.go("search")
        }
        if resp.lost_focus()
            && ui.input(|i| i.key_pressed(Key::Enter))
            && !self.desk.phrase.trim().is_empty()
        {
            self.go("catalog")
        } else if resp.changed() {
            self.go("search")
        }
        let pos = r.min + vec2(5., 130.);
        let title = if self.desk.phrase.is_empty() {
            tr("all")
        } else {
            label("views", "search")
        };
        txt(ui.painter(), pos, LEFT, title, regular(12.5), t.muted);
        txt(
            ui.painter(),
            pos2(r.right() - 4., pos.y),
            RIGHT,
            &format!("{} {}", self.desk.list.len(), tr("count")),
            regular(12.5),
            t.muted,
        );
        let list = Rect::from_min_max(r.min + vec2(0., 148.), r.max);
        let mut chosen = None;
        let visible = self.scroll_selected;
        area(ui, "records", list, |ui| {
            ScrollArea::vertical()
                .id_salt("list")
                .auto_shrink([false, false])
                .show(ui, |ui| {
                    ui.spacing_mut().item_spacing.y = 3.;
                    for k in &self.desk.list {
                        let Some(c) = self.desk.card(k) else { continue };
                        let (b, rx) = ui.allocate_exact_size(
                            vec2((ui.available_width() - 5.).max(50.), 70.),
                            Sense::click(),
                        );
                        let rx = rx.on_hover_cursor(CursorIcon::PointingHand);
                        let sel = self.desk.id() == k;
                        if sel && visible {
                            rx.scroll_to_me(Some(Align::Center))
                        }
                        if !ui.is_rect_visible(b) {
                            continue;
                        }
                        if sel {
                            t.panel(ui.painter(), b, 13, false)
                        } else if rx.hovered() {
                            ui.painter().rect_filled(b, 12, t.tint);
                        }
                        let pt = b.left_center() + vec2(28., 0.);
                        self.a.tile(ui.painter(), s(&c["part"]), pt, 35., t);
                        cut(
                            ui.painter(),
                            pt + vec2(31., -11.),
                            b.width() - 111.,
                            s(&c["title"]),
                            bold(14.),
                            if sel { t.pine } else { t.ink },
                        );
                        txt(
                            ui.painter(),
                            b.right_center() - vec2(12., 11.),
                            RIGHT,
                            clock(&c["time"]),
                            regular(11.5),
                            t.muted,
                        );
                        cut(
                            ui.painter(),
                            pt + vec2(31., 12.),
                            b.width() - 72.,
                            &format!("{}  ·  {}", s(&c["event"]), label("labels", s(&c["kind"]))),
                            regular(12.5),
                            t.muted,
                        );
                        if rx.clicked() {
                            chosen = Some(k.clone())
                        }
                    }
                    if self.desk.list.is_empty() {
                        ui.add_space(16.);
                        ui.label(tr("emptyHint"));
                    }
                });
        });
        self.scroll_selected = false;
        if let Some(k) = chosen {
            self.read(&k)
        }
    }

    fn paper(&mut self, ui: &mut Ui, r: Rect, small: bool) {
        let t = self.t;
        let mut action = None;
        let mut pick = None;
        let mut signal = None;
        let mut selection = self.selection.take();
        let id = self.desk.id().to_owned();
        let d = &self.desk.detail;
        let c = &d["card"];
        let art = (r.width() * 0.223).clamp(124., r.height() * 0.31);
        ScrollArea::vertical()
            .id_salt(("article", &id))
            .auto_shrink([false, false])
            .show(ui, |ui| {
                ui.spacing_mut().item_spacing.y = 0.;
                let (hero, _) =
                    ui.allocate_exact_size(vec2(ui.available_width(), art), Sense::hover());
                self.a.landscape(ui.painter(), hero, t);
                if let Some(b) = self.return_to.as_ref() {
                    let at = hero.left_top() + vec2(18., 15.);
                    let r = Rect::from_min_size(at, vec2(138., 35.));
                    let rx = click(ui, r, "resume-tool").on_hover_text(tr("returnTool"));
                    t.panel(ui.painter(), r, 15, false);
                    let c = if rx.hovered() { t.pine } else { t.ink };
                    self.a.icon(
                        ui.painter(),
                        "left",
                        r.left_center() + vec2(19., 0.),
                        16.,
                        c,
                    );
                    cut(
                        ui.painter(),
                        r.left_center() + vec2(32., 0.),
                        r.width() - 41.,
                        tr(b.page),
                        bold(14.),
                        c,
                    );
                    if rx.clicked() {
                        action = Some("resume-tool")
                    }
                }
                let pad = ((r.width() * 0.082).max((r.width() - 830.) / 2.)).min(248.);
                Frame::new()
                    .inner_margin(Margin {
                        left: pad.min(125.) as i8,
                        right: pad.min(125.) as i8,
                        top: 27,
                        bottom: 25,
                    })
                    .show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.spacing_mut().item_spacing.y = 8.;
                        if d.is_null() {
                            ui.add_space(35.);
                            ui.heading(tr("empty"));
                            ui.label(tr("emptyHint"));
                            return;
                        }
                        let (info, _) =
                            ui.allocate_exact_size(vec2(ui.available_width(), 35.), Sense::hover());
                        let pt = info.left_center() + vec2(15., 0.);
                        self.a.tile(ui.painter(), s(&c["part"]), pt, 31., t);
                        let line = format!(
                            "{}   ·   {}  {}",
                            label("labels", s(&c["kind"])),
                            day(&c["time"]),
                            clock(&c["time"])
                        );
                        cut(
                            ui.painter(),
                            pt + vec2(29., 0.),
                            info.width() - 148.,
                            &line,
                            regular(13.),
                            t.muted,
                        );
                        let mut x = info.right_center() - vec2(15., 0.);
                        for (k, tip, act) in [
                            ("menu", "list", "select"),
                            ("edit", "edit", "edit"),
                            ("pin", "pin", "pin-item"),
                        ] {
                            if k == "menu" && !small
                                || k == "edit"
                                    && (!self.can_write()
                                        || c["state"] != "live"
                                        || c["kind"] == "trial"
                                        || !c["override_of"].is_null()
                                        || c["archived"] == true)
                            {
                                continue;
                            }
                            if self.icon_btn(
                                ui,
                                k,
                                tip,
                                x,
                                k == "pin" && self.desk.pins.contains(&id),
                            ) {
                                action = Some(act)
                            }
                            x.x -= 38.;
                        }
                        ui.add_space(10.);
                        let mut title = text::LayoutJob::simple(
                            s(&c["title"]).to_owned(),
                            song((r.width() * 0.042).clamp(26., 36.)),
                            t.ink,
                            ui.available_width(),
                        );
                        title.first_row_min_height = 42.;
                        let gal = ui.painter().layout_job(title);
                        let (head, _) = ui.allocate_exact_size(gal.size(), Sense::hover());
                        ui.painter()
                            .galley(head.min + vec2(0.7, 0.), gal.clone(), t.ink);
                        ui.painter().galley(head.min, gal, t.ink);
                        ui.add_space(13.);
                        if self.desk.detail_candidate {
                            ui.label(
                                RichText::new(label("recall", "weak")).color(t.accent("contacts")),
                            );
                        }
                        if let Some(subject) = &self.desk.detail_subject {
                            ui.label(
                                RichText::new(format!(
                                    "{}  ·  {subject}",
                                    label("recall", "confirm")
                                ))
                                .color(t.pine),
                            );
                        }
                        let mut body = s(&d["body"]);
                        let mut layout = |ui: &Ui, text: &dyn TextBuffer, width: f32| {
                            let mut content = text::LayoutJob::simple(
                                text.as_str().to_owned(),
                                song(self.font),
                                t.ink,
                                width,
                            );
                            for section in &mut content.sections {
                                section.format.line_height = Some(self.font * 1.92)
                            }
                            ui.painter().layout_job(content)
                        };
                        let editor = ui.id().with(("original", &id, s(&self.desk.state["head"])));
                        if selection.as_ref().is_some_and(|x| !x.matches(&self.desk)) {
                            selection = None
                        }
                        let jump = selection.as_ref().is_some_and(|x| x.jump);
                        if jump && let Some(mark) = selection.as_mut() {
                            let mut state =
                                TextEdit::load_state(ui.ctx(), editor).unwrap_or_default();
                            state.cursor.set_char_range(Some(text::CCursorRange::two(
                                text::CCursor::new(mark.range.start),
                                text::CCursor::new(mark.range.end),
                            )));
                            state.store(ui.ctx(), editor);
                            ui.memory_mut(|m| m.request_focus(editor));
                        }
                        let original = TextEdit::multiline(&mut body)
                            .id(editor)
                            .frame(false)
                            .margin(0.)
                            .desired_rows(1)
                            .desired_width(f32::INFINITY)
                            .cursor_at_end(false)
                            .layouter(&mut layout)
                            .show(ui);
                        if jump && let Some(mark) = selection.as_mut() {
                            let rect = original
                                .galley
                                .pos_from_cursor(text::CCursor::new(mark.range.start))
                                .translate(original.galley_pos.to_vec2());
                            ui.scroll_to_rect(rect, Some(Align::Center));
                            mark.jump = false
                        }
                        if let Some(cursor) = original.cursor_range {
                            let range = cursor.as_sorted_char_range();
                            selection =
                                (!range.is_empty()).then(|| Excerpt::new(&self.desk, range));
                        }
                        ui.add_space(12.);
                        ui.horizontal_wrapped(|ui| {
                            if self.desk.state["notebook"] == true && self.can_write() {
                                if c["state"] == "live" && c["archived"] != true {
                                    let count = selection.as_ref().map_or(0, |x| x.range.len());
                                    let name = if count == 0 {
                                        label("notebook", "clip").to_string()
                                    } else {
                                        format!(
                                            "{}  ·  {count} {}",
                                            label("notebook", "clip"),
                                            tr("noteUnit")
                                        )
                                    };
                                    if ui
                                        .add(
                                            Button::new(name)
                                                .min_size(vec2(74., 28.))
                                                .corner_radius(9),
                                        )
                                        .on_hover_text(tr("noteSelection"))
                                        .clicked()
                                    {
                                        action = Some("clip")
                                    }
                                }
                                if let Some(n) = d["notes"].as_u64().filter(|n| *n > 0)
                                    && ui
                                        .small_button(format!(
                                            "{}  ·  {n}",
                                            label("notebook", "view")
                                        ))
                                        .clicked()
                                {
                                    action = Some("notebook")
                                }
                                if d["filing"]["session"].is_object()
                                    && ui.small_button(label("notebook", "resume")).clicked()
                                {
                                    action = Some("resume-session")
                                }
                            }
                            for tag in c["tags"].as_array().into_iter().flatten() {
                                Frame::new()
                                    .inner_margin(Margin::symmetric(10, 5))
                                    .corner_radius(8)
                                    .fill(t.tint)
                                    .show(ui, |ui| {
                                        ui.label(
                                            RichText::new(format!("# {}", s(tag)))
                                                .size(13.)
                                                .color(t.pine),
                                        );
                                    });
                            }
                            if c["readable"] != true || self.desk.historical() {
                                ui.label(RichText::new(status(c)).color(t.muted).size(13.));
                            }
                            if self.desk.historical() {
                                ui.label(RichText::new(&self.desk.date).color(t.muted).size(13.));
                            }
                        });
                        ui.add_space(14.);
                        ui.separator();
                        ui.add_space(9.);
                        let ids = self.desk.related();
                        if !ids.is_empty() {
                            let has_paths = c["paths"].as_array().is_some_and(|a| !a.is_empty());
                            ui.label(
                                RichText::new(format!(
                                    "{}    {}",
                                    tr(if has_paths { "refs" } else { "same" }),
                                    ids.len()
                                ))
                                .font(bold(15.))
                                .color(t.ink),
                            );
                            ui.add_space(2.);
                            let gap = ui.spacing().item_spacing.y;
                            ui.spacing_mut().item_spacing.y = 1.;
                            for key in ids {
                                let Some(src) = self.desk.card(&key) else {
                                    continue;
                                };
                                let (b, rx) = ui.allocate_exact_size(
                                    vec2(ui.available_width(), 45.),
                                    Sense::click(),
                                );
                                let rx = rx.on_hover_cursor(CursorIcon::PointingHand);
                                if rx.hovered() {
                                    ui.painter().rect_filled(b, 9, t.tint);
                                }
                                let pos = b.left_center() + vec2(20., 0.);
                                self.a.tile(ui.painter(), s(&src["part"]), pos, 31., t);
                                cut(
                                    ui.painter(),
                                    pos + vec2(30., 0.),
                                    b.width() - 133.,
                                    s(&src["title"]),
                                    regular(14.),
                                    t.ink,
                                );
                                txt(
                                    ui.painter(),
                                    b.right_center() - vec2(30., 0.),
                                    RIGHT,
                                    clock(&src["time"]),
                                    regular(12.),
                                    t.muted,
                                );
                                self.a.icon(
                                    ui.painter(),
                                    "right",
                                    b.right_center() - vec2(10., 0.),
                                    14.,
                                    t.muted,
                                );
                                if rx.clicked() {
                                    pick = Some(key)
                                }
                            }
                            ui.spacing_mut().item_spacing.y = gap;
                        }
                        ui.add_space(13.);
                        let (b, _) =
                            ui.allocate_exact_size(vec2(ui.available_width(), 38.), Sense::hover());
                        self.a.icon(
                            ui.painter(),
                            "lock",
                            b.left_center() + vec2(9., 0.),
                            15.,
                            t.muted,
                        );
                        txt(
                            ui.painter(),
                            b.left_center() + vec2(24., 0.),
                            LEFT,
                            tr(if self.desk.state["demo"] == true {
                                "practice"
                            } else {
                                "local"
                            }),
                            regular(12.5),
                            t.muted,
                        );
                        signal = self.usage_controls(ui);
                        let bx = Rect::from_min_max(b.right_top() - vec2(109., 0.), b.max);
                        let rx = click(ui, bx, "detail");
                        if rx.hovered() {
                            ui.painter().rect_filled(bx, 8, t.tint);
                        }
                        txt(
                            ui.painter(),
                            bx.right_center() - vec2(31., 0.),
                            RIGHT,
                            tr("open"),
                            regular(14.),
                            t.pine,
                        );
                        self.a.icon(
                            ui.painter(),
                            "arrow",
                            bx.right_center() - vec2(13., 0.),
                            16.,
                            t.pine,
                        );
                        if rx.clicked() {
                            action = Some("details")
                        }
                    });
            });
        self.selection = selection;
        if let Some(kind) = signal {
            self.heat_mark(kind)
        }
        if let Some(k) = pick {
            self.read(&k)
        } else if let Some(k) = action {
            self.go(k)
        }
    }
}
