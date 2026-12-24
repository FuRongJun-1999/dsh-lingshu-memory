use lingshu_native::Session;
use serde_json::json;
const NOW: &str = "2026-12-24T22:05:00+08:00";

/// 功能名：验证练习库与原实现的版本、证据和遗忘试算。适用条件：固定时间。
/// 子功能：核对版本、独立依据、保留成本与改期。不适用条件：不读取真实内容。
#[test]
fn projected_demo() {
    let mut s = Session::practice_at(NOW).unwrap();
    let d = s.request(json!({"op":"state"})).unwrap();
    assert_eq!(
        d["head"],
        "c050b56f4cf1f4759750d97607bfd9d18a848bbf2c415c92a7e887b33e781511"
    );
    let rows = d["records"].as_array().unwrap();
    assert_eq!(rows.len(), 25);
    let pick = |k: &str| rows.iter().find(|r| r["id"] == k).unwrap();
    assert_eq!(pick("club-old")["state"], "superseded");
    assert_eq!(
        pick("delivery")["paths"][1]["refs"],
        json!(["rule", "signed"])
    );
    assert_eq!(pick("home")["score"]["previous"], "home-old");
    assert_eq!(d["day"]["strongest"], json!(["sky"]));
    assert_eq!(d["day"]["impact"]["minutes"], 29.0);
    let a = s
        .request(
            json!({"op":"omit","head":d["head"],"config":d["config"],"ids":["readback","signed"]}),
        )
        .unwrap();
    assert_eq!(
        a["impact"]["lost"],
        json!(["delivery", "readback", "signed"])
    );
    assert_eq!(a["impact"]["minutes"], 15.0);
    let past = s
        .request(json!({"op":"state","at":"2026-12-23","known":"2026-12-23"}))
        .unwrap();
    assert!(
        past["records"]
            .as_array()
            .unwrap()
            .iter()
            .any(|r| r["id"] == "club-old" && r["state"] == "live")
    );
}

/// 功能名：验证配置版本、撤回与暂停对历史视图的约束。适用条件：练习资料库。
/// 子功能：模拟原件撤回、过期请求与暂停。不适用条件：不允许绕过确认。
#[test]
fn stale_and_hidden() {
    let mut s = Session::practice_at(NOW).unwrap();
    let d = s.request(json!({"op":"state"})).unwrap();
    let cfg = &d["config"];
    let q = json!({"op":"detail","config":cfg,"head":d["head"],"id":"owner"});
    assert!(
        s.request(q.clone()).unwrap()["body"]
            .as_str()
            .unwrap()
            .contains("小满")
    );
    s.request(json!({"op":"write","expected":d["head"],"config":cfg,"token":"forget","change":{"op":"withdraw","target":"owner"}})).unwrap();
    assert!(s.request(q).is_err());
    let past = s
        .request(json!({"op":"state","at":"2026-12-23","known":"2026-12-23"}))
        .unwrap();
    assert!(
        !past["records"]
            .as_array()
            .unwrap()
            .iter()
            .any(|r| r["id"] == "owner")
    );
    s.request(json!({"op":"configure","config":cfg,"paused":true,"enabled":["diary"]}))
        .unwrap();
    assert!(
        s.request(json!({"op":"state"}))
            .unwrap()
            .get("records")
            .is_none()
    );
    assert!(
        s.request(json!({"op":"detail","config":cfg,"head":past["head"],"id":"club"}))
            .is_err()
    );
}

/// 功能名：核对周报排序与技能归纳。适用条件：内置 25 条合成记录。
/// 子功能：检查三部件结果、独立来源数、预算、迁移失败。不适用条件：不是召回效果评测。
#[test]
fn ranking() {
    let mut s = Session::practice_at(NOW).unwrap();
    let x = s.request(json!({"op":"state"})).unwrap();
    let q =
        json!({"op":"find","config":x["config"],"head":x["head"],"phrase":"周报","history":false});
    let result = s.request(q.clone()).unwrap();
    assert_eq!(
        result["ids"],
        json!(["owner", "delivery", "rule", "readback", "signed", "same"])
    );
    assert_eq!(result["ranked"], 24);
    assert_eq!(result["evidence_count"], 5);
    let mut small = q;
    small["bytes"] = json!(1);
    assert_eq!(s.request(small).unwrap()["ids"], json!([]));
    assert_eq!(x["skills"][0]["alternatives"], json!([7, 7, 3, 2, 1]));
    assert_eq!(x["skills"][0]["failures"], json!(["test-8"]));
    assert_eq!(x["skills"][1]["status"], "ambiguous");
}

/// 功能名：核对目录、原件和回执。适用条件：独立的练习工作台。
/// 子功能：验证目录计数、分类写入、交叉筛选、历史核对与收藏条件。不适用条件：不索引外部目录。
#[test]
fn directory() {
    let mut s = Session::practice_at(NOW).unwrap();
    let d = s.request(json!({"op":"state"})).unwrap();
    let mut q = json!({"config":d["config"],"head":d["head"],"id":"owner","op":"detail"});
    let x = s.request(q.clone()).unwrap();
    assert_eq!(x["trust"], json!({"local":"eligible","status":"offline"}));
    assert_eq!(x["filing"]["objects"], json!([]));
    q["at"] = "2026-12-23".into();
    assert_eq!(s.request(q).unwrap()["trust"]["status"], "historical");
    let cfg = &d["config"];
    let mut q = json!({"config":cfg,"head":d["head"],"op":"catalog","filters":{"include":{"part":["contacts"]}}});
    let list = s.request(q.clone()).unwrap();
    assert_eq!(list["catalog"]["total"], 24);
    assert!(list["catalog"]["selected"].as_u64().unwrap() > 0);
    assert!(
        list["catalog"]["options"]["part"]
            .as_array()
            .unwrap()
            .iter()
            .all(|a| a["count"] != 0)
    );
    q["filters"]["exclude"] = json!({"part":["contacts"]});
    assert_eq!(s.request(q), Err("filters"));
    let n = json!({"id":"new","title":"报销凭证","source":"self","body":"功能名：出行\n身份：周经理\n报销所需材料","event":"其他","part":"diary","kind":"message","occurred":NOW});
    s.request(json!({"op":"write","config":cfg,"expected":d["head"],"change":{"op":"add","note":n},"token":"new","filing":{"collections":["工作/凭证"],"tags":["票根","火车"]},"auto_file":true})).unwrap();
    let d = s.request(json!({"op":"state"})).unwrap();
    let item = s
        .request(json!({"op":"detail","config":cfg,"head":d["head"],"id":"new"}))
        .unwrap();
    assert_eq!(item["filing"]["identity"], "");
    assert_eq!(item["filing"]["function_name"], "出行");
    assert_eq!(item["filing"]["purposes"], json!(["费用核算"]));
    let filters = json!({"include":{"tag":["票根","火车"],"collection":["工作"]},"all":["tag"]});
    let recipe =
        json!({"phrase":"","history":false,"mode":"related","order":"all","filters":filters});
    s.request(json!({"op":"catalog_edit","config":cfg,"head":d["head"],"token":"save","input":{"action":"remember","name":"常用","recipe":recipe}})).unwrap();
    let d = s.request(json!({"op":"state"})).unwrap();
    let list = s
        .request(json!({"op":"catalog","config":cfg,"head":d["head"],"filters":filters}))
        .unwrap();
    assert_eq!(list["ids"], json!(["new"]));
    assert_eq!(list["catalog"]["saved"][0]["name"], "常用");
}

/// 功能名：与原版交接样本比对。适用条件：固定原文与时钟。
/// 子功能：核对最小路线、独立复核选择、交接正文和回执摘要。不适用条件：不向外发送材料。
#[test]
fn reading_handover() {
    let mut s = Session::practice_at(NOW).unwrap();
    let x = s.request(json!({"op":"state"})).unwrap();
    let mut a = json!({"op":"reading","targets":["delivery"],"items":12,"capacity":4096,"head":x["head"],"config":x["config"]});
    let r = s.request(a.clone()).unwrap();
    assert_eq!(r["body_bytes"], 216);
    assert_eq!(r["examined"], 2);
    assert_eq!(r["steps"][2]["via"], json!(["rule", "signed"]));
    a["picked"] = json!(["delivery"]);
    assert_eq!(s.request(a.clone()), Err("selection"));
    a["picked"] = json!(["rule", "signed", "delivery"]);
    assert_eq!(
        s.request(a).unwrap()["originals"].as_array().unwrap().len(),
        3
    );
    let mut b = json!({"op":"bundle","reads":3,"signed":true,"phrase":"周报交接","bytes":4096,"head":x["head"],"config":x["config"]});
    let q = s.request(b.clone()).unwrap();
    assert_eq!(q["nodes"][0]["state"], "found");
    assert_eq!(q["nodes"][3]["hits"], json!(["signed"]));
    assert_eq!(q["receipts"][1]["omitted"], 2);
    b["op"] = "packet".into();
    b["picked"] = json!(["rule", "signed", "owner"]);
    b["capacity"] = 4096.into();
    let x = s.request(b.clone()).unwrap();
    assert_eq!(x["bytes_used"], 1182);
    assert_eq!(
        x["request_digest"],
        "0556e575ac81bc2b2c9660c3dec56a0e1a6f6be21273dfd90b089e97fdfe9efb"
    );
    b["reads"] = 2.into();
    assert_eq!(s.request(b).unwrap()["status"], "blocked");
}

/// 功能名：无效时刻和重试保护。适用条件：规划编辑。
/// 子功能：拒绝二十四时、确认旧标记重放和新内容冲突。不适用条件：不把非法日期滚动到次日。
#[test]
fn schedule_atomic() {
    let mut s = Session::practice_at(NOW).unwrap();
    let x = s.request(json!({"op":"state"})).unwrap();
    let mut q = json!({"op":"work","config":x["config"],"head":x["head"],"input":{"action":"new_plan","event":"例会","title":"检查","kind":"goal","settings":{"day":"2026-12-25","time":"24:00"},"token":"once"}});
    assert_eq!(s.request(q.clone()), Err("plan_date"));
    assert_eq!(s.request(json!({"op":"state"})).unwrap()["head"], x["head"]);
    q["input"]["settings"]["time"] = "23:59".into();
    assert_eq!(s.request(q.clone()).unwrap()["duplicate"], false);
    assert_eq!(s.request(q.clone()).unwrap()["duplicate"], true);
    q["input"]["title"] = "不同内容".into();
    assert_eq!(s.request(q), Err("token_conflict"));
}

/// 功能名：核对活动记录可选持久化与异常隔离。适用条件：两个独立窗口打开同一临时库。
/// 子功能：拒绝旧版本和损坏侧文件，暂停后保留记录，清空时不动事实。不适用条件：不访问个人目录。
#[test]
fn heat_is_opt_in_and_isolated() {
    use lingshu_native::Journal;
    use std::fs;
    let d = tempfile::tempdir().unwrap();
    let j = Journal::create(d.path()).unwrap();
    let p = d.path().join("search-activity.json");
    let mut a = Session::from_store(j.clone()).unwrap();
    let first = a.request(json!({"op":"state"})).unwrap();
    let head = &first["head"];
    assert_eq!(
        first["heat"],
        json!({"enabled":false,"available":true,"persistent":true,"epoch":"initial"})
    );
    assert!(!p.exists());
    let req = |config: &serde_json::Value, x: serde_json::Value| json!({"op":"heat","config":config,"head":head,"input":x});
    let on = a
        .request(req(
            &first["config"],
            json!({"action":"enable","epoch":"initial"}),
        ))
        .unwrap();
    let mut b = Session::from_store(Journal::open(d.path()).unwrap()).unwrap();
    let fresh = b.request(json!({"op":"state"})).unwrap();
    assert_eq!(fresh["heat"], on);
    let demand = req(
        &first["config"],
        json!({"action":"search","epoch":on["epoch"],"warm":true,"token":"row1","query":{"phrase":"资料","mode":"related","order":"all","limit":10,"bytes":4096,"filters":{}}}),
    );
    assert_eq!(a.request(demand.clone()).unwrap()["outcome"], "miss");
    let seen = b
        .request(req(&fresh["config"], json!({"action":"inspect"})))
        .unwrap();
    assert_eq!(seen["recent"][0]["id"], "row1");
    let paused = b
        .request(req(
            &fresh["config"],
            json!({"action":"pause","epoch":on["epoch"]}),
        ))
        .unwrap();
    assert_eq!(a.request(demand).unwrap_err(), "heat_changed");
    a.request(req(
        &first["config"],
        json!({"action":"clear","epoch":paused["epoch"]}),
    ))
    .unwrap();
    assert!(!fs::read_to_string(&p).unwrap().contains("资料"));
    assert_eq!(j.read().unwrap().head, *head);
    for bytes in [
        vec![b' '; 6 * 1024 * 1024 + 1],
        b"{}".to_vec(),
        b"{\"epoch\":\"1\",\"epoch\":\"2\"}".to_vec(),
    ] {
        fs::write(&p, &bytes).unwrap();
        let actual = b.request(json!({"op":"state"})).unwrap();
        assert_eq!(
            actual["heat"],
            json!({"available":false,"enabled":false,"persistent":true})
        );
        assert_eq!(actual["head"], *head);
        assert_eq!(
            b.request(req(&fresh["config"], json!({"action":"inspect"})))
                .unwrap_err(),
            "heat_data"
        );
        assert_eq!(fs::read(&p).unwrap(), bytes);
    }
}
