"""仅在已装指定官方旧版的隔离 Python 内创建和重开合成记录。"""

import json
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path


def sample(root: Path, expected: str, action: str):
    """功能名：使用官方旧包复建原始关系与排期。适用条件：隔离目录的专用数据样本。
    子功能：创建原件、修订、两张人物卡、关系、经历、任务与改期记录，重开核对。不适用条件：不导入用户原件。
    """
    import lingshu
    from lingshu.adapters.journal import local_store
    from lingshu.kernel import Change, Horizon, Note
    from lingshu.plugins import planner
    from lingshu.plugins.contact_records import Experience, Person, Relation, annotate
    from lingshu.plugins.network import Network
    from lingshu.studio.session import Session

    assert (
        __debug__
        and sys.flags.isolated
        and Path(lingshu.__file__).is_relative_to(sys.prefix)
    )
    assert version("lingshu-memory") == expected and expected in ("1.0.9", "1.0.10")
    assert root.is_absolute() and root.is_relative_to(Path.cwd()) and root != Path.cwd()
    assert action in ("create", "read") or (
        expected == "1.0.10" and action in ("setup", "portable", "full", "ask")
    )
    create = action == "create"
    if create:
        root.mkdir(mode=0o700)
    if expected == "1.0.9":
        assert not (Path(lingshu.__file__).parent / "persona.py").exists()
        store = local_store(root, create=create)
    else:
        from lingshu.adapters.instance import open_instance

        store = open_instance(root, create=create)
        if action in ("setup", "portable"):
            import os
            from lingshu.adapters.assistant import setup

            if action == "portable":
                import hashlib

                program = Path.cwd() / "lingshu-1.0.10-windows-x64" / "灵枢.exe"
                entry = program.with_name("lingshu-mcp.exe")
                assert (
                    program.is_file()
                    and hashlib.sha256(entry.read_bytes()).hexdigest()
                    == "4cad0c89adb1c347f97200b900248f8de82bcdd5034c58605187873cbf78a4fd"
                )
                sys.frozen = True
                sys.executable = str(program)
            for host in ("dsh", "codex"):
                assert Path(
                    os.environ[host.upper() + "_HOME"]
                ).resolve() == Path.cwd() / ("." + host)
                result = setup(root, dict(host=host, action="connect"))
                assert result["state"] == "ready", result.get("state")
        if action in ("full", "ask"):
            from lingshu.persona import Persona

            owner = Persona(store)
            owner.switch(action, owner.dashboard()["revision"])
    engine = Session(store).engine()
    event = "合成展览"

    def observe():
        """功能名：按当前时间读取样本。适用条件：前一操作已完成。
        子功能：重读原件和标注。不适用条件：不缓存上次的工作视图。
        """
        when = datetime.now(UTC)
        return engine.snapshot(Horizon(when, when))

    def add(value, token):
        """功能名：登记旧版人物标注。适用条件：资料存在并可核对。
        子功能：走安装件的引擎写入。不适用条件：不手填绑定信息。
        """
        view = observe()
        change = annotate(view, token, value)
        engine.submit(
            (change,), expected=view.head, token=token, known=datetime.now(UTC)
        )
        return change.note.id

    if create:
        now = datetime.now(UTC)
        raw = Note(
            "sample",
            "diary",
            "message",
            "展览登记",
            "小雨在一层集合",
            event,
            now,
            "owner",
        )
        goal = Note(
            "checkbooks", "library", "goal", "清点展品", "分架登记", event, now, "owner"
        )
        engine.submit(
            (Change("add", note=raw), Change("add", note=goal)),
            expected=store.read().head,
            token="begin",
            known=now,
        )
        from dataclasses import replace

        amended = replace(raw, id="amended", body="小雨在二层集合")
        engine.submit(
            (Change("correct", raw.id, amended),),
            expected=store.read().head,
            token="amend",
            known=datetime.now(UTC),
        )
        a = add(Person("合成甲", "校对", ("甲老师",)), "first")
        b = add(Person("合成乙", "签收", ()), "second")
        add(Relation(a, b, "协作", event, True, ("amended",)), "relation")
        add(Experience(a, "amended", event, "参与", "展览登记"), "experience")
        prior = None
        for day in ("2032-03-05", "2032-03-07"):
            planner.run(
                engine,
                "save_plan",
                dict(
                    target=goal.id,
                    previous=prior,
                    settings=dict(day=day, time="10:30", owner="合成乙"),
                    token="plan-" + day,
                ),
                expected=store.read().head,
                now=datetime.now(UTC),
            )
            prior = store.read().commits[-1].changes[0].note.id
    view = observe()
    net = Network(view)
    board = planner.Board(view)
    assert "sample" in view.editions and view.live["amended"].body == "小雨在二层集合"
    assert (
        len(net.people) == 2
        and len(net.relations[event]) == 1
        and "checkbooks" in board.plans
    )
    records = [c.note.id for r in store.read().commits for c in r.changes if c.note]
    print(
        json.dumps(
            dict(
                version=expected,
                head=view.head,
                records=records,
                people=sorted(net.people),
                links=sorted(net.relations[event]),
                batches=len(store.read().commits),
            )
        )
    )


if __name__ == "__main__":
    sample(Path(sys.argv[1]).resolve(), *sys.argv[2:])
