"""个人工作区的多命令衔接回归，只使用临时目录和合成资料。"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Dispatch(unittest.TestCase):
    def call(self, op, *flags, data=None, code=0):
        """功能名：分进程执行命令。适用条件：本机临时账户。
        子功能：分开校验标准输入、输出与退出码。不适用条件：真实宿主或长期运行。
        """
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                "-m",
                "lingshu",
                op,
                "--workspace",
                self.workspace,
                *flags,
            ],
            input=json.dumps(data).encode() if data is not None else b"",
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertFalse(result.stdout if code else result.stderr)
        return json.loads(result.stderr if code else result.stdout)

    def test_requests_across_processes(self):
        """功能名：核对同一提交在不同命令中的可见性。适用条件：已知主体和事项。
        子功能：验证写回执、目录与检索筛选、上下文、交接、模拟遗漏、工作流和逐轮输入。
        不适用条件：代替人工评估召回质量或在真实库写入。
        """
        with TemporaryDirectory() as folder:
            self.workspace = Path(folder) / "notes"
            call = self.call
            initial = call("init")
            title = "山茶花浇水"
            note = dict(
                id="water",
                part="diary",
                kind="event",
                event="养花",
                origin="observed",
                occurred="2001-01-01T00:00:00+08:00",
                source="measurement",
                title=title,
                body="浇水完成",
            )
            batch = [dict(op="add", note=note)]
            args = ["--expected", initial["head"], "--token", "water-once"]
            self.assertFalse(call("submit", *args, data=batch)["duplicate"])
            self.assertTrue(call("submit", *args, data=batch)["duplicate"])
            current = call("status")
            self.assertEqual(
                call("lookup", "--token", "water-once")["head"], current["head"]
            )
            find = ["find", title, "--part", "diary", "--filters-stdin"]
            for part, ids in (("diary", ["water"]), ("library", [])):
                filters = {"include": {"part": [part]}}
                self.assertEqual(
                    call("catalog", "--filters-stdin", data=filters)["ids"], ids
                )
                hits = call(*find, data=filters)["hits"]
                self.assertEqual([hit["document"]["id"] for hit in hits], ids)
            self.assertEqual(
                call(*find, data={"part": ["diary"]}, code=2)["error"], "filters"
            )
            context = ["context", "--event", "养花", "--require", "water"]
            self.assertEqual(call(*context)["added"], ["water"])
            self.assertEqual(call(*context, "--parts", "library")["status"], "blocked")
            self.assertEqual(call("omit", "water")["impact"]["lost"], ["water"])
            self.assertEqual(call("handover", "养花")["parts"][0]["state"], "blocked")
            preview = dict(
                action="preview_turn",
                channels=["association"],
                event="养花",
                message=title,
                discover=True,
            )
            work = ["work", "--expected", current["head"]]
            self.assertIn("status", call(*work, data=preview))
            denied = call(*work, data=dict(preview, max_input_bytes=1), code=2)
            self.assertEqual(denied["error"], "input_budget")
            turn = call(
                "turns",
                "--event",
                "养花",
                "--channels",
                "association",
                data={"message": title, "silent": True},
            )
            self.assertFalse(turn["payload"])
            self.assertEqual(call("status"), current)
