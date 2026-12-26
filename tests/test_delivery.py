"""双通道公共入口。人工给定预期，用参考契约独立核对每份回执。"""

import importlib.util
import json
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.kernel.review import Receipt
from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_recall import Conversation, Recall
from lingshu.plugins.evidence import Quota
from lingshu.plugins.project_evidence import Assessment, expand, recall_evidence
from lingshu.plugins.search import builtins

NOW = datetime(2026, 4, 12, 9, tzinfo=UTC)
STEP = timedelta(minutes=1)
MATTER = "签收"
WORD = "周报"
SCOPE = Scope("demo", "reader")
HORIZON = Horizon(NOW, NOW)


def note(key, title="周报", body="我已签收。", **kwargs):
    """功能名：生成原件。
    适用条件：固定范围。
    子功能：分别指定版本和来源。
    不适用条件：不取真实账本。
    """
    return Note(key, "diary", "message", title, body, MATTER, NOW, key, **kwargs)


def engine(*notes):
    """功能名：建内存库。
    适用条件：同次提交。
    子功能：走内核追加与重放。
    不适用条件：不模拟认证。
    """
    host = Engine(MemoryStore(SCOPE), SCOPE, builtins("exact"))
    host.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=host.empty_head(),
        known=NOW,
        token="init",
    )
    return host


def inspect_claim(bound, phrase):
    """功能名：提供独立复核。
    适用条件：合成凭据在时限内。
    子功能：声明角色和立场。
    不适用条件：不授予读取权。
    """
    review = Receipt(
        bound,
        "author",
        "reviewer",
        "recall",
        "read",
        NOW - STEP,
        NOW,
        NOW + STEP,
        True,
        True,
    )
    speech = "summary" if bound.ident == "summary" else "statement"
    return Assessment(review, phrase, "document", speech, "affirm")


def query(host, **kw):
    """功能名：固定查证请求。
    适用条件：同一问题。
    子功能：转交独立选项。
    不适用条件：不读其他事项。
    """
    return recall_evidence(host, SCOPE, MATTER, WORD, horizon=HORIZON, **kw)


def check_wire(test, packet, inventory):
    """功能名：核对交付形状。
    适用条件：已交付结果。
    子功能：比对正文、计费和独立参考回执。
    不适用条件：不把摘要当签章。
    """
    encoded = canonical(packet).encode()
    test.assertEqual(inventory["packet_sha"], sha256(encoded).hexdigest())
    test.assertEqual(inventory["total_bytes"], len(encoded))
    test.assertEqual(inventory["truth_assurance"], "not_claimed")
    if importlib.util.find_spec("jsonschema"):
        from framework.evidence_pack import receipt

        test.assertEqual(receipt(packet), inventory)


class LedgerDelivery(unittest.TestCase):
    def setUp(self):
        """功能名：准备文档。
        适用条件：摘要命中、原件不含关键词。
        子功能：构造唯一依赖。
        不适用条件：不推测血缘。
        """
        self.raw = note("original", "签字联")
        self.summary = replace(
            note("summary", body="单据已签收。", paths=(("original",),)),
            kind="claim",
            part="library",
        )
        self.host = engine(self.raw, self.summary)

    def test_retained_parent_and_independent_review(self):
        """功能名：核对可读和可认证。
        适用条件：真实反查父项。
        子功能：查摘要、预算和父指纹。
        不适用条件：不承诺事实。
        """
        tentative = query(self.host)
        self.assertEqual(tentative.packet["decision"], "DEFER")
        self.assertIn("unverified", tentative.packet["coverage_gaps"])
        ready = query(self.host, resolve=inspect_claim)
        p = ready.packet
        self.assertTrue(p["coverage_certified"])
        self.assertEqual(p["raw"][0]["body"], self.raw.body)
        locator = p["raw"][0]["provenance"]["locator"]
        self.assertEqual(
            locator,
            {
                "node_id": "original",
                "revision": 1,
                "content_sha": sha256(self.raw.body.encode()).hexdigest(),
            },
        )
        self.assertEqual(p["derived"][0]["provenance"]["derived_from"], [locator])
        check_wire(self, p, ready.receipt)
        self.assertEqual(
            ready.receipt["items"],
            [r["provenance"] for k in ("raw", "derived") for r in p[k]],
        )

    def test_independent_quotas(self):
        """功能名：核对分路配额。
        适用条件：已核准摘要和原件。
        子功能：分别缩短一路和总包。
        不适用条件：不允许借用。
        """
        ready = query(self.host, resolve=inspect_claim)
        rb, db, size = (
            ready.receipt[k] for k in ("raw_bytes", "derived_bytes", "total_bytes")
        )
        for q, left, right in (
            (Quota(size, rb, db), True, True),
            (Quota(4096, rb - 1, db), False, True),
            (Quota(4096, rb, db - 1), True, False),
            (Quota(size - 1, rb, db), True, False),
        ):
            r = query(self.host, resolve=inspect_claim, quota=q)
            check_wire(self, r.packet, r.receipt)
            self.assertEqual(
                (bool(r.packet["raw"]), bool(r.packet["derived"])), (left, right)
            )
            self.assertEqual(r.packet["coverage_certified"], left and right)
            self.assertEqual("raw_unavailable" in r.packet["coverage_gaps"], not left)
            self.assertLessEqual(r.receipt["total_bytes"], q.total_bytes)
        with self.assertRaisesRegex(ValueError, "ENVELOPE"):
            query(self.host, quota=Quota(32))
        for invalid in (False, -1, 262145, 1.5):
            with self.assertRaises(Rejected):
                Quota(raw_bytes=invalid)

    def test_review_is_version_and_scope_specific(self):
        """功能名：拒绝伪复核。
        适用条件：上次有过凭据。
        子功能：变换问题、凭据和版本。
        不适用条件：不追认旧结论。
        """
        for mode in ("expired", "self", "question", "content", "parent", "unknown"):

            def invalid(bound, phrase):
                """功能名：改动一项。
                适用条件：合成凭据。
                子功能：构造不能沿用的旧证。
                不适用条件：不接真实宿主。
                """
                result = inspect_claim(bound, phrase)
                proof = result.receipt
                if mode == "parent" and bound.ident == "original":
                    return None
                if mode == "unknown":
                    return replace(result, role="unknown")
                if mode == "expired":
                    proof = replace(proof, expires_at=NOW)
                if mode == "question":
                    return replace(result, anchor="另一问题")
                if mode == "self":
                    proof = replace(proof, verifier=proof.author)
                if mode == "content":
                    proof = replace(proof, subject=replace(bound, content_sha="0" * 64))
                return replace(result, receipt=proof)

            denied = query(self.host, resolve=invalid).packet
            self.assertFalse(
                denied["raw"] or denied["derived"] or denied["coverage_certified"]
            )
        with self.assertRaises(Rejected):
            recall_evidence(
                self.host, Scope("other", "reader"), MATTER, WORD, horizon=HORIZON
            )

    def test_ambiguous_and_nested_lineage(self):
        """功能名：拒绝猜测来源。
        适用条件：多依据、间接转述、无原件的资料卡。
        子功能：断言不发布。
        不适用条件：不否定其他独立证据。
        """
        second = note("second", "第二联")
        for item in (
            replace(self.summary, paths=(("original",), ("second",))),
            replace(self.summary, paths=(("bridge",),)),
            replace(self.summary, paths=(), part="contacts", kind="profile"),
        ):
            x = engine(
                self.raw, second, note("bridge", "中间", paths=(("second",),)), item
            )
            p = query(x).packet
            self.assertIn("unverified", p["coverage_gaps"])
            self.assertFalse(p["raw"] or p["derived"])

    def test_suppression_before_ranking(self):
        """功能名：防止越界补证。
        适用条件：远端原件不可读。
        子功能：核对异事项、未来、归档和停用。
        不适用条件：不从数量推测隐件。
        """
        empty = query(engine(note("other", "其他"))).packet
        foreign = engine(replace(self.raw, event="别处"), self.summary)
        disabled = Engine(
            self.host.store, SCOPE, self.host.registry.subset(("library",))
        )
        self.assertEqual(query(foreign).packet, empty)
        self.assertEqual(query(disabled).packet, empty)
        early = Horizon(NOW - STEP, NOW - STEP)
        self.assertEqual(
            recall_evidence(self.host, SCOPE, MATTER, WORD, horizon=early).packet, empty
        )
        self.host.submit(
            (Change("archive", "original"),),
            known=NOW,
            token="file",
            expected=self.host.store.read().head,
        )
        self.assertEqual(query(self.host).packet, empty)

    def test_suppressed_dispute_body_match(self):
        """功能名：处理跨部件的残缺争议。适用条件：仅在正文命中。
        子功能：不认证单边覆盖，不输出争议内容，排除无关争议。不适用条件：推测停用侧的正文。
        """
        hidden = replace(note("B", "对方", "隐去内容"), part="contacts", kind="profile")
        for body, expected in (("周报尚未签收。", "DEFER"), ("另件待定。", "COVERED")):
            other = note("A", "签收记录", body, against=("B",))
            full = engine(hidden, other, note("C"))
            host = Engine(full.store, SCOPE, full.registry.subset(("diary", "library")))
            packet = query(host, resolve=inspect_claim).packet
            self.assertEqual(packet["decision"], expected)
            self.assertNotIn("隐去内容", canonical(packet))
            if expected == "DEFER":
                self.assertIn("conflict", packet["coverage_gaps"])
                self.assertFalse(packet["coverage_certified"] or packet["raw"])
                self.assertNotIn(body, canonical(packet))

    def test_disputes_and_reviews(self):
        """功能名：保留矛盾。
        适用条件：库内反证或两份复核立场不同。
        子功能：不单送一侧。
        不适用条件：不跨事项展现反证。
        """
        a, b = note("a"), note("b", body="尚未签收。")
        blocked = query(engine(a, replace(b, against=("a",), event="外部"))).packet
        self.assertIn("conflict", blocked["coverage_gaps"])
        self.assertNotIn("尚未签收", canonical(blocked))
        self.assertFalse(blocked["raw"])

        def classify(bound, phrase):
            """功能名：分别给出立场。
            适用条件：双方均有依据。
            子功能：设置一方否认。
            不适用条件：不按先后裁决。
            """
            return replace(
                inspect_claim(bound, phrase),
                position="affirm" if bound.ident == "a" else "deny",
            )

        host = engine(a, b)
        both = query(host, resolve=classify)
        self.assertEqual(both.packet["conflicts"], [WORD])
        self.assertEqual(len(both.packet["raw"]), 2)
        one = query(host, resolve=classify, quota=Quota(raw_bytes=440))
        self.assertFalse(one.packet["raw"])
        self.assertIn("budget_truncated", one.packet["coverage_gaps"])
        check_wire(self, one.packet, one.receipt)

    def test_reopen_and_withdraw(self):
        """功能名：用新授权回查旧交付。
        适用条件：先有读数。
        子功能：校验篡改、原件撤回和旧包失效。
        不适用条件：回执不授予读取。
        """
        p = query(self.host).packet["derived"][0]["provenance"]
        self.assertEqual(
            expand(self.host, SCOPE, MATTER, WORD, p, horizon=HORIZON),
            self.summary.body,
        )
        drift = dict(p, derived_from=[])
        self.assertIsNone(
            expand(self.host, SCOPE, MATTER, WORD, drift, horizon=HORIZON)
        )
        self.host.submit(
            (Change("withdraw", "original"),),
            known=NOW,
            token="stop",
            expected=self.host.store.read().head,
        )
        self.assertIsNone(expand(self.host, SCOPE, MATTER, WORD, p, horizon=HORIZON))

    def test_mcp_preflight_serialization_and_revocation(self):
        """功能名：实际入口交付。
        适用条件：启动器固定一次查证。
        子功能：验证额外参数和序列化时撤权。
        不适用条件：不开放身份注入。
        """
        options = dict(now=NOW, event=MATTER, evidence_pack=True)
        call = _read_batch
        observed = call(self.host.store, self.host.registry, queries=[WORD], **options)
        self.assertEqual(json.loads(observed), query(self.host).packet)
        for bad in ([], [WORD, WORD], {"queries": [WORD], "role": "user"}, None):
            with self.assertRaisesRegex(Rejected, "queries"):
                call(self.host.store, self.host.registry, queries=bad, **options)

        def withdraw(packet):
            """功能名：模拟交付竞态。
            适用条件：序列化瞬间。
            子功能：撤回根原文。
            不适用条件：不触碰个人库。
            """
            self.host.submit(
                (Change("withdraw", "original"),),
                known=NOW,
                token="deny",
                expected=self.host.store.read().head,
            )
            return canonical(packet)

        with (
            patch("lingshu.codex_mcp.canonical", side_effect=withdraw),
            self.assertRaisesRegex(Rejected, "stale"),
        ):
            call(self.host.store, self.host.registry, queries=[WORD], **options)


def history(*rows, binding="one"):
    """功能名：准备小窗口。
    适用条件：授权已由宿主完成。
    子功能：只装入给定轮次。
    不适用条件：不认领真实会话。
    """
    chat = Conversation(binding)
    chat.extend(binding, rows)
    return chat


class WindowDelivery(unittest.TestCase):
    def setUp(self):
        """功能名：固定发言人。
        适用条件：同轮两人。
        子功能：保持原始字节。
        不适用条件：不接外部模型。
        """
        self.first = Turn(
            11,
            (NOW - STEP).isoformat(),
            "书坊账本，预算38元。晚饭在家吃。",
            "我猜你付过45元。",
        )
        self.chat = history(self.first)

    def test_question_validation_before_lookup(self):
        """功能名：统一非法问题回执。适用条件：显式查证。
        子功能：查得到与查不到的输入都在入口拒绝。不适用条件：屏蔽正常空白。
        """
        for q in ("书坊\x0c", "书坊\x01", "不存在的词\x0c", "问" * 129 + "\ud800"):
            with self.subTest(q=ascii(q)), self.assertRaisesRegex(ValueError, "^question$"):
                self.chat.lookup("one", q, now=NOW, evidence=Quota())
        self.assertEqual(self.chat.lookup("one", "书坊", now=NOW, evidence=Quota()).status, "ready")

    def test_wire_replay_and_roles(self):
        """功能名：区分发言和事实。
        适用条件：显式查询。
        子功能：核对版本、原文、字节与用户可见文本。
        不适用条件：不核准助手的猜测。
        """
        simple = self.chat.lookup("one", "书坊", now=NOW)
        self.assertIsNone(simple.evidence)
        self.assertIsNone(self.chat.review("one", "书坊", now=NOW).receipt)
        response = self.chat.lookup("one", "书坊", now=NOW, evidence=Quota())
        self.assertEqual(response.used_turns, (11,))
        p = response.evidence
        check_wire(self, p, response.receipt)
        self.assertEqual(p["decision"], "DEFER")
        self.assertIn(p["reading_contract"], response.prompt)
        self.assertIn("unverified", p["coverage_gaps"])
        self.assertEqual(
            [r["body"] for r in p["raw"]], [self.first.user, self.first.assistant]
        )
        self.assertEqual(
            [r["provenance"]["role"] for r in p["raw"]], ["user", "assistant"]
        )
        for r in p["raw"]:
            self.assertIn(r["body"], response.prompt)
            source = r["provenance"]
            self.assertEqual(
                self.chat.expand_evidence("one", "书坊", source, now=NOW), r["body"]
            )
            with self.subTest(cause="布尔值不能冒充修订号"):
                changed = dict(source, locator=dict(source["locator"], revision=True))
                self.assertIsNone(
                    self.chat.expand_evidence("one", "书坊", changed, now=NOW)
                )

    def test_lead_preserves_parent(self):
        """功能名：单独交付派生线索。
        适用条件：原文通道不足。
        子功能：检查血缘、回查与撤权。
        不适用条件：不能将地址计入原轮。
        """
        q = Quota(raw_bytes=0)
        r = self.chat.lookup("one", "书坊", now=NOW, evidence=q)
        self.assertEqual(r.used_turns, ())
        self.assertEqual(r.status, "ready")
        check_wire(self, r.evidence, r.receipt)
        self.assertIn("raw_unavailable", r.evidence["coverage_gaps"])
        self.assertNotIn(self.first.user, r.prompt)
        self.assertNotIn(self.first.assistant, r.prompt)
        (row,) = r.evidence["derived"]
        label = row["provenance"]
        self.assertIn("书坊", row["body"])
        self.assertEqual(len(label["derived_from"]), 1)
        self.assertEqual(
            label["derived_from"][0]["content_sha"],
            sha256(self.first.user.encode()).hexdigest(),
        )
        args = dict(now=NOW, evidence=q, parent=True)
        self.assertEqual(
            self.chat.expand_evidence("one", "书坊", label, **args), self.first.user
        )
        for c, b in (
            (self.chat, "two"),
            (history(), "one"),
            (history(self.first, binding="two"), "two"),
            (history(replace(self.first, user=self.first.user + "补充。")), "one"),
        ):
            self.assertIsNone(c.expand_evidence(b, "书坊", label, **args))
        self.assertIsNone(
            self.chat.expand_evidence("one", "书坊", label, only=frozenset(), **args)
        )

    def test_limited_window(self):
        """功能名：防止补查扩大权限。
        适用条件：只授权某些原轮。
        子功能：排除无关发言和摘要。
        不适用条件：不因查不到而解除限定。
        """
        c = history(
            self.first, Turn(62, NOW.isoformat(), "书坊密封件记得交付。", "不能串入。")
        )
        a = c.lookup("one", "书坊", now=NOW, evidence=Quota(), only=frozenset({11}))
        self.assertEqual(a.used_turns, (11,))
        self.assertNotIn("密封件", canonical(a.evidence))
        self.assertFalse(a.evidence["derived"])
        self.assertEqual(
            c.lookup("old", "书坊", now=NOW, evidence=Quota()), Recall("stale")
        )
        self.assertEqual(
            c.lookup("one", "换个话题", now=NOW, evidence=Quota()), Recall("quiet")
        )
        with self.assertRaisesRegex(ValueError, "future"):
            c.lookup("one", "书坊", now=NOW - STEP, evidence=Quota())
        with self.assertRaisesRegex(ValueError, "evidence"):
            c.lookup("one", "书坊", now=NOW, evidence=True)

    def test_no_recent_only(self):
        """功能名：区分没有、超额与仅有近况。
        适用条件：缺匹配或原件过长。
        子功能：不截断后冒充整条。
        不适用条件：不许用无关内容填空。
        """
        for c in (history(), self.chat):
            r = c.lookup("one", "灯塔", now=NOW, evidence=Quota())
            self.assertEqual((r.status, r.prompt), ("empty", ""))
            self.assertIn("missing_anchor", r.evidence["coverage_gaps"])
            check_wire(self, r.evidence, r.receipt)
        over = history(
            replace(self.first, user="灯塔" * 1599), Turn(82, NOW.isoformat(), "饮茶。")
        )
        r = over.lookup("one", "灯塔", now=NOW, evidence=Quota())
        self.assertEqual((r.status, r.prompt, r.used_turns), ("budget", "", ()))

    def test_correction_never_split(self):
        """功能名：不单送被订正的旧话。
        适用条件：紧邻更正、取消。
        子功能：逐层收紧预算，检查限定入口。
        不适用条件：不从修正词判真。
        """
        for cue in ("改成", "取消"):
            changed = Turn(12, NOW.isoformat(), cue + "其他安排。")
            c = history(self.first, changed)
            r = c.lookup("one", "书坊", now=NOW, evidence=Quota(), only=frozenset({11}))
            self.assertEqual(r, Recall("incomplete"))
            for chars in (0, 350, 465, 800, 3200):
                for size in (100, 650, 1220, 4096, 32768):
                    r = c.lookup(
                        "one", "书坊", now=NOW, max_chars=chars, evidence=Quota(size)
                    )
                    self.assertLessEqual(len(r.prompt), chars)
                    if r.status == "ready":
                        self.assertLessEqual(r.receipt["total_bytes"], size)
                        self.assertTrue(11 not in r.used_turns or 12 in r.used_turns)
                        check_wire(self, r.evidence, r.receipt)
                    else:
                        self.assertFalse(r.prompt or r.used_turns)
            self.assertEqual(r.used_turns, (11, 12))

    def test_dates_keep_clock_and_scope(self):
        """功能名：保留原日期和派生时标。
        适用条件：相对日期。
        子功能：跟随原日历规则，不跨时区补齐。
        不适用条件：不代表已经完成。
        """
        row = Turn(
            51,
            (NOW - timedelta(days=1)).isoformat(),
            "提醒我明天上午去河港面试，别忘了。",
            "我会提醒你。",
        )
        c = history(row)
        query_text = "早安，刚起床。"
        p = c.lookup("one", query_text, now=NOW, evidence=Quota())
        self.assertTrue(p.reminders)
        self.assertIn("2026-04-12", p.prompt)
        self.assertEqual(p.used_turns, (51,))
        check_wire(self, p.evidence, p.receipt)
        self.assertEqual(
            p.evidence["derived"][0]["provenance"]["derived_from"],
            [p.evidence["raw"][0]["provenance"]["locator"]],
        )
        self.assertEqual(
            c.lookup(
                "one", query_text, now=NOW, evidence=Quota(), only=frozenset({52})
            ),
            Recall("incomplete"),
        )
        self.assertEqual(
            c.lookup("one", query_text, now=NOW, evidence=Quota(raw_bytes=0)),
            Recall("budget"),
        )

    def test_form_vocabulary_and_plans(self):
        """功能名：从栏目回到口语自述。
        适用条件：自述原文不带栏目名，身份、计划和助手推测在同一窗口中。
        子功能：复核主体、打算和猜测的位置，不用时间近替代命中。
        不适用条件：不由名称认领用户，不把承诺当作完成状态。
        """
        rows = (
            Turn(1, (NOW - STEP).isoformat(), "我叫古桐，正在整理图册。"),
            Turn(6, NOW.isoformat(), "打算下次换楼层。", "我猜你家住在西边。"),
            *(Turn(i, NOW.isoformat(), "看风景。") for i in range(10, 24)),
        )
        c = history(*rows)
        r = c.lookup("one", "姓名", now=NOW, evidence=Quota())
        self.assertIn(1, r.used_turns)
        self.assertFalse(r.evidence["coverage_certified"])
        scoped = c.lookup(
            "one", "换楼层", now=NOW, only=frozenset({6}), evidence=Quota()
        )
        self.assertEqual(
            ["plan", "guess"],
            [x["provenance"]["speech"] for x in scoped.evidence["raw"]],
        )
        self.assertIn("含计划", scoped.prompt)
        self.assertIn("含推测", scoped.prompt)

    def test_cross_references_require_real_parents(self):
        """功能名：同词跨轮提及只建立索引。
        适用条件：不同人物先后说到同一物件，助手也提到了同词。
        子功能：核对两份用户原文、派生绑定与换版失效，不计助手的复述。
        不适用条件：不推定两件事相同。
        """
        a = Turn(5, (NOW - STEP).isoformat(), "小吴的雨伞是黑色。")
        b = Turn(7, NOW.isoformat(), "老赵的雨伞是蓝色。", "雨伞在门口。")
        c = history(a, b)
        r = c.lookup("one", "雨伞", now=NOW, evidence=Quota())
        check_wire(self, r.evidence, r.receipt)
        (index,) = r.evidence["derived"]
        p = index["provenance"]
        self.assertIn("第5、7轮", index["body"])
        # 通道按相关性排，派生关系按原轮排。两者可以相反。
        parents = {
            x["body"]: x["provenance"]["locator"]
            for x in r.evidence["raw"]
            if x["provenance"]["role"] == "user"
        }
        self.assertEqual(p["derived_from"], [parents[a.user], parents[b.user]])
        self.assertEqual(c.expand_evidence("one", "雨伞", p, now=NOW), index["body"])
        self.assertIsNone(c.expand_evidence("one", "雨伞", p, now=NOW, parent=True))
        self.assertIsNone(history(a).expand_evidence("one", "雨伞", p, now=NOW))
        without = c.lookup("one", "雨伞", now=NOW, evidence=Quota(derived_bytes=0))
        self.assertFalse(without.evidence["derived"])
        self.assertEqual(r.used_turns, without.used_turns)

    def test_selected_turn_keeps_reckoning_separate_from_withdrawal(self):
        """功能名：核对指定轮的紧邻变更。
        适用条件：只选择首轮，分别用普通和双通道查证。
        子功能：计算不阻断原件，另有撤回或改期仍暂缓，断号或超时不连组。
        不适用条件：不从算账推断预算已经支付。
        """
        for text, seconds, number, expected in (
            ("算了两遍，还是这个结果。", 1500, 12, "ready"),
            ("算了一笔费用。", 60, 12, "ready"),
            ("算了，别买了。", 1500, 12, "incomplete"),
            ("算了两遍，还是取消了。", 60, 12, "incomplete"),
            ("算了两遍，我不去了。", 60, 12, "incomplete"),
            ("算了一笔费用，原计划延期。", 60, 12, "incomplete"),
            ("更正，改成50元，重新算了一遍。", 60, 12, "incomplete"),
            ("取消了。", 1501, 12, "ready"),
            ("取消了。", 60, 13, "ready"),
        ):
            first = replace(self.first, time=(NOW - timedelta(seconds=seconds)).isoformat())
            chat = history(first, Turn(number, NOW.isoformat(), text))
            for quota in (None, Quota()):
                with self.subTest(text=text, seconds=seconds, number=number, quota=quota):
                    packet = chat.lookup(
                        "one", "书坊", now=NOW, only=frozenset({11}), evidence=quota
                    )
                    self.assertEqual(packet.status, expected)
                    self.assertNotIn(text, packet.prompt)
                    if expected == "ready":
                        self.assertEqual(packet.used_turns, (11,))
                        self.assertIn(first.user, packet.prompt)
                    else:
                        self.assertEqual(packet, Recall("incomplete"))

    def test_reckoning_is_not_withdrawal(self):
        """功能名：把计算和撤销分开。
        适用条件：上一句有原约，紧接的口语含计算或撤销表达。
        子功能：只隔离真正需要同时复核的改口，保留计算后又撤销的情况。
        不适用条件：不据此解释其他未标注的状态变化。
        """
        from lingshu.plugins._chat_evidence import _coupled

        for message, expected in (
            ("算了两遍，还是这个结果。", None),
            ("算了，我不去了。", 2),
            ("算了一笔开销，还是取消了。", 2),
        ):
            c = history(self.first, Turn(12, NOW.isoformat(), message))
            self.assertEqual(_coupled(c._index, 1), expected)
