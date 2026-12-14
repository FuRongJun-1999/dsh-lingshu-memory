import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
root=Path(__file__).parent
schema=json.loads((root/"记忆记录_schema_v0.1.json").read_text(encoding="utf-8"))
Draft202012Validator.check_schema(schema)
checker = FormatChecker()
if "date-time" not in checker.checkers:
    raise RuntimeError("date-time validation requires the isolated-memory extra")
v=Draft202012Validator(schema,format_checker=checker)
base={"record_id":"r-1","recorded_at":"2026-12-13T01:00:00Z","scope":{"task":"synthetic"},"version":1,"source_attribution":{"source_kind":"unknown","source_id":"unknown"},"record_kind":"reusable_claim"}
p1={**base,"memory_role":"library","claim":"synthetic claim","conditions":[],"evidence_refs":[],"counterexample_refs":[]}
p2={**base,"record_id":"r-2","memory_role":"diary","record_kind":"observation","payload":"synthetic","observed_at":{"state":"unknown"},"effective_at":{"state":"unknown"}}
p3={**base,"record_id":"r-3","memory_role":"contacts","record_kind":"proposal","subject_ref":"person-a","statement":"synthetic proposal"}
positives=[("P1",p1),("P2",p2),("P3",p3)]; negatives=[]
def n(i,x): negatives.append(("N"+str(i),x))
x={**p1}; x.pop("record_id"); n(1,x)
n(2,{**p2,"claim":"cross-role"}); n(3,{**p3,"reader_ceiling":["all"]}); n(4,{**p1,"permissions":["read"]}); n(5,{**p1,"source_attribution":{"source_kind":"verified_truth","source_id":"s"}})
x={**p2}; x.pop("observed_at"); n(6,x); n(7,{**p1,"surprise":"x"}); x={**p1}; x.pop("counterexample_refs"); n(8,x); x={**p3}; x.pop("subject_ref"); n(9,x); n(10,{**p1,"recorded_at":"yesterday"}); n(11,{**p1,"version":0}); n(12,{**p1,"record_id":""}); n(13,{**p1,"record_kind":"proposal"}); n(14,{**p1,"review_state":"verified"})
n(15,{**p2,"evidence_refs":["e-1"]})
n(16,{**p3,"record_kind":"reusable_claim"})
if __name__ == "__main__":
    failures = [label for label, row in positives if not v.is_valid(row)]
    failures.extend(label for label, row in negatives if v.is_valid(row))
    if failures:
        raise SystemExit("Unexpected schema results: " + ", ".join(failures))
    print(f"PASS=True positives={len(positives)} negatives={len(negatives)}")
