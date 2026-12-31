"""明确查询、原范围内最多一次补查与联想的边界。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.kernel.model import Rejected
from lingshu.kernel.ledger import canonical
from lingshu.persona import Persona
from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.plugins import lookup_check
from scripts.v4_s_lookup import ASK, CHECK, PROMPT, SAMPLES, TERMS


class LookupTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备同音对象。适用条件：单测试临时人格。
        子功能：完全访问合成资料，固定会话和同一时间范围。不适用条件：不使用日常资料。
        """
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.p=Persona(open_instance(self.root,create=True))
        self.chat=session({"lingshu/thread":"sample"})
        self.p.switch("full",0)
        for item in SAMPLES:
            self.p.agent("remember",item,source=self.chat)

    def measure(self,count,**args):
        """功能名：记录引擎查询次数与每次参数。适用条件：不替换原实现。
        子功能：首查、补查和结果逐条计数，不凭提示词推断。不适用条件：不核查模型采用。
        """
        with patch.object(self.p,"_search",wraps=self.p._search) as calls:
            result=self.p.agent("recall",args,source=self.chat)
        self.assertEqual(calls.call_count,count)
        if count==2:
            first,second=calls.call_args_list
            self.assertEqual(first.kwargs,second.kwargs)
            self.assertEqual(first.args[0],second.args[0])
            self.assertEqual({**first.args[1],"query":""},{**second.args[1],"query":""})
        return result

    def test_edges(self):
        """功能名：防止错误添加查询。适用条件：日常联想、完整答案、上限和跳过。
        子功能：同音人名逐字匹配，保留现有查阅条数与字节上限。不适用条件：不将来源认定为事实。
        """
        current=self.measure(1,query=ASK)
        self.assertEqual(current["lookup"]["missing"],[])
        self.assertFalse(current["coverage_certified"])
        for n in (1,3,8,30):
            packet=self.measure(1,query=TERMS,check_for=CHECK,limit=n)
            self.assertNotIn("lookup",packet)
            self.assertLessEqual(len(packet["items"]),n)
        for phrase in ("普通聊天", "只看前三条，"+PROMPT, "只查本事项，"+ASK, "请不要补查，"+ASK):
            self.assertNotIn("lookup",self.measure(1,query=phrase))
        self.measure(1,kind="associate",cue="今天林舟和林洲想吃牛肉面")
        self.measure(0,kind="associate",cue="跳过记忆，"+PROMPT)
        self.assertEqual(len(self.measure(2,kind="associate",cue=PROMPT)["items"]),2)
        with self.assertRaises(Rejected):
            self.measure(1,query=TERMS,check_for=dict(CHECK,subjects=["林舟","外人"]))

    def test_shortage(self):
        """功能名：多个缺口只追加一次。适用条件：同一聊天指向不同事项。
        子功能：精确核对过滤条件、实际来源和缺项，不混入另一事项。未命中也必须停止。不适用条件：不声称排序改善。
        """
        self.p.agent("remember",dict(title="清单",content="这份只有林舟与林洲的餐具",matter="餐具"),source=self.chat)
        with patch.object(self.p,"_search",wraps=self.p._search) as calls:
            result=self.p.agent("recall",dict(query="帮我查林舟和林洲的口味",matter="餐具",channel="raw",
                                             descendants=True,cross=False),source=self.chat)
        self.assertEqual(calls.call_count,2)
        self.assertEqual(calls.call_args.args[1],dict(query="林舟 林洲 口味",cross=False,matter="餐具",
                                                    channel="raw",descendants=True))
        self.assertEqual(result["lookup"]["missing"],["林舟","林洲"])
        self.assertEqual(result["lookup"]["sources"],{})
        self.assertNotIn("不要香菜",canonical(result))
        other=self.measure(2,query="帮我查林舟、林洲和林州的口味")
        self.assertEqual(other["lookup"]["missing"],["林州"])
        self.assertEqual(other["lookup"]["queries"],1)

    def test_bounds(self):
        """功能名：限制总交付量与隐私。适用条件：小预算、一组没有线索的查询及暂停。
        子功能：核对总字节、无同题假命中、未读写。不适用条件：不约束无关查询的排序。
        """
        for n in (256,360,820,1300,2048):
            result=self.p.agent("recall",dict(query=PROMPT,budget=n),source=self.chat)
            self.assertLessEqual(len(canonical(result).encode("utf8")),n)
            known={row["id"] for row in result["items"]}
            self.assertTrue(set(result.get("lookup",{}).get("sources",{}).values())<=known)
        result=self.measure(2,query="帮我查一下新洲和兴舟的口味")
        self.assertEqual(result["lookup"]["sources"],{})
        self.assertEqual(result["lookup"]["status"],"not_found")
        self.assertEqual(result["lookup"]["missing"],["新洲","兴舟"])
        self.assertIn("不能代替缺项",result["lookup"]["hint"])
        self.assertTrue(all(i["match"]=="related" for i in result["items"]))
        self.assertFalse(self.measure(2,kind="associate",cue="帮我查一下新洲和兴舟的口味")["items"])
        self.measure(0,kind="associate",cue="只看前一条，"+PROMPT)
        _,parts,v=self.p.settings()
        self.p.configure(True,parts,v)
        with patch.object(self.p,"_search",wraps=self.p._search) as calls:
            for data in (dict(query=ASK),dict(kind="associate",cue=PROMPT)):
                with self.assertRaisesRegex(Rejected,"paused"):
                    self.p.agent("recall",data,source=self.chat)
            calls.assert_not_called()

    def test_evidence(self):
        """功能名：只认为同一对象、相同条件的原件是线索。适用条件：同音或不确定表达。
        子功能：区分记录餐具、别人转述和明确内容。不适用条件：不以规则作真实性裁决。
        """
        plan=lookup_check.asked(ASK)
        self.assertEqual(plan.context,"牛肉面")
        row=dict(SAMPLES[0],use="incomplete",id="ok")
        self.assertTrue(plan.hit(row,"林舟"))
        for invalid in (dict(content="林舟吃羊肉面时不要香菜。"),dict(content="林洲吃牛肉面时不要香菜。"),
                        dict(content="林舟吃牛肉面时不要餐具。"),dict(use="candidate"),dict(needs_check=True),
                        dict(content="林舟吃牛肉面时不要香菜？"),dict(content="林舟吃牛肉面的口味未记录。"),
                        dict(channel="derived")):
            self.assertFalse(plan.hit(dict(row,**invalid),"林舟"),invalid)
        general=lookup_check.asked("请查春游和秋游各自的约定")
        self.assertTrue(general.hit(dict(row,title="春游约定",content="上午七点出发。"),"春游"))
