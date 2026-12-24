"""从原版测试的专用临时目录采集合成副本，离线核对历史、关系、清单和迁入检查。"""
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict, is_dataclass
from functools import wraps
from datetime import datetime
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from verify_native_workflows import ROOT, TraceResult, current
from lingshu import (legacy, legacy_compare, legacy_plan, legacy_network, history_scan,
                     graph_review, graph_stage, managed_import, legacy_import)
from lingshu import partition_scan, import_run
from lingshu.plugins import legacy_fields, legacy_graph, legacy_events, legacy_intake
from lingshu.adapters import graph_stage as disk
from lingshu.adapters import frozen

MODULES = ("test_frozen_plan", "test_legacy_preview", "test_legacy_graph", "test_legacy_history",
           "test_legacy_sidecars", "test_legacy_readiness", "test_legacy_sources",
           "test_legacy_partitions", "test_legacy_compare", "test_legacy_origin",
           "test_legacy_import", "test_legacy_handoff", "test_graph_stage", "test_graph_review",
           "test_managed_import", "test_managed_custody", "test_managed_transfer")
TARGETS = dict(preview=legacy.inspect, compare=legacy_compare.compare, plan=legacy_plan.run,
               network=legacy_network.inspect, history=history_scan.scan, graph=graph_review.inspect,
               stage=graph_stage.run, intake=legacy_import.prepare, managed=managed_import.prepare,
               shape=legacy_graph.shape, header=legacy_fields.inspect_header)


def capture():
    """功能名：采集旧件回归。适用条件：仓库内的合成夹具。
    子功能：只接收专属临时根下的路径，按内容去重并压缩，持久内容只在工作区内。
    不适用条件：不从工作台目录、外部资料或已安装的宿主取样。
    """
    work = ROOT / ".work"
    copies = work / "legacy-data"
    copies.mkdir(parents=True, exist_ok=True)
    atomic = disk.atomic_write_text
    cases = []
    seen = set()
    count = Counter()

    def retain(raw):
        """功能名：记录合成内容。适用条件：有界输入。子功能：保存摘要和压缩字节。不适用条件：用户文件。"""
        mark = sha256(raw).hexdigest()
        target = copies / mark
        if not target.exists():
            target.write_bytes(zlib.compress(raw))
        return mark

    def observer(name, fn):
        """功能名：跟踪一次调用。适用条件：已登记读取入口。子功能：保存输入与输出。不适用条件：修改测试判定。"""
        signature = inspect.signature(fn)

        @wraps(fn)
        def observe(*args, **kwargs):
            """功能名：准备一份可重放样本。适用条件：原实现未被替换。
            子功能：处理路径、数据类及错误。不适用条件：人为中断和依赖系统链接的场景。
            """
            call = signature.bind(*args, **kwargs)
            call.apply_defaults()
            params = call.arguments.copy()
            test = current.get()
            if name == "history":
                if params.pop("on_event", None):
                    return fn(*args, **kwargs)
                params["selected"] = sorted(params["selected"])
                params["max_refs"] = legacy_events.MAX_REFS
            if name == "plan":
                params["limits"] = [partition_scan.MAX_DIFFERENCES, partition_scan.MAX_IDS, partition_scan.MAX_PAIRS]
            if name == "stage":
                params["interrupted"] = disk.atomic_write_text is not atomic
            if name == "intake":
                params["limits"] = [legacy_intake.MAX_REQUEST, import_run.MAX_BYTES]
            if name == "managed":
                account = params.pop("account")
                params["home"] = account.home
                reader = account.actor
                params["reader"] = [reader.account, reader.subject, reader.session]
            if name in ("intake", "managed"):
                params["binding_path"] = str(params["home"].resolve())
            roots = set()

            def cast(value):
                """功能名：限定可重放值。适用条件：合成路径或简单字段。
                子功能：排除目录外文件、符号链接和父目录跳转。不适用条件：通用对象序列化。
                """
                if isinstance(value, datetime):
                    return value.isoformat()
                if isinstance(value, Path):
                    parts = value.relative_to(base).parts
                    if not parts or ".." in parts:
                        raise ValueError
                    roots.add(base / parts[0])
                    return "/".join(parts[1:])
                if isinstance(value, bytes):
                    return retain(value)
                if isinstance(value, (set, frozenset)):
                    return sorted(value)
                if is_dataclass(value):
                    return asdict(value)
                raise TypeError

            data = dict(case=test, kind=name, error=None, result=None)
            try:
                data["args"] = json.loads(json.dumps(params, default=cast, allow_nan=False))
                if roots:
                    lab, = roots
                    files = {}
                    for path in lab.rglob("*"):
                        if path.is_symlink() or not path.resolve().is_relative_to(lab):
                            raise ValueError
                        if path.is_dir():
                            files[path.relative_to(lab).as_posix()] = None
                        elif path.stat().st_nlink == 1 and path.stat().st_size <= 40 * frozen.CHUNK:
                            files[path.relative_to(lab).as_posix()] = retain(path.read_bytes())
                        else:
                            raise ValueError
                    data["files"] = files
            except (TypeError, ValueError, OSError, RecursionError):
                return fn(*args, **kwargs)
            try:
                result = fn(*args, **kwargs)
                if name in ("intake", "managed"):
                    report = dict(result[1])
                    if name == "intake":
                        if result[0]:
                            report["changes"] = [asdict(c) for c in result[0].changes]
                    data["result"] = report
                elif name == "history":
                    data["result"] = result[1]
                else:
                    data["result"] = result
                return result
            except (ValueError, OSError, OverflowError, MemoryError, RecursionError):
                data["error"] = "BLOCK"
                raise
            finally:
                if name == "compare" and roots:
                    data["changes"] = {p: mark for p, original in data["files"].items()
                        if original and (lab / p).is_file() and (mark := retain((lab / p).read_bytes())) != original}
                if data["result"] is not None or data["error"] is not None:
                    try:
                        line = json.dumps(data, default=cast, ensure_ascii=False, allow_nan=False,
                                          separators=(",", ":"), sort_keys=True)
                        line.encode("utf8")
                    except (ValueError, TypeError, RecursionError, UnicodeError):
                        pass
                    else:
                        if line not in seen:
                            seen.add(line)
                            count[name] += 1
                            cases.append(line)

        return observe

    with ExitStack() as stack:
        base = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=work))).resolve()
        stack.enter_context(patch.object(tempfile, "tempdir", str(base)))
        suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
        for name, fn in TARGETS.items():
            get = observer(name, fn)
            for mod in [sys.modules[fn.__module__], *(sys.modules[k] for k in MODULES)]:
                for attr, obj in list(vars(mod).items()):
                    if obj is fn:
                        stack.enter_context(patch.object(mod, attr, get))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    (work / "legacy.jsonl").write_text("\n".join(cases) + "\n", "utf8")
    print("采集旧件回归", sum(count.values()), dict(count))
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
