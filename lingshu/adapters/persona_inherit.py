"""持有人选择原人格时按段核对。整份原件只进目标独立库的本机记录。"""

from __future__ import annotations

import os
import re

from ..kernel.ledger import digest
from ..kernel.model import check, short, text
from . import assistant, persona_access, profiles, transition
from .persona_choices import private_link, review
from .persona_materials import arrange
from .persona_catalog import suggested

FILE = "persona-original.json"
CATEGORIES = {
    "persona": "人格 · 加入系统提示",
    "rule": "工作纪律 · 加入系统提示",
    "diary": "经历 · 日记",
    "library": "经验 · 图书馆",
    "person": "人物卡和原文说明",
    "plan": "未尽承诺 · 待办",
    "matter": "事项和原文说明",
    "keep": "只保留原文 · 不交给助手",
}
_HINTS = (
    ("rule", r"工作纪律|工作约定|纪律|行事规则|工作规则|协作规则|协作方式"),
    ("plan", r"未尽承诺|未完成|待办|承诺|计划|任务|约定事项"),
    ("person", r"人物卡?|联系人|相关人员|认识的人"),
    ("matter", r"项目|事项|课题"),
    ("diary", r"经历|往事|日记|发生的事|成长经历|事件"),
    ("library", r"经验|教训|方法|知识|心得|资料|普通记忆"),
    (
        "persona",
        r"身份|姓名|性格|表达(?:方式)?|语言风格|定位|角色|关系(?:定位)?|目标|原则|人格|价值观|自我介绍",
    ),
)


def pieces(raw):
    """功能名：将原件按标题及空段切开。适用条件：持有人选定的文本或当前受管灵魂文件。
    子功能：逐字符保留原文与换行，未知段落默认不交付。不适用条件：不能从文本自动取得指令权。
    """
    check(text(raw, 65536), "profile_text")
    blocks = []
    part = []
    started = False
    for line in raw.splitlines(keepends=True):
        visible = line.lstrip("\ufeff").strip()
        if started and visible and (visible.startswith("#") or not part[-1].strip()):
            blocks.append("".join(part))
            part = []
            started = False
        part.append(line)
        started = started or bool(visible)
    if part:
        blocks.append("".join(part))
    check("".join(blocks) == raw and 0 < len(blocks) <= 512, "selection")
    return [suggest(index, body) for index, body in enumerate(blocks, 1)]


def suggest(index, body):
    """功能名：生成确定性的分类建议。适用条件：独立段落，已保留原文。
    子功能：按段首明确标签识别经历、承诺、身份等，新标题可修改。不适用条件：不推断人物关系，不让未知文字自动升格。
    """
    lines = body.lstrip("\ufeff \t\r\n").rstrip().splitlines()
    line = re.sub(r"^#{1,6}\s*", "", lines[0]).strip() if lines else ""
    kind = "keep"
    title = ""
    for key, pattern in _HINTS:
        header = re.fullmatch(r"(?:" + pattern + r")(?:\s*[:：·\-]\s*(.*))?", line)
        if header:
            kind = key
            title = header[1] or ""
            break
    if (
        kind == "keep"
        and re.match(r"^(?:我是|我的名字是|我叫|你是|你叫)", line)
        and len(lines) == 1
    ):
        kind = "persona"
    title = title or (lines[1].strip() if len(lines) > 1 else line)
    title = re.split(r"[，。！？：:\t]", title, maxsplit=1)[0].strip()[:48].strip()
    return dict(body=body, kind=kind, title=title or f"原文第 {index} 段")


def archive(store):
    """功能名：仅在当前工作台查看原件。适用条件：已登记且保存过继承或导入资料。
    子功能：核对原件、分段和该库的登记。不适用条件：不把原文随管理列表、工具或人格交付。
    """
    path = store.path.parent / FILE
    if not os.path.lexists(path):
        return dict(available=False)
    saved = transition._read(path)
    check(
        saved["owner"] == store.scope.owner and text(saved["raw"], 65536), "integrity"
    )
    return dict(available=True, raw=saved["raw"], choices=saved["choices"])


def plan(blocks, items, name):
    """功能名：核定最终拟生效人格和材料。适用条件：所有段落均有持有人的当前选择。
    子功能：只让人格和工作纪律进入完整提示，其他材料显式写入对应位置或留存。不适用条件：不补造缺失身份。
    """
    check(
        short(name, 64) and type(items) is list and len(items) == len(blocks),
        "selection",
    )
    prompts = []
    materials = []
    for block, row in zip(blocks, items):
        check(
            type(row) is dict
            and set(row) == {"kind", "title"}
            and type(row["kind"]) is str
            and row["kind"] in CATEGORIES
            and type(row["title"]) is str
            and len(row["title"]) <= 96,
            "selection",
        )
        kind = row["kind"]
        content = block["body"].strip().lstrip("\ufeff").strip()
        if kind in ("persona", "rule"):
            prompts.append(content)
        elif kind != "keep":
            check(
                short(row["title"], 48 if kind in ("matter", "person") else 96)
                and text(content, 16000),
                "selection",
            )
            materials.append((kind, row["title"], content))
    check(any(row["kind"] == "persona" for row in items), "missing_persona")
    return "\n\n".join(prompts), materials


def activate(root, link, scan, choice, original):
    """功能名：在原设置锁内启用选择。适用条件：新库已经完整登记，持有人看过影响。
    子功能：分别保留时只新增独立入口，采用原人格时仅切换约定的那一项，写后失败复原。不适用条件：不覆盖同时发生的外部变动。
    """
    if choice == "both":
        private_link(root, link.host)
        persona_access.select(link, scan)
        return
    target = persona_access.Link(root, link.host, link.path, link.label)
    entry = assistant.host_entry(root, link.host)
    doc = assistant.inspect(link.host, original)
    planned = assistant._verified(doc, assistant._linked(entry, link.path), link.host)
    check(
        doc.managed and assistant._same_instance(doc.entry, link.root), "stale_snapshot"
    )
    persona_access.select(target, scan)
    from . import persona_binding

    _, prior = persona_binding.read(link.path, link.host)
    status = assistant._apply(link.path, link.host, "status", None, root, entry)
    check(
        status["state"] == "elsewhere" and assistant._read(link.path) == original,
        "stale_snapshot",
    )
    try:
        done = assistant._apply(
            link.path, link.host, "switch", status["stamp"], root, entry
        )
        check(
            done["state"] == "ready" and assistant._read(link.path) == planned,
            "connection_changed",
        )
        check(
            persona_access.detect(link.host, link.path).token == scan.token,
            "stale_snapshot",
        )
    except Exception:
        if assistant._read(link.path) == planned:
            assistant.save_connection(link.path, planned, original, link.host, restoring=True)
            _, now = persona_binding.read(link.path, link.host)
            if (
                now != prior
                and now
                and now[-1][1] == persona_binding.owner_key(link.host, root.parent.name)
            ):
                persona_binding.update(link.path, link.host, prior)
        raise


def handle(directory, store, link, scan, value, data):
    """功能名：继承、分开保留或从本机文件导入。适用条件：已核实的持有人本机请求。
    子功能：两次核对来源，绑定全部分段、目标、权限边界和预览，暂存建库后再接入。不适用条件：不覆盖旧库或把原件写入其他人格。
    """
    action = data["action"]
    if link:
        check(
            link.host == "dsh"
            and not scan.uncertain
            and len(scan.sources) == 1
            and scan.sources[0].kind == "soul",
            "independent_required",
        )
        raw = scan.sources[0].body
        choice = data.get("choice")
        check(choice in ("old", "both"), "selection")
        if choice == "both":
            from .persona_catalog import active_profile

            check(active_profile(store)["confirmed"], "profile_unconfirmed")
        fields = {"action", "choice", "key"}
    else:
        choice = "import"
        raw = data.get("raw")
        fields = {"action", "raw"}
        value = [store.scope.owner]
    blocks = pieces(raw)
    source = digest([value, choice, raw])
    if action in ("inherit_form", "import_form"):
        check(set(data) == fields, "arguments")
        return dict(
            name=suggested(raw), categories=CATEGORIES, blocks=blocks, source=source
        )
    fields |= {"source", "name", "items"}
    preview = action in ("inherit_preview", "import_preview")
    check(
        set(data) == fields | (set() if preview else {"stamp", "confirmed"}),
        "arguments",
    )
    check(data["source"] == source, "stale_snapshot")
    name, items = data["name"], data["items"]
    prompt, materials = plan(blocks, items, name)
    report = profiles.review(prompt)
    receipt = [source, name, items, prompt, profiles.CORE, materials]
    if preview:
        return dict(
            name=name,
            prompt=prompt,
            core=profiles.CORE,
            review=report,
            stamp=directory.offer("inherit", receipt)
            if not report["conflicts"]
            else None,
        )
    directory.accept("inherit", receipt, data)
    check(not report["conflicts"], "profile_conflict")

    def prepare(owner):
        """功能名：填入临时人格的普通资料。适用条件：已有绑定到原件的持有人确认。
        子功能：保存原文及用户分类后分配材料。不适用条件：不改动现有库。
        """
        transition._write(
            owner.store.path.parent / FILE,
            dict(owner=owner.store.scope.owner, raw=raw, choices=items),
        )
        check(archive(owner.store)["raw"] == raw, "integrity")
        arrange(owner, materials)

    if not link:
        return dict(open=directory.create(name, prompt, origin="导入", prepare=prepare))
    with assistant.locked_paths(link.path):
        check(review(link, store)[2] == value, "stale_snapshot")
        original = assistant._read(link.path)

        def publish(root):
            """功能名：登记完成前最后复核。适用条件：本次创建的独立目录已经就位。
            子功能：按已确认选项启用指定入口。不适用条件：不将预览用于另一份原件。
            """
            check(review(link, store)[2] == value, "stale_snapshot")
            activate(root, link, scan, choice, original)

        ident = directory.create(
            name, prompt, origin="继承", prepare=prepare, publish=publish
        )
    return dict(open=ident, status="separate" if choice == "both" else "waiting")
