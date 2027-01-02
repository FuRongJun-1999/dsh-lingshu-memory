"""J 轮。独立加载真实客户端，逐项验证合成资料。不调用模型或日常连接。"""
from argparse import ArgumentParser
import importlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_feedback import Checks, tools


def baseline(c):
    """功能名：七工具基线。适用条件：空白临时人格。
    子功能：核对双会话、读写、更正、总结和遗忘。不适用条件：不触及个人资料。
    """
    assert c.send("identity")["chat_code"] != c.send("identity", chat="b")["chat_code"]
    a, b = c.note("试印样张"), c.note("装订确认")
    assert c.lesson("印刷小结", a, b)
    record = c.note("勘误测试")
    updated = c.revise("reclassify", record, part="library")
    assert updated["correction_id"] and c.read(query="勘误测试")["items"]
    assert c.send("forget", target=c.note("临时草样"))["status"] == "saved"
    print("七工具、两窗独立与默认批准已核实")


def main():
    """功能名：J 轮双端实测。适用条件：指定一端，已屏蔽设备。
    子功能：每个场景新建空库并释放。不适用条件：不发送模型请求。
    """
    parser = ArgumentParser()
    client = parser.add_mutually_exclusive_group(required=True)
    client.add_argument("--dsh", type=Path)
    client.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--full", action="store_true", help="J12 追加固定 4096 条场次核对")
    parser.add_argument("stages", nargs="+", type=int)
    args = parser.parse_args()
    if not __debug__ or os.getenv("CUDA_VISIBLE_DEVICES") != "-1" or args.dsh and not args.node:
        parser.error("请保留设备屏蔽和检查断言，DSH 需指定 Node")
    for number in args.stages:
        module = importlib.import_module(f"scripts.v4_j{number}") if number else None
        cases = module.CASES if module else (baseline,)
        if number == 12 and args.full:
            from scripts.v4_j_rank import host
            cases += (host,)
        for scenario in cases:
            with TemporaryDirectory(prefix="ls-j-") as temp:
                root = Path(temp) / "instance"
                owner = Persona(open_instance(root, create=True))
                if getattr(scenario, "initial_prompt", None):
                    from scripts.v11_client import confirmed
                    confirmed(owner, "edit", prompt=scenario.initial_prompt)
                with tools(args, root, association=number in (2, 4, 5, 11, 12)) as send:
                    c = Checks(owner, send)
                    c.opts = args
                    scenario(c)
                    # 多个独立 Tk 测试共用进程时在主线程回收已销毁窗口，避免宿主管道线程回收 Tcl。
                    import gc
                    gc.collect()
                    print("PASS", f"J{number}", scenario.__name__, "DSH" if args.dsh else "Codex",
                          c.calls, "checked calls", flush=True)


if __name__ == "__main__":
    main()
