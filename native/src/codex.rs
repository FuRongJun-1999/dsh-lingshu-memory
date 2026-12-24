//! 单一读取工具的宿主绑定。启动后不允许消息切换工作区、事项、部件、热度目录或权限。
use crate::{
    Journal, Ledger, Result, check,
    codec::*,
    heat::Recent,
    mcp::{self, DEFINITIONS},
    project::{self, MAX_KEY_LENGTH, MAX_KEYS},
    session::all_parts,
    value_route::Routing,
    view::View,
    workflow::{Outcome, Task},
};
use chrono::Utc;
use serde_json::{Value as V, json};
use std::path::Path;

pub struct Reader {
    store: Journal,
    head: String,
    parts: Vec<String>,
    args: V,
    name: &'static str,
    label: &'static str,
    limit: usize,
    routing: Option<Routing>,
    cached: Option<Ledger>,
}
const BINDINGS: [(&str, &str); 4] = [
    ("checklist", "check_handoff"),
    ("pin", "resume_work"),
    ("job", "read_order"),
    ("episode", "read_episode"),
];
impl Reader {
    pub fn new(db: Journal, parts: Vec<String>, args: V, checkpoint: Option<&str>) -> Result<Self> {
        let limit = crate::reading::number(args.get("max_bytes").unwrap_or(&json!(8192)), 65536)?;
        check(limit >= 256 && text(&args["event"], 96), "options")?;
        let allowed = all_parts();
        check(
            parts
                .iter()
                .enumerate()
                .all(|(i, p)| allowed.contains(p) && !parts[..i].contains(p)),
            "disabled",
        )?;
        let chosen = BINDINGS
            .iter()
            .filter(|(k, _)| !args[*k].is_null())
            .collect::<Vec<_>>();
        let show = boolean(&args, "show_titles", false)?;
        let route = boolean(&args, "value_route", false)?;
        check(args["heat_dir"].is_null() || route, "heat_dir")?;
        let include = boolean(&args, "include_inputs", false)?;
        let questions = boolean(&args, "questions", false)?;
        check(
            chosen.len() <= 1 && (chosen.is_empty() || !show && !route),
            "options",
        )?;
        let name = chosen.first().map_or("recall", |item| item.1);
        check(
            name == "read_episode" || !questions && !include && args["participant"].is_null(),
            "queries",
        )?;
        check(!questions || !include, "queries")?;
        let label = if questions {
            "questions"
        } else if show {
            "titles"
        } else {
            name
        };
        let log = db.read()?;
        check(
            checkpoint.is_none_or(|h| log.includes(h)),
            "history_changed",
        )?;
        let recent = if !args["heat_dir"].is_null() {
            Some(Recent::bind(
                Path::new(string(&args["heat_dir"])?),
                &db,
                string(&args["event"])?,
                &parts,
                show,
                checkpoint,
            )?)
        } else {
            route.then(Recent::default)
        };
        Ok(Self {
            store: db,
            head: log.head.clone(),
            parts,
            args,
            name,
            label,
            limit,
            routing: recent.map(|recent| Routing {
                recent,
                ..Default::default()
            }),
            cached: route.then_some(log),
        })
    }
    pub fn name(&self) -> &'static str {
        self.name
    }
    pub fn questions(&self) -> bool {
        self.label == "questions"
    }
    pub fn tool(&self) -> V {
        let mut schema = json!({"type":"object","properties":{},"additionalProperties":false});
        if self.name == "recall" {
            schema["required"] = json!(["queries"]);
            schema["properties"]["queries"] = json!({"type":"array","minItems":usize::from(self.label!="titles"),"maxItems":MAX_KEYS,"uniqueItems":true,"items":{"type":"string","minLength":1,"maxLength":MAX_KEY_LENGTH}})
        }
        let mut description = val(&DEFINITIONS["reader"][self.label]).to_owned();
        let persistent = !self.args["heat_dir"].is_null();
        if self.routing.is_some() {
            description.push_str("额度不足优先关键资料与完整依据。可选 routing 对应 title_hints 或 results 的顺序。grade 是重要度，heat 是近期调阅热度，readable 只表示可读，不能推断已独立核实。");
            if persistent {
                description.push_str("仅在库外记录命中版本摘要和时间，供同范围后续会话排序。");
            }
        }
        json!({"name":self.name,"description":description,"inputSchema":schema,"annotations":{"readOnlyHint":!persistent,"destructiveHint":false,"openWorldHint":false}})
    }

    pub fn batch(&mut self, args: &V, now: Time) -> Result<V> {
        check(
            if self.name == "recall" {
                exact(args, &["queries"])
            } else {
                exact(args, &[])
            },
            "queries",
        )?;
        // 发布点只用于选取已验快照，不能取代交付前对整库原件的复读。
        let log = match self.cached.take() {
            Some(log) if self.store.published_head().as_ref() == Some(&log.head) => log,
            _ => self.store.read()?,
        };
        check(log.includes(&self.head), "history_changed")?;
        self.head = log.head.clone();
        let a = &self.args;
        let mut options = json!({"event":a["event"],"max_bytes":self.limit});
        let packet = if self.name == "recall" {
            if let Some(state) = &mut self.routing {
                state.recent.reload(&log, now)?;
            }
            options["queries"] = args["queries"].clone();
            options["show_titles"] = (self.label == "titles").into();
            project::recall_with_recent(
                &log,
                &self.parts,
                &options,
                now,
                None,
                self.routing.as_mut(),
            )?
        } else {
            let view = View::build(&log, now, now, None, &self.parts)?;
            let action = match self.name {
                "read_episode" => {
                    options = merge(
                        options,
                        json!({"id":a["episode"],"participant":a["participant"],"include_inputs":a["include_inputs"]==true,"mode":if self.questions(){"questions"}else{"detail"}}),
                    );
                    self.name
                }
                "read_order" => {
                    options["job"] = a["job"].clone();
                    self.name
                }
                "resume_work" => {
                    options["pin"] = a["pin"].clone();
                    self.name
                }
                "check_handoff" => {
                    options["id"] = a["checklist"].clone();
                    "read_checklist"
                }
                _ => return Err("binding"),
            };
            let task = Task {
                log: &log,
                view: &view,
                parts: &self.parts,
                args: &options,
                action,
                now,
                replay: false,
            };
            match task.run()? {
                Outcome::Read(v) => v,
                Outcome::Write(_) => return Err("read_only"),
            }
        };
        check(self.store.read()?.head == log.head, "stale_snapshot")?;
        if let Some(state) = &mut self.routing {
            state.recent.observe(&log, &packet, now)?;
            self.cached = Some(log);
        }
        Ok(packet)
    }
    fn validate(&mut self) -> Result<()> {
        if self.name == "recall" {
            let current = self.store.read()?;
            check(current.includes(&self.head), "history_changed")?;
            self.head = current.head;
            return Ok(());
        }
        let data = self.batch(&json!({}), Utc::now().fixed_offset())?;
        match self.name {
            "read_episode" => check(data["status"] == "recorded", "options"),
            "read_order" | "resume_work" => check(
                !matches!(val(&data["status"]), "inactive" | "unavailable" | "budget"),
                "options",
            ),
            _ => Ok(()),
        }
    }
    pub fn guidance(&mut self) -> Result<String> {
        self.validate()?;
        Ok(DEFINITIONS["guide"][self.label]
            .as_str()
            .ok_or("options")?
            .to_owned())
    }

    /// 功能名：生成本机宿主配置。适用条件：已核对账本与绑定，候选只用于显式选择经验的普通查询。
    /// 子功能：固定相同的事项和版本，按格式列出两个独立服务。不适用条件：不写宿主文件，不分发审批入口。
    pub fn config(&mut self, executable: &Path, format: &str, proposals: bool) -> Result<String> {
        self.validate()?;
        let db = &self.store;
        let args = &self.args;
        let scope = db.scope();
        let binding: Vec<String> = vec![
            "--workspace".into(),
            db.path().to_str().ok_or("workspace")?.into(),
            "--project".into(),
            val(&scope["project"]).into(),
            "--owner".into(),
            val(&scope["owner"]).into(),
            format!("--event={}", val(&args["event"])),
            "--checkpoint".into(),
            self.head.clone(),
        ];
        let mut command = vec!["codex-mcp".to_owned()];
        command.extend_from_slice(&binding);
        command.extend(["--bytes".into(), self.limit.to_string(), "--parts".into()]);
        command.extend_from_slice(&self.parts);
        for (flag, k) in [
            ("--checklist", "checklist"),
            ("--work-pin", "pin"),
            ("--work-job", "job"),
            ("--episode", "episode"),
            ("--participant", "participant"),
        ] {
            if let Some(s) = args[k].as_str() {
                command.extend([flag.to_owned(), s.to_owned()])
            }
        }
        for (flag, k) in [
            ("--show-titles", "show_titles"),
            ("--value-route", "value_route"),
            ("--include-inputs", "include_inputs"),
            ("--questions", "questions"),
        ] {
            if args[k] == true {
                command.push(flag.into())
            }
        }
        if let Some(dir) = args["heat_dir"].as_str() {
            command.extend(["--heat-dir".into(), dir.into()]);
        }
        let exe = executable.to_str().ok_or("options")?;
        let mut servers = vec![("lingshu_studio", command, self.name)];
        if proposals {
            check(
                self.name == "recall" && self.parts.iter().any(|p| p == "library"),
                "argument",
            )?;
            crate::inbox::Inbox::new(db.clone(), string(&args["event"])?, &self.head)?;
            let mut submit = vec!["codex-inbox".into(), "serve".into()];
            submit.extend(binding);
            servers.push(("lingshu_proposals", submit, "propose_memory"));
        }
        if format != "toml" {
            let key = match format {
                "vscode" => "servers",
                "mcpServers" => "mcpServers",
                _ => return Err("argument"),
            };
            let mut data = json!({});
            for (name, params, _) in servers {
                data[name] = json!({"command":exe,"args":params});
                if format == "vscode" {
                    data[name]["type"] = "stdio".into();
                }
            }
            return Ok(canonical(&json!({(key):data})));
        }
        let mut lines = vec![];
        for (name, params, tool) in servers {
            lines.push(format!("[mcp_servers.{name}]"));
            for (k, v) in [
                ("command", json!(exe)),
                ("args", json!(params)),
                ("enabled_tools", json!([tool])),
                ("required", json!(name == "lingshu_studio")),
            ] {
                lines.push(format!(
                    "{k} = {}",
                    canonical(&v).replace('\x7f', "\\u007f")
                ));
            }
        }
        Ok(lines.join("\n"))
    }
    pub fn respond(&mut self, args: &V) -> mcp::Response {
        match self.batch(args, Utc::now().fixed_offset()) {
            Ok(v) => (canonical(&v), false),
            Err("queries") => mcp::status("invalid_request"),
            Err("stale_snapshot") => mcp::status("retry"),
            Err(e @ ("checklist_unavailable" | "work_unavailable")) => mcp::status(e),
            Err(_) => mcp::status("unavailable"),
        }
    }
    pub fn serve(&mut self) -> Result<()> {
        mcp::Server::new(
            "lingshu-studio",
            env!("CARGO_PKG_VERSION"),
            vec![self.tool()],
        )
        .serve(|_, p| self.respond(p))
    }
}
