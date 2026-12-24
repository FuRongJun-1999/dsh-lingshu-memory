//! 工作续接优先，其次为当天日历和主动联想。返回的只是候选与依据。
use super::*;
use crate::{reconstruction, working};
use index::Candidate;
type Slot = (Time, String, &'static str);
type Choice = (Option<&'static str>, Candidate);
pub(super) struct Calendar {
    days: BTreeMap<NaiveDate, Vec<Slot>>,
    offset: i32,
}
impl Calendar {
    fn new(p: &Policy, b: &Board, now: Time) -> Result<Self> {
        let mut days: BTreeMap<NaiveDate, Vec<Slot>> = BTreeMap::new();
        for (id, r) in &b.notes {
            if r.note["event"] != p.event || !b.ready.contains(id) {
                continue;
            }
            let row = b.item(&r.note, now, false)?.0;
            if row["status"] != "pending" || array(&row["gaps"])?.iter().any(|g| g == "parent") {
                continue;
            }
            let settings = &row["settings"];
            let mut add = |kind, t: Time| -> Result<()> {
                let local = p.date(t.with_timezone(now.offset()))?;
                days.entry(local.date_naive())
                    .or_default()
                    .push((local, id.clone(), kind));
                Ok(())
            };
            if let Some(d) = r.note["due"].as_str() {
                add("due", instant(d)?)?
            }
            if settings["handled"] != true
                && let Some(t) = p.plan.moment(&settings["day"], &settings["time"])?
            {
                add("plan", t)?
            }
        }
        for slots in days.values_mut() {
            slots.sort()
        }
        Ok(Self {
            days,
            offset: now.offset().local_minus_utc(),
        })
    }

    fn choose(&self, p: &Policy, v: &View, b: &Board, seen: &Keys) -> Result<Candidate> {
        let today = v.at.date_naive();
        let Some(slots) = self.days.get(&today) else {
            return Ok(("no_match".into(), None));
        };
        let start = slots.partition_point(|s| s.0 < v.at);
        if slots.len() - start > p.max_candidates {
            return Ok(("limit".into(), None));
        }
        let mut choices = vec![];
        for (at, id, kind) in &slots[start..] {
            let row = b.item(&b.notes[id].note, v.at, false)?.0;
            choices.push((*at, row["quadrant"].as_u64().unwrap(), id, *kind, row));
        }
        choices.sort_by_key(|(at, q, id, kind, _)| (*at, *q, *id, *kind));
        let mut skipped = "no_match";
        for (at, quad, id, kind, row) in choices {
            let r = b.notes[id];
            if r.note["kind"] == "promise" && !reconstruction::current(v, r) {
                skipped = "blocked";
                continue;
            }
            let details = json!({"kind":kind,"day":today.to_string(),"at":(kind=="due"||row["settings"]["time"].is_string()).then(||stamp(at)),"quadrant":quad,"plan":(kind=="plan").then_some(&row["version"])});
            if !seen.contains(&p.marker("calendar", id, &details)) {
                return Ok((id.clone(), Some(details)));
            }
            if skipped != "blocked" {
                skipped = "duplicate"
            }
        }
        Ok((skipped.into(), None))
    }
}

impl Window {
    pub(super) fn choose(
        &mut self,
        p: &Policy,
        s: &Signals,
        topics: Vec<&str>,
        seen: &Keys,
        predicted: Option<Candidate>,
    ) -> Result<Choice> {
        let v = self.view.as_ref().ok_or("scope")?;
        let mut fallback = None;
        if s.work && p.channels.contains("work") {
            let choice = if p.parts.iter().any(|k| k == "library") {
                working::turn(v, p.board(v)?, &json!(p.event), v.at)?
            } else {
                ("unavailable".into(), None)
            };
            if choice.1.is_some() || !matches!(choice.0.as_str(), "unavailable" | "unbound") {
                return Ok((Some("work"), choice));
            }
            fallback = Some((Some("work"), choice))
        }
        if s.calendar && p.channels.contains("calendar") {
            let board = p.board(v)?;
            if self
                .days
                .as_ref()
                .is_none_or(|d| p.zone.is_none() && d.offset != v.at.offset().local_minus_utc())
            {
                self.days = Some(Calendar::new(p, &board, v.at)?)
            }
            let choice = self.days.as_ref().unwrap().choose(p, v, &board, seen)?;
            if choice.1.is_some() || choice.0 != "no_match" {
                return Ok((Some("calendar"), choice));
            }
            fallback.get_or_insert((Some("calendar"), choice));
        }
        if topics.len() > 1 {
            return Ok((Some("association"), ("ambiguous".into(), None)));
        }
        if let Some(topic) = topics.first() {
            let key = p.lex.fold(topic);
            if !self.aliases.contains_key(&key) {
                self.aliases
                    .insert(key.clone(), index::explicit(v, p, topic)?);
            }
            return Ok((Some("association"), self.aliases[&key].clone()));
        }
        if let Some(idx) = &self.index {
            let choice =
                predicted.unwrap_or_else(|| idx.choose(&p.lex, s, p.max_candidates, |_| true));
            if choice.1.is_some() || choice.0 != "no_match" {
                return Ok((Some("association"), choice));
            }
        }
        Ok(fallback.unwrap_or((None, ("no_match".into(), None))))
    }

    /// 功能名：复核提示和证据。适用条件：已从允许的通道选出单个目标。
    /// 子功能：先复查完整支持链，交付前后核对同一组引用并计量。不适用条件：不执行提示中的行动。
    pub(super) fn preview(
        &mut self,
        p: &Policy,
        cue: &V,
        selected: Choice,
        seen: &Keys,
        permission: &mut dyn Permission,
        session: bool,
    ) -> Result<V> {
        let (channel, (target, details)) = selected;
        let Some(details) = details else {
            return Ok(blank(&target, channel));
        };
        let channel = channel.ok_or("channels")?;
        let v = self.view.as_ref().ok_or("scope")?;
        let r = v.row(&target)?;
        let event = val(&r.note["event"]);
        let (ready, paths) = self
            .paths
            .entry(event.into())
            .or_insert_with(|| verification::paths(v, event));
        if !ready.contains(&target) {
            return Ok(blank("blocked", Some(channel)));
        }
        check(text(&json!(val(&r.note["title"]).trim()), 96), "query")?;
        let request = verification::Evidence {
            event,
            subject: p.subject.as_deref(),
            mode: "current",
            status: "found",
            targets: vec![target.clone()],
            previous: vec![],
        };
        let Some(evidence) = request.assemble(v, paths, p.max_bytes)? else {
            return Ok(blank("budget", Some(channel)));
        };
        let mut found = HashSet::new();
        let refs = array(&evidence["sources"])?
            .iter()
            .map(|s| &s["id"])
            .chain(details["via"].as_array().into_iter().flatten())
            .chain(["plan", "pin", "version"].iter().map(|k| &details[*k]))
            .filter_map(V::as_str)
            .filter(|s| !s.is_empty() && found.insert(*s))
            .map(str::to_owned)
            .collect::<Vec<_>>();
        if !permission.permit(cue, channel, &refs) {
            return Ok(blank("denied", None));
        }
        let identity = match (channel, session) {
            ("association", true) => json!({}),
            ("association", false) => json!({"day":v.at.date_naive().to_string()}),
            _ => details.clone(),
        };
        let marker = p.marker(channel, &target, &identity);
        if seen.contains(&marker) {
            return Ok(blank("duplicate", Some(channel)));
        }
        let raw = canonical(
            &json!({"channel":channel,"action_authorized":false,"detail":details,"evidence":evidence}),
        );
        let size = raw.len();
        if size > p.max_bytes {
            return Ok(blank("budget", Some(channel)));
        }
        let tokens = permission
            .metered()
            .then(|| permission.count_tokens(&raw))
            .transpose()?;
        if tokens.zip(p.max_tokens).is_some_and(|(n, max)| n > max) {
            return Ok(blank("budget", Some(channel)));
        }
        if !permission.permit(cue, channel, &refs) {
            return Ok(blank("denied", None));
        }
        Ok(
            json!({"status":"suggest","channel":channel,"marker":marker,"bytes_used":size,"tokens_used":tokens,"payload":raw}),
        )
    }
}
