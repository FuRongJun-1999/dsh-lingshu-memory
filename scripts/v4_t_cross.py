"""跨助手串行联验。只在新建的临时实例中使用合成原件。"""

import argparse
from pathlib import Path
import os
from tempfile import TemporaryDirectory

from lingshu.persona import Persona
from lingshu.adapters.instance import open_instance
from scripts.v4_feedback import tools


def main():
    """功能名：复核同一人格在两款助手上的资料和会话边界。适用条件：本机隔离的真实宿主。
    子功能：分别重启并核对身份、姓名、私有线索及授权协作。不适用条件：不改用户助手，不发送模型请求。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请启用断言并禁用 GPU")
    parser = argparse.ArgumentParser()
    for option in ("node", "dsh", "codex"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--bundle", type=Path)
    dsh = parser.parse_args()
    codex = argparse.Namespace(**{**vars(dsh), "dsh": None})
    with TemporaryDirectory(prefix="t-cross-") as folder:
        root = Path(folder) / "persona"
        owner = Persona(open_instance(root, create=True))
        with tools(dsh, root) as write:
            first = write("memory_status")
            assert first["mode"] == "ask"
            owner.switch("full", 0)
            public = write(
                "remember",
                title="展览",
                content="我的同事柳青负责海报设计。",
                matter="春展",
            )
            secret = write(
                "remember",
                title="会话私有",
                content="我的同事唐明别名小唐，住在青岛。",
                area="session",
            )
            assert public["status"] == secret["status"] == "saved"
            (shared,) = write("recall", kind="people", query="柳青")["items"]
            assert len(write("recall", kind="people")["items"]) == 2
        with tools(codex, root) as work:
            current = work("memory_status")
            assert (
                current["mode"] == "full" and current["chat_code"] != first["chat_code"]
            )
            assert current["persona"] == first["persona"]
            same = work("recall", kind="people", cross=True)
            assert len(same["items"]) == 1 and same["items"][0]["id"] == shared["id"], (
                same
            )
            assert same["organizing"]["total"] == 1
            assert all(
                word not in str(same) for word in ("唐明", "小唐", "青岛", secret["id"])
            )
            assert not work("recall", kind="people", query="小唐", cross=True)["items"]
            assert not work("recall", kind="people", cross=False)["items"]
            # 完全访问下仍需明示跨会话和理由。自动生成的人物与原有卡都遵守这个边界。
            for attempt in (
                dict(part="person_info", person=shared["id"], topic="岗位核对"),
                dict(
                    part="experience",
                    person=shared["id"],
                    topic="准备物料",
                    role="海报组",
                ),
            ):
                before = owner.store.read().head
                for absent in ({}, {"cross": True}):
                    result = work(
                        "remember",
                        origin="user",
                        basis=[public["id"]],
                        **attempt,
                        **absent,
                    )
                    assert result["status"] == "rejected", result
                    assert result["reason"] == (
                        "reason" if absent else "collaboration"
                    ), result
                assert owner.store.read().head == before
            print(
                "PASS T8.6 cross-work automated contact attachments require permission and reason; original unchanged"
            )
            changed = work(
                "update_memory",
                target=public["id"],
                title="展览",
                content="我的同事柳青负责海报印制。",
                reason="海报组核对了分工",
                cross=True,
            )
            assert changed["status"] == "saved", changed
            assert (
                work(
                    "remember",
                    title="另一窗口",
                    content="我的同学彭冰爱吃西瓜。",
                    area="session",
                )["status"]
                == "saved"
            )
        with tools(dsh, root) as review:
            visible = review("recall", kind="people", target=shared["id"], cross=True)
            assert "海报印制" in str(visible) and "海报设计" not in str(visible), (
                visible
            )
            assert "彭冰" not in str(review("recall", kind="people", cross=True))
            owner.switch("ask", 1)
        with tools(codex, root) as check:
            assert check("memory_status")["mode"] == "ask"
            assert "海报印制" in str(
                check("recall", kind="people", target=shared["id"], cross=True)
            )
        print(
            "PASS T8.6 shared persona, four starts, permission round trip, stable contact, collaboration, private aliases, filtered totals"
        )


if __name__ == "__main__":
    main()
