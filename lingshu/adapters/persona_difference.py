"""只比较同一人格已验证的历史，不激活或更改任何副本。"""
from pathlib import Path

from ..kernel.model import check, Rejected
from . import persona_registry as registry, renewal_data
from .instance import open_instance
from .instance_data import open_clean
from .persona_catalog import active_profile


def difference(left, right):
    """功能名：对照两份经过核验的历史。适用条件：同一人格及同一工作范围。
    子功能：只计算连续共同前缀，独有批次和改动分别计数。不适用条件：共同姓名、近似正文不作共同历史。
    """
    check(left.scope == right.scope, "scope")
    shared = 0
    for a, b in zip(left.commits, right.commits):
        if a.digest != b.digest:
            break
        shared += 1
    ends = [log.commits[shared:] for log in (left, right)]
    if all(ends):
        kind = "fork" if shared else "unknown"
    else:
        kind = "current_newer" if ends[0] else "copy_newer" if ends[1] else "same"
    result = dict(kind=kind, shared=shared)
    if kind != "unknown":
        for name, tail in zip(("current", "incoming"), ends):
            result[name] = dict(count=len(tail), changes=sum(len(item.changes) for item in tail))
    return result


def current(preview, root):
    """功能名：复用已开工作库。适用条件：预览有同库持有者或另一个已登记的本机位置。
    子功能：按真实路径找回被核对的入口。不适用条件：不把登记不全的目录当作现行库。
    """
    if preview.store and preview.store.path.parent.samefile(root):
        return preview.store
    return open_instance(root)


def comparison(preview):
    """功能名：比较已登记主库与候选。适用条件：持有人选择的本机或外部来件。
    子功能：核对工作库指纹、分叉、版本数和审批差异。不适用条件：故障只允许查看，不推断任一方较新。
    """
    owner = preview.info["owner"]
    try:
        row = registry.load(owner)
        if not row or row["hold"] or registry.state(row["main"], owner) != "present":
            return None
        root = Path(row["main"]["path"])
        store = current(preview, root)
        before = renewal_data.stamp(root)
        stats = renewal_data.describe(root, legacy=False)
        with store.lock:
            check(before == renewal_data.stamp(root), "history_changed")
            report = difference(store.read(), open_clean(preview.copy).read())
            return dict(report, root=str(root), generation=row["generation"], stamp=renewal_data.stamp(root),
                        version=active_profile(store)["version"], pending=stats["pending"],
                        editions=stats["editions"], owner=owner)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, Rejected):
        return None
