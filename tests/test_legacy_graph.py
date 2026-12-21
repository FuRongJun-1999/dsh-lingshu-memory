"""现场构造关系，验证反查口径、字段保真和不传播无关关系。"""

from unittest import TestCase

from test_frozen_plan import Copy, markdown
from lingshu.adapters import frozen
from lingshu.kernel.ledger import canonical
from lingshu.legacy_network import inspect
from lingshu.plugins.legacy_fields import LOGS
from lingshu.plugins.legacy_graph import Network, shape


def node(name="one", **updates):
    """功能名：生成旧表头。适用条件：纯内存。子功能：带适用和排除项。不适用条件：实际授权。"""
    fm = dict(
        id=name,
        layer="knowledge",
        edges=[],
        condition_space={
            "observation_position": "甲",
            "observation_tool": "乙",
            "time_window": [1, 2],
            "existence_constraint": "丙",
        },
        non_applicable_conditions=["丁"],
    )
    return shape("knowledge", fm | updates)


class Graph(TestCase):
    def test_legacy_names_and_order(self):
        """功能名：校验三种拼法。适用条件：合法引用。子功能：核对边号和方向。不适用条件：双向推断。"""
        record = node(
            edges=[
                {k: "reference", "target_id": "book"}
                for k in ("type", "relation", "relation_type")
            ],
            depends_on="a， b,c",
            derived_from=["d"],
            derived_relation="split_from",
        )
        self.assertFalse(record.flags)
        self.assertEqual([e.target for e in record.edges], ["book"] * 3 + list("abcd"))
        self.assertEqual([e.position for e in record.edges], [0, 1, 2, 0, 1, 2, 0])
        self.assertEqual(record.edges[-1].kind, "split_from")

    def test_graph_fidelity(self):
        """功能名：确认旧值不同。适用条件：正文未换。子功能：别名空值、来源和核验状态。不适用条件：核实出处。"""
        fields = dict(
            doc_ref={"file": "absent"},
            positive_evidence=50,
            aliases=None,
            verification_basis="old",
        )
        base = node(**fields)
        self.assertFalse(base.flags)
        for key, value in (
            ("doc_ref", {}),
            ("positive_evidence", 51),
            ("aliases", []),
            ("verification_basis", "changed"),
        ):
            other = node(**(fields | {key: value}))
            self.assertNotEqual(other.digest, base.digest)
            self.assertEqual(len(set(other.fields) - set(base.fields)), 1)
        self.assertIn("counterevidence_review", node(negative_evidence=1).flags)
        self.assertIn("evidence_shape", node(positive_evidence=True).flags)

    def test_unknown(self):
        """功能名：保留歧义。适用条件：不齐备的原件。子功能：检查多键冲突和空排除项。不适用条件：猜测类型。"""
        record = node(
            edges=[
                dict(target="a", target_id="b", type="reference"),
                dict(target="b", type="reference", relation="depends_on"),
            ],
            extra=2,
            condition_space={"other": 1, "time_window": [4, 3]},
            non_applicable_conditions=[],
        )
        self.assertTrue(
            {
                "unknown_fields",
                "unknown_conditions",
                "exclusions_unknown",
                "time_window_unknown",
                "target_ambiguous",
                "relation_unknown",
            }
            <= record.flags
        )
        self.assertEqual(len(record.edges), 1)
        self.assertEqual(record.edges[0].kind, "unknown")

    def test_cycle_and_reverse(self):
        """功能名：按来源传递复核。适用条件：依赖环和旁路。子功能：区分相似、引用和血缘。不适用条件：自动否定。"""
        graph = Network()
        graph.add("a", node("a", depends_on="b"))
        graph.add("b", node("b", derived_from=["a"]))
        graph.add("c", node("c", edges=[dict(target="a", type="depends_on")]))
        graph.add(
            "d",
            node(
                "d",
                edges=[
                    dict(target="a", type="similar"),
                    dict(target="b", type="reference"),
                ],
            ),
        )
        self.assertEqual(graph.affected(["a"]), set("abc"))
        self.assertEqual(graph.depends_on_cycle(), set("abc"))
        self.assertEqual(graph.report()["edges"], 5)
        self.assertEqual(len(graph.incoming["a"]), 3)

    def test_separate_and_ambiguous(self):
        """功能名：发现未决目标。适用条件：多批同号。子功能：不覆盖，不把缺失当循环。不适用条件：名称消歧。"""
        graph = Network()
        graph.add("a", node("a", depends_on=["b", "c"]))
        graph.add("b", node("b"))
        graph.add("d", node("d"))
        graph.add("b", node("b", aliases=["other"], depends_on=["d"]))
        self.assertEqual(graph.affected(["d"]), set("abd"))
        self.assertEqual(graph.report()["edges"], 3)
        self.assertEqual(graph.issues("b"), {"duplicate_id"})
        self.assertEqual(graph.issues("a"), {"ambiguous_target", "missing_target"})
        self.assertFalse(graph.depends_on_cycle())

    def test_iterative_chain(self):
        """功能名：核验长链。适用条件：超过递归深度。子功能：逐层反查。不适用条件：测量实际容量。"""
        graph = Network()
        for i in range(1200):
            graph.add(str(i), node(str(i), depends_on=[str(i - 1)]))
        self.assertEqual(len(graph.affected(["-1"])), 1201)
        self.assertEqual(graph.report()["additional_review"], 1199)
        self.assertFalse(graph.depends_on_cycle())


class NetworkReport(Copy):
    def test_scope_and_redaction(self):
        """功能名：从副本回查撤销。适用条件：批外删除。子功能：只出计数。不适用条件：真实内容。"""
        self.put(
            "knowledge/source.md", markdown(id="sensitive", layer="knowledge", edges=[])
        )
        self.put(
            "contextual/other.md",
            markdown(
                id="b",
                layer="contextual",
                depends_on="sensitive",
                edges=[dict(type="notpublic", target="hidden")],
            ),
        )
        self.put("knowledge/unknown.md", markdown(layer="knowledge"))
        self.put("knowledge/malformed.md", b"invalid")
        self.put("trash/noncurrent.md", markdown(id="hidden"))
        for name, group in LOGS.items():
            self.put(
                name, b'{"id":"sensitive","t":1}\n' if group == "deletion" else b""
            )
        self.seal()
        files = frozen.inventory(*self.inputs)
        result = inspect(files)
        self.assertEqual(
            result["counts"], dict(files=4, indexed=2, header_defer=1, missing_id=1)
        )
        self.assertEqual(result["withdrawn_in_index"], 1)
        self.assertEqual(result["additional_withdrawal_review"], 1)
        self.assertEqual(result["network"]["issues"]["missing_target"], 1)
        self.assertEqual(result["activation"], "BLOCK")
        self.assertEqual(result, inspect(files[::-1]))
        for value in ("private-body", "sensitive", "hidden", "notpublic"):
            self.assertNotIn(value, canonical(result))
