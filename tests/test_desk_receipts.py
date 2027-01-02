"""保存和刷新分离的工作台回执。只使用隔离临时目录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import open_instance, catalog
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class SaveTests(TestCase):
    def setUp(self):
        """功能名：创建隔离实例。适用条件：工作台回执测试。
        子功能：一项测试一份临时数据。不适用条件：不使用日常资料。
        """
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.person=Persona(open_instance(self.root,create=True))
        self.probe=dict(page="tasks",ref="one")
        self.body=dict(token="desk-one",title="预演",plan={})
        self.initial=self.person.local("save_status",self.probe)
        self.form=dict(self.probe,policy=self.initial["policy"],channel="task",body=self.body)

    def start(self, **extra):
        """功能名：模拟一次按钮送达。适用条件：普通任务。
        子功能：保留操作号。不适用条件：不生成正式资料。
        """
        ticket=self.person.local("save_begin",dict(self.form,**extra))["ticket"]
        return dict(self.body,_send=dict(self.probe,ticket=ticket))

    def test_retry(self):
        """功能名：重复点击与迟到送达。适用条件：原提交尚未完成。
        子功能：模拟时限已过，再由同一按钮重试。旧凭据不能写入。不适用条件：不把超时当成保存完成。
        """
        self.assertEqual(self.initial["status"],"absent")
        old=self.start()
        check=self.person.local("save_status",self.probe)
        self.assertEqual(check["status"],"checking")
        self.assertNotIn("body",check)
        self.assertEqual(self.person.local("save_begin",self.form)["status"],"checking")
        with catalog(self.person.store,write=True) as db:
            db.execute("UPDATE desk_saves SET until_at='2001-01-01'")
        with self.assertRaisesRegex(Rejected,"delivery_expired"):
            self.person.local("task",old)
        with self.assertRaisesRegex(Rejected,"request_conflict"):
            self.person.local("task",self.body)
        status=self.person.local("save_status",self.probe)
        self.assertEqual(status["status"],"not_saved")
        self.assertEqual(status["body"],self.body)
        new=self.start(retry=status["ticket"])
        for wrong in (old,dict(new,title="替换")):
            with self.assertRaisesRegex(Rejected,"request_conflict"):
                self.person.local("task",wrong)
        saved=self.person.local("task",new)
        self.assertEqual(self.person.local("task",new)["task_id"],saved["task_id"])
        self.person=Persona(open_instance(self.root))
        info=self.person.local("save_status",dict(page="tasks"))
        self.assertEqual(info["status"],"saved")
        self.assertEqual(info["ref"],"one")
        self.assertEqual(info["result"]["task_id"],saved["task_id"])
        self.assertNotIn("body",info)
        self.assertEqual(self.person.local("save_status",dict(page="people",ref="one"))["status"],"absent")
        self.assertEqual(len(self.person.local("agenda",{})["items"]),1)
        with catalog(self.person.store) as db:
            self.assertEqual(db.execute("SELECT body FROM desk_saves").fetchone(),(None,))

    def test_invalid(self):
        """功能名：明确失败不能复用为另一操作。适用条件：题名为空。
        子功能：证明失败原因可查，放弃未保存内容后没有正式记录。不适用条件：不删除旧任务。
        """
        self.body["title"]=""
        params=self.start()
        with self.assertRaises(Rejected):
            self.person.local("task",params)
        proof=self.person.local("save_status",self.probe)
        self.assertEqual(proof["status"],"not_saved")
        self.assertTrue(proof["reason"])
        self.person.local("save_discard",params["_send"])
        self.assertEqual(self.person.local("save_status",self.probe)["status"],"absent")
        self.assertFalse(self.person.local("agenda",{})["items"])

    def test_changed(self):
        """功能名：权限变化和目标变化。适用条件：两步发送之间状态改变。
        子功能：拒绝过期窗口，不能用旧提交代替新核对。不适用条件：不靠名称决定去向。
        """
        params=self.start()
        self.person.switch("full",0)
        with self.assertRaisesRegex(Rejected,"save_settings"):
            self.person.local("task",params)
        self.person.switch("ask",1)
        with self.assertRaisesRegex(Rejected,"save_settings"):
            self.person.local("save_begin",self.form)
        self.assertFalse(self.person.local("agenda",{})["items"])

    def test_revoked_window_has_no_draft_or_ticket(self):
        """功能名：撤权后的旧表单不能再用。适用条件：已登记未保存，停用当前窗口。
        子功能：只读核对不取输入，撤权后不交付内容或重试凭据。不适用条件：不删除原件或改变其他人格。
        """
        from lingshu.adapters.host_chat import session

        chat = session({"lingshu/thread": "trial"})
        self.person.agent("identity", {}, source=chat)
        who, = self.person.dashboard()["conversations"]
        params = self.start()
        self.assertEqual({"policy": self.initial["policy"]}, self.person.local(
            "save_status", dict(page="tasks", policy_only=True)))
        self.person.local("revoke", dict(sid=who["sid"], expected=who["job"]))
        for probe in (self.probe, dict(page="tasks")):
            response = self.person.local("save_status", probe)
            self.assertEqual("restricted", response["status"])
            self.assertEqual({"policy", "status"}, set(response))
        with self.assertRaisesRegex(Rejected, "save_settings"):
            self.person.local("task", params)
        self.assertFalse(self.person.local("agenda", {})["items"])

    def test_reopen(self):
        """功能名：原件发布后中断。适用条件：尚未确认业务记录。
        子功能：重开对账后核对同一操作，原任务只出现一次。不适用条件：不通过刷新重放表单。
        """
        params=self.start()
        with patch.object(self.person,"_reconcile",side_effect=[None,None,RuntimeError("关窗")]):
            with self.assertRaises(RuntimeError):
                self.person.local("task",params)
        self.assertEqual(self.person.local("save_status",self.probe)["status"],"checking")
        self.person=Persona(open_instance(self.root))
        result=self.person.local("save_status",self.probe)
        self.assertEqual(result["status"],"saved")
        self.assertEqual(len(self.person.local("agenda",{})["items"]),1)
        self.assertEqual(self.person.local("task",params)["task_id"],result["result"]["task_id"])

    def test_identical(self):
        """功能名：主动新建同名人物和事项。适用条件：新操作号或新的确认预览。
        子功能：读取原编号并遵守各类原有同名规则。不适用条件：不合并同名人物。
        """
        people,matters=[],[]
        for n in range(2):
            change=dict(operation="create",name="读书会")
            review=self.person.local("organize",{"change":change})["review"]
            for page,channel,body,field,out in (
                ("matters","organize",dict(change=change,review=review,confirmed=True),"matter_id",matters),
                ("people","contact",dict(part="person",name="小夏",token="person"+str(n)),"person_id",people)):
                query=dict(page=page,ref=page+str(n))
                form=dict(query,body=body,channel=channel,policy=self.initial["policy"])
                reply=self.person.local("save_begin",form)
                saved=self.person.local(channel,dict(body,_send=dict(query,ticket=reply["ticket"])))
                after=self.person.local("save_status",query)
                self.assertEqual(after["status"],"saved")
                self.assertEqual(after["result"][field],saved[field])
                out.append(saved[field])
        self.assertNotEqual(*people)
        self.assertEqual(*matters)
