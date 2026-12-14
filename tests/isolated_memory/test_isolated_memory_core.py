import unittest
from importlib.util import find_spec
from sandbox_runtime.三类记忆原型 import Request, Child, MemoryPrototype, AppendOnlyDiary, compose, synthetic_fixture

class PrototypeTests(unittest.TestCase):
    def setUp(self): self.store=synthetic_fixture()

    def req(self, component, **kw):
        base=dict(goal="review E-7", component=component, scope={"version":1}, event_id="E-7")
        base.update(kw)
        return Request(**base)

    def test_request_scope_is_snapshotted_at_construction(self):
        scope={"version":1,"nested":{"tags":["original"]}}
        req=Request(goal="g",component="library",scope=scope,event_id="E-7",subject_id="tester")
        scope["version"]=2; scope["nested"]["tags"][0]="changed"
        self.assertEqual(req.scope["version"],1)
        self.assertEqual(req.scope["nested"]["tags"][0],"original")

    def test_request_rejects_non_integer_or_negative_budget(self):
        for value in (True, False, -1, 1.5, '1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Request(goal="g",component="library",scope={"version":1},budget=value)

    def test_compose_rejects_invalid_budget_values(self):
        for value in (True, False, -1, 1.5, '1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                compose(self.store,[Child(self.req("library"))],value)

    def test_child_rejects_invalid_cost(self):
        for value in (True, False, -1, 1.5, '1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Child(self.req("library"),cost=value)


    def test_receipt_snapshots_mutable_fields_at_construction(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        evidence=["e1"]; coverage=["version"]; missing=["unknown"]
        item={"id":"r1","payload":{"tags":["original"]}}
        items=[item]
        receipt=Receipt(component="library",status="found",evidence_refs=evidence,coverage=coverage,missing=missing,items=items)
        evidence.append("e2"); coverage[0]="changed"; missing.clear()
        item["payload"]["tags"][0]="changed"; items.clear()
        self.assertEqual(receipt.evidence_refs,("e1",))
        self.assertEqual(receipt.coverage,("version",))
        self.assertEqual(receipt.missing,("unknown",))
        self.assertEqual(receipt.items[0]["payload"]["tags"][0],"original")

    def test_receipt_rejects_string_sequence_fields(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        for field_name in ("evidence_refs","coverage","missing","items"):
            with self.subTest(field=field_name), self.assertRaises(ValueError):
                Receipt(component="library",status="found",**{field_name:"abc"})

    def test_receipt_rejects_non_string_metadata_entries(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        invalid_values=([1], [None], [{"ref":"r1"}], [("scope",["version"])])
        for field_name in ("evidence_refs","coverage","missing"):
            for value in invalid_values:
                with self.subTest(field=field_name,value=value), self.assertRaises(ValueError):
                    Receipt(component="library",status="found",**{field_name:value})

    def test_receipt_rejects_non_mapping_item_entries(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        for item in ([("id","r1")], 7):
            with self.subTest(item=item), self.assertRaises(ValueError):
                Receipt(component="library",status="found",items=[item])

    def test_receipt_rejects_nested_non_string_metadata(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        for field_name in ("evidence_refs", "coverage", "missing"):
            with self.subTest(field=field_name), self.assertRaises(ValueError):
                Receipt(component="library",status="found",**{field_name:[{"nested": ["value"]}]})

    def test_receipt_rejects_non_integer_or_negative_used_budget(self):
        from sandbox_runtime.三类记忆原型 import Receipt
        for value in (True, False, -1, 1.5, '1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Receipt(component='library',status='found',used_budget=value)

    def test_components_do_not_cross_substitute(self):
        lib=self.store.read(self.req("library")); diary=self.store.read(self.req("diary")); contact=self.store.read(self.req("contacts"))
        self.assertEqual(lib.items[0]["id"],"L-1")
        self.assertEqual(diary.items[0]["id"],"D-1")
        self.assertEqual(contact.items[0]["id"],"C-1")
        self.assertNotIn("observed",lib.items[0]); self.assertNotIn("claim",diary.items[0])

    def test_memory_prototype_copies_nested_record_inputs(self):
        payload={"nested":["original"]}
        records=[{"id":"L-alias","component":"library","event_id":"E-1","version":1,"claim":"claim","conditions":{},"extension_data":payload}]
        store=MemoryPrototype(records,reader_views={"tester":{"library"}})
        payload["nested"][0]="changed"; records[0]["claim"]="changed"
        receipt=store.read(Request(goal="g",component="library",scope={"version":1},event_id="E-1",subject_id="tester"))
        self.assertEqual(receipt.items[0]["claim"],"claim")
        self.assertEqual(receipt.items[0]["extension_data"]["nested"][0],"original")

    def test_memory_prototype_receipts_cannot_mutate_source_records(self):
        store=MemoryPrototype([{"id":"C-alias","component":"contacts","event_id":"E-1","version":1,"proposal":"proposal","source":"user","extension_data":{"items":["original"]}}],reader_views={"tester":{"contacts"}})
        request=Request(goal="g",component="contacts",scope={"version":1},event_id="E-1",subject_id="tester")
        receipt=store.read(request)
        with self.assertRaises((TypeError,AttributeError)):
            receipt.items[0]["extension_data"]["items"][0]="tampered"
        self.assertEqual(store.read(request).items[0]["extension_data"]["items"][0],"original")

    def test_read_rejects_role_exclusive_fields_for_all_memory_roles(self):
        cases=(
            ("library","L-cross",{"id":"L-cross","component":"library","event_id":"E-cross","version":1,"claim":"claim","conditions":[],"observed":"diary field"}),
            ("library","L-cross2",{"id":"L-cross2","component":"library","event_id":"E-cross2","version":1,"claim":"claim","conditions":[],"proposal":"contact field"}),
            ("diary","D-cross",{"id":"D-cross","component":"diary","event_id":"E-cross3","version":1,"observed":"event","occurred_at":1,"recorded_at":2,"claim":"library field"}),
            ("diary","D-cross2",{"id":"D-cross2","component":"diary","event_id":"E-cross4","version":1,"observed":"event","occurred_at":1,"recorded_at":2,"proposal":"contact field"}),
            ("contacts","C-cross",{"id":"C-cross","component":"contacts","event_id":"E-cross5","version":1,"proposal":"proposal","source":"source-A","claim":"library field"}),
            ("contacts","C-cross2",{"id":"C-cross2","component":"contacts","event_id":"E-cross6","version":1,"proposal":"proposal","source":"source-A","observed":"diary field"}),
        )
        for component,record_id,row in cases:
            with self.subTest(component=component,record_id=record_id):
                store=MemoryPrototype([row],reader_views={"tester":{component}})
                request=Request(goal="g",component=component,scope={"version":1},event_id=row["event_id"],subject_id="tester")
                receipt=store.read(request)
                self.assertEqual(receipt.status,"invalid")
                self.assertEqual(receipt.items,())
                self.assertEqual(receipt.missing,("malformed_record",))

    def test_read_rejects_conflicting_role_discriminators(self):
        from sandbox_runtime.三类记忆原型 import MemoryPrototype, Request
        rows=[
            {"id":"C-role","component":"contacts","memory_role":"library","event_id":"E-role","version":1,"proposal":"proposal","source":"source-A"},
            {"id":"C-kind","component":"contacts","memory_role":"contacts","record_kind":"reusable_claim","event_id":"E-kind","version":1,"proposal":"proposal","source":"source-A"},
        ]
        for row in rows:
            with self.subTest(record=row["id"]):
                store=MemoryPrototype([row],reader_views={"tester":{"contacts"}})
                req=Request(goal="g",component="contacts",scope={"version":1},event_id=row["event_id"],subject_id="tester")
                receipt=store.read(req)
                self.assertEqual(receipt.status,"invalid")
                self.assertEqual(receipt.items,())

    def test_contact_proposal_does_not_promote_into_library_or_authorize_access(self):
        from sandbox_runtime.三类记忆原型 import MemoryPrototype
        rows=[
            {"id":"C-p","component":"contacts","event_id":"E-p","version":1,"proposal":"candidate claim","source":"source-A"},
        ]
        store=MemoryPrototype(rows,reader_views={"contacts-only":{"contacts"},"authorized":{"contacts","library"}})
        contact_req=self.req("contacts",subject_id="contacts-only",scope={"version":1},event_id="E-p")
        contact=store.read(contact_req)
        self.assertEqual(contact.status,"found")
        self.assertEqual(contact.items[0]["id"],"C-p")
        self.assertNotIn("claim",contact.items[0])
        denied=store.read(self.req("library",subject_id="contacts-only",scope={"version":1},event_id="E-p"))
        self.assertEqual((denied.status,denied.used_budget),("unavailable",0))
        authorized=store.read(self.req("library",subject_id="authorized",scope={"version":1},event_id="E-p"))
        self.assertEqual((authorized.status,authorized.items),("unknown",()))
        self.assertEqual(contact_req.subject_id,"contacts-only")

    def test_event_id_is_not_authorization(self):
        restricted=MemoryPrototype(self.store._records, reader_views={"tester": {"library", "contacts"}})
        r=restricted.read(self.req("diary"))
        self.assertEqual(r.status,"unavailable"); self.assertEqual(r.used_budget,0)

    def test_missing_scope_key_does_not_match_explicit_null(self):
        rows=[{"id":"L-null","component":"library","event_id":"E-null","version":1,"claim":"claim","conditions":{}}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"tag":None},event_id="E-null",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"unknown")
        self.assertEqual(receipt.items,())

    def test_explicit_null_scope_value_matches_explicit_null(self):
        rows=[{"id":"L-null","component":"library","event_id":"E-null","version":1,"tag":None,"claim":"claim","conditions":{}}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"tag":None},event_id="E-null",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"found")
        self.assertEqual(receipt.items[0]["id"],"L-null")

    def test_scope_boolean_does_not_match_numeric_one(self):
        rows=[{"id":"L-bool","component":"library","event_id":"E-type","version":1,"enabled":True,"claim":"claim","conditions":{}}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"enabled":1},event_id="E-type",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"unknown")
        self.assertEqual(receipt.items,())

    def test_scope_numeric_one_does_not_match_boolean(self):
        rows=[{"id":"L-num","component":"library","event_id":"E-type","version":1,"enabled":1,"claim":"claim","conditions":{}}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"enabled":True},event_id="E-type",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"unknown")
        self.assertEqual(receipt.items,())

    def test_scope_same_boolean_and_equal_numeric_values_still_match(self):
        rows=[
            {"id":"L-bool","component":"library","event_id":"E-bool","version":1,"enabled":False,"claim":"claim","conditions":{}},
            {"id":"L-num","component":"library","event_id":"E-num","version":1,"count":1,"claim":"claim","conditions":{}},
        ]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        bool_match=store.read(Request(goal="g",component="library",scope={"enabled":False},event_id="E-bool",subject_id="tester"))
        numeric_match=store.read(Request(goal="g",component="library",scope={"count":1.0},event_id="E-num",subject_id="tester"))
        self.assertEqual((bool_match.status,bool_match.items[0]["id"]),("found","L-bool"))
        self.assertEqual((numeric_match.status,numeric_match.items[0]["id"]),("found","L-num"))

    def test_nested_scope_matches_as_frozen_json_snapshot(self):
        rows=[{"id":"L-nested","component":"library","event_id":"E-nested","version":1,"enabled":{"regions":["east"]},"claim":"claim","conditions":[]}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"enabled":{"regions":["east"]}},event_id="E-nested",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual((receipt.status,receipt.items[0]["id"]),("found","L-nested"))

    def test_nested_scope_distinguishes_boolean_from_number(self):
        row = {"id": "nested", "component": "library", "version": 1, "claim": "x",
               "conditions": [], "filters": [{"flag": True, "size": 1}]}
        store = MemoryPrototype([row], reader_views={"tester": {"library"}})
        for flag, size, expected in ((1, 1, "unknown"), (True, True, "unknown"), (True, 1.0, "found")):
            with self.subTest(flag=flag, size=size):
                scope = {"filters": [{"flag": flag, "size": size}]}
                self.assertEqual(store.read(Request("g", "library", scope)).status, expected)

    def test_only_corrections_can_supersede_a_diary_entry(self):
        diary = AppendOnlyDiary()
        entry = {"id": "old", "occurred_at": 1, "recorded_at": 1, "kind": "observation", "payload": "old"}
        diary.append(entry)
        with self.assertRaises(ValueError):
            diary.append(dict(entry, id="new", recorded_at=2, supersedes="old"))
        self.assertEqual(diary.events, (entry,))
        self.assertEqual(diary.current_view(), (entry,))

    def test_invalid_record_kind_returns_invalid_instead_of_raising(self):
        row = {"id": "bad-kind", "component": "library", "version": 1,
               "record_kind": {"kind": "x"}, "claim": "x", "conditions": []}
        store = MemoryPrototype([row], reader_views={"tester": {"library"}})
        result = store.read(Request("g", "library", {}))
        self.assertEqual((result.status, result.items), ("invalid", ()))

    def test_library_conditions_are_payload_not_applicability_verdict(self):
        rows=[{"id":"L-condition","component":"library","event_id":"E-condition","version":1,"claim":"claim","conditions":{"region":"east"}}]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"version":1},event_id="E-condition",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"found")
        self.assertEqual(receipt.verification_state,"unverified")
        self.assertEqual(receipt.items[0]["conditions"],{"region":"east"})

    def test_scope_mismatch_is_unknown_not_similar_hit(self):
        r=self.store.read(self.req("library",scope={"version":2}))
        self.assertEqual(r.status,"unknown"); self.assertEqual(r.items,())

    def test_unavailable_is_not_unknown_and_attempt_costs(self):
        s=MemoryPrototype([],unavailable={"diary"},reader_views={"tester": {"diary"}})
        r=s.read(self.req("diary"))
        self.assertEqual((r.status,r.used_budget),("unavailable",1))

    def test_zero_budget_does_not_read(self):
        r=self.store.read(self.req("library",budget=0))
        self.assertEqual((r.status,r.used_budget),("budget",0))

    def test_required_and_optional_missing_are_distinct(self):
        reqs=[Child(self.req("library")),Child(self.req("contacts",event_id="missing",required=False),cost=1)]
        r=compose(self.store,reqs,2)
        self.assertEqual((r.status,r.used_budget,r.remaining_budget),("partial",2,0))
        reqs=[Child(self.req("library")),Child(self.req("diary",event_id="missing"),cost=1)]
        r=compose(self.store,reqs,2)
        self.assertEqual(r.status,"blocked")

    def test_composition_skips_when_budget_cannot_cover_read(self):
        r=compose(self.store,[Child(self.req("library")),Child(self.req("diary"))],1)
        self.assertEqual(r.status,"blocked"); self.assertEqual(r.used_budget,1)
        self.assertEqual(r.children[1].status,"budget")

    def test_child_cannot_forge_negative_cost(self):
        with self.assertRaises(ValueError): compose(self.store,[Child(self.req("library"),cost=0)],1)

    def test_diary_rejects_invalid_time_values(self):
        d=AppendOnlyDiary()
        for value in (float("nan"), float("inf"), "oops", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                d.append({"id":f"bad-{value!r}","occurred_at":1,"recorded_at":value,"kind":"observation","payload":"x"})
        for value in (float("nan"), float("-inf"), "oops", False):
            with self.subTest(value=value), self.assertRaises(ValueError):
                d.append({"id":f"bad-occ-{value!r}","occurred_at":value,"recorded_at":1,"kind":"observation","payload":"x"})

    def test_diary_rejects_invalid_replay_cutoffs(self):
        d=AppendOnlyDiary(); d.append({"id":"e1","occurred_at":1,"recorded_at":1,"kind":"observation","payload":"x"})
        for value in (float("nan"), float("inf"), "oops", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                d.as_known(value)

    def test_diary_rejects_invalid_correction_recorded_time_before_lookup(self):
        d=AppendOnlyDiary(); d.append({"id":"e1","occurred_at":1,"recorded_at":1,"kind":"observation","payload":"x"})
        for value in (float("nan"), float("inf"), "oops", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                d.correct({"id":f"bad-{value!r}","occurred_at":1,"recorded_at":value,"kind":"correction","payload":"x","supersedes":"e1"})

    def test_diary_recorded_time_is_monotonic(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":30,"recorded_at":30,"kind":"observation","payload":"later"})
        with self.assertRaises(ValueError): d.append({"id":"e2","occurred_at":20,"recorded_at":20,"kind":"observation","payload":"earlier"})

    def test_diary_append_copies_nested_input_before_storing(self):
        d=AppendOnlyDiary(); payload={"items":["original"]}
        event={"id":"alias-in","occurred_at":1,"recorded_at":1,"kind":"observation","payload":payload}
        d.append(event); payload["items"][0]="changed"; event["kind"]="correction"
        self.assertEqual(d.current_view()[0]["payload"]["items"][0],"original")
        self.assertEqual(d.current_view()[0]["kind"],"observation")

    def test_diary_public_views_cannot_mutate_history(self):
        d=AppendOnlyDiary(); d.append({"id":"alias-out","occurred_at":1,"recorded_at":1,"kind":"observation","payload":{"items":["original"]}})
        for view in (d.events,d.as_known(1),d.view_as_known(1),d.current_view()):
            with self.assertRaises((TypeError,AttributeError)):
                view[0]["payload"]["items"][0]="tampered"
        with self.assertRaises((TypeError,AttributeError)):
            d.events.append({"id":"forged"})
        with self.assertRaises(AttributeError):
            d.events = ()
        self.assertEqual(d.current_view()[0]["payload"]["items"][0],"original")

    def test_append_rejects_orphan_correction(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":1,"recorded_at":1,"kind":"observation","payload":"old"})
        with self.assertRaises(ValueError):
            d.append({"id":"e2","occurred_at":1,"recorded_at":2,"kind":"correction","payload":"bad"})
        self.assertEqual(tuple(e["id"] for e in d.current_view()), ("e1",))

    def test_correction_preserves_as_known_history(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":10,"recorded_at":10,"kind":"observation","payload":"old"})
        d.correct({"id":"e2","occurred_at":10,"recorded_at":20,"kind":"correction","payload":"corrected","supersedes":"e1"})
        self.assertEqual(len(d.as_known(10)),1); self.assertEqual(len(d.as_known(20)),2)
        self.assertEqual(d.events[0]["payload"],"old")

    def test_rejected_correction_does_not_mutate_history(self):
        d=AppendOnlyDiary(); d.append({"id":"e1","occurred_at":1,"recorded_at":1,"kind":"observation","payload":"old"})
        bad={"id":"e2","occurred_at":1,"recorded_at":2,"kind":"correction","payload":object(),"supersedes":"e1"}
        with self.assertRaises(ValueError): d.correct(bad)
        self.assertEqual(len(d.events),1)
        self.assertEqual(d.current_view()[0]["id"],"e1")
        self.assertEqual(d.current_view()[0]["payload"],"old")

    def test_correction_without_target_is_rejected(self):
        d=AppendOnlyDiary()
        with self.assertRaises(ValueError): d.correct({"id":"e2","occurred_at":10,"recorded_at":20,"kind":"correction","payload":"x","supersedes":"missing"})

    def test_late_correction_preserves_old_view_and_updates_current_view(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":10,"recorded_at":10,"kind":"observation","payload":"old"})
        d.correct({"id":"e2","occurred_at":10,"recorded_at":20,"kind":"correction","payload":"corrected","supersedes":"e1"})
        self.assertEqual(d.as_known(10)[0]["payload"], "old")
        self.assertEqual(d.view_as_known(10)[0]["payload"], "old")
        self.assertEqual(len(d.view_as_known(10)), 1)
        self.assertEqual(d.view_as_known(20)[0]["payload"], "corrected")
        self.assertEqual(len(d.view_as_known(20)), 1)
        self.assertEqual(d.current_view()[0]["payload"], "corrected")
        self.assertEqual(d.events[0]["payload"], "old")

    def test_duplicate_correction_target_is_rejected(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":10,"recorded_at":10,"kind":"observation","payload":"old"})
        d.correct({"id":"e2","occurred_at":10,"recorded_at":20,"kind":"correction","payload":"first","supersedes":"e1"})
        with self.assertRaises(ValueError): d.correct({"id":"e3","occurred_at":10,"recorded_at":30,"kind":"correction","payload":"second","supersedes":"e1"})

    def test_correction_cannot_rewrite_known_history(self):
        d=AppendOnlyDiary()
        d.append({"id":"e1","occurred_at":10,"recorded_at":10,"kind":"observation","payload":"old"})
        with self.assertRaises(ValueError): d.correct({"id":"e2","occurred_at":10,"recorded_at":9,"kind":"correction","payload":"too-early","supersedes":"e1"})

    def test_second_writer_exception_preserves_first_side_effect_and_skips_rest(self):
        from sandbox_runtime.三类记忆原型 import compose_write
        side_effects=[]
        def writer(component, payload):
            if component == "contacts": raise OSError("injected failure")
            side_effects.append((component, payload)); return True
        r=compose_write([("diary", {"x":1}), ("contacts", {"x":2}), ("library", {"x":3})], writer)
        self.assertEqual(side_effects, [("diary", {"x":1})])
        self.assertEqual(r.status, "partial")
        self.assertEqual(r.written, ("diary",))
        self.assertEqual(r.failed, ("contacts",))
        self.assertEqual(r.not_attempted, ("library",))
        self.assertEqual(r.error, "OSError")

    def test_all_writes_report_succeeded_only_when_all_succeed(self):
        from sandbox_runtime.三类记忆原型 import compose_write
        calls=[]
        r=compose_write([("diary", 1), ("contacts", 2)], lambda c,p: calls.append((c,p)) or True)
        self.assertEqual(r.status, "succeeded")
        self.assertEqual(r.written, ("diary", "contacts"))
        self.assertEqual(calls, [("diary",1),("contacts",2)])

    def test_first_writer_exception_is_blocked_and_later_writer_is_not_called(self):
        from sandbox_runtime.三类记忆原型 import compose_write
        calls=[]
        def fail_first(component, payload):
            calls.append(component)
            raise OSError("injected failure")
        r=compose_write([("diary", 1), ("contacts", 2)], fail_first)
        self.assertEqual(r.status, "blocked")
        self.assertEqual(r.written, ())
        self.assertEqual(r.failed, ("diary",))
        self.assertEqual(r.not_attempted, ("contacts",))
        self.assertEqual(calls, ["diary"])

    def test_repeated_same_source_is_not_independent_evidence(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        rows=[{"source":"source-A"},{"source":"source-A"},{"source_attribution":{"source_id":"source-B"}},{"source_attribution":{"source_id":"source-B"}},{"source":"source-C"}]
        self.assertEqual(independent_source_ids(rows), ("source-A", "source-B", "source-C"))

    def test_missing_source_is_not_invented_as_independent_evidence(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        self.assertEqual(independent_source_ids([{"claim":"x"},{"claim":"y"}]), ())

    def test_source_fallback_survives_incomplete_attribution(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        rows=[{"source":"source-A","source_attribution":{"source_kind":"document"}}, {"source":"source-C","source_attribution":{"source_id":"source-C"}}]
        self.assertEqual(independent_source_ids(rows), ("source-A", "source-C"))

    def test_present_invalid_attribution_source_id_does_not_fallback(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        rows=[{"source":"source-A","source_attribution":{"source_id":""}}, {"source":"source-B","source_attribution":{"source_id":7}}]
        self.assertEqual(independent_source_ids(rows), ())

    def test_conflicting_explicit_source_ids_are_rejected(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        rows=[{"source":"source-A","source_attribution":{"source_id":"source-B"}}]
        with self.assertRaises(ValueError): independent_source_ids(rows)

    def test_non_mapping_source_attribution_is_rejected(self):
        from sandbox_runtime.三类记忆原型 import independent_source_ids
        rows=[{"source":"source-A","source_attribution":"untrusted"}]
        with self.assertRaises(ValueError): independent_source_ids(rows)


@unittest.skipUnless(
    find_spec("jsonschema") and find_spec("rfc3339_validator"),
    "candidate schema requires the isolated-memory extra",
)
class CandidateAdapterTests(unittest.TestCase):
    def test_candidate_schema_adapter_preserves_role_payload_and_reports_safe_mapping(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"d-1","memory_role":"diary","record_kind":"observation","recorded_at":"2026-12-13T01:00:00Z","observed_at":{"state":"unknown"},"effective_at":{"state":"unknown"},"scope":{"task":"synthetic"},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"src-1"},"payload":"test","event_id":"evt-1"}
        adapted=adapt_candidate_record(record)
        self.assertEqual(adapted.record["memory_role"],"diary")
        self.assertEqual(adapted.record["observed_at"],{"state":"unknown"})
        self.assertEqual(adapted.legacy_keys,{"id":"d-1","component":"diary","version":1,"event_id":"evt-1"})
        self.assertEqual(adapted.unmapped_fields,("effective_at","observed_at","payload","record_kind","recorded_at","scope","source_attribution"))

    def test_candidate_schema_adapter_accepts_all_schema_positive_fixtures(self):
        import runpy
        from pathlib import Path
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        fixtures=runpy.run_path(str(Path(__file__).parents[2] / "sandbox_runtime" / "verify_schema_v0_1.py"))
        adapted=[adapt_candidate_record(record) for _,record in fixtures["positives"]]
        self.assertEqual([x.record["memory_role"] for x in adapted],["library","diary","contacts"])

    def test_candidate_schema_adapter_rejects_all_schema_negative_fixtures(self):
        import runpy
        from pathlib import Path
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        fixtures=runpy.run_path(str(Path(__file__).parents[2] / "sandbox_runtime" / "verify_schema_v0_1.py"))
        for label, record in fixtures["negatives"]:
            with self.subTest(label=label):
                with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_adapter_rejects_cross_role_claim_in_contacts(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"c-1","memory_role":"contacts","record_kind":"reusable_claim","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_adapter_rejects_boolean_version(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":True,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_checks_actual_dates_and_timezone(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        valid = {"record_id": "d", "memory_role": "diary", "record_kind": "observation",
                 "source_attribution": {"source_kind": "human", "source_id": "s"},
                 "version": 1, "scope": {}, "payload": "test", "recorded_at": "2026-01-01T00:00:00Z",
                 "observed_at": {"state": "unknown"}, "effective_at": {"state": "unknown"}}
        for field in ("recorded_at", "observed_at", "effective_at"):
            for value in ("2026-02-30T00:00:00Z", "2026-01-01T00:00:00"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    adapt_candidate_record({**valid, field: value})

    def test_candidate_schema_adapter_rejects_custom_numeric_subclasses(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        class CustomInt(int): pass
        record={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{"count":CustomInt(3)},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_adapter_rejects_non_finite_json_numbers(self):
        from math import nan, inf
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        base={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        for value in (nan, inf, -inf):
            with self.subTest(value=value):
                record={**base,"scope":{"score":value}}
                with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_adapter_rejects_missing_source_without_repair(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"l-1","memory_role":"library","record_kind":"reusable_claim","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":1,"claim":"x","conditions":[],"evidence_refs":[],"counterexample_refs":[]}
        with self.assertRaises(ValueError): adapt_candidate_record(record)

    def test_candidate_schema_adapter_validates_the_exact_mapping_snapshot(self):
        from collections.abc import Mapping
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        valid={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        class CountingMapping(Mapping):
            def __init__(self): self.iterations=0
            def __iter__(self):
                self.iterations+=1
                return iter(valid)
            def __len__(self): return len(valid)
            def __getitem__(self,key): return valid[key]
        source=CountingMapping()
        adapted=adapt_candidate_record(source)
        self.assertEqual(source.iterations,1)
        self.assertEqual(adapted.record["memory_role"],"contacts")
        self.assertEqual(adapted.record["record_id"],"c-1")

    def test_candidate_schema_adapter_returns_deeply_immutable_mappings(self):
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{"task":"immutable"},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        adapted=adapt_candidate_record(record)
        with self.assertRaises(TypeError): adapted.record["memory_role"]="diary"
        with self.assertRaises(TypeError): adapted.record["scope"]["task"]="changed"
        with self.assertRaises(TypeError): adapted.legacy_keys["component"]="library"

    def test_candidate_schema_adapter_does_not_mutate_input(self):
        from copy import deepcopy
        from sandbox_runtime.三类记忆原型 import adapt_candidate_record
        record={"record_id":"c-1","memory_role":"contacts","record_kind":"proposal","recorded_at":"2026-12-13T01:00:00Z","scope":{},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"s"},"subject_ref":"p-1","statement":"proposal"}
        before=deepcopy(record); adapt_candidate_record(record)
        self.assertEqual(record,before)


class MalformedReadTests(unittest.TestCase):
    def test_read_rejects_wrong_legacy_field_types(self):
        cases=(
            {"id":"L-version","component":"library","event_id":"E-version","version":"bad","claim":"claim","conditions":[]},
        )
        for row in cases:
            with self.subTest(record=row["id"]):
                store=MemoryPrototype([row],reader_views={"tester":{"library"}})
                request=Request(goal="g",component="library",scope={},event_id=row["event_id"],subject_id="tester")
                receipt=store.read(request)
                self.assertEqual(receipt.status,"invalid")
                self.assertEqual(receipt.items,())

    def test_read_fails_closed_when_malformed_record_shares_query_with_valid_match(self):
        rows=[
            {"id":"L-good","component":"library","event_id":"E-mixed","version":1,"claim":"valid","conditions":[]},
            {"id":"L-bad","component":"library","event_id":"E-mixed","version":1,"claim":"malformed but query-matching"},
        ]
        store=MemoryPrototype(rows,reader_views={"tester":{"library"}})
        request=Request(goal="g",component="library",scope={"version":1},event_id="E-mixed",subject_id="tester")
        receipt=store.read(request)
        self.assertEqual(receipt.status,"invalid")
        self.assertEqual(receipt.items,())
        self.assertEqual(receipt.evidence_refs,())
        self.assertEqual(receipt.missing,("malformed_record",))

    def test_invalid_material_does_not_claim_found(self):
        s=MemoryPrototype([{ "component":"library","version":1,"event_id":"E-7"}],reader_views={"tester": {"library"}})
        r=s.read(Request("review E-7", "library", {"version": 1}, event_id="E-7"))
        self.assertEqual(r.status,"invalid")
        self.assertEqual(r.used_budget,1)
        self.assertEqual(r.missing,("malformed_record",))

if __name__=="__main__": unittest.main()
