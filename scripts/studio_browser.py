"""Optional UI acceptance. Use python -I to exercise a wheel installed in the environment."""

from __future__ import annotations

import os
import sys
import threading
import unittest
from datetime import datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.demo import ZONE
from lingshu.studio.server import Studio
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 30, tzinfo=ZONE)


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(
            channel=os.environ.get("LINGSHU_BROWSER_CHANNEL") or None
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.session = Session.practice(clock=lambda: NOW)
        self.http = Studio(self.session)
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

    def page_at_home(self):
        page = self.context.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(self.http.origin)
        expect(page.locator(".hero-copy")).to_be_visible()
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def nav(self, where):
        if self.page.viewport_size["width"] <= 1000:
            self.q("#top [data-action=menu]").click()
        self.q(f'.nav-item[data-id="{where}"]').click()

    def button(self, label):
        self.page.get_by_role("button", name=label, exact=True).click()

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
        self.button("已复制，刷新资料")
        expect(self.q("#write")).to_have_count(0)
        expect(self.q(".primary-jump")).to_contain_text("读书会改到四点")
        other.close()

    def test_method_has_an_independent_check_and_bad_transfer(self):
        self.nav("skills")
        expect(self.q(".samples b")).to_have_text(["7", "7", "3", "2", "1"])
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
