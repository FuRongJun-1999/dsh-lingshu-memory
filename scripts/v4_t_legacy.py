"""0.12.1 原版编解码、迁入计划与持有人明确选定后的副本。只准合成资料。"""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import runpy
import sys
import tarfile
from lingshu.adapters.persona_materials import notes
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_feedback import tools

SHA = "02f009efa048aeda12fef7d574a4844e550cd1a847fc2a90d0c31b9a2dc397ed"


def transfer(folder, package):
    """功能名：检查旧版节点副本。适用条件：公开归档摘要一致。
    子功能：原版编解码、冻结计划、明确归属与暂缓。不适用条件：不访问旧服务和实际资料。
    """
    assert sha256(package.read_bytes()).hexdigest() == SHA
    module = folder / "old_nodefile.py"
    with tarfile.open(package) as tar:
        source = tar.extractfile("package/md_cg/nodefile.py")
        module.write_bytes(source.read())
    codec = runpy.run_path(str(module))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    from test_managed_import import Trial
    from lingshu.plugins.legacy_authority import record_id

    sample = Trial()
    sample.setUp()
    try:

        def make(name, body, **extra):
            """功能名：固定模拟归属。适用条件：合成副本。子功能：原库编解码。不适用条件：不仿造真实许可。"""
            attrs = dict(
                sample.old,
                id=name,
                sensitivity="internal",
                layer="knowledge",
                protected=False,
                title="展览",
                created_at=123,
                role="user",
            )
            attrs.update(extra)
            raw = codec["dumps"](attrs, body)
            check, content = codec["loads"](raw)
            assert content.strip() == body and check["id"] == name
            sample.put("knowledge/" + name + ".md", raw.encode())
            sample.items.append(
                dict(id=name, sha256=sha256(raw.encode()).hexdigest(), old=sample.old)
            )
            return raw.encode()

        raw = make("meeting", "我的大学同学周扬喜欢摄影。")
        make("held", "我的大学同学沈青喜欢绘画。", protected=True)
        make("unknown", "李明是我的同事。", session="unattributed", owner=None)
        _, info = sample.plan()
        assert info["holds"] == dict(protection=1, unresolved_owner=1), info
        assert sample.account.search()["hits"] == []
        sample.items = sample.items[:1]
        plan, info = sample.plan()
        assert info["status"] == "PLANNED", info
        applied = plan.execute("apply")
        assert applied["written"] == 1 and len(applied["batches"]) == 1
        assert plan.execute("verify")["batches"] == applied["batches"]
        assert plan.execute("apply")["written"] == 0
        (approved,) = sample.account.search()["hits"]
        assert (approved["verification"], approved["origin"], approved["use"]) == (
            "unverified",
            "legacy",
            "reference_only",
        )
        assert not sample.foreign.search()["hits"]
        assert sample.account.original(record_id("domain", "meeting"))["raw"] == raw
        assert (sample.root / "knowledge/meeting.md").read_bytes() == raw
        return approved["content"]
    finally:
        sample.doCleanups()


def main():
    """功能名：双端复核获准副本。适用条件：临时环境。子功能：查人物、原文、转述和隔离。不适用条件：不把安装当作导入。"""
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--legacy", type=Path, required=True)
    args = parser.parse_args()
    assert __debug__ and os.environ.get("CUDA_VISIBLE_DEVICES") == "-1"
    with TemporaryDirectory(prefix="ls-old-test-") as temp:
        folder = Path(temp)
        approved = transfer(folder, args.legacy)
        root = folder / "blank"
        owner = Persona(open_instance(root, create=True))
        assert not owner.local("directory", dict(kind="people"))["items"]
        # 合成持有人另行选择这一份供试验人格查证。不代表默认的自动导入。
        (rid,) = notes(owner, [("library", "展览", approved)], "获准的合成副本")
        with tools(args, root, association=True) as send:
            assert send("memory_status")["mode"] == "ask"
            data = send("recall", kind="people")
            (card,) = data["items"]
            assert (
                card["name"] == "周扬"
                and "李明" not in str(data)
                and "沈青" not in str(data)
            )
            (detail,) = send(
                "recall", kind="people", target=card["id"], entry=card["id"]
            )["items"]
            (proof,) = detail["cards"][0]["basis"]
            assert proof["id"] == rid and proof["content"] == approved
            assert detail["entries"] and all(
                r["origin"] == "third_party"
                and not r["verified"]
                and r["kind"] != "relation"
                for r in detail["entries"]
            )
            assert not owner.local("directory", dict(kind="portrait_map"))["links"]
            print(
                "PASS 0.12.1 exact reader + consent + converted 1, held 2, idempotent, distinct authorized copy only, no promoted relationship"
            )


if __name__ == "__main__":
    main()
