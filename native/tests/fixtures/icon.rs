//! 从桌面使用的同一份 SVG 创建 Windows 图标，不分发生成物。
#[allow(dead_code)]
#[path = "../../src/desktop/theme.rs"]
mod theme;
use std::{env, fs::OpenOptions, io::Write};

/// 功能名：输出 32 位带透明通道的图标。适用条件：构建脚本指定新的临时文件。
/// 子功能：反转位图行序并按 Windows 图标布局写入。不适用条件：不覆盖已有文件或从外部下载资源。
fn main() -> std::io::Result<()> {
    let icon = theme::logo();
    let n = icon.width;
    assert!(n == 128 && icon.height == n);
    let mut out = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(env::args_os().nth(1).expect("需要图标路径"))?;
    let mask = vec![0u8; (n * n / 8) as usize];
    let image_len = (icon.rgba.len() + mask.len()) as u32;
    out.write_all(&[0, 0, 1, 0, 1, 0, n as u8, n as u8, 0, 0, 1, 0, 32, 0])?;
    for v in [
        40 + image_len,
        22,
        40,
        n,
        2 * n,
        (32 << 16) | 1,
        0,
        image_len,
        0,
        0,
        0,
        0,
    ] {
        out.write_all(&v.to_le_bytes())?;
    }
    for line in icon.rgba.chunks_exact(4 * n as usize).rev() {
        for p in line.as_chunks::<4>().0 {
            out.write_all(&[p[2], p[1], p[0], p[3]])?;
        }
    }
    out.write_all(&mask)
}
