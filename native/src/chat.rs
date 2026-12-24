//! 单一授权范围内的对话原文核对。现场只在一次读取中生效。
pub use crate::chat_dates::{Lunar, Mention};
use crate::{Result, check, clues::hit, codec::*, view::Keys};
use chrono::{NaiveDate, Timelike};
use serde::{Deserialize, Serialize};
use serde_json::{Value as V, json};
use std::{
    collections::{BTreeSet, HashMap},
    sync::LazyLock,
};
mod association;
mod budget;
mod due;
mod lookup;
mod packet;
pub use lookup::{Review, prepare};
pub(crate) mod index;
fn checking(q: &Query) -> bool {
    q.past || hit("assoc.check_fact", q.text)
}
fn restricted(ix: &Index, i: usize) -> bool {
    let row = &ix[i];
    hit("terms.stop", &row.user)
        || hit("assoc.private", &row.user)
        || hit("assoc.private", &row.assistant)
}
fn sort_scores(scores: &HashMap<usize, f64>) -> Vec<usize> {
    let mut order = scores.keys().copied().collect::<Vec<_>>();
    order.sort_by(|a, b| scores[b].total_cmp(&scores[a]).then(b.cmp(a)));
    order
}
fn other(ix: &Index, q: &Query, items: &[Due]) -> Vec<usize> {
    let mut scores = ix
        .rank(q, items)
        .into_iter()
        .take(36)
        .enumerate()
        .map(|(k, i)| (i, 1. / (7 + k) as f64))
        .collect::<HashMap<_, _>>();
    for (k, d) in items.iter().take(2).enumerate() {
        for (j, &i) in d.links.iter().take(4).enumerate() {
            if i <= q.cut {
                let v = scores.entry(i).or_default();
                *v = v.max(1. / (5 + 4 * j + 4 * k) as f64)
            }
        }
    }
    sort_scores(&scores)
}

use index::{Due, Index, Query, atoms, terms};
static DATA: LazyLock<V> =
    LazyLock::new(|| strict_json(include_bytes!("../assets/chat.json")).expect("内置对话用词"));
fn caption(k: &str) -> &'static str {
    val(&DATA[k])
}
fn count(s: &str) -> usize {
    s.chars().count()
}
fn seconds(a: Time, b: Time) -> f64 {
    (a - b).num_microseconds().unwrap() as f64 / 1e6
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Turn {
    pub turn: u64,
    pub time: String,
    pub user: String,
    #[serde(default)]
    pub assistant: String,
}
impl Turn {
    pub fn render(&self) -> String {
        let mut s = format!("〔{}·{}〕用户：{}", self.turn, self.time, self.user);
        if !self.assistant.is_empty() {
            s.push_str("\n助手：");
            s.push_str(&self.assistant)
        }
        s
    }
    /// 功能名：检查发言位置、角色和时区。适用条件：已完成授权筛选的原轮。
    /// 子功能：保留时间原文，拒绝伪造角色和章节标签。不适用条件：不代替轮间顺序校验。
    pub(crate) fn checked(&self, labels: bool) -> Result<Time> {
        check((1..1u64<<63).contains(&self.turn)&&rx!(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$").is_match(&self.time)&&!self.user.trim().is_empty()&&[&self.user,&self.assistant].into_iter().all(|s|count(s)<=3200&&!hit("answer.marker",s)),"turn")?;
        if labels {
            check(
                !hit("chat.label", &self.user)
                    && !hit(
                        "chat.label",
                        self.assistant
                            .strip_prefix("我答：")
                            .unwrap_or(&self.assistant),
                    ),
                "marker",
            )?
        }
        let mut time = self.time.replace(' ', "T");
        if time.as_bytes().get(16) != Some(&b':') {
            time.insert_str(16, ":00")
        }
        instant(&time)
    }
}
#[derive(Clone, Debug, Serialize)]
pub struct Reminder {
    pub turn: u64,
    pub hint: Mention,
}
#[derive(Clone, Debug, Serialize)]
pub struct Association {
    pub turn: u64,
    pub kind: &'static str,
    pub anchors: Vec<String>,
}
#[derive(Clone, Debug, Serialize, Default)]
pub struct Recall {
    pub status: &'static str,
    pub prompt: String,
    pub used_turns: Vec<u64>,
    pub reminders: Vec<Reminder>,
    pub omitted_recent: Vec<u64>,
    pub associations: Vec<Association>,
    pub disputed_turns: Vec<u64>,
    pub omitted_due: Vec<u64>,
}
impl Recall {
    fn status(status: &'static str) -> Self {
        Self {
            status,
            ..Default::default()
        }
    }
}

pub struct Conversation {
    binding: String,
    index: Index,
}
fn binding(s: &str) -> Result<()> {
    check(!s.trim().is_empty() && count(s) <= 512, "binding")
}
impl Conversation {
    pub fn new(scope: &str) -> Result<Self> {
        binding(scope)?;
        Ok(Self {
            binding: scope.into(),
            index: Index::default(),
        })
    }
    pub fn extend(&mut self, scope: &str, rows: &[Turn], calendar: Option<&Lunar>) -> Result<()> {
        binding(scope)?;
        check(scope == self.binding, "unavailable")?;
        self.index.append(rows, None, calendar)
    }
}

const BUDGETS: [(&str, usize); 3] = [("low", 3200), ("medium", 16000), ("high", 32000)];
pub fn limits() -> V {
    BUDGETS
        .into_iter()
        .map(|(k, n)| (k.to_owned(), json!(n)))
        .collect::<serde_json::Map<_, _>>()
        .into()
}
pub fn limit(level: &str) -> Result<usize> {
    BUDGETS
        .iter()
        .find(|x| x.0 == level)
        .map(|x| x.1)
        .ok_or("budget")
}

#[derive(Default)]
pub enum Mode<'a> {
    #[default]
    Review,
    Calendar,
    Lookup(Option<&'a BTreeSet<u64>>),
}
pub struct Request<'a> {
    pub question: &'a str,
    pub now: Time,
    pub max_chars: usize,
    pub recent: &'a [Turn],
    pub mode: Mode<'a>,
}
impl Conversation {
    /// 功能名：核对对话原文及提醒。适用条件：已绑定范围，提供本轮时间、临时原文和预算。
    /// 子功能：先检查时区与顺序，随后按场合交付整组原轮，最后撤除现场。不适用条件：不在本轮之外保留现场记录。
    pub fn read(&mut self, scope: &str, req: Request, calendar: Option<&Lunar>) -> Result<Recall> {
        binding(scope)?;
        if scope != self.binding {
            return Ok(Recall::status("stale"));
        }
        check(
            !req.question.trim().is_empty() && count(req.question) <= 3200,
            "question",
        )?;
        let basic = matches!(req.mode, Mode::Review);
        check(
            req.recent.len() <= 8 && (basic || req.recent.is_empty()),
            "recent",
        )?;
        check(
            req.max_chars <= BUDGETS[0].1 || basic && BUDGETS.iter().any(|p| p.1 == req.max_chars),
            "max_chars",
        )?;
        if let Mode::Lookup(Some(ids)) = req.mode {
            check(!ids.contains(&0), "only")?
        }
        let ix = &mut self.index;
        let cut = ix.len();
        check(cut == 0 || ix[cut].at <= req.now, "future")?;
        ix.append(req.recent, Some(req.now), calendar)?;
        let out = Self::read_current(ix, cut, req);
        ix.rewind(cut);
        out
    }
    fn read_current(ix: &Index, cut: usize, req: Request) -> Result<Recall> {
        if ix.len() == 0 {
            return Ok(Recall::status("empty"));
        }
        let q = Query::parse(req.question, req.now, cut);
        let n = req.max_chars;
        if !matches!(req.mode, Mode::Review) {
            let card = packet::calendar(ix, &q, n);
            if let Mode::Lookup(only) = req.mode {
                if only.is_some_and(|ids| card.used_turns.iter().any(|k| !ids.contains(k))) {
                    return Ok(Recall::status("incomplete"));
                }
                if card.status == "empty" {
                    return lookup::evidence(ix, &q, n, only);
                }
            }
            return Ok(card);
        }
        let out = packet::assemble(ix, &q, n);
        Ok(if n > BUDGETS[0].1 {
            budget::supplement(ix, &q, out, n)
        } else {
            out
        })
    }
}
/// 功能名：从同一事件的日记原件复核对话。适用条件：已授权的编号与可见事件。
/// 子功能：筛掉非本人陈述、伪造标签和时序倒置，保留原轮编号及实际引用。不适用条件：不跨事件借用证据。
pub fn review_diary(
    v: &crate::view::View,
    event: &str,
    originals: &[(u64, String)],
    message: &str,
    cap: usize,
) -> Result<V> {
    check(text(&json!(event), 96), "request")?;
    let mut previous = 0;
    let mut seen = Keys::new();
    let usable = v.event_ids(event);
    let mut rows = vec![];
    let mut refs = HashMap::new();
    let mut omitted = 0;
    let mut out_of_order = 0;
    let mut prior = None;
    for (n, id) in originals {
        check(
            previous < *n && *n < 1u64 << 63 && key(id) && seen.insert(id.to_owned()),
            "sources",
        )?;
        previous = *n;
        if !usable.contains(id) {
            continue;
        }
        let entry = v.row(id)?;
        let note = &entry.note;
        if note["part"] != "diary"
            || note["kind"] != "message"
            || !entry.root()
            || note["origin"] != "stated"
            || note["role"] != "normal"
        {
            continue;
        }
        let row = Turn {
            turn: *n,
            time: val(&note["occurred"]).into(),
            user: val(&note["body"]).into(),
            assistant: String::new(),
        };
        let Ok(t) = row.checked(true) else {
            omitted += 1;
            continue;
        };
        if prior.is_some_and(|prev| t < prev) {
            out_of_order += 1;
            continue;
        }
        prior = Some(t);
        rows.push(row);
        refs.insert(*n, id);
    }
    let mut window = Conversation::new(&v.head)?;
    window.extend(&v.head, &rows, None)?;
    let packet = window.read(
        &v.head,
        Request {
            question: message,
            now: v.at,
            max_chars: cap,
            recent: &[],
            mode: Mode::Review,
        },
        None,
    )?;
    let sources = packet
        .used_turns
        .iter()
        .map(|n| (*n, refs[n]))
        .collect::<Vec<_>>();
    Ok(
        json!({"head":v.head,"packet":packet,"sources":sources,"omitted_format":omitted,"omitted_order":out_of_order}),
    )
}
pub(crate) fn preview(v: &crate::view::View, args: &V, cap: usize) -> Result<V> {
    let event = val(&args["event"]);
    let mut notes = vec![];
    for k in v.event_ids(event) {
        let note = &v.row(&k)?.note;
        if note["part"] == "diary" && note["kind"] == "message" && note["event"] == event {
            notes.push((instant(val(&note["occurred"]))?, k))
        }
    }
    notes.sort_unstable();
    let originals = notes
        .into_iter()
        .enumerate()
        .map(|(i, (_, k))| (i as u64 + 1, k))
        .collect::<Vec<_>>();
    let d =
        review_diary(v, event, &originals, val(&args["question"]), cap).map_err(|_| "request")?;
    let p = &d["packet"];
    Ok(
        json!({"status":p["status"],"prompt":p["prompt"],"used":count(val(&p["prompt"])),"limit":cap,"sources":d["sources"],"omitted_format":d["omitted_format"]}),
    )
}
#[cfg(test)]
pub(crate) fn compare(x: &V) -> Result<V> {
    let rows = |k: &str| {
        serde_json::from_value::<Vec<Turn>>(x.get(k).cloned().unwrap_or_else(|| json!([])))
            .map_err(|_| "turn")
    };
    let mut c = Conversation::new("local")?;
    c.extend("local", &rows("history")?, None)?;
    let recent = rows("recent")?;
    let only = serde_json::from_value::<Option<BTreeSet<u64>>>(x["only"].clone()).unwrap();
    let mode = if x["lookup"] == true {
        Mode::Lookup(only.as_ref())
    } else if x["dates_only"] == true {
        Mode::Calendar
    } else {
        Mode::Review
    };
    let input = Request {
        question: val(&x["question"]),
        now: instant(val(&x["now"]))?,
        max_chars: x["max_chars"].as_u64().unwrap() as usize,
        recent: &recent,
        mode,
    };
    let out = c.read(
        if x["stale"] == true {
            "changed"
        } else {
            "local"
        },
        input,
        None,
    )?;
    assert_eq!(c.index.len(), array(&x["history"])?.len());
    Ok(json!(out))
}
