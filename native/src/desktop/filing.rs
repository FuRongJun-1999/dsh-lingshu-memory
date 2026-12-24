//! 原件登记和整理分类共用的编目编辑器。人、会话、物品都用已有稳定编号关联。
use super::*;
use crate::bench::{field, items};
use lingshu_native::catalog;
use std::collections::BTreeMap;
use uuid::Uuid;
fn cat(k: &str) -> &'static str {
    label("catalog", k)
}
pub(super) fn encode(values: &V) -> String {
    items(values)
        .iter()
        .filter_map(V::as_str)
        .map(|v| {
            v.replace('\\', "\\\\")
                .replace(',', "\\,")
                .replace('，', "\\，")
        })
        .collect::<Vec<_>>()
        .join("，")
}
pub(super) fn split(value: &str) -> Vec<String> {
    let mut words = vec![];
    let mut word = String::new();
    let mut chars = value.chars().peekable();
    while let Some(c) = chars.next() {
        match c {
            '\\' if matches!(chars.peek(), Some('\\' | ',' | '，')) => {
                if let Some(escaped) = chars.next() {
                    word.push(escaped)
                }
            }
            ',' | '，' => {
                let text = word.trim();
                if !text.is_empty() && !words.iter().any(|x| x == text) {
                    words.push(text.to_string())
                }
                word.clear();
            }
            _ => word.push(c),
        }
    }
    if !word.trim().is_empty() && !words.iter().any(|x| x == word.trim()) {
        words.push(word.trim().into())
    }
    words
}
#[derive(Default)]
pub(super) struct Identity {
    chosen: V,
    new_name: String,
    fresh: String,
    new: bool,
}
impl Identity {
    pub(super) fn from(v: &V) -> Self {
        Self {
            chosen: v.clone(),
            fresh: Uuid::new_v4().simple().to_string(),
            ..Self::default()
        }
    }
    pub(super) fn value(&self) -> V {
        if self.new {
            json!({"id":self.fresh,"name":self.new_name.trim()})
        } else {
            self.chosen.clone()
        }
    }
    pub(super) fn draw(&mut self, ui: &mut Ui, options: &V, key: &str) {
        let name = if self.new {
            cat("new")
        } else if self.chosen.is_null() {
            cat("skip")
        } else {
            s(&self.chosen["name"])
        };
        let width = (ui.available_width() - 8.).clamp(124., 304.);
        ComboBox::from_id_salt(key)
            .selected_text(name)
            .width(width)
            .truncate()
            .show_ui(ui, |ui| {
                if ui
                    .selectable_label(self.chosen.is_null() && !self.new, cat("skip"))
                    .clicked()
                {
                    self.chosen = V::Null;
                    self.new = false
                }
                if ui.selectable_label(self.new, cat("new")).clicked() {
                    self.new = true
                }
                for option in items(options) {
                    let id = &option["value"];
                    let text = format!("{}   ·   #{}", s(&option["name"]), s(id));
                    if ui
                        .selectable_label(!self.new && self.chosen["id"] == *id, text)
                        .clicked()
                    {
                        self.chosen = json!({"id":id,"name":option["name"]});
                        self.new = false;
                    }
                }
            });
        if self.new {
            ui.add(
                TextEdit::singleline(&mut self.new_name)
                    .char_limit(64)
                    .hint_text(cat(if key == "object" {
                        "itemName"
                    } else {
                        "conversation"
                    }))
                    .desired_width((ui.available_width() - 32.).max(140.)),
            );
        } else if let Some(k) = self.chosen["id"].as_str() {
            ui.small(format!("#{k}"));
        }
    }
}
pub struct Filing {
    loaded: Option<V>,
    session: Identity,
    objects: Vec<Identity>,
    fields: BTreeMap<&'static str, String>,
    target: V,
    head: V,
    config: V,
}
impl Filing {
    pub fn empty(d: &Reader) -> Self {
        Self::from(d, &catalog::empty())
    }
    pub fn current(d: &Reader) -> Self {
        Self::from(d, &d.detail["filing"])
    }
    fn from(d: &Reader, v: &V) -> Self {
        let mut fields = BTreeMap::new();
        for k in ["collections", "purposes", "tags", "aliases"] {
            fields.insert(k, encode(&v[k]));
        }
        for k in ["function_name", "identity"] {
            fields.insert(k, s(&v[k]).into());
        }
        Self {
            loaded: None,
            session: Identity::from(&v["session"]),
            objects: items(&v["objects"]).iter().map(Identity::from).collect(),
            fields,
            target: d.detail["card"]["id"].clone(),
            head: d.state["head"].clone(),
            config: d.state["config"].clone(),
        }
    }
    pub fn resume(&mut self, session: &V) {
        self.session = Identity::from(session)
    }
    pub fn value(&self) -> Result<V> {
        let mut v = catalog::empty();
        v["session"] = self.session.value();
        v["objects"] = self
            .objects
            .iter()
            .map(Identity::value)
            .filter(|v| !v.is_null())
            .collect();
        for (k, text) in &self.fields {
            v[*k] = if matches!(*k, "identity" | "function_name") {
                text.trim().into()
            } else {
                json!(split(text))
            }
        }
        catalog::filing(&v)
    }
    pub fn show(&mut self, ui: &mut Ui, desk: &Reader) -> Result<()> {
        if self.loaded.is_none() {
            let r = desk.request(json!({"op":"catalog","filters":{},"history":false}))?;
            self.loaded = Some(r["catalog"]["options"].clone())
        }
        let options = self.loaded.as_ref().unwrap();
        ui.small(cat("editHint"));
        ui.horizontal_wrapped(|ui| {
            ui.label(cat("session"));
            self.session.draw(ui, &options["session"], "session")
        });
        let mut remove = None;
        for (i, item) in self.objects.iter_mut().enumerate() {
            ui.push_id(&item.fresh.clone(), |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(format!("{} {}", cat("object"), i + 1));
                    item.draw(ui, &options["object"], "object");
                    if ui.button(cat("remove")).clicked() {
                        remove = Some(i)
                    }
                })
            });
        }
        if let Some(i) = remove {
            self.objects.remove(i);
        }
        if self.objects.len() < 16 && ui.button(cat("add")).clicked() {
            self.objects.push(Identity::from(&V::Null))
        }
        for (k, label, hint) in [
            ("collections", "collections", "examples"),
            ("purposes", "purpose", "purposeHint"),
            ("tags", "extraTags", "extraTags"),
            ("function_name", "functionName", "functionName"),
            ("identity", "writerRole", "writerRole"),
            ("aliases", "aliases", "aliases"),
        ] {
            ui.horizontal(|ui| {
                ui.add_sized([98., 28.], Label::new(cat(label)));
                field(ui, k, self.fields.get_mut(k).unwrap(), cat(hint));
            });
        }
        for k in ["terms", "aliasHint", "bind", "choosePeople"] {
            ui.small(cat(k));
        }
        if desk.state["demo"] != true {
            ui.small(cat("upgrade"));
        }
        Ok(())
    }
    pub fn submit(&self, desk: &mut Reader) -> Result<()> {
        lingshu_native::check(
            self.target == desk.id()
                && self.head == desk.state["head"]
                && self.config == desk.state["config"]
                && !desk.historical(),
            "stale_snapshot",
        )?;
        let filing = self.value()?;
        desk.request(json!({"op":"catalog_edit","token":Uuid::new_v4().simple().to_string(),"input":{"action":"refile","id":self.target,"filing":filing}}))?;
        desk.reload()?;
        if let Some(k) = self.target.as_str() {
            desk.select(k)?
        }
        Ok(())
    }
}
/// 功能名：展示生效中的编目。适用条件：取到已核对的详情。
/// 子功能：区分原件标签和补充检索词，展示同名档案编号。不适用条件：不以别名确认人物身份。
pub fn summary(ui: &mut Ui, v: &V) {
    if v.is_null() || *v == catalog::empty() {
        return;
    }
    ui.collapsing(cat("moreInfo"), |ui| {
        let session = &v["session"];
        if !session.is_null() {
            ui.label(format!(
                "{}  {}  ·  #{}",
                cat("session"),
                s(&session["name"]),
                s(&session["id"])
            ));
        }
        for row in items(&v["objects"]) {
            ui.label(format!(
                "{}  {}  ·  #{}",
                cat("object"),
                s(&row["name"]),
                s(&row["id"])
            ));
        }
        for (k, name) in [
            ("collections", "collections"),
            ("purposes", "purpose"),
            ("tags", "extraTags"),
            ("function_name", "functionName"),
            ("identity", "writerRole"),
            ("aliases", "aliases"),
        ] {
            let val = if v[k].is_array() {
                encode(&v[k])
            } else {
                s(&v[k]).into()
            };
            if !val.is_empty() {
                ui.label(format!("{}   {val}", cat(name)));
            }
        }
    });
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn headings_and_escaped_commas() {
        let original = json!(["甲,乙", "丙，丁", "窗\\瓦", "尾\\"]);
        assert_eq!(json!(split(&encode(&original))), original);
        let mut d = Reader::new(Session::practice().unwrap()).unwrap();
        let body = d.detail["body"].clone();
        let mut file = Filing::current(&d);
        file.fields
            .insert("collections", "资料/记录，资料/任务".into());
        file.fields.insert("aliases", encode(&original));
        file.session.new = true;
        file.session.new_name = "交班".into();
        file.submit(&mut d).unwrap();
        assert_eq!(d.detail["filing"]["session"]["name"], "交班");
        assert_eq!(d.detail["filing"]["aliases"], original);
        assert_eq!(d.detail["body"], body);
        assert_eq!(file.submit(&mut d), Err("stale_snapshot"));
    }
}
