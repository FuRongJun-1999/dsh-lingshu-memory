"""1.1.2 逐阶段回归。真实 MCP 客户端，固定协议，不进行模型推理。"""

from argparse import ArgumentParser
from pathlib import Path
import os
from tempfile import TemporaryDirectory

from playwright.sync_api import expect

from lingshu.persona import Persona
from lingshu.adapters.instance import open_instance
from scripts.v4_feedback import tools
from scripts.v4_s_views import screen


def t1(owner, send):
    """功能名：核对联系人统一入口。适用条件：空白实例。子功能：比较五张卡及私有原件。不适用条件：不读取日常资料。"""
    people = []
    for name in ["沈青", "周扬", "李明", "王华", "林风"]:
        result = send("remember", part="person", name=name, caption="布展人员")
        assert result["status"] == "saved", result
        people.append(result["person_id"])
    assert {r["id"] for r in send("recall", kind="people")["items"]} == set(people)
    with screen(owner) as page:
        expect(page.locator("#rail [data-id=people]")).to_have_count(0)
        cell = page.locator("#rail [data-id=contacts]")
        expect(cell.locator("span")).to_have_text("5")
        cell.click()
        expect(page.locator("[data-pc-list] [data-pc-person]")).to_have_count(5)
        page.get_by_role("button", name="原始记录", exact=True).click()
        expect(page.locator("#main")).to_contain_text("0 条记录")
        page.get_by_role("button", name="联系人名录", exact=True).click()
        expect(page.locator("[data-pc-list] [data-pc-person]")).to_have_count(5)
    src = send("remember", title="古籍印刷", content="线装旧书的补页", matter="古籍")
    row = send(
        "remember",
        part="person_info",
        person=people[0],
        topic="职业",
        origin="user",
        basis=[src["id"]],
    )
    assert row["status"] == "saved", row
    detail = send("recall", kind="people", target=people[0])["items"][0]
    assert detail["entries"][0]["sources"][0]["id"] == src["id"]
    private = send("remember", title="私有练习", content="临时绘本", area="session")[
        "id"
    ]
    assert (
        send(
            "remember",
            part="person_info",
            person=people[0],
            topic="私有练习",
            origin="user",
            basis=[private],
        )["status"]
        == "rejected"
    )
    assert "私有练习" not in str(
        send("recall", kind="people", target=people[0], chat="b", cross=True)
    )
    print(
        "PASS T1 one entry; 5 cards 0 notes; exact IDs & source; private basis rejected"
    )


def t2(owner, send):
    """功能名：区分姓名和人物。适用条件：只保存普通原话。子功能：检查阈值、明确指向、同名和私有反例。不适用条件：不测模型。"""

    def add(body, **params):
        """功能名：记录合成原话。适用条件：测试已启用写入。子功能：检查保存状态。不适用条件：不代批。"""
        r = send("remember", title="来访", content=body, **params)
        assert r["status"] == "saved", r
        return r["id"]

    def who(q="", **extra):
        """功能名：按当前聊天查人。适用条件：已有实例。子功能：检查查询结构。不适用条件：不视作正式证据。"""
        r = send("recall", kind="people", query=q, **extra)
        assert "items" in r, r
        return r["items"]

    add("昨天和林舟吃饭。")
    assert not who("林舟")
    add("昨天和林舟吃饭。")
    assert not who("林舟")
    add("上次那位林舟今天去开会。")
    assert len(who("林舟")) == 1
    assert not send("recall", kind="people", query="林舟").get("clues")
    add("张伟是我的大学同学，他喜欢摄影。")
    (a,) = who("张伟")
    add("老张就是我的大学同学张伟。")
    assert who("老张")[0]["id"] == a["id"]
    add("我的同事张伟在北京工作。")
    assert len(who("张伟")) == 2
    add("张伟在深圳工作。")
    two = who("张伟")
    assert [s["count"] for s in two] == [2, 1], two
    add("我妈妈今天去医院复查，她恢复得不错。")
    add("王医生答应周五复诊。")
    add("请记住小雨，她喜欢打球。")
    for term in ("妈妈", "王医生", "小雨"):
        assert len(who(term)) == 1
    add("陈明和赵红谈了合作，他明天要去北京。")
    add("举例，李明和赵红是朋友。")
    add("我认为李明和赵红可能是朋友。")
    assert not who("赵红")
    add("我的好朋友沈青在杭州工作。", area="session")
    assert who("沈青")
    assert not who("沈青", chat="b", cross=True)
    assert not any("沈青" in str(x) for x in who(chat="b", cross=True))
    add("之前的老张再次担任工程师。")
    assert who("老张")[0]["count"] == 3
    add("我妈说王老师给小雨介绍了一份工作。")
    assert any(
        x["name"] == "王老师"
        for x in send("recall", kind="people", query="王老师")["clues"]
    )
    assert any("他" in x["name"] for x in send("recall", kind="people")["clues"])
    print(
        "PASS T2 duplicate, explicit continuity, exact alias, 2 namesakes, private scope, ambiguous pronoun"
    )


def t3(owner, send):
    """功能名：核对经历、时间和关系。适用条件：合成多人事项。子功能：逐份取回核对分工、方向和结束状态。不适用条件：不评价模型。"""

    def add(body, title="展览"):
        """功能名：写入事件样本。适用条件：同一合成事项。子功能：核对成功。不适用条件：不模拟正式资料。"""
        out = send("remember", title=title, content=body, matter="星河")
        assert out["status"] == "saved", out
        return out["id"]

    def entries(name, kind):
        """功能名：取指定类型的条目。适用条件：样本唯一姓名。子功能：查回原件核对编号。不适用条件：不按同名写入。"""
        (card,) = send("recall", kind="people", query=name)["items"]
        (got,) = send("recall", kind="people", target=card["id"])["items"]
        return [r for r in got["entries"] if r["kind"] == kind]

    add("苏晴是我的好朋友，她毕业于南方大学，她喜欢摄影，她擅长素描。")
    topics = {i["topic"] for i in entries("苏晴", "person_info")}
    assert {"教育背景", "兴趣与习惯", "能力与特长"} <= topics, topics
    add("周扬是我的大学同学。2014年周扬在北京工作，2025年周扬调到上海工作。")
    moves = entries("周扬", "person_info")
    assert {r["place"] for r in moves} == {"上海", "北京"}, moves
    assert next(r for r in moves if r["place"] == "北京")["historical"]
    mid = add(
        "请记住张伟、李明和王华。2026年12月20日，张伟、李明和王华在上海讨论开发方案，张伟负责后端，李明负责前端，王华负责测试。"
    )
    codes = set()
    for name, role in zip(["张伟", "李明", "王华"], ["后端", "前端", "测试"]):
        one = next(r for r in entries(name, "experience") if r["when"] == "2026-12-20")
        assert (
            one["place"] == "上海"
            and one["role"] == "负责" + role
            and one["edition"] == mid
        ), one
        codes.add(one["event_id"])
    assert len(codes) == 1
    add("请记住陈海，他答应周五完成设计。", "布展计划")
    add("上次那位陈海把原定的设计延期到下周一。", "布展计划")
    add("上次那位陈海最终完成了设计。", "布展计划")
    event = entries("陈海", "experience")
    assert len({row["series"] for row in event}) == 1 and {
        row["state"] for row in event
    } == {"已约定", "已延期", "已完成"}, event
    add("灵枢认为上次那位陈海比较谨慎。")
    add("我认为上次那位陈海很可靠。")
    add("上次那位陈海说自己擅长设计。")
    assert {"self_report", "user", "inference"} <= {
        r["origin"] for r in entries("陈海", "person_info")
    }
    add("秦风是叶宁的爸爸。")
    (family,) = entries("叶宁", "relation")
    assert (
        family["label"] == "爸爸"
        and family["reverse"] == "子女"
        and not family["symmetric"]
    )
    add("许青是林岚的老师。")
    assert entries("林岚", "relation")[0]["reverse"] == "学生"
    add("请记住赵红和沈青，赵红和沈青共同完成展览。")
    add("之前的赵红和上次的沈青是朋友。")
    add("之前的赵红和上次的沈青结束了合作。")
    links = entries("赵红", "relation")
    assert {r["label"]: bool(r["ended"]) for r in links} == {
        "协作": True,
        "朋友": False,
    }, links
    add("请记住陈明和郑华，我认为陈明和郑华是好朋友。")
    assert not entries("陈明", "relation")
    print(
        "PASS T3 named sources, 3 roles / event, 3 stages, 3 perspectives, dated places, parent, teacher, collaboration ended, subjective excluded"
    )


STAGES = {"t1": t1, "t2": t2, "t3": t3}


def main():
    """功能名：真实双端逐组验收。适用条件：隔离服务及屏蔽 GPU。
    子功能：每组独立临时工作台，逐个宿主检查，不发推理请求。不适用条件：不连接日常实例。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请启用断言并禁用 GPU")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    p.add_argument("--node", type=Path)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--stage", nargs="+", choices=STAGES)
    args = p.parse_args()
    print("DSH" if args.dsh else "Codex", "bundle" if args.bundle else "source")
    for stage in args.stage or STAGES:
        with TemporaryDirectory(prefix="ls-tqa-") as directory:
            root = Path(directory) / "instance"
            owner = Persona(open_instance(root, create=True))
            with tools(args, root, association=True) as send:
                status = send("memory_status")
                assert status["mode"] == "ask"
                assert send("identity", chat="b")["chat_code"] != status["chat_code"]
                owner.switch("full", 0)
                STAGES[stage](owner, send)


if __name__ == "__main__":
    main()
