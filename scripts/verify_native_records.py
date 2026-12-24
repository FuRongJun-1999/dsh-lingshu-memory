"""从内置临时账户提取受管记录与核准的精确对照。"""
from contextlib import ExitStack
from dataclasses import asdict
from unittest.mock import patch
import sys
import unittest
from verify_native_workflows import ROOT, TraceResult, canonical, current, Rejected
from lingshu.adapters import record_store, records, record_documents


def capture():
    """功能名：观测受管版本。适用条件：仓库专用测试。
    子功能：固定操作者、时间、原版请求及记录内容。不适用条件：不读取外部账户或凭据。
    """
    cases = {}

    def watch(target, name, arguments):
        """功能名：包裹只读对照边界。适用条件：可序列化的参数。
        子功能：提取拒绝码或返回值。不适用条件：不记录连接。
        """
        original = getattr(target, name)

        def wrapped(*args, **kwargs):
            """功能名：提取单个输入。适用条件：合成账户。
            子功能：实际执行原规则。不适用条件：不干预失败路径。
            """
            payload = dict(case=current.get(), kind=name, **arguments(*args, **kwargs))
            try:
                result = original(*args, **kwargs)
                payload["result"] = result
                return result
            except Rejected as exc:
                payload["error"] = str(exc)
                raise
            finally:
                if "result" in payload or "error" in payload:
                    try:
                        encoded = canonical(payload)
                        if len(encoded) < 100000 and len(cases) < 40000:
                            cases[encoded] = None
                    except (ValueError, TypeError, Rejected):
                        pass
        return patch.object(target, name, wrapped)

    with ExitStack() as stack:
        stack.enter_context(watch(records, "validate_request", lambda action, data: dict(action=action, data=data)))
        stack.enter_context(watch(records, "present", lambda identity, entry, version, detail=False:
                                  dict(identity=identity, entry=entry, version=version, detail=detail)))
        stack.enter_context(watch(record_store, "revision", lambda reader, action, data, now, previous:
                                  dict(reader=asdict(reader), action=action, data=data,
                                       now=now.isoformat(), previous=previous)))
        stack.enter_context(watch(record_documents, "decode_entry", lambda blob: dict(blob=blob)))
        suite = unittest.defaultTestLoader.loadTestsFromNames((
            "test_managed_records", "test_managed_studio", "test_access_console",
            "test_managed_channel", "test_managed_import", "test_managed_custody",
            "test_managed_index", "test_managed_transfer", "test_markdown_migration",
            "test_markdown_originals", "test_managed_buckets", "test_managed_terms"))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "records.jsonl").write_text("\n".join(cases) + "\n", encoding="utf8")
    print(f"已采集 {len(cases)} 个受管版本对照。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
