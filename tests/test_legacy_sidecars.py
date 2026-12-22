"""合成节点与伴随证据，复核材料隔离、定位、状态差异和未知项。"""

import hashlib

from test_frozen_plan import Copy, markdown
from lingshu import legacy_plan
from lingshu.adapters import frozen
from lingshu.history_scan import scan
from lingshu.kernel.ledger import canonical
from lingshu.legacy_network import inspect
from lingshu.plugins.legacy_fields import LOGS, category
from lingshu.plugins.legacy_retained import sidecar
from lingshu.plugins.legacy_sidecars import EVOLUTION, classify


def entry(number, node="marker", state=None, source=""):
    """功能名：模拟单条。适用条件：合成输入。子功能：混合换行和状态。不适用条件：生产签发。"""
    if state is None:
        state = {"kind": "general"}
    return (
        f"## evo-20210102-000000-{number:04x} · `{node}`\r\n\n"
        "- **规律**：marker\n- **时间**：2021-01-02 00:00:00\n"
        + source
        + "\n```json state\n"
        + canonical(state)
        + "\n```\n\n"
    ).encode()


class Sidecars(Copy):
    def history(self, raw):
        """功能名：核验指定文件。适用条件：临时副本。子功能：带空旧日志。不适用条件：创建证据。"""
        self.put(EVOLUTION, raw)
        for name in LOGS:
            self.put(name, b"")
        self.seal()
        return frozen.inventory(*self.inputs)

    def test_temporary_name_agrees_with_intake(self):
        """功能名：核对盘点和导入的临时文件判断。适用条件：清单中的非节点附件。
        子功能：区分文件与目录、大小写、附加标记和普通模板，有旧号时仍核号。
        不适用条件：不能由分类判断授权或补造缺失字段。
        """
        for name, partial in (
            ("knowledge/file.MD.TMP", True),
            ("knowledge/file.md.tmp.2", True),
            ("knowledge/file.md.tmp-8", True),
            ("trash/file.md.tmp_part", True),
            ("trash/folder.md.tmp.4/text.txt", False),
            ("knowledge/readme.md.tmpl", False),
            ("trash/readme.md.tmpdocs", False),
        ):
            with self.subTest(name=name):
                label, _ = classify(category(name), name, 5)
                self.assertEqual(label == "possible_partial", partial)
                self.assertEqual(sidecar(name, b"plain"), (None, partial))
                self.assertEqual(sidecar(name, markdown(id="old")), ("old", False))

    def test_non_nodes_and_followup(self):
        """功能名：核易混文件。适用条件：根目录及相似名。子功能：计数配平。不适用条件：判权。"""
        for name in (
            "_keys.json",
            "_keys.json.bak",
            "SELF_INDEX.md",
            "_identity.12.jsonl",
            "_evolution/ledger.md",
            "x/sessions/a.jsonl",
            "_hot/hot_meta.json",
            "_bucketterms.json",
            "_selfstmt.json",
            "x/_keys.json",
            "read.lock",
            "_gate_state.json",
            "x/sessions.md.tmp",
            "knowledge/SELF_INDEX.md",
            "hippocampus/inbox.jsonl",
            "_identity.bad.jsonl",
            "_index.json.bak",
        ):
            self.put(name, b"marker")
        self.put("marker.lock", b"")
        self.seal()
        d = legacy_plan.run("dry-run", *self.inputs, batch=2)
        self.assertEqual(
            d["counts"]["disposition"],
            {
                "credential_hold": 2,
                "identity_material_defer": 3,
                "retain_evidence": 1,
                "candidate_defer": 1,
                "session_review": 1,
                "derived_hold": 2,
                "runtime_hold": 1,
                "configuration_defer": 1,
                "companion_defer": 2,
                "auxiliary_defer": 1,
                "unclassified_defer": 3,
            },
        )
        self.assertEqual(d["counts"]["volume"]["markdown_document"], 2)
        self.assertEqual(d["counts"]["volume"]["header_defer"], 1)
        self.assertNotIn("marker", canonical(d))
        path = self.lab / "receipt"
        path.write_bytes(legacy_plan.encoded(d))
        self.assertEqual(
            legacy_plan.run("verify", *self.inputs, batch=2, receipts=[path])["counts"],
            d["counts"]["volume"],
        )

    def test_positions_and_graph(self):
        """功能名：核对一对前后像。适用条件：相同编号。子功能：逐行溯源。不适用条件：激活。"""
        a = dict(edges=[], layer="knowledge")
        b = a | dict(confidence=0.8)
        self.put("knowledge/a.md", markdown(id="marker", **b))
        first = entry(1, state={"kind": "general", "before": {}, "after": a})
        last = entry(2, state={"kind": "condition_gap", "before": a, "after": b})
        files = self.history(b"\n" + first + last.rstrip())
        h, report = scan(files, ["marker"])
        e = report["evolution"]
        self.assertEqual(e["counts"]["aligned"], 1)
        self.assertEqual(e["counts"]["empty_before"], 1)
        self.assertEqual(e["without_event"], 1)
        self.assertEqual(e["gaps"], {})
        self.assertEqual(report["gaps"], {"evolution_review": 1})
        self.assertEqual(report["history"], "DEFER")
        self.assertEqual(h.nodes, {})
        refs = h.evolution.refs["marker"]
        self.assertEqual(refs[0].start, 2)
        self.assertEqual(refs[0].end, 1 + first.count(b"\n"))
        self.assertEqual(refs[1].start, refs[0].end + 1)
        self.assertEqual(refs[1].end, e["lines"])
        self.assertEqual(refs[0].sha256, hashlib.sha256(first).hexdigest())
        self.assertEqual(refs[1].sha256, hashlib.sha256(last.rstrip()).hexdigest())
        self.assertEqual(refs[1].kind, "condition_gap")
        self.assertEqual(refs[1].local_time, "2021-01-02 00:00:00")
        self.assertEqual(refs[0].file_sha256, e["file_sha256"])
        g = inspect(files)
        self.assertEqual(g["evolution_projection"]["counts"], {"aligned": 1})
        self.assertEqual(g["history_sha256"], report["sha256"])
        self.assertNotIn("marker", canonical([report, g]))

    def test_disagreements_not_overwritten(self):
        """功能名：分离同号和字段差异。适用条件：有缺号和重号。子功能：按字段计量。不适用条件：选优。"""
        for n in ("a", "b"):
            self.put("knowledge/" + n + ".md", markdown(id="duplicate"))
        self.put("knowledge/c.md", markdown(id="marker", edges=[]))
        files = self.history(
            entry(1, state=dict(kind="general", before={}, after=dict(layer="self")))
            + entry(
                2,
                state=dict(
                    kind="layer_shift",
                    before=dict(layer="knowledge"),
                    after=dict(layer="knowledge", importance=0.4),
                ),
            )
            + entry(3, "absent")
            + entry(4, "duplicate")
            + entry(5, "—")
        )
        _, report = scan(files)
        e = report["evolution"]
        self.assertEqual(e["different_fields"], {"layer": 1})
        self.assertEqual(e["counts"]["different"], 1)
        self.assertEqual(e["counts"]["unbound"], 1)
        self.assertEqual(e["ids"], 3)
        p = inspect(files)["evolution_projection"]
        self.assertEqual(
            p["counts"],
            {
                "not_in_candidates": 1,
                "multiple_candidates": 1,
                "different": 1,
            },
        )
        self.assertEqual(p["different_fields"], {"edges": 1, "importance": 1})

    def test_bad_blocks_do_not_swallow_next_header(self):
        """功能名：按标题恢复。适用条件：非法行、超限和未知结构。子功能：分项拒绝。不适用条件：修补。"""
        files = self.history(
            b"bad preamble\n"
            + entry(1)
            + b"\xff\n"
            + entry(2)
            + b"x" * frozen.CHUNK
            + b"\n"
            + entry(3, state={"kind": "alien"})
            + entry(4, state=dict(kind="general", before={}, after={"private": 1}))
            + entry(5, state=dict(kind="general", before={}))
            + entry(6, source="- **时间**：2021-01-02 00:00:00\n")
            + entry(7).replace(b"2021-01-02", b"2021-13-02")
            + entry(8).replace(b'"general"', b"NaN")
            + entry(9).replace(b'"general"', b'"general","kind":"general"')
            + entry(10).replace(b"\n```\n", b"\n")
            + entry(11)
            + entry(11)
            + entry(12)
        )
        h, report = scan(files, ["marker"])
        e = report["evolution"]
        self.assertEqual(e["kinds"], {"unknown": 11, "general": 2})
        self.assertEqual(
            e["gaps"],
            {
                "outside": 1,
                "invalid_utf8": 1,
                "oversize_line": 1,
                "duplicate_entry": 1,
                "invalid_entry": 11,
            },
        )
        self.assertEqual(len(h.evolution.refs["marker"]), 2)
        self.assertNotIn("alien", canonical(report))

    def test_rollback_binding_is_local(self):
        """功能名：区分回滚声明。适用条件：同号历史。子功能：异号、回滚嵌套和缺失。不适用条件：执行。"""
        rb = {"kind": "rollback"}
        prior = "- **回滚自**：evo-20210102-000000-0001\n"
        files = self.history(
            entry(1)
            + entry(2, state=rb, source=prior)
            + entry(3, "different", rb, prior)
            + entry(4, state=rb)
            + entry(5, state=rb, source=prior.replace("0001", "0002"))
        )
        _, report = scan(files)
        e = report["evolution"]
        self.assertEqual(e["kinds"]["rollback"], 4)
        self.assertEqual(
            e["gaps"], {"rollback_without_target": 1, "rollback_unmatched": 2}
        )
        self.assertEqual(report["ids"], 0)

    def test_empty_evolution(self):
        """功能名：空文件单列。适用条件：已登记。子功能：留存缺口。不适用条件：证明从未演化。"""
        _, report = scan(self.history(b""))
        self.assertEqual(report["evolution"]["gaps"], {"no_entries": 1})
        self.assertEqual(report["history"], "DEFER")
