//! 按方向和资源上限查找关系路径，结果保留原始边的顺序和可解释的截断状态。
use crate::{
    Result, check,
    codec::*,
    network::{Network, check_matter},
    reading::number,
};
use serde_json::{Value as V, json};
use std::collections::{HashMap, HashSet, VecDeque};

/// 功能名：按层访问联系人邻域或定位最短关系路径。适用条件：同一个事项中的有效关系。
/// 子功能：限制节点数、边数、半径与尝试次数。不适用条件：到达上限时不声明两人无关系。
pub(crate) fn walk(net: &Network, a: &V) -> Result<V> {
    let matter = &a["matter"];
    check_matter(matter)?;
    let start = val(&a["start"]);
    let target = a["target"].as_str();
    check(
        key(start) && (a["target"].is_null() || target.is_some_and(key)),
        "selection",
    )?;
    let direction = a.get("direction").map(val).unwrap_or("both");
    check(matches!(direction, "both" | "in" | "out"), "direction")?;
    let bound = |k: &str, default: usize, min: usize, max: usize| -> Result<usize> {
        let n = a.get(k).map(|x| number(x, max)).unwrap_or(Ok(default))?;
        check(n >= min, "budget")?;
        Ok(n)
    };
    let depth = bound("max_depth", 2, 0, 6)?;
    let nodes = bound("max_nodes", 32, 1, 128)?;
    let edges = bound("max_edges", 64, 0, 256)?;
    let steps = bound("max_steps", 256, 0, 8192)?;
    check(
        net.people.contains_key(start) && target.is_none_or(|t| net.people.contains_key(t)),
        "missing_target",
    )?;
    let mut adjacency: HashMap<&str, Vec<(&str, &str)>> = HashMap::new();
    let mut links = HashMap::new();
    for e in net.relations.get("", val(matter)) {
        let (left, right, id) = (val(&e["left"]), val(&e["right"]), val(&e["id"]));
        check(links.insert(id, e).is_none(), "link")?;
        if e["symmetric"] == true || direction != "in" {
            adjacency.entry(left).or_default().push((id, right))
        }
        if e["symmetric"] == true || direction != "out" {
            adjacency.entry(right).or_default().push((id, left))
        }
    }
    for choices in adjacency.values_mut() {
        choices.sort_unstable()
    }
    let radius = if target.is_none() {
        depth
    } else {
        depth.min(edges)
    };
    let mut queue = VecDeque::from([start]);
    let mut depths = HashMap::from([(start, 0)]);
    let mut trail = vec![start];
    let mut parents = HashMap::new();
    let mut seen = HashSet::new();
    let mut shown = vec![];
    let mut truncated = false;
    let mut found = Some(start) == target;
    'search: while !found {
        let Some(here) = queue.pop_front() else { break };
        for &(edge, other) in adjacency.get(here).into_iter().flatten() {
            if seen.contains(edge) {
                continue;
            }
            if seen.len() == steps || target.is_none() && shown.len() == edges {
                truncated = true;
                break 'search;
            }
            seen.insert(edge);
            if !depths.contains_key(other) {
                if depths[here] == radius || depths.len() == nodes {
                    truncated = true;
                    if target.is_some() {
                        break 'search;
                    }
                    continue;
                }
                trail.push(other);
                depths.insert(other, depths[here] + 1);
                parents.insert(other, (here, edge));
                if target == Some(other) {
                    found = true;
                    break 'search;
                }
                queue.push_back(other)
            }
            if target.is_none() {
                shown.push(edge)
            }
        }
    }
    let status = if let Some(end) = target {
        trail.clear();
        if found {
            truncated = false;
            trail.push(end);
            let mut at = end;
            while let Some(&(prev, e)) = parents.get(at) {
                trail.push(prev);
                shown.push(e);
                at = prev
            }
            trail.reverse();
            shown.reverse();
            "found"
        } else {
            trail.push(start);
            if truncated { "limit" } else { "disconnected" }
        }
    } else {
        "neighborhood"
    };
    let data = trail
        .into_iter()
        .map(|k| merge(net.people[k].clone(), json!({"depth":depths[k]})))
        .collect::<Vec<_>>();
    Ok(
        json!({"matter":matter,"status":status,"truncated":truncated,"steps":seen.len(),"nodes":data,"edges":shown.into_iter().map(|e|links[e]).collect::<Vec<_>>()}),
    )
}
