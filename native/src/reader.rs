//! 松笺的阅读状态。筛选与视图只保存编号，正文每次经会话重新取用。
use crate::{Result, Session, check, server::Shared, view::Keys};
use serde_json::{Value as V, json};
use std::sync::{Arc, Mutex};
use uuid::Uuid;

pub struct Reader {
    pub shared: Shared,
    pub state: V,
    pub detail: V,
    pub list: Vec<String>,
    pub pins: Keys,
    pub tab: String,
    pub phrase: String,
    pub date: String,
    pub as_known: bool,
    pub history: bool,
    pub mode: String,
    result_subject: Option<String>,
    pub detail_ticket: Option<String>,
    pub detail_subject: Option<String>,
    pub detail_candidate: bool,
    activity_version: u64,
}
impl Reader {
    pub fn new(s: Session) -> Result<Self> {
        let mut desk = Self {
            shared: Arc::new(Mutex::new(s)),
            state: V::Null,
            detail: V::Null,
            list: vec![],
            pins: Keys::new(),
            tab: "reader".into(),
            phrase: String::new(),
            date: String::new(),
            as_known: false,
            history: false,
            mode: "related".into(),
            result_subject: None,
            detail_ticket: None,
            detail_candidate: false,
            detail_subject: None,
            activity_version: 0,
        };
        desk.reload()?;
        if desk.state["demo"] == true && desk.card("delivery").is_some() {
            desk.select("delivery")?
        }
        Ok(desk)
    }
    pub fn id(&self) -> &str {
        self.detail["card"]["id"].as_str().unwrap_or("")
    }
    pub fn historical(&self) -> bool {
        !self.date.is_empty()
    }
    pub fn cards(&self) -> &[V] {
        self.state["records"].as_array().map_or(&[], Vec::as_slice)
    }
    pub fn card(&self, id: &str) -> Option<&V> {
        self.cards().iter().find(|x| x["id"] == id)
    }
    pub fn request(&self, mut args: V) -> Result<V> {
        args["config"] = self.state["config"].clone();
        if args["op"] != "configure" {
            args["head"] = self.state["head"].clone();
            self.horizon(&mut args);
        }
        self.shared.lock().map_err(|_| "unavailable")?.request(args)
    }
    fn horizon(&self, args: &mut V) {
        if self.historical() {
            args["at"] = json!(self.date);
            if self.as_known {
                args["known"] = json!(self.date)
            }
        }
    }
    pub fn reload(&mut self) -> Result<()> {
        let mut query = json!({"op":"state"});
        self.horizon(&mut query);
        let keep = self.id().to_string();
        self.detail = V::Null;
        self.state = V::Null;
        self.list.clear();
        self.detail_ticket = None;
        self.detail_subject = None;
        self.detail_candidate = false;
        self.result_subject = None;
        {
            let mut session = self.shared.lock().map_err(|_| "unavailable")?;
            self.state = session.request(query)?;
            self.activity_version = session.activity.version;
        }
        if self.state["paused"] == true {
            self.phrase.clear();
            return Ok(());
        }
        self.fill(&keep)
    }
    pub fn page(&mut self, id: &str) -> Result<()> {
        self.tab = id.into();
        self.phrase.clear();
        let selected = self.id().to_owned();
        self.fill(&selected)
    }
    pub fn pin(&mut self) {
        let k = self.id().to_owned();
        if !k.is_empty() && !self.pins.remove(&k) {
            self.pins.insert(k);
        }
    }
    pub fn search(&mut self) -> Result<()> {
        self.fill("")
    }
    fn fill(&mut self, keep: &str) -> Result<()> {
        self.detail = V::Null;
        self.list.clear();
        self.result_subject = None;
        self.detail_ticket = None;
        let mut ids = if self.phrase.trim().is_empty() {
            let mut cards = self
                .cards()
                .iter()
                .filter(|x| {
                    self.history
                        || (x["state"] == "live" || x["state"] == "conditional")
                            && x["archived"] == false
                })
                .collect::<Vec<_>>();
            cards.sort_by(|a, b| {
                b["time"]
                    .as_str()
                    .cmp(&a["time"].as_str())
                    .then_with(|| b["id"].as_str().cmp(&a["id"].as_str()))
            });
            cards
                .into_iter()
                .filter_map(|x| x["id"].as_str().map(str::to_string))
                .collect::<Vec<_>>()
        } else {
            let res=self.request(json!({"op":"find","phrase":self.phrase.trim(),"mode":self.mode,"order":"all","history":self.history}))?;
            self.result_subject = res["subject"].as_str().map(str::to_owned);
            serde_json::from_value(res["ids"].clone()).map_err(|_| "request")?
        };
        ids.retain(|k| {
            self.card(k).is_some_and(|c| match self.tab.as_str() {
                "pin" => self.pins.contains(k),
                "home" => c["time"]
                    .as_str()
                    .is_some_and(|s| self.state["at"] == s[..10]),
                "diary" | "library" | "contacts" => c["part"] == self.tab,
                _ => true,
            })
        });
        self.list = ids;
        if self.list.iter().any(|s| s == keep) {
            self.select(keep)
        } else if let Some(k) = self.list.first().cloned() {
            self.select(&k)
        } else {
            Ok(())
        }
    }
    pub fn select(&mut self, id: &str) -> Result<()> {
        let subject = self
            .result_subject
            .clone()
            .filter(|_| self.list.iter().any(|k| k == id));
        self.select_as(id, subject.as_deref(), None)
    }
    pub fn select_as(
        &mut self,
        id: &str,
        subject: Option<&str>,
        ticket: Option<&str>,
    ) -> Result<()> {
        self.detail = V::Null;
        self.detail_ticket = None;
        let mut q = json!({"op":"detail","id":id});
        if let Some(x) = subject {
            q["subject"] = x.into()
        }
        self.detail = self.request(q)?;
        self.detail_ticket = ticket.map(str::to_owned);
        self.detail_subject = subject.map(str::to_owned);
        self.detail_candidate = false;
        Ok(())
    }
    pub fn related(&self) -> Vec<String> {
        let mut ids = vec![];
        if let Some(paths) = self.detail["card"]["paths"].as_array() {
            for p in paths {
                if let Some(a) = p["refs"].as_array() {
                    for k in a.iter().filter_map(V::as_str) {
                        if self.card(k).is_some() && !ids.iter().any(|x| x == k) {
                            ids.push(k.to_owned())
                        }
                    }
                }
            }
        }
        if ids.is_empty() {
            for c in self.cards().iter().filter(|c| {
                c["event"] == self.detail["card"]["event"]
                    && c["id"] != self.id()
                    && c["state"] == "live"
                    && c["archived"] == false
            }) {
                if let Some(k) = c["id"].as_str() {
                    ids.push(k.into())
                }
            }
        }
        ids
    }
    /// 功能名：提交当前草稿并定位回执。适用条件：现在时、用户明确操作。
    /// 子功能：校验原配置与版本，成功后重读列表和原件。不适用条件：失败不自动换版本重试。
    pub fn submit(&mut self, c: V, auto: bool) -> Result<()> {
        self.submit_filed(c, auto, None)
    }
    pub fn submit_filed(&mut self, c: V, auto: bool, filing: Option<V>) -> Result<()> {
        check(!self.historical(), "historical")?;
        let mut args = json!({"op":"write","config":self.state["config"],"expected":self.state["head"],"token":Uuid::new_v4().simple().to_string(),"change":c});
        if let Some(f) = filing {
            args["filing"] = f;
        }
        if auto {
            args["auto_file"] = true.into()
        }
        self.shared
            .lock()
            .map_err(|_| "unavailable")?
            .request(args)?;
        if c["note"].is_object() {
            self.phrase.clear();
            self.tab = "reader".into();
        }
        self.reload()?;
        if let Some(k) = c["note"]["id"].as_str() {
            self.select(k)?
        }
        Ok(())
    }
}

impl Reader {
    pub fn needs_sync(&self) -> bool {
        self.shared.try_lock().is_ok_and(|s| {
            self.state["config"] != s.config
                || (self.state["paused"] != true && self.state["head"] != s.log.head)
        })
    }
    pub fn edit_note(&self) -> Result<V> {
        let s = self.shared.lock().map_err(|_| "unavailable")?;
        check(
            self.state["config"] == s.config && self.state["head"] == s.log.head && s.writable(),
            "stale_snapshot",
        )?;
        let k = self.id();
        check(self.card(k).is_some(), "missing_target")?;
        s.log.note(k).cloned().ok_or("missing_target")
    }
}

/// 工作台仅轮询已打开资料库的发布清单。暂停期间不访问文件。
impl Reader {
    pub fn publication_changed(&self) -> bool {
        if self.state["paused"] != false {
            return false;
        }
        let Ok(s) = self.shared.try_lock() else {
            return false;
        };
        if self.activity_version != s.activity.version
            || self.state["now"]
                .as_str()
                .and_then(|v| v.get(..10))
                .is_some_and(|day| day != s.time().date_naive().to_string())
        {
            return true;
        }
        if !self.historical()
            && let Some(then) = self.state["valid_at"]
                .as_str()
                .and_then(|v| crate::instant(v).ok())
        {
            let now = s.time();
            if self
                .cards()
                .iter()
                .filter(|c| {
                    matches!(
                        c["state"].as_str(),
                        Some("live" | "overridden" | "conditional")
                    )
                })
                .any(|c| {
                    c["until"]
                        .as_str()
                        .and_then(|v| crate::instant(v).ok())
                        .is_some_and(|time| then < time && time <= now)
                        || c["due"]
                            .as_str()
                            .and_then(|v| crate::instant(v).ok())
                            .is_some_and(|time| then <= time && time < now)
                })
            {
                return true;
            }
        }
        if let Some(db) = s.store_ref() {
            return db.published_head().is_none_or(|head| head != s.log.head);
        }
        false
    }
}

impl Reader {
    /// 功能名：更改回看范围。适用条件：选择发生日期及是否限定获知时间。
    /// 子功能：按资料库当天核对日期并在无效时恢复上次范围。不适用条件：不修改原件的时间。
    pub fn view_date(&mut self, day: &str, as_known: bool) -> Result<()> {
        let day = day.trim();
        let today = self.state["now"]
            .as_str()
            .and_then(|v| v.get(..10))
            .unwrap_or("");
        let next = if day == today {
            String::new()
        } else {
            day.into()
        };
        let old = std::mem::replace(&mut self.date, next);
        let was = std::mem::replace(&mut self.as_known, as_known);
        if let Err(e) = self.reload() {
            self.date = old;
            self.as_known = was;
            self.reload()?;
            return Err(e);
        }
        Ok(())
    }
}
use std::path::{Path, PathBuf};
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Appearance {
    pub dark: bool,
    pub glass: bool,
    pub font: f32,
}
impl Appearance {
    pub fn new(dark: bool, glass: bool, font: f32) -> Self {
        Self { dark, glass, font }
    }
    pub fn location() -> Option<PathBuf> {
        let base = if cfg!(windows) {
            std::env::var_os("APPDATA").map(PathBuf::from)
        } else {
            std::env::var_os("XDG_CONFIG_HOME")
                .map(PathBuf::from)
                .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".config")))
        }?;
        base.is_absolute()
            .then(|| base.join("Lingshu").join("appearance.json"))
    }
    pub fn load(path: &Path) -> Option<Self> {
        let v = crate::strict_json(&crate::store::bounded(path, 2048, false).ok()?).ok()?;
        if !crate::codec::exact(&v, &["tone", "glass", "font"]) {
            return None;
        }
        let dark = match v["tone"].as_str()? {
            "dark" => true,
            "light" => false,
            _ => return None,
        };
        let glass = match v["glass"].as_str()? {
            "on" => true,
            "off" => false,
            _ => return None,
        };
        let font = v["font"].as_f64()? as f32;
        (15.0..=27.)
            .contains(&font)
            .then(|| Self::new(dark, glass, font))
    }
    /// 功能名：保存显示偏好。适用条件：持有人手动切换主题或字号。
    /// 子功能：沿用网页的色调、材质字段，原子发布。不适用条件：不缓存路径、查询、窗口内容或密钥。
    pub fn save(&self, path: &Path) -> Result<()> {
        check((15.0..=27.).contains(&self.font), "settings")?;
        let p = path.parent().ok_or("settings")?;
        check(p.is_absolute(), "settings")?;
        std::fs::create_dir_all(p).map_err(|_| "settings")?;
        crate::store::verify(p, true, false)?;
        let v = json!({"tone":if self.dark{"dark"}else{"light"},"glass":if self.glass{"on"}else{"off"},"font":self.font});
        crate::store::publish(path, v.to_string().as_bytes(), true)
    }
}

impl Reader {
    /// 功能名：读写可选的使用记录。适用条件：当日快照且开关版本仍有效。
    /// 子功能：将本机已收到的写回应答与跨窗口更改分开。不适用条件：输入过程中不记录搜索词。
    pub fn usage(&mut self, mut input: V) -> Result<V> {
        check(!self.historical(), "historical")?;
        if input["action"] != "inspect" {
            input["epoch"] = self.state["heat"]["epoch"].clone()
        }
        let mut session = self.shared.lock().map_err(|_| "unavailable")?;
        let prior = session.activity.version;
        let result=session.request(json!({"op":"heat","head":self.state["head"],"config":self.state["config"],"input":input}))?;
        if self.activity_version == prior {
            self.activity_version = session.activity.version
        }
        Ok(result)
    }
    pub fn signal(&mut self, kind: &str) -> Result<V> {
        let input = if let Some(ticket) = &self.detail_ticket {
            json!({"action":"feedback","ticket":ticket,"target":self.id(),"kind":kind})
        } else {
            json!({"action":"touch","token":Uuid::new_v4().simple().to_string(),"target":self.id(),"kind":kind})
        };
        self.usage(input)
    }
}
