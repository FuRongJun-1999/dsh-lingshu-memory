"""在已有的同锁授权视图内复查原件限制，拒绝错版和缺失标记。"""

from framework.protection_flags import projection
from .model import check

SERIES = "protection"
LABELS = {"protected": "不可遗忘", "immutable": "不可覆盖"}


def flags(book, chain, *, watch=False):
    """功能名：读取原件的两项保护。适用条件：已通过读权检查的同一原件完整版本链。
    子功能：以原件首版和修订序号定位持有人标记，核对登记时的具体版本。原生无登记按普通原件，登记缺项或定位不符则未知。
    不适用条件：不把旧库未裁决资料当作原生无登记记录，不接受聊天、标题或重要性文字。
    """
    root = chain[0]
    if watch:
        book.get(SERIES, root, watch=True)
    row = book.current(SERIES, root)
    if row is None:
        return {"protected": False, "immutable": False}
    entry = row["values"]
    supplied = entry.get("flags")
    version = entry.get("edition")
    if (version not in chain or row["actor"] != "human" or row["author"] != "本机"
            or set(entry) != {"edition", "flags"}):
        return None
    position = chain.index(version) + 1
    checked = projection(dict(id=root, revision=position), supplied)
    if "error" in checked:
        return None
    return {key: checked[key] for key in LABELS}


def enforce(book, log, changes):
    """功能名：在已有授权内核对变更。适用条件：同锁下完成原件定位的草稿、审批、整理与最终提交。
    子功能：查现行版及其前身，分别阻止遗忘、归档和覆盖，含自动合并的次要原件。不适用条件：不替代可见性或撤销其他限制。
    """
    targets = {c.target: c.op for c in changes if c.target and c.op != "restore"}
    if not targets or not any(series == SERIES for series, _ in book.history):
        return
    previous = {c.note.id: c.target for commit in log.commits for c in commit.changes
                if c.op in ("correct", "change")}
    for target, op in targets.items():
        chain = [target]
        while chain[-1] in previous:
            chain.append(previous[chain[-1]])
        guard = flags(book, chain[::-1], watch=True)
        check(guard is not None, "protection_unknown")
        if op in ("withdraw", "archive"):
            check(not guard["protected"], "cannot_forget")
        else:
            check(not guard["immutable"], "cannot_overwrite")
