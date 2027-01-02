"""J1 故障边界和真实客户端重试。"""
from unittest.mock import patch

from scripts.v4_i import submission


def acknowledgements(c):
    """功能名：核对两档下操作号。适用条件：隔离的七工具环境。
    子功能：自动编号、同号重发、内容冲突、异聊天保密和同文独立经历。不适用条件：不提交日常资料。
    """
    owner = c.owner
    for state in ("saved", "pending"):
        if state == "pending":
            owner.switch("ask", owner.dashboard()["revision"])
        args = dict(title="单独登记", content="今天又在门口见到了同事江帆。")
        first = c.send("remember", **args)
        assert first["status"] == state
        n = first["request_id"]
        again = c.send("remember", request_id=n, **args)
        assert again["status"] == state and again["id"] == first["id"]
        c.send("remember", request_id=n, title="冲突", content="变更", want="request_conflict")
        assert c.send("memory_status", request_id=n)["receipt"]["id"] == first["id"]
        assert c.send("memory_status", request_id=n, chat="b")["receipt"]["status"] == "unknown"
        another = c.send("remember", **args)
        assert another["request_id"] != n and another["id"] != first["id"]
    assert len(owner.store.read().commits) == len(owner.dashboard()["pending"]) == 2
    with patch.object(owner, "_update_context", side_effect=AttributeError()) as retry:
        paused, names, rev = owner.settings()
        owner.configure(True, names, rev)
        assert owner.context_delayed and retry.call_count == 2 and owner.settings()[2] == rev+1
    assert c.send("memory_status")["paused"]
    owner.configure(paused, names, rev+1)
    assert not owner.context_delayed and not c.send("memory_status")["paused"]


CASES = acknowledgements, submission
