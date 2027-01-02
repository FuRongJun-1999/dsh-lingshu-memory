"""单人格资料的内置部件及种类。供读取器和备份的当前视图共用，不负责检索。"""

DIARY = (
    "message",
    "event",
    "feeling",
    "trial",
    "feedback",
    "filing",
    "schedule",
    "episode",
    "event_link",
)

LIBRARY = (
    "claim",
    "goal",
    "method",
    "hypothesis",
    "asset",
    "filing",
    "schedule",
    "workpoint",
    "self_pin",
    "retrospect",
    "nomination",
    "rule_use",
    "capability_gap",
    "skill_nomination",
    "saved_search",
    "checklist",
    "excerpt",
    "bookmark",
)

CONTACTS = (
    "promise",
    "profile",
    "preference",
    "preference_choice",
    "agreement",
    "attention",
    "person",
    "relation",
    "contact_item",
    "experience",
    "filing",
    "schedule",
)

PARTS = {"diary": DIARY, "library": LIBRARY, "contacts": CONTACTS}
ENABLED = frozenset((part, kind) for part, kinds in PARTS.items() for kind in kinds)
