"""冻结引用复核只比较头部里的文字坐标，外部文件不参与。"""

import random
from collections import Counter, defaultdict
from unittest.mock import patch

from test_legacy_import import SourceCopy

from lingshu import legacy_plan
from lingshu.kernel import Rejected
from lingshu.plugins import legacy_sources as sources


def sample(**changes):
    """功能名：构造短区间。适用条件：合成表头。子功能：使用可修改位置。不适用条件：实际文件。"""
    return (
        dict(
            root="hidden-root",
            path="hidden-path/guide.md",
            anchor="hidden-section",
            lineno=1,
            end=5,
            hash="aabbccddeeff",
            precise=True,
        )
        | changes
    )


class SourceReview(SourceCopy):
    def compare(self):
        """功能名：同一回执开关对照。适用条件：临时副本。
        子功能：确认原审阅、授权与分区计量不变。不适用条件：公开位置。
        """
        self.finish()
        path = self.lab / "receipt"
        path.write_bytes(legacy_plan.encoded(legacy_plan.run("dry-run", *self.inputs)))
        config = dict(receipts=[path], compare_partitions=True)
        before = legacy_plan.run("review", *self.inputs, **config)
        current = legacy_plan.run(
            "review", *self.inputs, compare_references=True, **config
        )
        metrics = current["screening"].pop("references")
        self.assertEqual(current, before)
        self.assertEqual(current["activation"], "BLOCK")
        self.assertEqual(current["written"], 0)
        self.assertFalse(self.folder.exists())
        self.assertEqual(metrics["external_sources"], "NOT_OPENED")
        self.assertEqual(metrics["disposition"], "DEFER")
        self.assertNotIn(b"hidden-", legacy_plan.encoded(metrics))
        self.assertNotIn(b"aabbccddeeff", legacy_plan.encoded(metrics))
        return metrics

    def test_same_coordinates_do_not_assert_a_version(self):
        """功能名：区分重复与多值。适用条件：跨层同一位置。子功能：两种口径。不适用条件：按次数择真。"""
        self.item(0, doc_ref=sample(src={"path": "hidden-log"}))
        self.item(1, doc_ref=sample(), layer="contextual")
        self.item(2, doc_ref=sample(hash="1234567890ab"), protected=True)
        self.item(3, doc_ref=sample(lineno=2), session="unattributed")
        self.item(4)
        v = self.compare()
        all_refs = v["all"]
        self.assertEqual(all_refs["files"], {"document": 4, "neither": 1})
        t = all_refs["doc_ref"]["totals"]
        self.assertEqual(t["locations"], 1)
        self.assertEqual(t["spans"], 2)
        self.assertEqual(t["src_key"], 1)
        self.assertEqual(t["repeated_spans"], 1)
        self.assertEqual(t["different_marks"], 1)
        self.assertEqual(t["references_at_different_marks"], 3)
        qualified = v["before_fields"]
        self.assertEqual(qualified["files"], {"document": 2, "neither": 1})
        self.assertEqual(qualified["doc_ref"]["totals"]["different_marks"], 0)

    def test_literal_paths_and_joint_references(self):
        """功能名：区分根、路径及类别。适用条件：文档与代码共存。
        子功能：保留大小写和分隔符差异，各类分别计量。不适用条件：解析实际文件系统别名。
        """
        self.item(0, doc_ref=sample(), code_ref=sample(name="hidden-fn", precise=False))
        self.item(1, doc_ref=sample(root="hidden-ROOT", hash="aaaaaaaaaaaa"))
        self.item(2, doc_ref=sample(path=r"hidden-path\guide.md"))
        self.item(3, code_ref=sample(name="hidden-file", path="one.py", precise=1))
        r = self.compare()["all"]
        self.assertEqual(r["files"], dict(both=1, code=1, document=2))
        self.assertEqual(r["locations"], 4)
        self.assertEqual(r["shared_locations"], 1)
        self.assertEqual(r["doc_ref"]["totals"]["different_marks"], 0)
        self.assertEqual(r["code_ref"]["precision"], dict(approximate=1, unknown=1))

    def test_malformed_bindings_stay_in_denominator(self):
        """功能名：核对坏引用。适用条件：未知形态和越界行号。
        子功能：坏头和空结构分开，短标记不足仍可登记位置。不适用条件：采取补读动作。
        """
        self.item(0, doc_ref="hidden-marker")
        self.item(1, doc_ref=sample(anchor=None))
        self.item(2, doc_ref=sample(lineno=True))
        self.item(3, doc_ref=sample(end=0))
        self.item(4, doc_ref=sample(hash=None))
        self.item(5, doc_ref=sample())
        self.put("knowledge/bad.md", b"bad")
        all_refs = self.compare()["all"]
        self.assertEqual(all_refs["files"], dict(document=6, bad_header=1))
        d = all_refs["doc_ref"]
        self.assertEqual(
            d["shape"],
            dict(not_object=1, labels=1, line_range=2, short_mark=1, located=1),
        )
        self.assertEqual(d["totals"]["repeated_spans"], 1)
        self.assertEqual(d["totals"]["different_marks"], 0)

    def test_pure_no_read(self):
        """功能名：验证只比对。适用条件：外部路径、协议或父目录。
        子功能：禁用文件打开，检查不输出原坐标。不适用条件：承诺路径可打开或安全。
        """
        cases = [
            "/hidden-data",
            r"C:\hidden-file",
            r"..\hidden-file",
            "https://hidden-host",
            r"\\hidden-machine\share",
            "hidden//page",
        ]
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("io.open", side_effect=AssertionError),
        ):
            entries = [sources.collect({"doc_ref": sample(path=p)}) for p in cases]
            report = sources.report(entries)
        self.assertEqual(report["doc_ref"]["shape"], dict(relative_path=len(cases)))
        self.assertEqual(report["locations"], 0)
        self.assertNotIn(b"hidden-", legacy_plan.encoded(report))

    def test_only_review(self):
        """功能名：限制预演入口。适用条件：非审阅动作。子功能：拒绝混用。不适用条件：写入。"""
        self.item()
        self.finish()
        for action in ("dry-run", "resume", "verify"):
            with self.assertRaises(Rejected):
                legacy_plan.run(action, *self.inputs, compare_references=True)

    def test_independent_multiset(self):
        """功能名：按位置独立复算。适用条件：多区间、多重复及多短标记。
        子功能：反序复算计数和有差异的引用数。不适用条件：独立确认旧文档内容。
        """
        rng = random.Random(134)
        by_span = defaultdict(list)
        by_path = Counter()
        rows = []
        for _ in range(500):
            folder = str(rng.randrange(3))
            file = str(rng.randrange(8))
            lo = rng.randint(1, 4)
            hi = rng.randint(lo, 5)
            mark = f"{rng.randrange(3):012x}" if rng.randrange(4) else None
            by_path[folder, file] += 1
            by_span[folder, file, lo, hi].append(mark)
            rows.append(
                sources.collect(
                    {
                        "doc_ref": sample(
                            root=folder, path=file, lineno=lo, end=hi, hash=mark
                        )
                    }
                )
            )
        mismatch = [v for v in by_span.values() if len(set(v) - {None}) > 1]
        a = sources.report(rows)
        self.assertEqual(a, sources.report(rows[::-1]))
        t = a["doc_ref"]["totals"]
        self.assertEqual(t["spans"], len(by_span))
        self.assertEqual(t["locations"], len(by_path))
        self.assertEqual(t["most_at_one_location"], max(by_path.values()))
        self.assertEqual(t["different_marks"], len(mismatch))
        self.assertEqual(t["references_at_different_marks"], sum(map(len, mismatch)))
