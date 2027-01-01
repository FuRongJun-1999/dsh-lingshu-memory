"""按预先写下的日历与交接例子核验工作流。仅依赖安装包的公开入口。"""

import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Note, Rejected, Scope
from lingshu.plugins.search import builtins
from lingshu.workflow import run

NOW = datetime(2026, 12, 31, 1, tzinfo=UTC)
BASE = {"day": "2026-12-31", "time": "09:00", "owner": "记录员"}
EVENT = "跨年布展"


def require(test, name):
    """功能名：把预期与独立读数比较。
    适用条件：每个判例已事先给定预期。
    子功能：保留失败的编号，即使使用优化模式也会退出。
    不适用条件：不根据实际答案修订预期。
    """
    if not test:
        raise AssertionError(name)


def audit():
    """功能名：跨年检查五种视图的公共读数和量化验收。
    适用条件：固定东八区九时，存储初始为空。
    子功能：从外部请求构造日期和条件，独立枚举四个区、两种边界及三种结果。
    不适用条件：不把界面快照或自报完成当作交付成功。
    """
    scope = Scope("winter", "local")
    store = MemoryStore(scope)
    engine = Engine(store, scope, builtins())
    count = 0

    def work(action, *, when=NOW, **args):
        """功能名：提交一次已绑定当前版本的试题。
        适用条件：试题只给工作流公开字段和独立时钟。
        子功能：写入分配独立标记，读取不提交。
        不适用条件：不调日程内部函数或替换裁判。
        """
        nonlocal count
        count += 1
        if action != "planner":
            args["token"] = f"w-{count}"
        return run(
            engine, dict(args, action=action), expected=store.read().head, now=when
        )

    def rows(when=NOW):
        """功能名：按唯一试题名收取读数。
        适用条件：本组试题标题唯一。
        子功能：核对无重复项并按标题定位。
        不适用条件：实际产品不能用标题代替编号。
        """
        items = work("planner", when=when)["items"]
        indexed = {r["title"]: r for r in items}
        require(len(indexed) == len(items), "duplicate")
        return indexed

    changes = (
        Change(
            "add",
            note=Note(
                "facts",
                "diary",
                "event",
                "E",
                "盘点记录",
                EVENT,
                NOW - timedelta(days=1),
                "scan",
                origin="observed",
            ),
        ),
        Change(
            "add",
            note=Note(
                "method", "library", "method", "规则", "逐件计数", EVENT, NOW, "guide"
            ),
        ),
        Change(
            "add",
            note=Note(
                "east",
                "contacts",
                "promise",
                "G",
                "夜班",
                EVENT,
                NOW,
                "night",
                role="duty",
                due=NOW + timedelta(hours=17, minutes=30),
            ),
        ),
    )
    engine.submit(changes, expected=store.read().head, token="base", known=NOW)
    for title, settings in (
        ("A", BASE),
        ("B", dict(BASE, day="2027-01-01", time="09:01", important=True)),
        ("C", dict(BASE, day="2027-01-01", important=False)),
        ("D", {"important": False}),
        ("F", {"day": "2026-12-31"}),
    ):
        source = (
            {"kind": "promise", "due": "2027-01-02T11:00"}
            if title == "A"
            else {"kind": "goal"}
        )
        work("new_plan", title=title, event=EVENT, settings=settings, **source)
    batch = rows()
    require(set(batch) == set("ABCDEFG"), "calendar set")
    for name, quad in zip("ABCD", (1, 2, 3, 4), strict=True):
        require(batch[name]["quadrant"] == quad, name)
    require(
        [(s["kind"], s["day"]) for s in batch["A"]["slots"]]
        == [("plan", "2026-12-31"), ("due", "2027-01-02")],
        "A",
    )
    require(rows(NOW + timedelta(minutes=1))["B"]["quadrant"] == 1, "B+1")
    require(not batch["D"]["slots"], "D")
    require(
        batch["E"]["status"] == "record"
        and not batch["E"]["late"]
        and batch["E"]["slots"][0]["day"] == "2026-12-30",
        "E",
    )
    require(
        not batch["F"]["late"] and rows(NOW + timedelta(hours=15))["F"]["late"], "F"
    )
    require(
        batch["G"]["slots"][0]["day"] == "2027-01-01"
        and batch["G"]["slots"][0]["time"] == "02:30",
        "G",
    )
    check = {"fact": "facts", "rule": "method", "unit": "件", "value": 12}
    for invalid in (
        {"fact": "facts"},
        dict(check, rule="facts"),
        dict(check, value=True),
    ):
        try:
            work(
                "new_plan",
                kind="goal",
                title="不完整",
                event=EVENT,
                settings=dict(BASE, check=invalid),
            )
        except Rejected as exc:
            require(str(exc) in ("plan_check", "plan_rule"), "typed rejection")
        else:
            raise AssertionError("incomplete or mistyped requirement")
    result = work(
        "new_plan",
        kind="goal",
        title="盘点",
        event=EVENT,
        settings=dict(BASE, check=check, handled=True),
    )
    target, version = result["ids"]
    require(rows()["盘点"]["assessment"] == "awaiting", "self report")
    prior = None
    for value, unit, expected in (
        (11, "件", "mismatch"),
        (12, "千克", "unit"),
        (12, "件", "matched"),
    ):
        receipt = work(
            "assess_plan",
            target=target,
            version=version,
            previous=prior,
            result={
                "value": value,
                "unit": unit,
                "reviewer": "验收员",
                "source": "meter",
            },
        )
        prior = receipt["ids"][0]
        require(rows()["盘点"]["assessment"] == expected, expected)
    engine.submit(
        (Change("withdraw", "method"),),
        expected=store.read().head,
        token="end",
        known=NOW,
    )
    final = rows()["盘点"]
    require(final["assessment"] == "blocked" and "rule" in final["gaps"], "lost rule")
    print(
        f"planner PASS | {count} requests | 7 calendar cases | 3 refusals | 3 comparisons | withdrawal"
    )


def has_sample_row(data: bytes) -> bool:
    """功能名：检查排班样件是否残留在交付数据中。
    适用条件：两天的固定样例以日期和逗号开头，账本时间戳也可能落在同一天。
    子功能：任一天的行首字段和分隔符相邻即命中，包括错序、少行和不同换行符。
    不适用条件：不推断其他格式附件或仅凭时间戳判定泄漏。
    """
    return b"2027-01-01," in data or b"2027-01-02," in data


def delivery():
    """功能名：用不同进程验收跨年排班文件。
    适用条件：在独立临时资料库先登记标准样件，随后逐一交付合成文件。
    子功能：核对漏报、同数错场、错误单位、少行、改换行符与完整原件，复查状态、控制隔离与样件残留。
    不适用条件：不执行外部命令模板，不将摘要相等扩展为排班策略正确。
    """
    standard = "2027-01-01,北场\n2027-01-02,南场\n".encode()
    wrong = "2027-01-01,南场\n2027-01-02,北场\n".encode()
    require(
        hashlib.sha256(standard).hexdigest()
        == "406bb0ecafecab3febb37d4066e624c52c19f2dd186002fbf9b6e4deb5b0d0bd",
        "fixture",
    )
    for sample in (standard, wrong):
        for row in sample.splitlines():
            require(has_sample_row(b"prefix" + row + b"\r\n"), "sample row not detected")
    stamps = b'{"known_at":"2027-01-01T09:00:00+08:00","occurred":"2027-01-02T00:00:00Z"}'
    require(not has_sample_row(stamps), "timestamps mistaken for attachment")
    count = 0
    with tempfile.TemporaryDirectory() as folder:
        space = Path(folder) / "scheduler"

        def cli(op, *args, data=None, error=None):
            """功能名：重启一次工作台命令行。
            适用条件：调用的解释器与本验证器相同，测试库独立。
            子功能：分开标准输入、回执与拒绝码，安装包保持隔离模式。
            不适用条件：不读取个人配置或会话目录。
            """
            nonlocal count
            count += 1
            isolation = ["-I"] if sys.flags.isolated else []
            r = subprocess.run(
                [
                    sys.executable,
                    *isolation,
                    "-B",
                    "-X",
                    "utf8",
                    "-m",
                    "lingshu",
                    op,
                    "--workspace",
                    str(space),
                    *args,
                ],
                input=json.dumps(data).encode("utf8") if data is not None else b"",
                check=False,
                capture_output=True,
                timeout=30,
            )
            if error:
                require(
                    r.returncode == 2 and json.loads(r.stderr) == {"error": error},
                    op + " rejection",
                )
                return None
            require(r.returncode == 0, f"{op}: {r.stderr[:200]!r}")
            return json.loads(r.stdout)

        head = cli("init")["head"]
        facts = []
        for part, kind, title, origin in (
            ("diary", "event", "交付场次", "observed"),
            ("library", "method", "排班次序", "stated"),
        ):
            body = (
                "现场记录两场"
                if part == "diary"
                else "先北场再南场，原始字节须完全一致"
            )
            facts.append(
                {
                    "op": "add",
                    "note": {
                        "id": kind,
                        "part": part,
                        "kind": kind,
                        "title": title,
                        "body": body,
                        "event": "分场排班",
                        "occurred": "2025-01-01T00:00:00+08:00",
                        "source": kind,
                        "origin": origin,
                    },
                }
            )
        head = cli("submit", "--token", "start", "--expected", head, data=facts)[
            "digest"
        ]
        contract = {
            "fact": "event",
            "rule": "method",
            "value": 2,
            "unit": "场",
            "sha256": hashlib.sha256(standard).hexdigest(),
        }
        created = cli(
            "work",
            "--expected",
            head,
            data={
                "action": "new_plan",
                "token": "signup",
                "kind": "goal",
                "title": "导出场次",
                "event": "分场排班",
                "settings": dict(BASE, check=contract, handled=True),
            },
        )
        target, version = created["ids"]
        head = created["digest"]
        cli(
            "submit",
            "--token",
            "shortcut",
            "--expected",
            head,
            data=[{"op": "withdraw", "target": version}],
            error="control",
        )
        request = {
            "action": "assess_plan",
            "version": version,
            "target": target,
            "previous": None,
        }
        result = {"value": 2, "unit": "场", "reviewer": "复核员", "source": "export"}
        cli(
            "work",
            "--expected",
            head,
            data=dict(request, token="omit", result=result),
            error="plan_sample",
        )
        for index, (output, unit, status) in enumerate(
            (
                (wrong, "场", "content"),
                (standard, "件", "unit"),
                (standard.splitlines(keepends=True)[0], "场", "mismatch"),
                (standard.replace(b"\n", b"\r\n"), "场", "content"),
                (standard, "场", "passed"),
            )
        ):
            picked = dict(
                result,
                unit=unit,
                value=len(output.splitlines()),
                sha256=hashlib.sha256(output).hexdigest(),
            )
            sent = cli(
                "work",
                "--expected",
                head,
                data=dict(request, token=f"export-{index}", result=picked),
            )
            head = sent["digest"]
            request["previous"] = sent["ids"][0]
            rows = cli("work", "--expected", head, data={"action": "planner"})["items"]
            row = next(r for r in rows if r["id"] == target)
            require(row["assessment"] == status, status)
            require(
                (row["assessment"] == "passed")
                == (unit == "场" and output == standard),
                "external byte comparison",
            )
        require(cli("status")["head"] == head, "stable head")
        for file in space.rglob("*"):
            if file.is_file():
                require(not has_sample_row(file.read_bytes()), "no attachment")
        print(f"delivery PASS | {count} processes | 5 independent samples | 2 refusals")


if __name__ == "__main__":
    audit()
    delivery()
