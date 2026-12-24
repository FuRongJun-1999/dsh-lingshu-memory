#![cfg(feature = "desktop")]
use serde_json::Value;
/// 功能名：验证桌面与浏览器共用资产。适用条件：桌面构建。
/// 子功能：核对中文词条、深浅色和插图。不适用条件：不代替实际窗口验收。
#[test]
fn shared_resources() {
    let data: Value =
        serde_json::from_str(include_str!(concat!(env!("OUT_DIR"), "/songjian.json"))).unwrap();
    assert_eq!(data["colors"]["pine"], "#216757");
    assert_eq!(data["colors"]["pine-night"], "#9cd3bb");
    assert!(data["landscape"].as_str().unwrap().contains("viewBox"));
    assert_eq!(data["ui"]["songjian"]["glass"], "液态玻璃");
    assert!(data["icons"]["atlas"].is_string());
}
