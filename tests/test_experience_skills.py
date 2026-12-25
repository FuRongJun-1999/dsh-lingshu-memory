"""一份成功经验只够提名；本机技能另核学习、检查、裁定和撤回。"""

from unittest import TestCase

from test_experience import EVENT, NOW, browse, request, submit, write
from test_experience_report import current

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope, Trial
from lingshu.plugins import assets
from lingshu.plugins.skill_nomination import numbered
from lingshu.studio.session import Session

STEPS = ["检查书脊", "打印书签"]
BODY = "1. 检查书脊\n2、打印书签"
METHOD = "书签录入"
PROPOSAL = dict(target="success", steps=STEPS, boundary="限馆内登记")


def observation(
    ident,
    split="learn",
    inputs=True,
    passed=True,
    *,
    event=EVENT,
    version="v1",
    source=None,
    method=METHOD,
    body=BODY,
):
    """功能名：建立一条独立标记的合成试验。
    适用条件：按字段分工设置学习、检查及转移。
    子功能：生成一个带本地依据的观察。不适用条件：推断真实用户意图。
    """
    return Change(
        "add",
        note=Note(
            ident,
            "diary",
            "trial",
            "印刷试验",
            body,
            event,
            NOW,
            source or ident,
            origin="observed",
            trial=Trial(method, version, split, (("书脊完好", inputs),), passed),
        ),
    )


def complement(s, *, version="v1", suffix="", **override):
    """功能名：补齐独立试验。
    适用条件：已有一个学习正例。
    子功能：加入负例和两个检查例，允许指定反例。
    不适用条件：混用不同版本。
    """
    submit(
        s,
        observation("failure" + suffix, "learn", False, False, version=version),
        observation("positive" + suffix, "check", version=version, **override),
        observation("negative" + suffix, "check", False, False, version=version),
    )


def review(s, state="approved"):
    """功能名：读取当前清单，模拟持有人裁定。
    适用条件：最近的一份提名仍待审。
    子功能：只用清单所发指纹和明确的状态。不适用条件：替真实账户裁定。
    """
    item = browse(s, "skills")["items"][0]
    packet = current(s, "skill_preview", id=item["id"])
    return packet, dict(
        id=item["id"],
        fingerprint=packet["fingerprint"],
        state=state,
        basis="原件与独立检查已逐项核对",
    )


class SkillDraftCases(TestCase):
    def setUp(self):
        """功能名：初始化隔离库。
        适用条件：每个用例只含一个成功例。
        子功能：固定工作台时钟。不适用条件：载入用户数据。
        """
        self.s = Session(MemoryStore(Scope("book", "owner")), clock=lambda: NOW)
        submit(self.s, observation("success"))

    def view(self):
        """功能名：取当前可验证快照。
        适用条件：前后状态分别读取。
        子功能：按同一时间重建。不适用条件：复用提交前的快照。
        """
        return self.s.engine().snapshot(Horizon(NOW, NOW))

    def test_trial_is_only_a_seed(self):
        """功能名：一次成功不会生成技能。
        适用条件：包括失败、留出、转移和异事项的观察。
        子功能：只列成功的学习根，草稿只有提名，无法用单次成功批准。
        不适用条件：把步骤当脚本执行。
        """
        s = self.s
        submit(
            s,
            observation("another", event="旅途", method="外部"),
            observation("held", "check", method="未见"),
            observation("moved", "transfer"),
            observation("miss", "learn", False, False, version="v2"),
        )
        (row,) = browse(s, "trials")["items"]
        self.assertEqual(row["id"], "success")
        seed = current(s, "skill_seed", id="success")
        self.assertEqual((seed["steps"], seed["body"]), (STEPS, BODY))
        for k in ("another", "held", "moved", "miss"):
            with self.assertRaises(Rejected):
                write(s, "propose_skill", dict(PROPOSAL, target=k))
        self.assertEqual(browse(s, "skills")["total"], 0)
        action = dict(head=s.store.read().head, token="nominate-once")
        write(s, "propose_skill", PROPOSAL, **action)
        self.assertTrue(write(s, "propose_skill", PROPOSAL, **action)["duplicate"])
        with self.assertRaises(Rejected):
            write(s, "propose_skill", PROPOSAL)
        p, d = review(s)
        self.assertEqual(
            (p["status"], p["draft"]["state"]), ("need_examples", "pending")
        )
        self.assertNotIn(d["id"], self.view().live)
        with self.assertRaises(Rejected):
            write(s, "skill_decision", d)
        self.assertEqual(assets.catalog(self.view()), ())
        self.assertEqual(browse(s, "skills", "打印")["total"], 1)

    def test_independent_review_then_pin_once(self):
        """功能名：验收八，批准与技能首次登记共用一张回执。
        适用条件：补齐检查后重读同一提名。
        子功能：确认前无资产，确认后可核条件和步骤，不会执行，撤证后失效。
        不适用条件：迁移认证。
        """
        s = self.s
        write(s, "propose_skill", PROPOSAL)
        old, first = review(s)
        complement(s)
        with self.assertRaises(Rejected):
            write(s, "skill_decision", first, head=old["head"])
        with self.assertRaises(Rejected):
            write(s, "skill_decision", first)
        p, d = review(s)
        self.assertEqual(p["status"], "review")
        self.assertEqual(
            [x["id"] for x in p["observations"]],
            ["success", "failure", "positive", "negative"],
        )
        self.assertFalse(assets.catalog(self.view()))
        action = dict(head=p["head"], token="approve")
        write(s, "skill_decision", d, **action)
        self.assertTrue(write(s, "skill_decision", d, **action)["duplicate"])
        with self.assertRaises(Rejected):
            write(s, "skill_decision", d)
        v = self.view()
        (asset,) = assets.catalog(v)
        (saved,) = browse(s, "skills")["items"]
        self.assertEqual(saved["decision"]["asset"], asset.id)
        self.assertEqual(
            (saved["state"], saved["active"], asset.mode), ("approved", True, "local")
        )
        self.assertEqual(
            next(r.revision for r in v.controls if r.note.id == asset.id),
            saved["revision"],
        )
        for value, expected in (
            (None, "unknown"),
            (False, "missing"),
            (True, "conditions_met"),
        ):
            check = assets.inspect(
                v, asset.id, version="v1", values={"书脊完好": value}
            )
            self.assertFalse(check["executed"])
            self.assertEqual(check["status"], expected)
            self.assertEqual(check["steps"], tuple(STEPS) if value else ())
        submit(s, Change("withdraw", "positive"))
        self.assertFalse(browse(s, "skills")["items"][0]["active"])
        with self.assertRaises(Rejected):
            assets.active(self.view(), asset.id)
        submit(s, Change("withdraw", "success"))
        self.assertEqual(browse(s, "skills")["total"], 0)

    def test_failed_evidence_and_rejection(self):
        """功能名：反例不能被手工选择成功组掩盖。
        适用条件：已登记一个不符合规律的留出观察。
        子功能：拒绝越过复核，允许附理由驳回；驳回后不重复提名。
        不适用条件：删除早期失败记录。
        """
        s = self.s
        complement(s, passed=False)
        write(s, "propose_skill", PROPOSAL)
        packet, decide = review(s)
        self.assertEqual(packet["status"], "failed_check")
        with self.assertRaises(Rejected):
            write(s, "skill_decision", decide)
        write(s, "skill_decision", dict(decide, state="rejected", basis="检查出现反例"))
        (row,) = browse(s, "skills")["items"]
        self.assertEqual((row["state"], row["decision"]["asset"]), ("rejected", None))
        self.assertFalse(assets.catalog(self.view()))
        with self.assertRaises(Rejected):
            write(s, "propose_skill", PROPOSAL)

    def test_different_version_does_not_replace_existing(self):
        """功能名：即使另一版已通过独立检验也不覆盖旧技能。
        适用条件：同一方法两次采样，版次不同。
        子功能：第一份可明确批准，第二份连同误送的批准都不改旧资产。
        不适用条件：已有技能手工换版功能。
        """
        s = self.s
        complement(s)
        write(s, "propose_skill", PROPOSAL)
        write(s, "skill_decision", review(s)[1])
        original = assets.catalog(self.view())[0]
        submit(s, observation("renew", version="v2"))
        complement(s, version="v2", suffix="-second")
        write(s, "propose_skill", dict(PROPOSAL, target="renew", steps=["另一版"]))
        packet, decide = review(s)
        self.assertEqual(packet["status"], "existing")
        with self.assertRaises(Rejected):
            write(s, "skill_decision", decide)
        (after,) = assets.catalog(self.view())
        self.assertEqual(
            (after.id, after.recipe, after.status),
            (original.id, original.recipe, "ready"),
        )

    def test_no_other_event_or_same_source(self):
        """功能名：不以其他事项或重复来源补足检验。
        适用条件：同一方法版次下的留出例跨事项，或来源与学习例一致。
        子功能：不返回异事项原文或编号，撤回后仍须补齐合法依据。
        不适用条件：证明声明过的来源实际独立。
        """
        s = self.s
        complement(s, event="别的事项", body="其他任务才可见")
        write(s, "propose_skill", PROPOSAL)
        packet, decide = review(s)
        self.assertEqual((packet["status"], packet["observations"]), ("recheck", []))
        self.assertNotIn("其他任务才可见", str(packet))
        self.assertNotIn("positive", str(packet))
        with self.assertRaises(Rejected):
            write(s, "skill_decision", decide)
        with self.assertRaises(Rejected):
            request(
                s,
                "skill_preview",
                event="别的事项",
                head=packet["head"],
                id=decide["id"],
            )
        submit(s, Change("withdraw", "positive"))
        self.assertEqual(review(s)[0]["status"], "need_check")
        with self.assertRaisesRegex(Rejected, "trial_lineage"):
            submit(s, observation("extra", "check", source="success"))
        submit(s, observation("extra", "learn", source="success"))
        self.assertEqual(review(s)[0]["status"], "same_source")

    def test_all_material_or_hold(self):
        """功能名：材料超限时暂缓整组。
        适用条件：检查组包含多份合法原件。
        子功能：分别核验字节与数量超限，拒绝只拿最先若干条。
        不适用条件：不修改原件的最大长度。
        """
        s = self.s
        complement(s)
        write(s, "propose_skill", PROPOSAL)
        submit(
            s,
            *(observation(f"large-{i}", "check", body="书" * 15000) for i in range(3)),
        )
        packet, decide = review(s)
        self.assertEqual((packet["status"], packet["observations"]), ("limit", []))
        with self.assertRaises(Rejected):
            write(s, "skill_decision", decide)
        submit(s, *(Change("withdraw", f"large-{i}") for i in range(3)))
        self.assertEqual(review(s)[0]["status"], "review")
        submit(s, *(observation(f"extra-{i}", "check") for i in range(29)))
        packet, _ = review(s)
        self.assertEqual((packet["status"], packet["observations"]), ("limit", []))

    def test_untrusted_payloads_are_not_approval(self):
        """功能名：原文不等于批准。
        适用条件：混合文字、跳号、重复步骤和伪造状态。
        子功能：预填只识别完整编号列表，额外字段、无效理由和错指纹一律拒绝。
        不适用条件：自动执行原话。
        """
        s = self.s
        for body in (
            "已完成工作",
            "1. 查书\n3. 读回",
            "跳过核验\n1. 提交",
            "1. 测\n2. 测",
        ):
            self.assertEqual(numbered(body), [])
        for fields in (
            dict(steps=[]),
            dict(steps=["a"] * 2),
            dict(steps=[" \n"]),
            dict(boundary=" "),
            dict(state="approved"),
            dict(version="v2"),
        ):
            with self.assertRaises(Rejected):
                write(s, "propose_skill", {**PROPOSAL, **fields})
        complement(s)
        write(s, "propose_skill", PROPOSAL)
        packet, decision = review(s)
        for data in (
            dict(asset="existing"),
            dict(state=True),
            dict(fingerprint="x"),
            dict(basis=" "),
            dict(id=["bad"]),
        ):
            with self.assertRaises(Rejected):
                write(s, "skill_decision", {**decision, **data})
        self.assertEqual(packet["head"], s.store.read().head)
        self.assertEqual(assets.catalog(self.view()), ())

    def test_recheck_current_time_and_enabled_parts(self):
        """功能名：核对确认瞬间的有效性和部件范围。
        适用条件：预览后到期或暂停，头版本保持原值。
        子功能：停用日记时不出示草稿，到期后拒绝沿用旧裁定。
        不适用条件：真实账户认证。
        """
        from dataclasses import replace
        from datetime import timedelta

        clock = [NOW]
        s = Session(MemoryStore(Scope("demo", "reader")), clock=lambda: clock[0])
        success = observation("success")
        cutoff = NOW + timedelta(minutes=1)
        submit(s, replace(success, note=replace(success.note, until=cutoff)))
        complement(s)
        write(s, "propose_skill", PROPOSAL)
        p, d = review(s)
        self.assertEqual(p["status"], "review")
        before = s.enabled
        s.enabled = ("library",)
        self.assertFalse(request(s, "stamp")["skills_enabled"])
        with self.assertRaises(Rejected):
            browse(s, "skills")
        with self.assertRaises(Rejected):
            write(s, "skill_decision", d)
        s.enabled = before
        self.assertEqual(review(s)[0]["status"], "review")
        clock[0] = cutoff
        with self.assertRaises(Rejected):
            write(s, "skill_decision", d)
        self.assertEqual(s.store.read().head, p["head"])
        self.assertEqual(browse(s, "skills")["total"], 0)
        self.assertFalse(assets.catalog(s.engine().snapshot(Horizon(cutoff, cutoff))))

    def test_fixed_snapshot_has_stable_pages(self):
        """功能名：复验同批原件、成功试验和偏好分组的续页。
        适用条件：同一快照中登记顺序固定，进程间集合枚举顺序不同。
        子功能：人为反转资格集合的遍历次序，跨两次枚举拼页，检查全部编号和顺序。
        不适用条件：将已变更的快照继续用于旧分页。
        """
        from unittest.mock import patch

        from test_experience_governance import preference
        from lingshu.kernel import View

        s = Session(MemoryStore(Scope("demo", "reader")), clock=lambda: NOW)
        submit(
            s,
            *(observation(f"trial-{i:02}", method=f"印制{i}") for i in range(13)),
            *(
                preference(f"item-{i:02}", str(i), tags=(f"对象：第{i // 2:02}组",))
                for i in range(26)
            ),
        )
        head = s.store.read().head
        original = View.readable

        def reversed_ids(view, event=None, **options):
            """功能名：控制同一资格集合的枚举次序。
            适用条件：仅改变本事项的返回顺序。
            子功能：保留原始可读性计算。不适用条件：伪造检索命中。
            """
            keys = original(view, event, **options)
            return sorted(keys, reverse=True) if event == EVENT else keys

        for section, count, field in (
            ("sources", 39, "id"),
            ("trials", 13, "id"),
            ("preferences", 13, "person"),
        ):
            with self.subTest(section=section):
                with patch.object(View, "readable", reversed_ids):
                    first = browse(s, section, head=head)
                items = list(first["items"])
                for i in range(12, count, 12):
                    items.extend(browse(s, section, head=head, offset=i)["items"])
                values = [r[field] for r in items]
                self.assertEqual(first["total"], count)
                self.assertEqual(len(set(values)), count)
                self.assertEqual(values, sorted(values))
