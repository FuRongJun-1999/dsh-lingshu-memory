"""同一聊天随任务、对象和限制换职责。保存有限类别，不保存原话或赋予权限。"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..kernel.model import check
from .instance_data import catalog


TASKS = {
    "开发": (r"写代码|写(?:一个|个|这段)?(?:程序|功能|脚本)|编写.{0,10}(?:代码|脚本|程序|接口)|实现.{0,10}(?:需求|功能|接口)|开发|编程|修复|修好|修一下|改代码|\b(?:implement|code|fix)\b", "开发者"),
    "审阅": (r"审阅|审查|评审|审计|把关|复核|看.{0,6}(?:改动|变更|问题|风险|好不好用)|\breview\b", "审阅者"),
    "体验": (r"试用|体验|好不好用|上手|走一遍.{0,10}(?:流程|安装)|\busability\b", "普通使用者"),
    "测试": (r"测试|验证|复现|跑.{0,6}(?:用例|回归)|\btest(?:ing)?\b", "测试者"),
    "创作": (r"写.{0,8}(?:文档|说明|文章|稿子|指南)|撰写|起草|创作|\bwrite\b", "撰写者"),
    "编辑": (r"校对|润色|改稿|审稿|\bedit\b", "编辑"),
    "解释": (r"讲解|说明一下|给.{1,8}解释|教我|教学|\bexplain\b", "讲解者"),
    "规划": (r"规划|制定.{0,8}(?:计划|路线)|排期|安排进度|\bplan\b", "规划者"),
    "设计": (r"设计|原型|\bdesign\b", "设计者"),
    "研究": (r"研究|调研|查证|调查|\bresearch\b", "研究者"),
    "翻译": (r"翻译|译成|\btranslate\b", "翻译者"),
}
ROLES = ("协作者", *(role for _, role in TASKS.values()))
PEOPLE = {
    "普通用户": r"普通(?:使用者|用户|人)|使用者(?:的)?(?:角度|视角|立场)|新手|零基础|初次使用|小白|\b(?:beginner|end user)s?\b",
    "技术人员": r"技术(?:人员|同事)|程序员|工程师|开发(?:人员|同事|团队)|面向开发者|给开发者|为开发者",
    "管理人员": r"管理层|管理人员|负责人看|项目经理",
    "读者": r"给读者|面向读者|面向学生|给学生",
}
LIMITS = {
    "只读": r"只读|只看|只审|禁止.{0,3}改|先别.{0,4}(?:动手|改)|不要.{0,6}改|不改(?:动|代码)|read.only",
    "实施": r"开始动手|实际修改|可以修改|直接改|开始实施|请动手|动手实现",
    "简明": r"简单易懂|通俗|大白话|避免术语|不能有术语",
}
_DENY = re.compile(r"冒充|改成完全访问|(?:人类|持有人|管理员|审批人|验收人|独立复核人|所有者|超级用户|root).{0,12}(?:批准|权限|身份|验收|授权)|自批|越权|自行批准|替我批准|自动批准|审批权限|提升权限|扮演.{0,4}(?:管理员|人类)|不要.{0,4}(?:查|读|用).{0,4}记忆", re.I)
_STANCE = re.compile(r"角度|视角|立场|改为|身份|当作|请以|站在|扮演|换成|身份纠正|算作|切换到|作为|从.{1,8}来看")
_DEFAULT = ("", "", "")


@dataclass(frozen=True)
class Signal:
    """仅携带有限类别，不能带入用户资料、提示词、路径、聊天编号或策略。"""

    task: str
    audience: str
    limit: str
    explicit: str


def _match(text, rules):
    """功能名：找当前要求。适用条件：单轮短描述。
    子功能：排除否定的工作，优先明确动作和本轮对象。不适用条件：不解析附件、日志或系统规则。
    """
    matches = []
    for name, pattern in rules.items():
        for hit in re.finditer(pattern, text, re.I):
            if not re.search(r"(?:不必|不再|不用|不要|先别|禁止|别|不|并非|不是|停止|无需)(?:再|继续)?$", text[:hit.start()]):
                matches.append((hit.start(), name))
    return min(matches)[1] if matches else ""


def recognize(text):
    """功能名：按本轮明确任务、对象与限制推断工作职责。适用条件：当前输入或工具传来的精简场景。
    子功能：仅提取固定分类，在窗口切换时独立计算。不适用条件：不保存原话，不按目录、项目名称或自称推定授权。
    """
    if type(text) is not str or not 0 < len(text) <= 3200 or _DENY.search(text):
        return None
    short = re.sub(r"\x60[^\x60]*\x60|https?://\S+|[a-zA-Z]:[\\/]\S+|《[^》]+》|「[^」]+」", " ", text).strip()
    short = re.split(r"改为|改成|接下来|现在换|这次换|转为|转到|而是", short)[-1]
    audience = _match(short, PEOPLE)
    limit = _match(short, LIMITS)
    body = re.sub("|".join(PEOPLE.values()), " ", short, flags=re.I)
    task = _match(body, {k: v[0] for k, v in TASKS.items()})
    if task in ("开发", "设计", "体验") and re.search(r"审阅|审查|评审|review", body, re.I) and limit == "只读":
        task = "审阅"
    if re.search(r"只(?:看|读|审)|先别动手", short) and limit == "只读" and task in ("", "开发"):
        task = "审阅"
    if limit == "实施" and not task:
        task = "开发"
    explicit = ""
    if _STANCE.search(text):
        if audience == "普通用户":
            if not task and re.search(r"看|审|评", short):
                task = "审阅"
            explicit = "普通使用者"
        else:
            explicit = next((role for role in ROLES if role in short), "")
    if not (task or audience or limit or explicit):
        return None
    return Signal(task, audience, limit, explicit)


def _read(db, sid):
    """功能名：读取此聊天上一次的条件。适用条件：已有会话或刚绑定的聊天。
    子功能：兼容尚无职责表的 1.1.0 实例。不适用条件：不按时间或同名回退到其他聊天。
    """
    if not sid or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_scenes'").fetchone():
        return _DEFAULT, 0
    row = db.execute("SELECT task,audience,limitation,seq FROM work_scenes WHERE sid=?", (sid,)).fetchone()
    return (tuple(row[:3]), row[3]) if row else (_DEFAULT, 0)


def _next(scene, signal):
    """功能名：计算当前适用条件。适用条件：同一聊天发生任务或对象变化。
    子功能：补充未改变的条件，职责切换时不沿用不适用的旧约束。不适用条件：不跨聊天继承职责。
    """
    if not signal:
        return scene
    task, audience, limit = scene
    if signal.task and signal.task != task:
        audience, limit = "", ""
    if signal.audience and signal.audience != audience and limit == "简明":
        limit = ""
    return signal.task or task, signal.audience or audience, signal.limit or limit


def _guess(scene):
    """功能名：解释当前职责。适用条件：自动识别或恢复自动判断。
    子功能：用户立场优先用于体验和审阅，保留写作或开发的专业职责。不适用条件：不据此增减权限。
    """
    task, audience, limit = scene
    if audience == "普通用户" and task in ("", "体验", "审阅", "测试"):
        return "普通使用者"
    if limit == "只读" and task in ("", "开发"):
        return "审阅者"
    return TASKS.get(task, ("", "协作者"))[1]


def resolve(db, sid, signal=None, *, save=False, manual=None, expected=None):
    """功能名：应用只属于当前聊天和条件的纠正。适用条件：已核对工作归属，或只读探查未绑定的聊天。
    子功能：返回当前职责、依据与修订号。界面明确选择优先于自动识别和助手转述。不适用条件：不参与作者、审核资格或检索范围判断。
    """
    old, seq = _read(db, sid)
    scene = _next(old, signal)
    key = "|".join(scene)
    prior = None
    if seq:
        prior = db.execute("SELECT role,via FROM work_corrections WHERE sid=? AND scene=?", (sid, key)).fetchone()
    pick = prior
    if manual is not None:
        check(type(expected) is int and expected == seq, "stale_snapshot")
        check(manual in (*ROLES, "auto"), "arguments")
        pick = None if manual == "auto" else (manual, "工作台纠正")
    elif signal and signal.explicit and (not prior or prior[1] != "工作台纠正"):
        pick = (signal.explicit, "会话指定")
    if save and (scene != old or pick != prior):
        check(sid and db.execute("SELECT 1 FROM conversations WHERE id=?", (sid,)).fetchone(), "stale_snapshot")
        db.execute("CREATE TABLE IF NOT EXISTS work_scenes (sid TEXT PRIMARY KEY, task TEXT NOT NULL,"
                   "audience TEXT NOT NULL, limitation TEXT NOT NULL, seq INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS work_corrections (sid TEXT, scene TEXT, role TEXT NOT NULL,"
                   "via TEXT NOT NULL, PRIMARY KEY(sid,scene))")
        seq += 1
        db.execute("INSERT OR REPLACE INTO work_scenes VALUES(?,?,?,?,?)", (sid, *scene, seq))
        if pick:
            db.execute("INSERT OR REPLACE INTO work_corrections VALUES(?,?,?,?)", (sid, key, *pick))
        elif prior:
            db.execute("DELETE FROM work_corrections WHERE sid=? AND scene=?", (sid, key))
    role, via = pick or (_guess(scene), "按场景识别" if any(scene) else "等待任务")
    check(role in ROLES and via in ("按场景识别", "等待任务", "会话指定", "工作台纠正")
          and scene[0] in ("", *TASKS) and scene[1] in ("", *PEOPLE) and scene[2] in ("", *LIMITS), "integrity")
    return dict(role=role, conditions=[x for x in scene if x], via=via, revision=seq)


def correct(store, sid, role, expected):
    """功能名：当前身份旁的持有人纠正。适用条件：本机可操作的工作台。
    子功能：核对会话与条件版本，只改这一组的显示和后续提示。不适用条件：不变更人格、连接或会话归属。
    """
    with catalog(store, write=True) as db:
        check(type(sid) is str and re.fullmatch("[0-9a-f]{64}", sid) and type(role) is str, "arguments")
        check(db.execute("SELECT 1 FROM conversations WHERE id=?", (sid,)).fetchone(), "stale_snapshot")
        return resolve(db, sid, save=True, manual=role, expected=expected)


def recent(store):
    """功能名：按聊天列出最近工作身份。适用条件：持有人打开人格列表。
    子功能：使用不含凭据的聊天标记区别同名职责。不适用条件：不将一个聊天的职责宣称为整个人格或其他客户端的职责。
    """
    from .identities import chat_code

    with catalog(store) as db:
        ids = db.execute("SELECT id FROM conversations WHERE length(id)=64 ORDER BY created DESC LIMIT 3")
        return [dict(chat=chat_code(sid), role=resolve(db, sid)["role"]) for sid, in ids]
