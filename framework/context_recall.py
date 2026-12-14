"""任务证据选择与交付前复核：只消费显式、受信的搜索和回读端口。"""
import copy


class RecallBlocked(Exception):
    """不交付证据的原因；调用方负责记录和降级。"""


def matches(row, requirement):
    return row is not None and all(row[k] == requirement[k] for k in ("key","architecture","version","conditions"))


def _unique(rows, requirement):
    found = [row for row in rows if matches(row, requirement)]
    if len(found) > 1:
        raise RecallBlocked('AMBIGUOUS')
    return found[0] if found else None


def select_evidence(task, *, search, get, refetch):
    """任务须已校验；端口按工作单元执行授权、预算和观测。"""
    # 同一任务只有一条 query。仅复用本轮初检，逐项确认与交付前回读均走实时端口。
    hits = search(task['query'], evidence_key=None, limit=4)
    initial = [get(locator) for locator in hits]
    selected = []
    for req in task['requirements']:
        row = _unique(initial, req)
        if task['budget']['retries']:
            refetch()
            hits = search(task['query'], evidence_key=req['key'], limit=64)
            # 触及上限时不能宣称排除了同键冲突。
            if len(hits) >= 64:
                raise RecallBlocked('CANDIDATE_LIMIT')
            row = _unique((get(locator) for locator in hits), req)
        elif row is not None:
            raise RecallBlocked('KEY_CONFIRMATION_REQUIRED')
        if row is None:
            raise RecallBlocked('EVIDENCE_GAP')
        selected.append(row)
    return selected


def revalidate_evidence(task, rows, *, get):
    """必须使用实时回读；失败不返回部分正文。"""
    if len(rows) != len(task['requirements']):
        raise RecallBlocked('EVIDENCE_GAP')
    checked = []
    for old, req in zip(rows, task['requirements']):
        current = get(old['locator'])
        if current != old or not matches(current, req):
            raise RecallBlocked('EVIDENCE_CHANGED')
        checked.append({'body':current['body'], 'citation':copy.deepcopy(current['locator'])})
    return checked
