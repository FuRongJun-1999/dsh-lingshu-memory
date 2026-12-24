//! 个人工作台持有人流程。普通录入不能直接伪造这些控制记录。
use crate::{Ledger, Result, Session, check, codec::*, view::View};
use serde_json::Value as V;

pub(crate) enum Outcome {
    Read(V),
    Write(Vec<V>),
}
pub(crate) struct Task<'a> {
    pub log: &'a Ledger,
    pub view: &'a View,
    pub parts: &'a [String],
    pub args: &'a V,
    pub action: &'a str,
    pub now: Time,
    pub replay: bool,
}
impl Task<'_> {
    pub fn has(&self, part: &str) -> bool {
        self.parts.iter().any(|p| p == part)
    }
    pub fn fields(&self, need: &[&str], opt: &[&str]) -> Result<()> {
        check(
            need.iter().all(|s| self.args.get(*s).is_some())
                && self.args.as_object().is_some_and(|m| {
                    m.keys()
                        .all(|k| need.contains(&k.as_str()) || opt.contains(&k.as_str()))
                }),
            "fields",
        )
    }
    pub fn token(&self) -> Result<&str> {
        self.args["token"]
            .as_str()
            .filter(|s| key(s))
            .ok_or("stamp")
    }
    pub fn run(&self) -> Result<Outcome> {
        match self.action {
            "catalog_edit" => {
                self.fields(&["input", "token"], &[])?;
                Ok(Outcome::Write(vec![crate::catalog::edit(
                    self.log,
                    self.view,
                    self.parts,
                    self.token()?,
                    &self.args["input"],
                )?]))
            }
            "notebook" | "notebook_edit" | "resume_session" => crate::notebook::run(self),
            "work_tree" | "read_order" | "resume_work" | "pin_work" | "unpin_work"
            | "dispatch_work" | "return_work" | "cancel_work" | "review_work" => {
                crate::working::run(self)
            }
            "episodes" | "read_episode" | "save_episode" | "retire_episode" => {
                crate::episodes::run(self)
            }
            "checklists" | "preview_checklist" | "save_checklist" | "read_checklist"
            | "retire_checklist" => crate::checklist::run(self),
            "planner" | "new_plan" | "save_plan" | "clear_plan" | "assess_plan" => {
                crate::planner::run(self)
            }
            "propose_appointment" | "confirm_appointment" => crate::appointment::run(self),
            "reconstruct_event" | "confirm_event" => crate::reconstruction::run(self),
            "save_event_link" | "remove_event_link" => crate::event_links::run(self),
            "event_tree" => crate::event_tree::run(self),
            "save_person" | "save_relation" | "contact_view" | "contact_network"
            | "contact_directory" | "pin_contact" | "contact_references" | "contact_review"
            | "contact_sources" | "remove_contact" | "end_relation" | "contact_scene"
            | "record_experience" | "save_experience" | "life_people" | "life_sources"
            | "life_review" | "person_life" => crate::contact_actions::run(self),
            "catalog" | "extract_skill" | "review_transfer" | "reevaluate_skill" | "pin_skill"
            | "export_skill" | "use_skill" => crate::assets::run(self),
            "collect" => crate::levels::run(self),
            "preview_entry" | "publish_entry" | "page" | "followups" => crate::knowledge::run(self),
            "trace" => crate::inquiry::run(self),
            "suggest" | "confirm_change" => crate::changes::run(self),
            "set_attention" | "clear_attention" | "attention" | "compare_attention" => {
                crate::attention::run(self)
            }
            "run_skill" => crate::evidence::from_diary(self),
            _ => Err("action"),
        }
    }
}
impl Session {
    /// 功能名：重建原操作基线。适用条件：本人发起的版本化编辑或读取。
    /// 子功能：重试按第一次提交的时钟、原版本重演，再检查规范内容。不适用条件：不允许过期请求变成新写入。
    pub(crate) fn work(&mut self, input: &V, expected: &str, at: Time) -> Result<V> {
        let action = input["action"].as_str().ok_or("request")?;
        let mut args = input.clone();
        args.as_object_mut().ok_or("request")?.remove("action");
        if action == "preview_turn" {
            let source: &dyn crate::turns::Source = match self.store_ref() {
                Some(db) => db,
                None => &self.log,
            };
            return crate::turns::owner(source, &self.parts, &args, at, expected);
        }
        let tok = args["token"].as_str();
        let (base, now) = self.log.edit_base(tok, at)?;
        let replay = matches!(base, std::borrow::Cow::Owned(_));
        let log = base.as_ref();
        check(expected == log.head, "stale_snapshot")?;
        let view = View::build(log, now, now, None, &self.parts)?;
        let task = Task {
            log,
            view: &view,
            parts: &self.parts,
            args: &args,
            action,
            now,
            replay,
        };
        match task.run()? {
            Outcome::Read(value) => {
                check(!replay, "fields")?;
                if let Some(db) = self.store_ref() {
                    check(db.read()?.head == expected, "stale_snapshot")?
                }
                Ok(value)
            }
            Outcome::Write(batch) => self.commit(batch, expected, tok.ok_or("stamp")?, now),
        }
    }
    /// 功能名：从命令行调用同一持有人入口。适用条件：指定启用范围和预期版本。
    /// 子功能：验证部件与暂停状态并重读最新版本。不适用条件：不接纳浏览器外部授权。
    pub fn owner(&mut self, input: &V, expected: &str, parts: Vec<String>) -> Result<V> {
        check(!self.paused_read(), "paused")?;
        let all = crate::session::all_parts();
        check(
            parts
                .iter()
                .enumerate()
                .all(|(i, p)| all.contains(p) && !parts[..i].contains(p)),
            "disabled",
        )?;
        self.parts = parts;
        self.reload()?;
        self.work(input, expected, self.time())
    }
}
