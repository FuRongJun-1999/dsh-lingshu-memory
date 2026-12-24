//! 松笺的字体、色板与插图只取自本机和仓库工作台资源。
use eframe::egui::*;
use resvg::{tiny_skia, usvg};
use serde_json::Value as V;
use std::{collections::HashMap, sync::LazyLock};
pub static DATA: LazyLock<V> = LazyLock::new(|| {
    serde_json::from_str(include_str!(concat!(env!("OUT_DIR"), "/songjian.json"))).unwrap()
});
pub fn label(group: &str, k: &str) -> &'static str {
    DATA["ui"][group][k].as_str().unwrap_or_default()
}
pub fn tr(k: &str) -> &'static str {
    ["desktop", "ui"]
        .iter()
        .filter_map(|g| {
            if *g == "desktop" {
                DATA[g][k].as_str()
            } else {
                DATA[g]["songjian"][k]
                    .as_str()
                    .or_else(|| DATA[g]["views"][k].as_str())
                    .or_else(|| DATA[g]["buttons"][k].as_str())
            }
        })
        .next()
        .unwrap_or_default()
}
pub fn s(x: &V) -> &str {
    x.as_str().unwrap_or("")
}
pub fn song(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("Song".into()))
}
pub fn bold(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name("Bold".into()))
}
pub fn regular(size: f32) -> FontId {
    FontId::proportional(size)
}
#[derive(Clone, Copy)]
pub struct Paint {
    pub ink: Color32,
    pub muted: Color32,
    pub pine: Color32,
    pub paper: Color32,
    pub base: Color32,
    pub edge: Color32,
    pub tint: Color32,
    pub dark: bool,
    pub glass: bool,
}
impl Paint {
    pub fn new(dark: bool, glass: bool) -> Self {
        let key = if dark { "pine-night" } else { "pine" };
        let color = |k: &str| {
            let h = s(&DATA["colors"][format!("{key}{k}")]);
            let c = u32::from_str_radix(&h[1..], 16).unwrap();
            Color32::from_rgb((c >> 16) as u8, (c >> 8) as u8, c as u8)
        };
        Self {
            ink: color("-ink"),
            muted: color("-muted"),
            pine: color(""),
            paper: color("-paper"),
            base: color("-base"),
            edge: color("-edge"),
            tint: color("-tint"),
            dark,
            glass,
        }
    }
    pub fn apply(self, ctx: &Context) {
        let mut style = Style::default();
        let mut v = if self.dark {
            Visuals::dark()
        } else {
            Visuals::light()
        };
        v.panel_fill = self.base;
        v.window_fill = self.paper;
        v.extreme_bg_color = self.base;
        v.override_text_color = Some(self.ink);
        v.window_corner_radius = CornerRadius::same(16);
        v.window_stroke = Stroke::new(1.0_f32, self.edge);
        v.selection.bg_fill = self.pine.gamma_multiply(0.27);
        v.selection.stroke = Stroke::new(1.0_f32, self.pine);
        v.hyperlink_color = self.pine;
        v.widgets.inactive.weak_bg_fill = self.tint;
        v.widgets.hovered.weak_bg_fill = self.tint;
        v.widgets.active.weak_bg_fill = self.base;
        for w in [
            &mut v.widgets.inactive,
            &mut v.widgets.active,
            &mut v.widgets.hovered,
            &mut v.widgets.open,
            &mut v.widgets.noninteractive,
        ] {
            w.corner_radius = CornerRadius::same(9);
            w.bg_stroke = Stroke::new(1.0_f32, self.edge);
            w.fg_stroke = Stroke::new(1.0_f32, self.ink);
        }
        style.visuals = v;
        style.spacing.item_spacing = vec2(8., 7.);
        style.spacing.interact_size.y = 28.;
        style.spacing.button_padding = vec2(12., 6.);
        style.spacing.window_margin = Margin::same(22);
        style.spacing.scroll = style::ScrollStyle::floating();
        style.text_styles.insert(TextStyle::Body, regular(15.));
        style.text_styles.insert(TextStyle::Button, regular(14.));
        style.text_styles.insert(TextStyle::Heading, bold(19.));
        ctx.set_style(style);
    }
    pub fn panel(&self, p: &Painter, r: Rect, radius: u8, opaque: bool) {
        let shadow = epaint::Shadow {
            offset: [0, 3],
            blur: 14,
            spread: 0,
            color: Color32::from_black_alpha(if self.dark { 34 } else { 12 }),
        };
        p.add(shadow.as_shape(r, radius));
        let liquid = self.glass && !opaque;
        p.rect_filled(
            r,
            radius,
            if liquid {
                self.paper.gamma_multiply(0.72)
            } else {
                self.paper
            },
        );
        if liquid {
            p.rect_stroke(
                r,
                radius,
                Stroke::new(
                    1.0_f32,
                    Color32::from_white_alpha(if self.dark { 48 } else { 160 }),
                ),
                StrokeKind::Inside,
            );
        }
    }
    pub fn accent(&self, k: &str) -> Color32 {
        let (day, night) = match k {
            "library" => ([124, 80, 186], [203, 173, 249]),
            "contacts" => ([170, 97, 21], [249, 188, 108]),
            _ => ([0, 130, 100], [105, 211, 176]),
        };
        let [r, g, b] = if self.dark { night } else { day };
        Color32::from_rgb(r, g, b)
    }
    pub fn backdrop(&self, p: &Painter, r: Rect) {
        p.rect_filled(r, 0, self.base);
        if !self.glass {
            return;
        }
        for (pt, rad, [red, g, b]) in [
            (r.left_top(), r.width() * 0.7, [232, 169, 73]),
            (r.right_bottom(), r.width() * 0.68, [49, 153, 126]),
            (r.center_top(), r.height() * 0.52, [139, 174, 136]),
        ] {
            let mut mesh = Mesh::default();
            mesh.colored_vertex(
                pt,
                Color32::from_rgba_unmultiplied(red, g, b, if self.dark { 52 } else { 76 }),
            );
            for i in 0..=60 {
                mesh.colored_vertex(
                    pt + Vec2::angled(i as f32 * std::f32::consts::TAU / 60.) * rad,
                    Color32::TRANSPARENT,
                );
                if i > 0 {
                    mesh.add_triangle(0, i, i + 1)
                }
            }
            p.add(mesh);
        }
    }
}
/// 功能名：准备简体中文阅读字体。适用条件：本机安装微软雅黑或思源等中文字体。
/// 子功能：正文使用宋体，单独设置标题和界面字重，保留默认字体后备。不适用条件：不复制系统字体到发行物。
pub fn fonts(ctx: &Context) {
    let mut f = FontDefinitions::default();
    let root = std::env::var_os("WINDIR")
        .map(std::path::PathBuf::from)
        .unwrap_or_default()
        .join("Fonts");
    for (name, files) in [
        (
            "UI",
            vec![
                "msyh.ttc",
                "NotoSansSC-VF.ttf",
                "simhei.ttf",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/System/Library/Fonts/PingFang.ttc",
            ],
        ),
        ("Bold", vec!["msyhbd.ttc", "Dengb.ttf", "simhei.ttf"]),
        (
            "Song",
            vec![
                "STSONG.TTF",
                "simsun.ttc",
                "NotoSerifSC-VF.ttf",
                "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
                "/System/Library/Fonts/Supplemental/Songti.ttc",
            ],
        ),
    ] {
        let mut family = f.families[&FontFamily::Proportional].clone();
        if let Some(bytes) = files
            .iter()
            .find_map(|file| std::fs::read(root.join(file)).ok())
        {
            f.font_data
                .insert(name.into(), FontData::from_owned(bytes).into());
            family.insert(0, name.into());
        }
        if name == "UI" {
            f.families.insert(FontFamily::Proportional, family);
            if f.font_data.contains_key("UI") {
                f.families
                    .get_mut(&FontFamily::Monospace)
                    .unwrap()
                    .push("UI".into());
            }
        } else {
            f.families.insert(FontFamily::Name(name.into()), family);
        }
    }
    ctx.set_fonts(f);
}
fn raster(raw: &str, width: u32) -> tiny_skia::Pixmap {
    let svg = raw
        .replacen("<svg ", r#"<svg xmlns="http://www.w3.org/2000/svg" "#, 1)
        .replace("currentColor", "#ffffff");
    let tree = usvg::Tree::from_str(&svg, &usvg::Options::default()).expect("内置插图");
    let scale = width as f32 / tree.size().width();
    let mut pix =
        tiny_skia::Pixmap::new(width, (tree.size().height() * scale).round() as u32).unwrap();
    resvg::render(
        &tree,
        tiny_skia::Transform::from_scale(scale, scale),
        &mut pix.as_mut(),
    );
    pix
}
pub fn logo() -> IconData {
    let img = raster(s(&DATA["logo"]), 128);
    let rgba = img
        .pixels()
        .iter()
        .flat_map(|p| {
            let c = p.demultiply();
            [c.red(), c.green(), c.blue(), c.alpha()]
        })
        .collect();
    IconData {
        rgba,
        width: 128,
        height: 128,
    }
}
pub struct Art(HashMap<String, TextureHandle>);
impl Art {
    pub fn load(ctx: &Context) -> Self {
        let mut a = HashMap::new();
        let mut load = |name: &str, raw: &V, w: u32| {
            let pix = raster(s(raw), w);
            let img = ColorImage::from_rgba_premultiplied(
                [pix.width() as usize, pix.height() as usize],
                pix.data(),
            );
            a.insert(
                name.into(),
                ctx.load_texture(name, img, TextureOptions::LINEAR),
            );
        };
        for (name, svg) in DATA["icons"].as_object().unwrap() {
            load(name, svg, 64)
        }
        load("logo", &DATA["logo"], 128);
        load("landscape", &DATA["landscape"], 1920);
        Self(a)
    }
    pub fn icon(&self, p: &Painter, k: &str, pos: Pos2, n: f32, c: Color32) {
        if let Some(tex) = self.0.get(k) {
            p.image(
                tex.id(),
                Rect::from_center_size(pos, Vec2::splat(n)),
                Rect::from_min_max(Pos2::ZERO, pos2(1., 1.)),
                c,
            );
        }
    }
    pub fn tile(&self, p: &Painter, k: &str, pos: Pos2, size: f32, theme: Paint) {
        let c = theme.accent(k);
        p.rect_filled(
            Rect::from_center_size(pos, Vec2::splat(size)),
            10,
            c.gamma_multiply(if theme.dark { 0.16 } else { 0.1 }),
        );
        self.icon(p, k, pos, size * 0.52, c)
    }
    pub fn landscape(&self, p: &Painter, r: Rect, t: Paint) {
        self.banner(p, r, t, 0)
    }
    pub fn banner(&self, p: &Painter, r: Rect, t: Paint, lower: u8) {
        let tex = &self.0["landscape"];
        let ratio = (r.height() / r.width() * 600. / 236.).min(1.);
        let y = (1. - ratio) * 0.4;
        let uv = Rect::from_min_max(pos2(0., y), pos2(1., y + ratio));
        let shade = if t.dark {
            Color32::from_rgb(128, 156, 157)
        } else {
            Color32::WHITE
        };
        p.add(
            epaint::RectShape::filled(
                r,
                CornerRadius {
                    nw: 14,
                    ne: 14,
                    sw: lower,
                    se: lower,
                },
                shade,
            )
            .with_texture(tex.id(), uv),
        );
    }
}
pub fn txt(p: &Painter, pos: Pos2, align: Align2, text: &str, font: FontId, c: Color32) {
    p.text(pos, align, text, font, c);
}
pub fn cut(p: &Painter, pos: Pos2, width: f32, text: &str, font: FontId, c: Color32) {
    let mut job = text::LayoutJob::simple_singleline(text.to_owned(), font, c);
    job.wrap = epaint::text::TextWrapping {
        max_width: width.max(4.),
        max_rows: 1,
        break_anywhere: true,
        ..Default::default()
    };
    let g = p.layout_job(job);
    p.galley(pos - vec2(0., g.size().y * 0.5), g, c);
}
