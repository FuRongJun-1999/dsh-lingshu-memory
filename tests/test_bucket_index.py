import unittest
from shadow_runtime.bucket_index import build_bucket_maps, candidate_ids, local_day, _tenant_bucket_key, _session_bucket_key


class BucketIndexTests(unittest.TestCase):
    def test_baseline_query_terms_include_chinese_bigrams(self):
        from framework.ranking import bucket_query_terms
        self.assertEqual(bucket_query_terms("江北回声那回到了哪里"), ["江北回声那回到了哪里", "江北", "北回", "回声", "声那", "那回", "回到", "到了", "了哪", "哪里"])
        self.assertEqual(bucket_query_terms("Blue;原始词"), ["blue", "原始词"])

    def test_evidence_tokens_match_frozen_bm25_unicode_terms(self):
        from shadow_runtime.store import _evidence_tokens
        self.assertEqual(list(_evidence_tokens("江北回声 Blue_42")),
                         ["江", "北", "回", "声", "江北", "北回", "回声", "blue", "42"])

    def test_local_day_and_invalid_timestamps(self):
        self.assertEqual(local_day(0), "1970-01-01")
        self.assertIsNone(local_day(True))
        self.assertIsNone(local_day(-1))
        self.assertIsNone(local_day(float("nan")))

    def test_maps_skip_inactive_unattributed_and_bad_dates(self):
        rows = {
            "a": {"state": "active", "tenant": "t1", "created_at": 100, "session_id": "s1"},
            "b": {"state": "active", "tenant": "t1", "created_at": 101, "session_id": None},
            "c": {"state": "superseded", "tenant": "t1", "created_at": 102, "session_id": "s1"},
            "d": {"state": "active", "tenant": "t1", "created_at": True, "session_id": "unattributed"},
        }
        self.assertEqual(build_bucket_maps(rows), {
            "format_version": 1, "days": {_tenant_bucket_key("t1"): {"1970-01-01": ["a", "b"]}}, "sessions": {_session_bucket_key("t1", "s1"): ["a"]}})

    def test_session_first_then_recent_dates_round_robin_and_dedupe(self):
        maps = {"format_version": 1, "sessions": {_session_bucket_key("t", "s"): ["s-old", "s-new", "s-day"]},
                "days": {_tenant_bucket_key("t"): {"1970-01-02": ["s-day", "d-new", "d-newer"],
                         "1970-01-01": ["d-old"]}}}
        meta = {nid: {"created_at": ts, "tenant": "t", "state": "active", "session_id": "s" if nid.startswith("s-") else None}
                for nid, ts in {"s-old": 86401, "s-new": 86402, "s-day": 86403, "d-new": 86404, "d-newer": 86405, "d-old": 1}.items()}
        got = candidate_ids(maps, "s", 172800, tenant="t", metadata=meta, total_cap=8, session_quota=2, day_lookback=3)
        self.assertEqual([x[0] for x in got], ["s-day", "s-new", "s-old", "d-newer", "d-old", "d-new"])
        self.assertEqual(got[0][1], "session")
        self.assertEqual(got[3][1], "day:1970-01-02")

    def test_missing_or_unattributed_session_never_cross_merges(self):
        maps = {"format_version": 1, "sessions": {_session_bucket_key("t", "private-session"): ["secret"]},
                "days": {_tenant_bucket_key("t"): {"1970-01-02": ["date"]}}}
        meta = {"secret": {"tenant":"t","state":"active","session_id":"private-session","created_at":86400},
                "date": {"tenant":"t","state":"active","session_id":None,"created_at":86400}}
        self.assertEqual(candidate_ids(maps, "unattributed", 172800, tenant="t", metadata=meta, total_cap=2),
                         [("date", "day:1970-01-02")])
        self.assertNotIn("secret", [x[0] for x in candidate_ids(maps, None, 172800, tenant="t", metadata=meta, total_cap=8)])

    def test_same_session_label_isolated_by_tenant(self):
        maps = {"format_version": 1,
                "sessions": {_session_bucket_key("t1", "same"): ["one"], _session_bucket_key("t2", "same"): ["two"]},
                "days": {_tenant_bucket_key("t1"): {"1970-01-02": ["d1"]},
                         _tenant_bucket_key("t2"): {"1970-01-02": ["d2"]}}}
        meta = {"one":{"tenant":"t1","state":"active","session_id":"same","created_at":1},
                "two":{"tenant":"t2","state":"active","session_id":"same","created_at":1}}
        a = candidate_ids(maps, "same", 172800, tenant="t1", metadata=meta)
        b = candidate_ids(maps, "same", 172800, tenant="t2", metadata=meta)
        self.assertIn("one", [x[0] for x in a])
        self.assertNotIn("two", [x[0] for x in a])
        self.assertIn("two", [x[0] for x in b])
        self.assertNotIn("one", [x[0] for x in b])
    def test_session_candidates_are_unbounded_until_post_filter_quota(self):
        rows = [f"n{i}" for i in range(900)]
        maps = {"format_version": 1, "sessions": {_session_bucket_key("t", "s"): rows}, "days": {}}
        meta = {f"n{i}": {"created_at": i, "tenant":"t", "state":"active", "session_id":"s"} for i in range(900)}
        got = candidate_ids(maps, "s", 172800, tenant="t", metadata=meta)
        self.assertEqual(len(got), 800)
        self.assertEqual(got[0][0], "n799")

    def test_day_buckets_are_tenant_scoped_and_lookback_bounded(self):
        maps = {"format_version": 1, "sessions": {},
                "days": {_tenant_bucket_key("t1"): {"1970-01-02": ["one"]},
                         _tenant_bucket_key("t2"): {"1970-01-02": ["two"]}}}
        meta = {"one": {"tenant":"t1","state":"active","created_at":86400},
                "two": {"tenant":"t2","state":"active","created_at":86400}}
        a = candidate_ids(maps, None, 172800, tenant="t1", metadata=meta)
        b = candidate_ids(maps, None, 172800, tenant="t2", metadata=meta)
        self.assertEqual([row[0] for row in a], ["one"])
        self.assertEqual([row[0] for row in b], ["two"])
        self.assertEqual(candidate_ids(maps, None, 172800, tenant="t1", metadata=meta, day_lookback=1), [])

    def test_early_intent_samples_old_and_recent_days_with_endpoint_fallback(self):
        from framework.ranking import early_intent
        self.assertTrue(early_intent("最早的记录"))
        self.assertFalse(early_intent("最近的记录"))
        start = 1700000000
        days = {}
        meta = {}
        for offset in range(60):
            nid = f"d{offset:02d}"
            ts = start + offset * 86400
            day = local_day(ts)
            days.setdefault(day, []).append(nid)
            meta[nid] = {"tenant": "t", "state": "active", "session_id": None, "created_at": ts}
        maps = {"format_version": 1, "sessions": {}, "days": {_tenant_bucket_key("t"): days}}
        now = start + 59 * 86400 + 86300
        recent = candidate_ids(maps, None, now, tenant="t", metadata=meta, query="最近的记录")
        early = candidate_ids(maps, None, now, tenant="t", metadata=meta, query="最早的记录")
        early_days = [label[4:] for _nid, label in early if label.startswith("day:")]
        self.assertLessEqual(len(early_days), 24)
        expected_ends = []
        ordered_all = sorted(days)
        for i in range(4):
            expected_ends.extend([ordered_all[-1-i], ordered_all[i]])
        self.assertEqual(early_days[:8], expected_ends)
        self.assertTrue(set(sorted(days)[:4]).issubset(early_days))
        self.assertLessEqual(len(recent), 14)
        self.assertGreater(len(recent), 0)
        self.assertNotIn(("d00", f"day:{local_day(start)}"), recent)
        self.assertIn(("d00", f"day:{local_day(start)}"), early)

    def test_early_intent_evidence_pool_preserves_endpoints_with_24_day_bound(self):
        from datetime import date, datetime, timezone
        days = {}
        meta = {}
        first = date(2020, 1, 1)
        for offset in range(60):
            day = (first.fromordinal(first.toordinal() + offset)).isoformat()
            ts = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
            nid = "n%02d" % offset
            days[day] = [nid]
            meta[nid] = {"tenant": "t", "state": "active", "session_id": None, "created_at": ts}
        now = meta["n59"]["created_at"] + 3600
        wanted = (first.fromordinal(first.toordinal() + 27)).isoformat()
        maps = {"format_version": 1, "sessions": {}, "days": {_tenant_bucket_key("t"): days}}
        rows = candidate_ids(maps, None, now, tenant="t", metadata=meta,
                             query="最早的锚点", day_evidence={wanted: 8})
        selected = {label[4:] for _, label in rows if label.startswith("day:")}
        endpoints = {days_list for days_list in list(days)[:4] + list(days)[-4:]}
        self.assertLessEqual(len(selected), 24)
        self.assertGreaterEqual(len(selected), 16)
        self.assertIn(wanted, selected)
        self.assertTrue(endpoints.issubset(selected))
        fallback = candidate_ids(maps, None, now, tenant="t", metadata=meta, query="最早的锚点")
        fallback_days = {label[4:] for _, label in fallback if label.startswith("day:")}
        self.assertLessEqual(len(fallback_days), 24)
        self.assertTrue(endpoints.issubset(fallback_days))

    def test_day_evidence_ignores_unreadable_nodes(self):
        from framework.model import Model, Node
        from shadow_runtime.store import _visible_day_evidence
        cond = {"carrier":{"state":"declared","text":"md"},"method":{"state":"declared","text":"exact"},
                "existence":{"state":"declared","text":"present"},"attributes":{}}
        span = {"observed":{"start":{"state":"instant","value":"2024-01-01T00:00:00Z"},
                            "end":{"state":"instant","value":"2024-01-10T00:00:00Z"}},
                "effective":{"start":{"state":"instant","value":"2024-01-01T00:00:00Z"},
                             "end":{"state":"instant","value":"2024-01-10T00:00:00Z"}}}
        nodes = {"readable":Node("t",1,"sha-r",1,frozenset({"alice"}),frozenset({"alice"})),
                 "secret":Node("t",1,"sha-s",1,frozenset({"bob"}),frozenset({"bob"}))}
        metadata = {nid:{"tenant":"t","state":"active","condition_space":cond,"bitemporal":span}
                    for nid in nodes}
        buckets = {"days":{_tenant_bucket_key("t"):{"2024-01-01":["readable"],"2024-01-02":["secret"]}}}
        request = {"query":"rare phrase","condition_query":cond,"time_axis":"effective",
                   "time_point":"2024-01-05T00:00:00Z"}
        evidence = _visible_day_evidence(buckets,metadata,nodes,Model(),
                    {"tenant":"t","principal":"alice","clearance":2},request,
                    {"rare":["readable","secret"],"phrase":["secret"]})
        self.assertEqual(evidence,{"2024-01-01":1,"2024-01-02":0})
        class MetadataSpy(dict):
            def __init__(self, value):
                super().__init__(value)
                self.reads = []
            def get(self, key, default=None):
                self.reads.append(key)
                return super().get(key, default)
        spy = MetadataSpy(metadata)
        _visible_day_evidence(buckets,spy,nodes,Model(),
                              {"tenant":"t","principal":"alice","clearance":2},request,
                              {"rare":["readable","secret"],"phrase":["secret"]})
        self.assertEqual(spy.reads,["readable"])
        from shadow_runtime.store import _evidence_tokens
        long_query = dict(request, query="江北回声那回到了哪里")
        evidence_postings = {}
        for node_id, body_text in (("readable", "江北回声那回到了哪里"),
                                   ("secret", "江北回声那回到了哪里")):
            for term in set(_evidence_tokens(body_text)):
                evidence_postings.setdefault(term, []).append(node_id)
        chinese_evidence = _visible_day_evidence(buckets,metadata,nodes,Model(),
                    {"tenant":"t","principal":"alice","clearance":2},long_query,evidence_postings)
        self.assertGreater(chinese_evidence["2024-01-01"], 0)
        self.assertEqual(chinese_evidence["2024-01-02"], 0)
        mismatched = dict(metadata)
        mismatched["readable"] = dict(metadata["readable"], condition_space={"carrier":{"state":"declared","text":"other"},"method":{"state":"declared","text":"exact"},"existence":{"state":"declared","text":"present"},"attributes":{}})
        self.assertEqual(_visible_day_evidence(buckets,mismatched,nodes,Model(),
                         {"tenant":"t","principal":"alice","clearance":2},request,
                         {"rare":["readable","secret"],"phrase":["secret"]})["2024-01-01"],0)
        out_of_time = dict(metadata)
        future_span = dict(span)
        future_span["effective"] = {"start":{"state":"instant","value":"2024-01-08T00:00:00Z"},
                                    "end":{"state":"instant","value":"2024-01-10T00:00:00Z"}}
        out_of_time["readable"] = dict(metadata["readable"], bitemporal=future_span)
        self.assertEqual(_visible_day_evidence(buckets,out_of_time,nodes,Model(),
                         {"tenant":"t","principal":"alice","clearance":2},request,
                         {"rare":["readable","secret"],"phrase":["secret"]})["2024-01-01"],0)

    def test_explicit_dates_are_prioritized_without_guessing(self):
        from shadow_runtime.bucket_index import explicit_query_dates
        self.assertEqual(explicit_query_dates("查2024-01-05和2024/01/06", 1700000000), {"2024-01-05", "2024-01-06"})
        self.assertEqual(explicit_query_dates("查13月40日", 1700000000), set())
        start = 1704067200
        wanted = local_day(start + 5 * 86400)
        days = {}
        meta = {}
        for offset in range(40):
            nid = f"x{offset:02d}"
            ts = start + offset * 86400
            day = local_day(ts)
            days.setdefault(day, []).append(nid)
            meta[nid] = {"tenant":"t","state":"active","session_id":None,"created_at":ts}
        maps = {"format_version":1,"sessions":{},"days":{_tenant_bucket_key("t"):days}}
        now = start + 39 * 86400 + 86300
        result = candidate_ids(maps,None,now,tenant="t",metadata=meta,query=f"回顾{wanted}")
        self.assertEqual(result[0],("x05",f"day:{wanted}"))
        self.assertEqual(candidate_ids(maps,None,now,tenant="t",metadata=meta,query="回顾")[0][1],f"day:{sorted(days)[-1]}")
        many_dates = " ".join(sorted(days)[:30])
        bounded = candidate_ids(maps,None,now,tenant="t",metadata=meta,query=many_dates)
        self.assertLessEqual(len({label for _, label in bounded}),14)

    def test_caps_reject_invalid_values(self):
        maps = {"format_version": 1, "sessions": {}, "days": {}}
        self.assertEqual(candidate_ids(maps, "s", 1, tenant="t", total_cap=True), [])
        self.assertEqual(candidate_ids({"format_version": 9}, "s", 1, tenant="t"), [])

    def test_shadow_write_persists_trusted_session_and_bucket_recall_is_filtered(self):
        import json
        import pathlib
        import tempfile
        from test_shadow_runtime import ShadowRuntimeR01ToR09Tests, write_req, ctx, cspace, Q
        from shadow_runtime.store import ShadowMarkdownStore
        with tempfile.TemporaryDirectory() as tmp:
            store = ShadowMarkdownStore(tmp, synthetic=True)
            self.assertEqual(store.execute(write_req("b1", "blue session fact"), ctx(), 10, trusted_session_id="sid-a")["outcome"], "ok")
            self.assertEqual(store.execute(write_req("b2", "blue date fact"), ctx(), 11)["outcome"], "ok")
            self.assertEqual(store.execute(write_req("b3", "blue bob-only fact", readers=("bob",)), ctx("bob"), 12, trusted_session_id="sid-a")["outcome"], "ok")
            bucket_file = pathlib.Path(tmp) / "index/buckets.json"
            stored = json.loads(bucket_file.read_text(encoding="utf-8"))
            self.assertIn(_session_bucket_key("t1", "sid-a"), stored["buckets"]["sessions"])
            self.assertIn("1970-01-01", stored["buckets"]["days"][_tenant_bucket_key("t1")])
            request = {"kind": "Read.search", "query": "blue", "limit": 8, "include_provenance": False, "condition_query": cspace(), "time_axis": "effective", "time_point": Q}
            result = store.execute(request, ctx(), 12, trusted_session_id="sid-a")
            self.assertEqual(result["outcome"], "ok")
            self.assertEqual({r["body"] for r in result["records"]}, {"blue session fact", "blue date fact"})
            self.assertNotIn("blue bob-only fact", {r["body"] for r in result["records"]})
            spoof = dict(request, session_id="sid-a")
            with self.assertRaisesRegex(ValueError, "INVALID_ARGUMENT"):
                store.execute(spoof, ctx(), 12)
            self.assertEqual(store.execute(request, ctx(), 12, trusted_session_id="unattributed")["outcome"], "ok")
            bad = store.execute(request, ctx(), 12, trusted_session_id={"forged": True})
            self.assertEqual(bad["error_code"], "INVALID_ARGUMENT")
            bucket_file.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(store.execute(request, ctx(), 12, trusted_session_id="sid-a")["outcome"], "ok")

    def test_rehashed_forged_sidecar_membership_is_ignored(self):
        import hashlib
        import json
        import pathlib
        import tempfile
        from test_shadow_runtime import write_req, ctx
        from shadow_runtime.store import ShadowMarkdownStore, _sha_obj
        from framework.spec import canonical
        with tempfile.TemporaryDirectory() as tmp:
            store = ShadowMarkdownStore(tmp, synthetic=True)
            self.assertEqual(store.execute(write_req("real", "blue real"), ctx(), 10, trusted_session_id="sid")["outcome"], "ok")
            self.assertEqual(store.execute(write_req("other", "unrelated other session"), ctx(), 1, trusted_session_id="sid-other")["outcome"], "ok")
            path = pathlib.Path(tmp) / "index/buckets.json"
            sidecar = json.loads(path.read_text(encoding="utf-8"))
            sidecar["buckets"]["sessions"][_session_bucket_key("t1", "sid")].append("node-2")
            sealed = {key: value for key, value in sidecar.items() if key != "bucket_sha"}
            sidecar["bucket_sha"] = _sha_obj(sealed)
            path.write_text(json.dumps(sidecar, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            maps = store._load_valid_bucket_maps(store._load_manifest_or_init())
            self.assertIsNotNone(maps)
            self.assertIn("node-2", maps["sessions"][_session_bucket_key("t1", "sid")])
            request = {"kind":"Read.search","query":"blue","limit":8,"include_provenance":False,"condition_query":__import__("test_shadow_runtime").cspace(),"time_axis":"effective","time_point":__import__("test_shadow_runtime").Q}
            read_context = ctx()
            read_context["expires_at"] = 2 * 16 * 86400
            result = store.execute(request, read_context, 16 * 86400, trusted_session_id="sid")
            self.assertEqual(result["outcome"], "ok")
            self.assertEqual([row["body"] for row in result["records"]], ["blue real"])

    def test_bucket_candidates_still_pass_read_security_and_time_gates(self):
        import hashlib
        from framework.contracts import extract_condition_space
        from framework.migration import time_bundle
        from framework.model import Model, Node
        from framework.read_get import ReadSnapshot
        from framework.read_search import read_search
        from test_shadow_runtime import bitemp, cspace, ctx, Q
        texts = {"visible": "blue session note", "hidden": "blue hidden note", "out-of-time": "blue stale note"}
        nodes = {key: Node("t1", 1, hashlib.sha256(text.encode()).hexdigest(), 1,
                           frozenset({"alice", "bob"}), frozenset({"bob" if key == "hidden" else "alice"}))
                 for key, text in texts.items()}
        old_span = {"observed": {"start": {"state": "instant", "value": "2024-01-01T00:00:00Z"},
                                 "end": {"state": "instant", "value": "2024-01-02T00:00:00Z"}},
                    "effective": {"start": {"state": "instant", "value": "2024-01-01T00:00:00Z"},
                                  "end": {"state": "instant", "value": "2024-01-02T00:00:00Z"}}}
        cond = extract_condition_space(cspace())
        metadata = {key: {"condition_space": cond, "bitemporal": time_bundle(old_span if key == "out-of-time" else bitemp())}
                    for key in texts}
        request = {"kind": "Read.search", "query": "blue", "limit": 8, "include_provenance": False,
                   "condition_query": cspace(), "time_axis": "effective", "time_point": Q}
        reads = []
        def body(key, revision):
            reads.append(key)
            return texts[key]
        page = read_search(request, context=ctx(), now=10,
                           view=ReadSnapshot(1, 1, nodes, metadata), postings={}, body=body, model=Model(),
                           bucket_candidates=[("visible", "session"), ("hidden", "session"),
                                              ("out-of-time", "day:2024-01-01")])
        self.assertIsNone(page.error)
        self.assertEqual([row["id"] for row in page.locators], ["visible"])
        self.assertEqual(reads, ["visible"])
if __name__ == "__main__":
    unittest.main()
