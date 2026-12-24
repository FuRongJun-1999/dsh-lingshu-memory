//! 受管记忆的主体、操作者、原始受众和逐版复核判定。
use super::*;
pub const PARTS: [&str; 3] = ["diary", "library", "contacts"];
pub fn right(action: &str) -> Result<&'static str> {
    match action {
        "add" | "edit" | "withdraw" => Ok("write"),
        "verify" | "reopen" => Ok("review"),
        "import" => Ok("import"),
        _ => Err("action"),
    }
}
#[derive(Clone, serde::Deserialize)]
pub struct Reader {
    pub account: String,
    pub subject: String,
    pub session: String,
    pub stamp: String,
    pub operator: Option<String>,
    pub operator_kind: Option<String>,
}
impl Reader {
    pub fn bind(p: &Policy, account: &str, subject: &str, session: &str) -> Result<Self> {
        check(
            [account, subject, session, &p.stamp].into_iter().all(key),
            "binding",
        )?;
        let role = p.delegate(session)?;
        let actor = Self {
            account: account.into(),
            subject: subject.into(),
            session: session.into(),
            stamp: p.stamp.clone(),
            operator: role.map(|o| o.0.into()),
            operator_kind: role.map(|o| o.1.into()),
        };
        actor.check(p)?;
        Ok(actor)
    }
    pub fn check(&self, p: &Policy) -> Result<()> {
        check(
            p.issued
                && self.account == p.account
                && p.sessions.get(&self.session) == Some(&self.subject),
            "access",
        )?;
        check(self.stamp == p.stamp, "stale_access")?;
        check(
            self.operator.as_deref().zip(self.operator_kind.as_deref())
                == p.delegate(&self.session)?,
            "access",
        )
    }
    pub fn scopes(&self, p: &Policy) -> Result<Vec<String>> {
        self.check(p)?;
        let mut scopes = vec![format!("session:{}", self.session)];
        for prefix in ["self:", "project:", "shared:"] {
            scopes.extend(
                p.audiences
                    .iter()
                    .filter(|(k, v)| k.starts_with(prefix) && v.contains(&self.session))
                    .map(|(k, _)| k.clone()),
            );
        }
        Ok(scopes)
    }
    pub fn allowed(&self, p: &Policy, scope: &str, right: &str) -> Result<bool> {
        Ok(self.scopes(p)?.iter().any(|x| x == scope)
            && p.rights
                .get(scope)
                .and_then(|r| r.get(right))
                .is_some_and(|group| group.contains(&self.session)))
    }
    pub fn audience(&self, p: &Policy, scope: &str) -> Result<V> {
        check(self.scopes(p)?.iter().any(|x| x == scope), "access")?;
        Ok(if access::named(scope, &["shared", "project"]) {
            json!(p.audiences[scope])
        } else {
            json!([])
        })
    }
    pub fn available(&self, p: &Policy, ident: &V) -> Result<bool> {
        let scope = string(&ident["scope"])?;
        if ident["account"] != self.account || !self.scopes(p)?.iter().any(|s| s == scope) {
            return Ok(false);
        }
        if access::named(scope, &["shared", "project"])
            && !array(&ident["audience"])?
                .iter()
                .any(|x| x == &self.session)
        {
            return Ok(false);
        }
        let denied = |ids: &crate::view::Keys| {
            ids.contains(val(&ident["id"])) || ids.contains(val(&ident["old_id"]))
        };
        if ident["origin"] == "legacy"
            && ident["legacy"]["origin"].get("custody").is_some()
            && (scope != format!("session:{}", self.session) || p.withdrawn.values().any(denied))
        {
            return Ok(false);
        }
        Ok(!p.withdrawn.get(scope).is_some_and(denied))
    }
}

fn valid_day(d: &V) -> Result<()> {
    let s = val(d);
    check(
        s.len() == 10
            && !s.starts_with("0000")
            && chrono::NaiveDate::parse_from_str(s, "%Y-%m-%d").is_ok_and(|v| v.to_string() == s),
        "date",
    )
}
pub(super) fn known_day(entry: &V) -> Result<String> {
    Ok(instant(val(&entry["at"]))?.naive_utc().date().to_string())
}
pub(super) struct Filters<'a> {
    pub since: Option<&'a str>,
    pub through: Option<&'a str>,
    pub purpose: Option<&'a str>,
    pub occurred: bool,
}
impl<'a> Filters<'a> {
    pub fn new(args: &'a V) -> Result<Self> {
        for k in ["since", "through"] {
            if !args[k].is_null() {
                valid_day(&args[k])?
            }
        }
        let since = args["since"].as_str();
        let through = args["through"].as_str();
        let by = args.get("date_by").map(val).unwrap_or("known");
        check(
            matches!(by, "known" | "occurred") && since.zip(through).is_none_or(|(s, e)| s <= e),
            "date",
        )?;
        check(
            args["purpose"].is_null() || short(&args["purpose"], 64),
            "purpose",
        )?;
        Ok(Self {
            since,
            through,
            purpose: args["purpose"].as_str(),
            occurred: by == "occurred",
        })
    }
    pub fn active(&self) -> bool {
        self.since.is_some() || self.through.is_some() || self.purpose.is_some()
    }
    pub fn accepts(&self, e: &V) -> Result<bool> {
        if self.purpose.is_some_and(|v| e["purpose"] != v) {
            return Ok(false);
        }
        if self.since.is_none() && self.through.is_none() {
            return Ok(true);
        }
        let d;
        let day = if self.occurred {
            val(&e["occurred_on"])
        } else {
            d = known_day(e)?;
            &d
        };
        Ok(!day.is_empty()
            && self.since.is_none_or(|s| day >= s)
            && self.through.is_none_or(|e| day <= e))
    }
}
fn labels(data: &V, previous: &V, stage: &str) -> Result<V> {
    let mut result = json!({});
    if stage != "withdrawn" {
        for k in ["occurred_on", "purpose"] {
            let value = data.get(k).unwrap_or(&previous[k]);
            if value.is_null() {
                continue;
            }
            if k == "occurred_on" {
                valid_day(value)?
            } else {
                check(short(value, 64), "purpose")?
            }
            result[k] = value.clone();
        }
    }
    Ok(result)
}
pub(crate) fn validate_request(action: &str, d: &V) -> Result<()> {
    check(right(action)? != "import" && d.is_object(), "action")?;
    let mut expected = vec!["token", "scope"];
    if action != "add" {
        expected.extend(["id", "expected"])
    }
    if matches!(action, "add" | "edit") {
        expected.extend(["title", "content"]);
        for k in ["purpose", "occurred_on"] {
            if let Some(value) = d.get(k) {
                check(action != "add" || !value.is_null(), "fields")?;
                expected.push(k)
            }
        }
        labels(d, &V::Null, "unverified")?;
    }
    if action == "add" {
        expected.push("part")
    }
    if matches!(action, "verify" | "reopen") {
        expected.push("basis")
    }
    if action == "verify" {
        expected.push("evidence")
    }
    check(
        exact(d, &expected) && key(val(&d["token"])) && short(&d["scope"], 110),
        "fields",
    )?;
    if action != "add" {
        check(key(val(&d["id"])) && key(val(&d["expected"])), "version")?
    }
    if matches!(action, "add" | "edit") {
        check(
            short(&d["title"], 96) && text(&d["content"], 16000),
            "content",
        )?;
    }
    if action == "add" {
        check(PARTS.contains(&val(&d["part"])), "part")?
    }
    if matches!(action, "verify" | "reopen") {
        check(text(&d["basis"], 1024), "basis")?
    }
    if action == "verify" {
        check(
            short(&d["evidence"], 512)
                && d["evidence"] != d["id"]
                && d["evidence"] != d["expected"],
            "evidence",
        )?
    }
    Ok(())
}
pub(crate) fn revision(
    actor: &Reader,
    action: &str,
    data: &V,
    now: Time,
    previous: &V,
) -> Result<V> {
    let mut stage = "unverified";
    let mut review = V::Null;
    let at = stamp(now);
    if !previous.is_null() {
        check(previous["status"] != "withdrawn", "unavailable")?;
        check(now >= instant(val(&previous["at"]))?, "clock")?;
        match action {
            "verify" => {
                check(previous["status"] == "unverified", "state")?;
                stage = "verified";
                review = json!({"reviewer":actor.operator.as_ref().unwrap_or(&actor.subject),"at":at,"basis":data["basis"],"evidence":data["evidence"],"reviewed_version":data["expected"]});
            }
            "reopen" => check(previous["status"] == "verified", "state")?,
            "withdraw" => stage = "withdrawn",
            _ => (),
        }
    }
    check(
        previous.is_null() == matches!(action, "add" | "import"),
        "state",
    )?;
    let source = if matches!(action, "add" | "edit" | "import") {
        data
    } else {
        previous
    };
    let mut event = json!({"previous":data["expected"],"at":at,"action":action,"status":stage,"actor":actor.subject,"session":actor.session,"stamp":actor.stamp,
        "title":if stage=="withdrawn"{""}else{string(&source["title"])?},"content":if stage=="withdrawn"{""}else{string(&source["content"])?},
        "review":review,"reason":if action=="reopen"{&data["basis"]}else{&V::Null}});
    if let Some(o) = &actor.operator {
        event["operator"] = o.clone().into();
        event["operator_kind"] = json!(actor.operator_kind);
    }
    Ok(merge(event, labels(data, previous, stage)?))
}
pub(crate) fn present(ident: &V, e: &V, version: &str, detail: bool) -> Result<V> {
    check(
        matches!(val(&e["status"]), "unverified" | "verified"),
        "unavailable",
    )?;
    let reviewed = e["status"] == "verified";
    check(reviewed != e["review"].is_null(), "integrity")?;
    let mut out = pick(ident, &["id", "scope", "part", "origin"]);
    out = merge(out, pick(e, &["title", "content"]));
    out = merge(
        out,
        json!({"version":version,"verification":e["status"],"use":if reviewed{"reviewed"}else{"reference_only"},"known_at":e["at"],"source":ident["source"].as_str().filter(|s|!s.is_empty()).map(str::to_owned).unwrap_or_else(||digest(ident))}),
    );
    for k in ["purpose", "occurred_on"] {
        if let Some(v) = e.get(k) {
            out[k] = v.clone()
        }
    }
    if ident["origin"] == "legacy" {
        let legacy = &ident["legacy"];
        out["old_id"] = ident["old_id"].clone();
        out = merge(out, pick(legacy, &["history", "issues"]));
        if legacy["origin"].get("custody").is_some() {
            out["attribution"] = "unknown".into();
            out["restricted_to_session"] = true.into();
        }
        if detail {
            out["legacy"] = pick(
                legacy,
                &["layer", "classification", "protection", "history_gaps"],
            );
            out["legacy"]["missing"] = legacy["origin"]["missing"].clone();
        }
    }
    if detail {
        if e.get("operator").is_some() {
            out["subject"] = ident["subject"].clone();
            out["session_subject"] = e["actor"].clone();
            out = merge(out, pick(e, &["operator", "operator_kind"]));
        }
        out = merge(out, pick(e, &["review", "action", "reason"]));
    }
    Ok(out)
}
