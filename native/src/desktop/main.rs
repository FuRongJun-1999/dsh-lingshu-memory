#![windows_subsystem = "windows"]
mod bench;
mod dialogs;
mod draft;
mod filing;
mod theme;
mod workspace;
use dialogs::Dialog;
use draft::Draft;
use eframe::egui::*;
use lingshu_native::reader::Appearance;
use lingshu_native::{Journal, Result, Session, reader::Reader, server::Server};
use serde_json::{Value as V, json};
use std::time::{Duration, Instant};
use theme::*;
struct Excerpt {
    id: String,
    head: V,
    range: std::ops::Range<usize>,
    jump: bool,
}
impl Excerpt {
    fn new(d: &Reader, range: std::ops::Range<usize>) -> Self {
        Self {
            id: d.id().to_string(),
            head: d.state["head"].clone(),
            range,
            jump: false,
        }
    }
    fn matches(&self, d: &Reader) -> bool {
        self.id == d.id() && self.head == d.state["head"] && !self.range.is_empty()
    }
}
struct Studio {
    selection: Option<Excerpt>,
    ctx: Context,
    desk: Reader,
    bench: Option<bench::Board>,
    return_to: Option<bench::Board>,
    last_check: Instant,
    web: Option<Server>,
    a: Art,
    t: Paint,
    dialog: Dialog,
    notice: Option<(String, Instant)>,
    focus: bool,
    font: f32,
    date: String,
    as_known: bool,
    settings: Option<std::path::PathBuf>,
    small_index: bool,
    scroll_selected: bool,
}
impl Studio {
    fn new(ctx: &Context, dark: bool, glass: bool, desk: Reader) -> Self {
        fonts(ctx);
        let t = Paint::new(dark, glass);
        t.apply(ctx);
        Self {
            ctx: ctx.clone(),
            selection: None,
            desk,
            bench: None,
            return_to: None,
            last_check: Instant::now(),
            web: None,
            a: Art::load(ctx),
            t,
            dialog: Dialog::None,
            notice: None,
            focus: false,
            font: 19.,
            date: String::new(),
            as_known: false,
            settings: None,
            small_index: false,
            scroll_selected: true,
        }
    }
    fn save_style(&mut self) {
        if self.settings.as_ref().is_some_and(|p| {
            Appearance::new(self.t.dark, self.t.glass, self.font)
                .save(p)
                .is_err()
        }) {
            self.say(tr("preferenceFailed"))
        }
    }
    fn say(&mut self, msg: impl Into<String>) {
        self.notice = Some((msg.into(), Instant::now()))
    }
    fn done(&mut self, res: Result<()>) {
        if let Err(e) = res {
            let m = label("errors", e);
            self.say(if m.is_empty() {
                format!("{} · {e}", tr("error"))
            } else {
                m.to_owned()
            })
        } else {
            self.scroll_selected = true
        }
    }
    fn action(&mut self, id: &str) -> Result<()> {
        if matches!(
            id,
            "reader"
                | "home"
                | "workbench"
                | "map"
                | "diary"
                | "library"
                | "contacts"
                | "pin"
                | "pause"
        ) {
            self.return_to = None
        }
        match id {
            "clip" | "resume-session" => {
                let d = &self.desk;
                let mut input = json!({"session":d.detail["filing"]["session"]["id"]});
                if id == "clip" {
                    let body = s(&d.detail["body"]);
                    let chars = body.chars().count();
                    let range = self
                        .selection
                        .as_ref()
                        .filter(|m| m.matches(d))
                        .map(|m| m.range.clone())
                        .unwrap_or(0..chars);
                    let quote = body
                        .chars()
                        .skip(range.start)
                        .take(range.len())
                        .collect::<String>();
                    lingshu_native::check(!quote.trim().is_empty() && range.end <= chars, "quote")?;
                    input = json!({"clip":{"target":d.id(),"start":range.start,"quote":quote}});
                }
                self.bench = Some(bench::Board::with_input("notebook", d, input));
                self.dialog = Dialog::None;
            }
            "resume-tool" => {
                self.bench = self.return_to.take();
                self.dialog = Dialog::None
            }
            "reader" | "diary" | "library" | "contacts" | "pin" => {
                self.bench = None;
                self.dialog = Dialog::None;
                self.desk.page(id)?;
                self.small_index = false
            }
            "home" => {
                self.bench = Some(bench::Board::open("home", &self.desk));
                self.dialog = Dialog::None
            }
            "workbench" => {
                if self.desk.state["paused"] == false {
                    self.bench = Some(bench::Board::hub(&self.desk));
                    self.dialog = Dialog::None;
                }
            }
            "locate" => self.dialog = Dialog::Library,
            "catalog" => {
                let mut filters = json!({});
                if matches!(self.desk.tab.as_str(), "diary" | "library" | "contacts") {
                    filters["include"] = json!({"part":[self.desk.tab]})
                }
                let q = json!({"filters":filters,"phrase":self.desk.phrase.trim(),"history":self.desk.history,"mode":self.desk.mode,"order":"all"});
                self.bench = Some(bench::Board::with_input("catalog", &self.desk, q));
                self.dialog = Dialog::None;
            }
            "search" => {
                self.desk.search()?;
                self.small_index = true
            }
            "focus-search" => {
                self.bench = None;
                self.focus = true;
                self.small_index = true;
            }
            "select" => {
                self.bench = None;
                self.small_index = !self.small_index
            }
            "options" => {
                self.date = self.desk.date.clone();
                self.as_known = self.desk.as_known;
                self.dialog = Dialog::Options
            }
            "refresh" => self.desk.reload()?,
            "web" => {
                if self.web.is_none() {
                    self.web = Some(Server::start(self.desk.shared.clone(), 0)?)
                }
                self.web.as_ref().unwrap().open()?;
                self.say(tr("webHelp"))
            }
            "tone" | "glass" => {
                self.t = Paint::new(self.t.dark ^ (id == "tone"), self.t.glass ^ (id == "glass"));
                self.t.apply(&self.ctx);
                self.save_style()
            }
            "pin-item" => {
                self.desk.pin();
                if self.desk.tab == "pin" {
                    self.desk.page("pin")?
                }
            }
            "file" => self.dialog = Dialog::Filing(Box::new(filing::Filing::current(&self.desk))),
            "new" | "edit" | "change" | "challenge" | "override" | "trial" => {
                self.dialog = Dialog::Write(Box::new(Draft::new(&self.desk, id)?))
            }
            "details" => self.dialog = Dialog::Details,
            "map" => {
                self.bench = Some(bench::Board::open("map", &self.desk));
                self.dialog = Dialog::None
            }
            "map-list" => self.dialog = Dialog::Map,
            "close" | "withdraw" | "archive" | "restore" => {
                self.dialog = Dialog::Confirm(id.to_string())
            }
            "copy" => {
                self.ctx.copy_text(s(&self.desk.detail["body"]).into());
                self.say(tr("copied"))
            }
            "next" | "previous" => {
                if let Some(i) = self.desk.list.iter().position(|x| x == self.desk.id()) {
                    let j = if id == "next" {
                        i + 1
                    } else {
                        i.wrapping_sub(1)
                    };
                    if let Some(k) = self.desk.list.get(j).cloned() {
                        self.desk.select(&k)?
                    }
                }
            }
            "pause" => {
                self.bench = None;
                let parts = self.desk.state["plugins"]
                    .as_array()
                    .ok_or("unavailable")?
                    .iter()
                    .filter(|p| p["enabled"] == true)
                    .map(|p| &p["id"])
                    .collect::<Vec<_>>();
                self.desk.request(json!({"op":"configure","enabled":parts,"paused":self.desk.state["paused"]!=true}))?;
                self.desk.reload()?;
                self.dialog = Dialog::None
            }
            "practice" => self.switch(Session::practice()?)?,
            "init" | "choose" => {
                if let Some(root) = rfd::FileDialog::new().set_title(tr(id)).pick_folder() {
                    let db = if id == "init" {
                        Journal::create(&root)?
                    } else {
                        Journal::open(&root)?
                    };
                    self.switch(Session::from_store(db)?)?
                }
            }
            _ => {
                let page = bench::lookup(id).ok_or("request")?;
                self.bench = Some(bench::Board::for_record(page, &self.desk));
                self.return_to = None;
                self.dialog = Dialog::None;
            }
        }
        Ok(())
    }
    fn switch(&mut self, session: Session) -> Result<()> {
        let new = Reader::new(session)?;
        self.web = None;
        self.desk = new;
        self.selection = None;
        self.return_to = None;
        self.bench = None;
        self.dialog = Dialog::None;
        self.notice = None;
        self.small_index = false;
        self.date.clear();
        Ok(())
    }
    fn go(&mut self, id: &str) {
        if self.bench.as_ref().is_some_and(bench::Board::editing)
            && !matches!(id, "web" | "tone" | "glass" | "pause")
        {
            self.dialog = Dialog::Discard(bench::Leave::Command(id.into()));
            return;
        }
        let res = self.action(id);
        self.done(res)
    }
    fn read(&mut self, k: &str) {
        self.selection = None;
        let res = self.desk.select(k);
        self.done(res);
        self.dialog = Dialog::None;
        self.small_index = false
    }
    fn shortcuts(&mut self, ctx: &Context) {
        if !matches!(self.dialog, Dialog::None) {
            return;
        }
        if ctx.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::J)) {
            self.go("workbench");
            return;
        }
        if (self.bench.is_some() || self.return_to.is_some())
            && (!ctx.wants_keyboard_input()
                && ctx.input_mut(|i| i.consume_key(Modifiers::NONE, Key::Escape))
                || ctx.input_mut(|i| i.consume_key(Modifiers::ALT, Key::ArrowLeft)))
        {
            if let Some(b) = self.bench.as_mut() {
                if b.page == "hub" {
                    self.bench = None
                } else {
                    b.back()
                }
            } else {
                self.go("resume-tool")
            }
            return;
        }
        if ctx.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::K)) {
            self.go("focus-search");
        }
        if ctx.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::N)) && self.can_write() {
            self.go("new")
        }
        if ctx.input_mut(|i| i.consume_key(Modifiers::NONE, Key::F5)) {
            self.go("refresh")
        }
        if self.bench.is_none() && !ctx.wants_keyboard_input() {
            for (key, action) in [(Key::ArrowRight, "next"), (Key::ArrowLeft, "previous")] {
                if ctx.input_mut(|i| i.consume_key(Modifiers::NONE, key)) {
                    self.go(action)
                }
            }
        }
    }
    fn can_write(&self) -> bool {
        self.desk.state["paused"] == false
            && self.desk.state["upgrade_required"] == false
            && !self.desk.historical()
    }
}
impl eframe::App for Studio {
    fn update(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        self.draw(ctx)
    }
}
impl Studio {
    /// 功能名：更新松笺窗口。适用条件：桌面持有当前资料库的会话。
    /// 子功能：同步浏览器变更、处理键盘与浮层、绘制正文。不适用条件：不在绘制时自动提交草稿。
    fn draw(&mut self, ctx: &Context) {
        ctx.request_repaint_after(Duration::from_secs(1));
        let external = if self.last_check.elapsed() >= Duration::from_secs(2) {
            self.last_check = Instant::now();
            self.desk.publication_changed()
        } else {
            false
        };
        if self.desk.needs_sync() || external {
            let previous = self.bench.take();
            self.return_to = None;
            self.selection = None;
            let x = self.desk.reload();
            if let Some(b) = previous.filter(bench::Board::editing) {
                self.dialog = if x.is_ok() {
                    b.recovery(&self.desk)
                        .map_or(Dialog::None, Dialog::Recovery)
                } else {
                    Dialog::None
                };
                self.say(tr("modified"))
            } else if !matches!(self.dialog, Dialog::None) {
                let unsafe_to_keep = self.desk.state["paused"] != false
                    || matches!(&self.dialog,Dialog::Write(d) if !d.can_keep(&self.desk));
                if unsafe_to_keep || !matches!(self.dialog, Dialog::Write(_)) {
                    self.dialog = Dialog::None;
                }
                self.say(tr("modified"))
            }
            self.done(x);
        }
        if self
            .return_to
            .as_ref()
            .is_some_and(|b| !b.valid(&self.desk))
        {
            self.return_to = None
        }
        if ctx.input(|i| i.viewport().close_requested())
            && self.bench.as_ref().is_some_and(bench::Board::editing)
        {
            ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            self.dialog = Dialog::Discard(bench::Leave::Exit);
        }
        self.shortcuts(ctx);
        CentralPanel::default()
            .frame(Frame::NONE)
            .show(ctx, |ui| self.workspace(ui));
        self.modal(ctx);
        if let Some((msg, when)) = &self.notice {
            if when.elapsed() > Duration::from_secs(6) {
                self.notice = None
            } else {
                Area::new(Id::new("notice"))
                    .order(Order::Tooltip)
                    .anchor(Align2::CENTER_BOTTOM, vec2(0., -22.))
                    .show(ctx, |ui| {
                        Frame::new()
                            .fill(self.t.ink)
                            .corner_radius(12)
                            .inner_margin(Margin::symmetric(18, 11))
                            .show(ui, |ui| {
                                ui.set_max_width(480.);
                                ui.label(RichText::new(msg).color(self.t.paper).size(14.));
                            });
                    });
            }
        }
    }
}
/// 功能名：启动原生工作台。适用条件：本机交互式桌面。
/// 子功能：默认使用练习数据，只有明确指定路径才读取个人库。不适用条件：不隐式初始化目录或开启浏览器端口。
fn main() -> eframe::Result {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    let has = |k: &str| args.iter().any(|a| a == k);
    let path = args
        .iter()
        .position(|s| s == "--store")
        .and_then(|i| args.get(i + 1));
    let settings = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_title("灵枢 · 松笺")
            .with_icon(logo())
            .with_inner_size(if has("--compact") {
                [680., 760.]
            } else {
                [1340., 810.]
            })
            .with_min_inner_size([540., 530.]),
        ..Default::default()
    };
    let desk = path
        .map_or_else(Session::practice, |p| {
            Journal::open(std::path::Path::new(p)).and_then(Session::from_store)
        })
        .and_then(Reader::new);
    let (desk, err) = match desk {
        Ok(d) => (d, None),
        Err(e) => (
            Reader::new(Session::practice().expect("练习内容")).expect("练习工作台"),
            Some(e),
        ),
    };
    let page = args
        .windows(2)
        .find(|w| w[0] == "--page")
        .and_then(|w| w[1].to_str())
        .and_then(bench::lookup);
    eframe::run_native(
        "灵枢",
        settings,
        Box::new(move |cc| {
            let preferences = (!has("--no-preferences"))
                .then(Appearance::location)
                .flatten();
            let style = preferences
                .as_deref()
                .and_then(Appearance::load)
                .unwrap_or_else(|| {
                    Appearance::new(cc.egui_ctx.system_theme() == Some(Theme::Dark), false, 19.)
                });
            let mut app = Studio::new(
                &cc.egui_ctx,
                has("--dark") || style.dark && !has("--light"),
                has("--glass") || style.glass && !has("--opaque"),
                desk,
            );
            app.font = style.font;
            app.settings = preferences;
            if let Some(page) = page {
                app.bench = Some(bench::Board::open(page, &app.desk))
            }
            if let Some(e) = err {
                app.done(Err(e));
                app.dialog = Dialog::Library
            }
            Ok(Box::new(app))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    pub(super) fn frame(app: &mut Studio, ctx: &Context, events: Vec<Event>, size: Vec2) {
        let r = RawInput {
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
            events,
            ..Default::default()
        };
        let out = ctx.run(r, |ctx| app.draw(ctx));
        assert!(!out.shapes.is_empty());
    }
    pub(super) fn press(app: &mut Studio, ctx: &Context, pos: Pos2, size: Vec2) {
        for pressed in [true, false] {
            frame(
                app,
                ctx,
                vec![
                    Event::PointerMoved(pos),
                    Event::PointerButton {
                        pos,
                        button: PointerButton::Primary,
                        pressed,
                        modifiers: Modifiers::NONE,
                    },
                ],
                size,
            );
        }
    }
    /// 功能名：向原生工作台注入鼠标操作。适用条件：无窗口渲染测试。
    /// 子功能：点击引用、主题、登记、窄窗切换按钮并核对真实状态。不适用条件：不触碰操作系统鼠标和键盘。
    #[test]
    fn clip_by_dragging() {
        let ctx = Context::default();
        let mut app = Studio::new(
            &ctx,
            false,
            false,
            Reader::new(Session::practice_at("2026-12-24T22:05:00+08:00").unwrap()).unwrap(),
        );
        let size = vec2(1340., 810.);
        for _ in 0..3 {
            frame(&mut app, &ctx, vec![], size)
        }
        let start = pos2(289., 353.);
        let end = pos2(393., 353.);
        frame(
            &mut app,
            &ctx,
            vec![
                Event::PointerMoved(start),
                Event::PointerButton {
                    pos: start,
                    button: PointerButton::Primary,
                    pressed: true,
                    modifiers: Modifiers::NONE,
                },
            ],
            size,
        );
        frame(&mut app, &ctx, vec![Event::PointerMoved(end)], size);
        frame(
            &mut app,
            &ctx,
            vec![Event::PointerButton {
                pos: end,
                button: PointerButton::Primary,
                pressed: false,
                modifiers: Modifiers::NONE,
            }],
            size,
        );
        let range = app.selection.as_ref().unwrap().range.clone();
        assert!(range.len() >= 3 && range.len() < s(&app.desk.detail["body"]).chars().count());
        press(&mut app, &ctx, pos2(312., 403.), size);
        assert_eq!(app.bench.as_ref().unwrap().page, "notebook");
        assert_eq!(app.selection.as_ref().unwrap().range, range);
    }
    #[test]
    fn navigate() {
        let ctx = Context::default();
        let mut app = Studio::new(
            &ctx,
            false,
            false,
            Reader::new(Session::practice().unwrap()).unwrap(),
        );
        let size = vec2(1340., 810.);
        for _ in 0..3 {
            frame(&mut app, &ctx, vec![], size)
        }
        assert_eq!(app.desk.id(), "delivery");
        press(&mut app, &ctx, pos2(390., 520.), size);
        assert_eq!(app.desk.id(), "rule");
        press(&mut app, &ctx, pos2(40., 691.), size);
        assert!(app.t.dark);
        press(&mut app, &ctx, pos2(88., 691.), size);
        assert!(app.t.glass);
        press(&mut app, &ctx, pos2(1296., 44.), size);
        assert!(matches!(app.dialog, Dialog::Write(_)));
        app.dialog = Dialog::None;
        let small = vec2(550., 530.);
        for _ in 0..3 {
            frame(&mut app, &ctx, vec![], small)
        }
        press(&mut app, &ctx, pos2(39., 94.), small);
        assert!(app.small_index);
        press(&mut app, &ctx, pos2(39., 94.), small);
        assert!(!app.small_index);
    }
}
