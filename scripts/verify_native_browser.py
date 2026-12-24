"""通过真实可执行文件和隔离 Chromium 核对松笺工作台，不打开个人资料库。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

if not __debug__:
    raise SystemExit("验收需要启用断言")

from playwright.sync_api import expect

if __package__:
    from .studio_browser import NOW, BrowserTests
else:
    from studio_browser import NOW, BrowserTests


# 其余参考用例需要直接修改冻结时钟、内存会话或文件，此处只复用经由页面可完成的操作。
CASES = """
songjian_reader songjian_navigation native_access managed_approval_and_withdrawal managed_date_and_purpose managed_concurrent_edits
notebook_compact_layout_and_shelf_toggle notebook_manual_paste_is_literal_and_later_assignment_is_explicit
notebook_confirm_retry_uses_same_token_after_missing_receipt catalog_refile_retry_uses_same_token_after_missing_receipt
catalog_homonyms_or_and_and_no_keyword_fallback catalog_write_reuse_refile_without_replacing_original
locale_tables_have_independent_keys_and_one_default small_screen_and_menu_focus
write_recall_correct_withdraw two_tabs_keep_the_unsaved_draft method_has_an_independent_check_and_bad_transfer
context_preview_charges_for_provenance evolution_trace_levels_and_knowledge
evolution_checklist_and_negative_transfer evolution_attention_in_search_and_no_horizontal_overflow
network_dropped_person_receipt_is_safe_to_retry life_dropped_diary_receipt_is_safe_to_retry
network_path_direction_and_limits network_inline_observation_survives_link_and_pin_removal
network_mobile_list_and_keyboard_focus life_narrow_filters_keep_input_and_reopen_the_selected_branch
life_start_from_diary_create_first_card_and_attach_without_name_matching
planner_calendar_and_matrix planner_independent_report planner_keyboard_and_single_part
working_follow_separate_from_calendar working_mobile_wait_and_cancel episode_edit_retire_and_mobile
episode_work_roundtrip event_tree_evidence_calendar event_tree_links_mobile
heat_compare_replay_and_clear heat_gaps_escape_and_mobile
record_indices_are_bound_to_one_snapshot record_paging_prevents_half_a_dispute_and_old_rows
empty_days_and_search_keep_their_specific_guidance inactive_page_modules_and_late_navigation
panel_script_late_notes_do_not_disturb_editing pending_page_preserves_new_search_input chat_levels
notebook_exact_quote_and_source_highlight_after_reopen
notebook_bookmark_survives_reload_and_native_continuation_uses_correct_session
notebook_explicit_selection_filter_and_download_preserve_boundaries
notebook_long_selection_without_scrolling_and_hidden_history
catalog_explicit_life_scope_survives_keyword_and_saved_search
catalog_atlas_day_shelf_and_explicit_event_only
catalog_dates_folders_and_exact_exclusion_on_narrow_screen auto_filing_on_save
catalog_hidden_dispute_remains_a_warning_in_browse_and_search
recall_disputes_stay_together_under_item_and_utf8_limits
recall_page_boundary_and_one_sided_phrase_keep_peers_together recall_source_units_and_weak_hits_on_mobile
locale_fourth_language_and_rejected_catalogues
locale_specific_parameter_help_keeps_data_and_controls_separate
locale_confirmation_keeps_title_and_resets_language locale_does_not_translate_user_values_or_server_prose
day_review_and_back time_banner_prevents_historical_trial
map_layout_respects_projection_without_opening_map reading_replans_after_archiving_an_alternate
archive_keeps_evidence_and_challenge_keeps_other_route add_two_alternatives
deadline_hint_is_removed_when_kind_changes pledge_deadline_and_preference
probe_needs_an_actual_result_before_learning checklist_change_scope_or_cancel
settings_budget_and_unavailable_assignee changing_search_mode_clears_unmatched_rows
evolution_schedule_trace_and_new_utterance changing_target_removes_previous_confirmation_immediately
changing_group_while_reading_invalidates_pending_approval
optional_originals_keep_target_and_report_unread_rows
life_disabled_plugins_history_and_no_fallback_to_another_person
book_then_exhibition_can_both_load_with_existing_people
exhibition_then_book_preserves_people_and_only_loads_once native_atlas_counts
atlas_month_keyboard_and_out_of_window_reset atlas_historical_edition_and_return_to_live
atlas_locate_card_and_open_people_views atlas_narrow_view_keyboard_and_pagination
atlas_disabling_plugins_clears_selection_and_totals planner_empty_new_and_clear
planner_date_tree_and_handoff planner_typed_entry_from_original planner_local_file_comparison
planner_page_after_filter working_open_reload_and_tree working_reassign_late_and_independent
working_create_and_edit_from_calendar heat_unsolved_association_and_negative
heat_filters_share_only_on_explicit_save
""".split()

# 练习账本按当天整体平移，校验指定年月日或月历窗口时固定到参考套件的日期。
DATED_PRACTICE = frozenset("""
planner_calendar_and_matrix planner_keyboard_and_single_part
life_narrow_filters_keep_input_and_reopen_the_selected_branch
catalog_atlas_day_shelf_and_explicit_event_only pledge_deadline_and_preference
catalog_explicit_life_scope_survives_keyword_and_saved_search
catalog_dates_folders_and_exact_exclusion_on_narrow_screen time_banner_prevents_historical_trial
deadline_hint_is_removed_when_kind_changes atlas_month_keyboard_and_out_of_window_reset
atlas_historical_edition_and_return_to_live planner_date_tree_and_handoff
life_disabled_plugins_history_and_no_fallback_to_another_person atlas_locate_card_and_open_people_views
atlas_narrow_view_keyboard_and_pagination atlas_disabling_plugins_clears_selection_and_totals
""".split())


class NativeBrowser(BrowserTests):
    """只经回环服务操作待测内核，合成受管账户由原版夹具准备。"""

    executable: Path
    fixture: Path

    def open_fixture(self, kind):
        """功能名：打开内核测试程序。适用条件：固定日期练习或一次性授权台。
        子功能：只读一次回环地址，退出时释放临时账户。不适用条件：不开放外部路径或长期服务。
        """
        proc = subprocess.Popen(
            [str(self.fixture), kind], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            encoding="utf8", cwd=self.fixture.parent,
        )
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, timeout=10)
        self.addCleanup(proc.stdin.close)
        url = proc.stdout.readline().strip()
        self.assertTrue(bool(re.fullmatch(r"http://127[.]0[.]0[.]1:\d+/(?:#[0-9a-f]{64})?", url)))
        self.http = SimpleNamespace(origin=url.partition("#")[0].rstrip("/"))
        return proc, url

    def serve(self, *args):
        """功能名：运行独立工作台。适用条件：测试程序和隔离会话。
        子功能：检查回环地址并登记进程清理。不适用条件：不转发任何浏览器凭据。
        """
        proc = subprocess.Popen(
            [str(self.executable), *args], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, encoding="utf8", cwd=self.executable.parent,
        )
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, timeout=10)
        self.addCleanup(proc.terminate)
        address = proc.stdout.readline().strip()
        self.assertRegex(address, re.compile(r"^http://127[.]0[.]0[.]1:\d+/$"))
        self.http = SimpleNamespace(origin=address[:-1])

    def setUp(self):
        """功能名：创建独立练习会话。适用条件：每项页面校验之前。
        子功能：启动原生服务后复用浏览器夹具。不适用条件：不载入生产数据。
        """
        self.stores = self.enterContext(ExitStack())
        if self._testMethodName.removeprefix("test_") in DATED_PRACTICE:
            self.open_fixture("practice")
        else:
            self.serve("studio")
        self.open_context()

    def bind_managed(self, db):
        """功能名：切换到独立受管服务。适用条件：已签发的测试会话。
        子功能：保留同一账户、主体、会话和权限。不适用条件：不设置任何授权后门。
        """
        actor = db.actor
        self.serve("managed", "--home", str(db.home), "--account", actor.account,
                   "--subject", actor.subject, "--session", actor.session)

    def _recall_store(self, *notes):
        """功能名：准备浏览器回查样例。适用条件：需要空库或指定原件的验收。
        子功能：将参考实现的样例写入隔离目录，再由独立进程读取。不适用条件：不替换原生服务的内部对象。
        """
        from lingshu.adapters.journal import FileStore
        from lingshu.kernel import Change, Scope

        home = Path(self.stores.enter_context(TemporaryDirectory())).resolve()
        db = FileStore(home, Scope("recall", "owner"), create=True)
        if notes:
            db.write(tuple(Change("add", note=n) for n in notes), expected=db.read().head,
                     known=NOW, token="recall-setup")
        self.serve("studio", "--workspace", str(home), "--project", "recall")
        self.page.goto(self.http.origin + "/#home")
        expect(self.q(".hero-copy")).to_be_visible()

    def _lose_receipt(self, op, control, message):
        """功能名：截留一次成功回执。适用条件：可重取回执的写操作。
        子功能：核对两次请求沿用同一标记，账本只前进一版。不适用条件：不改写内核或跳过服务端校验。
        """
        tokens = []

        def interrupt(route):
            """功能名：转发真实写入。适用条件：当前测试页的本机请求。
            子功能：只替换首次成功的目标应答。不适用条件：不改动请求体和后续回执。
            """
            data = route.request.post_data_json
            call = data["input"] if data["op"] == "work" else data
            if call.get("action", call.get("op")) != op:
                return route.continue_()
            response = route.fetch()
            self.assertEqual(response.status, 200)
            tokens.append(call["token"])
            if len(tokens) == 1:
                route.fulfill(status=503, json={"error": "unavailable"})
            else:
                route.fulfill(response=response)

        def head():
            """功能名：读当前版本。适用条件：已连接的隔离工作台。
            子功能：调用页面已有状态接口。不适用条件：不读取磁盘或会话密钥。
            """
            return self.page.evaluate("""async () => {
                const {sessionPost} = await import('/transport.js');
                return (await sessionPost({op: 'state'})).head;
            }""")

        self.page.route("**/api", interrupt)
        before = head()
        control.click()
        expect(message).to_contain_text("无法读写")
        after = head()
        self.assertNotEqual(before, after)
        expect(control).to_be_enabled()
        self.assertEqual(len(tokens), 1)
        control.click()
        expect(self.q("#panel")).to_be_hidden()
        self.assertEqual(head(), after)
        self.assertEqual(tokens, [tokens[0], tokens[0]])
        self.page.unroute("**/api", interrupt)

    def test_native_access(self):
        """功能名：检查真实授权页面。适用条件：程序自行创建的合成账户。
        子功能：检查单独入口、终端拒绝和签发、窄屏和锁定。不适用条件：不读取或签发真实权限。
        """
        proc, url = self.open_fixture("access")
        q = self.q
        self.page.goto(self.http.origin + "/")
        expect(q("main")).to_contain_text("完整私有链接")
        self.page.goto(url)
        expect(q("h1")).to_have_text("会话与权限")
        self.assertNotIn("#", self.page.url)
        q("aside [data-act=add]").click()
        q("[name=session]").fill("work")
        q("[name=subject]").fill("atlas")
        q("[name=subject_kind]").select_option("ai")
        q("[name=same]").check()
        q("dialog button[type=submit]").click()
        expect(q("#editor h2")).to_have_text("work")
        q("[value=write]").first.check()
        for decision, expected in [("deny", "denied"), ("approve", "issued")]:
            q("#preview").click()
            q("[name=ack]").check()
            q("dialog button[type=submit]").click()
            ticket = q(".ticket code").inner_text()
            proc.stdin.write(f"{decision} {ticket}\n")
            proc.stdin.flush()
            self.assertEqual(json.loads(proc.stdout.readline()), expected)
            if expected == "issued":
                expect(q("#dialog-title")).to_contain_text("已生效")
                q("dialog button[type=submit]").click()
            else:
                expect(q("dialog")).not_to_be_visible()
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        q("#lock").click()
        expect(q("main")).to_contain_text("已锁定")
        self.page.goto(url)
        expect(q("main")).to_contain_text("已锁定")
        expect(q("#editor")).to_have_count(0)

    def test_native_atlas_counts(self):
        """功能名：从松笺进入总览。适用条件：合成练习默认从阅读页启动。
        子功能：沿用参考套件的统计、连线和原件跳转断言。不适用条件：不覆盖默认阅读页测试。
        """
        self.nav("atlas")
        self.check_atlas_counts()

    def test_planner_empty_new_and_clear(self):
        """功能名：核对真实日期的空库计划。适用条件：独立程序使用东八区系统时钟。
        子功能：复用参考用例的建库、改期和解除操作。不适用条件：不在文件服务中注入测试日期。
        """
        self.check_empty_plan(datetime.now(NOW.tzinfo).date())

    def set_appearance(self, tone, glass):
        """功能名：用键盘设置松笺外观。适用条件：宽屏侧栏可见。
        子功能：只切换与目标不同的选项，逐项等候状态更新。不适用条件：不修改系统外观。
        """
        self.page.set_viewport_size({"width": 1340, "height": 810})
        for key, value in [("tone", tone), ("glass", glass)]:
            if self.q("html").get_attribute("data-" + key) != value:
                self.q(f"#appearance [data-action={key}]").press("Enter")
            expect(self.q("html")).to_have_attribute("data-" + key, value)

    def check_reader_contrast(self):
        """功能名：核对正文与说明文字的对比度。适用条件：浏览器已渲染不透明的阅读纸面。
        子功能：按实际计算样式换算相对亮度，分别检查两种文字。不适用条件：不代表完整无障碍认证。
        """
        def luminance(color):
            """功能名：计算相对亮度。适用条件：浏览器返回不透明的 sRGB 三通道颜色。
            子功能：按通道线性化后加权。不适用条件：不猜测透明图层背后的颜色。
            """
            match = re.fullmatch(r"rgb\((\d+), (\d+), (\d+)\)", color)
            self.assertIsNotNone(match, color)
            channels = (int(component) / 255 for component in match.groups())
            linear = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
            return sum(c * w for c, w in zip(linear, (0.2126, 0.7152, 0.0722)))

        sheet = self.q(".sj-sheet")
        expect(sheet).to_have_css("opacity", "1")
        paper = luminance(sheet.evaluate("element => getComputedStyle(element).backgroundColor"))
        for selector in [".sj-body", ".sj-info"]:
            ink = luminance(self.q(selector).evaluate("element => getComputedStyle(element).color"))
            ratio = (max(ink, paper) + 0.05) / (min(ink, paper) + 0.05)
            self.assertGreaterEqual(ratio, 4.5, selector)

    def test_songjian_navigation(self):
        """功能名：遍历松笺工作台。适用条件：默认练习库完整开放二十个入口。
        子功能：四种外观下检查选中状态、正文及宽窄布局。不适用条件：不穷举所有表单和个人数据。
        """
        pages = self.q("#rail .nav-item").evaluate_all("items => items.map(item => item.dataset.id)")
        self.assertEqual(len(pages), 20)
        self.assertEqual(len(set(pages)), len(pages))
        for tone, glass in [("light", "off"), ("light", "on"), ("dark", "on"), ("dark", "off")]:
            self.set_appearance(tone, glass)
            for page in pages:
                self.page.set_viewport_size({"width": 1340, "height": 810})
                self.nav(page)
                expect(self.q('#rail [aria-current="page"]')).to_have_attribute("data-id", page)
                expect(self.q("#main")).not_to_be_empty()
                for width, height in [(1340, 810), (360, 760)]:
                    self.page.set_viewport_size({"width": width, "height": height})
                    self.page.wait_for_function("""() => {
                        const main = document.querySelector('#main');
                        return main.innerText.trim().length &&
                            document.documentElement.scrollWidth <= innerWidth &&
                            main.scrollWidth <= main.clientWidth + 1;
                    }""")

    def test_songjian_reader(self):
        """功能名：核对松笺实际首屏。适用条件：练习库。
        子功能：验证原件、选择、窄屏和四种持久化外观。不适用条件：不改操作系统或其他应用外观。
        """
        self.page.goto(self.http.origin + "/")
        expect(self.q(".sj-body")).not_to_be_empty()
        self.q(".sj-items [data-action=read]").nth(1).click()
        expect(self.q(".sj-items [data-action=read]").nth(1)).to_have_attribute("aria-pressed", "true")
        for tone, glass in [("light", "off"), ("light", "on"), ("dark", "on"), ("dark", "off")]:
            self.set_appearance(tone, glass)
            self.page.reload()
            expect(self.q(".sj-body")).not_to_be_empty()
            self.check_reader_contrast()
            expect(self.q("html")).to_have_attribute("data-tone", tone)
            expect(self.q("html")).to_have_attribute("data-glass", glass)
            self.page.set_viewport_size({"width": 360, "height": 760})
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            expect(self.q("#sj-search input")).to_be_visible()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    NativeBrowser.executable = args.executable.resolve(strict=True)
    NativeBrowser.fixture = args.fixture or NativeBrowser.executable.parent / "examples" / (
        "studio-fixture" + NativeBrowser.executable.suffix
    )
    suite = unittest.TestSuite(NativeBrowser("test_" + name) for name in args.cases or CASES)
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
