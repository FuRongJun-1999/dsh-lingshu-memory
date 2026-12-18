"""把想起插件接到一个可信的本地会话，隔离反馈回执和短期状态。"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from secrets import token_hex

from .kernel.model import check, instant, key
from .kernel.turn_reads import ReadBudget
from .plugins import planning_rules
from .plugins.activation import Cue, Preview, _Router


@dataclass(frozen=True)
class Cooldown:
    shown: timedelta = timedelta(minutes=10)
    adopted: timedelta = timedelta(days=1)
    dismissed: timedelta = timedelta(hours=6)
    capacity: int = 128

    def __post_init__(self) -> None:
        """功能名：配置有时限的会话提醒记忆。
        适用条件：宿主按场景设定展示、采用和暂时忽略时长与容量。
        子功能：限制最大保存量，允许零时长以便关闭某档抑制。
        不适用条件：永久禁止使用通道授权或静默策略，不靠累积标记实现。
        """
        check(type(self.capacity) is int and 1 <= self.capacity <= 128, "cooldown")
        check(
            all(
                type(d) is timedelta and timedelta() <= d <= timedelta(days=30)
                for d in (self.shown, self.adopted, self.dismissed)
            ),
            "cooldown",
        )


@dataclass(frozen=True)
class _Notice:
    """同一记忆每次展示取得独立回执，重复反馈不会延长有效期。"""

    marker: str
    expires: datetime
    outcome: str = "shown"


class TurnSession:
    """一个宿主会话串行使用。绑定一次范围，每轮仍须明确授权，不写资料库。"""

    def __init__(
        self,
        engine,
        *,
        event: str,
        channels: tuple[str, ...],
        authorize,
        permit,
        topics=(),
        related=(),
        subject=None,
        aliases=(),
        zone=None,
        plan_zone=planning_rules.ZONE,
        discover=True,
        cooldown=Cooldown(),
        max_input_bytes=8 * 1024 * 1024,
        max_changes=8192,
        max_candidates=128,
        max_bytes=8192,
        max_tokens=None,
        count_tokens=None,
    ):
        """功能名：绑定一次可信宿主的逐轮想起策略。
        适用条件：按持有人和会话创建，通道由宿主指定，联想开启时可自动发现可达题名。
        子功能：固定授权回调、可关联事项、对象、时区、词表及限额，初始化会话目录和冷却表。
        不适用条件：不跨持有人或线程共享，不接收模型提供的权限，不在后台自行读聊天。
        """
        check(type(cooldown) is Cooldown, "cooldown")
        check(callable(authorize) and callable(permit), "authorization")
        self._engine = engine
        self._policy = Cue(
            engine.scope,
            event,
            "待接收",
            channels,
            topics,
            related,
            subject=subject,
            aliases=aliases,
            zone=zone,
            plan_zone=plan_zone,
            discover=discover,
        )
        self._router = _Router(self._policy, session=True)
        self._options = dict(
            authorize=authorize,
            permit=permit,
            max_bytes=max_bytes,
            max_tokens=max_tokens,
            count_tokens=count_tokens,
            max_candidates=max_candidates,
        )
        self._limits = (max_input_bytes, max_changes)
        self._cooldown = cooldown
        self._recent = OrderedDict()
        self._last = None
        self._busy = False
        self._closed = False
        self.last_cost = ReadBudget(*self._limits)

    def _advance(self, now: datetime) -> datetime:
        """功能名：按经过的真实时长回收提醒位置。
        适用条件：宿主提供带时区且不倒退的时钟。
        子功能：按统一时间清理过期标识，跨午夜和夏令时仍按实际时长计时。
        不适用条件：倒退重放必须另开会话，不能借旧时钟复活过期标识。
        """
        check(not self._closed and not self._busy, "session")
        check(instant(now), "time")
        stamp = now.astimezone(timezone.utc)
        check(self._last is None or stamp >= self._last, "clock_regression")
        self._last = stamp
        for ident, notice in tuple(self._recent.items()):
            if notice.expires <= stamp:
                del self._recent[ident]
        return stamp

    def turn(
        self, message: str, *, now: datetime, silent: bool = False, expected=None
    ) -> Preview:
        """功能名：接收一轮用户消息并自动登记已返回的建议。
        适用条件：会话仍开启，宿主按原顺序传入每轮消息。
        子功能：限制输入、候选、输出，为每次展示单独签发回执，超容量淘汰最早条目。
        不适用条件：返回建议只开始短冷却，不等同实际采用、执行、写入或通知用户。
        """
        stamp = self._advance(now)
        self.last_cost = ReadBudget(*self._limits)
        cue = replace(
            self._policy, message=message, silent=silent, seen=tuple(self._recent)
        )
        self._busy = True
        try:
            result = self._router.run(
                self._engine,
                cue,
                now=now,
                expected=expected,
                budget=self.last_cost,
                **self._options,
            )
            if result.status != "suggest":
                return result
            if not self._cooldown.shown:
                return replace(result, marker=None)
            notice = _Notice(token_hex(16), stamp + self._cooldown.shown)
            self._recent[result.marker] = notice
            while len(self._recent) > self._cooldown.capacity:
                self._recent.popitem(last=False)
            return replace(result, marker=notice.marker)
        except Exception:
            self._router.clear()
            raise
        finally:
            self._busy = False

    def feedback(self, marker: str, outcome: str, *, now: datetime) -> bool:
        """功能名：调整已交付建议的会话有效期。
        适用条件：宿主明确反馈采用、暂时忽略或恢复，标识仍属于本会话。
        子功能：过期、陌生和已淘汰标识返回假，可提前恢复，不累计重复反馈时长。
        不适用条件：不写搜索热度、账本或执行回执，不以反馈改变事实和权限。
        """
        check(
            key(marker) and outcome in ("adopted", "dismissed", "release"), "feedback"
        )
        stamp = self._advance(now)
        for ident, notice in self._recent.items():
            if notice.marker == marker:
                break
        else:
            return False
        if notice.outcome == outcome:
            return True
        del self._recent[ident]
        duration = {
            "adopted": self._cooldown.adopted,
            "dismissed": self._cooldown.dismissed,
            "release": timedelta(),
        }[outcome]
        if duration:
            self._recent[ident] = _Notice(marker, stamp + duration, outcome)
        return True

    def close(self) -> None:
        """功能名：释放本会话的目录与提醒回执。
        适用条件：会话已结束或切换持有人。
        子功能：释放投影、提示、冷却表和回调，关闭后拒绝再次使用。
        不适用条件：不删除账本或宿主保存的其他资料。
        """
        check(not self._busy, "session")
        self._router.clear()
        self._recent.clear()
        self._engine = None
        self._options.clear()
        self._closed = True
