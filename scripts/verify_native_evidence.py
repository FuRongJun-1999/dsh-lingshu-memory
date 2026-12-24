"""使用原版核验套件逐次比对独立命令，不接触个人资料。"""
from pathlib import Path
import json
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
from lingshu.plugins import evidence_book as book, evidence_skill as skill
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Engine
from lingshu.kernel.ledger import canonical
from lingshu.plugins.search import builtins


def verify(executable):
    """功能名：通过标准输入复核独立程序。适用条件：当前仓库内置证据手册。
    子功能：比对成功和暂缓的所有回执、核对退出码与自检。不适用条件：不运行清单文字。
    """
    oracle = {}

    def observe(frame, event, result):
        """功能名：单测返回点取样。适用条件：真实计算函数。
        子功能：保留原始数字类型与完整结果。不适用条件：不要求复现故障注入的伪造计算器。
        """
        if frame.f_code is skill.run.__code__ and event == "return" and result and result.get("reason") != "output":
            data = json.dumps(frame.f_locals["request"], ensure_ascii=False)
            oracle[data] = result

    suite = unittest.defaultTestLoader.loadTestsFromName("test_lingshu_evidence_skill")
    previous = sys.getprofile()
    sys.setprofile(observe)
    try:
        result = unittest.TextTestRunner(verbosity=0).run(suite)
    finally:
        sys.setprofile(previous)
    assert result.wasSuccessful()

    def invoke(*args, data="", code=0):
        """功能名：调用核验命令。适用条件：测试程序。
        子功能：检查输出通道和严格模式。不适用条件：不通过外壳转义请求。
        """
        child = subprocess.run([str(executable), "skill", *args], input=data, encoding="utf8",
                               capture_output=True, shell=False, timeout=20)
        assert child.returncode == code, (args, code, child.returncode, child.stderr[:200])
        return json.loads(child.stderr if code == 2 else child.stdout)

    for phrase in ("", "谁先到", "相隔几天", "盘点对账", "open browser", "balance", None):
        engine = Engine(MemoryStore(book.BOOK), book.BOOK, builtins())
        expected = book.handbook(engine, phrase or "", detail=phrase is None)
        args = ["list"] if phrase == "" else ["show", skill.SKILL] if phrase is None else ["find", phrase]
        actual = invoke(*args)
        assert canonical(actual) == canonical(expected), (phrase, [k for k in set(expected) | set(actual) if expected.get(k) != actual.get(k)])
    assert invoke("check", skill.SKILL) == book.selfcheck()
    for i, (payload, expected) in enumerate(oracle.items()):
        actual = invoke("run", skill.SKILL, "--require-result", data=payload, code=0 if expected["deliverable"] else 3)
        assert canonical(actual) == canonical(expected), (i, expected, actual)
    assert "error" in invoke("run", skill.SKILL, data='{"ask":{},"ask":{}}', code=2)
    assert invoke("run", "other-v1", data="{}", code=2)["error"] == "skill_version"
    print(f"核验技能通过，含 {len(oracle)} 份原始请求、手册、检索、自检和退出码。")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    verify(Path(sys.argv[1]).resolve(strict=True))
