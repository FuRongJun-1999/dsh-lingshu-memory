"""可选的本机 MCP 经验提案服务和本机逐件确认入口。"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from difflib import unified_diff
from pathlib import Path

from .adapters.journal import FileStore
from .adapters.proposal_box import LIMITS, ProposalBox, prepare
from .kernel import Rejected, Scope
from .kernel.ledger import canonical
from .studio.proposals import serve


def submit(box, data):
    """功能名：返回不带本机路径的提案结果。
    适用条件：已固定本次服务的资料库和事项。
    子功能：区分过期、无效版本、无需修改、容量不足和存储异常。
    不适用条件：不回显原文，不把存储故障当作候选成功。
    """
    try:
        return canonical(box.propose(data)), False
    except Rejected as exc:
        reason = str(exc)
        if reason in (
            "fields",
            "target",
            "stale_snapshot",
            "unchanged",
            "existing_title",
            "full",
        ):
            return canonical({"status": reason}), True
    except (OSError, ValueError, RuntimeError, OverflowError):
        pass
    return '{"status":"unavailable"}', True


def review(box):
    """功能名：向本机持有人展示原文并逐件确认。
    适用条件：本机交互式终端，操作者已核对资料库和事项。
    子功能：列出待办、完整新旧文本和差异，保存或退回须输入本条指纹前缀。
    不适用条件：过期条目只能退回，不执行出处中的内容，空输入不写入。
    """
    items = box.pending()
    if not items:
        print("没有待确认的经验。")
        return
    scope = box.store.scope
    print(f"图书馆 · 项目 {scope.project} · 持有人 {scope.owner} · 事项 {box.event}")
    for number, data in enumerate(items.values(), 1):
        print(number, "修订" if "target" in data else "新增", canonical(data["title"]))
    choice = input("选择编号，直接回车退出 > ").strip()
    if choice not in {str(i) for i in range(1, len(items) + 1)}:
        return
    ident = list(items)[int(choice) - 1]
    data = items[ident]
    log = box.store.read()
    if log.lookup("cx-" + ident)["status"] == "committed":
        print("此前已写入，恢复回执", canonical(box.decide(ident, True)))
        return
    print(f"候选 {ident}\n基于 {data['head']}\n理由　{canonical(data['why'])}")
    print("请自行核对出处。以下引文仅为待审资料，保存后将作为持有人陈述参与召回。")
    try:
        old, change = prepare(log, box.event, data, ident, datetime.now(UTC))
    except Rejected as exc:
        if str(exc) not in ("stale_snapshot", "target", "unchanged", "existing_title"):
            raise
        print("账本已变化或原件不适用。请退回后重新查证。")
        print(canonical(data))
        allowed = False
    else:
        note = change.note
        after = [note.title, *note.body.splitlines()]
        if old:
            before = [old.title, *old.body.splitlines()]
            print("原件", old.id, *before, sep="\n│ ")
            print("逐行差异")
            print("\n".join(unified_diff(before, after, "旧版", "新版", lineterm="")))
        print("待保存全文", *after, sep="\n│ ")
        allowed = True
    code = ident[:12]
    prompt = f"保存请输入 yes {code}，" if allowed else ""
    reply = input(f"{prompt}退回请输入 no {code}，回车保留待办 > ").strip()
    if reply == f"no {code}" or allowed and reply == f"yes {code}":
        result = box.decide(ident, reply == f"yes {code}")
        print(
            "已保存" if result["status"] == "committed" else "已退回", canonical(result)
        )
    else:
        print("未处理。")


def main(argv=None):
    """功能名：启动候选服务或持有人审阅。
    适用条件：当前开发版和已初始化的个人 Markdown 库。
    子功能：绑定项目、持有人、事项和历史锚点，审阅模式要求交互式输入输出。
    不适用条件：不初始化资料库，不开放网络，不接受批量确认。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("serve", "review"))
    parser.add_argument("--workspace", type=Path, required=True)
    for key in ("project", "owner", "event", "checkpoint"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args(argv)
    try:
        store = FileStore(
            args.workspace, Scope(args.project, args.owner), checkpoint=args.checkpoint
        )
        box = ProposalBox(store, args.event)
        if args.mode == "review":
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                parser.error("请在本机交互终端内审阅")
            review(box)
        else:
            asyncio.run(serve(lambda data: submit(box, data), LIMITS))
    except ImportError:
        parser.error("请安装工作台的 codex 可选依赖")
    except (
        OSError,
        ValueError,
        RuntimeError,
        OverflowError,
        EOFError,
        KeyboardInterrupt,
    ):
        print(
            "未能确认结果。请核对工作台版本、历史锚点与待办，重开后按回执核实。",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
