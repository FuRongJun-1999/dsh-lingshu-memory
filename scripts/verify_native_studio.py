"""在测试目录生成合成请求和原版预期，Rust 测试逐项重放。"""
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lingshu.studio.session import Session
from lingshu.kernel import Rejected

TIME = "2026-12-24T22:05:00+08:00"


class Scenario:
    """仅引用练习库的测试脚本。"""

    def __init__(self, name):
        """功能名：创建对照会话。适用条件：合成时钟。
        子功能：按原版流程初始化样本。不适用条件：不访问正式库。
        """
        self.name = name
        self.session = Session.practice(clock=lambda: datetime.fromisoformat(TIME))
        self.steps = []

    def send(self, op, *, only=None, **options):
        """功能名：记录请求及预期。适用条件：练习模式。
        子功能：运行前取当前版本，消除随机的配置号。不适用条件：不隐藏业务错误。
        """
        snapshot = self.session.request({"op": "state"})
        cmd = dict(op=op, **options)
        if op != "state":
            cmd["config"] = snapshot["config"]
            if op not in ("configure", "hint", "clock"):
                cmd["expected" if op == "write" else "head"] = snapshot["head"]
        try:
            response = self.session.request(cmd)
        except Rejected as error:
            answer = {"error": str(error)}
            response = None
        else:
            data = response
            if isinstance(data, dict):
                data = {k: v for k, v in data.items() if k != "config" and (only is None or k in only)}
            answer = {"result": data}
        cmd.pop("config", None)
        self.steps.append({"query": cmd, "only": only, **answer})
        return response

    def work(self, action, **options):
        """功能名：运行专项入口。适用条件：持有人操作。
        子功能：保持输入封装。不适用条件：不访问外部服务。
        """
        return self.send("work", input={"action": action, **options})


def baseline():
    """功能名：收集基础验收样本。适用条件：个人工作台。
    子功能：覆盖检索、时间、原文、预算、筛选和交接。不适用条件：不作为应用数据。
    """
    q = Scenario("个人工作台")
    keys = ("head", "records", "day", "skills", "at", "known", "valid_at", "plugins", "scope")
    x = q.send("state", only=keys)
    q.send("state", at="2026-12-23", known="2026-12-23", only=keys)
    for card in x["records"]:
        q.send("detail", id=card["id"])
    for phrase in ("周报", "鲸鱼", "交接", "咖啡", "已读回", "确认", "报平安", "读书会", "方法", "找不到"):
        for mode in ("related", "exact", "broad"):
            q.send("find", phrase=phrase, mode=mode, history=False)
    for filters in ({}, {"include": {"tag": ["工作"]}}, {"exclude": {"part": ["diary"]}}, {"since": "2026-12-24"}):
        q.send("catalog", filters=filters)
        q.send("find", filters=filters, phrase="周报", history=False)
    for count in range(4):
        q.send("bundle", reads=count, bytes=4096, phrase="周报交接", signed=False)
        q.send("reading", items=count, targets=["delivery"], capacity=4096)
    for ids in (["rule"], ["owner", "delivery"], ["readback", "signed"], ["home", "home"]):
        q.send("omit", ids=ids)
    q.send("packet", signed=True, reads=3, bytes=4096, phrase="周报交接",
           capacity=4096, picked=["rule", "signed", "owner"])
    q.send("write", change={"op": "add", "note": {"id": "work", "title": "开支", "body": "报销费用",
           "event": "港口", "part": "diary", "kind": "event", "occurred": TIME, "source": "local"}},
           token="record", auto_file=True, filing={"objects": [{"id": "a", "name": "车票"}], "tags": ["旅途"]})
    q.send("detail", id="work")
    q.send("catalog")
    q.send("find", phrase="费用核算", history=False)
    q.send("configure", enabled=["diary"], paused=False)
    q.send("state", only=keys)
    return q


def planner():
    """功能名：复核排期与独立验收。适用条件：内置书展示例。
    子功能：涵盖读写、版本、更改、环路、清除和必需依据。不适用条件：不创建真实日程。
    """
    q = Scenario("日期规划")
    q.work("planner")
    q.send("planner_example", token="books")
    x = q.work("planner")
    proof = next(r for r in x["items"] if r["id"] == "book-proof")
    review = dict(target=proof["id"], version=proof["version"], previous=None)
    for i, name in enumerate(("小满", "白露")):
        q.work("assess_plan", **review, token=f"review-{i}",
               result={"value": 12, "unit": "件", "source": "witness", "reviewer": name})
    q.work("planner")
    write = dict(target=proof["id"], previous=proof["version"])
    q.work("save_plan", **write, token="change", settings={**proof["settings"], "handled": True})
    q.work("save_plan", **write, token="stale", settings={})
    x = q.work("planner")
    top = next(r for r in x["items"] if r["id"] == "book-show")
    q.work("save_plan", token="loop", target=top["id"], previous=top["version"], settings={"parent": "book-proof"})
    q.work("new_plan", kind="promise", event="交付", title="检查", due="2026-12-26T11:10",
           settings={"owner": "白露", "day": "2026-12-25"}, token="promise")
    q.work("clear_plan", target=top["id"], previous=top["version"], token="clear")
    q.work("planner")
    return q


def episodes():
    """功能名：对照经历卡与复测。适用条件：自带校准练习。
    子功能：核对示例、人员绑定、个人自述及独立复测结果。不适用条件：不允许外部行动。
    """
    q = Scenario("经历核对")
    ex = q.send("episode_example", token="gauge")
    q.work("episodes")
    event = ex["event"]
    q.work("episodes", event=event)
    card = q.work("save_episode", previous=None, event=event, links=ex["links"], token="card")
    for mode in ("detail", "questions", "review"):
        for stage in ("read", "start", "repeat"):
            q.work("read_episode", event=event, id=card["ids"][0], mode=mode,
                   participant=ex["links"][stage]["person"])
    q.work("episodes", event=event)
    q.work("retire_episode", event=event, id=card["ids"][0], token="retire")
    q.work("episodes", event=event)
    return q


def events():
    """功能名：演练日期、关系和活动。适用条件：合成的周末看展记录。
    子功能：穿过改期、取消与版本重验。不适用条件：不写入系统日历。
    """
    q = Scenario("看展约定")
    for phrase in ("今天", "这周三", "明早", "下个月底", "下月最后一天", "下个星期天", "三十一天后", "明年"):
        q.send("hint", phrase=phrase)
    opts = dict(event="周末看展", message_id="outing-meet")
    for phase in ("start", "change", "cancel"):
        q.send("event_example", phase=phase, token=f"trip-{phase}")
        tree = q.work("event_tree", **opts)
        q.work("event_tree", **opts, question="车费怎么分，门票买了吗")
        result = tree["appointment"]
        q.work("confirm_event", **opts, fingerprint=result["fingerprint"], replace_id=result.get("replace_id"),
               token=f"save-{phase}", max_bytes=262144)
        q.work("event_tree", **opts)
    return q


def people():
    """功能名：检查联系人和经历两套内置练习。适用条件：同一个演练会话。
    子功能：检查同名身份、归档、图景与经历分页。不适用条件：不接触私人联系人。
    """
    q = Scenario("书坊与展览")
    read = lambda name, **kw: q.send("contact_read", input=dict(action=name, **kw))
    for kind in ("contact_example", "life_example"):
        q.send(kind, token=kind)
        q.send(kind, token=kind+"2")
        q.send("state", only=["head", "examples", "network", "life"])
    data = read("contact_directory")
    for p in data["people"]:
        key = p["id"]
        read("person_life", person=key, include_inferences=True)
        for matter in data["matters"]:
            read("contact_scene", matter=matter, start=key)
            read("contact_view", person=key, matter=matter)
    for k in ("life-demo-scan", "contact-demo-review", "life-demo-guess"):
        read("life_people", source=k)
        read("contact_references", source=k)
    q.send("catalog")
    return q


def save(cases):
    """功能名：输出离线对照数据。适用条件：源码树内测试。
    子功能：按执行顺序保存合成样本。不适用条件：不生成运行时依赖。
    """
    path = ROOT / ".work" / "oracle.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps([dict(name=q.name, time=TIME, steps=q.steps) for q in cases],
                               ensure_ascii=False, default=lambda t: t.isoformat()), encoding="utf8")
    print(f"已收集 {len(cases)} 个场景，合计 {sum(len(q.steps) for q in cases)} 步。")


if __name__ == "__main__":
    save([baseline(), planner(), events(), people(), episodes()])
