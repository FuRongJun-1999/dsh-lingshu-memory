"""用正式 Python 发行包写入并重开，逐项对照 DSH 新版读取结果。"""

import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

from lingshu.adapters import quick_upgrade, transition, upgrade
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import local_store
from lingshu.persona import Persona
from lingshu.plugins import personal_transfer
from scripts.v4_qa import sandbox
from scripts.v11_client import client, options
from scripts.v11_people import detail
from scripts.v11_tasks import card


def legacy(base, python, version, root, action="read"):
    """功能名：旧版本自证。适用条件：独立旧版发行包与新建的空目录。
    子功能：强制隔离启动并回读已核对的业务关系。不适用条件：真实工作资料。
    """
    checked = run(
        [
            python,
            "-I",
            "-B",
            "-X",
            "utf8",
            Path(__file__).with_name("v11_legacy_fixture.py").resolve(),
            root,
            version,
            action,
        ],
        cwd=base,
        env=sandbox(base),
        capture_output=True,
        timeout=35,
        encoding="utf8",
    )
    assert checked.returncode == 0, checked.stderr[-1400:]
    raw = json.loads(checked.stdout)
    assert raw["version"] == version
    return raw


def read_sample(call, original):
    """功能名：由原编号交叉核对。适用条件：合成展览资料已在受验版本中。
    子功能：核对排期、责任人、称呼、依据、关系和经历。不适用条件：标题相同即判等。
    """
    plan = card(call, "checkbooks")
    assert (plan["day"], plan["time"], plan["owner"], plan["schedule_version"]) == (
        "2032-03-07",
        "10:30",
        "合成乙",
        original["records"][8],
    ), plan
    assert [(s["day"], s["time"], s["edition"]) for s in plan["schedule_history"]] == [
        ("2032-03-05", "10:30", original["records"][7]),
        ("2032-03-07", "10:30", original["records"][8]),
    ], plan["schedule_history"]
    people = [detail(call, p) for p in original["people"]]
    text = json.dumps(people, ensure_ascii=False)
    assert all(
        i in text
        for i in ("甲老师", "合成乙", "协作", "参与", "amended", *original["links"])
    ), text[:2800]
    assert "小雨在二层集合" in str(call("recall", query="小雨"))
    print(
        "PASS original plan, second schedule, staff, contacts, evidence, experience and amendment",
        flush=True,
    )


def verify(opts, python):
    """功能名：旧个人升级与回退。适用条件：有独立安装的 1.0.9。
    子功能：原件、备份、移交核对、待批隔离与两端重读。不适用条件：线上切换。
    """
    with TemporaryDirectory(prefix="transfer109-") as folder:
        base = Path(folder)
        root, dest = base / "old", base / "copy"
        original = legacy(base, python, "1.0.9", root, "create")
        assert len(original["records"]) == 9
        old = local_store(root).read()
        args = dict(codec=personal_transfer)
        report = quick_upgrade.review(root, **args)
        assert report["annotations"] == 6 and report["protected"] == 0
        quick_upgrade.prepare(root, dest, report, **args)
        active = quick_upgrade.activate(dest, **args)["path"]
        persona = Persona(open_instance(active))
        after = persona.store.read()
        assert upgrade._replay(after, old.scope, personal_transfer).dump() == old.dump()
        with client(opts, active) as call:
            assert call("memory_status")["mode"] == "ask"
            read_sample(call, original)
            request = call("remember", title="升级后待确认", content="暂不批准")
            assert request["status"] == "pending", request
        review = transition.rollback_preview(root, dest, **args)
        assert review["pending"] == 1
        result = transition.rollback(root, dest, expected=review["stamp"], **args)
        assert result["pending"] == 1
        for where in (root, dest / "original", dest / "return" / "previous"):
            assert legacy(base, python, "1.0.9", where) == original
        with client(opts, dest / "return" / "complete") as call:
            read_sample(call, original)
            assert (
                call("memory_status", receipt=request["id"])["receipt"]["status"]
                == "pending"
            )
        print(
            "PASS 1.0.9 original + backup + rollback read identically; full copy retains pending",
            flush=True,
        )


if __name__ == "__main__":
    verify(options(sys.argv[2:]), Path(sys.argv[1]).resolve())
