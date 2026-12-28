"""持有人命令行。显式选择工作区，通过标准输出向脚本传递 JSON 结果。"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone, tzinfo
from pathlib import Path

from framework.review_bundle import Budget

from .adapters.release import VERSION
from .adapters.journal import FileStore
from .kernel import Engine, Horizon, Query, Rejected, Scope
from .kernel.ledger import canonical, change_from, compare, loads, sequence
from .kernel.model import check, key, parse_time
from .kernel.parts import Result
from .kernel.turn_reads import ReadBudget
from .plugins import reading
from .plugins.catalog import Catalog, checked
from .plugins.catalog_actions import saved
from .plugins.context import Request, prepare
from .plugins.handover import handover
from .plugins.importance import Review
from .plugins.learning import learn
from .plugins.planning_rules import ZONE
from .plugins.search import MATCH_MODES, builtins

_ID_FORMAT = "用 1 到 96 个英文字母或数字，也可在首位之后使用点、短横线或下划线。"


def parser():
    """功能名：列出本地持有人可选择的命令与固定策略。
    适用条件：宿主从可信命令行配置资料库、事项和允许通道。
    子功能：分开内置技能、逐轮输入与持久配置，登记只读会话、限额和时区选项。
    不适用条件：命令行参数不提供远程身份认证。
    """
    p = argparse.ArgumentParser(
        prog="lingshu", description="灵枢 1.0 · 本机记忆工作台"
    )
    p.add_argument("--version", action="version", version=f"lingshu-memory {VERSION}")
    sub = p.add_subparsers(dest="op", required=True)
    skill = sub.add_parser("skill", help="查找、阅读、自检或运行内置知识和技能，无需工作区")
    actions = skill.add_subparsers(dest="verb", required=True)
    actions.add_parser("list", help="列出随包提供的技能")
    actions.add_parser("find", help="按问题检索方法页").add_argument("phrase")
    for verb, help_text in (
        ("show", "查看知识原件、步骤、字段和样例"),
        ("check", "运行接收端自检"),
        ("run", "从标准输入读取一份 UTF-8 JSON，核验后输出回执"),
    ):
        command = actions.add_parser(verb, help=help_text)
        command.add_argument("skill_id")
        if verb == "run":
            command.add_argument(
                "--require-result", action="store_true",
                help="未得到可交付结果时仍输出 JSON，退出码为 3",
            )
    access = sub.add_parser("access", help="由持有人在独立本机授权台编辑和签发会话权限")
    access.add_argument(
        "--home", required=True, type=Path, help="本机受管账户的绝对目录"
    )
    access.add_argument("--account", required=True, help="固定账户编号")
    access.add_argument("--holder", required=True, help="人类持有人编号")
    access.add_argument(
        "--key-file", required=True, type=Path, help="账户目录外的私人密钥文件绝对路径"
    )
    mode = access.add_mutually_exclusive_group()
    mode.add_argument(
        "--new", action="store_true", help="在现有空目录新建，首次批准时创建密钥"
    )
    mode.add_argument(
        "--enroll", action="store_true", help="持有人接管已有未登记的签发账户"
    )
    mode.add_argument(
        "--finish",
        metavar="STAMP",
        help="只为签发中断的原授权补回执，须提供批准时的完整摘要",
    )
    access.add_argument(
        "--open", action="store_true", help="打开本机浏览器，保留当前终端裁决"
    )
    originals = sub.add_parser(
        "originals", help="在已备份的 1.0 副本上预演、升级或核对独立 Markdown 原件"
    )
    kinds = originals.add_subparsers(dest="kind", required=True)
    for kind, title in (
        ("personal", "个人或单一范围工作台"),
        ("managed", "整户维护者使用的受管库"),
    ):
        item = kinds.add_parser(kind, description=title, help=title, allow_abbrev=False)
        modes = ("plan", "apply", "verify")
        item.add_argument("mode", choices=modes + ("index",))
        item.add_argument(
            "--home", required=True, type=Path, help="停写后工作副本的本机绝对目录"
        )
        item.add_argument(
            "--expect", help="除 plan 外均须原样传入 plan 输出的 ticket"
        )
        if kind == "personal":
            item.add_argument("--project", default="local", help="项目标识。" + _ID_FORMAT + "例如 reading_club。")
            item.add_argument("--owner", default="owner", help="持有人标识。" + _ID_FORMAT)
        else:
            for label in ("account", "subject", "session"):
                item.add_argument("--" + label, required=True)
    united = sub.add_parser("unified", help="持有人同页查阅两个已有库，默认只读")
    united.add_argument("--edit", action="store_true", help="允许按原授权预览和确认变更")
    storage = sub.add_parser("storage", help="个人账本迁入受管存储或导回独立目录")
    for command in (united, storage):
        for k in ("home", "holder-key-file"):
            command.add_argument("--" + k, type=Path, required=True)
        for k in ("account", "subject", "session", "project", "owner"):
            command.add_argument("--" + k, required=True)
    source = united.add_mutually_exclusive_group(required=True)
    source.add_argument("--workspace", type=Path)
    source.add_argument("--shared-store", action="store_true", help="查阅同一账户内已迁入的个人区")
    stages = storage.add_subparsers(dest="stage", required=True)
    stages.add_parser("plan").add_argument("--workspace", type=Path, required=True)
    apply = stages.add_parser("apply")
    apply.add_argument("--workspace", type=Path, required=True)
    apply.add_argument("--expect", required=True)
    stages.add_parser("verify").add_argument("--workspace", type=Path)
    rollback = stages.add_parser("rollback")
    rollback.add_argument("--target", type=Path, required=True)
    rollback.add_argument("--expect", required=True)
    united.add_argument("--port", type=int, default=0)
    united.add_argument("--open", action="store_true")
    managed = sub.add_parser("managed", help="打开一份已签发的受管记忆工作台")
    managed.add_argument("--home", type=Path, required=True)
    for k in ("account", "subject", "session"):
        managed.add_argument("--" + k, required=True)
    managed.add_argument("--port", type=int, default=0)
    managed.add_argument("--open", action="store_true")
    managed.add_argument(
        "--holder-key-file", type=Path,
        help="仅本机持有人选用。提供库外授权密钥的绝对路径，允许确认或修订本人范围的六问",
    )
    for cmd, description in {
        "init": "创建空白资料库",
        "studio": "打开工作台，默认使用内存示例",
        "status": "复核本地账本和版本",
        "compare": "预检同范围的另一份资料库，不合并",
        "lookup": "按原操作标记核对写入回执",
        "context": "按完整版本与预算准备本人上下文",
        "work": "从标准输入复核记忆，变更需明确确认",
        "turns": "一次绑定允许范围，逐行读取 JSON 消息，只返回建议，不执行",
        "submit": "从标准输入提交一批修改",
        "catalog": "浏览本机分类、计数和版本编号，不输出正文",
        "find": "检索当前有依据的材料",
        "omit": "模拟拿掉若干条记忆",
        "reading": "在条数和字节上限内找齐核验依据，只返回编号和费用",
        "handover": "按预算复核交接",
        "skills": "检查方法的支持、复核与迁移",
    }.items():
        a = sub.add_parser(cmd, help=description)
        a.add_argument(
            "--workspace", type=Path, required=cmd != "studio", help="专用目录"
        )
        a.add_argument("--project", default="local", help="项目标识。" + _ID_FORMAT + "例如 reading_club。")
        a.add_argument("--owner", default="owner", help="持有人标识。" + _ID_FORMAT)
        if cmd != "init":
            a.add_argument("--checkpoint", help="必须包含的已核对账本摘要")
        if cmd == "compare":
            a.add_argument("candidate", type=Path)
        if cmd == "lookup":
            a.add_argument("--token", required=True)
        if cmd == "context":
            a.add_argument("--event", required=True)
            a.add_argument("--require", nargs="+", required=True)
            a.add_argument("--optional", nargs="*", default=[])
            a.add_argument("--bytes", type=int, default=4096)
            a.add_argument(
                "--present-stdin",
                action="store_true",
                help="标准输入为本次实际在场的完整记忆行",
            )
            a.add_argument(
                "--parts", nargs="+", default=["diary", "contacts", "library"]
            )
        if cmd == "studio":
            a.add_argument("--open", action="store_true")
            a.add_argument("--port", type=int, default=0)
        if cmd in ("work", "turns"):
            a.add_argument(
                "--parts", nargs="+", default=["diary", "contacts", "library"]
            )
        if cmd == "work":
            a.add_argument("--expected", required=True, help="上次核对的 head")
        if cmd == "turns":
            a.add_argument("--event", required=True)
            a.add_argument(
                "--channels",
                nargs="+",
                required=True,
                choices=("calendar", "work", "association"),
                help="允许联想且未限制话题时，在可读题名和标签中自动发现",
            )
            a.add_argument("--related", action="append", default=[])
            a.add_argument("--topic", action="append", default=[])
            a.add_argument(
                "--alias",
                action="append",
                nargs=2,
                default=[],
                metavar=("别称", "题名"),
            )
            a.add_argument("--subject")
            a.add_argument("--zone", help="当天与展示时区，默认取本机当前偏移")
            a.add_argument("--plan-zone", default="+08:00", help="无时区排期的原始时区")
            a.add_argument("--max-input-bytes", type=int, default=8 * 1024 * 1024)
            a.add_argument("--max-changes", type=int, default=8192)
            a.add_argument("--max-candidates", type=int, default=128)
            a.add_argument(
                "--bytes", type=int, default=8192, help="每轮最大输出正文 UTF-8 字节"
            )
        if cmd == "submit":
            a.add_argument("--expected", required=True, help="上次读取的 head")
            a.add_argument("--token", required=True, help="唯一重试标记")
        if cmd in ("catalog", "find", "omit", "skills", "handover", "reading"):
            a.add_argument("--valid-at", type=parse_time)
            a.add_argument("--known-by", type=parse_time)
            a.add_argument(
                "--parts", nargs="+", default=["diary", "contacts", "library"]
            )
        if cmd in ("find", "handover"):
            a.add_argument("phrase")
            a.add_argument("--bytes", type=int, default=4096)
        if cmd in ("catalog", "find"):
            a.add_argument(
                "--filters-stdin",
                action="store_true",
                help="从标准输入读取一份目录筛选条件",
            )
            a.add_argument("--subject", help="本次偏好适用的确切对象，例如拿铁")
        if cmd == "catalog":
            a.add_argument("--history", action="store_true", help="含归档与旧版本")
            a.add_argument(
                "--saved",
                action="store_true",
                help="另列本人当前的常用检索条件和关键词",
            )
        if cmd == "find":
            a.add_argument("--match", choices=MATCH_MODES, default="related")
            a.add_argument("--part", required=True)
            a.add_argument("--limit", type=int, default=5)
            a.add_argument(
                "--inspect", action="store_true", help="供本人查阅待复核材料"
            )
        if cmd == "handover":
            a.add_argument("--reads", type=int, choices=range(4), default=3)
            a.add_argument("--signed", action="store_true")
        if cmd == "reading":
            a.add_argument("--items", type=int, default=12)
            a.add_argument("--bytes", type=int, default=4096)
            a.add_argument("--states", type=int, default=2048)
        if cmd in ("omit", "reading"):
            a.add_argument("ids", nargs="+")
    return p


def _input():
    """功能名：读取命令行标准输入中的单份请求。
    适用条件：通过管道提交带或不带字节顺序标记的 UTF-8 文本。
    子功能：多读一个字节检测是否超过 1 MiB，再按严格的 JSON 规则解析。
    不适用条件：不接受多份拼接的请求，不判断业务字段或读取资格。
    """
    raw = sys.stdin.buffer.read(1048577)
    check(len(raw) <= 1048576, "size")
    return loads(raw.decode("utf-8-sig"))


def _zone(value: str) -> tzinfo:
    """功能名：从本机配置取得显示或排期时区。
    适用条件：持有人给出固定偏移、UTC 或本机时区库中的名称。
    子功能：固定偏移不读取外部数据，命名时区缺少数据库时明确拒绝。
    不适用条件：不从对话猜测地理位置或静默回退到其他时区。
    """
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    from .plugins.planning_rules import offset

    if value in ("UTC", "Z") or value.startswith(("+", "-")):
        return offset(value)
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise Rejected("timezone") from None


def _turns(a, engine: Engine) -> None:
    """功能名：让本地持有人按行测试多轮提示与反馈。
    适用条件：本机私有输入输出流，同一持有人、事项和用途，启动时明确授予通道。
    子功能：一次创建会话，逐行接收消息或回执，返回独立 JSON 和读取计数，结束时释放。
    不适用条件：不把正文当命令，不允许输入流改身份、部件、授权、时钟或预算。
    """
    from .turns import TurnSession

    session = TurnSession(
        engine,
        event=a.event,
        channels=tuple(a.channels),
        related=tuple(a.related),
        topics=tuple(a.topic),
        subject=a.subject,
        aliases=tuple(map(tuple, a.alias)),
        zone=_zone(a.zone) if a.zone is not None else None,
        plan_zone=_zone(a.plan_zone),
        max_input_bytes=a.max_input_bytes,
        max_changes=a.max_changes,
        max_candidates=a.max_candidates,
        max_bytes=a.bytes,
        authorize=lambda cue, enabled: (
            cue.scope == engine.scope and enabled == engine.registry.enabled
        ),
        permit=lambda cue, channel, refs: channel in cue.channels and bool(refs),
    )
    try:
        while line := sys.stdin.buffer.readline(65537):
            check(len(line) <= 65536, "size")
            data = loads(line.decode("utf-8-sig"))
            check(type(data) is dict, "request")
            now = datetime.now(timezone.utc).astimezone()
            if set(data) == {"marker", "feedback"}:
                accepted = session.feedback(data["marker"], data["feedback"], now=now)
                response = {"status": "recorded" if accepted else "unknown_marker"}
            else:
                check(set(data) in ({"message"}, {"message", "silent"}), "fields")
                response = asdict(session.turn(now=now, **data))
                response["cost"] = asdict(session.last_cost)
            sys.stdout.buffer.write((canonical(response) + "\n").encode("utf8"))
            sys.stdout.buffer.flush()
    finally:
        session.close()


def _access(a):
    """功能名：在前台交给独立持有人裁决。适用条件：受信系统账户的交互终端。
    子功能：指定固定账户、持有人、非共享密钥位置，浏览器仅送审，人工逐案确认。
    不适用条件：管道跳过审核、从模型指令加载密钥或证明终端前存在真人。
    """
    from webbrowser import open as open_browser

    from .adapters.local_authority import LocalAuthority, finish
    from .studio.access import AccessConsole
    from .studio.server import access_server

    check(sys.stdin.isatty() and sys.stdout.isatty(), "terminal_required")
    if a.finish is not None:
        check(not a.open, "invalid")
        policy = finish(a.home, a.account, a.holder, a.key_file, a.finish)
        print(f"已补齐第 {policy.revision} 版回执。")
        return
    mode = "new" if a.new else "enroll" if a.enroll else "manage"
    host = LocalAuthority(a.home, a.account, a.holder, a.key_file, mode=mode)

    def announce(message):
        """功能名：打印核对单。适用条件：持有人在私有终端等候一份变更。
        子功能：立即显示全部变更和编号。不适用条件：向浏览器或日志转发启动凭据。
        """
        print(message, flush=True)

    console = AccessConsole(host, announce)
    with access_server(console) as url:
        announce(f"灵枢 · 持有人 {a.holder} · 账户 {a.account} · 授权台有效 15 分钟")
        announce(
            "只在本机打开下方私有链接，请勿转发。确认前请核对全部变更。输入 quit 退出。"
        )
        announce(url)
        if a.open:
            open_browser(url)
        try:
            while (command := input().strip()) != "quit":
                try:
                    result = console.decide(command)
                    if result["status"] == "issued":
                        announce(
                            f"已签发第 {result['revision']} 版，原连接需重新绑定。"
                        )
                    else:
                        announce("已拒绝本次提案，原权限不变。")
                except Rejected as exc:
                    if str(exc) == "locked":
                        break
                    if str(exc) == "stale_access":
                        announce(
                            "授权已换版，本案未签发。请重新打开本机链接，核对新版本。"
                        )
                        continue
                    announce(f"未签发，请核对提案和账户状态（{exc}）。")
                except (OSError, RuntimeError):
                    announce(
                        "未能确认签发结果。请退出后重新核对账本和密钥，勿直接重试。"
                    )
                    break
        except (EOFError, KeyboardInterrupt):
            pass


def run(a):
    """功能名：为本人分派本机工作台命令。
    适用条件：参数由本机命令行解析，所有数据命令均有指定目录和身份。
    子功能：隔离随包方法页与个人工作区，核对范围和快照，分开传递阅读计划与工作流请求。
    不适用条件：不为外部模型开放写入，不代替生产身份校验。
    """
    if a.op == "skill":
        from .adapters.journal import MemoryStore
        from .plugins import evidence_book as book
        from .plugins.evidence_skill import SKILL, run as execute

        if a.verb in ("show", "run", "check"):
            check(a.skill_id == SKILL, "skill_version")
        if a.verb == "run":
            return execute(a.skill_id, _input())
        if a.verb == "check":
            return book.selfcheck()
        library = Engine(MemoryStore(book.BOOK), book.BOOK, builtins())
        return book.handbook(library, getattr(a, "phrase", ""), detail=a.verb == "show")
    if a.op == "access":
        return _access(a)
    if a.op == "originals":
        check(
            a.home.is_absolute() and not a.home.anchor.startswith(("//", "\\\\")),
            "selection",
        )
        if a.kind == "personal":
            scope = Scope(a.project, a.owner)
            return FileStore(a.home, scope).migrate(a.mode, a.expect)
        from .adapters.records import Records
        from .adapters.record_index import migrate

        return migrate(
            Records(a.home, a.account, a.subject, a.session), a.mode, a.expect
        )
    if a.op in ("storage", "unified"):
        from .adapters.shared_journal import SharedJournal
        from .adapters.local_authority import check_joint_reader
        from .adapters.records import Records
        from .studio.server import serve
        from .studio.session import Session
        from .studio.unified import UnifiedDesk

        records = Records(a.home, a.account, a.subject, a.session)
        shared = SharedJournal(records, Scope(a.project, a.owner), a.holder_key_file)
        if a.op == "storage":
            if a.stage == "verify":
                return shared.verify(a.workspace)
            if a.stage == "rollback":
                return shared.rollback(a.target, expect=a.expect)
            return shared.transfer(a.workspace, expect=getattr(a, "expect", None))
        check(0 <= a.port <= 65535, "port")
        if a.shared_store:
            personal = Session(shared)
        else:
            check_joint_reader(records, a.workspace, a.owner, a.holder_key_file)
            personal = Session(FileStore(a.workspace, shared.scope))
        serve(UnifiedDesk(personal, records, a.holder_key_file, edit=a.edit), a.port, a.open)
        return
    if a.op == "managed":
        from .adapters.records import Records
        from .studio.managed import ManagedStudio
        from .studio.server import serve

        check(0 <= a.port <= 65535, "port")
        service = ManagedStudio(
            Records(a.home, a.account, a.subject, a.session),
            holder_key_file=a.holder_key_file,
        )
        serve(service, a.port, a.open)
        return
    if a.op == "studio":
        from .studio.server import serve
        from .studio.session import Session

        check(0 <= a.port <= 65535, "port")
        check(a.workspace or a.checkpoint is None, "checkpoint")
        session = (
            Session(
                FileStore(
                    a.workspace, Scope(a.project, a.owner), checkpoint=a.checkpoint
                )
            )
            if a.workspace
            else Session.practice()
        )
        serve(session, a.port, a.open)
        return None
    scope = Scope(a.project, a.owner)
    if a.op == "reading":
        reading_request = reading.Request(tuple(a.ids), a.items, a.bytes, a.states)
        if early := reading.preflight(reading_request):
            return asdict(early)
    work_request = _input() if a.op == "work" else None
    opening = ReadBudget(a.max_input_bytes, a.max_changes) if a.op == "turns" else None
    if type(work_request) is dict and work_request.get("action") == "preview_turn":
        opening = ReadBudget(
            work_request.get("max_input_bytes", 8 * 1024 * 1024),
            work_request.get("max_changes", 8192),
        )
    store = FileStore(
        a.workspace,
        scope,
        create=a.op == "init",
        checkpoint=getattr(a, "checkpoint", None),
        opening_budget=opening,
    )
    registry = builtins(getattr(a, "match", "related"))
    if a.op == "lookup":
        return store.read().lookup(a.token)
    if a.op == "compare":
        other = FileStore(a.candidate, scope)
        return asdict(compare(store.read(), other.read()))
    if a.op in ("init", "status"):
        log = store.read()
        return {
            "head": log.head,
            "revision": len(log.commits),
            "status": "verified_local_chain",
            "storage": "markdown" if store.markdown else "inline_readonly",
            "scope": asdict(scope),
        }
    now = datetime.now(timezone.utc).astimezone() if opening else datetime.now(ZONE)
    if a.op == "submit":
        raw = sys.stdin.buffer.read(2**23 + 1)
        check(len(raw) <= 2**23, "size")
        ops = tuple(change_from(c) for c in sequence(loads(raw.decode("utf-8-sig"))))
        from .plugins.contact_records import KINDS

        def annotation(n):
            """功能名：识别必须走本人专用入口的记录。
            适用条件：普通提交请求中的新条目或已存在的操作目标。
            子功能：按所属部件及管理种类区分经历核对、工作现场、日程、核对单、人物和个人编目等条目。
            不适用条件：不验证管理正文，也不作为事实可读性判断。
            """
            return (
                n
                and n.role == "control"
                and (
                    (n.part == "contacts" and n.kind in KINDS)
                    or n.kind
                    in (
                        "filing",
                        "saved_search",
                        "excerpt",
                        "bookmark",
                        "checklist",
                        "schedule",
                        "workpoint",
                        "episode",
                        "event_link",
                    )
                )
            )

        check(not any(annotation(c.note) for c in ops), "control")
        targets = {c.target for c in ops if c.target}
        if targets:
            # 联系人、编目和保存查询都用各自的持有人命令处理，包括只指定前一版本的变更。
            check(
                not any(
                    annotation(c.note) and c.note.id in targets
                    for batch in store.read().commits
                    for c in batch.changes
                ),
                "control",
            )
        e = Engine(store, scope, registry)
        return asdict(e.submit(ops, expected=a.expected, token=a.token, known=now))
    e = Engine(store, scope, registry.subset(tuple(a.parts)))
    if a.op == "turns":
        return _turns(a, e)
    if a.op == "work":
        from .workflow import run as workflow

        return workflow(e, work_request, expected=a.expected, now=now)
    if a.op == "context":
        body = sys.stdin.buffer.read(262145) if a.present_stdin else b""
        check(len(body) <= 262144, "size")
        req = Request(
            scope, a.event, tuple(a.require), tuple(a.optional), max_bytes=a.bytes
        )
        return asdict(prepare(e, req, now=now, present=body.decode("utf8")))
    h = Horizon(a.valid_at or now, a.known_by or now, getattr(a, "subject", None))
    if a.op == "reading":
        return asdict(reading.plan(e, reading_request, h))
    if a.op == "catalog":
        filters = checked(_input()) if a.filters_stdin else {}
        check(not a.saved or h == Horizon(now, now), "historical")
        view = e.snapshot(h)
        directory = Catalog(view, history=a.history)
        result = {
            "head": view.head,
            **directory.browse(filters),
            "catalog": directory.describe(filters),
        }
        if a.saved:
            result["catalog"]["saved"] = saved(view)
        e.validate(view)
        return result
    if a.op == "find":
        query = Query(a.phrase, a.limit, a.bytes, a.inspect)
        if not a.filters_stdin:
            return asdict(e.search(a.part, query, h))
        filters = checked(_input())
        if not query.limit or not query.max_bytes or a.part not in e.registry.readers:
            return asdict(e.search(a.part, query, h))
        e = e._for_search()
        base = e.snapshot(h)
        view = e.focus(base, query.phrase)
        if view is None:
            e._certify(base, ())
            return asdict(Result("review"))
        selection = Catalog(view).select(filters)
        result = e.in_view(a.part, query, view, within=selection)
        e._certify(view, (result,))
        return asdict(result)
    if a.op == "handover":
        nodes, details = e.bundle(
            handover(signed=a.signed),
            Budget(a.reads, 4, 1, 2),
            Query(a.phrase, 3, a.bytes),
            h,
        )
        return {
            "parts": [asdict(p) for p in nodes],
            "routes": [
                {"part": k, "status": r.status, "bytes": r.bytes_used}
                for k, r in details
            ],
        }
    v = e.snapshot(h)
    if a.op == "omit":
        result = asdict(Review(v).segment(a.ids))
    elif a.op == "skills":
        result = [asdict(s) for s in learn(v)]
    else:
        raise Rejected("command")
    e.validate(v)
    return result


def main():
    """功能名：执行工作台命令并返回进程退出码。
    适用条件：用户已选定子命令，输出端可接收 UTF-8。
    子功能：解析参数，按规范输出回执，标明格式错误的项目或持有人字段，区分技能暂缓与执行错误。
    不适用条件：不把系统异常原文交给调用者，不将空输出解释为查无记忆。
    """
    args = parser().parse_args()
    try:
        result = run(args)
        if result is not None:
            sys.stdout.buffer.write((canonical(result) + "\n").encode("utf8"))
            if getattr(args, "require_result", False) and not result.get("deliverable"):
                return 3
        return 0
    except (
        Rejected,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        OverflowError,
        OSError,
    ) as exc:
        code = str(exc) if type(exc) is Rejected else "invalid_or_unavailable"
        error = {"error": code}
        if code == "scope":
            for field, label, example in (("project", "项目", "reading_club"), ("owner", "持有人", "owner")):
                if hasattr(args, field) and not key(getattr(args, field)):
                    error.update(field=field, hint=f"{label}标识 --{field} 格式不对。请" + _ID_FORMAT +
                                 f"例如 {example}。打开已有资料时，请沿用创建时的标识。")
                    break
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
