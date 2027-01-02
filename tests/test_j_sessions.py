"""场次比较及受限参考。"""

from datetime import UTC, date, datetime
from unittest import TestCase

from lingshu.kernel.parts import Document
from lingshu.plugins import session_evidence as sessions
from lingshu.plugins.term_search import anchored, word_anchored

DAY = date(2027, 1, 2)
AT = datetime(2027, 1, 2, tzinfo=UTC)
Q = "柳台第二场航模赛"


def note(key, content, **more):
    """功能名：制作一份可读的原始记录。适用条件：本模块内存对照。
    子功能：固定时间、工作与事项。不适用条件：不能替代完整权限验收。
    """
    return dict(dict(id=key, title="赛程", content=content, channel="raw", task="会场", matter="a",
                     area="common", occurred=AT.isoformat(), use="ready"), **more)


def check(rows, query=Q, automatic=False):
    """功能名：核对候选副本。适用条件：已明确原件标识和场次。
    子功能：设定固定当天，不污染下一问。不适用条件：不重演代理传输。
    """
    return sessions.arrange(query, [dict(item) for item in rows], automatic=automatic, incomplete=False, today=DAY)


class Sessions(TestCase):
    def test_stable_scores(self):
        """功能名：保留原始相关性分差。适用条件：不同场次多条候选。
        子功能：正反输入、日期和数字写法。不适用条件：不造额外同义候选。
        """
        for variant in ("2", "２", "两"):
            values = ("柳台第3场航模赛", f"柳台第{variant}场航模赛，南门见", f"柳台第{variant}场航模赛，下午两点在北门登记")
            for docs in (values, values[::-1]):
                items = tuple(Document(body, "library", "比赛通知", body, "", (), AT, None, "personal") for body in docs)
                old = {m.id: m.score for m in anchored(Q, items, AT)}
                new = {m.id: m.score for m in word_anchored(Q, items, AT)}
                a, b, c = values
                self.assertEqual(old.keys(), new.keys())
                self.assertTrue(old[a] > old[b] > old[c])
                self.assertTrue(new[b] > new[c] > new[a])
                self.assertAlmostEqual(old[b] - old[c], new[b] - new[c])

    def test_attribution(self):
        """功能名：分句和否定。适用条件：邻场或其他活动的状态。
        子功能：不把别的场次或活动的状态套给本场。不适用条件：不改原话。
        """
        for text in ("柳台第一场航模赛取消，柳台第二场航模赛照常", Q + "并没有取消", Q + "未被取消",
                     Q + "正常举行，柳台第三场航模赛停赛", Q + "照常，木工坊已取消"):
            with self.subTest(text=text):
                item, = check([note("x", text)])
                self.assertEqual(text, item["content"])
                self.assertTrue(item["session"]["current"])

    def test_intent(self):
        """功能名：变化优先与查证。适用条件：同一事项有多份记录。
        子功能：确认当前、原因、状态、旧时间与再次生效。不适用条件：不从资料日期推定活动发生日期。
        """
        old = note("a", Q + "，在南门集合", source_date="2026-12-08")
        last = note("b", Q + "，因雨取消", source_date="2026-12-15")
        rows = [old, last, note("c", Q + "，恢复举办", source_date="2026-12-12")]
        self.assertEqual([], check(rows, automatic=True))
        for q in (Q + "是否取消", Q + "为什么取消"):
            self.assertEqual("b", check(rows, q)[0]["id"])
        self.assertEqual(3, len(check(rows, "回顾" + Q)))
        rows.append(note("d", Q + "推迟到周日", source_date="2026-12-16"))
        self.assertEqual("周日", check(rows)[0]["session"]["time_text"])
        self.assertEqual(["d"], [r["id"] for r in check(rows, automatic=True)])
        rows.append(note("e", Q + "终止", source_date="2026-12-16"))
        self.assertEqual([], check(rows, automatic=True))
        self.assertTrue(all(r["session"]["state"] == "待核对" for r in check(rows)))

    def test_scope(self):
        """功能名：限制变化的可用范围。适用条件：同题、不同事项或者不同渠道。
        子功能：不跨渠道或事项改变状态，异地及相近活动保留参考。不适用条件：不可扩大阅读范围。
        """
        original = note("a", Q + "北门集合")
        for reason in (dict(matter="b"), dict(channel="derived"), dict(task="另一聊天", area="session")):
            rows = [original, note("b", Q + "已停办", **reason)]
            self.assertEqual(["a"], [r["id"] for r in check(rows, automatic=True)])
        for value in ("阳台第二场航模赛", "柳台第二场模型比赛", "柳台第三场航模赛"):
            item, = check([note("c", value)])
            self.assertTrue(item["reference_only"])
            self.assertIn("不符", item["session"]["checks"].values())
            self.assertNotIn("session", original)

    def test_written_forms(self):
        """功能名：区分日期和场次。适用条件：第二场与数量、场地、时间或其他编号。
        子功能：在明确的场次里等价比较四种写法。不适用条件：不猜测没有活动的顺序含义。
        """
        for n in "二两2２":
            event, _ = sessions.request("2月第" + n + "场次比赛")
            self.assertEqual(("2月", "2", "比赛"), (event.stamp, event.ordinal, event.activity))
        for text in ("两场比赛", "2号场地", "第二场地", "场地2", "第三轮", "第二章", "第12场", "第一场和第二场"):
            self.assertIsNone(sessions.request(text)[0])

    def test_date(self):
        """功能名：日期及未经证实的状态。适用条件：固定观察日。
        子功能：过时的日程、改期和传闻不当作当前安排。不适用条件：不计算任意自然语言日期。
        """
        for suffix in ("在2027年1月1日举行", "将推迟，时间待定", "可能取消", "推迟到2026-12-29", "昨天结束"):
            with self.subTest(suffix=suffix):
                self.assertEqual([], check([note("a", Q + suffix)], automatic=True))
        self.assertTrue(check([note("a", Q + "改期到2027-01-03")], automatic=True))
