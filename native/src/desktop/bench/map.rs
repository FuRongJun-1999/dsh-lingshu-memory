//! 核对可见原件、共用条件与替代路径。试算只读，不发起写入。
use super::*;
const LIMIT: usize = 180;
fn can_omit(c: &V) -> bool {
    c["state"] == "live" && c["use"] == "ready" && c["kind"] != "goal"
}
fn path_style(p: &V, lost: &BTreeSet<&str>, t: Paint) -> (&'static str, Color32, bool) {
    if p["state"] == "clear" {
        if items(&p["refs"]).iter().any(|k| lost.contains(s(k))) {
            (tr("simBreak"), t.muted, true)
        } else if p["readable"] == false {
            (tr("blockedRead"), t.accent("contacts"), true)
        } else {
            (label("statuses", "clear"), t.pine, false)
        }
    } else {
        (
            label("statuses", s(&p["state"])),
            if p["state"] == "challenged" {
                t.accent("contacts")
            } else {
                t.muted
            },
            true,
        )
    }
}
fn path_title(i: usize, text: &str) -> String {
    format!("{} {} · {text}", tr("refs"), i + 1)
}
fn requirement(p: &V) -> String {
    format!(
        "{} {} {}",
        tr("conditions"),
        items(&p["refs"]).len(),
        tr("pieces")
    )
}
fn note_tile(
    d: &Reader,
    r: &V,
    t: Paint,
    focus: &str,
    removed: &[String],
    lost: &BTreeSet<&str>,
) -> Tile {
    let k = s(&r["id"]);
    let past = r["state"] != "live";
    let sim = removed.iter().any(|x| x == k);
    let mut n = Tile::new(
        k,
        title(r),
        if past {
            t.muted
        } else if sim || lost.contains(k) {
            t.accent("contacts")
        } else {
            t.accent(s(&r["part"]))
        },
    );
    let status = if sim {
        tr("simRemove")
    } else if lost.contains(k) {
        tr("simLost")
    } else if !warning(r).is_empty() {
        warning(r)
    } else {
        label("statuses", s(&r["use"]))
    };
    n.top = format!("{}  ·  {status}", kind(d, r));
    n.bottom = if past {
        tr("pastRef").into()
    } else {
        s(&r["event"]).into()
    };
    n.focused = k == focus;
    n.selected = sim;
    n
}
struct Evidence<'a> {
    focus: &'a str,
    route: Option<usize>,
    all: bool,
    removed: &'a [String],
    lost: BTreeSet<&'a str>,
}
impl Evidence<'_> {
    fn use_path(&self, c: &V, i: usize) -> bool {
        c["id"] != self.focus || self.route.is_none_or(|n| n == i)
    }
    /// 功能名：投影证据图。适用条件：仅以当前会话摘要为输入。
    /// 子功能：连通分量优先，合并隐藏端点，旧版本只回查不展开。不适用条件：不猜测缺失标题或替换原始依赖。
    fn graph(&self, d: &Reader, t: Paint) -> (Graph, usize) {
        let mut graph = Graph::default();
        let rows = d
            .cards()
            .iter()
            .map(|r| (s(&r["id"]), r))
            .collect::<HashMap<_, _>>();
        let live = d
            .cards()
            .iter()
            .filter(|r| r["state"] == "live")
            .collect::<Vec<_>>();
        let mut near: HashMap<&str, Vec<&str>> = HashMap::new();
        for c in &live {
            let key = s(&c["id"]);
            let refs = items(&c["paths"])
                .iter()
                .enumerate()
                .filter(|(i, _)| self.use_path(c, *i))
                .flat_map(|(_, p)| items(&p["refs"]));
            for target in refs.chain(items(&c["objections"])) {
                let k = s(target);
                if rows.get(k).is_some_and(|v| v["state"] == "live") {
                    near.entry(key).or_default().push(k);
                    near.entry(k).or_default().push(key);
                }
            }
        }
        let mut seen = BTreeSet::from([self.focus]);
        let mut connected = vec![self.focus];
        let mut at = 0;
        while let Some(&k) = connected.get(at) {
            if let Some(links) = near.get(k) {
                for &dep in links {
                    if seen.insert(dep) {
                        connected.push(dep)
                    }
                }
            }
            at += 1
        }
        if self.all {
            for c in live {
                let k = s(&c["id"]);
                if seen.insert(k) {
                    connected.push(k)
                }
            }
        }
        let omitted = connected.len().saturating_sub(LIMIT);
        connected.truncate(LIMIT);
        let mut mapped = HashMap::new();
        for &k in &connected {
            mapped.insert(
                k,
                graph.push(note_tile(
                    d,
                    rows[k],
                    t,
                    self.focus,
                    self.removed,
                    &self.lost,
                )),
            );
        }
        let mut gaps = BTreeMap::new();
        let mut links = vec![];
        for k in connected {
            let c = rows[k];
            let dst = mapped[k];
            for (i, p) in items(&c["paths"]).iter().enumerate() {
                if !self.use_path(c, i) {
                    continue;
                }
                let (status, color, dash) = path_style(p, &self.lost, t);
                let mut tile = Tile::new(k, &path_title(i, status), color);
                tile.small = true;
                tile.order = i;
                tile.top = title(c).into();
                tile.bottom = requirement(p);
                let next = graph.push(tile);
                for v in items(&p["refs"]) {
                    links.push((s(v), next, color, dash, false))
                }
                graph.link(next, dst, color, dash)
            }
            let against = if t.dark {
                Color32::from_rgb(247, 140, 132)
            } else {
                Color32::from_rgb(181, 69, 70)
            };
            for o in items(&c["objections"]) {
                links.push((s(o), dst, against, false, true))
            }
        }
        for (k, dst, color, dash, against) in links {
            let src = if let Some(i) = mapped.get(k) {
                *i
            } else if let Some(c) = rows
                .get(k)
                .filter(|r| r["state"] != "live" && mapped.len() < LIMIT)
            {
                let i = graph.push(note_tile(d, c, t, self.focus, self.removed, &self.lost));
                mapped.insert(k, i);
                i
            } else {
                let reason = if rows.contains_key(k) {
                    "overLimit"
                } else if against {
                    "hiddenObjection"
                } else {
                    "hiddenRef"
                };
                let (i, n) = gaps.entry((dst, reason)).or_insert_with(|| {
                    let mut tile = Tile::new("", tr(reason), t.muted);
                    tile.small = true;
                    tile.disabled = true;
                    (graph.push(tile), 0)
                });
                *n += 1;
                graph.nodes[*i].bottom = format!("{} {}", n, tr("pieces"));
                if *n > 1 {
                    continue;
                }
                *i
            };
            graph.link(src, dst, color, dash)
        }
        (graph, omitted)
    }
}
impl Board {
    fn map_reset(&mut self) {
        self.camera = Camera::default();
        self.form.set("route", "");
        self.form.selected.clear();
        self.output = V::Null;
    }
    fn attempt_omit_raw(&mut self, desk: &Reader, k: &str) -> Result<()> {
        let mut proposed = self.form.selected.clone();
        toggle(&mut proposed, k);
        let result = if proposed.is_empty() {
            V::Null
        } else {
            self.request(desk, json!({"op":"omit","ids":proposed}))?
                .as_ref()
                .clone()
        };
        self.output = result;
        self.form.selected = proposed;
        Ok(())
    }
    fn nearby(&mut self, ui: &mut Ui, app: &Studio, refs: &V, trial: bool) -> Option<String> {
        let mut removed = None;
        ui.horizontal_wrapped(|ui| {
            let mut hidden = 0;
            for k in items(refs).iter().filter_map(V::as_str) {
                if let Some(c) = app.desk.card(k) {
                    let simulated = trial && can_omit(c);
                    let prefix = if simulated {
                        tr(if self.form.selected.iter().any(|x| x == k) {
                            "bringBack"
                        } else {
                            "removeOne"
                        })
                    } else if c["state"] != "live" {
                        tr("pastRef")
                    } else {
                        ""
                    };
                    let text = if prefix.is_empty() {
                        title(c).into()
                    } else {
                        format!("{prefix} · {}", title(c))
                    };
                    if ui.button(text).clicked() {
                        if simulated {
                            removed = Some(k.to_owned())
                        } else {
                            self.read(k)
                        }
                    }
                } else {
                    hidden += 1
                }
            }
            if hidden > 0 {
                caption(ui, app.t, &format!("{}  {hidden}", tr("blockedRead")))
            }
        });
        removed
    }
    fn impact(&mut self, ui: &mut Ui, app: &Studio) {
        let impact = &self.output["impact"];
        let t = app.t;
        let removed = &self.form.selected;
        let mut clear = false;
        panel(ui, t, |ui| {
            caption(ui, t, tr("omitHelp"));
            if !removed.is_empty() {
                let lost = items(&impact["lost"])
                    .iter()
                    .filter_map(V::as_str)
                    .filter(|k| !removed.iter().any(|v| v == k))
                    .collect::<Vec<_>>();
                ui.horizontal_wrapped(|ui| {
                    for (k, n) in [
                        ("simRemove", removed.len()),
                        ("lostLabel", lost.len()),
                        ("duties", items(&impact["duties"]).len()),
                    ] {
                        ui.label(format!("{} {n}", tr(k)));
                    }
                    ui.label(format!(
                        "{} {:.2} {}",
                        tr("netMinutes"),
                        impact["minutes"].as_f64().unwrap_or_default(),
                        tr("minutes")
                    ));
                    if ui.button(tr("clearOmit")).clicked() {
                        clear = true
                    }
                });
                let names = lost
                    .into_iter()
                    .filter_map(|k| app.desk.card(k).map(title))
                    .collect::<Vec<_>>();
                if !names.is_empty() {
                    caption(ui, t, &names.join("、"))
                }
            }
        });
        if clear {
            self.form.selected.clear();
            self.output = V::Null
        }
    }
    pub(super) fn map(&mut self, app: &mut Studio, ui: &mut Ui) -> Result<()> {
        let t = app.t;
        let d = &app.desk;
        let mut ranked = d
            .cards()
            .iter()
            .filter(|r| r["state"] == "live")
            .collect::<Vec<_>>();
        ranked.sort_by_key(|r| {
            std::cmp::Reverse((items(&r["paths"]).len(), items(&r["objections"]).len()))
        });
        let Some(first) = ranked.first() else {
            caption(ui, t, tr("noItems"));
            return Ok(());
        };
        if self.target.is_empty() {
            self.target = d.id().into()
        }
        if !ranked.iter().any(|r| r["id"] == self.target) {
            self.target = s(&first["id"]).into()
        }
        ui.horizontal_wrapped(|ui| {
            ui.label(tr("focusLabel"));
            if choose_record(ui, "topic", &mut self.target, &ranked, false) {
                self.map_reset()
            }
            for (all, key) in [(false, "connected"), (true, "allRecords")] {
                if ui
                    .selectable_label(self.form.checked("all") == all, tr(key))
                    .clicked()
                {
                    self.form.toggle("all", all);
                    self.map_reset()
                }
            }
            let testing = self.form.checked("test");
            if ui
                .selectable_label(testing, tr(if testing { "stopOmit" } else { "omit" }))
                .clicked()
            {
                self.form.toggle("test", !testing);
                self.form.selected.clear();
                self.output = V::Null
            }
            if ui
                .add_enabled(
                    !testing && d.card(&self.target).is_some_and(active),
                    Button::new(tr("reading")),
                )
                .clicked()
            {
                self.jump("reading", self.target.clone())
            }
        });
        let root = d.card(&self.target).ok_or("missing_target")?;
        let trial = self.form.checked("test");
        if trial {
            self.impact(ui, app)
        } else {
            caption(ui, t, tr("mapIntro"))
        }
        if items(&root["paths"]).len() > 1 {
            ui.horizontal_wrapped(|ui| {
                if ui
                    .selectable_label(self.form.get("route").is_empty(), tr("showPaths"))
                    .clicked()
                {
                    self.map_reset()
                }
                for (i, p) in items(&root["paths"]).iter().enumerate() {
                    let text = path_title(i, path_style(p, &BTreeSet::new(), t).0);
                    if ui
                        .selectable_label(self.form.get("route") == i.to_string(), text)
                        .clicked()
                    {
                        self.map_reset();
                        self.form.set("route", i.to_string())
                    }
                }
            });
        }
        let lost_values = self.output["impact"]["lost"].clone();
        let evidence = Evidence {
            focus: &self.target,
            route: self.form.get("route").parse().ok(),
            all: self.form.checked("all"),
            removed: &self.form.selected,
            lost: items(&lost_values).iter().map(s).collect(),
        };
        let (mut graph, omitted) = evidence.graph(d, t);
        let mut change = None;
        let mut route = None;
        if let Some(i) = graph.show(ui, app, &mut self.camera) {
            let tile = &graph.nodes[i];
            if tile.small {
                route = Some((tile.key.clone(), tile.order))
            } else if trial && d.card(&tile.key).is_some_and(can_omit) {
                change = Some(tile.key.clone())
            } else {
                self.read(&tile.key)
            }
        }
        if omitted > 0 {
            caption(ui, t, &format!("{}  {omitted}", tr("overLimit")))
        }
        caption(ui, t, tr("focusHelp"));
        CollapsingHeader::new(tr("nearby"))
            .default_open(ui.available_width() < 660. || trial)
            .show(ui, |ui| {
                if ui.button(title(root)).clicked() {
                    self.read(s(&root["id"]))
                }
                for (i, p) in items(&root["paths"]).iter().enumerate() {
                    if self
                        .form
                        .get("route")
                        .parse::<usize>()
                        .is_ok_and(|j| j != i)
                    {
                        continue;
                    }
                    let lost = items(&lost_values).iter().map(s).collect();
                    let (state, color, _) = path_style(p, &lost, t);
                    ui.label(
                        RichText::new(format!("{}  ·  {}", path_title(i, state), requirement(p)))
                            .color(color),
                    );
                    if let Some(k) = self.nearby(ui, app, &p["refs"], trial) {
                        change = Some(k)
                    }
                }
                if !items(&root["objections"]).is_empty() {
                    ui.label(tr("against"));
                    if let Some(k) = self.nearby(ui, app, &root["objections"], trial) {
                        change = Some(k)
                    }
                }
            });
        if let Some(k) = change {
            self.attempt_omit_raw(d, &k)?
        }
        if let Some((k, i)) = route {
            self.target = k;
            self.map_reset();
            self.form.set("route", i.to_string());
        }
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn separated_paths_no_write() {
        let mut d = Reader::new(Session::practice().unwrap()).unwrap();
        let t = Paint::new(false, false);
        let head = d.state["head"].clone();
        let mut b = Board::open("map", &d);
        b.attempt_omit_raw(&d, "rule").unwrap();
        assert!(items(&b.output["impact"]["lost"]).contains(&json!("delivery")));
        let e = Evidence {
            focus: "delivery",
            route: None,
            all: false,
            removed: &b.form.selected,
            lost: BTreeSet::from(["rule"]),
        };
        let (g, _) = e.graph(&d, t);
        assert_eq!(
            g.nodes
                .iter()
                .filter(|n| n.key == "delivery" && n.small && n.name.contains(tr("simBreak")))
                .count(),
            2
        );
        assert_eq!(
            g.nodes
                .iter()
                .filter(|n| n.key == "rule" && !n.small)
                .count(),
            1
        );
        let e = Evidence {
            route: Some(1),
            ..e
        };
        let (g, _) = e.graph(&d, t);
        assert!(!g.nodes.iter().any(|n| n.key == "readback"));
        d.reload().unwrap();
        assert_eq!(d.state["head"], head);
    }
}
