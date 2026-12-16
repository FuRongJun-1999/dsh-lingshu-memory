"""从仓库根目录执行 python -X utf8 -B -m scripts.verify_codex_path。只用标准库和临时合成数据。"""

import ast
import sys
import tempfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from unittest import TestCase

from lingshu.adapters.journal import FileStore
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import (
    Change,
    Cost,
    Engine,
    Feeling,
    Horizon,
    Note,
    Query,
    Registry,
    Rejected,
    Scope,
    Selection,
)
from lingshu.kernel.ledger import (
    canonical,
    change_from,
    check_batch,
    digest,
    loads,
    sequence,
)
from lingshu.kernel.model import (
    control_kind,
    instant,
    key,
    keys,
    number,
    parse_time,
    text,
)
from lingshu.kernel.parts import document
from lingshu.plugins.search import builtins, clean, names_of, tokens

ROOT = Path(__file__).resolve().parents[1]
AT = datetime(2026, 1, 2, 8, tzinfo=UTC)
EVENT = "工坊交接"
EXPECTED = {
    "new": ["method", "route"],
    "method": ["receipt", "cost", "limits"],
    "receipt": ["missed"],
    "limits": ["carried", "missed"],
    "route": ["owner"],
    "owner": [],
    "cost": [],
    "missed": [],
    "carried": [],
}


def boundaries():
    """功能名：独立检查值和解码边界。
    适用条件：运行本机固定合成输入，已启用断言。
    子功能：对照有效样本、越界数字、错误日期、非法引用、重复字段及不支持的编码。
    不适用条件：不检查所有输入组合，也不判断正文是否属实。
    """
    rejected = TestCase().assertRaisesRegex
    assert control_kind("library", "excerpt") and not control_kind("diary", "excerpt")
    assert text("甲\n乙", 3) and not text("甲\n乙", 2) and not text("\0")
    assert key("a-1") and not key(".bad") and not key("a" * 97)
    assert keys(("a", "b")) and not keys(("a", "a")) and not keys(["a"])
    assert number(0) and not number(False) and not number(float("inf"))
    assert instant(AT) and not instant(AT.replace(tzinfo=None))
    assert parse_time("2026-01-02T16:00:00+08:00") == AT
    assert Feeling(0.1, 1).expression == 1 and Cost(chance=0).rebuild is None
    assert Query("", limit=0).limit == 0
    for reason, fn, args in (
        ("time", parse_time, ("2026-01-02",)),
        ("time", Horizon, (AT, AT.replace(tzinfo=None))),
        ("scope", Scope, ("", "owner")),
        ("feeling", Feeling, (1.1,)),
        ("cost", Cost, (-1,)),
        ("query", Query, ("题", 1, 256, False, True)),
        ("budget", Query, ("题", True)),
        ("json", loads, ('{"x":1,"x":2}',)),
        ("json", loads, ("NaN",)),
        ("sequence", sequence, ("abc",)),
        ("changes", check_batch, ((),)),
        ("change_fields", change_from, ({"op": "close", "extra": 1},)),
        ("target", Change, ("withdraw",)),
        ("value", canonical, (object(),)),
        ("match_mode", builtins, ("missing",)),
    ):
        with rejected(Rejected, "^" + reason + "$"):
            fn(*args)
    assert sequence([1, 2]) == (1, 2)
    assert canonical(AT) == '"2026-01-02T08:00:00+00:00"'
    assert digest({"b": 2, "a": 1}) == digest({"a": 1, "b": 2})
    assert clean(" Ａ  B ") == "a b"
    assert tokens("工坊交接") == {"工坊", "坊交", "交接"}
    print("value and codec controls: PASS")


def seed(directory):
    """功能名：搭建可公开复跑的交接关系。
    适用条件：临时空目录，固定的三批记录、一条换版和一项外部干扰。
    子功能：按时间写入来源、推导和新目标，保存首批锚点，并检查自引用与空正文。
    不适用条件：不复制日常资料，不拿生成的回执决定正确的依赖集合。
    """
    store = FileStore(directory, Scope("local", "owner"), create=True)
    for revision, records in enumerate(
        (
            (
                ("old", "下一步", ()),
                ("other", "下一步", ()),
                ("owner", "权限", ()),
                ("cost", "成本", ()),
            ),
            (
                ("missed", "漏查", ()),
                ("carried", "接续", ()),
                ("limits", "边界", ("carried", "missed")),
            ),
            (
                ("route", "路线", ("owner",)),
                ("receipt", "回执", ("missed",)),
                ("method", "验证办法", ("receipt", "cost", "limits")),
                ("new", "下一步", ("method", "route")),
            ),
        ),
        1,
    ):
        changes = []
        for name, title, refs in records:
            part, kind = (
                ("library", "claim")
                if refs or name in ("old", "other")
                else ("diary", "event")
            )
            if name == "owner":
                part, kind = "contacts", "agreement"
            note = Note(
                name,
                part,
                kind,
                title,
                "记录 " + name,
                "别的事项" if name == "other" else EVENT,
                AT,
                "src-" + name,
                paths=(refs,) if refs else (),
            )
            if name == "new":
                with TestCase().assertRaisesRegex(Rejected, "^reference$"):
                    replace(note, paths=(("new",),))
                with TestCase().assertRaisesRegex(Rejected, "^content$"):
                    replace(note, body="")
                changes.append(Change("change", "old", note))
            else:
                changes.append(Change("add", note=note))
        receipt = store.write(
            tuple(changes),
            expected=store.read().head,
            token=f"stage-{revision}",
            known=AT,
        )
        if revision == 1:
            checkpoint = receipt.digest
    return checkpoint, receipt.digest


def readers(store, registry):
    """功能名：复核引擎、读取器与可读条件。
    适用条件：已完成第三批临时库的完整读取，允许在末尾归档一条示例原件。
    子功能：对照错范围、重复部件、候选越界、偏好方向、预算和归档后的判定。
    不适用条件：不使用持有人资料，不对检索器的通用语义理解评分。
    """
    rejected = TestCase().assertRaisesRegex
    horizon = Horizon(AT, AT)
    reader = registry.readers["library"]
    assert len(registry.readers) == 3
    with rejected(Rejected, "^duplicate_part$"):
        Registry((reader, reader))
    with rejected(Rejected, "^scope$"):
        Engine(store, Scope("other", "owner"), registry)
    with rejected(Rejected, "^paused$"):
        Engine(store, store.scope, registry, paused=True).snapshot(horizon)
    engine = Engine(store, store.scope, registry)
    view = engine.snapshot(horizon)
    assert engine.focus(view, "下一步") is view
    assert "old" not in view.live and set(view.readable(EVENT)) == EXPECTED.keys()
    assert view.direct_sources(["new", "owner", "owner"]) == {"src-owner"}
    with rejected(Rejected, "^selection$"):
        Selection(view, frozenset({"missing"}))
    selected = Selection(view, view.readable(EVENT))
    with rejected(Rejected, "^selection$"):
        engine.in_view(
            "library", Query("下一步"), engine.snapshot(horizon), within=selected
        )
    doc = document(replace(view.live["new"], tags=("验证",)), "校对")
    assert doc.id == "new" and names_of(doc) == ("下一步", EVENT, "验证", "校对")
    assert not hasattr(doc, "source") and not hasattr(doc, "paths")
    assert not reader.rank("下步", (doc,), AT)
    weaker = replace(doc, id="body", title="试题", body="下一步")
    ranked = reader.rank("下一步", (doc, weaker), AT)
    assert [row.id for row in ranked] == ["new", "body"]
    assert ranked[0].score > ranked[1].score and not any(
        r.candidate_only for r in ranked
    )
    drink = replace(doc, title="咖啡加糖", body="咖啡加糖", subject=None)
    opposite = replace(drink, id="other-drink", body="咖啡不加糖")
    assert {
        r.id: r.candidate_only for r in reader.rank("咖啡加糖", (drink, opposite), AT)
    } == {"new": False, "other-drink": True}
    size = len(doc.body.encode("utf8"))
    for limit, expected in ((size, "found"), (size - 1, "budget")):
        result = engine.in_view(
            "library", Query("下一步", 1, limit), view, within=selected
        )
        assert result.status == expected and bool(result.hits) == (limit == size)
    store.write(
        (Change("archive", "missed"),), expected=view.head, token="archive", known=AT
    )
    with rejected(Rejected, "^stale_snapshot$"):
        engine.validate(view)
    updated = engine.snapshot(horizon)
    assert "new" in updated.positive and "new" not in updated.readable()
    assert "missed" not in updated.readable(EVENT)
    print("reader, selection and archive controls: PASS")


def measure(directory, checkpoint, head):
    """功能名：实测一次开库和查询经过的函数。
    适用条件：合成库已写好，当前线程未运行其他分析器。
    子功能：记录调用位置，核对九条原件、直接依赖、新版、预算、历史和范围，恢复分析器。
    不适用条件：不取参数或局部变量，不声称覆盖未执行分支或其他进程。
    """
    reached = set()

    def observe(frame, event, arg):
        """功能名：记录一次源码函数入口。
        适用条件：本脚本短时间跟踪工作台模块中的 Python 函数。
        子功能：保留模块和限定名，排除自动生成的方法和匿名表达式。
        不适用条件：不统计运行时长、返回值或模型行为。
        """
        if event != "call":
            return
        code = frame.f_code
        module = frame.f_globals.get("__name__", "")
        if module.startswith("lingshu.") and not (
            code.co_filename.startswith("<") or code.co_name.startswith("<")
        ):
            reached.add(module + "." + code.co_qualname.replace(".<locals>.", "."))

    assert sys.getprofile() is None
    sys.setprofile(observe)
    try:
        scope = Scope("local", "owner")
        store = FileStore(directory, scope, checkpoint=checkpoint)
        registry = builtins("exact")
        options = {"event": EVENT, "queries": ["下一步"], "now": AT}
        packet = _read_batch(store, registry, **options)
    finally:
        sys.setprofile(None)
    result = loads(packet)
    assert result["head"] == head and store.read().head == head
    assert result["results"] == [{"query": "下一步", "status": "found", "id": "new"}]
    originals = result["sources"]
    assert len(originals) == 9 and {s["id"]: s["basis"] for s in originals} == EXPECTED
    assert all(
        s["source"] == "src-" + s["id"] and s["body"] == "记录 " + s["id"]
        for s in originals
    )
    assert originals[0]["revision"] == 3
    size = len(packet.encode("utf8"))
    assert _read_batch(store, registry, max_bytes=size, **options) == packet
    small = loads(_read_batch(store, registry, max_bytes=size - 1, **options))
    assert not small["sources"] and small["results"][0]["status"] == "budget"
    with TestCase().assertRaisesRegex(Rejected, "^history_changed$"):
        FileStore(directory, scope, checkpoint="0" * 64)
    with TestCase().assertRaisesRegex(Rejected, "^scope$"):
        FileStore(directory, Scope("other", "owner"))
    print("three revisions, nine originals, complete bytes:", size)
    readers(store, registry)
    return reached


def check_cards(reached):
    """功能名：把实测经过的定义对回六要素。
    适用条件：从源码根目录执行，按模块和限定名核对，支持同名方法。
    子功能：新入口由项目调阅测试负责，旧依赖和本脚本检查四项注释及两列实测记录。
    不适用条件：不因注释齐全就认可结论，不替代独立的行为测试。
    """
    rows = set()
    for line in (ROOT / "docs/CODEX_QUERY_CCG.md").read_text("utf8").splitlines():
        if line.startswith("| `") and line.count("|") == 4:
            name, how, observed = [s.strip() for s in line.strip("|").split("|")]
            name = name.strip("`")
            assert name not in rows and how and observed, name
            rows.add(name)
    old = {
        name
        for name in reached
        if not name.startswith(
            ("lingshu.codex_mcp.", "lingshu.plugins.project_recall.")
        )
    }
    listed = {name for name in rows if name.startswith("lingshu.")}
    assert old == listed, (
        "missing",
        sorted(old - listed),
        "not reached",
        sorted(listed - old),
    )
    pending = set(rows)
    for file in {
        Path(__file__),
        *(ROOT / Path(*name.split(".")[:3]).with_suffix(".py") for name in old),
    }:
        module = ".".join(file.resolve().relative_to(ROOT).with_suffix("").parts)
        stack = [(ast.parse(file.read_text("utf8")), module)]
        while stack:
            node, prefix = stack.pop()
            for child in ast.iter_child_nodes(node):
                path = prefix
                if isinstance(
                    child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    path = prefix + "." + child.name
                    if not isinstance(child, ast.ClassDef) and (
                        path in old or file == Path(__file__)
                    ):
                        fields = [
                            s.partition("：")
                            for s in (ast.get_docstring(child) or "").splitlines()
                        ]
                        assert [k for k, _, v in fields if v.strip()] == [
                            "功能名",
                            "适用条件",
                            "子功能",
                            "不适用条件",
                        ], path
                        pending.remove(path)
                stack.append((child, path))
    assert not pending, sorted(pending)
    print(
        "CCG path:",
        len(old),
        "dependencies and",
        len(rows) - len(old),
        "verifier functions",
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收须启用断言")
    boundaries()
    with tempfile.TemporaryDirectory() as folder:
        check_cards(measure(folder, *seed(folder)))
