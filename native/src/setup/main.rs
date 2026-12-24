#![windows_subsystem = "windows"]
//! 松笺安装向导。工作台与向导共用外观资源，不启动资料服务。
mod check;
#[allow(dead_code)]
#[path = "../desktop/theme.rs"]
mod theme;

use check::{BAD_ARGUMENT, BUNDLE, BUSY, FOREIGN, NEWER, Result};
use eframe::egui::*;
use std::{
    env, fs,
    io::Write,
    path::PathBuf,
    process::Command,
    sync::mpsc::{self, Receiver, TryRecvError},
};
use theme::{Art, Paint, bold, regular, song, tr};

const ENGINE: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/engine.bin"));
const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Clone)]
struct Options {
    base: PathBuf,
    root: PathBuf,
    isolated: bool,
    desktop: bool,
    menu: bool,
    silent: bool,
}

impl Options {
    /// 功能名：读取安装选项。适用条件：当前用户安装或独立验收。
    /// 子功能：严格解析隔离路径和快捷方式开关。不适用条件：不接受命令片段或自定义程序文件列表。
    fn parse() -> Result<Self> {
        let mut args = env::args_os().skip(1);
        let mut sandbox = None;
        let (mut desktop, mut menu, mut silent) = (true, true, false);
        while let Some(flag) = args.next() {
            match flag.to_str() {
                Some("--isolated") if sandbox.is_none() => {
                    sandbox = Some(PathBuf::from(args.next().ok_or(BAD_ARGUMENT)?));
                }
                Some("--silent") if !silent => silent = true,
                Some("--no-desktop") if desktop => desktop = false,
                Some("--no-start") if menu => menu = false,
                _ => return Err(BAD_ARGUMENT),
            }
        }
        let isolated = sandbox.is_some();
        let base = sandbox
            .or_else(|| env::var_os("LOCALAPPDATA").map(PathBuf::from))
            .ok_or(BAD_ARGUMENT)?;
        let root = check::destination(&base)?;
        Ok(Self {
            base,
            root,
            isolated,
            desktop,
            menu,
            silent,
        })
    }

    /// 功能名：在独立临时目录运行内置维护程序。适用条件：已确认并完成覆盖检查。
    /// 子功能：只传选项目录与布尔值，等待退出再复查安装内容。不适用条件：不使用命令解释器或从网络补装文件。
    fn install(&self) -> Result<()> {
        if !cfg!(all(windows, target_arch = "x86_64")) || !ENGINE.starts_with(b"MZ") {
            return Err(BUNDLE);
        }
        let numeric = option_env!("LINGSHU_INSTALL_VERSION").ok_or(BUNDLE)?;
        check::preflight(&self.root, self.isolated, numeric)?;
        let tmp = env::temp_dir().join(format!("lingshu-{}", uuid::Uuid::new_v4()));
        fs::create_dir(&tmp).map_err(|_| BUSY)?;
        let path = tmp.join("engine.exe");
        let outcome = (|| {
            let mut file = fs::File::create_new(&path).map_err(|_| BUSY)?;
            file.write_all(ENGINE).map_err(|_| BUSY)?;
            file.sync_all().map_err(|_| BUSY)?;
            drop(file);
            let status = Command::new(&path)
                .current_dir(&tmp)
                .env(
                    "LINGSHU_SETUP_MODE",
                    if self.isolated { "isolated" } else { "current" },
                )
                .env(
                    "LINGSHU_SETUP_SANDBOX",
                    if self.isolated {
                        self.base.as_os_str()
                    } else {
                        "".as_ref()
                    },
                )
                .env("LINGSHU_SETUP_DEST", &self.root)
                .env(
                    "LINGSHU_SETUP_DESKTOP",
                    if self.desktop { "1" } else { "0" },
                )
                .env("LINGSHU_SETUP_MENU", if self.menu { "1" } else { "0" })
                .status()
                .map_err(|_| BUSY)?;
            if !status.success() {
                return Err(status.code().unwrap_or(BUNDLE));
            }
            check::preflight(&self.root, self.isolated, numeric)?;
            if !self.root.join("lingshu-desktop.exe").is_file() {
                return Err(BUNDLE);
            }
            Ok(())
        })();
        let _ = fs::remove_file(&path);
        let _ = fs::remove_dir(tmp);
        outcome
    }
}

enum Step {
    Welcome,
    Installing(Receiver<Result<()>>),
    Done,
    Failed(i32),
}

struct Wizard {
    options: Options,
    art: Art,
    theme: Paint,
    step: Step,
    update: bool,
    launch_error: bool,
}

impl Wizard {
    /// 功能名：打开松笺向导。适用条件：用户双击本机安装包。
    /// 子功能：使用桌面的字体、山水图、图标和明暗色板。不适用条件：不加载或改写阅读偏好。
    fn new(ctx: &Context, options: Options) -> Self {
        theme::fonts(ctx);
        let theme = Paint::new(ctx.system_theme() == Some(Theme::Dark), true);
        theme.apply(ctx);
        let update = options.root.join("install.ini").is_file();
        Self {
            options,
            art: Art::load(ctx),
            theme,
            update,
            step: Step::Welcome,
            launch_error: false,
        }
    }

    /// 功能名：异步执行安装。适用条件：用户已按下安装或重试按钮。
    /// 子功能：等待维护程序结果再恢复按钮，避免重复提交。不适用条件：不在绘制循环中阻塞解包。
    fn begin(&mut self, ctx: &Context) {
        let (tx, rx) = mpsc::channel();
        let job = self.options.clone();
        let ctx = ctx.clone();
        self.step = Step::Installing(rx);
        std::thread::spawn(move || {
            let _ = tx.send(job.install());
            ctx.request_repaint();
        });
    }

    /// 功能名：绘制向导正文。适用条件：一个安装会话。
    /// 子功能：展示真实路径、快捷方式选择、错误处理和首次启动。不适用条件：不会替用户打开个人库。
    fn content(&mut self, ui: &mut Ui) {
        let t = self.theme;
        let header = match self.step {
            Step::Welcome if self.update => "setupUpdate",
            Step::Welcome => "setupWelcome",
            Step::Installing(_) => "setupWait",
            Step::Done => "setupReady",
            Step::Failed(_) => "setupFailure",
        };
        ui.label(RichText::new(tr(header)).font(song(28.)).color(t.ink));
        ui.add_space(4.);
        let hint = match self.step {
            Step::Failed(FOREIGN) => "setupConflict",
            Step::Failed(NEWER) => "setupNewer",
            Step::Failed(BUSY) => "setupBusy",
            Step::Failed(_) => "setupBad",
            Step::Done if self.launch_error => "setupLaunchError",
            Step::Done => "setupInstalled",
            _ => "setupIntro",
        };
        ui.label(RichText::new(tr(hint)).font(regular(14.)).color(t.muted));
        ui.add_space(13.);
        Frame::new()
            .fill(t.tint)
            .corner_radius(12)
            .inner_margin(16)
            .show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.horizontal(|ui| {
                    let (r, _) = ui.allocate_exact_size(vec2(20., 22.), Sense::hover());
                    self.art.icon(ui.painter(), "box", r.center(), 19., t.pine);
                    ui.label(
                        RichText::new(tr(if self.options.isolated {
                            "setupIsolated"
                        } else {
                            "setupUser"
                        }))
                        .font(bold(15.)),
                    );
                    ui.label(RichText::new(format!("·  Windows x64  ·  {VERSION}")).color(t.muted));
                });
                ui.add_space(3.);
                ui.add(
                    Label::new(
                        RichText::new(self.options.root.display().to_string())
                            .color(t.ink)
                            .font(regular(14.)),
                    )
                    .wrap(),
                );
                if matches!(self.step, Step::Welcome | Step::Failed(_)) {
                    ui.add_space(9.);
                    ui.horizontal_wrapped(|ui| {
                        ui.checkbox(&mut self.options.desktop, tr("setupDesktop"));
                        ui.add_space(8.);
                        ui.checkbox(&mut self.options.menu, tr("setupMenu"));
                    });
                }
            });
        ui.add_space(10.);
        ui.label(RichText::new(tr("setupSafety")).size(13.).color(t.muted));
    }

    /// 功能名：提供明确的主操作与退出。适用条件：安装向导页脚。
    /// 子功能：安装期间显示等待，完成后可单独启动桌面。不适用条件：不在用户关闭时启动应用。
    fn footer(&mut self, ui: &mut Ui) {
        let t = self.theme;
        let ctx = ui.ctx().clone();
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            let primary = match self.step {
                Step::Installing(_) => {
                    ui.spinner();
                    return;
                }
                Step::Welcome if self.update => "setupReplace",
                Step::Welcome => "setupInstall",
                Step::Done => "setupLaunch",
                Step::Failed(_) => "setupRetry",
            };
            let btn = Button::new(RichText::new(tr(primary)).font(bold(15.)).color(t.paper))
                .fill(t.pine)
                .min_size(vec2(132., 40.))
                .corner_radius(10);
            if ui.add(btn).clicked() {
                if matches!(self.step, Step::Done) {
                    match Command::new(self.options.root.join("lingshu-desktop.exe")).spawn() {
                        Ok(_) => ctx.send_viewport_cmd(ViewportCommand::Close),
                        Err(_) => self.launch_error = true,
                    }
                } else {
                    self.begin(&ctx);
                }
            }
            let secondary = if matches!(self.step, Step::Done) {
                "setupDone"
            } else {
                "setupQuit"
            };
            if ui
                .add_sized([86., 40.], Button::new(tr(secondary)))
                .clicked()
            {
                ctx.send_viewport_cmd(ViewportCommand::Close);
            }
        });
    }
}

impl eframe::App for Wizard {
    /// 功能名：展示松笺安装进度。适用条件：可用的本机图形环境。
    /// 子功能：保持窗口响应，安装结束后才允许退出。不适用条件：不在页面初始化时自动安装。
    fn update(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        if let Step::Installing(rx) = &self.step {
            if ctx.input(|i| i.viewport().close_requested()) {
                ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            }
            match rx.try_recv() {
                Ok(Ok(())) => self.step = Step::Done,
                Ok(Err(e)) => self.step = Step::Failed(e),
                Err(TryRecvError::Disconnected) => self.step = Step::Failed(BUNDLE),
                Err(TryRecvError::Empty) => (),
            }
        }
        CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
            let t = self.theme;
            t.backdrop(ui.painter(), ui.max_rect());
            let card = ui.max_rect().shrink(16.);
            t.panel(ui.painter(), card, 14, true);
            let banner = Rect::from_min_size(card.min, vec2(card.width(), 112.));
            self.art.landscape(ui.painter(), banner, t);
            self.art.icon(
                ui.painter(),
                "logo",
                banner.left_top() + vec2(42., 41.),
                42.,
                Color32::WHITE,
            );
            let inner = card.shrink2(vec2(26., 18.));
            let main = Rect::from_min_max(
                pos2(inner.left(), banner.bottom() + 20.),
                inner.right_bottom() - vec2(0., 58.),
            );
            ui.scope_builder(UiBuilder::new().max_rect(main), |ui| {
                ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| self.content(ui));
            });
            let bottom = Rect::from_min_max(
                pos2(inner.left(), inner.bottom() - 42.),
                inner.right_bottom(),
            );
            ui.scope_builder(UiBuilder::new().max_rect(bottom), |ui| self.footer(ui));
        });
    }
}

/// 功能名：启动 x64 安装程序。适用条件：离线安装或显式的静默验收模式。
/// 子功能：默认使用图形确认，保留静默模式退出状态。不适用条件：不在其他平台安装 Windows 程序。
fn main() {
    let options = Options::parse().unwrap_or_else(|e| std::process::exit(e));
    if options.silent {
        std::process::exit(options.install().err().unwrap_or(0));
    }
    let frame = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_title(tr("setupTitle"))
            .with_icon(theme::logo())
            .with_inner_size([590., 510.])
            .with_min_inner_size([510., 450.]),
        ..Default::default()
    };
    if eframe::run_native(
        tr("setupTitle"),
        frame,
        Box::new(move |cc| Ok(Box::new(Wizard::new(&cc.egui_ctx, options)))),
    )
    .is_err()
    {
        std::process::exit(BUNDLE);
    }
}
