"""联系人投影的常驻回归。仅使用临时资料和内置规则，无宿主、网络或模型。"""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters import portrait_index
from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins.portrait_history import phase, past_year
from lingshu.plugins.portrait_names import find_names


class ContactProjectionTests(unittest.TestCase):
    def setUp(self):
        """功能名：创建隔离实例。适用条件：每项独立。子功能：默认核对人类批准后切换测试权限。不适用条件：不接入日常资料。"""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.owner = Persona(open_instance(Path(temp.name) / "one", create=True))
        self.assertEqual(self.call("memory_status")["mode"], "ask")
        self.owner.switch("full", 0)

    def call(self, tool, chat="one", **kwargs):
        """功能名：传递测试聊天。适用条件：临时实例。子功能：按聊天明确分开。不适用条件：不代替宿主协议测试。"""
        return self.owner.agent(tool, kwargs, source=session({"lingshu/thread": chat}))

    def save(self, body, **extra):
        """功能名：写入合成原话。适用条件：测试资料。子功能：检查保存结果。不适用条件：不能代替用户批准。"""
        result = self.call("remember", title="来访", content=body, **extra)
        self.assertEqual("saved", result["status"])
        return result["id"]

    def people(self, **kwargs):
        """功能名：按发送范围读取联系人。适用条件：临时实例。子功能：复用服务读取。不适用条件：不读取后台表。"""
        return self.call("recall", kind="people", **kwargs)

    def test_dates_sources_and_completion(self):
        """功能名：核对发生时间与说话人。适用条件：同一原话中的相邻分句。子功能：保留精确时间、存疑标志和进度。不适用条件：不把未取消当作已取消。"""
        from types import SimpleNamespace
        from lingshu.plugins.portrait_history import occurrence

        source = SimpleNamespace(tags=["资料标注日期 2026-13-01"], occurred=datetime.fromisoformat("2026-05-01T00:00:00+08:00"))
        self.assertEqual(("", "时间未注明"), occurrence(source, "参加会议。"))
        self.assertEqual("2026-01-01", occurrence(source, "最近张三在2026-01-01完成交付。")[0])
        self.assertEqual("已完成", phase("会议延期后已完成"))
        self.assertEqual("已完成", phase("此前计划已完成"))
        self.assertNotEqual("已取消", phase("会议未取消"))
        for name, clause, kind in (("张三", "据说，张三喜欢茶", "third_party"),
                                   ("李四", "李四说，他喜欢茶", "self_report"),
                                   ("陈明", "可能陈明自述喜欢茶", "self_report")):
            self.save(f"请记住{name}。{clause}。")
            person, = self.people(query=name)["items"]
            content, = self.people(target=person["id"])["items"]
            fact, = [e for e in content["entries"] if e["kind"] == "person_info"]
            self.assertEqual(kind, fact["origin"])
            if name == "陈明":
                self.assertIn("存疑", fact["check"])

    def test_joint_activity_and_role_boundaries(self):
        """功能名：检查分工和共同活动。适用条件：本人、另一主体及否定。子功能：保留真正共同经历。不适用条件：不推定第三人的关系。"""
        from lingshu.plugins.portrait_history import edges, gathering, perspective

        pair = {"张三": "one", "李四": "two"}
        self.assertFalse(list(edges("张三是李四的朋友的哥哥", pair)))
        self.assertEqual([("one", "two", "朋友", False, False)], list(edges("张三是李四的朋友", pair)))
        for phrase in ("未共同参加会议", "疑似共同参加会议", "并未一起开会"):
            self.assertFalse(gathering("张三和李四" + phrase, pair, {}))
        self.assertTrue(gathering("张三和李四共同参加书展", pair, {}))
        text, role = perspective("张三没有负责设计。王五完成了报告。", {"张三": "one"}, "one")
        self.assertNotIn("报告", text)
        self.assertFalse(role)

    def test_one_original_separate_gifts(self):
        """功能名：按人分开偏好。适用条件：同一原件中两个人分别表达爱好。
        子功能：改变问话顺序并检查共同活动节选。不适用条件：不把偏好归给另一人。
        """
        from lingshu.plugins.portrait_history import joint_evidence

        self.save("周扬是我的同事，陈晨是我的同学。周扬喜欢大海，陈晨喜欢网球。")
        for pair in ("周扬和陈晨", "陈晨和周扬"):
            items = self.call("recall", query=f"给{pair}准备生日礼物。")["items"]
            self.assertEqual(1, len(items))
            result = items[0]["contact_fragments"]
            self.assertEqual([1, 1], [len(e["people"]) for e in result])
            self.assertEqual({"周扬": "周扬喜欢大海", "陈晨": "陈晨喜欢网球"},
                             {e["people"][0]["name"]: e["excerpt"] for e in result})
        for suffix in ("时陈云说喜欢摄影", "，陈云说喜欢摄影", "，同行者喜欢摄影"):
            self.assertEqual("陈红和陈云一起吃饭", joint_evidence(
                "陈红和陈云一起吃饭" + suffix, {"陈红": "a", "陈云": "b"}, {}))

    def test_original_without_profile_conclusion(self):
        """功能名：保留文字的精确命中。适用条件：题名含人名，原件没说偏好。
        子功能：给出可查证原话，新增同名者时停下人物归属。不适用条件：不根据标题拼凑偏好。
        """
        title = "给刘佳买生日礼物"
        note = self.call("remember", title=title, content="刘佳是我的大学同学。预算二百元。")
        for ambiguous in (False, True):
            if ambiguous:
                self.save("刘佳是我的同事。")
            result = self.call("recall", query=title)
            self.assertEqual(ambiguous, result.get("ambiguous", False))
            row, = result["items"]
            self.assertEqual(note["id"], row["id"])
            self.assertTrue(row["reference_only"])
            self.assertNotIn("contact", row)
            found = self.call("recall", query="给刘佳准备什么生日礼物？")["items"]
            if ambiguous:
                self.assertFalse(found)
            else:
                self.assertEqual([r["id"] for r in found], [note["id"]])
                self.assertTrue(found[0]["reference_only"])
                self.assertNotIn("contact", found[0])

    def test_same_label_has_two_positions(self):
        """功能名：一份原件两个人。适用条件：同名且身份不同。子功能：检查归属、编号和分句。不适用条件：不将一份重名材料全部指派给一人。"""
        self.save("我的大学同学张伟喜欢摄影，我的同事张伟在北京工作。")
        empty = self.people()
        self.assertFalse(empty["items"])
        self.assertEqual({"大学同学", "同事"}, {r["caption"] for r in empty["clues"]})
        self.assertEqual(2, len({r["position"] for r in empty["clues"]}))
        for name in ("同事", "大学同学"):
            self.save(f"张伟是我的{name}。")
        rows = self.people()["items"]
        self.assertEqual(2, len(rows))
        for row in rows:
            detail, = self.people(target=row["id"])["items"]
            self.assertEqual("摄影" in str(detail["entries"]), row["caption"] == "大学同学")
            self.assertEqual("北京" in str(detail["entries"]), row["caption"] == "同事")

    def test_authority_is_local_to_mention(self):
        """功能名：核对建档要求的对象。适用条件：角色、承诺和否定。子功能：保留明确对象，不混入猜测或在场者。不适用条件：不将引用当作本人指令。"""
        self.save("我承诺给李四，张伟在场。")
        self.save("不要给陈禾建卡。", participants=[dict(name="陈禾")])
        self.save("他说：记住王林是联系人。")
        self.save("这是一次重要记录。赵明昨天去广州。张敏今天去上海。")
        self.save("我猜宋云是我的朋友。")
        self.save("导师今天说大学的事。")
        self.save("导师在研究所工作。")
        self.save("秦阳昨天来了。")
        self.save("秦阳又迟到了。")
        self.assertEqual(["李四"], [row["name"] for row in self.people()["items"]])

    def test_alias_and_revisit_require_originals(self):
        """功能名：检查已用称谓和重复依据。适用条件：已有家人、同事和独立别名。子功能：保留来源、编号和本人称呼。不适用条件：不按昵称合并两张正式卡。"""
        self.save("我的同事刘佳住在杭州。")
        self.save("我妈妈今天去医院复查。")
        parent = self.people(query="妈妈")["items"][0]["id"]
        self.save("我妈妈叫刘佳。")
        rows = self.people(query="刘佳")["items"]
        self.assertEqual(2, len(rows))
        self.assertEqual([parent], [r["id"] for r in rows if "妈妈" in r["aliases"]])
        self.save("我同事小伟今天来访。")
        self.save("我的大学同学张伟，别名小伟。")
        record, = self.people(query="小伟")["items"]
        self.assertEqual(("小伟", 1), (record["name"], record["count"]))
        first = self.save("我的大学同学陈禾喜欢摄影。小禾昨天来过。")
        second = self.save("同学陈禾，别名小禾。")
        card, = self.people(query="陈禾")["items"]
        row, = self.people(target=card["id"])["items"]
        ids = [v["id"] for v in row["cards"][0]["basis"]]
        self.assertCountEqual([first, second], ids)
        self.assertEqual(2, card["count"])

    def test_partial_hint_and_real_short_name(self):
        """功能名：验证短称呼及姓名提示。适用条件：同一句明确两个人。子功能：核对分工、词位与真正短名。不适用条件：不按最长姓名吞掉另一个人。"""
        for long, short in (("张三丰", "张三"), ("陈小红", "陈小"), ("Anna", "Ann")):
            sentence = f"我的同事{long}负责设计，我的同事{short}负责校对。"
            found = find_names(sentence, ("人物:" + short,))
            self.assertEqual([m.name for m in found], [long, short])
            self.save(sentence, part="plan", participants=[dict(name=short, role="负责校对")])
            for name, role in ((long, "负责设计"), (short, "负责校对")):
                person, = [p for p in self.people()["items"] if p["name"] == name]
                card, = self.people(target=person["id"])["items"]
                event, = [r for r in card["entries"] if r["kind"] == "experience"]
                self.assertEqual(role, event["role"])
                self.assertEqual(f"我的同事{name}{role}", event["statement"])

    def test_plan_hint_role_requires_evidence(self):
        """功能名：验证分工证据。适用条件：计划中的否定和多人。子功能：错误提示不入库，原文可单独保存。不适用条件：不强制指定每一位参与人。"""
        hint = [dict(name="张三", role="负责活动")]
        for line in ("张三没有负责活动。", "张三请李四负责活动。", "张三不再负责活动。", "可能张三负责活动。"):
            with self.assertRaisesRegex(Rejected, "contact_hint"):
                self.call("remember", part="plan", title="月会", content=line, participants=hint)
        self.assertFalse(self.people()["items"])
        self.save("我的同事张三丰负责活动。", part="plan", participants=hint)
        card, = self.people()["items"]
        self.assertEqual(card["name"], "张三丰")

    def test_qualified_role_reaches_name(self):
        """功能名：无名者补充本名。适用条件：明确对应。子功能：保留原编号和称谓。不适用条件：不把招聘职位当成人。"""
        self.save("公司采购负责人答应周五送来样品。")
        (first,) = self.people()["items"]
        self.save("公司采购负责人就是王敏。")
        self.save("招聘项目负责人，所有部门经理都要参加。")
        (latest,) = self.people()["items"]
        self.assertEqual((first["id"], "王敏"), (latest["id"], latest["name"]))
        self.assertIn("公司采购负责人", latest["aliases"])
        self.assertEqual(2, latest["count"])

    def test_scope_before_counts_and_details(self):
        """功能名：验证范围先于汇总。适用条件：同人两个事项。子功能：正文、计数、进度、私有线索均受限。不适用条件：不改变权限。"""
        self.save("我的同事苏琳负责美术。", matter="学校")
        self.save("我的同事苏琳负责采购。", matter="市场")
        self.save("我的同事唐明别名小唐，住在青岛。", area="session")
        (one,) = self.people(chat="two", cross=True)["items"]
        self.assertEqual(one["count"], 2)
        other = self.people(chat="two", cross=True, target=one["id"], matter="市场")
        self.assertEqual(other["organizing"]["total"], 1)
        self.assertEqual(other["items"][0]["count"], 1)
        self.assertIn("采购", str(other))
        self.assertFalse(any(w in str(other) for w in ("美术", "小唐", "唐明", "青岛")))
        self.assertFalse(self.people(chat="two", cross=False)["items"])

    def test_late_history_ends_at_actual_date(self):
        """功能名：验证补录早期合作。适用条件：结束记录先于早期经历保存。子功能：按发生时间回溯，结束证据可查。不适用条件：不猜测模糊日期。"""
        self.save("请记住曹雪和高阳。")
        end = self.save("2025年3月2日，之前的曹雪和上次的高阳结束了合作。")
        start = self.save("2023年6月8日，之前的曹雪和上次的高阳共同完成设计。")
        graph = self.owner.local("directory", dict(kind="portrait_map"))
        (edge,) = graph["links"]
        self.assertEqual(("2023-06-08", "2025-03-02"), (edge["when"], edge["ended"]))
        source = self.people(target=edge["source"])["items"][0]
        (relation,) = [e for e in source["entries"] if e["kind"] == "relation"]
        self.assertEqual({start, end}, {s["id"] for s in relation["sources"]})

    def test_distinct_events_and_relative_years(self):
        """功能名：分开独立事件。适用条件：同条记录的独立句子。子功能：相对年、未完成语气和参与者。不适用条件：不替用户下因果结论。"""
        self.save("十年前我的老师陈娟在成都工作。何平是我的同事，住在北京。")
        graph = self.owner.local("directory", dict(kind="portrait_map"))
        self.assertEqual([], graph["events"])
        (one,) = self.people(query="陈娟")["items"]
        info = self.people(target=one["id"])["items"][0]["entries"]
        self.assertTrue(info)
        for entry in info:
            self.assertNotIn("何平", entry["statement"])
            self.assertEqual(
                int(entry["when"]),
                datetime.fromisoformat(entry["at"]).astimezone().year - 10,
            )
        self.assertEqual(23, past_year("二十三年前"))
        self.assertEqual(2, past_year("两年前"))
        self.assertIsNone(past_year("几年前"))
        for text in (
            "尚未完成",
            "未能如期送达",
            "争取尽早完成",
            "准备完成",
            "无法完成",
        ):
            self.assertNotEqual("已完成", phase(text))

    def test_reopen_and_enable_do_not_start_empty_work(self):
        """功能名：已完成的索引不占用后台文件。适用条件：完整小库。子功能：复开、暂停与恢复均无需额外线程。不适用条件：不跳过缺失原件的整理。"""
        self.save("张伟是我的大学同学。")
        owner = Persona(open_instance(self.owner.store.path.parent))
        self.addCleanup(portrait_index.stop, owner)
        portrait_index.start(owner)
        self.assertIsNone(owner._contact_worker)
        _, enabled, revision = owner.settings()
        revision = owner.configure(True, enabled, revision)
        owner.configure(False, enabled, revision)
        self.assertIsNone(owner._contact_worker)
        self.assertEqual(1, len(self.people()["items"]))

    def test_closing_studio_ends_batches_and_reopen_repairs_cache(self):
        """功能名：关停后不占用资料。适用条件：中断一轮重试。子功能：关窗收回回填线程，重开核对摘要和原件。不适用条件：不模拟系统断电。"""
        from threading import Event

        from lingshu.adapters.instance import catalog
        from lingshu.studio.server import Studio
        from lingshu.studio.session import Session

        self.save("大学同学张伟喜欢摄影。")
        original = portrait_index.read_cache(self.owner.store)
        self.assertEqual(1, len(original))
        with catalog(self.owner.store, write=True) as db:
            db.execute("UPDATE contact_ranges SET ranges='broken'")
        reached = Event()

        def retry(*args):
            """功能名：模拟短暂不可用。适用条件：回填线程已启动。子功能：记录进入批处理并触发退让。不适用条件：不修改正在读取的原件。"""
            reached.set()
            raise OSError("temporary")

        with patch.object(portrait_index, "batch", side_effect=retry):
            with Studio(Session(self.owner.store, persona=self.owner)):
                self.assertTrue(reached.wait(5))
                worker = self.owner._contact_worker
            self.assertTrue(worker.ending.is_set())
            self.assertFalse(worker.is_alive())
        reopened = Persona(open_instance(self.owner.store.path.parent))
        self.addCleanup(portrait_index.stop, reopened)
        portrait_index.start(reopened)
        reopened._contact_worker.join(5)
        self.assertFalse(reopened._contact_worker.is_alive())
        self.assertEqual(original, portrait_index.read_cache(reopened.store))
        self.assertEqual(1, len(self.people()["items"]))

    def test_contact_failures_are_recoverable(self):
        """功能名：模拟索引写入中断。适用条件：临时库。子功能：提交原件后补齐，重建不增加重复记录。不适用条件：不注入真实故障。"""
        with (
            patch.object(portrait_index, "start"),
            patch.object(portrait_index, "encode", side_effect=OSError("不可用")),
        ):
            self.save("张伟是我的大学同学，他喜欢摄影。")
        self.owner._contact_failed = True
        summary = self.call("memory_status")["contacts"]
        self.assertEqual(summary["pending"], 1)
        self.assertTrue(summary["retry"])
        self.assertEqual(0, portrait_index.batch(self.owner))
        self.assertEqual(0, portrait_index.batch(self.owner))
        self.assertEqual(1, len(self.people()["items"]))
        self.assertNotIn("retry", self.call("memory_status")["contacts"])

    def test_generated_digits_and_sensitive_source(self):
        """功能名：核对隐私规则只面向材料。适用条件：随机人物编号含长数字。子功能：保留无害节选，拦截原件、姓名及角色的号码。不适用条件：不在节选显示人物编号。"""
        from lingshu.plugins.association import contacts

        sequence = "12345678901"
        person = dict(id="auto.abc" + sequence + "ab" * 9, name="张伟")
        detail = dict(
            scene="gift", people=[person], excerpt="他喜欢摄影", origin="原件记载"
        )
        row = dict(
            contact=detail,
            id="note",
            part="diary",
            title="布展",
            content="张伟是我的同学，他喜欢摄影，他负责后端。",
            occurred="2026-12-31",
            saved_by="合成",
            use="incomplete",
            basis=[],
            channel="raw",
            area="common",
        )
        actual = contacts([row])
        self.assertEqual("found", actual["status"])
        self.assertNotIn(sequence, str(actual))
        for risky in (
            dict(row, use="核对"),
            dict(row, use="unavailable"),
            dict(row, part="plan"),
            dict(row, title=sequence),
            dict(row, content=row["content"] + sequence),
            dict(row, contact=dict(detail, people=[dict(person, name=sequence)])),
            dict(row, contact=dict(detail, people=[dict(person, role=sequence)])),
        ):
            self.assertEqual("silent", contacts([risky])["status"])

    def test_examples_queries_and_namesakes(self):
        """功能名：核对预览与人物归属。适用条件：示例跨句、问题及同份原件内重名。子功能：示例与询问不建档，重名先停用关联。不适用条件：不代替人工判断。"""
        from lingshu.plugins.portrait_changes import direct_preview

        for data in (
            dict(title="举例", content="刘欣是我的同事。"),
            dict(title="记录", content="这是示例。刘欣是我的同事。"),
            dict(title="记录", content="你记得刘欣是我的同事吗？"),
        ):
            self.assertEqual([], direct_preview(data))
            self.assertEqual("saved", self.call("remember", **data)["status"])
        for text in (
            "请记住合同，周一和老板谈。",
            "记住苹果是水果。",
            "请记住手机号码。",
            "老师们今天开会。",
        ):
            self.assertEqual([], find_names(text))
        self.assertFalse(self.people()["items"])
        self.save("我的同事刘欣和另一位也叫刘欣的人在上海碰面。")
        self.assertFalse(self.people()["items"])
        self.assertFalse(self.people()["clues"][0]["assignable"])
        self.save("示例。张三是我的同学。现实中，我和刘佳是同事。")
        self.assertEqual(["刘佳"], [v["name"] for v in self.people()["items"]])

    def test_relative_and_first_person(self):
        """功能名：核对亲属明确补名。适用条件：先提母亲，再指明姓名。子功能：保留编号、核对方向，不把自述者算入陌生关系。不适用条件：不推测无证据的家属关系。"""
        self.save("我妈妈刚搬到南京。")
        first = self.people()["items"][0]["id"]
        self.save("刘佳是我的妈妈。")
        (mom,) = self.people()["items"]
        self.assertEqual((first, "刘佳", 2), (mom["id"], mom["name"], mom["count"]))
        self.save("我叫石明，我有个朋友叫刘丽。")
        self.save("刘欣和我是同事。")
        self.save("我猜之前的刘欣和上次的刘丽是好朋友。")
        self.assertEqual(
            {"刘佳", "刘丽", "刘欣"}, {v["name"] for v in self.people()["items"]}
        )
        links = self.owner.local("directory", dict(kind="portrait_map"))["links"]
        self.assertEqual({"妈妈", "朋友", "同事"}, {r["label"] for r in links})
        self.assertTrue(all(r["right"] == "speaker.user" for r in links))
        self.assertFalse(next(r["symmetric"] for r in links if r["label"] == "朋友"))

    def test_quoted_or_possible_relations_cannot_become_links(self):
        """功能名：核对举例和推测。适用条件：明确虚构、转述和已知的两人。子功能：拦截非正式关系。不适用条件：不判断真人身份。"""
        self.assertFalse(find_names("比如林琴是我的朋友。"))
        self.save("请记住魏安和林琴。")
        self.save("我猜之前的魏安和上次的林琴是朋友。")
        self.assertEqual(
            [], self.owner.local("directory", dict(kind="portrait_map"))["links"]
        )

    def test_fault_after_publish_returns_saved_once(self):
        """功能名：区分提交与附加整理失败。适用条件：受管会话原号重试。
        子功能：分别模拟预览、索引和后台失败，核对重开后的原件。不适用条件：不能绕过写前验证。
        """
        from contextlib import nullcontext
        from lingshu.plugins import portrait_changes

        for index, (service, method, exc) in enumerate((
            (portrait_changes, "direct_preview", KeyError()),
            (portrait_index, "record", TypeError()),
            (portrait_index, "start", RuntimeError()),
        )):
            request = dict(title="通知", content=f"我的同事江帆到访第{index}次。", request_id=f"notify.{index}")
            with patch.object(service, method, side_effect=exc):
                with patch.object(portrait_index, "record", return_value=False) if method == "start" else nullcontext():
                    initial = self.call("remember", **request)
            portrait_index.stop(self.owner)
            self.assertEqual(initial["status"], "saved")
            self.owner = Persona(open_instance(self.owner.store.path.parent))
            self.assertEqual(initial["id"], self.call("remember", **request)["id"])
            self.assertEqual(self.call("memory_status", receipt=initial["id"])["receipt"]["status"], "saved")
            self.assertEqual(len(self.owner.store.read().commits), index + 1)

    def test_projection_error_does_not_publish_pending(self):
        """功能名：待批与后续统计故障分开。适用条件：联系人辅助预览出现异常。
        子功能：确认申请未发布、可读，人批准后原件只有一份。不适用条件：不验证用户本人身份。
        """
        from lingshu.plugins import portrait_changes

        self.owner.switch("ask", 1)
        with patch.object(portrait_changes, "direct_preview", side_effect=KeyError()):
            request = self.call("remember", title="会面", content="我的同事林洁到访。")
            self.assertEqual(request["organization"]["status"], "pending")
            (row,) = self.owner.dashboard()["pending"]
            self.assertFalse(self.owner.store.read().commits)
            self.assertTrue(self.owner.batch([row], True)[0]["organization"]["retry"])
        self.assertEqual(len(self.owner.store.read().commits), 1)

    def test_tracked_publish_interruption(self):
        """功能名：提交中断后只核对原申请。适用条件：带幂等号的新记忆。
        子功能：验证提交前后中断、存储仍不可读和同号核对。不适用条件：不模拟物理损坏。
        """
        params = dict(title="发布", content="约在下周", request_id="tracked")
        with patch.object(self.owner.engine, "submit", side_effect=OSError()):
            self.assertEqual(self.call("remember", **params)["status"], "pending")
        self.assertFalse(self.owner.store.read().commits)
        params.update(request_id="confirmed")
        original = self.owner._reconcile
        with patch.object(self.owner, "_reconcile", side_effect=[None, OSError(), OSError()]):
            # 模拟核对期间第二次仍无法读取时不得把 publishing 当作成功。
            self.assertEqual(self.call("remember", **params)["status"], "unknown")
        original()
        self.assertEqual(self.call("remember", **params)["status"], "saved")
        self.assertEqual(len(self.owner.store.read().commits), 1)
