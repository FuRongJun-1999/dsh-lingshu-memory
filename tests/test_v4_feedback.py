"""每项试用反馈独立建库。无客户端、浏览器或模型依赖。"""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.adapters.revisions import Versions
from lingshu.adapters.release import build_label
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins.planning_rules import ZONE
from lingshu.studio.session import Session
from scripts.v4_feedback_cases import Checks, received


def entry(owner):
    """功能名：仅用于本机回归的聊天入口。适用条件：合成实例。
    子功能：核对不同聊天，将业务拒绝按原因返回。不适用条件：宿主与标准流另测。
    """

    def run(tool, *, chat="a", **data):
        """功能名：调用业务服务。适用条件：独立的合成聊天。
        子功能：只接收正式入参。不适用条件：不把意外异常视为拒绝。
        """
        try:
            return owner.agent(tool, data, source=session({"lingshu/thread": chat}))
        except Rejected as exc:
            return dict(status="rejected", reason=str(exc))

    return run


class TrialFeedbackTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备空库。适用条件：单一用例。
        子功能：为每个用例创建临时实例。不适用条件：不依赖日常配置。
        """
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.folder, create=True))
        self.case = Checks(self.owner, entry(self.owner))

    def test_obligations(self):
        """功能名：D1。适用条件：有独立进度的拆出任务。
        子功能：争议、解争议、换版、前后续阻断、明确取消。不适用条件：不将失效正文作为证据。
        """
        self.case.obligations()

    def test_inspection(self):
        """功能名：D2。适用条件：旧日历的独立读数。
        子功能：三类来源，优先级、换版、两步替换、偏差、重验。不适用条件：不把批准当实测。
        """
        self.case.inspection()

    def test_other_chat(self):
        """功能名：D3。适用条件：提交后另一个窗口添加私有工作。
        子功能：旧审批卡失效，两边判定一致，不泄露子任务。不适用条件：不模拟并行压力。
        """
        self.case.other_chat()

    def test_circular(self):
        """功能名：D4。适用条件：摘要与实际完成证据有不同来源。
        子功能：多次提炼、材料类型、前置条件和独立凭证。不适用条件：不判断自然语言是否真实。
        """
        self.case.circular()

    def test_archive(self):
        """功能名：D5。适用条件：新资料用于多级提炼与任务。
        子功能：归档、恢复和撤回的当前与历史效力。不适用条件：显式查归档也不能使旧结论重新有效。
        """
        self.case.archive()

    def test_sources(self):
        """功能名：D6。适用条件：同一原件的多个用途。
        子功能：拆分、再次提炼及两次独立活动和明确建卡对照。不适用条件：不从文字猜交往次数。
        """
        self.case.sources()

    def test_people(self):
        """功能名：D7、B11。适用条件：同名误合并后发现原件有误。
        子功能：按人去重、限一条提示、核实更正后按原号撤销。不适用条件：不自动采纳失效依据。
        """
        self.case.people()

    def test_history(self):
        """功能名：D8、B09、B12。适用条件：先订正原件，再登记两次变化。
        子功能：查原版依据、现行来源、时间和版号，显式检查撤回后的历史限制。不适用条件：不认可旧摘要为新事实。
        """
        self.case.history()

    def test_placement(self):
        """功能名：B01、B04。适用条件：栏目变动和同名不同事项。
        子功能：现名、旧名、别名、撤销、越界归并和同事项正确归并。不适用条件：不从原事件名决定归属。
        """
        self.case.placement()

    def test_endings(self):
        """功能名：B03。适用条件：已过期或改过分类的成员。
        子功能：实做整项归档、恢复、合并，不让旧版重新出现。不适用条件：不放行不明依赖。
        """
        self.case.endings()

    def test_dates(self):
        """功能名：B02、B05、B06。适用条件：拆分出带相对日期和下一步的任务。
        子功能：预览、待批、清空与重填、改名、暂停、取消和联想。不适用条件：不等待真实午夜。
        """
        self.case.dates()

    def test_filters(self):
        """功能名：B07、B12。适用条件：同一段正文跨事项、跨聊天出现。
        子功能：在限额前筛选，核对父子、作者、当前和跨工作、归档及错误参数。不适用条件：不扩大私有读权。
        """
        self.case.filters()

    def test_growth(self):
        """功能名：B08。适用条件：隔离人格的治理请求。
        子功能：同号异文、原聊天查询、拒绝和接受后重发。不适用条件：不替真实持有人审核。
        """
        self.case.growth()

    def test_sharing(self):
        """功能名：B10。适用条件：持有人从当前合成库分享给新建空库。
        子功能：区分提炼、已取消任务，核实无原件指针、无新任务和无共享证明。不适用条件：不允许助手直接转移资料。
        """
        dest, hidden = self.case.sharing()
        owner = Persona(open_instance(dest))
        received(owner, entry(owner), hidden)

    def test_status(self):
        """功能名：B13。适用条件：多次状态查询之间改变日程。
        子功能：核实最新标题和取消标记，不使用上次结果。不适用条件：不承诺大库耗时。
        """
        self.case.status()

    def test_status_view(self):
        """功能名：B13。适用条件：读取状态后改名、重开。
        子功能：只计一次请求内的业务读取，下一次重取并比对。不适用条件：不对耗时设阈值。
        """
        task = self.case.task("起初", day="tomorrow")
        for title in ("起初", "新版"):
            owner = Persona(open_instance(self.folder))
            with patch.object(Versions, "read", wraps=Versions.read) as probe:
                status = entry(owner)("memory_status")
                self.assertEqual(1, probe.call_count)
            self.assertEqual(status["recent"][0]["title"], title)
            if title == "起初":
                self.case.send(
                    "update_memory",
                    operation="rename",
                    target=task,
                    name="新版",
                    reason="名称修订",
                )

    def test_desktop_titles(self):
        """功能名：B04、B06、D8。适用条件：从助手改名后重新打开工作台。
        子功能：当前归属匹配、旧标题查证、档案保留和已失效提炼的可见性。不适用条件：不替代浏览器实测。
        """
        c = self.case
        article = c.note("纸张", matter="地理组")
        matter = c.send(
            "remember", part="matter", name="报刊社", aliases=["窗台编辑部"]
        )["matter_id"]
        c.revise("move", article, matter=matter)
        task = c.task("海棠校务")
        c.send(
            "update_memory",
            operation="rename",
            target=task,
            name="紫荆编校",
            reason="改名",
        )
        c.send("forget", operation="cancel", target=task, reason="本期取消")
        lesson = c.lesson("送样提示", article)
        desk = Session(self.owner.store, persona=self.owner)
        state = desk.request(dict(op="state"))

        def find(phrase, mode="related", history=False):
            """功能名：用工作台的实际查询格式核对。适用条件：已打开实例。
            子功能：按当前状态页的版本检索。不适用条件：不直接读取检索缓存。
            """
            return desk.request(
                dict(
                    op="find",
                    head=state["head"],
                    config=state["config"],
                    phrase=phrase,
                    filters={},
                    history=history,
                    mode=mode,
                )
            )["ids"]

        self.assertEqual(find("地理组"), [])
        self.assertEqual(find("报刊社"), [article])
        self.assertEqual(find("窗台编辑部", "exact"), [article])
        self.assertEqual(find("海棠校务", history=True), [task])
        self.assertEqual(find("紫荆编校"), [task])
        card = next(r for r in state["records"] if r["id"] == task)
        self.assertEqual(card["current_info"]["state"], "cancelled")
        self.assertEqual(card["current_info"]["title"], "紫荆编校")
        self.assertEqual(card["title"], "海棠校务")
        self.assertEqual(find("送样提示"), [lesson])
        c.revise("change", article, content="九柳街")
        state = desk.request(dict(op="state"))
        self.assertEqual(find("送样提示"), [])
        self.assertEqual(find("送样提示", history=True), [lesson])
        c.revise("archive", matter)
        state = desk.request(dict(op="state"))
        self.assertEqual(find("九柳街"), [])

    def test_build_label(self):
        """功能名：B14。适用条件：源码或打包后定位反馈版本。
        子功能：核对清单摘要以及缺文件时的文字提示。不适用条件：不能代替整包核验。
        """
        build_label.cache_clear()
        self.addCleanup(build_label.cache_clear)
        with patch.object(sys, "frozen", False, create=True):
            self.assertEqual(build_label(), "Python 版")
        exe = self.folder / "sample" / "app.exe"
        manifest = exe.parent / "_internal" / "bundle.json"
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", str(exe)),
        ):
            build_label.cache_clear()
            self.assertEqual(build_label(), "未取得构建号")
            manifest.parent.mkdir(parents=True)
            for sample in (b'{"sample":1}', b'{"sample":2}'):
                manifest.write_bytes(sample)
                build_label.cache_clear()
                self.assertEqual(
                    build_label(), "构建 " + sha256(sample).hexdigest()[:12]
                )

    def test_freeze_at_turn_of_year(self):
        """功能名：B02。适用条件：跨年审批并重试登记。
        子功能：直接和拆分任务同一天，过午夜使用相同版本、相同影响和相同日期。不适用条件：不调整系统时钟。
        """

        class Clock(datetime):
            instant = datetime(datetime.now(UTC).year + 1, 12, 31, 23, 59, tzinfo=ZONE)

            @classmethod
            def now(cls, tz=None):
                """功能名：控制业务操作时间。适用条件：单个跨年样本。
                子功能：提供指定时区日期。不适用条件：不替换其他进程时钟。
                """
                return cls.instant.astimezone(tz)

        c = self.case
        source = c.note("插页排程")
        self.owner.switch("ask", 1)
        settings = dict(
            title="校读一",
            part="plan",
            plan=dict(day="tomorrow"),
            request_id="proof-one",
        )
        split = [
            dict(part="plan", title="校读二", content="副刊", plan=dict(day="明天")),
            dict(part="library", title="纸张", content="米色"),
        ]
        with patch("lingshu.persona.datetime", Clock):
            first = c.send("remember", **settings)
            second = c.revise("split_record", source, pieces=split, want="pending")
            original = self.owner.pending("")["pending"]
            self.assertEqual(
                {row["id"] for row in original}, {first["id"], second["id"]}
            )
            Clock.instant += timedelta(minutes=2)
            self.assertEqual(c.send("remember", **settings)["id"], first["id"])
            latest = self.owner.pending("")["pending"]
            self.assertEqual(
                [(r["stamp"], r["preview"]) for r in original],
                [(r["stamp"], r["preview"]) for r in latest],
            )
            answers = self.owner.batch(
                [dict(id=r["id"], stamp=r["stamp"]) for r in original], True
            )
            self.assertEqual([r["status"] for r in answers], ["saved"] * 2)
            self.assertEqual(
                [r["day"] for r in c.read(kind="plans")["items"]],
                [str(Clock.instant.date())] * 2,
            )
