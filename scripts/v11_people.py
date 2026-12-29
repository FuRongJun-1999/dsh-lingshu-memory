"""在隔离 DSH 实测人物卡、资料、关系、归属和普通用户页面。"""

from __future__ import annotations

import sys

from .v11_client import options, isolated, approve


def save(call, tool="remember", **args):
    """功能名：检查正式回执。适用条件：预期完全访问本次保存。
    子功能：核对服务器真实结果。不适用条件：预览和待批不计通过。
    """
    answer = call(tool, **args)
    assert answer.get("status") == "saved", (tool, answer)
    return answer


def source(call, title="合成展览", matter="春展", **options):
    """功能名：生成合成原件。适用条件：不同事项及不同可见范围。
    子功能：保留确切来源版号。不适用条件：不接入任何用户资料。
    """
    return save(
        call, title=title, content=title + "的合成依据", matter=matter, **options
    )["id"]


def person(call, caption="古籍修复师", **values):
    """功能名：创建可辨认的同名卡。适用条件：临时实例。
    子功能：只收人物卡回执。不适用条件：不以申请号代替卡号。
    """
    saved = save(call, part="person", name="沈青", caption=caption, **values)
    assert saved["part"] == "person"
    return saved["person_id"]


def detail(call, i, **params):
    """功能名：从当前身份打开卡片。适用条件：现行编号或原卡映射。
    子功能：检查返回编号唯一。不适用条件：不按姓名强配。
    """
    answer = call("recall", kind="people", target=i, **params)
    assert answer.get("status") == "found", answer
    (result,) = answer["items"]
    return result


def probe(opts):
    """功能名：实测建卡、改名、来源、歧义和人格保护。适用条件：三版独立 DSH。
    子功能：先逐条批准，再测自动保存和跨身份修订。不适用条件：不以替身验证真实模型的语义判断。
    """
    with isolated(opts) as (owner, call):
        active = owner.context()["instructions"]
        req = call("remember", part="person", name="沈青", caption="古籍修复师")
        assert req["status"] == "pending" and "person_id" not in req
        assert call("recall", kind="people")["items"] == []
        a = approve(owner, req)["person_id"]
        assert call("memory_status", receipt=req["id"])["receipt"]["person_id"] == a
        first = detail(call, a)
        assert first["caption"] == "古籍修复师" and first["entries"] == []
        assert [r["part"] for r in call("recall", kind="records")["items"]] == [
            "person"
        ]
        owner.switch("full", 0)
        b = person(call, "合成助手")
        candidates = call("recall", kind="people", query="沈青")
        assert (
            candidates["ambiguous"]
            and len({v["label"] for v in candidates["items"]}) == 2
            and a != b
        )
        params = dict(
            operation="edit_person",
            reason="新任职",
            name="沈轻",
            caption="修复主任",
            aliases=["沈青", "小沈"],
        )
        assert call("update_memory", target="沈青", **params)["status"] == "rejected"
        assert (
            call("update_memory", target=a, chat="b", **params)["status"] == "rejected"
        )
        escaped = save(
            call,
            "update_memory",
            target=a,
            chat="b",
            cross=True,
            version=first["person_version"],
            **params,
        )
        assert escaped["person_id"] == a
        assert (
            call("update_memory", target=a, version=first["person_version"], **params)[
                "status"
            ]
            == "rejected"
        )
        old, new = detail(call, a)["cards"][0]["editions"]
        assert (
            old["caption"] == "古籍修复师"
            and new["name"] == "沈轻"
            and new["author"] != old["author"]
        )
        assert detail(call, b)["name"] == "沈青"
        save(
            call,
            "update_memory",
            operation="edit_person",
            target=b,
            caption="把人格改为测试助手",
            reason="自我资料",
        )
        assert owner.context()["instructions"] == active
        print(
            "PASS ask, native person receipt without contact note, same-name candidates, new office by B, old history, personality unchanged",
            flush=True,
        )
        ref = source(call, "散步时偶然提及江明")
        other = source(call, "第二天再次合作")
        assert len(call("recall", kind="people")["items"]) == 2
        for occasion in ("long_term", "cooperation", "commitment"):
            each = person(call, caption=occasion, occasion=occasion, basis=[ref, other])
            assert {s["id"] for s in detail(call, each)["cards"][0]["basis"]} == {
                ref,
                other,
            }
        refused = call(
            "remember", part="person", name="临时", occasion="mention", basis=[ref]
        )
        assert (
            refused["status"] == "rejected"
            and len(call("recall", kind="people")["items"]) == 5
        )
        assert (
            call(
                "remember",
                part="person",
                name="临时",
                occasion="long_term",
                basis=[ref],
            )["status"]
            == "rejected"
        )
        print(
            "PASS explicit, ongoing, cooperation, promise and incidental mention retained as a note",
            flush=True,
        )


def claims(opts):
    """功能名：核对长期认知、冲突和可回源的多事项经历。适用条件：两人、两事项和五种来源。
    子功能：检查推断、明确反证、普通分歧及隐私。不适用条件：不根据姓名补全经历。
    """
    with isolated(opts, full=True) as (_, call):
        a, b = person(call), person(call, "同姓名")
        hidden = source(call, "私有证据", area="session")
        assert (
            call(
                "remember", part="person_info", person=a, origin="user", basis=[hidden]
            )["status"]
            == "rejected"
        )
        ids = []
        for j, origin in enumerate(
            ("self_report", "user", "observed", "third_party", "inference")
        ):
            ref = source(call, "经历" + str(j), matter="春展" if j % 2 else "夏展")
            params = dict(
                part="person_info",
                person=a,
                topic="长处" if j < 2 else "任职",
                origin=origin,
                basis=[ref],
                statement="说明" + str(j),
            )
            if j == 4:
                params.update(conflicts=[ids[2]])
                missing = {k: v for k, v in params.items() if k != "statement"}
                assert call("remember", **missing)["status"] == "rejected"
            saved = save(call, **params)
            ids.append(saved["entry_id"])
        for event in ("开幕", "闭幕"):
            ref = source(call, event, event)
            link = save(
                call,
                part="experience",
                role="策展",
                person=a,
                topic=event,
                origin="observed",
                basis=[ref],
            )["entry_id"]
            record = next(
                r
                for r in detail(call, a, entry=link, chat="b")["entries"]
                if r["id"] == link
            )
            assert record["path"] == event and record["role"] == "策展"
            assert record["sources"][0]["content"] == event + "的合成依据"
        data = detail(call, a, chat="b")
        by = {e["id"]: e for e in data["entries"]}
        assert (
            len(by) == 7
            and "私有证据" not in str(data)
            and len({x["origin_label"] for x in by.values()}) == 5
        )
        assert by[ids[0]]["check"].startswith("同题") and by[ids[1]][
            "check"
        ].startswith("同题")
        assert all(
            "矛盾" in by[i]["check"] and not by[i]["verified"] for i in (ids[2], ids[4])
        )
        assert (
            by[ids[4]]["origin_label"] == "AI 推断" and not detail(call, b)["entries"]
        )
        save(call, "forget", target=ref)
        assert link not in {x["id"] for x in detail(call, a, chat="b")["entries"]}
        print(
            "PASS five origins, shared cross-matter experiences and exact original, private and revoked absent, conflict vs same topic",
            flush=True,
        )


def relations(opts):
    """功能名：建立、更正、变更、结束和撤回关系。适用条件：三版 DSH 的真实工具请求。
    子功能：核对时间与权限、编号、重复和独立撤回。不适用条件：不主动改旧库。
    """
    with isolated(opts, full=True) as (owner, call):
        a, b = person(call), person(call, "策划")
        first = source(call, "首次接触")
        new = source(call, "任职变化")
        hidden = source(call, "不能分享的内容", area="session")
        params = dict(
            part="relation",
            left=a,
            right=b,
            label="合作",
            symmetric=True,
            origin="user",
            basis=[first],
        )
        assert call("remember", **dict(params, basis=[hidden]))["status"] == "rejected"
        link = save(call, **params)["relation_id"]
        (relation,) = detail(call, a)["entries"]
        assert (
            relation["id"] == link
            and relation["symmetric"]
            and relation["sources"][0]["id"] == first
        )
        assert call("remember", **params)["reason"] == "duplicate_relation"
        assert "不能分享的内容" not in str(detail(call, b, chat="b"))
        assert (
            call("recall", query="不能分享的内容", chat="b", cross=True).get(
                "items", []
            )
            == []
        )
        assert (
            call(
                "update_memory",
                chat="b",
                target=link,
                operation="end_relation",
                reason="误操作",
            )["status"]
            == "rejected"
        )
        now = relation
        for op, label, ref in (
            ("correct_relation", "顾问", first),
            ("change_relation", "策划", new),
            ("end_relation", "策划", new),
        ):
            update = dict(
                target=link,
                operation=op,
                reason="按合成记录核对",
                basis=[ref],
                version=now["version"],
            )
            if op != "end_relation":
                update["label"] = label
            save(call, "update_memory", **update)
            (now,) = detail(call, b, entry=link)["entries"]
            assert now["label"] == label and now["sources"][0]["id"] == ref
            assert call("update_memory", **update)["status"] == "rejected"
        assert now["ended"] and len(now["editions"]) == 4 and len(now["timeline"]) == 4
        first, correct, changed, end = now["editions"]
        assert (
            first["occurred"]
            == correct["occurred"]
            < changed["occurred"]
            == end["occurred"]
        )
        save(
            call,
            "forget",
            operation="withdraw_relation",
            target=link,
            reason="合成关系撤回",
            basis=[new],
        )
        result = detail(call, b)
        assert not result["entries"] and result["withdrawn"][0]["id"] == link
        assert not detail(call, a)["entries"] and not owner.dashboard()["pending"]
        assert new in {r["edition"] for r in call("recall", kind="records")["items"]}
        print(
            "PASS relationship with evidence, duplicate rejected, change vs correction, ended then withdrawn, private not shared",
            flush=True,
        )
        initial = save(
            call, part="person_info", origin="observed", person=a, basis=[new]
        )["entry_id"]
        save(
            call,
            "forget",
            operation="remove_person_info",
            target=initial,
            reason="错误关联",
        )
        assert not detail(call, a)["entries"] and len(detail(call, a)["withdrawn"]) == 2
        print("PASS detach item without withdrawing the source", flush=True)


def preview(call, operation, target, **params):
    """功能名：取得影响说明。适用条件：明确要整理合成人物。
    子功能：确保有影响清单且预览和保存分开。不适用条件：不把预览记作通过审批。
    """
    args = dict(operation=operation, target=target, reason="按展示材料核对", **params)
    initial = call("update_memory", **args)
    assert initial.get("status") == "preview" and initial["impact"], initial
    return dict(args, review=initial["review"]), initial["impact"]


def arrange(opts):
    """功能名：实测两档合并、指定条目拆分和恢复。适用条件：同名三人跨事项资料。
    子功能：保留内部和外部关系、旧卡映射，拒绝过期预览和审批。不适用条件：不按姓名做自动去重。
    """
    with isolated(opts, full=True) as (owner, call):
        a, b, c = person(call), person(call, "策展"), person(call, "外部联系")
        x, y = source(call), source(call, "协作", "夏展")
        life = save(
            call,
            part="experience",
            person=a,
            topic="展会",
            role="参会人",
            origin="observed",
            basis=[x],
        )["entry_id"]
        job = save(
            call,
            part="person_info",
            person=b,
            topic="约定",
            origin="user",
            commitment=True,
            basis=[y],
        )["entry_id"]
        external = save(
            call,
            part="relation",
            left=a,
            right=c,
            label="同事",
            origin="user",
            basis=[x],
        )["relation_id"]
        internal = save(
            call,
            part="relation",
            left=b,
            right=a,
            label="协作",
            origin="user",
            basis=[x],
        )["relation_id"]
        args = dict(into=b, basis=[x])
        old, impact = preview(call, "merge_people", a, **args)
        assert all(
            k in str(impact)
            for k in ("原卡", "承诺", "关系", "经历", "古籍修复师", "策展", life, job)
        )
        assert detail(call, a)["id"] == a
        save(
            call,
            "update_memory",
            operation="edit_person",
            target=b,
            caption="新任策展",
            reason="升任",
        )
        assert call("update_memory", **old)["reason"] == "stale_snapshot"
        owner.switch("ask", 1)
        params, _ = preview(call, "merge_people", a, **args)
        req = call("update_memory", **params)
        assert req["status"] == "pending" and detail(call, a)["id"] == a
        pending = owner.dashboard()["pending"]
        assert (
            len(pending) == 1
            and not pending[0]["unavailable"]
            and pending[0]["preview"]
        )
        case = approve(owner, req)["change_id"]
        by = detail(call, a)
        assert by["id"] == b and set(by["members"]) == {a, b}
        assert {e["id"] for e in by["entries"]} == {life, job, external}
        assert {r["id"] for r in call("recall", kind="people")["items"]} == {b, c}
        assert detail(call, c)["entries"][0]["left"] == b
        print(
            "PASS merge impact includes differences, roles, evidence, promise and history, stale preview refused, ask approval, original mapping",
            flush=True,
        )
        owner.switch("full", 2)
        stale, _ = preview(call, "undo_people", case)
        fresh = save(
            call, part="person_info", person=b, topic="新经历", origin="user", basis=[x]
        )["entry_id"]
        assert call("update_memory", **stale)["reason"] == "stale_snapshot"
        back, change = preview(call, "undo_people", case)
        assert "有变化" in str(change)
        save(call, "update_memory", **back)
        assert {e["id"] for e in detail(call, a)["entries"]} == {
            life,
            external,
            internal,
        }
        assert {e["id"] for e in detail(call, b)["entries"]} == {job, fresh, internal}
        assert detail(call, c)["entries"][0]["left"] == a
        assert call("update_memory", **back)["status"] == "saved"
        split, _ = preview(call, "split_person", a, into=b, basis=[x], items=[life])
        receipt = save(call, "update_memory", **split)
        assert {e["id"] for e in detail(call, a)["entries"]} == {external, internal}
        assert {e["id"] for e in detail(call, b)["entries"]} == {
            life,
            job,
            fresh,
            internal,
        }
        assert detail(call, c)["entries"][0]["left"] == a
        save(
            call,
            "update_memory",
            **preview(call, "undo_people", receipt["change_id"])[0],
        )
        assert life in [e["id"] for e in detail(call, a)["entries"]]
        assert (
            call(
                "update_memory",
                operation="split_person",
                target=a,
                into=c,
                items=[external],
                basis=[x],
                reason="会形成自环",
            )["status"]
            == "rejected"
        )
        again = save(
            call, "update_memory", **preview(call, "merge_people", a, **args)[0]
        )["change_id"]
        save(
            call,
            "update_memory",
            operation="end_relation",
            target=external,
            reason="合作结束",
            basis=[x],
        )
        assert detail(call, c)["entries"][0]["ended"]
        save(call, "update_memory", **preview(call, "undo_people", again)[0])
        assert (
            detail(call, c)["entries"][0]["ended"]
            and detail(call, c)["entries"][0]["left"] == a
        )
        print(
            "PASS full mode reversible split and merge, third party intact, self-loop blocked, retained new notes and ended relationship",
            flush=True,
        )


def native(opts):
    """功能名：检查真实已核准依据的推断和原生关系网。适用条件：旧版可读原件与新人物登记。
    子功能：推断不生成事实边，原有证实边保留，持有人改归和撤销双向验证。不适用条件：不依赖模型判断语义冲突。
    """
    from datetime import datetime, UTC
    from lingshu.kernel import Change, Horizon, Note
    from lingshu.plugins.network import ContactIndex, Network
    from lingshu.plugins.catalog import CatalogIndex

    with isolated(opts, full=True) as (owner, call):
        now = datetime.now(UTC)
        real = Note(
            "seen",
            "diary",
            "event",
            "合成会面",
            "我看到两人同时出席",
            "合成展",
            now,
            "field",
            origin="observed",
        )
        owner.engine.submit(
            (Change("add", note=real),),
            expected=owner.store.read().head,
            token="original",
            known=now,
        )
        a, b, c = person(call), person(call, "策划"), person(call, "义工")
        first = save(
            call,
            part="relation",
            left=a,
            right=c,
            origin="observed",
            label="一起出席",
            basis=["seen"],
        )["relation_id"]
        rumor = save(
            call,
            part="relation",
            left=a,
            right=b,
            origin="inference",
            label="可能有合作",
            basis=["seen"],
        )["relation_id"]
        save(
            call,
            part="experience",
            person=a,
            origin="inference",
            topic="行程",
            role="发言人",
            statement="推测曾发言",
            basis=["seen"],
        )
        moment = datetime.now(UTC)
        view = owner.engine.snapshot(Horizon(moment, moment))
        net = Network(view)
        assert list(net.relations["合成展"]) == [first] and not net.experiences
        assert rumor in {r["edition"] for r in net.review[a, "合成展"]}
        assert not next(x for x in detail(call, a)["entries"] if x["id"] == rumor)[
            "verified"
        ]
        print(
            "PASS real readable source never certifies inference in native relationship graph or biography",
            flush=True,
        )

        def organize(**change):
            """功能名：实测持有人归并路径。适用条件：已选择的两卡或撤销号。
            子功能：两步核对。不适用条件：不代替普通 AI 权限。
            """
            params = {"change": dict(change, reason="合成归属纠正")}
            checked = owner.local("organize", params)
            return owner.local(
                "organize", dict(params, review=checked["review"], confirmed=True)
            )

        cache = CatalogIndex()
        index = ContactIndex()
        assert a in cache.postings(view, False, owner.contact_index(index)).people
        action = organize(operation="merge_people", target=a, into=b, basis=["seen"])
        index = ContactIndex()
        new = Network(view, index=owner.contact_index(index))
        assert a not in cache.postings(view, False, owner.contact_index(index)).people
        assert new.relations["合成展"][first]["left"] == b and a not in new.people
        assert detail(call, a)["id"] == b
        organize(operation="undo_people", target=action["change_id"])
        restored = Network(view, index=owner.contact_index(index))
        assert a in cache.postings(view, False, owner.contact_index(index)).people
        assert restored.relations["合成展"][first]["left"] == a and a in restored.people
        assert detail(call, a)["id"] == a
        print(
            "PASS native network and DSH agree after human merge, undo and index reuse",
            flush=True,
        )


def web(opts):
    """功能名：桌面和窄屏实测人物工作台。适用条件：隔离 DSH、合成资料和临时页面。
    子功能：真卡、建卡、修改、关系、来源、原卡映射及撤销。不适用条件：不操作持有人的真实审批。
    """
    import os
    from playwright.sync_api import expect
    from .v11_ui import desk

    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            req = call("remember", part="person", name="沈青", caption="古籍修复师")
            ui.visit("inbox")
            expect(pg.locator(".pr-person-name")).to_have_text("沈青")
            pg.locator("[data-v4=accept]").click()
            expect(pg.locator(".pr-card")).to_have_count(0)
            a = call("memory_status", receipt=req["id"])["receipt"]["person_id"]
            ui.owner.switch("full", 0)
            x = source(call, "展品登记")
            hidden = source(call, "私有会面", area="session")
            entry = save(
                call,
                part="experience",
                person=a,
                role="修复师",
                topic="装裱指导",
                origin="observed",
                basis=[x],
            )["entry_id"]
            ui.visit("people")
            first = pg.locator(f'[data-pc-list] [data-pc-person="{a}"]')
            expect(first).to_contain_text("古籍修复师")
            first.click()
            panel = pg.locator("[data-pc-detail]")
            form = pg.locator("[data-pc-edit] form")
            expect(panel).to_contain_text(a)
            pg.locator(f'[data-pc-original="{entry}"]').click()
            expect(panel).to_contain_text("展品登记的合成依据")
            ui.check("people", os.environ.get("LINGSHU_V11_SHOTS"))
            pg.locator("[data-pc-new]").click()
            form.locator("[name=name]").fill("沈青")
            form.locator("[name=caption]").fill("策展人")
            form.locator("[name=aliases]").fill("小青")
            form.locator("[data-pc-save]").click()
            expect(panel.locator("header")).to_contain_text("策展人")
            (b,) = [
                i["id"] for i in call("recall", kind="people")["items"] if i["id"] != a
            ]
            assert b != a and detail(call, b)["aliases"] == ["小青"]
            pg.locator("[data-pc-action=edit_person]").click()
            form.locator("[name=caption]").fill("合成策展主任")
            form.locator("[name=reason]").fill("合成任职变化")
            form.locator("[data-pc-save]").click()
            expect(panel.locator("header")).to_contain_text("合成策展主任")
            assert detail(call, b)["caption"] == "合成策展主任"
            pg.locator("[data-pc-action=relation]").click()
            form.locator("[name=into]").select_option(a)
            form.locator("[name=origin]").select_option("user")
            form.locator("[name=label]").fill("指导")
            assert (
                hidden not in form.inner_html() and "私有会面" not in form.inner_text()
            )
            form.locator("[name=basis]").select_option(x)
            form.locator("[data-pc-save]").click()
            expect(panel).to_contain_text("指导")
            expect(panel.locator("[data-pc-action=end_relation]")).to_be_visible()
            link = detail(call, b)["entries"][0]
            assert link["right"] == a and link["label"] == "指导"
            first.click()
            expect(panel.locator("header")).to_contain_text("古籍修复师")
            pg.locator("[data-pc-action=merge_people]").click()
            form.locator("[name=into]").select_option(b)
            form.locator("[name=reason]").fill("同一人核对演练")
            form.locator("[name=basis]").select_option(x)
            form.locator("[data-pc-save]").click()
            expect(pg.locator("[data-pc-review]")).to_contain_text("经历")
            assert detail(call, a)["id"] == a
            ui.check("people-merge")
            pg.locator("[data-pc-confirm]").click()
            expect(pg.locator("[data-pc-list] [data-pc-person]")).to_have_count(1)
            expect(panel).to_contain_text("原卡")
            assert detail(call, a)["id"] == b
            pg.locator("[data-pc-undo]").click()
            form.locator("[name=reason]").fill("恢复同名两人")
            form.locator("[data-pc-save]").click()
            pg.locator("[data-pc-confirm]").click()
            expect(pg.locator("[data-pc-list] [data-pc-person]")).to_have_count(2)
            assert detail(call, a)["id"] == a
            expect(panel).to_contain_text("已撤销")
            ui.check("people-back")
            print(
                "PASS",
                width,
                "human approval, native card lookup, exact source, add and edit namesake, connect, preview, merge and undo",
                flush=True,
            )


def guard(opts):
    """功能名：复核整理权限和旧预览。适用条件：不同工作身份先后动同一张卡。
    子功能：阻止旧批准、跨聊天借权、待批挪人，恢复后重查依据。不适用条件：不使用真实聊天记录。
    """
    from lingshu.kernel import Rejected

    with isolated(opts, full=True) as (owner, call):
        x = source(call, "辨人依据")
        a, b, c = person(call), person(call, "排版"), person(call, "同事")
        common = dict(into=b, basis=[x])
        owner.switch("ask", 1)
        queued = call("update_memory", **preview(call, "merge_people", a, **common)[0])
        pending = owner.dashboard()["pending"][0]
        assert queued["id"] == pending["id"] and not pending["unavailable"]
        update = call("memory_status", receipt=pending["id"], include_draft=True)[
            "receipt"
        ]
        attack = call(
            "update_memory",
            operation="draft",
            target=queued["id"],
            version=update["version"],
            changes={"into": c},
        )
        assert attack["reason"] == "draft_fields"
        owner.switch("full", 2)
        save(
            call,
            "update_memory",
            operation="edit_person",
            target=b,
            caption="校样员",
            reason="修订",
        )
        assert owner.dashboard()["pending"][0]["unavailable"]
        try:
            owner.decide(queued["id"], pending["stamp"], True)
        except Rejected as exc:
            assert str(exc) == "stale_snapshot", str(exc)
        else:
            raise AssertionError("旧版批准不应生效")
        assert detail(call, a)["id"] == a
        assert (
            call("forget", pending_only=True, target=queued["id"])["status"]
            == "cancelled"
        )
        request = preview(call, "merge_people", a, **common)[0]
        receipt = save(call, "update_memory", **request)
        refused = call(
            "update_memory",
            chat="b",
            operation="undo_people",
            target=receipt["change_id"],
            reason="跨身份",
        )
        assert refused["status"] == "rejected", refused
        args = preview(call, "undo_people", receipt["change_id"], chat="b", cross=True)[
            0
        ]
        save(call, "update_memory", **args)
        assert detail(call, a)["id"] == a
        print(
            "PASS pending cannot swap people, stale human approval rejected, cancellation and deliberate collaboration",
            flush=True,
        )
        other = source(call, "联合展")
        link = save(
            call,
            part="relation",
            left=a,
            right=c,
            label="出席",
            origin="observed",
            basis=[other],
        )["relation_id"]
        args = preview(call, "split_person", a, items=[link], **common)[0]
        cid = save(call, "update_memory", **args)["change_id"]
        assert detail(call, c)["entries"][0]["left"] == b
        assert call("recall", kind="records", target=link)["items"][0]["left"] == b
        save(call, "update_memory", **preview(call, "undo_people", cid)[0])
        assert detail(call, c)["entries"][0]["left"] == a
        save(call, "forget", target=other)
        assert not detail(call, a)["entries"]
        blocked = call(
            "update_memory",
            operation="merge_people",
            target=a,
            reason="资料不全",
            **common,
        )
        assert blocked["reason"] == "dependency_unknown" and detail(call, a)["id"] == a
        print(
            "PASS relation endpoint reassigned and restored, withdrawn basis blocks incomplete bulk changes",
            flush=True,
        )


if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    opts = options(sys.argv[1:3] + sys.argv[4:])
    if mode in ("all", "probe"):
        probe(opts)
    if mode in ("all", "claims"):
        claims(opts)
    if mode in ("all", "relations"):
        relations(opts)
    if mode in ("all", "arrange"):
        arrange(opts)
    if mode in ("all", "native"):
        native(opts)
    if mode in ("all", "web"):
        web(opts)
    if mode in ("all", "guard"):
        guard(opts)
