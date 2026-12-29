"""用真实 DSH 客户端重现 1.0.10 六项缺口，比较持久化结果。"""

import hashlib
import json
import os
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.plugins import contact_example
from lingshu.plugins.contact_records import Relation, records
from lingshu.plugins.planner import Board
from scripts import v4_safety_dsh as wire


def baseline(node: Path, client: Path, release: Path) -> None:
    """功能名：重建基线和回退样本。适用条件：官方 1.0.10 Windows 安装件，隔离 CPU 环境。
    子功能：核验版本、加载七工具、复现缺口、核对关系原件与历史。不适用条件：不运行模型，不处理用户资料。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请在隔离 CPU 验收环境中运行")
    with tempfile.TemporaryDirectory(prefix="dsh-chat-entry-") as temp:
        where = Path(temp)
        assert (
            hashlib.sha256(release.read_bytes()).hexdigest()
            == "8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a"
        )
        with zipfile.ZipFile(release) as z:
            assert all(
                (where / name).resolve().is_relative_to(where) for name in z.namelist()
            )
            z.extractall(where)
        bundle = where / release.stem
        root = where / "store"
        holder = Persona(open_instance(root, create=True))
        opts = SimpleNamespace(node=node, client=client, bundle=bundle)
        version = json.loads(
            (client / "node_modules/@deepseek-ai/dsh/package.json").read_bytes()
        )["version"]
        print("1.0.10", "DSH", version)
        bridge = wire.BRIDGE.replace(
            "const reply = await tool.execute",
            """if (args.__only_spec) {
              send({desc:tool.description,required:tool.parameters?.required||[],parts:tool.parameters?.properties?.part?.enum||[]});continue;
            }
            const reply = await tool.execute""",
        )

        with patch.object(wire, "BRIDGE", bridge), wire.connector(opts, root) as call:
            assert call("memory_status")["mode"] == "ask"
            first = call("identity", task="设计手账")
            second = call("identity", task="装订样本")
            assert first["conversation"] != second["conversation"]
            both = [
                call(
                    "remember",
                    conversation=chat["conversation"],
                    title="题签",
                    content="合成印张",
                )
                for chat in (first, second)
            ]
            assert len(holder.dashboard()["pending"]) == 2 and all(
                x["status"] == "pending" for x in both
            )
            current = call("memory_status", conversation=first["conversation"])
            assert "hint" not in second and "task" not in current
            print(
                "1183 RED same connection two tasks -> distinct, pending=2, notice absent, check with credential alone=",
                current.get("reason", "not provided"),
            )
            print(
                "1183 restore solely with original ->",
                call("identity", conversation=first["conversation"])["task"]
                == first["task"],
            )
            spec = call("remember", __only_spec=True)
            answer = call(
                "remember",
                conversation=first["conversation"],
                part="plan",
                title="复核版面",
                content="准备合成纸样",
            )
            print(
                "1182 RED remember parts=",
                spec["parts"],
                "plan result=",
                answer.get("status"),
                answer.get("reason"),
            )
            assert "plan" not in spec["parts"] and answer.get("status") in [
                "invalid_request",
                "rejected",
            ]
            assert len(holder.dashboard()["pending"]) == 2
            alternative = call(
                "remember",
                conversation=first["conversation"],
                part="library",
                area="work",
                title="复核版面",
                content="准备合成纸样",
            )
            only = next(
                v for v in holder.dashboard()["pending"] if v["id"] == alternative["id"]
            )
            assert holder.decide(only["id"], only["stamp"], True)["status"] == "saved"

            now = datetime.now(UTC)
            view, _ = holder.engine.schedule_view(
                expected=holder.store.read().head, now=now
            )
            assert (
                view.live[alternative["id"]].kind == "claim"
                and alternative["id"] not in Board(view).notes
            )
            print(
                "1182 ordinary note saved -> claim, missing from planner. Original two requests still pending."
            )

            token = first["conversation"]
            pending = both[0]["id"]
            for issue, name, args in [
                (
                    1184,
                    "update_memory",
                    dict(target=pending, title="题签", content="补记合成印张"),
                ),
                (1179, "forget", dict(target=pending)),
                (
                    1178,
                    "remember",
                    dict(part="person", name="沈青", caption="合成修复师"),
                ),
                (
                    1171,
                    "update_memory",
                    dict(
                        target=alternative["id"],
                        title="改归借书柜",
                        content="合成",
                        event="借书柜",
                    ),
                ),
                (
                    1171,
                    "update_memory",
                    dict(
                        target=alternative["id"],
                        title="改名",
                        content="合成",
                        rename="纸样柜",
                    ),
                ),
            ]:
                old = holder.store.read().head
                result = call(name, conversation=token, **args)
                assert result.get("status") in ("rejected", "invalid_request"), (
                    name,
                    issue,
                )
                assert old == holder.store.read().head
                print(
                    "RED",
                    issue,
                    name,
                    result.get("reason", "invalid_request"),
                    "no commit",
                )
            assert len(holder.dashboard()["pending"]) == 2
            contact = call(
                "remember",
                conversation=token,
                part="contacts",
                title="沈青",
                content="合成修复师",
            )
            item = next(
                a for a in holder.dashboard()["pending"] if a["id"] == contact["id"]
            )
            assert holder.decide(item["id"], item["stamp"], True)["status"] == "saved"
            v, _ = holder.engine.schedule_view(
                expected=holder.store.read().head, now=datetime.now(UTC)
            )
            assert (
                v.live[contact["id"]].part == "contacts"
                and v.live[contact["id"]].kind == "profile"
            )
            assert "person" not in spec["parts"]
            print("1178 RED contacts returns profile only, no person option")
            print(
                "PASS confirmed 6 official limitations; two untouched drafts; seven DSH tools"
            )
            contact_example.load_example(
                holder.engine,
                expected=holder.store.read().head,
                token="show",
                now=datetime.now(UTC),
            )
            data = dict(conversation=token, title="任务资料", content="样纸一号")
            first_note = call("remember", **data)
            draft = next(
                row
                for row in holder.dashboard()["pending"]
                if row["id"] == first_note["id"]
            )
            assert holder.decide(draft["id"], draft["stamp"], True)["status"] == "saved"
            correction = call(
                "update_memory",
                **{**data, "content": "样纸二号", "target": first_note["id"]},
            )
            draft = next(
                row
                for row in holder.dashboard()["pending"]
                if row["id"] == correction["id"]
            )
            assert holder.decide(draft["id"], draft["stamp"], True)["status"] == "saved"
        before = holder.store.read().head
        reopened = Persona(open_instance(root))
        assert reopened.store.read().head == before
        view, _ = reopened.engine.schedule_view(expected=before, now=datetime.now(UTC))
        links = [r for _, _, r, _ in records(view) if isinstance(r, Relation)]
        assert len(links) == 7 and all(r.evidence[0] in view.live for r in links)
        assert first_note["id"] in view.editions
        assert correction["id"] in view.live
        assert (
            len(reopened.dashboard()["pending"])
            == len(reopened.dashboard()["conversations"])
            == 2
        )
        print(
            "PASS reopened facts, relationship count",
            len(links),
            "two versions, two pending, two sessions, head",
            before,
        )


if __name__ == "__main__":
    baseline(*map(Path, sys.argv[1:]))
