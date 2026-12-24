//! 组合阅读按先序计划消耗次数，逆序合并必读项和可选项。整棵树先验，再读第一份原件。
use crate::{Result, check, codec::*, view::Keys};
use serde::Deserialize;
use serde_json::{Value as V, json};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Budget {
    pub reads: usize,
    pub work: usize,
    pub reserve_work: usize,
    pub depth: usize,
}
impl Budget {
    pub fn available(self) -> Result<usize> {
        check(
            [self.reads, self.work, self.reserve_work, self.depth]
                .into_iter()
                .all(|n| (n as u64) < 1u64 << 53),
            "INVALID_BUDGET",
        )?;
        Ok(self.reads.min(
            self.work
                .checked_sub(self.reserve_work)
                .ok_or("INVALID_RESERVE")?,
        ))
    }
}
fn required() -> bool {
    true
}
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Node {
    pub key: String,
    pub unit: String,
    pub parent: Option<String>,
    #[serde(default = "required")]
    pub required: bool,
}
#[derive(Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Slot {
    pub key: String,
    pub part: String,
    #[serde(default)]
    pub kinds: Vec<String>,
    #[serde(default)]
    pub origins: Vec<String>,
    #[serde(default)]
    pub same_event: bool,
}
impl Slot {
    pub fn accepts(&self, n: &V, phrase: &str) -> bool {
        (self.kinds.is_empty() || self.kinds.iter().any(|s| n["kind"] == *s))
            && (self.origins.is_empty() || self.origins.iter().any(|s| n["origin"] == *s))
            && (!self.same_event || n["event"] == phrase)
    }
}
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    pub nodes: Vec<Node>,
    pub slots: Option<Vec<Slot>>,
}
fn identifier(id: &str) -> bool {
    !id.trim().is_empty() && id.chars().count() <= 128
}
fn keys(names: &[String]) -> bool {
    names.len() <= 32
        && names.iter().all(|s| key(s))
        && names
            .iter()
            .collect::<std::collections::BTreeSet<_>>()
            .len()
            == names.len()
}
impl Plan {
    pub fn handover(signed: bool) -> Self {
        let mut plan:Self=serde_json::from_value(json!({
            "nodes":[{"key":"handover","unit":"group"},{"key":"review","unit":"group","parent":"handover"},
              {"key":"method","unit":"method","parent":"review"},{"key":"run","unit":"run","parent":"review"},
              {"key":"responsible","unit":"responsible","parent":"handover","required":signed}],
            "slots":[{"key":"method","part":"library","kinds":["method"]},
              {"key":"run","part":"diary","kinds":["event","feedback","trial"],"origins":["observed"]},
              {"key":"responsible","part":"contacts","kinds":["promise"],"origins":["stated"]}]
        })).unwrap();
        for slot in plan.slots.as_mut().unwrap() {
            slot.same_event = true;
        }
        plan
    }
    pub(crate) fn read(
        &self,
        parts: &[String],
        budget: Budget,
        mut read: impl FnMut(&Slot) -> Result<V>,
    ) -> Result<V> {
        let mut left = budget.available()?;
        let slots = self.slots.clone().unwrap_or_else(|| {
            parts
                .iter()
                .map(|k| Slot {
                    key: k.clone(),
                    part: k.clone(),
                    ..Default::default()
                })
                .collect()
        });
        check(slots.len() <= 32, "slots")?;
        let mut by_key = BTreeMap::new();
        for slot in &slots {
            check(
                key(&slot.key)
                    && slot.key != "group"
                    && key(&slot.part)
                    && slot.part != "group"
                    && keys(&slot.kinds)
                    && keys(&slot.origins),
                "slot",
            )?;
            check(by_key.insert(&slot.key, slot).is_none(), "slots")?;
        }
        check(!self.nodes.is_empty(), "INVALID_PLAN")?;
        let mut seen = Keys::new();
        let mut children = vec![Vec::<usize>::new(); self.nodes.len()];
        let mut parents = vec![];
        for (i, node) in self.nodes.iter().enumerate() {
            check(
                identifier(&node.key)
                    && seen.insert(node.key.clone())
                    && (node.unit == "group" || by_key.contains_key(&node.unit)),
                "INVALID_NODE",
            )?;
            if i == 0 {
                check(node.parent.is_none() && node.required, "INVALID_ROOT")?
            } else {
                let parent = node.parent.as_ref().ok_or("INVALID_PARENT")?;
                while parents
                    .last()
                    .is_some_and(|&j: &usize| self.nodes[j].key != *parent)
                {
                    parents.pop();
                }
                let index = *parents.last().ok_or("INVALID_PARENT")?;
                children[index].push(i);
            }
            check(parents.len() <= budget.depth, "DEPTH_EXCEEDED")?;
            if node.unit == "group" {
                parents.push(i)
            }
        }
        check(
            self.nodes
                .iter()
                .enumerate()
                .all(|(i, n)| n.unit != "group" || !children[i].is_empty()),
            "EMPTY_GROUP",
        )?;
        let mut nodes = vec![V::Null; self.nodes.len()];
        let mut receipts = vec![];
        for (i, node) in self.nodes.iter().enumerate() {
            if node.unit == "group" {
                continue;
            }
            if left == 0 {
                nodes[i] = json!({"node":node.key,"state":"budget","reads":0,"items":[]});
                continue;
            }
            left -= 1;
            let slot = by_key[&node.unit];
            let result = read(slot)?;
            let hits = array(&result["hits"])?;
            let state = if !hits.is_empty() {
                "found"
            } else {
                match string(&result["status"])? {
                    "paused" | "budget" | "review" => "unavailable",
                    s => s,
                }
            };
            check(
                matches!(state, "found" | "unknown" | "invalid" | "unavailable")
                    && (state == "found") != hits.is_empty(),
                "INVALID_RECEIPT",
            )?;
            nodes[i] = json!({"node":node.key,"state":state,"reads":1,"items":hits});
            receipts.push(json!({"part":slot.part,"result":result}));
        }
        for (i, children) in children.into_iter().enumerate().rev() {
            if children.is_empty() {
                continue;
            }
            let mut state = "found";
            let mut reads = 0;
            for j in children {
                reads += nodes[j]["reads"].as_u64().ok_or("INVALID_RECEIPT")?;
                let outcome = val(&nodes[j]["state"]);
                if self.nodes[j].required && !matches!(outcome, "found" | "partial") {
                    state = "blocked"
                } else if outcome != "found" && state != "blocked" {
                    state = "partial"
                }
            }
            nodes[i] = json!({"node":self.nodes[i].key,"state":state,"reads":reads,"items":[]});
        }
        Ok(json!({"parts":nodes,"receipts":receipts}))
    }
}
