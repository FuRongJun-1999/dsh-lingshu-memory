"""导出仓库内合成授权测试的公开权限表、草案和绑定结果。密钥不离开测试。"""
import sys
from unittest.mock import patch
import unittest
from verify_native_workflows import ROOT, TraceResult, canonical, current, Rejected
from lingshu.adapters import issued_access as issued, local_authority as local
from lingshu.kernel import access_plan


def capture():
    """功能名：生成逐项授权对照。适用条件：仓库的合成凭据与临时账户。
    子功能：记录公开授权关系、版本摘要和预期拒绝码。不适用条件：不采集私钥或宿主目录。
    """
    cases = {}
    compile_plan, policy = local.compile_plan, issued.policy

    def plan(base, draft, *, holder, fingerprint, at):
        """功能名：捕获登记请求。适用条件：已有测试的公开草案。
        子功能：保留初次登记和换版。不适用条件：不保存秘密材料。
        """
        data = dict(case=current.get(), kind="plan", base=base, draft=draft, holder=holder,
                    fingerprint=fingerprint, at=at)
        try:
            result = compile_plan(base, draft, holder=holder, fingerprint=fingerprint, at=at)
            data["result"] = result
            return result
        except Rejected as exc:
            data["error"] = str(exc)
            raise
        finally:
            cases[canonical(data)] = None

    def parse(table, stamp, active):
        """功能名：捕获权限解析。适用条件：测试用授权表。
        子功能：核对可读范围与操作权限。不适用条件：不改写审批。
        """
        data = dict(case=current.get(), kind="parse", table=table, stamp=stamp, issued=active)
        try:
            result = policy(table, stamp, active)
            data["result"] = dict(
                audiences={k: sorted(v) for k, v in result.audiences.items()},
                maintainers=sorted(result.maintainers),
                rows=access_plan.rows(table),
                rights={k: {r: sorted(x) for r, x in v.items()} for k, v in result.rights.items()})
            return result
        except Rejected as exc:
            data["error"] = str(exc)
            raise
        finally:
            if len(canonical(table)) < 131072:
                cases[canonical(data)] = None

    with patch.object(local, "compile_plan", plan), patch.object(issued, "policy", parse):
        suite = unittest.defaultTestLoader.loadTestsFromNames(
            ("test_access_console", "test_migration_access", "test_managed_records",
             "test_managed_studio", "test_managed_channel"))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "access.jsonl").write_text("\n".join(cases) + "\n", encoding="utf8")
    print(f"已采集 {len(cases)} 个公开授权用例。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
