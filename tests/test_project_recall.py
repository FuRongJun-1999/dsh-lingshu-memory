"""项目调阅的独立预期。单元测试不依赖 MCP、Codex 或模型网络。"""

import ast
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.codex_mcp import _Batch, _read_batch
from lingshu.kernel import Change, Engine, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.plugins.project_recall import recall
from lingshu.plugins.search import builtins

NOW = datetime(2025, 3, 22, 8, tzinfo=UTC)
EVENT = "书坊"
ROOT = Path(__file__).resolve().parents[1]


def entry(key, title, body, *, event=EVENT, part="diary", **kw):
    """功能名：构造带固定时间的试验材料。
    适用条件：日记、图书馆或联系人中的合成记录。
    子功能：选定合法类型，保留调用者给出的来源关系。
    不适用条件：不从检索结果反推预期值。
    """
    kind = {"diary": "message", "library": "claim", "contacts": "agreement"}[part]
    return Note(key, part, kind, title, body, event, NOW, "sample", **kw)


def fixture(*notes):
    """功能名：建立可重放的测试视图。
    适用条件：一批独立构造的记录。
    子功能：初始化内存库并一次写入，使用与启动器一致的连续字词匹配。
    不适用条件：不替代文件库和标准输入输出验收。
    """
    scope = Scope("scope-private", "person-private")
    e = Engine(MemoryStore(scope), scope, builtins("exact"))
    e.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=e.store.read().head,
        token="seed",
        known=NOW,
    )
    return e


def ask(engine, *queries, **options):
    """功能名：发起受控的书坊查询。
    适用条件：内存引擎和合成时钟。
    子功能：将关键词封装为请求，传递单次预算。
    不适用条件：不模拟模型或测网络。
    """
    return recall(engine, event=EVENT, queries=list(queries), now=NOW, **options)


class ProjectRecallTests(unittest.TestCase):
    def test_print_config_failure_stage(self):
        """功能名：定位配置生成在哪一步停止。
        适用条件：合成个人库、确定范围与原锚点，模拟支持的 SDK 版本。
        子功能：核对三种配置、预算边界、错误范围及异库锚点，失败不输出配置或私有值。
        不适用条件：证明真实宿主加载、恢复历史或通过认证。
        """
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        import json
        import tempfile
        import tomllib

        from lingshu import codex_mcp
        from lingshu.adapters.journal import FileStore

        with tempfile.TemporaryDirectory() as lab:
            path = Path(lab) / "private-data"
            scope = Scope("project-one", "reader-one")
            head = FileStore(path, scope, create=True).read().head
            other = FileStore(Path(lab) / "other", Scope("b", "c"), create=True).read().head
            self.assertNotEqual(head, other)
            before = (path / "journal.json").read_bytes()
            for fmt, parse, key in (
                ("toml", tomllib.loads, "mcp_servers"),
                ("mcpServers", json.loads, "mcpServers"),
                ("vscode", json.loads, "servers"),
            ):
                for opts, message in (
                    ([], ""),
                    (["--bytes", "256"], ""),
                    (["--bytes", "65536"], ""),
                    (["--bytes", "255"], "--bytes"),
                    (["--bytes", "65537"], "--bytes"),
                    (["--event", " "], "--event"),
                    (["--evidence-pack", "--bytes", "1023"], "1024"),
                    (["--project", "wrong-project"], "--project"),
                    (["--owner", "someone"], "--owner"),
                    (["--checkpoint", other], "保留原 --checkpoint"),
                ):
                    argv = [
                        "config", "--print-config", "--format", fmt,
                        "--workspace", str(path), "--event", "private-event",
                        "--project", "project-one", "--owner", "reader-one",
                        "--checkpoint", head, *opts,
                    ]
                    out, err = StringIO(), StringIO()
                    with (
                        self.subTest(fmt=fmt, options=opts),
                        patch("sys.argv", argv),
                        patch.object(codex_mcp, "version", return_value="2.4.1"),
                        redirect_stdout(out),
                        redirect_stderr(err),
                    ):
                        if message:
                            with self.assertRaises(SystemExit) as raised:
                                codex_mcp.main()
                            self.assertEqual(raised.exception.code, 2)
                            self.assertFalse(out.getvalue())
                            self.assertIn(message, err.getvalue().splitlines()[-1])
                            for value in (head, other, "private-event", str(path),
                                          "wrong-project", "someone"):
                                self.assertNotIn(value, err.getvalue())
                        else:
                            self.assertEqual(codex_mcp.main(), 0)
                            server, = parse(out.getvalue())[key].values()
                            self.assertIn(head, server["args"])
                    self.assertEqual((path / "journal.json").read_bytes(), before)

    def test_scope_time_and_ambiguity(self):
        """功能名：同名时不误用别的项目或随意挑选。
        适用条件：异事项、到期和同名记录同时存在。
        子功能：检查当前唯一命中、未知、多解、停用部件与输出范围。
        不适用条件：不把事项过滤当作多人认证。
        """
        e = fixture(
            entry("foreign", "归档代号", "范围外", event="别处"),
            entry("hidden", "交付时间", "范围外", event="别处"),
            entry("a", "交付时间", "周二"),
            entry("b", "纸张", "压纹", part="library"),
            entry("c", "纸张", "铜版", part="contacts"),
            entry("d", "旧稿", "过期", until=NOW + timedelta(seconds=1)),
        )
        data = ask(e, "归档代号", "交付时间", "纸张")
        self.assertEqual(
            [r["status"] for r in data["results"]], ["unknown", "found", "review"]
        )
        self.assertEqual([r["id"] for r in data["sources"]], ["a"])
        for term in ("范围外", "压纹", "铜版", "scope-private", "person-private"):
            self.assertNotIn(term, canonical(data))
        later = recall(e, event=EVENT, queries=["旧稿"], now=NOW + timedelta(seconds=1))
        self.assertEqual(later["results"][0]["status"], "unknown")
        only = Engine(e.store, e.scope, e.registry.subset(("library",)))
        self.assertEqual(ask(only, "纸张")["results"][0]["id"], "b")

    def test_dispute_across_boundaries(self):
        """功能名：保留不可外发的反证所造成的争议。
        适用条件：反证在不同事项和被关闭的部件。
        子功能：核对双方材料都不外发，禁用部件不得恢复旧结论。
        不适用条件：不裁决反证真假。
        """
        e = fixture(
            entry("v", "颜色", "绿", part="library"),
            entry("against", "验收单", "青", against=("v",), event="另一个事项"),
        )
        for engine in (e, Engine(e.store, e.scope, e.registry.subset(("library",)))):
            data = ask(engine, "颜色")
            self.assertEqual(data["results"], [{"query": "颜色", "status": "disputed"}])
            self.assertFalse(data["sources"])
            self.assertNotIn("against", canonical(data))

    def test_whole_proof_and_byte_limit(self):
        """功能名：依据不拆包，重复原件只交一次。
        适用条件：两层推导和共享的中文原件。
        子功能：检验完整路径、转义、精确字节上限和少一个字节的拒绝分支。
        不适用条件：不推算模型令牌数或寻找最优路径。
        """
        e = fixture(
            entry("a", "试验", '有换行\n和"引号"'),
            entry("b", "说明", "中间依据", part="library", paths=(("a",),)),
            entry("c", "结论", "可用", part="library", paths=(("b",),)),
        )
        data = ask(e, "结论")
        records = {r["id"]: r["basis"] for r in data["sources"]}
        self.assertEqual(records, {"a": [], "b": ["a"], "c": ["b"]})
        self.assertEqual(len(ask(e, "结论", "说明", "试验")["sources"]), 3)
        size = len(canonical(data).encode("utf8"))
        self.assertEqual(ask(e, "结论", max_bytes=size), data)
        for n in (size - 1, 256):
            tiny = ask(e, "结论", max_bytes=n)
            self.assertEqual(tiny["results"][0]["status"], "budget")
            self.assertFalse(tiny["sources"])
            self.assertLessEqual(len(canonical(tiny).encode("utf8")), n)
        self.assertEqual(
            ask(e, *["词" * 62 + str(i) for i in range(6)], max_bytes=256),
            {"status": "budget"},
        )

    def test_hidden_path_and_alternative(self):
        """功能名：只交付本事项能够独立支持的路径。
        适用条件：有一条外部依据，可另有一条内部依据。
        子功能：检查隐藏外部证据，归档内部原件后不能偷用外部依据。
        不适用条件：归档不等于撤回或销毁。
        """
        e = fixture(
            entry("outside", "证明", "保留在外部", event="别处"),
            entry("inside", "证明", "本地实测"),
            entry(
                "answer",
                "处理办法",
                "方法",
                part="library",
                paths=(("outside",), ("inside",)),
            ),
        )
        data = ask(e, "处理办法")
        self.assertEqual({r["id"] for r in data["sources"]}, {"answer", "inside"})
        self.assertNotIn("outside", canonical(data))
        e.submit(
            (Change("archive", "inside"),),
            expected=data["head"],
            known=NOW,
            token="archive",
        )
        self.assertEqual(ask(e, "处理办法")["sources"], [])

    def test_bad_requests_and_partial_read(self):
        """功能名：无效请求拒绝，超额问题不排挤后续小记录。
        适用条件：非法输入或大小差异明显的记录。
        子功能：逐一检查输入约束和后续查询能否使用剩余预算。
        不适用条件：不承诺单次预算可限制多次独立请求的总量。
        """
        e = fixture(entry("a", "大记录", "字" * 2000), entry("b", "小记录", "短"))
        for q in (
            [],
            [""],
            [" a"],
            ["a", "a"],
            ["a" * 65],
            [1],
            ["a"] * 7,
            ["\x00"],
            [{}],
        ):
            with self.assertRaises(Rejected):
                ask(e, *q)
        for n in (0, True, 65537):
            with self.assertRaises(Rejected):
                ask(e, "大记录", max_bytes=n)
        data = ask(e, "大记录", "小记录", max_bytes=1000)
        self.assertEqual([r["status"] for r in data["results"]], ["budget", "found"])
        self.assertEqual([r["id"] for r in data["sources"]], ["b"])

    def test_titles_require_opt_in_and_respect_scope(self):
        """功能名：只在明确允许时给少量标题。
        适用条件：混有异事项、过期、争议、同名与不可用材料。
        子功能：逐项检查普通读取、空词表、未命中、预算、上限和屏蔽。
        不适用条件：不将标题计为事实命中。
        """
        e = fixture(
            entry("a", "交付时间", "正文禁止提前出现"),
            entry("b", "外部标题", "外部", event="另一事项"),
            entry("c", "不可用标题", "转述", origin="retold"),
            entry("d", "封面颜色", "蓝"),
            entry("e", "另一票", "红", against=("d",)),
            entry("f", "归档标题", "已收起"),
        )
        e.submit(
            (Change("archive", "f"),),
            expected=e.store.read().head,
            known=NOW,
            token="shelve",
        )
        self.assertNotIn("title_hints", ask(e, "校样"))
        with self.assertRaises(Rejected):
            ask(e)
        for data in (ask(e, show_titles=True), ask(e, "校样", show_titles=True)):
            self.assertEqual(data["title_hints"], ["另一票", "封面颜色", "交付时间"])
            self.assertEqual(data["sources"], [])
            self.assertNotIn("正文禁止提前出现", canonical(data))
        self.assertNotIn("title_hints", ask(e, "交付时间", show_titles=True))
        many = fixture(
            *(entry(f"n{i}", "事项" * 16 + str(i), "内容") for i in range(12))
        )
        self.assertEqual(len(ask(many, show_titles=True)["title_hints"]), 8)
        self.assertLessEqual(
            len(canonical(ask(many, show_titles=True, max_bytes=256)).encode("utf8")),
            256,
        )

    def test_pinned_batch_matches_live_and_refuses_write(self):
        """功能名：比较逐次复核与批量复核。
        适用条件：内置读取器、不同预算、标题与争议查询。
        子功能：检查完整返回文本相同、外部账本只读两次、快照拒绝写入。
        不适用条件：不以此担保第三方读者或网络存储。
        """
        e = fixture(
            entry("x", "时间", "周二"),
            entry("y", "方法", "一校", part="library", paths=(("x",),)),
            entry("old", "颜色", "甲", part="contacts"),
            entry("nay", "反证", "乙", against=("old",)),
        )
        for queries in ([], ["时间", "方法", "颜色", "缺项"], ["方法"]):
            for n in (256, 800, 8192):
                opts = {
                    "event": EVENT,
                    "queries": queries,
                    "now": NOW,
                    "max_bytes": n,
                    "show_titles": True,
                }
                expected = canonical(recall(e, **opts))
                with patch.object(e.store, "read", wraps=e.store.read) as reads:
                    self.assertEqual(_read_batch(e.store, e.registry, **opts), expected)
                    self.assertEqual(reads.call_count, 2)
        batch = _Batch(e.scope, e.store.read())
        with self.assertRaisesRegex(Rejected, "read_only"):
            batch.write(
                (Change("withdraw", "x"),),
                expected=batch.ledger.head,
                token="deny",
                known=NOW,
            )

    def test_batch_rechecks_before_delivery(self):
        """功能名：防止批量优化后交出已撤回的结论。
        适用条件：最终封包后、交付前，外部持有人撤回原文。
        子功能：模拟一次改账，要求整批拒绝，重查应只剩另一条原文。
        不适用条件：不模拟外部服务在交付后撤销。
        """
        e = fixture(entry("a", "时间", "周二"), entry("b", "方法", "一校"))

        def revoke(packet):
            """功能名：在最终序列化时插入一次撤回。
            适用条件：已取得两份原件。
            子功能：先核编号再更改真实账本，返回旧序列化文本供拦截。
            不适用条件：仅用于模拟读取竞态。
            """
            self.assertEqual({s["id"] for s in packet["sources"]}, {"a", "b"})
            e.submit(
                (Change("withdraw", "a"),),
                expected=packet["head"],
                known=NOW,
                token="withdraw",
            )
            return canonical(packet)

        args = {"event": EVENT, "queries": ["时间", "方法"], "now": NOW}
        with (
            patch("lingshu.codex_mcp.canonical", side_effect=revoke),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            _read_batch(e.store, e.registry, **args)
        current = _read_batch(e.store, e.registry, **args)
        self.assertNotIn("周二", current)
        self.assertIn("一校", current)

    def test_cards_have_evidence_rows(self):
        """功能名：核对新函数有没有说明及配对的实测入口。
        适用条件：本次新增模块，含嵌套函数和测试方法。
        子功能：语法树检查四项非空文字，对照测试文档中同一文件和函数的两列。
        不适用条件：不据此断言文字真实、独立签章有效或旧代码已补齐。
        """
        rows = {}
        for line in (
            (ROOT / "docs/CODEX_STUDIO_TESTS.md")
            .read_text(encoding="utf8")
            .splitlines()
        ):
            if line.startswith("| `") and line.count("|") == 5:
                path, names, method, result = [
                    c.strip() for c in line.strip("|").split("|")
                ]
                for name in names.split("、"):
                    rows[path.strip("`"), name.strip("`")] = (method, result)
        for file in (
            "lingshu/codex_mcp.py",
            "lingshu/plugins/project_recall.py",
            "lingshu/studio/mcp.py",
            "scripts/verify_codex_studio.py",
            "tests/test_project_recall.py",
        ):
            tree = ast.parse((ROOT / file).read_text(encoding="utf8"))
            for f in ast.walk(tree):
                if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                with self.subTest(file=file, name=f.name):
                    lines = (ast.get_docstring(f) or "").splitlines()
                    self.assertEqual(
                        [s.partition("：")[0] for s in lines],
                        ["功能名", "适用条件", "子功能", "不适用条件"],
                    )
                    self.assertTrue(all(s.partition("：")[2].strip() for s in lines))
                    self.assertTrue(all(rows[file, f.name]))

    def test_changed_snapshot(self):
        """功能名：组装过程中改账须整体重查。
        适用条件：在最后一次取材与返回之间发生撤回。
        子功能：注入并发变更，断言不会交付旧快照。
        不适用条件：不能使已经发送给宿主的原文自动消失。
        """
        e = fixture(entry("a", "时间", "今天"))
        original = e.in_view

        def interrupt(*args, **kwargs):
            """功能名：模拟最后一个部件刚处理完时撤回。
            适用条件：当前测试使用默认三个部件。
            子功能：执行原查询后追加撤回。
            不适用条件：不模拟断电。
            """
            result = original(*args, **kwargs)
            if args[0] == tuple(e.registry.readers)[-1]:
                e.submit(
                    (Change("withdraw", "a"),),
                    expected=e.store.read().head,
                    known=NOW,
                    token="withdraw",
                )
            return result

        with (
            patch.object(e, "in_view", side_effect=interrupt),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            ask(e, "时间")
