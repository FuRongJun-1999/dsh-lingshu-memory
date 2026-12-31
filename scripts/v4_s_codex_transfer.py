"""S5.3 补充用真实 Codex 客户端核对两种旧资料转入、副本隔离与回退。"""

from argparse import ArgumentParser, Namespace
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters import quick_upgrade, renewal, transition
from lingshu.adapters.assistant_document import inspect
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.plugins import personal_transfer
from scripts.v4_feedback import tools
from scripts.v4_safety_dsh import connector
from scripts.v11_client import options
from scripts.v11_codex import application, current, responder
from scripts.v11_personal import legacy, read_sample
from scripts.v11_upgrade import launcher, seed, settings


@contextmanager
def linked(base, binary):
    """功能名：启动升级器实际选中的 Codex 服务。适用条件：仅限本次生成的临时主目录。
    子功能：让客户端自己读原始设置、加载七工具并按真实线程调用。不适用条件：不改日常配置或人工重写升级结果。
    """
    with responder() as host, application(base, binary, host) as (invoke, _):
        thread = current(base, invoke)

        def call(tool, **values):
            """功能名：核对原始工具结果。适用条件：本机独立应用服务已就绪。
            子功能：逐条解析受测进程响应。不适用条件：不替代任何用户批准或助手调用。
            """
            reply = invoke("mcpServer/tool/call", threadId=thread, server="lingshu",
                           tool=tool, arguments=values)
            assert not reply.get("isError"), (tool, reply)
            return json.loads(reply["content"][0]["text"])

        yield call
        assert not host.turn


def transferred(args):
    """功能名：核对 1.0.9 分区资料。适用条件：隔离的旧个人安装件与 Windows 候选。
    子功能：读原排期、关系和更正，留下待批，回退后用另一个新线程验证旧申请隔离。不适用条件：不校验旧程序不具备的自动聊天。
    """
    with TemporaryDirectory(prefix="s109codex-") as scratch:
        base = Path(scratch)
        root, dest = base / "old", base / "copy"
        before = legacy(base, args.python109, "1.0.9", root, "create")
        policy = dict(codec=personal_transfer)
        review = quick_upgrade.review(root, **policy)
        quick_upgrade.prepare(root, dest, review, **policy)
        active = quick_upgrade.activate(dest, **policy)["path"]
        with tools(args, active) as call:
            assert call("memory_status")["mode"] == "ask"
            read_sample(call, before)
            pending = call("remember", title="换版草案", content="等下一次核对")
            assert pending["status"] == "pending"
        preview = transition.rollback_preview(root, dest, **policy)
        back = transition.rollback(root, dest, expected=preview["stamp"], **policy)
        assert preview["pending"] == back["pending"] == 1
        for old in (root, dest / "original", dest / "return/previous"):
            assert legacy(base, args.python109, "1.0.9", old) == before
        retained = dest / "return/complete"
        assert [r["id"] for r in Persona(open_instance(retained)).dashboard()["pending"]] == [pending["id"]]
        with tools(args, retained) as call:
            read_sample(call, before)
            assert call("memory_status", receipt=pending["id"])["receipt"]["status"] == "unknown"
            assert not call("recall", query="换版草案", cross=True)["items"]
        print("PASS 1.0.9 Codex transfer, read, pending, rollback, originals, snapshot and no takeover",flush=True)


def switched(args):
    """功能名：实际打开 1.0.10 升级器切换的两套接入。适用条件：临时双助手和已验证的原版安装件。
    子功能：核对原资料、待批、跨会话、双方写入和新旧回退分支。不适用条件：不改用户资料或把旧会话当作当前聊天。
    """
    opts = options([args.node, args.host, args.bundle])
    with launcher(opts) as (base, click):
        root = base / "Lingshu/default"
        previous, original, chats, waiting, _ = seed(opts, base, root, args.python110, args.zip110, True)
        old_settings = settings(base)
        assert click("start")["opened"]
        phase, dest = renewal.status(root)
        assert phase == "active"
        active = dest / "instance"
        doc = inspect("codex", settings(base)["codex"].decode())
        assert doc.managed and doc.entry["args"][-1] == str(active) and "keep-me" in doc.base
        with linked(base, args.codex) as call:
            assert call("memory_status")["mode"] == "full"
            assert "所有展签说明" in str(call("recall", query="所有展签"))
            assert "展厅成果说明" in str(call("recall", query="展厅成果", cross=True))
            for private in ("独立甲本", "独立乙本", "升级前未批的摘要"):
                assert private not in str(call("recall", query=private, cross=True))
            assert call("memory_status", receipt=waiting)["receipt"]["status"] == "unknown"
            read_sample(call, original)
            added = call("remember", title="新展签", content="新版追加并交给另一助手", area="common")
            assert added["status"] == "saved"
        with tools(Namespace(dsh=args.host, node=args.node, bundle=args.bundle), active) as call:
            assert "新版追加并交给另一助手" in str(call("recall", query="新展签"))
        assert click("undo")["opened"] and not click("back")["opened"]
        assert settings(base) == old_settings
        assert legacy(base, args.python110, "1.0.10", root) == original
        full = dest / "return/complete"
        kept = Persona(open_instance(full)).dashboard()
        assert added["id"] in str(kept["records"]) and waiting in str(kept["pending"])
        with linked(base, args.codex) as call:
            assert call("memory_status")["mode"] == "full"
        assert settings(base) == old_settings
        with connector(previous, root, entry=inspect("dsh", old_settings["dsh"].decode()).entry) as call:
            assert "新展签" not in str(call("recall", conversation=chats[0], query="新展签", cross=True))
            old = call("remember", conversation=chats[0], title="原展签", content="旧版后来登记")
        with tools(args, full) as call:
            assert "新版追加并交给另一助手" in str(call("recall", query="新展签"))
            assert old["id"] not in str(call("recall", query="原展签", cross=True))
        print("PASS 1.0.10 Codex auto-switch, 7 tools, DSH reads Codex addition, restored old service and settings, separate complete copy")


def main():
    """功能名：顺序运行 Codex 补查。适用条件：已设置屏蔽、固定旧版和同一候选包。
    子功能：两种历史版本分别从新库开始。不适用条件：不访问日常终端，不调用模型。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要保留设备屏蔽和断言")
    parser = ArgumentParser(description=__doc__)
    for name in ("codex", "bundle", "python109", "python110", "zip110", "node", "host"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    args.dsh = None
    transferred(args)
    switched(args)


if __name__ == "__main__":
    main()
