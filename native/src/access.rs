//! 受管账户的授权草案、发布与持有人核对。
use crate::{Result, check, codec::*, store, view::Keys};
use serde_json::{Value as V, json};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
};
pub mod plan;
mod policy;
pub use policy::*;
pub const TABLE: &str = "read-access.json";
pub const HEAD: &str = "read-access.head.json";
pub const LOCK: &str = "read-access.lock";
pub const VERSION: &str = "issued-access/1";
const LIMIT: usize = 1 << 20;
const SIDE: &str = "issued-access-side/1";
const TOTAL: usize = 32 * LIMIT;
const RESERVE: usize = 65536;
mod issued;
pub use issued::*;
mod authority;
pub(crate) use authority::random;
pub use authority::{Authority, finish};
mod console;
pub use console::Console;
