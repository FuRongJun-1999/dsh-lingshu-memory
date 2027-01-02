"""I4.5 表单恢复只能发生在原来可见的范围。"""
from playwright.sync_api import expect

from scripts.v4_i_forms import enter, fill_person, press, refused
from scripts.v4_s_views import screen


def boundaries(c):
    """功能名：检查刷新、目标、人格和撤权边界。适用条件：两个相同称呼的联系人和合成的第二人格。
    子功能：保留正在编辑的输入，不提交过期目标，切换实例和撤权后复核回执。
    不适用条件：不以本机持有人的查阅权代替助手授权。
    """
    first = c.write("原片", "同学张伟喜欢摄影。")
    a = first["organization"]["people"][0]
    b = c.write("另一位", "同事张伟喜欢露营。")["organization"]["people"][0]
    assert a != b
    with screen(c.owner) as pg:
        loc = pg.locator
        enter(pg, "contacts")
        loc(f'[data-pc-list] [data-pc-person="{a}"]').click()
        box = fill_person(pg, "correct", a, first["id"], None)
        c.write("临时来信", "同学刘雅喜欢版画。")
        expect(loc("[data-pc-list]")).to_contain_text("刘雅", timeout=8000)
        expect(box.locator("[name=content]")).to_have_value("同学张伟喜欢书法。")
        first_try = refused(c, pg, "people", press(box, True), True)
        c.revise("correct", first["id"], content="同学张伟喜欢拍照。")
        status = enter(pg, "contacts")
        expect(status).to_contain_text("这次没有保存")
        assert not status.get_by_text("重试保存").count() and not loc("[data-pc-confirm]").count()
        expect(status.locator("pre")).to_contain_text("同学张伟喜欢书法。")
        assert not box.locator("[data-pc-save]:visible").count()
        status.get_by_role("button", name="重新核对").click()
        expect(status).to_contain_text("请重新选择")
        assert not box.locator("[data-pc-save]:visible").count()
        assert any("拍照" in r["content"] for r in c.read(query="原片")["items"])
        assert not any("书法" in r["content"] for r in c.read(query="原片")["items"])
        c.owner.local("save_discard", dict(page="people", ref=first_try["ref"], ticket=first_try["ticket"]))
        print("I4.5 background change retained editing, changed edition cannot be submitted or tied to namesake", flush=True)

        enter(pg, "contacts")
        loc(f'[data-pc-list] [data-pc-person="{b}"]').click()
        box = fill_person(pg, "edit_person", b, None, None)
        private = "独立表单单独保留"
        box.locator("[name=caption]").fill(private)
        rec = refused(c, pg, "people", press(box, False), False)
        loc("#rail [data-id=directory]").click()
        loc("[data-pm=new]").click()
        loc("[data-pm-name]").fill("验收蓝湾")
        loc("[data-pm=preview]").click()
        loc("[data-pm=create]").click()
        expect(loc(".pm-table tr[aria-current=true]")).to_contain_text("验收蓝湾")
        loc("#rail [data-id=contacts]").click()
        expect(loc("[data-pc-list]")).to_be_visible()
        assert private not in pg.content() and not loc("[data-pc-person]").count()
        loc("#rail [data-id=directory]").click()
        loc(".pm-table [data-pm=open]").first.click()
        expect(loc(".pm-table tr[aria-current=true]")).to_have_attribute("data-member", c.owner.store.scope.owner)
        loc("#rail [data-id=contacts]").click()
        expect(box.locator("[name=caption]")).to_have_value(private)
        expect(loc("[data-pc-detail]")).to_contain_text("露营")
        assert "拍照" not in loc("[data-pc-detail]").inner_text()
        print("I4.5 second persona empty, back to original same card and draft", flush=True)
        code = c.send("identity")["chat_code"]
        user = next(row for row in c.owner.dashboard()["conversations"] if row["chat_code"] == code)
        c.owner.local("revoke", dict(sid=user["sid"], expected=user["job"]))
        blocked = c.owner.local("save_status", dict(page="people", ref=rec["ref"]))
        assert blocked["status"] == "restricted" and set(blocked) == {"status", "policy"}
        assert "露营" not in str(c.call("recall", query="另一位"))
        expect(status).to_contain_text("可用范围已变化", timeout=8000)
        assert private not in pg.content()
        enter(pg, "contacts")
        expect(loc("[data-pc-list]")).to_be_visible()
        assert private not in pg.content() and not loc("[data-save-status]").count()
        assert private not in str(c.owner.local("directory", dict(kind="people", target=b)))
        print("I4.5 revoked, no earlier input, delivery ticket, automatic retry or changed record", flush=True)
