//! 从仓库声明的资源清单编译浏览器页面；桌面端在构建时共享矢量图和中文词条。
use std::{env, fs, path::PathBuf, process::Command};

/// 功能名：固定编译时允许的本机静态资源。适用条件：可信源码检出。
/// 子功能：按打包清单逐个嵌入，提取桌面图标、主题与插图。不适用条件：不遍历私人文件或在运行时解释脚本。
fn main() {
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    println!("cargo:rerun-if-env-changed=LINGSHU_WIN_RESOURCE");
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows")
        && let Some(resource) = env::var_os("LINGSHU_WIN_RESOURCE")
    {
        let resource = fs::canonicalize(resource).expect("无法读取 Windows 图标与版本");
        println!("cargo:rerun-if-changed={}", resource.display());
        println!("cargo:rustc-link-arg-bins={}", resource.display());
    }
    if env::var_os("CARGO_FEATURE_INSTALLER").is_some() {
        println!("cargo:rerun-if-env-changed=LINGSHU_SETUP_ENGINE");
        let engine = env::var_os("LINGSHU_SETUP_ENGINE").map_or_else(Vec::new, |input| {
            let path = PathBuf::from(input);
            println!("cargo:rerun-if-changed={}", path.display());
            let manifest = path.with_file_name("install.ini");
            println!("cargo:rerun-if-changed={}", manifest.display());
            let raw = fs::read_to_string(manifest).expect("无法读取安装清单");
            let version = raw
                .lines()
                .find_map(|s| s.strip_prefix("Version="))
                .expect("缺少数字版本");
            println!("cargo:rustc-env=LINGSHU_INSTALL_VERSION={version}");
            fs::read(path).expect("无法读取离线安装内容")
        });
        fs::write(out.join("engine.bin"), engine).unwrap();
    }
    println!("cargo:rerun-if-changed=../pyproject.toml");
    let package = fs::read_to_string("../pyproject.toml").unwrap();
    let list = package
        .split_once("\"lingshu.studio\" = [")
        .unwrap()
        .1
        .split_once(']')
        .unwrap()
        .0;
    let mut table =
        String::from("pub fn asset(path:&str)->Option<(&'static str,&'static str)>{match path{\n");
    for file in list.split('"').skip(1).step_by(2) {
        assert!(
            file.bytes()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || b".-".contains(&c))
        );
        let mime = match file.rsplit('.').next().unwrap() {
            "js" => "text/javascript",
            "css" => "text/css",
            "html" => "text/html",
            _ => panic!("未登记资源"),
        };
        println!("cargo:rerun-if-changed=../lingshu/studio/{file}");
        table.push_str(&format!("\"/{file}\"=>Some((\"{mime}\",include_str!(concat!(env!(\"CARGO_MANIFEST_DIR\"),\"/../lingshu/studio/{file}\")))),\n"));
    }
    table.push_str("_=>None}}");
    fs::write(out.join("assets.rs"), table).unwrap();
    if env::var_os("CARGO_FEATURE_DESKTOP").is_some() {
        let js = r#"import {icon,logo,landscape} from '../lingshu/studio/icons.js';
 import {ui,desktop} from '../lingshu/studio/locale.js';
 import {readFileSync,writeFileSync} from 'node:fs';
 import * as schedule from '../lingshu/studio/planner.js';
 import * as plan from '../lingshu/studio/plan-editor.js';
 import * as working from '../lingshu/studio/working.js';
 import * as job from '../lingshu/studio/work-editor.js';
 import * as episode from '../lingshu/studio/episodes.js';
 import * as checklist from '../lingshu/studio/checklist.js';
 import * as eventTree from '../lingshu/studio/event-tree.js';
 import * as evolution from '../lingshu/studio/evolution.js';
 import * as practices from '../lingshu/studio/practices.js';
 const css=readFileSync('../lingshu/studio/theme.css','utf8');
 const colors=Object.fromEntries(Array.from(css.matchAll(/--(pine[a-z-]*):\s*(#[\da-fA-F]{6})\s*;/g),m=>[m[1],m[2]]));
 const icons=Object.fromEntries(Array.from(readFileSync('../lingshu/studio/icons.js','utf8').split('};')[0].matchAll(/^\s*(\w+):/gm),m=>[m[1],icon(m[1],24)]));
 writeFileSync(process.argv[1],JSON.stringify({icons,landscape:landscape(),logo,ui,desktop,colors,schedule,plan,working,job,episode,checklist,eventTree,evolution,practices}));"#;
        let status = Command::new("node")
            .args(["--input-type=module", "-e", js])
            .arg(out.join("songjian.json"))
            .status()
            .expect("桌面构建需要 Node.js 22 或更新版本以读取工作台矢量图");
        assert!(status.success(), "无法读取桌面资源");
    }
}
