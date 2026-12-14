from pathlib import Path
import json
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
SCHEMA_PATH = ROOT / "记忆记录_schema_v0.1.json"

RECORD_KINDS = [
    "observation", "reusable_claim", "proposal", "commitment", "inference",
    "plan", "action", "result", "correction", "handoff", "self_report",
    "interaction", "fulfillment",
]
DIARY_KINDS = ["observation", "inference", "plan", "action", "result", "correction", "handoff"]
CONTACT_KINDS = ["self_report", "interaction", "proposal", "commitment", "fulfillment", "correction"]
SOURCE_KINDS = ["human", "agent", "tool", "document", "unknown"]


def _dedupe(values):
    return list(dict.fromkeys(values))


def refine(schema):
    defs = schema["$defs"]
    base = defs["base"]
    properties = base.setdefault("properties", {})

    # Only remove obsolete top-level fields. source_attribution.source_kind is valid.
    for name in ("source_kind", "review_state", "verification_state"):
        properties.pop(name, None)

    properties["source_attribution"] = {
        "type": "object",
        "properties": {
            "source_kind": {"enum": SOURCE_KINDS},
            "source_id": {"$ref": "#/$defs/id"},
        },
        "required": ["source_kind", "source_id"],
        "additionalProperties": False,
    }
    properties["record_kind"] = {"enum": RECORD_KINDS}
    properties["review_refs"] = {
        "type": "array", "items": {"$ref": "#/$defs/id"}, "uniqueItems": True,
    }
    base["required"] = [
        name for name in base.get("required", [])
        if name not in ("source_kind", "review_state", "verification_state")
    ]
    for name in ("source_attribution", "record_kind"):
        if name not in base["required"]:
            base["required"].append(name)

    library = defs["libraryRecord"]
    library["properties"].pop("support_refs", None)
    library["properties"]["evidence_refs"] = {
        "type": "array", "items": {"$ref": "#/$defs/id"}, "uniqueItems": True,
    }
    library["properties"]["record_kind"] = {"const": "reusable_claim"}
    library["required"] = [
        "evidence_refs" if name == "support_refs" else name
        for name in library.get("required", [])
    ]
    if "evidence_refs" not in library["required"]:
        library["required"].append("evidence_refs")

    diary = defs["diaryRecord"]
    diary["properties"].pop("kind", None)
    diary["properties"]["record_kind"] = {"enum": DIARY_KINDS}
    diary["required"] = [name for name in diary.get("required", []) if name != "kind"]

    contacts = defs["contactRecord"]
    contacts["properties"].pop("kind", None)
    contacts["properties"]["record_kind"] = {"enum": CONTACT_KINDS}
    contacts["required"] = [name for name in contacts.get("required", []) if name != "kind"]

    Draft202012Validator.check_schema(schema)
    return schema


if __name__ == "__main__":
    original = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    updated = refine(original)
    rendered = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    current = SCHEMA_PATH.read_text(encoding="utf-8")
    if rendered != current:
        SCHEMA_PATH.write_text(rendered, encoding="utf-8")
        print("updated", SCHEMA_PATH)
    else:
        print("unchanged", SCHEMA_PATH)
