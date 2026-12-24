//! 按事项重查可读性，交付可复核的原文与依据，不裁切证据。
use crate::{
    Result, check,
    codec::*,
    search::clean,
    view::{Keys, View, prove},
};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;

pub(crate) type Witnesses = BTreeMap<String, V>;
pub(crate) fn paths(v: &View, event: &str) -> (Keys, Witnesses) {
    let mut paths = vec![];
    let ready = prove(
        v.rows
            .iter()
            .filter(|r| r.readable() && r.note["event"] == event),
        Some(&mut paths),
    );
    (ready, paths.into_iter().collect())
}
pub(crate) struct Evidence<'a> {
    pub event: &'a str,
    pub subject: Option<&'a str>,
    pub mode: &'a str,
    pub status: &'a str,
    pub targets: Vec<String>,
    pub previous: Vec<String>,
}
impl Evidence<'_> {
    /// 功能名：装配完整证据。适用条件：指定事项内已核准的目标和支持路径。
    /// 子功能：先目标后依据，按首次出现保留顺序，逐件计量。不适用条件：不能以截断原文的方式满足预算。
    pub fn assemble(&self, v: &View, witnesses: &Witnesses, mut limit: usize) -> Result<Option<V>> {
        let mut stack: Vec<&str> = self
            .targets
            .iter()
            .chain(&self.previous)
            .rev()
            .map(String::as_str)
            .collect();
        let mut sources = vec![];
        let mut seen = Keys::new();
        let empty = json!([]);
        while let Some(k) = stack.pop() {
            if !seen.insert(k.into()) {
                continue;
            }
            let r = v.row(k)?;
            check(
                r.note["event"] == self.event && r.card["archived"] == false,
                "scope",
            )?;
            let basis = witnesses.get(k).unwrap_or(&empty);
            let mut item = merge(
                pick(
                    &r.note,
                    &[
                        "part", "kind", "title", "body", "source", "origin", "role", "occurred",
                        "due", "until",
                    ],
                ),
                json!({"id":k,"revision":r.card["revision"],"state":r.card["state"],"learned":r.learned,"basis":basis}),
            );
            if self.status == "disputed" {
                item["against"] = json!(
                    array(&r.note["against"])?
                        .iter()
                        .filter(|x| self.targets.iter().any(|t| *x == t))
                        .collect::<Vec<_>>()
                );
            }
            let Some(rest) = limit.checked_sub(canonical(&item).len()) else {
                return Ok(None);
            };
            limit = rest;
            sources.push(item);
            stack.extend(array(basis)?.iter().rev().map(val));
        }
        Ok(Some(
            json!({"status":self.status,"event":self.event,"mode":self.mode,"head":v.head,"valid_at":stamp(v.at),"known_by":stamp(v.known),"subject":self.subject,"targets":self.targets,"previous":self.previous,"sources":sources}),
        ))
    }
}

fn blank(status: &str) -> V {
    json!({"status":status,"payload":"","bytes_used":0,"tokens_used":null,"head":null})
}

type TokenMeter<'a> = dyn FnMut(&str) -> Result<usize> + 'a;

/// 功能名：核对明确题名或原文字词。适用条件：调用方已限定授权范围及视图时点。
/// 子功能：区分已撤回、历史缺口与争议复核，返回完整可引用原文。不适用条件：不进行跨事项自动推断或授予执行权。
pub fn prepare(
    v: &View,
    a: &V,
    max_bytes: usize,
    max_tokens: Option<usize>,
    mut meter: Option<&mut TokenMeter<'_>>,
) -> Result<V> {
    let event = val(&a["event"]);
    let mode = a.get("mode").map_or("current", val);
    let query = val(&a["query"]);
    check(text(&a["event"], 96), "scope")?;
    check(text(&a["query"], 96) && query.trim() == query, "query")?;
    check(
        matches!(mode, "current" | "history" | "as_of" | "source"),
        "mode",
    )?;
    check(a["pin"].is_null() || key(val(&a["pin"])), "pin")?;
    let review = boolean(a, "review", false).map_err(|_| "review")?;
    check(
        max_bytes <= 262144 && max_tokens.is_none_or(|n| n <= 262144),
        "budget",
    )?;
    if max_tokens.is_some() && meter.is_none() {
        return Ok(blank("meter_unavailable"));
    }
    let (ready, mut witnesses) = paths(v, event);
    let q = clean(query);
    let hits = v
        .rows
        .iter()
        .filter(|r| {
            r.active() && r.note["event"] == event && (a["pin"].is_null() || a["pin"] == r.id())
        })
        .filter(|r| {
            if mode == "source" {
                r.root() && ready.contains(r.id()) && clean(val(&r.note["body"])).contains(&q)
            } else {
                clean(val(&r.note["title"])) == q
            }
        })
        .map(|r| r.id().to_owned())
        .collect::<Keys>();
    let Some(k) = hits.first() else {
        return Ok(blank("unknown"));
    };
    let group = v.disputes.get(k);
    if hits.len() > 1 && group.is_none_or(|g| !hits.is_subset(g)) {
        return Ok(blank("ambiguous"));
    }
    let mut packet = Evidence {
        event,
        mode,
        subject: a["subject"].as_str(),
        status: "found",
        targets: vec![k.clone()],
        previous: vec![],
    };
    if let Some(g) = group {
        if !review || mode == "history" {
            return Ok(blank("disputed"));
        }
        let mut basis = vec![];
        let valid = prove(
            v.rows.iter().filter(|r| {
                r.active()
                    && r.note["event"] == event
                    && (r.readable()
                        || g.contains(r.id()) && r.note["complete"] == true && r.confirmed())
            }),
            Some(&mut basis),
        );
        if !g.is_subset(&valid) {
            return Ok(blank("disputed"));
        }
        witnesses = basis.into_iter().collect();
        packet.status = "disputed";
        packet.targets = g.iter().cloned().collect();
    } else {
        if !ready.contains(k) {
            return Ok(blank("needs_evidence"));
        }
        if mode == "history" {
            let prev = v.row(val(&v.row(k)?.card["prior"])).ok().filter(|r| {
                r.card["archived"] == false
                    && r.card["state"] == "superseded"
                    && r.root()
                    && r.note["complete"] == true
                    && r.note["against"] == json!([])
            });
            let Some(r) = prev else {
                return Ok(blank("history_gap"));
            };
            packet.previous.push(r.id().into());
        }
    }
    let Some(body) = packet.assemble(v, &witnesses, max_bytes)? else {
        return Ok(blank("budget"));
    };
    let raw = canonical(&body);
    if raw.len() > max_bytes {
        return Ok(blank("budget"));
    }
    let tokens = meter.as_mut().map(|m| m(&raw)).transpose()?;
    if tokens.zip(max_tokens).is_some_and(|(n, max)| n > max) {
        return Ok(blank("budget"));
    }
    Ok(
        json!({"status":packet.status,"payload":raw,"bytes_used":raw.len(),"tokens_used":tokens,"head":v.head}),
    )
}

/// 功能名：在宿主授权下核验当前或历史事实。适用条件：已选部件、事项和时点。
/// 子功能：读前与交付前各验一次授权，在最后一轮读取中确认版本。不适用条件：不允许调用者向未来查询。
pub fn verify(
    source: &dyn crate::turns::Source,
    parts: &[String],
    a: &V,
    now: Time,
    expected: Option<&str>,
    auth: &mut dyn crate::turns::Permission,
    limits: (usize, Option<usize>),
) -> Result<V> {
    check(
        &a["scope"] == source.scope() && text(&a["event"], 96),
        "scope",
    )?;
    let at = instant(val(&a["valid_at"]))?;
    let known = instant(val(&a["known_by"]))?;
    check(
        at <= now && known <= now && (a["mode"] == "as_of" || at == now && known == now),
        "time",
    )?;
    check(
        limits.0 <= 262144 && limits.1.is_none_or(|m| m <= 262144),
        "budget",
    )?;
    if !auth.authorize(source.scope(), a, parts) {
        return Ok(blank("denied"));
    }
    if limits.1.is_some() && !auth.metered() {
        return Ok(blank("meter_unavailable"));
    }
    source.active()?;
    let log = source.full()?;
    check(&log.scope == source.scope(), "scope")?;
    check(expected.is_none_or(|h| log.head == h), "stale_snapshot")?;
    let v = View::build(&log, at, known, a["subject"].as_str(), parts)?;
    let available = auth.metered();
    let mut meter = |raw: &str| auth.count_tokens(raw);
    let out = prepare(
        &v,
        a,
        limits.0,
        limits.1,
        if available { Some(&mut meter) } else { None },
    )?;
    if !auth.authorize(source.scope(), a, parts) {
        return Ok(blank("denied"));
    }
    source.active()?;
    let again = source.full()?;
    check(again.scope == v.scope, "scope")?;
    check(again.head == v.head, "stale_snapshot")?;
    Ok(out)
}
