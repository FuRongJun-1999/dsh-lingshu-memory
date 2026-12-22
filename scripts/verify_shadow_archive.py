"""在一次性目录中复验冻结的历史行为。入口与产品进程完全分开。"""

from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.shadow_archive import snapshot  # noqa: E402


def main():
    """功能名：重跑分离出去的影子库回归。
    适用条件：完整源码克隆，已安装对应可选依赖。
    子功能：核对测试清单，执行原迁移门禁和历史测试，单独报告旧实现结果。
    不适用条件：用于认证现役数据或将旧服务接入工作台。
    """
    with snapshot() as base:
        names = sorted(
            p.stem for p in (base / "tests").glob("test_*.py")
            if p.stem in {"test_cli", "test_mcp", "test_migration_gate", "test_context_memory_mutations"}
            or "shadow_runtime" in p.read_text(encoding="utf8")
        )
        if len(names) != 78:
            raise RuntimeError("历史基线清单不一致")
        py = [sys.executable, "-I", "-B", "-X", "utf8"]
        subprocess.run([*py, "scripts/migration_gate.py"], cwd=base, check=True)
        code = "import sys,unittest;sys.path[:0]=['tests','.'];unittest.main(module=None)"
        subprocess.run([*py, "-c", code, *names], cwd=base, check=True)


if __name__ == "__main__":
    main()
