"""Rebuildable day/session bucket projection for synthetic shadow storage."""
from datetime import datetime
import hashlib
import json
import re
from datetime import date

from framework.ranking import early_intent

FORMAT_VERSION = 1
UNATTRIBUTED = "unattributed"
MAX_SCAN_PER_BUCKET = 800
DEFAULT_TOTAL_CAP = 8
SESSION_QUOTA = 4
DAY_LOOKBACK = 14
EARLY_SCAN_DAYS = 16

def explicit_query_dates(query, now):
    text = str(query or "")
    dates = set()
    for year, month, day in re.findall(r"(20[0-9]{2})[-/](\d{1,2})[-/](\d{1,2})", text):
        try:
            dates.add(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    try:
        year = datetime.fromtimestamp(now).year
    except (TypeError, ValueError, OverflowError, OSError):
        return dates
    for month, day in re.findall(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", text):
        try:
            dates.add(date(year, int(month), int(day)).isoformat())
        except ValueError:
            continue
    return dates

def local_day(created_at):
    """Integer Unix seconds to host-local date, matching the frozen baseline."""
    if type(created_at) is not int or created_at < 0:
        return None
    try:
        return datetime.fromtimestamp(created_at).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None

def _tenant_bucket_key(tenant):
    return hashlib.sha256(str(tenant).encode("utf-8")).hexdigest()


def _session_bucket_key(tenant, session_id):
    payload = json.dumps([tenant, session_id], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()

def build_bucket_maps(metadata, *, tie_key=None):
    """Build deterministic tenant-scoped maps from verified metadata."""
    days, sessions = {}, {}
    for node_id in sorted(metadata, key=tie_key):
        meta = metadata[node_id]
        if type(meta) is not dict or meta.get("state") != "active":
            continue
        tenant = meta.get("tenant")
        if type(tenant) is not str or not tenant:
            continue
        day = local_day(meta.get("created_at"))
        if day is not None:
            days.setdefault(_tenant_bucket_key(tenant), {}).setdefault(day, []).append(node_id)
        sid = meta.get("session_id")
        if type(tenant) is str and tenant and type(sid) is str and sid and sid != UNATTRIBUTED:
            sessions.setdefault(_session_bucket_key(tenant, sid), []).append(node_id)
    return {"format_version": FORMAT_VERSION, "days": days, "sessions": sessions}

def candidate_ids(bucket_maps, session_id, now, *, tenant=None, metadata=None,
                  total_cap=DEFAULT_TOTAL_CAP, session_quota=SESSION_QUOTA,
                  day_lookback=DAY_LOOKBACK, query=None, day_evidence=None, tie_key=None):
    """Return bounded scan candidates; caller filters terms and applies cap after matches."""
    if type(bucket_maps) is not dict or bucket_maps.get("format_version") != FORMAT_VERSION:
        return []
    if any(type(v) is not int or v < 0 for v in (now, total_cap, session_quota, day_lookback)):
        return []
    if total_cap == 0:
        return []
    metadata = metadata if type(metadata) is dict else {}
    recency = lambda nid: (-(metadata.get(nid, {}).get("created_at", 0)
                             if type(metadata.get(nid)) is dict else 0), nid if tie_key is None else tie_key(nid))
    out, seen = [], set()
    if type(tenant) is str and tenant and type(session_id) is str and session_id and session_id != UNATTRIBUTED:
        bucket_key = _session_bucket_key(tenant, session_id)
        rows = [nid for nid in bucket_maps.get("sessions", {}).get(bucket_key, [])
                if type(nid) is str and type(metadata.get(nid)) is dict
                and metadata[nid].get("tenant") == tenant
                and metadata[nid].get("state") == "active"
                and metadata[nid].get("session_id") == session_id]
        rows = rows[:MAX_SCAN_PER_BUCKET]
        rows.sort(key=recency)
        for node_id in rows:
            if node_id not in seen:
                out.append((node_id, "session"))
                seen.add(node_id)
    current_day = local_day(now)
    if current_day is None or day_lookback == 0 or type(tenant) is not str or not tenant:
        return out
    base = datetime.fromisoformat(current_day).date()
    days = bucket_maps.get("days", {}).get(_tenant_bucket_key(tenant), {})
    if early_intent(query):
        all_days = sorted(day for day in days if type(day) is str and day <= current_day)
        if len(all_days) <= EARLY_SCAN_DAYS:
            ordered_days = all_days
        else:
            heads, tails = all_days[:4], all_days[-4:]
            ends = []
            for index in range(max(len(heads), len(tails))):
                if index < len(tails):
                    ends.append(tails[-1 - index])
                if index < len(heads):
                    ends.append(heads[index])
            end_rank = {day: index for index, day in enumerate(ends)}
            evidence = day_evidence if type(day_evidence) is dict else {}
            def score(day):
                value = evidence.get(day, 0)
                return value if type(value) is int and value >= 0 else 0
            ordered_days = sorted(all_days, key=lambda day: (-score(day), end_rank.get(day, 10**6), day))[:EARLY_SCAN_DAYS]
            for day in ends:
                if day not in ordered_days:
                    ordered_days.append(day)
    else:
        ordered_days = [(base.fromordinal(base.toordinal() - offset)).isoformat()
                        for offset in range(min(day_lookback, 3660))]
    # Frozen source adds any missing endpoint days after the 16 evidence-ranked days.
    date_limit = EARLY_SCAN_DAYS + 8 if early_intent(query) else min(day_lookback, 3660)
    declared_days = [day for day in sorted(explicit_query_dates(query, now), reverse=True) if day in days and day <= current_day]
    if declared_days:
        ordered_days = (declared_days[:date_limit]
                        + [day for day in ordered_days if day not in declared_days])[:date_limit]
    # Only reason-selected early/declared buckets may fill after lexical matches.
    fill_days = set(ordered_days) if early_intent(query) else set(declared_days)
    rows = []
    for day in ordered_days:
        scoped = [nid for nid in days.get(day, [])
                  if type(nid) is str and type(metadata.get(nid)) is dict
                  and metadata[nid].get("tenant") == tenant
                  and metadata[nid].get("state") == "active"
                  and local_day(metadata[nid].get("created_at")) == day]
        rows.append(sorted(scoped[:MAX_SCAN_PER_BUCKET], key=recency))
    positions = [0] * len(rows)
    while True:
        progressed = False
        for index, ids in enumerate(rows):
            while positions[index] < len(ids) and ids[positions[index]] in seen:
                positions[index] += 1
            if positions[index] >= len(ids):
                continue
            node_id = ids[positions[index]]
            positions[index] += 1
            seen.add(node_id)
            day = ordered_days[index]
            out.append((node_id, "day:" + day))
            progressed = True
        if not progressed:
            break
    return out
