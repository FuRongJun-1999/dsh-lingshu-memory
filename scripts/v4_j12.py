"""J12 场次。用同一批合成例子按两种写入顺序逐一比对原件。"""

TITLE = "航模赛"
Q = "柳台第二场航模赛"
NUMBERS = "一二三四五六七八九"


def samples():
    """功能名：重建 1.1.3 的场次样本。适用条件：两个助手的隔离资料。
    子功能：九个序数四种方向、十五个反例和原文对照。不适用条件：不代表自由问答准确率。
    """
    for index, word in enumerate(NUMBERS, 1):
        other = 3 if index != 3 else 2
        for alphabet, ask in ((NUMBERS, str(index)), ("123456789", word), ("１２３４５６７８９", word),
                              (NUMBERS, chr(0xff10 + index))):
            yield (("比赛通知", f"柳台第{alphabet[other - 1]}场航模赛，北门见"),
                   ("比赛通知", f"柳台第{alphabet[index - 1]}场航模赛，南门见"), f"柳台第{ask}场航模赛", 1)
    first, second = "柳台第3场航模赛", "柳台第2场航模赛"
    west = second + "，入口在西侧"
    for a, b, q, expected in (
        (first, west, Q + "以外的场次", 0), (first, west, "别查" + Q + "，我只想看其他场次", 0),
        (first, second + "，已撤销", Q, 0), (first, second + "，已取消", Q, 0),
        ("溪城第3场航模赛", "溪城第2场航模赛，入口在西侧", Q, 0),
        ("柳台第3场木工坊", "柳台第2场木工坊，入口在西侧", Q, 0),
        (first, west, Q + "和第三场", 0), (first, west, "柳台第二场到第四场航模赛", 0),
        (first, west, "柳台第二场与第三场航模赛", 0), (first, second, second, 1),
        (first, west, "柳台航模赛", 0), (first, west, "柳台航模赛", 0),
    ):
        yield (TITLE, a), (TITLE, b), q, expected
    yield ("女子单打", "柳台第3场，北门见。"), ("男子单打", "柳台第2场，南门见。"), "柳台第二场女单", 0
    yield (("校园篮球赛", "柳台第3场，北门见。需按顺序签到后入场，凭证自带，未成年人有家长陪同。"),
           ("校园排球赛", "柳台第2场，南门见。"), "柳台第二场篮球", 0)
    yield (Q, "柳台第3场，北门见。"), ("校园航模赛", "柳台第2场，南门见。"), Q, 0


def compare(c, order, seq, docs, query):
    """功能名：核对返回范围及上限。适用条件：同一事项内的两份或三份原件。
    子功能：记录每个原件编号，核对正反写、首条和前三条。不适用条件：不以模型回答代替回执。
    """
    matter = c.send("remember", part="matter", name=f"活动核对{order}-{seq}")["matter_id"]
    ids = {}
    for index in (reversed(range(len(docs))) if order else range(len(docs))):
        title, body = docs[index]
        ids[c.write(title, body, part="library", matter=matter)["id"]] = index
    data = dict(matter=matter, query=query, cross=True)
    top = c.one(**data, limit=1)
    rows = c.read(**data, limit=3)["items"]
    assert {r["id"] for r in rows} == ids.keys() and len(rows) == len(ids)
    assert top["id"] == rows[0]["id"], (seq, query, top["title"], rows[0]["title"])
    for row in [top, *rows]:
        assert (row["title"], row["content"]) == docs[ids[row["id"]]]
        if "session" in row:
            assert row["session"]["source"] == row["id"]
    return [ids[r["id"]] for r in rows], rows


def matrix(c):
    """功能名：两端重放固定样本。适用条件：逐项创建隔离测试事项。
    子功能：每项另以相反顺序重建，检查正确场次和十五组原有对照。不适用条件：不做性能比较。
    """
    for order in range(2):
        for i, (a, b, q, expected) in enumerate(samples()):
            ranks, rows = compare(c, order, i, (a, b), q)
            assert ranks[0] == expected, (order, i, q, ranks, expected)
            if i < 36:
                assert all(r["match"] == "related" for r in rows)
                assert rows[0]["session"]["current"] and rows[1]["reference_only"]
        assert i == 50
        print("36/36 positive, 15/15 controls, 1+3, reverse", order, flush=True)


def ordering(c):
    """功能名：同场次多份原件与写法。适用条件：跨写法的关联检索。
    子功能：查询上限一和三，原分差、错误活动、邻场和异地。不适用条件：不把近义名称视为已确认。
    """
    for order in range(2):
        for n, (a, b) in enumerate((("２", "2"), ("二", "两"), ("2", "两"), ("两", "二"), ("两", "２"))):
            target = "柳台第" + a + "场航模赛"
            for kind, detail in enumerate(("", "在哪里集合？")):
                ranks, rows = compare(c, order, f"写法{n}/{kind}", (
                    ("比赛通知", "柳台第3场航模赛"),
                    ("比赛通知", target + "，南门集合"),
                    ("比赛通知", target + "，需要携带证件按顺序登记后入场"),
                ), "柳台第" + b + "场航模赛" + detail)
                assert ranks == [1, 2, 0], (a, b, detail, ranks)
                assert rows[0]["session"]["checks"] == dict(region="一致", activity="一致", ordinal="一致")
        docs = tuple(("活动", v) for v in ("柳台第二场航模比赛", "柳台第三场模型飞机比赛", "青河第二场模型飞机比赛"))
        ranks, rows = compare(c, order, "差异", docs, "柳台第二场模型飞机比赛在哪里集合？")
        for index, row in zip(ranks, rows):
            assert row["reference_only"] and not row["session"]["current"]
            assert row["session"]["checks"][("activity", "ordinal", "region")[index]] == "不符"
    print("same session relevance, both orders, no alias, wrong region or number as answer")


def changes(c):
    """功能名：核对已发生、变化、否定和传闻。适用条件：明确的单一活动。
    子功能：不同原件日期、改期及查询目的，自动提醒和跨会话边界。不适用条件：不以资料日期代替活动日期。
    """
    cue = Q + "在哪里集合？"

    def save(title, body, day, **extra):
        """功能名：存带出处日期的原件。适用条件：临时测试人格。
        子功能：返回真实编号供后续核对。不适用条件：不会写入个人资料。
        """
        return c.write("柳台航模赛" + title, Q + "，" + body, part="library",
                       source_date=f"2026-12-{day}", **extra)["id"]

    def remind():
        """功能名：检查本轮原件提醒。适用条件：不使用模型。
        子功能：只对比联想原件的实际编号。不适用条件：不推断助手会如何回答。
        """
        from scripts.v4_i_contacts import remind as reminders
        return [r["id"] for r in reminders(c, cue)]

    first = save("通知", "南门集合", 20)
    assert remind() == [first]
    called = save("正式变更", "因大雾取消", 23)
    shifted = save("推迟", "推迟到周五", 22)
    assert not remind()
    item = c.one(query=Q + "是否取消？", limit=1)
    assert item["id"] == called and item["session"]["state"] == "已取消"
    assert c.one(query=Q + "为什么取消？", limit=1)["id"] == called
    assert all(r["reference_only"] for r in c.read(query=cue)["items"])
    changed = save("重新排期", "已改期到周日", 24)
    now = c.one(query=cue, limit=1)
    assert now["id"] == changed and now["session"]["time_text"] == "周日"
    current = save("恢复通知", "恢复进行，北门集合", 25)
    assert remind() == [current]
    finished = save("终场通知", "已经结束", 26)
    assert not remind()
    for text, intent in (("回顾" + Q + "的整个过程", "回顾"), ("上次" + Q, "历史")):
        history = c.read(query=text, limit=10)["items"]
        assert {r["id"] for r in history} == {first, called, shifted, changed, current, finished}
        assert all(r["session"]["intent"] == intent and r["reference_only"] for r in history)
    secret = save("私下通知", "已恢复，紫鲸专用收件号", 27, chat="b", area="session")
    for cross in (True, False):
        data = c.read(query=Q + "状态", cross=cross)
        assert secret not in str(data) and "紫鲸" not in str(data)
        assert data["items"][0]["session"]["state"] == "已结束"
    print("status, reason, recap, history, reschedule, late imports, restore and private boundary")


def conditions(c):
    """功能名：分开原件文字与场次判断。适用条件：单句、邻场和非场次对照。
    子功能：状态、否定与传闻；区分数量、地点及无关顺序。不适用条件：不派生新活动。
    """
    cases = [("已" + word, label) for label, words in (
        ("已取消", ("取消", "停办")), ("原时间失效", ("推迟", "延期", "改期")),
        ("已暂停", ("停赛", "中止")), ("已结束", ("终止", "结束")),
    ) for word in words]
    cases += [("并没有取消", "未见变更"), ("并未取消", "未见变更"), ("听说可能取消", "待核对"),
              ("改期到周五", "已改期"), ("已于2001年2月3日举行", "日期已过"), ("已开始", "正常进行"),
              ("照常，木工坊已取消", "正常进行")]
    for i, (tail, state) in enumerate(cases):
        matter = c.send("remember", part="matter", name=f"分句核对{i}")["matter_id"]
        text = "柳台第2场航模赛，" + tail
        rid = c.write("测试通知", text, part="library", matter=matter)["id"]
        item = c.one(query=Q, matter=matter)
        assert item["id"] == rid and item["content"] == text
        assert item["session"]["state"] == state, (text, item["session"])
        assert item["session"]["current"] == (state in ("正常进行", "未见变更", "已改期"))
    matter = c.send("remember", part="matter", name="相邻场次")["matter_id"]
    c.write("连场通知", "柳台第一场比赛取消，柳台第二场比赛正常进行。", part="library", matter=matter)
    assert c.one(query="柳台第二场比赛", matter=matter)["session"]["current"]
    assert not c.one(query="柳台第一场比赛", matter=matter)["session"]["current"]
    controls = ("两场比赛", "第二场地", "2号场地", "第二场馆", "第2轮比赛", "第二次会议", "第2阶段",
                "第二个任务", "2月9号", "第二批反馈", "版本2.1", "编号A1234", "第二场景")
    c.write("编号对照", " ".join(controls), part="library", matter=matter)
    for cue in controls:
        entries = c.read(query=cue, matter=matter)["items"]
        assert entries and not any("session" in row for row in entries), cue
    print("16 statuses, neighbours, 13 non-event controls")


CASES = changes, conditions, ordering, matrix
