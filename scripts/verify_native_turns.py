"""只在仓库内存测试中记录多轮路由、原文查证和授权回调。"""
from dataclasses import asdict
import sys
import unittest
from unittest.mock import Mock, patch

from verify_native_workflows import ROOT, MemoryStore, TraceResult, canonical, current, Rejected
from lingshu.plugins import activation, reconstruction, verification


def zone(z, now):
    """功能名：序列化测试时区。适用条件：命名时区或固定偏移。
    子功能：保留数字偏移的分钟数。不适用条件：不会落盘系统区域设置。
    """
    if z is None:
        return None
    if hasattr(z, "key"):
        return z.key
    minutes = int(now.astimezone(z).utcoffset().total_seconds()) // 60
    return f"{'+' if minutes >= 0 else '-'}{abs(minutes)//60:02d}:{abs(minutes)%60:02d}"


def capture():
    """功能名：旁观授权和计量。适用条件：内置单元测试。
    子功能：记录输入、预期输出和实际访问的引用。不适用条件：不载入真实资料库。
    """
    route, verify = activation._Router.run, verification.verify
    cases, logs, routers, mutations = [], {}, {}, []

    def observe(fn, engine, req, options, router=None):
        """功能名：保留一次调用及其授权结果。适用条件：原内存端口。
        子功能：不改变旧版异常、回调及返回值。不适用条件：不读取外部插件或文件。
        """
        # 变异测试会故意替换守卫，用例仍需运行，但篡改的判定不能当作正常期望值。
        guards = (reconstruction.current, activation.interpret, activation.ProjectionWindow.covers)
        if any(isinstance(rule, Mock) for rule in guards):
            mutations.append(current.get())
            return fn(engine, req, **options)
        if type(engine.store) is not MemoryStore or engine.scope != req.scope:
            return fn(engine, req, **options)
        log = engine.store._log
        before = log.head
        now = options["now"]
        calls = []
        data = dict(case=current.get(), paused=engine.paused, ledger=before, time=now, expected=options.get("expected"),
                    parts=list(engine.registry.readers), calls=calls,
                    limit=options.get("max_bytes", 8192), tokens=options.get("max_tokens"),
                    metered=options.get("count_tokens") is not None)
        if router is not None:
            data.update(session=router.session, kind="turn",
                        ident=routers.setdefault(router, len(routers)),
                        available=callable(getattr(engine.store, "read_bounded", None)))
            query = dict(vars(req))
            query.pop("scope")
            for field in ("zone", "plan_zone"):
                if query[field] is not None:
                    query[field] = zone(query[field], now)
                else:
                    del query[field]
            limit = options["budget"]
            query.update(max_input_bytes=limit.max_input_bytes, max_changes=limit.max_changes,
                         max_candidates=options.get("max_candidates", 128), max_bytes=data["limit"])
            data["query"] = query
        else:
            data.update(kind="verify", query=asdict(req) | asdict(req.horizon))

        def traced(name, callback):
            """功能名：旁观原回调。适用条件：外层核验请求。
            子功能：序列化判定、引用与计量。不适用条件：不补发授权。
            """
            def run(*args):
                """功能名：按原次序转发。适用条件：授权或计量。
                子功能：只记录判定。不适用条件：不修正无效计量。
                """
                value = callback(*args)
                calls.append([name, value if name == "count_tokens" else value is True,
                              *args[1:]] if name == "permit" else
                             [name, value if name == "count_tokens" else value is True])
                return value
            return run
        for name in ("permit", "authorize", "count_tokens"):
            if callable(options.get(name)):
                options[name] = traced(name, options[name])
        try:
            response = fn(engine, req, **options)
            data["result"] = asdict(response)
            return response
        except Rejected as exc:
            data["error"] = str(exc)
            raise
        finally:
            if router is not None:
                data["cost"] = asdict(options["budget"])
            data["changed"] = engine.store._log.head != before
            if "result" in data or "error" in data:
                try:
                    entry = canonical(data)
                except (ValueError, TypeError):
                    pass
                else:
                    if before not in logs:
                        logs[before] = log.dump().strip()
                    cases.append(entry)

    def turn(self, engine, cue, **options):
        """功能名：包装测试路由。适用条件：绑定当轮。
        子功能：以路由实例分组。不适用条件：不覆写会话状态。
        """
        return observe(route.__get__(self), engine, cue, options, self)

    def inspect(engine, request, **options):
        """功能名：包装测试查证。适用条件：原文请求。
        子功能：按原授权顺序执行。不适用条件：不更改参数范围。
        """
        return observe(verify, engine, request, options)

    with patch.object(activation._Router, "run", turn), patch.object(verification, "verify", inspect):
        suite = unittest.defaultTestLoader.loadTestsFromNames(
            ("test_activation", "test_turn_session", "test_explicit_verification"))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "turns.jsonl").write_text("\n".join([*logs.values(), *cases]) + "\n", encoding="utf8")
    print(f"多轮与查证对照共 {len(logs)} 个版本，{len(cases)} 次请求，另有 {len(mutations)} 次人为变异。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
