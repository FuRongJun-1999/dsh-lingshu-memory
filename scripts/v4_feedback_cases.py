"""两轮试用反馈的合成验收。每例新建一个空库，宿主和本机回归共用同一套判据。"""

from __future__ import annotations

from datetime import UTC, datetime

from lingshu.adapters.personas import Directory
from lingshu.kernel import Change, Note
from lingshu.kernel.ledger import canonical
from lingshu.persona import Persona
from scripts.v11_client import approve, confirmed
from lingshu.plugins import planner


def native(owner, action, **data):
    """功能名：沿用原生独立验收。适用条件：临时目标、现场记录和方法齐全。
    子功能：按当前排期提交读数。不适用条件：不从 MCP 接受自评。
    """
    return planner.run(
        owner.engine,
        action,
        data,
        expected=owner.store.read().head,
        now=datetime.now(UTC),
    )


class Checks:
    def __init__(self, owner, call):
        """功能名：开始合成验收。适用条件：仅限运行器自建的临时实例。
        子功能：先核对默认档，再切换临时库直接写入。不适用条件：不接个人工作台。
        """
        self.owner = owner
        self.call = call
        self.calls = 0
        assert self.send("memory_status")["mode"] == "ask"
        self.owner.switch("full", 0)

    def send(self, tool, *, want=None, **args):
        """功能名：发送一笔请求。适用条件：直连或两种宿主的真实工具。
        子功能：对照明确的拒绝原因和成功状态。不适用条件：不忽略协议异常。
        """
        row = self.call(tool, **args)
        self.calls += 1
        status = row["status"] if "status" in row else None
        if want:
            assert status == "rejected" and row.get("reason") == want, (tool, want, row)
        else:
            assert status not in ("rejected", "unavailable", "invalid_request"), (
                tool,
                row,
            )
        return row

    def read(self, **args):
        """功能名：普通查询。适用条件：当前临时人格。
        子功能：支持两窗、目录及正文。不适用条件：不直接读业务文件。
        """
        return self.send("recall", **args)

    def one(self, **args):
        """功能名：核对唯一命中。适用条件：查询必有一个可见结果。
        子功能：同时检查数量和状态。不适用条件：不从多条里任取其一。
        """
        result = self.read(**args)
        assert result["status"] == "found" and len(result["items"]) == 1, result
        return result["items"][0]

    def write(self, title, content, **args):
        """功能名：登记合成原件。适用条件：完全访问的临时库。
        子功能：返回实际保存回执。不适用条件：不把待批当保存。
        """
        row = self.send("remember", title=title, content=content, **args)
        assert row["status"] == "saved", row
        return row

    def task(self, title, **plan):
        """功能名：新建任务。适用条件：合成的校对工作。
        子功能：固定事项，保留可选上下级和截止日。不适用条件：不写真实日历。
        """
        return self.write(title, title, part="plan", matter="校读", plan=plan)["id"]

    def note(self, title, **args):
        """功能名：指定一次独立来源。适用条件：合成的工作回执。
        子功能：保存并取版号。不适用条件：不生成真实验收记录。
        """
        return self.write(title, title + "已签收", **args)["id"]

    def lesson(self, title, *ids, want=None):
        """功能名：按所选材料生成测试摘要。适用条件：已有明确依据。
        子功能：核对保存或拒绝。不适用条件：不依赖模型生成文本。
        """
        return self.send(
            "reflect",
            title=title,
            content="合成小结",
            basis=list(ids),
            condition="仅限本校次",
            want=want,
        ).get("id")

    def revise(self, operation, target, *, want="saved", **args):
        """功能名：核对整理前后的结果。适用条件：有预览的操作。
        子功能：同一参数取预览后提交。不适用条件：不跳过待批。
        """
        data = dict(operation=operation, target=target, reason="已核对校样", **args)
        before = self.send("update_memory", **data)
        assert before["status"] == "preview", before
        after = self.send("update_memory", review=before["review"], **data)
        assert after["status"] == want, after
        return after

    def advance(self, target, *, want=None, **plan):
        """功能名：检验进度。适用条件：同一任务的后续上报。
        子功能：支持实际拒绝和待批。不适用条件：不能自行填写验收结论。
        """
        return self.send(
            "update_memory",
            operation="progress",
            target=target,
            plan=plan,
            reason="本次进度",
            want=want,
        )

    def card(self, target, **args):
        """功能名：取当前任务卡。适用条件：按同一稳定号核对。
        子功能：含实际历史与阻断原因。不适用条件：不从事件推断完成。
        """
        return self.one(kind="plans", target=target, **args)

    def obligations(self):
        """功能名：D1。适用条件：有独立进度的拆出任务。
        子功能：争议、解争议、换版、前后续阻断、明确取消。不适用条件：不将失效正文作为证据。
        """
        parent = self.task("校对全卷")
        latter = self.task("发往印厂", depends=[parent])
        text = self.note("校对约定", matter="校读")
        pieces = [
            dict(part="diary", title="封面颜色", content="象牙白"),
            dict(
                part="plan",
                title="逐页签名",
                content="检查封面内页",
                plan=dict(parent=parent, day="today", time="11:35"),
            ),
        ]
        child = self.revise("split_record", text, pieces=pieces)["outputs"][1]
        self.advance(child, state="active", done=2, total=7)
        history = self.card(child)["history"]
        case = self.revise(
            "dispute", text, items=[self.note("反方意见", matter="校读")]
        )
        assert self.card(child)["state"] == "review"
        self.revise("undo_correction", case["correction_id"])
        assert self.card(child)["state"] == "active"
        self.send(
            "update_memory", target=text, title="约定补记", content="还有一次复核"
        )
        current = self.card(child)
        assert (
            current["state"] == "review"
            and "source" in current["gaps"]
            and not current["content"]
        )
        assert current["history"] == history and current["progress"]["done"] == 2
        assert child in self.card(parent)["children"]
        proof = self.note("全卷收据")
        self.advance(child, state="done", done=7, evidence=[proof], want="plan_source")
        for task in (parent, latter):
            self.advance(task, state="done", evidence=[proof], want="plan_dependency")
        assert (
            self.send("forget", operation="cancel", target=child, reason="终止旧约定")[
                "status"
            ]
            == "saved"
        )
        self.advance(parent, state="done", evidence=[proof])
        assert (
            self.card(parent)["state"] == "done"
            and self.card(child)["state"] == "cancelled"
        )

    def inspection(self):
        """功能名：D2。适用条件：旧日历的独立读数。
        子功能：三类来源，优先级、换版、两步替换、偏差、重验。不适用条件：不把批准当实测。
        """
        now = datetime.now(UTC)
        base = (
            ("proofread", "library", "goal", "核对字数", "stated"),
            ("observed", "diary", "event", "实点页数", "observed"),
            ("method", "library", "method", "点页规则", "stated"),
        )
        rows = tuple(
            Change("add", note=Note(i, p, k, t, t, "点页", now, i, origin=o))
            for i, p, k, t, o in base
        )
        owner = self.owner
        owner.engine.submit(
            rows, expected=owner.store.read().head, token="pages", known=now
        )
        task = "proofread"
        spec = dict(fact="observed", rule="method", value=32, unit="页")
        native(
            owner,
            "save_plan",
            target=task,
            token="arrange",
            previous=None,
            settings=dict(day="2032-06-15", owner="校对", check=spec),
        )
        receipt = self.note("清样初稿")

        def record(token, pages, previous=None):
            """功能名：登记签收页数。适用条件：合成日历。
            子功能：沿用原生实测入口。不适用条件：不调用 AI 作为验收人。
            """
            return native(
                owner,
                "assess_plan",
                target=task,
                token=token,
                previous=previous,
                version=self.card(task)["schedule_version"],
                result=dict(reviewer="核验", source=token, value=pages, unit="页"),
            )["ids"][0]

        self.advance(task, state="done", deliverables=[receipt], want="plan_assessment")
        checked = record("countFirst", 32)
        self.advance(task, urgent=True)
        assert self.card(task)["review_id"] == checked
        self.advance(task, state="done", deliverables=[receipt])
        assert self.card(task)["state"] == "done"
        replacement = self.send(
            "update_memory", target=receipt, title="校样新版", content="增补插图"
        )["id"]
        assert self.card(task)["state"] == "review"
        self.advance(
            task, state="done", deliverables=[replacement], want="plan_assessment"
        )
        self.advance(task, deliverables=[replacement])
        self.advance(task, state="done", want="plan_assessment")
        bad = record("shortPages", 31, checked)
        self.advance(task, state="done", want="plan_assessment")
        fresh = record("completePages", 32, bad)
        self.advance(task, state="done")
        final = self.card(task)
        assert final["state"] == "done" and final["review_id"] == fresh

    def other_chat(self):
        """功能名：D3。适用条件：提交后另一个窗口添加私有工作。
        子功能：旧审批卡失效，两边判定一致，不泄露子任务。不适用条件：不模拟并行压力。
        """
        a = self.task("发行决定")
        b = self.task("复核决定")
        receipt = self.note("发行回单")
        self.owner.switch("ask", 1)
        proposals = [
            self.advance(a, state="done", evidence=[receipt]),
            self.send("forget", target=b, operation="cancel", reason="停止复核"),
        ]
        seen = {r["id"]: r["stamp"] for r in self.owner.pending("")["pending"]}
        for ident in (a, b):
            child = dict(chat="b", area="session", part="plan", title="私有核对" + ident[-5:],
                         plan=dict(parent=ident))
            self.send("remember", **child, want="collaboration")
            request = self.send("remember", **child, cross=True, reason="由校对人补上这份决定的内部复核")
            approve(self.owner, request)
        for ident, entry in zip((a, b), proposals):
            row = dict(id=entry["id"], stamp=seen[entry["id"]])
            answer = self.owner.batch([row], True)[0]
            assert (
                answer["status"] == "blocked" and answer["reason"] == "plan_dependency"
            ), answer
            assert (
                self.card(ident)["state"]
                == self.card(ident, chat="b")["state"]
                == "todo"
            )
        visible = self.read(kind="plans", cross=True)
        assert len(visible["items"]) == 2 and "私有核对" not in str(visible)
        assert len(self.read(chat="b", kind="plans")["items"]) == 4
        assert len(self.owner.local("agenda", {})["items"]) == 4

    def circular(self):
        """功能名：D4。适用条件：摘要与实际完成证据有不同来源。
        子功能：多次提炼、材料类型、前置条件和独立凭证。不适用条件：不判断自然语言是否真实。
        """
        task = self.task("商议校次")
        next_task = self.task("终校印刷", depends=[task])
        memo = self.lesson("简要安排", task)
        nested = self.lesson("再次归纳", memo)
        for item in (task, memo, nested):
            for field in ("evidence", "deliverables", "tests"):
                self.advance(
                    task, state="done", want="plan_evidence", **{field: [item]}
                )
        receipt = self.note("已核准印刷清单")
        self.advance(
            next_task, state="done", evidence=[receipt], want="plan_dependency"
        )
        independent = self.lesson("独立校读", receipt)
        self.advance(task, state="done", evidence=[independent])
        self.advance(next_task, state="done", evidence=[receipt])
        assert self.card(next_task)["state"] == "done"

    def archive(self):
        """功能名：D5。适用条件：新资料用于多级提炼与任务。
        子功能：归档、恢复和撤回的当前与历史效力。不适用条件：显式查归档也不能使旧结论重新有效。
        """
        raw = self.write("签收存根", "一张回执", matter="外勤")
        source = raw["id"]
        one = self.lesson("签收小结", source)
        two = self.lesson("交付小结", one)
        task = self.task("交付清单")
        self.advance(task, state="done", evidence=[two])
        assert self.card(task)["state"] == "done"
        self.revise("archive", raw["matter_id"])
        assert self.one(query="签收存根", include_archived=True)["archived"]
        for item in (one, two):
            assert not self.read(kind="records", target=item, include_archived=True)[
                "items"
            ]
            self.lesson("临时小结", item, want="stale_basis")
        assert two not in {
            r["id"] for r in self.read(query="交付小结", cross=True)["items"]
        }
        assert (
            self.card(task)["state"] == "review"
            and self.card(task)["history"][-1]["state"] == "done"
        )
        self.advance(
            self.task("另一清单"), state="done", evidence=[two], want="plan_evidence"
        )
        self.revise("restore", raw["matter_id"])
        assert self.card(task)["state"] == "done"
        assert two in {
            r["id"] for r in self.read(query="交付小结", cross=True)["items"]
        }
        self.send("forget", target=source)
        assert self.card(task)["state"] == "review"
        assert not self.read(kind="records", target=two)["items"]

    def sources(self):
        """功能名：D6。适用条件：同一原件的多个用途。
        子功能：拆分、再次提炼及两次独立活动和明确建卡对照。不适用条件：不从文字猜交往次数。
        """
        raw = self.note("第一次试读")
        parts = [
            dict(part="diary", title=t, content=t + "的记录")
            for t in ("讨论书目", "商议封面")
        ]
        halves = self.revise("split_record", raw, pieces=parts)["outputs"]
        reports = [self.lesson("校次" + str(i), k) for i, k in enumerate(halves)]
        for pair in (halves, reports):
            self.send(
                "remember",
                part="person",
                name="试读人",
                occasion="long_term",
                basis=pair,
                want="person_basis",
            )
            self.lesson("两次交流", *pair, want="duplicate_source")
        assert not self.read(kind="people")["items"]
        other = self.note("第二次试读")
        for options in ({}, dict(basis=[reports[0], other], occasion="long_term")):
            assert (
                self.send("remember", part="person", name="试读人", **options)["status"]
                == "saved"
            )
        assert len(self.read(kind="people")["items"]) == 2

    def people(self):
        """功能名：D7、B11。适用条件：同名误合并后发现原件有误。
        子功能：按人去重、限一条提示、核实更正后按原号撤销。不适用条件：不自动采纳失效依据。
        """
        cards = [
            self.send("remember", part="person", name="陈禾", caption=caption)[
                "person_id"
            ]
            for caption in ("校对", "装帧")
        ]
        wrong = self.note("名牌对照")
        for person, label in zip(cards, ("返稿", "选纸")):
            self.send(
                "remember",
                part="person_info",
                person=person,
                topic=label,
                origin="user",
                basis=[self.note(label)],
                commitment=True,
            )
        self.send(
            "remember",
            part="person_info",
            person=cards[0],
            topic="同名核对",
            origin="user",
            basis=[wrong],
        )
        args = dict(kind="people", query="陈禾", limit=1)
        listed = self.read(**args)
        assert listed["ambiguous"] and listed["truncated"] and len(listed["items"]) == 1
        case = self.revise("merge_people", cards[0], into=cards[1], basis=[wrong])[
            "change_id"
        ]
        united = self.read(**args)
        assert not united.get("ambiguous") and not united["truncated"]
        correct = self.revise(
            "correct", wrong, title="名牌更正", content="两位同名同事"
        )
        self.revise("undo_people", case, basis=[correct["edition"]])
        assert self.read(**args)["ambiguous"]
        for person, label in zip(cards, ("返稿", "选纸")):
            row = self.one(kind="people", target=person)
            assert row["id"] == person and len(row["members"]) == 1
            assert [x["topic"] for x in row["entries"]] == [label], row

    def history(self):
        """功能名：D8、B09、B12。适用条件：先订正原件，再登记两次变化。
        子功能：查原版依据、现行来源、时间和版号，显式检查撤回后的历史限制。不适用条件：不认可旧摘要为新事实。
        """
        entry = self.write(
            "交样地点", "西山路", matter="校读", source_date="2022-10-09"
        )
        key = entry["id"]
        edit = self.revise("correct", key, title="交样地点", content="西山路三号")
        assert self.one(query="西山路三号")["source_date"] == "2022-10-09"
        memo = self.lesson("寄样提示", edit["edition"])
        when = datetime.now(UTC).isoformat()
        past = dict(kind="history", target=memo, at=when, known=when)
        original = self.read(**past)["snapshot"]
        first = self.revise("change", key, content="九柳街十号")
        assert self.read(**past)["snapshot"] == original
        assert not self.read(query="寄样提示")["items"]
        review = self.one(kind="review", target=memo)
        assert review["kind"] == "stale_basis" and "content" not in review["records"][0]
        last = self.revise("change", first["edition"], content="晓月巷六号")
        assert self.read(**past)["snapshot"] == original
        row = self.one(query="晓月巷六号")
        assert "source_date" not in row and row["record_id"] == key
        assert row["id"] == row["edition"] == last["edition"]
        assert self.one(kind="records", target=key)["edition"] == row["edition"]
        self.send("forget", target=key, want="stale_target")
        self.revise("archive", entry["matter_id"])
        self.send("recall", **past, want="stale_basis")
        self.revise("restore", entry["matter_id"])
        assert self.read(**past)["snapshot"] == original
        self.send("forget", target=row["edition"])
        self.send("recall", **past, want="stale_basis")

    def placement(self):
        """功能名：B01、B04。适用条件：栏目变动和同名不同事项。
        子功能：现名、旧名、别名、撤销、越界归并和同事项正确归并。不适用条件：不从原事件名决定归属。
        """
        a = self.write("初次记录", "潮汐表", matter="地理组")
        b = self.write("再次记录", "潮汐表", matter="地理组")
        new = self.send(
            "remember", part="matter", name="报刊社", aliases=["窗台编辑部"]
        )["matter_id"]
        move = self.revise("move", b["id"], matter=new)
        assert self.one(query="地理组")["record_id"] == a["id"]
        for term in ("报刊社", "窗台编辑部"):
            assert self.one(query=term)["record_id"] == b["id"]
        args = dict(target=a["id"], title="合并记录", content="潮汐表", merge=[b["id"]])
        self.send("update_memory", **args, want="duplicate_basis")
        self.send("update_memory", target=new, operation="rename", name="夕阳社")
        assert self.one(query="夕阳社")["matter_name"] == "夕阳社"
        assert self.one(query="报刊社")["matter"] == new
        self.send("update_memory", target=new, operation="rename", name="报刊社")
        self.revise("aliases", new, aliases=["窗台编辑部"])
        self.revise("undo", move["arrangement_id"])
        assert not self.read(query="报刊社")["items"]
        assert len(self.read(query="地理组")["items"]) == 2
        twin = self.send("remember", part="matter", name="地理组", separate=True)[
            "matter_id"
        ]
        c = self.write("同名下的稿件", "潮汐表", matter=twin)
        self.send(
            "update_memory", **dict(args, merge=[c["id"]]), want="duplicate_basis"
        )
        assert self.send("update_memory", **args)["status"] == "saved"
        assert self.one(kind="records", target=c["id"])["matter"] == twin

    def endings(self):
        """功能名：B03。适用条件：已过期或改过分类的成员。
        子功能：实做整项归档、恢复、合并，不让旧版重新出现。不适用条件：不放行不明依赖。
        """
        for index, op in enumerate(("expire", "reclassify", "undo_correction")):
            name = "栏位" + str(index)
            raw = self.write("旧稿" + str(index), "昨天的安排", matter=name)
            kept = self.note("保留" + str(index), matter=name)
            if op == "expire":
                self.revise("expire", raw["id"])
            else:
                result = self.revise("reclassify", raw["id"], part="library")
                if op == "undo_correction":
                    self.revise(op, result["correction_id"])
            original = self.read(kind="records", matter=name)["items"]
            expected = {(i["id"], i["part"]) for i in original}
            assert (kept, "diary") in expected and len(expected) == (
                1 if op == "expire" else 2
            )
            self.revise("archive", raw["matter_id"])
            assert not self.read(kind="records", matter=raw["matter_id"])["items"]
            self.revise("restore", raw["matter_id"])
            new = self.send("remember", part="matter", name="汇编" + str(index))[
                "matter_id"
            ]
            self.revise("merge_matter", raw["matter_id"], into=new)
            final = self.read(kind="records", matter=new)["items"]
            assert {(i["id"], i["part"]) for i in final} == expected

    def dates(self):
        """功能名：B02、B05、B06。适用条件：拆分出带相对日期和下一步的任务。
        子功能：预览、待批、清空与重填、改名、暂停、取消和联想。不适用条件：不等待真实午夜。
        """
        source = self.note("读书会安排", matter="校读")
        self.owner.switch("ask", 1)
        parts = [
            dict(
                part="plan",
                title="海棠校务",
                content="周末核对页码",
                plan=dict(day="tomorrow", next="核对目录"),
            ),
            dict(part="diary", title="同日讨论", content="拟定下一节"),
        ]
        resp = self.revise("split_record", source, pieces=parts, want="pending")
        card = next(
            row for row in self.owner.pending("")["pending"] if row["id"] == resp["id"]
        )
        day = card["data"]["pieces"][0]["plan"]["day"]
        assert len(day) == 10 and day in str(card["preview"])
        task = approve(self.owner, resp)["outputs"][0]
        self.owner.switch("full", 2)
        self.advance(task, urgent=True)
        assert self.card(task)["next"] == "核对目录"
        self.advance(task, next=None)
        self.advance(task, state="active")
        cleared = self.card(task)
        assert cleared["next"] is None and cleared["day"] == day
        self.advance(task, next="复查页码")
        assert self.card(task)["next"] == "复查页码"
        self.send(
            "update_memory",
            operation="rename",
            target=task,
            name="紫荆编校",
            reason="约定新名称",
        )
        status = self.send("memory_status")
        assert "紫荆编校" in str(status["recent"]) and "紫荆编校" in str(
            status["attention"]
        )
        self.advance(task, state="paused")
        assert self.one(query="紫荆编校")["state"] == "paused"
        self.send("forget", operation="cancel", target=task, reason="本期取消")
        old = self.one(query="海棠校务")
        assert old["title"] == "紫荆编校" and old["original_title"] == "海棠校务"
        assert old["state"] == "cancelled" and self.card(task)["state"] == "cancelled"
        listing = self.one(kind="records", target=task)
        assert listing["title"] == "紫荆编校" and listing["state"] == "cancelled"
        assert listing["original_title"] == old["original_title"]
        self.write(
            "读书会雨天约定", "集合地点改到一楼大厅，签到桌编号为松枝。", area="common"
        )
        positive = self.read(
            kind="associate", cue="明天读书会碰上下雨，大家在哪里集合？"
        )
        assert "松枝" in str(positive), positive
        quiet = self.read(kind="associate", cue="紫荆编校的周末页码怎么核对？")
        assert quiet == {} or quiet.get("status") == "silent" and not quiet["items"], (
            quiet
        )

    def filters(self):
        """功能名：B07、B12。适用条件：同一段正文跨事项、跨聊天出现。
        子功能：在限额前筛选，核对父子、作者、当前和跨工作、归档及错误参数。不适用条件：不扩大私有读权。
        """
        parent = self.send("remember", part="matter", name="印刷")["matter_id"]
        sub = self.send("remember", part="matter", name="打样", parent=parent)[
            "matter_id"
        ]
        item = self.write("一号", "铜板雕花", matter=sub)
        author = self.send("memory_status")["chat_code"]
        for i in range(3):
            self.write("另册" + str(i), "铜板雕花", matter="出版")
        self.write("个人稿", "铜板雕花", matter="附记", area="session")
        self.send("remember", title="他人稿", content="铜板雕花", matter="出版", chat="b", want="collaboration")
        self.write("他人稿", "铜板雕花", matter="出版", chat="b", cross=True, reason="把另一份试印稿归到出版事项")
        q = dict(query="铜板雕花", limit=1)
        for opt in ({}, dict(kind="records")):
            direct = self.one(**q, **opt, matter="打样")
            assert direct["record_id"] == item["id"]
            assert (
                self.one(**q, **opt, matter=parent, descendants=True)["record_id"]
                == item["id"]
            )
            assert (
                self.one(**q, **opt, author=author, matter=sub)["record_id"]
                == item["id"]
            )
            assert not self.read(**q, **opt, matter=parent)["items"]
            small = self.read(**q, **opt, matter=sub, budget=256)
            assert len(canonical(small).encode()) <= 256
            assert small["truncated"] or small["items"]
            assert not self.read(**q, **opt, matter="打样", chat="b", cross=False)[
                "items"
            ]
            other = self.read(**q, **opt, chat="b", cross=True)
            assert other["scope"] == "cross" and "个人稿" not in str(other)
        assert self.read(**q, chat="b", matter=sub)["scope"] == "current"
        assert self.read(**q, chat="b", kind="records", matter=sub)["scope"] == "cross"
        self.read(**q, kind="records", channel="raw", want="arguments")
        self.read(**q, kind="records", descendants=True, want="arguments")
        self.read(**q, kind="matters", matter=sub, want="arguments")
        self.revise("archive", parent)
        assert not self.read(**q, matter=sub)["items"]
        assert self.one(**q, matter=parent, descendants=True, include_archived=True)[
            "archived"
        ]

    def growth(self):
        """功能名：B08。适用条件：隔离人格的治理请求。
        子功能：同号异文、原聊天查询、拒绝和接受后重发。不适用条件：不替真实持有人审核。
        """
        confirmed(self.owner)
        key = self.note("测试用语", request_id="saved")
        request = dict(
            kind="persona",
            content="整理校样时先列出所据材料。",
            basis=[key],
            reason="便于查找",
            impact="先列材料再写页码",
            request_id="term",
        )
        first = self.send("reflect", **request)
        assert first["status"] == "pending" and first["requires_human"]
        for lookup in [dict(receipt=first["id"]), dict(request_id="term")]:
            row = self.send("memory_status", **lookup, include_draft=True)["receipt"]
            assert (
                row["status"] == "pending"
                and request["content"] not in str(row)
                and not row["can_cancel"]
            )
            assert (
                self.send("memory_status", chat="b", **lookup)["receipt"]["status"]
                == "unknown"
            )
        assert self.send("reflect", **request)["id"] == first["id"]
        self.send(
            "reflect", **dict(request, content="先列页码。"), want="request_conflict"
        )
        self.send(
            "reflect", **dict(request, request_id="saved"), want="request_conflict"
        )
        self.send(
            "remember",
            title="另一操作",
            content="不能混用请求号",
            request_id="term",
            want="request_conflict",
        )
        (proposal,) = self.owner.local("profile", {})["proposals"]
        self.owner.local(
            "profile_decline", dict(target=first["id"], version=proposal["version"])
        )
        assert self.send("reflect", **request)["status"] == "declined"
        self.owner.switch("ask", 1)
        next_request = dict(
            request, request_id="more", content="核对纸质校样时，先列卷次。"
        )
        saved = self.send("reflect", **next_request)
        assert saved["status"] == "pending"
        confirmed(self.owner, "growth", target=saved["id"])
        assert self.send("reflect", **next_request)["status"] == "accepted"
        assert (
            self.send("memory_status", request_id="more")["receipt"]["status"]
            == "accepted"
        )

    def sharing(self):
        """功能名：B10。适用条件：持有人从当前合成库分享给新建空库。
        子功能：区分提炼、已取消任务，核实无原件指针、无新任务和无共享证明。不适用条件：不允许助手直接转移资料。
        """
        store = self.owner.store
        group = Directory(store, Persona)
        fields = dict(name="另一编辑", prompt="我是另一位校样编辑。")
        offer = group.request(store, dict(action="create_preview", **fields))
        dest = group.request(
            store, dict(action="create", confirmed=True, stamp=offer["stamp"], **fields)
        )["open"]
        raw = self.note("未选择的签名")
        memo = self.lesson("装帧心得", raw)
        goal = self.task("琥珀页码")
        self.send("forget", target=goal, operation="cancel", reason="停止装订")
        args = dict(target=dest, ids=[memo, goal])
        prompt = group.request(store, dict(action="share_preview", **args))
        assert [r["part"] for r in prompt["items"]] == ["derived", "plan"]
        assert "原任务已取消" in str(prompt["items"])
        group.request(
            store, dict(action="share", confirmed=True, stamp=prompt["stamp"], **args)
        )
        target = group.get(dest)
        return target.path.parent, [store.scope.owner, raw, memo, goal, "未选择的签名"]

    def status(self):
        """功能名：B13。适用条件：多次状态查询之间改变日程。
        子功能：核实最新标题和取消标记，不使用上次结果。不适用条件：不承诺大库耗时。
        """
        task = self.task("前次议程", day="today")
        assert "前次议程" in str(self.send("memory_status")["recent"])
        self.send(
            "update_memory",
            operation="rename",
            target=task,
            name="本次议程",
            reason="调整",
        )
        before = self.send("memory_status")
        assert "本次议程" in str(before["recent"]) and "前次议程" not in str(
            before["attention"]
        )
        self.send("forget", target=task, operation="cancel", reason="本期停办")
        assert "本次议程" not in str(self.send("memory_status")["recent"])


def received(owner, call, hidden):
    """功能名：核验接收人格。适用条件：已在空库收到两条合成副本。
    子功能：核对分享说明、待核实、无回链和无待办。不适用条件：不从原件编号反查源库。
    """
    c = Checks(owner, call)
    copies = {}
    for phrase, kind in (("装帧心得", "derived"), ("琥珀页码", "plan")):
        result = c.read(query=phrase)
        (row,) = result["items"]
        assert (
            row["shared_from"] == kind
            and not row["basis"]
            and row["use"] == "incomplete"
        )
        copies[kind] = row["id"]
        assert row["origin"] == "retold" and row["channel"] == "derived"
        assert not any(key in str(result) for key in hidden)
        if kind == "plan":
            assert row["state"] == row["shared_state"] == "cancelled"
    assert not c.read(kind="plans")["items"]
    quiet = c.read(kind="associate", cue="琥珀页码怎么处理？")
    assert quiet == {} or quiet.get("status") == "silent" and not quiet["items"], quiet
    task = c.task("接收方检查")
    for kind, name in (("derived", "平装参考"), ("plan", "过往页数")):
        key = copies[kind]
        c.advance(task, state="done", evidence=[key], want="plan_evidence")
        if kind == "derived":
            result = c.send(
                "update_memory",
                target=key,
                title=name,
                content="本地补充",
                reason="补充说明",
            )
            assert result["status"] == "saved", result
        else:
            c.revise("correct", key, title=name, content="校读备忘")
        edited = c.one(query=name, channel="derived")
        assert edited["shared_from"] == kind and edited["use"] == "incomplete"
        assert not c.read(query=name, channel="raw")["items"]
        c.advance(
            task, state="done", evidence=[edited["edition"]], want="plan_evidence"
        )
    return c.calls


CASES = {
    "obligations": "D1",
    "inspection": "D2",
    "other_chat": "D3",
    "circular": "D4",
    "archive": "D5",
    "sources": "D6",
    "people": "D7 B11",
    "history": "D8 B09 B12",
    "placement": "B01 B04",
    "endings": "B03",
    "dates": "B02 B05 B06",
    "filters": "B07 B12",
    "growth": "B08",
    "sharing": "B10",
    "status": "B13",
}
