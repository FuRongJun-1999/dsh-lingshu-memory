"""用原版合成旧库核对 Rust 的受管升级、浏览器后台和双向写入。"""
from http.client import HTTPConnection
import json
import re
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise SystemExit("请启用断言后再运行原生互验")

if __package__:
    from .verify_native_workflows import canonical
else:
    from verify_native_workflows import canonical
from test_markdown_migration import ManagedMigration
from test_managed_records import table
from lingshu.adapters import issued_access, record_index
from lingshu.adapters.records import Records
from lingshu.studio.managed import ManagedStudio


def verify(exe):
    """功能名：双向读取受管库。适用条件：由测试临时创建的五版内容。
    子功能：检查票据、原件、索引、审阅、撤权和回执。不适用条件：不读取个人账户。
    """
    case = ManagedMigration()
    try:
        case.setUp()
        home = case.home
        base = ["--home", str(home), *case.args]

        def migrate(mode, *args):
            """功能名：直接运行受管升级命令。适用条件：测试进程。
            子功能：保留标准流和退出状态。不适用条件：不运行旧版入口。
            """
            r = subprocess.run([str(exe), "originals", "managed", mode, *base, *args],
                               capture_output=True, encoding="utf8", timeout=20)
            assert r.returncode == 0, r.stderr
            return json.loads(r.stdout)

        plan = migrate("plan")
        assert plan == record_index.migrate(case.admin, "plan")
        assert not plan["markdown"] and not (home / "originals").exists()
        expect = ["--expect", plan["ticket"]]
        result = migrate("apply", *expect)
        assert result["written"] == 3 and result["revisions"] == 5
        assert migrate("verify", *expect) == record_index.migrate(case.admin, "verify", plan["ticket"])
        for p in (case.lab / "control").rglob("*.md"):
            assert (home / "originals" / p.relative_to(case.lab / "control")).read_bytes() == p.read_bytes()
        assert case.reader.history(case.rid) == case.history
        assert record_index.maintain(case.admin)["status"] == "OK"
        assert case.reader.original(case.rid) == dict(case.before, version=case.latest["version"])
        ref = ManagedStudio(case.admin)
        proc = subprocess.Popen([str(exe), "managed", *base], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, encoding="utf8")
        try:
            origin = proc.stdout.readline().strip().rstrip("/")
            assert re.fullmatch(r"http://127[.]0[.]0[.]1:\d+", origin)
            client = HTTPConnection(origin.split("//")[1], timeout=10)
            client.request("GET", "/")
            page = client.getresponse().read().decode()
            assert "managed.js" in page
            secret = re.search(r'name="lingshu-session" content="([^"]+)"', page).group(1)

            def call(action, error=None, compare=True, **params):
                """功能名：按相同消息核对结果。适用条件：已绑定测试账号。
                子功能：核对拒绝码和规范 JSON。不适用条件：不让原版重复新事务。
                """
                raw = canonical(dict(op="managed", action=action, params=params)).encode()
                client.request("POST", "/api", raw, {
                    "Origin": origin, "X-Lingshu": secret, "Content-Type": "application/json"})
                response = client.getresponse()
                data = json.loads(response.read())
                if error:
                    assert response.status != 200 and data["error"] == error, (data, error)
                else:
                    assert response.status == 200, data
                if compare:
                    reason, expected = ref.request_json(raw)
                    assert reason == error and (error or data == json.loads(expected)), action
                return data

            snap = call("watch")["snapshot"]
            for what in ("get", "history", "original"):
                call(what, snapshot=snap, id=case.rid)
            call("get", snapshot=snap, id=case.closed, error="unavailable")
            call("list", scope="project:P")
            assert call("edit", confirmed=True, data=case.edit)["receipt"]["duplicate"]
            data = dict(scope="project:P", token="cross", title="双向核验", part="library",
                        purpose="练习", occurred_on="2026-03-12", content="双端共享原件\tStraße\n记录原文")
            written = call("add", confirmed=True, data=data, compare=False)["receipt"]
            assert case.admin.submit("add", **data) == dict(written, duplicate=True)
            assert case.reader.get(written["id"])["content"] == data["content"]
            call("get", id=case.rid, snapshot=snap, error="stale_snapshot")
            review = Records(home, "home", "judge", "d")
            review.submit("verify", scope="project:P", id=written["id"], expected=written["version"],
                          token="ok", evidence="展示说明", basis="已核对")
            call("list", query="STRASSE", verification="verified", purpose="练习",
                 since="2026-03-12", date_by="occurred")
            call("get", id=written["id"], snapshot=case.admin.snapshot())
            issued_access.issue(home, table(revision=3), expected=case.policy.stamp)
            call("list", error="unavailable")
            client.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()
        print("受管库跨版本验证通过。内联五版、三份原件、索引、核准、撤回、分页、回执及撤权均一致。")
    finally:
        case.doCleanups()


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(strict=True))
