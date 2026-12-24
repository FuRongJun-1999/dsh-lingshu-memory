//! 在原授权范围内分段定位。缓存只保留位置和版本，命中后重新检查读权和原件。
use super::*;
use model::Filters;
use rusqlite::{params_from_iter, types::Value as Arg};
use std::collections::VecDeque;
const RECENT: i64 = 192;
type Positions = Vec<(i64, String)>;
type Entries<T> = VecDeque<(String, T)>;
#[derive(Default)]
pub(super) struct Cache {
    bounds: Entries<i64>,
    hot: Entries<Positions>,
}
fn remember<T>(cache: &mut Entries<T>, key: String, value: T) {
    cache.retain(|(s, _)| s != &key);
    if cache.len() >= 32 {
        cache.pop_front();
    }
    cache.push_back((key, value));
}
fn locate(
    db: &Connection,
    addresses: &Positions,
    scopes: &[String],
    needle: &str,
) -> Result<Option<Vec<RecordRow>>> {
    let sql = format!(
        "SELECT {} FROM revisions e CROSS JOIN records r ON r.id=e.id AND e.version=r.latest WHERE e.seq IN ({}) AND r.scope IN ({}) AND instr(e.folded,?)>0 AND {} ORDER BY e.seq DESC",
        records::SELECT,
        marks(addresses.len()),
        marks(scopes.len()),
        val(&SQL["visible"])
    );
    let params = addresses
        .iter()
        .map(|a| Arg::Integer(a.0))
        .chain(scopes.iter().cloned().map(Arg::Text))
        .chain([Arg::Text(needle.into())]);
    let rows = query(db, &sql, params_from_iter(params), RecordRow::from)?;
    Ok(rows
        .iter()
        .map(|r| (r.seq, &r.version))
        .eq(addresses.iter().map(|a| (a.0, &a.1)))
        .then_some(rows))
}
fn date_index(f: &Filters) -> &'static str {
    if f.occurred {
        "route_by_event"
    } else {
        "route_by_known"
    }
}
fn dates(f: &Filters, conditions: &mut Vec<String>, params: &mut Vec<Arg>) {
    let day = if f.occurred {
        "e.route_event"
    } else {
        "e.route_known"
    };
    if f.occurred && (f.since.is_some() || f.through.is_some()) {
        conditions.push("e.route_event<>''".into())
    }
    if let (Some(start), Some(end)) = (f.since, f.through)
        && start == end
    {
        conditions.push(format!("{day}=?"));
        params.push(Arg::Text(start.into()));
        return;
    }
    for (op, day_value) in [(">=", f.since), ("<=", f.through)] {
        if let Some(d) = day_value {
            conditions.push(format!("{day}{op}?"));
            params.push(Arg::Text(d.into()));
        }
    }
}
fn calendar(db: &Connection, scopes: &[String], f: &Filters) -> Result<bool> {
    if f.since.is_none() && f.through.is_none() {
        return Ok(false);
    }
    let mut conditions = vec![format!("e.route_scope IN ({})", marks(scopes.len()))];
    let mut params = scopes.iter().cloned().map(Arg::Text).collect::<Vec<_>>();
    dates(f, &mut conditions, &mut params);
    let sql = format!(
        "SELECT 1 FROM revisions e INDEXED BY {} WHERE {} LIMIT 1 OFFSET 1024",
        date_index(f),
        conditions.join(" AND ")
    );
    Ok(!found(db, &sql, params_from_iter(params))?)
}
struct Plan<'a> {
    buckets: bool,
    calendar: bool,
    filters: Filters<'a>,
    scopes: &'a [String],
    state: Option<&'a str>,
    part: Option<&'a str>,
    needle: &'a str,
}
impl Plan<'_> {
    fn floor(&self, db: &Connection, ceiling: i64) -> Result<i64> {
        if self.calendar || self.buckets && self.filters.active() && self.needle.is_empty() {
            return Ok(0);
        }
        if !self.buckets || self.scopes.len() > 16 {
            return Ok((ceiling - RECENT).max(0));
        }
        let mut floor = 0;
        for s in self.scopes {
            let seq = one(
                db,
                "SELECT seq FROM revisions INDEXED BY route_identity WHERE route_scope=? AND seq<=? ORDER BY seq DESC LIMIT 1 OFFSET ?",
                params![s, ceiling, RECENT],
                |r| r.get::<_, i64>(0),
            )?;
            if let Some(seq) = seq {
                floor = floor.max(seq)
            }
        }
        Ok(floor)
    }
    fn partition(
        &self,
        db: &Connection,
        scopes: &[String],
        low: i64,
        high: i64,
        terms: Option<&str>,
    ) -> Result<Vec<RecordRow>> {
        let mut conditions = vec![];
        let mut params = vec![];
        let areas = marks(scopes.len());
        if self.buckets {
            conditions.push(format!("e.route_scope IN ({areas})"));
            params.extend(scopes.iter().cloned().map(Arg::Text));
            if let Some(s) = self.part {
                conditions.push("e.route_part=?".into());
                params.push(Arg::Text(s.into()));
            }
            if let Some(s) = self.filters.purpose {
                conditions.push("e.route_purpose<>'' AND e.route_purpose=?".into());
                params.push(Arg::Text(s.into()));
            }
            dates(&self.filters, &mut conditions, &mut params);
        }
        let (source, order) = if let Some(expr) = terms {
            conditions.push("record_terms_v1 MATCH ?".into());
            params.push(Arg::Text(expr.into()));
            (
                "record_terms_v1 CROSS JOIN revisions e ON e.seq=record_terms_v1.rowid".into(),
                "record_terms_v1.rowid",
            )
        } else {
            let index = if self.calendar {
                Some(date_index(&self.filters))
            } else if self.buckets && scopes.len() == 1 {
                Some(if self.filters.purpose.is_some() {
                    "route_by_purpose"
                } else if self.filters.since.is_some() && self.filters.since == self.filters.through
                {
                    date_index(&self.filters)
                } else {
                    "route_identity"
                })
            } else {
                None
            };
            (
                index
                    .map(|name| format!("revisions e INDEXED BY {name}"))
                    .unwrap_or_else(|| "revisions e".into()),
                "e.seq",
            )
        };
        conditions.push(format!("{order}>? AND {order}<=?"));
        params.extend([Arg::Integer(low), Arg::Integer(high)]);
        if let Some(v) = self.state {
            conditions.push("e.state=?".into());
            params.push(Arg::Text(v.into()));
        }
        if !self.needle.is_empty() {
            conditions.push("instr(e.folded,?)>0".into());
            params.push(Arg::Text(self.needle.into()))
        }
        conditions.push(format!("r.scope IN ({areas})"));
        params.extend(scopes.iter().cloned().map(Arg::Text));
        conditions.push(val(&SQL["visible"]).into());
        let sql = format!(
            "SELECT {} FROM {source} CROSS JOIN records r ON r.id=e.id AND e.version=r.latest WHERE {} ORDER BY {order} DESC LIMIT {RECENT}",
            records::SELECT,
            conditions.join(" AND ")
        );
        query(db, &sql, params_from_iter(params), RecordRow::from)
    }
    fn next(
        &self,
        db: &Connection,
        low: i64,
        high: i64,
        terms: Option<&str>,
    ) -> Result<Vec<RecordRow>> {
        if self.buckets && self.scopes.len() <= 16 && self.scopes.len() > 1 && terms.is_none() {
            let mut rows = vec![];
            for s in self.scopes {
                rows.extend(self.partition(db, std::slice::from_ref(s), low, high, None)?);
            }
            rows.sort_by_key(|r| std::cmp::Reverse(r.seq));
            rows.truncate(RECENT as usize);
            Ok(rows)
        } else {
            self.partition(db, self.scopes, low, high, terms)
        }
    }
}
impl Records {
    pub fn search(&self, args: &V) -> Result<V> {
        let text_query = args.get("query").unwrap_or(&V::Null);
        let limit = args
            .get("limit")
            .map_or(Some(20), V::as_u64)
            .filter(|n| (1..=100).contains(n))
            .ok_or("arguments")? as usize;
        let initial = args
            .get("offset")
            .map_or(Some(0), V::as_u64)
            .filter(|n| *n <= 1_000_000)
            .ok_or("arguments")? as usize;
        let part = args["part"].as_str();
        let verification = args["verification"].as_str();
        check(
            args.is_object()
                && (args.get("query").is_none() || text_query == "" || text(text_query, 128))
                && (initial == 0 || !args["snapshot"].is_null())
                && (args["part"].is_null() || model::PARTS.contains(&val(&args["part"])))
                && (args["verification"].is_null()
                    || matches!(verification, Some("unverified" | "verified"))),
            "arguments",
        )?;
        self.run(false, |t| {
            let mut scopes = self.actor.scopes(&t.policy)?;
            if !args["scope"].is_null() {
                let s = val(&args["scope"]);
                check(scopes.iter().any(|k| k == s), "access")?;
                scopes = vec![s.to_owned()];
            }
            let (stamp, high) = records::snapshot(t)?;
            check(
                args["snapshot"].is_null() || args["snapshot"] == stamp,
                "stale_snapshot",
            )?;
            let needle = casefold(val(text_query));
            let filters = Filters::new(args)?;
            let page = json!([
                stamp,
                scopes,
                needle,
                part,
                verification,
                filters.since,
                filters.through,
                filters.purpose,
                if filters.occurred {
                    "occurred"
                } else {
                    "known"
                }
            ]);
            let cache_key = digest(&json!([page, initial, limit]));
            let mut ceiling = high;
            let mut offset = initial;
            let mut cache = self.cache.lock().map_err(|_| "unavailable")?;
            if initial > 0 {
                let k = digest(&json!([page, initial]));
                if let Some((_, bound)) = cache.bounds.iter().find(|(s, _)| *s == k) {
                    ceiling = *bound;
                    offset = 0;
                }
            }
            let mut located =
                if let Some((_, addrs)) = cache.hot.iter().find(|(id, _)| *id == cache_key) {
                    locate(&t.db, addrs, &scopes, &needle)?
                } else {
                    None
                };
            let hot = located.is_some();
            if hot {
                offset = 0
            }
            let buckets = !hot && indexes::ready(&t.db)?;
            let state = if verification.is_some()
                && !hot
                && (!indexes::has_state(&t.db)?
                    || found(
                        &t.db,
                        "SELECT 1 FROM revisions WHERE state IS NULL LIMIT 1",
                        [],
                    )?) {
                None
            } else {
                verification
            };
            let plan = Plan {
                buckets,
                calendar: buckets && calendar(&t.db, &scopes, &filters)?,
                filters,
                scopes: &scopes,
                state,
                part,
                needle: &needle,
            };
            let mut floor = plan.floor(&t.db, ceiling)?;
            let mut terms: Option<String> = None;
            let mut hits = vec![];
            let mut positions = vec![];
            let mut truncated = false;
            'scan: while ceiling > 0 {
                let rows = if let Some(rows) = located.take() {
                    rows
                } else {
                    plan.next(&t.db, floor, ceiling, terms.as_deref())?
                };
                let full = rows.len() == RECENT as usize;
                for row in rows {
                    ceiling = row.seq - 1;
                    let id = row.identity()?;
                    if !self.actor.available(&t.policy, &id)?
                        || part.is_some_and(|s| id["part"] != s)
                    {
                        continue;
                    }
                    let mut event = t.checked(&row, &id, true)?;
                    if event["status"] == "withdrawn"
                        || verification.is_some_and(|s| event["status"] != s)
                        || !plan.filters.accepts(&event)?
                    {
                        continue;
                    }
                    if offset > 0 {
                        offset -= 1;
                        continue;
                    }
                    positions.push((row.seq, row.version.clone()));
                    if hits.len() == limit {
                        remember(
                            &mut cache.bounds,
                            digest(&json!([page, initial + limit])),
                            row.seq,
                        );
                        truncated = true;
                        break 'scan;
                    }
                    if t.markdown {
                        event = t.materialize(&row, &id, event)?;
                    }
                    hits.push(model::present(&id, &event, &row.version, false)?);
                }
                if hot {
                    break;
                }
                if !full || ceiling <= floor {
                    ceiling = floor;
                    floor = 0;
                    if ceiling > 0 {
                        terms = indexes::expression(
                            &t.db, &needle, &scopes, state, part, ceiling, high,
                        )?
                    }
                }
            }
            if !hits.is_empty() && offset == 0 {
                remember(&mut cache.hot, cache_key, positions);
            }
            Ok(json!({"hits":hits,"truncated":truncated,"snapshot":stamp}))
        })
    }
}
