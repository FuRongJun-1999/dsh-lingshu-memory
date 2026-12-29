"""隔离 DSH 从原件、修订、归档到撤销，逐次核对真实工具结果。"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta

from .v11_client import options, isolated, approve
from .v11_people import preview, save, source


def apply(call, operation, target, **params):
    """功能名：核对两步整理回执。适用条件：合成记录并预期自动保存。
    子功能：检查预览、正式结果和同一个预览原样重试。不适用条件：不代替人类验收。
    """
    args, _ = preview(call, operation, target, **params)
    receipt = save(call, "update_memory", **args)
    assert call("update_memory", **args) == receipt
    return receipt


def query(call, word, **args):
    """功能名：从原有入口取回当前正文。适用条件：已登记的测试原件。
    子功能：仅核对确切匹配的结果。不适用条件：不推断召回覆盖率。
    """
    reply = call("recall", query=word, **args)
    return [r for r in reply.get("items", []) if r["match"] == "literal"]


def timepoints(opts):
    """功能名：原记载订正和后续变化。适用条件：隔离 DSH 的不同聊天及审批模式。
    子功能：区分有效时间与获知时间，保留历史并验证串线与未来写入反例。不适用条件：不操作真实资料。
    """
    with isolated(opts, full=True) as (owner, call):
        i = save(call, title="门牌号码", content="旧误记甲")["id"]
        first = call("recall", kind="history", target=i)["editions"][0]
        stamp = datetime.now(UTC).isoformat()
        fix = apply(call, "correct", i, content="准确的乙", version=i)
        assert not query(call, "旧误记甲")
        assert query(call, "准确的乙")[0]["source"] == i
        back = call("recall", kind="history", target=i, at=stamp, known=stamp)
        assert (
            back["snapshot"]["content"] == "旧误记甲"
            and back["snapshot"]["historical_only"]
        )
        assert (
            call("recall", kind="history", target=i, at=stamp)["snapshot"]["content"]
            == "准确的乙"
        )
        future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
        refused = call(
            "update_memory",
            operation="change",
            target=i,
            effective=future,
            content="未来",
            reason="无效",
        )
        assert refused["reason"] == "effective_time", refused
        owner.switch("ask", 1)
        effective = datetime.now(UTC).isoformat()
        args, _ = preview(
            call,
            "change",
            i,
            chat="b",
            cross=True,
            content="迁址后丙",
            effective=effective,
        )
        known = datetime.now(UTC).isoformat()
        request = call("update_memory", **args)
        assert request["status"] == "pending" and not query(call, "迁址后丙")
        moved = approve(owner, request)
        assert (
            moved["record_id"] == i
            and query(call, "迁址后丙")[0]["id"] == moved["edition"]
        )
        history = call("recall", kind="history", target=moved["edition"], at=stamp)
        entries = history["editions"]
        assert len(entries) == 3 and [x["edition"] for x in entries] == [
            i,
            fix["edition"],
            moved["edition"],
        ]
        assert (
            entries[0]["occurred"]
            == entries[1]["occurred"]
            == first["occurred"]
            < entries[-1]["occurred"]
            == effective
        )
        assert entries[1]["corrected"] and not entries[2]["corrected"]
        assert entries[1]["author"] != entries[-1]["author"]
        assert history["snapshot"]["content"] == "准确的乙"
        assert (
            call("recall", kind="history", target=i, at=effective, known=known)[
                "snapshot"
            ]["content"]
            == "准确的乙"
        )
        assert (
            call("recall", kind="history", target=i, at=effective)["snapshot"][
                "content"
            ]
            == "迁址后丙"
        )
        assert not query(call, "准确的乙")
        assert call("recall", kind="history", target=i, edition=i)["snapshot"][
            "historical_only"
        ]
        owner.switch("full", 2)
        private = source(call, "私有修订", area="session")
        apply(call, "correct", private, content="新私有材料")
        assert (
            call("recall", kind="history", chat="b", target=private, edition=private)[
                "status"
            ]
            == "rejected"
        )
        assert not query(call, "新私有材料", chat="b", cross=True)
        print(
            "PASS correction at original time, later change by B and exact bi-temporal snapshots, stale words absent, private withheld",
            flush=True,
        )


def category(opts):
    """功能名：核对三类记录改归和恢复。适用条件：已保存的知识、日记和原生任务。
    子功能：预览后验证原归属、真实计划和撤销，拒绝过时版本。不适用条件：不替换旧版日历。
    """
    with isolated(opts, full=True) as (owner, call):
        i = source(call, "待办整理陈列架", part="library")
        matches = call("recall", kind="review")
        assert any(r.get("suggested") == "plan" for r in matches["items"]), matches
        saved = apply(
            call,
            "reclassify",
            i,
            part="plan",
            plan={"day": "tomorrow", "time": "17:00"},
        )
        (new,) = saved["outputs"]
        (row,) = call("recall", kind="plans", target=new)["items"]
        assert row["source"] == i and row["time"] == "17:00" and row["state"] == "todo"
        assert {v["part"] for v in query(call, "待办整理陈列架")} == {"plan"}
        assert owner.local("agenda", {})["items"][0]["id"] == new
        link = call("recall", kind="history", target=i)
        assert (
            link["changes"][0]["items"] == [i, new] and link["editions"][0]["archived"]
        )
        apply(call, "undo_correction", saved["correction_id"])
        assert not call("recall", kind="plans")["items"]
        assert [v["id"] for v in query(call, "待办整理陈列架")] == [i]
        other = apply(call, "reclassify", i, part="diary")
        assert query(call, "待办整理陈列架")[0]["part"] == "diary"
        apply(call, "undo_correction", other["correction_id"])
        task = save(
            call,
            part="plan",
            title="误填的知识",
            plan=dict(day="tomorrow", time="10:00"),
        )["id"]
        report = apply(call, "reclassify", task, part="library")
        assert not call("recall", kind="plans")["items"]
        assert query(call, "误填的知识")[0]["part"] == "library"
        apply(call, "undo_correction", report["correction_id"])
        assert call("recall", kind="plans", target=task)["items"][0]["time"] == "10:00"
        d = source(call, "小展复盘日记")
        apply(call, "reclassify", d, part="library")
        assert query(call, "小展复盘日记")[0]["part"] == "library"
        print(
            "PASS native journal, knowledge and goal conversion, calendar, source, archive and undo restored exact original schedule",
            flush=True,
        )


def split(opts):
    """功能名：同源拆分、提炼去重与撤销。适用条件：从一份日记得到两份用途。
    子功能：核实原始范围、跨身份和恢复保护。不适用条件：不把拆分内容视为不同证人。
    """
    with isolated(opts, full=True) as (owner, call):
        src = source(call, "经验复盘小展")
        pieces = [
            dict(part="library", title="工序备忘", content="由日记拆出一份知识"),
            dict(
                part="plan",
                title="复盘工作",
                content="由日记拆出一份任务",
                plan={"day": "tomorrow", "time": "10:10"},
            ),
        ]
        result = apply(call, "split_record", src, pieces=pieces)
        note, task = result["outputs"]
        assert call("recall", kind="plans", target=task)["items"][0]["time"] == "10:10"
        entries = query(call, "由日记拆出", chat="b", cross=True)
        assert len(entries) == 2 and {e["source"] for e in entries} == {src}
        assert all(e["basis"] == [src] and e["channel"] == "derived" for e in entries)
        assert all(
            call("recall", kind="records", target=k)["items"][0]["derived_from"] == src
            for k in (note, task)
        )
        proof = dict(title="包装经验", content="先确认工序", condition="同展会")
        repeated = call("reflect", **proof, basis=[note, task])
        assert repeated["reason"] == "duplicate_source", repeated
        apply(call, "undo_correction", result["correction_id"])
        assert not query(call, "由日记拆出") and query(call, "经验复盘小展")
        assert not owner.local("agenda", {})["items"]
        before = owner.store.read().head
        bad = call(
            "update_memory",
            operation="split_record",
            reason="第二份无效",
            target=src,
            pieces=[pieces[0], {"part": "bad"}],
        )
        assert (
            bad["status"] == "rejected"
            and owner.store.read().head == before
            and not query(call, "工序备忘")
        )
        private = source(call, "不共享的原始经历", area="session")
        saved = apply(call, "split_record", private, pieces=pieces)
        assert not query(call, "由日记拆出", chat="b", cross=True)
        assert not call("recall", kind="plans", chat="b")["items"]
        assert not any(
            i["title"] == "复盘工作"
            for i in call("memory_status", chat="b")["attention"]["items"]
        )
        save(
            call,
            "update_memory",
            operation="progress",
            target=saved["outputs"][1],
            plan=dict(note="已经开始", state="active"),
        )
        blocked = call(
            "update_memory",
            operation="undo_correction",
            target=saved["correction_id"],
            reason="已改变",
        )
        assert blocked["status"] == "rejected" and len(query(call, "由日记拆出")) == 2
        print(
            "PASS split native task + knowledge, one source, proof dedupe, undo, no partial failure, original privacy, changed progress blocks undo",
            flush=True,
        )


def candidates(opts):
    """功能名：重复、过期、经验与待批。适用条件：日记、知识和同一来源的核对建议。
    子功能：重复合并可恢复，多项提炼重试只一笔。不适用条件：不按字数自动承认事实。
    """
    with isolated(opts, full=True) as (owner, call):
        a, b = [source(call, "经验复盘读稿") for _ in range(2)]
        checks = call("recall", kind="review", target=a)
        assert {r["kind"] for r in checks["items"]} == {
            "duplicate",
            "lesson",
            "category",
        }, checks
        before, impact = preview(call, "deduplicate", a, items=[b])
        assert len(query(call, "经验复盘读稿")) == 2 and "重复" in str(impact)
        owner.switch("ask", 1)
        req = call("update_memory", **before)
        assert req["status"] == "pending" and call("update_memory", **before) == req
        assert (
            len(owner.dashboard()["pending"]) == 1
            and len(query(call, "经验复盘读稿")) == 2
        )
        case = approve(owner, req)["correction_id"]
        assert [v["id"] for v in query(call, "经验复盘读稿")] == [a]
        assert call("recall", kind="history", target=b)["changes"][0]["id"] == case
        owner.switch("full", 2)
        apply(call, "undo_correction", case)
        assert len(query(call, "经验复盘读稿")) == 2
        removed = apply(call, "expire", b)
        assert len(query(call, "经验复盘读稿")) == 1
        apply(call, "undo_correction", removed["correction_id"])
        ref = source(call, "不相关")
        blocked = call(
            "update_memory",
            operation="deduplicate",
            target=a,
            items=[ref],
            reason="无法证明重复",
        )
        assert blocked["reason"] == "duplicate_basis"
        material = dict(
            title="经验归纳", content="先确认版本", basis=[a], condition="复审前"
        )
        owner.switch("ask", 3)
        first = call("reflect", **material)
        assert first["status"] == "pending" and first == call("reflect", **material)
        approved = approve(owner, first)
        assert call("reflect", **material)["id"] == approved["id"]
        assert len(query(call, "经验归纳")) == 1
        owner.switch("full", 4)
        merged = save(
            call, "update_memory", target=ref, title="另一个题目", content="更新一版"
        )
        assert merged["id"] != ref
        print(
            "PASS suggest lessons and duplicate, ask and full, retry idempotent, kept originals on merge, expiry undo, independent nonduplicate blocked",
            flush=True,
        )


def disputes(opts):
    """功能名：核对同题、显式反证和依赖传播。适用条件：两条普通笔记及原生证据。
    子功能：登记争议前后用旧召回入口重查。不适用条件：不把待核线索判为已证事实。
    """
    from datetime import datetime, UTC
    from lingshu.kernel import Change, Note

    with isolated(opts, full=True) as (owner, call):
        left, right = [
            save(call, title="入口核对", content=t)["id"]
            for t in ("南门可达", "南门关闭")
        ]
        assert len(query(call, "入口核对")) == 2 and all(
            e["needs_check"] for e in query(call, "入口核对")
        )
        assert call("recall", kind="review")["items"][0]["kind"] == "check"
        claim = dict(
            title="展馆出行", content="选择南门", basis=[left], condition="展会期间"
        )
        save(call, "reflect", **claim)
        assert query(call, "展馆出行")
        report = apply(call, "dispute", left, items=[right])
        assert not query(call, "入口核对", cross=True, chat="b") and not query(
            call, "展馆出行"
        )
        assert not call("recall", kind="records", target=left)["items"]
        assert (
            call("reflect", **dict(claim, title="不可提炼"))["reason"] == "stale_basis"
        )
        (conflict,) = call("recall", kind="review", target=right)["items"]
        assert conflict["kind"] == "conflict" and {
            r["content"] for r in conflict["records"]
        } == {"南门可达", "南门关闭"}
        assert all(r["reference_only"] for r in conflict["records"])
        apply(call, "undo_correction", report["correction_id"])
        assert len(query(call, "入口核对")) == 2 and query(call, "展馆出行")
        now = datetime.now(UTC)
        notes = [
            Note(
                "real", "library", "claim", "原生反证演练", "合成一", "查证", now, "src"
            ),
            Note(
                "other",
                "library",
                "claim",
                "原生反证演练",
                "合成二",
                "查证",
                now,
                "defeat",
                against=("real",),
            ),
        ]
        owner.engine.submit(
            tuple(Change("add", note=n) for n in notes),
            expected=owner.store.read().head,
            token="real-evidence",
            known=now,
        )
        assert not query(call, "原生反证演练")
        both = call("recall", kind="review", target="real")
        assert (
            both["items"][0]["kind"] == "conflict"
            and len(both["items"][0]["records"]) == 2
        ), both
        assert (
            call(
                "update_memory",
                operation="correct",
                target="real",
                content="绕过反证",
                reason="不能生效",
            )["status"]
            == "rejected"
        )
        print(
            "PASS advisory same topic; explicit conflict and confirmed native counterevidence block ordinary recall; shared lesson suspended; both kept for review",
            flush=True,
        )


def six(opts):
    """功能名：实测跨事项的人格六问和旧事项六问。适用条件：全新 DSH 与现行实例。
    子功能：确认主体、校对依据，原件变化后重核，保留人格规则。不适用条件：不从普通自述认定技能。
    """
    from lingshu.kernel import Change, Note
    from .v11_matters import seeded
    from .v11_profile import confirmed

    with isolated(opts, full=True) as (owner, call):

        def access(action="self_view", **params):
            """功能名：进入本机人格六问。适用条件：独立工作台中的持有人测试。
            子功能：使用正式本机命令。不适用条件：不扩大 MCP 的权限。
            """
            return owner.local("six", dict(action=action, params=params))

        def select(facet, query, token):
            """功能名：选择一份合成依据。适用条件：当前六问已打开。
            子功能：查选项，提交已确认版本并核对原样重试。不适用条件：不审批日常资料。
            """
            head = access()["editor"]["head"]
            choices = access("self_candidates", query=query, head=head, facet=facet)[
                "options"
            ]
            assert len(choices) == 1, choices
            pin = dict(facet=facet, slot=0, selection=choices[0]["selection"], when="")
            args = dict(confirmed=True, token=token, head=head, pin=pin)
            done = access("self_confirm", **args)
            assert done == access("self_confirm", **args)

        board = access()
        assert len(board["questions"]) == 6 and board["binding"]["mode"] == "persona"
        assert (
            "智能论 3.4" in board["questions"][1]["profile"]
            and board["materials"] == []
        )
        confirmed(owner)
        state = call("memory_status")
        active = state["persona_version"]
        assert "灵枢" in access()["questions"][0]["profile"]
        link, role, old = seeded(owner)
        assert not access()["editor"]["anchored"]
        select("identity", "校对甲", "current")
        assert access()["editor"]["anchored"]
        select("relationships", "关系乙", "direct")
        now = datetime.now(UTC)
        ref = Note(
            "principle",
            "library",
            "claim",
            "共同复核原则",
            "核对时间再回答",
            "其他事项",
            now,
            "rule",
        )
        owner.engine.submit(
            (Change("add", note=ref),),
            expected=owner.store.read().head,
            known=now,
            token="rule",
        )
        select("values", "共同复核原则", "common")
        self_note = save(
            call, part="self", title="共同线索", content="这个说明不改变实际人格。"
        )
        save(call, chat="b", title="工作内记录", content="工作内", matter="新开事项")
        source(call, "私人偏好", area="session")
        data = access()
        assert (
            data["binding"]["subject"]
            and data["questions"][5]["entries"][0]["selection"]["id"] == link
        )
        assert (
            "私人偏好" not in str(data)
            and "工作内记录" not in str(data)
            and self_note["id"] in str(data["materials"])
        )
        assert not data["questions"][3]["entries"] and not data["action_authorized"]
        assert old("self_view")["questions"][0]["entries"][0]["title"] == "校对甲"
        assert call("memory_status", chat="b")["persona_version"] == active
        assert call("recall", kind="self_confirm")["status"] == "rejected"
        params, impact = preview(
            call, "correct", "principle", content="先核对日期，再回答"
        )
        assert "人格六问" in str(impact)
        save(call, "update_memory", **params)
        assert access()["questions"][1]["entries"][0]["state"] == "review"
        assert access()["questions"][5]["entries"][0]["state"] == "current"
        assert call("memory_status")["persona_version"] == active
        print(
            "PASS empty instance six, persona and common sources across events, original event self view intact, no work/private or skill overclaim",
            flush=True,
        )
        args, impact = preview(call, "reclassify", "raw1", part="library")
        assert "经历" in str(impact) and "关系" in str(impact)
        saved = save(call, "update_memory", **args)
        assert not saved["archived"]
        assert (
            call("recall", kind="records", target="raw1")["items"][0]["reference_for"]
            == saved["outputs"][0]
        )
        assert {
            e["id"]
            for e in call("recall", kind="people", target=data["binding"]["subject"])[
                "items"
            ][0]["entries"]
        } == {link, role}
        apply(call, "undo_correction", saved["correction_id"])
        assert (
            "reference_for"
            not in call("recall", kind="records", target="raw1")["items"][0]
        )
        print(
            "PASS changed principle marks only its binding stale; classification kept exact original for native relationship and experience",
            flush=True,
        )


def board(opts):
    """功能名：双宽度体验人格六问与原有工作台。适用条件：空实例、两次切换聊天后。
    子功能：无事项进入，确认本人依据，复看旧范围、经验复盘和技能。不适用条件：不判定真实用户操作速度。
    """
    import os
    from playwright.sync_api import expect
    from .v11_ui import desk
    from .v11_profile import confirmed

    with_sources = "青禾本人"
    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            ui.visit("self-view")
            dialog = pg.locator("dialog.sq[open]")
            expect(dialog.locator(".sq-card")).to_have_count(6)
            expect(dialog).to_contain_text("当前人格")
            expect(dialog.locator("[name=event]")).to_have_count(0)
            expect(dialog.locator("[data-sq=legacy]")).to_have_count(0)
            dialog.locator("[data-open=values]").click()
            expect(dialog).to_contain_text("智能论 3.4")
            pg.keyboard.press("Escape")
            confirmed(ui.owner)
            ui.owner.switch("full", 0)
            card = save(call, part="person", name=with_sources)["person_id"]
            source(call, "我的第一份记录")
            save(call, chat="b", part="self", title="协同线索", content="练习材料")
            pg.reload()
            expect(pg.locator(".pr-switch")).to_be_visible()
            ui.visit("self-view")
            expect(dialog.locator(".sq-card")).to_have_count(6)
            expect(dialog.locator("[data-open=identity]")).to_contain_text("我是灵枢")
            dialog.locator("[data-open=identity]").click()
            dialog.locator("[data-sq=more]").click()
            dialog.locator("[data-sq=choose]").first.click()
            expect(dialog.locator("#sq-confirm")).to_contain_text(with_sources)
            dialog.locator("[name=agreed]").check()
            dialog.locator("#sq-confirm button:not([type])").click()
            expect(dialog.locator(".sq-info")).to_contain_text("已确认")
            assert (
                ui.owner.local("six", dict(action="self_view", params={}))["binding"][
                    "subject"
                ]
                == card
            )
            ui.check("six", os.environ.get("LINGSHU_V11_SHOTS"))
            dialog.locator("[data-sq=legacy]").click()
            expect(dialog.locator("[name=event]")).to_be_visible()
            expect(dialog.locator("[data-open=identity]")).to_contain_text("待补充")
            dialog.locator("[data-sq=universal]").click()
            expect(dialog.locator("[name=event]")).to_have_count(0)
            expect(dialog.locator("[data-open=identity]")).to_contain_text("1 条说明")
            pg.keyboard.press("Escape")
            ui.visit("experience")
            experience = pg.locator("dialog[open]")
            expect(experience).to_contain_text("经验复盘")
            experience.get_by_text("技能草稿", exact=True).first.click()
            expect(experience).to_contain_text("成功试验")
            ui.check("review")
            pg.keyboard.press("Escape")
            ui.visit("skills")
            expect(pg.locator("#rail .selected")).to_have_attribute("data-id", "skills")
            print(
                "PASS",
                width,
                "first launch six without event, human selection, event and global switch, experience review and skills",
                flush=True,
            )


def organize(opts):
    """功能名：工作台核对真实原文与私有资料。适用条件：临时工作台及原生 DSH。
    子功能：更正、查看旧版、改类、撤销和拆分后查另一聊天。不适用条件：不接触日常实例。
    """
    import os
    from playwright.sync_api import expect
    from .v11_ui import desk

    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            ui.owner.switch("full", 0)
            src = source(call, "待办移动展架", area="session", part="library")
            ui.visit("matters")
            editor = pg.locator("[data-mt-editor]")
            open_form = pg.locator(f'[data-mt-correct="{src}"]').first
            confirm = pg.locator("[data-mt-confirm]")
            pg.locator("[data-mt-hints]").click()
            expect(editor).to_contain_text("标题提示")
            editor.locator("[data-mt-read]").click()
            expect(editor).to_contain_text("合成依据")
            editor.locator("[data-mt-correct]").click()
            pg.locator("[data-mt-content]").fill("原文应为专用展架两组 <原件>")
            pg.locator("[data-mt-reason]").fill("清点实物")
            pg.locator("[data-mt-evaluate]").click()
            expect(editor).to_contain_text("合成依据")
            expect(editor).to_contain_text("<原件>")
            assert not query(call, "专用展架")
            ui.check("revision", os.environ.get("LINGSHU_V11_SHOTS"))
            confirm.click()
            expect(editor).to_be_hidden()
            assert query(call, "专用展架") and not query(
                call, "专用展架", chat="b", cross=True
            )
            pg.locator(f'[data-mt-history="{src}"]').click()
            expect(editor.locator("[data-mt-read]")).to_have_count(2)
            editor.locator("[data-mt-read]").first.click()
            expect(editor).to_contain_text("合成依据")
            open_form.click()
            pg.locator("[data-mt-method]").select_option("reclassify")
            pg.locator("[data-mt-part]").select_option("plan")
            pg.locator("[data-mt-reason]").fill("需要单独跟进")
            pg.locator("[data-mt-evaluate]").click()
            expect(editor).to_contain_text("任务")
            confirm.click()
            expect(editor).to_be_hidden()
            assert (
                call("recall", kind="plans")["items"]
                and not call("recall", kind="plans", chat="b", cross=True)["items"]
            )
            pg.locator("[data-mt-corrections] summary").click()
            pg.locator("[data-mt-recover]").first.click()
            expect(editor).to_contain_text("恢复原件")
            confirm.click()
            expect(editor).to_be_hidden()
            assert not call("recall", kind="plans")["items"]
            open_form.click()
            pg.locator("[data-mt-method]").select_option("split_record")
            for i, part in enumerate(("diary", "plan"), 1):
                pg.locator(f"[data-mt-kind{i}]").select_option(part)
                pg.locator(f"[data-mt-label{i}]").fill("分段" + str(i))
                pg.locator(f"[data-mt-text{i}]").fill("专门保管" + str(i))
            pg.locator("[data-mt-reason]").fill("区分过去和将来")
            ui.check("revision-split", os.environ.get("LINGSHU_V11_SHOTS"))
            pg.locator("[data-mt-evaluate]").click()
            expect(editor).to_contain_text("专门保管2")
            confirm.click()
            expect(editor).to_be_hidden()
            ui.check("final")
            assert len(query(call, "专门保管")) == 2
            assert not query(call, "专门保管", chat="b", cross=True)
            assert not call("recall", kind="plans", chat="b", cross=True)["items"]
            print(
                "PASS holder",
                width,
                "suggestions, original, correction, private plan, undo, private split, second chat withheld",
                flush=True,
            )


if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    opts = options(sys.argv[1:3] + sys.argv[4:])
    if mode in ("all", "timepoints"):
        timepoints(opts)
    if mode in ("all", "category"):
        category(opts)
    if mode in ("all", "split"):
        split(opts)
    if mode in ("all", "candidates"):
        candidates(opts)
    if mode in ("all", "disputes"):
        disputes(opts)
    if mode in ("all", "six"):
        six(opts)
    if mode in ("all", "board"):
        board(opts)
    if mode in ("all", "organize"):
        organize(opts)
