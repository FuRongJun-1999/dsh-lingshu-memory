"""本机图书馆的候选箱。候选不属于账本，只有账本上的提交可以证明已保存。"""

from datetime import UTC, datetime
from unicodedata import normalize

from ..kernel import Change, Horizon, Note, View
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key, short
from .durability import ExclusiveFileLock, atomic_write_text, check_local_file

LIMITS = {"head": 64, "title": 64, "body": 1200, "source": 400, "when": 200, "why": 240}
CAPACITY = 16


def validate(data):
    """功能名：核对一条经验的构成。
    适用条件：提交或重新打开一份候选。
    子功能：限制单行长度、必填字段、目标编号和预期账本头，拒绝附带权限参数。
    不适用条件：不替人核实出处或决定这条经验是否值得保存。
    """
    check(
        type(data) is dict and set(data) in (set(LIMITS), {*LIMITS, "target"}), "fields"
    )
    check(all(short(data[k], n) for k, n in LIMITS.items()), "fields")
    check("target" not in data or key(data["target"]), "fields")
    check(
        len(data["head"]) == 64 and set(data["head"]) <= set("0123456789abcdef"),
        "fields",
    )


def document(data, ident, event, occurred):
    """功能名：构造持有人将要确认的图书馆原件。
    适用条件：一条短经验，出处为可核对的文字定位。
    子功能：将适用条件和出处保留在正文，以出处摘要标识同源，记录为陈述。
    不适用条件：不访问链接，不推定独立验证，也不把候选理由当作事实。
    """
    return Note(
        id="cx-" + ident,
        part="library",
        kind="method",
        title=data["title"],
        body=f"{data['body']}\n适用条件　{data['when']}\n出处　{data['source']}",
        source="cx-src-" + digest(data["source"]),
        event=event,
        occurred=occurred,
    )


def prepare(log, event, data, ident, now):
    """功能名：重验当前版本并生成单次变更。
    适用条件：新增经验，或修订本入口此前确认的确切版本。
    子功能：限定同一事项、可读原件和提交沿革，保留被订正版本的生效时间。
    不适用条件：不替换手工记录，不处理撤回、归档、冲突或重新定时。
    """
    check(data["head"] == log.head, "stale_snapshot")
    target = data.get("target")
    old = None
    view = View(log, Horizon(now, now), frozenset({("library", "method")}))
    visible = view.readable(event)
    if target:
        check(target in visible, "target")
        row = view.editions[target]
        commit = log.commits[row.revision - 1]
        check(
            target.startswith("cx-")
            and commit.token == target
            and len(commit.changes) == 1
            and row.note.source.startswith("cx-src-")
            and row.note.root
            and not row.note.against
            and row.note.until is None,
            "target",
        )
        old = row.note
    title = normalize("NFKC", data["title"]).casefold()
    check(
        not any(
            k != target and normalize("NFKC", view.live[k].title).casefold() == title
            for k in visible
        ),
        "existing_title",
    )
    note = document(data, ident, event, old.occurred if old else now)
    if old:
        check((old.title, old.body) != (note.title, note.body), "unchanged")
    return old, Change("correct" if old else "add", target=target, note=note)


class ProposalBox:
    """一个可信本机目录中的独立待办文件，与账本共用范围，不进入检索。"""

    def __init__(self, store, event):
        """功能名：把候选箱绑定到指定目录、持有人与事项。
        适用条件：宿主已打开有历史锚点的个人文件库。
        子功能：按绑定分隔待办与锁，标识包含版本和全部提案字段。
        不适用条件：不接受模型指定目录，不代替操作系统的访问控制。
        """
        check(store.markdown and short(event, 96), "workspace")
        self.store, self.event = store, event
        self.binding = digest(
            [
                "codex-proposal/1",
                str(store.path.resolve()),
                store.scope.project,
                store.scope.owner,
                event,
            ]
        )
        self.path = store.path.with_name(f"pending-{self.binding}.json")
        self.lock = ExclusiveFileLock(self.path.with_suffix(".lock"))

    def _read(self):
        """功能名：复核候选箱中每份内容。
        适用条件：持有候选锁。
        子功能：限制文件、数量与字段，逐件核对绑定和内容指纹。
        不适用条件：无法防止有本机写权限的人重造整个文件。
        """
        check_local_file(self.path)
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(262145)
        except FileNotFoundError:
            return {}
        check(len(raw) <= 262144, "inbox")
        items = loads(raw.decode("utf8"))
        check(type(items) is dict and len(items) <= CAPACITY, "inbox")
        for ident, data in items.items():
            validate(data)
            check(ident == digest([self.binding, data]), "inbox")
        return items

    def _save(self, items):
        """功能名：替换本事项的候选清单。
        适用条件：锁内更新已检查的候选。
        子功能：复用本机原子文本替换，仅写待办文件。
        不适用条件：不签发账本提交回执。
        """
        atomic_write_text(self.path, canonical(items), durable=False)

    def propose(self, data):
        """功能名：暂存经验并返回稳定编号。
        适用条件：已用 recall 得到当前版本，来源和适用条件明确。
        子功能：相同请求复用待办或原回执，拒绝过期、新增超额与无效修订。
        不适用条件：此调用永远不能批准、驳回或写入正式记忆。
        """
        validate(data)
        ident = digest([self.binding, data])
        with self.lock:
            log = self.store.read()
            receipt = log.lookup("cx-" + ident)
            if receipt["status"] == "committed":
                return dict(receipt, proposal=ident, id="cx-" + ident)
            prepare(log, self.event, data, ident, datetime.now(UTC))
            items = self._read()
            if ident not in items:
                check(len(items) < CAPACITY, "full")
                items[ident] = data
                self._save(items)
            return {"status": "pending", "proposal": ident}

    def pending(self):
        """功能名：供本机持有人查看候选。
        适用条件：准备逐件审批或中断后恢复。
        子功能：返回独立清单快照，实际决定时再校验内容和账本。
        不适用条件：不向模型列出待办。
        """
        with self.lock:
            return self._read()

    def decide(self, ident, approve):
        """功能名：执行一次持有人决定。
        适用条件：已展示完整候选和确切版本差异，持有人指定该内容指纹。
        子功能：锁内重查，幂等提交，提交后才清待办，中断凭账本回执恢复。
        不适用条件：不给 MCP 注册，不自动合并已改变的账本。
        """
        check(type(approve) is bool, "decision")
        with self.lock:
            items = self._read()
            token = "cx-" + ident
            log = self.store.read()
            receipt = log.lookup(token)
            if receipt["status"] != "committed":
                check(ident in items, "missing")
                if approve:
                    now = datetime.now(UTC)
                    _, change = prepare(log, self.event, items[ident], ident, now)
                    self.store.write(
                        (change,), expected=log.head, token=token, known=now
                    )
                    receipt = self.store.read().lookup(token)
                    check(receipt["status"] == "committed", "unconfirmed")
                else:
                    receipt = {"status": "dismissed"}
            if ident in items:
                del items[ident]
                self._save(items)
            return dict(receipt, proposal=ident)
