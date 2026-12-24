//! 工作台共用的分层画布。布局仅接受已经筛选好的可见节点与有向边。
use super::*;
#[derive(Clone, Copy, Default)]
pub(super) struct Camera {
    zoom: f32,
    shift: Vec2,
    last_size: Vec2,
}
pub(super) struct Tile {
    pub key: String,
    pub top: String,
    pub name: String,
    pub bottom: String,
    pub color: Color32,
    pub small: bool,
    pub focused: bool,
    pub selected: bool,
    pub disabled: bool,
    pub rank: usize,
    pub order: usize,
    rect: Rect,
}
impl Tile {
    pub fn new(key: &str, name: &str, color: Color32) -> Self {
        Self {
            key: key.into(),
            top: String::new(),
            name: name.into(),
            bottom: String::new(),
            color,
            small: false,
            focused: false,
            selected: false,
            disabled: false,
            rank: 0,
            order: 0,
            rect: Rect::NOTHING,
        }
    }
    fn size(&self) -> Vec2 {
        if self.small {
            vec2(158., 69.)
        } else {
            vec2(218., 98.)
        }
    }
}
struct Edge {
    a: usize,
    b: usize,
    color: Color32,
    dash: bool,
}
#[derive(Default)]
pub(super) struct Graph {
    pub nodes: Vec<Tile>,
    edges: Vec<Edge>,
}
impl Graph {
    pub fn push(&mut self, node: Tile) -> usize {
        let i = self.nodes.len();
        self.nodes.push(node);
        i
    }
    pub fn link(&mut self, a: usize, b: usize, color: Color32, dash: bool) {
        self.edges.push(Edge { a, b, color, dash })
    }
    /// 功能名：按最长依赖分层。适用条件：含独立卡、条件组或循环的可见图。
    /// 子功能：完整保留回边，独立卡换行，不让反向链接递归。不适用条件：不据排序计算可信度。
    fn layout(&mut self) -> Vec2 {
        let mut left = vec![0; self.nodes.len()];
        let mut next = vec![vec![]; self.nodes.len()];
        for e in &self.edges {
            left[e.b] += 1;
            next[e.a].push(e.b)
        }
        let mut queue = (0..left.len())
            .filter(|i| left[*i] == 0)
            .collect::<std::collections::VecDeque<_>>();
        let mut isolated = vec![];
        for &i in &queue {
            if next[i].is_empty() && !self.nodes[i].focused {
                isolated.push(i)
            }
        }
        while let Some(i) = queue.pop_front() {
            for &j in &next[i] {
                self.nodes[j].rank = self.nodes[j].rank.max(self.nodes[i].rank + 1);
                left[j] -= 1;
                if left[j] == 0 {
                    queue.push_back(j)
                }
            }
        }
        let mut columns: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
        for (i, n) in self.nodes.iter_mut().enumerate() {
            if isolated.binary_search(&i).is_ok() {
                continue;
            }
            if left[i] > 0 && n.small {
                n.rank = n.rank.max(1)
            }
            columns.entry(n.rank).or_default().push(i)
        }
        let mut h = columns.values().map(Vec::len).max().unwrap_or(0) as f32 * 138.;
        let mut x = 0.;
        for col in columns.values_mut() {
            let width = col
                .iter()
                .map(|i| self.nodes[*i].size().x)
                .fold(0., f32::max);
            col.sort_by_key(|i| {
                let order = next[*i].iter().map(|j| self.nodes[*j].order).sum::<usize>();
                order * 1024 / next[*i].len().max(1)
            });
            for (n, &i) in col.iter().enumerate() {
                let center = pos2(x + width / 2., h * (n as f32 + 0.5) / col.len() as f32);
                self.nodes[i].rect = Rect::from_center_size(center, self.nodes[i].size());
            }
            x += width + 88.;
        }
        let mut w = (x - 88.).max(0.);
        if !isolated.is_empty() {
            let across = ((w / 244.).round() as usize).max(3);
            h += 38.;
            for (j, &i) in isolated.iter().enumerate() {
                let min = pos2((j % across) as f32 * 244., h + (j / across) as f32 * 125.);
                self.nodes[i].rect = Rect::from_min_size(min, self.nodes[i].size());
            }
            w = w.max(across.min(isolated.len()) as f32 * 244. - 26.);
            h += isolated.len().div_ceil(across) as f32 * 125. - 27.;
        }
        vec2(w.max(1.), h.max(1.))
    }
    pub fn show(&mut self, ui: &mut Ui, app: &Studio, cam: &mut Camera) -> Option<usize> {
        if self.nodes.is_empty() {
            return None;
        }
        let t = app.t;
        let size = self.layout();
        let h = (ui.ctx().content_rect().height() * 0.53).clamp(275., 590.);
        let (r, rx) =
            ui.allocate_exact_size(vec2(ui.available_width(), h), Sense::click_and_drag());
        let focus = self
            .nodes
            .iter()
            .find(|n| n.focused)
            .unwrap_or(&self.nodes[0])
            .rect
            .center();
        let fit = |cam: &mut Camera| {
            cam.zoom = ((r.width() - 38.) / size.x)
                .min((r.height() - 32.) / size.y)
                .clamp(0.055, 1.1);
            cam.shift = Vec2::ZERO;
            cam.last_size = r.size();
        };
        let center = |cam: &mut Camera| {
            cam.zoom = cam.zoom.max(0.94);
            cam.shift = (size * 0.5 - focus.to_vec2()) * cam.zoom;
        };
        if cam.zoom == 0. || cam.last_size != r.size() {
            fit(cam)
        }
        if rx.clicked() || rx.drag_started() {
            rx.request_focus()
        }
        if rx.dragged() {
            cam.shift += rx.drag_delta()
        }
        if rx.hovered() || rx.dragged() {
            let (delta, pinch, pos) = ui.input_mut(|i| {
                let d = i.smooth_scroll_delta.y;
                i.smooth_scroll_delta.y = 0.;
                (
                    d,
                    i.zoom_delta(),
                    i.pointer.hover_pos().unwrap_or(r.center()),
                )
            });
            cam.magnify((delta * 0.004).exp() * pinch, pos - r.center());
            ui.ctx().set_cursor_icon(if rx.dragged() {
                CursorIcon::Grabbing
            } else {
                CursorIcon::Grab
            });
        }
        if rx.has_focus() {
            ui.input_mut(|i| {
                for (key, d) in [
                    (Key::ArrowLeft, vec2(50., 0.)),
                    (Key::ArrowRight, vec2(-50., 0.)),
                    (Key::ArrowUp, vec2(0., 50.)),
                    (Key::ArrowDown, vec2(0., -50.)),
                ] {
                    if i.consume_key(Modifiers::NONE, key) {
                        cam.shift += d
                    }
                }
                if i.consume_key(Modifiers::NONE, Key::Num0) {
                    fit(cam)
                }
                if i.consume_key(Modifiers::NONE, Key::Home) {
                    center(cam)
                }
                if i.consume_key(Modifiers::NONE, Key::Plus)
                    || i.consume_key(Modifiers::NONE, Key::Equals)
                {
                    cam.magnify(1.2, Vec2::ZERO)
                }
                if i.consume_key(Modifiers::NONE, Key::Minus) {
                    cam.magnify(1. / 1.2, Vec2::ZERO)
                }
            });
        }
        let z = cam.zoom;
        let start = r.center() + cam.shift - size * 0.5 * z;
        let p = ui.painter_at(r);
        p.rect_filled(r, 14, t.base);
        p.rect_stroke(r, 14, Stroke::new(1.0_f32, t.edge), StrokeKind::Inside);
        let grid = (25. * z).clamp(16., 35.);
        let mut x = r.left() + (start.x - r.left()).rem_euclid(grid);
        while x < r.right() {
            let mut y = r.top() + (start.y - r.top()).rem_euclid(grid);
            while y < r.bottom() {
                p.circle_filled(pos2(x, y), 0.8, t.muted.gamma_multiply(0.15));
                y += grid
            }
            x += grid;
        }
        let screen =
            |n: &Tile| Rect::from_min_size(start + n.rect.min.to_vec2() * z, n.rect.size() * z);
        for e in &self.edges {
            let src = &self.nodes[e.a];
            let dst = &self.nodes[e.b];
            let a = screen(src).right_center();
            let b = screen(dst).left_center() - vec2(2. * z, 0.);
            let mut pts = vec![a];
            let mid = (a.x + b.x) * 0.5;
            let curve = |pts: &mut Vec<Pos2>, x: f32, end: Pos2| {
                let from = *pts.last().unwrap();
                let path = epaint::CubicBezierShape::from_points_stroke(
                    [from, pos2(x, from.y), pos2(x, end.y), end],
                    false,
                    Color32::TRANSPARENT,
                    Stroke::NONE,
                );
                pts.extend(path.flatten(Some(0.7)));
            };
            if dst.rank > src.rank + 1 {
                let lane = self.bypass(src, dst) * z + start.y;
                curve(&mut pts, a.x + 44. * z, pos2(a.x + 82. * z, lane));
                pts.push(pos2(b.x - 82. * z, lane));
                curve(&mut pts, b.x - 44. * z, b);
            } else if b.x > a.x {
                curve(&mut pts, mid, b);
            } else {
                curve(&mut pts, a.x + 55. * z, a - vec2(0., 63. * z));
                pts.push(pos2(b.x, a.y - 63. * z));
                curve(&mut pts, b.x - 55. * z, b);
            }
            let stroke = Stroke::new((2. * z).clamp(0.8, 3.), e.color.gamma_multiply(0.85));
            if e.dash {
                p.extend(Shape::dashed_line(&pts, stroke, 4., 6.))
            } else {
                p.add(Shape::line(pts, stroke));
            }
            p.add(Shape::convex_polygon(
                vec![b, b - vec2(9., -5.) * z, b - vec2(9., 5.) * z],
                e.color,
                Stroke::NONE,
            ));
        }
        let mut activated = None;
        for (i, node) in self.nodes.iter().enumerate() {
            let rect = screen(node);
            if !rect.intersects(p.clip_rect()) {
                continue;
            }
            let hovered = rx.hover_pos().is_some_and(|pos| rect.contains(pos));
            if hovered {
                if !node.disabled {
                    ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
                    if rx.clicked() {
                        activated = Some(i)
                    }
                }
                rx.clone()
                    .on_hover_text(format!("{}\n{}\n{}", node.top, node.name, node.bottom));
            }
            let c = node.color;
            let round = (11. * z).clamp(2., 22.) as u8;
            p.rect_filled(rect, round, t.paper);
            if node.focused || node.selected || hovered {
                p.rect_filled(
                    rect,
                    round,
                    c.gamma_multiply(if t.dark { 0.14 } else { 0.075 }),
                );
            }
            p.rect_stroke(
                rect,
                round,
                Stroke::new(
                    if node.focused || node.selected || hovered {
                        2.0_f32
                    } else {
                        1.0_f32
                    },
                    c.gamma_multiply(if node.focused || node.selected || hovered {
                        1.0
                    } else {
                        0.48
                    }),
                ),
                StrokeKind::Inside,
            );
            if z > 0.22 {
                let origin = rect.left_center() + vec2(13. * z, 0.);
                let w = rect.width() - 25. * z;
                if !node.small {
                    cut(
                        &p,
                        origin - vec2(0., 27. * z),
                        w,
                        &node.top,
                        regular(12.5 * z),
                        c,
                    );
                }
                cut(
                    &p,
                    origin - vec2(0., if node.small { 10. * z } else { 0. }),
                    w,
                    &node.name,
                    bold(if node.small { 14. * z } else { 15. * z }),
                    if node.disabled { t.muted } else { t.ink },
                );
                cut(
                    &p,
                    origin + vec2(0., if node.small { 13. * z } else { 26. * z }),
                    w,
                    &node.bottom,
                    regular(12.5 * z),
                    t.muted,
                );
            }
        }
        ui.horizontal_wrapped(|ui| {
            if ui.button("−").on_hover_text(tr("shrink")).clicked() {
                cam.magnify(1. / 1.2, Vec2::ZERO)
            }
            caption(ui, t, &format!("{:.0}%", 100. * z));
            if ui.button("＋").on_hover_text(tr("enlarge")).clicked() {
                cam.magnify(1.2, Vec2::ZERO)
            }
            if ui.button(tr("fit")).clicked() {
                fit(cam)
            }
            if ui.button(tr("center")).clicked() {
                center(cam)
            }
            caption(ui, t, tr("canvasHelp"));
        });
        activated
    }
    fn bypass(&self, a: &Tile, b: &Tile) -> f32 {
        let y = a.rect.center().y;
        let mut blocks = self
            .nodes
            .iter()
            .filter(|n| n.rank > a.rank && n.rank < b.rank)
            .map(|n| n.rect.expand(13.))
            .collect::<Vec<_>>();
        blocks.sort_by(|a, b| a.top().total_cmp(&b.top()));
        let mut top = f32::NEG_INFINITY;
        let mut bottom = top;
        for block in blocks {
            if block.top() >= bottom {
                if block.top() >= y {
                    break;
                }
                top = block.top();
            }
            bottom = bottom.max(block.bottom());
        }
        if y >= bottom {
            y
        } else if y - top < bottom - y {
            top
        } else {
            bottom
        }
    }
}
impl Camera {
    fn magnify(&mut self, factor: f32, anchor: Vec2) {
        let zoom = (self.zoom * factor).clamp(0.05, 3.);
        self.shift = anchor - (anchor - self.shift) * (zoom / self.zoom);
        self.zoom = zoom;
    }
}
