"""内置检索的请求级端口。磁盘完整性、时态投影与排序定位各自核验。"""

from __future__ import annotations

from collections import OrderedDict
from datetime import timezone
from threading import RLock

from ..kernel.model import check
from ..kernel.proof import View
from ..kernel.turn_reads import ProjectionWindow, ReadBudget
from . import journal_documents, originals
from .layered_check import Coverage


class _Routes:
    """单个持有人、单个已完整验证的清单。只在这个文件库实例内存活。"""

    def __init__(self, pair):
        """功能名：建立当前版本的原件地址表。
        适用条件：完整打开或成功发布后的快照，原件顺序与提交顺序一致。
        子功能：分开记录正文、来源原话的位置，不将撤回或结案说明配给旧正文。
        不适用条件：按磁盘目录扫描猜测版本、使用索引签发权限。
        """
        self.lock = RLock()
        self.projection = ProjectionWindow()
        self.plans = OrderedDict()
        self._wide_ids = self._wide_key = None
        self.persona_index = None
        self.coverage = Coverage()
        self.addresses = {}
        self.related = {}
        cursor = 0
        for index, batch in enumerate(pair.log.commits):
            for change in batch.changes:
                if change.target is not None:
                    self.related.setdefault(change.target, set()).add(index)
                if change.note is not None:
                    self.addresses[change.note.id] = (cursor, index)
                    cursor += 1
                if change.utterance is not None:
                    cursor += 1
        check(cursor == len(pair.sources), "integrity")

    def project(self, log, horizon, enabled):
        """功能名：仅在适用窗口内重用完整投影。
        适用条件：同一持有人、清单和部件集，实时查询未跨过事件或获知边界。
        子功能：倒退、换对象和到期时丢弃热定位，双时间分离时另算历史投影。
        不适用条件：把上轮的读取授权、查证结论或提醒状态作为本轮输入。
        """
        if horizon.valid_at.astimezone(timezone.utc) != horizon.known_by.astimezone(
            timezone.utc
        ):
            return View(log, horizon, enabled)
        budget = ReadBudget(max_changes=1048576)
        with self.lock:
            view = self.projection.snapshot(log, horizon, enabled, budget)
            if not budget.reused:
                self.plans.clear()
                self._wide_ids = self._wide_key = None
            return view

    def wide_key(self, view, ids):
        """功能名：为当前大筛选集分配内存标识。适用条件：同一投影的不可变编号集。
        子功能：只留一份大集合，完整相等才复用。换集重新分配，旧计划不可命中。
        不适用条件：不凭长度、散列、对象地址或上次授权判断可见性。
        """
        with self.lock:
            current = self.projection.view
            if current is None or view.editions is not current.editions:
                return None
            if ids is not self._wide_ids and ids != self._wide_ids:
                self._wide_ids, self._wide_key = ids, object()
            return self._wide_key

    def plan(self, view, key, value=None):
        """功能名：查询或登记一组精确定位。
        适用条件：当前投影仍是该次查询的投影，键覆盖检索条件、部件和预算。
        子功能：最多保留最近三十二个定位，换投影时拒绝迟到写入。
        不适用条件：跨用户共享、保留正文或将排序结果当成核验回执。
        """
        with self.lock:
            current = self.projection.view
            if current is None or view.editions is not current.editions:
                return None
            if value is not None:
                self.plans[key] = value
                if len(self.plans) > 32:
                    self.plans.popitem(last=False)
            if key in self.plans:
                self.plans.move_to_end(key)
                return self.plans[key]
            return None


class SearchPort:
    """一次内置查询。可复用索引，交付前必须经过 certify。"""

    def __init__(self, store):
        """功能名：准备一次检索。
        适用条件：已打开的个人 Markdown 资料库。
        子功能：保留原端口绑定，等首次实际读取再固定清单。
        不适用条件：通用存储端口或外部插件。
        """
        self.store = store
        self.pair = self.routes = None

    def _pin(self):
        """功能名：在文件锁内重验查询版本。
        适用条件：查询开始、校验视图或交付时。
        子功能：固定清单对象和地址表，提交变更后拒绝继续沿用。
        不适用条件：只校验一次版本或忽略持有人变化。
        """
        pair = self.store._published()
        if self.pair is None:
            check(pair.refs is not None, "integrity")
            if self.store._routes is None:
                self.store._routes = _Routes(pair)
            self.pair, self.routes = pair, self.store._routes
        check(self.pair is pair, "stale_snapshot")

    def read(self):
        """功能名：取得已核验账本的索引视图。
        适用条件：内置查询尚未交付材料。
        子功能：核对当前清单，不重复打开无关的原件。
        不适用条件：以此代替全量读取或向第三方返回内容。
        """
        with self.store.lock:
            self._pin()
            return self.pair.log

    def certify(self, view, ids):
        """功能名：在交付边界复核本次所需材料。
        适用条件：完整投影已决定可见版本、争议组及证据依赖。
        子功能：拒绝未固定的快照，重验批次与范围，按地址复读可见原话，交付前核对清单。
        不适用条件：替未使用的原件出具健康证明，或过滤掉选中但损坏的文件。
        """
        check(self.pair is not None and self.routes is not None, "stale_snapshot")
        batches, positions = self._positions(view, ids)
        self._certify(view, batches, positions, False)

    def certify_event(self, view, event, ids):
        """功能名：在交付边界分层校验个人事项。
        适用条件：本机内置查询已经组包，宿主显式选择增量核验。
        子功能：拒绝未固定的快照，重读事项原件、交付来源与依赖，复核元数据及其他变更。
        不适用条件：不能对其他事项出具全量健康证明。
        """
        check(self.pair is not None and self.routes is not None, "stale_snapshot")
        required = set(ids)
        required.update(
            k for k, row in view.editions.items() if row.note.event == event
        )
        _, positions = self._positions(view, required)
        self._certify(view, range(len(self.pair.refs)), positions, True)

    def _positions(self, view, ids):
        """功能名：展开本轮核验地址。
        适用条件：地址表来自同一发布点。
        子功能：追溯依据、反证、前版、编目及原话。
        不适用条件：不能作为授权决定。
        """
        batches, positions = set(), set()
        for key in view.required_originals(ids):
            offset, index = self.routes.addresses[key]
            batches.add(index)
            batches.update(self.routes.related.get(key, ()))
            positions.add(offset)
            row = view.editions.get(key)
            if row is not None and row.utterance is not None:
                positions.add(offset + 1)
        return batches, positions

    def _certify(self, view, batches, positions, layered):
        """功能名：持锁查验指定范围。
        适用条件：普通查证或整事项交付已确定必验位置。
        子功能：核对前后发布点、范围、元数据与原件，分层模式额外检查全库文件状态。
        不适用条件：不能跨快照沿用版本表。
        """
        with self.store.lock:
            self._pin()
            check(
                view.scope == self.store.scope and view.head == self.pair.log.head,
                "scope",
            )
            if self.pair.refs:
                root = self.store.path.parent
                with journal_documents._database(root, self.store.scope) as db:
                    for index in sorted(batches):
                        journal_documents._entry(db, self.pair.refs[index])
                    if layered:
                        self.routes.coverage.recheck(root, self.pair.sources, positions)
                    elif positions:
                        originals.recheck(
                            root, tuple(self.pair.sources[i] for i in sorted(positions))
                        )
            self._pin()
