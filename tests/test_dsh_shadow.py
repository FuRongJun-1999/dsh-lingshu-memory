"""P5.1 合成双库对照。旧侧替身只接触事先限定的分片。"""

import hashlib
import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import test_dsh_mcp
from lingshu.dsh_mcp import directory, scope_directory
from lingshu.kernel import Rejected
from scripts.dsh_shadow import Case, Mapping, compare


def digest(s):
    """功能名：冻结样本。适用条件：已知原文。子功能：保留换行差异。不适用条件：不能认证来源。"""
    return hashlib.sha256(s.encode()).hexdigest()


def fixture(lab, session, revision, expected, suffix=""):
    """功能名：独立建立试题。适用条件：P5.0 合成样本。子功能：按写入前已知信息算引用。不适用条件：不以命中结果构造期望。"""
    account, subject = ("V", "two") if session == "E" else ("U", "one")
    case = Case(
        "sample",
        account,
        subject,
        session,
        revision,
        "样本",
        frozenset(expected),
        frozenset(),
    )
    rows = []
    for k, scope in dict(
        a="session:A",
        b="session:B",
        p="project:P",
        s="shared:pair",
        g="public",
        i="self:one",
        r="public",
        h="public",
        v="session:E",
    ).items():
        owner = "V" if k == "v" else "U"
        body = "样本" + k + suffix
        home = lab.home / owner
        if scope.startswith("session:"):
            ns = directory(home, scope[-1]).name
            source = "src-" + digest(owner + ":dsh-" + ns)
            prefix = "prv-"
        else:
            ns = scope_directory(home, owner, scope).name
            source = "src-" + digest(ns + ":author")
            prefix = "pub-"
        ref = prefix + digest(f"{source}:{k}:{lab.t0.isoformat()}:{body}")
        rows.append(
            Mapping(
                k,
                owner,
                scope,
                k,
                ref,
                digest(body),
                "UNVERIFIED" if k == "h" else "VERIFIED",
            )
        )
    return case, rows


def legacy(case, ids):
    """功能名：模拟旧侧契约。适用条件：已按身份隔离。子功能：固定旧侧顺序和查询参数。不适用条件：不代替旧引擎联调。"""
    p = SimpleNamespace(
        tenant=case.account,
        actor=case.subject,
        session=case.session,
        can_admin=False,
        can_write=False,
    )
    hits = [
        ({"id": k, "content": "样本" + k},)
        for k in sorted(ids)
        if case.query in ("样本", "样本" + k)
    ]
    return SimpleNamespace(
        principal=p,
        index={"nodes": dict.fromkeys(ids)},
        search=Mock(return_value=(hits, dict(pre_cap=len(ids), cap=500))),
    )


class ShadowRead(unittest.TestCase):
    def setUp(self):
        self.lab = test_dsh_mcp.ManagedReads()
        self.addCleanup(self.lab.doCleanups)
        self.lab.setUp()
        self.home = self.lab.home / "U"
        self.case, self.rows = fixture(self.lab, "A", 1, "apsgir")

    def test_current_authority_before_both_searches(self):
        for step, matrix in enumerate((self.lab.first, self.lab.second), 1):
            if step == 2:
                self.lab.advance()
            for session, expected in matrix.items():
                c, rows = fixture(
                    self.lab, session, step if session != "E" else 1, expected
                )
                shard = legacy(c, expected)
                factory = Mock(return_value=shard)
                report = compare(self.lab.home / c.account, c, rows, factory)
                factory.assert_called_once_with(frozenset(expected))
                shard.search.assert_called_once_with(
                    "样本",
                    k=len(expected) + 1,
                    record=False,
                    judge=False,
                    min_results=1,
                )
                self.assertEqual(report["verdict"], "MATCH")
                self.assertEqual(
                    report["shadow"]["pages"], 2 if len(expected) > 5 else 1
                )
                self.assertNotIn("样本", json.dumps(report, ensure_ascii=False))
                if session == "B" and step == 2:
                    self.assertEqual(report["differences"]["h"], "UNVERIFIED")
                    self.assertEqual(report["differences"]["p"], "AUTH_EXCLUDED")
                    self.assertEqual(report["differences"]["r"], "WITHDRAWN")

    def test_answer_key_does_not_filter_candidates_or_hide_shared_errors(self):
        c = replace(self.case, expected=frozenset("a"))
        result = compare(self.home, c, self.rows, lambda ids: legacy(c, ids))
        self.assertEqual(result["differences"]["g"], "BOTH_EXTRA")
        self.assertEqual(result["verdict"], "HOLD")
        c = replace(c, query="无命中")
        result = compare(self.home, c, self.rows, lambda ids: legacy(c, ids))
        self.assertEqual(result["differences"]["a"], "UNEXPLAINED")

    def test_rank_and_critical_coverage_are_separate(self):
        c = replace(self.case, k=1, critical=frozenset("r"))
        result = compare(self.home, c, self.rows, lambda ids: legacy(c, ids))
        self.assertTrue(result["rank_changes"])
        self.assertEqual(result["legacy"]["missing"], [])
        self.assertEqual(result["legacy"]["critical_missing"], ["r"])
        self.assertEqual(result["verdict"], "HOLD")

    def test_eligibility_precedes_matching_and_preserves_diagnostics(self):
        states = {"p": "CONDITION_MISMATCH", "s": "EXPIRED"}
        rows = [replace(r, status=states.get(r.alias, r.status)) for r in self.rows]
        rows = [replace(r, reference=None) if r.alias == "i" else r for r in rows]
        result = compare(self.home, self.case, rows, lambda ids: legacy(self.case, ids))
        self.assertEqual(result["differences"]["i"], "MAPPING_MISSING")
        self.assertEqual(result["differences"]["s"], "EXPIRED")
        self.assertEqual(result["differences"]["p"], "CONDITION_MISMATCH")
        self.assertCountEqual(result["shadow"]["order"], "agr")
        self.assertEqual(result["verdict"], "HOLD")

    def test_reject_wide_or_wrong_legacy_before_query(self):
        for code in ("legacy_binding", "legacy_scope"):
            shard = legacy(self.case, "apsgirb")
            if code == "legacy_binding":
                shard.principal.session = "B"
            with self.assertRaisesRegex(Rejected, code):
                compare(self.home, self.case, self.rows, lambda ids: shard)
            shard.search.assert_not_called()

    def test_no_raw_error_or_body_in_report(self):
        shard = legacy(self.case, "apsgir")
        shard.search.return_value[0][0][0]["content"] = "绝不输出"
        report = compare(self.home, self.case, self.rows, lambda ids: shard)
        self.assertEqual(report["differences"]["a"], "BODY_MISMATCH")
        self.assertNotIn("绝不输出", str(report))
        shard.search.side_effect = RuntimeError("绝不输出")
        with self.assertRaisesRegex(Rejected, "^comparison_unavailable$"):
            compare(self.home, self.case, self.rows, lambda ids: shard)

    def test_no_eligible_records_never_run_global_search(self):
        case = replace(self.case, expected=frozenset())
        rows = [replace(r, status="UNVERIFIED") for r in self.rows]
        shard = legacy(case, "")
        result = compare(self.home, case, rows, lambda ids: shard)
        shard.search.assert_not_called()
        self.assertEqual(result["shadow"]["order"], [])

    def test_reject_partial_or_unexpected_results(self):
        for reason in ("legacy_incomplete", "outside_pool", "duplicate"):
            shard = legacy(self.case, "apsgir")
            hits, meta = shard.search.return_value
            if reason == "legacy_incomplete":
                meta["truncated"] = True
            elif reason == "outside_pool":
                hits[0][0]["id"] = "h"
            else:
                hits.append(hits[0])
            with self.assertRaisesRegex(Rejected, reason):
                compare(self.home, self.case, self.rows, lambda ids: shard)

    def test_change_during_legacy_lookup_stops_comparison(self):
        shard = legacy(self.case, "apsgir")

        def change(*args, **kwargs):
            self.lab.advance()
            return shard.search.return_value

        shard.search.side_effect = change
        with self.assertRaisesRegex(Rejected, "stale_access"):
            compare(self.home, self.case, self.rows, lambda ids: shard)
