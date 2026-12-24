//! 以临时私账和隔离受管配置验证会话边界。
use lingshu_native::{
    access,
    dsh::{self, Channel, StaticOptions, binding},
    managed,
};
use serde_json::{Value as V, json};
use std::fs;

#[test]
fn private_identity_and_idempotent_retry() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    for s in ["s", "S"] {
        let p = dsh::directory(root, s).unwrap();
        dsh::initialize(&p).unwrap();
        assert_eq!(dsh::initialize(&p), Err("occupied"));
    }
    assert!(dsh::directory(root, "../S").is_err());
    let mut writer = Channel::open(
        root,
        "s",
        StaticOptions {
            writable: true,
            auto_file: true,
            writer_role: "导游",
            ..Default::default()
        },
    )
    .unwrap();
    let data = json!({"token":"one","content":"七点开馆。","recall":{"function_name":"展馆日程","aliases":["展厅"]}});
    let first = writer.call("memory_write", &data).unwrap();
    assert_eq!(first["duplicate"], false);
    assert_eq!(
        writer.call("memory_write", &data).unwrap()["duplicate"],
        true
    );
    assert!(
        writer
            .call(
                "memory_write",
                &json!({"token":"one","content":"八点开馆。"})
            )
            .is_err()
    );
    let query = json!({"id":first["id"]});
    assert_eq!(
        writer.call("memory_get", &query).unwrap()["hits"]
            .as_array()
            .unwrap()
            .len(),
        1
    );
    assert_eq!(
        writer
            .call("memory_read", &json!({"query":"展厅"}))
            .unwrap()["hits"][0]["id"],
        first["id"]
    );
    let mut other = Channel::open(root, "S", StaticOptions::default()).unwrap();
    assert!(other.call("memory_write", &data).is_err());
    assert_eq!(other.call("memory_get", &query).unwrap()["hits"], json!([]));
    fs::write(root.join(access::TABLE), b"{}").unwrap();
    assert_eq!(
        writer.call("memory_write", &data),
        Err("managed_access_required")
    );
    assert_eq!(
        other.call("memory_get", &query),
        Err("managed_access_required")
    );
}

/// 功能名：限制宿主版本。适用条件：临时空目录或伪装版本。
/// 子功能：在自检启动 Node 之前检查嵌套包版本，拒绝相近版本。不适用条件：实际宿主联调单独执行。
#[test]
fn unsupported_host_version() {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("package.json"),
        r#"{"version":"0.3.0-rc.5"}"#,
    )
    .unwrap();
    let nested = dir.path().join("node_modules/@deepseek-ai/dsh");
    fs::create_dir_all(&nested).unwrap();
    for text in ["{", "[]", "{}", r#"{"version":"0.3.0-rc.50"}"#] {
        fs::write(nested.join("package.json"), text).unwrap();
        assert_eq!(binding::exercise(dir.path()), Err("version"));
    }
    fs::write(nested.join("package.json"), r#"{"version":"0.3.0-rc.5"}"#).unwrap();
    assert_eq!(
        binding::exercise_package(dir.path(), Some(dir.path())),
        Err("npm_package")
    );
}

#[test]
fn binding_requires_independent_file_and_current_grant() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("demo.lsbind");
    let home = dir.path().join("account");
    fs::create_dir(&home).unwrap();
    let mut table = json!({"revision":1,"account":"demo","status":"current","public":false,
        "sessions":{"w":"writer","r":"judge"},"identities":[],"projects":{"P":["w","r"]},"shares":{},"withdrawn":{},
        "rights":{"project:P":{"write":["w"],"review":["r"]}}});
    let issue =
        |t: &V, prev: &V| access::issue(&home, t, prev, None, false, true, || Ok(())).unwrap();
    let first = issue(&table, &V::Null);
    managed::initialize(&home, &first.stamp).unwrap();
    let prepare = |path: &std::path::Path| {
        binding::prepare(path, &home, "demo", "writer", "w", "project:P", true)
    };
    assert!(prepare(&home.join("inside")).is_err());
    let hash = prepare(&file).unwrap();
    assert_eq!(prepare(&file), Err("binding_exists"));
    assert_eq!(binding::descriptor(&file).unwrap()["bindingSha256"], hash);
    let raw = fs::read(&file).unwrap();
    let mut changed = raw.clone();
    changed.push(b' ');
    fs::write(&file, changed).unwrap();
    assert!(binding::descriptor(&file).is_err());
    fs::write(&file, raw).unwrap();
    table["revision"] = 2.into();
    table["rights"]["project:P"]["write"] = json!([]);
    issue(&table, &first.stamp.into());
    assert!(binding::descriptor(&file).is_err());
    assert!(prepare(&dir.path().join("new")).is_err());
}
