"""灵枢的可选本机提醒后台。无网络、无模型、无浏览器，仅处理已启用的当前实例。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import sys
from time import monotonic, sleep

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters import notifications, windows_notice
from lingshu.adapters.instance import catalog, open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins.work_clock import schedule


def tick(owner, gen, now, send=windows_notice.show):
    """功能名：核对一轮到点任务。适用条件：已持有本机后台实例锁或隔离验收。
    子功能：先登记再发送，变更、禁用、暂停及缺少实际回执时不声称显示。不适用条件：不执行任务，不替持有人批准或写入记忆。
    """
    store = owner.store
    with store.lock:
        state = notifications.available(store, gen)
        if state != "ready":
            return None if state == "off" else 5
        owner._sync()
        agenda = owner.schedule_at(now)
        due, missed, upcoming = schedule(agenda)
        with catalog(store) as db:
            due = notifications.tickets(db, due)
            missed = notifications.tickets(db, missed)
        delay = max(0.1, min(60, (upcoming - now).total_seconds()))
        if not due and not missed:
            return delay
        batch = notifications.claim(store, gen, due, missed, now)
    if not batch:
        return delay

    def permit():
        """功能名：消息弹出前核查时间与许可。适用条件：一批尚未发出的提醒。
        子功能：检测后台代次、暂停、取消和改期，拒绝旧通知。不适用条件：不代替系统本身的通知策略。
        """
        with store.lock:
            if notifications.available(store, gen) != "ready":
                return False
            if state_sent:
                return True
            return bool(schedule(owner.schedule_at(now))[0] & due)

    def accept(result):
        """功能名：接收系统反馈。适用条件：已按同一时刻登记一笔投递。
        子功能：按批次持久记录，保留可能未送达的状态。不适用条件：不能证明真人阅读。
        """
        nonlocal state_sent
        notifications.finish(store, batch, result)
        state_sent = True

    state_sent = False
    try:
        send(accept, permit)
    except (OSError, RuntimeError, ValueError):
        if not state_sent:
            accept("failed")
    if not state_sent:
        accept("unconfirmed")
    return delay


def serve(root, generation):
    """功能名：运行独立本机提醒。适用条件：用户已在此路径显式开启。
    子功能：单实例、只按变更和到点重读，休眠唤醒立即复核，短时占用重试。不适用条件：不自行创建目录或跨路径恢复权限。
    """
    store = open_instance(root)
    with catalog(store) as db:
        settings = notifications.preference(db, store)
    if not settings["enabled"] or settings["generation"] != generation:
        return 0
    with windows_notice.worker(notifications.name(settings)) as primary:
        if not primary:
            return 0
        owner = Persona(store)
        next_tick = 0
        last = None
        clock = None
        failures = 0
        while True:
            try:
                now = datetime.now(UTC)
                mark = notifications.marker(store)
                if (
                    last != mark
                    or monotonic() >= next_tick
                    or clock is None
                    or abs((now - clock).total_seconds()) > 3
                ):
                    delay = tick(owner, generation, now)
                    if delay is None:
                        return 0
                    next_tick = monotonic() + delay
                    last = mark
                failures = 0
                clock = now
            except (RuntimeError, OSError, sqlite3.Error, Rejected):
                failures += 1
                last = None
                if failures >= 8 or not root.is_dir():
                    return 2
            sleep(max(0.15, min(1, next_tick - monotonic())) if not failures else 1)


def main(args=None):
    """功能名：受限提醒入口。适用条件：固定工作台程序或同包脚本传入路径与代次。
    子功能：仅打开既有实例，错误时静默退出，由工作台报告后台状态。不适用条件：不展示地址、详情或调试日志。
    """
    args = sys.argv[1:] if args is None else args
    if len(args) != 2 or len(args[1]) != 32 or not Path(args[0]).is_absolute():
        return 2
    try:
        return serve(Path(args[0]), args[1])
    except (RuntimeError, OSError, ValueError, sqlite3.Error, Rejected):
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
