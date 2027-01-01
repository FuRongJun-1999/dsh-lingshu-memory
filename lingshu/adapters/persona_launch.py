"""持有人点击后打开一份单独的助手。只从固定安装位置选程序，不解析第三方启动脚本。"""

from __future__ import annotations

from contextlib import suppress
import json
import os
from pathlib import Path
from queue import Queue, Empty
import re
import secrets
import subprocess
from threading import Thread
import webbrowser

from ..kernel.model import check
from . import assistant, dsh_home
from .durability import atomic_write_text, check_local_file
from .persona_choices import private_link, private_path

VERSIONS = ("0.4.1-alpha.1", "0.4.0-rc.2", "0.4.0-rc.1", "0.3.0-rc.5", "0.3.0-rc.4", "0.3.0-rc.3", "0.3.0-rc.2", "0.2.2-rc.5")


def regular(path):
    """功能名：限定正式程序位置。适用条件：工作台自行拼出的绝对地址。
    子功能：剔除网络、重定向、目录及缺失文件。不适用条件：不接受网页或助手提供的启动参数。
    """
    if (
        not path.is_absolute()
        or ".." in path.parts
        or path.anchor.startswith(("//", "\\\\"))
    ):
        return False
    try:
        assistant._directories(path.parent)
        check_local_file(path)
        return path.is_file()
    except (ValueError, OSError):
        return False


def runtime(host, root):
    """功能名：查找本人已装的受支持入口。适用条件：本机图形试用版。
    子功能：按受管助手目录、Node 兼容范围和固定发行包识别普通安装。不适用条件：不运行下载器、自定义命令和工作目录中的脚本。
    """
    if os.name != "nt":
        return None
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    if host == "codex":
        folder = local / "OpenAI/Codex/bin"
        assistant._directories(folder)
        if folder.is_dir() and folder.is_absolute():
            candidates = [
                p / "codex.exe"
                for p in folder.iterdir()
                if re.fullmatch("[0-9a-fA-F]{8,64}", p.name)
            ]
            valid = [
                p for p in candidates if regular(p) and dsh_home._owned([p.parent, p])
            ]
            if valid:
                return (max(valid, key=lambda x: x.stat().st_mtime_ns),)
        return None
    import win32api

    node = Path(os.environ.get("ProgramFiles", "")) / "nodejs/node.exe"
    if not regular(node):
        return None
    info = win32api.GetFileVersionInfo(str(node), "\\")
    ver = (
        info["FileVersionMS"] >> 16,
        info["FileVersionMS"] & 65535,
        info["FileVersionLS"] >> 16,
    )
    roots = [p.parent for p in assistant._targets(host, root)]
    for release in VERSIONS:
        if ver < (24, 9, 0) or (
            release != "0.2.2-rc.5"
            and not ((24, 22, 3) <= ver < (25, 0, 0) or ver >= (26, 13, 1))
        ):
            continue
        npm = Path(os.environ.get("APPDATA", "")) / "npm"
        for folder in [*(p / ("dsh-" + release) for p in roots), *roots, npm]:
            package = folder / "node_modules/@deepseek-ai/dsh"
            cli = package / "lib/bin.js"
            manifest = package / "package.json"
            if not (
                regular(cli)
                and regular(manifest)
                and dsh_home._owned((folder, package, cli, manifest))
            ):
                continue
            doc = json.loads(assistant._read(manifest))
            if doc.get("name") == "@deepseek-ai/dsh" and doc.get("version") == release:
                return node, cli
    return None


def environment(program, home):
    """功能名：创建专用的独立用户目录。适用条件：仅本次持有人打开的助手。
    子功能：保留系统运行环境与已有设备屏蔽，分离工作区、账号目录和两种助手设置。不适用条件：不抄取日常密钥和模型配置。
    """
    keep = {
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "PATHEXT",
        "COMSPEC",
        "TEMP",
        "TMP",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMDATA",
        "LANG",
        "LC_ALL",
        "TERM",
        "COLORTERM",
        "USERDOMAIN",
        "USERNAME",
        "CUDA_VISIBLE_DEVICES",
        "NVIDIA_VISIBLE_DEVICES",
        "GGML_VK_VISIBLE_DEVICES",
        "ROCR_VISIBLE_DEVICES",
        "HIP_VISIBLE_DEVICES",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    user = home / "user"
    work = home / "workspace"
    for folder in (user, work, user / "AppData/Local", user / "AppData/Roaming"):
        assistant._directories(folder, create=True)
    path = [
        str(program.parent),
        str(Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "System32"),
    ]
    env.update(
        PATH=os.pathsep.join(path),
        HOME=str(user),
        USERPROFILE=str(user),
        LOCALAPPDATA=str(user / "AppData/Local"),
        APPDATA=str(user / "AppData/Roaming"),
        DSH_HOME=str(home if home.name == "dsh" else user / ".dsh"),
        CODEX_HOME=str(home if home.name == "codex" else user / ".codex"),
        DO_NOT_TRACK="1",
        DSH_TELEMETRY="0",
    )
    return env, work


def job_for(process):
    """功能名：管理当前工作台启动的隐藏网页。适用条件：已创建的独立 DSH 进程。
    子功能：Windows 退出时一并释放本次子进程。不适用条件：不操作其他窗口、日常助手和系统显示。
    """
    if os.name != "nt":
        return None
    import win32api
    import win32job

    job = win32job.CreateJobObject(None, "Lingshu-" + secrets.token_hex(16))
    info = win32job.QueryInformationJobObject(
        job, win32job.JobObjectExtendedLimitInformation
    )
    info["BasicLimitInformation"]["LimitFlags"] |= (
        win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    win32job.SetInformationJobObject(
        job, win32job.JobObjectExtendedLimitInformation, info
    )
    target = win32api.OpenProcess(0x0101, False, process.pid)
    try:
        win32job.AssignProcessToJobObject(job, target)
    finally:
        target.Close()
    return job


def interactive(program, work, env):
    """功能名：交给本机独立 Codex 交互窗口。适用条件：持有人选择该入口。
    子功能：仅打开新界面，不指定任务。不适用条件：不复用日常配置、账号和工作目录。
    """
    subprocess.Popen(
        [*program, "--cd", str(work), "--no-alt-screen"],
        cwd=work,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


class Web:
    """只在工作台存活时保留本机 DSH 地址，不向助手、磁盘和日志返回浏览器口令。"""

    def __init__(self, program, env, work):
        """功能名：打开一个独立的本机 DSH 网页。适用条件：持有人已选择本机安装和对应人格。
        子功能：指定独立工作区和回环随机端口，等待 DSH 官方就绪消息。不适用条件：不打开常用配置、不主动发送提问。
        """
        file = work.parent / "workspace.yml"
        config = [
            dict(id="workspace-controller", config=dict(documentsDirectory=str(work)))
        ]
        if os.path.lexists(file):
            check_local_file(file)
        atomic_write_text(file, json.dumps(config), durable=True)
        self.job = None
        self.process = subprocess.Popen(
            [
                *program,
                "web",
                "--patch",
                file,
                "--no-open",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=work,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ready = Queue()

        def watch():
            """功能名：内存接收启动地址。适用条件：本次进程专用管道。
            子功能：只采纳回环主机的首个就绪通知并继续排空输出。不适用条件：不展示或记录其他输出。
            """
            found = False
            for line in self.process.stdout:
                if not found:
                    plain = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
                    match = re.fullmatch(
                        r"dsh web:\s+(http://127\.0\.0\.1:[0-9]{1,5}(?:/[^\s]*)?)",
                        plain,
                    )
                    if match:
                        ready.put(match[1])
                        found = True
            if not found:
                ready.put(None)

        try:
            self.job = job_for(self.process)
            Thread(target=watch, daemon=True).start()
            self.url = ready.get(timeout=25)
            check(self.url and self.process.poll() is None, "launch_unavailable")
        except Exception:
            self.close()
            raise

    def close(self):
        """功能名：释放工作台自己启动的隐藏 DSH。适用条件：人类主动断开或退出。
        子功能：先关闭输入，超时只结束本次子进程组。不适用条件：不终止其他助手或用户自己打开的命令行。
        """
        proc = self.process
        try:
            with suppress(OSError):
                proc.stdin.close()
            if proc.poll() is None:
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=1.5)
            if proc.poll() is None:
                proc.terminate()
        finally:
            if self.job:
                self.job.Close()
                self.job = None
            with suppress(OSError, subprocess.TimeoutExpired):
                proc.wait(timeout=3)
                proc.stdout.close()


def launch(directory, store, host):
    """功能名：选定人格并打开独立聊天。适用条件：持有人点击，新库已有核准人格。
    子功能：自动接入、核对来源、打开本机空白聊天页或独立 Codex 交互窗口。不适用条件：不调用模型、泄露用户令牌或自动发消息。
    """
    from .persona_catalog import active_profile

    check(host in ("codex", "dsh"), "arguments")
    check(active_profile(store)["confirmed"], "profile_unconfirmed")
    check(not directory.owner_for(store).settings()[0], "paused")
    root = store.path.parent
    try:
        program = runtime(host, root)
        check(program, "launch_unavailable")
        link = private_link(root, host)
        current = link.summary()
        check(
            not current["conflict"]
            and not current["uncertain"]
            and not current["waiting"],
            "persona_conflict",
        )
        env, work = environment(program[0], link.path.parent)
        if host == "dsh":
            web = directory.webs.get(link.key)
            if web is None or web.process.poll() is not None:
                if web is not None:
                    web.close()
                web = Web(program, env, work)
                directory.webs[link.key] = web
            if not webbrowser.open_new_tab(web.url):
                directory.webs.pop(link.key).close()
                check(False, "launch_unavailable")
        else:
            interactive(program, work, env)
    except (OSError, ImportError, Empty, subprocess.SubprocessError, webbrowser.Error):
        check(False, "launch_unavailable")
    return dict(open=store.scope.owner, launched=host)


def disconnect(directory, link):
    """功能名：断开此人格的独立入口。适用条件：持有人在连接列表点选并确认。
    子功能：复验路径、实例和 managed 连接，只移除本程序添加的条目。不适用条件：不删除历史、配置文件中的其他内容或日常连接。
    """
    check(private_path(link.root, link.host) == link.path, "selection")
    with assistant.locked_paths(link.path):
        before = assistant._read(link.path)
        doc = assistant.inspect(link.host, before)
        check(
            doc.managed and assistant._same_instance(doc.entry, link.root),
            "stale_snapshot",
        )
        assistant._save(link.path, before, doc.base, link.host)
    if link.key in directory.webs:
        directory.webs.pop(link.key).close()
    return dict(status="disconnected")
