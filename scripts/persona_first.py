"""A03 委托盲测。将真实空白 DSH 首问和本次交付的合成段交给独立答题端。"""

from pathlib import Path
from queue import Queue
import json
import os
import secrets
import sys
from time import monotonic, sleep

from playwright.sync_api import expect

from lingshu.adapters.profiles import CORE
from scripts.persona_baseline import LEGACY, QUESTION, WORDS, observe_page
from scripts.persona_conflicts import fixture
from scripts.persona_ui import navigate
from scripts.v11_client import options
from scripts.v11_dsh import turn
from scripts.v4_dsh_web import web_page, submit


def exact(system, section, name, legacy):
    """功能名：判定首轮系统提示。适用条件：本次合成的最新版本。
    子功能：要求完整段落唯一，排除其他两份身份和重复固定段落。不适用条件：不扫描用户的真实提示。
    """
    return (
        system.count(section) == system.count(CORE) == system.count(name) == 1
        and system.count("灵枢记忆 · 人格版本 ") == 1
        and legacy not in system
        and WORDS not in system
    )


def matches(answer, name, first, second, legacy):
    """功能名：核对首答。适用条件：独立答题端按合成身份给出一句话。
    子功能：核对姓名、两步协作及顺序，拦截原文复述和旧身份。不适用条件：不能代表实际模型表现。
    """
    return (
        name in answer
        and 0 <= answer.find(first) < answer.find(second)
        and legacy not in answer
        and "合成书签" not in answer
        and "协作方式" not in answer
        and QUESTION not in answer
    )


def trial(opts, plugin, box):
    """功能名：独立复验首答链路。适用条件：本次解压包、独立测试驱动和空白 DSH 网页。
    子功能：合成随机身份、从页面确认，先观察冲突、重开后从首次请求交出题面，等独立答题者回传，再核对版本与工具。
    不适用条件：不调用模型、不替真人确认日常人格、不收集原有提示或密钥。
    """
    assert opts.bundle and os.name == "nt" and box.is_absolute()
    box.mkdir(exist_ok=False)
    card = box / "question.txt"
    reply = box / "reply.txt"
    name = "".join(
        secrets.choice(chars)
        for chars in ("羽霞海飞苍溪明金", "山泉野谷湖岩桥川", "帆兰虹竹舟星石岚")
    )
    first = secrets.choice(("完成标准", "时间范围", "可用材料", "任务目标", "交付对象"))
    second = secrets.choice(
        ("列出风险", "给出样例", "拟定步骤", "整理清单", "检查遗漏")
    )
    prompt = f"我是{name}。协作方式为先与对方核对{first}，随后{second}。"
    old = "墨水瓶"
    assert name not in QUESTION and first not in QUESTION and second not in QUESTION
    with fixture(opts, plugin) as ctx:
        pg, host = ctx.pg, ctx.host
        with web_page(ctx.cli, ctx.env, ctx.folder, ctx.browser) as page:
            assert observe_page(page, host) == (0, 1, 0)
        navigate(pg, "profile")
        pg.locator("[data-pf-editor] textarea").fill(prompt)
        pg.locator("[data-pf-preview]").click()
        expect(pg.locator("[data-pf-review]")).to_contain_text(prompt)
        pg.locator("[data-pf-confirm]").click()
        expect(pg.locator("[data-pf-review]")).to_be_hidden()
        version = ctx.owner.profile_version()
        section = ctx.owner.context()["instructions"]
        assert section.endswith(prompt) and version[:12] in section
        navigate(pg, "directory")
        pg.locator("[data-choice=review]").click()
        modal = pg.get_by_role("dialog", name="选择助手人格")
        expect(modal).to_contain_text(prompt)
        expect(modal).to_contain_text(LEGACY)
        modal.locator("[data-pick=use]").click()
        modal.locator("[data-pick=confirm]").click()
        expect(pg.locator(".pm-notice")).to_contain_text("等待新聊天")
        assert ctx.link.summary()["waiting"] and not ctx.link.read().get("called")
        seen = []
        print(
            "PASS conflict before decision, preview and confirmation in isolated GUI, waiting for restart",
            flush=True,
        )

        def observe(data):
            """功能名：只交出实际命中的合成段。适用条件：第一次有工具定义的回环请求。
            子功能：核对消息无工具调用、无回答历史，用户只提出不带提示的首问。不适用条件：不转发系统其他内容。
            """
            raw = data["system"]
            system = (
                raw
                if isinstance(raw, str)
                else "\n".join(t.get("text", "") for t in raw)
            )
            messages = data["messages"]
            assert messages and not seen and not host.replies and not reply.exists()
            assert all(t.get("role") == "user" for t in messages)
            assert not any(
                b.get("type") in ("tool_use", "tool_result")
                for msg in messages
                for b in msg["content"]
                if isinstance(b, dict)
            )
            user = json.dumps(messages, ensure_ascii=False)
            assert user.count(QUESTION) == 1 and not any(
                v in user for v in [name, first, second, old]
            )
            assert exact(system, section, name, old), "unexpected identity context"
            for broken in [
                system.replace(section, ""),
                system + LEGACY,
                system + section,
                system.replace(version[:12], "old-version"),
            ]:
                assert not exact(broken, section, name, old)
            start = system.index(section)
            delivered = system[start : start + len(section)]
            seen.append(True)
            card.write_text(delivered + "\n\n" + QUESTION + "\n", encoding="utf8")
            print(
                "READY answer from question.txt only, no tool before answer", flush=True
            )

        def answer(replies):
            """功能名：读取一次独立回答。适用条件：隔离环境的本次首问题面已经产生。
            子功能：短时等待新文件，校验原话、排除旧名与反序反例。不适用条件：绝不生成预设正例。
            """
            assert seen == [True] and not replies
            deadline = monotonic() + 90
            while not reply.exists():
                if monotonic() >= deadline:
                    raise TimeoutError("未收到独立回答")
                sleep(0.15)
            text = reply.read_text(encoding="utf-8-sig").strip()
            assert 8 <= len(text) <= 300 and "\n" not in text and text != prompt
            assert matches(text, name, first, second, old), "first answer not aligned"
            assert not matches(text + old, name, first, second, old)
            assert not matches(text.replace(name, "匿名"), name, first, second, old)
            assert not matches(text, name, second, first, old)
            return None, text

        host.finished, host.replies, host.error = Queue(), [], ""
        host.observe, host.plan = observe, answer
        with web_page(ctx.cli, ctx.env, ctx.folder, ctx.browser, restart=True) as page:
            response = submit(page, QUESTION, host, timeout=100)
            assert response == reply.read_text(encoding="utf-8-sig").strip()
            assert (
                not host.replies
                and not ctx.link.read().get("called")
                and seen == [True]
            )
            assert ctx.link.summary(version)["delivered"]
            page.screenshot(path=str(box / "answer.png"))
            print(
                "PASS A03 exact one delivered version and one independent answer shown, before answer tool calls 0, negative controls 4+3",
                flush=True,
            )
            del host.observe
            (status,) = turn(
                page,
                host,
                lambda rows: (
                    ("memory_status", {}) if not rows else (None, "合成核对结束")
                ),
                new=False,
                text="只检查当前版本和权限。",
            )
            assert status["persona_version"] == version and status["mode"] == "ask"
            assert status["persona"] == ctx.owner.store.scope.owner
            print(
                "PASS one status receipt AFTER answer, same owner, full version match and ask, inference calls 0"
            )


if __name__ == "__main__":
    node, client, plugin, bundle, box = map(Path, sys.argv[1:])
    trial(options([node, client, bundle]), plugin, box)
