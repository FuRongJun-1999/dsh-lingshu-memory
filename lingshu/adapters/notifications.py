"""通知许可和投递回执。只保留实例内标识的摘要和结果，不复制任务正文。"""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from uuid import uuid4

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check
from .instance import catalog
from . import windows_notice

_TABLE = """CREATE TABLE IF NOT EXISTS notification_log (
    ticket TEXT PRIMARY KEY, batch TEXT NOT NULL, result TEXT NOT NULL, at TEXT NOT NULL)"""
RESULTS = {
    "displayed",
    "failed",
    "unconfirmed",
    "missed",
    "pending",
    "stopped",
    "unsupported",
}


def location(store):
    """功能名：区分在用实例与离线副本。适用条件：启动任意通知线程前。
    子功能：关联当前实例和实际路径，复制的旧设置不自动接管新位置。不适用条件：不替换持有人身份。
    """
    return digest(
        [store.scope.owner, os.path.normcase(str(store.path.parent.resolve()))]
    )


def preference(db, store):
    """功能名：取最后一次明确选择。适用条件：已验证的本机目录。
    子功能：默认未开启，搬迁或回退到另一位置须单独启用。不适用条件：不在查询中自动授权。
    """
    row = db.execute(
        "SELECT ref FROM decisions WHERE action='notifications' ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    if row:
        data = loads(row[0])
        if data.get("location") == location(store):
            check(
                type(data["enabled"]) is bool
                and type(data["revision"]) is int
                and type(data["generation"]) is str
                and len(data["generation"]) == 32,
                "integrity",
            )
            return data
    return dict(enabled=False, revision=0, generation="", location=location(store))


def name(data):
    """功能名：生成通知后台单实例名。适用条件：当前桌面、当前路径和有效设置。
    子功能：关闭后重新启用获得独立代次。不适用条件：不在名称内保留路径和工作内容。
    """
    return "Local\\Lingshu.Reminder." + digest([data["generation"], data["location"]])


def available(store, gen):
    """功能名：发送前复核许可。适用条件：后台首次启动、每次唤醒和弹出前。
    子功能：检查本轮代次与暂停开关。不适用条件：不绕过已关闭的设置。
    """
    with catalog(store) as db:
        data = preference(db, store)
        if not data["enabled"] or data["generation"] != gen:
            return "off"
        if db.execute(
            "SELECT 1 FROM requests WHERE state='publishing' LIMIT 1"
        ).fetchone():
            return "paused"
        config = db.execute(
            "SELECT ref FROM decisions WHERE action='configure' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        return "paused" if config and loads(config[0])["paused"] else "ready"


def start(store):
    """功能名：按持有人上次选择恢复后台。适用条件：原位置的 Windows 工作台或连接已启动。
    子功能：只启用配对解释器或本机同包程序，隔离标准流，不等待后台退出。不适用条件：不安装服务、启动项、调度器或推理服务。
    """
    if os.name != "nt":
        return False
    with catalog(store) as db:
        settings = preference(db, store)
    if not settings["enabled"]:
        return False
    if windows_notice.running(name(settings)):
        return True
    root = store.path.parent
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).with_name("灵枢.exe")
        if not executable.is_file():
            return False
        args = [str(executable), "--reminders"]
    else:
        args = [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(Path(__file__).resolve().parents[1] / "reminder_worker.py"),
        ]
    try:
        env = dict(os.environ)
        if getattr(sys, "frozen", False):
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        proc = subprocess.Popen(
            [*args, str(root), settings["generation"]],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            close_fds=True,
        )
        Thread(target=proc.wait, daemon=True, name="LingshuReminderExit").start()
    except (OSError, RuntimeError):
        return False
    return True


def change(store, params):
    """功能名：处理本机提醒开关。适用条件：持有人主动点击当前版本。
    子功能：关停后旧后台立即失去投递资格，重新开启沿用原投递记录。不适用条件：不通过助手变更设置。
    """
    check(
        set(params) == {"enabled", "revision"}
        and type(params["enabled"]) is bool
        and type(params["revision"]) is int,
        "arguments",
    )
    check(os.name == "nt" or not params["enabled"], "notification_unavailable")
    with catalog(store, write=True) as db:
        current = preference(db, store)
        check(current["revision"] == params["revision"], "stale_settings")
        updated = dict(
            current,
            enabled=params["enabled"],
            revision=current["revision"] + 1,
            generation=uuid4().hex,
        )
        db.execute(_TABLE)
        db.execute(
            "INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
            ("notifications", canonical(updated), datetime.now(UTC).isoformat()),
        )
    launched = start(store) if params["enabled"] else False
    return dict(status(store), requested=launched)


def status(store):
    """功能名：显示真实投递状态。适用条件：本机工作台查看当前设置。
    子功能：同时给出开关、后台存活、最后回执和不确定次数。不适用条件：不把发出请求显示成人已看到。
    """
    with catalog(store) as db:
        value = preference(db, store)
        recent = []
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='notification_log' AND type='table'"
        ).fetchone():
            for result, at, count in db.execute(
                "SELECT result,at,count(*) FROM notification_log GROUP BY batch,result,at ORDER BY max(rowid) DESC LIMIT 5"
            ):
                check(result in RESULTS, "integrity")
                recent.append(dict(result=result, at=at, count=count))
    return dict(
        supported=os.name == "nt",
        enabled=value["enabled"],
        revision=value["revision"],
        running=value["enabled"] and windows_notice.running(name(value)),
        recent=recent,
    )


def tickets(db, seen):
    """功能名：排除既有投递。适用条件：同一实例及同一实际安排。
    子功能：过滤已展示、失败、处理中或未知结果，重开时不盲目重发。不适用条件：不按标题合并。
    """
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='notification_log' AND type='table'"
    ).fetchone():
        return set(seen)
    return {
        k
        for k in seen
        if not db.execute(
            "SELECT 1 FROM notification_log WHERE ticket=?", (k,)
        ).fetchone()
    }


def claim(store, gen, due, missed, now):
    """功能名：投递前持久登记。适用条件：当前许可且真实生效的安排已到点。
    子功能：按实例和时间点去重，多项同时到点只弹出一次，过久的错过单独记录。不适用条件：不对未知结果声称成功。
    """
    if available(store, gen) != "ready":
        return None
    with catalog(store, write=True) as db:
        db.execute(_TABLE)
        batch = uuid4().hex
        fresh = tickets(db, due)
        for group, state in ((fresh, "pending"), (tickets(db, missed), "missed")):
            db.executemany(
                "INSERT INTO notification_log VALUES(?,?,?,?)",
                [(k, batch, state, now.isoformat()) for k in sorted(group)],
            )
        return batch if fresh else None


def finish(store, batch, result):
    """功能名：记录系统回执。适用条件：本次通知已被预留。
    子功能：保留实际显示、拒绝和未能确认三种结果。不适用条件：不能再次结算已有回执。
    """
    check(result in RESULTS - {"pending"}, "arguments")
    with catalog(store, write=True) as db:
        db.execute(
            "UPDATE notification_log SET result=? WHERE batch=? AND result='pending'",
            (result, batch),
        )


def marker(store):
    """功能名：检查本机安排可能发生的变更。适用条件：后台等待下一个到点时刻。
    子功能：轻量读取实例文件的变更时间与长度，变化后在持锁快照重算。不适用条件：不依据文件时间推定任何任务完成。
    """
    mark = []
    for file in (
        store.path.parent / "journal.sqlite3",
        store.path.parent / "journal.json",
    ):
        info = file.stat()
        mark.append((info.st_mtime_ns, info.st_size))
    return tuple(mark)
