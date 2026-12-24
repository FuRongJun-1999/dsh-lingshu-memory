//! 合成对照只在开发机显式执行。测试不加载其他语言解释器。
use lingshu_native::Session;
use serde_json::{Value as V, json};
use std::fmt::Write;
use std::path::Path;

mod common;
use common::diff;
/// 功能名：逐条重放旧版合成操作。适用条件：已在仓库运行对照样本生成脚本。
/// 子功能：独立运行每个场景，核对可见字段、拒绝原因和写入批次。不适用条件：不载入私有内容。
#[test]
#[ignore = "运行 scripts/verify_native_studio.py 后显式验收"]
fn parity() {
    let file = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/oracle.json");
    let cases: V = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
    let mut errors = String::new();
    let mut total = 0;
    for case in cases.as_array().unwrap() {
        let mut desk = Session::practice_at(case["time"].as_str().unwrap()).unwrap();
        let mut config = desk.request(json!({"op":"state"})).unwrap()["config"].clone();
        for (idx, step) in case["steps"].as_array().unwrap().iter().enumerate() {
            total += 1;
            let mut q = step["query"].clone();
            if q["op"] != "state" {
                q["config"] = config.clone()
            }
            let out = desk.request(q.clone());
            let actual = match out {
                Ok(mut v) => {
                    if let Some(c) = v.get("config") {
                        config = c.clone()
                    }
                    if let Some(obj) = v.as_object_mut() {
                        obj.retain(|k, _| {
                            k != "config"
                                && step["only"]
                                    .as_array()
                                    .is_none_or(|a| a.iter().any(|p| p == k))
                        });
                    }
                    json!({"result":v})
                }
                Err(e) => json!({"error":e}),
            };
            let expected = if let Some(e) = step.get("error") {
                json!({"error":e})
            } else {
                json!({"result":step["result"]})
            };
            if let Some(msg) = diff(&expected, &actual, "") {
                let _ = writeln!(
                    &mut errors,
                    "{} #{} {} {} {}",
                    case["name"], idx, q["op"], q["input"]["action"], msg
                );
            }
        }
    }
    println!("合成对照 {total} 步，差异 {} 处。", errors.lines().count());
    assert!(errors.is_empty(), "\n{errors}");
}
