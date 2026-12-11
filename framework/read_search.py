"""授权候选排序，不交付正文，也不持有存储。"""
from dataclasses import dataclass

from framework.conditions import bitemporal_match, condition_match
from framework.contracts import build_untrusted_record, extract_condition_space, validate_v2_request
from framework.security import context_shape, integer
from framework.ranking import append_day_fill, bm25_rank_visible, bucket_query_terms, early_intent, wordset


@dataclass(frozen=True)
class SearchPage:
    locators: tuple[dict, ...] = ()
    has_more: bool = False
    error: str | None = None


def read_search(request, *, context, now, view, postings, body, model, offset=0, rank_key=None,
                bucket_candidates=(), selected_fill_days=(), body_only=False, tie_key=None, matches=None):
    """只消费受信快照及索引；调用者必须在交付前复核当前权限和快照。"""
    req = validate_v2_request(request)
    if req['kind'] != 'Read.search':
        raise ValueError('READ_SEARCH_REQUIRED')
    if not integer(offset) or ('cursor' in req) != (offset > 0):
        raise ValueError('VALIDATED_CURSOR_OFFSET_REQUIRED')
    try:
        actor = context_shape(context)
    except (ValueError, TypeError, RecursionError):
        return SearchPage(error='AUTH_REQUIRED')
    if not integer(now) or now >= actor['expires_at']:
        return SearchPage(error='AUTH_REQUIRED')
    if view.policy_generation != actor['policy_generation']:
        return SearchPage(error='POLICY_CHANGED')
    if postings is None and view.nodes:
        return SearchPage(error='INTEGRITY_FAILURE')
    ids = set()
    tokens = wordset(req['query'])
    for token in tokens:
        ids.update((postings or {}).get(token, ()))
    # Score lexical candidates first; bucket rows are streamed afterward, never replacing BM25.
    condition = extract_condition_space(req['condition_query'])
    point = {req['time_axis']: req['time_point']}
    lexical_ids = set(ids)
    locators = {}
    pool = {}
    try:
        for key in sorted(lexical_ids):
            if key not in view.nodes:
                continue
            if not model.can_read(key, view.nodes, tenant=actor['tenant'], principal=actor['principal'], clearance=actor['clearance']):
                continue
            meta = view.metadata[key]
            verdicts = condition_match(meta['condition_space'], condition), bitemporal_match(meta['bitemporal'], point)
            if 'NO_MATCH' in verdicts:
                continue
            if 'DEFER' in verdicts:
                return SearchPage(error='CONDITION_DEFERRED')
            node = view.nodes[key]
            locator = dict(id=key, revision=node.revision, content_sha=node.content_sha)
            text = body(key, locator['revision'])
            build_untrusted_record(locator, text)
            # The shared index also contains the physical node ID. A hosted
            # search must not let guesses at that ID reveal a match or score.
            if body_only and tokens.isdisjoint(wordset(text)):
                continue
            if matches is not None and not matches(text):
                continue
            locators[key] = locator
            pool[key] = dict(body=text, key='' if body_only else (key if rank_key is None else rank_key(key)))
        lexical_pool = list(pool)
        ranked = bm25_rank_visible(lexical_pool, req['query'], pool, len(lexical_pool), tie_key=tie_key)
        if matches is not None:
            # Substring supplements and date-only fill could reintroduce a rejected hit.
            bucket_candidates = ()
        # Buckets supplement BM25. Scan limit is applied upstream; output quota applies only to matches.
        bucket_seen = set(lexical_pool if body_only else lexical_ids)
        session_added = 0
        bucket_added = 0
        query_terms = bucket_query_terms(req['query'])
        bucket_labels = []
        scoped_matches = []
        fill_candidates = []
        for item in bucket_candidates or ():
            if type(item) is not tuple or len(item) != 2 or type(item[0]) is not str or type(item[1]) is not str:
                continue
            key, label = item
            if key in bucket_seen:
                continue
            bucket_seen.add(key)
            if key not in view.nodes:
                continue
            if not model.can_read(key, view.nodes, tenant=actor['tenant'], principal=actor['principal'], clearance=actor['clearance']):
                continue
            meta = view.metadata[key]
            verdicts = condition_match(meta['condition_space'], condition), bitemporal_match(meta['bitemporal'], point)
            if 'NO_MATCH' in verdicts:
                continue
            if 'DEFER' in verdicts:
                return SearchPage(error='CONDITION_DEFERRED')
            locator = dict(id=key, revision=view.nodes[key].revision, content_sha=view.nodes[key].content_sha)
            text = body(key, locator['revision'])
            hits = sum(1 for term in query_terms if term in text.lower())
            if not hits:
                if label.startswith("day:") and label[4:] in selected_fill_days:
                    created_at = meta.get("created_at")
                    recency = -created_at if type(created_at) is int else 0
                    fill_candidates.append((label, 0, recency, key, locator, text))
                continue
            if label not in bucket_labels:
                bucket_labels.append(label)
            created_at = meta.get("created_at")
            recency = -created_at if type(created_at) is int else 0
            scoped_matches.append((label, -hits, recency, key, locator, text))
        # Sort inside each bucket, keep session first, then round-robin days.
        grouped = {label: [] for label in bucket_labels}
        for row in scoped_matches:
            grouped[row[0]].append(row)
        for label in grouped:
            grouped[label].sort(key=lambda row: (row[1], row[2], row[3] if tie_key is None else tie_key(row[3])))
        session_quota = 2 if early_intent(req["query"]) else 4
        selected = grouped.get("session", [])[:session_quota]
        day_labels = [label for label in bucket_labels if label != "session"]
        positions = {label: 0 for label in day_labels}
        while len(selected) < 8 and day_labels:
            progressed = False
            for label in day_labels:
                pos = positions[label]
                if pos >= len(grouped[label]):
                    continue
                selected.append(grouped[label][pos])
                positions[label] = pos + 1
                progressed = True
                if len(selected) >= 8:
                    break
            if not progressed:
                break
        # Only explicitly/early selected day buckets get no-hit recency fill, after all lexical hits.
        selected = append_day_fill(selected, fill_candidates, limit=8, tie_key=tie_key)
        for label, _hits, _recency, key, locator, text in selected:
            build_untrusted_record(locator, text)
            locators[key] = locator
            pool[key] = dict(body=text, key=key if rank_key is None else rank_key(key))
            ranked.append(key)
    except (OSError, ValueError):
        return SearchPage(error='INTEGRITY_FAILURE')
    end = offset + req['limit']
    return SearchPage(tuple(locators[key] for key in ranked[offset:end]), end < len(ranked))
