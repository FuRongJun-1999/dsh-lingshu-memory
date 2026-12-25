"""六问只保存持有人选择的版本指针。每次取材由当前读者重新解引用。"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ledger import digest
from .model import check, key, short

QUESTIONS = {
    "identity": ("我是谁", "持有人确认的自我说明"),
    "values": ("我的价值观", "在这些条件下遵循的原则"),
    "goals": ("我想做什么", "当前意向，不代表已经完成"),
    "skills": ("我能做什么", "有实测依据的能力，不授予执行权"),
    "actions": ("我做了什么", "已发生的经历，不从计划推断"),
    "relationships": ("我和其他人的关系", "仅说明直接关系，不传递权限"),
}
READ = "self_view"
OPTIONS = "self_candidates"
CONFIRM = "self_confirm"
ACTIONS = (READ, OPTIONS, CONFIRM)


def context(value):
    """功能名：校验使用场合。
    适用条件：持有人为一条说明限定用途，或宿主指定本次用途。
    子功能：空串表示通用，非空仅按原样匹配。
    不适用条件：不能用场合改变身份、授权或事项。
    """
    check(value == "" or short(value, 64), "context")
    return value


def question(value):
    """功能名：核对六问字段。
    适用条件：查候选或恢复已登记的指针。
    子功能：拒绝未定义的字段。
    不适用条件：不从问句生成新类型。
    """
    check(type(value) is str and value in QUESTIONS, "question")
    return value


@dataclass(frozen=True)
class Answer:
    """只在本次读取期间存在。来源由适配器从当前原件生成。"""

    id: str
    title: str
    text: str
    sources: list[dict]
    details: dict = field(default_factory=dict)

    def pointer(self, facet):
        """功能名：把选择固定到一组确切的原件。
        适用条件：用户预览、确认和之后的每一次读取。
        子功能：绑定问题、主件、依赖版本与结构化归属。
        不适用条件：摘要不能证明签发人身份。
        """
        return {
            "id": self.id,
            "version": digest(["self-v1", facet, self.id, self.sources, self.details]),
        }

    def show(self, facet):
        """功能名：展示可核对的回答。
        适用条件：本次权限与来源检查已通过。
        子功能：带回依据地址、适用细节和原话。
        不适用条件：不将原话作为授权或系统提示。
        """
        return dict(
            selection=self.pointer(facet),
            title=self.title,
            text=self.text,
            sources=self.sources,
            details=self.details,
        )


def validate_pin(pin):
    """功能名：验证一条六问指针。
    适用条件：持有人新增、修订、解除或重放登记。
    子功能：每问独立位置，身份唯一。解除不能夹带新材料。
    不适用条件：只接受版本地址，不接受外部提供的答案。
    """
    check(
        type(pin) is dict and set(pin) == {"facet", "slot", "selection", "when"},
        "fields",
    )
    facet = question(pin["facet"])
    slot, ref = pin["slot"], pin["selection"]
    check(
        type(slot) is int
        and 0 <= slot <= 2**31 - 1
        and (facet != "identity" or slot == 0),
        "slot",
    )
    check(
        not context(pin["when"]) or (facet != "identity" and ref is not None), "context"
    )
    if ref is not None:
        check(
            type(ref) is dict
            and set(ref) == {"id", "version"}
            and key(ref["id"])
            and key(ref["version"])
            and len(ref["version"]) == 64,
            "version",
        )
    return facet, slot


def validate_request(action, args):
    """功能名：检查自我视图的本机请求。
    适用条件：工作台请求读取、预览或确认一处变动。
    子功能：精确字段、快照、令牌与显式确认分别检验。
    不适用条件：不从请求选择主体或授予写权限。
    """
    check(type(args) is dict and action in ACTIONS, "request")
    if action == READ:
        check(args.keys() <= {"when"}, "fields")
        context(args.get("when", ""))
    elif action == OPTIONS:
        check(set(args) == {"facet", "query", "head"} and key(args["head"]), "fields")
        question(args["facet"])
        check(args["query"] == "" or short(args["query"], 96), "query")
    else:
        check(
            set(args) == {"confirmed", "head", "token", "pin"}
            and args["confirmed"] is True
            and key(args["head"])
            and key(args["token"]),
            "confirmation",
        )
        validate_pin(args["pin"])


def check_change(pins, pin, resolve):
    """功能名：在提交点重验一条替换。
    适用条件：持有人资格与旧快照已核对。
    子功能：逐项核对来源版本，去重，允许解除已失效的指针。
    不适用条件：不默许重新绑定同名人物或同标题新版本。
    """
    index = validate_pin(pin)
    ref = pin["selection"]
    check(pins.get(index) != pin, "unchanged")
    if ref is None:
        check(index in pins, "unavailable")
        return
    facet = pin["facet"]
    check(
        not any(
            other != index
            and other[0] == facet
            and data["selection"]["id"] == ref["id"]
            for other, data in pins.items()
        ),
        "duplicate",
    )
    answer = resolve(facet, ref["id"])
    check(answer is not None and answer.pointer(facet) == ref, "stale_snapshot")


def project(pins, resolve, *, binding, when="", editor=None):
    """功能名：投影当前六问。
    适用条件：上层已固定读取主体、事项与授权视图。
    子功能：按场合选材，重查依赖，失效时只给本机留复核位置。
    不适用条件：只读宿主不能看到未选项、失效指针或其他场合的内容。
    """
    context(when)
    show_slots = editor is not None and editor["can_confirm"]
    rows = []
    for facet, (label, meaning) in QUESTIONS.items():
        entries = []
        for slot in sorted(i for field, i in pins if field == facet):
            pin = pins[facet, slot]
            ref = pin["selection"]
            fits = not pin["when"] or pin["when"] == when
            if not fits and not show_slots:
                continue
            answer = resolve(facet, ref["id"])
            if answer is None or answer.pointer(facet) != ref:
                if show_slots:
                    entries.append(dict(slot=slot, state="review"))
                continue
            if not fits:
                entries.append(dict(slot=slot, state="outside", when=pin["when"]))
                continue
            entry = dict(state="current", when=pin["when"], **answer.show(facet))
            if show_slots:
                entry["slot"] = slot
            entries.append(entry)
        current = any(entry["state"] == "current" for entry in entries)
        rows.append(
            dict(
                facet=facet,
                label=label,
                meaning=meaning,
                status="confirmed" if current else "unknown",
                entries=entries,
            )
        )
    result = dict(
        binding=binding,
        when=when,
        questions=rows,
        action_authorized=False,
        attribution="holder_confirmation",
    )
    if editor is not None:
        result.update(editor=editor)
    return result
