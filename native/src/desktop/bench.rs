//! 松笺工作台。旧页只留下返回位置，查询和表单按会话、时点与版本隔离。
use super::*;
use crate::workspace::area;
use lingshu_native::{canonical, check};
use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
    sync::Arc,
};
use uuid::Uuid;
mod assets;
mod atlas;
mod canvas;
mod catalog;
mod usage;
use catalog::{Directory, cat};
use usage::term;
mod daily;
mod episodes;
mod events;
mod evolution;
mod handover;
mod inspect;
mod life;
mod map;
mod notebook;
mod people;
mod planner;
mod preferences;
mod skills;
mod working;
use canvas::{Camera, Graph, Tile};
const GROUPS: [(&str, [(&str, &str); 6]); 3] = [
    (
        "shelves",
        [
            ("atlas", "atlas"),
            ("catalog", "search"),
            ("notebook", "notebook"),
            ("heat", "heat"),
            ("map", "map"),
            ("recall", "message"),
        ],
    ),
    (
        "plans",
        [
            ("planner", "planner"),
            ("working", "working"),
            ("events", "events"),
            ("episodes", "episodes"),
            ("network", "network"),
            ("life", "life"),
        ],
    ),
    (
        "reviews",
        [
            ("evolution", "evolution"),
            ("skills", "skills"),
            ("handover", "handover"),
            ("reading", "paper"),
            ("traceTool", "target"),
            ("plugin", "plugin"),
        ],
    ),
];
fn tools() -> impl Iterator<Item = (&'static str, &'static str)> {
    GROUPS.into_iter().flat_map(|(_, group)| group)
}
pub(super) fn lookup(id: &str) -> Option<&'static str> {
    if id == "home" {
        Some("home")
    } else if id == "hub" {
        Some("hub")
    } else {
        tools().find(|(k, _)| *k == id).map(|(k, _)| k)
    }
}
fn icon(id: &str) -> &'static str {
    if id == "home" {
        "home"
    } else {
        tools().find(|(k, _)| *k == id).map_or("atlas", |(_, i)| i)
    }
}
fn accessible(id: &str, desk: &Reader) -> bool {
    let state = &desk.state;
    match id {
        "notebook" | "planner" | "working" | "events" | "episodes" | "network" | "life" => {
            state[id] == true
        }
        _ => true,
    }
}
fn dated(id: &str) -> bool {
    matches!(
        id,
        "planner"
            | "working"
            | "events"
            | "episodes"
            | "notebook"
            | "heat"
            | "recall"
            | "evolution"
    )
}
pub(crate) fn items(v: &V) -> &[V] {
    v.as_array().map_or(&[], Vec::as_slice)
}
fn id() -> String {
    Uuid::new_v4().simple().to_string()
}
fn active(c: &V) -> bool {
    c["state"] == "live" && c["archived"] == false
}
pub(crate) fn main_btn(ui: &mut Ui, t: Paint, title: &str) -> Response {
    ui.add(
        Button::new(RichText::new(title).color(t.paper).font(bold(14.)))
            .fill(t.pine)
            .stroke(Stroke::NONE)
            .min_size(vec2(66., 34.))
            .corner_radius(10),
    )
}
fn caption(ui: &mut Ui, t: Paint, msg: &str) {
    ui.label(RichText::new(msg).size(13.).color(t.muted));
}
fn heading(ui: &mut Ui, t: Paint, text: &str) {
    ui.add_space(10.);
    ui.label(RichText::new(text).font(bold(17.)).color(t.ink));
    ui.add_space(3.);
}
fn label_or<'a>(group: &str, k: &'a str) -> &'a str {
    let text = label(group, k);
    if text.is_empty() { k } else { text }
}
pub(crate) fn field(ui: &mut Ui, k: &str, f: &mut String, hint: &str) -> Response {
    ui.add(
        TextEdit::singleline(f)
            .id_salt(k)
            .hint_text(hint)
            .desired_width(f32::INFINITY)
            .margin(Margin::symmetric(10, 8)),
    )
}
fn panel(ui: &mut Ui, t: Paint, paint: impl FnOnce(&mut Ui)) {
    Frame::new()
        .fill(t.tint.gamma_multiply(if t.dark { 0.55 } else { 0.4 }))
        .stroke(Stroke::new(1.0_f32, t.edge))
        .corner_radius(13)
        .inner_margin(16)
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.with_layout(Layout::top_down(Align::Min), paint);
        });
}
fn stamp_key(d: &Reader) -> V {
    json!([
        d.state["config"],
        d.state["head"],
        d.state["at"],
        d.state["known"],
        d.state["paused"]
    ])
}
#[derive(Default)]
struct Fields {
    text: HashMap<String, String>,
    typed: BTreeSet<String>,
    checks: BTreeSet<String>,
    selected: Vec<String>,
}
impl Fields {
    fn get(&self, k: &str) -> &str {
        self.text.get(k).map_or("", String::as_str)
    }
    fn val(&mut self, k: &str) -> &mut String {
        self.text.entry(k.to_owned()).or_default()
    }
    fn set(&mut self, k: &str, value: impl Into<String>) {
        self.text.insert(k.into(), value.into());
    }
    fn checked(&self, k: &str) -> bool {
        self.checks.contains(k)
    }
    fn toggle(&mut self, k: &str, on: bool) {
        if on {
            self.checks.insert(k.into());
        } else {
            self.checks.remove(k);
        }
    }
}
pub(super) enum Navigate {
    Back,
    Open(&'static str, String),
    Close,
    Section(&'static str),
    Read(String),
    Refresh,
}
pub(super) enum Leave {
    Move(Navigate),
    Command(String),
    Exit,
    Edit,
}
pub(super) struct Board {
    pub(super) page: &'static str,
    target: String,
    scope: V,
    trail: Vec<Board>,
    cache: HashMap<String, Arc<V>>,
    go: Option<Navigate>,
    filter: String,
    mode: String,
    limit: usize,
    form: Fields,
    output: V,
    error: Option<&'static str>,
    generation: usize,
    camera: Camera,
    incoming: V,
    outgoing: V,
    identity: Option<crate::filing::Identity>,
    directory: Option<Box<Directory>>,
}
impl Board {
    pub(super) fn for_record(page: &'static str, d: &Reader) -> Self {
        let mut b = Self::open(page, d);
        b.target = d.id().into();
        b.incoming = json!({"id":d.id(),"subject":d.detail_subject,"candidate":d.detail_candidate});
        b
    }
    pub(super) fn valid(&self, d: &Reader) -> bool {
        self.scope == stamp_key(d)
    }
    /// 功能名：识别未提交的工作台编辑。适用条件：用户主动打开人物、经历或知识条目编辑器。
    /// 子功能：统一判断关闭、跳转与刷新。不适用条件：筛选条件和选中项不触发放弃确认。
    pub(super) fn editing(&self) -> bool {
        match self.page {
            "network" | "life" => !self.mode.is_empty(),
            "evolution" => self.form.checked("editing"),
            _ => false,
        }
    }

    /// 功能名：回收并发更新前的手输文字。适用条件：权限和时点相同，只有账本版本发生变化。
    /// 子功能：仅保留编辑过的文本，不携带旧证据、标识与确认信息。不适用条件：暂停或配置变化时清空。
    pub(super) fn recovery(&self, d: &Reader) -> Option<String> {
        let mut current = stamp_key(d);
        current[1] = self.scope[1].clone();
        if !self.editing() || current != self.scope || d.state["paused"] != false || d.historical()
        {
            return None;
        }
        let text = self
            .form
            .typed
            .iter()
            .map(|k| self.form.get(k))
            .filter(|v| !v.trim().is_empty())
            .collect::<Vec<_>>()
            .join("\n\n");
        (!text.is_empty()).then_some(text)
    }
    pub(super) fn back(&mut self) {
        self.go = Some(Navigate::Back)
    }
    pub(super) fn hub(d: &Reader) -> Self {
        Self::open("hub", d)
    }
    pub(super) fn open(page: &'static str, d: &Reader) -> Self {
        Self {
            page,
            target: String::new(),
            scope: stamp_key(d),
            trail: vec![],
            cache: HashMap::new(),
            go: None,
            filter: String::new(),
            mode: String::new(),
            limit: 60,
            form: Default::default(),
            output: V::Null,
            error: None,
            generation: (Uuid::new_v4().as_u128() as usize) >> 1,
            camera: Camera::default(),
            incoming: V::Null,
            outgoing: V::Null,
            identity: None,
            directory: None,
        }
    }
    fn jump(&mut self, page: &'static str, k: impl Into<String>) {
        self.go = Some(Navigate::Open(page, k.into()))
    }
    fn send(&mut self, page: &'static str, v: V) {
        self.outgoing = v;
        self.jump(page, "");
    }
    pub(super) fn with_input(page: &'static str, d: &Reader, input: V) -> Self {
        let mut b = Board::open(page, d);
        b.incoming = input;
        b
    }
    fn read(&mut self, k: &str) {
        self.go = Some(Navigate::Read(k.to_owned()))
    }
    fn request(&mut self, desk: &Reader, query: V) -> Result<Arc<V>> {
        check(stamp_key(desk) == self.scope, "stale_settings")?;
        let key = canonical(&query);
        if let Some(result) = self.cache.get(&key) {
            let valid = match result["refresh"]
                .as_str()
                .or_else(|| result["next_expiry"].as_str())
                .and_then(|v| lingshu_native::instant(v).ok())
            {
                Some(at) => desk.shared.lock().map_err(|_| "unavailable")?.time() < at,
                None => true,
            };
            if valid {
                return Ok(result.clone());
            }
            self.cache.clear();
        }
        let result = Arc::new(desk.request(query)?);
        if self.cache.len() >= 24 {
            self.cache.clear()
        }
        self.cache.insert(key, result.clone());
        Ok(result)
    }
    fn work(&mut self, desk: &Reader, input: V) -> Result<Arc<V>> {
        self.request(desk, json!({"op":"work","input":input}))
    }
    fn reset(&mut self, desk: &Reader) {
        self.cache.clear();
        if let Some(search) = &mut self.directory {
            search.clear_result()
        }
        self.output = V::Null;
        self.scope = stamp_key(desk);
        self.error = None;
        self.generation += 1;
    }
    fn post(&mut self, app: &mut Studio, query: V) -> Result<V> {
        check(self.scope == stamp_key(&app.desk), "stale_settings")?;
        let out = app.desk.request(query)?;
        app.desk.reload()?;
        self.reset(&app.desk);
        app.say(tr("saved"));
        Ok(out)
    }
    fn commit(&mut self, app: &mut Studio, mut input: V) -> Result<V> {
        check(app.can_write(), "historical")?;
        input["token"] = id().into();
        self.post(app, json!({"op":"work","input":input}))
    }
    fn example(&mut self, app: &mut Studio, op: &str) -> Result<()> {
        let mut q = json!({"op":op,"token":id()});
        if op == "event_example" {
            q["phase"] = app.desk.state["event_example"].clone()
        }
        self.post(app, q)?;
        self.form = Fields::default();
        Ok(())
    }
    fn tool_available(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<bool> {
        let valid = accessible(self.page, &app.desk);
        if valid && (!dated(self.page) || !app.desk.historical()) {
            return Ok(true);
        }
        ui.add_space(22.);
        ui.label(tr(if valid {
            "historicalTools"
        } else {
            "unavailable"
        }));
        if valid {
            if ui.button(tr("current")).clicked() {
                app.desk.view_date("", false)?;
                self.reset(&app.desk)
            }
        } else if ui.button(tr("plugin")).clicked() {
            self.jump("plugin", "")
        }
        Ok(false)
    }
    fn dispatch(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        if !self.tool_available(app, ui)? {
            return Ok(());
        }
        match self.page {
            "hub" => self.gallery(app, ui),
            "atlas" => self.atlas(app, ui),
            "map" => self.map(app, ui),
            "home" => self.daily(app, ui),
            "catalog" => self.catalog(app, ui),
            "heat" => self.heat(app, ui),
            "traceTool" => self.inspect(app, ui),
            "reading" => self.reading(app, ui),
            "recall" | "plugin" => self.settings(app, ui),
            "planner" => self.planner(app, ui),
            "working" => self.working(app, ui),
            "handover" => self.handover(app, ui),
            "notebook" => self.notebook(app, ui),
            "episodes" => self.episodes(app, ui),
            "events" => self.events(app, ui),
            "network" => self.people(app, ui),
            "life" => self.life(app, ui),
            "skills" => self.skills(app, ui),
            "evolution" => self.evolution(app, ui),
            _ => Err("request"),
        }
    }
    fn page_header(&mut self, app: &Studio, ui: &mut Ui, r: Rect) {
        let t = app.t;
        let hub = self.page == "hub";
        let mut origin = r.left_center() + vec2(4., 0.);
        if !hub {
            if app.icon_btn(ui, "left", "back", origin + vec2(14., 0.), false) {
                self.go = Some(Navigate::Back)
            }
            origin.x += 42.;
        }
        let p = ui.painter();
        let heading = if hub { tr("workbench") } else { tr(self.page) };
        if !hub {
            app.a
                .icon(p, icon(self.page), origin + vec2(9., 0.), 20., t.pine);
            origin.x += 29.;
        }
        txt(p, origin, Align2::LEFT_CENTER, heading, bold(23.), t.ink);
        let close = r.right_center() - vec2(14., 0.);
        if r.width() > 650. {
            let sub = if hub {
                format!(
                    "{}  ·  {}",
                    if app.desk.state["demo"] == true {
                        tr("practice")
                    } else {
                        tr("local")
                    },
                    s(&app.desk.state["at"]).replace('-', " . ")
                )
            } else {
                tr(&format!("{}Hint", self.page)).to_owned()
            };
            let shift = p.layout_no_wrap(heading.into(), bold(23.), t.ink).size().x + 17.;
            cut(
                p,
                origin + vec2(shift, 0.),
                close.x - origin.x - shift - 90.,
                &sub,
                regular(13.),
                t.muted,
            )
        }
        if app.icon_btn(ui, "close", "readerBack", close, false) {
            self.go = Some(Navigate::Close)
        }
        if app.icon_btn(ui, "refresh", "refresh", close - vec2(40., 0.), false) {
            self.go = Some(Navigate::Refresh)
        }
        if !hub && app.icon_btn(ui, "atlas", "hub", close - vec2(80., 0.), false) {
            self.jump("hub", "")
        }
    }
    fn show(&mut self, app: &mut Studio, ui: &mut Ui, r: Rect) {
        let t = app.t;
        let pad = if r.width() < 690. { 18. } else { 32. };
        let body = r.shrink2(vec2(pad, 0.));
        let header = Rect::from_min_size(body.min, vec2(body.width(), 74.));
        t.panel(ui.painter(), r, 17, self.page != "hub");
        self.page_header(app, ui, header);
        ui.painter().hline(
            body.x_range(),
            header.bottom(),
            Stroke::new(1.0_f32, t.edge),
        );
        let main = Rect::from_min_max(
            header.left_bottom() + vec2(0., 2.),
            body.right_bottom() - vec2(0., 12.),
        );
        area(ui, "tool-body", main, |ui| {
            let scroll = ScrollArea::vertical()
                .id_salt(("tool-page", self.page, self.generation))
                .auto_shrink([false, false]);
            scroll.show(ui, |ui| {
                ui.set_width(main.width() - 4.);
                ui.add_space(18.);
                let result = ui
                    .push_id((self.page, self.generation), |ui| self.dispatch(app, ui))
                    .inner;
                if let Err(e) = result {
                    self.error = Some(e)
                }
                if let Some(code) = self.error {
                    ui.add_space(10.);
                    panel(ui, t, |ui| {
                        let message = tool_error(code);
                        ui.label(if message.is_empty() {
                            format!("{} · {code}", tr("error"))
                        } else {
                            message.into()
                        });
                        ui.horizontal(|ui| {
                            if ui.button(tr("reloadTools")).clicked() {
                                self.go = Some(Navigate::Refresh)
                            }
                            if ui.button(tr("cancel")).clicked() {
                                self.error = None
                            }
                        });
                    });
                }
                ui.add_space(20.);
            });
        })
    }
    fn gallery(&mut self, app: &Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let wide = ui.available_width() >= 846.;
        let h = if wide { 112. } else { 98. };
        let (band, _) = ui.allocate_exact_size(vec2(ui.available_width(), h), Sense::hover());
        let p = ui.painter();
        let clip = p.with_clip_rect(ui.clip_rect().intersect(band));
        app.a.banner(&clip, band, t, 14);
        let bounds =
            Rect::from_center_size(band.center(), vec2((band.width() - 44.).min(478.), 43.));
        t.panel(p, bounds, 20, false);
        app.a.icon(
            p,
            "search",
            bounds.left_center() + vec2(23., 0.),
            17.,
            t.ink,
        );
        let mut edit = bounds.shrink2(vec2(14., 6.));
        edit.min.x = bounds.min.x + 41.;
        ui.place(
            edit,
            TextEdit::singleline(&mut self.filter)
                .hint_text(tr("filterTools"))
                .font(regular(15.))
                .frame(false)
                .vertical_align(Align::Center),
        );
        ui.add_space(12.);
        let search = self.filter.trim().to_lowercase();
        let columns = if wide {
            3
        } else if ui.available_width() >= 575. {
            2
        } else {
            1
        };
        let mut count = 0;
        let groups = GROUPS
            .into_iter()
            .filter_map(|(name, list)| {
                let visible = list
                    .into_iter()
                    .filter(|(k, _)| {
                        [tr(k), tr(&format!("{k}Hint")), tr(name)]
                            .iter()
                            .any(|s| s.to_lowercase().contains(&search))
                    })
                    .collect::<Vec<_>>();
                if visible.is_empty() {
                    None
                } else {
                    Some((name, visible))
                }
            })
            .collect::<Vec<_>>();
        for row in groups.chunks(columns) {
            ui.columns(columns, |cols| {
                for (ui, (group, list)) in cols.iter_mut().zip(row) {
                    let group_color = match *group {
                        "plans" => "contacts",
                        "reviews" => "library",
                        _ => "diary",
                    };
                    heading(ui, t, tr(group));
                    let c = t.accent(group_color);
                    for (k, glyph) in list {
                        count += 1;
                        let (rect, rx) = ui.allocate_exact_size(
                            vec2(ui.available_width() - 5., 68.),
                            Sense::click(),
                        );
                        let rx = rx.on_hover_cursor(CursorIcon::PointingHand);
                        let p = ui.painter();
                        if rx.hovered() || rx.has_focus() {
                            p.rect_filled(rect, 13, t.tint);
                        }
                        let origin = rect.left_center() + vec2(10., 0.);
                        let tile = Rect::from_center_size(origin + vec2(20., 0.), Vec2::splat(39.));
                        p.rect_filled(
                            tile,
                            12,
                            c.gamma_multiply(if t.dark { 0.18 } else { 0.095 }),
                        );
                        app.a.icon(p, glyph, tile.center(), 20., c);
                        let pos = origin + vec2(54., -11.);
                        cut(p, pos, rect.width() - 90., tr(k), bold(15.5), t.ink);
                        cut(
                            p,
                            pos + vec2(0., 24.),
                            rect.width() - 90.,
                            tr(&format!("{k}Hint")),
                            regular(12.6),
                            t.muted,
                        );
                        let icon = if !accessible(k, &app.desk) {
                            "lock"
                        } else if dated(k) && app.desk.historical() {
                            "clock"
                        } else {
                            "right"
                        };
                        app.a
                            .icon(p, icon, rect.right_center() - vec2(13., 0.), 15., t.muted);
                        if rx.clicked() {
                            self.jump(k, "")
                        }
                    }
                }
            });
        }
        if count == 0 {
            caption(ui, t, tr("noTools"))
        }
        Ok(())
    }
}
impl Studio {
    /// 功能名：按确认结果退出编辑。适用条件：用户已明确放弃本次编辑。
    /// 子功能：清除临时版本和预览，再执行原先请求的导航。不适用条件：不保存、回放或改写用户输入。
    pub(super) fn discard_edit(&mut self, next: Leave) {
        let Some(b) = self.bench.as_mut().filter(|b| b.editing()) else {
            return;
        };
        if b.page == "evolution" {
            let event = b.form.get("event").to_owned();
            b.form = Fields::default();
            b.form.set("event", event);
            b.output = V::Null;
            b.generation += 1;
        } else {
            b.end_person_edit();
        }
        match next {
            Leave::Move(action) => b.go = Some(action),
            Leave::Command(id) => self.go(&id),
            Leave::Exit => self.ctx.send_viewport_cmd(ViewportCommand::Close),
            Leave::Edit => (),
        }
    }

    pub(super) fn bench_ui(&mut self, ui: &mut Ui, r: Rect) {
        let Some(mut b) = self.bench.take() else {
            return;
        };
        if b.scope != stamp_key(&self.desk) {
            b = Board::open(b.page, &self.desk);
        }
        b.show(self, ui, r);
        if b.editing()
            && let Some(next) = b.go.take()
        {
            self.dialog = Dialog::Discard(Leave::Move(next));
        }
        match b.go.take() {
            Some(Navigate::Close) => return,
            Some(Navigate::Section(k)) => {
                self.go(k);
                return;
            }
            Some(Navigate::Read(k)) => {
                if let Some(search) = b.directory.as_ref() {
                    let subject = search.result["subject"].as_str();
                    let ticket = search.ticket_for(&k);
                    let result = self.desk.select_as(&k, subject, ticket);
                    self.desk.detail_candidate = search.result["flags"][&k]["use"] == "candidate";
                    if result.is_ok()
                        && ticket.is_some()
                        && let Err(e) = self.desk.signal("open")
                    {
                        self.say(usage::warning_text(e));
                    }
                    self.done(result);
                    self.small_index = false;
                } else {
                    self.read(&k);
                }
                if self.desk.id() == k {
                    if let (Some(a), Some(z)) =
                        (b.outgoing["start"].as_u64(), b.outgoing["end"].as_u64())
                    {
                        let mut excerpt = Excerpt::new(&self.desk, a as usize..z as usize);
                        excerpt.jump = true;
                        self.selection = Some(excerpt);
                        b.outgoing = V::Null;
                    }
                    self.return_to = Some(b)
                }
                return;
            }
            Some(Navigate::Refresh) => {
                let result = self.desk.reload();
                if result.is_ok() {
                    b.reset(&self.desk)
                } else {
                    self.done(result);
                    return;
                }
            }
            Some(Navigate::Open(k, target)) => {
                let mut next = Board::with_input(k, &self.desk, b.outgoing.take());
                if k != "hub" {
                    next.trail = std::mem::take(&mut b.trail);
                    if b.page != k {
                        if next.trail.len() >= 6 {
                            next.trail.remove(0);
                        }
                        b.cache.clear();
                        next.trail.push(b)
                    }
                }
                next.target = target;
                b = next
            }
            Some(Navigate::Back) => {
                let mut next = b
                    .trail
                    .pop()
                    .filter(|x| x.valid(&self.desk))
                    .unwrap_or_else(|| Board::hub(&self.desk));
                next.trail = b.trail;
                b = next
            }
            None => (),
        }
        self.bench = Some(b)
    }
}

fn title(c: &V) -> &str {
    c["title"]
        .as_str()
        .filter(|x| !x.is_empty())
        .unwrap_or_else(|| s(&c["id"]))
}
fn when(v: &V) -> &str {
    let text = s(v);
    text.get(..10).unwrap_or(text)
}
fn datetime(v: &V) -> String {
    let text = s(v);
    text.get(..16).unwrap_or(text).replace('T', " ")
}
fn kind<'a>(d: &'a Reader, c: &'a V) -> &'a str {
    let k = s(&c["kind"]);
    items(&d.state["plugins"])
        .iter()
        .find(|p| p["id"] == c["part"])
        .and_then(|p| p["labels"].get(k))
        .and_then(V::as_str)
        .unwrap_or_else(|| label_or("labels", k))
}
fn warning(c: &V) -> &'static str {
    if c["archived"] == true {
        tr("archived")
    } else if c["state"] != "live" {
        label("statuses", s(&c["state"]))
    } else if c["origin"] == "inferred" {
        tr("inferredReview")
    } else if c["origin"] == "imagined" {
        label("origins", "imagined")
    } else if c["belief"] == "conflict" || c["belief"] == "refuted" {
        label("statuses", s(&c["belief"]))
    } else if c["use"] != "ready" {
        tr("reviewCount")
    } else if c["readable"] == false {
        tr("blockedRead")
    } else {
        ""
    }
}
fn entry(ui: &mut Ui, app: &Studio, c: &V, chosen: bool) -> Response {
    let (r, rx) = ui.allocate_exact_size(vec2(ui.available_width(), 57.), Sense::click());
    let rx = rx.on_hover_cursor(CursorIcon::PointingHand);
    if ui.is_rect_visible(r) {
        let p = ui.painter();
        let t = app.t;
        if rx.hovered() || chosen || rx.has_focus() {
            p.rect_filled(r, 10, t.tint);
        }
        let c0 = r.left_center() + vec2(19., 0.);
        let part = s(&c["part"]);
        app.a.icon(p, part, c0, 17., t.accent(part));
        let w = r.width() - 68.;
        cut(p, c0 + vec2(19., -11.), w, title(c), bold(14.5), t.ink);
        let info = [
            datetime(&c["time"]),
            kind(&app.desk, c).to_owned(),
            warning(c).to_owned(),
        ]
        .into_iter()
        .filter(|v| !v.is_empty())
        .collect::<Vec<_>>()
        .join("  ·  ");
        cut(p, c0 + vec2(19., 11.), w, &info, regular(12.5), t.muted);
        app.a
            .icon(p, "right", r.right_center() - vec2(14., 0.), 14., t.muted);
    }
    rx.on_hover_text(title(c))
}
fn pager(ui: &mut Ui, t: Paint, offset: &mut usize, chunk: usize, len: usize) -> bool {
    if len <= chunk {
        *offset = 0;
        return false;
    }
    let base = *offset;
    ui.horizontal(|ui| {
        if ui
            .add_enabled(base > 0, Button::new(tr("previousPage")))
            .clicked()
        {
            *offset = base.saturating_sub(chunk)
        }
        caption(
            ui,
            t,
            &format!("{}–{} / {}", base + 1, (base + chunk).min(len), len),
        );
        if ui
            .add_enabled(base + chunk < len, Button::new(tr("nextPage")))
            .clicked()
        {
            *offset = base + chunk
        }
    });
    base != *offset
}
impl Fields {
    fn offset(&self, k: &str, n: usize) -> usize {
        self.get(k).parse().ok().filter(|i| *i < n).unwrap_or(0)
    }
}
impl Board {
    fn note(&mut self, ui: &mut Ui, app: &Studio, k: &str) {
        if let Some(c) = app.desk.card(k) {
            if entry(ui, app, c, false).clicked() {
                self.read(k)
            }
        } else if !k.is_empty() {
            caption(ui, app.t, k)
        }
    }
    fn refs(&mut self, ui: &mut Ui, app: &Studio, ids: &V) {
        for k in items(ids).iter().filter_map(V::as_str) {
            self.note(ui, app, k)
        }
    }
}

fn toggle(items: &mut Vec<String>, key: &str) {
    if let Some(i) = items.iter().position(|v| v == key) {
        items.remove(i);
    } else {
        items.push(key.into())
    }
}
pub(crate) fn choose(
    ui: &mut Ui,
    key: &str,
    chosen: &mut String,
    options: &[(&str, &str)],
    empty: &str,
) -> bool {
    let width = (ui.available_width() - 8.).clamp(100., 370.);
    let title = options
        .iter()
        .find(|(k, _)| *k == chosen)
        .map_or(empty, |(_, name)| *name);
    let mut changed = false;
    ComboBox::from_id_salt(key)
        .selected_text(title)
        .width(width)
        .truncate()
        .height(310.)
        .show_ui(ui, |ui| {
            ui.set_max_width(width);
            for &(k, text) in options {
                if ui
                    .selectable_label(chosen == k, text)
                    .on_hover_text(text)
                    .clicked()
                {
                    *chosen = k.to_owned();
                    changed = true
                }
            }
        });
    changed
}
pub(crate) fn choose_record(
    ui: &mut Ui,
    field_id: &str,
    chosen: &mut String,
    rows: &[&V],
    allow_none: bool,
) -> bool {
    let width = (ui.available_width() - 6.).clamp(130., 348.);
    let text = rows
        .iter()
        .find(|c| c["id"] == *chosen)
        .map_or(tr("pickCard"), |c| title(c));
    let mut changed = false;
    ComboBox::from_id_salt(field_id)
        .width(width)
        .selected_text(text)
        .truncate()
        .height(375.)
        .show_ui(ui, |ui| {
            ui.set_max_width(width);
            let id = ui.id().with("search");
            let mut query = ui.data(|d| d.get_temp::<String>(id)).unwrap_or_default();
            if rows.len() > 8 {
                field(ui, "lookup", &mut query, tr("pickMatch"));
            }
            let q = query.to_lowercase();
            if allow_none
                && ui
                    .selectable_label(chosen.is_empty(), tr("reset"))
                    .clicked()
            {
                chosen.clear();
                changed = true
            }
            for r in rows {
                let k = s(&r["id"]);
                let text = format!("{} · {} · {}", title(r), s(&r["event"]), k);
                if !q.is_empty() && !text.to_lowercase().contains(&q) {
                    continue;
                }
                if ui.selectable_label(k == chosen, text).clicked() {
                    *chosen = k.into();
                    changed = true
                }
            }
            if changed {
                query.clear()
            }
            ui.data_mut(|d| d.insert_temp(id, query));
        });
    changed
}

impl Fields {
    fn integer(&mut self, ui: &mut Ui, k: &str, label: &str, default: u64, max: u64) -> bool {
        let mut n = self.get(k).parse().unwrap_or(default);
        ui.label(label);
        let changed = ui.add(DragValue::new(&mut n).range(0..=max)).changed();
        self.set(k, n.to_string());
        changed
    }
    fn count(&self, k: &str) -> u64 {
        self.get(k).parse().unwrap_or_default()
    }
    fn check(&mut self, ui: &mut Ui, k: &str, text: &str) -> bool {
        let mut on = self.checked(k);
        let changed = ui.checkbox(&mut on, text).changed();
        if changed {
            self.toggle(k, on)
        }
        changed
    }
    fn input(&mut self, ui: &mut Ui, key: &str, msg: &str, hint: &str) -> Response {
        let response = ui
            .horizontal(|ui| {
                ui.add_sized([110., 29.], Label::new(msg));
                field(ui, key, self.val(key), hint)
            })
            .inner;
        if response.changed() {
            self.typed.insert(key.to_owned());
        }
        response
    }
    fn memo(&mut self, ui: &mut Ui, k: &str, hint: &str, lines: usize) -> Response {
        let response = ui.add(
            TextEdit::multiline(self.val(k))
                .id_salt(k)
                .hint_text(hint)
                .desired_width(f32::INFINITY)
                .desired_rows(lines)
                .margin(Margin::symmetric(11, 9)),
        );
        if response.changed() {
            self.typed.insert(k.to_owned());
        }
        response
    }
}
fn many_records(
    ui: &mut Ui,
    d: &Reader,
    key: &str,
    selected: &mut Vec<String>,
    rows: &[&V],
    min: usize,
    max: usize,
) -> bool {
    let mut remove = None;
    for (i, k) in selected.iter().enumerate() {
        ui.horizontal_wrapped(|ui| {
            ui.label(format!(
                "{}   {}",
                i + 1,
                d.card(k).map_or(k.as_str(), title)
            ));
            if selected.len() > min && ui.small_button(cat("remove")).clicked() {
                remove = Some(i)
            }
        });
    }
    let mut changed = false;
    if let Some(i) = remove {
        selected.remove(i);
        changed = true
    }
    if selected.len() < max {
        let rest = rows
            .iter()
            .copied()
            .filter(|c| !selected.iter().any(|k| c["id"] == *k))
            .collect::<Vec<_>>();
        if !rest.is_empty() {
            let mut key_id = String::new();
            if choose_record(ui, key, &mut key_id, &rest, false) {
                selected.push(key_id);
                changed = true
            }
        }
    }
    changed
}
fn record_text(ui: &mut Ui, t: Paint, text: &str, size: f32) {
    let mut job = text::LayoutJob::simple(text.to_owned(), song(size), t.ink, ui.available_width());
    for section in &mut job.sections {
        section.format.line_height = Some(size * 1.7)
    }
    ui.add(Label::new(job).wrap().selectable(true));
}
fn language(group: &str, k: &str) -> &'static str {
    s(&DATA["desktop"]["trustLabels"][group][k])
}
pub(crate) fn trust_text(group: &str, k: &str) -> &'static str {
    let found = language(group, k);
    if found.is_empty() {
        label("statuses", k)
    } else {
        found
    }
}

fn words(page: &str, group: &str, k: &str) -> &'static str {
    s(&DATA[page][group][k])
}
fn tool_error(code: &str) -> &'static str {
    for (p, k) in [
        ("job", "errors"),
        ("episode", "messages"),
        ("eventTree", "errors"),
        ("checklist", "warnings"),
    ] {
        if let Some(msg) = DATA[p][k][code].as_str() {
            return msg;
        }
    }
    let msg = label("errors", code);
    if msg.is_empty() { tr(code) } else { msg }
}
fn member(set: &V, k: &str) -> bool {
    items(set).iter().any(|v| v == k)
}
fn by_id<'a>(rows: &'a V, key: &str) -> Option<&'a V> {
    items(rows).iter().find(|v| v["id"] == key)
}
fn tags(ui: &mut Ui, mode: &mut String, pairs: &[(&str, &str)]) -> bool {
    let mut changed = false;
    ui.horizontal_wrapped(|ui| {
        for &(k, v) in pairs {
            if ui
                .selectable_label(*mode == k, RichText::new(v).font(bold(14.)))
                .clicked()
                && *mode != k
            {
                *mode = k.into();
                changed = true
            }
        }
    });
    changed
}
impl Fields {
    fn optional(&self, k: &str) -> V {
        match self.get(k).trim() {
            "" => V::Null,
            v => json!(v),
        }
    }
    fn load(&mut self, data: &V, keys: &[&str]) {
        for &k in keys {
            self.set(k, s(&data[k]));
        }
    }
    fn options(&mut self, ui: &mut Ui, k: &str, opts: &[(&str, &str)], hint: &str) -> bool {
        choose(ui, k, self.val(k), opts, hint)
    }
    fn sample(&mut self, ui: &mut Ui, t: Paint, k: &str, caption_key: &str) -> Result<()> {
        ui.label(tr(caption_key));
        caption(ui, t, tr("sampleHelp"));
        if ui.button(tr("pickSample")).clicked()
            && let Some(p) = rfd::FileDialog::new()
                .set_title(tr(caption_key))
                .pick_file()
        {
            self.set(k, "");
            self.set(k, lingshu_native::sample_file(&p)?);
        }
        if !self.get(k).is_empty() {
            ui.add(Label::new(self.get(k)).wrap().selectable(true));
        }
        Ok(())
    }
    fn batch<'a, T>(&mut self, ui: &mut Ui, t: Paint, k: &str, rows: &'a [T], n: usize) -> &'a [T] {
        let mut start = self.offset(k, rows.len());
        if pager(ui, t, &mut start, n, rows.len()) {
            self.set(k, start.to_string())
        }
        &rows[start..(start + n).min(rows.len())]
    }
    fn unique(
        &mut self,
        ui: &mut Ui,
        k: &str,
        values: impl IntoIterator<Item = impl AsRef<str>>,
        any: &str,
    ) -> bool {
        let opts = values
            .into_iter()
            .filter(|v| !v.as_ref().is_empty())
            .map(|v| v.as_ref().to_string())
            .collect::<BTreeSet<_>>();
        let opts = std::iter::once(("", any))
            .chain(opts.iter().map(|v| (v.as_str(), v.as_str())))
            .collect::<Vec<_>>();
        self.options(ui, k, &opts, any)
    }
}
impl Board {
    fn switch_mode(&mut self, name: &str) {
        self.mode = name.into();
        self.error = None;
        self.generation += 1
    }
    fn confirm_input(&mut self, q: &V, warning: &str) -> bool {
        if warning.is_empty() || self.output["confirm"] == *q {
            self.output = V::Null;
            true
        } else {
            self.output = json!({"confirm":q,"warning":warning});
            false
        }
    }
    fn confirm_hint(&self, ui: &mut Ui, t: Paint) {
        if let Some(msg) = self.output["warning"].as_str() {
            ui.colored_label(
                t.accent("contacts"),
                format!("{}  {}", msg, tr("confirmAgain")),
            );
        }
    }
}

impl Fields {
    fn list_load(&mut self, k: &str, rows: &V, keys: &[&str]) {
        self.set(k, items(rows).len().to_string());
        for (i, row) in items(rows).iter().enumerate() {
            for key in keys {
                self.set(&format!("{k}-{i}-{key}"), s(&row[*key]))
            }
        }
    }
    fn line_value(&self, k: &str, i: usize, name: &str) -> &str {
        self.get(&format!("{k}-{i}-{name}"))
    }
    fn list_values(&self, k: &str, names: &[&str]) -> Vec<V> {
        (0..self.count(k) as usize)
            .map(|i| {
                let mut value = json!({});
                for key in names {
                    value[*key] = json!(self.line_value(k, i, key).trim())
                }
                value
            })
            .collect()
    }
    fn line_add(&mut self, k: &str, names: &[&str], initial: &str) {
        let index = self.count(k);
        for (i, name) in names.iter().enumerate() {
            self.set(
                &format!("{k}-{index}-{name}"),
                if i == 0 { initial } else { "" },
            )
        }
        self.set(k, (index + 1).to_string())
    }
    fn line_remove(&mut self, k: &str, names: &[&str], index: usize) {
        let n = self.count(k) as usize;
        if index >= n {
            return;
        }
        for i in index..n - 1 {
            for key in names {
                self.set(
                    &format!("{k}-{i}-{key}"),
                    self.line_value(k, i + 1, key).to_string(),
                )
            }
        }
        self.set(k, (n - 1).to_string())
    }
}
fn json_preview(ui: &mut Ui, app: &mut Studio, k: &str, v: &V) {
    let text = serde_json::to_string_pretty(v).unwrap_or_default();
    if main_btn(ui, app.t, tr(k)).clicked() {
        ui.ctx().copy_text(text.clone());
        app.say(tr("clipboard"))
    }
    ScrollArea::vertical()
        .id_salt(k)
        .max_height(389.)
        .show(ui, |ui| {
            ui.add(
                Label::new(RichText::new(&text).monospace().size(13.5))
                    .wrap()
                    .selectable(true),
            );
        });
}

impl Board {
    pub(super) fn after_draft(&mut self, d: &Reader) {
        self.reset(d);
        match self.page {
            "notebook" => {
                if let Some(sid) = d.detail["filing"]["session"]["id"].as_str() {
                    self.set_book(sid);
                    self.mode = "log".into();
                }
            }
            "episodes" if d.detail["card"]["kind"] == "trial" => {
                self.form = Fields::default();
                self.target = d.id().into();
                self.mode.clear();
                self.incoming = json!({"created":true})
            }
            _ => (),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tests::{frame, press};
    fn app() -> (Context, Studio) {
        let ctx = Context::default();
        let app = Studio::new(
            &ctx,
            false,
            false,
            Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap(),
        );
        (ctx, app)
    }
    #[test]
    fn return_to_canvas_and_pause() {
        let (ctx, mut a) = app();
        let size = vec2(1340., 810.);
        a.go("map");
        for _ in 0..3 {
            frame(&mut a, &ctx, vec![], size)
        }
        let before = a.bench.as_ref().unwrap().generation;
        press(&mut a, &ctx, pos2(575., 273.), size);
        assert_eq!(a.desk.id(), "readback");
        assert!(a.bench.is_none());
        assert_eq!(a.return_to.as_ref().unwrap().target, "delivery");
        for _ in 0..2 {
            frame(&mut a, &ctx, vec![], size)
        }
        press(&mut a, &ctx, pos2(281., 47.), size);
        assert_eq!(a.bench.as_ref().unwrap().generation, before);
        let parts = items(&a.desk.state["plugins"])
            .iter()
            .map(|p| &p["id"])
            .collect::<Vec<_>>();
        a.desk
            .request(json!({"op":"configure","enabled":parts,"paused":true}))
            .unwrap();
        frame(&mut a, &ctx, vec![], size);
        assert!(
            a.desk.detail.is_null()
                && a.bench.is_none()
                && a.return_to.is_none()
                && a.desk.cards().is_empty()
        );
    }
    #[test]
    fn gallery_and_atlas() {
        let (ctx, mut a) = app();
        let size = vec2(1340., 810.);
        for _ in 0..2 {
            frame(&mut a, &ctx, vec![], size)
        }
        press(&mut a, &ctx, pos2(81., 171.), size);
        assert_eq!(a.bench.as_ref().unwrap().page, "hub");
        frame(&mut a, &ctx, vec![], size);
        press(&mut a, &ctx, pos2(379., 295.), size);
        assert_eq!(a.bench.as_ref().unwrap().page, "atlas");
        frame(&mut a, &ctx, vec![], size);
        press(&mut a, &ctx, pos2(337., 280.), size);
        assert_eq!(a.bench.as_ref().unwrap().mode, "diary");
        a.bench.as_mut().unwrap().back();
        frame(&mut a, &ctx, vec![], size);
        assert_eq!(a.bench.as_ref().unwrap().page, "hub");
    }
    fn render_tool(ctx: &Context, a: &mut Studio, b: Board) -> Board {
        a.bench = Some(b);
        for size in [vec2(1280., 820.), vec2(531., 561.)] {
            for _ in 0..2 {
                frame(a, ctx, vec![], size)
            }
            let page = a.bench.as_ref().unwrap();
            assert_eq!(
                page.error, None,
                "{} {} {}",
                page.page, page.mode, page.target
            );
        }
        a.bench.take().unwrap()
    }
    #[test]
    fn plan_with_independent_measurement() {
        let (ctx, mut a) = app();
        let mut b = Board::open("planner", &a.desk);
        b.example(&mut a, "planner_example").unwrap();
        for m in ["month", "agenda", "matrix", "tree", "handoff"] {
            b.mode = m.into();
            b = render_tool(&ctx, &mut a, b);
        }
        b.target = "book-proof".into();
        b = render_tool(&ctx, &mut a, b);
        let x = b.work(&a.desk, json!({"action":"planner"})).unwrap();
        let row = items(&x["items"])
            .iter()
            .find(|n| n["id"] == b.target)
            .unwrap();
        assert_eq!(b.form.plan_save(row).unwrap()["settings"], row["settings"]);
        b.form.set("reviewer", "松风");
        b.form.set("source", "scan-fresh");
        b.form.set("actual", "12");
        b.form.set("actual-unit", "件");
        b.commit(&mut a, b.form.assess_plan(row).unwrap()).unwrap();
        let x = b.work(&a.desk, json!({"action":"planner"})).unwrap();
        let row = items(&x["items"])
            .iter()
            .find(|n| n["id"] == b.target)
            .unwrap();
        assert_eq!(row["assessment"], "matched");
        assert_eq!(b.form.plan_save(row).unwrap()["settings"], row["settings"]);
        b.form.set("day", "2026-12-27");
        b.commit(&mut a, b.form.plan_save(row).unwrap()).unwrap();
        let x = b.work(&a.desk, json!({"action":"planner"})).unwrap();
        let row = items(&x["items"])
            .iter()
            .find(|n| n["id"] == b.target)
            .unwrap();
        assert_eq!(row["assessment"], "awaiting");
        b.commit(
            &mut a,
            json!({"action":"clear_plan","target":"book-proof","previous":row["version"]}),
        )
        .unwrap();
        assert!(a.desk.card("book-proof").is_some())
    }
    #[test]
    fn local_work_lifecycle() {
        let (ctx, mut a) = app();
        let mut b = Board::open("working", &a.desk);
        b.example(&mut a, "planner_example").unwrap();
        b.target = "book-proof".into();
        b = render_tool(&ctx, &mut a, b);
        let mut x = b.work_data(&a.desk).unwrap();
        assert_eq!(x["detail"]["task"]["id"], "book-proof");
        b.start_brief(&x, true);
        b = render_tool(&ctx, &mut a, b);
        b.commit(&mut a, b.form.pin_brief(&x)).unwrap();
        x = b.work_data(&a.desk).unwrap();
        assert_eq!(x["detail"]["status"], "ready");
        b.commit(&mut a,json!({"action":"dispatch_work","event":x["event"],"pin":x["pin"],"previous":null,"person":x["detail"]["brief"]["candidates"][0]["name"],"minutes":25})).unwrap();
        x = b.work_data(&a.desk).unwrap();
        let job = &x["detail"]["jobs"][0];
        let order = b
            .work(
                &a.desk,
                json!({"action":"read_order","event":x["event"],"job":job["id"]}),
            )
            .unwrap();
        assert_eq!(order["action_authorized"], false);
        b.form.set("delivery", "submitted");
        b.form.set("summary", "现场已复点");
        b.form.set("returned-source", "stamp-42");
        b.commit(&mut a, b.form.job_return(&x, job)).unwrap();
        x = b.work_data(&a.desk).unwrap();
        let job = &x["detail"]["jobs"][0];
        assert_eq!(job["status"], "submitted");
        b.form.set("reviewer", "复核乙");
        b.form.set("source", "review-041");
        b.form.set("actual-unit", "件");
        b.form.set("actual", "12");
        let y = b.work(&a.desk, json!({"action":"planner"})).unwrap();
        let row = by_id(&y["items"], "book-proof").unwrap();
        b.commit(&mut a, b.form.job_review(&x, job, row).unwrap())
            .unwrap();
        b.mode = "jobs".into();
        b = render_tool(&ctx, &mut a, b);
        x = b.work_data(&a.desk).unwrap();
        assert_eq!(x["detail"]["jobs"][0]["assessment"], "matched");
    }
    #[test]
    fn confirm_sheet_and_packet() {
        let (ctx, mut a) = app();
        let mut b = Board::open("handover", &a.desk);
        b = render_tool(&ctx, &mut a, b);
        let q = b.form.bundle_query();
        let result = b.request(&a.desk, q.clone()).unwrap();
        let packet = b.handoff_packet(&a.desk, &q, &result, 4096).unwrap();
        assert_eq!(packet["status"], "ready");
        assert_eq!(
            b.handoff_packet(&a.desk, &q, &result, 1).unwrap()["status"],
            "budget"
        );
        b.mode = "sheet".into();
        b = render_tool(&ctx, &mut a, b);
        b.form.set("name", "周报清单");
        b.form.set("sheet-0-kind", "rule");
        b.form
            .set("sheet-0-title", title(a.desk.card("rule").unwrap()));
        let x = b.check_sheet(&a.desk).unwrap();
        assert_eq!(x["packet"]["results"][0]["status"], "confirm_rule");
        assert_eq!(x["candidates"][0], "rule");
        b.form.set("sheet-0-pin", "rule");
        let y = b.check_sheet(&a.desk).unwrap();
        assert_eq!(y["packet"]["status"], "complete");
        let out = b.commit(&mut a, b.form.sheet_save()).unwrap();
        let k = s(&out["ids"][0]);
        assert!(!k.is_empty());
        b.load_sheet(&a.desk, k).unwrap();
        b = render_tool(&ctx, &mut a, b);
        assert_eq!(b.form.get("sheet-0-pin"), "rule");
        assert_eq!(b.form.sheet_save()["previous"], k);
        b.commit(
            &mut a,
            json!({"action":"retire_checklist","event":b.form.get("topic"),"id":k}),
        )
        .unwrap();
        assert_eq!(
            b.work(
                &a.desk,
                json!({"action":"checklists","event":b.form.get("topic")})
            )
            .unwrap()["sheets"],
            json!([])
        );
    }
    #[test]
    fn notebook_clip_position_and_handoff() {
        let (ctx, mut a) = app();
        let quote = s(&a.desk.detail["body"])
            .chars()
            .skip(1)
            .take(3)
            .collect::<String>();
        a.selection = Some(Excerpt::new(&a.desk, 1..4));
        a.go("clip");
        let mut b = a.bench.take().unwrap();
        b = render_tool(&ctx, &mut a, b);
        let sid = json!({"id":"test-n","name":"交接台账"});
        let q = b.form.note_input("clip", &sid).unwrap();
        assert_eq!(q["start"], 1);
        assert_eq!(q["quote"], quote);
        b.note_apply(&mut a, q).unwrap();
        b.set_book("test-n");
        b = render_tool(&ctx, &mut a, b);
        let x = b.note_data(&a.desk).unwrap();
        assert_eq!(x["entries"][0]["quote"], quote);
        let k = &x["entries"][0]["id"];
        b.form.selected = vec![s(k).into()];
        b.mode = "preview".into();
        b = render_tool(&ctx, &mut a, b);
        let r = a.desk.request(b.form.resume_query(&x)).unwrap();
        assert_eq!(r["included"], json!([k]));
        assert!(s(&r["markdown"]).contains(&quote));
        b.note_apply(
            &mut a,
            json!({"action":"mark","session":"test-n","target":"delivery"}),
        )
        .unwrap();
        let x = b.note_data(&a.desk).unwrap();
        assert_eq!(x["timeline"]["position"], "delivery");
        b.note_apply(&mut a, json!({"action":"unmark","session":"test-n"}))
            .unwrap();
        b.note_apply(&mut a, json!({"action":"forget","id":k}))
            .unwrap();
        assert_eq!(b.note_data(&a.desk).unwrap()["total"], 0);
        assert!(a.desk.card("delivery").is_some());
    }
    #[test]
    fn participant_scoped_episode() {
        let (ctx, mut a) = app();
        let mut b = Board::open("episodes", &a.desk);
        let receipt = b
            .post(&mut a, json!({"op":"episode_example","token":id()}))
            .unwrap();
        b.form.set("event", s(&receipt["event"]));
        b.form.toggle("started", true);
        b.episode_edit("", &receipt["links"]);
        b = render_tool(&ctx, &mut a, b);
        let q = b.form.episode_save();
        assert_eq!(q["links"], receipt["links"]);
        let saved = b.commit(&mut a, q).unwrap();
        b.select_episode(s(&saved["ids"][0]));
        b = render_tool(&ctx, &mut a, b);
        b.form
            .set("participant", s(&receipt["links"]["repeat"]["person"]));
        let packet = b.episode_packet(&a.desk).unwrap();
        assert_eq!(packet["questions"]["answers"]["可自述复测"], true);
        assert_eq!(packet["questions"]["answers"]["可自述初测"], false);
        assert_eq!(packet["questions"]["answers"]["允许外部行动"], false);
        assert!(packet["trial"].get("inputs").is_none());
        b.form.toggle("inputs", true);
        let packet = b.episode_packet(&a.desk).unwrap();
        assert!(packet["trial"].get("inputs").is_some());
        b.form.toggle("questions", true);
        b = render_tool(&ctx, &mut a, b);
        assert!(
            b.episode_packet(&a.desk).unwrap()["trial"]
                .get("inputs")
                .is_none()
        );
        b.commit(
            &mut a,
            json!({"action":"retire_episode","event":receipt["event"],"id":b.target}),
        )
        .unwrap();
        assert!(a.desk.card("gauge-result").is_some());
    }
    /// 功能名：验证事件原件、问题过滤和日历确认。适用条件：出行示例由当前持有人加载。
    /// 子功能：改期前后分别核验指纹、替换和历史禁写。不适用条件：不访问个人日历。
    #[test]
    fn event_review() {
        let (ctx, mut a) = app();
        let mut b = Board::open("events", &a.desk);
        b.example(&mut a, "event_example").unwrap();
        b.target = "outing-meet".into();
        b = render_tool(&ctx, &mut a, b);
        let root = json!({"action":"event_tree","event":"周末看展","message_id":"outing-meet"});
        let tree = b.work(&a.desk, root.clone()).unwrap();
        assert_eq!(tree["appointment"]["operation"], "add");
        assert_eq!(items(&tree["links"]).len(), 2);
        let confirm = |tree: &V| {
            json!({"action":"confirm_event","message_id":"outing-meet","event":"周末看展","max_bytes":262144,
             "replace_id":tree["appointment"]["replace_id"],"fingerprint":tree["appointment"]["fingerprint"]})
        };
        b.form.set("question", "门票买了吗？");
        b = render_tool(&ctx, &mut a, b);
        assert!(b.cache.values().any(|p| p["status"] == "ok"
            && p["appointment"].get("fingerprint").is_none()
            && !items(&p["branches"]).is_empty()));
        let first = confirm(&tree);
        b.commit(&mut a, first.clone()).unwrap();
        b.example(&mut a, "event_example").unwrap();
        assert!(b.commit(&mut a, first).is_err());
        let changed = b.work(&a.desk, root.clone()).unwrap();
        assert_eq!(changed["appointment"]["operation"], "change");
        b.commit(&mut a, confirm(&changed)).unwrap();
        b.example(&mut a, "event_example").unwrap();
        let cancelled = b.work(&a.desk, root).unwrap();
        assert_eq!(cancelled["appointment"]["operation"], "close");
        a.desk.view_date("2026-12-23", true).unwrap();
        assert_eq!(b.commit(&mut a, confirm(&cancelled)), Err("historical"));
    }

    /// 功能名：核对两个人物页面的共享名录。适用条件：新建隔离练习会话。
    /// 子功能：创建两人、登记关系、核对路径及旧版拒绝，历史允许查阅但不写入。不适用条件：不使用真实联系人。
    #[test]
    fn network_and_life() {
        let (ctx, mut a) = app();
        let mut b = Board::open("network", &a.desk);
        let person = |name: &str| json!({"action":"save_person","name":name});
        let left = b.commit(&mut a, person("甲方测试")).unwrap()["ids"][0].clone();
        let right = b.commit(&mut a, person("乙方测试")).unwrap()["ids"][0].clone();
        let q = json!({"action":"save_relation","left":left,"right":right,"matter":"验收","label":"同行","symmetric":true,"evidence":[],"observation":"两人一同出行"});
        let saved = b.commit(&mut a, q.clone()).unwrap();
        b.target = s(&left).into();
        b.form.set("matter", "验收");
        b.form.set("destination", s(&right));
        b = render_tool(&ctx, &mut a, b);
        assert!(b.cache.values().any(|v| v["graph"]["status"] == "found"
            && v["graph"]["edges"][0]["edition"] == saved["ids"][0]));
        let mut edit = q.clone();
        edit["previous"] = saved["ids"][0].clone();
        edit["label"] = "同行修订".into();
        b.commit(&mut a, edit.clone()).unwrap();
        assert!(b.commit(&mut a, edit).is_err());
        let mut life = Board::open("life", &a.desk);
        life.target = s(&left).into();
        life.commit(&mut a,json!({"action":"record_experience","title":"首次联调","matter":"验收","occurred":"2026-12-23T12:00:00+08:00","origin":"observed","body":"两人完成合成样本联调。","topic":"协作","participants":[{"person":left,"role":"复核人"},{"person":right,"role":"记录人"}]})).unwrap();
        life = render_tool(&ctx, &mut a, life);
        assert!(life.cache.values().any(|v| {
            items(&v["rows"])
                .iter()
                .any(|r| r["topic"] == "协作" && r["peer_count"] == 1)
        }));
        a.desk.view_date("2026-12-23", true).unwrap();
        for page in ["network", "life"] {
            let history = Board::open(page, &a.desk);
            let mut history = render_tool(&ctx, &mut a, history);
            assert!(history.cache.values().any(|v| v["people"].is_array()));
            assert_eq!(
                history.commit(&mut a, person("不得写入")),
                Err("historical")
            );
        }
    }

    /// 功能名：核对候选条件、历史只读与演化分支。适用条件：内置练习。
    /// 子功能：核对用户条件、逐项展开演化视图，检查时点限制。不适用条件：不代为执行清单。
    #[test]
    fn skill_and_evolution() {
        let (ctx, mut a) = app();
        let b = Board::open("skills", &a.desk);
        let mut b = render_tool(&ctx, &mut a, b);
        let skill = items(&a.desk.state["skills"])
            .iter()
            .find(|r| r["status"] == "candidate")
            .unwrap()
            .clone();
        let mut q =
            json!({"op":"skill","name":skill["name"],"version":skill["version"],"values":{}});
        assert_eq!(b.request(&a.desk, q.clone()).unwrap()["status"], "unknown");
        for k in items(&skill["conditions"]) {
            q["values"][s(k)] = true.into();
        }
        assert_eq!(
            b.request(&a.desk, q.clone()).unwrap()["status"],
            "conditions_met"
        );
        for mode in ["change", "trace", "collect", "page", "assets", "attention"] {
            let mut board = Board::open("evolution", &a.desk);
            board.mode = mode.into();
            board.target = "readback".into();
            let board = render_tool(&ctx, &mut a, board);
            if matches!(mode, "page" | "assets" | "attention") {
                assert!(!board.cache.is_empty(), "{mode}");
            }
        }
        a.desk.view_date("2026-12-23", true).unwrap();
        let mut past = Board::open("skills", &a.desk);
        assert_eq!(past.request(&a.desk, q), Err("historical"));
        let evolution = Board::open("evolution", &a.desk);
        assert!(render_tool(&ctx, &mut a, evolution).cache.is_empty());
    }

    /// 功能名：逐页检查松笺工作台。适用条件：固定练习会话与两种窗口。
    /// 子功能：枚举注册表，确保每页可独立分发。不适用条件：不代替真实交互验收。
    /// 功能名：核对未提交编辑的保护。适用条件：移动页面或浏览器同步。
    /// 子功能：取消切换后保留编辑，遇到旧版仅保留本人输入，暂停时清除。不适用条件：不自动重放写入。
    #[test]
    fn guard_unsubmitted_edits() {
        let (ctx, mut a) = app();
        let size = vec2(540., 530.);
        let mut b = Board::open("network", &a.desk);
        b.begin_person_edit("person", "", &json!({"caption":"原来的说明"}));
        b.form.set("name", "我的草稿");
        b.form.typed.insert("name".into());
        b.back();
        a.bench = Some(b);
        frame(&mut a, &ctx, vec![], size);
        assert_eq!(a.bench.as_ref().unwrap().page, "network");
        assert!(!matches!(a.dialog, Dialog::None));
        a.dialog = Dialog::None;
        a.go("workbench");
        assert_eq!(a.bench.as_ref().unwrap().form.get("name"), "我的草稿");
        a.dialog = Dialog::None;
        a.desk.request(json!({"op":"work","input":{"action":"save_person","name":"来自浏览器","token":id()}})).unwrap();
        frame(&mut a, &ctx, vec![], size);
        assert!(a.bench.is_none());
        assert!(matches!(&a.dialog, Dialog::Recovery(s) if s == "我的草稿"));
        let plugins = items(&a.desk.state["plugins"])
            .iter()
            .map(|p| &p["id"])
            .collect::<Vec<_>>();
        a.desk
            .request(json!({"op":"configure","enabled":plugins,"paused":true}))
            .unwrap();
        frame(&mut a, &ctx, vec![], size);
        assert!(matches!(a.dialog, Dialog::None));
    }

    /// 功能名：验证跨页原件回跳和失效人物的选择。适用条件：隔离练习与两名同名人物。
    /// 子功能：无法定位原人物时要求重新选择，确认丢弃后才切换检索。不适用条件：不猜测应读哪名联系人。
    #[test]
    fn choose_again_after_navigation() {
        let (ctx, mut a) = app();
        let mut b = Board::open("network", &a.desk);
        let q = json!({"action":"save_person","name":"同名示例"});
        let first = b.commit(&mut a, q.clone()).unwrap()["ids"][0].clone();
        b.commit(&mut a, q).unwrap();
        b.target = "不在本次视图".into();
        b = render_tool(&ctx, &mut a, b);
        assert!(b.target.is_empty());
        b.target = s(&first).into();
        b.read("delivery");
        a.bench = Some(b);
        let size = vec2(1340., 810.);
        frame(&mut a, &ctx, vec![], size);
        assert_eq!(a.desk.id(), "delivery");
        a.go("resume-tool");
        let page = a.bench.as_mut().unwrap();
        assert_eq!(page.target, s(&first));
        page.begin_person_edit("person", s(&first), &V::Null);
        a.go("focus-search");
        let Dialog::Discard(next) = std::mem::take(&mut a.dialog) else {
            panic!("应先确认放弃编辑")
        };
        a.discard_edit(next);
        assert!(a.bench.is_none() && a.focus);
    }

    #[test]
    fn smoke_pages() {
        let (ctx, mut a) = app();
        for grade in ["unknown", "routine", "useful", "high", "critical"] {
            assert!(!term("grades", grade).is_empty(), "{grade}");
        }
        for (dark, glass) in [(false, false), (false, true), (true, false), (true, true)] {
            a.t = Paint::new(dark, glass);
            a.t.apply(&ctx);
            for k in ["hub", "home"].into_iter().chain(tools().map(|(k, _)| k)) {
                a.bench = Some(Board::open(k, &a.desk));
                for size in [vec2(1340., 810.), vec2(540., 530.)] {
                    for _ in 0..2 {
                        frame(&mut a, &ctx, vec![], size)
                    }
                    assert_eq!(a.bench.as_ref().unwrap().error, None, "{k}");
                }
            }
        }
    }
}
