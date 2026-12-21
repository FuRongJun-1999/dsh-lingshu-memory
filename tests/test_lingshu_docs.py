"""核对试行主包及随包共享模块的函数说明，人工评审负责语义和实测。"""

import ast
import tomllib
import unittest

from scripts.function_notes import incomplete_fields
from scripts.layer_guard import ROOT, sources


def _incomplete(source: str) -> list[str]:
    """功能名：定位缺少结构化说明的函数。
    适用条件：传入单个 Python 文件的源码，允许中文或英文冒号、同行或多行。
    子功能：遍历方法、局部函数和协程，按完整标签分段，报告缺项、重名和只有标点的字段。
    不适用条件：不执行被查代码，不把普通注释或函数体内的字符串当成定义说明。
    """
    errors = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for name in incomplete_fields(ast.get_docstring(node) or ""):
            errors.append(f"{node.lineno} {node.name} 缺失、重复或空白的{name}")
    return errors


class FunctionNotes(unittest.TestCase):
    def test_package(self):
        """功能名：核对灵枢主包和随包模块的四项说明。
        适用条件：从仓库根目录取得公开候选源码与打包清单。
        子功能：合并主包、单独打包的模块及其包入口，核对文件存在，再按相对路径报告遗漏。
        不适用条件：不覆盖旧运行时、测试和前端脚本，也不为说明的准确性背书。
        """
        files = sources(ROOT)
        self.assertIn("lingshu/__init__.py", files)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))
        paths = {name for name in files if name.startswith("lingshu/")}
        for module in project["tool"]["setuptools"]["py-modules"]:
            paths.add(module.replace(".", "/") + ".py")
            package, _, _ = module.rpartition(".")
            if package:
                paths.add(package.replace(".", "/") + "/__init__.py")
        self.assertEqual(set(), paths - files.keys())
        errors = [
            f"{name} {error}"
            for name in sorted(paths)
            for error in _incomplete(files[name])
        ]
        self.assertEqual([], errors, "\n".join(errors))

    def test_separate_fields(self):
        """功能名：区分适用与不适用两项并核对嵌套定义。
        适用条件：在内存中定义包含局部协程的方法，逐次更改该协程的文档字符串。
        子功能：先验收完整写法，再分别删项、留空、重写同一项或移走整个说明。
        不适用条件：不借宿主文件系统创建模块，不推断自然语言含义。
        """
        doc = "功能名：查找。适用条件:已有索引。子功能：按号读取。不适用条件：未建索引。"
        sample = (
            f'class A:\n    def read(self):\n        """{doc}"""\n'
            '        async def pick():\n            """%s"""\n'
        )
        self.assertEqual([], _incomplete(sample % doc.replace("。", "。\n")))
        for variant in (
            doc.replace("适用条件:已有索引。", ""),
            doc.replace("已有索引", "……"),
            doc + "适用条件：已获授权。",
            "",
        ):
            with self.subTest(variant=variant):
                failures = _incomplete(sample % variant)
                self.assertTrue(failures)
                self.assertTrue(all("pick" in line for line in failures))
