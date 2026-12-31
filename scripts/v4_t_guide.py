"""T9.3 在隔离的两个助手中运行工程指南的三句话。"""

from argparse import ArgumentParser, Namespace
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_association import approve
from scripts.v4_feedback import tools
from scripts.v4_s_views import screen


def exercise(args, example, second, question):
    """功能名：实测文档三句话。适用条件：独立的本机助手和合成资料。
    子功能：只送普通正文，检查单次批准、名录、原件、同名与场合。不适用条件：不测试生成模型如何措辞。
    """
    with TemporaryDirectory(prefix="contact-guide-") as folder:
        root = Path(folder) / "demo"
        owner = Persona(open_instance(root, create=True))
        with tools(args, root, association=True) as send, screen(owner) as page:
            assert send("memory_status")["mode"] == "ask"
            row = send("remember", title="同学爱好", content=example)
            assert row["status"] == "pending", row
            assert not send("recall", kind="people")["items"]
            (draft,) = owner.dashboard()["pending"]
            assert "张伟" in str(draft["preview"])
            approve(page, example)
            page.locator("#rail [data-id=contacts]").click()
            people = page.locator("[data-pc-list] [data-pc-person]")
            expect(people).to_have_count(1)
            expect(people).to_contain_text("张伟")
            people.click()
            details = page.locator("[data-pc-detail]")
            expect(details).to_contain_text("摄影")
            details.get_by_role("button", name="查看原件", exact=True).first.click()
            expect(details).to_contain_text(example)
            assert not owner.dashboard()["pending"]
            again = send("remember", title="北京来信", content=second)
            assert again["status"] == "pending"
            assert len(send("recall", kind="people")["items"]) == 1
            approve(page, second)
            page.locator("#rail [data-id=contacts]").click()
            expect(people).to_have_count(2)
            assert not owner.dashboard()["pending"]
            rows = send("recall", kind="people", query="张伟")
            assert rows["ambiguous"] and len({r["id"] for r in rows["items"]}) == 2
            hint = send("recall", kind="associate", cue=question)
            assert "摄影" in str(hint) and "北京" not in str(hint), hint
            assert send("memory_status")["mode"] == "ask"
            print(
                "PASS",
                "DSH" if args.dsh else "Codex",
                "guide examples, plain text, preview, one approval each, source, two namesakes, scoped gift suggestion",
            )


def main():
    """功能名：核对双语门户和工程指导。适用条件：本地完整源码与隔离测试工具。
    子功能：按原文读取示例，逐个打开 DSH、Codex 执行。不适用条件：不访问其他助手配置。
    """
    assert __debug__ and os.environ.get("CUDA_VISIBLE_DEVICES") == "-1"
    p = ArgumentParser()
    for key in ("node", "dsh", "codex", "bundle", "portal"):
        p.add_argument("--" + key, type=Path, required=True)
    args = p.parse_args()
    doc = Path(__file__).resolve().parents[1] / "docs/V4_CONTACTS.md"
    prompts = re.findall(r"^[1-3]\. 「([^」]+)」", doc.read_text("utf8"), re.MULTILINE)
    assert len(prompts) == 3
    assert prompts[0].rstrip("。") in (args.portal / "V4_TRIAL.md").read_text("utf8")
    assert "1.1.2-contacts.png" in (args.portal / "V4_TRIAL.en.md").read_text("utf8")
    for dsh in (args.dsh, None):
        exercise(Namespace(**{**vars(args), "dsh": dsh}), *prompts)


if __name__ == "__main__":
    main()
