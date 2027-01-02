"""按会话核对提交。只保存操作号和摘要，不另外留存正文。"""
from __future__ import annotations

from dataclasses import dataclass
import secrets

from ..kernel.ledger import digest
from ..kernel.model import check, key


def operation(meta):
    """功能名：提取工具操作号。适用条件：标准流的一次调用。
    子功能：只摘要宿主提供的稳定调用号，否则分配新号。不适用条件：不能跨连接复用 JSON-RPC 流水号。
    """
    meta = meta or {}
    if not isinstance(meta, dict):
        meta = meta.model_dump(mode="json", by_alias=True, exclude_none=True)
    for name in ("lingshu/operation", "callId", "itemId"):
        value = meta.get(name)
        if type(value) is str and 0 < len(value.strip()) <= 512:
            return "call." + digest([name, value])
    return "op." + secrets.token_hex(16)


@dataclass
class Attempt:
    """每次调度独立。只有登记与返回之间的断点才参与无号核对。"""

    supplied: str | None = None
    number: str | None = None
    marker: str | None = None
    recovered: bool = False

    def begin(self, db, sid, signature, requested):
        """功能名：选定本次请求号。适用条件：持锁、已核实聊天和任务。
        子功能：有号先按号核对，无号只接回上一次缺回执的操作。不适用条件：不按同文合并已正常交付的两笔记录。
        """
        if requested:
            self.number = requested
            marker = "checking." + digest([sid, signature])
            last = db.execute("SELECT ref FROM decisions WHERE action=? ORDER BY seq DESC LIMIT 1",
                              (marker,)).fetchone()
            if last and last[0] == requested:
                self.marker = marker
                self.recovered = True
        else:
            self.marker = "checking." + digest([sid, signature])
            last = db.execute("SELECT ref FROM decisions WHERE action=? ORDER BY seq DESC LIMIT 1",
                              (self.marker,)).fetchone()
            self.number = self.supplied or operation(None)
            if last and last[0]:
                check(key(last[0]), "integrity")
                # 已知的宿主操作永远按其本号核对，不能被另一笔故障替换。
                known = db.execute("SELECT 1 FROM decisions WHERE action=?",
                                   ("retry." + digest([sid, self.number]),)).fetchone()
                if known and self.number != last[0]:
                    self.marker = None
                else:
                    self.number = last[0]
                    self.recovered = True
        return digest([sid, self.number])

    def describe(self, result):
        """功能名：告知回执号。适用条件：已提交或找到了对应申请。
        子功能：解释中断核对和明确另存方法。不适用条件：预览不冒充已提交。
        """
        if self.supplied and self.number and result.get("id"):
            result["request_id"] = self.number
        if self.recovered:
            result["reconciled"] = True
            result["hint"] = ("已查到上一次相同操作的申请，未重复提交。请核对回执。"
                              "若确实是另一笔，请让助手使用新的 request_id 另存。" + result.get("hint", ""))
