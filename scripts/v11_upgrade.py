"""1.0.10 正式发行包、真实 DSH 客户端与独立 Windows 启动器的切换联验。"""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import Popen, PIPE
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from lingshu.adapters import renewal, renewal_data
from lingshu.adapters.assistant_document import inspect
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.v4_qa import qa_command, sandbox
from scripts.v4_safety_dsh import connector
from scripts.v11_client import client, options
from scripts.v11_personal import legacy, read_sample
from scripts.v11_recovery import short_name


@contextmanager
def launcher(opts):
    """功能名：建立一次全新桌面环境。适用条件：源码或同源的桌面联验驱动。
    子功能：只传入固定的测试按键名称。不适用条件：启动日常助手或读取用户目录。
    """
    with TemporaryDirectory(prefix="trial110-") as where:
        folder = Path(where)
        command = (
            qa_command(opts.bundle / "灵枢.exe", "renewal")
            if opts.bundle
            else [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "-c",
                "from scripts.windows_qa import isolated_renewal;raise SystemExit(isolated_renewal())",
            ]
        )
        proc = Popen(
            command,
            cwd=folder if opts.bundle else Path(__file__).resolve().parents[1],
            env=sandbox(folder),
            stdin=PIPE,
            stdout=PIPE,
            encoding="utf8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        timer = Timer(210, proc.kill)
        timer.start()
        try:
            base = Path(json.loads(proc.stdout.readline()))
            assert base.resolve().parent == folder.resolve()

            def click(action):
                """功能名：点选本次联验界面。适用条件：临时驱动就绪。
                子功能：收回独立窗口结果。不适用条件：更改工作台配置。
                """
                proc.stdin.write(action + "\n")
                proc.stdin.flush()
                return json.loads(proc.stdout.readline())

            browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or str(
                Path(os.environ["LOCALAPPDATA"]) / "ms-playwright"
            )
            with patch.dict(
                os.environ, dict(sandbox(base), PLAYWRIGHT_BROWSERS_PATH=browsers)
            ):
                yield base, click
            proc.stdin.write("exit\n")
            proc.stdin.flush()
            assert proc.wait(timeout=15) == 0
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
            proc.stdout.close()
            proc.stdin.close()


def settings(base):
    """功能名：读取合成助手设置。适用条件：本次联验专属目录。
    子功能：逐字节核对两个宿主和无关内容。不适用条件：导出真实配置。
    """
    return {
        h: (base / ("." + h) / f).read_bytes()
        for h, f in (("dsh", "cordis.patch.yml"), ("codex", "config.toml"))
    }


def seed(opts, base, root, python, archive, portable):
    """功能名：准备旧版真实写入。适用条件：指定公开 1.0.10 的 wheel 环境和 Windows 压缩包。
    子功能：复用原版配置生成器和实际旧服务创建同名聊天及分区资料。不适用条件：借用日常数据。
    """
    assert archive.name == "lingshu-1.0.10-windows-x64.zip"
    assert (
        sha256(archive.read_bytes()).hexdigest()
        == "8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a"
    )
    with ZipFile(archive) as z:
        assert all(
            (base / name).resolve().is_relative_to(base) for name in z.namelist()
        )
        z.extractall(base)
    old_opts = SimpleNamespace(
        node=opts.node, client=opts.client, bundle=base / archive.stem
    )
    root.parent.mkdir(mode=0o700)
    original = legacy(base, python, "1.0.10", root, "create")
    for h, f, v in (
        ("dsh", "cordis.patch.yml", "# keep-me\n- insert: []\n"),
        ("codex", "config.toml", '# keep-me\n[demo]\nname = "example"\n'),
    ):
        path = base / ("." + h) / f
        path.parent.mkdir(mode=0o700)
        path.write_bytes(v.encode())
    legacy(base, python, "1.0.10", root, "portable" if portable else "setup")
    entry = inspect("dsh", settings(base)["dsh"].decode()).entry
    with connector(old_opts, root, entry=entry) as call:
        assert call("memory_status")["mode"] == "ask"
        a, b = [call("identity", task="展览登记")["conversation"] for _ in range(2)]
        assert a != b
        pending = call(
            "remember", conversation=a, title="旧的申请", content="升级前未批的摘要"
        )
        assert pending["status"] == "pending"
        legacy(base, python, "1.0.10", root, "full")
        ids = {}
        for name, area, chat in (
            ("所有展签", "common", a),
            ("展厅成果", "work", a),
            ("独立甲本", "session", a),
            ("独立乙本", "session", b),
        ):
            note = call(
                "remember",
                conversation=chat,
                title=name,
                content=name + "说明",
                area=area,
            )
            assert note["status"] == "saved"
            ids[name] = note["id"]
        if not portable:
            legacy(base, python, "1.0.10", root, "ask")
    old = legacy(base, python, "1.0.10", root)
    assert old["records"][:9] == original["records"]
    return old_opts, old, (a, b), pending["id"], ids


def browser(url, active):
    """功能名：在升级后的实际工作台按标记查阅。适用条件：独立启动器已打开副本。
    子功能：同名旧工作按聊天分开，任务排期可追溯，人物有旧资料。不适用条件：修改持有人授权。
    """
    from playwright.sync_api import sync_playwright, expect
    from scripts.v4_qa import CPU_BROWSER

    assert url.startswith("http://127.0.0.1:")
    desk = Persona(open_instance(active)).dashboard()
    with sync_playwright() as pw:
        app = pw.chromium.launch(args=CPU_BROWSER)
        try:
            pg = app.new_page(viewport=dict(width=1366, height=880))
            pg.set_default_timeout(7500)
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(url)
            pg.locator(".pr-stats [data-id=identities]").click()
            picker = pg.locator('select[aria-label="按工作筛选"]')
            for name, other in (("独立甲本", "独立乙本"), ("独立乙本", "独立甲本")):
                item = next(i for i in desk["records"] if i["title"] == name)
                picker.select_option("chat." + item["chat_code"])
                expect(pg.locator(".pr-history")).to_contain_text(name)
                expect(pg.locator(".pr-history")).not_to_contain_text(other)
            pg.locator("#rail [data-id=tasks]").click()
            pg.locator('[data-tk-open="checkbooks"]').click()
            pg.locator("[data-tk-dates] summary").click()
            for date in ("2032-03-05", "2032-03-07"):
                expect(pg.locator("[data-tk-dates]")).to_contain_text(date)
            pg.locator("#rail [data-id=contacts]").click()
            expect(pg.locator("[data-pc-list] [data-pc-person]")).to_have_count(2)
            assert not errors, errors
        finally:
            app.close()
    print(
        "PASS browser selects each old conversation separately, two calendar versions and two people",
        flush=True,
    )


def update_original(call, old):
    """功能名：在已开启完全访问的合成样本内接续旧安排。适用条件：新版 DSH 已核对旧记录。
    子功能：更改经办进展和人物备注后保留先前版本、关系和两版日期。不适用条件：审批或修改真实资料。
    """
    from scripts.v11_tasks import card
    from scripts.v11_people import detail

    result = call(
        "update_memory",
        operation="progress",
        target="checkbooks",
        cross=True,
        reason="继续合成清点",
        plan=dict(
            state="active", total=5, done=2, note="清点了两架", next="继续第三架"
        ),
    )
    assert result["status"] == "saved", result
    plan = card(call, "checkbooks")
    assert (
        plan["schedule_version"] == old["records"][8]
        and plan["history"][-1]["note"] == "清点了两架"
    )
    target = old["people"][0]
    revised = call(
        "update_memory",
        target=target,
        operation="edit_person",
        caption="新版备注",
        reason="补充说明",
        cross=True,
    )
    assert revised["status"] == "saved", revised
    person = detail(call, target)
    assert (
        len(person["cards"][0]["editions"]) == 2
        and "新版备注" in str(person)
        and "协作" in str(person)
    )
    print(
        "PASS updated the original task and person, retained schedule, historical versions and link",
        flush=True,
    )


def identities(opts, active, old, chats, pending, ids, expected):
    """功能名：核验旧会话的隔离与查阅方式。适用条件：已进入升级副本。
    子功能：核对原会话凭据、共同资料、跨工作检索、新聊天和旧待审。不适用条件：身份合并或透露凭据。
    """
    holder = Persona(open_instance(active))
    dash = holder.dashboard()
    assert (
        len(dash["conversations"]) == 2
        and len({c["sid"] for c in dash["conversations"]}) == 2
    )
    assert len({c["chat_code"] for c in dash["conversations"]}) == 2
    assert [p["id"] for p in dash["pending"]] == [pending]
    assert {r["id"] for r in dash["records"]} >= set(ids.values())
    for own, other in (("独立甲本", "独立乙本"), ("独立乙本", "独立甲本")):
        token = chats[int(own == "独立乙本")]
        with connector(opts, active) as call:
            assert call("identity", conversation=token)["task"] == "展览登记"
            assert own in str(call("recall", conversation=token, query=own))
            assert other not in str(
                call("recall", conversation=token, query=other, cross=True)
            )
    raw = settings(active.parents[3])
    for host in ("dsh", "codex"):
        doc = inspect(host, raw[host].decode())
        assert (
            doc.managed
            and "keep-me" in doc.base
            and doc.entry["args"][-1] == str(active)
        )
    entry = inspect("dsh", raw["dsh"].decode()).entry
    with client(opts, active, entry=entry) as call:
        assert call("memory_status")["mode"] == expected
        new = call("identity")
        assert new["chat_code"] not in [c["chat_code"] for c in dash["conversations"]]
        assert "所有展签" in str(call("recall", query="所有展签"))
        assert "展厅成果" not in str(call("recall", query="展厅成果"))
        assert "展厅成果" in str(call("recall", query="展厅成果", cross=True))
        for secret in ("独立甲本", "独立乙本", "升级前未批的摘要"):
            assert secret not in str(call("recall", query=secret, cross=True))
        assert (
            call("memory_status", receipt=pending, include_draft=True)["receipt"][
                "status"
            ]
            == "unknown"
        )
        assert call("identity", task="展览登记")["status"] == "rejected"
        read_sample(call, old)
        if expected == "full":
            update_original(call, old)
        changed = call("remember", title="新版本初稿", content="新版独立的新内容")
        assert changed["status"] == ("saved" if expected == "full" else "pending")
        assert call("identity")["chat_code"] == new["chat_code"]
    print(
        "PASS two same-name old conversations separated, old receipts isolated, explicit cross, new host automatic",
        flush=True,
    )
    return changed["id"]


def verify(opts, python, archive, portable, *, short=False):
    """功能名：验证从 1.0.10 双向切换。适用条件：全新临时用户和一套 DSH。
    子功能：取消、保留原件、恢复接入和完整副本重选。不适用条件：真实持有人操作计时。
    """
    expected = "full" if portable else "ask"
    with launcher(opts) as (base, click):
        root = base / "Lingshu/default"
        old_opts, old, chats, pending, ids = seed(
            opts, base, root, python, archive, portable
        )
        if short:
            alternate = short_name(base) / "Lingshu/default"
            assert alternate.samefile(root) and alternate != root
            previous = renewal.preview(root)
            assert len(previous["links"]["moves"]) == 2 and not previous["links"]["held"]
            assert renewal.preview(alternate) == previous
            root = alternate
            print("PASS long and short names select the same DSH and Codex connections", flush=True)
        before = settings(base)
        prior = renewal_data.stamp(root)
        try:
            open_instance(root)
        except Rejected as exc:
            assert str(exc) == "older_instance"
        else:
            raise AssertionError("旧版原件可直接写入")
        abort = click("deny")
        assert not abort["opened"] and len(abort["review"]) == 1, abort
        assert (
            before == settings(base)
            and prior == renewal_data.stamp(root)
            and renewal.status(root) is None
        )
        result = click("start")
        assert result["opened"] and result["review"] == abort["review"], result
        assert all(
            k in str(result["review"])
            for k in (
                "2 个会话",
                "待处理 1",
                "DSH",
                "Codex",
                "完全访问" if portable else "人类批准",
            )
        )
        phase, dest = renewal.status(root)
        assert phase == "active" and renewal_data.stamp(dest / "original") == prior
        assert old == legacy(base, python, "1.0.10", dest / "original")
        active = dest / "instance"
        if short:
            assert renewal.origin(active).samefile(root)
            assert renewal.status(root.resolve(strict=True)) == (phase, dest)
        else:
            assert renewal.origin(active) == root
        try:
            open_instance(root, allow_legacy=True)
        except Rejected as exc:
            assert str(exc) == "upgrade_frozen"
        else:
            raise AssertionError("旧版未冻结")
        assert not click("stop")["opened"]
        again = click("start")
        assert (
            again["opened"]
            and not again["review"]
            and renewal.status(root) == ("active", dest)
        ), again
        print(
            "PASS cancel, automatic switch DSH & Codex, isolated backup, frozen original, restart",
            expected,
            flush=True,
        )
        new_id = identities(opts, active, old, chats, pending, ids, expected)
        browser(again["url"], active)
        with connector(opts, root) as generic:
            assert generic("memory_status")["mode"] == expected
            assert generic("identity", conversation=chats[0])["task"] == "展览登记"
        print("PASS generic MCP old path follows holder-approved switch", flush=True)
        assert renewal_data.stamp(root) == prior
        assert click("undo")["opened"] and renewal.status(root) == ("active", dest)
        back = click("back")
        assert not back["opened"] and len(back["notices"]) == 1, back
        assert settings(base) == before and prior == renewal_data.stamp(root)
        assert old == legacy(base, python, "1.0.10", root)
        full = dest / "return/complete"
        saved = Persona(open_instance(full)).dashboard()
        assert new_id in str(saved) and pending in str(saved)
        with connector(
            old_opts, root, entry=inspect("dsh", before["dsh"].decode()).entry
        ) as call:
            assert call("memory_status")["mode"] == expected
            assert "独立甲本" in str(
                call("recall", conversation=chats[0], query="独立甲本")
            )
            assert "新版本初稿" not in str(
                call("recall", conversation=chats[0], query="新版本初稿", cross=True)
            )
            old_extra = call(
                "remember",
                conversation=chats[0],
                title="回退旧作",
                content="写在旧版的成果",
            )["id"]
        with client(opts, full) as call:
            assert call("memory_status")["mode"] == expected
            new_extra = call("remember", title="回退新作", content="写在新版的成果")[
                "id"
            ]
        print(
            "PASS rollback cancel and confirm, 1.0.10 reopened old identity, retained new pending and identical host settings",
            flush=True,
        )
        cancelled = click("cancel")
        assert not cancelled["opened"] and all(
            i in str(cancelled["choice"]) for i in ("旧版已改动", "回退后又有改动")
        ), cancelled
        assert (
            click("view")["opened"]
            and settings(base) == before
            and renewal.status(root) is None
        )
        assert not click("stop")["opened"]
        assert click("complete")["opened"]
        phase, next_dest = renewal.status(root)
        selected = Persona(open_instance(next_dest / "instance")).dashboard()
        assert (
            new_extra in str(selected)
            and old_extra not in str(selected)
            and new_id in str(selected)
        )
        assert not click("back")["opened"] and settings(base) == before
        assert click("old")["opened"]
        _, last = renewal.status(root)
        selected = Persona(open_instance(last / "instance")).dashboard()
        assert (
            old_extra in str(selected)
            and new_extra not in str(selected)
            and pending in str(selected)
        )
        assert new_extra in str(Persona(open_instance(full)).dashboard())
        assert not click("back")["opened"] and settings(base) == before
        print(
            "PASS both branches changed, no automatic overwrite, cancel/view/new/old and reversible managed links",
            flush=True,
        )


if __name__ == "__main__":
    opts = options(sys.argv[4:])
    assert sys.argv[3] in ("portable", "python", "portable-short", "python-short")
    verify(
        opts,
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]).resolve(),
        sys.argv[3].removesuffix("-short") == "portable",
        short=sys.argv[3].endswith("-short"),
    )
