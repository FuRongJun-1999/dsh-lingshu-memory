"""用原有测试夹具交叉验收两种导入、交接、只读清单复核和关系图试迁。"""
from contextlib import contextmanager
from pathlib import Path
import json
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("请启用断言后再运行原生互验")

if __package__:
    from .verify_native_workflows import ROOT, canonical
else:
    from verify_native_workflows import ROOT, canonical
from test_graph_stage import GraphStage
from test_legacy_import import SourceCopy, Transfers
from test_legacy_handoff import HandoffChecks
from test_managed_import import Trial
from lingshu.adapters import frozen, managed_batches
from lingshu.adapters.journal import LOCAL_SCOPE
from lingshu.kernel.ledger import Ledger
from lingshu import import_run, legacy_plan, legacy_history, legacy_network, graph_stage
from lingshu.managed_import import examine


@contextmanager
def sample(cls):
    """功能名：建立隔离夹具。适用条件：原版测试。子功能：自动回收临时目录。不适用条件：现有资料。"""
    case = cls()
    try:
        case.setUp()
        yield case
    finally:
        case.doCleanups()


def tool(*args, code=0):
    """功能名：调用原生命令。适用条件：临时副本。子功能：核对退出码和输出。不适用条件：生产命令。"""
    proc = subprocess.run([str(EXE), *map(str, args)], capture_output=True, timeout=60)
    assert proc.returncode == code, (args[:2], proc.returncode, proc.stderr, proc.stdout[:500])
    assert not proc.stderr, proc.stderr
    return json.loads(proc.stdout)


def inputs(c, mark="--digest"):
    """功能名：选定清单。适用条件：合成输入。子功能：独立配对摘要。不适用条件：修改清单。"""
    return ["--root", c.root, "--manifest", c.manifest, mark, c.inputs[2]]


def personal(c, cmd, ticket=None, code=0):
    """功能名：单范围导入。适用条件：已有批准单。子功能：传递预演票据。不适用条件：跨账户。"""
    args = ["--home", c.home, *inputs(c), "--approval", c.approval, "--approval-digest", c.args[-1]]
    if ticket:
        args.extend(["--ticket", ticket])
    return tool("legacy-import", cmd, *args, code=code)


def observe(args, cmd, *other, code=0):
    """功能名：核对首批和后续版本。适用条件：带票据。子功能：状态、撤回与交接。不适用条件：替换原文。"""
    home, scope, ticket = args
    return tool("legacy-import", cmd, "--home", home, "--ticket", ticket, "--scope", scope, *other, code=code)


def verify_personal():
    """功能名：验收单范围导入。适用条件：合成副本及测试授权。
    子功能：交叉回读、重复操作、后续版本与中断续写。不适用条件：真实 DSH。
    """
    with sample(SourceCopy) as c:
        b = c.batch(12)
        args = c.home, b.scope, b.ticket
        plan = personal(c, "plan")
        assert plan["ticket"] == b.ticket and not c.folder.exists()
        assert personal(c, "apply", "0" * 64, 1)["status"] == "BLOCK" and not c.folder.exists()
        assert personal(c, "apply", b.ticket)["written"] == 12
        assert c.lookup("第8组", indexed=True)[0]["part"] == "diary"
        for cmd in ("resume", "verify", "apply"):
            assert personal(c, cmd, b.ticket) == import_run.transfer(b, cmd, b.ticket)
        assert observe(args, "status") == import_run.status(*args)
        assert observe(args, "rollback")["written"] == 12
        assert not c.lookup()
        assert observe(args, "rollback") == import_run.rollback(*args)
        assert personal(c, "dry-run", code=2)["issues"] == {"occupied": 1}
    with sample(Transfers) as c:
        b = c._interrupted_open()
        tmp = c.folder / "journal.json.b_0200cc.tmp"
        original = Ledger(LOCAL_SCOPE).dump().encode()
        tmp.write_bytes(original)
        args = c.home, b.scope, b.ticket
        assert observe(args, "status") == import_run.status(*args)
        assert personal(c, "resume", b.ticket)["written"] == 2
        assert tmp.read_bytes() == original
        assert import_run.transfer(b, "verify", b.ticket)["written"] == 0
        assert import_run.rollback(*args)["written"] == 2
        assert observe(args, "status")["phase"] == "rolled_back"
    with sample(Transfers) as c:
        b = c._interrupted_open()
        args = c.home, b.scope, b.ticket
        assert observe(args, "rollback")["status"] == "CANCELLED"
        assert observe(args, "status") == import_run.status(*args)
    with sample(HandoffChecks) as c:
        c._later("extra-1")
        c._later("extra-2", token="quiet")
        status = observe(c.params, "status")
        assert status == import_run.status(*c.params)
        for n in (1, 2):
            out = observe(c.params, "handoff", "--head", status["head"], "--start", n, "--limit", 1)
            assert out == import_run.handoff(*c.params, status["head"], start=n, limit=1)
            assert "交接原文" not in canonical(out)
        assert observe(c.params, "rollback", code=1)["status"] == "BLOCK"
        assert len(c.store.read().commits) == 3


def managed(c, mode, *extra, code=0):
    """功能名：受管命令。适用条件：试迁账户。子功能：复用批准单。不适用条件：真实受众。"""
    args = ["--home", c.home, "--account", "home", "--subject", "owner", "--session", "a"]
    if mode != "rollback":
        args.extend([*inputs(c, "--sha256"), "--approval", c.approval,
                     "--approval-sha256", c.args[-1], "--batch-size", "3"])
    return tool("managed-import", mode, *args, *extra, code=code)


def verify_managed():
    """功能名：受管跨版本验收。适用条件：本地测试库。
    子功能：分批、整单可见、撤销、原文字节和后续审批。不适用条件：接管线上账户。
    """
    for start in ("native", "old"):
        with sample(Trial) as c:
            for index in range(10):
                c.node(f"ref-{index}", layer=("contextual", "structural", "knowledge")[index % 3])
            c.put("_audit.jsonl", b'{"op":"add","id":"ref-0","t":70}\n')
            plan, info = c.plan(batch_size=3)
            assert tool("managed-import", "inspect", *inputs(c, "--sha256")) == examine(frozen.inventory(*c.inputs))[0]
            assert managed(c, "dry-run") == info
            ticket = ["--ticket", plan.ticket]
            if start == "native":
                staged = managed(c, "apply", *ticket, "--stop-after", 2, "--verify-stored")
                assert staged["stored"] == "PENDING"
            else:
                staged = plan.execute("apply", stop_after=2)
            assert staged["written"] == 6
            assert not c.peer.search()["hits"]
            assert managed(c, "verify", *ticket, code=2)["status"] == "RECHECK"
            if start == "old":
                ready = managed(c, "resume", *ticket, "--verify-stored")
                assert ready["stored"] == "MATCHED"
            else:
                ready = plan.execute("resume")
            assert ready["written"] == 4
            assert managed(c, "verify", *ticket) == plan.execute("verify")
            assert managed(c, "apply", *ticket)["written"] == 0
            hits = c.peer.search("展览", limit=100)["hits"]
            assert len(hits) == 10 and not c.foreign.search()["hits"]
            for hit in hits:
                assert c.peer.original(hit["id"])["raw"] == c.originals[hit["id"]]
                assert hit["verification"] == "unverified" and hit["use"] == "reference_only"
            if start == "native":
                item = hits[0]
                c.judge.submit("verify", token="v", expected=item["version"], basis="复核日历",
                               evidence="notice", scope=item["scope"], id=item["id"])
                assert managed(c, "rollback", *ticket, code=2)["status"] == "RECHECK"
                assert managed(c, "verify", *ticket)["later_writes"] == 1
            else:
                assert not managed(c, "rollback", *ticket)["duplicate"]
                assert managed_batches.rollback(c.account, plan.ticket)["duplicate"]
                assert not c.peer.search()["hits"]


def verify_copy():
    """功能名：只读核对。适用条件：独立清单。子功能：对账、试迁与退役。不适用条件：实际切换。"""
    with sample(SourceCopy) as c:
        c.batch(3)
        args = inputs(c)
        files = frozen.inventory(*c.inputs)
        for cmd, report in (("legacy-history", legacy_history.scan(files)[1]),
                            ("legacy-network", legacy_network.inspect(files))):
            assert tool(cmd, *args) == dict(report, manifest_sha256=c.inputs[2])
        plan = tool("legacy-plan", "dry-run", *args, "--batch", 2)
        assert plan == legacy_plan.run("dry-run", *c.inputs, batch=2)
        path = c.lab / "receipt"
        path.write_bytes(legacy_plan.encoded(plan))
        for cmd in ("verify", "review"):
            expected = legacy_plan.run(cmd, *c.inputs, batch=2, receipts=[path])
            assert tool("legacy-plan", cmd, *args, "--batch", 2, "--receipt", path,
                        code=3 if cmd == "review" else 0) == json.loads(legacy_plan.encoded(expected))
    with sample(GraphStage) as c:
        expected = graph_stage.run(c.plan)
        assert tool("graph-stage", c.plan) == expected
        args = ["graph-stage", c.plan, "--vault", c.vault, "--action"]
        staged = tool(*args, "stage")
        assert graph_stage.run(c.plan, "verify", c.vault) == staged
        assert tool(*args, "verify") == staged
        assert tool(*args, "rollback") == graph_stage.run(c.plan, "rollback", c.vault)


if __name__ == "__main__":
    EXE = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".work") as work:
        tempfile.tempdir = work
        verify_personal()
        verify_managed()
        verify_copy()
    print("旧件导入、断点接续、交接、退役及受管库双向回读通过。")
