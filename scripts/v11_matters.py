"""R6 使用真实 DSH 工具、工作台及旧版原生记录，核对事项树与影响预览。"""

from datetime import UTC, datetime
import sys
from playwright.sync_api import expect

from lingshu.kernel import Horizon, Note, Change
from lingshu.plugins import self_view
from lingshu.plugins.contact_records import Person, Relation, Experience, annotate
from scripts.v11_client import isolated, options, approve
from scripts.v11_ui import desk


def create(call, name, **params):
    """功能名：按名称建事项。适用条件：隔离全权限演练。
    子功能：核对实际保存的稳定编号。不适用条件：不直接改目录。
    """
    result = call("remember", part="matter", name=name, **params)
    assert result["status"] == "saved", result
    return result["matter_id"]


def organize(call, operation, target, *, want="saved", **params):
    """功能名：按预览执行归属变更。适用条件：已授权的合成用例。
    子功能：核对无副作用预览、同一参数提交、重复提交结果。不适用条件：不自动处理其他待批。
    """
    arguments = dict(operation=operation, target=target, reason="合成验收", **params)
    review = call("update_memory", **arguments)
    assert review["status"] == "preview" and review["impact"], (operation, review)
    result = call("update_memory", review=review["review"], **arguments)
    assert result["status"] == want, (operation, result)
    replay = call("update_memory", review=review["review"], **arguments)
    assert result == replay, (result, replay)
    return result


def listing(call, kind="matters", **args):
    """功能名：取得可见投影。适用条件：本脚本合成的小目录。
    子功能：要求无分页遗漏，按稳定编号去重。不适用条件：不推断完整现场资料数量。
    """
    data = call("recall", kind=kind, **args)
    assert not data.get("truncated") and "items" in data, data
    result = {i["id"]: i for i in data["items"]}
    assert len(result) == len(data["items"])
    return result


def tree(opts):
    """功能名：事项和主次归属。适用条件：三版 DSH 七工具。
    子功能：自动复用、同名分开、层级、循环、别名、移动、版本历史、合并、拆分和撤销。
    不适用条件：不靠目录数量代替正文及来源核验。
    """
    with isolated(opts, full=True) as (owner, call):
        first = call(
            "remember", title="第一版", content="第一份原件", matter="资料整理"
        )
        main = first["matter_id"]
        assert main == create(call, "资料整理")
        parent = create(call, "书房")
        peer = create(call, "同级", parent=parent)
        child = create(call, "新书", parent=parent, aliases=["新册"])
        deep = create(call, "第三层", parent=child)
        children = listing(call)
        assert len(children) == 5 and children[deep]["path"] == "书房 / 新书 / 第三层"
        assert (
            call("remember", part="matter", name="无法建", parent=[parent, child])[
                "status"
            ]
            == "rejected"
        )
        for forbidden in (deep, parent, [deep], None):
            if forbidden is None:
                continue
            assert (
                call(
                    "update_memory",
                    operation="reparent",
                    target=parent,
                    parent=forbidden,
                )["status"]
                == "rejected"
            )
        assert listing(call) == children
        organize(call, "reparent", deep, parent=peer)
        assert listing(call)[deep]["path"] == "书房 / 同级 / 第三层"
        organize(call, "reparent", deep, parent=None)
        assert listing(call)[deep]["parent"] is None
        alias = call(
            "remember",
            title="来自别名",
            content="仅一份",
            matter="新册",
            related=[peer, deep],
        )
        assert alias["matter_id"] == child, alias
        assert (
            call("remember", title="错", content="重复", matter=child, related=[child])[
                "status"
            ]
            == "rejected"
        )
        assert len(listing(call, "records", matter=parent, descendants=True)) == 1
        rename = call(
            "update_memory", operation="rename", name="图书入库", target=child
        )
        assert rename["status"] == "saved"
        assert listing(call, query="新书")[child]["name"] == "图书入库"
        assert len(listing(call)) == 5
        for ident in (child, peer, deep, "新书", "新册"):
            entries = listing(call, "records", matter=ident)
            assert tuple(entries) == (alias["id"],)
            assert entries[alias["id"]]["related"] == [peer, deep]
        print(
            "PASS auto reuse, sibling and nested tree, no cycles, aliases, rename, one primary and two links, unique results",
            flush=True,
        )
        corrected = call(
            "update_memory", target=first["id"], title="第二版", content="现行原件"
        )
        before = owner.store.read()
        move = organize(call, "move", first["id"], matter=child, related=[peer])
        assert owner.store.read().head == before.head
        history = call("recall", kind="history", target=corrected["id"])
        assert [row["edition"] for row in history["editions"]] == [
            first["id"],
            corrected["id"],
        ]
        assert [r["matter"] for r in history["revisions"]] == [main, main, child]
        assert not listing(call, "records", matter=main)
        assert len(listing(call, "records", matter=child)) == 2
        assert owner.store.read().commits == before.commits
        organize(call, "undo", move["arrangement_id"])
        assert first["id"] in listing(call, "records", matter=main)
        assert (
            call("update_memory", operation="undo", target=move["arrangement_id"])[
                "status"
            ]
            == "rejected"
        )
        organize(call, "archive", parent)
        assert child not in listing(call) and parent not in listing(call)
        assert listing(call, include_archived=True)[child]["inactive"]
        assert not listing(call, "records", matter=child)
        assert not call("recall", query="来自别名")["items"]
        assert alias["id"] not in str(call("memory_status")["recent"])
        assert alias["id"] in listing(
            call, "records", matter=child, include_archived=True
        )
        assert (
            call("remember", matter=child, title="归档", content="禁止")["reason"]
            == "matter_archived"
        )
        organize(call, "restore", parent)
        assert alias["id"] in listing(call, "records", matter=peer)
        assert any(
            i["id"] == alias["id"] for i in call("recall", query="来自别名")["items"]
        )
        print(
            "PASS raw revision chain unchanged, repeat-safe move, restoration and archive",
            flush=True,
        )
        link = call(
            "remember",
            title="次关联",
            content="主次去重",
            matter=peer,
            related=[child, main],
        )
        nested = create(call, "书架", parent=child)
        snapshot = listing(call, "records")
        merge = organize(call, "merge_matter", child, into=main)
        assert child not in listing(call)
        assert listing(call)[nested]["parent"] == main
        after = listing(call, "records")
        assert set(snapshot) == set(after)
        assert after[alias["id"]]["matter"] == main and after[link["id"]][
            "related"
        ] == [main]
        assert len(listing(call, "records", matter="新册")) == 3
        organize(call, "undo", merge["arrangement_id"])
        restored = listing(call, "records")
        assert all(
            (v["matter"], v["related"])
            == (restored[i]["matter"], restored[i]["related"])
            for i, v in snapshot.items()
        )
        assert listing(call)[nested]["parent"] == child
        split = organize(call, "split_matter", child, items=[alias["id"]], name="另放")
        assert listing(call, "records", matter=split["matter_id"])[alias["id"]][
            "related"
        ] == [peer, deep]
        organize(call, "undo", split["arrangement_id"])
        assert split["matter_id"] not in listing(call, include_archived=True)
        assert alias["id"] in listing(call, "records", matter=child)
        stale = organize(call, "split_matter", child, items=[alias["id"]], name="另放")
        call(
            "remember", title="后来新增", content="必须保留", matter=stale["matter_id"]
        )
        assert (
            call("update_memory", operation="undo", target=stale["arrangement_id"])[
                "reason"
            ]
            == "stale_snapshot"
        )
        print(
            "PASS merge transfers and undo, related de-dup, subtree, split and undo, changed destination protected",
            flush=True,
        )
        private = call(
            "remember",
            title="私有内容",
            content="不得公开",
            matter="私有笔记",
            area="session",
        )
        sid = private["matter_id"]
        assert sid not in listing(call, chat="b")
        assert (
            call("update_memory", operation="move", target=first["id"], matter=sid)[
                "reason"
            ]
            == "matter_scope"
        )
        assert (
            call("update_memory", operation="merge_matter", target=sid, into=main)[
                "reason"
            ]
            == "matter_scope"
        )
        assert (
            call(
                "update_memory",
                operation="move",
                target=private["id"],
                matter=main,
                chat="b",
            )["status"]
            == "rejected"
        )
        assert (
            call("remember", title="公开", content="禁止", matter=main, related=[sid])[
                "status"
            ]
            == "rejected"
        )
        assert "私有" not in str(listing(call, "records", chat="b"))
        held = dict(operation="move", target=first["id"], matter=peer)
        old = call("update_memory", **held)
        call("update_memory", operation="rename", name="另一层", target=peer)
        assert (
            call("update_memory", review=old["review"], **held)["reason"]
            == "stale_snapshot"
        )
        assert first["id"] in listing(call, "records", matter=main)
        retry = organize(
            call, "aliases", peer, aliases=["新上级"], request_id="review-retry"
        )
        assert retry["arrangement_id"]
        changed = call(
            "update_memory",
            operation="aliases",
            target=peer,
            aliases=["错误覆盖"],
            request_id="review-retry",
        )
        assert changed["reason"] == "request_conflict" and listing(call)[peer][
            "aliases"
        ] == ["新上级"]
        owner.switch("ask", 1)
        pending = organize(call, "move", first["id"], matter=peer, want="pending")
        assert first["id"] in listing(call, "records", matter=main)
        assert owner.dashboard()["pending"][0]["preview"]
        approve(owner, pending)
        assert first["id"] in listing(call, "records", matter=peer)
        print(
            "PASS restricted names and links, stale preview rejected, ask-mode preview before human approval",
            flush=True,
        )


def seeded(owner):
    """功能名：准备包含不同来源的老记录。适用条件：空白隔离实例和内置控制记录。
    子功能：用旧账本和真实六问入口登记人物、关系、经历、事件与任务，不经新目录写入。
    不适用条件：不导入真实数据，不推断聊天身份。
    """
    e = owner.engine
    event = "临时记录"

    def add(value, token):
        """功能名：逐条加入标注。适用条件：当前临时旧版视图。
        子功能：每条通过引擎校验和提交，保留规范标识。不适用条件：不修改数据库中的历史。
        """
        when = datetime.now(UTC)
        view = e.snapshot(Horizon(when, when))
        change = annotate(view, token, value)
        e.submit((change,), expected=view.head, token=token, known=when)
        return change.note.id

    now = datetime.now(UTC)
    notes = [
        Note(
            "raw1",
            "diary",
            "message",
            "入库原件",
            "装订前记录",
            event,
            now,
            "practice-source",
        ),
        Note(
            "raw2",
            "library",
            "goal",
            "检查图书",
            "确认编号",
            event,
            now,
            "practice-source",
        ),
    ]
    e.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=owner.store.read().head,
        token="initial",
        known=now,
    )
    left = add(Person("校对甲", "", ()), "p1")
    right = add(Person("关系乙", "", ()), "p2")
    link = add(Relation(left, right, "协作", event, True, ("raw1",)), "edge")
    role = add(Experience(left, "raw1", event, "参与", "登记"), "role")

    def local(action, **options):
        """功能名：核对合成六问登记。适用条件：临时库持有人入口。
        子功能：用候选对应的确切版本进行确认。不适用条件：不调用人格生效入口。
        """
        return self_view.run(
            e, event, action, options, datetime.now(UTC), editable=True
        )

    head = local("self_view")["editor"]["head"]
    choice = local("self_candidates", facet="identity", head=head, query="校对甲")[
        "options"
    ][0]
    local(
        "self_confirm",
        confirmed=True,
        head=head,
        token="approved",
        pin=dict(facet="identity", slot=0, when="", selection=choice["selection"]),
    )
    assert local("self_view")["questions"][0]["entries"][0]["title"] == "校对甲"
    return link, role, local


def linked(opts):
    """功能名：核对真实关系、六问与引用随迁。适用条件：旧格式原件及控制记录。
    子功能：要求重命名保留登记，直接迁移拦截，完整迁移按原编号保留引用。停用组件后拒绝整批。
    不适用条件：不以普通文字冒充关系或六问。
    """
    with isolated(opts, full=True) as (owner, call):
        link, role, local = seeded(owner)
        dest = create(call, "资料整理")
        raw = owner.store.read()
        before = listing(call, "records")
        old = before["raw1"]["matter"]
        assert {r["part"] for r in before.values()} >= {
            "person",
            "relation",
            "experience",
            "plan",
            "diary",
            "self_pin",
        }, before
        assert (
            call("update_memory", target=old, operation="rename", name="新书入库")[
                "status"
            ]
            == "saved"
        )
        assert listing(call)[old]["name"] == "新书入库"
        assert all(r["name"] != "临时记录" for r in listing(call).values())
        assert {"raw1", "raw2", link, role} <= listing(
            call, "records", matter="新书入库"
        ).keys()
        assert {r["part"] for r in listing(call, "records", matter=old).values()} >= {
            "self_pin"
        }
        blocked = call("update_memory", operation="move", target="raw1", matter=dest)
        assert blocked["reason"] == "dependencies" and {
            r["id"] for r in blocked["related"]
        } == {role, link}, blocked
        assert not listing(call, "records", matter=dest)
        effect = organize(call, "move", "raw1", matter=dest, include_dependencies=True)
        assert set(listing(call, "records", matter=dest)) == {"raw1", role, link}
        assert listing(call, "records", matter=dest)[link]["evidence"] == ["raw1"]
        assert local("self_view")["questions"][0]["entries"][0]["title"] == "校对甲"
        organize(call, "undo", effect["arrangement_id"])
        assert listing(call, "records", matter=old)[link]["evidence"] == ["raw1"]
        assert raw.commits == owner.store.read().commits
        _, enabled, v = owner.settings()
        owner.configure(False, tuple(p for p in enabled if p != "contacts"), v)
        failed = call(
            "update_memory",
            operation="move",
            target="raw1",
            matter=dest,
            include_dependencies=True,
        )
        assert failed["reason"] == "dependency_unknown", failed
        owner.configure(False, enabled, v + 1)
        assert not listing(call, "records", matter=dest)
        assert owner.store.read().head == raw.head
        print(
            "PASS original diary, relation, experience, goal, human six-question pin, linked move and undo, unavailable reader blocks whole operation",
            flush=True,
        )


def choices(opts):
    """功能名：点选同名事项。适用条件：原生 DSH 及临时工作台。
    子功能：完全访问仍不盲选同名事项，真人入口确认归属后只保存一份。不适用条件：不以测试编号替代界面选择。
    """
    with desk(opts) as ui:
        pg, call = ui.page, ui.call
        pg.locator("[data-v4=full]").click()
        expect(pg.locator("[data-v4=full]")).to_be_disabled()
        a = create(call, "甲馆")
        b = create(call, "乙馆")
        left = create(call, "架子", parent=a)
        right = create(call, "架子", parent=b)
        draft = call("remember", matter="架子", title="新借阅", content="照编号查找")
        assert draft["status"] == "pending" and {c["id"] for c in draft["choices"]} == {
            left,
            right,
        }, draft
        ui.visit("inbox")
        expect(pg.get_by_role("radio")).to_have_count(2)
        pg.locator("[data-v4=accept]").click()
        assert not listing(call, "records")
        pg.get_by_role("radio", name="乙馆 / 架子").check()
        pg.locator("[data-v4=accept]").click()
        expect(pg.locator(".pr-card")).to_have_count(0)
        assert draft["id"] in listing(call, "records", matter=right)
        assert not listing(call, "records", matter=left)
        assert call("memory_status")["mode"] == "full"
        ui.check("choices")
        print(
            "PASS disambiguation by real buttons, unique result, full mode unchanged",
            flush=True,
        )


def desk_tree(opts, width):
    """功能名：工作台点选事项树。适用条件：临时网页和原生 DSH 共用合成实例。
    子功能：点开下级、改名、选中原件预览后移入另一项、查历史和撤销。不适用条件：不使用内部编号表单。
    """
    with desk(opts, width=width) as ui:
        pg, call = ui.page, ui.call
        pg.locator("[data-v4=full]").click()
        expect(pg.locator("[data-v4=full]")).to_be_disabled()
        a = create(call, "甲馆")
        b = create(call, "乙馆")
        child = create(call, "书架", parent=a)
        row = call("remember", matter=child, title="阅读笔记", content="第三页")
        assert row["id"] in listing(call, "records", matter=child)
        ui.visit("matters")
        expect(pg.locator("[data-mt-tree]")).to_be_visible()
        item = pg.locator(f'[data-mt-item="{child}"]')
        if not item.is_visible():
            pg.locator(f'details[data-group="{a}"] summary').press("Enter")
        item.click()
        ui.check("tree")
        pg.locator("[data-mt-action=rename]").click()
        pg.locator("[data-mt-name]").fill("已借阅")
        pg.locator("[data-mt-review]").click()
        expect(pg.locator("[data-mt-editor]")).to_contain_text("已借阅")
        assert listing(call)[child]["name"] == "书架"
        pg.locator("[data-mt-confirm]").click()
        expect(item).to_contain_text("已借阅")
        pg.locator("[data-mt-check]").check()
        pg.locator("[data-mt-action=move]").click()
        pg.locator("[data-mt-destination]").select_option(label="乙馆")
        pg.locator("[data-mt-options] summary").click()
        pg.locator(f'[data-mt-associate][value="{a}"]').check()
        pg.locator("[data-mt-review]").click()
        expect(pg.locator("[data-mt-editor]")).to_contain_text("阅读笔记")
        ui.check("moving")
        assert not listing(call, "records", matter=b)
        pg.locator("[data-mt-confirm]").click()
        expect(pg.locator("[data-mt-records] h2")).to_have_text("乙馆")
        assert row["id"] in listing(call, "records", matter=b)
        assert listing(call, "records", matter=a)[row["id"]]["related"] == [a]
        pg.locator(".mt-record [data-mt-history]").click()
        expect(pg.locator("[data-mt-editor]")).to_contain_text("原件第 1 版")
        pg.locator("[data-mt-close]").click()
        pg.locator("[data-mt-undo] summary").click()
        pg.locator("[data-mt-revert]").first.click()
        pg.locator("[data-mt-confirm]").click()
        expect(pg.locator("[data-mt-confirm]")).to_have_count(0)
        assert row["id"] in listing(call, "records", matter=child)
        assert not listing(call, "records", matter=b)
        ui.check("undo")
        print(
            f"PASS tree selection, rename, move, history, undo on {width}px", flush=True
        )


if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    opts = options(sys.argv[1:3] + sys.argv[4:])
    if mode in ("all", "tree"):
        tree(opts)
    if mode in ("all", "linked"):
        linked(opts)
    if mode in ("all", "choices"):
        choices(opts)
    if mode in ("all", "desk"):
        for viewport in (1366, 390):
            desk_tree(opts, viewport)
