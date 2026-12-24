//! 只核对单轮本地 JSONL 记录。重连会清空更早的回答，材料不能授予执行权。
use crate::{Result, check, codec::*, view::Keys};
use serde_json::{Value as V, json};
pub const MAX_LOG: usize = 4 * 1024 * 1024;
enum Phase {
    Start,
    Thread,
    Turn,
    End,
}
struct Trace {
    call: Option<V>,
    message: V,
    warnings: usize,
}

fn parse(raw: &[u8]) -> Result<Trace> {
    check(raw.len() <= MAX_LOG, "invalid_log")?;
    let stream = std::str::from_utf8(raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw))
        .map_err(|_| "invalid_log")?;
    let mut phase = Phase::Start;
    let mut active = None;
    let mut trace = Trace {
        call: None,
        message: V::Null,
        warnings: 0,
    };
    check(stream.split('\n').count() <= 4096, "invalid_log")?;
    for line in stream.split('\n').filter(|s| !s.trim().is_empty()) {
        let row = strict_json(line.as_bytes())?;
        check(row.is_object(), "invalid_log")?;
        let label = val(&row["type"]);
        match (&phase, label) {
            (Phase::Start, "thread.started") => {
                check(text(&row["thread_id"], 256), "invalid_log")?;
                phase = Phase::Thread
            }
            (Phase::Thread, "turn.started") => phase = Phase::Turn,
            (Phase::Turn, "turn.completed") => {
                check(active.is_none(), "invalid_log")?;
                phase = Phase::End
            }
            (Phase::Turn, "error") => {
                check(
                    rx!(r"^Reconnecting\.\.\. [0-9]+/[0-9]+(?: |$)").is_match(val(&row["message"])),
                    "invalid_log",
                )?;
                trace.warnings += 1;
                trace.message = V::Null;
            }
            (Phase::Turn, "item.started" | "item.completed" | "item.updated") => {
                let item = &row["item"];
                check(item.is_object(), "invalid_log")?;
                match val(&item["type"]) {
                    "reasoning" => continue,
                    "error" if label == "item.completed" => {
                        check(
                            val(&item["message"])
                                .starts_with("Falling back from WebSockets to HTTPS transport."),
                            "invalid_log",
                        )?;
                        trace.warnings += 1;
                        trace.message = V::Null;
                    }
                    "agent_message" => {
                        if label == "item.completed" {
                            trace.message = item["text"].clone()
                        }
                    }
                    "mcp_tool_call" => {
                        check(trace.call.is_none(), "multiple_calls")?;
                        if label != "item.completed" {
                            check(
                                item["status"] == "in_progress"
                                    && item["error"].is_null()
                                    && item["result"].is_null(),
                                "failed",
                            )?
                        }
                        let identity = pick(item, &["id", "server", "tool", "arguments"]);
                        if label == "item.started" {
                            check(active.is_none() && text(&item["id"], 256), "invalid_log")?;
                            active = Some(identity)
                        } else {
                            check(active.as_ref() == Some(&identity), "invalid_log")?;
                            if label == "item.completed" {
                                active = None;
                                trace.call = Some(item.clone());
                                trace.message = V::Null;
                            }
                        }
                    }
                    _ => return Err("unexpected_tool"),
                }
            }
            _ => return Err("invalid_log"),
        }
    }
    check(matches!(phase, Phase::End), "invalid_log")?;
    Ok(trace)
}

fn receipt<'a>(trace: &'a Trace, tool: &str) -> Result<&'a str> {
    let call = trace.call.as_ref().ok_or("not_called")?;
    check(
        call["server"] == "lingshu_studio"
            && call["tool"] == tool
            && call["arguments"] == json!({}),
        "unexpected_tool",
    )?;
    let result = &call["result"];
    check(
        call["status"] == "completed"
            && call["error"].is_null()
            && result.is_object()
            && ["isError", "is_error"]
                .iter()
                .all(|k| result.get(*k).is_none_or(|x| x == false)),
        "failed",
    )?;
    let parts = result["content"].as_array().ok_or("failed")?;
    check(parts.len() == 1 && parts[0]["type"] == "text", "failed")?;
    parts[0]["text"].as_str().ok_or("failed")
}

fn reply(message: &V, limit: usize) -> Result<V> {
    check(text(message, limit), "answer")?;
    strict_json(val(message).as_bytes())
}
fn check_log(
    report: &mut V,
    raw: &[u8],
    expected: &str,
    tool: &str,
    episode: bool,
    questions: bool,
) -> Result<&'static str> {
    let trace = parse(raw)?;
    report["transport_warnings"] = trace.warnings.into();
    let data = strict_json(expected.as_bytes())?;
    let mut answers = None;
    if questions {
        check(episode, "invalid_log")?;
        if data["status"] == "recorded" {
            let wanted = data["answers"]
                .as_object()
                .filter(|a| a.len() == 6)
                .ok_or("invalid_log")?;
            answers = reply(&trace.message, 8192).ok().filter(|a| {
                a.as_object().is_some_and(|m| {
                    m.keys().eq(wanted.keys()) && m.values().all(|v| v.is_null() || v.is_boolean())
                })
            });
            report["answer_form"] = answers.is_some().into()
        }
    } else if data.get("answers").is_some() {
        return Ok("invalid_log");
    }
    let actual = receipt(&trace, tool)?;
    if actual != expected {
        let other = strict_json(actual.as_bytes())?;
        if !val(&other["head"]).is_empty() && other["head"] != data["head"] {
            return Ok("stale");
        }
        return Ok("mismatch");
    }
    report["matched"] = true.into();
    if data["status"] == "budget" {
        return Ok("budget");
    }
    if episode {
        if data["status"] != "recorded" {
            report["status"] = data["status"].clone();
            return Err("material");
        }
        if questions {
            let Some(a) = answers else {
                return Ok("bad_answer");
            };
            return Ok(if a == data["answers"] {
                "questions_checked"
            } else {
                "claim_mismatch"
            });
        }
        report["status"] = "bad_answer".into();
        check(text(&trace.message, 8192), "answer")?;
        let mut wanted = pick(
            &data,
            &[
                "episode",
                "stages",
                "actors",
                "execution",
                "self_claims",
                "repeat_passed",
                "comparison",
            ],
        );
        wanted["passed"] = data["trial"]["passed"].clone();
        let raw = val(&trace.message);
        let shape = serde_json::from_str::<
            std::collections::BTreeMap<String, &serde_json::value::RawValue>,
        >(raw)
        .map_err(|_| "answer")?;
        if shape.keys().ne(wanted.as_object().unwrap().keys()) {
            return Ok("bad_answer");
        }
        let parsed = strict_json(raw.as_bytes());
        if parsed.is_err() && serde_json::from_str::<V>(raw).is_ok() {
            return Ok("bad_answer");
        }
        if strict_json(shape["episode"].get().as_bytes())? != wanted["episode"] {
            return Ok("wrong_citations");
        }
        report["cited"] = true.into();
        let answer = parsed?;
        return Ok(if canonical(&answer) == canonical(&wanted) {
            "episode_checked"
        } else {
            "claim_mismatch"
        });
    }
    let rows = array(&data["results"])?;
    let ids = rows
        .iter()
        .filter(|r| r["status"] == "found")
        .map(|r| val(&r["id"]).to_owned())
        .collect::<Keys>();
    report["required"] = rows.len().into();
    report["found"] = ids.len().into();
    report["status"] = "bad_answer".into();
    let answer = reply(&trace.message, 131072)?;
    if !exact(&answer, &["answer", "sources"])
        || !text(&answer["answer"], 65536)
        || !answer["sources"].is_array()
    {
        return Ok("bad_answer");
    }
    if !strings(&answer["sources"], ids.len(), |s| key(val(s)))
        .is_ok_and(|v| v.into_iter().collect::<Keys>() == ids)
    {
        return Ok("wrong_citations");
    }
    report["cited"] = true.into();
    Ok(if data["status"] == "complete" {
        "checked"
    } else {
        "incomplete"
    })
}
/// 功能名：核对一次工具调用与回答。适用条件：本轮预期交付已由宿主重读。
/// 子功能：逐字匹配工具结果，复核引用或登记字段。不适用条件：不能从模型回答反推原件。
pub fn verify(raw: &[u8], expected: &str, tool: &str, episode: bool, questions: bool) -> V {
    let mut report = json!({"status":"invalid_log","matched":false,"cited":false});
    match check_log(&mut report, raw, expected, tool, episode, questions) {
        Ok(status)
        | Err(status @ ("not_called" | "failed" | "multiple_calls" | "unexpected_tool")) => {
            report["status"] = status.into()
        }
        Err(_) => {}
    }
    report
}
pub fn resolve(raw: &[u8], expected: &str, tool: &str, limit: usize) -> Result<V> {
    check((256..=65536).contains(&limit), "budget")?;
    let report = verify(raw, expected, tool, true, true);
    let packet = strict_json(expected.as_bytes())?;
    let mut out = merge(report, json!({"source":"none","action_authorized":false}));
    if packet["status"] != "recorded" {
        out["material"] = packet["status"].clone();
        if packet["status"] == "budget" {
            out["required_bytes"] = packet["required_bytes"].clone()
        }
        return Ok(out);
    }
    if out["answer_form"] != true {
        return Ok(out);
    }
    let source = match val(&out["status"]) {
        "questions_checked" => "checked_reply",
        "claim_mismatch" => "host_correction",
        "not_called" => "host_lookup",
        _ => return Ok(out),
    };
    let resolved = merge(out.clone(), json!({"source":source,"record":packet}));
    let size = canonical(&resolved).len();
    if size > limit {
        return Ok(merge(
            out,
            json!({"material":"budget","required_bytes":size}),
        ));
    }
    Ok(resolved)
}
