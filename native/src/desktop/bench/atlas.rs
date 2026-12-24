//! 记忆全景。流向只编码事项归组，节律图只按发生日筛选。
use super::*;
use chrono::{Days, NaiveDate};
const PARTS: [&str; 4] = ["diary", "library", "contacts", "other"];
fn index(row: &V) -> usize {
    PARTS.iter().position(|p| row["part"] == *p).unwrap_or(3)
}
fn count(rows: &[&V]) -> [usize; 4] {
    let mut n = [0; 4];
    for r in rows {
        n[index(r)] += 1
    }
    n
}
fn name(k: usize) -> &'static str {
    tr(if k == 3 { "otherPart" } else { PARTS[k] })
}
struct Group<'a> {
    key: &'a str,
    rows: Vec<&'a V>,
    bins: [usize; 4],
    lanes: usize,
    center: f32,
}
fn arrange<'a>(rows: impl Iterator<Item = &'a V>) -> Vec<Group<'a>> {
    let mut groups = Vec::<Group>::new();
    let mut offsets = BTreeMap::new();
    for row in rows {
        let key = s(&row["event"]);
        let j = *offsets.entry(key).or_insert_with(|| {
            groups.push(Group {
                key,
                rows: Vec::new(),
                bins: [0; 4],
                lanes: 0,
                center: 0.,
            });
            groups.len() - 1
        });
        let g = &mut groups[j];
        g.rows.push(row);
        let i = index(row);
        g.bins[i] += 1;
        if g.bins[i] == 1 {
            g.center += i as f32;
            g.lanes += 1
        }
    }
    for g in &mut groups {
        g.center /= g.lanes as f32;
    }
    groups.sort_by(|a, b| {
        b.lanes
            .cmp(&a.lanes)
            .then_with(|| s(&b.rows[0]["time"]).cmp(s(&a.rows[0]["time"])))
            .then_with(|| b.rows.len().cmp(&a.rows.len()))
    });
    groups
}
fn summary(bins: &[usize; 4]) -> String {
    bins.iter()
        .enumerate()
        .filter(|(_, n)| **n > 0)
        .map(|(i, n)| format!("{} {n} {}", name(i), tr("counted")))
        .collect::<Vec<_>>()
        .join("   ")
}
fn part_color(t: Paint, i: usize) -> Color32 {
    if i == 3 { t.muted } else { t.accent(PARTS[i]) }
}
fn flow_button(ui: &mut Ui, app: &Studio, r: Rect, c: Color32, chosen: bool) -> Response {
    let rx = ui
        .allocate_rect(r, Sense::click())
        .on_hover_cursor(CursorIcon::PointingHand);
    let p = ui.painter();
    p.rect_filled(
        r,
        11,
        if chosen || rx.hovered() || rx.has_focus() {
            c.gamma_multiply(if app.t.dark { 0.16 } else { 0.095 })
        } else {
            app.t.base
        },
    );
    if chosen {
        p.rect_stroke(r, 11, Stroke::new(1.0_f32, c), StrokeKind::Inside);
    }
    rx
}
impl Board {
    fn atlas_reset(&mut self) {
        for k in ["sheet", "start", "event"] {
            self.form.set(k, "")
        }
        self.target.clear();
    }
    fn diagram(
        &mut self,
        app: &Studio,
        ui: &mut Ui,
        parts: &[usize],
        totals: [usize; 4],
        groups: &[Group<'_>],
        key: &str,
    ) {
        let t = app.t;
        let h = (groups.len() as f32 * 48.)
            .max(262.)
            .max(parts.len() as f32 * 66.);
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), h), Sense::hover());
        let lane_w = (r.width() * 0.32).min(144.);
        let event_w = (r.width() * 0.50).min(270.);
        let mut routes = Vec::new();
        let mut nodes = Vec::new();
        let mut list = groups.iter().collect::<Vec<_>>();
        list.sort_by(|a, b| a.center.total_cmp(&b.center));
        for (j, &i) in parts.iter().enumerate() {
            let c = part_color(t, i);
            let top = (h - parts.len() as f32 * 66.) / 2.;
            let pt = r.min + vec2(0., top + 66. * j as f32 + 7.);
            let tile = Rect::from_min_size(pt, vec2(lane_w, 53.));
            let links = list
                .iter()
                .enumerate()
                .filter(|(_, g)| g.bins[i] > 0)
                .collect::<Vec<_>>();
            for (m, (y, g)) in links.iter().enumerate() {
                let a =
                    tile.right_top() + vec2(0., 53. * (m + 1) as f32 / (links.len() + 1) as f32);
                let active = g.key == key;
                let rel = g.bins[..i].iter().filter(|n| **n > 0).count();
                let y1 = r.top()
                    + (h - list.len() as f32 * 48.) / 2.
                    + 48. * (*y as f32)
                    + 4.
                    + 40. * (rel + 1) as f32 / (g.lanes + 1) as f32;
                let b = pos2(r.right() - event_w, y1);
                let mid = (a.x + b.x) * 0.5;
                let line = epaint::CubicBezierShape::from_points_stroke(
                    [a, pos2(mid, a.y), pos2(mid, b.y), b],
                    false,
                    Color32::TRANSPARENT,
                    Stroke::new(
                        (2.6 + (g.bins[i] as f32).sqrt() * 2.4).min(13.),
                        c.gamma_multiply(if active { 0.85 } else { 0.22 }),
                    ),
                );
                routes.push((active, line));
            }
            nodes.push((i, tile, c));
        }
        routes.sort_by_key(|x| x.0);
        for (_, line) in routes {
            ui.painter().add(line);
        }
        for (i, tile, c) in nodes {
            let selected = self.mode == PARTS[i];
            let rx = flow_button(ui, app, tile, c, selected);
            let p = ui.painter();
            let shift = if lane_w > 112. {
                app.a
                    .icon(p, PARTS[i], tile.left_center() + vec2(21., 0.), 18., c);
                39.
            } else {
                11.
            };
            cut(
                p,
                tile.left_center() + vec2(shift, -10.),
                lane_w - shift - 2.,
                name(i),
                bold(14.),
                t.ink,
            );
            cut(
                p,
                tile.left_center() + vec2(shift, 11.),
                lane_w - shift - 2.,
                &format!("{} {}", totals[i], tr("counted")),
                regular(12.),
                c,
            );
            if rx.clicked() {
                self.mode = if selected {
                    String::new()
                } else {
                    PARTS[i].into()
                };
                self.atlas_reset()
            }
        }
        for (j, g) in list.iter().enumerate() {
            let y = r.top() + (h - list.len() as f32 * 48.) / 2. + 48. * j as f32 + 4.;
            let tile = Rect::from_min_size(pos2(r.right() - event_w, y), vec2(event_w, 40.));
            let rx = flow_button(ui, app, tile, t.pine, g.key == key).on_hover_text(format!(
                "{}\n{}",
                g.key,
                summary(&g.bins)
            ));
            let p = ui.painter();
            cut(
                p,
                tile.left_center() + vec2(13., 0.),
                event_w - 68.,
                g.key,
                regular(14.),
                t.ink,
            );
            txt(
                p,
                tile.right_center() - vec2(12., 0.),
                Align2::RIGHT_CENTER,
                &format!("{} {}", g.rows.len(), tr("counted")),
                regular(12.),
                t.muted,
            );
            if rx.clicked() {
                self.form.set("event", g.key);
                self.form.set("start", "0");
                self.target.clear();
            }
        }
    }
    fn rhythm(&mut self, app: &Studio, ui: &mut Ui, rows: &[&V]) -> Result<()> {
        let t = app.t;
        let end = s(&app.desk.state["at"])
            .parse::<NaiveDate>()
            .map_err(|_| "date")?;
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new(tr("activity")).font(bold(17.)));
            for (k, n) in [("days7", 7), ("days30", 30)] {
                if ui
                    .selectable_label(self.form.checked("long") == (n == 30), tr(k))
                    .clicked()
                {
                    self.form.toggle("long", n == 30);
                    if self
                        .filter
                        .parse::<NaiveDate>()
                        .is_ok_and(|d| end.signed_duration_since(d).num_days() >= n)
                    {
                        self.filter.clear();
                        self.atlas_reset()
                    }
                }
            }
        });
        let n = if self.form.checked("long") { 30 } else { 7 };
        let start = end.checked_sub_days(Days::new(n - 1)).unwrap_or(end);
        let mut bins = vec![[0usize; 4]; n as usize];
        for row in rows {
            if let Ok(day) = when(&row["time"]).parse::<NaiveDate>() {
                if let Some(a) = bins.get_mut(day.signed_duration_since(start).num_days() as usize)
                {
                    a[index(row)] += 1
                }
            }
        }
        let max = bins
            .iter()
            .map(|a| a.iter().sum::<usize>())
            .max()
            .unwrap_or(0)
            .max(1) as f32;
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 151.), Sense::hover());
        let width = r.width() / n as f32;
        let bw = (width * 0.55).min(35.);
        for (i, a) in bins.iter().enumerate() {
            let Some(d) = start.checked_add_days(Days::new(i as u64)) else {
                continue;
            };
            let day = d.to_string();
            let total = a.iter().sum::<usize>();
            let col =
                Rect::from_min_size(r.min + vec2(i as f32 * width, 0.), vec2(width, r.height()));
            let rx = ui
                .interact(col, ui.id().with(("rhythm", i)), Sense::click())
                .on_hover_cursor(CursorIcon::PointingHand)
                .on_hover_text(format!(
                    "{}   {} {}\n{}",
                    day,
                    total,
                    tr("counted"),
                    summary(a)
                ));
            let p = ui.painter();
            let selected = day == self.filter;
            if rx.hovered() || selected {
                p.rect_filled(col, 9, t.tint);
            }
            let mut base = col.center_bottom() - vec2(0., 30.);
            p.hline(col.x_range(), base.y, Stroke::new(1.0_f32, t.edge));
            for (j, &value) in a.iter().enumerate() {
                if value == 0 {
                    continue;
                }
                let h = 94. * value as f32 / max;
                p.rect_filled(
                    Rect::from_min_size(base - vec2(bw / 2., h), vec2(bw, h)),
                    3,
                    part_color(t, j),
                );
                base.y -= h;
            }
            if total > 0 && (width > 22. || rx.hovered() || selected) {
                txt(
                    p,
                    base - vec2(0., 11.),
                    Align2::CENTER_CENTER,
                    &total.to_string(),
                    bold(12.5),
                    t.pine,
                );
            }
            if width >= 48. || i % ((48. / width).ceil() as usize) == 0 {
                txt(
                    p,
                    col.center_bottom() - vec2(0., 12.),
                    Align2::CENTER_CENTER,
                    &d.format(if width >= 44. { "%m.%d" } else { "%d" })
                        .to_string(),
                    regular(12.),
                    t.muted,
                )
            }
            if rx.clicked() {
                self.filter = if selected { String::new() } else { day };
                self.mode.clear();
                self.atlas_reset();
                ui.scroll_to_rect(r, Some(Align::Max));
            }
        }
        Ok(())
    }
    pub(super) fn atlas(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        if self.date_strip(app, ui)? {
            return Ok(());
        }
        let mut ordered = app
            .desk
            .cards()
            .iter()
            .filter(|c| active(c))
            .collect::<Vec<_>>();
        ordered.sort_by(|a, b| s(&b["time"]).cmp(s(&a["time"])));
        if ordered.is_empty() {
            caption(ui, t, tr("noItems"));
            if app.can_write() && main_btn(ui, t, tr("new")).clicked() {
                app.go("new")
            }
            if ui.button(tr("plugin")).clicked() {
                self.jump("plugin", "")
            }
            return Ok(());
        }
        let parts = items(&app.desk.state["plugins"])
            .iter()
            .filter(|p| p["enabled"] == true)
            .map(|p| PARTS.iter().position(|k| p["id"] == *k).unwrap_or(3))
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect::<Vec<_>>();
        if !self.target.is_empty() && self.form.get("event").is_empty() {
            if let Some(r) = app.desk.card(&self.target) {
                self.form.set("event", s(&r["event"]))
            }
        }
        let base = ordered
            .iter()
            .copied()
            .filter(|r| self.filter.is_empty() || self.filter == when(&r["time"]))
            .collect::<Vec<_>>();
        let totals = count(&base);
        let groups = arrange(
            base.iter()
                .copied()
                .filter(|r| self.mode.is_empty() || self.mode == PARTS[index(r)]),
        );
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new(tr("flow")).font(bold(17.)));
            caption(
                ui,
                t,
                &format!(
                    "{} {}   ·   {} {}   {}",
                    groups.iter().map(|g| g.rows.len()).sum::<usize>(),
                    tr("counted"),
                    groups.len(),
                    tr("eventsCount"),
                    self.filter
                ),
            );
            if (!self.mode.is_empty() || !self.filter.is_empty())
                && ui.button(tr("clearFilters")).clicked()
            {
                self.filter.clear();
                self.mode.clear();
                self.atlas_reset();
            }
        });
        let mut sheet = groups
            .iter()
            .position(|g| g.key == self.form.get("event"))
            .map_or_else(|| self.form.offset("sheet", groups.len()), |i| i - i % 7);
        let shown = &groups[sheet..(sheet + 7).min(groups.len())];
        let current = shown
            .iter()
            .find(|g| g.key == self.form.get("event"))
            .or_else(|| shown.first());
        let key = current.map_or("", |g| g.key);
        let mut draw = |b: &mut Self, ui: &mut Ui| {
            b.diagram(app, ui, &parts, totals, shown, key);
            caption(ui, t, tr("flowHint"));
            if pager(ui, t, &mut sheet, 7, groups.len()) {
                b.atlas_reset();
                b.form.set("sheet", sheet.to_string());
            }
        };
        let detail = |b: &mut Self, ui: &mut Ui| {
            panel(ui, t, |ui| {
                let Some(g) = current else {
                    caption(ui, t, tr("noItems"));
                    return;
                };
                ui.label(RichText::new(g.key).font(song(21.)).color(t.ink));
                caption(ui, t, &summary(&g.bins));
                let mut start = g
                    .rows
                    .iter()
                    .position(|c| c["id"] == b.target)
                    .map_or_else(|| b.form.offset("start", g.rows.len()), |i| i - i % 6);
                for c in g.rows.iter().skip(start).take(6) {
                    if entry(ui, app, c, c["id"] == b.target).clicked() {
                        b.read(s(&c["id"]))
                    }
                }
                if pager(ui, t, &mut start, 6, g.rows.len()) {
                    b.form.set("start", start.to_string());
                    b.target.clear()
                }
                if ui.button(tr("openMap")).clicked() {
                    let row = g
                        .rows
                        .iter()
                        .find(|r| r["id"] == b.target)
                        .or_else(|| {
                            g.rows.iter().find(|r| {
                                !items(&r["paths"]).is_empty()
                                    || !items(&r["objections"]).is_empty()
                            })
                        })
                        .unwrap_or(&g.rows[0]);
                    b.jump("map", s(&row["id"]));
                }
            });
        };
        if ui.available_width() >= 750. {
            ui.columns(2, |cols| {
                draw(self, &mut cols[0]);
                detail(self, &mut cols[1]);
            });
        } else {
            draw(self, ui);
            detail(self, ui)
        }
        ui.add_space(10.);
        ui.separator();
        self.rhythm(app, ui, &ordered)?;
        ui.horizontal_wrapped(|ui| {
            if ui.button(tr("home")).clicked() {
                self.go = Some(Navigate::Section("home"))
            }
            for k in ["life", "network", "catalog"] {
                if accessible(k, &app.desk) && ui.button(tr(k)).clicked() {
                    if k == "catalog" {
                        let mut f = json!({});
                        if !self.filter.is_empty() {
                            f["since"] = self.filter.clone().into();
                            f["through"] = self.filter.clone().into();
                        }
                        if !self.mode.is_empty() {
                            f["include"]["part"] = json!([self.mode]);
                        }
                        if !self.form.get("event").is_empty() {
                            f["include"]["event"] = json!([self.form.get("event")]);
                        }
                        self.send(k, json!({"filters":f}));
                    } else {
                        self.jump(k, "")
                    }
                }
            }
        });
        Ok(())
    }
}
