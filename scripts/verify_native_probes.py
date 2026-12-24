"""把直接调用插件的合成单测转成持有人入口的可重放样本。只用于开发验收。"""
from dataclasses import asdict, is_dataclass
import sys
import unittest
from verify_native_workflows import ROOT, TraceResult, current, canonical, builtins, MemoryStore
from lingshu.kernel import View
from lingshu.plugins import (assets, attention, changes, evidence_skill, inquiry, knowledge,
                             levels, learning, reconstruction, event_tree)

TESTS = ("test_lingshu_assets", "test_lingshu_attention", "test_lingshu_changes",
         "test_lingshu_levels", "test_lingshu_inquiry", "test_lingshu_knowledge",
         "test_lingshu_evidence_skill", "test_reconstruction", "test_event_tree")
DIRECT = {
    changes.suggest: ("suggest", "event message focus limit"),
    changes.confirm: ("confirm_change", "event message target fingerprint token title body due"),
    attention.record: ("set_attention", "target preference deviation days token previous"),
    attention.clear: ("clear_attention", "id token"),
    attention.active: ("attention", ""),
    attention.compare: ("compare_attention", "phrase limit max_bytes"),
    assets.extract: ("extract_skill", "name version steps boundary"),
    assets.catalog: ("catalog", ""),
    assets.inspect: ("use_skill", "id version values"),
    assets.pin: ("pin_skill", "mode previous fingerprint token"),
    evidence_skill.from_diary: ("run_skill", "event skill request"),
    knowledge.preview: ("preview_entry", ""),
    knowledge.publish: ("publish_entry", "token fingerprint"),
    knowledge.page: ("page", "event"),
    levels.collect: ("collect", ""),
    inquiry.trace: ("trace", ""),
    reconstruction.reconstruct: ("reconstruct_event", "event message_id topics replace_id max_bytes"),
    event_tree.tree: ("event_tree", "event message_id topics question max_bytes"),
}
LOOKUP = {fun.__code__: (action, names.split()) for fun, (action, names) in DIRECT.items()}


def wire(value):
    """功能名：展开结构化应答。适用条件：受控的单测参数。
    子功能：保留嵌套记录和序列。不适用条件：不访问真实工作区。
    """
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (list, tuple)):
        return [wire(x) for x in value]
    return value


class Probes:
    """在原单测中取实际函数输入和实际返回值。"""

    def __init__(self):
        self.logs = {}
        self.calls = {}
        self.entries = {}
        self.parts = {k: set(v.kinds) for k, v in builtins().readers.items()}

    def begin(self, frame, action, names):
        """功能名：固定调用之前的版本。适用条件：内置部件和无条件双时钟视图。
        子功能：记录原始参数，排除不经过持有人接口的自定义计量器。不适用条件：不复制用户数据库。
        """
        args = frame.f_locals
        view = args.get("view")
        engine = args.get("engine")
        if view is None:
            if engine is None or type(engine.store) is not MemoryStore or engine.paused:
                return
            log = engine.store._log
            head, now = log.head, args["now"]
            parts = list(engine.registry.readers)
            if head not in self.logs:
                self.logs[head] = log.dump().strip()
        else:
            head, now = view.head, view.horizon.valid_at
            if view.horizon.known_by != now or view.horizon.subject or head not in self.logs:
                return
            parts = [k for k in self.parts if any(p == k for p, _ in view.enabled)]
            if {(p, k) for p in parts for k in self.parts[p]} != view.enabled:
                return
        if args.get("count_tokens") is not None or args.get("all_routes"):
            return
        query = {k: wire(args[k]) for k in names}
        query["action"] = action
        if action in ("collect", "trace"):
            query.update(asdict(args["request"]))
        if action in ("preview_entry", "publish_entry"):
            query.update(asdict(args["draft"]))
        if action == "pin_skill":
            query["package"] = args["recipe"].pack()
        self.calls[id(frame)] = dict(case=current.get(), ledger=head, query=query,
                                     expected=args.get("expected", head), time=now, parts=parts)

    def end(self, frame, value):
        """功能名：提取正常出口。适用条件：插件成功返回。
        子功能：按原工作流封装列表和操作建议。不适用条件：拒绝路径由端到端测试另行覆盖。
        """
        row = self.calls.pop(id(frame), None)
        if row is None or value is None:
            return
        action = row["query"]["action"]
        if action == "extract_skill":
            view = frame.f_locals["view"]
            audit = assets.audit(view, value, mode="local")
            placement = assets.placement(view, value, audit, mode="local")
            result = dict(package=value.pack(), mode="local", audit=wire(audit), placement=wire(placement))
        else:
            result = wire(value)
            key = {"page": "entries", "attention": "signals", "catalog": "assets"}.get(action)
            if key:
                result = {key: result}
        row["answer"] = dict(result=result)
        text = canonical(row)
        self.entries[text] = row["ledger"]

    def trace(self, frame, event, value):
        """功能名：筛选单测中的指定函数。适用条件：仅在本脚本启动的合成套件进程内。
        子功能：以账本头索引，稳定绑定调用前版本。不适用条件：不跟踪生产进程。
        """
        code = frame.f_code
        if code is View.__init__.__code__ and event == "return":
            log = frame.f_locals["ledger"]
            if log.head not in self.logs:
                self.logs[log.head] = log.dump().strip()
        if code not in LOOKUP:
            return
        if event == "call":
            self.begin(frame, *LOOKUP[code])
        elif event == "return":
            self.end(frame, value)


def collect():
    """功能名：生成专项比对输入。适用条件：在仓库内离线运行。
    子功能：按需保存引用到的内存版本。不适用条件：不用作安装或应用启动脚本。
    """
    monitor = Probes()
    suite = unittest.defaultTestLoader.loadTestsFromNames(TESTS)
    old = sys.getprofile()
    sys.setprofile(monitor.trace)
    try:
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    finally:
        sys.setprofile(old)
    if not result.wasSuccessful():
        return 1
    ids = sorted(set(monitor.entries.values()))
    lines = [monitor.logs[k] for k in ids] + list(monitor.entries)
    path = ROOT / ".work" / "probes.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    print(f"补充独立版本 {len(ids)} 个，插件对照 {len(monitor.entries)} 次。")
    return 0


if __name__ == "__main__":
    sys.exit(collect())
