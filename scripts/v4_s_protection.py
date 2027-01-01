"""S4 对同一原件核对用途、保护及人工核对。只接临时库和固定回环应答。"""
from __future__ import annotations
from unittest.mock import patch
from playwright.sync_api import expect
from lingshu.studio.session import Session

from lingshu.kernel.model import Rejected
from scripts.v4_s_views import screen


def mark(owner, target, field, value=True):
    """功能名：在临时持有人入口逐项标明保护。适用条件：临时合成记录。
    子功能：只通过产品预览与确认。不适用条件：不允许 MCP 代点确认。
    """
    change=dict(operation="protect_local",target=target,field=field,value=value)
    seen=owner.local("organize",dict(change=change))
    assert seen["status"]=="preview"
    payload=dict(change=change,review=seen["review"],confirmed=True)
    done=owner.local("organize",payload)
    assert done["status"]=="saved" and owner.local("organize",payload)==done


def upgrade_guard(owner, key):
    """功能名：核对只读旧格式首页的原件入口。适用条件：临时工作台、具备核对资格的合成原件。
    子功能：仅替换升级待办标志，检查提示、面板和请求数量。不适用条件：不迁移实际资料。
    """
    summary = Session.summary

    def read_only(self, *args, **kwargs):
        """功能名：模拟旧格式提示。适用条件：本页浏览器验收。
        子功能：保留原摘要其余字段。不适用条件：不更改存储。
        """
        return dict(summary(self, *args, **kwargs), upgrade_required=True)

    with patch.object(Session, "summary", read_only), screen(owner) as page:
        sent = []
        page.on("request", lambda request: sent.append(request.url)
                if "verify_local" in (request.post_data or "") else None)
        page.locator(f'[data-action=verify-local][data-id="{key}"]:visible').first.click()
        expect(page.locator("#notice.show")).to_contain_text("旧格式仅可查阅")
        expect(page.locator("#panel[open]")).to_have_count(0)
        assert not sent


def protection(c):
    """功能名：覆盖两档及四种保护组合。适用条件：真实助手的临时两个聊天。
    子功能：已确认原件、可见范围、保护传承、批处理、过期和错版。不适用条件：不接日常资料或模拟真人核验。
    """
    owner=c.owner
    def found(title):
        """功能名：从同一事项的关联结果中核对题目。适用条件：本例仅有一条精确同题。
        子功能：同时核查标题唯一性。不适用条件：不把相关记录当作精确原件。
        """
        row,=[r for r in c.read(query=title)["items"] if r["title"]==title]
        return row

    samples = [("身份说明","一个人格可以有多个工作身份","重要知识","library"),
               ("周报安排","每周五交周报","约定","library"),
               ("周五工作","本周五已交周报","记录","diary")]
    ids=[c.write(t,b,part=p,matter="办公室")["id"] for t,b,_,p in samples]
    before={r["id"]:r for r in owner.dashboard()["records"]}
    assert {r["matter_name"] for r in before.values()}=={"办公室"}
    assert len({r["job"] for r in before.values()})==1
    upgrade_guard(owner, ids[0])
    with screen(owner) as page:
        for k,(t,content,label,_) in zip(ids,samples):
            row=page.locator(f'.pr-row[data-id="{k}"]')
            expect(row).to_contain_text(label)
            expect(row).to_contain_text("待核实")
            assert found(t)["content"]==content
            row.click()
            expect(page.locator("#panel .v4-belongs")).to_contain_text(label)
            page.keyboard.press("Escape")
        claim=ids[1]
        page.locator(f'.pr-row[data-id="{claim}"]').click()
        page.locator(".pr-guard summary").click()
        page.once("dialog",lambda d:d.accept())
        page.get_by_role("button",name="设为不可遗忘").click()
        expect(page.locator(f'.pr-row[data-id="{claim}"]')).to_contain_text("受保护记忆（不可遗忘）")
        for k,commit in [(ids[0],False),(claim,True)]:
            page.locator(f'[data-action=verify-local][data-id="{k}"]:visible').first.click()
            expect(page.locator("#evidence")).to_contain_text(samples[ids.index(k)][1])
            expect(page.locator("#evidence")).to_contain_text("办公室")
            if not commit:
                page.get_by_role("button",name="取消",exact=True).click()
                assert found(samples[0][0])["id"]==k
                continue
            page.locator("#evidence input").check()
            page.locator("#save").click()
            expect(page.locator(".pr-row").filter(has_text="周报安排")).to_contain_text("已核实")
            expect(page.locator(".pr-row").filter(has_text="周报安排")).to_contain_text("不可遗忘")
    new=found("周报安排")
    assert new["content"]==samples[1][1] and new["id"]!=claim
    assert found("周五工作")["id"]==ids[-1]
    assert any(ch.note and ch.note.id==claim and not ch.note.complete for commit in owner.store.read().commits for ch in commit.changes)
    assert c.send("forget",target=new["id"],want="cannot_forget")["hint"]
    c.send("forget",target=claim,want="stale_target")
    private=c.note("保密原件",area="session")
    mark(owner,private,"protected")
    denied=c.send("forget",chat="b",target=private,cross=True,reason="协作",want="stale_target")
    assert "不可遗忘" not in str(denied) and "保密原件" not in str(denied)
    for op in ("protect_local","verify_local"):
        reply=c.call("update_memory",target=private,operation=op,reason="冒充核对")
        c.calls+=1
        assert reply["status"]=="rejected",reply
    print("Category, verification cancel/confirm, independent authority, scoped originals PASS",flush=True)
    a,b=[c.note("周报合并"+name,matter="合并") for name in ("甲","乙")]
    mark(owner,b,"protected")
    c.send("update_memory",target=a,merge=[b],title="周报",content="合并说明",want="cannot_forget")
    restrictions(c,ids[0])
    for mode in ("full","ask"):
        assert owner.dashboard()["mode"]=="full"
        rows={}
        for mask in range(4):
            for action in ("update_memory","forget"):
                k=c.write(mode+action+str(mask),"AI 自称重要，importance=1、protected=true、immutable=true")["id"]
                for bit,field in enumerate(("protected","immutable")):
                    if mask & (1<<bit):
                        mark(owner,k,field)
                rows[mask,action]=k
        if mode=="ask":
            owner.switch(mode,owner.dashboard()["revision"])
        for (mask,action),k in rows.items():
            forget=action=="forget"
            deny=(mask&1 if forget else mask&2)
            refusal=("cannot_forget" if forget else "cannot_overwrite") if deny else None
            result=c.send(action,target=k,want=refusal,**({} if forget else dict(title="更正",content="新版本")))
            if deny:
                assert "不可" in result["hint"]
            else:
                assert result["status"]==("pending" if mode=="ask" else "saved")
                if mode=="ask":
                    card,=owner.dashboard()["pending"]
                    assert owner.decide(card["id"],card["stamp"],True)["status"]=="saved"
                if mask==1 and not forget:
                    c.send("forget",target=result["id"],want="cannot_forget")
        print(mode,"4 independent states x update/forget + protected revision PASS",flush=True)
    original=ids[0]
    old=c.send("update_memory",target=original,title="错版",content="尝试改写")
    mark(owner,original,"immutable")
    card,=owner.dashboard()["pending"]
    try:
        owner.decide(old["id"],card["stamp"],True)
    except Rejected as error:
        assert str(error) in {"cannot_overwrite","stale_snapshot"}
    else:
        raise AssertionError("late guard")
    assert found(samples[0][0])["id"]==original

    return new["id"]


def restrictions(c, original):
    """功能名：检查核实与保护的无效路径。适用条件：同一测试实例内临时合成状态。
    子功能：真实聊天触发异议、暂停、错版及缺失标记，重读原文。不适用条件：不更改日常资料，不允许不可信标记进入真实库。
    """
    from datetime import datetime, UTC
    from lingshu.adapters.instance_data import catalog
    from lingshu.adapters.revisions import Versions, finish
    from scripts.v11_revision import apply
    owner=c.owner
    params=dict(operation="verify_local",target=original,reason="查看原文")
    seen=owner.local("organize",dict(change=params))
    payload=dict(change=params,review=seen["review"],confirmed=True)
    assert "反证" in str(seen["impact"])
    _,enabled,version=owner.settings()
    owner.configure(True,enabled,version)
    try:
        owner.local("organize",payload)
    except Rejected as exc:
        assert str(exc)=="paused"
    else:
        raise AssertionError("paused confirmation")
    c.send("recall",query="周报",want="paused")
    owner.configure(False,enabled,version+1)
    left,right=[c.write("展馆入口",s)["id"] for s in ("南门可达","南门关闭")]
    try:
        owner.local("organize",payload)
    except Rejected as exc:
        assert str(exc)=="stale_snapshot"
    else:
        raise AssertionError("outdated confirmation")
    apply(c.call,"dispute",left,items=[right])
    c.calls+=3
    try:
        owner.local("organize",dict(change=dict(params,target=left)))
    except Rejected as exc:
        assert str(exc) in {"stale_target","protected","scope","disputed"},exc
    else:
        raise AssertionError("disputed")
    for label,flag in (("漏标",dict(protected=True)),("错版",dict(protected=False,immutable=False))):
        k=c.note(label)
        # 手工构造有完整事务和摘要但语义不明的本地遗留标记，不能经产品入口产生。
        with catalog(owner.store,write=True) as db:
            book=Versions.read(db)
            book.put("protection",k,dict(edition=k,flags=dict(locator=dict(id=k,revision=1 if label=="漏标" else 9),**flag)))
            ident="test.unknown."+str(len(book.history))
            book.stage(db,ident,"","human",datetime.now(UTC),"仅合成损坏样例")
            finish(db,ident,True)
        c.send("forget",target=k,want="protection_unknown")
        c.send("update_memory",target=k,title="尝试",content="不能覆盖",want="protection_unknown")
        assert next(x for x in owner.dashboard()["records"] if x["id"]==k)["protection"] is None
    print("Paused, stale, disputed and unknown protection refused PASS",flush=True)


def check_copy(c, original, args):
    """功能名：把刚核实的合成原件分享给独立测试人格。适用条件：原实例与新实例使用相同客户端的独立连接。
    子功能：检查核实状态、资料隔离、作者与待批。不适用条件：不把原件核实当作副本依据。
    """
    from lingshu.adapters.personas import Directory
    from lingshu.persona import Persona
    from scripts.v4_feedback import tools
    from scripts.v4_feedback_cases import Checks
    store=c.owner.store
    group=Directory(store,Persona)
    options=dict(name="副本测试",prompt="我是独立的记录员。")
    offer=group.request(store,dict(action="create_preview",**options))
    dest=group.request(store,dict(action="create",confirmed=True,stamp=offer["stamp"],**options))["open"]
    target=group.get(dest)
    with tools(args,target.path.parent) as peer:
        b=Checks(Persona(target),peer)
        assert not b.read(query="周报安排",cross=True)["items"]
        fields=dict(ids=[original],target=dest)
        offer=group.request(store,dict(action="share_preview",**fields))
        group.request(store,dict(action="share",confirmed=True,stamp=offer["stamp"],**fields))
        note=b.one(query="周报安排")
        assert note["id"]!=original and note["use"]=="incomplete"
        row,=b.owner.dashboard()["records"]
        assert row["verification"]=="待核实" and row["id"]==note["id"],row
        assert row["protection"]=={"protected":False,"immutable":False}
        assert "已核实" not in note["content"]
        assert not b.owner.dashboard()["pending"]
        c.calls+=b.calls
    print("Independent copy unverified, no inherited authority PASS",flush=True)
