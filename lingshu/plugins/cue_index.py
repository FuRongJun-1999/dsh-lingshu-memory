"""可丢弃的双字倒排表。只给出待查编号，排序与交付仍逐条核对。"""

from .recall_cues import _TECH, _TERMS, cue_fields
from .matching import clean


def _positions(data):
    """功能名：按序取出本表的记录位置。
    适用条件：输入是建表时连续写入的四字节位置编号。
    子功能：从开头每次取四个字节，按小端顺序还原一项。
    不适用条件：不读取外部文件，位置编号不能跨索引复用。
    """
    for offset in range(0, len(data), 4):
        yield int.from_bytes(data[offset : offset + 4], "little")


class CueIndex:
    def __init__(self, records, *, budget=524_288):
        """功能名：为一份已授权快照建立倒排表。适用条件：记录按原始遍历顺序送入。
        子功能：保留原词和两种折叠，限制每个范围的关联总数，未建索引的记录逐条核对。
        不适用条件：不能跨授权使用，不缓存原文或替代账本。
        """
        self.ids = []
        self.posts = {}
        self.scan = []
        for pos, (key, body, filing) in enumerate(records):
            self.ids.append(key)
            if not budget or len(body) > 16_384 or pos >= 2**32:
                self.scan.append(pos)
                continue
            pairs = set()
            for field in (clean(body), *cue_fields(filing)):
                for value in {field, _TERMS.fold(field), _TECH.fold(field)}:
                    pairs.update(value[i : i + 2] for i in range(len(value) - 1))
            # 按编号槽估算用量，每个新双字另计键和数组的固定开销。
            # 这是建表工作量上限，不能当成 Python 堆内存的精确字节数。
            charge = len(pairs) + 32 * sum(pair not in self.posts for pair in pairs)
            if charge > budget:
                self.scan.append(pos)
                budget = 0
                continue
            budget -= charge
            slot = pos.to_bytes(4, "little")
            for pair in pairs:
                if pair not in self.posts:
                    self.posts[pair] = bytearray()
                self.posts[pair].extend(slot)

    def candidates(self, query):
        """功能名：缩小逐条核对的原件范围。
        适用条件：查询已归一化，倒排表与本轮可读原件、编目对应。
        子功能：复合问句先取必要双字中最稀少的一路，再合并精简与对齐问法的首尾交集、建表时跳过的记录，按原顺序给出编号。
        不适用条件：太短的非空问法退回全扫，命中这里只代表待查，不代表满足全部条件。
        """
        if not query.raw:
            return ()
        if len(query.core) < 2 or len(query.folded) < 2:
            return self.ids
        positions = set(self.scan)
        if query.compound:
            # 每条满足条件的原件必含这些双字。先看最短的倒排表，随后仍逐条复核。
            rare = min(
                (self.posts.get(k, ()) for k in query.compound.anchors()), key=len
            )
            positions.update(_positions(rare))
        for q in {query.core, query.folded}:
            first = self.posts.get(q[:2], ())
            last = self.posts.get(q[-2:], ())
            if first and first is last:
                positions.update(_positions(first))
            elif first and last:
                positions.update(set(_positions(first)).intersection(_positions(last)))
        return (self.ids[i] for i in sorted(positions))
