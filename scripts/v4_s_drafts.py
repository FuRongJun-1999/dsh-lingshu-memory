"""S4 草稿纠错、审批原位刷新。只在隔离的两个聊天和本机测试窗口执行。"""
from __future__ import annotations

from playwright.sync_api import expect

from lingshu.kernel.model import Rejected
from scripts.v11_client import confirmed
from scripts.v4_s_views import screen


def receipt(c, ref, chat="a"):
    """功能名：按回执取一份待批。适用条件：真实测试聊天已获本申请号。
    子功能：核实状态和历史。不适用条件：不枚举待办。
    """
    return c.send("memory_status",receipt=ref,chat=chat,include_draft=True)["receipt"]


def patch(c, ref, request=None, *, want=None, **changes):
    """功能名：用已知版本修订一笔申请。适用条件：原测试聊天持有原号。
    子功能：从原号跟进当前版本。不适用条件：不替人批准。
    """
    info=receipt(c,ref)
    extra={"request_id":request} if request else {}
    return c.send("update_memory",target=info["id"],operation="draft",version=info["version"],
                  changes=changes,want=want,**extra)


def draft(c):
    """功能名：验证十号决策。适用条件：独立测试人格和两个真实宿主线程。
    子功能：六次修订、终态、断开、改范围、重试和同名点选。不适用条件：不读日常审批列表。
    """
    owner=c.owner
    confirmed(owner)
    source=c.note("确认测试",area="common")
    protected=c.send("reflect",kind="persona",content="写作先给出页码。",basis=[source],
                     reason="方便核对",impact="便于回看")
    c.send("forget",target=protected["id"],pending_only=True,want="not_pending")
    c.send("update_memory",target=protected["id"],operation="draft",version="a"*64,changes={"content":"覆盖"},
           want="not_pending")
    assert receipt(c,protected["id"])["requires_human"]
    owner.switch("ask",1)
    item=c.send("remember",part="plan",title="核查稿样",content="收到原稿")["id"]
    for n in range(6):
        result=patch(c,item,content=f"校对第{n+1}章")
        assert result["id"]==item and result["number"]==n+2 and owner.pending()["count"]==1
    assert len(receipt(c,item)["history"])==7
    second=c.send("remember",part="plan",title="独立任务")["id"]
    assert owner.pending()["count"]==2 and item!=second
    assert not c.read(kind="plans")["items"] and not c.read(query="校对第6章")["items"]
    assert receipt(c,item,"b")=={"status":"unknown"}
    denied=c.send("update_memory",target=item,operation="draft",chat="b",changes={"title":"不应成功"},
                  version=result["version"],want="not_pending")
    assert "current_status" not in denied
    c.send("forget",target=item,pending_only=True,chat="b",want="not_pending")
    _,enabled,version=owner.settings()
    owner.configure(True,enabled,version)
    c.send("forget",target=item,pending_only=True,want="paused")
    c.send("update_memory",target=item,operation="draft",changes={"content":"暂停"},version=result["version"],
           want="paused")
    owner.configure(False,enabled,version+1)
    for _ in range(2):
        assert c.send("forget",target=item,pending_only=True)["status"]=="cancelled"
    another,=owner.pending("")["pending"]
    assert another["id"]==second
    owner.decide(second,another["stamp"],False)
    for ref,state in ((item,"cancelled"),(second,"rejected")):
        assert receipt(c,ref)["status"]==state
        assert patch(c,ref,want="not_pending",title="不应改变")["current_status"]==state
    assert not owner.pending()["count"]
    print("6 amendments = 7 versions, 2 chats and independent task, pause, persona and terminal states PASS",flush=True)
    data=dict(area="common",title="藏书借阅",content="约定每周五归还",request_id="original-location")
    ref=c.send("remember",**data)["id"]
    previous=receipt(c,ref)
    owner.switch("full",2)
    bad=patch(c,ref,area="work",matter="matter.does-not-exist",want="matter_missing")
    assert bad["status"]=="rejected" and receipt(c,ref)==previous
    params=dict(target=ref,operation="draft",version=previous["version"],request_id="fix-route",
                changes=dict(area="work",matter="读书会"))
    moved=c.send("update_memory",**params)
    assert moved==c.send("update_memory",**params) and moved["status"]=="pending"
    assert moved["id"]!=ref and moved["number"]==2
    assert c.send("remember",**data)["id"]==moved["id"]
    assert receipt(c,ref,"b")=={"status":"unknown"}
    c.send("forget",target=ref,pending_only=True,want="not_pending")
    assert not c.read(query="藏书借阅")["items"]
    assert c.note("临时便笺")
    current,=owner.pending("")["pending"]
    assert current["id"]==moved["id"] and current["area"]=="work" and current["data"]["matter"]=="读书会"
    assert current["history"]==receipt(c,ref)["history"]
    assert current["history"][0]["version"]==previous["version"]
    try:
        owner.decide(ref,previous["version"],True)
    except Rejected as exc:
        assert str(exc)=="stale_snapshot"
    else:
        raise AssertionError("superseded")
    saved=owner.decide(moved["id"],moved["version"],True)
    assert saved["status"]=="saved" and receipt(c,ref)["status"]=="saved"
    assert c.send("memory_status",request_id="original-location")["receipt"]["id"]==moved["id"]
    assert c.one(query="藏书借阅",matter="读书会")["area"]=="work"
    assert not c.read(query="藏书借阅",chat="b")["items"]
    assert patch(c,ref,want="not_pending",title="重复修改")["current_status"]=="saved"
    assert c.send("forget",target=moved["id"],pending_only=True,want="not_pending")["current_status"]=="saved"
    assert not owner.pending()["count"]
    print("Changed visibility, old receipt, single approval including switch to full and stale races PASS",flush=True)
    names=[]
    for label in ("东馆","西馆"):
        parent=c.send("remember",part="matter",name=label)["matter_id"]
        names.append(c.send("remember",part="matter",name="馆员",parent=parent)["matter_id"])
    owner.switch("ask",3)
    original=c.send("remember",title="借阅卡",content="七天内归还",area="common")["id"]
    choice=patch(c,original,area="work",matter="馆员")
    assert choice["status"]=="pending" and {row["id"] for row in choice["choices"]}==set(names)
    with screen(owner) as pg:
        pg.locator("#rail [data-id=inbox]").click()
        expect(pg.get_by_role("radio")).to_have_count(2)
        pg.get_by_role("radio",name="西馆 / 馆员").check()
        pg.locator("[data-v4=accept]").click()
        expect(pg.locator(".pr-card")).to_have_count(0)
    assert c.one(query="借阅卡",matter=names[1])["id"]==choice["id"]
    assert not c.read(query="借阅卡",matter=names[0])["items"]
    print("Ambiguity: real point selection and single final approval PASS",flush=True)
