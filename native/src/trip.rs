//! 出行线索只保留原句及字符位置。同一时刻冲突并列，改口或有效状态转换才覆盖。
use crate::{
    clues::{any, cue, full, hit},
    codec::val,
    search::clean,
};
use serde_json::{Value as V, json};
use std::collections::HashSet;
pub(crate) const GROUPS: [(&str, &[&str]); 3] = [
    ("transport", &["ride", "fare"]),
    ("tickets", &["order", "price", "offer"]),
    ("company", &["bring"]),
];
pub(crate) fn select(question: Option<&str>) -> Vec<&'static str> {
    let q = question.map(clean);
    GROUPS
        .iter()
        .filter_map(|(k, _)| {
            q.as_ref()
                .is_none_or(|s| hit(&format!("trip.queries.{k}"), s))
                .then_some(*k)
        })
        .collect()
}
type Add<'a> = dyn FnMut(&str, &str, &str) + 'a;
fn transport(s: &str, add: &mut Add) {
    if rx!("不是|并非|没能|没法|未能|取消失败|取消不了|想要|再说|失败|能否|说不准|[出付]不|承担不|不成|不起").is_match(s){return}
    if rx!("拼车|顺风车").is_match(s) {
        if rx!("取消(?:了)?(?:拼车|顺风车)|(?:拼车|顺风车)(?:已|已经)?取消|不拼车了").is_match(s){add("ride","取消拼车","cancelled")}
        else if rx!("(?:拼车|顺风车)(?:时间)?(?:改到|改为|改成|提前|推迟|延期)").is_match(s){add("ride","拼车有调整","changed")}
        else if rx!("(?:约了|约好|说好|定好|确认|确定|决定|安排了|一起)(?:了|要)?(?:拼车|顺风车)|(?:拼车|顺风车)(?:已|已经)?(?:约好|定好|确认)").is_match(s){add("ride","约好拼车","arranged")}
    }
    if rx!("车费|路费").is_match(s) {
        if rx!("对半分|平摊|均摊|各付一半|各出一半|aa制").is_match(s) {
            add("fare", "分摊车费", "split")
        } else if rx!("(?:车费|路费)(?:由)?(?:我|他|她)(?:来)?(?:出|付|承担)").is_match(s)
        {
            add("fare", "提到承担费用", "offered")
        }
    }
}
fn tickets(s: &str, add: &mut Add) {
    if s.contains("车票") || s.contains("机票") || !rx!("门票|票价|买票|购票|退票").is_match(s)
    {
        return;
    }
    if !rx!("车费|路费|总计|合计|一共|大约|预计|估计|大概|左右|起|上下|最低|最高|不是|并非|原价|原来|之前|以前|曾经|过去|说错了|[~至]").is_match(s){
        let mut prices=cue("trip.price").captures_iter(s).flatten();
        if let Some(c)=prices.next()&&prices.next().is_none()&&cue("trip.amount").find_iter(s).count()==1{add("price",&c[1],"quoted")}
    }
    if s.contains("门票")
        && hit("trip.offer", s)
        && !rx!("请问|请假|申请|邀请|请教|请你|请大家|谁请").is_match(s)
    {
        add("offer", "提到请客", "offered")
    }
    if rx!("说|转述|提醒|想|要去|申请|等待|待退|正在|失败|不|别|没能|并非|否认|能否|要买|会买|应该|再买|谁|之前|以前|原来").is_match(s){return}
    if rx!("没|未").is_match(s) && rx!("后来|结果|终于|但|又|最终|接着").is_match(s) {
        return;
    }
    if rx!("门票(?:还)?(?:没有|没|尚未|未)(?:买|购)|(?:没有|没|未)(?:买|购)(?:好|到)?(?:门)?票")
        .is_match(s)
    {
        add("order", "未购票", "unbought")
    } else if !rx!("没|未|尚|打算|并非").is_match(s) {
        if rx!("门票(?:已|已经)?退(?:了|掉|完|回)|已(?:经)?退票|退票成功|退了门票|门票买了又退了").is_match(s){add("order","已退票","refunded")}
        else if !s.contains('退')&&rx!(r"门票(?:(?:今天|昨天|前天)(?:早上|上午|下午|晚上)?)?(?:已|已经)?(?:买好|买了|买到|购入|购得|已买|已购)|门票已经(?:买|购)|(?:已|已经)(?:买票|购票)|买(?:了|好|到)[\u4e00-\u9fff]{0,8}?门票|(?:购|买)票成功").is_match(s){add("order","已购票","purchased")}
    }
}
fn company(s: &str, add: &mut Add) {
    if rx!("带不带|要带|说|建议|别带|不能带|不让带|不准带|禁止带|忘了|没|尚未|不想|不打算|愿意|犹豫|想带|一定带|不是|只带|带来|顺带|携带|带宽|能带|可以带|不要带|带上了|[、及]").is_match(s){return}
    if s.matches('带').count() != 1 || rx!("不[^带].{0,7}带|想要带|试试带|是否能").is_match(s)
    {
        return;
    }
    if let Some(c) = ["trip.bring_no", "trip.bring"]
        .into_iter()
        .find_map(|k| cue(k).captures(s).ok().flatten())
    {
        let v = &c[1];
        if !matches!(
            v,
            "我" | "他" | "她" | "它" | "这次" | "就" | "决定" | "了" | "去"
        ) && !rx!("和|与|去|带|还是|的|这次|展|活动|决定|觉得|约好|谁|不").is_match(v)
        {
            add(
                "bring",
                v,
                if s.contains("不带") {
                    "leave"
                } else {
                    "bring"
                },
            )
        }
    }
}
pub(crate) fn extract(body: &str, groups: &[&str]) -> Vec<V> {
    let plain = clean(body);
    if !hit("trip.sign", &plain)
        || any(
            &["change.opt_out", "event.conditional", "change.mention"],
            &plain,
        )
    {
        return vec![];
    }
    let mut out = vec![];
    let mut previous: Option<regex::Match<'_>> = None;
    for piece in rx!(r"[^,，。；;！!\r\n]+").find_iter(body) {
        let prior = previous.take();
        let s = clean(piece.as_str());
        if s.is_empty() || any(&["trip.unsafe", "trip.denial"], &s) {
            continue;
        }
        let revised = hit("trip.revision", &s);
        let make = |field: &str, value: &str, status: &str, start: usize| json!({"field":field,"value":value,"status":status,"revised":revised,"start":body[..start].chars().count(),"end":body[..piece.end()].chars().count(),"quote":&body[start..piece.end()]});
        let mut facts = Vec::new();
        let mut add = |field: &str, value: &str, status: &str| {
            facts.push(make(field, value, status, piece.start()))
        };
        if groups.contains(&"transport") {
            transport(&s, &mut add)
        }
        if groups.contains(&"tickets") {
            tickets(&s, &mut add)
        }
        let offer = if groups.contains(&"tickets") {
            if s.contains("门票")
                && !rx!("车费|路费|不|未|没|请|车票|机票|付|退|申请|餐").is_match(&s)
            {
                previous = Some(piece)
            }
            prior.filter(|p| {
                matches!(body[p.end()..piece.start()].trim(), "," | "，")
                    && full("trip.offer_next", &s).is_some()
            })
        } else {
            None
        };
        out.extend(facts);
        if let Some(p) = offer {
            out.push(make("offer", "提到请客", "offered", p.start()))
        }
        if groups.contains(&"company") {
            company(&s, &mut |k, v, t| out.push(make(k, v, t, piece.start())))
        }
    }
    if rx!("(?:后来|最后|实际|但|结果|不过|又|还是).{0,6}(?:没|未|不)(?:有)?(?:约好|定好|约成|拼成|确认|决定)").is_match(&plain){
        out.retain(|r|r["field"]!="ride"||r["status"]!="arranged")
    }
    out
}
fn mixed(rows: &[V]) -> bool {
    rows.iter()
        .any(|x| x["status"] != rows[0]["status"] || x["value"] != rows[0]["value"])
}
fn transition(before: &str, after: &str) -> bool {
    matches!(
        (before, after),
        ("unbought", "purchased" | "refunded")
            | ("purchased", "refunded")
            | ("arranged", "cancelled" | "changed")
            | ("changed", "cancelled")
    )
}
pub(crate) fn resolve(history: &mut [V]) -> V {
    history.sort_by(|a, b| {
        val(&a["at"])
            .cmp(val(&b["at"]))
            .then_with(|| val(&a["id"]).cmp(val(&b["id"])))
            .then_with(|| a["start"].as_u64().cmp(&b["start"].as_u64()))
    });
    let mut start = 0;
    let mut i = 0;
    for group in history.chunk_by(|a, b| a["at"] == b["at"]) {
        let prior = &history[start..i];
        if !mixed(group)
            && (group.iter().any(|r| r["revised"] == true)
                || !prior.is_empty()
                    && !mixed(prior)
                    && transition(val(&prior[0]["status"]), val(&group[0]["status"])))
        {
            start = i
        }
        i += group.len();
    }
    let current = &history[start..];
    let conflict = mixed(current);
    let mut seen = HashSet::new();
    let sources = current
        .iter()
        .map(|x| val(&x["id"]))
        .filter(|id| seen.insert(*id))
        .collect::<Vec<_>>();
    json!({"status":if conflict{"conflict"}else{val(&current[0]["status"])},"value":(!conflict).then_some(&current[0]["value"]),"sources":sources,"history":history})
}
