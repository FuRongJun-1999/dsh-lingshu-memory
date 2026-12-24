"""通过真实可执行文件和隔离 Chromium 核对松笺工作台，不打开个人资料库。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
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
songjian_reader native_access managed_approval_and_withdrawal managed_date_and_purpose managed_concurrent_edits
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
""".split()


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
        if self._testMethodName in {
            "test_planner_calendar_and_matrix", "test_planner_keyboard_and_single_part",
            "test_life_narrow_filters_keep_input_and_reopen_the_selected_branch",
        }:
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

    def test_songjian_reader(self):
        """功能名：核对松笺实际首屏。适用条件：练习库。
        子功能：验证原件、选择、窄屏和四种持久化外观。不适用条件：不改操作系统或其他应用外观。
        """
        self.page.goto(self.http.origin + "/")
        expect(self.q(".sj-body")).not_to_be_empty()
        self.q(".sj-items [data-action=read]").nth(1).click()
        expect(self.q(".sj-items [data-action=read]").nth(1)).to_have_attribute("aria-pressed", "true")
        for tone, glass in [("light", "off"), ("light", "on"), ("dark", "on"), ("dark", "off")]:
            self.page.set_viewport_size({"width": 1340, "height": 810})
            for key, value in [("tone", tone), ("glass", glass)]:
                if self.q("html").get_attribute("data-" + key) != value:
                    self.q(f"#appearance [data-action={key}]").click()
            self.page.reload()
            expect(self.q(".sj-body")).not_to_be_empty()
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
