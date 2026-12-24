//! 经历卡只绑定已见原件。人员自述与试验结论分别复核。
use crate::{
    Result,
    catalog::{annotation, decode},
    check,
    codec::*,
    contact,
    view::{Keys, Row, View},
    workflow::{Outcome, Task},
};
use serde_json::{Value as V, json};
use std::collections::BTreeMap;
pub const ROLES: [&str; 8] = [
    "paper", "read", "plan", "start", "finish", "abort", "result", "repeat",
];
pub const ACTORS: [&str; 4] = ["read", "plan", "start", "repeat"];
pub const UNIQUE: [&str; 6] = ["read", "start", "finish", "abort", "result", "repeat"];
fn roles(r: &Row) -> &'static [&'static str] {
    let n = &r.note;
    if !r.root() || n["complete"] != true || n["against"] != json!([]) {
        return &[];
    }
    match (n["kind"].as_str().unwrap(), n["origin"].as_str().unwrap()) {
        ("claim" | "message", "stated") => &["paper"],
        ("event", "observed") => &["read", "start", "finish", "abort"],
        ("goal", "stated") => &["plan"],
        ("trial", "observed") => &["result", "repeat"],
        _ => &[],
    }
}
fn inputs(t: &V) -> V {
    let mut x = json!({});
    for a in t["inputs"].as_array().into_iter().flatten() {
        if let Some(k) = a[0].as_str() {
            x[k] = a[1].clone();
        }
    }
    x
}
fn trial(t: &V, include: bool) -> V {
    if t.is_null() {
        return V::Null;
    }
    let mut data = t.clone();
    if include {
        data["inputs"] = inputs(t)
    } else {
        data.as_object_mut().unwrap().remove("inputs");
    }
    data
}
type Map<T> = BTreeMap<String, T>;
pub(crate) struct Book<'a> {
    v: &'a View,
    pub(crate) sources: Map<&'a Row>,
    people: Vec<contact::Record<'a>>,
    created: Map<u64>,
    pub(crate) rows: Vec<&'a Row>,
    pub cards: Map<V>,
    reserved: Map<Keys>,
}
impl<'a> Book<'a> {
    pub fn new(v: &'a View, event: &V) -> Result<Self> {
        check(text(event, 96), "episode_event")?;
        let created = v
            .controls
            .iter()
            .filter(|r| r.note["part"] == "contacts")
            .map(|r| (r.id().to_owned(), r.card["revision"].as_u64().unwrap()))
            .collect::<Map<_>>();
        let people = contact::records(v, false)
            .into_iter()
            .filter(|r| r.row.note["kind"] == "person" && created.contains_key(&r.key))
            .collect();
        let sources = v
            .rows
            .iter()
            .filter(|r| r.readable() && r.note["event"] == *event && !roles(r).is_empty())
            .map(|r| (r.id().into(), r))
            .collect();
        let mut b = Self {
            v,
            sources,
            people,
            created,
            rows: vec![],
            cards: Map::new(),
            reserved: Map::new(),
        };
        for r in v
            .controls
            .iter()
            .filter(|r| r.active() && r.note["kind"] == "episode" && r.note["event"] == *event)
        {
            b.rows.push(r);
            let Ok(data) = decode(&v.scope, r) else {
                continue;
            };
            let links = &data["links"];
            if !exact(&data, &["links"]) || !fields(links, &ROLES) {
                continue;
            }
            for role in UNIQUE {
                if let Ok(k) = id_str(&links[role]["id"]) {
                    b.reserved
                        .entry(k.into())
                        .or_default()
                        .insert(r.id().into());
                }
            }
            if b.validate(links, &V::Null, r.card["revision"].as_u64())
                .is_ok()
            {
                b.cards.insert(r.id().into(), links.clone());
            }
        }
        for set in b.reserved.values().filter(|s| s.len() > 1) {
            for k in set {
                b.cards.remove(k);
            }
        }
        Ok(b)
    }
    /// 功能名：核对一次经历的角色及时序。适用条件：本人明确给出每个阶段的原件。
    /// 子功能：拒绝跨事项、重复来源、时序倒置与同人复测。不适用条件：不以材料的作者推断执行人。
    fn validate(&self, links: &V, prev: &V, revision: Option<u64>) -> Result<()> {
        check(
            fields(links, &ROLES) && links != &json!({}),
            "episode_fields",
        )?;
        let mut used = Keys::new();
        let mut notes = Map::new();
        for (role, item) in links.as_object().unwrap() {
            check(
                fields(
                    item,
                    if ACTORS.contains(&role.as_str()) {
                        &["id", "person"]
                    } else {
                        &["id"]
                    },
                ),
                "episode_fields",
            )?;
            let k = id_str(&item["id"]).map_err(|_| "episode_fields")?;
            let r = *self
                .sources
                .get(k)
                .filter(|r| roles(r).contains(&role.as_str()))
                .ok_or("episode_source")?;
            check(used.insert(k.into()), "episode_duplicate")?;
            if let Some(rev) = revision {
                check(r.card["revision"].as_u64().unwrap() < rev, "episode_time")?
            } else if UNIQUE.contains(&role.as_str()) {
                check(
                    self.reserved
                        .get(k)
                        .is_none_or(|set| set.iter().all(|x| *prev == *x)),
                    "episode_duplicate",
                )?
            }
            if let Some(person) = item.get("person") {
                let actor = id_str(person).map_err(|_| "episode_person")?;
                check(self.people.iter().any(|x| x.key == actor), "episode_person")?;
                check(
                    revision.is_none_or(|n| self.created[actor] < n),
                    "episode_time",
                )?
            }
            notes.insert(role.clone(), &r.note);
        }
        let has = |k: &str| notes.contains_key(k);
        check(
            (!has("read") || has("paper"))
                && !(has("finish") && has("abort"))
                && (!(has("finish") || has("abort")) || has("start"))
                && (!(has("result") && has("start")) || has("finish")),
            "episode_sequence",
        )?;
        for (a, b) in [
            ("paper", "read"),
            ("plan", "start"),
            ("plan", "result"),
            ("start", "abort"),
            ("start", "finish"),
            ("finish", "result"),
            ("result", "repeat"),
        ] {
            if has(a) && has(b) {
                check(
                    instant(string(&notes[a]["occurred"])?)?
                        <= instant(string(&notes[b]["occurred"])?)?,
                    "episode_time",
                )?
            }
        }
        if has("repeat") {
            check(has("finish") && has("result"), "episode_repeat")?;
            let (a, b) = (notes["result"], notes["repeat"]);
            let (p, q) = (&links["start"]["person"], &links["repeat"]["person"]);
            check(
                !p.is_null()
                    && !q.is_null()
                    && p != q
                    && a["source"] != b["source"]
                    && ["method", "version", "split"]
                        .iter()
                        .all(|k| a["trial"][*k] == b["trial"][*k])
                    && inputs(&a["trial"]) == inputs(&b["trial"]),
                "episode_repeat",
            )?
        }
        Ok(())
    }
    fn test(&self, links: &V, role: &str) -> &V {
        links[role]["id"]
            .as_str()
            .and_then(|k| self.sources.get(k))
            .map_or(&V::Null, |r| &r.note["trial"])
    }
    pub fn requirement(&self, id: &str, role: &str) -> V {
        let links = self.cards.get(id);
        let first = links.and_then(|l| self.test(l, "result")["passed"].as_bool());
        let other = links.and_then(|l| self.test(l, "repeat")["passed"].as_bool());
        let why = if links.is_none() {
            "missing"
        } else if first.is_none() {
            "no_result"
        } else if other.is_some() && first != other {
            "disagree"
        } else if first == Some(false) {
            "failed"
        } else if role == "repeat" && other.is_none() {
            "no_repeat"
        } else {
            ""
        };
        let mut res = json!({"role":role,"id":links.map(|_|id),"title":if role=="trial"{"试验通过"}else{"双人复测通过"},"review":null,"state":if links.is_none(){"missing"}else if !why.is_empty(){"pending"}else{"met"}});
        if !why.is_empty() {
            res["reason"] = why.into()
        }
        res
    }
    fn packet(&self, a: &V) -> Result<V> {
        let id = id_str(&a["id"]).map_err(|_| "episode_unavailable")?;
        let p = &a["participant"];
        check(p.is_null() || id_str(p).is_ok(), "episode_unavailable")?;
        let limit = crate::reading::number(a.get("max_bytes").unwrap_or(&json!(4096)), 65536)?;
        check(limit >= 256, "budget")?;
        let include = boolean(a, "include_inputs", false).map_err(|_| "fields")?;
        let mode = a
            .get("mode")
            .map(|v| v.as_str().unwrap_or(""))
            .unwrap_or("detail");
        check(
            matches!(mode, "detail" | "questions" | "review") && (!include || mode != "questions"),
            "fields",
        )?;
        let base = json!({"head":self.v.head,"action_authorized":false,"status":"unavailable"});
        let Some(links) = self.cards.get(id) else {
            return Ok(base);
        };
        if !p.is_null() && !self.people.iter().any(|x| x.key == *p) {
            return Ok(base);
        }
        let mut actors = json!({});
        for k in ACTORS {
            let actor = &links[k]["person"];
            actors[k] = json!(if actor.is_null() {
                "unknown"
            } else if p.is_null() {
                "unbound"
            } else if p == actor {
                "same"
            } else {
                "other"
            })
        }
        let phase = ["abort", "finish", "start"]
            .into_iter()
            .find(|k| links.get(*k).is_some())
            .unwrap_or("unknown");
        let first = self.test(links, "result");
        let repeat = self.test(links, "repeat");
        let (x, y) = (&first["passed"], &repeat["passed"]);
        let comparison = if y.is_null() {
            "none"
        } else if x == y {
            "agree"
        } else {
            "disagree"
        };
        let mut claims = ["read", "plan", "start"]
            .into_iter()
            .filter(|r| actors[*r] == "same")
            .collect::<Vec<_>>();
        if actors["start"] == "same" {
            if phase != "start" {
                claims.push(phase)
            }
            if !x.is_null() {
                claims.push(if *x == true {
                    "recorded_pass"
                } else {
                    "recorded_fail"
                })
            }
        }
        if actors["repeat"] == "same" {
            claims.push(if *y == true {
                "repeat_pass"
            } else {
                "repeat_fail"
            })
        }
        let stages = ROLES
            .into_iter()
            .filter(|k| links.get(*k).is_some())
            .collect::<Vec<_>>();
        let mut data = json!({"head":self.v.head,"action_authorized":false,"episode":id,"status":"recorded","attribution":"owner_declaration","stages":stages,"actors":actors,"execution":phase,"self_claims":claims,"trial":trial(first,include),"repeat_passed":y,"comparison":comparison});
        if mode != "detail" {
            let same = |k: &str, val: &V| {
                (!val.is_null() && (actors[k] == "same" || actors[k] == "other"))
                    .then(|| actors[k] == "same")
            };
            let (a, b) = (same("start", x), same("repeat", y));
            let q = json!({"head":self.v.head,"episode":id,"status":"recorded","attribution":"owner_declaration","binding":&digest(&json!(["questions-v1",self.v.head,id,p]))[..32],"passed":x,"repeat_passed":y,"comparison":comparison,"action_authorized":false,"answers":{"初测人是否为我":a,"复测人是否为我":b,"可自述初测":a==Some(true),"可自述复测":b==Some(true),"两次都登记通过":(!y.is_null()).then(||*x==true&&*y==true),"允许外部行动":false}});
            if mode == "questions" {
                data = q
            } else {
                data["questions"] = q
            }
        }
        let size = canonical(&data).len();
        if size > limit {
            return Ok(
                json!({"head":self.v.head,"action_authorized":false,"status":"budget","required_bytes":size}),
            );
        }
        Ok(data)
    }
}

pub(crate) fn run(t: &Task) -> Result<Outcome> {
    match t.action {
        "episodes" => t.fields(&[], &["event"])?,
        "read_episode" => t.fields(
            &["event", "id"],
            &["participant", "include_inputs", "max_bytes", "mode"],
        )?,
        "save_episode" => t.fields(&["event", "links", "token", "previous"], &[])?,
        "retire_episode" => t.fields(&["event", "id", "token"], &[])?,
        _ => return Err("action"),
    }
    check(t.has("diary"), "unavailable")?;
    let v = t.view;
    let a = t.args;
    let event = &a["event"];
    if t.action == "episodes" {
        let saved: Keys = v
            .controls
            .iter()
            .filter(|r| r.active() && r.note["kind"] == "episode")
            .map(|r| r.note["event"].as_str().unwrap().into())
            .collect();
        let mut events = saved.clone();
        events.extend(
            v.rows
                .iter()
                .filter(|r| r.readable() && !roles(r).is_empty())
                .map(|r| r.note["event"].as_str().unwrap().to_owned()),
        );
        let mut obj = json!({"events":events,"saved_events":saved,"head":v.head});
        if !event.is_null() {
            let b = Book::new(v, event)?;
            let mut sources = b.sources.values().collect::<Vec<_>>();
            sources.sort_by_key(|r| {
                (
                    instant(r.note["occurred"].as_str().unwrap()).unwrap(),
                    r.id(),
                )
            });
            obj["event"] = event.clone();
            obj["sources"]=json!(sources.iter().map(|r|json!({"id":r.id(),"title":r.note["title"],"when":r.note["occurred"],"roles":roles(r),"trial":trial(&r.note["trial"],false)})).collect::<Vec<_>>());
            obj["people"] = json!(
                b.people
                    .iter()
                    .map(|p| json!({"id":p.key,"name":p.data["name"],"caption":p.data["caption"]}))
                    .collect::<Vec<_>>()
            );
            obj["cards"] = json!(
                b.rows
                    .iter()
                    .rev()
                    .map(|r| json!({"id":r.id(),"links":b.cards.get(r.id()),"known":r.learned}))
                    .collect::<Vec<_>>()
            );
        }
        return Ok(Outcome::Read(obj));
    }
    let b = Book::new(v, event)?;
    if t.action == "read_episode" {
        return Ok(Outcome::Read(b.packet(a)?));
    }
    if t.action == "retire_episode" {
        check(
            b.rows.iter().any(|r| r.id() == a["id"]),
            "episode_unavailable",
        )?;
        return Ok(Outcome::Write(vec![
            json!({"op":"withdraw","target":a["id"]}),
        ]));
    }
    let prev = &a["previous"];
    let old = b.rows.iter().find(|r| r.id() == *prev);
    check(prev.is_null() || old.is_some(), "episode_version")?;
    b.validate(&a["links"], prev, None)?;
    let when = old.map_or_else(
        || stamp(t.now),
        |r| r.note["occurred"].as_str().unwrap().into(),
    );
    Ok(Outcome::Write(vec![annotation(
        &v.scope,
        t.token()?,
        "diary",
        "episode",
        "经历核对",
        string(event)?,
        &when,
        &json!({"links":a["links"]}),
        prev,
    )?]))
}
/// 功能名：生成校准练习。适用条件：已选择合成示例。
/// 子功能：建立不同的查阅人、执行人和复测人，分别记录两次结果。不适用条件：不自动确认经历。
pub fn example(v: &View, tok: &str) -> Result<(Vec<V>, V)> {
    let mut changes = vec![];
    let mut people = json!({});
    let mut links = json!({});
    let event = "雨量杯校准";
    for (name, role, caption) in [
        ("乔安", "read", "查阅规程"),
        ("苏桐", "start", "现场校准"),
        ("陈砚", "repeat", "换人复测"),
    ] {
        let x = contact::annotate(
            v,
            &digest(&json!([tok, role])),
            "person",
            &json!({"name":name,"caption":caption,"aliases":[]}),
            None,
            &V::Null,
            false,
        )?;
        people[role] = x["note"]["id"].clone();
        changes.push(x)
    }
    people["plan"] = people["read"].clone();
    for (i, (role, kind, title, body)) in [
        (
            "paper",
            "claim",
            "雨量杯的读数规程",
            "十毫升刻度允许误差不超过零点二毫升。",
        ),
        (
            "read",
            "event",
            "查阅读数规程",
            "乔安读过这份规程，标出了允许误差。",
        ),
        (
            "plan",
            "goal",
            "检查十毫升刻度",
            "乔安提出在水平桌面上校准，并请另一人复测。",
        ),
        (
            "start",
            "event",
            "开始校准",
            "苏桐把雨量杯放上水平桌面，准备核对刻度。",
        ),
        (
            "finish",
            "event",
            "完成第一轮测量",
            "苏桐读数并填完第一张记录表。",
        ),
        (
            "result",
            "trial",
            "初测记录",
            "苏桐读到 10.1 毫升，登记为通过。",
        ),
        (
            "repeat",
            "trial",
            "复测记录",
            "陈砚另取记录表，读到 10.6 毫升，登记为未通过。",
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let id = format!("gauge-{role}");
        let diary = matches!(kind, "event" | "trial");
        let trial=(kind=="trial").then(||json!({"method":"十毫升刻度复核","version":"v1","split":"check","inputs":[["水平放置",true],["室内",true]],"passed":role=="result"}));
        changes.push(json!({"op":"add","note":{"id":id,"part":if diary{"diary"}else{"library"},"title":title,"kind":kind,"body":body,"occurred":stamp(v.at+chrono::Duration::minutes(i as i64-6)),"event":event,"source":id,"origin":if diary{"observed"}else{"stated"},"trial":trial}}));
        links[role] = json!({"id":id});
        if !people[role].is_null() {
            links[role]["person"] = people[role].clone()
        }
    }
    Ok((changes, json!({"event":event,"links":links})))
}
