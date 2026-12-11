"""可见候选池内的确定性排序，不访问存储。"""
import math
import re


def wordset(text):
    return frozenset(re.findall(r"[a-z0-9_]+|[㐀-鿿]", text.lower()))


EARLY_QUERY_TERMS = ("最早", "最初", "第一次", "头一次", "头回", "初次", "当初", "以前", "从前", "很久以前", "上次", "上一回", "上回", "那回", "那次", "当年", "那时候")

def early_intent(query):
    text = str(query or "")
    return any(term in text for term in EARLY_QUERY_TERMS)


def bucket_query_terms(query):
    """Frozen bucket-scope matching: split spans and add Chinese bigrams."""
    out, seen = [], set()
    for segment in re.split(r"[\s,，、;；。！？:：()（）\[\]【】]+", query or ""):
        segment = segment.lower()
        if len(segment) < 2:
            continue
        if segment not in seen:
            seen.add(segment)
            out.append(segment)
        if len(segment) >= 4 and re.search(r"[\u4e00-\u9fff]", segment):
            for index in range(len(segment) - 1):
                bigram = segment[index:index + 2]
                if bigram not in seen:
                    seen.add(bigram)
                    out.append(bigram)
    return out


def append_day_fill(selected, fill_candidates, limit=8, *, tie_key=None):
    """Append time-ordered no-hit rows by day round-robin after lexical matches."""
    if len(selected) >= limit:
        return selected
    labels = list(dict.fromkeys(row[0] for row in fill_candidates))
    groups = {label: [] for label in labels}
    for row in fill_candidates:
        groups[row[0]].append(row)
    for label in groups:
        groups[label].sort(key=lambda row: (row[2], row[3] if tie_key is None else tie_key(row[3])))
    positions = {label: 0 for label in labels}
    while len(selected) < limit and labels:
        progressed = False
        for label in labels:
            pos = positions[label]
            if pos >= len(groups[label]):
                continue
            selected.append(groups[label][pos])
            positions[label] = pos + 1
            progressed = True
            if len(selected) >= limit:
                break
        if not progressed:
            break
    return selected


def doc_terms(record: dict) -> list[str]:
    text_val = record["body"] + " " + record.get("key", "")
    return re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]", text_val.lower())


def bm25_rank_visible(visible_keys: list[str], query: str, records: dict[str, dict], limit: int,
                      *, k1: float = 1.5, b: float = 0.75, tie_key=None) -> list[str]:
    """Compute Okapi BM25 strictly inside already-authorized visible_keys."""
    n_docs = len(visible_keys)
    if n_docs == 0 or limit <= 0:
        return []
    q_tokens = sorted(set(re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]", query.lower())))
    docs = {k: doc_terms(records[k]) for k in visible_keys}
    avgdl = sum(len(t) for t in docs.values()) / n_docs
    if avgdl <= 0:
        return sorted(visible_keys, key=tie_key)[:limit]
    df = {t: sum(1 for terms in docs.values() if t in terms) for t in q_tokens}
    scores = {}
    for k, terms in docs.items():
        dl = len(terms)
        tf_map: dict[str, int] = {}
        for t in terms:
            tf_map[t] = tf_map.get(t, 0) + 1
        score = 0.0
        for t in q_tokens:
            tf = tf_map.get(t, 0)
            if tf == 0:
                continue
            idf = math.log((n_docs - df[t] + 0.5) / (df[t] + 0.5) + 1.0)
            denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
            score += idf * ((tf * (k1 + 1.0)) / denom)
        scores[k] = round(score, 12)
    return sorted(visible_keys, key=lambda key: (-scores[key], key if tie_key is None else tie_key(key)))[:limit]
