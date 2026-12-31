"""已安装的 DSH 接入包。本机试接只装配指定安装目录的模块，不加载日常配置。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from .adapters import dsh_binding, issued_access, record_store
from .adapters.records import Records
from .kernel.ledger import loads
from .kernel.model import Rejected, check
from .studio.managed import ManagedStudio
from .studio.server import Studio

ASSETS = Path(__file__).resolve().parent / "adapters"
HOST_VERSIONS = ("0.2.2-rc.5", "0.3.0-rc.2", "0.3.0-rc.3", "0.3.0-rc.4", "0.3.0-rc.5", "0.4.0-rc.1", "0.4.0-rc.2", "0.4.1-alpha.1")
HELP = {
    "version": "这套 DSH 的插件尚未适配。已核对的版本为 " + "、".join(HOST_VERSIONS) + "。日常使用请从灵枢点「连接 DSH」。",
    "node": "未找到 Node，请检查当前解释器进程的 PATH。",
    "host": "请用 --dsh-root 指定含 package.json 的 DSH 安装绝对目录。",
    "plugin": "安装包缺少 DSH 接入文件，请在同一个虚拟环境重新安装。",
    "native_check": "原生自检未通过，请核对 DSH 依赖、Node 版本和当前解释器的 MCP 安装。",
    "withdraw": "撤回后仍有可交付条目，请停止试接。",
    "personal": "请在持有人终端核对模板、个人库范围和 AI 或程序执行人，已有模板需先撤销。",
    "confirmation": "未确认，授权未变更。",
    "binding_exists": "目标文件已存在。请为新绑定指定另一条本机路径。",
    "binding_changed": "生成期间文件已改变。未交付条目，请检查文件后重新准备。",
    "binding": "请检查绑定文件、绝对路径、本次会话、范围和读写资格。",
    "stale_access": "签发版已变更。请重新确认身份和权限，另建绑定文件。",
}


def host_version(root: Path) -> str:
    """功能名：核对 DSH 程序目录的版本。
    适用条件：安装版自检、绑定准备和 npm 入口。
    子功能：读取核心包清单，精确匹配已复验的两个候选版。
    不适用条件：不从路径名称猜测，不扫描用户配置。
    """
    check(root.is_absolute() and (root / "package.json").is_file(), "host")
    try:
        package = json.loads(
            (root / "node_modules/@deepseek-ai/dsh/package.json").read_bytes()
        )
    except (OSError, ValueError) as exc:
        raise Rejected("version") from exc
    check(
        isinstance(package, dict) and package.get("version") in HOST_VERSIONS, "version"
    )
    return package["version"]


def profile(root: Path, binding: Path | None = None) -> dict:
    """功能名：生成单个宿主插件条目。适用条件：当前解释器已安装灵枢，本机有 DSH。
    子功能：默认保留自行接线入口。指定本机绑定文件时改用原生审批入口。不适用条件：扫描或修改用户配置。
    """
    check(root.is_absolute() and (root / "package.json").is_file(), "host")
    plugin = ASSETS / ("dsh_plugin.mjs" if binding is None else "dsh_host.mjs")
    check(
        all(
            (ASSETS / name).is_file()
            for name in (
                "dsh_plugin.mjs",
                "dsh_session.mjs",
                "dsh_check.mjs",
                "dsh_host.mjs",
            )
        ),
        "plugin",
    )
    access = (
        {"write": False} if binding is None else dsh_binding.descriptor(binding, root)
    )
    return {
        "name": plugin.as_uri(),
        "config": {"dshRoot": str(root), "python": sys.executable, **access},
    }


def review_page():
    """功能名：服务一个人工复核窗口。适用条件：受信任宿主用专用管道启动本进程。
    子功能：绑定本次签发版和单个范围，断开管道关闭服务。不适用条件：公开授权网址或模型调用。
    """
    packet = sys.stdin.buffer.readline(16385)
    check(len(packet) <= 16384 and packet.endswith(b"\n"), "binding")
    data = loads(packet)
    check(
        type(data) is dict
        and data.keys() == {"home", "account", "subject", "session", "scope", "stamp"}
        and type(data["home"]) is str
        and Path(data["home"]).is_absolute()
        and type(data["scope"]) is str,
        "binding",
    )
    store = Records(data["home"], data["account"], data["subject"], data["session"])
    check(store.actor.stamp == data["stamp"], "stale_access")
    page = ManagedStudio(store, review_scope=data["scope"])
    with Studio(page) as server:
        worker = Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        worker.start()
        try:
            print(server.origin + "/#review", flush=True)
            sys.stdin.buffer.read(1)
        finally:
            server.shutdown()
            worker.join()


def _sample(home):
    """功能名：创建临时签发账户。适用条件：自检生成的全新临时目录。
    子功能：分设作者、审核人和另一会话，分别授权。不适用条件：为真实用户签发授权。
    """
    home.mkdir(mode=0o700)
    policy = issued_access.issue(
        home,
        dict(
            revision=1,
            account="example",
            status="current",
            public=False,
            sessions={"writer": "author", "reviewer": "judge", "other": "author"},
            identities=[],
            projects={"demo": ["writer", "reviewer"]},
            shares={},
            withdrawn={},
            rights={"project:demo": {"write": ["writer"], "review": ["reviewer"]}},
        ),
        expected=None,
    )
    record_store.initialize(home, expected=policy.stamp)
    return policy.stamp


def exercise(root: Path):
    """功能名：在隔离 DSH 验证已安装入口。适用条件：本机已有受信任的宿主依赖、Node 和 MCP。
    子功能：独立用户目录、临时账户、原生工具、人工命令、核准前后召回与卸载，输出固定结果。
    不适用条件：加载日常配置、访问真实资料、外部模型或执行升级。
    """
    host_version(root)
    profile(root)
    node = shutil.which("node")
    check(node is not None, "node")
    with tempfile.TemporaryDirectory() as raw:
        work = Path(raw).resolve()
        home = work / "synthetic"
        stamp = _sample(home)
        binding = work / "demo.lsbind"
        dsh_binding.prepare(
            binding,
            home=home,
            account="example",
            subject="author",
            session="writer",
            scope="project:demo",
            write=True,
        )
        env = {
            k: os.environ[k]
            for k in ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "CUDA_VISIBLE_DEVICES",
                      "NVIDIA_VISIBLE_DEVICES", "GGML_VK_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES",
                      "HIP_VISIBLE_DEVICES", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")
            if k in os.environ
        }
        env.update(
            {
                k: str(work)
                for k in (
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "HOME",
                    "DSH_HOME",
                    "XDG_CONFIG_HOME",
                    "XDG_DATA_HOME",
                    "XDG_CACHE_HOME",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                )
            }
        )
        result = subprocess.run(
            [
                node,
                str(ASSETS / "dsh_check.mjs"),
                str(root),
                sys.executable,
                str(home),
                stamp,
            ],
            shell=False,
            cwd=work,
            env=env,
            encoding="utf8",
            errors="replace",
            input=json.dumps(profile(root, binding)),
            capture_output=True,
            timeout=120,
        )
        check(
            result.returncode == 0
            and {"LINGSHU_DSH_OK", "LINGSHU_HOST_OK"}
            <= set(result.stdout.splitlines()),
            "native_check",
        )
        check(
            not Records(home, "example", "author", "writer").search()["hits"],
            "withdraw",
        )
    return dict(status="PASS", synthetic=True, host="isolated", activation="BLOCK")


def personal_command(args):
    """功能名：本机持有人启停 DSH 的个人库模板。适用条件：可信终端、已登记执行人。
    子功能：复核独立密钥、显示真实上限、确认后签发，不写宿主配置。不适用条件：无人值守、自动接管账户。"""
    from .adapters import dsh_personal
    from .adapters.local_authority import LocalAuthority
    from .kernel.ledger import canonical, digest

    check(sys.stdin.isatty() and args.home.is_absolute(), "personal")
    holder = LocalAuthority(args.home, args.account, args.holder, args.holder_key_file)
    enable = args.action == "personal"
    if enable:
        host_version(args.dsh_root)
        profile(args.dsh_root)
        check(
            args.binding.is_absolute()
            and not args.binding.resolve().is_relative_to(args.home.resolve()),
            "binding",
        )
        dsh_binding.check_local_file(args.binding)
        check(
            args.history or args.import_history or not args.history_source, "personal"
        )
    stamp, table, data = dsh_personal.draft(
        holder,
        args.session,
        host=args.dsh_root if enable else None,
        profile=args.profile_dir if enable else None,
        write=enable and args.write,
        ingest=enable and args.import_history,
        history=(
            [item.split("=", 1) for item in args.history_source]
            if enable and (args.history or args.import_history)
            else None
        ),
    )
    if enable:
        check(
            dsh_binding.check_actor(
                args.home,
                args.account,
                data["subject"],
                args.session,
                data["recordScope"],
                data["write"],
            )
            == stamp,
            "stale_access",
        )
    code = digest(table)[:12]
    info = table["governance"]
    print(
        f"账户 {args.account} · 模板来源 {args.session} · 主体 {table['sessions'][args.session]} · 执行人 {info['operators'][args.session]}",
        file=sys.stderr,
    )
    if enable:
        if args.import_history:
            print(
                "自动导入下列来源的全部合格对话文字，持久保存原文和未验证情景。新窗口可按需调阅，无需逐条确认。撤权停止调阅，不擦除本机文件。",
                file=sys.stderr,
            )
        if args.history or args.import_history:
            print(
                "允许同模板窗口主动提供对话。接收方每次选定一份并审批后，模型可以只读调阅用户和助手文字。",
                file=sys.stderr,
            )
            for label, sid in data["history"]:
                print(
                    f"本人确认同一 DSH 配置下的旧会话 {sid} 可供续接，公开短名 {label}",
                    file=sys.stderr,
                )
        mode = "读取、写入、订正、撤回" if args.write else "只读"
        print(
            f"仅限独占的本机 DSH {args.dsh_root}，配置目录 {args.profile_dir}。\n每个普通新会话首次直接输入时请求一次确认，仅 {data['recordScope']} · {mode} · 最长 8 小时。",
            file=sys.stderr,
        )
    else:
        print(
            "撤销此模板，关联的自动接入立即停用。保留原有登记与记忆。", file=sys.stderr
        )
    print(
        f"此次签发会使旧连接及固定版绑定失效。核对后输入 approve {code}",
        file=sys.stderr,
        flush=True,
    )
    try:
        check(input() == "approve " + code, "confirmation")
    except (KeyboardInterrupt, EOFError):
        raise Rejected("confirmation") from None
    if enable:
        dsh_binding.create(args.binding, canonical(data).encode())
    holder.confirm(table, stamp)
    return profile(args.dsh_root, args.binding) if enable else {"status": "revoked"}


def main(argv=None):
    """功能名：定位、验证接入包或接收人工复核通道。适用条件：已安装的本地包。
    子功能：提示缺少的依赖，区分自检和现役接入。不适用条件：改变宿主安装或提供生产登录。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action, label in (
        ("personal", "持有人为普通 DSH 新会话批准个人库模板"),
        ("revoke-personal", "停用本机个人库模板"),
    ):
        cmd = sub.add_parser(action, help=label, allow_abbrev=False)
        for flag in ("home", "holder-key-file"):
            cmd.add_argument("--" + flag, type=Path, required=True)
        for flag in ("account", "holder", "session"):
            cmd.add_argument("--" + flag, required=True)
        if action == "personal":
            for flag in ("dsh-root", "profile-dir", "binding"):
                cmd.add_argument("--" + flag, type=Path, required=True)
            cmd.add_argument("--write", action="store_true")
            cmd.add_argument(
                "--history",
                action="store_true",
                help="允许本人选择已获准的旧对话只读接续",
            )
            cmd.add_argument(
                "--import-history",
                action="store_true",
                help="自动保存明确指定的全部历史来源到受管情景日记（须有本人库写权，不授予助手一般写权）",
            )
            cmd.add_argument(
                "--history-source",
                action="append",
                default=[],
                metavar="短名=会话号",
                help="另行批准已登记的同主体同执行人旧会话，可重复",
            )
    for name, description in (
        ("profile", "输出供宿主编程接入的条目，指定 --binding 则复查原生连接条目"),
        ("check", "使用临时合成账户验证绑定、审批和原生工具"),
        ("prepare", "为一个已核身份和范围新建本机绑定文件并输出原生条目，不改宿主配置"),
    ):
        command = sub.add_parser(
            name, allow_abbrev=False, help=description, description=description
        )
        command.add_argument("--dsh-root", type=Path, required=True)
        if name != "check":
            command.add_argument(
                "--binding",
                type=Path,
                required=name == "prepare",
                help="独立绑定文件的绝对路径，prepare 只新建",
            )
        if name == "prepare":
            command.add_argument(
                "--home", type=Path, required=True, help="受管账户的本机绝对路径"
            )
            command.add_argument("--account", required=True, help="已签发的账户")
            command.add_argument("--subject", required=True, help="宿主已经核实的主体")
            command.add_argument(
                "--session", required=True, help="与 DSH 会话同号的登记会话"
            )
            command.add_argument(
                "--scope",
                required=True,
                help="仅选 session、project、shared 或 self 中的一个范围",
            )
            command.add_argument(
                "--write", action="store_true", help="须另有该范围写权"
            )
    sub.add_parser("review", help="仅供宿主专用管道启动")
    args = parser.parse_args(argv)
    try:
        if args.action == "revoke-personal":
            print(json.dumps(personal_command(args)))
            return 0
        if args.action == "review":
            review_page()
            return 0
        try:
            from mcp.server.lowlevel import Server
            from mcp.server.stdio import stdio_server
        except ImportError:
            parser.error("当前解释器缺少可用的 MCP，请在同一个虚拟环境安装 .[codex]")
        if not callable(Server) or not callable(stdio_server):
            parser.error("MCP 接口不可用，请在同一个虚拟环境安装 .[codex]")
        if args.action == "personal":
            result = personal_command(args)
        elif args.action == "check":
            result = exercise(args.dsh_root)
        elif args.action == "prepare":
            host_version(args.dsh_root)
            profile(args.dsh_root)
            expected = dsh_binding.prepare(
                args.binding,
                home=args.home,
                account=args.account,
                subject=args.subject,
                session=args.session,
                scope=args.scope,
                write=args.write,
            )
            result = profile(args.dsh_root, args.binding)
            check(result["config"]["bindingSha256"] == expected, "binding_changed")
        else:
            host_version(args.dsh_root)
            result = profile(args.dsh_root, args.binding)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Rejected as exc:
        print(
            HELP.get(str(exc), "当前绑定或审阅权限不可用，请由宿主复核。"),
            file=sys.stderr,
        )
        return 2
    except subprocess.TimeoutExpired:
        print("隔离自检超时，请检查宿主依赖与子进程状态。", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, TypeError, subprocess.SubprocessError):
        print(
            "灵枢接入未完成，请检查安装路径、解释器、宿主依赖和当前授权。",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
