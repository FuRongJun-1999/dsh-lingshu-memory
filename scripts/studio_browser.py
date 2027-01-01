"""Optional UI acceptance. Use python -I to exercise a wheel installed in the environment."""

from __future__ import annotations

import os
import sys
import threading
import unittest
from contextlib import ExitStack
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.demo import ZONE
from lingshu.studio.server import ASSETS, Studio
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 30, tzinfo=ZONE)


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(
            channel=os.environ.get("LINGSHU_BROWSER_CHANNEL") or None,
            # 隔离安装的 wheel 用 -I 验收，不从源码树导入辅助模块。
            args=["--disable-gpu", "--disable-gpu-compositing", "--disable-gpu-rasterization",
                  "--disable-accelerated-video-decode", "--disable-accelerated-video-encode",
                  "--disable-webgl", "--disable-webgpu", "--disable-software-rasterizer",
                  "--disable-features=Vulkan,WebGPU", "--disable-background-networking"],
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        """功能名：为页面验收安排隔离资源。适用条件：本机临时工作台。
        子功能：按登记逆序关闭浏览器、停止服务并等请求退出，最后释放受管目录。
        不适用条件：改变正式宿主线程策略、忽略文件占用或重试清理。
        """
        self.stores = self.enterContext(ExitStack())
        self.session = Session.practice(clock=lambda: NOW)
        self.http = Studio(self.session)
        # 测试退出时让 server_close 等待在途的读写，包括页面关闭前发出的刷新。
        self.http.daemon_threads = False
        self.addCleanup(self.http.server_close)
        t = threading.Thread(target=self.http.serve_forever, args=(0.03,), daemon=True)
        t.start()
        self.addCleanup(t.join, 5)
        self.addCleanup(self.http.shutdown)
        self.errors = []
        self.context = self.browser.new_context(
            viewport={"width": 1320, "height": 900},
            locale="zh-CN",
            reduced_motion="reduce",
        )
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(6000)
        self.context.on(
            "request",
            lambda r: (
                self.errors.append("unexpected origin")
                if not r.url.startswith(self.http.origin + "/")
                else None
            ),
        )
        self.page = self.page_at_home()
        self.q = self.page.locator

    def test_experience_review(self):
        """功能名：在安装版从纠正前像形成参考规则。
        适用条件：浏览器与隔离个人账本，三份可读的真实纠正。
        子功能：逐件从原文登记，预览三组前后差异，人工批准后重开并检查窄屏。
        不适用条件：不授予宿主审批能力。
        """
        from lingshu.adapters.journal import MemoryStore
        from lingshu.kernel import Change, Note, Scope

        s = self.http.session = Session(MemoryStore(Scope("books", "local")), clock=lambda: NOW)
        for idx in range(3):
            ref = f"prior-{idx}"
            first = Note(ref, "diary", "event", f"书目 {idx}", "公斤", "称量", NOW, f"origin-{idx}")
            last = Note(f"new-{idx}", "diary", "event", first.title, "克", first.event, NOW, first.source)
            for change in (Change("add", note=first), Change("correct", ref, last)):
                s.engine().submit((change,), expected=s.store.read().head, token=change.note.id, known=NOW)
        self.page.reload()
        self.button("经验复盘")
        q = self.q
        for idx in range(3):
            self.button("从原件复盘")
            q(f'[data-x="record"][data-id="new-{idx}"]').click()
            expect(q(".xp-raw")).to_contain_text("公斤")
            for k, v in dict(topic="重量", when="入库", context="签收", reflection="可能误读", lesson="先核对单位").items():
                q(f'#xp-record [name="{k}"]').fill(v)
            self.button("保存复盘")
            expect(q(".xp-note")).to_be_visible()
        self.button("核对并裁定")
        expect(q("#xp-decision .xp-count")).to_have_text(["同类纠正 3 次"] * 3)
        q("#xp-decision input").fill("检查三组原件")
        q("#xp-decision input").press("Enter")
        expect(q("#xp-decision")).to_be_visible()
        self.button("采纳为参考规则")
        expect(q(".xp-note")).to_contain_text("已加入")
        self.page.reload()
        self.button("经验复盘")
        self.button("参考规则")
        expect(q(".xp h3")).to_have_text("先核对单位")
        self.page.set_viewport_size(dict(width=375, height=812))
        self.assertTrue(q("dialog.xp").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))
        self.button("原件 3")
        expect(q(".xp-raw section")).to_have_count(2)

        self.button("返回列表")
        self.button("登记引用")
        q("#xp-use input").fill("用于复核入库单")
        self.button("确认已引用")
        expect(q(".xp-tier")).to_contain_text("已登记 1 次引用")
        self.button("从原件复盘")
        q('[data-x="record"]').first.click()
        q('#xp-record [name="when"]').fill("入库")
        expect(q("#xp-hints")).to_contain_text("先核对单位")
        q('#xp-record [name="when"]').fill("入库前")
        expect(q("#xp-hints")).to_be_empty()

    def test_experience_preferences(self):
        """功能名：确认偏好差异的裁定需明确选择。
        适用条件：同一事项下有通用和具体偏好。
        子功能：持有人可以选择建议之外的原件，核对留痕与再次进入。
        不适用条件：登记临时例外或改动权限。
        """
        from lingshu.kernel import Note
        self._recall_store(
            Note("cab", "contacts", "preference", "出行方式", "出租车", "拜访", NOW, "visit"),
            Note("rail", "contacts", "preference", "出行方式", "列车", "拜访", NOW, "trip", tags=("场合：出差",)),
        )
        self.button("经验复盘")
        self.button("偏好差异")
        self.button("核对偏好")
        q = self.q
        expect(q("#xp-prefer article")).to_have_count(2)
        expect(q("#xp-prefer article").first).to_contain_text("建议优先")
        expect(q("#xp-prefer input:checked")).to_have_count(0)
        q('#xp-prefer input[value="cab"]').check()
        q('#xp-prefer [name="basis"]').fill("同行有长者")
        self.button("确认选择")
        expect(q(".xp-note")).to_contain_text("原偏好保留")
        self.button("核对偏好")
        expect(q("#xp-prefer article").last).to_contain_text("上次选定")
        expect(q("#xp-prefer input:checked")).to_have_count(0)

    def test_experience_report(self):
        """功能名：核对引用清单、缺口记录与周报。
        适用条件：隔离工作台有两份可用原件。
        子功能：只附选中一份，保留文本且不写答卷，新增记录不计入普通原件。
        不适用条件：评定生成式回答是否正确。
        """
        from lingshu.kernel import Note
        self._recall_store(
            Note("first", "diary", "event", "旧进度", "制版", "印书", NOW, "log-1"),
            Note("last", "diary", "event", "新进度", "装订", "印书", NOW, "log-2"),
        )
        initial = self.session.store.read().head
        self.button("经验复盘")
        self.button("原件")
        q = self.q
        q('[name="cite"][value="last"]').check()
        self.button("核对引用并作答")
        expect(q("#xp-reply details")).to_have_count(1)
        q("#xp-reply textarea").fill("已到装订。")
        self.button("附上出处")
        expect(q("#xp-copy")).to_be_visible()
        answer = q("#xp-copy").input_value()
        self.assertIn("装订", answer)
        self.assertIn("来源 log-2", answer)
        self.assertNotIn("log-1", answer)
        self.assertEqual(self.session.store.read().head, initial)
        self.button("返回列表")
        q('[data-x="gap"][data-id="last"]').click()
        q('#xp-gap [name=kind]').select_option("missing_feature")
        q('#xp-gap [name=title]').fill("没有核对入口")
        q('#xp-gap [name=detail]').fill("期望对照原件")
        self.button("保存缺口")
        expect(q(".xp .xp-count")).to_have_text("待复验")
        expect(q(".xp article")).to_contain_text("FEATURE_REQUESTS")
        self.button("本周变化")
        expect(q(".xp-stats b")).to_have_text(["2", "0", "0", "0"])
        self.page.set_viewport_size(dict(width=375, height=812))
        self.assertTrue(q("dialog.xp").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))

    def test_experience_harvest(self):
        """功能名：通过个人工作台形成待审技能，核对后明确批准。
        适用条件：四个独立来源，足以复核这项简单规律。
        子功能：先看原件和摘录，核对草稿、留出记录与必填裁定，确认不会自动换版。
        不适用条件：代持有人在正式库作决定。
        """
        from lingshu.kernel import Horizon, Note, Trial
        from lingshu.plugins import assets
        self._recall_store(*(
            Note(f"trial-{n}", "diary", "trial", "样张检查",
                 "1. 核对原样\n2. 送交校对", "图册", NOW, f"check-{n}", origin="observed",
                 trial=Trial("样张核验", "v1", split, (("图文齐全", result),), result))
            for n, (split, result) in enumerate((
                ("learn", True), ("learn", False), ("check", True), ("check", False)
            ))
        ))
        self.button("经验复盘")
        self.button("技能草稿")
        self.button("从成功试验提取")
        self.button("摘录步骤")
        q = self.q
        expect(q('#xp-skill textarea[name="steps"]')).to_have_value("核对原样\n送交校对")
        q('#xp-skill [name="boundary"]').fill("仅限本地图册")
        self.button("仅保存草稿")
        expect(q(".xp-note")).to_contain_text("尚未生效")
        self.assertFalse(assets.catalog(self.session.engine().snapshot(Horizon(NOW, NOW))))
        self.button("核对试验")
        expect(q("dialog.xp .xp-raw")).to_have_count(4)
        expect(q(".xp-hints")).to_contain_text("图文齐全")
        self.page.set_viewport_size(dict(width=375, height=812))
        self.assertTrue(q("dialog.xp").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))
        basis = q('#xp-skill-decision [name="basis"]')
        basis.fill("两组各有独立正反例")
        self.button("批准为本机技能")
        expect(basis).to_be_visible()
        q('#xp-skill-decision [name="reviewed"]').check()
        basis.press("Enter")
        expect(basis).to_be_visible()
        self.button("批准为本机技能")
        expect(q(".xp-note")).to_contain_text("已登记本机技能")
        expect(q("dialog.xp article")).to_contain_text("已批准 · 本机可用")
        self.button("从成功试验提取")
        expect(q("dialog.xp article")).to_contain_text("该版本已提名")
        expect(q('[data-x="extract"]')).to_have_count(0)

    def test_desk_modes(self):
        """功能名：切换个人导航。适用条件：本机示例和窄屏。
        子功能：首选、取消、改选、二级菜单和恢复，核对没有修改原件。不适用条件：签发任务。
        """
        p, q = self.page, self.q
        first = self.session.store.read().head
        p.goto(self.http.origin + "/")
        q("#desk-first button").click()
        expect(q("#desk-settings [name=layout]")).to_have_count(4)
        p.keyboard.press("Escape")
        expect(q("#desk-first")).to_be_visible()
        for key, target in (("work","skills"),("partner","life"),("personal","notebook"),("team","handover")):
            q("#rail [data-desk=settings]").click()
            q(f'[name=layout][value={key}]').check()
            q("#desk-settings [type=submit]").click()
            expect(q("#desk-first")).to_be_hidden()
            expect(q(f"#rail [data-id={target}]")).to_be_visible()
            expect(q("#rail [data-id=diary]")).to_be_visible()
        p.reload()
        expect(q("#rail [data-id=handover]")).to_be_visible()
        p.set_viewport_size({"width":390,"height":844})
        q("#top [data-action=menu]").click()
        q("#rail [data-desk=settings]").click()
        self.assertTrue(q("#desk-settings").evaluate("e=>e.scrollWidth<=e.clientWidth"))
        p.keyboard.press("Escape")
        q("#rail [data-desk=more]").click()
        q("#desk-more [data-id=planner]").click()
        expect(q("#rail [data-id=planner]")).to_have_attribute("aria-current","page")
        expect(q("#desk-more")).to_be_hidden()
        self.assertEqual(self.session.store.read().head, first)

    def test_duty_console(self):
        """功能名：持有人限定任务并验证实际页面。适用条件：独立启动的合成授权台。
        子功能：测试草稿与终端确认、角色上限、仅追加日记和窄屏。不适用条件：真实身份与旧库。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.local_authority import LocalAuthority
        from lingshu.adapters.records import Records
        from lingshu.studio.access import AccessConsole
        from lingshu.studio.managed import ManagedStudio
        from lingshu.studio.server import access_server

        parent = Path(self.stores.enter_context(TemporaryDirectory())).resolve()
        home, key = parent / "vault", parent / "holder.key"
        home.mkdir()
        notices = []
        holder = LocalAuthority(home, "demo", "lin", key, mode="new")
        console = AccessConsole(holder, notices.append)
        with access_server(console) as url:
            page = self.browser.new_page(viewport={"width":1240,"height":880})
            self.addCleanup(page.close)
            page.on("pageerror", lambda error:self.errors.append(str(error)))
            page.set_default_timeout(5000)
            q = page.locator
            page.goto(url)
            q("aside [data-act=add]").click()
            q("[name=session]").fill("desk")
            q("[name=subject]").fill("atlas")
            q("[name=subject_kind]").select_option("ai")
            q("[name=same]").check()
            q("dialog button[type=submit]").click()
            q("[data-act=duty]").click()
            expect(q("[name=post] option")).to_have_count(8)
            expect(q("[name=level] option")).to_have_count(5)
            self.assertTrue(q("[name=level] option[value=secret]").evaluate("e=>e.disabled"))
            q("[name=post]").select_option("designer")
            q("[name=level]").select_option("secret")
            q("[name=post]").select_option("reflect")
            expect(q("[name=level]")).to_have_value("")
            q("[name=level]").select_option("internal")
            q("[name=task]").fill("book-7")
            page.set_viewport_size({"width":390,"height":844})
            self.assertTrue(q("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth+1"))
            q("dialog button[type=submit]").click()
            q("[value=write]").first.check()
            q("#preview").click()
            expect(q("article")).to_contain_text("book-7")
            q("[name=ack]").check()
            q("dialog button[type=submit]").click()
            ticket = q(".ticket code").inner_text()
            self.assertIn("仅追加日记", notices[-1])
            self.assertFalse(key.exists())
            console.decide("approve " + ticket)
            expect(q("#dialog-title")).to_contain_text("已生效")
            page.close()
        self.http.session = ManagedStudio(Records(home,"demo","atlas","desk"))
        self.page.goto(self.http.origin+"/")
        expect(self.q("#vm-duty")).to_contain_text("反思 · 任务 book-7 · 内部")
        expect(self.q("[data-vm=self]")).to_be_hidden()
        self.q("[data-vm=add]").click()
        box = self.q("#vm-box")
        expect(box.locator("[name=part] option")).to_have_count(1)
        box.locator("[name=title]").fill("回顾书目")
        box.locator("[name=content]").fill("计划整理本月的读书记录。")
        box.locator("button[type=submit]").click()
        expect(self.q("#vm-box")).to_be_hidden()
        expect(self.q(".vm-head h1")).to_have_text("回顾书目")
        expect(self.q("[data-vm=edit]")).to_be_hidden()

    def test_holder_console(self):
        """功能名：安装版持有人授权台验收。适用条件：真实浏览器与一次性合成账户。
        子功能：同页重开、浏览器登记、个人库联动、终端拒绝和签发、停用与锁定。不适用条件：真实身份与现役环境。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.local_authority import LocalAuthority
        from lingshu.studio.access import AccessConsole
        from lingshu.studio.server import access_server

        with TemporaryDirectory() as root:
            parent = Path(root).resolve()
            home, key = parent / "vault", parent / "holder.key"
            home.mkdir()
            notices = []
            holder = LocalAuthority(home, "demo", "lin", key, mode="new")
            console = AccessConsole(holder, notices.append)
            with access_server(console) as url:
                page = self.browser.new_page(viewport={"width": 1240, "height": 880})
                self.addCleanup(page.close)
                page.on("pageerror", lambda error: self.errors.append(str(error)))
                page.set_default_timeout(6000)
                q = page.locator
                page.goto(url.partition("#")[0])
                expect(q("main")).to_contain_text("完整私有链接")
                page.goto(url)
                expect(q("h1")).to_have_text("会话与权限")
                self.assertNotIn("#", page.url)
                for session in ("work", "spare"):
                    q("aside [data-act=add]").click()
                    q("[name=session]").fill(session)
                    q("[name=subject]").fill("atlas")
                    q("[name=subject_kind]").select_option("ai")
                    expect(q("#identity-help")).to_contain_text("普通助手选 AI")
                    expect(q("[name=same]")).to_have_attribute("aria-describedby", "same-help")
                    expect(q("#same-help")).to_contain_text("编号和类别")
                    if session == "work":
                        q("[name=same]").check()
                        expect(q("#delegate")).not_to_be_visible()
                    else:
                        page.set_viewport_size({"width": 390, "height": 760})
                        q("[name=operator]").fill("atlas")
                        q("[name=operator_kind]").select_option("human")
                        q("dialog button[type=submit]").click()
                        expect(q("#error")).to_contain_text("同一编号")
                        q("[name=operator_kind]").select_option("ai")
                        self.assertTrue(q("dialog .content").evaluate("e => e.scrollWidth <= e.clientWidth"))
                    q("dialog button[type=submit]").click()
                    expect(q("#editor h2")).to_have_text(session)
                    expect(q("[value=review]").first).to_be_disabled()
                    page.set_viewport_size({"width": 1240, "height": 880})
                q("[role=switch]").check()
                q("[data-id=work]").click()
                expect(q("[role=switch]")).to_be_checked()
                expect(q("[value=review]").first).to_be_disabled()
                q("[value=write]").first.check()
                page.goto(url)
                page.wait_for_function("!location.hash")
                expect(q("[value=write]").first).to_be_checked()
                for verdict in ("deny", "approve"):
                    q("#preview").click()
                    expect(q("article")).to_have_count(2)
                    q("[name=ack]").check()
                    q("dialog button[type=submit]").click()
                    ticket = q(".ticket code").inner_text()
                    self.assertIn(ticket, notices[-1])
                    self.assertFalse(key.exists())
                    console.decide(verdict + " " + ticket)
                    if verdict == "deny":
                        expect(q("dialog")).not_to_be_visible()
                        self.assertFalse(key.exists())
                    else:
                        expect(q("#dialog-title")).to_contain_text("已生效")
                        q("dialog button[type=submit]").click()
                self.assertTrue(key.exists())
                page.set_viewport_size({"width": 390, "height": 844})
                q("[data-act=retire]").click()
                q("dialog button[type=submit]").click()
                q("#preview").click()
                expect(q("article")).to_contain_text("永久停用")
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                page.keyboard.press("Escape")
                q("[data-act=restore]").click()
                expect(q("#preview")).to_be_disabled()
                q("#lock").click()
                expect(q("main")).to_contain_text("已锁定")
                page.goto(url)
                page.wait_for_function("!location.hash")
                expect(q("main")).to_contain_text("已锁定")
                expect(q("#editor")).to_have_count(0)
                self.assertEqual(holder.state()["revision"], 1)

    def managed_preview(self):
        """功能名：打开受管页面。适用条件：本机临时账户。
        子功能：同一会话可写与审阅，使用真实服务和目录。不适用条件：正式发证。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.issued_access import issue
        from lingshu.adapters.record_store import initialize
        from lingshu.adapters.records import Records
        from lingshu.studio.managed import ManagedStudio

        home = Path(self.stores.enter_context(TemporaryDirectory())).resolve()
        table = dict(
            account="demo",
            revision=1,
            status="current",
            public=False,
            sessions={"s": "author"},
            identities=[],
            projects={"P": ["s"]},
            shares={},
            withdrawn={},
            rights={"project:P": {"write": ["s"], "review": ["s"]}},
        )
        policy = issue(home, table, expected=None)
        initialize(home, expected=policy.stamp)
        db = Records(home, "demo", "author", "s")
        row = db.submit(
            "add",
            token="one",
            scope="project:P",
            part="diary",
            title="周三",
            content="\n未确认 <img src=x>",
        )
        self.http.session = ManagedStudio(db)
        self.page.goto(self.http.origin + "/")
        expect(self.q(".vm-row")).to_have_count(1)
        paths = self.page.evaluate(
            "() => performance.getEntriesByType('resource').map(r => new URL(r.name).pathname)"
        )
        self.assertIn("/managed.js", paths)
        self.assertNotIn("/app.js", paths)
        return db, row, table, policy

    def test_quick_open(self):
        """功能名：大库快速查阅到完整工作台。
        适用条件：小屏、两份隔离原件，模拟达到启用阈值。
        子功能：首页零开件、命中重验、转义正文和整库读取。
        不适用条件：测量大库延迟或调用真实个人资料。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters import originals
        from lingshu.adapters.journal import FileStore, LOCAL_SCOPE
        from lingshu.kernel import Change, Note

        with TemporaryDirectory() as name:
            store = FileStore(name, LOCAL_SCOPE, create=True)
            changes = tuple(
                Change("add", note=Note(
                    k, "diary", "message", "观察", body, "植物", NOW, "self"
                ))
                for k, body in (("a", "青松 <img src=x>"), ("b", "红杉"))
            )
            receipt = store.write(changes, expected=store.read().head, token="plant", known=NOW)
            store = FileStore(name, LOCAL_SCOPE)
            self.http.session = Session(store, clock=lambda: NOW)
            self.page.set_viewport_size({"width": 360, "height": 760})
            self.page.goto("about:blank")
            with (
                patch.object(store, "opening_directory", return_value=(receipt.digest, 4096)),
                patch.object(originals, "_read_bytes", wraps=originals._read_bytes) as reads,
            ):
                self.page.goto(self.http.origin + "/")
                box = self.q("#quick-query input[type=search]")
                expect(box).to_be_visible()
                self.assertEqual(reads.call_count, 0)
                self.page.get_by_label("精确包含").check()
                box.fill("青松")
                box.press("Enter")
                expect(self.q("#quick-results")).to_contain_text("青松 <img src=x>")
                expect(self.q("#quick-results img")).to_have_count(0)
                self.assertEqual(reads.call_count, 1)
                self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                box.fill("水杉")
                box.press("Enter")
                expect(self.q("#quick-status")).to_contain_text("没有可直接展示")
                expect(self.q("#quick-results article")).to_have_count(0)
                self.assertEqual(reads.call_count, 1)
                self.page.reload()
                expect(self.q("#quick-query")).to_be_visible()
                self.assertEqual(reads.call_count, 1)
                self.q("#quick-all").click()
                expect(self.q("#top [data-action=new]")).to_be_visible()
                self.assertEqual(reads.call_count, 3)
                self.page.goto("about:blank")

    def test_personal_upgrade_boundary(self):
        """功能名：在同一浏览器核对个人库升级前后。
        适用条件：隔离旧格式库，停写后转换。
        子功能：先查阅旧库与备份提示，重开后才出现主写入按钮。
        不适用条件：在浏览器里直接升级或恢复文件。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.journal import FileStore, LOCAL_SCOPE
        from lingshu.kernel.ledger import Ledger

        with TemporaryDirectory() as name:
            home = Path(name).resolve()
            marker = home / "journal.json"
            marker.write_bytes(Ledger(LOCAL_SCOPE).dump().encode("utf8"))
            marker.chmod(0o600)
            owner = FileStore(home, LOCAL_SCOPE)
            self.http.session = Session(owner, clock=lambda: NOW)
            self.page.reload()
            expect(self.q("#workspace-privacy")).to_contain_text("旧格式仅可查阅")
            expect(self.q("#top [data-action=new]")).to_have_count(0)
            expect(self.q("[data-action=new]")).to_have_count(0)
            self.page.goto("about:blank")
            ticket = owner.migrate("plan")["ticket"]
            owner.migrate("apply", ticket)
            self.http.session = Session(FileStore(home, LOCAL_SCOPE), clock=lambda: NOW)
            self.page.goto(self.http.origin + "/")
            expect(self.q("#top [data-action=new]")).to_be_visible()
            expect(self.q("#workspace-privacy")).not_to_contain_text("旧格式")

    def test_managed_approval_and_withdrawal(self):
        """功能名：小屏查阅与确认。适用条件：本机合成记录。
        子功能：同源标记、核准依据、历史、撤回、明文显示。不适用条件：验证依据本身为真。
        """
        self.page.set_viewport_size({"width": 360, "height": 760})
        db, _, _, _ = self.managed_preview()
        self.assertEqual(
            self.page.request.post(self.http.origin + "/api", data={}).status, 403
        )
        expect(self.q(".vm-row")).to_contain_text("未验证")
        self.q(".vm-row").click()
        expect(self.q("#vm-detail")).to_contain_text("<img src=x>")
        expect(self.q("#vm-detail")).to_contain_text("Markdown 原件")
        expect(self.q("#vm-upgrade")).to_be_hidden()
        doc = next((db.home / "originals").rglob("*.md"))
        self.assertEqual(self.page.request.get(self.http.origin + "/" + doc.relative_to(db.home).as_posix()).status,404)
        self.assertEqual(self.q("img").count(), 0)
        self.q("[data-vm=verify]").click()
        self.q("[name=basis]").fill("核对日期")
        self.q("[name=evidence]").fill("日历-1")
        self.q("#vm-box [type=submit]").click()
        expect(self.q(".vm-intro.vm-ok")).to_be_visible()
        self.q("[data-vm=history]").click()
        expect(self.q(".vm-timeline li")).to_have_count(2)
        self.q("[data-vm=get]").click()
        self.q("[data-vm=withdraw]").click()
        expect(self.q("#vm-box footer [data-vm=cancel]")).to_be_focused()
        self.q("#vm-box [type=submit]").click()
        expect(self.q("#vm-items")).to_contain_text("没有符合条件的记录")
        self.assertEqual(db.search()["hits"], [])

    def test_managed_self_view_by_holder(self):
        """功能名：持有人从空白账户登记原则，到宿主只读查看。
        适用条件：合成账户，本人与实际裁决人分开。
        子功能：用页面建原件、核准、选择、限制场合、修订、撤权清屏。
        不适用条件：不读取真实密钥或模拟线上的登录认证。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.local_authority import LocalAuthority
        from lingshu.adapters.records import Records
        from lingshu.adapters.self_view import read_self
        from lingshu.studio.managed import ManagedStudio

        folder = Path(self.stores.enter_context(TemporaryDirectory())).resolve()
        home, key = folder / "demo", folder / "demo.key"
        home.mkdir(mode=0o700)
        auth = LocalAuthority(home, "demo", "lin", key, mode="new")
        rows = [
            dict(
                session=sid,
                operator=op,
                subject="atlas",
                subject_kind="ai",
                operator_kind=kind,
                maintain=False,
                grants={"self:atlas": rights, "session:" + sid: []},
            )
            for sid, op, kind, rights in (
                ("desk", "lin", "human", ["write", "review"]),
                ("host", "atlas", "ai", []),
            )
        ]
        auth.confirm(auth.preview(None, dict(rows=rows, retire=[]))[0], None)
        desk = Records(home, "demo", "atlas", "desk")
        host = Records(home, "demo", "atlas", "host")
        self.http.session = ManagedStudio(desk, holder_key_file=key)
        self.page.goto(self.http.origin + "/")
        launch = self.page.get_by_role("button", name="自我六问", exact=True)
        sq = self.q("dialog.sq")
        values = sq.locator("[data-open=values]")
        launch.click()
        values.click()
        sq.locator("[data-sq=prepare]").click()
        box = self.q("#vm-box")
        expect(box.locator("[name=part]")).to_have_value("library")
        expect(box.locator("[name=scope]")).to_have_value("self:atlas")
        expect(box.locator("[name=purpose]")).to_have_value("价值原则")
        box.locator("[name=title]").fill("先核对证据")
        box.locator("[name=content]").fill("原件与摘要有分歧时请人核对。")
        box.locator("[type=submit]").click()
        self.q("[data-vm=verify]").click()
        box.locator("[name=basis]").fill("合成复核")
        box.locator("[name=evidence]").fill("逐项核对过")
        box.locator("[type=submit]").click()
        expect(self.q(".vm-intro.vm-ok")).to_be_visible()
        self.assertEqual(read_self(host)["questions"][1]["status"], "unknown")
        launch.click()
        for action, when in (("more", "演示"), ("edit", "校对")):
            values.click()
            sq.locator(f"[data-sq={action}]").click()
            sq.locator("[data-sq=choose]").click()
            form = sq.locator("#sq-confirm")
            box_checked = form.locator("[name=agreed]")
            box_checked.check()
            form.locator("[name=condition]").fill(when)
            expect(box_checked).not_to_be_checked()
            box_checked.check()
            form.locator("button:not([type])").click()
            expect(sq.locator("[role=status]")).to_contain_text("回执")
            expect(values).to_contain_text("先核对证据")
            self.assertEqual(read_self(host, when)["questions"][1]["status"], "confirmed")
            self.assertEqual(read_self(host)["questions"][1]["entries"], [])
        self.assertEqual(read_self(host, "演示")["questions"][1]["entries"], [])
        stamp = desk.actor.stamp
        auth.confirm(auth.preview(stamp, dict(rows=rows[1:], retire=["desk"]))[0], stamp)
        expect(self.q("main.vm-stop")).to_be_visible(timeout=12000)
        expect(self.q("body")).not_to_contain_text("先核对证据")

    def test_managed_date_and_purpose(self):
        """功能名：用目录交叉筛选受管记忆。
        适用条件：真实本机页面、合成账户和已登记标签。
        子功能：添加、两种日期、精确用途、小屏展示和明确清除字段。
        不适用条件：把标签当作认证或自动生成核准。
        """
        db, _, _, _ = self.managed_preview()
        self.q("[data-vm=add]").click()
        self.q("[name=title]").fill("河岸记录")
        self.q("[name=purpose]").fill("安全复核")
        self.q("[name=occurred_on]").fill("2024-02-29")
        self.q("[name=content]").fill("核对完成后再标记")
        self.q("#vm-box [type=submit]").click()
        expect(self.q("#vm-detail")).to_contain_text("安全复核")
        self.q("#vm-conditions summary").click()
        self.q("#vm-since").fill("2024-02-29")
        self.q("#vm-through").fill("2024-02-29")
        self.q("#vm-purpose").fill("安全复核")
        self.q(".vm-apply button[type=submit]").click()
        expect(self.q("#vm-items")).to_contain_text("没有符合条件的记录")
        self.q("#vm-conditions summary").click()
        self.q("#vm-date-by").select_option("occurred")
        self.q(".vm-apply button[type=submit]").click()
        expect(self.q(".vm-row")).to_have_count(1)
        expect(self.q(".vm-row")).to_contain_text("2024-02-29")
        expect(self.q("#vm-detail")).to_contain_text("安全复核")
        self.page.set_viewport_size({"width": 360, "height": 760})
        self.q("#vm-conditions summary").click()
        self.assertTrue(
            self.q("#vm-search").evaluate("e => e.scrollWidth <= e.clientWidth")
        )
        self.q("[data-vm=reset-conditions]").click()
        expect(self.q(".vm-row")).to_have_count(2)
        self.q(".vm-row").first.click()
        self.q("[data-vm=edit]").click()
        expect(self.q("[name=purpose]")).to_have_value("安全复核")
        self.q("[name=purpose]").fill("")
        self.q("#vm-box [type=submit]").click()
        expect(self.q("#vm-detail")).to_contain_text("2024-02-29")
        expect(self.q("#vm-detail")).not_to_contain_text("安全复核")
        self.assertFalse(db.search(purpose="安全复核")["hits"])

    def test_managed_concurrent_edits(self):
        """功能名：解决草稿与授权的并发变化。适用条件：已打开表单。
        子功能：冲突保留输入，授权变更清空。不适用条件：回收用户已经另存的原文。
        """
        from lingshu.adapters.issued_access import issue

        db, row, table, policy = self.managed_preview()
        self.q("[data-vm=edit]").click()
        expect(self.q("#vm-box textarea")).to_have_value("\n未确认 <img src=x>")
        self.q("#vm-box textarea").fill("暂存的内容")
        db.submit(
            "edit",
            id=row["id"],
            expected=row["version"],
            token="other",
            scope="project:P",
            title="周四",
            content="不同的安排",
        )
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(self.q("#vm-box [type=submit]")).to_be_disabled()
        expect(self.q("#vm-box textarea")).to_have_value("暂存的内容")
        issue(db.home, dict(table, revision=2, rights={}), expected=policy.stamp)
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(self.q(".vm-stop")).to_be_visible(timeout=10000)
        self.assertEqual(self.q("textarea").count(), 0)
        expect(self.q("body")).not_to_contain_text("周三")

    def test_record_indices_are_bound_to_one_snapshot(self):
        """功能名：逐一核对同题名、换版、换范围后的引用。
        适用条件：独立装入列表部件，给两份合成视图共用一组编号。
        子功能：检查同批和异批显示差异，各自清空后旧引用不可用且不影响新表。
        不适用条件：不以题名代替原件授权。
        """
        result = self.page.evaluate("""async () => {
          const { indexRecords } = await import('./record-list.js');
          const a = {id:'a',title:'到访',revision:2};
          const b = {...a,id:'b'};
          const c = {...a,id:'c',revision:3};
          const d = {...a,id:'d',title:'离开'};
          const old = indexRecords([a,b,c,d]);
          const next = indexRecords([{...a,title:'改期',revision:4}]);
          const captions = [a,b,c,d].map(row => old.caption(row.id));
          const mismatch = next.batchLabel(a);
          old.clearIndex();
          return { captions, mismatch, revoked:[old.caption('d'),old.batchLabel(a)],
                   sizes:[old.byId.size,next.byId.size], fresh:next.caption('a') };
        }""")
        self.assertEqual(result, {
            "captions": ["到访 · 第 2 批 · a", "到访 · 第 2 批 · b", "到访 · 第 3 批", "离开"],
            "mismatch": "依据不可用",
            "revoked": ["依据不可用", "依据不可用"],
            "sizes": [0, 1],
            "fresh": "改期",
        })

    def test_record_paging_prevents_half_a_dispute_and_old_rows(self):
        """功能名：逐页显示争议组，并在列表清空时撤下原有条目。
        适用条件：一组争议跨过建议页长，新列表仍沿用原来的显示区域。
        子功能：核对分页区间、首尾控件、不可用的页长和空列表。
        不适用条件：不负责重排已经散开的组或为候选补齐依据。
        """
        result = self.page.evaluate("""async () => {
          const { pageRanges, pageRows } = await import('./record-list.js');
          const rows = [null,1,1,1,2,2,null].map((dispute,i) => ({dispute,i}));
          const host = document.createElement('div');
          const draw = row => '<b>' + row.i + '</b>';
          pageRows(host, rows, draw, 2);
          const displayed = () => [...host.querySelectorAll('b')].map(node => node.textContent);
          const first = displayed();
          host.querySelector('.row-pages:last-child button:last-child').click();
          const second = displayed();
          const positions = [...host.querySelectorAll('select')].map(el => el.value);
          pageRows(host, [], draw, 2);
          const invalid = [0,-1,1.5,NaN].every(step => {
            try { pageRanges(rows,step); return false; }
            catch (e) { return e instanceof RangeError; }
          });
          return {first, second, positions, ranges:pageRanges(rows,2), left:host.childElementCount,invalid};
        }""")
        self.assertEqual(result, {
            "first": ["0", "1", "2", "3"], "second": ["4", "5"], "positions": ["1", "1"],
            "ranges": [[0, 4], [4, 6], [6, 7]], "left": 0, "invalid": True,
        })

    def test_empty_days_and_search_keep_their_specific_guidance(self):
        """功能名：保留空白日期和空白检索各自的原因及入口。
        适用条件：空的合成资料库，查看当日并查找一条未登记的记录。
        子功能：核对日记和检索各自给出的下一步，确认列表内没有旧行。
        不适用条件：不把已命中但无法调阅解释为没有匹配。
        """
        self._recall_store()
        expect(self.q(".timeline-items .empty")).to_contain_text("这一天还没有记录")
        expect(self.q(".timeline-items .empty button")).to_have_text("全部记忆")
        self._search("冬日的白帆")
        expect(self.q(".paper.list .empty")).to_contain_text("没有找到匹配的记录")
        expect(self.q(".paper.list .empty button")).to_have_text("查看插件")
        expect(self.q(".paper.list .record")).to_have_count(0)

    def test_inactive_page_modules_and_late_navigation(self):
        """功能名：核对首页的脚本范围和切页期间的迟到回调。
        适用条件：合成工作台首次打开首页，日历脚本被暂时延迟。
        子功能：核对未使用的页面与布局模块未装入，切回首页后放行脚本，再次进入时复用。
        不适用条件：只测脚本请求及当前页面，不以单机耗时决定是否通过。
        """
        scripts = set(self.page.evaluate(
            """() => performance.getEntriesByType('resource')
               .map(r => new URL(r.name).pathname).filter(p => p.endsWith('.js'))"""
        ))
        self.assertIn("/app.js", scripts)
        self.assertFalse(scripts & {
            "/planner.js", "/working.js", "/atlas.js", "/episodes.js", "/self-view.js", "/experience.js",
            "/forms.js", "/reading.js", "/notebook-editor.js",
            "/event-tree.js", "/map.js", "/evolution.js", "/notebook.js",
            "/checklist.js", "/work-editor.js", "/plan-editor.js", "/evidence-graph.js",
        })
        pending = []
        self.page.route("**/planner.js", lambda route: pending.append(route))
        with self.page.expect_request("**/planner.js"):
            self.nav("planner")
        expect(self.q("#main [role=status]")).to_be_visible()
        self.nav("home")
        expect(self.q(".hero-copy")).to_be_visible()
        with self.page.expect_response("**/planner.js"):
            pending.pop().continue_()
        self.page.evaluate("() => import('./planner.js').then(() => undefined)")
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("planner")
        expect(self.q("[data-example]")).to_be_visible()
        self.assertEqual(pending, [])

    def test_panel_scripts_unavailable_leave_original_and_confirmation(self):
        """功能名：核对面板工具未载入时仍可查原文并控制归档。
        适用条件：暂时取不到编辑、摘录和阅读计划的脚本。
        子功能：分别检查本地提示、原话、取消归档和其他页面仍可用，账本保持不变。
        不适用条件：不模拟浏览器或本机服务整体停止。
        """
        head = self.session.store.read().head
        for script in ("forms", "notebook-editor", "reading"):
            self.page.route(f"**/{script}.js", lambda route: route.abort())
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible(timeout=1500)
        self.q("[data-action=new]").click()
        expect(self.q("#notice")).to_contain_text("编辑表单未能载入")
        expect(self.q("#panel")).to_be_hidden()
        self.q(".entry[data-id=sky]").click()
        expect(self.q("#panel .original")).not_to_be_empty()
        expect(self.q("#panel-message")).to_contain_text("笔记工具未能载入")
        self.button("归档")
        self.q('#confirm [value="cancel"]').click()
        expect(self.q("#panel .original")).to_be_visible()
        self.page.keyboard.press("Escape")
        self.nav("map")
        self.button("按预算复核")
        expect(self.q("#notice")).to_contain_text("阅读计划未能载入")
        self.nav("home")
        expect(self.q(".hero-copy")).to_be_visible()
        self.assertEqual(self.session.store.read().head, head)

    def test_panel_script_late_completion_preserves_new_reading_plan(self):
        """功能名：阻止已离开页面的表单覆盖阅读计划。
        适用条件：原页面请求的编辑器脚本还在途中，使用者已进入依据图。
        子功能：先打开阅读计划，再交付旧脚本，核对当前面板不变，并复用已载入的编辑器。
        不适用条件：不把模块装入成功视为写入或提交。
        """
        head = self.session.store.read().head
        pending = []
        self.page.route("**/forms.js", lambda r: pending.append(r), times=1)
        with self.page.expect_request("**/forms.js"):
            self.q("[data-action=new]").click()
        self.nav("map")
        self.button("按预算复核")
        expect(self.q("#review-plan")).to_contain_text("3 条 · 216 字节")
        with self.page.expect_response("**/forms.js") as response:
            pending.pop().continue_()
        self.assertTrue(response.value.ok)
        self.page.evaluate("() => import('./forms.js').then(() => undefined)")
        expect(self.q("#review-plan")).to_be_visible()
        expect(self.q("#write")).to_have_count(0)
        self.page.keyboard.press("Escape")
        self.nav("home")
        self.q("[data-action=new]").click()
        expect(self.q("#write")).to_be_visible()
        self.assertEqual(self.session.store.read().head, head)

    def test_panel_script_late_notes_do_not_disturb_editing(self):
        """功能名：核对迟到的笔记加载失败只影响原详情。
        适用条件：已经读到原文，笔记工具稍后才报告不可用。
        子功能：离开原件后编辑另一条日记，核对输入和新面板提示不变。
        不适用条件：不对已主动丢弃的草稿进行恢复。
        """
        pending = []
        self.page.route("**/notebook-editor.js", lambda r: pending.append(r), times=1)
        with self.page.expect_request("**/notebook-editor.js"):
            self.q(".entry[data-id=sky]").click()
        expect(self.q("#panel .original")).not_to_be_empty()
        self.page.keyboard.press("Escape")
        self.edit_new("diary", "event", "另一件事", "正在填写。", "交接")
        with self.page.expect_response("**/notebook-editor.js") as response:
            pending.pop().fulfill(status=503, content_type="text/javascript", body="")
        self.assertEqual(response.value.status, 503)
        self.page.evaluate("() => import('./notebook-editor.js').then(() => null, () => null)")
        expect(self.q("#write [name=body]")).to_have_value("正在填写。")
        expect(self.q("#panel-message")).to_be_empty()

    def test_one_missing_page_leaves_navigation_available(self):
        """功能名：隔离单个页面的装入失败。
        适用条件：本机合成工作台中的知识演化脚本暂不可用。
        子功能：显示该页错误，仍能进入日程和首页，再核对账本未变。
        不适用条件：不模拟主程序、样式或整个工作台服务同时丢失。
        """
        head = self.session.store.read().head
        self.page.route("**/evolution.js", lambda route: route.abort())
        self.nav("evolution")
        expect(self.q("#main")).to_contain_text("无法载入页面")
        self.nav("planner")
        expect(self.q("[data-example]")).to_be_visible()
        self.nav("home")
        expect(self.q(".hero-copy")).to_be_visible()
        self.assertEqual(self.session.store.read().head, head)

    def test_pending_page_preserves_new_search_input(self):
        """功能名：保留等待页面时刚输入的搜索词。
        适用条件：用户已导航到日程，脚本仍在装入，搜索框可用。
        子功能：在等待时填写但不提交查询，页面到达后检查文字与焦点。
        不适用条件：不跨用户主动发起的另一次导航保存草稿。
        """
        pending = []
        self.page.route("**/planner.js", lambda route: pending.append(route))
        with self.page.expect_request("**/planner.js"):
            self.nav("planner")
        search = self.q("#find input")
        search.fill("刚想到的会场")
        pending.pop().continue_()
        expect(self.q("[data-example]")).to_be_visible()
        self.assertEqual(search.input_value(), "刚想到的会场")
        expect(search).to_be_focused()

    def page_at_home(self):
        page = self.context.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(self.http.origin + "/#home")
        expect(page.locator(".hero-copy")).to_be_visible()
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def nav(self, where):
        if self.page.viewport_size["width"] <= 1000:
            self.q("#top [data-action=menu]").click()
        selector = f'.nav-item[data-id="{where}"]'
        entry = self.q(selector)
        # 重载后先等入口生成，再按实际位置决定是否展开。未挂载也会被判为不可见。
        entry.wait_for(state="attached")
        if self.q(f"#desk-more {selector}").count():
            self.q("#rail [data-desk=more]").click()
        entry.click()

    def button(self, label):
        button = self.page.get_by_role("button", name=label, exact=True)
        if label in ("自我六问", "经验复盘"):
            self.q("#rail [data-desk=more]").wait_for(state="attached")
            if not button.is_visible():
                self.q("#rail [data-desk=more]").click()
        button.click()

    def edit_new(self, part, kind, title, body, event):
        self.q("[data-action=new]").click()
        self.q("[name=part]").select_option(part)
        self.q("[name=kind]").select_option(kind)
        self.q("[name=title]").fill(title)
        self.q("[name=body]").fill(body)
        self.q("[name=event]").fill(event)

    def submit(self):
        self.q("#save").click()
        expect(self.q("#write")).to_have_count(0)

    def _recall_store(self, *notes):
        from lingshu.adapters.journal import MemoryStore
        from lingshu.kernel import Change, Scope

        self.session = self.http.session = Session(
            MemoryStore(Scope("recall", "owner")), clock=lambda: NOW
        )
        if notes:
            self.session.engine().submit(
                tuple(Change("add", note=n) for n in notes),
                expected=self.session.store.read().head,
                known=NOW,
                token="recall-setup",
            )
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()

    def _search(self, phrase):
        self.q("#find input").fill(phrase)
        self.q("#find input").press("Enter")
        expect(self.q(".recall-review")).to_be_visible()
        expect(self.q("#main h1")).to_contain_text(phrase)

    def _facet(self, key, text, exclude=False):
        field = self.q(f'[data-field="{key}"]')
        if field.get_attribute("aria-expanded") != "true":
            field.click()
        side = "exclude" if exclude else "include"
        row = self.q(".cat-option").filter(has_text=text)
        row.locator(f'[data-term="{side}"]').click()
        expect(self.q(".cat-chip").filter(has_text=text)).to_have_count(1)

    def _load_book_sample(self):
        """功能名：等待书坊示例载入。适用条件：尚未筛选的练习目录。
        子功能：确认 33 条记录已显示，再操作新目录的资料夹或会话。
        不适用条件：在旧列表尚未替换时点击筛选项，或按固定秒数猜测进度。
        """
        self.button("载入书坊示例")
        expect(self.q(".record")).to_have_count(33)

    def _book_session(self):
        self.nav("search")
        self._load_book_sample()
        self._facet("session", "day2")
        self.button("续接会话")
        expect(self.q(".nb-log li")).to_have_count(2)

    def _book_clip(self, target, memo, *, short=False):
        self.q(f'.nb-log [data-note=detail][data-ref="{target}"]').click()
        if short:
            self.q(".original").evaluate("""el=>{
                const text=el.firstChild;
                window.getSelection().setBaseAndExtent(text,0,text,text.data.indexOf('，'));
            }""")
        self.button("加入笔记")
        self.q("#note-editor [name=remark]").fill(memo)
        self.button("保存笔记")
        expect(self.q("#note-tools")).to_contain_text("查看笔记")
        self.page.keyboard.press("Escape")

    def test_chat_levels(self):
        self.nav("plugin")
        expect(self.q(".chat-levels b")).to_have_text(["低 · 日常", "中 · 回顾", "高 · 深查"])
        expect(self.q("[data-level=low]")).to_have_attribute("aria-pressed", "true")
        for level, cap in [("medium", 16000), ("high", 32000), ("low", 3200)]:
            button = self.q(f"[data-level={level}]")
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
            self.q("#chat-preview select").select_option(label="读书会")
            self.q("#chat-preview input").fill("之前读书会约在哪？")
            self.q("#chat-preview button").click()
            expect(self.q("#chat-output")).to_contain_text(f"/ {cap} 字符")
            expect(self.q("#chat-output")).to_contain_text("老书店")
            if level == "medium":
                self.page.reload()
                self.nav("plugin")
                expect(button).to_have_attribute("aria-pressed", "true")
                self.page.set_viewport_size({"width": 375, "height": 800})
                self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_workspace_privacy_notice_is_literal(self):
        """功能名：资料库提示按纯文本呈现。
        适用条件：工作台接到宿主的目录提示。
        子功能：核对练习库隐藏提示，刷新后逐字显示提示且不生成子标签。
        不适用条件：不判断操作系统权限。
        """
        banner = self.q("#workspace-privacy")
        expect(banner).to_be_hidden()
        notice = "明文资料库，请检查<em>共享</em>设置。"
        with patch.object(self.session.store, "privacy_notice", notice, create=True):
            self.page.reload()
            expect(banner).to_be_visible()
            expect(banner).to_have_text(notice)
            expect(banner.locator("em")).to_have_count(0)

    def test_notebook_exact_quote_and_source_highlight_after_reopen(self):
        from lingshu.kernel import Note

        self._recall_store(
            Note(
                "proof",
                "diary",
                "message",
                "原稿",
                "开卷📘\r\n同一句\n同一句",
                "核对",
                NOW,
                "original",
            )
        )
        self.nav("diary")
        self.q(".record").first.click()
        self.q(".original").evaluate("""el=>{
            const n=el.firstChild;
            window.getSelection().setBaseAndExtent(n, n.data.length-3, n, n.data.length);
        }""")
        self.button("加入笔记")
        expect(self.q(".nb-citation blockquote")).to_have_text("同一句")
        self.q("#note-editor [name=session]").select_option("+")
        self.q("#note-editor [name=newSession]").fill("第一卷")
        self.q("#note-editor [name=locator]").fill("第七页")
        self.q("#note-editor [name=follow]").fill("对照朱批")
        self.button("保存笔记")
        self.button("查看笔记 · 1")
        expect(self.q(".nb-sheet")).to_have_count(1)
        # 新文档刚提交时侧栏可能尚未生成。常用的笔记入口不应被误判成「更多功能」。
        self.page.reload(wait_until="commit")
        self.nav("notebook")
        expect(self.q("#desk-more[open]")).to_have_count(0)
        expect(self.q(".nb-sheet")).to_contain_text("第七页")
        expect(self.q(".nb-sheet")).to_contain_text("对照朱批")
        expect(self.q(".nb-cite")).to_contain_text("第 3 行")
        self.q(".nb-cite").click()
        expect(self.q(".original mark")).to_have_text("同一句")
        self.assertEqual(
            self.q(".original mark").evaluate("el=>el.previousSibling.data"),
            "开卷📘\r\n同一句\n",
        )
        self.q(".original mark").evaluate("""el=>{
            window.getSelection().selectAllChildren(el);
        }""")
        self.button("加入笔记")
        self.button("保存笔记")
        expect(self.q(".nb-error")).to_contain_text("已保存同一选段")
        self.button("查看笔记 · 1")
        expect(self.q(".nb-sheet")).to_have_count(1)

    def test_notebook_bookmark_survives_reload_and_native_continuation_uses_correct_session(
        self,
    ):
        self._book_session()
        self.q(".nb-log [data-note=mark]").first.click()
        expect(self.q(".nb-position")).to_contain_text("后面还有 1 条")
        self.button("在本会话记一笔")
        expect(self.q("#write")).to_contain_text("demo-day2")
        self.q("#write [name=title]").fill("交接后续")
        self.q("#write [name=body]").fill("今天收到修复照片。")
        self.submit()
        expect(self.q(".original")).to_contain_text("收到修复照片")
        expect(self.q(".cat-metadata")).to_contain_text("demo-day2")
        self.page.keyboard.press("Escape")
        self.page.reload()
        self.nav("notebook")
        self.q(".nb-groups button").filter(has_text="demo-day1").click()
        expect(self.q(".nb-log li")).to_have_count(4)
        expect(self.q(".nb-log")).not_to_contain_text("交接后续")
        self.q(".nb-groups button").filter(has_text="demo-day2").click()
        expect(self.q(".nb-position")).to_contain_text("后面还有 2 条")
        self.button("接着读")
        expect(self.q(".nb-log")).to_contain_text("交接后续")
        self.button("清除停留位置")
        expect(self.q(".nb-position")).to_have_count(0)
        self._search("收到修复照片")
        expect(self.q(".cat-chip")).to_contain_text("demo-day2")

    def test_notebook_explicit_selection_filter_and_download_preserve_boundaries(self):
        self._book_session()
        self._book_clip("life-demo-check", "接缝批注", short=True)
        self._book_clip("life-demo-scan", "影像批注")
        self.q(".nb-tabs [data-note=clips]").click()
        expect(self.q(".nb-sheet")).to_have_count(2)
        sheets = self.q(".nb-sheet").filter(has_text="接缝批注")
        sheets.locator("[name=nb-select]").check()
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("1 / 1")
        text = self.q("#nb-document").input_value()
        self.assertIn("沈师傅用侧光复查", text)
        self.assertNotIn("许禾", text)
        self.assertNotIn("影像", text)
        self.assertIn("life-demo-check", text)
        with self.page.expect_download() as dl:
            self.button("下载 Markdown")
        self.assertEqual(dl.value.path().read_bytes(), text.encode("utf8"))
        self.page.keyboard.press("Escape")
        self.button("取消勾选")
        self.q("#note-find input").fill("影像批注")
        self.q("#note-find input").press("Enter")
        expect(self.q(".nb-sheet")).to_have_count(1)
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("1 / 1")
        self.assertNotIn("接缝批注", self.q("#nb-document").input_value())
        self.assertIn("影像批注", self.q("#nb-document").input_value())
        self.page.keyboard.press("Escape")
        self.button("清空筛选")
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("2 / 2")
        self.q("#nb-limit").select_option("1024")
        expect(self.q(".nb-report")).to_contain_text("超出预算")

    def _note_for_receipt(self):
        """功能名：准备一份待提交的摘录。适用条件：独立空库。
        子功能：填写引文与出处。不适用条件：此时还没有笔记回执。
        """
        self._recall_store()
        self.nav("notebook")
        self.button("摘录外部内容")
        form = self.q("#note-editor")
        form.locator("[name=body]").fill("核对目录页。")
        form.locator("[name=locator]").fill("第一册")

    def _hold_drawer(self, op, button):
        """功能名：验收原面板在回执返回前的状态。
        适用条件：给定控件会发送一次真实的合成写入。
        子功能：等到账本更新再尝试退出，检查原面板和版本，放行后核对只写一次。
        不适用条件：不模拟关闭整个浏览器。
        """
        prior = self.session.store.read().head
        seen, send = self.delay_reply(op)
        button.click()
        self.assertTrue(seen.wait(4))
        head = self.session.store.read().head
        try:
            self.assertNotEqual(prior, head)
            self.page.keyboard.press("Escape")
            body = self.q("#panel .panel-body")
            expect(body).to_be_visible(timeout=1500)
            expect(body).to_have_attribute("aria-busy", "true")
            self.assertTrue(body.evaluate("owner => owner.inert"))
            expect(self.q("#panel .panel-head button:enabled")).to_have_count(0)
            expect(self.q("#panel-message")).to_contain_text("回执")
        finally:
            send.set()
        expect(self.q("#panel")).to_be_hidden()
        self.assertEqual(self.session.store.read().head, head)

    def test_notebook_paste_waits_for_receipt(self):
        """功能名：核对摘录回执。适用条件：已填好内容和出处。
        子功能：检查保存期间的退出键和完成后的笔记。不适用条件：不核实外部引文。
        """
        self._note_for_receipt()
        self._hold_drawer("work", self.q("#note-editor [type=submit]"))
        expect(self.q(".nb-sheet")).to_have_count(1)

    def test_notebook_removal_waits_for_receipt(self):
        """功能名：核对移除回执。适用条件：已选择待移除的笔记。
        子功能：等待确认，检查笔记消失且日记仍在。不适用条件：不模拟物理删除。
        """
        self._note_for_receipt()
        self.button("保存笔记")
        self.q(".nb-sheet [data-note=forget]").click()
        self._hold_drawer("work", self.q("#panel [data-note=confirm]"))
        expect(self.q(".nb-sheet")).to_have_count(0)
        self.nav("diary")
        expect(self.q(".record")).to_have_count(1)

    def test_catalog_refile_waits_for_receipt(self):
        """功能名：核对改编回执。适用条件：已选中一条能重新编目的原件。
        子功能：确认保存期间不误退，再从详情核对用途。不适用条件：不改写原话。
        """
        self.q(".entry[data-id=sky]").click()
        self.q("#refile summary").click()
        self.q("[name=cat-purposes]").fill("再读")
        self._hold_drawer("catalog_edit", self.q(".file-apply"))
        self.q(".entry[data-id=sky]").click()
        expect(self.q(".cat-metadata")).to_contain_text("再读")

    def test_notebook_late_done_keeps_new_draft_open(self):
        """功能名：核对标记回执与下一份草稿的归属。
        适用条件：列表里的已处理操作生效，回复延迟，此时打开新登记。
        子功能：比对回执摘要，检查列表和刚填写的标题，再确认能退出。
        不适用条件：没有提交新登记，不验证两次并发写入。
        """
        self._note_for_receipt()
        self.button("保存笔记")
        expect(self.q(".nb-sheet")).to_have_count(1)
        seen, send = self.delay_reply("work")
        self.button("标为已处理")
        self.assertTrue(seen.wait(4))
        try:
            self.edit_new("diary", "event", "新草稿", "保留正文。", "新任务")
        finally:
            with self.page.expect_response(
                lambda r: "notebook_edit" in (r.request.post_data or "")
            ) as response:
                send.set()
        self.assertTrue(response.value.ok)
        self.assertEqual(response.value.json()["digest"], self.session.store.read().head)
        expect(self.q("#write [name=title]")).to_have_value("新草稿", timeout=1500)
        self.page.keyboard.press("Escape")
        expect(self.q("#panel")).to_be_hidden()
        expect(self.q(".nb-sheet [data-note=done]")).to_have_text("恢复跟进")

    def _lose_receipt(self, op, control, message):
        """功能名：中断一份写入回执并由用户重取。
        适用条件：只对指定写入操作的首个成功响应报暂时不可用。
        子功能：核对原面板可重试、编号沿用且账本只变一次。
        不适用条件：不重启浏览器，不模拟真实掉电。
        """
        request = self.session.request
        tokens = []

        def interrupt_once(data):
            """功能名：中断一次回执。适用条件：合成操作已处理。
            子功能：记下提交编号，在首次交付前报错。不适用条件：不阻断其他操作。
            """
            result = request(data)
            call = data["input"] if data["op"] == "work" else data
            if call.get("action", call.get("op")) == op:
                tokens.append(call["token"])
                if len(tokens) == 1:
                    raise OSError
            return result

        self.session.request = interrupt_once
        before = self.session.store.read().head
        control.click()
        expect(message).to_contain_text("无法读写")
        after = self.session.store.read().head
        self.assertNotEqual(before, after)
        expect(control).to_be_enabled()
        self.assertEqual(len(tokens), 1)
        control.click()
        expect(self.q("#panel")).to_be_hidden()
        self.assertEqual(self.session.store.read().head, after)
        self.assertEqual(tokens, [tokens[0], tokens[0]])

    def test_notebook_confirm_retry_uses_same_token_after_missing_receipt(self):
        """功能名：重取移除回执。适用条件：笔记移除已生效。
        子功能：再次确认，清单不再显示已移除项。不适用条件：不删除日记。
        """
        self._note_for_receipt()
        self.button("保存笔记")
        self.q(".nb-sheet [data-note=forget]").click()
        self._lose_receipt(
            "notebook_edit", self.q("#panel [data-note=confirm]"), self.q("#panel-message")
        )
        expect(self.q(".nb-sheet")).to_have_count(0)

    def test_catalog_refile_retry_uses_same_token_after_missing_receipt(self):
        """功能名：重取改编回执。适用条件：首次保存已生效。
        子功能：重复确认，回到详情核对用途。不适用条件：不把不同内容当作重试。
        """
        self.q(".entry[data-id=sky]").click()
        self.q("#refile summary").click()
        self.q("[name=cat-purposes]").fill("课前复习")
        self._lose_receipt("catalog_edit", self.q(".file-apply"), self.q(".file-error"))
        self.q(".entry[data-id=sky]").click()
        expect(self.q(".cat-metadata")).to_contain_text("课前复习")

    def test_notebook_manual_paste_is_literal_and_later_assignment_is_explicit(self):
        self._recall_store()
        self.nav("notebook")
        self.button("摘录外部内容")
        form = self.q("#note-editor")
        form.locator("[name=title]").fill("资料名 <甲>")
        form.locator("[name=body]").fill('记得核对 <img src="file">')
        self.button("保存笔记")
        expect(form.locator("[name=locator]")).to_be_focused()
        form.locator("[name=locator]").fill("第二册·页十二")
        form.locator("[name=remark]").fill("这是引文")
        self.button("保存笔记")
        expect(self.q(".nb-sheet")).to_contain_text("转述待核")
        expect(self.q(".nb-sheet img")).to_have_count(0)
        self.q(".nb-sheet [data-note=edit]").click()
        form.locator("[name=session]").select_option("+")
        form.locator("[name=newSession]").fill("原稿补录")
        self.button("保存笔记")
        expect(self.q(".nb-session")).to_contain_text("原稿补录")
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("0 / 1")
        expect(self.q("[data-note=copy]")).to_be_disabled()
        self.q("#nb-retold").check()
        expect(self.q(".nb-report")).to_contain_text("1 / 1")
        self.assertIn("手动转述，尚未核实", self.q("#nb-document").input_value())
        self.page.keyboard.press("Escape")
        self.button("标为已处理")
        expect(self.q(".nb-sheet [data-note=done]")).to_have_text("恢复跟进")
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("已处理 1")
        self.page.keyboard.press("Escape")
        self.q(".nb-sheet [data-note=forget]").click()
        self.button("确认移除")
        expect(self.q(".nb-sheet")).to_have_count(0)
        self.nav("diary")
        expect(self.q(".record")).to_have_count(1)
        expect(self.q(".record")).to_contain_text("资料名 <甲>")

    def test_notebook_withdrawal_after_preview_blocks_copy_and_reload_removes_content(
        self,
    ):
        from lingshu.kernel import Change

        self._book_session()
        self._book_clip("life-demo-check", "失效的批注")
        self.q(".nb-tabs [data-note=clips]").click()
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("1 / 1")
        self.page.evaluate("""() => {
            window.copied = false;
            Object.defineProperty(navigator, 'clipboard', {value:{writeText:async () => {window.copied=true}}});
        }""")
        self.session.engine().submit(
            (Change("withdraw", "life-demo-check"),),
            expected=self.session.store.read().head,
            known=self.session.now(),
            token="hide",
        )
        self.button("复制续接单")
        expect(self.q("#panel")).not_to_be_visible()
        expect(self.q(".nb-sheet")).to_have_count(0)
        self.assertFalse(self.page.evaluate("window.copied"))
        self.assertNotIn("失效的批注", self.q("body").text_content())

    def test_notebook_draft_preserved_on_racing_change_without_retrying_new_source(
        self,
    ):
        from lingshu.kernel import Change

        self._book_session()
        self.q(".nb-log [data-note=detail]").first.click()
        self.button("加入笔记")
        self.q("#note-editor [name=remark]").fill("先保留自己的想法")
        self.session.engine().submit(
            (Change("withdraw", "life-demo-check"),),
            expected=self.session.store.read().head,
            known=self.session.now(),
            token="remove",
        )
        self.button("保存笔记")
        expect(self.q(".nb-error")).to_contain_text("资料已变化")
        expect(self.q(".nb-citation")).to_have_count(0)
        expect(self.q("#note-editor [name=remark]")).to_have_value("先保留自己的想法")
        expect(self.q("#note-editor [type=submit]")).to_be_disabled()

    def test_notebook_compact_layout_and_shelf_toggle(self):
        self.page.set_viewport_size({"width": 320, "height": 800})
        self._book_session()
        self._book_clip("life-demo-scan", "明天核对")
        self.q(".nb-tabs [data-note=clips]").click()
        expect(self.q(".nb-sheet")).to_contain_text("明天核对")
        self.button("生成续接单")
        expect(self.q(".nb-report")).to_contain_text("1 / 1")
        self.assertTrue(
            self.page.evaluate("""() =>
            [document.documentElement,document.querySelector('#panel'),document.querySelector('.nb-work')]
            .every(el=>el.scrollWidth<=el.clientWidth)""")
        )
        self.page.keyboard.press("Escape")
        self.nav("plugin")
        self.q('input[data-enable="library"]').uncheck()
        expect(self.q(".nav-item[data-id=notebook]")).to_have_count(0)
        self.q('input[data-enable="library"]').check()
        self.nav("notebook")
        expect(self.q(".nb-sheet")).to_contain_text("明天核对")

    def test_notebook_long_selection_without_scrolling_and_hidden_history(self):
        from lingshu.kernel import Note

        body = "卷首提要\n" + "资料段落。\n" * 1200
        self._recall_store(
            Note("long", "diary", "message", "长文", body, "核对", NOW, "source")
        )
        self.page.set_viewport_size({"width": 390, "height": 710})
        self.nav("diary")
        self.q(".record").first.click()
        self.q(".original").evaluate("""el=>{
            const n=el.firstChild;
            window.getSelection().setBaseAndExtent(n,0,n,4);
        }""")
        expect(self.q("#note-tools [data-note=clip]")).to_be_in_viewport()
        self.button("加入笔记")
        expect(self.q(".nb-citation blockquote")).to_have_text("卷首提要")
        self.button("保存笔记")
        expect(self.q("#note-tools")).to_contain_text("查看笔记")
        self.page.keyboard.press("Escape")
        self.nav("home")
        self.q("#at").fill("2026-12-14")
        expect(self.q("#time-ribbon")).to_be_visible()
        self.nav("notebook")
        expect(self.q("#main")).to_contain_text("请回到今天")
        expect(self.q(".nb-sheet")).to_have_count(0)
        self.q("#main [data-action=today]").click()
        expect(self.q(".nb-sheet")).to_contain_text("卷首提要")

    def test_catalog_explicit_life_scope_survives_keyword_and_saved_search(self):
        self.life_example()
        for k in ("since", "through"):
            self.q(f'#bio-filter [name="{k}"]').fill("2026-12-15")
        self.q("#bio-filter [name=topic]").select_option(label="修复")
        self.q("#bio-filter [name=matter]").select_option(label="旧书修复")
        self.q("#bio-filter [type=submit]").click()
        expect(self.q("[data-life-source]")).to_have_count(2)
        self._search("旧书修复")
        expect(self.q(".cat-chips")).to_contain_text("古籍修复师")
        expect(self.q(".cat-stats b")).to_have_text(["33", "2", "2", "2"])
        expect(self.q(".record")).to_have_count(2)
        self.q("#cat-text").fill("沈师傅")
        expect(self.q(".cat-option")).to_have_count(1)
        self.button("保存检索")
        expect(self.q("#cat-saved .cat-upgrade")).to_have_count(0)
        self.q("#cat-save input").fill("当天的修复")
        self.q("#cat-save [type=submit]").click()
        expect(self.q("[data-cat=saved]")).to_be_visible()
        self.button("清空条件")
        expect(self.q(".record")).to_have_count(7)
        self.page.reload()
        self.nav("search")
        self.q("[data-cat=saved]").click()
        self.q("[data-recall]").click()
        expect(self.q(".record")).to_have_count(2)
        expect(self.q("#find input")).to_have_value("旧书修复")
        self.q("[data-cat=saved]").click()
        self.q("[data-forget]").click()
        self.button("确认移除")
        expect(self.q("[data-cat=saved]")).to_have_count(0)
        expect(self.q(".record")).to_have_count(2)
        self.button("清除关键词")
        expect(self.q(".recall-metrics")).to_have_count(0)
        expect(self.q(".record")).to_have_count(2)

    def test_catalog_atlas_day_shelf_and_explicit_event_only(self):
        self.nav("atlas")
        self._search("周报交接")
        expect(self.q(".cat-chip")).to_have_count(0)
        self.nav("atlas")
        self.q('[data-rhythm-day="2026-12-15"]').click()
        self.q('[data-atlas-part="library"]').click()
        self.q("[data-atlas-event]").filter(has_text="周报交接").click()
        self._search("周报")
        expect(self.q(".cat-chip")).to_have_count(3)
        expect(self.q(".cat-stats b")).to_have_text(["24", "1", "1", "1"])
        expect(self.q(".record")).to_have_attribute("data-id", "delivery")
        self.q(".record").click()
        expect(self.q("#panel")).to_contain_text("周报交接的核对方法")

    def test_catalog_dates_folders_and_exact_exclusion_on_narrow_screen(self):
        self.page.set_viewport_size({"width": 360, "height": 780})
        self.nav("search")
        self._load_book_sample()
        self.button("包含 书坊")
        expect(self.q(".record")).to_have_count(6)
        self._facet("object", "卷二底片", exclude=True)
        expect(self.q(".record")).to_have_count(4)
        self.q("[data-field=date]").click()
        self.q("#cat-dates [name=since]").fill("2026-12-15")
        self.q("#cat-dates [name=through]").fill("2026-12-15")
        self.button("限定日期")
        expect(self.q(".record")).to_have_attribute("data-id", "life-demo-check")
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )
        self.q(".cat-chip.minus").click()
        expect(self.q(".record")).to_have_count(2)
        self._search("旧书修复")
        expect(self.q("#cat-rail")).to_be_hidden()
        expect(self.q(".record")).to_have_count(2)
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )

    def test_catalog_homonyms_or_and_and_no_keyword_fallback(self):
        self.nav("search")
        self._load_book_sample()
        self._facet("session", "day2")
        expect(self.q(".record")).to_have_count(2)
        self._facet("object", "卷二底片")
        expect(self.q(".record")).to_have_attribute("data-id", "life-demo-scan")
        self._facet("object", "补纸样片")
        expect(self.q(".record")).to_have_count(2)
        self.q("#cat-every").check()
        expect(self.q(".record")).to_have_count(0)
        expect(self.q(".cat-stats b")).to_have_text(["33", "0", "0"])
        self._search("旧书修复")
        expect(self.q(".record")).to_have_count(0)
        expect(self.q(".cat-stats b")).to_have_text(["33", "0", "0", "0"])

    def test_auto_filing_on_save(self):
        self._recall_store()
        self.edit_new("diary", "event", "服务通知", "阅览室周一闭馆。", "公告")
        self.q("#write-filing summary").click()
        self.q("[name=auto_file]").check()
        self.q("[name=cat-purposes]").fill("手工归档")
        self.submit()
        self.nav("search")
        self._search("不开门")
        expect(self.q(".record")).to_have_count(1)
        self.q(".record").click()
        expect(self.q(".cat-metadata")).to_contain_text("手工归档")
        expect(self.q(".cat-metadata")).to_contain_text("不开门")
        self.q("#refile summary").click()
        expect(self.q("[name=cat-identity]")).to_have_value("")

    def test_catalog_distinguishes_same_name_and_suffix_in_detail_and_edit(self):
        """功能名：核对同名同尾号的物品与会话。
        适用条件：详情只有本条编目，目录还含另一条会话。
        子功能：选定物品，检查窄屏详情、改编选项及编号归属。
        不适用条件：不从名称推断不同编号指向同一物品。
        """
        self._recall_store()
        codes = ["first-archive-123456", "z" * 90 + "123456"]
        sessions = ["review-one-654321", "review-two-654321"]
        for i, session in enumerate(sessions):
            note = {
                "id": f"archive-{i}",
                "part": "diary",
                "kind": "event",
                "title": "书册登记",
                "body": "核对装订。",
                "event": "验收",
                "source": "me",
                "occurred": NOW.isoformat(),
            }
            self.session.request(
                {
                    "op": "write",
                    "expected": self.session.store.read().head,
                    "config": self.session.config,
                    "token": f"register-{i}",
                    "change": {"op": "add", "note": note},
                    "filing": {
                        "session": {"id": session, "name": "周会"},
                        "objects": [{"id": code, "name": "书册 <b>"} for code in codes[i:]],
                    },
                }
            )
        head = self.session.store.read().head
        self.page.reload()
        self.nav("search")
        self._facet("object", codes[0])
        expect(self.q(".record")).to_have_attribute("data-id", "archive-0")
        self.page.set_viewport_size({"width": 360, "height": 780})
        self.q(".record").click()
        label = self.q(".cat-metadata")
        for code in codes:
            expect(label).to_contain_text("书册 <b> · #" + code)
        expect(label).to_contain_text("周会 · #" + sessions[0])
        expect(label).not_to_contain_text(sessions[1])
        self.assertTrue(label.evaluate("(el) => el.scrollWidth <= el.clientWidth"))
        self.q("#refile summary").click()
        for key, labels in (("object", codes), ("session", sessions)):
            select = self.q(f"#refile select.file-{key}").first
            expect(select).to_have_value(labels[0])
            for code in labels:
                expect(select.locator(f'option[value="{code}"]')).to_contain_text("#" + code)
        self.assertEqual(self.session.store.read().head, head)

    def test_catalog_write_reuse_refile_without_replacing_original(self):
        self._recall_store()
        self.edit_new("diary", "event", "藏品入库", "核对编号与原件。", "库房")
        self.q("#write-filing summary").click()
        expect(self.q("#write-filing .cat-upgrade")).to_contain_text("备份")
        self.q(".file-session select").select_option("+")
        self.q(".file-session input").fill("周会")
        self.q(".file-add").click()
        self.q(".file-objects input").fill("书册 <甲>")
        self.q("[name=cat-collections]").fill("图书/旧藏，整理/待核")
        self.q("[name=cat-purposes]").fill("验收，教学")
        self.q("[name=cat-function]").fill("入库核验")
        self.q("[name=cat-identity]").fill("管理员")
        self.q("[name=cat-aliases]").fill("藏品清点，书册核验")
        self.submit()
        self.nav("search")
        self._facet("object", "书册 <甲>")
        expect(self.q(".record")).to_have_count(1)
        k = self.q(".record").get_attribute("data-id")
        self.q(".record").click()
        expect(self.q(".cat-metadata")).to_contain_text("图书/旧藏")
        self.q("#refile summary").click()
        expect(self.q("#refile .cat-upgrade")).to_be_visible()
        expect(self.q("[name=cat-function]")).to_have_value("入库核验")
        expect(self.q("[name=cat-identity]")).to_have_value("管理员")
        expect(self.q("[name=cat-aliases]")).to_have_value("藏品清点，书册核验")
        self.q("[name=cat-collections]").fill("图书/新藏")
        self.q("[name=cat-tags]").fill(r"蓝标，作者\,译者")
        self.q(".file-apply").click()
        expect(self.q("#panel")).not_to_be_visible()
        expect(self.q(".record")).to_have_attribute("data-id", k)
        self.edit_new("diary", "message", "第二次入库", "记录蓝标。", "库房")
        self.q("#write-filing summary").click()
        self.q(".file-session select").select_option(index=2)
        self.q(".file-add").click()
        self.q(".file-objects select").select_option(index=2)
        self.submit()
        self.nav("search")
        self._facet("session", "周会")
        expect(self.q(".record")).to_have_count(2)
        self._facet("object", "书册 <甲>")
        expect(self.q(".record")).to_have_count(2)
        self._facet("tag", "蓝标")
        expect(self.q(".record")).to_have_attribute("data-id", k)
        self.q(".record").click()
        expect(self.q(".original")).to_have_text("核对编号与原件。")
        expect(self.q(".cat-metadata")).to_contain_text("图书/新藏")
        expect(self.q(".cat-metadata")).not_to_contain_text("图书/旧藏")
        expect(self.q(".cat-metadata")).to_contain_text("作者,译者")
        self.q("#refile summary").click()
        expect(self.q("[name=cat-tags]")).to_have_value(r"蓝标，作者\,译者")

    def test_catalog_hidden_dispute_remains_a_warning_in_browse_and_search(self):
        from lingshu.kernel import Note

        self._recall_store(
            Note(
                "a",
                "diary",
                "event",
                "修复成功",
                "核对完毕",
                "装订",
                NOW,
                "a",
                tags=("入库",),
            ),
            Note(
                "b",
                "diary",
                "event",
                "缺页",
                "第二册未到",
                "装订",
                NOW,
                "b",
                against=("a",),
            ),
        )
        self.nav("search")
        self._facet("tag", "入库")
        expect(self.q(".record")).to_have_count(1)
        expect(self.q(".record")).to_contain_text("复核")
        expect(self.q(".cat-results")).to_contain_text("争议材料在当前范围外")
        self._search("修复成功")
        self.button("只看可用")
        expect(self.q(".record")).to_have_count(0)
        expect(self.q(".cat-results")).to_contain_text("争议材料在当前范围外")
        expect(self.q(".cat-results")).not_to_contain_text("第二册未到")

    def test_recall_temporary_preference_expires_and_replays(self):
        from datetime import timedelta

        self._recall_store()
        self.edit_new("contacts", "preference", "默认点单", "咖啡不加糖", "点单")
        self.submit()
        self.nav("contacts")
        self.q(".record").filter(has_text="默认点单").click()
        self.button("设置临时例外")
        expect(self.q("[name=until]")).to_have_attribute("required", "")
        self.q("[name=range]").select_option("one")
        self.q("[name=subject]").fill("拿铁")
        self.q("[name=until]").fill("2026-12-16T00:00")
        self.q("[name=title]").fill("今天点单")
        self.q("[name=body]").fill("今天加糖")
        self.submit()
        self._search("美式不要放方糖")
        self.button("只看可用")
        expect(self.q(".record")).to_have_count(1)
        expect(self.q(".record")).to_contain_text("默认点单")
        self._search("拿铁加糖")
        expect(self.q(".recall-review")).to_contain_text("当前按此对象核对 · 拿铁")
        expect(self.q(".record")).to_contain_text("今天点单")
        self.q(".record").click()
        expect(self.q(".recall-link")).to_contain_text("默认点单")
        expect(self.q(".original")).to_have_text("今天加糖")
        expect(self.q(".recall-track")).to_contain_text("到期重查默认偏好")
        expect(self.q("#panel [data-action=locate]")).to_have_count(0)
        self.q(".recall-link .jump").click()
        expect(self.q(".original")).to_have_text("咖啡不加糖")
        expect(self.q(".recall-link")).to_contain_text("今天点单")
        # Hold the pre-midnight clock response triggered by closing the panel.
        # A resume arriving during that request must still check the new clock.
        self.page.evaluate("""() => {
          const original = window.fetch;
          window.fetch = async (...args) => {
            if (!args[1]?.body || JSON.parse(args[1].body).op !== 'clock') return original(...args);
            window.fetch = original;
            const response = await original(...args);
            await new Promise(resolve => {
              window.releaseOldClock = resolve;
              document.body.dataset.clockHeld = 'yes';
            });
            return response;
          };
        }""")
        self.page.keyboard.press("Escape")
        expect(self.q("body")).to_have_attribute("data-clock-held", "yes")
        head = self.session.store.read().head
        self.session.clock = lambda: NOW + timedelta(hours=2)
        self.page.evaluate("""() => {
          document.dispatchEvent(new Event('visibilitychange'));
          window.releaseOldClock();
        }""")
        expect(self.q(".record")).to_have_count(0)
        self._search("无糖拿铁")
        expect(self.q(".record")).to_contain_text("默认点单")
        self._search("拿铁加糖")
        self.q("#at").fill("2026-12-15")
        self.q("#at").press("Tab")
        expect(self.q(".record")).to_contain_text("今天点单")
        self.assertEqual(self.session.store.read().head, head)

    def test_recall_disputes_stay_together_under_item_and_utf8_limits(self):
        from lingshu.kernel import Note

        self._recall_store(
            Note("yes", "diary", "message", "早班", "轮渡开航", "轮渡", NOW, "pier"),
            Note(
                "no",
                "diary",
                "message",
                "晚报",
                "轮渡停航",
                "轮渡",
                NOW,
                "desk",
                against=("yes",),
            ),
        )
        self._search("轮渡")
        metrics = self.q(".recall-metrics dd")
        expect(metrics).to_have_text(["2", "0", "2", "0"])
        expect(self.q(".recall-review")).to_contain_text("相互反驳")
        expect(self.q(".record .tag")).to_have_text(["争议组 1", "争议组 1"])
        self.q(".recall-review summary").click()
        self.q("#recall-limits [name=limit]").fill("1")
        self.button("按此上限核对")
        expect(self.q(".record")).to_have_count(0)
        expect(self.q(".recall-review")).to_contain_text("超出当前范围或上限")
        self.q("#recall-limits [name=limit]").fill("2")
        self.q("#recall-limits [name=bytes]").fill("23")
        self.button("按此上限核对")
        expect(self.q(".recall-metrics dd")).to_have_text(["2", "0", "0", "0"])
        self.q("#recall-limits [name=bytes]").fill("24")
        self.button("按此上限核对")
        expect(self.q(".record")).to_have_count(2)
        self.button("只看可用")
        expect(self.q(".record")).to_have_count(0)
        expect(self.q(".recall-review")).to_contain_text("相互反驳")
        self.button("恢复默认上限")
        expect(self.q(".recall-review details")).not_to_have_attribute("open", "")

    def test_recall_page_boundary_and_one_sided_phrase_keep_peers_together(self):
        from dataclasses import replace
        from datetime import timedelta

        from lingshu.kernel import Note

        n = Note("first", "diary", "message", "轮渡", "开航", "渡口", NOW, "pier")
        self._recall_store(
            *(replace(n, id=f"n{i}", source=f"s{i}") for i in range(49)),
            replace(n, occurred=NOW - timedelta(hours=1)),
            replace(n, id="opposite", title="更新", body="停航", against=("first",)),
            replace(n, id="after", occurred=NOW - timedelta(hours=2)),
        )
        self._search("轮渡")
        self.q(".recall-review summary").click()
        self.q("#recall-limits [name=limit]").fill("52")
        self.button("按此上限核对")
        expect(self.q(".record")).to_have_count(51)
        expect(self.q(".record").nth(49)).to_contain_text("争议组 1")
        expect(self.q(".record").nth(50)).to_contain_text("争议组 1")
        self.q(".row-pages select").first.select_option("1")
        expect(self.q(".record")).to_have_count(1)
        expect(self.q(".record")).to_have_attribute("data-id", "after")

    def test_recall_source_units_and_weak_hits_on_mobile(self):
        from dataclasses import replace

        from lingshu.kernel import Note

        n = Note(
            "a", "contacts", "preference", "咖啡", "咖啡不加糖", "饮品", NOW, "receipt"
        )
        self._recall_store(
            n,
            replace(n, id="b"),
            replace(n, id="c"),
            replace(n, id="d", title="可乐", body="无糖可乐", source="another"),
        )
        self._search("无糖咖啡")
        metrics = self.q(".recall-metrics dd")
        expect(metrics).to_have_text(["4", "1", "4", "1"])
        self.q('.record[data-id="d"]').click()
        expect(self.q("#panel")).to_contain_text("不计作本次证据")
        expect(self.q("#panel")).not_to_contain_text("有可用依据")
        self.page.keyboard.press("Escape")
        self.button("只看可用")
        expect(metrics).to_have_text(["4", "1", "1", "1"])
        expect(self.q(".recall-review")).to_contain_text("合并显示的重复记录 · 2")
        self.button("按关注排序")
        expect(metrics).to_have_text(["4", "1", "1", "1"])
        self.page.set_viewport_size({"width": 360, "height": 800})
        self.q(".recall-review summary").click()
        expect(self.q("#recall-limits")).to_be_visible()
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )
        self._search("月球地形")
        expect(metrics).to_have_text(["0", "0", "0", "0"])
        expect(self.q(".empty")).to_contain_text("没有找到匹配的记录")

    def test_locale_tables_have_independent_keys_and_one_default(self):
        for name in ASSETS:
            if name.endswith(".js"):
                text = files("lingshu.studio").joinpath(name).read_text(encoding="utf8")
                for line in text.splitlines():
                    self.assertNotRegex(
                        line,
                        r"(?i)(?<!typeof )\blang(?:uage)?\s*[!=]==?\s*['\"`]",
                        name,
                    )
        # These are the 1.0 surfaces in scope, independent of the shipped translations.
        required = {
            "catalog": (
                "example "
                "title subtitle narrow collection part session person event object purpose tag "
                "topic kind origin status role source filed yes no ready pending disputed "
                "archived historical normal since through date dateHint apply remove clear all "
                "any include exclude filters more moreRows find empty none resetHint unlink "
                "pool selected ranked results browse matchHint outside save saved name forget "
                "upgrade confirm cancel store savedHint saveDone forgetDone open close help edit "
                "editHint new skip add itemName conversation collections examples purposeHint "
                "functionName writerRole aliases aliasHint autoFile autoFileHint "
                "terms extraTags savedEdit loading again bind moreInfo clearKeyword clearDate "
                "choosePeople"
            ),
            "notebook": (
                "clip save view resume paste append make mark key goal constraint progress "
                "question next all memo why locator loose original records done review"
            ),
            "errors": (
                "annotation quote duplicate_excerpt session_missing session_mismatch "
                "filters heading heading_conflict filing filing_unchanged search_name empty_search "
                "duplicate_experience participants role topic date stale_target "
                "duplicate_relation duplicate_item person aliases link observation "
                "example_loaded wrong_lineage matter no_effect unreviewed need_check "
                "new_version_required recheck version checksum recipe format condition "
                "json message restatement budget history_changed selection historical "
                "not_active promise duplicate_path tags identifier stale_snapshot "
                "stale_settings duplicate_id missing_reference not_promise "
                "unconfirmed_revision trial_lineage time effective_time trial "
                "markdown_upgrade_required original_permissions original_unavailable "
                "journal_limit missing_target future_observation due protected paused "
                "cannot_forget cannot_overwrite protection_unknown "
                "unknown_method content paths session integrity unavailable invalid subject override override_overlap"
            ),
            "views": (
                "atlas home map evolution skills handover plugin diary library "
                "contacts network life search all notebook"
            ),
            "labels": (
                "message event feeling trial feedback claim goal method hypothesis "
                "promise profile agreement preference"
            ),
            "origins": "stated observed inferred retold imagined",
            "statuses": (
                "ready review incomplete missing unknown supported conflict refuted "
                "superseded closed expired live clear challenged partial blocked "
                "found budget unavailable invalid candidate overridden conditional"
            ),
            "marks": "personal review duty",
            "operations": "new correct change override trial challenge close archive restore withdraw",
            "parameters": "paths costs uses states subject",
            "recall": (
                "action save label applies item general name example until base original "
                "confirm ambiguity dispute weak held summary matched weakCount displayed "
                "sources help copies budget items bytes apply restore recheck checking group omitted inspect stage"
            ),
            "questions": "close archive restore withdraw",
            "buttons": "cancel close archive restore withdraw",
        }
        data = self.page.evaluate("""async () => {
          const { locales, ui } = await import('/locale.js');
          return {
            packs: locales.languages.map(locales.select),
            initial: [locales.defaultLanguage, ui.language, document.documentElement.lang],
            fallback: locales.select('unregistered').language,
          };
        }""")
        self.assertEqual(data["initial"], ["zh-CN"] * 3)
        self.assertEqual(data["fallback"], "zh-CN")
        codes = [p["language"] for p in data["packs"]]
        self.assertEqual(codes[0], "zh-CN")
        self.assertTrue({"en", "ru"} <= set(codes))
        for pack in data["packs"]:
            code = pack.pop("language")
            self.assertEqual(set(pack), set(required))
            for group, keys in required.items():
                with self.subTest(language=code, group=group):
                    table = pack[group]
                    self.assertEqual(set(table), set(keys.split()))
                    if group == "errors":
                        # 遗忘、覆盖和暂时无法核对分别给出说明，不能复用同一句笼统拒绝。
                        messages = {
                            table[key].strip()
                            for key in ("cannot_forget", "cannot_overwrite", "protection_unknown")
                        }
                        self.assertEqual(len(messages), 3)
                    for label in table.values():
                        self.assertTrue(label.strip())
                        if code in {"en", "ru"}:
                            self.assertNotRegex(label, r"[一-鿿]")
                            self.assertRegex(
                                label, "[А-Яа-яЁё]" if code == "ru" else "[A-Za-z]"
                            )

    def test_locale_fourth_language_and_rejected_catalogues(self):
        result = self.page.evaluate("""async () => {
          const { createLocales, locales } = await import('/locale.js');
          const packs = locales.languages.map(locales.select);
          const en = locales.select('en');
          const extra = { ...en, language: 'x-example',
            parameters: { ...en.parameters, states: 'A new limit explanation' } };
          const extended = createLocales([...packs, extra]);
          const reordered = createLocales([extra, ...packs]);
          // Remove one key at a time, even in the first (default) language.
          const missed = [];
          for (const pack of packs) {
            const { language, ...groups } = pack;
            for (const [group, table] of Object.entries(groups)) {
              for (const key of Object.keys(table)) {
                const copy = { ...table };
                delete copy[key];
                const broken = { ...pack, [group]: copy };
                try {
                  createLocales(packs.map(p => p === pack ? broken : p));
                  missed.push([language, group, key]);
                } catch (e) {
                  if (!e.message.includes('Incomplete UI table')) throw e;
                }
              }
            }
          }
          const incomplete = { ...extra.parameters };
          delete incomplete.states;
          const invalid = [[], [...packs, en], [...packs, { ...extra, parameters: incomplete }],
            [...packs, { ...extra, parameters: { ...incomplete, wrong: 'wrong key' } }],
            [...packs, { ...extra, operations: { ...extra.operations, change: ' ' } }]];
          return {
            missed,
            rejected: invalid.map(entries => {
              try { createLocales(entries); return false; } catch { return true; }
            }),
            selected: extended.select(extended.languages.at(-1)).parameters.states,
            defaulted: [reordered.defaultLanguage, reordered.select().language,
                        reordered.select('constructor').language],
            inherited: 'constructor' in en.errors,
          };
        }""")
        self.assertEqual(result["missed"], [])
        self.assertEqual(result["rejected"], [True] * 5)
        self.assertEqual(result["selected"], "A new limit explanation")
        self.assertEqual(result["defaulted"], ["x-example"] * 3)
        self.assertFalse(result["inherited"])

    def test_locale_specific_parameter_help_keeps_data_and_controls_separate(self):
        values = self.page.evaluate("""async () => {
          const { ui } = await import('/locale.js');
          const { openReading } = await import('/reading.js');
          const { mountForm } = await import('/forms.js');
          const panel = document.createElement('div');
          const render = {
            panel, panelHead: () => '', showPanel: html => { panel.innerHTML = html; },
            helpLanguage: 'en', records: [{id: 'card', state: 'live', title: 'states'}],
          };
          mountForm({
            ...render, op: 'new', origins: ui.origins, marks: ui.marks, kindLabel: () => 'home',
            data: { now: '2026-12-15T22:30:00+08:00', plugins: [
              {enabled: true, id: 'diary', label: 'mine', kinds: ['message']},
            ] },
          });
          const help = () => Array.from(panel.querySelectorAll('p[lang=en]'), p => p.textContent);
          const displayed = help();
          const label = panel.querySelector('[name=kind] option').textContent;
          openReading({ ...render, start: 'card', review: async () => ({status: 'budget'}) });
          return { displayed: displayed.concat(help()), label,
                   title: panel.querySelector('#review-targets strong').textContent };
        }""")
        self.assertEqual(values["label"], "home")
        self.assertEqual(values["title"], "states")
        self.assertEqual(len(values["displayed"]), 5)
        for text, snippet in zip(
            values["displayed"],
            [
                "original words",
                "conditions",
                "minutes",
                "one goal",
                "planning and confirmation",
            ],
        ):
            self.assertIn(snippet, text)

    def test_locale_confirmation_keeps_title_and_resets_language(self):
        title = "archive <b>归档</b>"
        for language, actual, question in (
            ("en", "en", "Archive this memory?"),
            ("ru", "ru", "Переместить запись в архив?"),
            ("unregistered", "zh-CN", "归档这条记忆？"),
        ):
            self.page.evaluate(
                """async ([title, language]) => {
                  const { confirmAction } = await import('/forms.js');
                  void confirmAction('archive', { title }, language);
                }""",
                [title, language],
            )
            expect(self.q("#confirm")).to_have_attribute("lang", actual)
            expect(self.q("#confirm-title")).to_have_text(question)
            expect(self.q("#confirm b")).to_have_text(title)
            expect(self.q("#confirm b b")).to_have_count(0)
            self.q("#confirm [value=cancel]").click()
            expect(self.q("#confirm")).to_be_hidden()
        expect(self.q("html")).to_have_attribute("lang", "zh-CN")

    def test_locale_does_not_translate_user_values_or_server_prose(self):
        self.edit_new("diary", "message", "home", "withdraw", "archive")
        expect(self.q("#write .muted").first).to_contain_text("把原话和出处一起存下")
        expect(self.q("#evidence .tiny").first).to_contain_text("不同组可以相互替代")
        self.q("[name=tags]").fill("message,ready")
        self.submit()
        self.q(".entry").filter(has_text="home").click()
        expect(self.q("#panel h1")).to_have_text("home")
        expect(self.q(".original")).to_have_text("withdraw")
        for tag in ("message", "ready"):
            expect(self.q("#panel .tag").filter(has_text=tag)).to_have_count(1)
        self.page.keyboard.press("Escape")
        self.page.route(
            "**/api", lambda r: r.fulfill(status=400, json={"error": "constructor"})
        )
        self.button("重新核对当前资料")
        expect(self.q("#main")).to_contain_text("未能完成操作，请核对输入和当前版本")

    def test_trust_panel(self):
        from datetime import timedelta
        from lingshu.kernel.review import Receipt, subjects
        from lingshu.kernel import Horizon

        self.button("逐条看")
        self.q('.entry[data-id="home"]').click()
        box = self.q(".trust-panel")
        expect(box).to_contain_text("宿主未接入")
        expect(box.locator("[data-review]")).to_have_count(0)
        self.page.keyboard.press("Escape")
        store = self.session.store
        mode = ["ok"]
        view = self.session.engine().snapshot(Horizon(NOW, NOW))
        bound = subjects(view, ["home"], "今天报到")["home"]

        def lookup(target):
            if mode[0] == "error":
                raise TimeoutError("private error")
            return Receipt(
                bound,
                "author",
                "reviewer1",
                "recall",
                "compare",
                NOW - timedelta(days=1),
                NOW,
                NOW + timedelta(days=1),
                True,
                mode[0] == "ok",
            )

        self.session = self.http.session = Session(
            store, clock=lambda: NOW, review_resolver=lookup
        )
        self.page.reload()
        self.button("逐条看")
        self.q('.entry[data-id="home"]').click()
        expect(box).to_contain_text("尚未查询")
        self.button("核对整条依据链")
        expect(box).to_contain_text("本次调阅复核通过")
        box.locator("summary").click()
        expect(box.locator(".trust-proof")).to_contain_text("reviewer1")
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.assertTrue(box.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
        for flag, label in (
            ("revoked", "凭据已失效"),
            ("error", "复核服务不可用"),
            ("ok", "本次调阅复核通过"),
        ):
            mode[0] = flag
            self.button("重新复核")
            expect(box).to_contain_text(label)
            expect(box).not_to_contain_text("private error")
            if flag != "ok":
                expect(box.locator(".trust-proof")).to_have_count(0)

    def test_day_review_and_back(self):
        expect(self.q(".entry")).to_have_count(4)
        self.button("逐条看")
        expect(self.q(".entry")).to_have_count(9)
        self.q('.entry[data-id="home"]').click()
        expect(self.q(".original")).to_have_text("我到家了。")
        expect(self.q(".panel-body .score")).to_have_text("0 分")
        expect(self.q("#effects")).to_contain_text("今晚已收到报到消息")
        self.q("#effects .jump").first.click()
        expect(self.q("#panel h1")).to_have_text("今晚已收到报到消息")
        self.button("上一条记忆")
        expect(self.q("#panel h1")).to_have_text("今天的报平安")
        self.page.keyboard.press("Escape")
        self.button("查看遗漏影响")
        expect(self.q("#panel")).to_contain_text("9 条")
        expect(self.q("#panel")).not_to_contain_text("undefined")

    def test_time_banner_prevents_historical_trial(self):
        self.button("前一天")
        expect(self.q("#at")).to_have_value("2026-12-14")
        self.q("#as-known").check()
        expect(self.q("#time-ribbon")).to_contain_text("截至 2026.12.14")
        self.nav("skills")
        expect(self.q(".skill")).to_be_visible()
        expect(self.q("#check-skill")).to_have_count(0)
        self.nav("handover")
        expect(self.q("#time-ribbon")).to_be_visible()
        self.button("回到今天")
        expect(self.q("#time-ribbon")).to_be_hidden()
        self.nav("skills")
        expect(self.q("#check-skill")).to_be_visible()

    def test_map_layout_respects_projection_without_opening_map(self):
        """功能名：脱离画布界面核对投影、历史与上限。
        适用条件：首页已打开，给布局模块一份只有编号和关系的合成资料。
        子功能：核对不同依据组、受限引用、历史终点、试算移去和超限缺口。
        不适用条件：不从布局反推授权，不对未知关联作结论。
        """
        result = self.page.evaluate(
            """async () => {
              const {graph, disrupted} = await import('./evidence-graph.js');
              const path = (...refs) => ({state: 'clear', readable: true, refs});
              const row = (id, paths = []) => ({id, paths, state: 'live', objections: []});
              const old = {...row('old', [path('old-source')]), state: 'superseded'};
              const root = {...row('result', [
                path('a', 'b', 'old'), {...path('c'), readable: false},
              ]), objections: ['unknown']};
              const rows = [root, row('a'), row('b'), row('c')];
              const all = new Map([...rows, old].map(r => [r.id, r]));
              const before = JSON.stringify([...all]);
              const first = graph(rows, all, 'result', false, 0);
              const second = graph(rows, all, 'result', false, 1);
              const gates = g => Array.from(g.points.values()).filter(p => p.kind === 'gate');
              const hidden = [...first.points.values()].find(p => p.kind === 'gap');
              const chain = Array.from({length: 183}, (_, j) =>
                row('p' + j, j ? [path('p' + (j - 1))] : []));
              const big = graph(chain, new Map(chain.map(r => [r.id, r])), 'p182', false, -1);
              return {
                first: [...first.shown].sort(), second: [...second.shown].sort(),
                old: first.points.get('old').kind,
                unseen: first.points.has('old-source') || first.points.has('unknown'),
                hidden: [hidden.why, hidden.count, hidden.row],
                masks: [first, second].map(g => disrupted(gates(g)[0], new Set(['a']))),
                restricted: gates(second)[0].restricted,
                capacity: [big.shown.size, big.omitted, big.shown.has('p182')],
                limit: [...big.points.values()].find(p => p.kind === 'gap').why,
                untouched: before === JSON.stringify([...all]),
              };
            }"""
        )
        self.assertEqual(result["first"], ["a", "b", "result"])
        self.assertEqual(result["second"], ["c", "result"])
        self.assertEqual(result["old"], "history")
        self.assertFalse(result["unseen"])
        self.assertEqual(result["hidden"], ["反证不可见", 1, None])
        self.assertEqual(result["masks"], [True, False])
        self.assertTrue(result["restricted"])
        self.assertEqual(result["capacity"], [180, 3, True])
        self.assertEqual(result["limit"], "超出显示上限")
        self.assertTrue(result["untouched"])
        expect(self.q(".hero-copy")).to_be_visible()

    def test_map_long_forward_edges_clear_cards(self):
        """功能名：核对交接图中跨列的依据线不被中途的卡片遮住。
        适用条件：独立练习账本，短路径与多层路径共同支持同一目标。
        子功能：核对两幅图的原件、判断框与连线端点，沿线检查遮挡和裁切，再试算遗忘。
        不适用条件：不要求不同连线彼此无交叉，不验证回环图的布局。
        """
        from lingshu.kernel import Change, Note

        rows = (
            ("root", ()),
            ("middle", ("root",)),
            ("outer", ("root", "middle")),
            ("owner", ()),
            ("guide", ("owner",)),
            ("gap", ()),
            ("recheck", ()),
            ("observed", ()),
            ("rule", ("gap", "recheck")),
            ("limits", ("observed",)),
            ("checks", ("rule", "limits")),
            ("next", ("checks", "guide")),
        )
        changes = []
        for key, refs in rows:
            record = Note(
                "handoff-" + key,
                "library",
                "claim",
                "交接 " + key,
                "合成依据",
                "接力试验",
                NOW,
                "exercise",
                paths=(tuple("handoff-" + r for r in refs),) if refs else (),
            )
            changes.append(Change("add", note=record))
        self.session.engine().submit(
            tuple(changes), expected=self.session.store.read().head, known=NOW, token="handoff"
        )
        head = self.session.store.read().head
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("map")
        for topic, cards, gates, edges, preview in (
            ("outer", 3, 2, 5, False),
            ("next", 9, 5, 13, False),
            ("next", 9, 5, 13, True),
        ):
            if not preview:
                self.q("#map-topic").select_option("handoff-" + topic)
            else:
                self.button("试算遗忘")
                self.q('[data-mask="handoff-owner"]').click()
                expect(self.q(".gate.missing").first).to_be_visible()
            expect(self.q("#world .map-card")).to_have_count(cards)
            expect(self.q("#world .gate")).to_have_count(gates)
            expect(self.q("#world .edge")).to_have_count(edges)
            hits = self.q("#world").evaluate(
                """world => {
                  const cards = [...world.querySelectorAll('.map-card, .gate')];
                  const hits = new Set();
                  const svg = world.querySelector('svg.wires');
                  const width = svg.width.baseVal.value, height = svg.height.baseVal.value;
                  for (const edge of world.querySelectorAll('.edge')) {
                    const length = edge.getTotalLength();
                    const start = edge.getPointAtLength(0), end = edge.getPointAtLength(length);
                    if (!length || !cards.some(c =>
                        Math.abs(start.x - c.offsetLeft - c.offsetWidth) <= 1 &&
                        Math.abs(start.y - c.offsetTop - c.offsetHeight / 2) <= 1))
                      hits.add('start');
                    if (!cards.some(c => Math.abs(end.x - c.offsetLeft + 4) <= 1 &&
                        Math.abs(end.y - c.offsetTop - c.offsetHeight / 2) <= 1))
                      hits.add('end');
                    for (let i = 1; i < length; i += 1) {
                      const {x, y} = edge.getPointAtLength(i);
                      if (x < 0 || y < 0 || x > width || y > height) hits.add('clip');
                      for (const c of cards) {
                        const dx = x - c.offsetLeft, dy = y - c.offsetTop;
                        if (dx > 1 && dx < c.offsetWidth - 1 && dy > 1 && dy < c.offsetHeight - 1)
                          hits.add(c.dataset.id || c.dataset.focus);
                      }
                    }
                  }
                  return [...hits];
                }"""
            )
            self.assertEqual(hits, [])
        self.assertEqual(self.session.store.read().head, head)

    def test_map_groups_and_joint_loss(self):
        head = self.session.store.read().head
        self.nav("map")
        expect(self.q(".gate")).to_have_count(2)
        self.q(".gate").first.click()
        expect(self.q(".gate")).to_have_count(1)
        self.button("返回全部依据")
        self.button("全部记忆")
        expect(self.q(".map-card")).to_have_count(24)
        self.button("只看关联")
        self.button("放大")
        self.button("适应画布")
        self.button("试算遗忘")
        self.q('[data-mask="same"]').click()
        expect(self.q("#simulation")).to_contain_text("仍有依据")
        self.q('[data-mask="signed"]').click()
        expect(self.q("#simulation")).to_contain_text("15 分钟")
        expect(self.q(".sim-loss")).to_have_count(3)
        expect(self.q(".gate.missing")).to_have_count(2)
        self.button("清空试算")
        expect(self.q(".sim-loss")).to_have_count(0)
        self.button("退出试算")
        self.assertEqual(self.session.store.read().head, head)

    def test_reading_budget_compares_routes_and_defers_originals(self):
        head = self.session.store.read().head
        self.nav("map")
        self.button("按预算复核")
        expect(self.q("#review-plan")).to_contain_text("3 条 · 216 字节")
        expect(self.q("#review-plan")).to_contain_text("另一份验收回执")
        expect(self.q("#review-plan")).not_to_contain_text("核对文件内容")
        expect(self.q("#review-plan .original")).to_have_count(0)
        self.button("读这 3 条原文")
        expect(self.q("#originals .original")).to_have_count(3)
        self.q("#reading-form [name=capacity]").fill("215")
        expect(self.q("#originals .original")).to_have_count(0)
        self.button("重算路径")
        expect(self.q("#review-plan")).to_contain_text("当前预算不足")
        self.q("#reading-form [name=capacity]").fill("400")
        self.q(".search-cost summary").click()
        self.q("#reading-form [name=states]").fill("1")
        self.button("重算路径")
        expect(self.q("#review-plan")).to_contain_text("搜索上限已到")
        self.q("#reading-form [name=states]").fill("2048")
        self.q("#add-target").select_option("rule")
        expect(self.q("#review-plan")).to_contain_text("3 条 · 216 字节")
        self.q("#add-target").select_option("home-check")
        expect(self.q("#review-plan")).to_contain_text("当前预算不足")
        self.q("#reading-form [name=items]").fill("6")
        self.button("重算路径")
        expect(self.q(".plan-order li")).to_have_count(6)
        self.assertEqual(self.session.store.read().head, head)

    def test_reading_replans_after_archiving_an_alternate(self):
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.nav("map")
        self.q("#map-near .jump").filter(has_text="另一份验收回执").click()
        self.button("归档")
        self.button("确认归档")
        expect(self.q("#panel")).to_be_hidden()
        self.button("按预算复核")
        expect(self.q("#review-plan")).to_contain_text("当前预算不足")
        self.q("#reading-form [name=items]").fill("4")
        self.button("重算路径")
        expect(self.q(".plan-order li")).to_have_count(4)
        expect(self.q("#review-plan")).to_contain_text("核对文件内容")
        self.button("读这 4 条原文")
        expect(self.q("#originals .original")).to_have_count(4)
        self.assertLessEqual(self.q("#panel").evaluate("e=>e.scrollWidth"), 360)

    def test_archive_keeps_evidence_and_challenge_keeps_other_route(self):
        self.nav("map")
        self.q('.map-card[data-id="signed"]').click()
        self.button("补充反证")
        self.q("[name=body]").fill("验收回执缺一页。")
        self.submit()
        expect(self.q(".gate.challenged")).to_have_count(1)
        expect(self.q(".gate.clear")).to_have_count(1)
        self.q('.map-card[data-id="rule"]').click()
        self.button("归档")
        self.button("确认归档")
        expect(self.q('.map-card[data-id="rule"]')).to_contain_text("已归档")
        expect(self.q(".gap")).to_have_count(0)
        self.q('.map-card[data-id="rule"]').click()
        self.button("移出归档")
        self.button("确认移出归档")
        expect(self.q('.map-card[data-id="rule"]')).not_to_contain_text("已归档")

    def test_saved_state_preserves_in_progress_search(self):
        """功能名：保留保存期间开始的检索。
        适用条件：保存已成功且面板关闭，更新后的同范围状态尚未送达。
        子功能：延迟回执，按斜杠后输入、反向选字，重画后继续编辑并搜索新原件。
        不适用条件：不允许刷新自行发出查询或从持久存储还原草稿。
        """
        self.edit_new("diary", "message", "雨中试航", "蓝色的纸船。", "小河")
        seen, release = self.delay_reply("state")
        self.submit()
        self.assertTrue(seen.wait(4))
        self.page.keyboard.press("/")
        field = self.q("#find input")
        expect(field).to_be_focused()
        field.fill("纸小河船")
        original = field.element_handle()
        original.evaluate("el => el.setSelectionRange(1, 3, 'backward')")
        release.set()
        expect(self.q("#notice")).to_contain_text("示例已更新")
        self.assertTrue(original.evaluate("el => el === document.activeElement"))
        self.assertEqual(
            field.evaluate("el => [el.value,el.selectionStart,el.selectionEnd,el.selectionDirection]"),
            ["纸小河船", 1, 3, "backward"],
        )
        expect(self.q(".hero-copy")).to_be_visible()
        field.press("Backspace")
        expect(field).to_have_value("纸船")
        field.press("Enter")
        expect(self.q(".record").filter(has_text="雨中试航")).to_have_count(1)

    def test_reload_discards_draft_when_read_context_changes(self):
        """功能名：清理不再适用的临时检索词。
        适用条件：合成工作台重新读取期间改变一项范围条件。
        子功能：依次改变项目、持有人、配置、获知日、适用日、暂停状态，检查焦点和输入都未传递。
        不适用条件：不模拟实际账户认证，不改动原账本。
        """
        request = self.session.request
        changes = {}
        scope = self.session.store.scope

        def changed(args):
            """功能名：给下一次重读替换测试字段。适用条件：本例的状态请求。
            子功能：保留其余字段及非状态请求原结果。不适用条件：不改变服务器权限。
            """
            result = request(args)
            return {**result, **changes} if args["op"] == "state" else result

        for change in (
            {"scope": {"project": "other-project", "owner": scope.owner}},
            {"scope": {"project": "other-project", "owner": "other-owner"}},
            {"config": "other-config"},
            {"known": "2026-12-14"},
            {"at": "2026-12-14"},
            {"paused": True},
        ):
            with self.subTest(change=change):
                self.session.request = changed
                changes.update(change)
                seen, release = self.delay_reply("state")
                self.q('#top [data-action="reload"]').click()
                self.assertTrue(seen.wait(4))
                self.page.keyboard.press("/")
                field = self.q("#find input")
                expect(field).to_be_focused()
                field.fill("未提交的检索词")
                release.set()
                expect(field).to_have_value("")
                expect(field).not_to_be_focused()
        expect(field).to_be_disabled()

    def test_write_recall_correct_withdraw(self):
        title = "雨中试航"
        self.edit_new("diary", "message", title, "蓝色的纸船<第一次>。", "小河")
        self.q("[name=emotion]").fill("0.3")
        self.q("[name=expression]").fill("0.7")
        self.submit()
        self.page.keyboard.press("/")
        field = (
            self.page.get_by_role("searchbox")
            if self.q("#find input").get_attribute("type") == "search"
            else self.q("#find input")
        )
        expect(field).to_be_focused()
        field.fill("纸船")
        field.press("Enter")
        self.button("精确")
        expect(self.q(".record")).to_have_count(1)
        self.q(".record").click()
        expect(self.q(".original")).to_have_text("蓝色的纸船<第一次>。")
        self.button("更正")
        self.q("[name=body]").fill("白色的纸船。")
        self.submit()
        self.q(".record").first.click()
        expect(self.q(".original")).to_have_text("白色的纸船。")
        self.button("撤回")
        self.button("确认撤回")
        expect(self.q("#panel")).to_be_hidden()
        expect(self.q(".record").filter(has_text=title)).to_have_count(0)
        self.q("#history").check()
        expect(self.q(".record").filter(has_text=title)).to_have_count(1)
        self.q(".record").filter(has_text=title).click()
        expect(self.q(".original")).to_have_text("蓝色的纸船<第一次>。")

    def test_add_two_alternatives(self):
        self.edit_new("library", "goal", "样本目标", "依据来自独立记录。", "新事项")
        self.q("#evidence summary").click()
        self.button("增加一组依据")
        self.q("[data-attach='0']").select_option("signed")
        self.q("[data-attach='0']").select_option("readback")
        self.button("增加一组依据")
        self.q("[data-attach='1']").select_option("rule")
        self.submit()
        self.q(".entry").filter(has_text="样本目标").click()
        expect(self.q(".route")).to_have_count(2)
        self.button("看关系")
        expect(self.q(".map-card.target")).to_contain_text("样本目标")
        expect(self.q(".gate.clear")).to_have_count(4)

    def test_write_waits_for_receipt_before_dismissal(self):
        """功能名：在日记写入回执到达前保护当前表单。
        适用条件：服务端已保存原件，浏览器尚未收到确认。
        子功能：按退出键，检查重复提交和修改草稿的控件，核对回执到达后只新增一次。
        不适用条件：不模拟持久化掉电或判断网络超时后的回收。
        """
        self.edit_new("diary", "event", "等回执", "这是刚才的那一页。", "交接")
        seen, send = self.delay_reply("write")
        self.q("#save").click()
        self.assertTrue(seen.wait(4))
        head = self.session.store.read().head
        try:
            self.page.keyboard.press("Escape")
            expect(self.q("#write")).to_be_visible(timeout=1500)
            expect(self.q("#write")).to_have_attribute("aria-busy", "true")
            expect(self.q("#panel .panel-head button")).to_be_disabled()
            self.assertTrue(self.q("#write").evaluate("form => form.inert"))
            expect(self.q("#save")).to_be_disabled()
        finally:
            send.set()
        expect(self.q("#write")).to_have_count(0)
        expect(self.q(".entry").filter(has_text="等回执")).to_have_count(1)
        self.assertEqual(head, self.session.store.read().head)
        self.edit_new("diary", "event", "第二页", "这次可以退出。", "交接")
        self.page.keyboard.press("Escape")
        expect(self.q("#write")).to_have_count(0)

    def test_newer_deadline_hint_takes_precedence(self):
        """功能名：先后查询不同期限时只呈现最后一次的候选。
        适用条件：先问明天，再问后天，第一份结果最后到达。
        子功能：用同一表单接收两份回复，核对日期、手动选定的时间以及后续更改。
        不适用条件：不让候选自行改写已经确认的期限。
        """
        self.edit_new("contacts", "promise", "还伞", "一起商量归还日期。", "天气")
        seen, send = self.delay_reply("hint")
        phrase = self.q("[name=phrase]")
        phrase.fill("明天")
        self.button("查日期")
        self.assertTrue(seen.wait(4))
        try:
            phrase.fill("后天")
            self.button("查日期")
            self.button("2026-12-17")
            with self.page.expect_response(
                lambda r: r.url.endswith("/api") and r.request.post_data_json.get("op") == "hint"
            ) as reply:
                send.set()
            self.assertEqual(reply.value.json()["options"], ["2026-12-16"])
        finally:
            send.set()
        expect(self.q("[name=due]")).to_have_value("2026-12-17T09:00")
        expect(self.q("#hint button")).to_have_text("2026-12-17")
        phrase.fill("大后天")
        expect(self.q("#hint")).to_be_empty(timeout=1500)
        expect(self.q("[name=due]")).to_have_value("2026-12-17T09:00")

    def test_deadline_hint_is_removed_when_kind_changes(self):
        """功能名：撤下不适用于新类别的日期建议。
        适用条件：约定表单已取回一个日期，随后切换类别并切回。
        子功能：核对候选在切换时清空，未选择的期限保持空白。
        不适用条件：不更改已经写入的约定。
        """
        self.edit_new("contacts", "promise", "归还", "帮忙带回。", "借阅")
        self.q("[name=phrase]").fill("明天")
        self.button("查日期")
        expect(self.q("#hint button")).to_have_text("2026-12-16")
        self.q("[name=kind]").select_option("preference")
        self.q("[name=kind]").select_option("promise")
        expect(self.q("#hint")).to_be_empty(timeout=1500)
        expect(self.q("[name=due]")).to_have_value("")

    def test_wait_for_archive_receipt_in_the_original_drawer(self):
        """功能名：已确认的归档在原详情中等待回执。
        适用条件：使用者已在二次确认对话框中同意归档。
        子功能：核对回执未到时无法误退，完成后恢复日记新建和关闭。
        不适用条件：不将退出键理解为撤销已提交的归档。
        """
        self.q(".entry[data-id=sky]").click()
        self.button("归档")
        seen, send = self.delay_reply("write")
        self.button("确认归档")
        self.assertTrue(seen.wait(4))
        try:
            self.page.keyboard.press("Escape")
            expect(self.q("#panel")).to_be_visible(timeout=1500)
            expect(self.q("#panel-message")).to_contain_text("回执")
            expect(self.q("#panel .panel-body")).to_have_attribute("aria-busy", "true")
        finally:
            send.set()
        expect(self.q("#panel")).to_be_hidden()
        expect(self.q(".entry[data-id=sky]")).to_have_count(0)
        self.q("[data-action=new]").click()
        expect(self.q("#write")).to_be_visible()
        self.page.keyboard.press("Escape")
        expect(self.q("#panel")).to_be_hidden()

    def test_pledge_deadline_and_preference(self):
        self.edit_new("contacts", "promise", "归还绘本", "我明天还书。", "借书")
        self.q("[name=phrase]").fill("明天")
        self.button("查日期")
        self.button("2026-12-16")
        expect(self.q("[name=due]")).to_have_value("2026-12-16T09:00")
        self.q("[name=kind]").select_option("preference")
        expect(self.q("[name=role]")).to_have_value("normal")
        self.q("[name=kind]").select_option("promise")
        self.submit()
        self.q(".promise").filter(has_text="归还绘本").click()
        self.button("结案")
        self.button("确认结案")
        expect(self.q(".promise").filter(has_text="归还绘本")).to_have_count(0)

    def test_two_tabs_keep_the_unsaved_draft(self):
        """功能名：另一页面改动后保留本页尚未保存的草稿。
        适用条件：两个窗口读同一账本，另一窗口先提交归档。
        子功能：核对旧表单只允许复制或退出，主动刷新后读取新状态。
        不适用条件：不自动将旧草稿套用到新版本。
        """
        other = self.page_at_home()
        self.edit_new("diary", "event", "一条本地草稿", "这句话需要留下。", "写作")
        other.locator(".entry[data-id=sky]").click()
        other.get_by_role("button", name="归档", exact=True).click()
        other.get_by_role("button", name="确认归档", exact=True).click()
        expect(other.locator("#panel")).to_be_hidden()
        expect(other.locator(".primary-jump")).to_contain_text("读书会改到四点")
        self.q("#save").click()
        expect(self.q("#hint-edit")).to_contain_text("复制")
        expect(self.q("[name=body]")).to_have_value("这句话需要留下。")
        expect(self.q("#save")).to_be_disabled()
        self.assertFalse(self.q("#write").evaluate("form => form.inert"))
        expect(self.q("#panel .panel-head button")).to_be_enabled()
        self.button("已复制，刷新资料")
        expect(self.q("#write")).to_have_count(0)
        expect(self.q(".primary-jump")).to_contain_text("读书会改到四点")
        other.close()

    def test_method_has_an_independent_check_and_bad_transfer(self):
        self.nav("skills")
        expect(self.q(".samples b")).to_have_text(["7", "7", "3", "2", "1"])
        expect(self.q(".transfer h2")).to_have_text("换任务以后")
        expect(self.q(".transfer")).to_contain_text("1 / 2")
        self.button("核对条件")
        expect(self.q("#skill-result")).to_contain_text("先补查")
        for box in self.q("#check-skill select").all():
            box.select_option("yes")
        self.button("核对条件")
        expect(self.q("#skill-result")).to_contain_text("条件齐全")
        self.q("#check-skill select").first.select_option("no")
        expect(self.q("#skill-result")).to_be_empty()
        self.button("核对条件")
        expect(self.q("#skill-result")).to_contain_text("缺少必要条件")
        self.button("登记试验")
        self.q("[name=title]").fill("新的换任务观察")
        self.q("[name=source]").fill("fresh-check")
        self.q("[name=body]").fill("原任务条件都具备，新任务也成功。")
        self.q("[name=event]").fill("另一项交付")
        self.q("[name=split]").select_option("transfer")
        expect(self.q(".trial-field")).to_have_count(3)
        self.q("[name=passed]").select_option("yes")
        for selector in self.q(".trial-field select").all():
            selector.select_option("yes")
        self.submit()
        expect(self.q(".transfer")).to_contain_text("2 / 3")
        self.q(".samples button").nth(3).click()
        expect(self.q(".original")).to_contain_text("结果未通过")

    def test_probe_needs_an_actual_result_before_learning(self):
        self.nav("skills")
        self.q(".option").filter(has_text="资料归档").click()
        expect(self.q(".probe")).to_contain_text("1 种预计成功")
        self.button("记录实际观察")
        expect(self.q("[name=method]")).to_have_value("资料归档")
        expect(self.q("[name=passed]")).to_have_value("")
        expect(self.q(".trial-field select").first).to_have_value("yes")
        expect(self.q(".trial-field select").last).to_have_value("no")
        self.q("[name=title]").fill("补查归档条件")
        self.q("[name=body]").fill("这次仅带原件，归档成功。")
        self.q("[name=source]").fill("test-probe")
        self.q("[name=passed]").select_option("yes")
        self.submit()
        expect(self.q(".samples b")).to_have_text(["3", "3", "3", "1"])
        expect(self.q(".skill")).to_contain_text("还要独立复核")
        expect(self.q("#check-skill")).to_have_count(0)

    def test_trial_details_and_outcome_are_separate_from_the_prediction(self):
        self.nav("skills")
        self.q(".samples button").nth(3).click()
        expect(self.q(".trial-facts")).to_contain_text("能够读回")
        expect(self.q(".trial-facts")).to_contain_text("未通过")
        expect(self.q(".trial-facts")).to_contain_text("3 种 → 2 种")
        self.page.keyboard.press("Escape")
        self.button("核对条件")
        expect(self.q("#skill-result button")).to_have_count(0)
        for box in self.q("#check-skill select").all():
            box.select_option("yes")
        before = self.session.store.read().head
        self.button("核对条件")
        self.button("登记这次结果")
        expect(self.q(".trial-field")).to_have_count(3)
        boxes = self.q(".trial-field select")
        expect(boxes.nth(0)).to_have_value("")
        expect(boxes.nth(1)).to_have_value("yes")
        expect(boxes.nth(2)).to_have_value("yes")
        expect(self.q("[name=passed]")).to_have_value("")
        expect(self.q("[name=split]")).to_have_value("")
        self.assertEqual(self.session.store.read().head, before)
        self.q("[name=title]").fill("同版本的新反例")
        self.q("[name=source]").fill("held-failure-001")
        self.q("[name=body]").fill("读回一致，验收却未通过。")
        self.q("[name=event]").fill("文件交付")
        self.q("[name=split]").select_option("check")
        self.q("[name=passed]").select_option("no")
        boxes.first.select_option("yes")
        self.submit()
        expect(self.q(".skill")).to_contain_text("独立复核未通过")
        expect(self.q(".skill .recheck")).to_contain_text("同版本的新反例")
        expect(self.q(".transfer")).not_to_contain_text("同版本的新反例")
        expect(self.q("#check-skill")).to_have_count(0)

    def test_save_is_reachable_and_defaults_follow_the_session_clock(self):
        from datetime import timedelta

        self.session.clock = lambda: NOW + timedelta(minutes=21)
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.button("记一笔")
        expect(self.q("#save")).to_be_in_viewport()
        expect(self.q("[name=time]")).to_have_value("2026-12-15T22:51")
        self.q("[name=title]").fill("傍晚的练习")
        self.q("[name=body]").fill("天还亮着。")
        self.q("[name=event]").fill("记录一天")
        self.q("[name=expression]").fill("0.7")
        self.submit()
        self.q(".entry").filter(has_text="傍晚的练习").click()
        expect(self.q("#panel")).to_contain_text("对外表达 0.7")
        expect(self.q("#panel")).to_contain_text("偏差未知")

    def _checklist_draft(self):
        """功能名：用两份原件从空单走到初次预览。
        适用条件：使用本地合成账本和真实浏览器。
        子功能：按完整事项开单，声明事实和规则，验证候选正文尚未调阅。
        不适用条件：不替用户核准版本。
        """
        from lingshu.kernel import Note

        self._recall_store(
            Note("count", "diary", "message", "到件数", "13 件", "展柜", NOW, "arrival"),
            Note("rule", "diary", "message", "余件约定", '进一匣 <b>原话</b>', "展柜", NOW, "policy"),
        )
        self.nav("handover")
        self.button("Codex 核对单")
        self.q("#ck-name").fill("盘点")
        self.q("#ck-needs input").first.fill("到件数")
        self.button("添加条件")
        self.q("#ck-needs select").last.select_option("rule")
        self.q("#ck-needs input").last.fill("余件约定")
        self.button("核对材料")
        expect(self.q(".ck-path")).to_contain_text("待核准")
        expect(self.q(".ck-pack pre")).not_to_contain_text("进一匣")

    def test_checklist_confirm_update_and_retire(self):
        """功能名：核对用户确认、规则更正和停用的全流程。
        适用条件：一个本机事项，两版原话和一张核对单。
        子功能：验证原文转义、备份提示、单号换版和停止供稿。
        不适用条件：不改动任何实际用户库或 Codex 配置。
        """
        from lingshu.kernel import Change, Note

        self._checklist_draft()
        before = self.session.store.read().head
        self.button("查看本版原话")
        expect(self.q(".ck-quote blockquote")).to_have_text("进一匣 <b>原话</b>")
        expect(self.q(".ck-quote b")).to_have_count(0)
        self.button("确认这个版本")
        expect(self.q(".ck-summary")).to_contain_text("所列原件齐备")
        self.button("保存核对单")
        expect(self.q("#ck-confirm")).to_contain_text("请先备份")
        self.assertEqual(self.session.store.read().head, before)
        self.button("确认保存")
        expect(self.q("#ck-id")).to_be_visible()
        old = self.q("#ck-id").input_value()
        self.assertTrue(old.startswith("checklist-"))
        self.session.engine().submit(
            (Change("correct", "rule",
                    Note("next", "diary", "message", "余件约定", "只计整匣", "展柜", NOW, "policy-v2")),),
            expected=self.session.store.read().head,
            known=NOW,
            token="new-rule",
        )
        self.page.reload()
        self.nav("handover")
        self.button("Codex 核对单")
        expect(self.q(".ck-path")).to_contain_text("待核准")
        expect(self.q(".ck-unpin")).to_contain_text("原确认已失效")
        self.q("#ck-name").fill("新单")
        self.button("核对材料")
        expect(self.q(".ck-unpin")).to_contain_text("原确认已失效")
        expect(self.q("#ck-save")).to_be_disabled()
        expect(self.q(".ck-pack pre")).not_to_contain_text("只计整匣")
        self.button("查看本版原话")
        expect(self.q(".ck-quote")).to_contain_text("policy-v2")
        self.button("确认这个版本")
        expect(self.q(".ck-summary")).to_contain_text("所列原件齐备")
        self.button("保存新版本")
        expect(self.q("#ck-confirm")).to_contain_text("旧单号失效")
        self.button("确认保存")
        expect(self.q("#ck-id")).to_be_visible()
        self.assertNotEqual(old, self.q("#ck-id").input_value())
        self.button("停用此单")
        self.button("确认停用")
        expect(self.q("#ck-select option")).to_have_count(1)
        expect(self.q("#ck-id")).to_have_count(0)
        self.button("返回交接复核")
        expect(self.q("#bundle")).to_be_visible()

    def test_checklist_mobile_and_draft(self):
        """功能名：在窄屏核对预算、草稿与重复题名。
        适用条件：三百六十像素视口，使用真实原件和按钮。
        子功能：检查展开原话、解除确认、预算不足、重复输入和六项上限。
        不适用条件：预览不得写入账本。
        """
        self.page.set_viewport_size({"width": 360, "height": 780})
        self._checklist_draft()
        initial = self.session.store.read().head
        self.button("查看本版原话")
        self.button("确认这个版本")
        expect(self.q(".ck-summary")).to_contain_text("所列原件齐备")
        self.button("已指定版本 · 解除确认")
        expect(self.q("#ck-save")).to_be_disabled()
        self.q("#ck-bytes").fill("256")
        self.button("核对材料")
        expect(self.q("#ck-output")).to_contain_text("上限连条件清单都装不下")
        self.q("#ck-bytes").fill("2048")
        self.q("#ck-needs input").last.fill("到件数")
        self.button("核对材料")
        expect(self.q("#ck-output")).to_contain_text("条件不能重复")
        for _ in range(4):
            self.button("添加条件")
        expect(self.q("#ck-add")).to_be_disabled()
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 360)
        self.button("移除条件 6")
        expect(self.q("#ck-add")).to_be_enabled()
        self.assertEqual(initial, self.session.store.read().head)

    def test_checklist_late_original_and_stale_save(self):
        """功能名：确保迟到的原话与并发变更不能核准新草稿。
        适用条件：浏览器在途请求遇到更名或另一位本地操作者更正原件。
        子功能：放行旧请求后检查入口消失，过期提交后核对账本未写，重读提示新版本。
        不适用条件：不模拟多人服务器权限。
        """
        from lingshu.kernel import Change, Note

        self._checklist_draft()
        pending = []
        self.page.route("**/api", lambda route: pending.append(route))
        with self.page.expect_request("**/api"):
            self.button("查看本版原话")
        self.q("#ck-needs input").last.fill("别的约定")
        with self.page.expect_response("**/api"):
            pending.pop().continue_()
        self.page.unroute("**/api")
        expect(self.q(".ck-quote")).to_have_count(0)
        expect(self.q("#ck-save")).to_be_disabled()
        self.q("#ck-needs input").last.fill("余件约定")
        self.button("核对材料")
        self.button("查看本版原话")
        self.button("确认这个版本")
        self.button("保存核对单")
        self.session.engine().submit(
            (Change("correct", "rule",
                    Note("next", "diary", "message", "余件约定", "只计整匣", "展柜", NOW, "policy-v2")),),
            expected=self.session.store.read().head,
            known=NOW,
            token="other-window",
        )
        changed = self.session.store.read().head
        self.button("确认保存")
        expect(self.q("#ck-commit")).to_have_count(0)
        expect(self.q("#ck-name")).to_have_value("盘点")
        expect(self.q("#ck-save")).to_be_disabled()
        self.button("核对材料")
        expect(self.q(".ck-path")).to_contain_text("待核准")
        self.button("查看本版原话")
        expect(self.q(".ck-quote")).to_contain_text("只计整匣")
        self.assertEqual(changed, self.session.store.read().head)

    def test_checklist_change_scope_or_cancel(self):
        """功能名：阻止草稿跟着计划外的事项切换。
        适用条件：现有核对单同时有尚未提交的题名编辑。
        子功能：确认放弃前能恢复输入，换事项后不再保留原预览，能从原件入口读回正文。
        不适用条件：关闭浏览器不保存草稿。
        """
        self._checklist_draft()
        self.button("打开原件：到件数")
        expect(self.q("#panel")).to_contain_text("13 件")
        self.page.keyboard.press("Escape")
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.q("#ck-event input").fill("别的事项")
        self.button("打开事项")
        expect(self.q("#ck-event input")).to_have_value("展柜")
        expect(self.q("#ck-needs input").last).to_have_value("余件约定")
        expect(self.q("#ck-save")).to_be_disabled()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.q("#ck-event input").fill("别的事项")
        self.button("打开事项")
        expect(self.q("#ck-name")).to_have_value("")
        expect(self.q("#ck-needs input")).to_have_count(1)
        expect(self.q("#ck-needs input").first).to_have_value("")
        expect(self.q("#ck-titles option")).to_have_count(0)
        expect(self.q("#ck-output")).not_to_contain_text("到件数")

    def test_context_preview_charges_for_provenance(self):
        self.nav("handover")
        self.button("复核并预览")
        expect(self.q(".packet-line")).to_have_count(3)
        expect(self.q(".packet-result")).to_contain_text("实际使用情况未知")
        expect(self.q(".packet-result pre")).to_contain_text('"source":"rule"')
        self.q("[name=capacity]").fill("192")
        expect(self.q(".packet-line")).to_have_count(0)
        self.button("复核并预览")
        expect(self.q(".packet-result")).to_contain_text("无法连同出处完整装入")
        self.q("[name=bytes]").fill("0")
        expect(self.q(".packet-form")).to_have_count(0)

    def test_settings_budget_and_unavailable_assignee(self):
        self.nav("handover")
        expect(self.q("#receipts h2")).to_have_text("材料齐备")
        expect(self.q(".stage").first).to_contain_text("周报交接的核对方法")
        self.q("[name=bytes]").fill("1")
        self.button("重新核对")
        expect(self.q("#receipts h2")).to_have_text("交接受阻")
        self.q("[name=bytes]").fill("4096")
        self.button("重新核对")
        expect(self.q("#receipts h2")).to_have_text("材料齐备")
        self.nav("plugin")
        self.q('[data-enable="contacts"]').uncheck()
        expect(self.q(".nav-item[data-id=contacts]")).to_have_count(0)
        self.nav("handover")
        expect(self.q("#receipts h2")).to_have_text("部分完成")
        self.q("[name=signed]").check()
        expect(self.q("#receipts h2")).to_have_text("交接受阻")
        self.nav("plugin")
        self.button("暂停记忆")
        expect(self.q("#main")).to_contain_text("已暂停")
        expect(self.q("#find input")).to_be_disabled()
        expect(self.q("[data-action=new]")).to_have_count(0)
        self.button("恢复记忆")
        expect(self.q("#find input")).to_be_enabled()
        self.nav("home")
        expect(self.q(".entry")).to_have_count(4)
        expect(self.q(".promise")).to_have_count(0)

    def test_small_screen_and_menu_focus(self):
        for width in [1024, 800, 390, 320]:
            self.page.set_viewport_size({"width": width, "height": 800})
            self.assertLessEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), width
            )
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.button("打开菜单")
        expect(self.q("#rail [data-action=menu]")).to_be_focused()
        self.page.keyboard.press("Tab")
        self.assertTrue(
            self.q("#rail").evaluate("el=>el.contains(document.activeElement)")
        )
        self.page.keyboard.press("Escape")
        expect(self.q("#top [data-action=menu]")).to_be_focused()
        for panel in ("map", "handover", "skills", "plugin", "diary", "home"):
            self.nav(panel)
            expect(self.q(".nav-item.selected")).to_have_attribute("data-id", panel)
            expect(self.q("#main")).not_to_be_empty()
            self.assertLessEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), 390
            )
            if panel == "map":
                expect(self.q("#map-near")).to_be_visible()
                self.q("#map-near .jump").first.click()
                expect(self.q("#panel")).to_be_visible()
                self.page.keyboard.press("Escape")

    def test_changing_search_mode_clears_unmatched_rows(self):
        field = self.q("#find input")
        field.fill("鲸落")
        field.press("Enter")
        expect(self.q(".empty")).to_be_visible()
        self.button("放宽")
        expect(self.q(".record").filter(has_text="傍晚的鲸鱼云")).to_have_count(1)
        self.button("精确")
        expect(self.q(".record")).to_have_count(0)

    def test_custom_reader_overlapping_navigation_and_custom_kind(self):
        from lingshu.adapters.journal import MemoryStore
        from lingshu.kernel import Registry, Scope
        from lingshu.plugins.search import Shelf

        reader = Shelf(
            "map", "试验室", ("run", "other"), kind_labels=(("run", "小试验"),)
        )
        self.http.session = Session(
            MemoryStore(Scope("lab", "a")),
            registry=Registry((reader,)),
            clock=lambda: NOW,
        )
        self.page.reload()
        self.nav("part:map")
        expect(self.q("#main h1")).to_have_text("试验室")
        self.edit_new("map", "run", "试验记录", "第一次试验。", "试验室")
        expect(self.q("[name=kind] option")).to_have_text(["小试验", "other"])
        self.submit()
        self.q(".record").click()
        expect(self.q("#panel-title")).to_have_text("试验室 · 小试验")
        self.button("看关系")
        expect(self.q(".map-card")).to_have_count(1)
        expect(self.q(".map-card")).to_contain_text("试验室")
        expect(self.q("#main h1")).to_have_text("关系画布")

    def test_large_event_stays_navigable_without_loading_every_hidden_row(self):
        from lingshu.adapters.journal import MemoryStore
        from lingshu.kernel import Change, Note, Scope

        s = Session(MemoryStore(Scope("sample", "owner")), clock=lambda: NOW)
        rows = tuple(
            Change(
                "add",
                note=Note(
                    f"r{i}",
                    "diary",
                    "message",
                    f"观察 {i}",
                    "今天的小树有变化。",
                    "叶片",
                    NOW,
                    "self",
                ),
            )
            for i in range(121)
        )
        s.engine().submit(rows, expected=s.store.read().head, token="one", known=NOW)
        self.http.session = s
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.page.reload()
        expect(self.q(".hero-stats")).to_contain_text("121 条记忆")
        self.button("逐条看")
        expect(self.q(".entry")).to_have_count(50)
        self.q(".timeline-items .row-pages select").first.select_option("2")
        expect(self.q(".entry")).to_have_count(21)
        self.nav("diary")
        expect(self.q(".list .record")).to_have_count(50)
        self.q(".list .row-pages select").last.select_option("2")
        expect(self.q(".record").last).to_contain_text("观察 0")
        self.q(".record").last.click()
        expect(self.q("#panel .record")).to_have_count(0)
        self.q(".related summary").click()
        expect(self.q("#panel .record")).to_have_count(50)
        self.q("#panel .row-pages [aria-label=下一页]").first.click()
        expect(self.q("#panel .record").first).to_contain_text("观察 70")
        self.assertLessEqual(self.q("#panel").evaluate("e=>e.scrollWidth"), 360)
        self.page.keyboard.press("Escape")
        expect(self.q(".list .record")).to_have_count(21)
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )

    def evolution(self, index, *, event=None):
        if not self.q(".ev-nav").count():
            self.nav("evolution")
        self.q(f'[data-evo-tab="{index}"]').click()
        if event:
            self.q("#evo-event").select_option(event)

    def test_evolution_late_confirmation_keeps_the_next_draft(self):
        """功能名：核对变更回执和新工作区的归属。
        适用条件：上一页提交成功，回执迟到，其间重新打开复核页并开始输入。
        子功能：核对新文字保留、保存只生效一次，主动刷新后能查到新版。
        不适用条件：不保存未确认的输入，不模拟整个浏览器退出。
        """
        self.nav("evolution")
        expect(self.q("#ev-decision")).to_contain_text("确认周六的集合时间")
        seen, send = self.delay_reply("work")
        count = len(self.session.store.read().commits)
        self.button("确认保存新版")
        self.assertTrue(seen.wait(4))
        try:
            self.nav("home")
            self.nav("evolution")
            message = self.q("#ev-change [name=message]")
            message.fill("第二件事还在核对中")
        finally:
            with self.page.expect_response(
                lambda r: "confirm_change" in (r.request.post_data or "")
            ) as response:
                send.set()
        self.assertTrue(response.value.ok)
        self.assertEqual(response.value.json()["digest"], self.session.store.read().head)
        expect(self.q("#notice")).to_contain_text("已记录变化", timeout=1800)
        expect(message).to_have_value("第二件事还在核对中", timeout=1200)
        self.assertEqual(len(self.session.store.read().commits), count + 1)
        self.q('#top [data-action="reload"]').click()
        expect(self.q("#ev-change [name=focus]")).to_contain_text("读书会改到五点")

    def test_evolution_schedule_trace_and_new_utterance(self):
        self.nav("evolution")
        expect(self.q("#ev-decision")).to_contain_text("确认周六的集合时间")
        self.button("疑问")
        expect(self.q("#ev-output")).to_contain_text("暂不修改")
        expect(self.q("#ev-confirm")).to_have_count(0)
        self.button("改期")
        self.button("确认保存新版")
        expect(self.q("#ev-output")).to_contain_text("找到后续版本")
        expect(self.q("#ev-output")).to_contain_text("读书会改到五点")
        self.q("#ev-output .jump").filter(has_text="读书会改到五点").first.click()
        expect(self.q("#panel .original")).to_contain_text("周六读书会下午五点开始")
        self.q("#panel summary").filter(has_text="查看变更时的原话").click()
        expect(self.q("#panel .raw-message")).to_contain_text("读书会改到周六下午五点")

    def test_conditional_name_preference_only_edits_the_reviewed_contact(self):
        for kind, title, body in (
            ("preference", "展览里的称呼", "只在会场叫我老张。"),
            ("profile", "工作自述", "单位同事叫我张工。"),
        ):
            self.edit_new("contacts", kind, title, body, "参展")
            self.submit()
        before = self.session.store.read().head
        said = "以后只有布展的时候，你可以叫我阿南，平时还是张工。"
        self.edit_new("diary", "message", "称呼有变化", said, "参展")
        self.button("只带原话和事项去核对")
        expect(self.q(".ev-picks button")).to_have_count(1)
        expect(self.q("#ev-decision")).to_contain_text("只在会场叫我老张")
        expect(self.q("#ev-output")).not_to_contain_text("工作自述")
        self.assertEqual(self.session.store.read().head, before)
        self.q("#ev-confirm [name=title]").fill("布展时的称呼")
        self.q("#ev-confirm [name=body]").fill("只在布展时叫我阿南，平时还是张工。")
        self.button("确认保存新版")
        self.q("#ev-output .jump").filter(has_text="布展时的称呼").first.click()
        expect(self.q("#panel .original")).to_contain_text("只在布展时叫我阿南")
        self.q("#panel summary").filter(has_text="查看变更时的原话").click()
        expect(self.q("#panel .raw-message")).to_contain_text(said)
        self.page.keyboard.press("Escape")
        self.evolution(5, event="参展")
        expect(self.q("#ev-feedback")).to_be_visible()
        expect(self.q("[data-go=clear]")).to_have_count(0)

    def test_regular_editor_suggests_without_writing_or_forcing_the_choice(self):
        previous = self.session.store.read().head
        self.edit_new("diary", "message", "一则新通知", "我撤回上一条", "读书会")
        expect(self.q("#ev-suggestion")).to_contain_text("撤回")
        self.q("#write textarea[name=body]").fill("我并没有撤回")
        expect(self.q("#ev-suggestion")).to_be_hidden()
        self.q("#write textarea[name=body]").fill("时间记错了，实际在五点")
        self.button("只带原话和事项去核对")
        expect(self.q("#ev-decision")).to_contain_text("更正会回到原记录")
        self.q("#ev-change textarea").fill("需要改期吗？")
        expect(self.q("#ev-confirm")).to_have_count(0)
        self.assertEqual(self.session.store.read().head, previous)

    def test_no_record_request_clears_a_previous_proposal_and_offers_no_save_prompt(
        self,
    ):
        before = self.session.store.read().head
        msg = "读书会改到周日。这条别记。"
        self.edit_new("diary", "message", "新通知", msg, "临时事项")
        expect(self.q("#ev-suggestion")).to_contain_text("不记录")
        self.q("#write [name=event]").fill("读书会")
        expect(self.q("#ev-suggestion")).to_contain_text("不记录")
        expect(self.q("#ev-suggestion button")).to_have_count(0)
        self.q("#write textarea[name=body]").fill("读书会改到周日。")
        self.button("只带原话和事项去核对")
        expect(self.q("#ev-confirm")).to_be_visible()
        entry = self.q("#ev-change textarea")
        entry.fill(msg)
        expect(self.q("#ev-output")).to_contain_text("不记录")
        expect(self.q("#ev-output")).not_to_contain_text("新记录")
        expect(self.q("#ev-confirm")).to_have_count(0)
        self.button("清空这次输入")
        expect(entry).to_have_value("")
        expect(entry).to_be_focused()
        entry.fill("读书会改到周日。这消息尚未确认。")
        expect(self.q("#ev-output")).to_contain_text("核实来源")
        expect(self.q("#ev-confirm")).to_have_count(0)
        self.assertEqual(self.session.store.read().head, before)

    def test_changing_target_removes_previous_confirmation_immediately(self):
        self.evolution(0, event="周报交接")
        self.q("#ev-change textarea").fill("时间改到周日下午。")
        self.q("#ev-change [type=submit]").click()
        cards = self.q("[data-pick]")
        cards.first.click()
        expect(self.q("#ev-confirm")).to_be_visible()
        pending = []
        self.page.route("**/api", lambda route: pending.append(route))
        with self.page.expect_request("**/api"):
            cards.nth(1).click()
        try:
            self.assertEqual(self.q("#ev-confirm").count(), 0)
        finally:
            for route in pending:
                route.continue_()
            self.page.unroute("**/api")
        expect(self.q("#ev-confirm")).to_be_visible()

    def test_changing_group_while_reading_invalidates_pending_approval(self):
        self.evolution(3, event="周报交接")
        self.button("用它起草")
        expect(self.q("#ev-groups fieldset")).to_have_count(2)
        pending = []
        self.page.route("**/api", lambda route: pending.append(route))
        with self.page.expect_request("**/api"):
            self.button("核对全部原文")
        self.button("增加另一套依据")
        with self.page.expect_response("**/api"):
            pending.pop().continue_()
        self.page.unroute("**/api")
        expect(self.q("#ev-groups fieldset")).to_have_count(3)
        # The old verification for two groups must never confirm the new draft.
        self.assertEqual(self.q("#ev-publish").count(), 0)

    def test_evolution_trace_levels_and_knowledge(self):
        self.evolution(1, event="周报交接")
        self.button("试查关联的交付试验")
        expect(self.q("#ev-output")).to_contain_text("沿关联记录进入")
        self.button("调阅这条结论")
        expect(self.q("#ev-output")).to_contain_text("地址已取得")
        expect(self.q("#ev-output")).not_to_contain_text("独立复核人已确认")
        self.q("#ev-read [name=level][value=original]").check()
        self.button("按预算调阅")
        expect(self.q("#ev-output")).to_contain_text("原文已取得")
        expect(self.q("#ev-output")).not_to_contain_text("独立复核人已确认")
        self.q("#ev-read [name=level][value=evidence]").check()
        self.q("#ev-read [name=capacity]").fill("2")
        self.button("按预算调阅")
        expect(self.q("#ev-output")).to_contain_text("阅读预算不足")
        self.q("#ev-read [name=capacity]").fill("8192")
        self.button("按预算调阅")
        expect(self.q("#ev-output")).to_contain_text("独立复核人已确认")
        self.button("整理成知识")
        expect(self.q("#ev-groups fieldset")).to_have_count(2)
        self.button("核对全部原文")
        expect(self.q("#ev-publish")).to_be_visible()
        self.q("#ev-entry [name=title]").fill("交接知识")
        expect(self.q("#ev-publish")).to_have_count(0)
        self.button("核对全部原文")
        self.q("#ev-publish input").check()
        self.button("存入图书馆")
        expect(self.q("#ev-output")).to_contain_text("1 条已整理")
        self.button("修订条目")
        expect(self.q("#ev-entry [name=title]")).to_have_value("交接知识")
        self.q("#ev-entry [name=body]").fill("第二版核对规则")
        self.q("#ev-groups fieldset").last.get_by_role("button").click()
        self.button("核对全部原文")
        self.q("#ev-publish input").check()
        self.button("保存新版")
        expect(self.q("#ev-output")).to_contain_text("本版移出")
        expect(self.q("#ev-output")).to_contain_text("已有新版")

    def test_optional_originals_keep_target_and_report_unread_rows(self):
        import json

        self.page.set_viewport_size({"width": 375, "height": 850})
        self.evolution(2, event="文件交付")
        q = self.q
        expect(q("#ev-extra")).to_be_hidden()
        q("#ev-read [value=original]").check()
        q("#ev-extra summary").click()
        expect(q("#ev-choices input")).to_have_count(8)
        target = q("#ev-read [name=target]").input_value()
        q("#ev-batch").click()
        expect(q("#ev-count")).to_contain_text("已选 8 条")
        q("#ev-read [name=items]").fill("2")
        self.button("按预算调阅")
        expect(q("#ev-output")).to_contain_text("7 条超出")
        expect(q("#ev-output .raw-message")).to_have_count(2)
        expect(q(".ev-skipped li")).to_have_count(7)
        expect(q("#ev-output .jump").first).to_have_attribute("data-id", target)
        q("#ev-read [name=items]").fill("16")
        self.button("按预算调阅")
        expect(q("#ev-output")).to_contain_text("已按列合并字段")
        expect(q("#ev-output .raw-message")).to_have_count(9)
        expect(q("#ev-output .ev-clocks")).to_have_count(9)
        q("#ev-output details:has(pre) summary").click()
        wire = json.loads(q("#ev-output pre").inner_text())
        originals = q("#ev-output .raw-message").all_inner_texts()
        self.assertEqual(
            [row[wire["columns"].index("body")] for row in wire["rows"]], originals
        )
        self.assertFalse(
            self.page.evaluate("document.documentElement.scrollWidth>innerWidth")
        )
        q("#ev-read [name=capacity]").fill("1800")
        guard = q("#ev-read [name=conserve]")
        guard.check()
        rect = guard.bounding_box()
        self.assertGreaterEqual(min(rect["width"], rect["height"]), 24)
        self.assertGreaterEqual(
            q("#ev-batch").bounding_box()["y"], rect["y"] + rect["height"] + 4
        )
        self.button("按预算调阅")
        expect(q("#ev-output .ev-usage")).to_be_visible()
        counts = []
        for value in q(".ev-usage b").all_text_contents():
            items, _, _, used, _ = value.split()
            counts.append((int(items), int(used)))
        self.assertEqual(len(counts), 2)
        self.assertGreaterEqual(counts[1][0], counts[0][0])
        self.assertLessEqual(counts[1][1], counts[0][1])
        self.assertLessEqual(counts[1][1], 1800)
        self.assertLess(counts[0][1], 1800)
        expect(q("#ev-output")).to_contain_text(f"限制在 {counts[0][1]} 字节内")
        guard.uncheck()
        self.button("按预算调阅")
        expect(q("#ev-output .raw-message")).to_have_count(9)
        expect(q("#ev-output")).not_to_contain_text("按逐条用量限制")
        expect(q("#ev-output")).to_contain_text("直接观察")
        next_target = q("#ev-choices input").first.input_value()
        q("#ev-read [name=target]").select_option(next_target)
        expect(q("#ev-choices :checked")).to_have_count(0)
        expect(q("#ev-output .raw-message")).to_have_count(0)
        q("#ev-extra summary").click()
        q("#ev-batch").click()
        q("#ev-read [value=address]").check()
        expect(q("#ev-extra")).to_be_hidden()
        self.button("按预算调阅")
        expect(q("#ev-output")).to_contain_text("地址已取得")
        expect(q("#ev-output .raw-message")).to_have_count(0)
        self.evolution(2, event="周报交接")
        q("#ev-read [value=original]").check()
        expect(q("#ev-choices :checked")).to_have_count(0)
        self.button("按预算调阅")
        expect(q("#ev-output .raw-message")).to_have_count(1)

    def test_evolution_checklist_and_negative_transfer(self):
        self.evolution(4)
        self.button("复核技能版本")
        expect(self.q("#ev-output")).to_contain_text("存在反例")
        self.q("#ev-pin input").check()
        self.button("确认保存技能")
        self.button("试用清单")
        self.button("核对条件")
        expect(self.q("#ev-test-out")).to_contain_text("条件未知")
        sel = self.q("#ev-test select")
        for i in range(sel.count()):
            sel.nth(i).select_option("yes")
        self.button("核对条件")
        expect(self.q("#ev-test-out")).to_contain_text("未自动执行")
        self.button("返回")
        self.button("导出技能包")
        value = self.q("#ev-package").input_value()
        self.assertNotIn("test-1", value)
        self.button("验证外来技能")
        self.q("#ev-import [name=package]").fill(value)
        self.button("用本地试验独立核对")
        expect(self.q("#ev-output")).to_contain_text("迁移依据不足")
        expect(self.q("#ev-pin")).to_have_count(0)

    def test_transfer_replacement_and_reapproval_are_different(self):
        from dataclasses import replace

        from lingshu.kernel import Change, Horizon
        from lingshu.plugins.assets import Recipe

        engine = self.session.engine()
        source = engine.snapshot(Horizon(NOW, NOW)).live["test-1"]
        fields = tuple(k for k, _ in source.trial.inputs)
        v1 = Recipe("回单确认", "v1", fields, fields[1:], ("读回。", "核对。"), "文件")
        # Version labels have no ordering. Even a lower-looking unused label can
        # be a replacement, while a previously approved version stays in history.
        v2 = replace(
            v1, version="next", required=fields, steps=("收取通知。", *v1.steps)
        )

        def put(*changes):
            log = engine.store.read()
            engine.submit(
                changes, expected=log.head, known=NOW, token=f"test-{len(log.commits)}"
            )
            self.page.reload()
            expect(self.q(".hero-copy")).to_be_visible()
            self.evolution(4)

        def sample(recipe, split, bits, passed, suffix=""):
            k = f"{recipe.version}-{split}-{bits}{suffix}"
            inputs = tuple(zip(fields, (c == "1" for c in bits), strict=True))
            trial = replace(
                source.trial,
                method=recipe.name,
                version=recipe.version,
                split=split,
                inputs=inputs,
                passed=passed,
            )
            return Change(
                "add",
                note=replace(
                    source, id=k, source=k, title=recipe.name, body=bits, trial=trial
                ),
            )

        def receive(recipe):
            self.button("验证外来技能")
            self.q("#ev-file").set_input_files(
                {
                    "name": "checklist.json",
                    "mimeType": "application/json",
                    "buffer": recipe.pack().encode(),
                }
            )
            expect(self.q("#ev-import textarea")).to_have_value(recipe.pack())
            self.button("用本地试验独立核对")
            expect(self.q("#ev-output")).to_contain_text("在本地验证迁移")

        def save(button):
            self.q("#ev-pin input").check()
            self.button(button)
            expect(self.q("#ev-output")).to_contain_text("1 项可用")

        # The same observation (011) should succeed only for the earlier recipe.
        put(
            *(
                sample(
                    recipe,
                    group,
                    bits,
                    bits == "111" or (recipe is v1 and bits == "011"),
                )
                for recipe in (v1, v2)
                for group in ("learn", "check", "transfer")
                for bits in ("111", "011", "101", "110")
            )
        )
        receive(v1)
        save("确认保存技能")
        receive(v1)
        expect(self.q("#ev-output")).to_contain_text("本版已经保存")
        expect(self.q("#ev-pin")).to_have_count(0)
        receive(v2)
        expect(self.q("#ev-pin")).to_contain_text("替换当前的 v1")
        save("确认保存新版本")
        expect(self.q("#ev-extract option:checked")).to_contain_text("· next")
        head = engine.store.read().head
        receive(v1)
        expect(self.q("#ev-output")).to_contain_text("已经换下的旧版")
        expect(self.q("#ev-pin")).to_have_count(0)
        receive(replace(v2, steps=("更改原做法。",)))
        expect(self.q("#ev-output")).to_contain_text("请另设版本")
        expect(self.q("#ev-pin")).to_have_count(0)
        self.assertEqual(engine.store.read().head, head)
        put(Change("withdraw", "next-transfer-110"))
        expect(self.q("#ev-output")).to_contain_text("缺边界用例")
        expect(self.q("[data-go^=test-], [data-go^=export-]")).to_have_count(0)
        put(sample(v2, "transfer", "110", False, "-new"))
        self.button("重新核对这套依据")
        expect(self.q("#ev-pin")).to_contain_text("仅更新本次复核依据")
        save("确认更新复核依据")
        expect(self.q("[data-go^=test-]")).to_have_count(1)
        expect(self.q("[data-go^=export-]")).to_have_count(1)

    def test_home_followups_recompute_after_source_and_trial_changes(self):
        from lingshu.kernel import Change

        self.evolution(3, event="周报交接")
        self.button("用它起草")
        expect(self.q("#ev-groups fieldset")).to_have_count(2)
        title = "这版周报有交付依据"
        expect(self.q("#ev-entry [name=title]")).to_have_value(title)
        self.button("核对全部原文")
        self.q("#ev-publish input").check()
        self.button("存入图书馆")
        expect(self.q("#ev-output")).to_contain_text("1 条已整理")
        self.evolution(5, event="周报交接")
        labels = self.q(".ev-rank .jump").filter(has_text=title)
        expect(labels).to_have_count(2)
        self.assertEqual(len(set(labels.all_inner_texts())), 2)
        self.evolution(4)
        self.button("复核技能版本")
        self.q("#ev-pin input").check()
        self.button("确认保存技能")
        expect(self.q("#ev-output")).to_contain_text("1 项可用")
        self.nav("home")
        expect(self.q(".ev-pending-row")).to_have_count(0)

        def change(op, *ids):
            engine = self.session.engine()
            log = engine.store.read()
            engine.submit(
                tuple(Change(op, k) for k in ids),
                expected=log.head,
                token="mask" + str(len(log.commits)),
                known=NOW,
            )
            self.page.reload()
            expect(self.q(".hero-copy")).to_be_visible()

        change("archive", "signed", "test-5")
        hint = self.q(".ev-pending-row").filter(has_text=title)
        expect(hint).to_contain_text("1/2 套前提齐全")
        expect(self.q(".ev-pending-row")).to_have_count(2)
        self.q(".ev-pending-row").filter(has_text="文件交付核验").click()
        expect(self.q("#ev-output")).to_contain_text("需重新复核")
        expect(self.q("[data-go^=test-]")).to_have_count(0)
        self.nav("home")
        hint.click()
        expect(self.q("#ev-input")).to_contain_text("修订知识条目")
        self.nav("home")
        change("archive", "same")
        expect(hint).to_contain_text("0/2 套前提齐全")
        hint.click()
        expect(self.q("#ev-trace")).to_be_visible()
        expect(self.q("#ev-output")).to_contain_text("缺完整依据")
        self.nav("home")
        change("restore", "signed", "test-5", "same")
        expect(self.q(".ev-pending-row")).to_have_count(0)

    def test_evolution_attention_in_search_and_no_horizontal_overflow(self):
        self.page.set_viewport_size({"width": 360, "height": 850})
        self.evolution(5, event="周报交接")
        self.q("#ev-feedback [name=target]").select_option("delivery")
        self.q("#ev-feedback [name=deviation]").fill("1")
        expect(self.q("#ev-factor")).to_contain_text("1.180")
        self.button("保存关注")
        expect(self.q(".ev-index.up")).to_contain_text("3 → 2")
        for tab in range(6):
            self.evolution(tab)
            expect(self.q("#ev-input")).not_to_be_empty()
            self.assertLessEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), 360
            )
        self.q("#find input").fill("周报交接")
        self.q("#find input").press("Enter")
        self.button("只看可用")
        expect(self.q(".record").nth(1)).to_contain_text("核对方法")
        self.button("按关注排序")
        expect(self.q(".record").nth(1)).to_contain_text("有交付依据")
        expect(self.q(".record").first).to_contain_text("小满")
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )
        self.evolution(5, event="周报交接")
        self.q("#ev-feedback [name=target]").select_option("delivery")
        self.button("取消关注设置")
        expect(self.q("#ev-feedback")).to_contain_text("保存关注")
        expect(self.q(".ev-index.up")).to_have_count(0)

    def test_local_persistence_after_restart(self):
        from tempfile import TemporaryDirectory

        from lingshu.adapters.journal import FileStore
        from lingshu.kernel import Scope

        with TemporaryDirectory() as tmp:
            scope = Scope("garden", "keeper")
            self.http.session = Session(
                FileStore(tmp, scope, create=True), clock=lambda: NOW
            )
            self.page.reload()
            expect(self.q(".empty")).to_contain_text("还没有记录")
            self.edit_new("diary", "event", "春日笔记", "阳台的小树发芽了。", "花园")
            self.submit()
            self.http.session = Session(FileStore(tmp, scope), clock=lambda: NOW)
            self.page.reload()
            self.q(".entry").click()
            expect(self.q(".original")).to_have_text("阳台的小树发芽了。")

    def network_example(self):
        self.nav("network")
        self.button("载入虚构示例")
        expect(self.q("#net-inspector .net-id")).to_contain_text("策展人")
        expect(self.q("#net-map [data-contact-relation]")).to_have_count(6)

    def choose_network_option(self, selector, text):
        field = self.q(selector)
        option = field.locator("option").filter(has_text=text)
        expect(option).to_have_count(1)
        field.select_option(value=option.get_attribute("value"))

    def test_network_dropped_person_receipt_is_safe_to_retry(self):
        """功能名：重取人物卡回执。适用条件：首笔生效但回复中断。
        子功能：原表单重复确认只建一人，另开表单可明确建立同名人物。
        不适用条件：不因姓名相同复用不同表单的操作编号。
        """
        self.nav("network")
        self.button("新建人物")
        self.q(".net-dialog [name=name]").fill("许青")
        self._lose_receipt(
            "save_person", self.q(".net-dialog [type=submit]"), self.q("#panel-message")
        )
        expect(self.q("#net-inspector h2")).to_have_text("许青")
        self.button("新建人物")
        self.q(".net-dialog [name=name]").fill("许青")
        self.button("建立人物卡")
        expect(self.q("#net-controls [name=start] option")).to_have_count(2)

    def test_life_dropped_diary_receipt_is_safe_to_retry(self):
        """功能名：重取经历批次回执。适用条件：日记和角色已一起保存。
        子功能：原表单重取后核对所选原文和角色，检查账本只变一次。
        不适用条件：不恢复已关闭窗口中的文字。
        """
        self.life_example()
        self.diary_draft()
        self._lose_receipt(
            "record_experience",
            self.q(".net-dialog [type=submit]"),
            self.q("#panel-message"),
        )
        expect(self.q("#bio-notes h2")).to_have_text("一起查缺页")
        expect(self.q("#bio-notes")).to_contain_text("初校")

    def test_network_example_distinguishes_names_and_subjects(self):
        self.network_example()
        head = self.session.store.read().head
        curator = self.q("#net-controls [name=start]").input_value()
        expect(self.q("#net-inspector .net-item-group b")).to_have_text(
            ["自述", "互动", "承诺", "推断"]
        )
        self.q("#net-map [data-contact-relation]").filter(has_text="邀请").click()
        expect(self.q("#net-inspector h2")).to_have_text("邀请")
        self.q("#net-inspector .net-originals .jump").click()
        expect(self.q("#panel .original")).to_have_text(
            "策展人林舟邀请季青拍摄星河展览的布展过程。"
        )
        self.page.keyboard.press("Escape")
        self.q("#net-controls [name=matter]").select_option(label="阅读小组")
        expect(self.q("#net-summary")).to_contain_text("0 条关系")
        expect(self.q("#net-inspector .net-id")).to_contain_text("策展人")
        expect(self.q("#net-inspector .jump")).to_have_count(0)
        expect(self.q("#net-map [data-contact-relation]")).to_have_count(0)

        self.q("[data-net=directory]").click()
        search = self.q(".net-dialog [type=search]")
        search.fill("林舟")
        rows = self.q(".net-person-row")
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text="策展人")).to_have_count(1)
        expect(rows.filter(has_text="志愿者")).to_have_count(1)
        search.fill("小舟")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("志愿者")
        rows.get_by_role("button", name="设为中心").click()
        expect(self.q("#net-inspector .net-id")).to_contain_text("志愿者")
        self.assertNotEqual(curator, self.q("#net-controls [name=start]").input_value())
        expect(self.q("#net-map [data-contact-relation]")).to_have_text(["推荐"])
        self.assertEqual(self.session.store.read().head, head)

    def test_network_reverse_link_remembers_requested_edge_within_limits(self):
        self.network_example()
        head = self.session.store.read().head
        depth = self.q("#net-controls [name=max_depth]")
        depth.select_option("0")
        expect(self.q("#net-summary")).to_contain_text("0 条关系")
        self.q("#net-inspector .net-item .jump").filter(
            has_text="组照说明缺少日期"
        ).click()
        self.q("#net-backlinks summary").click()
        self.q("#net-backlinks .net-ref").filter(has_text="审稿").click()
        expect(self.q("#net-summary")).to_contain_text("未能定位选中的关系")
        expect(depth).to_have_value("0")
        expect(self.q("[data-contact-relation]")).to_have_count(0)
        self.button("更多条件")
        self.button("恢复默认")
        expect(self.q("#net-inspector h2")).to_have_text("审稿")
        expect(self.q("#net-summary")).not_to_contain_text("未能定位")
        self.assertEqual(head, self.session.store.read().head)

    def test_network_same_name_as_of_and_absent_person_require_explicit_choice(self):
        from datetime import timedelta

        self.network_example()
        self.session.clock = lambda: NOW + timedelta(days=1)
        self.page.reload()
        self.nav("network")
        self.q("#net-controls [name=matter]").select_option(label="阅读小组")
        start = self.q("#net-controls [name=start]")
        self.choose_network_option("#net-controls [name=start]", "志愿者")
        volunteer = start.input_value()
        expect(self.q("[data-contact-relation]")).to_have_text(["推荐"])
        self.button("前一天")
        expect(self.q("#at")).to_have_value("2026-12-15")
        expect(start).to_have_value(volunteer)
        expect(self.q("#net-inspector .net-id")).to_contain_text("志愿者")
        self.q("#as-known").check()
        expect(self.q("#time-ribbon")).to_contain_text("截至 2026.12.15")
        expect(self.q("[data-contact-relation]")).to_have_text(["推荐"])
        self.button("回到今天")
        expect(self.q("#at")).to_have_value("2026-12-16")
        self.button("新建人物")
        self.q(".net-dialog [name=name]").fill("林舟")
        self.button("建立人物卡")
        expect(start).not_to_have_value(volunteer)
        expect(self.q("#net-inspector .net-id")).not_to_contain_text("志愿者")
        self.button("前一天")
        expect(self.q(".net-welcome")).to_contain_text("原选的人物或事项在此时不可用")
        expect(self.q("#net-map")).to_have_count(0)
        expect(self.page.get_by_role("region", name="历史回看范围")).to_contain_text(
            "2026.12.15"
        )
        self.page.set_viewport_size({"width": 320, "height": 740})
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 320
        )
        self.q("[name=choose]").select_option(value=volunteer)
        expect(self.q("[name=subject] option:checked")).to_have_text("阅读小组")
        self.button("查看所选范围")
        expect(start).to_have_value(volunteer)
        expect(self.q("[data-contact-relation]")).to_have_text(["推荐"])
        expect(self.q("[data-net=edit]")).to_have_count(0)

    def test_network_historical_missing_matter_cannot_choose_another_silently(self):
        from datetime import timedelta

        self.network_example()
        self.session.clock = lambda: NOW + timedelta(days=1)
        form = self.q("#net-controls")
        start = form.locator("[name=start]").input_value()
        target = (
            form.locator("[name=target] option")
            .filter(has_text="夏遥")
            .get_attribute("value")
        )
        self.session.request(
            {
                "op": "work",
                "head": self.session.store.read().head,
                "config": self.session.config,
                "input": {
                    "action": "save_relation",
                    "token": "today",
                    "label": "复核",
                    "matter": "临时复核",
                    "left": start,
                    "right": target,
                    "symmetric": True,
                    "evidence": [],
                    "observation": "林舟与夏遥复核展签。",
                },
            }
        )
        self.page.reload()
        self.nav("network")
        form.locator("[name=matter]").select_option(label="临时复核")
        expect(self.q("[data-contact-relation]")).to_have_text(["复核"])
        self.button("前一天")
        expect(self.q("[name=choose]")).to_have_value(start)
        expect(self.q("[name=subject]")).to_have_value("")
        self.button("查看所选范围")
        expect(self.q("#net-map")).to_have_count(0)
        self.q("[name=subject]").select_option(label="星河展览")
        self.button("查看所选范围")
        expect(self.q("[data-contact-relation]")).to_have_count(6)
        expect(form.locator("[name=start]")).to_be_focused()

    def test_network_path_direction_and_limits(self):
        self.network_example()
        self.choose_network_option("#net-controls [name=target]", "夏遥")
        hint = self.q("#net-results .net-hint")
        expect(hint).to_contain_text("最短路径 · 2 步")
        expect(hint).to_contain_text("林舟 › 周禾 › 夏遥")
        expect(self.q("#net-results .net-line")).to_contain_text(["合作", "委托"])
        self.button("更多条件")
        direction = self.q("#net-settings [name=direction]")
        direction.select_option("in")
        expect(hint).to_contain_text("未找到有据可查的路径")
        expect(self.q("#net-map [data-contact-relation]")).to_have_count(0)
        direction.select_option("out")
        expect(hint).to_contain_text("最短路径 · 2 步")
        steps = self.q("#net-settings [name=max_steps]")
        steps.fill("1")
        steps.press("Tab")
        expect(hint).to_contain_text("已到查找上限")
        expect(self.q("#net-summary")).to_contain_text("已检查 1 条")
        expect(self.q("#net-results .net-line")).to_have_count(0)
        self.button("恢复默认")
        expect(hint).to_contain_text("最短路径 · 2 步")

    def test_network_inline_observation_survives_link_and_pin_removal(self):
        self.nav("contacts")
        self.button("打开关系网")
        for name in ("林芽", "唐宁"):
            self.button("新建人物")
            self.q(".net-dialog [name=name]").fill(name)
            self.button("建立人物卡")
            expect(self.q("#net-inspector h2")).to_have_text(name)
        self.button("建立关系")
        self.choose_network_option(".net-dialog [name=right]", "林芽")
        self.q(".net-dialog [name=label]").fill("邀约")
        self.q(".net-dialog [name=mode]").select_option("inline")
        self.q(".net-dialog [name=matter]").fill("翻页工作坊")
        body = "我听到唐宁请林芽参加翻页工作坊。"
        self.q(".net-dialog [name=observation]").fill(body)
        self.button("确认建立")
        expect(self.q("#net-inspector h2")).to_have_text("邀约")
        self.q("#net-inspector .net-originals .jump").click()
        expect(self.q("#panel .original")).to_have_text(body)
        self.page.keyboard.press("Escape")
        self.button("撤回关系")
        self.button("确认撤回关系")
        expect(self.q("#net-summary")).to_contain_text("0 条关系")
        expect(self.q("#net-inspector h2")).to_have_text("唐宁")
        self.button("关联资料")
        self.choose_network_option(".net-dialog [name=source]", "翻页工作坊")
        expect(self.q(".net-preview")).to_have_text(body)
        self.button("确认关联")
        expect(self.q("#net-inspector .net-item-group b")).to_have_text("互动")
        expect(self.q("#net-inspector .net-item .jump")).to_have_text("邀约")
        self.q("#net-inspector [data-net=unpin]").click()
        self.button("确认解除关联")
        expect(self.q("#net-inspector")).to_contain_text("暂未关联此事项的资料")
        self.nav("diary")
        self.q(".record").filter(has_text="翻页工作坊").click()
        expect(self.q("#panel .original")).to_have_text(body)

    def test_network_disabling_readers_clears_open_graph(self):
        self.network_example()
        head = self.session.store.read().head
        self.nav("plugin")
        self.q("[data-enable=diary]").uncheck()
        expect(self.q(".nav-item[data-id=diary]")).to_have_count(0)
        self.nav("network")
        expect(self.q("#net-summary")).to_contain_text("0 条关系")
        expect(self.q("#net-inspector .net-item-group b")).to_have_text(
            ["自述", "承诺"]
        )
        # Another tab changes the configuration while this one still has a selection.
        other = self.page_at_home()
        other.locator("#rail [data-desk=more]").click()
        other.locator(".nav-item[data-id=plugin]").click()
        other.locator("[data-enable=contacts]").uncheck()
        expect(other.locator(".nav-item[data-id=network]")).to_have_count(0)
        self.q("[data-net=directory]").click()
        self.q(".net-dialog [type=search]").fill("林舟")
        expect(self.q(".nav-item[data-id=network]")).to_have_count(0)
        expect(self.q("#net-map, #net-inspector, .net-dialog")).to_have_count(0)
        self.assertEqual(head, self.session.store.read().head)

    def test_network_stale_save_keeps_only_typed_words_and_no_old_evidence(self):
        self.network_example()
        self.q("[data-contact-relation]").filter(has_text="邀请").click()
        self.button("编辑关系")
        expect(self.q(".net-preview")).to_contain_text("拍摄星河展览的布展过程")
        self.q(".net-dialog [name=label]").fill("约拍草稿")
        self.q(".net-dialog [name=mode]").select_option("inline")
        draft = "这次还要拍展签。\n分两天拍，先核对。"
        self.q(".net-dialog [name=observation]").fill(draft)
        other = self.page_at_home()
        other.locator("#rail [data-desk=more]").click()
        other.locator('.nav-item[data-id="network"]').click()
        other.locator("[data-net=add]").click()
        other.locator(".net-dialog [name=name]").fill("场务")
        other.get_by_role("button", name="建立人物卡").click()
        expect(other.locator("[data-net=directory]")).to_contain_text("7")
        head = self.session.store.read().head
        self.button("保存新版本")
        text = self.q("#net-draft")
        expect(text).to_have_value("关系名称　约拍草稿\n亲历原文　" + draft)
        expect(text).not_to_be_editable()
        expect(self.q("#panel .net-preview")).to_have_count(0)
        expect(self.q("#panel [type=submit]")).to_have_count(0)
        expect(self.q("#panel")).not_to_contain_text("拍摄星河展览的布展过程")
        self.button("已复制，刷新资料")
        expect(self.q("[data-net=directory]")).to_contain_text("7")
        expect(self.q("#net-draft")).to_have_count(0)
        expect(self.q("[data-contact-relation]").filter(has_text="邀请")).to_have_count(
            1
        )
        self.assertEqual(head, self.session.store.read().head)
        other.close()

    def test_network_stale_preview_drops_original_and_escape_clears_draft(self):
        self.network_example()
        self.q("[data-contact-relation]").filter(has_text="邀请").click()
        self.button("编辑关系")
        expect(self.q(".net-preview")).to_contain_text("拍摄星河展览的布展过程")
        self.q(".net-dialog [name=label]").fill("交付核对")
        self.session.request(
            {
                "op": "work",
                "config": self.session.config,
                "head": self.session.store.read().head,
                "input": {"action": "save_person", "name": "场务", "token": "later"},
            }
        )
        head = self.session.store.read().head
        self.q("[name=evidence][value=contact-demo-review]").check()
        expect(self.q("#net-draft")).to_have_value("关系名称　交付核对")
        expect(self.q("#panel")).not_to_contain_text("拍摄星河展览的布展过程")
        self.page.keyboard.press("Escape")
        expect(self.q("#net-draft")).to_have_count(0)
        expect(self.q("[data-net=directory]")).to_contain_text("7")
        self.assertEqual(head, self.session.store.read().head)

    def test_network_midnight_does_not_discard_name_draft_or_write_yesterday(self):
        from datetime import timedelta

        self.page.clock.install()
        self.network_example()
        head = self.session.store.read().head
        self.button("新建人物")
        self.q(".net-dialog [name=name]").fill("待核对人")
        self.q(".net-dialog [name=caption]").fill("两份同名资料")
        self.session.clock = lambda: NOW + timedelta(hours=2)
        self.page.clock.fast_forward(2 * 60 * 60 * 1000)
        expect(self.q("#net-draft")).to_have_value(
            "姓名　待核对人\n辨认备注　两份同名资料"
        )
        expect(self.q("#panel-title")).to_contain_text("日期已变化")
        self.button("已复制，刷新资料")
        expect(self.q("#at")).to_have_value("2026-12-16")
        expect(self.q("[data-net=directory]")).to_contain_text("6")
        self.assertEqual(head, self.session.store.read().head)

    def test_network_day_refresh_waits_for_ordinary_diary_form(self):
        from datetime import timedelta

        self.page.clock.install()
        self.network_example()
        self.edit_new("diary", "event", "临时试印", "稿件待确认。", "试印")
        self.session.clock = lambda: NOW + timedelta(hours=2)
        self.page.clock.fast_forward(2 * 60 * 60 * 1000)
        expect(self.q("#write")).to_be_visible()
        expect(self.q("#write [name=body]")).to_have_value("稿件待确认。")
        self.page.keyboard.press("Escape")
        expect(self.q("#at")).to_have_value("2026-12-16")
        expect(self.q("[data-contact-relation]")).to_have_count(6)

    def test_network_pause_closes_old_editor_without_draft_or_commit(self):
        self.network_example()
        head = self.session.store.read().head
        self.button("新建人物")
        self.q(".net-dialog [name=name]").fill("临时录入")
        self.session.request(
            {
                "op": "configure",
                "config": self.session.config,
                "enabled": ["contacts", "diary", "library"],
                "paused": True,
            }
        )
        self.button("建立人物卡")
        expect(self.q("#main")).to_contain_text("已暂停")
        expect(self.q("#panel")).to_be_hidden()
        expect(self.q("#net-draft")).to_have_count(0)
        expect(self.q("[data-contact-relation]")).to_have_count(0)
        self.assertEqual(head, self.session.store.read().head)

    def test_network_mobile_list_and_keyboard_focus(self):
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.network_example()
        self.q("#net-results .net-text summary").click()
        self.q("#net-results .net-line").filter(has_text="审稿").click()
        expect(self.q("#net-inspector h2")).to_have_text("审稿")
        expect(self.q("#net-inspector")).to_be_in_viewport()
        self.q("#net-inspector .net-originals .jump").click()
        expect(self.q("#panel .original")).to_contain_text("圈出两处缺失的拍摄日期")
        self.page.keyboard.press("Escape")
        self.q("#net-map [data-contact-person]").filter(has_text="摄影师").press(
            "Shift+Enter"
        )
        expect(self.q("#net-inspector .net-id")).to_contain_text("摄影师")
        expect(self.q("#net-map .cm-root")).to_contain_text("季青")
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 360
        )

    def timed_invitation(self, deadline):
        """Give one of the parallel edges a deadline using the normal owner workflow."""
        self.network_example()
        start = self.q("#net-controls [name=start]").input_value()

        def request(op, **payload):
            return self.session.request(
                {
                    "op": op,
                    "head": self.session.store.read().head,
                    "config": self.session.config,
                    "input": payload,
                }
            )

        def current():
            graph = request(
                "contact_read", action="contact_network", start=start, matter="星河展览"
            )
            [edge] = [e for e in graph["edges"] if e["label"] == "邀请"]
            return edge

        edge = current()
        request(
            "work",
            action="save_relation",
            token="deadline",
            previous=edge["edition"],
            left=edge["left"],
            right=edge["right"],
            label=edge["label"],
            symmetric=edge["symmetric"],
            evidence=list(edge["evidence"]),
            matter=edge["matter"],
            until=deadline.isoformat(),
        )
        self.page.reload()
        self.nav("network")
        chip = self.q("#net-map [data-contact-relation]").filter(has_text="邀请")
        expect(chip).to_have_count(1)
        return chip, current

    def test_network_backlinks_empty_last_page_after_expiry_is_not_no_links(self):
        from datetime import timedelta

        _, current = self.timed_invitation(NOW + timedelta(minutes=1))
        edge = current()
        for ix in range(16):
            self.session.request(
                {
                    "op": "work",
                    "head": self.session.store.read().head,
                    "config": self.session.config,
                    "input": {
                        "action": "save_relation",
                        "token": f"relation{ix}",
                        "label": f"试验{ix}",
                        "evidence": list(edge["evidence"]),
                        **{
                            k: edge[k] for k in ("matter", "left", "right", "symmetric")
                        },
                    },
                }
            )
        self.page.reload()
        self.nav("network")
        expect(self.q("#net-summary")).to_contain_text("22 条关系")
        self.q("#net-map [data-contact-relation]").filter(has_text="试验").first.click()
        self.q("#net-inspector .net-originals .jump").click()
        self.q("#net-backlinks summary").click()
        links = self.q("#net-backlinks .net-ref")
        expect(links).to_have_count(16)
        self.session.clock = lambda: NOW + timedelta(minutes=2)
        self.q("#net-backlinks").get_by_role("button", name="下一页").click()
        expect(self.q("#net-backlinks")).to_contain_text("已返回第一页")
        expect(links).to_have_count(16)
        expect(links.filter(has_text="邀请")).to_have_count(0)

    def test_network_click_rechecks_expiry_without_a_write(self):
        from datetime import timedelta

        chip, _ = self.timed_invitation(NOW + timedelta(minutes=1))
        head = self.session.store.read().head
        chip.click()
        expect(self.q("#net-inspector h2")).to_have_text("邀请")
        self.session.clock = lambda: NOW + timedelta(minutes=2)
        chip.click()
        expect(chip).to_have_count(0)
        # The other relationship between the same people is still current.
        expect(
            self.q("#net-map [data-contact-relation]").filter(has_text="审稿")
        ).to_be_visible()
        expect(self.q("#net-inspector h2")).to_be_visible()
        expect(
            self.q("#net-inspector .net-line").filter(has_text="邀请")
        ).to_have_count(0)
        expect(self.q("#net-inspector [data-net=edit-link]")).to_have_count(0)
        self.assertEqual(self.session.store.read().head, head)

    def test_network_editor_converts_utc_without_losing_seconds(self):
        from datetime import UTC, timedelta

        deadline = (NOW + timedelta(hours=1, seconds=37)).astimezone(UTC)
        chip, current = self.timed_invitation(deadline)
        chip.click()
        expect(self.q("#net-inspector .net-dates")).to_contain_text("23:30")
        self.button("编辑关系")
        expect(self.q(".net-dialog [name=until]")).to_have_value("2026-12-15T23:30")
        self.button("保存新版本")
        expect(self.q(".net-dialog")).to_have_count(0)
        self.assertEqual(datetime.fromisoformat(current()["until"]), deadline)

    def test_network_reverse_links_and_explicit_review_after_source_update(self):
        from dataclasses import replace

        from lingshu.kernel import Change, Horizon

        self.network_example()
        self.q("#net-map [data-contact-relation]").filter(has_text="审稿").click()
        self.q("#net-inspector .net-originals .jump").click()
        self.q("#net-backlinks summary").click()
        linked = self.q("#net-backlinks .net-ref")
        expect(linked).to_have_count(2)
        expect(linked.first).to_contain_text("策展人")
        linked.filter(has_text="审稿").click()
        expect(self.q("#net-inspector h2")).to_have_text("审稿")
        self.q("[data-contact-relation]").filter(has_text="邀请").click()
        self.button("编辑关系")
        expect(self.q("[name=evidence]:checked")).to_have_count(1)
        self.q("[name=evidence][value=contact-demo-review]").check()
        self.button("保存新版本")
        expect(self.q("#net-inspector .net-originals .jump")).to_have_count(2)
        engine = self.session.engine()
        old = engine.snapshot(Horizon(NOW, NOW)).live["contact-demo-invite"]
        engine.submit(
            (
                Change(
                    "correct",
                    old.id,
                    replace(
                        old,
                        id="corrected",
                        title="邀请原文更正",
                        body="林舟邀请季青记录搭建。",
                    ),
                ),
            ),
            expected=self.session.store.read().head,
            known=NOW,
            token="corrected",
        )
        self.page.reload()
        self.nav("network")
        expect(self.q("[data-contact-relation]")).to_have_count(5)
        self.q("[data-net-review] summary").click()
        expect(self.q("[data-net-review]")).to_contain_text("邀请")
        self.button("重新选原文")
        # A correction must not silently turn A AND B into B.
        expect(self.q("[name=evidence][value=contact-demo-review]")).to_be_visible()
        expect(self.q("[name=evidence]:checked")).to_have_count(0)
        expect(self.q(".net-dialog [type=submit]")).to_be_disabled()
        self.q("[name=evidence][value=corrected]").check()
        expect(self.q(".net-preview")).to_have_text("林舟邀请季青记录搭建。")
        self.button("保存新版本")
        expect(self.q("[data-contact-relation]")).to_have_count(6)
        expect(self.q(".net-originals .jump")).to_have_text("邀请原文更正")

    def _contact_work(self, action, token, **payload):
        """功能名：准备人物、关系和经历。适用条件：已进入隔离会话。
        子功能：按当前版本提交，返回首个编号。不适用条件：不涉及真实联系人。
        """
        return self.session.request(
            {
                "op": "work",
                "head": self.session.store.read().head,
                "config": self.session.config,
                "input": {"action": action, "token": token, **payload},
            }
        )["ids"][0]

    def test_life_peer_codes_follow_visible_names_without_counting_one_person_twice(self):
        """功能名：在经历树分辨同篇人物。
        适用条件：同两篇日记均出现三个同伴，其中两人姓名显示相同。
        子功能：按人物编号比对树和详情，检查仅重名者附号，切换仍定位同一篇。
        不适用条件：不从同篇记录创建社交关系。
        """
        people = [
            self._contact_work("save_person", f"actor-{i}", name=name)
            for i, name in enumerate(("A组", "小 林", "小  林", "阿文"))
        ]
        for i in range(2):
            self._contact_work(
                "record_experience",
                f"event-{i}",
                title=f"共读第{i + 1}回",
                body="一起对照原稿。",
                topic="校对",
                matter="共读",
                occurred=NOW.isoformat(),
                origin="observed",
                participants=[{"person": person, "role": "校对"} for person in people],
            )
        before = self.session.store.read().head
        self.page.reload()
        self.nav("life")
        expect(self.q("#bio-person")).to_have_value(people[0])
        rows = self.q("[data-life-source]")
        expect(rows).to_have_count(2)
        for person in people[1:]:
            peer = self.q(f'[data-bio="peer"][data-value="{person}"]')
            code = "#" + peer.inner_text().rsplit("#", 1)[-1].strip()
            for row in rows.all():
                if person == people[-1]:
                    expect(row).not_to_contain_text(code)
                else:
                    expect(row).to_contain_text(code, timeout=1500)
        selected = self.q('[data-life-source][aria-pressed="true"]')
        source = selected.get_attribute("data-life-source")
        self.q(f'[data-bio="peer"][data-value="{people[2]}"]').click()
        expect(self.q("#bio-person")).to_have_value(people[2])
        expect(selected).to_have_attribute("data-life-source", source)
        self.assertEqual(self.session.store.read().head, before)

    def test_network_labels_with_equivalent_visible_names(self):
        """功能名：检查图、关系说明和列表对同名人物的区分。
        适用条件：两个姓名保留了不同数量的空格，但浏览器显示相同。
        子功能：按人物编号检查三处标签和切换后的关系方向，核对只读性。
        不适用条件：不根据显示名称推断身份或合并人物卡。
        """
        center = self._contact_work("save_person", "center", name="A组")
        links = {}
        for i, name in enumerate(("小 林", "小  林")):
            person = self._contact_work("save_person", f"person-{i}", name=name)
            links[person] = self._contact_work(
                "save_relation",
                f"relation-{i}",
                left=center,
                right=person,
                matter="共读",
                label="试读",
                symmetric=False,
                evidence=[],
                observation="送去书稿。",
            )
        before = self.session.store.read().head
        self.page.reload()
        self.nav("network")
        expect(self.q("#net-summary")).to_contain_text("3 人 · 2 条关系")
        expect(self.q("#net-map .cm-code")).to_have_count(2)
        codes = {}
        for key, edge in links.items():
            code = self.q(f'.cm-card[data-contact-person="{key}"] .cm-code').inner_text()
            codes[key] = code
            row = self.q(f'#net-inspector [data-value="{edge}"]')
            expect(row).to_contain_text(code, timeout=1500)
        self.assertEqual(len(set(codes.values())), 2)
        self.button("分行核对")
        for key, edge in links.items():
            row = self.q(".cl-row").filter(has=self.q(f'[data-contact-relation="{edge}"]'))
            expect(row.locator(".cl-person").first).to_have_attribute("data-contact-person", center)
            expect(row.locator(".cl-code").last).to_contain_text(codes[key])
        self.assertEqual(before, self.session.store.read().head)

    def test_network_dense_pages_and_single_selection_in_canvas(self):
        """功能名：核对稠密关系网的翻页和选择。
        适用条件：一位中心人物与十七人有直接联系。
        子功能：切换列表和图形，检查选中状态与窄屏边界。不适用条件：不计时。
        """
        center = self._contact_work("save_person", "center", name="校样台")
        edges = []
        for index in range(17):
            name = f"试读者{index + 1}"
            other = self._contact_work("save_person", f"to{index}", name=name)
            edges.append(
                self._contact_work(
                    "save_relation",
                    f"link{index}",
                    left=center,
                    right=other,
                    matter="共读",
                    label="试读",
                    symmetric=False,
                    evidence=[],
                    observation=f"将样书送给{name}。",
                )
            )
        self.page.reload()
        self.nav("network")
        expect(self.q("#net-summary")).to_contain_text("18 人 · 17 条关系")
        expect(self.q("#net-map .cl-row")).to_have_count(8)
        self.q("[data-cl-page=next]").click()
        self.q("[data-cl-page=next]").click()
        expect(self.q("#net-map .cl-row")).to_have_count(1)
        last = self.q(".cl-row [data-contact-relation]")
        self.assertEqual(last.get_attribute("data-contact-relation"), max(edges))
        last.click()
        expect(self.q(".net-originals .jump")).to_have_count(1)
        self.button("关系图")
        expect(self.q(".cm-label")).to_have_count(17)
        selected = self.q(".cm-label[aria-pressed=true]")
        expect(selected).to_have_attribute("data-contact-relation", max(edges))
        self.button("分行核对")
        expect(last).to_have_attribute("data-contact-relation", max(edges))
        self.page.set_viewport_size({"width": 320, "height": 790})
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 320
        )

    def life_example(self):
        self.nav("life")
        self.q("[data-bio=example]").click()
        expect(self.q("[data-life-source]")).to_have_count(7)
        return self.q("#bio-person").input_value()

    def diary_draft(self):
        self.q("[data-bio=record]").click()
        for name, value in {
            "title": "一起查缺页",
            "topic": "校对",
            "matter": "补录",
            "body": "两位沈青各自核对一遍页码。",
            "participantRole": "初校",
            "occurred": "2026-12-08T00:00",
        }.items():
            self.q(f"#panel [name={name}]").fill(value)
        self.q("#panel [name=origin]").select_option("observed")

    def test_life_day_topic_and_three_way_navigation_keep_the_exact_original(self):
        curator = self.life_example()
        head = self.session.store.read().head
        expect(self.q("#bio-summary")).to_contain_text("7 条 · 5 天 · 3 类")
        selected = self.q("[data-life-source][aria-pressed=true]")
        expect(selected).to_have_attribute("data-life-source", "life-demo-scan")
        self.button("类型优先")
        expect(self.q("[data-life-branch]").first).to_have_attribute(
            "data-life-branch", "topic"
        )
        self.q("#bio-inference").check()
        expect(self.q("[data-life-source]")).to_have_count(8)
        self.q("[data-life-source=life-demo-guess]").click()
        expect(self.q("#bio-notes")).to_contain_text("仅供复核")
        expect(self.q("[data-bio=edit]")).to_have_count(0)
        self.q("[data-bio=open]").click()
        self.q("#life-backlinks summary").click()
        self.q("#life-backlinks .bio-switch").click()
        expect(self.q("#bio-inference")).to_be_checked()
        expect(selected).to_have_attribute("data-life-source", "life-demo-guess")
        self.q("[data-life-open=life-demo-scan]").click()
        expect(self.q(".original")).to_contain_text("半枚印章")
        self.q("#life-backlinks summary").click()
        linked = self.q("#life-backlinks .bio-switch")
        expect(linked).to_have_count(3)
        linked.filter(has_text="摄影志愿者").click()
        expect(self.q("[data-life-source]")).to_have_count(2)
        expect(selected).to_have_attribute("data-life-source", "life-demo-scan")
        expect(self.q("#bio-notes")).to_contain_text("摄影人")
        self.q("[data-bio=peer]").filter(has_text="修复师").click()
        expect(self.q("#bio-person")).to_have_value(curator)
        expect(self.q("#bio-notes")).to_contain_text("校核人")
        self.q("[data-bio=network]").click()
        expect(self.q("#net-controls [name=start]")).to_have_value(curator)
        expect(self.q("#net-controls [name=matter] option:checked")).to_have_text(
            "旧书修复"
        )
        self.q("[data-net=life]").click()
        expect(self.q("#bio-person")).to_have_value(curator)
        self.nav("diary")
        self.q(".list-filters [data-id=life]").click()
        expect(self.q("#bio-person")).to_have_value(curator)
        self.assertEqual(head, self.session.store.read().head)

    def test_life_narrow_filters_keep_input_and_reopen_the_selected_branch(self):
        self.life_example()
        self.page.set_viewport_size({"width": 320, "height": 700})
        self.q("#bio-narrow").click()
        for key in ("since", "through"):
            self.q(f"#bio-filter [name={key}]").fill("2026-12-15")
        self.q("#bio-filter [name=topic]").select_option(label="修复")
        self.q("#bio-filter [name=matter]").select_option(label="旧书修复")
        self.q("#bio-inference").focus()
        self.page.keyboard.press("Space")
        expect(self.q("[data-life-source]")).to_have_count(8)
        expect(self.q("#bio-inference")).to_be_focused()
        self.page.keyboard.press("Space")
        expect(self.q("[data-life-source]")).to_have_count(7)
        expect(self.q("#bio-filter [name=since]")).to_have_value("2026-12-15")
        self.q("#bio-filter [type=submit]").click()
        expect(self.q("[data-life-source]")).to_have_count(2)
        self.q("#bio-narrow").click()
        expect(self.q("#bio-narrow")).to_contain_text("已应用 4 项筛选")
        self.q("[data-life-source=life-demo-check]").click()
        expect(self.q("#bio-notes")).to_be_focused()
        self.q("[data-life-fold=collapse]").click()
        self.q("[data-bio=back]").click()
        expect(self.q("[data-life-source=life-demo-check]")).to_be_focused()
        self.q("#bio-person").focus()
        self.page.keyboard.press("ArrowDown")
        expect(self.q("#bio-person option:checked")).to_contain_text("学徒")
        expect(self.q("#bio-person")).to_be_focused()
        self.page.keyboard.press("ArrowDown")
        expect(self.q("#bio-person option:checked")).to_contain_text("摄影志愿者")
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 320
        )

    def test_life_record_two_namesakes_edit_one_role_and_detach_only_that_person(self):
        self.life_example()
        count = len(self.session.store.read().commits)
        self.page.set_viewport_size({"width": 360, "height": 720})
        self.diary_draft()
        self.q("[data-add-person]").click()
        people = self.q("#panel [name=participant]")
        option = people.last.locator("option").filter(has_text="摄影志愿者")
        second = option.get_attribute("value")
        people.last.select_option(second)
        self.assertTrue(
            people.last.locator("option:checked").inner_text().startswith("#")
        )
        # The first select remains enabled. Only the already chosen option is disabled.
        expect(
            people.first.locator("option:disabled").filter(has_text="摄影志愿者")
        ).to_have_count(1)
        self.q("#panel [name=participantRole]").last.fill("复校")
        self.button("保存日记与角色")
        expect(self.q("#bio-notes h2")).to_have_text("一起查缺页")
        expect(self.q("#bio-notes")).to_contain_text("2026.12.08")
        expect(self.q("#bio-notes")).to_contain_text("初校")
        self.assertEqual(len(self.session.store.read().commits), count + 1)
        anchor = self.q("[data-life-source][aria-pressed=true]").get_attribute(
            "data-life-source"
        )
        self.q("[data-bio=peer]").click()
        expect(self.q("#bio-person")).to_have_value(second)
        expect(self.q("#bio-notes")).to_contain_text("复校")
        self.q("[data-bio=edit]").click()
        expect(self.q(".bio-preview p")).to_contain_text("核对一遍")
        self.q("#panel [name=role]").fill("终校")
        self.q("#panel [name=topic]").fill("收尾")
        self.button("保存标注")
        expect(self.q("#bio-notes")).to_contain_text("终校")
        expect(self.q("#bio-notes")).to_contain_text("收尾")
        self.q("[data-bio=detach]").click()
        self.button("确认解除标注")
        expect(self.q("[data-life-source]")).to_have_count(2)
        self.choose_network_option("#bio-person", "古籍修复师")
        self.q(f'[data-life-open="{anchor}"]').click()
        self.q("#life-backlinks summary").click()
        expect(self.q("#life-backlinks .bio-switch")).to_have_count(1)
        expect(self.q("#life-backlinks .bio-switch")).to_contain_text("初校")
        expect(self.q(".original")).to_have_text("两位沈青各自核对一遍页码。")

    def test_life_original_picker_requires_explicit_person_and_cannot_duplicate(self):
        self.life_example()
        self.q("[data-life-open=life-demo-book]").click()
        self.q("#life-backlinks summary").click()
        self.button("为这篇原文标注人物")
        expect(self.q("#panel [name=owner]")).to_have_value("")
        expect(self.q(".bio-preview")).to_contain_text("交接单")
        self.choose_network_option("#panel [name=owner]", "学徒")
        self.q("#panel [name=topic]").fill("查阅")
        self.q("#panel [name=role]").fill("接收记录")
        self.button("关联到人物")
        expect(self.q("#bio-person option:checked")).to_contain_text("学徒")
        expect(self.q("#bio-notes")).to_contain_text("接收记录")
        head = self.session.store.read().head
        self.button("关联已有原文")
        expect(self.q("#panel [type=submit]")).to_be_disabled()
        self.q("#panel [name=search]").fill("花木记")
        self.q("[data-bio-choice=life-demo-book]").click()
        expect(self.q(".bio-preview")).to_contain_text("交接单")
        self.q("#panel [name=role]").fill("重复标注")
        self.button("关联到人物")
        expect(self.q("#panel-message")).to_contain_text("已标注")
        self.assertEqual(head, self.session.store.read().head)

    def test_life_corrected_source_requires_manual_same_matter_reattribution(self):
        from dataclasses import replace

        from lingshu.kernel import Change, Horizon

        self.life_example()
        engine = self.session.engine()
        old = engine.snapshot(Horizon(NOW, NOW)).live["life-demo-scan"]
        engine.submit(
            (
                Change(
                    "correct",
                    old.id,
                    replace(old, id="renewed", title="新题记", body="印章在右页。"),
                ),
            ),
            expected=self.session.store.read().head,
            token="renew",
            known=NOW,
        )
        self.q("[data-action=reload]").click()
        expect(self.q("[data-life-source]")).to_have_count(6)
        self.q("[data-bio=review]").click()
        self.q("[data-replace]").click()
        expect(self.q("[data-bio-choice=renewed]")).to_have_count(1)
        expect(self.q("[data-bio-choice=life-demo-lesson]")).to_have_count(0)
        expect(self.q("#panel [type=submit]")).to_be_disabled()
        self.q("[data-bio-choice=renewed]").click()
        expect(self.q(".bio-preview")).to_contain_text("印章在右页")
        self.button("确认换绑")
        expect(self.q("#bio-notes h2")).to_have_text("新题记")
        expect(self.q("#bio-notes")).to_contain_text("校核人")
        expect(self.q("[data-bio=peer]")).to_have_count(0)
        expect(self.q("[data-bio=review]")).to_have_count(0)
        self.choose_network_option("#bio-person", "摄影志愿者")
        expect(self.q("[data-bio=review]")).to_be_visible()
        expect(self.q("[data-life-source=renewed]")).to_have_count(0)

    def test_life_disabled_plugins_history_and_no_fallback_to_another_person(self):
        self.life_example()
        self.nav("diary")
        self.q("#at").fill("2026-12-14")
        expect(self.q("#time-ribbon")).to_be_visible()
        self.nav("life")
        expect(self.q(".bio-empty")).to_contain_text("没有可见人物")
        expect(self.q("[data-bio=add]")).to_have_count(0)
        self.q("#time-ribbon [data-action=today]").click()
        expect(self.q("[data-life-source]")).to_have_count(7)
        self.nav("plugin")
        self.q("[data-enable=diary]").uncheck()
        expect(self.q(".nav-item[data-id=diary]")).to_have_count(0)
        self.nav("life")
        expect(self.q(".bio-warning")).to_contain_text("停用")
        expect(self.q("[data-life-source]")).to_have_count(1)
        expect(self.q("[data-bio=record]")).to_have_count(0)
        expect(self.q("[data-bio=review]")).to_have_count(0)
        self.nav("plugin")
        self.q("[data-enable=contacts]").uncheck()
        expect(self.q(".nav-item[data-id=life]")).to_have_count(0)
        expect(self.q(".nav-item[data-id=network]")).to_have_count(0)

    def test_life_clock_advance_removes_a_role_without_hiding_the_original(self):
        from datetime import timedelta

        restorer = self.life_example()
        recorder = (
            self.q("#bio-person option")
            .filter(has_text="记录者")
            .get_attribute("value")
        )
        self.session.request(
            {
                "op": "work",
                "head": self.session.store.read().head,
                "config": self.session.config,
                "input": {
                    "action": "save_relation",
                    "left": restorer,
                    "right": recorder,
                    "label": "同席核对",
                    "matter": "旧书修复",
                    "symmetric": True,
                    "evidence": ["life-demo-check"],
                    "until": (NOW + timedelta(minutes=3)).isoformat(),
                    "token": "new-term",
                },
            }
        )
        self.q("[data-action=reload]").click()
        line = self.q("[data-life-source=life-demo-check]")
        expect(line).to_contain_text("同席核对")
        head = self.session.store.read().head
        self.session.clock = lambda: NOW + timedelta(minutes=5)
        self.q("[data-life-open=life-demo-check]").click()
        expect(self.q(".original")).to_contain_text("侧光复查")
        expect(line).not_to_contain_text("同席核对")
        expect(self.q("#bio-notes")).not_to_contain_text("记录者")
        self.assertEqual(self.session.store.read().head, head)

    def delay_reply(self, op):
        """功能名：暂停第一份指定操作的回执。
        适用条件：当前测试有独立的合成会话。
        子功能：待真实处理完成才挂起一次响应，返回到达和放行信号。
        不适用条件：不阻塞后续请求，不改动结果。
        """
        request = self.session.request
        seen, send = threading.Event(), threading.Event()
        self.addCleanup(send.set)

        def delayed(data):
            """功能名：按类型延迟响应。适用条件：会话正在执行本轮合成请求。
            子功能：先调用原处理器，只在第一次匹配后限时等待。不适用条件：不持有业务锁等待浏览器。
            """
            result = request(data)
            if data["op"] == op and not seen.is_set():
                seen.set()
                send.wait(15)
            return result

        self.session.request = delayed
        return seen, send

    def test_life_late_original_cannot_overwrite_new_diary_draft(self):
        """功能名：防止早先请求的原文覆盖新日记。
        适用条件：原件详情尚未返回，使用者已转去填写人物经历。
        子功能：延迟交付详情，恢复后添加角色，核对新标题仍在且没有显示旧原件。
        不适用条件：不推断已关闭表单的内容可以恢复。
        """
        self.life_example()
        seen, send = self.delay_reply("detail")
        self.q("[data-life-open=life-demo-scan]").click()
        self.assertTrue(seen.wait(4))
        try:
            self.diary_draft()
            with self.page.expect_response(
                lambda r: r.request.post_data_json["op"] == "detail"
            ):
                send.set()
        finally:
            send.set()
        # Perform another operation after the pending browser task has settled.
        self.q("[data-add-person]").click()
        expect(self.q("#panel [name=title]")).to_have_value("一起查缺页")
        expect(self.q(".original")).to_have_count(0)

    def test_life_late_save_cannot_dismiss_a_different_form(self):
        """功能名：核对人物日记在等待写入回执时的操作范围。
        适用条件：已提交日记和角色，回执稍后才到达。
        子功能：尝试退出，核对保存期间保持原面板，成功后只关闭该表单，新开的表单为空。
        不适用条件：不把推迟回执视为撤销写入或写入失败。
        """
        self.life_example()
        self.diary_draft()
        seen, send = self.delay_reply("work")
        self.button("保存日记与角色")
        self.assertTrue(seen.wait(4))
        try:
            self.page.keyboard.press("Escape")
            expect(self.q("#panel form[aria-busy=true]")).to_be_visible()
            expect(self.q("#panel .panel-head button")).to_be_disabled()
        finally:
            send.set()
        expect(self.q("#panel")).not_to_be_visible()
        expect(self.q("#bio-notes h2")).to_have_text("一起查缺页")
        self.q("[data-bio=record]").click()
        expect(self.q("#panel [name=title]")).to_have_value("")

    def test_life_stale_writer_keeps_typed_words_only_until_dialog_is_closed(self):
        self.life_example()
        self.diary_draft()
        self.session.request(
            {
                "op": "work",
                "head": self.session.store.read().head,
                "config": self.session.config,
                "input": {
                    "action": "save_person",
                    "name": "另一张卡",
                    "token": "other",
                },
            }
        )
        head = self.session.store.read().head
        self.button("保存日记与角色")
        draft = self.q("#net-draft")
        expect(draft).to_be_visible()
        self.assertIn("两位沈青各自核对", draft.input_value())
        self.assertIn("初校", draft.input_value())
        self.assertNotIn("古籍修复师", draft.input_value())
        expect(self.q("#panel [type=submit]")).to_have_count(0)
        self.page.keyboard.press("Escape")
        expect(self.q("#net-draft")).to_have_count(0)
        expect(self.q("#bio-person option").filter(has_text="另一张卡")).to_have_count(
            1
        )
        self.assertEqual(head, self.session.store.read().head)

    def test_life_dense_page_counts_same_titles_and_shared_source_navigation(self):
        from lingshu.kernel import Change, Horizon, Note
        from lingshu.plugins.contact_records import Experience, Relation, annotate

        first = self.life_example()
        second = (
            self.q("#bio-person option")
            .filter(has_text="摄影志愿者")
            .get_attribute("value")
        )
        e = self.session.engine()
        view = e.snapshot(Horizon(NOW, NOW))
        batch = []
        for i in range(25):
            k = f"line-{i:02d}"
            note = Note(
                k,
                "diary",
                "event",
                "合校页码",
                f"第 {i + 1} 行",
                "合校",
                NOW,
                k,
                origin="observed",
            )
            batch.extend(
                [
                    Change("add", note=note),
                    annotate(view, k, Experience(first, k, "合校", "校核人", "校勘")),
                ]
            )
        for i in range(18):
            rel = Relation(first, second, f"核对第{i}处", "合校", False, ("line-24",))
            batch.append(annotate(view, f"role-{i}", rel))
        e.submit(tuple(batch), expected=view.head, known=NOW, token="extra")
        self.q("[data-action=reload]").click()
        expect(self.q("#bio-summary")).to_contain_text("32 条")
        self.q("#bio-filter [name=topic]").select_option(label="校勘")
        self.q("#bio-filter [type=submit]").click()
        expect(self.q("#bio-pages")).to_contain_text("同组待续")
        expect(self.q("[data-life-source]")).to_have_count(24)
        self.assertEqual(len(set(self.q(".lt-title").all_text_contents())), 24)
        self.q("[data-bio=next]").click()
        expect(self.q("#bio-pages")).to_contain_text("承上页")
        expect(self.q("[data-life-source]")).to_have_count(1)
        expect(self.q("#bio-notes")).to_contain_text("关系依据 × 18")
        expect(self.q("#bio-notes")).to_contain_text("19 种")
        self.q("[data-bio=peer]").click()
        expect(self.q("#bio-person")).to_have_value(second)
        expect(self.q("#bio-notes")).to_contain_text("line-24")
        self.q("[data-bio=peer]").click()
        expect(self.q("#bio-person")).to_have_value(first)
        expect(self.q("[data-life-source=line-24]")).to_have_attribute(
            "aria-pressed", "true"
        )
        self.q("[data-bio=open]").click()
        expect(self.q("#panel .original")).to_have_text("第 25 行")
        self.q("#net-backlinks summary").click()
        expect(self.q("#net-backlinks .net-ref")).to_have_count(16)
        self.q("#net-backlinks").get_by_role("button", name="下一页").click()
        expect(self.q("#net-backlinks .net-ref")).to_have_count(2)

    def test_life_start_from_diary_create_first_card_and_attach_without_name_matching(
        self,
    ):
        self.nav("diary")
        self.q(".list-filters [data-id=life]").click()
        expect(self.q(".bio-empty")).to_contain_text("先建立一张人物卡")
        self.button("新建人物")
        self.q("#panel [name=name]").fill("我")
        self.q("#panel [name=caption]").fill("合成人物")
        self.button("建立人物卡")
        expect(self.q("#bio-summary")).to_contain_text("0 条")
        self.nav("home")
        self.button("逐条看")
        self.q('.entry[data-id="home"]').click()
        self.q("#life-backlinks summary").click()
        self.button("为这篇原文标注人物")
        self.choose_network_option("#panel [name=owner]", "合成人物")
        self.q("#panel [name=topic]").fill("行程")
        self.q("#panel [name=role]").fill("报平安的人")
        self.button("关联到人物")
        expect(self.q("#bio-summary")).to_contain_text("1 条")
        expect(self.q("[data-life-source=home]")).to_contain_text("报平安的人")
        expect(self.q("#bio-tree")).not_to_contain_text("我到家了。")

    def prepare_map_records(self):
        from datetime import timedelta

        from lingshu.kernel import Change, Note

        when = NOW - timedelta(minutes=10)
        engine = self.session.engine()

        def note(key, title, part="diary", at=when, **kwargs):
            return Note(
                key,
                part,
                {"diary": "event", "library": "claim", "contacts": "profile"}[part],
                title,
                "合成原文 " + key,
                "合成校样",
                at,
                key,
                origin="observed",
                **kwargs,
            )

        def fact(key, title, *paths):
            return note(key, title, "library", paths=paths)

        notes = (
            note("map-base", "旧底稿"),
            note("map-old", "旧校样", paths=(("map-base",),)),
            note("map-expired", "临时签收单", until=NOW - timedelta(minutes=5)),
            fact("map-history", "按旧版复核", ("map-old", "map-expired")),
            note("map-arch", "归档凭据"),
            fact("map-proof", "依据仅存于归档", ("map-arch",)),
            note("map-twin-a", "同一张单据"),
            note("map-twin-b", "同一张单据"),
            fact("map-twins", "有两张同名单据", ("map-twin-a",), ("map-twin-b",)),
            fact("map-other", "另有当前凭据", ("map-arch",), ("map-twin-a",)),
            note("map-p1", "合成隐匿甲", "contacts"),
            note("map-p2", "合成隐匿乙", "contacts"),
            note("map-no", "合成隐匿反证", "contacts", against=("map-mask",)),
            fact("map-mask", "联系记录支持的判断", ("map-p1", "map-p2")),
        )
        engine.submit(
            tuple(Change("add", note=n) for n in notes),
            expected=self.session.store.read().head,
            known=when,
            token="canvas-fixtures",
        )
        engine.submit(
            (
                Change("archive", "map-arch"),
                Change("change", "map-old", note("map-new", "新校样", at=NOW)),
            ),
            expected=self.session.store.read().head,
            known=NOW,
            token="replace-map-edition",
        )
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()

    def test_map_older_editions_are_read_only_endpoints(self):
        self.prepare_map_records()
        head = self.session.store.read().head
        self.nav("map")
        self.q("#map-topic").select_option("map-history")
        expect(self.q(".gate.missing")).to_have_count(1)
        expect(self.q(".map-card.history-ref")).to_have_count(2)
        expect(self.q('#world [data-id="map-expired"]')).to_contain_text("已到期")
        expect(self.q('#map-topic option[value="map-old"]')).to_have_count(0)
        expect(
            self.q('#world [data-id="map-new"], #world [data-id="map-base"]')
        ).to_have_count(0)
        self.button("试算遗忘")
        expect(self.q("#world [data-history-ref][data-mask]")).to_have_count(0)
        self.q('#world [data-history-ref][data-id="map-old"]').click()
        expect(self.q("#panel .original")).to_have_text("合成原文 map-old")
        expect(
            self.q("#panel [data-action=withdraw], #panel [data-action=focus]")
        ).to_have_count(0)
        self.assertEqual(self.session.store.read().head, head)

    def test_map_archive_keeps_support_distinct_from_retrieval(self):
        self.prepare_map_records()
        self.nav("map")
        self.q("#map-topic").select_option("map-proof")
        expect(self.q(".gate.restricted[data-focus=map-proof]")).to_contain_text(
            "调阅受限"
        )
        expect(self.q(".map-card.target")).to_contain_text("调阅受限")
        self.button("按预算复核")
        expect(self.q("#review-plan")).to_contain_text("无法从当前可取用")
        self.page.keyboard.press("Escape")
        self.q("#map-topic").select_option("map-other")
        expect(self.q(".gate.restricted[data-focus=map-other]")).to_have_count(1)
        expect(self.q(".gate.clear[data-focus=map-other]")).to_have_count(1)
        expect(self.q(".map-card.target")).not_to_contain_text("调阅受限")

    def test_map_hidden_support_and_objections_remain_distinct(self):
        self.prepare_map_records()
        self.nav("plugin")
        self.q("[data-enable=contacts]").uncheck()
        expect(self.q(".nav-item[data-id=contacts]")).to_have_count(0)
        self.nav("map")
        self.q("#map-topic").select_option("map-mask")
        expect(self.q("#world .gap")).to_have_count(2)
        expect(self.q("#world")).to_contain_text("2 项依据不可见")
        expect(self.q("#world")).to_contain_text("反证不可见")
        expect(self.q("#world [data-history-ref]")).to_have_count(0)
        rendered = self.q(".board").inner_html()
        for hidden in ("map-p1", "map-p2", "map-no", "合成隐匿"):
            self.assertNotIn(hidden, rendered)

    def test_map_same_title_and_keyboard_route(self):
        self.prepare_map_records()
        self.nav("map")
        self.q("#map-topic").select_option("map-twins")
        labels = (
            self.q("#map-topic option").filter(has_text="同一张单据").all_inner_texts()
        )
        self.assertEqual(len(set(labels)), 2)
        for key in ("map-twin-a", "map-twin-b"):
            expect(self.q(f'#world [data-id="{key}"]')).to_contain_text(key)
        self.q(".gate").first.focus()
        self.page.keyboard.press("Enter")
        expect(self.q("#map-routes button")).to_be_focused()
        self.page.keyboard.press("Enter")
        expect(self.q("#world .target")).to_be_focused()
        self.q(".gate").first.press("Home")
        expect(self.q("#world .target")).to_be_focused()

    def test_map_mobile_simulation_updates_the_same_routes(self):
        self.page.set_viewport_size({"width": 375, "height": 810})
        head = self.session.store.read().head
        self.nav("map")
        self.button("试算遗忘")
        near = self.q('#map-near [data-id="same"]')
        near.click()
        expect(near).to_contain_text("还原")
        expect(near).to_be_focused()
        expect(self.q('[data-mask="same"]')).to_have_attribute("aria-pressed", "true")
        expect(self.q("#map-near")).to_contain_text("试算中断")
        expect(self.q(".gate.missing")).to_have_count(1)
        self.button("清空试算")
        expect(self.q("#map-near")).not_to_contain_text("试算中断")
        expect(near).to_contain_text("移去")
        expect(self.q(".gate.missing")).to_have_count(0)
        self.assertEqual(self.session.store.read().head, head)

    def test_book_then_exhibition_can_both_load_with_existing_people(self):
        book = self.life_example()
        self.nav("network")
        expect(self.q("[data-net=example]")).to_be_visible()
        self.button("载入虚构示例")
        expect(self.q("#net-inspector .net-id")).to_contain_text("策展人")
        expect(self.q("#net-map [data-contact-relation]")).to_have_count(6)
        expect(self.q("[data-net=example]")).to_have_count(0)
        self.nav("life")
        expect(self.q("#bio-person")).to_have_value(book)
        expect(self.q("[data-life-source]")).to_have_count(7)
        expect(self.q("[data-bio=example]")).to_have_count(0)

    def test_exhibition_then_book_preserves_people_and_only_loads_once(self):
        self.network_example()
        start = self.q("#net-controls [name=start]").input_value()
        self.life_example()
        expect(self.q("[data-bio=example]")).to_have_count(0)
        self.nav("network")
        expect(self.q("#net-controls [name=start]")).to_have_value(start)
        expect(self.q("#net-map [data-contact-relation]")).to_have_count(6)
        expect(self.q("[data-net=example]")).to_have_count(0)
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("life")
        expect(self.q("#bio-person")).to_be_visible()
        expect(self.q("[data-bio=example]")).to_have_count(0)

    def test_atlas_first_screen_counts_and_cross_component_bands(self):
        self.page.goto("about:blank")
        self.page.goto(self.http.origin + "/")
        expect(self.q(".atlas-context")).to_contain_text("24 条记忆")
        expect(self.q("[data-atlas-event]")).to_have_count(7)
        expect(self.q("#atlas-notes h3")).to_have_text("周报交接")
        expect(self.q(".atlas-note")).to_have_count(6)
        edges = self.q(".atlas-bands path")
        expect(edges).to_have_count(11)
        for part, n in [("library", 3), ("contacts", 3), ("diary", 18)]:
            expect(self.q(f"[data-atlas-part={part}]")).to_contain_text(f"{n} 条")
            values = self.q(f"[data-atlas-link={part}]").evaluate_all(
                "list=>list.map(x=>Number(x.dataset.count))"
            )
            self.assertEqual(sum(values), n)
            expect(self.q(f"[data-rhythm-count={part}]")).to_have_text(str(n))
        expect(self.q("#atlas-scope")).not_to_contain_text("保留读回与内容核对")
        self.q(".atlas-note[data-id=delivery]").click()
        expect(self.q(".original")).to_contain_text("保留读回与内容核对")
        self.page.keyboard.press("Escape")
        self.q(".atlas-jump button").click()
        expect(self.q("#map-topic")).to_have_value("delivery")
        expect(self.q(".gate")).to_have_count(2)

    def test_atlas_day_filter_has_no_effect_on_the_evidence_horizon(self):
        head = self.session.store.read().head
        self.nav("atlas")
        for date, count in [(12, 11), (13, 0), (14, 4), (15, 9)]:
            expect(self.q(f'[data-rhythm-day="2026-12-{date}"]')).to_have_attribute(
                "data-total", str(count)
            )
        self.q('[data-rhythm-day="2026-12-15"]').click()
        self.q("[data-atlas-part=library]").click()
        expect(self.q("#atlas-filters")).to_contain_text("图书馆 · 2 条")
        expect(self.q("[data-atlas-event]")).to_have_count(2)
        self.q("[data-atlas-event]").filter(has_text="周报交接").click()
        expect(self.q(".atlas-note")).to_have_count(1)
        expect(self.q("#at")).to_have_value("2026-12-15")
        self.q(".atlas-jump button").click()
        expect(self.q(".gate")).to_have_count(2)
        expect(self.q("#world [data-id=rule]")).to_be_visible()
        self.nav("atlas")
        self.q('[data-rhythm-day="2026-12-13"]').click()
        expect(self.q(".atlas-bands path, .atlas-note")).to_have_count(0)
        expect(self.q("#atlas-flows")).to_contain_text("此范围没有记录")
        self.q("[data-atlas-reset]").press("Enter")
        expect(self.q(".atlas-note")).to_have_count(6)
        self.assertEqual(self.session.store.read().head, head)

    def test_atlas_month_keyboard_and_out_of_window_reset(self):
        self.nav("atlas")
        self.q('[data-rhythm-span="30"]').click()
        expect(self.q(".rh-day")).to_have_count(30)
        last = self.q('[data-rhythm-day="2026-12-15"]')
        last.press("ArrowLeft")
        expect(self.q('[data-rhythm-day="2026-12-14"]')).to_be_focused()
        self.page.keyboard.press("Enter")
        expect(self.q("#atlas-filters")).to_contain_text("2026.12.14 · 4 条")
        self.q('[data-rhythm-day="2026-11-16"]').click()
        expect(self.q("#atlas-filters")).to_contain_text("0 条")
        self.q('[data-rhythm-span="7"]').click()
        expect(self.q(".rh-day")).to_have_count(7)
        expect(self.q("[data-atlas-reset]")).to_be_hidden()
        expect(self.q("[data-atlas-event]")).to_have_count(7)

    def test_atlas_historical_edition_and_return_to_live(self):
        self.nav("atlas")
        self.button("前一天")
        expect(self.q("#at")).to_have_value("2026-12-14")
        self.q("#as-known").check()
        expect(self.q("#time-ribbon")).to_contain_text("截至 2026.12.14")
        self.q("[data-atlas-event]").filter(has_text="读书会").click()
        expect(self.q(".atlas-note[data-id=club-old]")).to_contain_text("原定三点")
        expect(self.q(".atlas-note[data-id=club], [data-action=new]")).to_have_count(0)
        self.button("回到今天")
        expect(self.q("#at")).to_have_value("2026-12-15")
        self.q("[data-atlas-event]").filter(has_text="读书会").click()
        expect(self.q(".atlas-note[data-id=club-old]")).to_have_count(0)
        expect(self.q(".atlas-note[data-id=club]")).to_be_visible()

    def test_atlas_locate_card_and_open_people_views(self):
        self.button("逐条看")
        self.q(".entry[data-id=home]").click()
        self.button("在全景中定位")
        expect(self.q(".atlas-note[aria-current=true]")).to_have_attribute(
            "data-id", "home"
        )
        expect(self.q("#atlas-notes h3")).to_have_text("今天报到")
        self.q(".atlas-note[aria-current=true]").click()
        expect(self.q(".original")).to_have_text("我到家了。")
        self.page.keyboard.press("Escape")
        self.button("按人物读日记")
        expect(self.q(".nav-item[data-id=life]")).to_have_attribute(
            "aria-current", "page"
        )
        self.nav("atlas")
        self.button("查看联系人关系")
        expect(self.q(".nav-item[data-id=network]")).to_have_attribute(
            "aria-current", "page"
        )

    def test_atlas_narrow_view_keyboard_and_pagination(self):
        self.page.set_viewport_size({"width": 320, "height": 760})
        self.nav("atlas")
        row = self.q("[data-atlas-event]").filter(has_text="文件交付")
        row.press("Enter")
        expect(self.q("#atlas-notes")).to_be_focused()
        expect(self.q(".atlas-note")).to_have_count(6)
        self.button("下一页记忆")
        expect(self.q(".atlas-note")).to_have_count(3)
        expect(self.q(".atlas-note[data-id=test-1]")).to_be_visible()
        self.button("上一页记忆")
        self.q("[data-atlas-back]").press("Enter")
        expect(row).to_be_focused()
        self.assertLessEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 320
        )

    def test_atlas_paged_events_ignore_inactive_editions_and_raw_markup(self):
        from lingshu.kernel import Change, Note

        engine = self.session.engine()
        strange = "<strong>本地事项</strong>"
        engine.submit(
            (
                Change(
                    "add",
                    note=Note(
                        "extra-atlas",
                        "diary",
                        "event",
                        "补充记录",
                        "合成原文",
                        strange,
                        NOW,
                        "local",
                        origin="observed",
                    ),
                ),
            ),
            expected=self.session.store.read().head,
            known=NOW,
            token="atlas-page",
        )
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("atlas")
        expect(self.q("[data-atlas-event]")).to_have_count(7)
        expect(self.q(".atlas-right")).to_contain_text(strange)
        expect(self.q(".atlas-right strong")).to_have_count(0)
        self.button("下一页事项")
        expect(self.q("[data-atlas-event]")).to_have_count(1)
        expect(self.q("#atlas-notes h3")).to_have_text("文件交付")
        self.button("上一页事项")
        expect(self.q("[data-atlas-event]")).to_have_count(7)

    def test_atlas_disabling_plugins_clears_selection_and_totals(self):
        self.nav("atlas")
        self.q("[data-atlas-part=contacts]").click()
        expect(self.q("#atlas-filters")).to_contain_text("联系人 · 3 条")
        self.nav("plugin")
        for part in ("contacts", "library", "diary"):
            self.q(f"[data-enable={part}]").uncheck()
            expect(self.q(f".nav-item[data-id={part}]")).to_have_count(0)
            if part == "contacts":
                self.nav("atlas")
                expect(
                    self.q("[data-atlas-part=contacts], [data-rhythm-count=contacts]")
                ).to_have_count(0)
                expect(self.q(".atlas-context")).to_contain_text("21 条记忆")
                expect(self.q("#atlas-scope")).not_to_contain_text("小满负责复核周报")
                expect(self.q("[data-atlas-reset]")).to_be_hidden()
                self.nav("plugin")
        self.nav("atlas")
        expect(self.q("#atlas-flows")).to_contain_text("尚未启用记忆部件")
        expect(
            self.q(".atlas-note, .atlas-bands path, [data-action=new]")
        ).to_have_count(0)
        self.q("#atlas-flows [data-id=plugin]").click()
        expect(self.q("[data-enable=diary]")).not_to_be_checked()

    def test_atlas_first_entry_in_empty_local_session(self):
        from lingshu.adapters.journal import MemoryStore
        from lingshu.kernel import Scope

        self.http.session = Session(
            MemoryStore(Scope("example", "local")), clock=lambda: NOW
        )
        self.page.reload()
        expect(self.q("#at")).to_have_value("2026-12-15")
        self.nav("atlas")
        expect(self.q("#atlas-notes")).to_be_hidden()
        self.button("前一天")
        expect(self.q("#atlas-flows")).to_contain_text("还没有可见记忆")
        expect(self.q("[data-action=new]")).to_have_count(0)
        self.button("回到今日全景")
        self.button("记下第一笔")
        self.q("[name=part]").select_option("diary")
        self.q("[name=kind]").select_option("event")
        self.q("[name=title]").fill("运回一箱书")
        self.q("[name=body]").fill("合成读书记录")
        self.q("[name=event]").fill("读书分享")
        self.submit()
        expect(self.q("#atlas-notes h3")).to_have_text("读书分享")
        expect(self.q(".atlas-bands path")).to_have_attribute("data-count", "1")
        self.q(".atlas-note").click()
        expect(self.q(".original")).to_have_text("合成读书记录")

    def test_atlas_waits_for_editor_then_expires_without_journal_change(self):
        from datetime import timedelta

        from lingshu.kernel import Change, Note

        self.session.engine().submit(
            (
                Change(
                    "add",
                    note=Note(
                        "temporary",
                        "diary",
                        "event",
                        "临时材料",
                        "短期观察",
                        "临时事项",
                        NOW,
                        "local",
                        origin="observed",
                        until=NOW + timedelta(seconds=6),
                    ),
                ),
            ),
            expected=self.session.store.read().head,
            known=NOW,
            token="atlas-expiry",
        )
        head = self.session.store.read().head
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("atlas")
        expect(self.q(".atlas-context")).to_contain_text("25 条记忆")
        self.edit_new("diary", "event", "暂不保存", "草稿原文", "起草")
        self.session.clock = lambda: NOW + timedelta(seconds=10)
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(self.q("[name=body]")).to_have_value("草稿原文")
        self.page.keyboard.press("Escape")
        expect(self.q(".atlas-context")).to_contain_text("24 条记忆")
        expect(self.q("#atlas-flows")).not_to_contain_text("临时事项")
        self.assertEqual(self.session.store.read().head, head)

    def test_atlas_late_entry_counts_once_on_the_beijing_occurrence_day(self):

        from lingshu.kernel import Change, Note

        # UTC Dec 12, Beijing Dec 13, learned on Dec 15. All three dates differ.
        observed = datetime(2026, 12, 12, 16, 30, tzinfo=UTC)
        late = Note(
            "late-diagram",
            "diary",
            "event",
            "清早补录",
            "合成补记原文",
            "夜班交接",
            observed,
            "local",
            origin="observed",
        )
        self.session.engine().submit(
            (Change("add", note=late),),
            expected=self.session.store.read().head,
            known=NOW,
            token="atlas-backfill",
        )
        self.page.reload()
        expect(self.q(".hero-copy")).to_be_visible()
        self.nav("atlas")
        for day, n in [(12, 11), (13, 1), (15, 9)]:
            expect(self.q(f'[data-rhythm-day="2026-12-{day}"]')).to_have_attribute(
                "data-total", str(n)
            )
        self.q('[data-rhythm-day="2026-12-13"]').click()
        expect(self.q(".atlas-note")).to_have_count(1)
        expect(self.q(".atlas-note")).to_have_attribute("data-id", "late-diagram")
        expect(self.q(".atlas-note")).to_contain_text("00:30")
        self.button("前一天")
        expect(self.q("#at")).to_have_value("2026-12-14")
        expect(self.q('[data-rhythm-day="2026-12-13"]')).to_have_attribute(
            "data-total", "1"
        )
        self.q("#as-known").check()
        expect(self.q("#time-ribbon")).to_contain_text("截至 2026.12.14")
        expect(self.q('[data-rhythm-day="2026-12-13"]')).to_have_attribute(
            "data-total", "0"
        )
        expect(self.q("#atlas-scope")).not_to_contain_text("夜班交接")

    def _plan_example(self):
        """功能名：在浏览器载入日程练习。
        适用条件：合成空间，内置三部件已开启。
        子功能：经菜单加载并等到原件可操作。
        不适用条件：不替代新建空库流程。
        """
        self.nav("planner")
        self.button("载入书展示例")
        expect(self.q("[data-edit=book-proof]").first).to_be_visible()
        expect(self.q("[data-example]")).to_have_count(0)

    def test_planner_calendar_and_matrix(self):
        """功能名：核对月历和四象限共用同一条记录。
        适用条件：同一承诺有准备时间和单独期限。
        子功能：检查周一开周、翻月、今天、选中日、象限分布及优先级筛选。
        不适用条件：日期节点合计不能用作任务数。
        """
        self._plan_example()
        expect(self.q(".pl-week").first).to_have_text("一")
        expect(self.q(".pl-date").first).to_have_attribute("data-day", "2026-11-30")
        self.button("下个月")
        expect(self.q("#pl-month")).to_have_value("2027-01")
        self.button("今天")
        expect(self.q(".pl-date.is-today")).to_have_attribute("aria-pressed", "true")
        self.q('[data-day="2026-12-16"]').click()
        expect(self.q(".pl-day-list [data-edit=book-box]")).to_contain_text("计划")
        self.q('[data-day="2026-12-18"]').click()
        expect(self.q(".pl-day-list [data-edit=book-box]")).to_contain_text("截止")
        self.q("[data-tab=matrix]").click()
        expect(self.q(".pl-zone")).to_have_count(4)
        expect(self.q("[data-edit=book-box]")).to_have_count(1)
        for n, key in enumerate(("proof", "show", "print", "files"), 1):
            expect(
                self.q(f"[data-quadrant='{n}'] [data-edit=book-{key}]")
            ).to_have_count(1)
        self.q("[data-priority='1']").click()
        expect(self.q("[data-edit=book-files]")).to_have_count(0)
        self.button("清空筛选")
        expect(self.q("[data-edit=book-files]")).to_have_count(1)

    def test_planner_empty_new_and_clear(self):
        """功能名：从空库创建并改期一条承诺。
        适用条件：普通本机空间，期间刷新浏览器。
        子功能：新建两种时间，改到截止后显示缺口，解除安排确认原件与期限仍在。
        不适用条件：不会自动结案或借用示例。
        """
        self._recall_store()
        self.nav("planner")
        expect(self.q("[data-example]")).to_have_count(0)
        self.q('[data-day="2026-12-17"]').click()
        self.button("新建安排")
        form = self.q("#plan-editor")
        form.locator("[name=title]").fill("寄出 <样稿> & 清单")
        form.locator("[name=event]").fill("年会")
        form.locator("[name=kind]").select_option("promise")
        form.locator("[name=due]").fill("2026-12-19T12:00")
        form.locator("[name=owner]").fill("甲组")
        expect(form.locator("[name=day]")).to_have_value("2026-12-17")
        self.button("创建安排")
        expect(self.q(".pl-day-list [data-edit]")).to_contain_text("寄出 <样稿> & 清单")
        self.page.reload()
        self.nav("planner")
        self.q("[data-tab=agenda]").click()
        expect(self.q(".pl-agenda .pl-entry")).to_have_count(2)
        self.q(".pl-agenda .pl-entry").first.click()
        form.locator("[name=day]").fill("2026-12-20")
        expect(form.locator("#pl-order")).to_contain_text("晚于")
        self.button("保存安排")
        expect(form).to_have_count(0)
        self.q("[data-tab=handoff]").click()
        expect(self.q("[data-row]")).to_contain_text("计划晚于截止")
        expect(self.q("[data-row]")).to_contain_text("2026-12-19 12:00")
        self.q("[data-edit]").click()
        self.button("解除安排")
        expect(form.locator(".pl-confirm")).to_be_visible()
        self.button("解除安排")
        expect(self.q("[data-row]")).to_contain_text("缺计划日")
        expect(self.q("[data-row]")).not_to_contain_text("2026-12-20")
        expect(self.q("[data-row]")).to_contain_text("2026-12-19 12:00")

    def test_planner_date_tree_and_handoff(self):
        """功能名：在工作树和交接表复用时间和责任筛选。
        适用条件：书展任务跨三层，时点由练习时钟提供。
        子功能：逐步收起、筛选当天、搜索责任人、保留上级，切换七日与交接复核。
        不适用条件：不能把筛选保留的祖先计入命中数。
        """
        self._plan_example()
        self.q("#pl-event").select_option("山海书展")
        self.q("[data-tab=tree]").click()
        expect(
            self.q('.pl-branch[data-level="2"] [data-edit=book-files]')
        ).to_have_count(1)
        self.q("[data-fold=book-show]").click()
        expect(self.q("[data-edit=book-files]")).to_have_count(0)
        self.q("[data-fold=book-show]").click()
        self.q("#pl-from").fill("2026-12-17")
        self.q("#pl-find").fill("明川")
        expect(self.q("#pl-count")).to_contain_text("1 /")
        expect(self.q("[data-edit=book-show]")).to_contain_text("上级任务")
        expect(self.q("[data-edit=book-labels]")).to_have_count(1)
        self.q("[data-tab=handoff]").click()
        expect(self.q("[data-row]")).to_have_count(1)
        self.q("#pl-period").select_option("week")
        expect(self.q("[data-row]")).to_have_count(2)
        self.q("[data-edit=book-labels]").click()
        self.q("#pl-package").click()
        expect(self.q("#bundle [name=topic]")).to_have_value("山海书展")
        self.button("日程交接表")
        expect(self.q(".pl-table")).to_be_visible()

    def test_planner_independent_report(self):
        """功能名：在页面验证结果的来源与单位。
        适用条件：声明目标十二件，复核人需另填独立来源。
        子功能：核对空读数、拒绝自验、同数异单位、真正符合与优先级变更。
        不适用条件：不验证外部仪器或人名真假。
        """
        self._plan_example()
        self.q("[data-tab=handoff]").click()
        row = self.q("[data-row=book-proof]")
        row.locator("[data-assess]").click()
        form = self.q("#plan-result")
        expect(form.locator("[name=value]")).to_have_value("")
        expect(form.locator("[name=unit]")).to_have_value("")
        form.locator("[name=value]").fill("12")
        form.locator("[name=unit]").select_option("千克")
        form.locator("[name=reviewer]").fill("小满")
        form.locator("[name=source]").fill("scale-7")
        self.button("保存实测")
        expect(self.q("#panel-message")).to_contain_text("复核人不能")
        form.locator("[name=reviewer]").fill("另组")
        self.button("保存实测")
        expect(row).to_contain_text("单位不符")
        row.locator("[data-assess]").click()
        form.locator("[name=value]").fill("12")
        form.locator("[name=unit]").select_option("件")
        form.locator("[name=reviewer]").fill("检查组")
        form.locator("[name=source]").fill("counter-4")
        self.button("保存实测")
        expect(row).to_contain_text("数量符合")
        row.locator("[data-edit]").click()
        self.q("#plan-editor [name=handled]").check()
        self.button("保存安排")
        expect(row).to_contain_text("已处理")
        expect(row).to_contain_text("数量符合")
        row.locator("[data-edit]").click()
        self.q("#plan-editor [name=owner]").fill("换班")
        self.button("保存安排")
        expect(self.q(".pl-confirm")).to_contain_text("须重新实测")
        self.button("保存安排")
        expect(row).to_contain_text("待实测")
        expect(row).not_to_contain_text("检查组")

    def test_planner_typed_entry_from_original(self):
        """功能名：从原件分配上级并设置验收条件。
        适用条件：另有相同题名、不同角色和事项的材料。
        子功能：查看可选原件，选择精确版本后从原件再进排期。
        不适用条件：不允许把规则放进现场实录列表。
        """
        self._plan_example()
        self.button("新建安排")
        form = self.q("#plan-editor")
        form.locator("[name=title]").fill("复验数量")
        form.locator("[name=event]").fill("山海书展")
        form.locator("[name=owner]").fill("甲组")
        form.locator("[name=parent]").select_option("book-show")
        form.locator("[name=verify]").check()
        expect(form.locator("[name=fact] option[value=book-rule]")).to_have_count(0)
        expect(form.locator("[name=rule] option[value=book-count]")).to_have_count(0)
        form.locator("[name=fact]").select_option("book-count")
        form.locator("[name=rule]").select_option("book-rule")
        form.locator("[name=unit]").select_option("件")
        form.locator("[name=value]").fill("10")
        self.button("创建安排")
        self.q(".pl-day-list [data-edit]").filter(has_text="复验数量").click()
        self.button("查看原件")
        expect(self.q("#panel h1")).to_contain_text("复验数量")
        self.button("安排日期")
        expect(form.locator("[name=value]")).to_have_value("10")
        expect(form.locator("[name=parent]")).to_have_value("book-show")

    def test_planner_stale_and_paused(self):
        """功能名：验证过期提交、停用与回看保护。
        适用条件：持有人正在编辑时另一会话撤回该原件。
        子功能：拒绝旧请求，不写残留，回看时不能编辑，暂停后无日历入口。
        不适用条件：不模拟外网账户权限。
        """
        from lingshu.kernel import Change

        self._plan_example()
        self.q(".pl-day-list [data-edit=book-table]").click()
        self.q("#plan-editor [name=owner]").fill("新负责人")
        receipt = self.session.engine().submit(
            (Change("withdraw", "book-table"),),
            expected=self.session.store.read().head,
            token="gone",
            known=self.session.now(),
        )
        self.button("保存安排")
        expect(self.q("#plan-editor")).to_have_count(0)
        expect(self.q("[data-edit=book-proof]").first).to_be_visible()
        expect(self.q("[data-edit=book-table]")).to_have_count(0)
        self.assertEqual(self.session.store.read().head, receipt.digest)
        self.nav("home")
        self.button("前一天")
        expect(self.q("#time-ribbon")).to_be_visible()
        self.nav("planner")
        expect(self.q("#main")).to_contain_text("退出历史回看")
        self.q("#time-ribbon [data-action=today]").click()
        expect(self.q("#pl-view")).to_be_visible()
        self.nav("plugin")
        self.q("[data-action=pause]").click()
        expect(self.q(".nav-item[data-id=planner]")).to_have_count(0)

    def test_planner_mobile_and_boundaries(self):
        """功能名：核验窄屏和刷新边界。
        适用条件：三百六十像素宽页面，宿主模拟跨日。
        子功能：切换五视图，核对未溢出，打开表单时保留输入，关闭后刷新到新日期。
        不适用条件：不要求后台系统通知。
        """
        from datetime import timedelta

        self.page.set_viewport_size({"width": 360, "height": 800})
        self._plan_example()
        for mode in ("agenda", "matrix", "tree", "handoff", "month"):
            self.q(f"[data-tab={mode}]").click()
            self.assertTrue(
                self.page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            )
        self.button("新建安排")
        self.q("#plan-editor [name=title]").fill("先不提交")
        self.session.clock = lambda: NOW + timedelta(days=1)
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(self.q("#plan-editor [name=title]")).to_have_value("先不提交")
        self.page.keyboard.press("Escape")
        expect(self.q(".is-today")).to_have_attribute("data-day", "2026-12-16")

    def test_planner_local_file_comparison(self):
        """功能名：在浏览器独立核对同数错件。
        适用条件：同一题名的排班文件只有场次顺序不同。
        子功能：先存标准件，核对错误件、正确件以及实际请求中未传文件名、排班行或场地。
        不适用条件：不代表内容的业务含义或提交身份已通过鉴定。
        """
        import hashlib

        self._plan_example()
        requests = []
        self.page.on("request", lambda req: requests.append(req.post_data or ""))
        self.q("[data-edit=book-proof]").first.click()
        form = self.q("#plan-editor")
        form.locator("[name=compare]").check()
        gold = "2027-01-01,北场\n2027-01-02,南场\n".encode()
        swapped = "2027-01-01,南场\n2027-01-02,北场\n".encode()
        form.locator("[data-sample]").set_input_files(
            {"name": "sample-1.csv", "mimeType": "text/csv", "buffer": gold}
        )
        expect(form.locator("[data-digest]")).to_have_text(
            hashlib.sha256(gold).hexdigest()
        )
        self.button("保存安排")
        expect(form).to_have_count(0)
        self.q("[data-tab=handoff]").click()
        row = self.q("[data-row=book-proof]")
        for raw, status in ((swapped, "样件不符"), (gold, "数量与样件相符")):
            row.locator("[data-assess]").click()
            result = self.q("#plan-result")
            result.locator("[name=reviewer]").fill("复核组")
            result.locator("[name=source]").fill("export")
            result.locator("[name=unit]").select_option("件")
            result.locator("[name=value]").fill("12")
            self.button("保存实测")
            expect(result).to_be_visible()
            result.locator("[data-sample]").set_input_files(
                {"name": "private.csv", "mimeType": "text/csv", "buffer": raw}
            )
            expect(result.locator("[data-digest]")).to_have_text(
                hashlib.sha256(raw).hexdigest()
            )
            self.button("保存实测")
            expect(row).to_contain_text(status)
        posted = "".join(requests)
        self.assertIn(hashlib.sha256(swapped).hexdigest(), posted)
        for value in ("sample-1.csv", "private.csv", "2027-01-01,", "2027-01-02,", "北场", "南场"):
            self.assertNotIn(value, posted)

    def test_planner_keyboard_and_single_part(self):
        """功能名：用键盘跨年并单独启用日记。
        适用条件：先有跨部件资料，再只看日记。
        子功能：方向键、翻页和回到今天保持焦点，关闭另两个部件后还能安排日记事件。
        不适用条件：不在只启用日记时创建额外类型的原件。
        """
        self._plan_example()
        self.q('[data-day="2026-12-31"]').click()
        self.page.keyboard.press("ArrowRight")
        expect(self.q(".pl-date:focus")).to_have_attribute("data-day", "2027-01-01")
        self.page.keyboard.press("PageDown")
        expect(self.q(".pl-date:focus")).to_have_attribute("data-day", "2027-02-01")
        self.page.keyboard.press("Home")
        expect(self.q(".pl-date:focus")).to_have_attribute("data-day", "2026-12-15")
        self.nav("plugin")
        self.q("[data-enable=contacts]").uncheck()
        expect(self.q(".nav-item[data-id=contacts]")).to_have_count(0)
        self.q("[data-enable=library]").uncheck()
        expect(self.q(".nav-item[data-id=library]")).to_have_count(0)
        self.nav("planner")
        expect(self.q("#planner [data-add]")).to_have_count(0)
        self.q("[data-edit=book-count]").click()
        self.q("#plan-editor [name=important]").select_option("important")
        self.button("保存安排")
        expect(self.q("#plan-editor")).to_have_count(0)
        self.q("[data-tab=matrix]").click()
        expect(self.q('[data-quadrant="2"] [data-edit=book-count]')).to_be_visible()
        expect(self.q("[data-edit=book-table]")).to_have_count(0)

    def test_planner_page_after_filter(self):
        """功能名：在四种列表跨页核对同一批工作。
        适用条件：八十五个没有日期的同事项任务，末页只有五条。
        子功能：按实际页码读齐所有编号，末页搜索首页命中，检查总数及窄屏。
        不适用条件：只验证浏览器分批绘制，不声称账本传输分页。
        """
        from lingshu.kernel import Note

        items = [
            Note(
                f"item-{j:03}",
                "library",
                "goal",
                f"交付第{j}组",
                "抽查",
                "进度",
                NOW,
                "fixture",
            )
            for j in range(85)
        ]
        self._recall_store(*items)
        self.nav("planner")
        self.page.set_viewport_size({"width": 375, "height": 780})
        for tab in ("matrix", "agenda", "tree", "handoff"):
            self.q(f"[data-tab={tab}]").click()
            collected = []
            while True:
                keys = self.q("#pl-body [data-edit]").evaluate_all(
                    "rows=>rows.map(r=>r.dataset.edit)"
                )
                self.assertLessEqual(len(keys), 40)
                collected.extend(keys)
                go = self.q("[data-step='1']")
                if go.is_disabled():
                    break
                go.click()
            self.assertEqual(collected, [n.id for n in items])
            self.assertTrue(
                self.page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            )
        self.q("#pl-find").fill("交付第0组")
        expect(self.q("#pl-count")).to_have_text("1 / 85 项")
        expect(self.q("#pl-body [data-edit]")).to_have_attribute(
            "data-edit", "item-000"
        )
        self.button("清空筛选")
        self.q("[data-pager=handoff] input").fill("3")
        self.page.keyboard.press("Tab")
        expect(self.q("[data-row]")).to_have_count(5)

    def _work_example(self):
        """功能名：从可视入口固定一条有验收的任务。
        适用条件：练习空间尚未载入书展资料。
        子功能：浏览预览、手动保存说明并等待重新读取。
        不适用条件：不在真实库生成任何人物与计划。
        """
        self.nav("working")
        self.q("#wm [data-example]").first.click()
        expect(self.q(".wm-title h2")).to_have_text("核对样书数量")
        expect(self.q(".wm-active")).to_have_text("预览任务")
        self.q("[data-brief]").first.click()
        self.q("#wm-brief [type=submit]").click()
        expect(self.q(".wm-active")).to_have_text("当前任务")
        expect(self.q(".wm-next")).to_contain_text("独立包装")

    def _work_send(self, index, number):
        """功能名：在界面给一位候选登记分工。
        适用条件：当前任务可用，候选名单含指定位置。
        子功能：输入预算，核对新单序号。
        不适用条件：不发出外部消息。
        """
        self.q(f"[data-assign='{index}']").click()
        self.q("#wm-send [name=minutes]").fill("15")
        self.q("#wm-send [type=submit]").click()
        expect(self.q(".wm-job").first).to_have_attribute("data-number", str(number))

    def test_working_open_reload_and_tree(self):
        """功能名：验证打开当前分支、切换时间索引与完整树。
        适用条件：已经明确固定子任务，期间预览另一目标。
        子功能：折叠与过滤不改任务，跨标签页重新打开保持明确选择，预览只读资料。
        不适用条件：不假设浏览器存有本地缓存。
        """
        self._work_example()
        self.q("[data-collapse=book-show]").click()
        expect(self.q(".wm-tree [data-view=book-proof]")).to_have_count(0)
        self.q("#wm-index input").fill("核对样书")
        expect(self.q(".wm-tree [data-view=book-show]")).to_be_visible()
        expect(self.q(".wm-tree [data-view=book-proof]")).to_be_visible()
        self.q("#wm-index input").fill("")
        self.q("[data-layout=dates]").click()
        expect(self.q("#wm-groups")).to_contain_text("后续计划")
        self.q("#wm-index [data-view=book-show]").click()
        expect(self.q(".wm-title h2")).to_have_text("完成书展布置")
        expect(self.q(".wm-active")).to_have_text("预览任务")
        self.page.goto(self.http.origin + "/")
        self.page.reload()
        expect(self.q(".wm-active")).to_have_text("当前任务")
        expect(self.q(".wm-title h2")).to_have_text("核对样书数量")
        self.q("[data-preview]").click()
        text = self.q(".wm-preview textarea").input_value()
        self.assertIn("book-proof", text)
        self.assertNotIn("往届目录", text)
        self.page.keyboard.press("Escape")
        self.q("[data-unpin]").click()
        self.q("#wm-clear").click()
        expect(self.q(".wm-active")).to_have_count(0)
        self.q("#wm-index [data-view=book-proof]").click()
        self.q("[data-pin]").click()
        expect(self.q(".wm-active")).to_have_text("当前任务")
        expect(self.q(".wm-why")).to_contain_text("避免")

    def test_working_reassign_late_and_independent(self):
        """功能名：在浏览器独立检查迟到回报不能接替新单。
        适用条件：第一个执行者和第二个执行者依次获得分工。
        子功能：观察交付范围，登记迟报、再收当前单并独立验收，检查日历仍未勾选处理。
        不适用条件：不评价真实协作者身份与劳动。
        """
        self._work_example()
        self._work_send(0, 1)
        self.q("[data-order]").click()
        text = self.q(".wm-preview textarea").input_value()
        self.assertIn("林青", text)
        self.assertNotIn("核对助手", text)
        self.assertNotIn('"value"', text)
        self.page.keyboard.press("Escape")
        self._work_send(1, 2)
        self.q(".wm-content details summary").click()
        for num in (1, 2):
            self.q(f"[data-number='{num}'] [data-collect]").click()
            self.q("#wm-return [name=summary]").fill(f"清点记录 {num}")
            self.q("#wm-return [name=source]").fill(f"delivered-{num}")
            self.q("#wm-return [type=submit]").click()
            expect(self.q(f"[data-number='{num}']")).to_contain_text(f"清点记录 {num}")
            if num == 1:
                expect(self.q("[data-number='1']")).to_contain_text("迟报留档")
                expect(self.q("[data-review]")).to_have_count(0)
        self.q("[data-review]").click()
        expect(self.q("#plan-result")).to_contain_text("第 2 单")
        self.q("#plan-result [name=reviewer]").fill("明川")
        self.q("#plan-result [name=source]").fill("check-sample")
        self.q("#plan-result [name=value]").fill("12")
        self.q("#plan-result [name=unit]").select_option("件")
        self.q("#plan-result [type=submit]").click()
        expect(self.q("[data-number='2']")).to_contain_text("数量符合")
        self.q(".wm-focus [data-plan]").click()
        expect(self.q("#plan-editor [name=handled]")).not_to_be_checked()
        expect(self.q("#plan-editor")).to_contain_text("数量符合")

    def test_working_follow_separate_from_calendar(self):
        """功能名：追踪当前事项不同分支的最新分工。
        适用条件：本次重新分工，日历上还有上一张单的实测。
        子功能：检查受阻、实测不符、通过与改派提示，按接手人检索并核对事项选择。
        不适用条件：不调阅其他事项的分工，不发起本机之外的操作。
        """
        self._work_example()
        self._work_send(0, 1)
        self.q("[data-layout=jobs]").click()
        group = self.q("#wm-groups")
        expect(group).to_contain_text("等回报")
        self.q("#wm-index input").fill("核对助手")
        expect(group).to_contain_text("没有符合条件的分工")
        self.q("#wm-index input").fill("林青")
        expect(group).to_contain_text("第 1 单 · 林青")
        self.q("[data-collect]").click()
        self.q("#wm-return [name=summary]").fill("交付清单")
        self.q("#wm-return [name=source]").fill("ledger-list")
        self.q("#wm-return [type=submit]").click()
        expect(group).to_contain_text("待复核与受阻")
        for value, outcome in (("11", "数值不符"), ("12", "数量符合")):
            self.q("[data-review]").click()
            self.q("#plan-result [name=reviewer]").fill("明川")
            self.q("#plan-result [name=source]").fill("desk-" + value)
            self.q("#plan-result [name=value]").fill(value)
            self.q("#plan-result [name=unit]").select_option("件")
            self.q("#plan-result [type=submit]").click()
            expect(self.q(".wm-next")).to_contain_text(outcome)
            expect(self.q(".wm-next.warn")).to_have_count(int(value == "11"))
        expect(group).to_contain_text("已复核相符")
        self._work_send(1, 2)
        expect(self.q(".wm-meta")).to_contain_text("本次分工未获独立确认")
        expect(group).to_contain_text("没有符合条件的分工")
        self.q("#wm-index input").fill("")
        expect(group).to_contain_text("第 2 单 · 核对助手")
        expect(group).not_to_contain_text("已复核相符")
        self.q("#wm-event").select_option("")
        expect(self.q(".wm-welcome")).to_contain_text("要继续哪件事")
        self.q("[data-topic='山海书展']").click()
        expect(self.q(".wm-active")).to_have_text("当前任务")
        expect(self.q(".wm-job").first).to_have_attribute("data-number", "2")

    def test_working_create_and_edit_from_calendar(self):
        """功能名：验证新建与日历的双向连接。
        适用条件：本人在空工作位置创建任务，填写可见文本和候选。
        子功能：子项自动预选父任务，当前项改派后必须显式复查，页面文字原样显示。
        不适用条件：不把输入内容解释为脚本或外部动作。
        """
        self._work_example()
        self.q("[data-child]").click()
        form = self.q("#plan-editor")
        expect(form.locator("[name=parent]")).to_have_value("book-proof")
        form.locator("[name=title]").fill("核对附件")
        form.locator("[name=owner]").fill("林青")
        form.locator("[type=submit]").click()
        expect(self.q(".wm-path")).to_contain_text("核对样书数量")
        expect(self.q(".wm-title h2")).to_have_text("核对附件")
        self.q("[data-brief]").first.click()
        brief = self.q("#wm-brief")
        brief.locator("[name=why]").fill("确保 <b>附件</b> 符合清单")
        brief.locator("[name=step]").fill("检查附件")
        brief.locator("[data-add=who]").click()
        brief.locator("[name=kind]").select_option("workflow")
        brief.locator("[name=person]").fill("质量组")
        brief.locator("[name=skill]").fill("附件比对")
        brief.locator("[data-add=need]").click()
        brief.locator("[data-lines=need] [name=kind]").select_option("measure")
        brief.locator("[name=ref]").select_option("book-proof")
        brief.locator("[type=submit]").click()
        expect(self.q(".wm-why")).to_contain_text("<b>附件</b>")
        expect(self.q(".wm-why span b")).to_have_count(0)
        expect(self.q(".wm-active")).to_have_text("当前任务")
        expect(self.q(".wm-needs")).to_contain_text("待验收")
        expect(self.q("[data-assign]")).to_have_count(0)
        self.q(".wm-needs [data-view]").click()
        expect(self.q(".wm-title h2")).to_have_text("核对样书数量")
        self.q("[data-calendar]").first.click()
        self.q("[data-edit=book-proof]").first.click()
        self.q("[data-action=work-item]").click()
        expect(self.q(".wm-active")).to_have_text("预览任务")
        self.q("[data-pin]").click()
        expect(self.q(".wm-active")).to_have_text("当前任务")
        self.q(".wm-focus [data-plan]").click()
        form.locator("[name=owner]").fill("新负责人")
        form.locator("[type=submit]").click()
        expect(self.q(".wm-chip")).to_have_text("需重新核对")
        self.q("[data-brief]").first.click()
        brief.locator("[type=submit]").click()
        expect(self.q(".wm-chip")).to_have_text("可以继续")

    def test_working_mobile_wait_and_cancel(self):
        """功能名：检查窄屏交互、收回分工与等待条件。
        适用条件：合成手机窗口，已有实际任务说明。
        子功能：复查三种窄屏宽度、收回后关单、手动等待和日期切换。
        不适用条件：不宣称通过真实手机或读屏软件验收。
        """
        self.page.set_viewport_size({"width": 375, "height": 780})
        self._work_example()
        self._work_send(1, 1)
        self.q("[data-cancel]").click()
        self.q("#wm-cancel [name=reason]").fill("排班重新安排")
        self.q("#wm-cancel [type=submit]").click()
        expect(self.q(".wm-job")).to_contain_text("已收回")
        expect(self.q("[data-order]")).to_have_count(0)
        self.q("[data-brief]").first.click()
        self.q("#wm-brief [name=wait]").fill("等下一张排班表")
        self.q("#wm-brief [type=submit]").click()
        expect(self.q(".wm-next")).to_contain_text("等下一张排班表")
        expect(self.q("[data-assign]")).to_have_count(0)
        for width in (320, 375, 768):
            self.page.set_viewport_size({"width": width, "height": 780})
            self.assertEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), width
            )
            self.assertTrue(
                self.page.evaluate("""() => [...document.querySelectorAll(
                '.wm-focus,.wm-toolbar,.wm-box,.wm-index')].every(x=>x.scrollWidth<=x.clientWidth+1)""")
            )
        self.q("[data-index]").click()
        expect(self.q("#wm-index input")).to_be_focused()
        self.q("[data-layout=dates]").click()
        expect(self.q(".wm-group").first).to_be_visible()

    def _episode_example(self):
        """功能名：载入练习原件并明确确认登记。
        适用条件：空白临时工作台，三个部件均启用。
        子功能：确认计划、执行与复测来自不同人物，保存前没有经历。
        不适用条件：不在个人库载入示例。
        """
        self.nav("episodes")
        self.q("[data-ep=example]").click()
        expect(self.q("#ep-form")).to_be_visible()
        expect(self.q(".ep-card")).to_have_count(0)
        for role, name in (("read", "乔安"), ("start", "苏桐"), ("repeat", "陈砚")):
            expect(
                self.q(f"#ep-form [name={role}_person] option:checked")
            ).to_contain_text(name)
        self.q("#ep-form [type=submit]").click()
        expect(self.q(".ep-conflict")).to_contain_text("分歧")
        expect(self.q(".ep-step")).to_have_count(7)

    def test_self_view_file_upgrade_notice(self):
        """功能名：首次在个人文件库确认本人前提示升级。
        适用条件：已有一件事和一个联系人，尚未写入六问。
        子功能：预览显示备份提醒，取消不改账本，确认后重启可读。
        不适用条件：练习区不需要文件升级。
        """
        from tempfile import TemporaryDirectory
        from lingshu.adapters.journal import FileStore, LOCAL_SCOPE
        from lingshu.kernel import Change, Horizon, Note
        from lingshu.plugins.contact_records import Person, annotate

        home = self.stores.enter_context(TemporaryDirectory())
        store = FileStore(home, LOCAL_SCOPE, create=True)
        service = Session(store, clock=lambda: NOW)
        engine = service.engine()
        view = engine.snapshot(Horizon(NOW, NOW))
        engine.submit(
            (
                annotate(view, "person", Person("合成书童", "整理书架", ())),
                Change("add", note=Note(
                    "row", "diary", "event", "核对", "按书名核对", "书目", NOW, "demo"
                )),
            ),
            token="fixture",
            known=NOW,
            expected=view.head,
        )
        before = store.read().head
        self.http.session = service
        self.page.reload()
        self.button("自我六问")
        sq = self.q("dialog.sq")
        sq.locator("[data-open=identity]").click()
        for leave in (True, False):
            sq.locator("[data-sq=more]").click()
            sq.locator("[data-sq=choose]").click()
            form = sq.locator("#sq-confirm")
            expect(form).to_contain_text("备份整个资料库")
            expect(form).to_contain_text("旧版工作台")
            self.assertEqual(store.read().head, before)
            if leave:
                form.locator("[data-sq=detail]").click()
        form.locator("[name=agreed]").check()
        form.locator("button:not([type])").click()
        expect(sq.locator("[role=status]")).to_contain_text("回执")
        self.assertNotEqual(store.read().head, before)
        self.http.session = Session(FileStore(home, LOCAL_SCOPE), clock=lambda: NOW)
        self.page.reload()
        self.button("自我六问")
        expect(sq.locator("[data-open=identity]")).to_contain_text("合成书童")

    def test_self_view_actor_revision_and_limits(self):
        """功能名：六问人物、经历与分歧的界面复核。
        适用条件：合成的三人经历，其中初测和复测相反。
        子功能：明确选中人物、核对回执、拒绝能力推断，换人后不沿用旧经历。
        不适用条件：不代表对真实人物的判断。
        """
        self._episode_example()
        self.button("自我六问")
        sq = self.q("dialog.sq")
        expect(sq.locator("[data-open]")).to_have_count(6)
        sq.locator("select[name=event]").select_option(label="雨量杯校准")
        expect(sq.locator("[data-open=identity]")).to_be_visible()

        def select(facet, title, edit=False):
            """功能名：通过界面确认一个版本。
            适用条件：有唯一相符的标题。
            子功能：未确认时提交不可用。
            不适用条件：不直接调用后台写入。
            """
            sq.locator(f"[data-open={facet}]").click()
            sq.locator("[data-sq=edit]" if edit else "[data-sq=more]").click()
            sq.locator(".sq-entry").filter(has_text=title).locator("[data-sq=choose]").click()
            form = sq.locator("#sq-confirm")
            expect(form).not_to_contain_text("备份整个资料库")
            send = form.locator("button:not([type])")
            expect(send).to_be_disabled()
            form.locator("[name=agreed]").check()
            send.click()
            expect(sq.locator("[role=status]")).to_contain_text("回执")

        select("identity", "苏桐")
        select("actions", "完成第一轮测量")
        sq.locator("[data-open=skills]").click()
        sq.locator("[data-sq=more]").click()
        expect(sq).to_contain_text("没有符合条件的原件")
        sq.locator("[data-sq=home]").click()
        select("identity", "乔安", True)
        expect(sq.locator("[data-open=actions]")).to_contain_text("待复核")
        expect(sq).not_to_contain_text("完成第一轮测量")
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.assertTrue(sq.evaluate("e => e.scrollWidth <= e.clientWidth"))
        sq.locator("[data-sq=close]").click()
        expect(sq).to_have_count(0)

    def test_episode_first_trial_from_empty_workspace(self):
        """功能名：在空白工作台从初次试验到保存第一份经历。
        适用条件：没有练习资料、人物、工作单或既有方法。
        子功能：先取消草稿再回查，追加试验不自动署名或改版，换事项不搬用原方法，窄屏重开复核。
        不适用条件：不在真实个人库写入，不用额外试验冒充已确认的复测。
        """
        self._recall_store()
        self.page.set_viewport_size({"width": 320, "height": 780})
        self.nav("episodes")
        expect(self.q("main")).to_contain_text("从第一份原件开始")
        expect(self.q("[data-ep=example]")).to_have_count(0)
        self.assertEqual(
            self.page.evaluate("document.documentElement.scrollWidth"), 320
        )
        form = self.q("#ep-form")
        first, second = "室内检验", "独立测量"
        version = ""
        for index, event in enumerate((first, first, second)):
            self.q(".ep-actions [data-action=trial]").click()
            expect(self.q("#write [name=event]")).to_have_value(first if index else "")
            expect(self.q("#write [name=method]")).to_have_value("")
            expect(self.q("#write [name=passed]")).to_have_value("")
            for key, value in (
                ("title", f"样件读数{index}"),
                ("source", f"batch-{index}"),
                ("event", event),
                ("body", "读数另列。"),
                ("method", "比对刻度"),
            ):
                self.q(f"#write [name={key}]").fill(value)
            self.q(".trial-field input").fill("水平")
            self.q(".trial-field select").select_option("yes")
            self.q("#write [name=passed]").select_option("yes" if index else "no")
            self.submit()
            expect(self.q("#ep-event")).to_have_value(event)
            if index == 1:
                expect(self.q(".ep-card")).to_have_count(1)
                expect(self.q(".ep-card")).to_have_attribute("data-key", version)
                expect(form).to_have_count(0)
                expect(self.q(".ep-step")).to_have_count(1)
                expect(self.q(".ep-step")).to_contain_text("样件读数0")
                continue
            expect(form.locator("[name=result] option:checked")).to_contain_text(
                f"样件读数{index}"
            )
            expect(self.q(".ep-card")).to_have_count(0)
            if not index:
                self.page.keyboard.press("Escape")
                expect(form).to_have_count(0)
                self.assertEqual(len(self.session.store.read().commits), 1)
                self.nav("diary")
                self.q("main [data-action=detail]").filter(
                    has_text="样件读数0"
                ).first.click()
                self.q("dialog [data-action=episode-item]").click()
            form.locator("[type=submit]").click()
            expect(self.q(".ep-metrics")).to_contain_text("人物未知")
            expect(self.q(".ep-step")).to_have_count(1)
            if not index:
                expect(self.q(".ep-step")).to_contain_text("未通过")
                version = self.q(".ep-card").get_attribute("data-key") or ""
                self.assertTrue(version)
        self.page.goto(self.http.origin + "/#episodes")
        self.page.reload()
        expect(self.q("#ep-event")).to_have_value("")
        expect(self.q("#ep-event option")).to_have_count(3)
        self.q("#ep-event").select_option(value=first)
        expect(self.q(".ep-card")).to_have_attribute("data-key", version)
        expect(self.q(".ep-step")).to_contain_text("未通过")
        self.assertEqual(len(self.session.store.read().commits), 5)

    def test_episode_speakers_and_readback(self):
        """功能名：按说话者逐项核对登记并回到原件。
        适用条件：临时示例初测通过、复测未通过。
        子功能：核实三次自述、未绑定、外发字段、输入开关、重开定位和从试验原件返回。
        不适用条件：不把页面预览当作已送达模型的回执。
        """
        self._episode_example()
        voice = self.q(".ep-voice p")
        expect(voice).to_contain_text("未指定人物")
        head = self.session.store.read().head
        for index, wanted, absent in (
            (1, "我提出过计划", "我完成了"),
            (2, "我的初测登记为通过", "我读过"),
            (3, "我的复测登记为未通过", "我的初测"),
        ):
            self.q("#ep-speaker").select_option(index=index)
            expect(voice).to_contain_text(wanted)
            expect(voice).not_to_contain_text(absent)
            expect(voice).to_contain_text("有分歧")
            spoken = voice.inner_text()
            self.assertEqual(spoken.count("初测"), 1)
            self.assertEqual(spoken.count("复测"), 1)
        self.q(".ep-preview summary").click()
        body = self.q(".ep-preview pre")
        expect(body).to_contain_text("repeat_fail")
        for value in ("苏桐", "陈砚", "乔安", "水平放置", "10.6", "gauge-"):
            expect(body).not_to_contain_text(value)
        self.q("#ep-inputs").check()
        expect(body).to_contain_text("水平放置")
        self.page.goto(self.http.origin + "/#episodes")
        self.page.reload()
        expect(self.q(".ep-conflict")).to_be_visible()
        expect(self.q("#ep-speaker")).to_have_value("")
        expect(self.q("#ep-inputs")).not_to_be_checked()
        expect(voice).to_contain_text("未指定人物")
        self.q("#ep-event").select_option(value="")
        expect(self.q(".ep-card")).to_have_count(0)
        expect(self.q("#ep-event")).to_have_value("")
        self.q("#ep-event").select_option(value="雨量杯校准")
        expect(self.q(".ep-step")).to_have_count(7)
        self.q(".ep-repeat .jump").click()
        expect(self.q("#panel")).to_contain_text("10.6")
        self.q("dialog [data-action=episode-item]").click()
        expect(voice).to_contain_text("未指定人物")
        expect(self.q("#ep-inputs")).not_to_be_checked()
        self.assertEqual(self.session.store.read().head, head)

    def test_episode_six_questions_and_preview(self):
        """功能名：按真实页面核对六问的归属、权限和交付量。
        适用条件：雨量杯练习含一对相反标签，同时存在阅读、执行和复测角色。
        子功能：逐人逐格比较，核对预览字节与绑定、换人清空输入、缩小窗口和撤下。
        不适用条件：不把切换预览当成远端配置已经生效。
        """
        import json

        self._episode_example()
        head = self.session.store.read().head
        answers = self.q(".ep-questions dd")
        expect(answers).to_have_text(["未知", "未知", "否", "否", "否", "否"])
        # 同一事件循环切换，不能依赖稍后送达的 toggle 通知。
        for opened, index in ((True, 1), (False, 2)):
            self.page.evaluate(
                """([show, index])=>{
                document.querySelector('.ep-preview').open=show;
                const voice=document.querySelector('#ep-speaker');
                voice.selectedIndex=index;
                voice.dispatchEvent(new Event('change'));
            }""",
                [opened, index],
            )
            expect(self.q(".ep-voice p")).to_contain_text(
                "我提出过计划" if opened else "我的初测"
            )
            self.assertIs(self.q(".ep-preview").evaluate("el=>el.open"), opened)
        self.q(".ep-preview summary").click()
        self.q("#ep-inputs").check()
        body = self.q(".ep-preview pre")
        expect(body).to_contain_text("水平放置")
        self.q("#ep-range").select_option("questions")
        expect(self.q("#ep-inputs")).to_have_count(0)
        seen = set()
        for index, labels in (
            (0, ["未知", "未知", "否", "否", "否", "否"]),
            (1, ["否", "否", "否", "否", "否", "否"]),
            (2, ["是", "否", "是", "否", "否", "否"]),
            (3, ["否", "是", "否", "是", "否", "否"]),
        ):
            self.q("#ep-speaker").select_option(index=index)
            expect(answers).to_have_text(labels)
            expect(body).to_contain_text('"answers"')
            packet = json.loads(body.inner_text())
            seen.add(packet["binding"])
            self.assertEqual(packet["head"], head)
            self.assertEqual(packet["comparison"], "disagree")
            self.assertIs(packet["passed"], True)
            self.assertIs(packet["repeat_passed"], False)
            self.assertNotIn("trial", packet)
            self.assertIs(packet["action_authorized"], False)
            wanted = {"是": True, "否": False, "未知": None}
            fields = self.q(".ep-questions dt").all_text_contents()
            for key, label in zip(fields, labels, strict=True):
                self.assertIs(packet["answers"][key], wanted[label])
            byte_count = len(
                json.dumps(packet, ensure_ascii=False, separators=(",", ":")).encode()
            )
            expect(self.q(".ep-preview summary")).to_contain_text(
                str(byte_count) + " 字节"
            )
            for name in ("水平放置", "苏桐", "乔安", "陈砚", "10.6", "gauge-"):
                expect(body).not_to_contain_text(name)
        self.assertEqual(len(seen), 4)
        for width in (320, 375, 768, 920, 1320):
            self.page.set_viewport_size({"width": width, "height": 850})
            self.assertTrue(
                self.page.evaluate("""() => [...document.querySelectorAll(
                '.ep-detail,.ep-questions,.ep-questions dl>div,.ep-choice,.ep-voice'
            )].every(x=>x.scrollWidth<=x.clientWidth+1)""")
            )
        self.q("#ep-range").select_option("detail")
        expect(self.q("#ep-inputs")).not_to_be_checked()
        self.q("#ep-inputs").check()
        expect(body).to_contain_text("水平放置")
        self.q("#ep-speaker").select_option(index=1)
        expect(answers).to_have_text(["否"] * 6)
        expect(self.q("#ep-inputs")).not_to_be_checked()
        expect(body).not_to_contain_text("水平放置")
        self.assertEqual(self.session.store.read().head, head)
        self.q("[data-ep=retire]").click()
        self.q("#ep-retire button").click()
        expect(answers).to_have_count(0)
        expect(body).to_have_count(0)

    def test_episode_edit_retire_and_mobile(self):
        """功能名：在窄屏上纠正人物冲突、换版并撤下。
        适用条件：已打开一份有效登记，尝试重复使用同一人。
        子功能：检查提示、保留草稿、版本变化、视口和从原件只登记初测。
        不适用条件：不覆盖设备输入法或实际触摸精度。
        """
        self.page.set_viewport_size({"width": 375, "height": 780})
        self._episode_example()
        old = self.q(".ep-card").get_attribute("data-key")
        for width in (320, 375, 768, 1024):
            self.page.set_viewport_size({"width": width, "height": 820})
            self.assertEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), width
            )
            self.assertTrue(
                self.page.evaluate("""() => [...document.querySelectorAll(
                '.ep-detail,.ep-toolbar,.ep-voice,.ep-metrics,.ep-step,.ep-group'
            )].every(x=>x.scrollWidth<=x.clientWidth+1)""")
            )
        self.page.set_viewport_size({"width": 320, "height": 780})
        self.q("[data-ep=edit]").click()
        form = self.q("#ep-form")
        self.assertTrue(form.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
        form.locator("[name=repeat_person]").select_option(index=2)
        form.locator("[type=submit]").click()
        expect(self.q("#panel-message")).to_contain_text("两位不同的人")
        form.locator("[name=repeat]").select_option(value="")
        expect(form.locator("[name=repeat_person]")).to_be_disabled()
        form.locator("[type=submit]").click()
        expect(self.q(".ep-card")).not_to_have_attribute("data-key", old)
        expect(self.q(".ep-conflict")).to_have_count(0)
        expect(self.q(".ep-metrics")).to_contain_text("未登记")
        self.q("[data-ep=retire]").click()
        self.q("#ep-retire button").click()
        expect(self.q(".ep-card")).to_have_count(0)
        expect(self.q(".ep-detail")).to_contain_text("还没有")
        expect(self.q("[data-ep=new]")).to_have_count(1)
        self.nav("diary")
        self.q("main [data-id=gauge-result][data-action=detail]").first.click()
        self.q("dialog [data-action=episode-item]").click()
        expect(form.locator("[name=result]")).to_have_value("gauge-result")
        form.locator("[type=submit]").click()
        expect(self.q(".ep-step")).to_have_count(1)
        expect(self.q(".ep-metrics")).to_contain_text("人物未知")

    def test_episode_work_roundtrip(self):
        """功能名：从试验建立任务前提再回查原件。
        适用条件：工作记忆有目标，双人登记结果相反。
        子功能：复测分歧阻断，保留长期目的，换版后拒绝旧引用，允许返回原任务。
        不适用条件：不点击真实执行工具或派单。
        """
        self._episode_example()
        self.q("[data-ep=work]").click()
        self.q("#wm-index [data-view=gauge-plan]").click()
        self.q("[data-brief]").first.click()
        form = self.q("#wm-brief")
        form.locator("[name=why]").fill("让记录可以核对")
        form.locator("[name=step]").fill("交付刻度表")
        form.locator("[data-add=need]").click()
        form.locator("[name=kind]").select_option("repeat")
        form.locator("[name=ref]").select_option(index=1)
        form.locator("[type=submit]").click()
        expect(self.q(".wm-why")).to_contain_text("让记录可以核对")
        expect(self.q(".wm-needs")).to_contain_text("复测有分歧")
        expect(self.q(".wm-next")).to_contain_text("初测与复测有分歧，请核对两份原件")
        expect(self.q(".wm-next")).not_to_contain_text("交付刻度表")
        self.q(".wm-needs [data-episode]").click()
        expect(self.q(".ep-conflict")).to_be_visible()
        self.q("[data-ep=retire]").click()
        self.q("#ep-retire button").click()
        expect(self.q(".ep-detail")).to_contain_text("还没有")
        self.q("[data-ep=work]").click()
        expect(self.q(".wm-needs")).to_contain_text("原件待重选")
        expect(self.q(".wm-next")).to_contain_text("原件待重选")
        expect(self.q(".wm-next")).not_to_contain_text("复测有分歧")
        expect(self.q(".wm-why")).to_contain_text("让记录可以核对")

    def test_event_tree_evidence_calendar(self):
        """功能名：在浏览器复演出行的原话与日历。
        适用条件：当前练习库中刚载入合成出行。
        子功能：核对归属、分支选材、日历分步确认、改期、结案及独立票务。
        不适用条件：不连接外部日历或票务服务。
        """
        self.nav("events")
        self.button("载入出行示例")
        q = self.q
        expect(q(".ev-core")).to_contain_text("植物展")
        expect(q(".ev-core")).to_contain_text("09:00")
        expect(q(".ev-pending")).to_contain_text("三十元")
        expect(q(".ev-graph")).not_to_contain_text("六十元")
        expect(q(".ev-field").filter(has_text="票价")).to_contain_text("未提取到")
        expect(q(".ev-field").filter(has_text="购票进度")).to_contain_text("已购票")
        self.button("归入这件事")
        expect(q(".ev-pending")).to_have_count(0)
        expect(q(".ev-field").filter(has_text="是否带上")).to_contain_text("不带 团子")
        self.button("确认并登记日历")
        expect(q("#ev-evidence")).to_contain_text("日历已登记")
        box = q("#ev-ask input")
        box.fill("门票价格是多少")
        self.button("查找相关分支")
        expect(q(".ev-arm")).to_have_count(1)
        expect(q("#ev-evidence")).to_contain_text("三十元")
        expect(q("#ev-evidence")).to_contain_text("已确认归属")
        expect(q("#ev-content")).not_to_contain_text("团子")
        expect(q(".ev-links")).to_have_count(0)
        box.fill("外套在哪里")
        box.press("Enter")
        expect(q("#ev-content")).to_contain_text("暂时没有可展示的关系")
        self.button("全图")
        expect(q(".ev-arm")).to_have_count(3)
        self.button("模拟改期")
        expect(q(".ev-core")).to_contain_text("10:00")
        expect(q(".ev-field").filter(has_text="购票进度")).to_contain_text("需重查")
        self.button("确认更新日历")
        expect(q("#ev-evidence")).to_contain_text("日历已登记")
        self.button("模拟取消")
        expect(q(".ev-core")).to_contain_text("取消")
        expect(q(".ev-field").filter(has_text="购票进度")).to_contain_text(
            "需核对是否退票"
        )
        self.button("确认结案")
        expect(q("#ev-evidence")).to_contain_text("日历已经结案")
        expect(q(".ev-review")).to_have_count(0)
        q(".ev-field").filter(has_text="购票进度").click()
        expect(q("#ev-evidence")).to_contain_text("植物展门票已经买好了")
        expect(q("#ev-evidence")).to_contain_text("获知")
        q("#ev-evidence .jump").click()
        expect(q("#panel")).to_contain_text("植物展门票已经买好了")
        q("#panel [data-action=event-item]").click()
        expect(q("#ev-anchor")).to_have_value("outing-ticket")

    def test_event_tree_links_mobile(self):
        """功能名：核对窄屏事件关系编辑。
        适用条件：练习空间有两层关系和一条待核原话。
        子功能：验证排除、直接改为包含、撤下、上下级导航、窄屏无横向溢出。
        不适用条件：不代表真实移动设备测试。
        """
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.nav("events")
        self.button("载入出行示例")
        q = self.q
        expect(q(".ev-edge")).to_have_count(2)
        expect(q(".ev-edge").nth(1)).to_contain_text("第 2 层")
        self.button("排除这条")
        expect(q(".ev-pending")).to_have_count(0)
        expect(q(".ev-edge")).to_have_count(3)
        expect(q(".ev-field").filter(has_text="票价")).to_contain_text("未提取到")
        q("#ev-link [name=target]").select_option("outing-price")
        expect(q("#ev-link [name=relation]")).to_have_value("exclude")
        q("#ev-link [name=relation]").select_option("contains")
        self.button("更新关系")
        expect(q(".ev-field").filter(has_text="票价")).to_contain_text("三十元")
        changed = q(".ev-edge").filter(has_text="聊到门票和团子")
        changed.get_by_role("button", name="解除", exact=True).click()
        expect(changed).to_contain_text("确认解除")
        self.button("确认解除")
        expect(q(".ev-pending")).to_have_count(1)
        q(".ev-paths summary").press("Enter")
        expect(q(".ev-path .ev-path")).to_contain_text("核对预约编号")
        for width in (320, 390, 760, 1024, 1320):
            self.page.set_viewport_size({"width": width, "height": 860})
            self.assertLessEqual(
                self.page.evaluate("document.documentElement.scrollWidth"), width
            )
        q(".ev-edge").first.get_by_role("button", name="展开").click()
        expect(q("#ev-anchor")).to_have_value("outing-print")
        expect(q(".ev-links")).to_contain_text("属于")
        expect(q(".ev-links")).to_contain_text("核对预约编号")
        expect(q(".ev-arm")).to_have_count(0)
        q("#ev-link [name=target]").select_option("outing-fare")
        q("#ev-link [name=relation]").select_option("related")
        self.button("登记关系")
        expect(q(".ev-edge").filter(has_text="怎么分车费")).to_contain_text("相关")
        q('.ev-path [data-key="outing-code"]').click()
        expect(q("#ev-anchor")).to_have_value("outing-code")
        expect(q(".ev-paths")).to_contain_text("被需要")

    def test_event_tree_budget_retry(self):
        """功能名：完整查阅超出预算时让持有人选择。
        适用条件：多条长原话支持同一说法，日程主件仍完整。
        子功能：确认原预算不展示片段，改用较大预算可取整份，按问题查找不继承较大预算。
        不适用条件：不增加自动注入限额。
        """
        from datetime import timedelta

        from lingshu.kernel import Change, Note

        self.nav("events")
        self.button("载入出行示例")
        expect(self.q(".ev-pending")).to_have_count(1)
        e = self.session.engine()
        text = "植物展门票三十元一张" + "甲" * 900
        lines = tuple(
            Change(
                "add",
                note=Note(
                    f"quote-{k}",
                    "diary",
                    "message",
                    f"报价{k}",
                    text,
                    "周末看展",
                    NOW - timedelta(seconds=k + 1),
                    f"source-{k}",
                ),
            )
            for k in range(13)
        )
        e.submit(lines, expected=e.store.read().head, known=NOW, token="more")
        self.page.reload()
        self.nav("events")
        q = self.q
        q("#ev-matter").select_option("周末看展")
        q("#ev-anchor").select_option("outing-meet")
        expect(q("#ev-content")).to_contain_text("超过了整包预算")
        expect(q(".ev-core")).to_have_count(0)
        self.button("本次改用 256 KiB 重查")
        expect(q(".ev-field").filter(has_text="票价")).to_contain_text("三十元")
        q("#ev-ask input").fill("票价")
        self.button("查找相关分支")
        expect(q("#ev-content")).to_contain_text("超过了整包预算")
        q("#ev-ask input").fill("怎么去")
        self.button("查找相关分支")
        expect(q(".ev-arm")).to_have_count(1)
        expect(q(".ev-field").filter(has_text="拼车")).to_contain_text("约好拼车")
        expect(q("#ev-content")).not_to_contain_text("三十元")

    def _heat_start(self):
        """功能名：从导航栏进入使用记录。
        适用条件：全新浏览器演练库。
        子功能：验证初始关闭并主动开启。
        不适用条件：不替用户开启文件库记录。
        """
        self.nav("heat")
        expect(self.q("#usage-toggle")).to_have_text("开启记录")
        self.button("开启记录")
        expect(self.q("#usage-toggle")).to_have_text("暂停记录")

    def _heat_search(self, word):
        """功能名：模拟一次真实搜索。
        适用条件：演练库已开启使用记录。
        子功能：使用顶部输入框与键盘提交，等待本次结果。
        不适用条件：不伪造服务响应。
        """
        q = self.q
        q("#find input").fill(word)
        with self.page.expect_response(
            lambda res: (
                res.url.endswith("/api")
                and res.request.post_data_json.get("input", {}).get("action")
                == "search"
            )
        ):
            q("#find input").press("Enter")
        expect(q(".usage-controls")).to_contain_text("已记入最近搜索")

    def test_heat_compare_replay_and_clear(self):
        """功能名：演练反馈、对照、回放和清空。
        适用条件：刚启动的本机工作台。
        子功能：核对同一对候选的名次、计数、试算和清空后的原件。
        不适用条件：不替代文件库重开验证。
        """
        self._heat_start()
        q = self.q
        self.button("试搜“资料”")
        expect(q(".record").first).to_have_attribute("data-id", "shelf-2")
        q('.record[data-id="shelf-1"]').click()
        expect(q("#heat-actions small")).to_contain_text("已记下打开")
        self.button("这次用上了")
        expect(q("#heat-actions small")).to_contain_text("这次用上了")
        self.page.keyboard.press("Escape")
        self._heat_search("资料")
        expect(q(".usage-place")).to_contain_text("2 → 1")
        self.button("原始顺序")
        expect(q(".record").first).to_have_attribute("data-id", "shelf-2")
        self.button("结合热度")
        expect(q(".record").first).to_have_attribute("data-id", "shelf-1")
        self.nav("heat")
        expect(q(".usage-entry")).to_have_count(2)
        expect(q(".usage-memory")).to_have_count(1)
        expect(q(".usage-memory")).to_contain_text("共 1 次")
        expect(q(".usage-charts svg")).to_have_count(2)
        self.button("试算遗忘影响")
        expect(q(".usage-impact")).to_contain_text("仅作试算")
        q('[data-usage-tab="frequent"]').click()
        expect(q(".usage-entry")).to_have_count(1)
        expect(q(".usage-entry")).to_contain_text("2 次")
        q(".usage-run").click()
        expect(q(".usage-place")).to_contain_text("2 → 1")
        self.nav("heat")
        expect(q(".usage-entry")).to_contain_text("3 次")
        q('[data-usage-tab="recent"]').click()
        expect(q(".usage-entry")).to_have_count(3)
        q(".usage-forget").first.click()
        expect(q(".usage-entry")).to_have_count(2)
        self.button("暂停记录")
        expect(q("#usage-toggle")).to_have_text("开启记录")
        q(".usage-run").first.click()
        expect(q(".record").first).to_have_attribute("data-id", "shelf-2")
        expect(q("#usage-sort")).to_have_count(0)
        self.nav("heat")
        expect(q(".usage-entry")).to_have_count(2)
        self.button("清空记录")
        q("#usage-cancel").click()
        expect(q(".usage-entry")).to_have_count(2)
        self.button("清空记录")
        self.button("确认清空")
        expect(q(".usage-entry")).to_have_count(0)
        expect(q(".usage-memory")).to_have_count(0)
        expect(q("#usage-toggle")).to_have_text("开启记录")
        self.button("开启记录")
        self.button("试搜“资料”")
        expect(q(".record")).to_have_count(2)
        expect(q(".record").first).to_have_attribute("data-id", "shelf-2")

    def test_heat_gaps_escape_and_mobile(self):
        """功能名：核对窄屏上的缺口与输入显示。
        适用条件：同题重复未命中，或查询含特殊字符。
        子功能：使用窄屏菜单，验证文字转义、无横向溢出及重开后的分类。
        不适用条件：不加载远端资源。
        """
        self.page.set_viewport_size({"width": 320, "height": 760})
        self._heat_start()
        q = self.q
        self._heat_search("山谷风车")
        self._heat_search("山谷风车")
        word = "<b>山谷</b>" + "甲" * 120
        self._heat_search(word)
        self.nav("heat")
        expect(q(".usage-entry")).to_have_count(3)
        expect(q(".usage-run strong").first).to_have_text(word)
        expect(q(".usage-run strong b")).to_have_count(0)
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        )
        self.page.reload()
        self.nav("heat")
        q('[data-usage-tab="gaps"]').click()
        expect(q(".usage-entry")).to_have_count(1)
        expect(q(".usage-entry")).to_contain_text("2 次未解")
        q(".usage-run").click()
        expect(q("#find input")).to_have_value("山谷风车")
        expect(q(".usage-controls")).to_contain_text("已记入最近搜索")
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        )

    def test_heat_unsolved_association_and_negative(self):
        """功能名：核对未解决、主动联想与错配的入口。
        适用条件：同一词有多个当前可读候选。
        子功能：重复反馈产生缺口，关联不对可纠正，采用消除缺口。
        不适用条件：不把误点打开当成采用。
        """
        self._heat_start()
        q = self.q
        for _ in range(2):
            self._heat_search("资料")
            self.button("这次没解决")
            expect(q("#usage-response")).to_contain_text("已记下")
        self.nav("heat")
        q('[data-usage-tab="gaps"]').click()
        expect(q(".usage-entry")).to_contain_text("2 次未解")
        q(".usage-run").click()
        q(".record").first.click()
        self.button("由此联想")
        expect(q("#heat-actions small")).to_contain_text("产生联想")
        self.button("关联不对")
        expect(q("#heat-actions small")).to_contain_text("同查询条件")
        self.page.keyboard.press("Escape")
        self._heat_search("资料")
        expect(q(".usage-place.down")).to_contain_text("1 → 2")
        q(".record").last.click()
        self.button("这次用上了")
        expect(q("#heat-actions small")).to_contain_text("这次用上了")
        self.page.keyboard.press("Escape")
        self.nav("heat")
        q('[data-usage-tab="gaps"]').click()
        expect(q(".usage-blank").first).to_contain_text("当前没有反复")
        expect(q(".usage-memory")).to_contain_text("共 1 次")

    def test_heat_filters_share_only_on_explicit_save(self):
        """功能名：按用户最终选定的条件保存与重查。
        适用条件：提交关键词后缩小到一件事。
        子功能：重绘不多记，手动记下后精确回放，非搜索入口可标提及。
        不适用条件：不把联想作为答题依据。
        """
        self._heat_start()
        q = self.q
        self._heat_search("周报")
        if q("#cat-toggle").get_attribute("aria-expanded") == "false":
            q("#cat-toggle").click()
        self._facet("event", "周报交接")
        expect(q("#usage-log")).to_be_visible()
        self.button("记下这次搜索")
        expect(q(".usage-controls")).to_contain_text("已记入最近搜索")
        count = q(".record").count()
        self.nav("heat")
        expect(q(".usage-entry")).to_have_count(2)
        expect(q(".usage-run").first).to_contain_text("事项 周报交接")
        self.assertNotIn("事项", q(".usage-run").last.inner_text())
        q(".usage-run").first.click()
        expect(q(".cat-chip")).to_have_count(1)
        expect(q(".record")).to_have_count(count)
        q('.record[data-id="rule"]').click()
        expect(q("#heat-actions small")).to_contain_text("已记下打开")
        self.page.keyboard.press("Escape")
        self.nav("heat")
        q(".usage-title").click()
        expect(q("#heat-actions [data-usage]")).to_have_count(2)
        self.button("提到这条")
        expect(q("#heat-actions small")).to_contain_text("主动提及")
        self.page.keyboard.press("Escape")
        expect(q(".usage-memory")).to_contain_text("主动提及")
        expect(q(".usage-entry")).to_have_count(3)
        q(".usage-reset summary").click()
        self.button("确认重置")
        expect(q(".usage-memory")).to_have_count(0)
        expect(q(".usage-entry")).to_have_count(3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
