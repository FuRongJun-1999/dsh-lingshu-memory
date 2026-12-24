//! 灵枢原生内核。应用层只接收校验完成的快照。
#[macro_use]
mod clues;
pub mod catalog;
mod codec;
pub mod learning;
mod ledger;
pub mod search;
mod store;
pub use codec::{canonical, genesis, strict_json};
pub use ledger::Ledger;
pub use store::Journal;
pub type Result<T> = std::result::Result<T, &'static str>;

/// 功能名：保留原版拒绝码。适用条件：已有布尔判断。
/// 子功能：失败直接终止当前操作。不适用条件：不吞掉存储错误。
pub fn check(condition: bool, code: &'static str) -> Result<()> {
    if condition { Ok(()) } else { Err(code) }
}

pub mod server;
mod session;
pub mod view;
pub use codec::{Time, instant, key, stamp};
pub use ledger::local_scope;
pub use session::{Session, now, plugins};
pub mod access;
mod appointment;
mod assets;
mod attention;
mod biography;
mod changes;
pub mod chat;
mod chat_dates;
mod checklist;
pub mod codex;
mod contact;
mod contact_actions;
pub mod dsh;
mod episodes;
pub use episodes::{ACTORS as EPISODE_ACTORS, ROLES as EPISODE_ROLES, UNIQUE as EPISODE_UNIQUE};
mod event_links;
mod event_tree;
pub mod evidence;
mod heat;
pub mod inbox;
mod inquiry;
mod knowledge;
pub mod legacy;
pub mod levels;
pub mod managed;
pub mod mcp;
mod network;
mod network_paths;
mod notebook;
pub use notebook::CATEGORIES as NOTE_CATEGORIES;
mod planner;
/// 功能名：登记本机样件的摘要。适用条件：持有人明确选择的普通文件。
/// 子功能：限制读取量，返回与浏览器相同的 SHA-256。不适用条件：不保存文件名和内容。
pub fn sample_file(path: &std::path::Path) -> Result<String> {
    store::bounded(path, 8 * 1024 * 1024, false)
        .map(|bytes| codec::sha(&bytes))
        .map_err(|e| {
            if e == "journal_limit" {
                "sample_large"
            } else {
                "sample_read"
            }
        })
}
pub mod project;
pub mod reader;
pub mod reading;
mod reading_bundle;
mod recall;
pub mod receipt;
mod reconstruction;
#[cfg(test)]
mod regression;
pub mod review;
mod signals;
pub mod transfer;
mod trip;
pub mod turns;
mod value_route;
pub mod verification;
mod workflow;
mod working;
mod zones;
