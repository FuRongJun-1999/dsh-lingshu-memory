"""I4 工作台输入恢复。所有写入都由隔离实例、真实助手与本机浏览器配合完成。"""

from unittest.mock import patch

from playwright.sync_api import expect

from lingshu.kernel import Rejected
from scripts.v4_s_views import screen


def enter(pg, section):
    """功能名：重开工作台。适用条件：当前隔离浏览器仍在本机。
    子功能：重新进入指定页面。不适用条件：不读取日常配置。
    """
    pg.reload()
    pg.locator(f"#rail [data-id={section}]").click()
    return pg.locator("[data-save-status]")


def refused(c, pg, section, button, preview):
    """功能名：阻断一次实际业务写入。适用条件：登记已到达，尚未更改原件。
    子功能：确认本次失败和未保存表单能对上。不适用条件：不伪造成功回执。
    """
    method = "_organize" if preview else "_desk_entry"
    def delivery(response):
        """功能名：捕捉该次送达。适用条件：同一表单可连续操作。子功能：只匹配携带本次提交的业务写入。不适用条件：不把旧回执或预览当成新保存。"""
        if not response.url.endswith("/api") or response.request.method != "POST":
            return False
        return response.request.post_data_json.get("input", {}).get("_send", {}).get("page") == section

    button.wait_for(state="visible")
    with patch.object(c.owner, method, side_effect=Rejected("busy")) as attempt:
        with pg.expect_response(delivery):
            button.click()
        expect(pg.locator("[data-save-status]")).to_contain_text("这次没有保存")
        assert attempt.call_count == 1
    info = c.owner.local("save_status", dict(page=section))
    assert info["status"] == "not_saved" and info["reason"] == "busy"
    return info


def fill_person(pg, op, card, note, undo):
    """功能名：在人物页逐项输入。适用条件：已经选中指定联系人。
    子功能：选择资料、关系、撤销或原件，核对动态表单。不适用条件：不从同名推定另一张卡。
    """
    box = pg.locator("[data-pc-edit]")
    if op == "assign_contact":
        clues = pg.locator("[data-pc-clues]")
        if not clues.evaluate("e=>e.open"):
            clues.locator("summary").click()
        clues.locator(f'[data-pc-clue="{note}"]').click()
        box.locator("[name=target]").select_option(card)
    elif op == "undo_people":
        pg.locator(f'[data-pc-undo="{undo}"]').click()
    elif op in ("correct", "change"):
        pg.locator("[data-pc-entry]").filter(has_text="喜欢摄影").first.locator("[data-pc-correct]").click()
        box.locator("[name=operation]").select_option(op)
        box.locator("[name=content]").fill("同学张伟喜欢书法。")
    else:
        pg.locator(f"[data-pc-action={op}]:visible").first.click()
        if op == "edit_person":
            box.locator("[name=caption]").fill("大学同窗")
        if op in ("correct_relation", "change_relation"):
            box.locator("[name=origin]").select_option("user")
            box.locator("[name=basis]").select_option(note)
            box.locator("[name=label]").fill("朋友")
            box.locator("[name=symmetric]").uncheck()
    box.locator("[name=reason]").fill("正在核对" + op)
    return box


def press(box, preview):
    """功能名：取得当前表单真正的保存按钮。适用条件：合成的待修改条目。
    子功能：涉及原件变化时先实际预览。不适用条件：不复用已失效确认。
    """
    button = box.locator("[data-pc-save]")
    if preview:
        button.click()
        button = box.locator("[data-pc-confirm]")
    return button


def persons(c):
    """功能名：复测联系人页十种中断。适用条件：两位同名者、关系和一条线索。
    子功能：核对操作和全部输入，二次点按后比对实际送达的目标。不适用条件：不以表单可见代替原件核对。
    """
    p = c.write("原始稿", "同学张伟喜欢摄影。", matter="展览")
    a = p["organization"]["people"][0]
    b = c.write("另一个人", "同事张伟喜欢露营。", matter="展览")["organization"]["people"][0]
    clue = c.write("见面", "张伟来过。", matter="展览")
    c.send("remember", part="relation", left=a, right=b, label="校友",
           origin="user", basis=[p["id"]], symmetric=True)
    fix = c.send("update_memory", operation="edit_person", target=a, caption="大学同学", reason="补充说明")
    original = c.one(kind="people", target=a)
    with screen(c.owner) as pg:
        for op in ("remove_person_info", "assign_contact", "correct", "change", "correct_relation",
                   "change_relation", "end_relation", "withdraw_relation", "undo_people", "edit_person"):
            enter(pg, "contacts")
            pg.locator(f'[data-pc-list] [data-pc-person="{a}"]').click()
            expect(pg.locator("[data-pc-detail]")).to_contain_text("大学同学")
            box = fill_person(pg, op, a, clue["id"] if op == "assign_contact" else p["id"], fix["change_id"])
            values = "form=>[...new FormData(form)]"
            before = box.locator("form").evaluate(values)
            preview = op in ("assign_contact", "correct", "change", "undo_people")
            first = refused(c, pg, "people", press(box, preview), preview)
            status = enter(pg, "contacts")
            expect(status).to_contain_text("这次没有保存")
            expect(box).to_be_visible()
            assert not box.locator("[data-pc-confirm]").count()
            assert box.locator("form").evaluate(values) == before
            expect(box.locator("[name=reason]")).to_be_editable()
            if preview:
                assert not status.get_by_text("重试保存").count()
            changed = "重新核对" + op
            box.locator("[name=reason]").fill(changed)
            second = refused(c, pg, "people", press(box, preview), preview)
            old, new = first["body"], second["body"]
            if preview:
                assert old["review"] != new["review"]
            assert old.get("_anchor") == new.get("_anchor")
            params = new.get("change", new)
            expected = dict(old.get("change", old), reason=changed)
            if not preview:
                expected["token"] = new["token"]
            assert params == expected, (op, params, expected)
            c.owner.local("save_discard", dict(page="people", ref=second["ref"], ticket=second["ticket"]))
            assert c.one(kind="people", target=a) == original, op
            print("I4.1", op, "reopened editable, target and changed reason match, zero writes", flush=True)


def matters(c):
    """功能名：六类事项中断及重开后确认。适用条件：两份原件，独立事项和同名去向。
    子功能：从浏览器恢复勾选与理由，旧确认不可见，只有新预览收到一次写入。
    不适用条件：不以成功提示代替核对助手实际可读的原件。
    """
    with screen(c.owner) as pg:
        loc = pg.locator
        for i, op in enumerate(("move", "merge_matter", "split_matter", "archive", "undo", "rename")):
            name = "布展" + str(i)
            first = c.write(name + "第一册", "门前摆放小册子。", matter=name)
            src = first["matter_id"]
            second = c.write(name + "第二册", "厅内摆放手册。", matter=src)
            ids = {first["id"], second["id"]}
            dest = c.send("remember", part="matter", name="出版", separate=True)["matter_id"]
            if op == "undo":
                c.revise("aliases", src, aliases=["临时目录"])
            enter(pg, "matters")
            loc(f'[data-mt-item="{src}"]').click()
            moving, merging = op in ("move", "split_matter"), op in ("move", "merge_matter")
            if moving:
                for item in ids:
                    loc(f'[data-mt-check][value="{item}"]').check()
            if op == "undo":
                loc("[data-mt-undo] summary").click()
                loc("[data-mt-revert]").first.click()
            else:
                loc(f"[data-mt-action={op}]").click()
            label = "重排" + name
            if op not in ("undo", "archive"):
                if merging:
                    loc("[data-mt-destination]").select_option(dest)
                else:
                    loc("[data-mt-name]").fill(label)
                loc("[data-mt-reason]").fill("核对" + op)
                loc("[data-mt-review]").click()
            info = refused(c, pg, "matters", loc("[data-mt-confirm]"), True)
            change = info["body"]["change"]
            assert change["operation"] == op
            assert {v["id"] for v in c.read(kind="records", matter=src)["items"]} == ids
            status = enter(pg, "matters")
            expect(status).to_contain_text("这次没有保存")
            assert not status.get_by_text("重试保存").count() and not loc("[data-mt-confirm]").count()
            expect(loc("[data-mt-review]")).to_be_visible()
            expect(loc("[data-mt-reason]")).to_have_value(change.get("reason", ""))
            checked = loc("[data-mt-check]:checked").evaluate_all("els=>els.map(el=>el.value)")
            assert set(checked) == (ids if moving else set())
            if merging:
                expect(loc("[data-mt-destination]")).to_have_value(dest)
            elif op in ("split_matter", "rename"):
                expect(loc("[data-mt-name]")).to_have_value(label)
            loc("[data-mt-review]").click()
            confirm = loc("[data-mt-confirm]")
            expect(confirm).to_be_visible()
            with patch.object(c.owner, "_organize", wraps=c.owner._organize) as submit:
                confirm.click()
                expect(status).to_contain_text("已保存。")
                receipt = c.owner.local("save_status", dict(page="matters"))
                assert receipt["status"] == "saved" and receipt["ref"] != info["ref"]
                expect(enter(pg, "matters")).to_contain_text("上次操作已保存")
                assert submit.call_count == 1, op
                actual = submit.call_args.args[0]
                assert actual["change"] == change and actual["review"] != info["body"]["review"]
            tree = c.owner.local("directory", dict(kind="tree"))
            if op == "merge_matter":
                assert all(r["id"] != src for r in tree["matters"])
            else:
                source, = [r for r in tree["matters"] if r["id"] == src]
            target = dest if merging else src
            if op == "split_matter":
                target, = [r["id"] for r in tree["matters"] if r["name"] == label]
            if op == "archive":
                assert source["archived"] and not c.read(kind="records", matter=src)["items"]
                saved = c.read(query=name + "第一册", matter=src, include_archived=True)["items"]
                assert any(r["id"] == first["id"] and r["archived"] for r in saved)
            else:
                if op == "undo":
                    assert source["aliases"] == []
                if op == "rename":
                    assert source["name"] == label
                assert {v["id"] for v in c.read(kind="records", matter=target)["items"]} == ids
            print("I4.2", op, "fresh preview, preserved input and exact target, one commit and host read", flush=True)


def lost_refresh(c, op, message):
    """功能名：确认业务保存后仅拦截页面读取。适用条件：真实工作台已能查看合成资料。
    子功能：核对每次服务响应、唯一提示、重读请求和助手查回的记录。不适用条件：不替换写入结果。
    """
    title = "布展" + op
    old = c.write(title, "原来安排在中午。", matter="展览")["id"]
    writes, reads = [], []
    with screen(c.owner) as pg:
        def control(route):
            """功能名：丢弃第一次重读。适用条件：服务端已返回成功回执。子功能：登记写入及随后所有状态读取。不适用条件：不干预初次加载。"""
            data = route.request.post_data_json
            if data["op"] == "write" or (
                data.get("command") == "organize" and data.get("input", {}).get("confirmed")
            ):
                response = route.fetch()
                assert response.ok
                writes.append(response.json())
                return route.fulfill(response=response)
            if data["op"] == "state" and writes:
                reads.append(data["op"])
                if len(reads) == 1:
                    return route.abort()
            return route.continue_()

        pg.route("**/api", control)
        loc = pg.locator
        record = loc(f'.pr-row[data-id="{old}"]')
        record.wait_for()
        if op == "verify":
            loc(f'[data-action=verify-local][data-id="{old}"]:visible').first.click()
            loc("#evidence input").check()
            loc("#save").click()
        else:
            record.click()
            if op == "protection":
                loc(".pr-guard summary").click()
                pg.once("dialog", lambda dialog: dialog.accept())
                pg.get_by_role("button", name="设为不可遗忘").click()
            else:
                loc("#panel [data-action=correct]").click()
                loc("#panel [name=body]").fill("更正为下午。")
                loc("#panel button[type=submit]").last.click()
        expect(loc("[data-saved-receipt]")).to_have_text(message)
        assert len(writes) == len(reads) == 1
        assert not loc("#notice.show").count() and "不能读取当前资料" not in loc("body").inner_text()
        expect(pg.get_by_text("页面暂时没更新。无需再提交。")).to_be_visible()
        if op == "write":
            assert not writes[0]["duplicate"] and writes[0]["digest"]
        else:
            assert writes[0]["status"] == "saved"
        pg.get_by_role("button", name="重新加载", exact=True).click()
        expect(loc("[data-saved-receipt]")).to_have_count(0)
        expect(loc(".pr-row").filter(has_text=title).first).to_be_visible()
        assert len(writes) == 1 and len(reads) == 2
        current, = [r for r in c.read(query=title)["items"] if r["title"] == title]
        if op == "write":
            assert current["content"] == "更正为下午。"
        elif op == "protection":
            entry, = [r for r in c.owner.dashboard()["records"] if r["id"] == old]
            assert entry["protection"]["protected"] and current["id"] == old
        else:
            assert current["id"] != old and current["content"] == "原来安排在中午。"
    print("I4.3", op, "one confirmed save, one failed reload, one successful read and no replay", flush=True)


def receipts(c):
    """功能名：工作台回执一致性。适用条件：修改、保护和核对。子功能：逐个独立重开浏览器。不适用条件：不校验助手自行批准。"""
    for op, expected in (("write", "已保存到本地资料库"), ("protection", "保护状态已更新。"),
                         ("verify", "已核对并保存新版本。原件仍可在历史中查阅。")):
        lost_refresh(c, op, expected)
