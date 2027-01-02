"""J8 在独立用户实测双文件中断、恢复、交付历史和清理。"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import backup_delivery as shipping, backup_package as package
from lingshu.adapters import backup_restore as restore, backup_scratch as scratch, backup_seal as seal
from lingshu.adapters.personas import Directory
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.v4_j7 import temporary

TEST = TestCase()


def resume(c):
    """功能名：两件分别交付。适用条件：同一套换机样例的异盘等效目录。
    子功能：恢复文件已提交时中断、接回、重复核验及改名试恢复。不适用条件：不写个人资料或启动推理。
    """
    c.write("原件来路", "J8-ORIGINAL-4498")
    store = c.owner.store
    group = Directory(store, Persona)
    with temporary() as (box, key):
        created = []
        with patch.object(package, "deliver", side_effect=PermissionError()), TEST.assertRaises(PermissionError):
            package.export(store, box, key, created)
        assert created == [key] and key.exists() and not box.exists()
        kept = shipping.mark(key)
        row, = group.request(store, dict(action="history"))["exports"]
        assert row["state"] == "resume" and not row["removable"]
        c.note("中断后新稿")
        retry = dict(action="backup_recheck", id=row["id"], confirmed=True)
        for _ in range(2):
            result = group.request(store, retry)
            assert result["state"] == "ready" and result["checked"] and not result["trial"]
            assert shipping.mark(key) == kept and box.is_file()
        saved = shipping.mark(box)
        moved = box.with_suffix(".renamed")
        box.rename(moved)
        assert shipping.history(store.scope.owner)[0]["state"] == "changed"
        with closing(restore.Preview(moved, key, owner_for=Persona)) as preview:
            preview.review()
            assert "J8-ORIGINAL-4498" in str(preview.info["records"]) and "中断后新稿" not in str(preview.info)
        moved.rename(box)
        assert shipping.history(store.scope.owner)[0]["state"] == "tested" and shipping.mark(box) == saved
        receipt, = shipping.folder(store.scope.owner).glob("*.json")
        text = receipt.read_bytes()
        assert b"J8-ORIGINAL" not in text and seal.read_recovery(key) not in text
        offline = key.parent.with_name("offline")
        key.parent.rename(offline)
        assert shipping.history(store.scope.owner)[0]["state"] == "offline"
        with TEST.assertRaises((Rejected, FileNotFoundError)):
            group.request(store, retry)
        offline.rename(key.parent)
        other = key.with_name("another")
        key.rename(other)
        key.write_bytes(b"external")
        with TEST.assertRaises(Rejected):
            group.request(store, retry)
        assert key.read_bytes() == b"external" and shipping.mark(box) == saved
        assert shipping.history(store.scope.owner)[0]["state"] == "changed"
        receipt.rename(receipt.with_suffix(".lost"))
        with TEST.assertRaises((ValueError, OSError)):
            group.request(store, retry)
        assert not list(box.parent.glob("*.part")) and shipping.mark(other) == kept
        print("after first delivery, resume twice, real trial by content, missing receipt, offline, external replacement")
    assert c.read(query="中断后新稿")["items"]


def cleanup(c):
    """功能名：回执损坏和清理故障。适用条件：真实可解开的合成文件。
    子功能：瞬时繁忙自动重试、持续占用独立报告、主回执损坏、未知换件保护。不适用条件：不清理任何外部目录。
    """
    c.note("清理故障仍可恢复")
    store = c.owner.store
    with temporary() as pair:
        original = scratch.clean
        calls = []

        def temporary_failure(*args):
            """功能名：模拟一次占用。适用条件：暂存区仍归本次测试。
            子功能：第二次调用真实清理。不适用条件：不干扰其他目录。
            """
            calls.append(1)
            if len(calls) == 1:
                raise PermissionError()
            return original(*args)

        with patch.object(scratch, "clean", temporary_failure):
            assert package.export(store, *pair)["cleanup"] == "complete"
        assert len(calls) == 2 and not scratch.abandoned()
        box, key = (p.with_name("two-" + p.name) for p in pair)
        with patch.object(scratch, "clean", side_effect=PermissionError()):
            result = package.export(store, box, key)
        assert result["checked"] and result["cleanup"] == "pending"
        area, = scratch.abandoned()
        assert result["leftover"] == area
        with closing(restore.Preview(box, key, owner_for=Persona)) as preview:
            assert "清理故障仍可恢复" in str(preview.review().info["records"])
        scratch.ticket(area).write_bytes(b"{invalid")
        assert scratch.automatic(area) and not area.exists() and key.exists() and box.exists()
        stage = scratch.Staging("export")
        candidate = stage.path / "sealed"
        candidate.write_bytes(b"ours")
        stage.checkpoint()
        aside = box.with_name("old.tmp")
        candidate.rename(aside)
        candidate.write_bytes(b"foreign")
        with TEST.assertRaises(scratch.Residue):
            stage.close()
        assert not scratch.automatic(stage.path) and candidate.read_bytes() == b"foreign"
        candidate.unlink()
        aside.rename(candidate)
        scratch.retry(stage.path)
        assert not scratch.abandoned()
        print("cleanup retries, independent delivery, corrupt primary, same-name replacement preserved")
    assert c.read(query="清理故障仍可恢复")["items"]


def single(c):
    """功能名：仅有未配套准备件。适用条件：写备份目标之前停止。
    子功能：临时件须人确认，已成对或无法核对时禁止清理。不适用条件：不删除唯一可恢复的配套文件。
    """
    c.note("单件演练")
    store = c.owner.store
    with temporary() as (box, key):
        with patch.object(shipping, "prepare", side_effect=PermissionError()), TEST.assertRaises(PermissionError):
            package.export(store, box, key)
        row, = shipping.history(store.scope.owner)
        assert row["state"] == "incomplete" and row["removable"]
        document = shipping.Delivery.read(store.scope.owner, row["id"])
        assert not box.exists() and not key.exists()
        doc = Directory(store, Persona)
        command = dict(action="backup_discard", id=row["id"])
        with TEST.assertRaises(Rejected):
            doc.request(store, command)
        assert document.parts["key"].is_file()
        doc.request(store, dict(command, confirmed=True))
        assert not document.parts["key"].exists()
        good = package.export(store, box, key)
        with TEST.assertRaises(Rejected):
            doc.request(store, dict(command, id=good["id"], confirmed=True))
        assert key.exists() and box.exists()
        print("unpaired temporary key retained until confirmed, successful pair never removed")
    assert c.read(query="单件演练")["items"]




def visible(c):
    """功能名：从备份记录继续未完成的交付。适用条件：隔离工作台与真实文件。
    子功能：先中断再点击继续，核对结果和恢复文件没有重写。不适用条件：不使用个人目录。
    """
    import os
    from playwright.sync_api import expect
    from scripts.v4_s_views import screen

    c.note("交付记录样例")
    with screen(c.owner) as page:
        home = Path(os.environ["LOCALAPPDATA"])
        key = home / "companion/key"
        key.parent.mkdir()
        box = home / "archive"
        with patch.object(package, "deliver", side_effect=PermissionError()), TEST.assertRaises(PermissionError):
            package.export(c.owner.store, box, key)
        initial = shipping.mark(key)
        page.on("dialog", lambda dialog: dialog.accept())
        page.locator("#rail [data-id=directory]").click()
        page.locator("[data-pm=history]").click()
        history = page.locator("[data-deliveries]")
        expect(history).to_contain_text("还未交付完整")
        history.get_by_role("button", name="核验并继续交付").click()
        expect(history).to_contain_text("核验通过")
        assert initial == shipping.mark(key) and box.is_file()
        history.get_by_role("button", name="重新核验").click()
        expect(page.locator("[data-pm-note]")).to_contain_text("核验通过")
        assert not history.locator("[data-pm=backup_discard]").count()
    assert c.read(query="交付记录样例")["items"]


CASES = (resume, cleanup, single, visible)
