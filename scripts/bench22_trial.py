"""由题库宿主加载。在 benchmark-2.2/harness 和本仓库均可导入时使用。"""

from datetime import datetime
from bench22.systems import Retrieval, System
from lingshu.plugins.chat_recall import Conversation, Turn


class Trial(System):
    name = "lingshu-dev11"

    def __init__(self, gateway=None):
        """功能名：隔离人物。适用条件：每人新实例。子功能：内存窗口。不适用条件：不联网。"""
        self.window = Conversation("trial")
        self.count = 0
        self.tail = None

    def mark(self):
        """功能名：读取位置。适用条件：当前实例。子功能：包含现场轮。不适用条件：不跨人物。"""
        return self.count + len(self.tail or ())

    def ingest(self, turn):
        """功能名：喂入原轮。适用条件：顺序前缀。子功能：分离现场。不适用条件：不重排。"""
        if turn["turn"] != self.mark() + 1:
            raise ValueError("sequence")
        item = Turn(turn["turn"], turn["time"], turn["user"], turn["assistant"])
        if self.tail is None:
            self.window.extend("trial", (item,))
            self.count += 1
        else:
            self.tail.append(item)

    def begin_tail(self):
        """功能名：开始探针。适用条件：无现场。子功能：隔离临时消息。不适用条件：不嵌套。"""
        if self.tail is not None:
            raise ValueError("nested")
        self.tail = []

    def rewind(self, token):
        """功能名：结束探针。适用条件：相同锚点。子功能：丢弃现场。不适用条件：不撤销前缀。"""
        if token != self.count or self.tail is None:
            raise ValueError("anchor")
        self.tail = None

    def retrieve(self, question, now, cutoff_turn, item_id=None):
        """功能名：按赛道查证。适用条件：截止轮一致。子功能：低档查证、中档联想。不适用条件：不读取答案。"""
        if cutoff_turn != self.mark():
            raise ValueError("cutoff")
        at = datetime.fromisoformat(now)
        if self.tail is None:
            r = self.window.lookup("trial", question, now=at, max_chars=3200)
        else:
            r = self.window.review(
                "trial", question, now=at, recent=tuple(self.tail), max_chars=16000
            )
        if any(i > cutoff_turn for i in r.used_turns):
            raise ValueError("future")
        return Retrieval(r.prompt, list(r.used_turns), dict(status=r.status))
