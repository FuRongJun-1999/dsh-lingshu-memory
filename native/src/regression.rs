//! 只在显式运行合成对照时加载仓库测试数据。
use crate::{Ledger, Session, instant};
use serde_json::{Value as V, json};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader},
    path::Path,
};
#[path = "../tests/common/mod.rs"]
mod oracle;
/// 功能名：重演仓库持有人工作流测试。适用条件：已运行对照采集脚本。
/// 子功能：每次从原操作前的独立链重建内存会话，核对全部输出。不适用条件：不将测试快照嵌入应用。
#[test]
#[ignore = "先运行 scripts/verify_native_workflows.py"]
fn compare_workflows() {
    let filename = if std::env::var_os("LINGSHU_PROBES").is_some() {
        "probes.jsonl"
    } else {
        "workflows.jsonl"
    };
    let path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../.work")
        .join(filename);
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut logs = HashMap::new();
    let mut problems = vec![];
    let mut total = 0;
    for (index, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let line = line.unwrap();
        if line.is_empty() {
            continue;
        }
        let row: V = serde_json::from_str(&line).unwrap();
        if row["format"] == "lingshu/1" {
            logs.insert(row["head"].as_str().unwrap().to_owned(), row);
            continue;
        }
        let name = row["case"].as_str().unwrap();
        let action = row["query"]["action"].as_str().unwrap();
        if !filter
            .split(',')
            .any(|s| s.is_empty() || name.starts_with(s) || action == s)
        {
            continue;
        }
        total += 1;
        let base = &logs[row["ledger"].as_str().unwrap()];
        let mut log = Ledger::new(base["scope"].clone()).unwrap();
        let mut invalid = None;
        for b in base["commits"].as_array().unwrap() {
            if let Err(e) = log.replay(b) {
                invalid = Some(e);
                break;
            }
        }
        let actual = if let Some(err) = invalid {
            json!({"ledger_error":err})
        } else {
            assert_eq!(log.head, row["ledger"]);
            let mut s = Session::from_memory(log);
            s.parts = serde_json::from_value(row["parts"].clone()).unwrap();
            let now = instant(row["time"].as_str().unwrap()).unwrap();
            let r = s.work(&row["query"], row["expected"].as_str().unwrap_or(""), now);
            match r {
                Ok(v) => json!({"result":v}),
                Err(e) => json!({"error":e}),
            }
        };
        if let Some(msg) = oracle::diff(&row["answer"], &actual, "") {
            problems.push(format!("差异 {} {} {} {}", index + 1, action, name, msg));
        }
    }
    println!("工作流对照 {total} 次，差异 {} 处。", problems.len());
    assert!(total > 0);
    assert!(problems.is_empty(), "\n{}", problems.join("\n"));
}

/// 功能名：重放有先后关系的内存会话。适用条件：原生和旧版使用同批合成请求。
/// 子功能：映射随机版本，保留旧票据以覆盖失效和复用边界。不适用条件：不使用真实会话或时钟。
#[test]
#[ignore = "先运行 scripts/verify_native_sessions.py"]
fn compare_sessions() {
    use crate::codec::val;
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/sessions.jsonl");
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut logs = HashMap::new();
    let mut sessions = HashMap::<u64, Session>::new();
    let mut epochs = HashMap::<String, V>::new();
    let mut problems = vec![];
    let mut total = 0;
    for (index, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let row: V = serde_json::from_str(&line.unwrap()).unwrap();
        if row["format"] == "lingshu/1" {
            let mut log = Ledger::new(row["scope"].clone()).unwrap();
            for b in row["commits"].as_array().unwrap() {
                log.replay(b).unwrap()
            }
            assert_eq!(log.head, row["head"]);
            logs.insert(log.head.clone(), log);
            continue;
        }
        let name = val(&row["case"]);
        if !filter.split(',').any(|s| name.starts_with(s)) {
            continue;
        }
        let id = row["session"].as_u64().unwrap();
        let log = &logs[val(&row["ledger"])];
        let s = sessions
            .entry(id)
            .or_insert_with(|| Session::from_memory(log.clone()));
        if s.log.head != log.head {
            s.log = log.clone()
        }
        s.prepare_replay(&row);
        let mut req = row["query"].clone();
        let op = val(&row["query"]["op"]);
        if let Some(epoch) = epochs.get(val(&req["input"]["epoch"])) {
            req["input"]["epoch"] = epoch.clone()
        }
        let want = &row["answer"];
        let out = match s.request(req) {
            Ok(mut v) => {
                if op == "configure" && v["config"].is_string() && v["config"] != row["config"] {
                    v["config"] = want["result"]["config"].clone()
                }
                let x = if op == "state" {
                    v.get_mut("heat")
                } else {
                    Some(&mut v)
                };
                let expected = if op == "state" {
                    &want["result"]["heat"]
                } else {
                    &want["result"]
                };
                if let Some(m) = x
                    && let Some(e) = expected["epoch"].as_str()
                    && e != "initial"
                    && m["epoch"].is_string()
                    && m["epoch"] != "initial"
                {
                    let epoch = epochs.entry(e.into()).or_insert_with(|| m["epoch"].clone());
                    if *epoch == m["epoch"] {
                        m["epoch"] = json!(e)
                    }
                }
                json!({"result":v})
            }
            Err(e) => json!({"error":e}),
        };
        total += 1;
        if let Some(msg) = oracle::diff(want, &out, "") {
            problems.push(format!("差异 {} {} {} {}", index + 1, op, name, msg))
        }
    }
    println!("会话对照 {total} 次，差异 {} 处。", problems.len());
    assert!(total > 0);
    assert!(problems.is_empty(), "\n{}", problems.join("\n"));
}

/// 功能名：重演同一条检索线索在整批原文上的分数。适用条件：只读合成检索题。
/// 子功能：一并比较静默、日期与对话的完整交付。不适用条件：不向外部模型转发文本。
#[test]
#[ignore = "先运行 scripts/verify_native_recall.py"]
fn compare_recall() {
    use crate::codec::{array, val};
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/recall.jsonl");
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut problems = vec![];
    let mut total = 0;
    for (index, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let row: V = serde_json::from_str(&line.unwrap()).unwrap();
        let name = val(&row["case"]);
        let action = val(&row["action"]);
        if !filter
            .split(',')
            .any(|f| f.is_empty() || f == action || name.starts_with(f))
        {
            continue;
        }
        let q = &row["query"];
        let mut compare = |actual: &V, want: &V, key: &str| {
            total += 1;
            if let Some(msg) = oracle::diff(want, actual, key) {
                problems.push(format!("差异 {} {} {} {}", index + 1, action, name, msg));
            }
        };
        match action {
            "cue" => {
                let query = crate::recall::CueQuery::new(val(q));
                for (i, case) in array(&row["result"]).unwrap().iter().enumerate() {
                    let n = query.score(val(&case[0]), &case[1], array(&case[2]).unwrap());
                    compare(&json!(n), &case[3], &format!("原文 {i}"));
                }
            }
            "index" | "due" | "association" | "lookup" => compare(
                &crate::chat::index::compare(q, action).unwrap(),
                &row["result"],
                "",
            ),
            "chat" => compare(&crate::chat::compare(q).unwrap(), &row["result"], ""),
            "dates" => {
                use crate::codec::day;
                let lunar = |y: i32, m: u32, d: u32| {
                    array(&q["lunar"])
                        .ok()?
                        .iter()
                        .find(|p| p[0] == y && p[1] == m && p[2] == d)
                        .and_then(|p| day(val(&p[3])).ok())
                };
                let dates = crate::chat_dates::cues(
                    val(&q["user"]),
                    day(val(&q["spoken"])).unwrap(),
                    val(&q["assistant"]),
                    Some(&lunar),
                );
                compare(&json!(dates), &row["result"], "")
            }
            "signal" => compare(
                &json!(crate::signals::interpret(val(q))),
                &row["result"],
                "",
            ),
            _ => panic!("未识别的对照类别 {action}"),
        }
    }
    println!("检索对照 {total} 次，差异 {} 处。", problems.len());
    assert!(total > 0);
    assert!(
        problems.is_empty(),
        "\n{}",
        problems
            .iter()
            .take(200)
            .cloned()
            .collect::<Vec<_>>()
            .join("\n")
    );
}

/// 功能名：重放同一多轮会话中的授权、候选和预算。适用条件：仓库内置合成用例。
/// 子功能：检查引用顺序、双重授权、原文、代价及缓存失效。不适用条件：不使用真实用户资料。
#[test]
#[ignore = "先运行 scripts/verify_native_turns.py"]
fn compare_turns() {
    use crate::{
        Result,
        codec::*,
        turns::{Cost, Permission, Router, Source},
        verification,
    };
    struct Probe<'a> {
        log: &'a Ledger,
        available: bool,
        changed: bool,
        paused: bool,
    }
    impl Source for Probe<'_> {
        fn active(&self) -> Result<()> {
            crate::check(!self.paused, "paused")
        }
        fn scope(&self) -> &V {
            &self.log.scope
        }
        fn hint(&self) -> Result<Option<String>> {
            Ok(Some(self.log.head.clone()))
        }
        fn available(&self) -> bool {
            self.available
        }
        fn load(&self, c: &mut Cost) -> Result<std::borrow::Cow<'_, Ledger>> {
            if self.changed && c.reads > 1 {
                let mut newer = self.log.clone();
                newer.head = "changed".into();
                return Ok(std::borrow::Cow::Owned(newer));
            }
            Ok(std::borrow::Cow::Borrowed(self.log))
        }
    }
    struct Calls<'a> {
        row: &'a V,
        actual: Vec<V>,
    }
    impl Permission for Calls<'_> {
        fn authorize(&mut self, _: &V, _: &V, _: &[String]) -> bool {
            let yes = self.row["calls"][self.actual.len()][1] == true;
            self.actual.push(json!(["authorize", yes]));
            yes
        }
        fn permit(&mut self, _: &V, c: &str, refs: &[String]) -> bool {
            let yes = self.row["calls"][self.actual.len()][1] == true;
            self.actual.push(json!(["permit", yes, c, refs]));
            yes
        }
        fn metered(&self) -> bool {
            self.row["metered"] == true
        }
        fn count_tokens(&mut self, _: &str) -> Result<usize> {
            let value = &self.row["calls"][self.actual.len()][1];
            self.actual.push(json!(["count_tokens", value]));
            value.as_u64().map(|n| n as usize).ok_or("meter")
        }
    }
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/turns.jsonl");
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut routers = HashMap::<u64, Router>::new();
    let mut logs = HashMap::new();
    let mut total = 0;
    let mut errors = vec![];
    for (i, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let row: V = serde_json::from_str(&line.unwrap()).unwrap();
        if row["format"] == "lingshu/1" {
            let mut log = Ledger::new(row["scope"].clone()).unwrap();
            for b in array(&row["commits"]).unwrap() {
                log.replay(b).unwrap()
            }
            logs.insert(log.head.clone(), log);
            continue;
        }
        if !filter
            .split(',')
            .any(|k| k.is_empty() || row["kind"] == k || val(&row["case"]).contains(k))
        {
            continue;
        }
        total += 1;
        let log = &logs[val(&row["ledger"])];
        let source = Probe {
            log,
            available: row["available"] != false,
            changed: row["changed"] == true,
            paused: row["paused"] == true,
        };
        let mut auth = Calls {
            row: &row,
            actual: vec![],
        };
        let mut cost = Cost::from_request(&row["query"]).unwrap();
        let result = if row["kind"] == "turn" {
            let router = routers.entry(row["ident"].as_u64().unwrap()).or_default();
            router.replay(&source, &row, &mut auth, &mut cost)
        } else {
            let parts: Vec<String> = serde_json::from_value(row["parts"].clone()).unwrap();
            verification::verify(
                &source,
                &parts,
                &row["query"],
                instant(val(&row["time"])).unwrap(),
                row["expected"].as_str(),
                &mut auth,
                (
                    row["limit"].as_u64().unwrap() as usize,
                    row["tokens"].as_u64().map(|x| x as usize),
                ),
            )
        };
        let actual = json!({"result":result.as_ref().ok(),"error":result.as_ref().err(),"calls":auth.actual,"cost":(row["kind"]=="turn").then_some(cost)});
        let expected = pick(&row, &["result", "error", "calls", "cost"]);
        if let Some(msg) = oracle::diff(&expected, &actual, "") {
            errors.push(format!("差异 {} {} {}", i + 1, val(&row["case"]), msg));
        }
    }
    println!("多轮对照 {total} 次，差异 {} 处。", errors.len());
    assert!(total > 0);
    assert!(errors.is_empty(), "\n{}", errors.join("\n"));
}

/// 功能名：交叉核对项目回查与回执。适用条件：已生成仓库的合成对照。
/// 子功能：逐条比较给宿主的版本依据、引用和单轮结果。不适用条件：不运行模型客户端。
#[test]
#[ignore = "先运行 scripts/verify_native_codex.py"]
fn compare_codex() {
    use crate::{
        Result,
        codec::*,
        project, receipt,
        turns::{Cost, Source},
    };
    use std::{borrow::Cow, cell::Cell};
    struct Probe<'a> {
        log: &'a Ledger,
        changed: Cell<bool>,
    }
    impl Source for Probe<'_> {
        fn scope(&self) -> &V {
            &self.log.scope
        }
        fn load(&self, _: &mut Cost) -> Result<Cow<'_, Ledger>> {
            if self.changed.replace(false) {
                let mut copy = self.log.clone();
                copy.head = "before".into();
                return Ok(Cow::Owned(copy));
            }
            Ok(Cow::Borrowed(self.log))
        }
    }
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/codex.jsonl");
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut total = 0;
    let mut errors = vec![];
    let mut logs = HashMap::new();
    for (i, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let row: V = serde_json::from_str(&line.unwrap()).unwrap();
        if row["format"] == "lingshu/1" {
            let mut log = Ledger::new(row["scope"].clone()).unwrap();
            for b in array(&row["commits"]).unwrap() {
                log.replay(b).unwrap()
            }
            logs.insert(log.head.clone(), log);
            continue;
        }
        if !filter
            .split(',')
            .any(|k| k.is_empty() || row["kind"] == k || val(&row["case"]).contains(k))
        {
            continue;
        }
        total += 1;
        let o = &row["options"];
        let result = if row["kind"] == "read" {
            let source = Probe {
                log: &logs[val(&row["ledger"])],
                changed: Cell::new(row["changed"] == true),
            };
            let parts: Vec<String> = serde_json::from_value(row["parts"].clone()).unwrap();
            let mut proofs = vec![];
            let mut resolve = |subject: &V| -> Result<V> {
                let receipt = &row["proofs"][proofs.len()][1];
                proofs.push(json!([subject, receipt]));
                Ok(receipt.clone())
            };
            let mut recent = row["recent"].as_array().map(|records| {
                let mut recent = crate::heat::Recent::default();
                for record in records {
                    recent.push(val(&record[0]), instant(val(&record[1])).unwrap());
                }
                crate::value_route::Routing {
                    recent,
                    ..Default::default()
                }
            });
            let output = project::recall_with_recent(
                &source,
                &parts,
                o,
                instant(val(&o["now"])).unwrap(),
                if row["reviewed"] == true {
                    Some(&mut resolve)
                } else {
                    None
                },
                recent.as_mut(),
            );
            if let Some(msg) = oracle::diff(&row["proofs"], &json!(proofs), "") {
                errors.push(format!("差异 {} 复核主体 {}", i + 1, msg))
            }
            output
        } else {
            let hex = val(&row["raw"]);
            let raw = (0..hex.len())
                .step_by(2)
                .map(|k| u8::from_str_radix(&hex[k..k + 2], 16).unwrap())
                .collect::<Vec<u8>>();
            let tool = val(&row["tool"]);
            let expected = val(&row["expected"]);
            if row["kind"] == "log" {
                Ok(receipt::verify(
                    &raw,
                    expected,
                    tool,
                    o["episode"] == true,
                    o["questions"] == true,
                ))
            } else {
                receipt::resolve(
                    &raw,
                    expected,
                    tool,
                    o["max_bytes"].as_u64().unwrap_or_default() as usize,
                )
            }
        };
        let actual = json!({"result":result.as_ref().ok(),"error":result.as_ref().err()});
        if let Some(msg) = oracle::diff(&pick(&row, &["result", "error"]), &actual, "") {
            errors.push(format!("差异 {} {} {}", i + 1, val(&row["case"]), msg))
        }
    }
    println!("项目调阅对照 {total} 次，差异 {} 处。", errors.len());
    assert!(total > 0);
    assert!(errors.is_empty(), "\n{}", errors.join("\n"));
}

fn compare_cases(name: &str, label: &str, mut run: impl FnMut(&V) -> crate::Result<V>) {
    use crate::codec::*;
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join(format!("../.work/{name}.jsonl"));
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let mut total = 0;
    let mut errors = vec![];
    for (i, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let row: V = serde_json::from_str(&line.unwrap()).unwrap();
        if !filter.split(',').any(|k| {
            k.is_empty()
                || row["kind"] == k
                || k.strip_prefix('=').is_some_and(|n| {
                    row["kind"] == n || row["kind"] == "plan" && row["args"]["action"] == n
                })
                || val(&row["case"]).contains(k)
        }) {
            continue;
        }
        total += 1;
        let result = run(&row);
        let actual = json!({"result":result.as_ref().ok(),"error":result.as_ref().err()});
        if let Some(msg) = oracle::diff(&pick(&row, &["result", "error"]), &actual, "") {
            errors.push(format!("差异 {} {} {}", i + 1, val(&row["case"]), msg))
        }
    }
    println!("{label}对照 {total} 次，差异 {} 处。", errors.len());
    assert!(total > 0);
    assert!(errors.is_empty(), "\n{}", errors.join("\n"));
}

#[test]
#[ignore = "先运行 scripts/verify_native_access.py"]
fn compare_access() {
    use crate::{
        access::{Policy, plan},
        codec::val,
    };
    compare_cases("access", "授权", |row| {
        if row["kind"] == "plan" {
            plan::compile(
                &row["base"],
                &row["draft"],
                val(&row["holder"]),
                val(&row["fingerprint"]),
                val(&row["at"]),
            )
        } else {
            let t = &row["table"];
            let p = Policy::parse(t, val(&row["stamp"]), row["issued"] == true)?;
            Ok(
                json!({"audiences":p.audiences,"maintainers":p.maintainers,"rows":plan::rows(t)?,"rights":p.rights}),
            )
        }
    })
}

#[test]
#[ignore = "先运行 scripts/verify_native_records.py"]
fn compare_records() {
    use crate::{
        codec::*,
        managed::{documents, model},
    };
    compare_cases("records", "受管版本", |r| match val(&r["kind"]) {
        "revision" => model::revision(
            &serde_json::from_value(r["reader"].clone()).unwrap(),
            val(&r["action"]),
            &r["data"],
            instant(val(&r["now"]))?,
            &r["previous"],
        ),
        "validate_request" => {
            model::validate_request(val(&r["action"]), &r["data"]).map(|_| V::Null)
        }
        "present" => model::present(
            &r["identity"],
            &r["entry"],
            val(&r["version"]),
            r["detail"] == true,
        ),
        "decode_entry" => documents::decode(&r["blob"]),
        _ => panic!(),
    })
}

#[test]
#[ignore = "先运行 scripts/verify_native_dsh.py"]
fn compare_dsh() {
    use crate::{
        Result,
        codec::*,
        dsh::read::{Limits, Page, Reader, Source},
    };
    let filter = std::env::var("LINGSHU_TEST_FILTER").unwrap_or_default();
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../.work/dsh.jsonl");
    let mut logs = HashMap::new();
    let mut total = 0;
    let mut errors = vec![];
    for (i, line) in BufReader::new(std::fs::File::open(path).unwrap())
        .lines()
        .enumerate()
    {
        let r: V = serde_json::from_str(&line.unwrap()).unwrap();
        if r["format"] == "lingshu/1" {
            let mut log = Ledger::new(r["scope"].clone()).unwrap();
            for b in array(&r["commits"]).unwrap() {
                log.replay(b).unwrap()
            }
            logs.insert(log.head.clone(), log);
            continue;
        }
        if !filter
            .split(',')
            .any(|k| k.is_empty() || r["kind"] == k || val(&r["case"]).contains(k))
        {
            continue;
        }
        total += 1;
        let answer = (|| -> Result<V> {
            if r["kind"] == "review" {
                let at = instant(val(&r["at"]))?;
                let v = crate::dsh::view(&logs[val(&r["ledger"])], at, at)?;
                let denied = serde_json::from_value(r["denied"].clone()).unwrap();
                let ctx = crate::dsh::review::Context {
                    scope: val(&r["scope"]),
                    namespace: val(&r["namespace"]),
                    account: val(&r["account"]),
                    stamp: val(&r["stamp"]),
                    denied: &denied,
                };
                let output = ctx.run(&v, &r["args"])?;
                crate::check(r["stamp"] == r["after"], "stale_access")?;
                return Ok(output);
            }
            let kw = &r["kw"];
            let l = &kw["limits"];
            let sources = array(&r["sources"])?
                .iter()
                .map(|s| Source {
                    scope: val(&s["scope"]).into(),
                    namespace: val(&s["namespace"]).into(),
                    engine: &logs[val(&s["ledger"])],
                    transfers: serde_json::from_value(s["transfers"].clone()).unwrap(),
                    transfer_head: s["transfer_head"].as_str().map(str::to_owned),
                    ticket: s["ticket"].as_str().map(str::to_owned),
                })
                .collect::<Vec<_>>();
            let withdrawn = serde_json::from_value(l["withdrawn"].clone()).unwrap_or_default();
            let selection: Option<std::collections::BTreeMap<String, crate::view::Keys>> =
                serde_json::from_value(l["selection"].clone()).unwrap();
            let limits = (!l.is_null()).then_some(Limits {
                account: val(&l["account"]),
                withdrawn: &withdrawn,
                selection: selection.as_ref(),
            });
            let h = &kw["horizon"];
            let horizon = if h.is_null() {
                None
            } else {
                Some((instant(val(&h["valid_at"]))?, instant(val(&h["known_by"]))?))
            };
            let page = Page {
                limits,
                horizon,
                previous: kw["previous"].as_str(),
                inventory: kw["inventory"] == true,
                translated: kw["translated"] == true,
                offset: kw["offset"].as_u64().unwrap_or(0) as usize,
            };
            let output = Reader::new(r["indexed"] == true).page(
                &sources,
                instant(val(&r["moment"]["valid_at"]))?,
                r["exact"] == true,
                &r["args"],
                page,
            )?;
            Ok(json!(output))
        })();
        let actual = json!({"result":answer.as_ref().ok(),"error":answer.as_ref().err()});
        if let Some(msg) = oracle::diff(&pick(&r, &["result", "error"]), &actual, "") {
            errors.push(format!("差异 {} {} {}", i + 1, val(&r["case"]), msg))
        }
    }
    println!("宿主查询对照 {total} 次，差异 {} 处。", errors.len());
    assert!(total > 0);
    assert!(errors.is_empty(), "\n{}", errors.join("\n"));
}

#[test]
#[ignore = "先运行 scripts/verify_native_legacy.py"]
fn compare_legacy() {
    use crate::{
        Result,
        codec::*,
        legacy::{self, frozen::CopySpec},
    };
    use std::{fs, io::Read, path::PathBuf};
    fn raw(mark: &str) -> Vec<u8> {
        assert!(fingerprint(&json!(mark)));
        let file = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../.work/legacy-data")
            .join(mark);
        let mut bytes = vec![];
        flate2::read::ZlibDecoder::new(fs::File::open(file).unwrap())
            .take(40 * 1024 * 1024 + 1)
            .read_to_end(&mut bytes)
            .unwrap();
        assert_eq!(sha(&bytes), mark);
        bytes
    }
    compare_cases("legacy", "旧件", |r| {
        let args = &r["args"];
        let kind = val(&r["kind"]);
        if kind == "shape" {
            return legacy::shape(val(&args["layer"]), &args["fm"]).map(|s| json!(s));
        }
        if kind == "header" {
            return Ok(json!(legacy::inspect_header(
                &raw(val(&args["raw"])),
                val(&args["layer"])
            )));
        }
        let lab = tempfile::tempdir().unwrap();
        let path = |name: &str| -> PathBuf {
            assert!(
                Path::new(name)
                    .components()
                    .all(|v| matches!(v, std::path::Component::Normal(_)))
            );
            lab.path().join(name)
        };
        for (name, mark) in r["files"].as_object().into_iter().flatten() {
            let file = path(name);
            if let Some(mark) = mark.as_str() {
                fs::create_dir_all(file.parent().unwrap()).unwrap();
                fs::write(file, raw(mark)).unwrap();
            } else {
                fs::create_dir_all(file).unwrap();
            }
        }
        let p = |k: &str| path(val(&args[k]));
        let result = (|| -> Result<V> {
            match kind {
                "history" | "network" => {
                    let mut files: Vec<legacy::frozen::Member> =
                        serde_json::from_value(args["files"].clone()).unwrap();
                    for m in &mut files {
                        m.path = path(m.path.to_str().unwrap());
                    }
                    if kind == "network" {
                        return legacy::inspect_network(&files);
                    }
                    let selected = serde_json::from_value(args["selected"].clone()).unwrap();
                    legacy::limited_history(
                        &files,
                        &selected,
                        None,
                        args["max_refs"].as_u64().unwrap() as usize,
                    )
                    .map(|(_, v)| v)
                }
                "managed" => {
                    let reader = &args["reader"];
                    let account = crate::managed::Records::open(
                        &p("home"),
                        val(&reader[0]),
                        val(&reader[1]),
                        val(&reader[2]),
                    )?;
                    let import = legacy::ManagedImport {
                        source: CopySpec {
                            root: &p("root"),
                            manifest: &p("manifest"),
                            digest: val(&args["checksum"]),
                        },
                        account: &account,
                        approval: &p("approval"),
                        approval_digest: val(&args["approval_digest"]),
                        batch_size: args["batch_size"].as_u64().ok_or("limits")? as usize,
                    };
                    import
                        .prepare_at(val(&args["binding_path"]))
                        .map(|(_, report)| report)
                }
                "intake" => {
                    let origin = args["origin"].as_str().map(path);
                    crate::check(
                        origin.is_some() == args["origin_digest"].is_string(),
                        "origin",
                    )?;
                    let import = legacy::Import {
                        source: CopySpec {
                            root: &p("root"),
                            manifest: &p("manifest"),
                            digest: val(&args["checksum"]),
                        },
                        home: &p("home"),
                        approval: &p("approval"),
                        approval_digest: val(&args["approval_digest"]),
                        origin: origin
                            .as_deref()
                            .map(|file| (file, val(&args["origin_digest"]))),
                    };
                    let (batch, mut report) = import.prepare_at(
                        args["limits"][0].as_u64().unwrap() as usize,
                        args["limits"][1].as_u64().unwrap() as usize,
                        val(&args["binding_path"]),
                    )?;
                    if let Some(b) = batch {
                        report["changes"] = V::Array(b.changes);
                    }
                    Ok(report)
                }
                "stage" => {
                    let join = array(&args["join"])?
                        .iter()
                        .map(|v| path(val(v)))
                        .collect::<Vec<_>>();
                    legacy::stage_with(
                        &p("manifest"),
                        val(&args["action"]),
                        args["vault"].as_str().map(path).as_deref(),
                        &join,
                        |s| {
                            crate::check(
                                args["interrupted"] != true
                                    || !s.contains(r#""format":"lingshu/1""#),
                                "interrupted",
                            )
                        },
                    )
                }
                "graph" => {
                    let opt = |k: &str| args[k].as_str().map(path);
                    legacy::inspect_graph(
                        &p("path"),
                        opt("retained").as_deref(),
                        opt("case").as_deref(),
                        opt("journal").as_deref(),
                        opt("catalog").as_deref(),
                    )
                }
                "preview" => legacy::preview(&p("path"), args["query"].as_str()),
                "compare" => {
                    let a = &args["before"];
                    let b = &args["after"];
                    let k = &args["known"];
                    legacy::reread(
                        CopySpec {
                            root: &path(val(&a["root"])),
                            manifest: &path(val(&a["manifest"])),
                            digest: val(&a["digest"]),
                        },
                        CopySpec {
                            root: &path(val(&b["root"])),
                            manifest: &path(val(&b["manifest"])),
                            digest: val(&b["digest"]),
                        },
                        (!k.is_null())
                            .then_some((path(val(&k["path"])).as_path(), val(&k["digest"]))),
                        || {
                            for (name, mark) in r["changes"].as_object().into_iter().flatten() {
                                fs::write(path(name), raw(val(mark))).unwrap();
                            }
                        },
                    )
                }
                "plan" => {
                    let num = |k: &str| args[k].as_u64().map(|n| n as usize).ok_or("limits");
                    let plan = legacy::Plan {
                        source: CopySpec {
                            root: &p("root"),
                            manifest: &p("manifest"),
                            digest: val(&args["digest"]),
                        },
                        batch: num("batch")?,
                        budget: num("budget")?,
                        sample: num("sample")?,
                        start: num("start")?,
                        stop: if args["stop"].is_null() {
                            None
                        } else {
                            Some(num("stop")?)
                        },
                        receipts: array(&args["receipts"])?
                            .iter()
                            .map(|v| path(val(v)))
                            .collect(),
                        partitions: args["compare_partitions"] == true,
                        references: args["compare_references"] == true,
                    };
                    plan.review_with_limits(
                        val(&args["action"]),
                        serde_json::from_value(args["limits"].clone()).unwrap(),
                    )
                }
                _ => panic!("无对应的旧件操作 {kind}"),
            }
        })();
        match result {
            Err(_) if r["error"] == "BLOCK" => Err("BLOCK"),
            _ => result,
        }
    })
}
